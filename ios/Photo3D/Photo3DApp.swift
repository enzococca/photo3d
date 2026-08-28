import SwiftUI

@main
struct Photo3DApp: App {
    @State private var store = SessionStore()
    @State private var settings = AppSettings()
    @State private var discovery = ServerDiscovery()

    var body: some Scene {
        WindowGroup {
            SessionListView()
                .environment(store)
                .environment(settings)
                .environment(discovery)
        }
    }
}
