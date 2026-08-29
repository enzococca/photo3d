import Foundation
import Observation
import Photo3DCore

/// Persistenza locale: Documents/Sessions/<uuid>/{session.json, photos/}.
@MainActor @Observable
final class SessionStore {
    enum StoreError: LocalizedError {
        case unknownSession
        var errorDescription: String? { "Sessione sconosciuta" }
    }

    private(set) var sessions: [CaptureSession] = []
    let rootURL: URL

    init(rootURL: URL? = nil) {
        let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        self.rootURL = rootURL ?? documents.appending(path: "Sessions")
        try? FileManager.default.createDirectory(at: self.rootURL, withIntermediateDirectories: true)
        load()
    }

    func load() {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: rootURL, includingPropertiesForKeys: nil)) ?? []
        let decoder = CaptureSession.makeDecoder()
        sessions = dirs.compactMap { dir in
            guard let data = try? Data(contentsOf: dir.appending(path: "session.json")) else { return nil }
            return try? decoder.decode(CaptureSession.self, from: data)
        }
        .sorted { $0.createdAt > $1.createdAt }
    }

    func directory(for id: UUID) -> URL { rootURL.appending(path: id.uuidString) }
    func photosDirectory(for id: UUID) -> URL { directory(for: id).appending(path: "photos") }
    /// Copia locale del modello scaricato: resta finché la sessione non viene rielaborata o cancellata.
    func modelCacheDirectory(for id: UUID) -> URL { directory(for: id).appending(path: "model") }
    func photoURL(for session: CaptureSession, filename: String) -> URL {
        photosDirectory(for: session.id).appending(path: filename)
    }

    func session(id: UUID) -> CaptureSession? { sessions.first { $0.id == id } }

    @discardableResult
    func create(name: String, preset: ProcessingPreset) throws -> CaptureSession {
        let session = CaptureSession(name: name, preset: preset)
        try FileManager.default.createDirectory(at: photosDirectory(for: session.id), withIntermediateDirectories: true)
        try persist(session)
        sessions.insert(session, at: 0)
        return session
    }

    /// Registra una sessione creata sul server (es. fusione): nessuna foto locale, solo stato.
    func adopt(_ session: CaptureSession) throws {
        guard self.session(id: session.id) == nil else { return }
        try FileManager.default.createDirectory(at: photosDirectory(for: session.id), withIntermediateDirectories: true)
        try persist(session)
        sessions.insert(session, at: 0)
    }

    func update(_ session: CaptureSession) {
        guard let index = sessions.firstIndex(where: { $0.id == session.id }) else { return }
        sessions[index] = session
        try? persist(session)
    }

    func delete(_ session: CaptureSession) {
        try? FileManager.default.removeItem(at: directory(for: session.id))
        sessions.removeAll { $0.id == session.id }
    }

    @discardableResult
    func addPhoto(to id: UUID, data: Data) throws -> PhotoRecord {
        guard var session = session(id: id) else { throw StoreError.unknownSession }
        let filename = session.nextPhotoFilename()
        try data.write(to: photoURL(for: session, filename: filename), options: .atomic)
        let record = PhotoRecord(filename: filename, byteCount: data.count)
        session.photos.append(record)
        update(session)
        return record
    }

    private func persist(_ session: CaptureSession) throws {
        let data = try CaptureSession.makeEncoder().encode(session)
        try data.write(to: directory(for: session.id).appending(path: "session.json"), options: .atomic)
    }
}
