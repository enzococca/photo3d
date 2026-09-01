import Foundation
import Testing
@testable import Photo3DCore

final class MockTransport: HTTPTransport, @unchecked Sendable {
    var requests: [URLRequest] = []
    var uploadedFiles: [URL] = []
    var responses: [(Int, String)] = []

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        requests.append(request)
        return next(for: request)
    }

    func upload(_ request: URLRequest, fromFile fileURL: URL) async throws -> (Data, HTTPURLResponse) {
        requests.append(request)
        uploadedFiles.append(fileURL)
        return next(for: request)
    }

    private func next(for request: URLRequest) -> (Data, HTTPURLResponse) {
        let (code, body) = responses.isEmpty ? (200, "{}") : responses.removeFirst()
        let http = HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: nil)!
        return (Data(body.utf8), http)
    }
}

@Suite struct ServerClientTests {
    let endpoint = ServerEndpoint(name: "Mac", host: "172.16.13.84", port: 8765)
    let sessionID = UUID(uuidString: "0F1B2C3D-0000-4000-8000-000000000001")!

    func makeClient(_ transport: MockTransport = MockTransport()) -> (ServerClient, MockTransport) {
        (ServerClient(endpoint: endpoint, transport: transport), transport)
    }

    @Test func requestBuilders() throws {
        let (client, _) = makeClient()
        let health = client.healthRequest()
        #expect(health.httpMethod == "GET")
        #expect(health.url?.absoluteString == "http://172.16.13.84:8765/api/health")

        let status = client.statusRequest(sessionID: sessionID)
        #expect(status.url?.absoluteString == "http://172.16.13.84:8765/api/sessions/0F1B2C3D-0000-4000-8000-000000000001")

        let upload = client.uploadPhotoRequest(sessionID: sessionID, filename: "IMG_0001.jpg")
        #expect(upload.httpMethod == "PUT")
        #expect(upload.url?.path == "/api/sessions/0F1B2C3D-0000-4000-8000-000000000001/photos/IMG_0001.jpg")
        #expect(upload.value(forHTTPHeaderField: "Content-Type") == "image/jpeg")

        let finish = try client.finishRequest(sessionID: sessionID, expectedPhotoCount: 12)
        #expect(finish.httpMethod == "POST")
        #expect(finish.url?.path.hasSuffix("/finish") == true)
        let finishBody = try JSONSerialization.jsonObject(with: finish.httpBody!) as? [String: Int]
        #expect(finishBody == ["expectedPhotoCount": 12])
    }

    @Test func createSessionRequestBody() throws {
        let (client, _) = makeClient()
        let session = CaptureSession(id: sessionID, name: "Vaso", createdAt: Date(timeIntervalSince1970: 1_787_928_612), preset: .high)
        let request = try client.createSessionRequest(session, device: "iPhone 17 Pro")
        #expect(request.httpMethod == "POST")
        #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
        let body = try JSONSerialization.jsonObject(with: request.httpBody!) as? [String: Any]
        #expect(body?["id"] as? String == "0F1B2C3D-0000-4000-8000-000000000001")
        #expect(body?["name"] as? String == "Vaso")
        #expect(body?["createdAt"] as? String == "2026-08-28T14:50:12Z")
        #expect(body?["preset"] as? String == "high")
        #expect(body?["device"] as? String == "iPhone 17 Pro")
        #expect(body?["useMasks"] as? Bool == true)
    }

    @Test func backgroundFinishBuildersHaveNoBody() throws {
        let (client, _) = makeClient()
        let request = client.finishRequestWithoutBody(sessionID: sessionID)
        #expect(request.httpMethod == "POST")
        #expect(request.httpBody == nil)
        #expect(request.url?.path.hasSuffix("/finish") == true)
        #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
        let body = try JSONSerialization.jsonObject(with: try ServerClient.finishBody(expectedPhotoCount: 7)) as? [String: Int]
        #expect(body == ["expectedPhotoCount": 7])
    }

