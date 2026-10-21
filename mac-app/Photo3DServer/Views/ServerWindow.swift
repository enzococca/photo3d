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
    @Environment(AccessController.self) private var access
    @Environment(\.openWindow) private var apriRegistro
    @State private var showLog = false
    @State private var motore: EngineInstaller?
    @State private var motorePpg: EngineInstaller?

    var body: some View {
        @Bindable var settings = settings
        VStack(alignment: .leading, spacing: 18) {
            header
            Divider()
            folderSection
            Divider()
            masksSection
            Divider()
            motoreSection
            ppgSection
            Divider()
            droneSection
            Divider()
            accessoSection
            Divider()
            logSection
        }
        .padding(22)
    }

    // MARK: - Stato e bottone

    /// «Photo3D Server 1.9.37»: la versione installata, quella del tag con cui è stata fatta la build.
    static var versione: String {
        let v = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
        return "v\(v)"
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 16) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Circle().fill(statusColor).frame(width: 12, height: 12)
                    Text(statusText).font(.title3.weight(.semibold))
                    Text(Self.versione).font(.callout.monospacedDigit()).foregroundStyle(.secondary)
                        .textSelection(.enabled)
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
                    Button(server.isRunning ? String(localized: "Stop") : String(localized: "Start")) { toggle() }
                        .keyboardShortcut(.defaultAction)
                        .disabled(!canStart)
                    if Self.isSnapshot {
                        Label(String(localized: "Start at login"), systemImage: "checkmark.square.fill")
                    } else {
                        Toggle(String(localized: "Start at login"), isOn: Binding(
                            get: { settings.autostart }, set: { settings.autostart = $0 }))
                            .toggleStyle(.checkbox)
                    }
                    Spacer()
                    Label(server.metashapeOK ? String(localized: "Metashape found") : String(localized: "Metashape not found"),
                          systemImage: server.metashapeOK ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(server.metashapeOK ? .green : .orange)
                    if let motore {
                        Label(motore.odmDisponibile ? String(localized: "ODM found") : String(localized: "ODM not found"),
                              systemImage: motore.odmDisponibile ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                            .font(.caption)
                            .foregroundStyle(motore.odmDisponibile ? .green : .orange)
                    }
                }
            }
            Spacer()
            if let indirizzo = access.indirizzoPubblico ?? server.addresses.first {
                VStack(spacing: 6) {
                    QRCodeView(text: QRCodeView.testo(indirizzo: indirizzo, token: access.token))
                    Text(access.indirizzoPubblico != nil ? String(localized: "Scan: public address and token")
                                                         : (access.tokenAttivo ? String(localized: "Scan: address and token") : String(localized: "Scan from the iPhone")))
                        .font(.caption2).foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
            }
        }
    }

    // MARK: - Accesso da fuori casa

    @ViewBuilder
    private var accessoSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(String(localized: "Access from outside")).font(.headline)

            HStack {
                if Self.isSnapshot {
                    Label(String(localized: "Ask for a password"), systemImage: "checkmark.square.fill")
                } else {
                    Toggle(String(localized: "Ask for a password (token)"), isOn: Binding(
                        get: { access.tokenAttivo },
                        set: { access.impostaToken(attivo: $0) }))
                        .toggleStyle(.checkbox)
                }
                Spacer()
                if server.isRunning {
                    Text(String(localized: "restart the server to apply it"))
                        .font(.caption).foregroundStyle(.secondary)
                }
            }

            if access.tokenAttivo {
                HStack(spacing: 8) {
                    Text(access.token)
                        .font(.system(.caption, design: .monospaced))
                        .textSelection(.enabled)
                        .lineLimit(1).truncationMode(.middle)
                    Button {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(access.token, forType: .string)
                    } label: { Image(systemName: "doc.on.doc") }
                        .buttonStyle(.borderless)
                        .help(String(localized: "Copy the password"))
                }
            }

            HStack(spacing: 10) {
                Picker("", selection: Binding(get: { access.servizio }, set: { access.servizio = $0 })) {
                    ForEach(AccessController.Servizio.allCases) { Text($0.nome).tag($0) }
                }
                .labelsHidden()
                .frame(width: 240)
                .disabled(access.indirizzoPubblico != nil)

                switch access.stato {
                case .fermo, .errore:
                    Button(String(localized: "Open to the public")) { access.avvia(porta: settings.port) }
                        .disabled(!server.isRunning)
                case .avvio:
                    ProgressView().controlSize(.small)
                    Text(String(localized: "connecting…")).font(.caption).foregroundStyle(.secondary)
                case .attivo:
                    Button(String(localized: "Close")) { access.ferma() }
                }
                Spacer()
            }

            if let url = access.indirizzoPubblico {
                HStack(spacing: 8) {
                    Image(systemName: "lock.fill").foregroundStyle(.green)
                    Text(url).font(.system(.caption, design: .monospaced))
                        .textSelection(.enabled).lineLimit(1).truncationMode(.middle)
                    Button {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(url, forType: .string)
                    } label: { Image(systemName: "doc.on.doc") }
                        .buttonStyle(.borderless)
                        .help(String(localized: "Copy the address"))
                }
            } else if case .errore(let messaggio) = access.stato {
                Text(messaggio).font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            } else if !server.isRunning {
                Text(String(localized: "Start the server first.")).font(.caption).foregroundStyle(.secondary)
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
        case .running: String(localized: "Server running")
        case .starting: String(localized: "Starting…")
        case .failed: String(localized: "Server stopped (error)")
        case .stopped: String(localized: "Server off")
        }
    }

    private func toggle() {
        if server.isRunning {
            server.stop()
        } else {
            server.start(root: settings.rootURL, port: settings.port)
        }
    }

    // MARK: - Volo del drone

    /// Il pianificatore è una pagina servita dal server stesso: si apre nel browser, e se il
    /// server chiede la parola d'ordine la si passa nell'indirizzo, così la pagina la conosce.
    private var droneSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(String(localized: "Drone flight")).font(.headline)
            Text(String(localized: "Plan grids, orbits and legs per battery on the big screen; the Android app fetches the plan from the server or imports the KML/KMZ."))
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 10) {
                Button(String(localized: "Plan a flight…")) { apriPagina("/piano") }
                    .disabled(!server.isRunning)
                // i punti di controllo si segnano sulle foto già arrivate: schermo grande e mouse
                Button(String(localized: "Ground control points (GCP)…")) { apriPagina("/gcp") }
                    .disabled(!server.isRunning)
                if !server.isRunning {
                    Text(String(localized: "Start the server first.")).font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }

    private func apriPagina(_ percorso: String) {
        var indirizzo = "http://127.0.0.1:\(settings.port)\(percorso)"
        if access.tokenAttivo, let token = access.token.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) {
            indirizzo += "?token=\(token)"
        }
        if let url = URL(string: indirizzo) { NSWorkspace.shared.open(url) }
    }

    // MARK: - Cartella e porta

    private var folderSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(String(localized: "Where to save the photos")).font(.headline)
            HStack {
                Text(settings.rootURL.path).font(.callout).lineLimit(1).truncationMode(.middle)
                Spacer()
                Button(String(localized: "Change…")) { chooseFolder() }
            }
            HStack {
                Text(String(localized: "Port"))
                if Self.isSnapshot {
                    Text(String(settings.port)).monospacedDigit().padding(.horizontal, 10)
                        .background(.quaternary, in: RoundedRectangle(cornerRadius: 5))
                } else {
                    TextField(String(localized: "port"), value: Binding(get: { settings.port }, set: { settings.port = $0 }),
                              format: .number.grouping(.never))
                        .frame(width: 80)
                }
                if server.isRunning { Text(String(localized: "(restart the server to apply)")).font(.caption).foregroundStyle(.secondary) }
            }
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.directoryURL = settings.rootURL
        panel.prompt = String(localized: "Choose")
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
            Text(String(localized: "Object recognition (SAM2)")).font(.headline)
            if environment.masksInstalled {
                Label(String(localized: "Installed: photos are cropped to the object"), systemImage: "checkmark.circle.fill")
                    .foregroundStyle(.green).font(.callout)
            } else {
                Text(String(localized: "Needed to drop the background and keep only the object. Downloads about 1 GB (torch) plus an 88 MB model."))
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Button(String(localized: "Install object recognition")) {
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

    // MARK: - Motore gratuito

    private var motoreSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(String(localized: "Free engine · COLMAP + OpenMVS")).font(.headline)
            if let motore {
                if motore.disponibile {
                    Label(String(localized: "Installed"), systemImage: "checkmark.circle.fill")
                        .foregroundStyle(.green).font(.callout)
                } else if motore.stato == "in corso" {
                    ProgressView(value: motore.percentuale, total: 100)
                    Text(motore.messaggio).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                } else {
                    Text(String(localized: "Free alternative to Metashape for objects. Slower on Mac: no GPU acceleration."))
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    Button(String(format: String(localized: "Install (≈%d MB)"), motore.pesoMB)) {
                        Task { await motore.installa() }
                    }
                    if motore.stato == "fallito" {
                        Text(motore.messaggio).font(.caption).foregroundStyle(.red)
                    }
                }
            }
        }
        // il vero porta/token si conoscono solo qui, a runtime, come in Task 3 (LogReader):
        // niente valori finti congelati nell'inizializzatore dello @State.
        .task {
            let installatore = motore ?? EngineInstaller(porta: settings.port,
                                                          token: access.tokenAttivo ? access.token : nil)
            motore = installatore
            await installatore.aggiorna()
        }
        // All'avvio automatico la prima richiesta parte quando il server sta ancora salendo e
        // fallisce in silenzio: il riquadro restava su "Installa" con il motore già installato.
        // Appena il server è davvero su, si richiede lo stato.
        .onChange(of: server.status) { _, stato in
            // isRunning è vero già in .starting, PRIMA del bind: il momento giusto è .running
            if stato == .running { Task { await motore?.aggiorna() } }
        }
    }

    // MARK: - Motore PyArchInit Photogrammetry

    private var ppgSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(String(localized: "PyArchInit Photogrammetry engine")).font(.headline)
            if let motorePpg {
                if motorePpg.disponibile {
                    Label(String(localized: "Installed"), systemImage: "checkmark.circle.fill")
                        .foregroundStyle(.green).font(.callout)
                } else if motorePpg.stato == "in corso" {
                    ProgressView(value: motorePpg.percentuale, total: 100)
                    Text(motorePpg.messaggio).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                } else if !motorePpg.installabile {
                    Text(String(localized: "Not available on this Mac: the engine exists only for Apple Silicon."))
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                } else {
                    Text(String(localized: "Free engine for excavations, objects and flights: aligns, georeferences with ArUco targets, builds DEM, orthophoto and model. If the PyArchInit Photogrammetry app is in Applications it is used as it is."))
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    Button(String(format: String(localized: "Install (≈%d MB)"), motorePpg.pesoMB)) {
                        Task { await motorePpg.installa() }
                    }
                    if motorePpg.stato == "fallito" {
                        Text(motorePpg.messaggio).font(.caption).foregroundStyle(.red)
                    }
                }
            }
        }
        .task {
            let installatore = motorePpg ?? EngineInstaller(nome: "ppg", porta: settings.port,
                                                             token: access.tokenAttivo ? access.token : nil)
            motorePpg = installatore
            await installatore.aggiorna()
        }
        .onChange(of: server.status) { _, stato in
            if stato == .running { Task { await motorePpg?.aggiorna() } }
        }
    }

    // MARK: - Log

    private var logSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            DisclosureGroup(String(localized: "Technical details"), isExpanded: $showLog) {
                ScrollView {
                    Text((environment.log.suffix(40) + server.log.suffix(60)).joined(separator: "\n"))
                        .font(.system(size: 11, design: .monospaced))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                }
                .frame(height: 160)
                HStack {
                    Spacer()
                    Button(String(localized: "Open the log…")) { apriRegistro(id: "registro") }
                }
            }
        }
    }
}
