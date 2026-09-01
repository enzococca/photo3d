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
        guard case .notReady = environment.state else { return }
        await environment.prepare()
        if case .ready = environment.state, settings.autostart, !server.isRunning {
            server.start(root: settings.rootURL, port: settings.port)
        }
    }
}
