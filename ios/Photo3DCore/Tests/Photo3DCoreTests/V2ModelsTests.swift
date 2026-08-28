import Foundation
import Testing
@testable import Photo3DCore

@Suite struct V2ModelsTests {
    @Test func sessionDefaultsAndRoundTrip() throws {
        var s = CaptureSession(name: "Vaso", createdAt: Date(timeIntervalSince1970: 1_787_928_612), preset: .high)
        #expect(s.useMasks == true && s.objectPoint == nil)
        s.objectPoint = NormalizedPoint(x: 0.5, y: 0.4)
        s.objectPhoto = "IMG_0007.jpg"
        s.destination = "/Volumes/SSD/Photo3D"
        s.subfolder = "Scavo A"
        let data = try CaptureSession.makeEncoder().encode(s)
        let back = try CaptureSession.makeDecoder().decode(CaptureSession.self, from: data)
        #expect(back == s)
    }

    @Test func decodesLegacySessionWithoutNewFields() throws {
        let json = """
        {"id":"0F1B2C3D-0000-4000-8000-000000000001","name":"Vecchia","createdAt":"2026-08-28T14:30:12Z",
         "preset":"medium","photos":[],"localStatus":"captured"}
        """
        let s = try CaptureSession.makeDecoder().decode(CaptureSession.self, from: Data(json.utf8))
        #expect(s.useMasks == true && s.objectPoint == nil && s.destination == nil)
    }

    @Test func normalizedPointClamps() {
        let p = NormalizedPoint(x: 1.4, y: -0.2)
        #expect(p.x == 1 && p.y == 0)
    }

    @Test func destinationDecodes() throws {
        let json = #"[{"path":"/Volumes/SSD/Photo3D","label":"SSD","kind":"volume","freeBytes":123,"writable":true}]"#
        let dests = try CaptureSession.makeDecoder().decode([Destination].self, from: Data(json.utf8))
        #expect(dests.first?.label == "SSD" && dests.first?.writable == true)
    }

    @Test func healthDecodesMasksAvailableAndDefaults() throws {
        let withField = #"{"name":"Mac","version":"0.1.0","root":"/x","metashapeAvailable":true,"masksAvailable":true,"freeBytes":9}"#
        #expect(try CaptureSession.makeDecoder().decode(ServerHealth.self, from: Data(withField.utf8)).masksAvailable)
        let legacy = #"{"name":"Mac","version":"0.1.0","root":"/x","metashapeAvailable":true,"freeBytes":9}"#
        #expect(try CaptureSession.makeDecoder().decode(ServerHealth.self, from: Data(legacy.utf8)).masksAvailable == false)
    }
}

@Suite struct V2ClientTests {
    let endpoint = ServerEndpoint(name: "Mac", host: "1.2.3.4", port: 8765)
    let sid = UUID(uuidString: "0F1B2C3D-0000-4000-8000-000000000001")!

    @Test func createBodyIncludesMasksAndDestination() throws {
        var session = CaptureSession(id: sid, name: "Vaso", createdAt: Date(timeIntervalSince1970: 1_787_928_612), preset: .high)
        session.objectPoint = NormalizedPoint(x: 0.5, y: 0.4)
        session.objectPhoto = "IMG_0007.jpg"
        session.destination = "/Volumes/SSD/Photo3D"
        session.subfolder = "Scavo A"
        let client = ServerClient(endpoint: endpoint)
        let request = try client.createSessionRequest(session, device: "iPhone")
        let obj = try JSONSerialization.jsonObject(with: request.httpBody!) as? [String: Any]
        #expect(obj?["useMasks"] as? Bool == true)
        #expect(obj?["destination"] as? String == "/Volumes/SSD/Photo3D")
        #expect(obj?["subfolder"] as? String == "Scavo A")
        let point = obj?["objectPoint"] as? [String: Any]
        #expect(point?["x"] as? Double == 0.5)
        #expect(obj?["objectPhoto"] as? String == "IMG_0007.jpg")
    }

    @Test func maskPreviewRequestUsesPngStem() {
        let client = ServerClient(endpoint: endpoint)
        let r = client.maskPreviewRequest(sessionID: sid, photoFilename: "IMG_0007.jpg")
        #expect(r.url?.path.hasSuffix("/masks/IMG_0007.png") == true)
    }

    @Test func statusDecodesPerPhotoMaskCoverage() throws {
        let json = #"{"id":"X","name":"V","status":"done","progress":100,"photoCount":1,"photos":{},"maskCoverage":{"IMG_0001":12.5},"maskFailed":["IMG_0002"]}"#
        let st = try CaptureSession.makeDecoder().decode(ServerStatus.self, from: Data(json.utf8))
        #expect(st.maskCoverage?["IMG_0001"] == 12.5 && st.maskFailed == ["IMG_0002"])
    }

