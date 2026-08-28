import SwiftUI

struct ServerWindow: View {
    var body: some View {
        ScrollView {
            ServerWindowContent()
        }
        .frame(minWidth: 520, minHeight: 560)
        .navigationTitle("Photo3D Server")
    }
}

/// Contenuto della finestra, separato dalla ScrollView: serve anche a renderizzarla
/// off-screen (ImageRenderer non disegna dentro le ScrollView).
struct ServerWindowContent: View {
    static let isSnapshot = ProcessInfo.processInfo.environment["P3D_SNAPSHOT"] == "1"
    @Environment(PythonEnvironment.self) private var environment
    @Environment(ServerController.self) private var server
    @Environment(ServerSettings.self) private var settings
    @State private var showLog = false

    var body: some View {
        @Bindable var settings = settings
        VStack(alignment: .leading, spacing: 18) {
            header
            Divider()
            folderSection
            Divider()
            masksSection
            Divider()
            logSection
        }
        .padding(22)
    }

    // MARK: - Stato e bottone

    private var header: some View {
        HStack(alignment: .top, spacing: 16) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Circle().fill(statusColor).frame(width: 12, height: 12)
                    Text(statusText).font(.title3.weight(.semibold))
                }
                if !server.addresses.isEmpty {
                    ForEach(server.addresses, id: \.self) { address in
                        Text(address).font(.system(.callout, design: .monospaced)).textSelection(.enabled)
                    }
                }
                if case .failed(let message) = server.status {
                    Text(message).font(.callout).foregroundStyle(.red).fixedSize(horizontal: false, vertical: true)
                }
                if case .preparing(let step) = environment.state {
                    HStack(spacing: 8) { ProgressView().controlSize(.small); Text(step).font(.caption).lineLimit(1) }
                }
                HStack(spacing: 10) {
                    Button(server.isRunning ? "Ferma" : "Avvia") { toggle() }
                        .keyboardShortcut(.defaultAction)
                        .disabled(!canStart)
                    if Self.isSnapshot {
                        Label("Avvia all'apertura", systemImage: "checkmark.square.fill")
                    } else {
                        Toggle("Avvia all'apertura", isOn: Binding(
                            get: { settings.autostart }, set: { settings.autostart = $0 }))
                            .toggleStyle(.checkbox)
                    }
                    Spacer()
                    Label(server.metashapeOK ? "Metashape trovato" : "Metashape non trovato",
                          systemImage: server.metashapeOK ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(server.metashapeOK ? .green : .orange)
                }
            }
            Spacer()
            if let first = server.addresses.first {
                VStack(spacing: 6) {
                    QRCodeView(text: first)
                    Text("Inquadra dall'iPhone").font(.caption2).foregroundStyle(.secondary)
                }
            }
        }
    }

    private var canStart: Bool {
        if case .ready = environment.state { return true }
        return server.isRunning
    }

    private var statusColor: Color {
        switch server.status {
        case .running: .green
        case .starting: .yellow
        case .failed: .red
        case .stopped: .secondary
        }
    }

    private var statusText: String {
        switch server.status {
        case .running: "Server acceso"
        case .starting: "Avvio in corso…"
        case .failed: "Server fermo (errore)"
        case .stopped: "Server spento"
        }
    }

    private func toggle() {
        if server.isRunning {
            server.stop()
        } else {
            server.start(root: settings.rootURL, port: settings.port)
        }
    }

    // MARK: - Cartella e porta

    private var folderSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Dove salvare le foto").font(.headline)
            HStack {
                Text(settings.rootURL.path).font(.callout).lineLimit(1).truncationMode(.middle)
                Spacer()
                Button("Cambia…") { chooseFolder() }
            }
            HStack {
                Text("Porta")
                if Self.isSnapshot {
                    Text(String(settings.port)).monospacedDigit().padding(.horizontal, 10)
                        .background(.quaternary, in: RoundedRectangle(cornerRadius: 5))
                } else {
                    TextField("porta", value: Binding(get: { settings.port }, set: { settings.port = $0 }),
                              format: .number.grouping(.never))
                        .frame(width: 80)
                }
                if server.isRunning { Text("(riavvia il server per applicare)").font(.caption).foregroundStyle(.secondary) }
            }
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.directoryURL = settings.rootURL
        panel.prompt = "Scegli"
        if panel.runModal() == .OK, let url = panel.url {
            settings.rootURL = url
            if server.isRunning {
                server.stop()
                server.start(root: url, port: settings.port)
            }
        }
    }

    // MARK: - Maschere

    private var masksSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Riconoscimento oggetto (SAM2)").font(.headline)
            if environment.masksInstalled {
                Label("Installato: le foto vengono ritagliate sull'oggetto", systemImage: "checkmark.circle.fill")
                    .foregroundStyle(.green).font(.callout)
            } else {
                Text("Serve per togliere lo sfondo e tenere solo l'oggetto. Scarica circa 1 GB (torch) più 88 MB di modello.")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Button("Installa riconoscimento oggetto") {
                    Task { await environment.installMasks() }
                }
                .disabled(isBusy)
            }
        }
    }

    private var isBusy: Bool {
        if case .preparing = environment.state { return true }
        return false
    }

    // MARK: - Log

    private var logSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            DisclosureGroup("Dettagli tecnici", isExpanded: $showLog) {
                ScrollView {
                    Text((environment.log.suffix(40) + server.log.suffix(60)).joined(separator: "\n"))
                        .font(.system(size: 11, design: .monospaced))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                }
                .frame(height: 160)
            }
        }
    }
}
