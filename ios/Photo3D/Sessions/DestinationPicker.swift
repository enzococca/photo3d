import Photo3DCore
import SwiftUI

/// Scegli dove salvare sul Mac: tra le destinazioni offerte dal server oppure un percorso libero,
/// più una sottocartella.
struct DestinationPicker: View {
    let endpoint: ServerEndpoint?
    @Binding var destination: String?
    @Binding var subfolder: String?
    @Environment(\.dismiss) private var dismiss

    @State private var destinations: [Destination] = []
    @State private var customPath = ""
    @State private var folder = ""
    @State private var loadError: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("Destinazioni sul Mac") {
                    if destinations.isEmpty && loadError == nil {
                        ProgressView()
                    }
                    ForEach(destinations) { dest in
                        Button {
                            destination = dest.path
                            customPath = ""
                        } label: {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text(dest.label)
                                    Text(dest.path).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                                Spacer()
                                if !dest.writable { Text("sola lettura").font(.caption).foregroundStyle(.orange) }
                                if destination == dest.path && customPath.isEmpty {
                                    Image(systemName: "checkmark").foregroundStyle(.tint)
                                }
                            }
                        }
                        .disabled(!dest.writable)
                    }
                    if let loadError { Text(loadError).font(.footnote).foregroundStyle(.red) }
                }
                Section("Oppure percorso libero") {
                    TextField("/Volumes/…/CartellaMia", text: $customPath)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                        .onChange(of: customPath) { _, new in
                            let t = new.trimmingCharacters(in: .whitespaces)
                            if !t.isEmpty { destination = t }
                        }
                }
                Section("Sottocartella (opzionale)") {
                    TextField("es. Scavo A", text: $folder)
                }
            }
            .navigationTitle("Dove salvare")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Fatto") {
                        subfolder = folder.trimmingCharacters(in: .whitespaces).isEmpty ? nil : folder
                        dismiss()
                    }
                }
            }
            .onAppear { folder = subfolder ?? ""; if let d = destination, !destinations.contains(where: { $0.path == d }) { customPath = d } }
            .task { await load() }
        }
    }

    private func load() async {
        guard let endpoint else { loadError = "Server non raggiungibile"; return }
        do { destinations = try await ServerClient(endpoint: endpoint).destinations() }
        catch { loadError = error.localizedDescription }
    }
}
