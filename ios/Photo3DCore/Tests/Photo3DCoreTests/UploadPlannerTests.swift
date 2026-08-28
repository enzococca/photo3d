import Testing
@testable import Photo3DCore

@Suite struct UploadPlannerTests {
    let local = [
        PhotoRecord(filename: "IMG_0001.jpg", byteCount: 10),
        PhotoRecord(filename: "IMG_0002.jpg", byteCount: 20),
        PhotoRecord(filename: "IMG_0003.jpg", byteCount: 30),
    ]

    @Test func everythingPendingWhenServerEmpty() {
        #expect(UploadPlanner.pending(local: local, remote: [:]) == local)
    }

    @Test func skipsPhotosAlreadyOnServerWithSameSize() {
        let pending = UploadPlanner.pending(local: local, remote: ["IMG_0001.jpg": 10, "IMG_0003.jpg": 30])
        #expect(pending.map(\.filename) == ["IMG_0002.jpg"])
    }

    @Test func reuploadsWhenSizeDiffers() {
        let pending = UploadPlanner.pending(local: local, remote: ["IMG_0001.jpg": 9, "IMG_0002.jpg": 20, "IMG_0003.jpg": 30])
        #expect(pending.map(\.filename) == ["IMG_0001.jpg"])
    }

    @Test func nothingPendingWhenComplete() {
        #expect(UploadPlanner.pending(local: local, remote: ["IMG_0001.jpg": 10, "IMG_0002.jpg": 20, "IMG_0003.jpg": 30]).isEmpty)
    }
}
