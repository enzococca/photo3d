import ImageIO
import UniformTypeIdentifiers

/// Converte qualsiasi immagine (HEIC/PNG/…) in JPEG **conservando l'EXIF** (focale, orientamento).
/// Metashape non legge HEIC: le foto dell'album vanno trasformate prima dell'invio.
enum HEICConverter {
    static func toJPEG(_ data: Data, quality: Double = 0.92) -> Data? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        let type = CGImageSourceGetType(source) as String?
        if type == UTType.jpeg.identifier { return data }  // già JPEG: invariato

        let out = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        // copia le proprietà della sorgente (EXIF/TIFF/GPS) e imposta la qualità
        var props = (CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]) ?? [:]
        props[kCGImageDestinationLossyCompressionQuality] = quality
        CGImageDestinationAddImageFromSource(dest, source, 0, props as CFDictionary)
        guard CGImageDestinationFinalize(dest) else { return nil }
        return out as Data
    }
}
