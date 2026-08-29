import UIKit

@MainActor
final class AppDelegate: NSObject, UIApplicationDelegate {
    /// iOS rilancia l'app (anche in background) quando la URLSession ha eventi da consegnare.
    func application(
        _ application: UIApplication,
        handleEventsForBackgroundURLSession identifier: String,
        completionHandler: @escaping () -> Void
    ) {
        switch identifier {
        case BackgroundUploader.sessionIdentifier:
            BackgroundUploader.shared.backgroundCompletionHandler = completionHandler
        case ModelDownloadCenter.sessionIdentifier:
            ModelDownloadCenter.shared.reconnect(completion: completionHandler)
        default:
            completionHandler()
        }
    }
}
