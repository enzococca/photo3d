import Foundation

public protocol HTTPTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
    func upload(_ request: URLRequest, fromFile fileURL: URL) async throws -> (Data, HTTPURLResponse)
}

public struct URLSessionTransport: HTTPTransport {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw ServerClientError.invalidResponse }
        return (data, http)
    }

    public func upload(_ request: URLRequest, fromFile fileURL: URL) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.upload(for: request, fromFile: fileURL)
        guard let http = response as? HTTPURLResponse else { throw ServerClientError.invalidResponse }
        return (data, http)
    }
}

public enum ServerClientError: Error, Equatable, LocalizedError, Sendable {
    case invalidResponse
    case httpStatus(Int, String)
    case photoCountMismatch(expected: Int, received: Int)
    /// 409 dalla creazione sessione: il motore "open" non è ancora installato sul server.
    case engineNotInstalled(String)

    public var errorDescription: String? {
        switch self {
        case .invalidResponse:
            "Risposta non valida dal server"
        case .httpStatus(let code, let detail):
            "Errore HTTP \(code): \(detail)"
        case .photoCountMismatch(let expected, let received):
            "Il Mac ha ricevuto \(received) foto su \(expected)"
        case .engineNotInstalled(let detail):
            detail
        }
    }
}

/// Client dell'API di photo3d-server. I builder di richiesta sono puri e testabili.
public struct ServerClient: Sendable {
    public let endpoint: ServerEndpoint
    private let transport: any HTTPTransport

    public init(endpoint: ServerEndpoint, transport: any HTTPTransport = URLSessionTransport()) {
        self.endpoint = endpoint
        self.transport = transport
    }

    // MARK: - Request builders

    public func healthRequest() -> URLRequest {
        request("GET", "/api/health")
    }

    public func sessionsRequest() -> URLRequest {
        request("GET", "/api/sessions")
    }

    public func statusRequest(sessionID: UUID) -> URLRequest {
        request("GET", "/api/sessions/\(sessionID.uuidString)")
    }

    /// Fusione di più sessioni già sul Mac in una nuova ricostruzione unica.
    public func mergeRequest(sessions: [UUID], method: String, name: String, preset: ProcessingPreset) throws -> URLRequest {
        var r = request("POST", "/api/merge")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try JSONSerialization.data(withJSONObject: [
            "sessions": sessions.map(\.uuidString),
            "method": method,
            "name": name,
            "preset": preset.rawValue,
        ])
        return r
    }

    public func merge(sessions: [UUID], method: String, name: String, preset: ProcessingPreset) async throws -> ServerStatus {
        try Self.decode(try await transport.send(try mergeRequest(sessions: sessions, method: method, name: name, preset: preset)))
    }

    public func destinationsRequest() -> URLRequest {
        request("GET", "/api/destinations")
    }

    /// Anteprima della maschera di una foto (`IMG_0001.jpg` -> `IMG_0001.png`).
    public func maskPreviewRequest(sessionID: UUID, photoFilename: String) -> URLRequest {
        let stem = photoFilename.split(separator: ".").dropLast().joined(separator: ".")
        return request("GET", "/api/sessions/\(sessionID.uuidString)/masks/\(stem).png")
    }

    /// Un singolo file del modello (`model.obj`, `model.mtl`, `model.jpg`).
    public func modelFileRequest(sessionID: UUID, filename: String) -> URLRequest {
        var r = request("GET", "/api/sessions/\(sessionID.uuidString)/model/\(filename)")
        r.timeoutInterval = 300
        return r
    }

    /// La nuvola di punti colorata (PLY), qualunque motore l'abbia scritta.
    public func pointCloudRequest(sessionID: UUID) -> URLRequest {
        var r = request("GET", "/api/sessions/\(sessionID.uuidString)/pointcloud.ply")
        r.timeoutInterval = 300
        return r
    }

    public func exportRequest(sessionID: UUID) -> URLRequest {
        var r = request("GET", "/api/sessions/\(sessionID.uuidString)/export.zip")
        r.timeoutInterval = 120
        return r
    }

