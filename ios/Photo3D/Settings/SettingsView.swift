import Photo3DCore
import SwiftUI

struct SettingsView: View {
    @Environment(AppSettings.self) private var settings
    @Environment(ServerDiscovery.self) private var discovery
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        @Bindable var settings = settings
        NavigationStack {
            Form {
                Section("Server sul Mac") {
                    Picker("Ricerca", selection: $settings.serverMode) {
                        ForEach(AppSettings.ServerMode.allCases) { Text(LocalizedStringKey($0.label)).tag($0) }
                    }
                    if settings.serverMode == .manual {
                        TextField("Indirizzo IP o nome (es. 172.16.13.84)", text: $settings.manualHost)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                        TextField("Porta", value: $settings.manualPort, format: .number)
                            .keyboardType(.numberPad)
                    }
                }
                Section("Server trovati in rete") {
                    if discovery.servers.isEmpty {
                        Text(discovery.isBrowsing ? "Ricerca in corso…" : "Nessuno").foregroundStyle(.secondary)
                    }
                    ForEach(discovery.servers, id: \.self) { server in
                        LabeledContent(server.displayName, value: "\(server.host):\(server.port)")
                    }
                }
                Section("Lingua") {
                    Picker("Lingua", selection: $settings.language) {
                        ForEach(AppSettings.AppLanguage.allCases) { Text($0.label).tag($0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                Section("Qualità predefinita") {
                    Picker("Preset", selection: $settings.defaultPreset) {
                        ForEach(ProcessingPreset.allCases) { Text(LocalizedStringKey($0.label)).tag($0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                Section {
                    Text("Sul Mac: `cd mac && uv run photo3d-server`. Le foto vengono salvate nella cartella mostrata nella schermata principale.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Impostazioni")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } }
            }
        }
    }
}
