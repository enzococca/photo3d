import SwiftUI

/// Finestra "Registro": app, server, oppure il log di elaborazione di una sessione.
struct LogWindow: View {
    enum Sorgente: String, CaseIterable, Identifiable {
        case app, server, elaborazione
        var id: String { rawValue }
        var etichetta: String {
            switch self {
            case .app: String(localized: "App")
            case .server: String(localized: "Server")
            case .elaborazione: String(localized: "Processing")
            }
        }
    }

    let environment: PythonEnvironment
    let server: ServerController
    let settings: ServerSettings
    let access: AccessController
    @State private var sorgente: Sorgente = .elaborazione
    @State private var sessioni: [Sessione] = []
    @State private var sessioneScelta: String?
    @State private var filtro = ""
    @State private var autoscroll = true
    @State private var lettore: LogReader?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            barra
            if sorgente == .elaborazione, let e = lettore?.errore {
                Label(e, systemImage: "wifi.exclamationmark")
                    .font(.caption).foregroundStyle(.orange).lineLimit(1)
            }
            ScrollViewReader { scorri in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 1) {
                        ForEach(Array(righeFiltrate.enumerated()), id: \.offset) { i, riga in
                            Text(riga)
                                .font(.system(size: 11, design: .monospaced))
                                .foregroundStyle(colore(riga))
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .id(i)
                        }
                    }
                    .padding(6)
                }
                .textSelection(.enabled)
                .onChange(of: righeFiltrate.count) { _, n in
                    if autoscroll, n > 0 { scorri.scrollTo(n - 1, anchor: .bottom) }
                }
            }
            .background(.quaternary.opacity(0.3))
        }
        .padding(12)
        .frame(minWidth: 720, minHeight: 460)
        .task { await caricaSessioni() }
        .onDisappear { lettore?.ferma() }
    }

    private var barra: some View {
        HStack(spacing: 10) {
            Picker("", selection: $sorgente) {
                ForEach(Sorgente.allCases) { Text($0.etichetta).tag($0) }
            }
            .pickerStyle(.segmented)
            .frame(width: 260)

            if sorgente == .elaborazione {
                Picker("", selection: $sessioneScelta) {
                    ForEach(sessioni) { Text($0.name).tag(Optional($0.id)) }
                }
                .frame(width: 200)
                .onChange(of: sessioneScelta) { _, nuova in
                    if let nuova { lettore?.segui(sessione: nuova) }
                }
                if let lettore, let engine = lettore.engine {
                    Text(engine.uppercased())
                        .font(.caption2.bold())
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(.tint.opacity(0.2), in: Capsule())
                    if let fase = lettore.fase { Text(fase).font(.caption).foregroundStyle(.secondary) }
                }
            }

            TextField(String(localized: "Filter"), text: $filtro).frame(width: 160)
            Toggle(String(localized: "Follow"), isOn: $autoscroll).toggleStyle(.checkbox)
            Spacer()
            Button(String(localized: "Copy all")) {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(righeFiltrate.joined(separator: "\n"), forType: .string)
            }
            Button(String(localized: "Show in Finder")) {
                Task { await mostraNelFinder() }
            }
            .disabled(sorgente != .elaborazione || sessioneScelta == nil)
        }
    }

    private var righe: [String] {
        switch sorgente {
        case .app: environment.log
        case .server: server.log
        case .elaborazione: lettore?.righe ?? []
        }
    }

    private var righeFiltrate: [String] {
        filtro.isEmpty ? righe : righe.filter { $0.localizedCaseInsensitiveContains(filtro) }
    }

    private func colore(_ riga: String) -> Color {
        if riga.hasPrefix("COMANDO ") { return .accentColor }
        if riga.contains("ERRORE") || riga.lowercased().contains("error") { return .red }
        if riga.hasPrefix("INFO ") || riga.hasPrefix("===") { return .secondary }
        return .primary
    }

    private func caricaSessioni() async {
        let porta = settings.port
        let token = access.tokenAttivo ? access.token : nil
        lettore = LogReader(porta: porta, token: token)
        guard let url = URL(string: "http://127.0.0.1:\(porta)/api/sessions") else { return }
        var richiesta = URLRequest(url: url)
        if let token { richiesta.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        guard let (dati, _) = try? await URLSession.shared.data(for: richiesta),
              let elenco = try? JSONDecoder().decode([Sessione].self, from: dati) else { return }
        sessioni = elenco
        sessioneScelta = elenco.first?.id
        if let primo = elenco.first?.id { lettore?.segui(sessione: primo) }
    }

    struct Sessione: Decodable, Identifiable {
        let id: String
        let name: String
    }

    private func mostraNelFinder() async {
        guard sorgente == .elaborazione, let id = sessioneScelta else { return }
        let porta = settings.port
        let token = access.tokenAttivo ? access.token : nil
        guard let url = URL(string: "http://127.0.0.1:\(porta)/api/sessions/\(id)") else { return }
        var richiesta = URLRequest(url: url)
        if let token { richiesta.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        guard let (dati, _) = try? await URLSession.shared.data(for: richiesta),
              let dettaglio = try? JSONDecoder().decode(DettaglioSessione.self, from: dati),
              let directory = dettaglio.directory else {
            print("DEBUG Mostra nel Finder: impossibile leggere la cartella della sessione \(id)")
            return
        }
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: directory + "/metashape/log.txt")])
    }

    struct DettaglioSessione: Decodable {
        let directory: String?
    }
}
