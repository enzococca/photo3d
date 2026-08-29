import Foundation
import Observation
import Photo3DCore

@MainActor @Observable
final class AppSettings {
    enum AppLanguage: String, CaseIterable, Identifiable {
        case system, it, en
        var id: String { rawValue }
        var label: String {
            switch self {
            case .system: "Sistema"
            case .it: "Italiano"
            case .en: "English"
            }
        }
        /// Locale da applicare all'ambiente; nil = lingua di sistema.
        var locale: Locale? { self == .system ? nil : Locale(identifier: rawValue) }
    }

    enum ServerMode: String, CaseIterable, Identifiable {
        case automatic, manual
        var id: String { rawValue }
        var label: String { self == .automatic ? "Automatico (Bonjour)" : "Manuale" }
    }

    private enum Keys {
        static let mode = "serverMode"
        static let host = "manualHost"
        static let port = "manualPort"
        static let preset = "defaultPreset"
        static let language = "appLanguage"
        static let token = "serverToken"
    }

    var serverMode: ServerMode { didSet { defaults.set(serverMode.rawValue, forKey: Keys.mode) } }
    var manualHost: String { didSet { defaults.set(manualHost, forKey: Keys.host) } }
    var manualPort: Int { didSet { defaults.set(manualPort, forKey: Keys.port) } }
    var serverToken: String {
        didSet {
            defaults.set(serverToken, forKey: Keys.token)
            ServerClient.defaultToken = serverToken.trimmingCharacters(in: .whitespacesAndNewlines)
        }
    }
    var defaultPreset: ProcessingPreset { didSet { defaults.set(defaultPreset.rawValue, forKey: Keys.preset) } }
    var language: AppLanguage {
        didSet {
            defaults.set(language.rawValue, forKey: Keys.language)
            // aiuta anche le API non-SwiftUI (es. formattazioni di sistema) al prossimo avvio
            if let loc = language.locale { defaults.set([loc.identifier], forKey: "AppleLanguages") }
            else { defaults.removeObject(forKey: "AppleLanguages") }
        }
    }

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        serverMode = ServerMode(rawValue: defaults.string(forKey: Keys.mode) ?? "") ?? .automatic
        manualHost = defaults.string(forKey: Keys.host) ?? ""
        let port = defaults.integer(forKey: Keys.port)
        manualPort = port == 0 ? 8765 : port
        serverToken = defaults.string(forKey: Keys.token) ?? ""
        defaultPreset = ProcessingPreset(rawValue: defaults.string(forKey: Keys.preset) ?? "") ?? .medium
        language = AppLanguage(rawValue: defaults.string(forKey: Keys.language) ?? "") ?? .system
        ServerClient.defaultToken = serverToken.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    var manualEndpoint: ServerEndpoint? {
        let host = manualHost.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !host.isEmpty else { return nil }
        if host.contains("://") {           // URL completo del tunnel: la porta non serve
            return ServerEndpoint(name: nil, host: host, port: 443)
        }
        guard (1...65535).contains(manualPort) else { return nil }
        return ServerEndpoint(name: nil, host: host, port: manualPort)
    }

    func endpoint(discovered: [ServerEndpoint]) -> ServerEndpoint? {
        switch serverMode {
        case .manual: manualEndpoint
        case .automatic: discovered.first
        }
    }
}
