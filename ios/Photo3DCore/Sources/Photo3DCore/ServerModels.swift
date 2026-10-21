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
    public var scale: ScaleInfo?
    public var merge: MergeInfo?
    public var engine: String?
    public var gcpLines: Int?
    public var preset: String?
    public var createdAt: String?
    public var device: String?

    enum CodingKeys: String, CodingKey {
        case id, name, status, stage, progress, photoCount, photos, error, outputs, stats,
             directory, pointCloud, masksCovered, maskCoverage, maskFailed, scale, merge, engine, gcpLines, preset, createdAt, device
    }

    /// Un numero che accetta anche ciò che numero non è (bool, testo) senza far fallire il resto:
    /// il server può aggiungere campi di altro tipo alle statistiche.
    struct LenientInt: Decodable {
        let value: Int?
        init(from decoder: Decoder) throws {
            let c = try decoder.singleValueContainer()
            if let i = try? c.decode(Int.self) { value = i }
            else if let d = try? c.decode(Double.self) { value = Int(d) }
            else { value = nil }
        }
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? ""
        status = try c.decode(ServerSessionStatus.self, forKey: .status)
        stage = try c.decodeIfPresent(String.self, forKey: .stage)
        progress = try c.decodeIfPresent(Double.self, forKey: .progress) ?? 0
        photoCount = try c.decodeIfPresent(Int.self, forKey: .photoCount) ?? 0
        photos = try c.decodeIfPresent([String: Int].self, forKey: .photos) ?? [:]
        error = try c.decodeIfPresent(String.self, forKey: .error)
        outputs = try c.decodeIfPresent([String: String].self, forKey: .outputs)
        let lenient = try c.decodeIfPresent([String: LenientInt].self, forKey: .stats)
        stats = lenient.map { dict in dict.compactMapValues(\.value) }
        directory = try c.decodeIfPresent(String.self, forKey: .directory)
        pointCloud = try c.decodeIfPresent(String.self, forKey: .pointCloud)
        masksCovered = try c.decodeIfPresent(Double.self, forKey: .masksCovered)
        maskCoverage = try c.decodeIfPresent([String: Double].self, forKey: .maskCoverage)
        maskFailed = try c.decodeIfPresent([String].self, forKey: .maskFailed)
        scale = try c.decodeIfPresent(ScaleInfo.self, forKey: .scale)
        merge = try c.decodeIfPresent(MergeInfo.self, forKey: .merge)
        engine = try c.decodeIfPresent(String.self, forKey: .engine)
        gcpLines = try c.decodeIfPresent(Int.self, forKey: .gcpLines)
        preset = try c.decodeIfPresent(String.self, forKey: .preset)
        createdAt = try c.decodeIfPresent(String.self, forKey: .createdAt)
        device = try c.decodeIfPresent(String.self, forKey: .device)
    }

    public init(
        id: String, name: String, status: ServerSessionStatus, stage: String? = nil, progress: Double = 0,
        photoCount: Int = 0, photos: [String: Int] = [:], error: String? = nil,
        outputs: [String: String]? = nil, stats: [String: Int]? = nil, directory: String? = nil,
        pointCloud: String? = nil, masksCovered: Double? = nil,
        maskCoverage: [String: Double]? = nil, maskFailed: [String]? = nil, scale: ScaleInfo? = nil,
        merge: MergeInfo? = nil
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
        self.scale = scale
        self.merge = merge
    }
}

/// Come è stata messa in scala la ricostruzione.
public struct ScaleInfo: Codable, Sendable, Equatable {
    public var method: String
    public var lengthMM: Double?
    public var factor: Double?
    public var residual: Double?
}

/// Informazioni di fusione di una sessione unita.
public struct MergeInfo: Codable, Sendable, Equatable {
    public var method: String
    public var groups: [String: String]
}

/// Risposta di `GET /api/health`.
public struct ServerHealth: Codable, Sendable, Equatable {
    public var name: String
    public var version: String
    public var root: String
    public var metashapeAvailable: Bool
    public var masksAvailable: Bool
    public var freeBytes: Int
    /// Il motore gratuito ("open") è già installato sul server.
    public var openAvailable: Bool
    /// Quanto pesa il download dell'installazione del motore gratuito, in MB.
    public var openDownloadMB: Int
    /// Il motore PyArchInit Photogrammetry ("ppg") è già sul server (installato o app in Applicazioni).
    public var ppgAvailable: Bool
    /// Quanto pesa il download del motore PyArchInit, in MB.
    public var ppgDownloadMB: Int

    enum CodingKeys: String, CodingKey {
        case name, version, root, metashapeAvailable, masksAvailable, freeBytes, openAvailable, openDownloadMB
        case ppgAvailable, ppgDownloadMB
    }

