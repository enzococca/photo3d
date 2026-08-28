import Foundation
import Testing
@testable import Photo3DCore

@Suite struct UploadJobMachineTests {
    let endpoint = ServerEndpoint(name: "Mac", host: "172.16.13.84", port: 8765)
    let id = UUID(uuidString: "0F1B2C3D-0000-4000-8000-000000000001")!

    func job(pending: [String] = ["IMG_0001.jpg", "IMG_0002.jpg", "IMG_0003.jpg"], total: Int = 3) -> UploadJob {
        UploadJob(sessionID: id, endpoint: endpoint, device: "iPhone", total: total, pending: Set(pending))
    }

    @Test func startEnqueuesEveryPendingPhoto() {
        let (j, commands) = UploadJobMachine.start(job())
        #expect(Set(commands) == [.enqueuePhoto("IMG_0001.jpg"), .enqueuePhoto("IMG_0002.jpg"), .enqueuePhoto("IMG_0003.jpg")])
        #expect(j.inFlight == ["IMG_0001.jpg", "IMG_0002.jpg", "IMG_0003.jpg"])
        #expect(j.phase == .uploading)
    }

    @Test func startWithNothingPendingGoesStraightToFinish() {
        let (j, commands) = UploadJobMachine.start(job(pending: []))
        #expect(commands == [.enqueueFinish])
        #expect(j.phase == .finishing)
    }

    @Test func photoSuccessRemovesFromPendingAndFinishesWhenAllDone() {
        var (j, _) = UploadJobMachine.start(job(pending: ["IMG_0001.jpg", "IMG_0002.jpg"], total: 2))
        var commands: [UploadCommand]
        (j, commands) = UploadJobMachine.apply(.photoSucceeded("IMG_0001.jpg"), to: j)
        #expect(commands.isEmpty)
        #expect(j.pending == ["IMG_0002.jpg"] && j.inFlight == ["IMG_0002.jpg"])
        #expect(j.completedCount == 1)
        (j, commands) = UploadJobMachine.apply(.photoSucceeded("IMG_0002.jpg"), to: j)
        #expect(commands == [.enqueueFinish])
        #expect(j.phase == .finishing && j.pending.isEmpty)
    }

    @Test func photoFailureRetriesUpToThreeAttempts() {
        var (j, _) = UploadJobMachine.start(job(pending: ["IMG_0001.jpg"], total: 1))
        var commands: [UploadCommand]
        (j, commands) = UploadJobMachine.apply(.photoFailed("IMG_0001.jpg", "timeout"), to: j)
        #expect(commands == [.enqueuePhoto("IMG_0001.jpg")])
        #expect(j.attempts["IMG_0001.jpg"] == 2)
        (j, commands) = UploadJobMachine.apply(.photoFailed("IMG_0001.jpg", "timeout"), to: j)
        #expect(commands == [.enqueuePhoto("IMG_0001.jpg")])
        (j, commands) = UploadJobMachine.apply(.photoFailed("IMG_0001.jpg", "timeout"), to: j)
        #expect(commands == [.fail("IMG_0001.jpg: timeout")])
        #expect(j.phase == .failed("IMG_0001.jpg: timeout"))
    }

    @Test func finishSuccessCompletesJob() {
        var (j, _) = UploadJobMachine.start(job(pending: []))
        let commands: [UploadCommand]
        (j, commands) = UploadJobMachine.apply(.finishSucceeded, to: j)
        #expect(commands == [.markUploaded])
        #expect(j.phase == .completed)
    }

    @Test func finishFailureFailsJob() {
        var (j, _) = UploadJobMachine.start(job(pending: []))
        let commands: [UploadCommand]
        (j, commands) = UploadJobMachine.apply(.finishFailed("Il Mac ha ricevuto 2 foto su 3"), to: j)
        #expect(commands == [.fail("Il Mac ha ricevuto 2 foto su 3")])
        #expect(j.phase == .failed("Il Mac ha ricevuto 2 foto su 3"))
    }

    @Test func eventsForUnknownPhotoAreIgnored() {
        let (started, _) = UploadJobMachine.start(job())
        let (j, commands) = UploadJobMachine.apply(.photoSucceeded("IMG_9999.jpg"), to: started)
        #expect(commands.isEmpty && j == started)
    }

    @Test func reconcileReenqueuesPendingPhotosWithoutLiveTask() {
        var (j, _) = UploadJobMachine.start(job())
        (j, _) = UploadJobMachine.apply(.photoSucceeded("IMG_0001.jpg"), to: j)
        // l'app è stata terminata: solo IMG_0002 ha ancora un task vivo nel sistema
        let (r, commands) = UploadJobMachine.reconcile(j, liveTaskKeys: [UploadTaskKey.photo(j.sessionID, "IMG_0002.jpg").rawValue])
        #expect(commands == [.enqueuePhoto("IMG_0003.jpg")])
        #expect(r.inFlight == ["IMG_0002.jpg", "IMG_0003.jpg"])
    }

    @Test func reconcileResendsFinishWhenMissing() {
        var (j, _) = UploadJobMachine.start(job(pending: []))
        let (r, commands) = UploadJobMachine.reconcile(j, liveTaskKeys: [])
        #expect(commands == [.enqueueFinish])
        #expect(r.phase == .finishing)
        j = r
        let (_, none) = UploadJobMachine.reconcile(j, liveTaskKeys: [UploadTaskKey.finish(j.sessionID).rawValue])
        #expect(none.isEmpty)
    }

    @Test func reconcileDoesNothingForTerminalJobs() {
        var (j, _) = UploadJobMachine.start(job(pending: []))
        (j, _) = UploadJobMachine.apply(.finishSucceeded, to: j)
        let (_, commands) = UploadJobMachine.reconcile(j, liveTaskKeys: [])
        #expect(commands.isEmpty)
    }

    @Test func taskKeyRoundTrip() throws {
        let photo = UploadTaskKey.photo(id, "IMG_0001.jpg")
        #expect(photo.rawValue == "0F1B2C3D-0000-4000-8000-000000000001|photo|IMG_0001.jpg")
        #expect(UploadTaskKey(rawValue: photo.rawValue) == photo)
        let finish = UploadTaskKey.finish(id)
        #expect(UploadTaskKey(rawValue: finish.rawValue) == finish)
        #expect(UploadTaskKey(rawValue: "garbage") == nil)
    }

    @Test func jobIsCodable() throws {
        let (j, _) = UploadJobMachine.start(job())
        let data = try CaptureSession.makeEncoder().encode(j)
        let back = try CaptureSession.makeDecoder().decode(UploadJob.self, from: data)
        #expect(back == j)
    }

    @Test func progressFraction() {
        var (j, _) = UploadJobMachine.start(job())
        #expect(j.progress == 0)
        (j, _) = UploadJobMachine.apply(.photoSucceeded("IMG_0001.jpg"), to: j)
        #expect(abs(j.progress - 1.0 / 3.0) < 0.001)
        let (empty, _) = UploadJobMachine.start(job(pending: [], total: 0))
        #expect(empty.progress == 1)
    }
}
