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

    public init(
        id: UUID = UUID(),
        name: String,
        createdAt: Date = Date(),
        preset: ProcessingPreset,
        photos: [PhotoRecord] = [],
        localStatus: LocalStatus = .capturing
    ) {
        self.id = id
        self.name = name
        self.createdAt = createdAt
        self.preset = preset
        self.photos = photos
        self.localStatus = localStatus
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