    /// I MB da scaricare per installare quel motore.
    public func downloadMB(engine: String) -> Int {
        engine == "ppg" ? ppgDownloadMB : openDownloadMB
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name)
        version = try c.decode(String.self, forKey: .version)
        root = try c.decode(String.self, forKey: .root)
        metashapeAvailable = try c.decodeIfPresent(Bool.self, forKey: .metashapeAvailable) ?? false
        masksAvailable = try c.decodeIfPresent(Bool.self, forKey: .masksAvailable) ?? false
        freeBytes = try c.decodeIfPresent(Int.self, forKey: .freeBytes) ?? 0
        openAvailable = try c.decodeIfPresent(Bool.self, forKey: .openAvailable) ?? false
        openDownloadMB = try c.decodeIfPresent(Int.self, forKey: .openDownloadMB) ?? 0
        ppgAvailable = try c.decodeIfPresent(Bool.self, forKey: .ppgAvailable) ?? false
        ppgDownloadMB = try c.decodeIfPresent(Int.self, forKey: .ppgDownloadMB) ?? 0
    }
}

/// Risposta di `POST /api/engines/open/install` (202) e `GET /api/engines/open/install`.
public struct EngineInstallStatus: Codable, Sendable, Equatable {
    public var stato: String
    public var messaggio: String
    public var percentuale: Double
    public var righe: [String]

    public init(stato: String, messaggio: String = "", percentuale: Double = 0, righe: [String] = []) {
        self.stato = stato
        self.messaggio = messaggio
        self.percentuale = percentuale
        self.righe = righe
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
        // host può essere un URL completo (tunnel HTTPS: "https://xyz.trycloudflare.com")
        if host.contains("://") {
            var pulito = host
            while pulito.hasSuffix("/") { pulito.removeLast() }
            if let url = URL(string: pulito) { return url }
        }
        let h = host.contains(":") && !host.hasPrefix("[") ? "[\(host)]" : host
        if let url = URL(string: "http://\(h):\(port)") { return url }
        // Host vuoto o malformato (primo avvio, campo non ancora compilato): un URL valido ma
        // irraggiungibile, così le richieste falliscono con un normale errore di rete gestito.
        // Il force-unwrap qui crashava l'app al lancio su iPadOS 26, che rifiuta "http://:8765"
        // dove i parser precedenti la accettavano.
        return URL(string: "http://127.0.0.1:0") ?? URL(fileURLWithPath: "/")
    }

    public var displayName: String { name ?? "\(host):\(port)" }
}


/// Un punto di controllo toccato su una foto (coordinate normalizzate sulla foto raddrizzata).
public struct GCPPoint: Codable, Sendable, Equatable, Identifiable {
    public var photo: String
    public var x: Double
    public var y: Double
    public var east: Double
    public var north: Double
    public var alt: Double
    public var id: String { "\(photo)-\(x)-\(y)" }

    public init(photo: String, x: Double, y: Double, east: Double, north: Double, alt: Double) {
        self.photo = photo
        self.x = x
        self.y = y
        self.east = east
        self.north = north
        self.alt = alt
    }
}

public struct GCPPoints: Codable, Sendable, Equatable {
    public var crs: String
    public var points: [GCPPoint]

    public init(crs: String = "EPSG:32633", points: [GCPPoint] = []) {
        self.crs = crs
        self.points = points
    }
}

// MARK: - Il piano di volo del drone (il pianificatore sul server)

/// Una voce dell'elenco dei piani salvati sul server (`GET /api/piani`).
public struct FlightPlanSummary: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var nome: String
    public var salvato: String?
    public var blocchi: Int?
    public var scatti: Int?
    public var minuti: Double?
    public var batterie: Double?

    public init(id: String, nome: String, salvato: String? = nil, blocchi: Int? = nil, scatti: Int? = nil,
                minuti: Double? = nil, batterie: Double? = nil) {
        self.id = id; self.nome = nome; self.salvato = salvato; self.blocchi = blocchi
        self.scatti = scatti; self.minuti = minuti; self.batterie = batterie
    }
}

/// Una tratta del piano nell'ordine di volo (`POST /api/piano/dji-fly/tratte`): la chiave
/// «blocco-numero» è la stessa del pianificatore, il nome è quello del file KMZ.
public struct FlightLeg: Codable, Hashable, Sendable, Identifiable {
    public var chiave: String
    public var nome: String
    public var numero: Int
    public var totale: Int
    public var blocco: Int
    public var punti: Int
    public var scatti: Int
    public var minuti: Double
    public var decollo: [Double]?
    public var id: String { chiave }
}

/// I formati in cui il server scrive una tratta: il KMZ di DJI Fly, il piano di QGroundControl
/// (ArduPilot e PX4), il MAVLink di Parrot (FreeFlight 7), il CSV di Litchi, la mappa della
/// tratta (JPEG); e la scheda del piano intero, in Excel o HTML.
public enum FlightPlanFormat: String, CaseIterable, Sendable {
    case kmz, plan, mavlink, litchi, immagini, xlsx, html

    public var fileExtension: String {
        switch self {
        case .kmz: "kmz"
        case .plan: "plan"
        case .mavlink: "mavlink"
        case .litchi: "csv"
        case .immagini: "jpg"
        case .xlsx: "xlsx"
        case .html: "html"
        }
    }

    /// La scheda (Excel o HTML) è del piano intero: non c'è un file per tratta.
    public var perLeg: Bool { self != .xlsx && self != .html }
}

/// Un file esportato dal server, col nome che il server gli ha dato.
public struct ExportedFile: Sendable {
    public var filename: String
    public var data: Data
    public init(filename: String, data: Data) { self.filename = filename; self.data = data }
}
