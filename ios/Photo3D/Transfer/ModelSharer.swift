import Photo3DCore
import SwiftUI
import UIKit

/// Scarica lo zip del modello (OBJ+MTL+texture) dal Mac e lo passa al foglio di condivisione iOS.
@MainActor @Observable
final class ModelSharer {
    enum State: Equatable { case idle, downloading, ready(URL), failed(String) }
    private(set) var state: State = .idle

    func share(sessionID: UUID, name: String, endpoint: ServerEndpoint) {
        state = .downloading
        Task {
            do {
                let client = ServerClient(endpoint: endpoint)
                let (data, response) = try await URLSession.shared.data(for: client.exportRequest(sessionID: sessionID))
                guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
                    throw ServerClientError.invalidResponse
                }
                let safe = name.replacingOccurrences(of: "/", with: "-")
                let url = FileManager.default.temporaryDirectory.appending(path: "\(safe).zip")
                try data.write(to: url, options: .atomic)
                state = .ready(url)
            } catch {
                state = .failed(error.localizedDescription)
            }
        }
    }

    func reset() { state = .idle }
}

/// Wrapper di UIActivityViewController.
struct ShareSheet: UIViewControllerRepresentable {
    let items: [Any]
    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }
    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
