import Photo3DCore
import SwiftUI

/// Unisce questa sessione con un'altra (oggetto fotografato in due posizioni):
/// il Mac riallinea tutte le foto in un unico modello.
struct MergeSheet: View {
    let session: CaptureSession
    let endpoint: ServerEndpoint?
    var onMerged: (ServerStatus) -> Void

    @Environment(SessionStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var otherID: UUID?
    @State private var method = "chunks"
    @State private var name = ""
    @State private var working = false
    @State private var errorMessage: String?

    private var candidates: [CaptureSession] {
        store.sessions.filter { $0.id != session.id && $0.localStatus == .uploaded }
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Unisci con") {
                    if candidates.isEmpty {
                        Text("Serve un'altra sessione già inviata al Mac.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(candidates) { other in
                        Button {
                            otherID = other.id
                        } label: {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text(other.name)
                                    Text("\(other.photoCount) foto").font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                if otherID == other.id { Image(systemName: "checkmark").foregroundStyle(.tint) }
                            }
                        }
                    }
                }
                Section("Metodo") {
                    Picker("Metodo", selection: $method) {
                        Text("Allinea le posizioni (consigliato)").tag("chunks")
                        Text("Solo maschere (oggetto ricco di dettagli)").tag("masked")
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                    Text("Le pose vengono dallo sfondo di ogni posizione, l'aggancio dai soli punti dell'oggetto. Con \"Solo maschere\" tutto si allinea in un colpo sull'oggetto: va bene se la superficie ha molti dettagli.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Section("Nome") {
                    TextField("Nome della sessione unita", text: $name)
                }
                if let errorMessage {
                    Section { Text(errorMessage).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Unisci sessioni")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    if working {
                        ProgressView()
                    } else {
                        Button("Unisci") { merge() }
                            .disabled(otherID == nil || endpoint == nil)
                    }
                }
            }
            .onAppear { if name.isEmpty { name = "\(session.name) + retro" } }
        }
    }

    private func merge() {
        guard let endpoint, let otherID else { return }
        working = true
        errorMessage = nil
        Task {
            defer { working = false }
            do {
                let client = ServerClient(endpoint: endpoint)
                let status = try await client.merge(
                    sessions: [session.id, otherID], method: method,
                    name: name.trimmingCharacters(in: .whitespaces), preset: session.preset)
                onMerged(status)
                dismiss()
            } catch {
                errorMessage = error.localizedDescription
            }
        }
    }
}
