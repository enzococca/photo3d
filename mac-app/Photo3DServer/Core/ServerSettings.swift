import Foundation
import Observation

@MainActor @Observable
final class ServerSettings {
    private enum Keys {
        static let root = "rootPath"
        static let port = "port"
        static let autostart = "autostart"
    }

    var rootURL: URL { didSet { defaults.set(rootURL.path, forKey: Keys.root) } }
    var port: Int { didSet { defaults.set(port, forKey: Keys.port) } }
    var autostart: Bool { didSet { defaults.set(autostart, forKey: Keys.autostart) } }

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        let stored = defaults.string(forKey: Keys.root)
        rootURL = URL(fileURLWithPath: stored ?? Self.defaultRoot().path)
        let p = defaults.integer(forKey: Keys.port)
        port = p == 0 ? 8765 : p
        autostart = defaults.object(forKey: Keys.autostart) as? Bool ?? true
    }

    /// Stessa regola del server: primo volume esterno scrivibile, altrimenti ~/Pictures/Photo3D.
    static func defaultRoot() -> URL {
        let fm = FileManager.default
        let home = fm.homeDirectoryForCurrentUser
        let systemDev = (try? home.resourceValues(forKeys: [.volumeIdentifierKey]))?.volumeIdentifier
        if let volumes = try? fm.contentsOfDirectory(at: URL(fileURLWithPath: "/Volumes"),
                                                     includingPropertiesForKeys: [.volumeIdentifierKey, .isDirectoryKey],
                                                     options: [.skipsHiddenFiles]) {
            for volume in volumes.sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
                let values = try? volume.resourceValues(forKeys: [.volumeIdentifierKey, .isDirectoryKey])
                guard values?.isDirectory == true else { continue }
                if let id = values?.volumeIdentifier, let systemDev, id.isEqual(systemDev) { continue }
                if fm.isWritableFile(atPath: volume.path) {
                    return volume.appending(path: "Photo3D")
                }
            }
        }
        return home.appending(path: "Pictures/Photo3D")
    }
}