    @Test func statsWithBooleanEntriesDecodeWithoutFailing() throws {
        // Il server scrive stats con "masked": false (bool): la decodifica non deve esplodere
        // e i valori numerici devono sopravvivere. (Bug reale: "data couldn't be read".)
        let json = """
        {"id":"X","name":"V","status":"done","progress":100,"photoCount":96,"photos":{},
         "stats":{"camerasTotal":96,"camerasAligned":96,"faces":18150,"masked":false},
         "outputs":{"model":"/x/model.obj"}}
        """
        let st = try CaptureSession.makeDecoder().decode(ServerStatus.self, from: Data(json.utf8))
        #expect(st.stats?["faces"] == 18150)
        #expect(st.stats?["camerasAligned"] == 96)
        #expect(st.stats?["masked"] == nil)      // il bool viene ignorato, non fa fallire tutto
        #expect(st.outputs?["model"] == "/x/model.obj")
    }

    @Test func destinationsAndExportRequests() {
        let client = ServerClient(endpoint: endpoint)
        #expect(client.destinationsRequest().url?.path == "/api/destinations")
        #expect(client.exportRequest(sessionID: sid).url?.path.hasSuffix("/export.zip") == true)
    }
}

@Suite struct ScaleBarTests {
    @Test func scaleBarRoundTripsAndDefaultsNil() throws {
        var s = CaptureSession(name: "x", createdAt: Date(timeIntervalSince1970: 1_787_928_612), preset: .medium)
        #expect(s.scaleBar == nil)
        s.scaleBar = ScaleBar(a: NormalizedPoint(x: 0.2, y: 0.8), b: NormalizedPoint(x: 0.7, y: 0.82),
                              photo: "IMG_0010.jpg", lengthMM: 130)
        let back = try CaptureSession.makeDecoder().decode(
            CaptureSession.self, from: CaptureSession.makeEncoder().encode(s))
        #expect(back == s && back.scaleBar?.lengthMM == 130)
    }

    @Test func createBodyCarriesScaleBarAndTargets() throws {
        var s = CaptureSession(id: UUID(), name: "x", preset: .medium)
        s.scaleBar = ScaleBar(a: NormalizedPoint(x: 0.1, y: 0.1), b: NormalizedPoint(x: 0.9, y: 0.1),
                              photo: "IMG_0001.jpg", lengthMM: 100)
        s.targetDistanceMM = 250
        let client = ServerClient(endpoint: ServerEndpoint(host: "1.2.3.4", port: 1))
        let body = try JSONSerialization.jsonObject(
            with: try client.createSessionRequest(s, device: "d").httpBody!) as? [String: Any]
        let bar = body?["scaleBar"] as? [String: Any]
        #expect(bar?["lengthMM"] as? Double == 100)
        #expect((bar?["a"] as? [String: Any])?["x"] as? Double == 0.1)
        #expect(body?["targetDistanceMM"] as? Double == 250)
    }

    @Test func finishRequestCanUpdateScale() throws {
        let client = ServerClient(endpoint: ServerEndpoint(host: "1.2.3.4", port: 1))
        let bar = ScaleBar(a: NormalizedPoint(x: 0, y: 0), b: NormalizedPoint(x: 1, y: 0),
                           photo: "IMG_0002.jpg", lengthMM: 50)
        let request = try client.finishRequest(sessionID: UUID(), expectedPhotoCount: 3,
                                               scaleBar: bar, targetDistanceMM: nil)
        let body = try JSONSerialization.jsonObject(with: request.httpBody!) as? [String: Any]
        #expect((body?["scaleBar"] as? [String: Any])?["photo"] as? String == "IMG_0002.jpg")
        #expect(body?["expectedPhotoCount"] as? Int == 3)
    }

    @Test func statusDecodesScaleInfo() throws {
        let json = #"{"id":"X","status":"done","progress":100,"photoCount":1,"photos":{},"scale":{"method":"tap","lengthMM":130,"factor":0.0042}}"#
        let st = try CaptureSession.makeDecoder().decode(ServerStatus.self, from: Data(json.utf8))
        #expect(st.scale?.method == "tap" && st.scale?.lengthMM == 130)
    }
}

@Suite struct MergeClientTests {
    @Test func mergeRequestBody() throws {
        let client = ServerClient(endpoint: ServerEndpoint(host: "1.2.3.4", port: 1))
        let a = UUID(), b = UUID()
        let request = try client.mergeRequest(sessions: [a, b], method: "masked", name: "Vaso unito", preset: .high)
        #expect(request.url?.path == "/api/merge")
        #expect(request.httpMethod == "POST")
        let body = try JSONSerialization.jsonObject(with: request.httpBody!) as? [String: Any]
        #expect((body?["sessions"] as? [String])?.count == 2)
        #expect(body?["method"] as? String == "masked")
        #expect(body?["name"] as? String == "Vaso unito")
        #expect(body?["preset"] as? String == "high")
    }

    @Test func statusDecodesMergeInfo() throws {
        let json = #"{"id":"X","status":"queued","progress":0,"photoCount":4,"photos":{},"merge":{"method":"masked","groups":{"a":"S1","b":"S2"}}}"#
        let st = try CaptureSession.makeDecoder().decode(ServerStatus.self, from: Data(json.utf8))
        #expect(st.merge?.method == "masked")
        #expect(st.merge?.groups["a"] == "S1")
    }
}
