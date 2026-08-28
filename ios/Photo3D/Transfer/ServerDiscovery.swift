import Foundation
import Network
import Observation
import Photo3DCore

/// Cerca `_photo3d._tcp` con Bonjour e risolve ogni servizio in host:porta (IPv4 preferito).
@MainActor @Observable
final class ServerDiscovery {
    private(set) var servers: [ServerEndpoint] = []
    private(set) var isBrowsing = false
    private var browser: NWBrowser?
    private var resolveTask: Task<Void, Never>?

    func start() {
        guard browser == nil else { return }
        let browser = NWBrowser(for: .bonjour(type: "_photo3d._tcp", domain: nil), using: .tcp)
        browser.stateUpdateHandler = { state in
            let ready: Bool
            if case .ready = state { ready = true } else { ready = false }
            Task { @MainActor in self.isBrowsing = ready }
        }
        browser.browseResultsChangedHandler = { results, _ in
            Task { @MainActor in self.resolve(results) }
        }
        browser.start(queue: .main)
        self.browser = browser
    }

    func stop() {
        browser?.cancel()
        browser = nil
        resolveTask?.cancel()
        servers = []
        isBrowsing = false
    }

    private func resolve(_ results: Set<NWBrowser.Result>) {
        resolveTask?.cancel()
        let services: [(name: String, candidates: [NWEndpoint])] = results.compactMap { result in
            guard case let .service(name, _, _, _) = result.endpoint else { return nil }
            var txtAddresses: [String] = []
            if case let .bonjour(txt) = result.metadata {
                txtAddresses = BonjourTXT.addresses(from: txt["addrs"])
            }
            guard let port = Self.port(fromTXT: result.metadata) else {
                return (name, [result.endpoint])
            }
            // Prima gli IP dichiarati nel TXT (connessione diretta, senza risolvere il nome host),
            // poi l'endpoint Bonjour classico come ripiego.
            let direct = txtAddresses.map { NWEndpoint.hostPort(host: NWEndpoint.Host($0), port: port) }
            return (name, direct + [result.endpoint])
        }
        resolveTask = Task {
            var found: [ServerEndpoint] = []
            for service in services {
                if let resolved = await EndpointResolver.resolveFirst(service.candidates, name: service.name) {
                    found.append(resolved)
                }
            }
            guard !Task.isCancelled else { return }
            servers = found.sorted { $0.displayName < $1.displayName }
        }
    }

    /// La porta non è nel TXT: la ricaviamo dal record SRV solo risolvendo. Il server pubblica quindi anche `port`.
    private static func port(fromTXT metadata: NWBrowser.Result.Metadata) -> NWEndpoint.Port? {
        if case let .bonjour(txt) = metadata, let text = txt["port"], let value = UInt16(text) {
            return NWEndpoint.Port(rawValue: value)
        }
        return nil
    }
}

enum EndpointResolver {
    /// Prova tutti i candidati in parallelo: vince il primo che risponde (il link più veloce, es. USB).
    static func resolveFirst(_ candidates: [NWEndpoint], name: String) async -> ServerEndpoint? {
        await withTaskGroup(of: ServerEndpoint?.self) { group in
            for candidate in candidates {
                group.addTask { await resolve(candidate, name: name) }
            }
            var winner: ServerEndpoint?
            for await result in group {
                if let result {
                    winner = result
                    break
                }
            }
            group.cancelAll()
            return winner
        }
    }

    /// Apre una connessione TCP all'endpoint (servizio Bonjour o host:porta) per scoprire l'indirizzo remoto, poi la chiude.
    static func resolve(_ endpoint: NWEndpoint, name: String, timeout: Duration = .seconds(5)) async -> ServerEndpoint? {
        await withCheckedContinuation { continuation in
            let parameters = NWParameters.tcp
            if let ip = parameters.defaultProtocolStack.internetProtocol as? NWProtocolIP.Options {
                ip.version = .v4
            }
            let connection = NWConnection(to: endpoint, using: parameters)
            let once = ResumeOnce(continuation)
            connection.stateUpdateHandler = { state in
                switch state {
                case .ready:
                    if let remote = connection.currentPath?.remoteEndpoint, case let .hostPort(host, port) = remote {
                        once.resume(ServerEndpoint(name: name, host: hostString(host), port: Int(port.rawValue)))
                    } else {
                        once.resume(nil)
                    }
                    connection.cancel()
                case .failed, .cancelled:
                    once.resume(nil)
                case .waiting:
                    once.resume(nil)
                    connection.cancel()
                default:
                    break
                }
            }
            connection.start(queue: .global(qos: .utility))
            Task {
                try? await Task.sleep(for: timeout)
                once.resume(nil)
                connection.cancel()
            }
        }
    }

    static func hostString(_ host: NWEndpoint.Host) -> String {
        switch host {
        case .ipv4(let address):
            return address.rawValue.map { String($0) }.joined(separator: ".")
        case .ipv6(let address):
            let text = String(describing: address)
            return text.split(separator: "%").first.map(String.init) ?? text
        case .name(let name, _):
            return name
        @unknown default:
            return String(describing: host)
        }
    }
}

final class ResumeOnce<T>: @unchecked Sendable {
    private var continuation: CheckedContinuation<T, Never>?
    private let lock = NSLock()

    init(_ continuation: CheckedContinuation<T, Never>) {
        self.continuation = continuation
    }

    func resume(_ value: T) {
        lock.lock()
        let pending = continuation
        continuation = nil
        lock.unlock()
        pending?.resume(returning: value)
    }
}
