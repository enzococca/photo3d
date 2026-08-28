import Foundation
import Observation
import Photo3DCore
import UIKit

/// Upload delle sessioni con una URLSession in background: i task continuano a schermo
/// bloccato e anche se iOS termina l'app; lo stato del job è su disco e viene riconciliato al rilancio.
@MainActor @Observable
final class BackgroundUploader: NSObject {
    static let shared = BackgroundUploader()
    static let sessionIdentifier = "com.enzo.photo3d.upload"

    private(set) var jobs: [UUID: UploadJob] = [:]

    @ObservationIgnored private var urlSession: URLSession!
    @ObservationIgnored private let buffers = TaskBuffers()
    @ObservationIgnored private let jobsDirectory: URL
    @ObservationIgnored private var store: SessionStore?
    @ObservationIgnored var backgroundCompletionHandler: (() -> Void)?

    override private init() {
        let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        jobsDirectory = documents.appending(path: "Uploads")
        super.init()
        try? FileManager.default.createDirectory(at: jobsDirectory, withIntermediateDirectories: true)
        let configuration = URLSessionConfiguration.background(withIdentifier: Self.sessionIdentifier)
        configuration.isDiscretionary = false
        configuration.sessionSendsLaunchEvents = true
        configuration.httpMaximumConnectionsPerHost = 3
        configuration.timeoutIntervalForRequest = 120
        urlSession = URLSession(configuration: configuration, delegate: self, delegateQueue: nil)
        loadJobs()
    }

    /// Da chiamare all'avvio dell'app: collega lo store e riconcilia i job con i task ancora vivi nel sistema.
    func configure(store: SessionStore) {
        self.store = store
        urlSession.getAllTasks { tasks in
            let live = Set(tasks.compactMap(\.taskDescription))
            Task { @MainActor in self.reconcile(liveTaskKeys: live) }
        }
    }

    func job(for sessionID: UUID) -> UploadJob? { jobs[sessionID] }

    /// In primo piano, al tap "Invia al Mac": crea la sessione sul server, calcola le foto mancanti, accoda tutto.
    func start(session: CaptureSession, endpoint: ServerEndpoint, device: String) async throws {
        if jobs[session.id]?.isActive == true { return }
        let client = ServerClient(endpoint: endpoint)
        let remote = try await client.createSession(session, device: device)
        let pending = UploadPlanner.pending(local: session.photos, remote: remote.photos)
        var job = UploadJob(
            sessionID: session.id, endpoint: endpoint, device: device,
            total: session.photos.count, pending: Set(pending.map(\.filename))
        )
        let commands: [UploadCommand]
        (job, commands) = UploadJobMachine.start(job)
        setLocalStatus(session.id, .uploading)
        save(job)
        execute(commands, for: job)
    }

    func cancel(sessionID: UUID) {
        urlSession.getAllTasks { tasks in
            for task in tasks where UploadTaskKey(rawValue: task.taskDescription ?? "")?.sessionID == sessionID {
                task.cancel()
            }
        }
        remove(sessionID)
        setLocalStatus(sessionID, .captured)
    }

    /// Toglie dalla UI un job concluso (completato o fallito).
    func dismiss(sessionID: UUID) {
        if let job = jobs[sessionID], !job.isActive { remove(sessionID) }
    }

    // MARK: - Macchina a stati

    private func reconcile(liveTaskKeys: Set<String>) {
        for var job in jobs.values {
            let commands: [UploadCommand]
            (job, commands) = UploadJobMachine.reconcile(job, liveTaskKeys: liveTaskKeys)
            save(job)
            execute(commands, for: job)
        }
    }

    private func apply(_ event: UploadEvent, to sessionID: UUID) {
        guard var job = jobs[sessionID] else { return }
        let commands: [UploadCommand]
        (job, commands) = UploadJobMachine.apply(event, to: job)
        save(job)
        execute(commands, for: job)
    }

    private func execute(_ commands: [UploadCommand], for job: UploadJob) {
        let client = ServerClient(endpoint: job.endpoint)
        for command in commands {
            switch command {
            case .enqueuePhoto(let name):
                let attempt = job.attempts[name, default: 1]
                if attempt > 1 {
                    // nuovo tentativo: piccola attesa per non bruciare i 3 tentativi su un guasto momentaneo
                    Task {
                        try? await Task.sleep(for: .seconds(3 * (attempt - 1)))
                        self.enqueuePhoto(name, job: job, client: client)
                    }
                } else {
                    enqueuePhoto(name, job: job, client: client)
                }
            case .enqueueFinish:
                enqueueFinish(job: job, client: client)
            case .markUploaded:
                setLocalStatus(job.sessionID, .uploaded)
            case .fail:
                setLocalStatus(job.sessionID, .captured)
            }
        }
    }

