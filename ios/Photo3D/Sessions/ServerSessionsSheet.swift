import Photo3DCore
import SwiftUI

/// Le elaborazioni presenti nella cartella del Mac, fatte da QUALUNQUE dispositivo:
/// un tocco e la sessione viene adottata anche qui (stato, modello, condivisione, rilancio).
struct ServerSessionsSheet: View {
    let endpoint: ServerEndpoint?
    var onOpen: (UUID) -> Void

    @Environment(SessionStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var rows: [ServerStatus] = []
    @State private var loading = true
    @State private var errorMessage: String?

    private var newRows: [ServerStatus] {
        rows.filter { UUID(uuidString: $0.id).map { store.session(id: $0) == nil } ?? false }
    }

    var body: some View {
        NavigationStack {
            List {
                if loading {
                    ProgressView()
                } else if let errorMessage {
                    Text(errorMessage).foregroundStyle(.red).font(.footnote)
                } else if rows.isEmpty {
                    Text("Nessuna sessione sul Mac (o server non raggiungibile).")
                        .foregroundStyle(.secondary)
                } else if newRows.isEmpty {
                    Text("Tutte le sessioni del Mac sono già nella tua lista.")
                        .foregroundStyle(.secondary)
                } else {
                    Section {
                        Text("Elaborazioni fatte da qualunque dispositivo: toccane una per averla anche qui.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    ForEach(newRows, id: \.id) { status in
                        Button { adopt(status) } label: { row(status) }
                            .buttonStyle(.plain)
                    }
                }
            }
            .navigationTitle("Sessioni sul Mac")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Chiudi") { dismiss() } }
            }
            .task { await load() }
            .refreshable { await load() }
        }
    }

    private func row(_ status: ServerStatus) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(status.name)
                HStack(spacing: 6) {
                    Text("\(status.photoCount) foto")
                    Text(LocalizedStringKey(status.status.label))
                    if let device = status.device, !device.isEmpty { Text(verbatim: "· \(device)") }
                    if status.engine == "odm" { Text(verbatim: "· ODM") }
                    if status.engine == "ppg" { Text(verbatim: "· PyArchInit") }
                }
                .font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: "square.and.arrow.down").foregroundStyle(.tint)
        }
        .contentShape(Rectangle())
    }

    private func load() async {
        loading = true
        defer { loading = false }
        errorMessage = nil
        guard let endpoint else { rows = []; return }
        do {
            rows = try await ServerClient(endpoint: endpoint).sessions()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func adopt(_ status: ServerStatus) {
        guard let id = UUID(uuidString: status.id) else { return }
        var shell = CaptureSession(
            id: id, name: status.name,
            preset: status.preset.flatMap { ProcessingPreset(rawValue: $0) } ?? .medium,
            localStatus: .uploaded, useMasks: true,
            engine: status.engine ?? "metashape")
        shell.destination = status.directory
        try? store.adopt(shell)
        dismiss()
        onOpen(id)
    }
}
