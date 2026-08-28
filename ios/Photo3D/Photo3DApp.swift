import SwiftUI

@main
struct Photo3DApp: App {
    @State private var store = SessionStore()
    @State private var settings = AppSettings()

    var body: some Scene {
        WindowGroup {
            SessionListView()
                .environment(store)
                .environment(settings)
        }
    }
}
