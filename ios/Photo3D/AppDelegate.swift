import UIKit

@MainActor
final class AppDelegate: NSObject, UIApplicationDelegate {
    /// iOS rilancia l'app (anche in background) quando la URLSession ha eventi da consegnare.
    func application(
        _ application: UIApplication,
        handleEventsForBackgroundURLSession identifier: String,
        completionHandler: @escaping () -> Void
    ) {
        guard identifier == BackgroundUploader.sessionIdentifier else {
            completionHandler()
            return
        }
        BackgroundUploader.shared.backgroundCompletionHandler = completionHandler
    }
}
