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

    @Test func gcpRequestIsPlainTextPut() {
        let client = ServerClient(endpoint: ServerEndpoint(host: "1.2.3.4", port: 1))
        let r = client.gcpRequest(sessionID: UUID(), text: "EPSG:32633\n1 2 3 4 5 a.jpg\n")
        #expect(r.httpMethod == "PUT")
        #expect(r.value(forHTTPHeaderField: "Content-Type") == "text/plain")
        #expect(r.url?.path.hasSuffix("/gcp") == true)
    }
}
