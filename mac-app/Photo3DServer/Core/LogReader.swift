import Foundation
import Observation

/// Legge il registro di una sessione dall'API, per offset: a ogni giro chiede solo il nuovo.
@MainActor @Observable
final class LogReader {
    private(set) var righe: [String] = []
    private(set) var engine: String?
    private(set) var fase: String?
    private(set) var errore: String?

    private var offset = 0
    private var task: Task<Void, Never>?
    private let porta: Int
    private let token: String?

    init(porta: Int, token: String?) {
        self.porta = porta
        self.token = token
    }

    func segui(sessione: String) {
        ferma()
        righe = []
        offset = 0
        task = Task { [weak self] in
            while !Task.isCancelled {
                await self?.unGiro(sessione: sessione)
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }

    func ferma() {
        task?.cancel()
        task = nil
    }

    private func unGiro(sessione: String) async {
        var componenti = URLComponents(string: "http://127.0.0.1:\(porta)/api/sessions/\(sessione)/log")!
        componenti.queryItems = [URLQueryItem(name: "da", value: String(offset))]
        var richiesta = URLRequest(url: componenti.url!)
        if let token { richiesta.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        do {
            let (dati, _) = try await URLSession.shared.data(for: richiesta)
            let risposta = try JSONDecoder().decode(Risposta.self, from: dati)
            engine = risposta.engine
            fase = risposta.fase
            offset = risposta.prossimo
            righe.append(contentsOf: risposta.righe)
            if righe.count > 5000 { righe.removeFirst(righe.count - 5000) }
            errore = nil
        } catch {
            errore = error.localizedDescription
        }
    }

    private struct Risposta: Decodable {
        let engine: String
        let fase: String?
        let righe: [String]
        let prossimo: Int
    }
}
