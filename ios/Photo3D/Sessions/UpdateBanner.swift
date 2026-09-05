import SwiftUI

/// Il repo pubblico dove finiscono i pacchetti pronti: il sorgente sta in un repo privato,
/// che l'app non potrebbe leggere senza portarsi dietro un token.
private let repoPacchetti = "enzococca/photo3d-releases"

/// Su iOS nessuna app può installarsi da sola: il massimo che si può fare è accorgersi che
/// c'è una versione nuova e aprire TestFlight, dove bastano due tocchi. (Su Android invece
/// l'APK si scarica e si installa direttamente dall'app.)
///
/// `itms-beta://` apre TestFlight sulla lista delle app. Quando avrai il link pubblico del
/// gruppo di prova da App Store Connect (TestFlight > Tester e gruppi > Link pubblico,
/// nella forma https://testflight.apple.com/join/XXXXXXXX) mettilo qui: porta dritto alla
/// pagina di Photo3D invece che alla lista.
private let indirizzoTestFlight = "itms-beta://"

/// Che cosa c'è di nuovo, se c'è.
struct VersioneNuova: Equatable {
    let versione: String
    let note: String
}

/// Chiede al repo pubblico qual è l'ultima Release e la confronta con quella installata.
@Observable
final class ControlloAggiornamenti {
    private(set) var nuova: VersioneNuova?
    private var giaChiesto = false

    var versioneInstallata: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0.0.0"
    }

    func controlla() async {
        guard !giaChiesto else { return }      // una volta per apertura basta
        giaChiesto = true
        guard let url = URL(string: "https://api.github.com/repos/\(repoPacchetti)/releases/latest")
        else { return }
        var richiesta = URLRequest(url: url)
        richiesta.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        richiesta.timeoutInterval = 10
        // un controllo andato male non è una notizia da dare: si riprova alla prossima apertura
        guard let (dati, risposta) = try? await URLSession.shared.data(for: richiesta),
              let http = risposta as? HTTPURLResponse, (200..<300).contains(http.statusCode),
              let json = try? JSONSerialization.jsonObject(with: dati) as? [String: Any],
              let tag = json["tag_name"] as? String
        else { return }

        let versione = tag.hasPrefix("v") ? String(tag.dropFirst()) : tag
        guard piuRecente(versione, di: versioneInstallata) else { return }
        let note = (json["body"] as? String ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .split(separator: "\n", omittingEmptySubsequences: false).prefix(6)
            .joined(separator: "\n")
        nuova = VersioneNuova(versione: versione, note: note)
    }

    func ignora() { nuova = nil }
}

/// "1.10.0" viene dopo "1.9.0": si confronta numero per numero, non in ordine alfabetico.
func piuRecente(_ candidata: String, di installata: String) -> Bool {
    func pezzi(_ v: String) -> [Int] {
        v.split(whereSeparator: { $0 == "." || $0 == "-" }).map { Int($0) ?? 0 }
    }
    let a = pezzi(candidata), b = pezzi(installata)
    for i in 0..<max(a.count, b.count) {
        let x = i < a.count ? a[i] : 0
        let y = i < b.count ? b[i] : 0
        if x != y { return x > y }
    }
    return false
}

/// La riga dell'aggiornamento: compare solo quando c'è davvero una versione nuova.
struct UpdateBanner: View {
    @State private var controllo = ControlloAggiornamenti()
    @Environment(\.openURL) private var openURL

    var body: some View {
        Group {
            if let nuova = controllo.nuova {
                VStack(alignment: .leading, spacing: 6) {
                    Text("È uscita la versione \(nuova.versione)")
                        .font(.callout).bold()
                    if !nuova.note.isEmpty {
                        Text(nuova.note).font(.footnote).foregroundStyle(.secondary)
                    }
                    Text("Su iPhone l'aggiornamento si prende da TestFlight: nessuna app può installarsi da sola.")
                        .font(.caption).foregroundStyle(.secondary)
                    HStack {
                        Button("Apri TestFlight") {
                            if let url = URL(string: indirizzoTestFlight) { openURL(url) }
                        }
                        .buttonStyle(.borderedProminent)
                        Button("Più tardi") { controllo.ignora() }
                    }
                }
                .padding(.vertical, 4)
            }
        }
        .task { await controllo.controlla() }
    }
}
