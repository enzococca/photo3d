import SwiftUI

@main
struct Photo3DServerApp: App {
    @State private var environment = PythonEnvironment()
    @State private var settings = ServerSettings()
    @State private var server: ServerController
    @State private var access = AccessController()

    init() {
        let env = PythonEnvironment()
        _environment = State(initialValue: env)
        _server = State(initialValue: ServerController(environment: env))
    }

    var body: some Scene {
        Window("Photo3D Server", id: "main") {
            ServerWindow()
                .environment(environment)
                .environment(server)
                .environment(settings)
                .environment(access)
                .task { await bootstrap() }
        }
        .defaultSize(width: 560, height: 620)

        Window(String(localized: "Log"), id: "registro") {
            LogWindow(environment: environment, server: server, settings: settings, access: access)
        }

        MenuBarExtra("Photo3D", systemImage: server.isRunning ? "cube.fill" : "cube") {
            MenuBarView()
                .environment(environment)
                .environment(server)
                .environment(settings)
                .environment(access)
        }
    }

    private func bootstrap() async {
        guard case .notReady = environment.state else {
            AppLog.write("bootstrap: saltato, stato ambiente non è notReady")
            return
        }
        await environment.prepare()
        let pronto: Bool = { if case .ready = environment.state { return true }; return false }()
        // se l'avvio automatico non parte, questa riga dice quale condizione l'ha fermato
        AppLog.write("bootstrap: pronto=\(pronto) autostart=\(settings.autostart) inEsecuzione=\(server.isRunning)")
        if pronto, settings.autostart, !server.isRunning {
            server.start(root: settings.rootURL, port: settings.port)
        }
    }
}
