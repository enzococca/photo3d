import Photo3DCore
import SwiftUI

struct NewSessionSheet: View {
    var onCreated: (CaptureSession) -> Void

    @Environment(SessionStore.self) private var store
    @Environment(AppSettings.self) private var settings
    @Environment(\.dismiss) private var dismiss
    @State private var name = "Oggetto " + Date().formatted(date: .abbreviated, time: .shortened)
    @State private var preset: ProcessingPreset = .medium
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("Nome") {
                    TextField("Nome della sessione", text: $name)
                }
                Section("Qualità elaborazione") {
                    Picker("Preset", selection: $preset) {
                        ForEach(ProcessingPreset.allCases) { Text($0.label).tag($0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                Section {
                    Text("Consigli: gira attorno all'oggetto con scatti ogni 10–15°, sovrapponendo le foto almeno del 60%. Evita zoom e luce che cambia.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                if let errorMessage {
                    Section { Text(errorMessage).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Nuova sessione")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Inizia a scattare") { create() }
                        .disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .onAppear { preset = settings.defaultPreset }
        }
    }

    private func create() {
        do {
            let session = try store.create(name: name.trimmingCharacters(in: .whitespaces), preset: preset)
            dismiss()
            onCreated(session)
        } catch {
            errorMessage = "Impossibile creare la sessione: \(error.localizedDescription)"
        }
    }
}
