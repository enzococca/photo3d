import Foundation

/// Lettura del record TXT pubblicato da photo3d-server.
public enum BonjourTXT {
    /// `addrs=172.16.13.84,172.20.10.2` → indirizzi candidati, nell'ordine del server (rotta di default per primo).
    public static func addresses(from value: String?) -> [String] {
        guard let value else { return [] }
        var seen = Set<String>()
        return value.split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty && seen.insert($0).inserted }
    }
}
