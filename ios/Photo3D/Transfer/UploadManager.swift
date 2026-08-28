import Foundation
import Observation
import Photo3DCore

/// Invia una sessione al Mac: crea la sessione, carica solo le foto mancanti, chiude con /finish.
@MainActor @Observable
final class UploadManager {
    enum Phase: Equatable {
        case idle
        case preparing
        case uploading(done: Int, total: Int)
        case finishing
        case completed
        case failed(String)
    }

    private(set) var phase: Phase = .idle
    private var task: Task<Void, Never>?

    var isActive: Bool {
        switch phase {
        case .preparing, .uploading, .finishing: true
        default: false
        }
    }

    var progress: Double {
        switch phase {
        case .uploading(let done, let total) where total > 0: Double(done) / Double(total)
        case .finishing, .completed: 1
        default: 0
        }
    }

    func start(session: CaptureSession, store: SessionStore, client: ServerClient, device: String) {
        guard !isActive else { return }
        task = Task { await run(session: session, store: store, client: client, device: device) }
    }

    func cancel() {
        task?.cancel()
    }

    private func run(session: CaptureSession, store: SessionStore, client: ServerClient, device: String) async {
        phase = .preparing
        var session = session
        session.localStatus = .uploading
        store.update(session)
        do {
            let remote = try await client.createSession(session, device: device)
            let pending = UploadPlanner.pending(local: session.photos, remote: remote.photos)
            let total = session.photos.count
            var done = total - pending.count
            for photo in pending {
                try Task.checkCancellation()
                phase = .uploading(done: done, total: total)
                let fileURL = store.photoURL(for: session, filename: photo.filename)
                try await withRetry(attempts: 3) {
                    _ = try await client.uploadPhoto(sessionID: session.id, filename: photo.filename, fileURL: fileURL)
                }
                done += 1
            }
            phase = .finishing
            _ = try await client.finish(sessionID: session.id, expectedPhotoCount: total)
            session.localStatus = .uploaded
            store.update(session)
            phase = .completed
        } catch is CancellationError {
            session.localStatus = .captured
            store.update(session)
            phase = .idle
        } catch {
            session.localStatus = .captured
            store.update(session)
            phase = .failed(error.localizedDescription)
        }
    }

    private func withRetry(attempts: Int, _ operation: () async throws -> Void) async throws {
        var delay: Duration = .seconds(1)
        for attempt in 1...attempts {
            do {
                try await operation()
                return
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                if attempt == attempts { throw error }
                try await Task.sleep(for: delay)
                delay *= 2
            }
        }
    }
}
