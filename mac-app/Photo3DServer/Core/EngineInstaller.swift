import Foundation
import Observation

/// Installa il motore gratuito passando dal server, e ne segue l'avanzamento.
/// L'installazione vera la fa il Python: qui si chiede e si guarda.
@MainActor @Observable
final class EngineInstaller {
    private(set) var stato = "fermo"
    private(set) var messaggio = ""
    private(set) var percentuale: Double = 0
    private(set) var disponibile = false
    private(set) var pesoMB = 220

    private let porta: Int
    private let token: String?

    init(porta: Int, token: String?) {
        self.porta = porta
        self.token = token
    }

    func aggiorna() async {
        guard let salute: Salute = await chiedi("/api/health") else { return }
        disponibile = salute.openAvailable
        pesoMB = salute.openDownloadMB
    }

    func installa() async {
        let avvio: Stato? = await chiedi("/api/engines/open/install", metodo: "POST",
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
            guard let s: Stato = await chiedi("/api/engines/open/install") else { continue }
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
        guard let (dati, _) = try? await URLSession.shared.data(for: richiesta) else { return nil }
        return try? JSONDecoder().decode(T.self, from: dati)
    }

    private struct Salute: Decodable { let openAvailable: Bool; let openDownloadMB: Int }
    private struct Stato: Decodable {
        let stato: String; let messaggio: String; let percentuale: Double
    }
}
