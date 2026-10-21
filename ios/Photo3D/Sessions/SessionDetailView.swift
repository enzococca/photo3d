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
    @State private var showInstallEngine = false
    @State private var installDownloadMB = 0
    @State private var isInstallingEngine = false
    @State private var installProgressMessage: String?
    @State private var serverStatus: ServerStatus?
    @State private var statusError: String?
    @State private var capturing = false
    @State private var confirmDelete = false
    @State private var pollGeneration = 0
    @State private var showImporter = false
    @State private var showFileImporter = false
    @State private var showObjectPicker = false
    @State private var showDestination = false
    @State private var showScaleBar = false
    @State private var showGCP = false
    @State private var showMerge = false
    @State private var sharer = ModelSharer()
    @Environment(ModelDownloadCenter.self) private var downloads
    @State private var modelURL: URL?
    @State private var dopoInstallazione: (() -> Void)?
    @State private var shareItem: ShareItem?

    struct ShareItem: Identifiable { let id = UUID(); let url: URL }

    private var session: CaptureSession? { store.session(id: sessionID) }
    private var endpoint: ServerEndpoint? { settings.endpoint(discovered: discovery.servers) }
    private var client: ServerClient? { endpoint.map { ServerClient(endpoint: $0) } }

    private var photosSectionTitle: Text {
        serverStatus?.maskCoverage?.isEmpty == false
            ? Text("Foto (contorno = oggetto tenuto)")
            : Text("Foto")
    }

    private func stem(_ filename: String) -> String {
        filename.split(separator: ".").dropLast().joined(separator: ".")
    }

    private func maskCoverage(_ filename: String) -> Double? {
        serverStatus?.maskCoverage?[stem(filename)]
    }

    private func maskFailed(_ filename: String) -> Bool {
        serverStatus?.maskFailed?.contains(stem(filename)) ?? false
    }

    private func mutate(_ change: (inout CaptureSession) -> Void) {
        guard var s = store.session(id: sessionID) else { return }
        change(&s)
        store.update(s)
    }

    private var referencePhoto: PhotoRecord? {
        guard let session, !session.photos.isEmpty else { return nil }
        if let name = session.objectPhoto, let match = session.photos.first(where: { $0.filename == name }) {
            return match
        }
        return session.photos[session.photos.count / 2]
    }

    private var medianPhotoURL: URL? {
        guard let session, let photo = referencePhoto else { return nil }
        return store.photoURL(for: session, filename: photo.filename)
    }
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
                LabeledContent("Qualità") { Text(LocalizedStringKey(session.preset.label)) }
                LabeledContent("Creata", value: session.createdAt.formatted(date: .abbreviated, time: .shortened))
            }
            if session.useMasks {
                Section("Oggetto (maschere)") { objectSection(session) }
            }
            Section("Dove salvare sul Mac") { destinationSection(session) }
            if session.engine != "odm" {
                Section("Scala metrica") { scaleSection(session) }
            }
            Section("GCP (topografia)") { gcpSection(session) }
            Section("Invio al Mac") { uploadSection(session) }
            Section("Elaborazione") { processingSection(session) }
            Section {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 80), spacing: 4)], spacing: 4) {
                    ForEach(session.photos, id: \.filename) { photo in
                        MaskedThumbnail(
                            photoURL: store.photoURL(for: session, filename: photo.filename),
                            filename: photo.filename,
                            sessionID: sessionID,
                            endpoint: endpoint,
                            coverage: maskCoverage(photo.filename),
                            failed: maskFailed(photo.filename))
                    }
                }
                .listRowInsets(EdgeInsets())
                if let failedCount = serverStatus?.maskFailed?.count, failedCount > 0 {
                    Text("\(failedCount) foto senza maschera: usate intere.")
                        .font(.footnote).foregroundStyle(.orange)
                }
            } header: { photosSectionTitle }
            Section {
                Button("Scatta altre foto") { capturing = true }
                    .disabled(isUploading)
                Button("Aggiungi dalla libreria") { showImporter = true }
                    .disabled(isUploading)
                Button("Aggiungi da File o scheda SD") { showFileImporter = true }
                    .disabled(isUploading)
                Button("Elimina dal dispositivo", role: .destructive) { confirmDelete = true }
                    .disabled(isUploading)
            }
        }
        .navigationTitle(session.name)
        .navigationBarTitleDisplayMode(.inline)
        .fullScreenCover(isPresented: $capturing) { CaptureView(sessionID: sessionID) }
        .sheet(isPresented: $showImporter) {
            PhotoImporter { datas in
                for data in datas { _ = try? store.addPhoto(to: sessionID, data: data) }
                mutate { if $0.localStatus == .capturing { $0.localStatus = .captured } }
            }
        }
        .sheet(isPresented: $showFileImporter) {
            FileImporter { datas in
                var aggiunte = 0
                for data in datas where (try? store.addPhoto(to: sessionID, data: data)) != nil { aggiunte += 1 }
                if aggiunte > 0, var s = store.session(id: sessionID) {
                    s.localStatus = .captured
                    store.update(s)
                }
            }
        }
        .sheet(isPresented: $showObjectPicker) {
            if let url = medianPhotoURL {
                ObjectPointPicker(imageURL: url, point: Binding(
                    get: { store.session(id: sessionID)?.objectPoint },
                    set: { [reference = referencePhoto?.filename] v in
                        mutate {
                            $0.objectPoint = v
                            $0.objectPhoto = v == nil ? nil : reference
                        }
                    }))
            }
        }
        .sheet(isPresented: $showGCP) {
            if let session = store.session(id: sessionID) {
                GCPSheet(sessionID: sessionID, client: client,
                         photos: session.photos.map {
                             ScalePhotoItem(filename: $0.filename,
                                            url: store.photoURL(for: session, filename: $0.filename))
                         })
            }
        }
        .sheet(isPresented: $showMerge) {
            MergeSheet(session: session, endpoint: endpoint) { status in
                if let id = UUID(uuidString: status.id) {
                    var shell = CaptureSession(id: id, name: status.name, preset: session.preset,
                                               localStatus: .uploaded, useMasks: true)
                    shell.destination = status.directory
                    try? store.adopt(shell)
                }
            }
        }
        .sheet(isPresented: $showScaleBar) {
            if let session = store.session(id: sessionID), !session.photos.isEmpty {
                ScaleBarPicker(
                    photos: session.photos.map {
                        ScalePhotoItem(filename: $0.filename,
                                       url: store.photoURL(for: session, filename: $0.filename))
                    },
                    initialFilename: referencePhoto?.filename,
                    scaleBar: Binding(
                        get: { store.session(id: sessionID)?.scaleBar },
                        set: { v in mutate { $0.scaleBar = v } }))
            }
        }
        .sheet(isPresented: $showDestination) {
            DestinationPicker(
                endpoint: endpoint,
                destination: Binding(get: { store.session(id: sessionID)?.destination },
                                     set: { v in mutate { $0.destination = v } }),
                subfolder: Binding(get: { store.session(id: sessionID)?.subfolder },
                                   set: { v in mutate { $0.subfolder = v } }))
        }
        .sheet(item: $shareItem) { item in ShareSheet(items: [item.url]) }
        .sheet(item: $modelURL) { url in
            ModelViewer(url: url, cloudRequest: client?.pointCloudRequest(sessionID: session.id))
        }
        .onChange(of: downloads.state(for: sessionID)) { _, state in
            if case .ready(let url) = state { modelURL = url; downloads.reset(sessionID) }
        }
        .onChange(of: sharer.state) { _, state in
            if case .ready(let url) = state { shareItem = ShareItem(url: url); sharer.reset() }
        }
        .confirmationDialog(
            "Eliminare la sessione e le foto da questo dispositivo? (Quelle già inviate restano sul Mac.)",
            isPresented: $confirmDelete, titleVisibility: .visible
        ) {
            Button("Elimina", role: .destructive) {
                store.delete(session)
                dismiss()
            }
        }
        .alert("Motore non installato", isPresented: $showInstallEngine) {
            Button("Installa (\(installDownloadMB) MB)") { Task { await installEngine(session) } }
            Button("Annulla", role: .cancel) {}
        } message: {
            Text(session.engine == "ppg"
                 ? "Il motore PyArchInit non è ancora sul server. L'installazione dura qualche minuto."
                 : "Il motore gratuito non è ancora sul server. L'installazione dura qualche minuto.")
        }
        .task(id: PollKey(endpoint: endpoint, localStatus: session.localStatus, generation: pollGeneration)) {
            #if DEBUG
            if ProcessInfo.processInfo.environment["P3D_AUTO_VIEWER"] == "1", let endpoint, modelURL == nil {
                downloads.fetch(sessionID: sessionID, endpoint: endpoint,
                                cacheDir: store.modelCacheDirectory(for: sessionID))
            }
            #endif
            await pollStatus()
        }
        // Schermo acceso finché l'upload è in corso (l'upload continua comunque anche a schermo bloccato).
        .onChange(of: isUploading, initial: true) { _, active in
            UIApplication.shared.isIdleTimerDisabled = active
        }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }

    // MARK: - Oggetto e destinazione

    @ViewBuilder
    private func objectSection(_ session: CaptureSession) -> some View {
        if session.photoCount == 0 {
            Text("Aggiungi almeno una foto, poi tocca l'oggetto.").font(.footnote).foregroundStyle(.secondary)
        } else {
            if session.objectPoint != nil {
                Label("Oggetto indicato", systemImage: "scope").foregroundStyle(.green)
            } else {
                Text("Non indicato: userò il centro dell'inquadratura.").font(.footnote).foregroundStyle(.secondary)
            }
            Button("Tocca l'oggetto su una foto") { showObjectPicker = true }
                .disabled(isUploading)
        }
    }

    @ViewBuilder
    private func destinationSection(_ session: CaptureSession) -> some View {
        LabeledContent("Cartella") {
            session.destination.map(Text.init) ?? Text("Predefinita del server")
        }
        if let sub = session.subfolder, !sub.isEmpty {
            LabeledContent("Sottocartella", value: sub)
        }
        Button("Cambia destinazione") { showDestination = true }
            .disabled(session.localStatus == .uploaded || isUploading)
    }

    @ViewBuilder
    private func gcpSection(_ session: CaptureSession) -> some View {
        if let n = serverStatus?.gcpLines, n > 0 {
            Label("\(n) punti di controllo sul Mac", systemImage: "mappin.and.ellipse")
                .foregroundStyle(.green)
        } else {
            Text("Incolla i punti di controllo (formato gcp_list.txt di ODM) per un rilievo in coordinate reali.")
                .font(.footnote).foregroundStyle(.secondary)
        }
        Button("Punti di controllo (GCP)…") { showGCP = true }
            .disabled(client == nil || session.localStatus != .uploaded)
    }

    @ViewBuilder
    private func scaleSection(_ session: CaptureSession) -> some View {
        if let bar = session.scaleBar {
            Label {
                Text("Barra da \(Int(bar.lengthMM)) mm su \(bar.photo)")
            } icon: {
                Image(systemName: "ruler").foregroundStyle(.green)
            }
        } else {
            Text("Senza riferimenti il modello non è in scala reale.")
                .font(.footnote).foregroundStyle(.secondary)
        }
        if let scale = serverStatus?.scale {
            Label {
                Text("Modello in scala (\(scale.method == "tap" ? "barra toccata" : "target")\(scale.lengthMM.map { ", \(Int($0)) mm" } ?? ""))")
            } icon: {
                Image(systemName: "checkmark.seal.fill").foregroundStyle(.green)
            }
        }
        Button("Tocca la barra di scala su una foto") { showScaleBar = true }
            .disabled(session.photoCount == 0 || isUploading)
        Toggle("Trova la stecca da solo", isOn: Binding(
            get: { store.session(id: sessionID)?.autoRuler ?? false },
            set: { v in mutate { $0.autoRuler = v } }))
            .disabled(isUploading)
        if store.session(id: sessionID)?.autoRuler == true {
            HStack {
                Text("Lunghezza stecca (mm)")
                Spacer()
                TextField("130", value: Binding(
                    get: { store.session(id: sessionID)?.rulerLengthMM ?? 130 },
                    set: { v in mutate { $0.rulerLengthMM = v } }), format: .number)
                    .keyboardType(.decimalPad)
                    .multilineTextAlignment(.trailing)
                    .frame(width: 110)
            }
        }
        HStack {
            Text("Target codificati: distanza (mm)")
            Spacer()
            TextField("es. 250", value: Binding(
                get: { store.session(id: sessionID)?.targetDistanceMM },
                set: { v in mutate { $0.targetDistanceMM = v } }), format: .number)
                .keyboardType(.decimalPad)
                .multilineTextAlignment(.trailing)
                .frame(width: 110)
        }
        if session.localStatus == .uploaded && (session.scaleBar != nil || session.autoRuler || session.targetDistanceMM != nil) && serverStatus?.scale == nil {
            Button("Applica la scala (rielabora)") { requeue(session) }
                .disabled(client == nil)
        }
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
            if isInstallingEngine {
                VStack(alignment: .leading, spacing: 6) {
                    ProgressView("Installazione del motore gratuito…")
                    if let installProgressMessage, !installProgressMessage.isEmpty {
                        Text(installProgressMessage).font(.footnote).foregroundStyle(.secondary)
                    }
                }
            } else if isStartingUpload {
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
            } catch ServerClientError.engineNotInstalled {
                installDownloadMB = (try? await client?.health())?.downloadMB(engine: session.engine) ?? 0
                dopoInstallazione = nil   // il ritorno predefinito è ritentare l'invio
                showInstallEngine = true
            } catch {
                startError = error.localizedDescription
            }
        }
    }

    /// Installa sul Mac il motore della sessione e, se va a buon fine, riprova subito l'invio.
    private func installEngine(_ session: CaptureSession) async {
        guard let client else { return }
        isInstallingEngine = true
        installProgressMessage = nil
        defer { isInstallingEngine = false; installProgressMessage = nil }
        do {
            _ = try await client.installEngine(session.engine)
            for _ in 0..<600 {   // ~20 minuti di attesa massima
                try? await Task.sleep(for: .seconds(2))
                let stato = try await client.installEngineStatus(session.engine)
                installProgressMessage = stato.messaggio
                if stato.stato == "fatto" {
                    if let riprendi = dopoInstallazione {
                        dopoInstallazione = nil
                        riprendi()
                    } else {
                        startUpload(session)
                    }
                    return
                } else if stato.stato == "fallito" {
                    startError = stato.messaggio.isEmpty
                        ? "Installazione del motore non riuscita." : stato.messaggio
                    return
                }
            }
            startError = "Installazione del motore: tempo scaduto."
        } catch {
            startError = error.localizedDescription
        }
    }

    // MARK: - Elaborazione

    @ViewBuilder
    private func processingSection(_ session: CaptureSession) -> some View {
        Picker("Motore", selection: Binding(
            get: { store.session(id: sessionID)?.engine ?? "metashape" },
            set: { v in mutate { $0.engine = v } })) {
            Text(verbatim: "Metashape").tag("metashape")
            Text("WebODM (gratuito)").tag("odm")
            Text("Open (gratuito)").tag("open")
            Text("PyArchInit (gratuito)").tag("ppg")
        }
        .disabled(serverStatus?.status == .processing || serverStatus?.status == .queued)
        if session.localStatus != .uploaded {
            Text("Invia prima le foto al Mac.").foregroundStyle(.secondary)
        } else if let status = serverStatus {
            LabeledContent("Stato") { Text(LocalizedStringKey(status.status.label)) }
            switch status.status {
            case .queued:
                Text("In attesa che il Mac finisca le sessioni precedenti.").font(.footnote).foregroundStyle(.secondary)
            case .processing:
                VStack(alignment: .leading, spacing: 6) {
                    ProgressView(value: status.progress, total: 100)
                    Text(LocalizedStringKey(Self.stageLabel(status.stage))) + Text(" — \(Int(status.progress))%")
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
                if let covered = status.masksCovered {
                    LabeledContent("Maschere (copertura media)", value: "\(Int(covered))%")
                }
                modelButton(session)
                shareButton(session)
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
        if session.engine != "odm" {
            Button {
                showMerge = true
            } label: {
                Label("Unisci con un'altra sessione…", systemImage: "arrow.triangle.merge")
            }
            .disabled(session.localStatus != .uploaded || client == nil)
            if session.localStatus != .uploaded {
                Text("Per unire, invia prima le foto al Mac.").font(.footnote).foregroundStyle(.secondary)
            }
        }
    }

    private func requeue(_ session: CaptureSession) {
        guard let client else { return }
        // il modello cambierà: via la copia locale, si riscarica alla prossima apertura
        try? FileManager.default.removeItem(at: store.modelCacheDirectory(for: sessionID))
        downloads.reset(sessionID)
        Task {
            do {
                _ = try await client.finish(sessionID: session.id, expectedPhotoCount: session.photoCount,
                                            scaleBar: session.scaleBar, targetDistanceMM: session.targetDistanceMM,
                                            autoRuler: session.autoRuler, rulerLengthMM: session.rulerLengthMM,
                                            engine: session.engine)
                pollGeneration += 1
            } catch ServerClientError.engineNotInstalled {
                // stesso invito della creazione: installa e, a fine corsa, rilancia
                installDownloadMB = (try? await client.health())?.downloadMB(engine: session.engine) ?? 0
                dopoInstallazione = { requeue(session) }
                showInstallEngine = true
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

    @ViewBuilder
    private func modelButton(_ session: CaptureSession) -> some View {
        switch downloads.state(for: sessionID) {
        case .downloading(let done, let total):
            ProgressView(value: downloads.fraction(for: sessionID)) {
                Text("Scarico il modello… file \(min(done + 1, total)) di \(total)")
            }
        case .failed(let message):
            Text(message).font(.footnote).foregroundStyle(.red)
            modelTrigger()
        default:
            modelTrigger()
        }
    }

    @ViewBuilder
    private func modelTrigger() -> some View {
        Button {
            if let endpoint {
                downloads.fetch(sessionID: sessionID, endpoint: endpoint,
                                cacheDir: store.modelCacheDirectory(for: sessionID))
            }
        } label: {
            Label("Vedi modello 3D", systemImage: "cube")
        }
        .disabled(endpoint == nil)
    }

    @ViewBuilder
    private func shareButton(_ session: CaptureSession) -> some View {
        switch sharer.state {
        case .downloading:
            ProgressView("Preparazione modello…")
        case .failed(let message):
            Text(message).font(.footnote).foregroundStyle(.red)
            shareTrigger(session)
        default:
            shareTrigger(session)
        }
    }

    @ViewBuilder
    private func shareTrigger(_ session: CaptureSession) -> some View {
        Button {
            if let endpoint { sharer.share(sessionID: sessionID, name: session.name, endpoint: endpoint) }
        } label: {
            Label("Condividi modello (OBJ)", systemImage: "square.and.arrow.up")
        }
        .disabled(endpoint == nil)
    }

    static func stageLabel(_ stage: String?) -> String {
        switch stage {
        case "start": "Avvio"
        case "masks": "Maschere (SAM2)"
        case "buildPointCloud": "Nuvola di punti"
        case "exportPointCloud": "Esporto nuvola"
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
