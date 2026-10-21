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

    @Test func flightPlanRequests() async throws {
        let transport = MockTransport()
        transport.responses = [
            (200, #"[{"id":"tell-tuqan","nome":"Tell Tuqan","salvato":"2026-09-07T10:00:00Z","blocchi":2,"blocchiTotali":3,"scatti":812,"minuti":61.5,"batterie":3.4}]"#),
            (200, #"{"nome":"Tell Tuqan","camera":"mini4pro","blocchi":[]}"#),
            (200, #"[{"chiave":"0-1","blocco":0,"nome":"tell-tuqan-1-a-nadirale-tratta1.kmz","numero":1,"totale":2,"punti":18,"scatti":320,"minuti":17.2,"decollo":[35.82,36.95],"byte":9000}]"#),
        ]
        let (client, _) = makeClient(transport)
        let plans = try await client.flightPlans()
        #expect(plans.count == 1 && plans[0].id == "tell-tuqan" && plans[0].scatti == 812 && plans[0].blocchi == 2)
        #expect(transport.requests[0].url?.path == "/api/piani" && transport.requests[0].httpMethod == "GET")

        let json = try await client.flightPlan(id: "tell-tuqan")
        #expect(String(decoding: json, as: UTF8.self).contains("mini4pro"))
        #expect(transport.requests[1].url?.path == "/api/piani/tell-tuqan")

        let legs = try await client.flightLegs(plan: json)
        #expect(legs.count == 1 && legs[0].id == "0-1" && legs[0].punti == 18 && legs[0].decollo == [35.82, 36.95])
        #expect(transport.requests[2].httpMethod == "POST" && transport.requests[2].httpBody == json)
        #expect(transport.requests[2].value(forHTTPHeaderField: "Content-Type") == "application/json")

        let zip = client.flightExportRequest(format: .litchi, plan: json)
        #expect(zip.url?.absoluteString == "http://172.16.13.84:8765/api/piano/esporta/litchi")
        let single = client.flightExportRequest(format: .mavlink, plan: json, leg: 2)
        #expect(single.url?.absoluteString == "http://172.16.13.84:8765/api/piano/esporta/mavlink?tratta=2")
        #expect(single.httpBody == json && FlightPlanFormat.mavlink.fileExtension == "mavlink")
        let resumed = client.flightExportRequest(format: .mavlink, plan: json, leg: 2, from: 7)
        #expect(resumed.url?.absoluteString == "http://172.16.13.84:8765/api/piano/esporta/mavlink?tratta=2&da=7")

        let http = HTTPURLResponse(url: single.url!, statusCode: 200, httpVersion: nil,
                                   headerFields: ["Content-Disposition": #"attachment; filename="tell-tuqan-tratta1.mavlink""#])!
        #expect(ServerClient.filename(from: http) == "tell-tuqan-tratta1.mavlink")
        #expect(ServerClient.filename(from: HTTPURLResponse(url: single.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!) == nil)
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

    @Test func ppgEngineInstallAndHealth() async throws {
        let (client, transport) = makeClient()
        #expect(client.installEngineRequest("ppg").url?.path == "/api/engines/ppg/install")
        #expect(client.installEngineStatusRequest("ppg").httpMethod == "GET")
        transport.responses = [(200, #"{"name":"M","version":"1","root":"/r","openAvailable":false,"openDownloadMB":220,"ppgAvailable":true,"ppgDownloadMB":400}"#)]
        let health = try await client.health()
        #expect(health.ppgAvailable && health.downloadMB(engine: "ppg") == 400 && health.downloadMB(engine: "open") == 220)
        // un server vecchio non manda le chiavi del motore ppg
        transport.responses = [(200, #"{"name":"M","version":"1","root":"/r"}"#)]
        let vecchio = try await client.health()
        #expect(vecchio.ppgAvailable == false && vecchio.ppgDownloadMB == 0)
    }

    @Test func createSession409ForPpgIsEngineNotInstalled() async {
        let (client, transport) = makeClient()
        transport.responses = [(409, #"{"detail":"Motore ppg non installato sul server"}"#)]
        var session = CaptureSession(name: "x", preset: .medium)
        session.engine = "ppg"
        await #expect(throws: ServerClientError.engineNotInstalled("Motore ppg non installato sul server")) {
            _ = try await client.createSession(session, device: "d")
        }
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
