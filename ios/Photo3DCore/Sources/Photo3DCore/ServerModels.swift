import Foundation

public enum ServerSessionStatus: String, Codable, Sendable {
    case created, uploading, queued, processing, done, failed

    public var label: String {
        switch self {
        case .created: "Creata sul Mac"
        case .uploading: "In ricezione"
        case .queued: "In coda"
        case .processing: "In elaborazione"
        case .done: "Completata"
        case .failed: "Errore"
        }
    }

    public var isBusy: Bool { self == .queued || self == .processing }
}

/// Risposta di `GET /api/sessions/{id}` (campi extra ignorati).
public struct ServerStatus: Codable, Sendable, Equatable {
    public var id: String
    public var name: String
    public var status: ServerSessionStatus
    public var stage: String?
    public var progress: Double
    public var photoCount: Int
    public var photos: [String: Int]
    public var error: String?
    public var outputs: [String: String]?
    public var stats: [String: Int]?
    public var directory: String?
    public var pointCloud: String?
    public var masksCovered: Double?
    public var maskCoverage: [String: Double]?
    public var maskFailed: [String]?

    public init(
        id: String, name: String, status: ServerSessionStatus, stage: String? = nil, progress: Double = 0,
        photoCount: Int = 0, photos: [String: Int] = [:], error: String? = nil,
        outputs: [String: String]? = nil, stats: [String: Int]? = nil, directory: String? = nil,
        pointCloud: String? = nil, masksCovered: Double? = nil,
        maskCoverage: [String: Double]? = nil, maskFailed: [String]? = nil
    ) {
        self.id = id
        self.name = name
        self.status = status
        self.stage = stage
        self.progress = progress
        self.photoCount = photoCount
        self.photos = photos
        self.error = error
        self.outputs = outputs
        self.stats = stats
        self.directory = directory
        self.pointCloud = pointCloud
        self.masksCovered = masksCovered
        self.maskCoverage = maskCoverage
        self.maskFailed = maskFailed
    }
}

/// Risposta di `GET /api/health`.
public struct ServerHealth: Codable, Sendable, Equatable {
    public var name: String
    public var version: String
    public var root: String
    public var metashapeAvailable: Bool
    public var masksAvailable: Bool
    public var freeBytes: Int

    enum CodingKeys: String, CodingKey {
        case name, version, root, metashapeAvailable, masksAvailable, freeBytes
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name)
        version = try c.decode(String.self, forKey: .version)
        root = try c.decode(String.self, forKey: .root)
        metashapeAvailable = try c.decodeIfPresent(Bool.self, forKey: .metashapeAvailable) ?? false
        masksAvailable = try c.decodeIfPresent(Bool.self, forKey: .masksAvailable) ?? false
        freeBytes = try c.decodeIfPresent(Int.self, forKey: .freeBytes) ?? 0
    }
}

/// Destinazione di salvataggio offerta dal server (`GET /api/destinations`).
public struct Destination: Codable, Hashable, Sendable, Identifiable {
    public var path: String
    public var label: String
    public var kind: String
    public var freeBytes: Int
    public var writable: Bool
    public var id: String { path }
}

public struct ServerEndpoint: Codable, Hashable, Sendable {
    public var name: String?
    public var host: String
    public var port: Int

    public init(name: String? = nil, host: String, port: Int) {
        self.name = name
        self.host = host
        self.port = port
    }

    public var baseURL: URL {
        let h = host.contains(":") && !host.hasPrefix("[") ? "[\(host)]" : host
        return URL(string: "http://\(h):\(port)")!
    }

    public var displayName: String { name ?? "\(host):\(port)" }
}