    @Test func finishOutcomeInterpretsStatusCodes() {
        #expect((try? ServerClient.finishOutcome(statusCode: 200, body: Data("{}".utf8)).get()) != nil)
        let mismatch = ServerClient.finishOutcome(statusCode: 409, body: Data(#"{"detail":{"expected":3,"received":2}}"#.utf8))
        if case .failure(let error) = mismatch { #expect(error == .photoCountMismatch(expected: 3, received: 2)) } else { Issue.record("atteso errore") }
        let other = ServerClient.finishOutcome(statusCode: 404, body: Data(#"{"detail":"Sessione sconosciuta"}"#.utf8))
        if case .failure(let error) = other { #expect(error == .httpStatus(404, "Sessione sconosciuta")) } else { Issue.record("atteso errore") }
    }

    @Test func healthDecodes() async throws {
        let (client, transport) = makeClient()
        transport.responses = [(200, #"{"name":"MacBook","version":"0.1.0","root":"/Volumes/SSD/Photo3D","metashapeAvailable":true,"freeBytes":123,"openAvailable":false,"openDownloadMB":220}"#)]
        let health = try await client.health()
        #expect(health.name == "MacBook" && health.metashapeAvailable && health.root == "/Volumes/SSD/Photo3D")
        #expect(health.openAvailable == false && health.openDownloadMB == 220)
    }

    @Test func uploadPhotoSendsFileAndDecodesRecord() async throws {
        let (client, transport) = makeClient()
        transport.responses = [(200, #"{"filename":"IMG_0001.jpg","byteCount":5}"#)]
        let file = URL(fileURLWithPath: "/tmp/IMG_0001.jpg")
        let record = try await client.uploadPhoto(sessionID: sessionID, filename: "IMG_0001.jpg", fileURL: file)
        #expect(record == PhotoRecord(filename: "IMG_0001.jpg", byteCount: 5))
        #expect(transport.uploadedFiles == [file])
    }

    @Test func httpErrorsCarryDetail() async {
        let (client, transport) = makeClient()
        transport.responses = [(507, #"{"detail":"Spazio su disco insufficiente"}"#)]
        await #expect(throws: ServerClientError.httpStatus(507, "Spazio su disco insufficiente")) {
            _ = try await client.createSession(CaptureSession(name: "x", preset: .medium), device: "d")
        }
    }

    @Test func createSession409IsEngineNotInstalled() async {
        let (client, transport) = makeClient()
        transport.responses = [(409, #"{"detail":"Motore open non installato sul server"}"#)]
        var session = CaptureSession(name: "x", preset: .medium)
        session.engine = "open"
        await #expect(throws: ServerClientError.engineNotInstalled("Motore open non installato sul server")) {
            _ = try await client.createSession(session, device: "d")
        }
    }

    @Test func installOpenEngineRequestAndDecoding() async throws {
        let (client, transport) = makeClient()
        let install = client.installOpenEngineRequest()
        #expect(install.httpMethod == "POST")
        #expect(install.url?.path == "/api/engines/open/install")
        let status = client.installOpenEngineStatusRequest()
        #expect(status.httpMethod == "GET")

        transport.responses = [(202, #"{"stato":"in corso","messaggio":"","percentuale":0,"righe":[]}"#)]
        let avvio = try await client.installOpenEngine()
        #expect(avvio.stato == "in corso")

        transport.responses = [(200, #"{"stato":"fatto","messaggio":"","percentuale":100,"righe":["ok"]}"#)]
        let stato = try await client.installOpenEngineStatus()
        #expect(stato.stato == "fatto" && stato.percentuale == 100)
    }

    @Test func finishMismatchIsTypedError() async {
        let (client, transport) = makeClient()
        transport.responses = [(409, #"{"detail":{"expected":3,"received":2}}"#)]
        await #expect(throws: ServerClientError.photoCountMismatch(expected: 3, received: 2)) {
            _ = try await client.finish(sessionID: sessionID, expectedPhotoCount: 3)
        }
    }

    @Test func finishDecodesStatus() async throws {
        let (client, transport) = makeClient()
        transport.responses = [(200, #"{"id":"X","name":"Vaso","status":"queued","progress":0,"photoCount":3,"photos":{}}"#)]
        let status = try await client.finish(sessionID: sessionID, expectedPhotoCount: 3)
        #expect(status.status == .queued)
    }
}
