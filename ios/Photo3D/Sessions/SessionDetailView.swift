import Photo3DCore
import SwiftUI
import UIKit

struct SessionDetailView: View {
    let sessionID: UUID

    @Environment(SessionStore.self) private var store
    @Environment(ServerDiscovery.self) private var discovery
    @Environment(AppSettings.self) private var settings
    @Environment(\.dismiss) private var dismiss
    @Environment(BackgroundUploader.self) private var uploader
    @State private var isStartingUpload = false
    @State private var startError: String?
    @State private var serverStatus: ServerStatus?
    @State private var statusError: String?
    @State private var capturing = false
    @State private var confirmDelete = false
    @State private var pollGeneration = 0

    private var session: CaptureSession? { store.session(id: sessionID) }
    private var endpoint: ServerEndpoint? { settings.endpoint(discovered: discovery.servers) }
    private var client: ServerClient? { endpoint.map { ServerClient(endpoint: $0) } }
    private var job: UploadJob? { uploader.jobs[sessionID] }
    private var isUploading: Bool { job?.isActive == true || isStartingUpload }

    private struct PollKey: Hashable {
        let endpoint: ServerEndpoint?
        let localStatus: LocalStatus?
        let generation: Int
    }

    var body: some View {
        if let session {
            content(session)
        } else {
            ContentUnavailableView("Sessione eliminata", systemImage: "trash")
        }
    }

