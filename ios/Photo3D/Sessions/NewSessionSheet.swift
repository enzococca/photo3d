import Photo3DCore
import SwiftUI

enum NewSessionStart { case capture, library, files }

struct NewSessionSheet: View {
    var onCreated: (CaptureSession, NewSessionStart) -> Void

    @Environment(SessionStore.self) private var store
    @Environment(AppSettings.self) private var settings
    @Environment(\.dismiss) private var dismiss
    @State private var name = "Oggetto " + Date().formatted(date: .abbreviated, time: .shortened)
    @State private var preset: ProcessingPreset = .medium
    @State private var useMasks = true
    @State private var engine = "metashape"
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("Nome") {
                    TextField("Nome della sessione", text: $name)
                }
                Section("Qualità elaborazione") {
                    Picker("Preset", selection: $preset) {
                        ForEach(ProcessingPreset.allCases) { Text(LocalizedStringKey($0.label)).tag($0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                Section("Motore di elaborazione") {
                    Picker("Motore", selection: $engine) {
                        Text(verbatim: "Metashape").tag("metashape")
                        Text("WebODM (gratuito)").tag("odm")
                        Text("Open (gratuito)").tag("open")
                        Text("PyArchInit (gratuito)").tag("ppg")
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                    if engine == "odm" {
                        Text("Serve NodeODM sul Mac (Docker). Scala col tocco non disponibile: usa GPS o GCP.")
                            .font(.footnote).foregroundStyle(.secondary)
                    } else if engine == "ppg" {
                        Text("PyArchInit Photogrammetry, senza licenza: scavi, oggetti e voli, georeferenziati coi target ArUco o coi GCP. Se non è ancora sul computer te lo propongo di installarlo al primo invio.")
                            .font(.footnote).foregroundStyle(.secondary)
                    } else if engine == "open" {
                        Text("Motore libero, senza licenza: se non è ancora sul Mac te lo propongo di installarlo al primo invio.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                }
                Section("Isola l'oggetto") {
                    Toggle("Togli lo sfondo (maschere SAM2)", isOn: $useMasks)
                    Text("La ricostruzione tiene solo l'oggetto. Dopo la prima foto potrai toccare l'oggetto nel dettaglio.")
                        .font(.footnote).foregroundStyle(.secondary)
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
                    Menu {
                        Button { create(.capture) } label: { Label("Scatta foto", systemImage: "camera") }
                        Button { create(.library) } label: { Label("Dalla libreria", systemImage: "photo.on.rectangle") }
                        Button { create(.files) } label: { Label("Da File o scheda SD", systemImage: "folder") }
                    } label: { Text("Avanti") }
                    .disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .onAppear { preset = settings.defaultPreset }
            .onChange(of: engine) { _, v in
                // drone/topografia: niente maschere di default; PyArchInit non le usa
                if v == "odm" || v == "ppg" { useMasks = false }
            }
        }
    }

    private func create(_ start: NewSessionStart) {
        do {
            var session = try store.create(name: name.trimmingCharacters(in: .whitespaces), preset: preset)
            session.useMasks = useMasks
            session.engine = engine
            store.update(session)
            dismiss()
            onCreated(session, start)
        } catch {
            errorMessage = "Impossibile creare la sessione: \(error.localizedDescription)"
        }
    }
}
