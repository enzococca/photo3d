import Foundation
import Observation

/// Accesso da fuori casa: la parola d'ordine (token) e il tunnel HTTPS che porta il
/// server su Internet. Tutto con due interruttori, senza terminale.
@MainActor @Observable
final class AccessController {
    enum Servizio: String, CaseIterable, Identifiable {
        case cloudflare, tailscale
        var id: String { rawValue }
        var nome: String { self == .cloudflare ? String(localized: "Cloudflare (right away)") : String(localized: "Tailscale (fixed address)") }
    }

    enum Stato: Equatable {
        case fermo
        case avvio
        case attivo(String)          // indirizzo pubblico
        case errore(String)
    }

    private(set) var stato: Stato = .fermo
    private(set) var registro: [String] = []
    var servizio: Servizio = .cloudflare

    /// Token letto dal file che il server usa (~/.photo3d_token): unica fonte di verità.
    private(set) var token: String = ""
    var tokenAttivo: Bool { !token.isEmpty }

    var indirizzoPubblico: String? {
        if case .attivo(let url) = stato { return url }
        return nil
    }

    private var processo: Process?
    /// Hostname del tunnel Cloudflare CON NOME (config-photo3d.yml): URL stabile,
    /// che cloudflared non stampa mai nel log — lo leggiamo noi dalla config.
    private var hostnameConNome: String?
    private static var percorsoToken: URL {
        FileManager.default.homeDirectoryForCurrentUser.appending(path: ".photo3d_token")
    }

    init() { rileggiToken() }

    // MARK: - Token

    func rileggiToken() {
        token = ((try? String(contentsOf: Self.percorsoToken, encoding: .utf8)) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// Crea il token (o lo rimuove). Il server lo legge all'avvio: va riavviato dopo.
    func impostaToken(attivo: Bool) {
        if attivo {
            guard token.isEmpty else { return }
            let nuovo = UUID().uuidString.lowercased()
            try? nuovo.write(to: Self.percorsoToken, atomically: true, encoding: .utf8)
            try? FileManager.default.setAttributes([.posixPermissions: 0o600],
                                                   ofItemAtPath: Self.percorsoToken.path)
            token = nuovo
        } else {
            try? FileManager.default.removeItem(at: Self.percorsoToken)
            token = ""
        }
    }

    // MARK: - Tunnel

    func avvia(porta: Int) {
        guard case .fermo = stato else { return }
        if !tokenAttivo { impostaToken(attivo: true) }   // su Internet senza lucchetto non si esce
        stato = .avvio
        registro = []
        let servizio = self.servizio
        Task { await esegui(servizio: servizio, porta: porta) }
    }

    func ferma() {
        processo?.terminate()
        processo = nil
        stato = .fermo
    }

    private func comando(_ servizio: Servizio, porta: Int) -> (String, [String])? {
        let fm = FileManager.default
        switch servizio {
        case .cloudflare:
            let candidati = ["/opt/homebrew/bin/cloudflared", "/usr/local/bin/cloudflared"]
            guard let exe = candidati.first(where: { fm.isExecutableFile(atPath: $0) }) else { return nil }
            // Con una config di tunnel CON NOME l'URL è stabile (es. photo3d.pyarchinit.com):
            // niente più indirizzo casuale che cambia a ogni avvio.
            let config = fm.homeDirectoryForCurrentUser.appending(path: ".cloudflared/config-photo3d.yml")
            if fm.isReadableFile(atPath: config.path),
               let testo = try? String(contentsOf: config, encoding: .utf8),
               let riga = testo.split(separator: "\n").first(where: { $0.contains("hostname:") }) {
                hostnameConNome = riga.split(separator: ":").last?
                    .trimmingCharacters(in: .whitespaces)
                return (exe, ["tunnel", "--config", config.path, "run", "photo3d"])
            }
            hostnameConNome = nil
            return (exe, ["tunnel", "--url", "http://localhost:\(porta)", "--no-autoupdate"])
        case .tailscale:
            let candidati = ["/Applications/Tailscale.app/Contents/MacOS/Tailscale",
                             "/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale"]
            guard let exe = candidati.first(where: { fm.isExecutableFile(atPath: $0) }) else { return nil }
            return (exe, ["funnel", "\(porta)"])
        }
    }

    private func esegui(servizio: Servizio, porta: Int) async {
        guard let (exe, argomenti) = comando(servizio, porta: porta) else {
            stato = .errore(servizio == .cloudflare
                ? String(localized: "cloudflared is missing: install it with “brew install cloudflared”.")
                : String(localized: "Tailscale is missing: install the app and sign in with your account."))
            return
        }
        do {
            let codice = try await ProcessRunner.run(executable: exe, arguments: argomenti) { [weak self] riga in
                Task { @MainActor in self?.assorbi(riga) }
            }
            if case .attivo = stato {} else if codice != 0 {
                stato = .errore(String(format: String(localized: "The tunnel closed (code %d). Check the log below."), codice))
            } else {
                stato = .fermo
            }
        } catch {
            stato = .errore(error.localizedDescription)
        }
    }

    /// Pesca l'indirizzo pubblico dalle righe del programma: i due servizi lo stampano
    /// in mezzo al resto, ognuno col suo dominio.
    private func assorbi(_ riga: String) {
        registro.append(riga)
        if registro.count > 200 { registro.removeFirst(registro.count - 200) }
        guard indirizzoPubblico == nil else { return }
        if let nome = hostnameConNome,
           riga.contains("Registered tunnel connection") || riga.contains("registered connIndex") {
            stato = .attivo("https://" + nome)
            return
        }
        let schemi = ["https://": [".trycloudflare.com", ".ts.net"]]
        for (schema, domini) in schemi {
            guard let inizio = riga.range(of: schema) else { continue }
            let coda = riga[inizio.lowerBound...]
            let url = String(coda.prefix(while: { !$0.isWhitespace }))
                .trimmingCharacters(in: CharacterSet(charactersIn: "\"',.)|"))
            if domini.contains(where: { url.hasSuffix($0) }) {
                stato = .attivo(url)
                return
            }
        }
    }
}