    @ViewBuilder
    private func content(_ session: CaptureSession) -> some View {
        List {
            Section {
                LabeledContent("Foto", value: "\(session.photoCount)")
                LabeledContent("Qualità", value: session.preset.label)
                LabeledContent("Creata", value: session.createdAt.formatted(date: .abbreviated, time: .shortened))
            }
            Section("Invio al Mac") { uploadSection(session) }
            Section("Elaborazione Metashape") { processingSection(session) }
            Section("Foto") {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 80), spacing: 4)], spacing: 4) {
                    ForEach(session.photos, id: \.filename) { photo in
                        PhotoThumbnail(url: store.photoURL(for: session, filename: photo.filename))
                    }
                }
                .listRowInsets(EdgeInsets())
            }
            Section {
                Button("Scatta altre foto") { capturing = true }
                    .disabled(isUploading)
                Button("Elimina dal dispositivo", role: .destructive) { confirmDelete = true }
                    .disabled(isUploading)
            }
        }
        .navigationTitle(session.name)
        .navigationBarTitleDisplayMode(.inline)
        .fullScreenCover(isPresented: $capturing) { CaptureView(sessionID: sessionID) }
        .confirmationDialog(
            "Eliminare la sessione e le foto da questo dispositivo? (Quelle già inviate restano sul Mac.)",
            isPresented: $confirmDelete, titleVisibility: .visible
        ) {
            Button("Elimina", role: .destructive) {
                store.delete(session)
                dismiss()
            }
        }
        .task(id: PollKey(endpoint: endpoint, localStatus: session.localStatus, generation: pollGeneration)) {
            await pollStatus()
        }
        // Schermo acceso finché l'upload è in corso (l'upload continua comunque anche a schermo bloccato).
        .onChange(of: isUploading, initial: true) { _, active in
            UIApplication.shared.isIdleTimerDisabled = active
        }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }

    // MARK: - Invio

    @ViewBuilder
    private func uploadSection(_ session: CaptureSession) -> some View {
        if let endpoint {
            LabeledContent("Server", value: endpoint.displayName)
        } else {
            Label("Nessun Mac trovato sulla rete", systemImage: "wifi.slash").foregroundStyle(.secondary)
            Text("Avvia `photo3d-server` sul Mac (stessa rete Wi‑Fi) oppure imposta l'indirizzo in Impostazioni.")
                .font(.footnote).foregroundStyle(.secondary)
        }

        switch job?.phase {
        case .uploading?:
            VStack(alignment: .leading, spacing: 6) {
                ProgressView(value: job?.progress ?? 0)
                Text("Foto \(job?.completedCount ?? 0) di \(job?.total ?? 0) — continua anche a schermo bloccato")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            Button("Annulla", role: .cancel) { uploader.cancel(sessionID: sessionID) }
        case .finishing?:
            ProgressView("Chiusura sessione…")
        case .completed?, .failed?, nil:
            if case .failed(let message)? = job?.phase {
                Text(message).foregroundStyle(.red).font(.footnote)
            }
            if let startError {
                Text(startError).foregroundStyle(.red).font(.footnote)
            }
            if session.localStatus == .uploaded {
                Label("Foto sul Mac", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
            }
            if isStartingUpload {
                ProgressView("Preparazione…")
            } else {
                Button(session.localStatus == .uploaded ? "Invia di nuovo" : "Invia al Mac") { startUpload(session) }
                    .disabled(client == nil || session.photoCount == 0)
            }
        }
    }

    private func startUpload(_ session: CaptureSession) {
        guard let endpoint else { return }
        startError = nil
        uploader.dismiss(sessionID: sessionID)
        isStartingUpload = true
        Task {
            defer { isStartingUpload = false }
            do {
                try await uploader.start(session: session, endpoint: endpoint, device: UIDevice.current.name)
            } catch {
                startError = error.localizedDescription
            }
        }
    }

    // MARK: - Elaborazione

    @ViewBuilder
    private func processingSection(_ session: CaptureSession) -> some View {
        if session.localStatus != .uploaded {
            Text("Invia prima le foto al Mac.").foregroundStyle(.secondary)
        } else if let status = serverStatus {
            LabeledContent("Stato", value: status.status.label)
            switch status.status {
            case .queued:
                Text("In attesa che il Mac finisca le sessioni precedenti.").font(.footnote).foregroundStyle(.secondary)
            case .processing:
                VStack(alignment: .leading, spacing: 6) {
                    ProgressView(value: status.progress, total: 100)
                    Text("\(Self.stageLabel(status.stage)) — \(Int(status.progress))%")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            case .done:
                if let model = status.outputs?["model"] {
                    LabeledContent("Modello") { Text(model).font(.caption).textSelection(.enabled) }
                }
                if let stats = status.stats {
                    LabeledContent("Camere allineate", value: "\(stats["camerasAligned"] ?? 0)/\(stats["camerasTotal"] ?? 0)")
                    LabeledContent("Facce", value: "\(stats["faces"] ?? 0)")
                }
            case .failed:
                Text(status.error ?? "Errore sconosciuto").font(.caption).foregroundStyle(.red)
                Button("Rilancia elaborazione") { requeue(session) }
            case .created, .uploading:
                Text("Il Mac non ha ancora ricevuto tutte le foto: usa «Invia di nuovo».")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            if let directory = status.directory {
                LabeledContent("Cartella") { Text(directory).font(.caption).textSelection(.enabled) }
            }
        } else if let statusError {
            Text(statusError).foregroundStyle(.red).font(.footnote)
        } else if client == nil {
            Text("Server non raggiungibile.").foregroundStyle(.secondary)
        } else {
            ProgressView("Recupero stato…")
        }
    }

    private func requeue(_ session: CaptureSession) {
        guard let client else { return }
        Task {
            do {
                _ = try await client.finish(sessionID: session.id, expectedPhotoCount: session.photoCount)
                pollGeneration += 1
            } catch {
                statusError = error.localizedDescription
            }
        }
    }

    private func pollStatus() async {
        serverStatus = nil
        statusError = nil
        guard let session, session.localStatus == .uploaded, let client else { return }
        while !Task.isCancelled {
            do {
                let status = try await client.status(sessionID: session.id)
                serverStatus = status
                statusError = nil
                if !status.status.isBusy { return }
            } catch {
                statusError = error.localizedDescription
            }
            try? await Task.sleep(for: .seconds(3))
        }
    }

    static func stageLabel(_ stage: String?) -> String {
        switch stage {
        case "start": "Avvio"
        case "addPhotos": "Caricamento foto"
        case "matchPhotos": "Ricerca punti comuni"
        case "alignCameras": "Allineamento camere"
        case "buildDepthMaps": "Mappe di profondità"
        case "buildModel": "Costruzione mesh"
        case "buildUV": "Mappatura UV"
        case "buildTexture": "Texture"
        case "exportModel": "Esportazione"
        case "done": "Completato"
        default: stage ?? "…"
        }
    }
}
