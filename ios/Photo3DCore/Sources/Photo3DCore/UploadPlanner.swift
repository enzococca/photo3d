import Foundation

/// Calcola quali foto locali mancano (o differiscono per dimensione) sul server.
public enum UploadPlanner {
    public static func pending(local: [PhotoRecord], remote: [String: Int]) -> [PhotoRecord] {
        local.filter { remote[$0.filename] != $0.byteCount }
    }
}
