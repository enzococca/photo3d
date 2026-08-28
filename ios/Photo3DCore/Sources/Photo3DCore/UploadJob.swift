import Foundation

/// Fase di un job di upload in background.
public enum UploadPhase: Codable, Equatable, Sendable {
    case uploading
    case finishing
    case completed
    case failed(String)
}

/// Stato persistente di un upload di sessione (sopravvive a sospensione e rilancio dell'app).
public struct UploadJob: Codable, Equatable, Sendable {
    public var sessionID: UUID
    public var endpoint: ServerEndpoint
    public var device: String
    /// Numero totale di foto della sessione (anche quelle già sul Mac).
    public var total: Int
    /// Foto non ancora confermate dal server.
    public var pending: Set<String>
    /// Foto con un task di upload vivo nel sistema.
    public var inFlight: Set<String>
    /// Tentativo corrente per foto (1 = primo).
    public var attempts: [String: Int]
    public var phase: UploadPhase

    public init(sessionID: UUID, endpoint: ServerEndpoint, device: String, total: Int, pending: Set<String>) {
        self.sessionID = sessionID
        self.endpoint = endpoint
        self.device = device
        self.total = total
        self.pending = pending
        self.inFlight = []
        self.attempts = [:]
        self.phase = .uploading
    }

    public var completedCount: Int { total - pending.count }
    public var progress: Double { total == 0 ? 1 : Double(completedCount) / Double(total) }
    public var isActive: Bool { phase == .uploading || phase == .finishing }
}

/// Identifica un task di URLSession: va in `taskDescription` e torna indietro nei callback.
public enum UploadTaskKey: RawRepresentable, Hashable, Sendable {
    case photo(UUID, String)
    case finish(UUID)

    public var rawValue: String {
        switch self {
        case .photo(let id, let name): "\(id.uuidString)|photo|\(name)"
        case .finish(let id): "\(id.uuidString)|finish"
        }
    }

    public var sessionID: UUID {
        switch self {
        case .photo(let id, _), .finish(let id): id
        }
    }

    public init?(rawValue: String) {
        let parts = rawValue.split(separator: "|", maxSplits: 2, omittingEmptySubsequences: false).map(String.init)
        guard parts.count >= 2, let id = UUID(uuidString: parts[0]) else { return nil }
        switch (parts[1], parts.count) {
        case ("photo", 3) where !parts[2].isEmpty: self = .photo(id, parts[2])
        case ("finish", 2): self = .finish(id)
        default: return nil
        }
    }
}

public enum UploadEvent: Equatable, Sendable {
    case photoSucceeded(String)
    case photoFailed(String, String)
    case finishSucceeded
    case finishFailed(String)
}

public enum UploadCommand: Hashable, Sendable {
    case enqueuePhoto(String)
    case enqueueFinish
    case markUploaded
    case fail(String)
}

/// Macchina a stati pura: decide cosa accodare e quando chiudere. Nessun I/O.
public enum UploadJobMachine {
    public static let maxAttempts = 3

    public static func start(_ job: UploadJob) -> (UploadJob, [UploadCommand]) {
        var job = job
        job.attempts = [:]
        job.inFlight = []
        if job.pending.isEmpty {
            job.phase = .finishing
            return (job, [.enqueueFinish])
        }
        job.phase = .uploading
        let names = job.pending.sorted()
        job.inFlight = job.pending
        for name in names { job.attempts[name] = 1 }
        return (job, names.map { .enqueuePhoto($0) })
    }

    public static func apply(_ event: UploadEvent, to job: UploadJob) -> (UploadJob, [UploadCommand]) {
        var job = job
        switch event {
        case .photoSucceeded(let name):
            guard job.phase == .uploading, job.pending.contains(name) else { return (job, []) }
            job.pending.remove(name)
            job.inFlight.remove(name)
            if job.pending.isEmpty {
                job.phase = .finishing
                return (job, [.enqueueFinish])
            }
            return (job, [])

        case .photoFailed(let name, let reason):
            guard job.phase == .uploading, job.pending.contains(name) else { return (job, []) }
            job.inFlight.remove(name)
            let attempt = job.attempts[name, default: 1]
            if attempt >= maxAttempts {
                let message = "\(name): \(reason)"
                job.phase = .failed(message)
                return (job, [.fail(message)])
            }
            job.attempts[name] = attempt + 1
            job.inFlight.insert(name)
            return (job, [.enqueuePhoto(name)])

        case .finishSucceeded:
            guard job.phase == .finishing else { return (job, []) }
            job.phase = .completed
            return (job, [.markUploaded])

        case .finishFailed(let reason):
            guard job.phase == .finishing else { return (job, []) }
            job.phase = .failed(reason)
            return (job, [.fail(reason)])
        }
    }

    /// Dopo un rilancio dell'app: riaccoda ciò che è pendente ma non ha più un task vivo.
    public static func reconcile(_ job: UploadJob, liveTaskKeys: Set<String>) -> (UploadJob, [UploadCommand]) {
        var job = job
        switch job.phase {
        case .uploading:
            if job.pending.isEmpty {
                job.phase = .finishing
                job.inFlight = []
                return (job, [.enqueueFinish])
            }
            var commands: [UploadCommand] = []
            for name in job.pending.sorted()
            where !liveTaskKeys.contains(UploadTaskKey.photo(job.sessionID, name).rawValue) {
                commands.append(.enqueuePhoto(name))
            }
            job.inFlight = job.pending
            return (job, commands)
        case .finishing:
            if liveTaskKeys.contains(UploadTaskKey.finish(job.sessionID).rawValue) { return (job, []) }
            return (job, [.enqueueFinish])
        case .completed, .failed:
            return (job, [])
        }
    }
}
