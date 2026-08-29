import SwiftUI

@main
struct Photo3DApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var store: SessionStore
    @State private var settings = AppSettings()
    @State private var discovery = ServerDiscovery()

    init() {
        let store = SessionStore()
        _store = State(initialValue: store)
        BackgroundUploader.shared.configure(store: store)
    }

    var body: some Scene {
        WindowGroup {
            SessionListView()
                .environment(store)
                .environment(settings)
                .environment(discovery)
                .environment(BackgroundUploader.shared)
                .environment(ModelDownloadCenter.shared)
                .environment(\.locale, settings.language.locale ?? .current)
        }
    }
}
