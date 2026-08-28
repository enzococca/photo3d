import SwiftUI

struct MenuBarView: View {
    @Environment(ServerController.self) private var server
    @Environment(ServerSettings.self) private var settings
    @Environment(PythonEnvironment.self) private var environment
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Group {
            Text(server.isRunning ? "Server acceso" : "Server spento")
            if let address = server.addresses.first { Text(address) }
            Divider()
            Button(server.isRunning ? "Ferma il server" : "Avvia il server") {
                if server.isRunning {
                    server.stop()
                } else {
                    server.start(root: settings.rootURL, port: settings.port)
                }
            }
            .disabled(!ready && !server.isRunning)
            Button("Apri finestra") {
                NSApp.activate(ignoringOtherApps: true)
                openWindow(id: "main")
            }
            Divider()
            Button("Esci") {
                server.stop()
                NSApp.terminate(nil)
            }
        }
    }

    private var ready: Bool {
        if case .ready = environment.state { return true }
        return false
    }
}