    public func createSessionRequest(_ session: CaptureSession, device: String) throws -> URLRequest {
        var r = request("POST", "/api/sessions")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let body = CreateSessionBody(
            id: session.id.uuidString, name: session.name, createdAt: session.createdAt,
            preset: session.preset, device: device, useMasks: session.useMasks,
            objectPoint: session.objectPoint, objectPhoto: session.objectPhoto,
            destination: session.destination,
            subfolder: session.subfolder, scaleBar: session.scaleBar,
            targetDistanceMM: session.targetDistanceMM,
            autoRuler: session.autoRuler, rulerLengthMM: session.rulerLengthMM,
            engine: session.engine
        )
        r.httpBody = try CaptureSession.makeEncoder().encode(body)
        return r
    }

    /// Avvia l'installazione del motore gratuito sul server (scarica + prepara COLMAP/OpenMVS).
    public func installOpenEngineRequest() -> URLRequest {
        installEngineRequest("open")
    }

    public func installOpenEngineStatusRequest() -> URLRequest {
        installEngineStatusRequest("open")
    }

    /// Avvia l'installazione di un motore sul server: "open" o "ppg" (PyArchInit Photogrammetry).
    public func installEngineRequest(_ engine: String) -> URLRequest {
        var r = request("POST", "/api/engines/\(engine)/install")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = Data(#"{"soloScarica": false}"#.utf8)
        return r
    }

    public func installEngineStatusRequest(_ engine: String) -> URLRequest {
        request("GET", "/api/engines/\(engine)/install")
    }

    public func gcpPointsRequest(sessionID: UUID, body: GCPPoints) throws -> URLRequest {
        var r = request("PUT", "/api/sessions/\(sessionID.uuidString)/gcp-points")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try JSONEncoder().encode(body)
        return r
    }

    public func gcpPointsGetRequest(sessionID: UUID) -> URLRequest {
        request("GET", "/api/sessions/\(sessionID.uuidString)/gcp-points")
    }

    public func gcpRequest(sessionID: UUID, text: String) -> URLRequest {
        var r = request("PUT", "/api/sessions/\(sessionID.uuidString)/gcp")
        r.setValue("text/plain", forHTTPHeaderField: "Content-Type")
        r.httpBody = Data(text.utf8)
        return r
    }

    public func gcpGetRequest(sessionID: UUID) -> URLRequest {
        request("GET", "/api/sessions/\(sessionID.uuidString)/gcp")
    }

    public func uploadPhotoRequest(sessionID: UUID, filename: String) -> URLRequest {
        var r = request("PUT", "/api/sessions/\(sessionID.uuidString)/photos/\(filename)")
        r.setValue("image/jpeg", forHTTPHeaderField: "Content-Type")
        r.timeoutInterval = 120
        return r
    }

    public func finishRequest(
        sessionID: UUID,
        expectedPhotoCount: Int,
        scaleBar: ScaleBar? = nil,
        targetDistanceMM: Double? = nil,
        autoRuler: Bool? = nil,
        rulerLengthMM: Double? = nil,
        engine: String? = nil
    ) throws -> URLRequest {
        var r = request("POST", "/api/sessions/\(sessionID.uuidString)/finish")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try CaptureSession.makeEncoder().encode(
            FinishBody(expectedPhotoCount: expectedPhotoCount, scaleBar: scaleBar,
                       targetDistanceMM: targetDistanceMM, autoRuler: autoRuler,
                       rulerLengthMM: rulerLengthMM, engine: engine))
        return r
    }

    /// Per una URLSession in background: la richiesta non può avere `httpBody`,
    /// il corpo (`finishBody`) va scritto su file e passato a `uploadTask(with:fromFile:)`.
    public func finishRequestWithoutBody(sessionID: UUID) -> URLRequest {
        var r = request("POST", "/api/sessions/\(sessionID.uuidString)/finish")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        return r
    }

    public static func finishBody(expectedPhotoCount: Int) throws -> Data {
        try JSONEncoder().encode(["expectedPhotoCount": expectedPhotoCount])
    }

    /// Interpreta la risposta di /finish ricevuta da un task in background.
    public static func finishOutcome(statusCode: Int, body: Data) -> Result<Void, ServerClientError> {
        if statusCode == 409, let envelope = try? JSONDecoder().decode(MismatchEnvelope.self, from: body) {
            return .failure(.photoCountMismatch(expected: envelope.detail.expected, received: envelope.detail.received))
        }
        guard (200..<300).contains(statusCode) else {
            return .failure(.httpStatus(statusCode, detail(from: body)))
        }
        return .success(())
    }

    /// Token del server (tunnel HTTPS): impostato una volta dalle Impostazioni,
    /// viaggia su ogni richiesta, comprese quelle in background.
    nonisolated(unsafe) public static var defaultToken: String?

    private func request(_ method: String, _ path: String) -> URLRequest {
        var r = URLRequest(url: endpoint.baseURL.appending(path: path))
        r.httpMethod = method
        r.timeoutInterval = 15
        if let token = Self.defaultToken, !token.isEmpty {
            r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        return r
    }

    // MARK: - Calls

    public func health() async throws -> ServerHealth {
        try Self.decode(try await transport.send(healthRequest()))
    }

    public func createSession(_ session: CaptureSession, device: String) async throws -> ServerStatus {
        let (data, http) = try await transport.send(try createSessionRequest(session, device: device))
        // L'unico 409 di POST /api/sessions è "motore open non installato": inconfondibile.
        if http.statusCode == 409 {
            throw ServerClientError.engineNotInstalled(Self.detail(from: data))
        }
        return try Self.decode((data, http))
    }

    /// Avvia l'installazione del motore gratuito e restituisce lo stato iniziale (202).
    public func installOpenEngine() async throws -> EngineInstallStatus {
        try Self.decode(try await transport.send(installOpenEngineRequest()))
    }

    /// Avanzamento dell'installazione in corso (o l'ultimo stato conosciuto).
    public func installOpenEngineStatus() async throws -> EngineInstallStatus {
        try Self.decode(try await transport.send(installOpenEngineStatusRequest()))
    }

    public func installEngine(_ engine: String) async throws -> EngineInstallStatus {
        try Self.decode(try await transport.send(installEngineRequest(engine)))
    }

    public func installEngineStatus(_ engine: String) async throws -> EngineInstallStatus {
        try Self.decode(try await transport.send(installEngineStatusRequest(engine)))
    }

    public func sessions() async throws -> [ServerStatus] {
        try Self.decode(try await transport.send(sessionsRequest()))
    }

    public func status(sessionID: UUID) async throws -> ServerStatus {
        try Self.decode(try await transport.send(statusRequest(sessionID: sessionID)))
    }

    public func destinations() async throws -> [Destination] {
        try Self.decode(try await transport.send(destinationsRequest()))
    }

    public func uploadPhoto(sessionID: UUID, filename: String, fileURL: URL) async throws -> PhotoRecord {
        let request = uploadPhotoRequest(sessionID: sessionID, filename: filename)
        return try Self.decode(try await transport.upload(request, fromFile: fileURL))
    }

    public func finish(
        sessionID: UUID,
        expectedPhotoCount: Int,
        scaleBar: ScaleBar? = nil,
        targetDistanceMM: Double? = nil,
        autoRuler: Bool? = nil,
        rulerLengthMM: Double? = nil, engine: String? = nil
    ) async throws -> ServerStatus {
        let (data, http) = try await transport.send(try finishRequest(
            sessionID: sessionID, expectedPhotoCount: expectedPhotoCount,
            scaleBar: scaleBar, targetDistanceMM: targetDistanceMM,
            autoRuler: autoRuler, rulerLengthMM: rulerLengthMM, engine: engine))
        if http.statusCode == 409, let envelope = try? JSONDecoder().decode(MismatchEnvelope.self, from: data) {
            throw ServerClientError.photoCountMismatch(expected: envelope.detail.expected, received: envelope.detail.received)
        }
        // il finish ha TRE cause di 409: conteggio foto (sopra), "già in elaborazione"
        // (resta un errore generico) e motore open mancante — che qui diventa lo stesso
        // errore tipizzato della creazione, così la vista propone l'installazione
        if http.statusCode == 409 {
            let dettaglio = Self.detail(from: data)
            if dettaglio.localizedCaseInsensitiveContains("non installato") {
                throw ServerClientError.engineNotInstalled(dettaglio)
            }
        }
        return try Self.decode((data, http))
    }

    // MARK: - Il piano di volo del drone

    public func flightPlansRequest() -> URLRequest { request("GET", "/api/piani") }

    public func flightPlanRequest(id: String) -> URLRequest { request("GET", "/api/piani/\(id)") }

    public func flightLegsRequest(plan: Data) -> URLRequest {
        var r = request("POST", "/api/piano/dji-fly/tratte")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = plan
        return r
    }

    /// Il file del piano nel formato chiesto: lo zip di tutte le tratte, o la sola tratta `leg`
    /// (posizione nell'ordine di volo, da 0) come file nudo, che è quello che si condivide con
    /// FreeFlight 7 o si copia in DJI Fly.
    public func flightExportRequest(format: FlightPlanFormat, plan: Data, leg: Int? = nil, from: Int? = nil) -> URLRequest {
        var r = request("POST", "/api/piano/esporta/\(format.rawValue)")
        if let leg, let url = r.url, var comps = URLComponents(url: url, resolvingAgainstBaseURL: false) {
            var items = [URLQueryItem(name: "tratta", value: String(leg))]
            if let from { items.append(URLQueryItem(name: "da", value: String(from))) }   // la ripresa: dal waypoint raggiunto
            comps.queryItems = items
            r.url = comps.url
        }
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = plan
        r.timeoutInterval = 60
        return r
    }

    public func flightPlans() async throws -> [FlightPlanSummary] {
        try Self.decode(try await transport.send(flightPlansRequest()))
    }

    /// Il piano com'è salvato sul server, JSON grezzo: l'app non lo interpreta, lo rimanda al
    /// server per farsi dare tratte e file.
    public func flightPlan(id: String) async throws -> Data {
        let (data, http) = try await transport.send(flightPlanRequest(id: id))
        guard (200..<300).contains(http.statusCode) else {
            throw ServerClientError.httpStatus(http.statusCode, Self.detail(from: data))
        }
        return data
    }

    public func flightLegs(plan: Data) async throws -> [FlightLeg] {
        try Self.decode(try await transport.send(flightLegsRequest(plan: plan)))
    }

    public func flightExport(format: FlightPlanFormat, plan: Data, leg: Int? = nil, from: Int? = nil) async throws -> ExportedFile {
        let (data, http) = try await transport.send(flightExportRequest(format: format, plan: plan, leg: leg, from: from))
        guard (200..<300).contains(http.statusCode) else {
            throw ServerClientError.httpStatus(http.statusCode, Self.detail(from: data))
        }
        return ExportedFile(filename: Self.filename(from: http) ?? "piano.\(format.fileExtension)", data: data)
    }

    /// Il nome del file dal Content-Disposition (`attachment; filename="x.kmz"`).
    public static func filename(from http: HTTPURLResponse) -> String? {
        guard let header = http.value(forHTTPHeaderField: "Content-Disposition") else { return nil }
        guard let range = header.range(of: "filename=\"") else { return nil }
        let rest = header[range.upperBound...]
        guard let end = rest.firstIndex(of: "\"") else { return nil }
        let name = String(rest[..<end])
        return name.isEmpty ? nil : name
    }

    // MARK: - Helpers

    private static func decode<T: Decodable>(_ result: (Data, HTTPURLResponse)) throws -> T {
        let (data, http) = result
        guard (200..<300).contains(http.statusCode) else {
            throw ServerClientError.httpStatus(http.statusCode, detail(from: data))
        }
        return try CaptureSession.makeDecoder().decode(T.self, from: data)
    }

    public static func detail(from data: Data) -> String {
        if let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any], let detail = object["detail"] {
            return "\(detail)"
        }
        return String(decoding: data, as: UTF8.self)
    }
}

struct CreateSessionBody: Encodable {
    let id: String
    let name: String
    let createdAt: Date
    let preset: ProcessingPreset
    let device: String
    let useMasks: Bool
    let objectPoint: NormalizedPoint?
    let objectPhoto: String?
    let destination: String?
    let subfolder: String?
    let scaleBar: ScaleBar?
    let targetDistanceMM: Double?
    let autoRuler: Bool
    let rulerLengthMM: Double?
    let engine: String
}

struct FinishBody: Encodable {
    let expectedPhotoCount: Int
    let scaleBar: ScaleBar?
    let targetDistanceMM: Double?
    let autoRuler: Bool?
    let rulerLengthMM: Double?
    let engine: String?
}

struct MismatchEnvelope: Decodable {
    struct Detail: Decodable {
        let expected: Int
        let received: Int
    }
    let detail: Detail
}