    private func enqueuePhoto(_ name: String, job: UploadJob, client: ServerClient) {
        guard let store, jobs[job.sessionID]?.isActive == true else { return }
        let fileURL = store.photosDirectory(for: job.sessionID).appending(path: name)
        let task = urlSession.uploadTask(with: client.uploadPhotoRequest(sessionID: job.sessionID, filename: name), fromFile: fileURL)
        task.taskDescription = UploadTaskKey.photo(job.sessionID, name).rawValue
        task.resume()
    }

    private func enqueueFinish(job: UploadJob, client: ServerClient) {
        do {
            let body = try ServerClient.finishBody(expectedPhotoCount: job.total)
            let bodyURL = jobsDirectory.appending(path: "finish-\(job.sessionID.uuidString).json")
            try body.write(to: bodyURL, options: .atomic)
            let task = urlSession.uploadTask(with: client.finishRequestWithoutBody(sessionID: job.sessionID), fromFile: bodyURL)
            task.taskDescription = UploadTaskKey.finish(job.sessionID).rawValue
            task.resume()
        } catch {
            apply(.finishFailed(error.localizedDescription), to: job.sessionID)
        }
    }

    private func taskCompleted(key: UploadTaskKey?, statusCode: Int?, body: Data, errorMessage: String?) {
        guard let key else { return }
        let event: UploadEvent
        switch key {
        case .photo(_, let name):
            if let errorMessage {
                event = .photoFailed(name, errorMessage)
            } else if let statusCode, (200..<300).contains(statusCode) {
                event = .photoSucceeded(name)
            } else {
                event = .photoFailed(name, "HTTP \(statusCode ?? 0): \(ServerClient.detail(from: body))")
            }
        case .finish:
            if let errorMessage {
                event = .finishFailed(errorMessage)
            } else {
                switch ServerClient.finishOutcome(statusCode: statusCode ?? 0, body: body) {
                case .success: event = .finishSucceeded
                case .failure(let error): event = .finishFailed(error.localizedDescription)
                }
            }
        }
        apply(event, to: key.sessionID)
    }

    // MARK: - Stato locale e persistenza

    private func setLocalStatus(_ sessionID: UUID, _ status: LocalStatus) {
        guard let store, var session = store.session(id: sessionID) else { return }
        session.localStatus = status
        store.update(session)
    }

    private func jobURL(_ sessionID: UUID) -> URL {
        jobsDirectory.appending(path: "\(sessionID.uuidString).json")
    }

    private func save(_ job: UploadJob) {
        jobs[job.sessionID] = job
        if let data = try? CaptureSession.makeEncoder().encode(job) {
            try? data.write(to: jobURL(job.sessionID), options: .atomic)
        }
    }

    private func remove(_ sessionID: UUID) {
        jobs[sessionID] = nil
        try? FileManager.default.removeItem(at: jobURL(sessionID))
        try? FileManager.default.removeItem(at: jobsDirectory.appending(path: "finish-\(sessionID.uuidString).json"))
    }

    private func loadJobs() {
        let files = (try? FileManager.default.contentsOfDirectory(at: jobsDirectory, includingPropertiesForKeys: nil)) ?? []
        let decoder = CaptureSession.makeDecoder()
        for file in files where file.pathExtension == "json" && !file.lastPathComponent.hasPrefix("finish-") {
            if let data = try? Data(contentsOf: file), let job = try? decoder.decode(UploadJob.self, from: data) {
                jobs[job.sessionID] = job
            }
        }
    }
}

extension BackgroundUploader: URLSessionDataDelegate {
    nonisolated func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        buffers.append(data, for: dataTask.taskIdentifier)
    }

    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        let body = buffers.take(task.taskIdentifier)
        let statusCode = (task.response as? HTTPURLResponse)?.statusCode
        let key = task.taskDescription.flatMap(UploadTaskKey.init(rawValue:))
        let errorMessage = error?.localizedDescription
        Task { @MainActor in
            self.taskCompleted(key: key, statusCode: statusCode, body: body, errorMessage: errorMessage)
        }
    }

    nonisolated func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        Task { @MainActor in
            self.backgroundCompletionHandler?()
            self.backgroundCompletionHandler = nil
        }
    }
}

/// Corpi di risposta accumulati per task, condivisi fra la coda del delegate e il main actor.
final class TaskBuffers: @unchecked Sendable {
    private var buffers: [Int: Data] = [:]
    private let lock = NSLock()

    func append(_ data: Data, for taskID: Int) {
        lock.lock()
        buffers[taskID, default: Data()].append(data)
        lock.unlock()
    }

    func take(_ taskID: Int) -> Data {
        lock.lock()
        defer { lock.unlock() }
        return buffers.removeValue(forKey: taskID) ?? Data()
    }
}
