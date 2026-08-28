import Photo3DCore
import SwiftUI

/// Incolla (o correggi) il gcp_list.txt della sessione: il server lo passa a ODM
/// e il rilievo esce georeferenziato.
struct GCPSheet: View {
    let sessionID: UUID
    let client: ServerClient?
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var message: String?
    @State private var working = false

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 8) {
                Text("Prima riga: il sistema di riferimento (es. EPSG:32633). Poi una riga per punto: X Y Z pixelX pixelY nomefoto.")
                    .font(.footnote).foregroundStyle(.secondary)
                TextEditor(text: $text)
                    .font(.system(.footnote, design: .monospaced))
                    .autocorrectionDisabled()
                    .textInputAutocapitalization(.never)
                    .border(.quaternary)
                if let message { Text(message).font(.footnote).foregroundStyle(.red) }
            }
            .padding()
            .navigationTitle("Punti di controllo")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    if working {
                        ProgressView()
                    } else {
                        Button("Salva") { save() }.disabled(client == nil)
                    }
                }
            }
            .task { await load() }
        }
    }

    private func load() async {
        guard let client else { return }
        guard let (data, resp) = try? await URLSession.shared.data(for: client.gcpGetRequest(sessionID: sessionID)),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return }
        text = String(decoding: data, as: UTF8.self)
    }

    private func save() {
        guard let client else { return }
        working = true
        message = nil
        Task {
            defer { working = false }
            do {
                let (_, resp) = try await URLSession.shared.data(for: client.gcpRequest(sessionID: sessionID, text: text))
                guard (resp as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
                dismiss()
            } catch {
                message = "Errore: \(error.localizedDescription)"
            }
        }
    }
}
