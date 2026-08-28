import Foundation

/// Qualità di elaborazione richiesta al server (stringhe identiche lato Python).
public enum ProcessingPreset: String, Codable, CaseIterable, Sendable, Identifiable {
    case preview, medium, high

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .preview: "Anteprima (veloce)"
        case .medium: "Media"
        case .high: "Alta (lenta)"
        }
    }
}

/// Stato della sessione sul dispositivo.
public enum LocalStatus: String, Codable, Sendable {
    case capturing, captured, uploading, uploaded

    public var label: String {
        switch self {
        case .capturing: "In scatto"
        case .captured: "Da inviare"
        case .uploading: "Invio in corso"
        case .uploaded: "Inviata al Mac"
        }
    }
}

/// Punto normalizzato in [0,1] nello spazio immagine raddrizzato EXIF (tocco sull'oggetto).
public struct NormalizedPoint: Codable, Hashable, Sendable {
    public var x: Double
    public var y: Double
    public init(x: Double, y: Double) {
        self.x = min(max(x, 0), 1)
        self.y = min(max(y, 0), 1)
    }
}

/// Barra di scala toccata dall'utente: due punti (spazio raddrizzato) su una foto + distanza reale.
public struct ScaleBar: Codable, Hashable, Sendable {
    public var a: NormalizedPoint
    public var b: NormalizedPoint
    public var photo: String
    public var lengthMM: Double
    public init(a: NormalizedPoint, b: NormalizedPoint, photo: String, lengthMM: Double) {
        self.a = a
        self.b = b
        self.photo = photo
        self.lengthMM = lengthMM
    }
}

public enum PhotoSource: String, Codable, Sendable {
    case camera, library
}

public struct PhotoRecord: Codable, Hashable, Sendable {
    public var filename: String
    public var byteCount: Int

    public init(filename: String, byteCount: Int) {
        self.filename = filename
        self.byteCount = byteCount
    }
}

public struct CaptureSession: Codable, Identifiable, Hashable, Sendable {
    public var id: UUID
    public var name: String
    public var createdAt: Date
    public var preset: ProcessingPreset
    public var photos: [PhotoRecord]
    public var localStatus: LocalStatus
    public var useMasks: Bool
    public var objectPoint: NormalizedPoint?
    /// Foto su cui l'utente ha toccato l'oggetto: è il riferimento per le maschere.
    public var objectPhoto: String?
    public var destination: String?
    public var subfolder: String?
    public var scaleBar: ScaleBar?
    public var targetDistanceMM: Double?
    public var autoRuler: Bool
    public var rulerLengthMM: Double?
    /// "metashape" (licenza, scala col tocco) oppure "odm" (gratuito, GCP per la topografia).
    public var engine: String

    public init(
        id: UUID = UUID(),
        name: String,
        createdAt: Date = Date(),
        preset: ProcessingPreset,
        photos: [PhotoRecord] = [],
        localStatus: LocalStatus = .capturing,
        useMasks: Bool = true,
        objectPoint: NormalizedPoint? = nil,
        objectPhoto: String? = nil,
        destination: String? = nil,
        subfolder: String? = nil,
        scaleBar: ScaleBar? = nil,
        targetDistanceMM: Double? = nil,
        autoRuler: Bool = false,
        rulerLengthMM: Double? = nil,
        engine: String = "metashape"
    ) {
        self.id = id
        self.name = name
        self.createdAt = createdAt
        self.preset = preset
        self.photos = photos
        self.localStatus = localStatus
        self.useMasks = useMasks
        self.objectPoint = objectPoint
        self.objectPhoto = objectPhoto
        self.destination = destination
        self.subfolder = subfolder
        self.scaleBar = scaleBar
        self.targetDistanceMM = targetDistanceMM
        self.autoRuler = autoRuler
        self.rulerLengthMM = rulerLengthMM
        self.engine = engine
    }

    // Decodifica tollerante: le sessioni salvate prima di v2 non hanno i campi nuovi.
    enum CodingKeys: String, CodingKey {
        case id, name, createdAt, preset, photos, localStatus, useMasks, objectPoint, objectPhoto, destination, subfolder, scaleBar, targetDistanceMM, autoRuler, rulerLengthMM, engine
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(UUID.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        createdAt = try c.decode(Date.self, forKey: .createdAt)
        preset = try c.decode(ProcessingPreset.self, forKey: .preset)
        photos = try c.decodeIfPresent([PhotoRecord].self, forKey: .photos) ?? []
        localStatus = try c.decodeIfPresent(LocalStatus.self, forKey: .localStatus) ?? .capturing
        useMasks = try c.decodeIfPresent(Bool.self, forKey: .useMasks) ?? true
        objectPoint = try c.decodeIfPresent(NormalizedPoint.self, forKey: .objectPoint)
        objectPhoto = try c.decodeIfPresent(String.self, forKey: .objectPhoto)
        destination = try c.decodeIfPresent(String.self, forKey: .destination)
        subfolder = try c.decodeIfPresent(String.self, forKey: .subfolder)
        scaleBar = try c.decodeIfPresent(ScaleBar.self, forKey: .scaleBar)
        targetDistanceMM = try c.decodeIfPresent(Double.self, forKey: .targetDistanceMM)
        autoRuler = try c.decodeIfPresent(Bool.self, forKey: .autoRuler) ?? false
        rulerLengthMM = try c.decodeIfPresent(Double.self, forKey: .rulerLengthMM)
        engine = try c.decodeIfPresent(String.self, forKey: .engine) ?? "metashape"
    }

    public var photoCount: Int { photos.count }

    /// `IMG_0001.jpg`, `IMG_0002.jpg`, … basato sull'indice massimo presente.
    public func nextPhotoFilename() -> String {
        let maxIndex = photos.compactMap { Self.photoIndex(of: $0.filename) }.max() ?? 0
        return String(format: "IMG_%04d.jpg", maxIndex + 1)
    }

    static func photoIndex(of filename: String) -> Int? {
        guard filename.hasPrefix("IMG_"), let dot = filename.lastIndex(of: ".") else { return nil }
        let start = filename.index(filename.startIndex, offsetBy: 4)
        guard start < dot else { return nil }
        return Int(filename[start..<dot])
    }

    public static func makeEncoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return encoder
    }

    public static func makeDecoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }
}
