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
        let services: [(String, NWEndpoint)] = results.compactMap { result in
            if case let .service(name, _, _, _) = result.endpoint { return (name, result.endpoint) }
            return nil
        }
        resolveTask = Task {
            var found: [ServerEndpoint] = []
            for (name, endpoint) in services {
                if let resolved = await EndpointResolver.resolve(endpoint, name: name) {
                    found.append(resolved)
                }
            }
            guard !Task.isCancelled else { return }
            servers = found.sorted { $0.displayName < $1.displayName }
        }
    }
}

enum EndpointResolver {
    /// Apre una connessione TCP al servizio Bonjour per scoprire l'indirizzo remoto, poi la chiude.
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
