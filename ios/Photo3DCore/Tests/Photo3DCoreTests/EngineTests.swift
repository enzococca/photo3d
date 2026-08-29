import Foundation
import Testing
@testable import Photo3DCore

@Suite struct EngineTests {
    @Test func engineDefaultsToMetashapeForOldSessions() throws {
        let s = CaptureSession(name: "vecchia", preset: .medium)
        let back = try CaptureSession.makeDecoder().decode(
            CaptureSession.self, from: CaptureSession.makeEncoder().encode(s))
        #expect(back.engine == "metashape")
    }

    @Test func createBodyCarriesEngine() throws {
        let s = CaptureSession(name: "muro", preset: .medium, engine: "odm")
        let client = ServerClient(endpoint: ServerEndpoint(host: "1.2.3.4", port: 1))
        let body = try JSONSerialization.jsonObject(
            with: try client.createSessionRequest(s, device: "d").httpBody!) as? [String: Any]
        #expect(body?["engine"] as? String == "odm")
    }

    @Test func sessionsListDecodes() throws {
        let json = """
        [{"id": "0F1B2C3D-0000-4000-8000-000000000001", "name": "Muro nord", "status": "done",
          "progress": 100, "photoCount": 42, "photos": {}, "preset": "medium",
          "createdAt": "2026-08-29T06:00:00Z", "device": "iPad di enzo", "engine": "odm"}]
        """
        let rows = try JSONDecoder().decode([ServerStatus].self, from: Data(json.utf8))
        #expect(rows.count == 1 && rows[0].device == "iPad di enzo" && rows[0].preset == "medium")
    }

    @Test func tunnelURLAndTokenTravelOnRequests() {
        let tunnel = ServerEndpoint(host: "https://xyz.trycloudflare.com/", port: 443)
        #expect(tunnel.baseURL.absoluteString == "https://xyz.trycloudflare.com")
        ServerClient.defaultToken = "segreto"
        defer { ServerClient.defaultToken = nil }
        let r = ServerClient(endpoint: tunnel).statusRequest(sessionID: UUID())
        #expect(r.url?.scheme == "https")
        #expect(r.value(forHTTPHeaderField: "Authorization") == "Bearer segreto")
    }

    @Test func gcpRequestIsPlainTextPut() {
        let client = ServerClient(endpoint: ServerEndpoint(host: "1.2.3.4", port: 1))
        let r = client.gcpRequest(sessionID: UUID(), text: "EPSG:32633\n1 2 3 4 5 a.jpg\n")
        #expect(r.httpMethod == "PUT")
        #expect(r.value(forHTTPHeaderField: "Content-Type") == "text/plain")
        #expect(r.url?.path.hasSuffix("/gcp") == true)
    }
}
