import Foundation
import Observation

/// Installa un motore passando dal server, e ne segue l'avanzamento: «open» (il motore gratuito)
/// o «ppg» (PyArchInit Photogrammetry). L'installazione vera la fa il Python: qui si chiede e si guarda.
@MainActor @Observable
final class EngineInstaller {
    private(set) var stato = "fermo"
    private(set) var messaggio = ""
    private(set) var percentuale: Double = 0
    private(set) var disponibile = false
    private(set) var odmDisponibile = false
    private(set) var pesoMB = 220
    /// Falso dove il motore non esiste (ppg su un Mac Intel): niente bottone, solo la ragione.
    private(set) var installabile = true

    let nome: String
    private let porta: Int
    private let token: String?

    init(nome: String = "open", porta: Int, token: String?) {
        self.nome = nome
        self.porta = porta
        self.token = token
    }

    func aggiorna() async {
        // Il server annuncia "running" un attimo prima di ascoltare davvero: qualche
        // tentativo paziente invece di un colpo secco che perde per un soffio.
        var salute: Salute?
        for _ in 0..<6 {
            salute = await chiedi("/api/health")
            if salute != nil { break }
            try? await Task.sleep(for: .seconds(1))
        }
        guard let salute else { return }
        odmDisponibile = salute.odmAvailable ?? false
        if nome == "ppg" {
            // un server più vecchio non conosce il motore: lo si dice non installabile
            disponibile = salute.ppgAvailable ?? false
            pesoMB = salute.ppgDownloadMB ?? 500
            installabile = salute.ppgInstallable ?? false
        } else {
            disponibile = salute.openAvailable
            pesoMB = salute.openDownloadMB
        }
    }

    func installa() async {
        let avvio: Stato? = await chiedi("/api/engines/\(nome)/install", metodo: "POST",
                                         corpo: #"{"soloScarica": false}"#)
        guard let avvio else {
            stato = "fallito"
            messaggio = String(localized: "The server did not answer")
            return
        }
        stato = avvio.stato
        // tetto ai giri: se il server smette di rispondere il ciclo deve finire lo stesso
        for _ in 0..<3600 {
            if stato == "fatto" || stato == "fallito" { break }
            try? await Task.sleep(for: .seconds(1))
            guard let s: Stato = await chiedi("/api/engines/\(nome)/install") else { continue }
            stato = s.stato
            messaggio = s.messaggio
            percentuale = s.percentuale
        }
        await aggiorna()
    }

    private func chiedi<T: Decodable>(_ percorso: String, metodo: String = "GET",
                                      corpo: String? = nil) async -> T? {
        guard let url = URL(string: "http://127.0.0.1:\(porta)\(percorso)") else { return nil }
        var richiesta = URLRequest(url: url)
        richiesta.httpMethod = metodo
        if let token { richiesta.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let corpo {
            richiesta.httpBody = Data(corpo.utf8)
            richiesta.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        do {
            let (dati, risposta) = try await URLSession.shared.data(for: richiesta)
            // 2xx, non solo 200: la POST di installazione risponde 202 Accepted (parte in
            // background) e prima veniva presa per un "server non ha risposto".
            if let http = risposta as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
                AppLog.write("motore: \(percorso) → HTTP \(http.statusCode)")
                return nil
            }
            do { return try JSONDecoder().decode(T.self, from: dati) }
            catch {
                AppLog.write("motore: \(percorso) → decodifica fallita: \(error)")
                return nil
            }
        } catch {
            AppLog.write("motore: \(percorso) → \(error.localizedDescription)")
            return nil
        }
    }

    private struct Salute: Decodable {
        let openAvailable: Bool
        let openDownloadMB: Int
        let odmAvailable: Bool?   // server più vecchi non la mandano
        let ppgAvailable: Bool?
        let ppgDownloadMB: Int?
        let ppgInstallable: Bool?
    }
    private struct Stato: Decodable {
        let stato: String; let messaggio: String; let percentuale: Double
    }
}
