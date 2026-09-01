import Photo3DCore
import SwiftUI

/// Scarica i modelli con una URLSession in BACKGROUND, a livello app: il download continua
/// cambiando schermata, bloccando lo schermo o chiudendo l'app, e i file atterrano nella
/// cache persistente della sessione. La vista si limita a leggere lo stato.
@MainActor @Observable
final class ModelDownloadCenter: NSObject {
    static let shared = ModelDownloadCenter()
    static let sessionIdentifier = "com.enzo.photo3d.modeldownload"
    private static let names = ["model.obj", "model.mtl", "model.jpg"]

    enum State: Equatable { case idle, downloading(Int, Int), ready(URL), failed(String) }

    private(set) var states: [UUID: State] = [:]
    private(set) var fractions: [UUID: Double] = [:]
    private var pending: [UUID: Set<String>] = [:]
    /// byte (scritti, attesi) per file: la barra avanza sull'INSIEME dei tre, non solo sull'obj
    private var byteProgress: [UUID: [String: (Int64, Int64)]] = [:]
    private var targets: [UUID: URL] = [:]
    private var backgroundCompletion: (() -> Void)?

    @ObservationIgnored private lazy var session: URLSession = {
        let config = URLSessionConfiguration.background(withIdentifier: Self.sessionIdentifier)
        config.isDiscretionary = false
        config.sessionSendsLaunchEvents = true
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }()

    func state(for id: UUID) -> State { states[id] ?? .idle }
    func fraction(for id: UUID) -> Double { fractions[id] ?? 0 }
    func isBusy(_ id: UUID) -> Bool { if case .downloading = state(for: id) { return true }; return false }

    func fetch(sessionID: UUID, endpoint: ServerEndpoint, cacheDir: URL) {
        guard !isBusy(sessionID) else { return }
        let cached = cacheDir.appending(path: "model.obj")
        if FileManager.default.fileExists(atPath: cached.path) {
            states[sessionID] = .ready(cached)      // già in cache: niente rete
            return
        }
        try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        targets[sessionID] = cacheDir
        pending[sessionID] = Set(Self.names)
        states[sessionID] = .downloading(0, Self.names.count)
        fractions[sessionID] = 0
        byteProgress[sessionID] = [:]
        let client = ServerClient(endpoint: endpoint)
        for name in Self.names {
            let task = session.downloadTask(with: client.modelFileRequest(sessionID: sessionID, filename: name))
            task.taskDescription = "\(sessionID.uuidString)|\(name)|\(cacheDir.path)"
            task.resume()
        }
    }

    func reset(_ id: UUID) {
        states[id] = .idle
        fractions[id] = 0
    }

    /// Alla rilancio dell'app per eventi della sessione in background (iOS ci risveglia).
    func reconnect(completion: @escaping () -> Void) {
        backgroundCompletion = completion
        _ = session
    }

    // ---- contabilità (main actor)

    private func fileFinished(id: UUID, name: String, httpStatus: Int, saved: Bool) {
        guard var left = pending[id] else { return }
        if !saved && !(httpStatus == 404 && name != "model.obj") {
            // l'obj è obbligatorio; per mtl/texture si tollera solo il 404
            pending[id] = nil
            states[id] = .failed("HTTP \(httpStatus) su \(name)")
            return
        }
        left.remove(name)
        pending[id] = left
        if left.isEmpty {
            pending[id] = nil
            let obj = (targets[id] ?? FileManager.default.temporaryDirectory).appending(path: "model.obj")
            states[id] = FileManager.default.fileExists(atPath: obj.path)
                ? .ready(obj) : .failed("model.obj non disponibile")
        } else {
            states[id] = .downloading(Self.names.count - left.count, Self.names.count)
        }
    }

    /// Frazione sull'insieme: somma dei byte scritti su somma degli attesi noti finora.
    /// Prima contava solo model.obj e la barra restava ferma durante texture e mtl.
    private func aggiornaByte(id: UUID, name: String, scritti: Int64, attesi: Int64) {
        var perFile = byteProgress[id] ?? [:]
        perFile[name] = (scritti, attesi)
        byteProgress[id] = perFile
        let totAttesi = perFile.values.reduce(Int64(0)) { $0 + $1.1 }
        let totScritti = perFile.values.reduce(Int64(0)) { $0 + $1.0 }
        if totAttesi > 0 { fractions[id] = Double(totScritti) / Double(totAttesi) }
    }

    private func fileFailed(id: UUID, message: String) {
        guard pending[id] != nil else { return }
        pending[id] = nil
        states[id] = .failed(message)
    }

    nonisolated static func parse(_ description: String?) -> (UUID, String, String)? {
        guard let parts = description?.split(separator: "|", maxSplits: 2).map(String.init),
              parts.count == 3, let id = UUID(uuidString: parts[0]) else { return nil }
        return (id, parts[1], parts[2])
    }
}

extension ModelDownloadCenter: URLSessionDownloadDelegate {
    nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                                didFinishDownloadingTo location: URL) {
        guard let (id, name, dir) = Self.parse(downloadTask.taskDescription) else { return }
        let code = (downloadTask.response as? HTTPURLResponse)?.statusCode ?? 0
        var saved = false
        if (200..<300).contains(code) {
            // il file temporaneo muore al ritorno da questo metodo: va spostato SUBITO
            let dest = URL(fileURLWithPath: dir).appendingPathComponent(name)
            try? FileManager.default.removeItem(at: dest)
            saved = (try? FileManager.default.moveItem(at: location, to: dest)) != nil
        }
        let ok = saved
        Task { @MainActor in self.fileFinished(id: id, name: name, httpStatus: code, saved: ok) }
    }

    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let error, let (id, _, _) = Self.parse(task.taskDescription) else { return }
        let message = error.localizedDescription
        Task { @MainActor in self.fileFailed(id: id, message: message) }
    }

    nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                                didWriteData bytesWritten: Int64, totalBytesWritten: Int64,
                                totalBytesExpectedToWrite: Int64) {
        guard let (id, name, _) = Self.parse(downloadTask.taskDescription),
              totalBytesExpectedToWrite > 0 else { return }
        Task { @MainActor in self.aggiornaByte(id: id, name: name,
                                               scritti: totalBytesWritten,
                                               attesi: totalBytesExpectedToWrite) }
    }

    nonisolated func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        Task { @MainActor in
            self.backgroundCompletion?()
            self.backgroundCompletion = nil
        }
    }
}
