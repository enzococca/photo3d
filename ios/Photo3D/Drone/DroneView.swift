import Photo3DCore
import SwiftUI
import UniformTypeIdentifiers

/// Il volo del drone dall'iPhone. L'app non pilota (il Mobile SDK di DJI è solo Android), ma fa
/// tutto il resto: prende il piano disegnato sul server, ne mostra le tratte, passa i file al
/// foglio di condivisione (DJI Fly, FreeFlight 7, Litchi, QGroundControl) e copia i KMZ
/// direttamente nella cartella delle missioni di DJI Fly, che l'app File espone in
/// «Sul mio iPhone → DJI Fly → wayline_mission».
struct DroneView: View {
    let endpoint: ServerEndpoint?

    @Environment(\.dismiss) private var dismiss
    @State private var plans: [FlightPlanSummary] = []
    @State private var selectedPlanID: String?
    @State private var planJSON: Data?
    @State private var legs: [FlightLeg] = []
    @State private var format: FlightPlanFormat = .kmz
    @State private var loading = false
    @State private var busy = false
    @State private var errorMessage: String?
    @State private var shareItem: ShareItem?
    @State private var showFolderPicker = false
    @State private var folder = DJIFlyFolder()
    @State private var assignment: [String: String] = [:]   // chiave della tratta → cartella della missione
    @State private var copyMessage: String?
    @State private var parrot = ParrotPilot()
    @State private var parrotLeg = 0

    private static let bookmarkKey = "djiFlyFolderBookmark"

    var body: some View {
        NavigationStack {
            List {
                planSection
                if parrot.hasDrone { parrotSection }
                if !legs.isEmpty {
                    legsSection
                    exportSection
                    djiFlySection
                }
            }
            .navigationTitle("Drone")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Chiudi") { dismiss() } }
            }
            .task { parrot.start(); await loadPlans() }
            .refreshable { await loadPlans() }
            .sheet(item: $shareItem) { item in ShareSheet(items: [item.url]) }
            .fileImporter(isPresented: $showFolderPicker, allowedContentTypes: [.folder]) { result in
                switch result {
                case .success(let url): folder.open(url, remember: Self.bookmarkKey); refreshAssignment()
                case .failure(let error): errorMessage = error.localizedDescription
                }
            }
            .onAppear { if folder.url == nil { folder.restore(Self.bookmarkKey); refreshAssignment() } }
        }
    }

    // MARK: - Il piano

    private var planSection: some View {
        Section {
            if loading {
                ProgressView()
            } else if endpoint == nil {
                Text("Server non raggiungibile: il piano si disegna sul computer, nel pianificatore del server.")
                    .foregroundStyle(.secondary)
            } else if plans.isEmpty {
                Text("Nessun piano sul server. Disegnalo nel pianificatore (Pianifica il volo…) e salvalo.")
                    .foregroundStyle(.secondary)
            } else {
                Picker("Piano dal server", selection: $selectedPlanID) {
                    Text("Scegli…").tag(String?.none)
                    ForEach(plans) { p in
                        Text(planLabel(p)).tag(String?.some(p.id))
                    }
                }
                .onChange(of: selectedPlanID) { _, id in Task { await loadPlan(id) } }
            }
            if let errorMessage {
                Text(errorMessage).foregroundStyle(.red).font(.footnote)
            }
        } header: {
            Text("Piano di volo")
        } footer: {
            Text("L'app non pilota il drone: prepara i file e li mette dove l'app di volo li legge.")
        }
    }

    private func planLabel(_ p: FlightPlanSummary) -> String {
        var parts = [p.nome]
        if let n = p.scatti { parts.append("\(n) scatti") }
        if let b = p.batterie { parts.append(String(format: "%.1f batterie", b)) }
        return parts.joined(separator: " · ")
    }

    // MARK: - Le tratte

    private var legsSection: some View {
        Section("Tratte") {
            ForEach(Array(legs.enumerated()), id: \.element.id) { index, leg in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("\(index + 1). \(leg.nome)")
                        Text("\(leg.punti) punti · \(leg.scatti) scatti · \(Int(leg.minuti.rounded())) min")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button {
                        Task { await share(leg: index) }
                    } label: {
                        Image(systemName: "square.and.arrow.up")
                    }
                    .disabled(busy || !format.perLeg)
                    .accessibilityLabel("Condividi la tratta")
                }
            }
        }
    }

    // MARK: - I file

    private var exportSection: some View {
        Section {
            Picker("Formato", selection: $format) {
                Text("KMZ · DJI Fly").tag(FlightPlanFormat.kmz)
                Text("QGroundControl · ArduPilot, PX4").tag(FlightPlanFormat.plan)
                Text("Parrot · FreeFlight 7").tag(FlightPlanFormat.mavlink)
                Text("Litchi · DJI senza waypoint").tag(FlightPlanFormat.litchi)
                Text("Mappa · immagine della tratta").tag(FlightPlanFormat.immagini)
                Text("Excel · scheda delle tratte").tag(FlightPlanFormat.xlsx)
                Text("HTML · scheda delle tratte").tag(FlightPlanFormat.html)
            }
            Button {
                Task { await share(leg: nil) }
            } label: {
                Label(format.perLeg ? "Condividi tutte le tratte (zip)" : "Condividi la scheda", systemImage: "square.and.arrow.up.on.square")
            }
            .disabled(busy)
        } header: {
            Text("File per l'app di volo")
        } footer: {
            Text(formatHint)
        }
    }

    private var formatHint: String {
        switch format {
        case .kmz: return "Il file di DJI Fly, uno per tratta. Con l'RC 2 si copia dal computer; sull'iPhone usa «Copia in DJI Fly» qui sotto."
        case .plan: return "Si apre in QGroundControl o Mission Planner e si carica sul drone. Lo scatto a distanza lo fa l'autopilota."
        case .mavlink: return "Condividi la singola tratta con FreeFlight 7: si apre nel Flight Plan. Foto in GPS-lapse, una ogni tot metri."
        case .litchi: return "Importa il CSV nel Mission Hub di Litchi (flylitchi.com/hub): la missione compare nell'app."
        case .immagini: return "Una immagine satellitare per tratta con la sola sua rotta, il decollo, primo e ultimo punto e i numeri: da mostrare a chi vola."
        case .xlsx: return "Una riga per tratta con quota, camera, velocità, sovrapposizioni, scatti, minuti, batterie, GSD e decollo; più blocchi, piano, waypoint e un foglio per tratta con la mappa."
        case .html: return "La stessa scheda in una pagina HTML con le mappe dentro: si apre ovunque, anche senza Excel."
        }
    }

    // MARK: - Copia in DJI Fly

    private var djiFlySection: some View {
        Section {
            if let url = folder.url {
                Text(url.lastPathComponent).font(.footnote).foregroundStyle(.secondary)
                if folder.missions.isEmpty {
                    Text("Nessuna missione qui dentro: salva in DJI Fly una missione qualsiasi per ogni tratta, poi torna qui.")
                        .foregroundStyle(.secondary)
                } else {
                    ForEach(Array(legs.enumerated()), id: \.element.id) { index, leg in
                        Picker("\(index + 1). \(leg.nome)", selection: Binding(
                            get: { assignment[leg.chiave] ?? "" },
                            set: { assignment[leg.chiave] = $0 })) {
                            Text("—").tag("")
                            ForEach(folder.missions) { m in Text(m.label).tag(m.id) }
                        }
                    }
                    Button {
                        Task { await copyIntoDJIFly() }
                    } label: {
                        Label("Copia nelle missioni di DJI Fly", systemImage: "arrow.down.doc")
                    }
                    .disabled(busy || legs.contains { (assignment[$0.chiave] ?? "").isEmpty })
                }
                Button("Cambia cartella…") { showFolderPicker = true }
                if let copyMessage { Text(copyMessage).font(.footnote) }
            } else {
                Button {
                    showFolderPicker = true
                } label: {
                    Label("Scegli la cartella wayline_mission di DJI Fly…", systemImage: "folder")
                }
            }
        } header: {
            Text("Copia in DJI Fly")
        } footer: {
            Text("Nell'app File: Sul mio iPhone → DJI Fly → wayline_mission. Ogni tratta va al posto di una missione salvata in DJI Fly, col nome della sua cartella.")
        }
    }

    // MARK: - Parrot: il volo dall'iPhone

    private var parrotSection: some View {
        Section {
            HStack {
                Image(systemName: parrot.connected ? "antenna.radiowaves.left.and.right" : "antenna.radiowaves.left.and.right.slash")
                    .foregroundStyle(parrot.connected ? .green : .secondary)
                Text(parrot.modelName)
                Spacer()
                if let level = parrot.batteryLevel { Text("\(level)%").foregroundStyle(.secondary) }
            }
            if legs.isEmpty {
                Text("Scegli un piano dal server: le tratte si volano una alla volta.").foregroundStyle(.secondary)
            } else {
                Picker("Tratta", selection: $parrotLeg) {
                    ForEach(Array(legs.enumerated()), id: \.offset) { index, leg in
                        Text("\(index + 1). \(leg.nome)").tag(index)
                    }
                }
                HStack {
                    Button("Prepara") { Task { await parrotUpload(from: nil) } }
                        .disabled(busy || !parrot.connected || parrot.phase == .flying)
                    Button("Decolla") { parrotTakeOff() }
                        .buttonStyle(.borderedProminent)
                        .disabled(busy || parrot.phase != .ready)
                    Button("Ferma", role: .destructive) { parrot.stop() }
                        .disabled(parrot.phase != .flying)
                }
                if parrot.phase == .interrupted, parrot.reached >= 0, let index = parrot.legIndex, index == parrotLeg {
                    Button("Riprendi dal punto \(parrot.reached + 1)") { Task { await parrotUpload(from: parrot.reached); parrotTakeOff() } }
                        .disabled(busy || !parrot.connected)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text(parrotPhaseLabel)
                    if let message = parrot.message { Text(message).font(.caption).foregroundStyle(.secondary) }
                }
            }
        } header: {
            Text("Parrot")
        } footer: {
            Text("Telefono sul Wi‑Fi del drone o sullo SkyController via USB. Il Parrot vola la tratta con le foto ogni tot metri e torna al decollo; le foto restano sulla sua scheda.")
        }
    }

    private var parrotPhaseLabel: String {
        switch parrot.phase {
        case .none: return String(localized: "Nessun piano caricato")
        case .uploading: return String(localized: "Invio del piano…")
        case .ready: return String(localized: "Pronto al decollo")
        case .flying: return String(localized: "In volo: punto \(max(parrot.reached, 0) + 1) di \(parrot.legPoints)")
        case .interrupted: return String(localized: "Interrotta al punto \(max(parrot.reached, 0) + 1) di \(parrot.legPoints)")
        case .finished: return String(localized: "Tratta finita")
        }
    }

    /// Il file MAVLink della tratta scelta (intera, o dal waypoint raggiunto) dal server, e su nel drone.
    private func parrotUpload(from: Int?) async {
        guard let endpoint, let planJSON, legs.indices.contains(parrotLeg) else { return }
        busy = true
        defer { busy = false }
        errorMessage = nil
        do {
            let file = try await ServerClient(endpoint: endpoint).flightExport(format: .mavlink, plan: planJSON, leg: parrotLeg, from: from)
            try await parrot.upload(mavlink: file.data, legIndex: parrotLeg, legPoints: legs[parrotLeg].punti, skipped: from ?? 0)
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func parrotTakeOff() {
        do { try parrot.takeOff() } catch { errorMessage = error.localizedDescription }
    }

    // MARK: - Chiamate al server

    private func loadPlans() async {
        guard let endpoint else { plans = []; return }
        loading = true
        defer { loading = false }
        errorMessage = nil
        do { plans = try await ServerClient(endpoint: endpoint).flightPlans() }
        catch { errorMessage = error.localizedDescription }
    }

    private func loadPlan(_ id: String?) async {
        guard let endpoint, let id else { planJSON = nil; legs = []; return }
        errorMessage = nil
        do {
            let client = ServerClient(endpoint: endpoint)
            let json = try await client.flightPlan(id: id)
            planJSON = json
            legs = try await client.flightLegs(plan: json)
            refreshAssignment()
        } catch {
            errorMessage = error.localizedDescription
            legs = []
        }
    }

    /// Scarica il file (una tratta, o lo zip di tutte) e lo passa al foglio di condivisione.
    private func share(leg: Int?) async {
        guard let endpoint, let planJSON else { return }
        busy = true
        defer { busy = false }
        errorMessage = nil
        do {
            let file = try await ServerClient(endpoint: endpoint).flightExport(format: format, plan: planJSON, leg: leg)
            let url = FileManager.default.temporaryDirectory.appending(path: file.filename)
            try file.data.write(to: url, options: .atomic)
            shareItem = ShareItem(url: url)
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    /// Per ogni tratta il KMZ del server, scritto al posto della missione scelta col suo nome.
    private func copyIntoDJIFly() async {
        guard let endpoint, let planJSON, let root = folder.url else { return }
        busy = true
        defer { busy = false }
        errorMessage = nil
        copyMessage = nil
        let chosen = legs.map { assignment[$0.chiave] ?? "" }
        if Set(chosen).count != chosen.count {
            errorMessage = "La stessa missione è scelta per due tratte."
            return
        }
        let client = ServerClient(endpoint: endpoint)
        var written = 0
        do {
            let files = try legs.indices.map { i in (i, chosen[i]) }
            let accessed = root.startAccessingSecurityScopedResource()
            defer { if accessed { root.stopAccessingSecurityScopedResource() } }
            for (i, mission) in files {
                let file = try await client.flightExport(format: .kmz, plan: planJSON, leg: i)
                let dest = root.appending(path: mission).appending(path: "\(mission).kmz")
                try file.data.write(to: dest, options: .atomic)
                written += 1
            }
            folder.refresh()
            copyMessage = "Copiate \(written) tratte. Riapri DJI Fly: le trovi nella libreria delle missioni."
        } catch {
            errorMessage = "Dopo \(written) tratte: \(error.localizedDescription)"
        }
    }

    /// Le missioni più recenti alle prime tratte, come fa il pianificatore.
    private func refreshAssignment() {
        var next = assignment
        for (i, leg) in legs.enumerated() where (next[leg.chiave] ?? "").isEmpty {
            next[leg.chiave] = i < folder.missions.count ? folder.missions[i].id : ""
        }
        assignment = next
    }
}

private struct ShareItem: Identifiable {
    let url: URL
    var id: String { url.path }
}

/// Una missione salvata da DJI Fly: la cartella `<uuid>` con dentro `<uuid>.kmz`.
struct DJIFlyMission: Identifiable, Hashable {
    let id: String          // il nome della cartella
    let modified: Date?
    let size: Int

    var label: String {
        let short = String(id.prefix(8)) + "…"
        guard let modified else { return short }
        return short + " · " + modified.formatted(date: .abbreviated, time: .shortened)
    }
}

/// La cartella `wayline_mission` scelta nell'app File, con accesso che sopravvive al riavvio (bookmark).
struct DJIFlyFolder {
    private(set) var url: URL?
    private(set) var missions: [DJIFlyMission] = []

    mutating func open(_ url: URL, remember key: String) {
        self.url = url
        if let data = try? url.bookmarkData() {
            UserDefaults.standard.set(data, forKey: key)
        }
        refresh()
    }

    mutating func restore(_ key: String) {
        guard let data = UserDefaults.standard.data(forKey: key) else { return }
        var stale = false
        if let url = try? URL(resolvingBookmarkData: data, bookmarkDataIsStale: &stale) {
            self.url = url
            refresh()
        }
    }

    /// Le missioni dentro la cartella, dalla più recente: solo le sottocartelle col loro KMZ omonimo.
    mutating func refresh() {
        guard let url else { missions = []; return }
        let accessed = url.startAccessingSecurityScopedResource()
        defer { if accessed { url.stopAccessingSecurityScopedResource() } }
        let fm = FileManager.default
        let keys: [URLResourceKey] = [.isDirectoryKey]
        let subfolders = (try? fm.contentsOfDirectory(at: url, includingPropertiesForKeys: keys)) ?? []
        var found: [DJIFlyMission] = []
        for sub in subfolders {
            guard (try? sub.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) == true else { continue }
            let kmz = sub.appending(path: "\(sub.lastPathComponent).kmz")
            guard let attrs = try? fm.attributesOfItem(atPath: kmz.path) else { continue }
            found.append(DJIFlyMission(id: sub.lastPathComponent, modified: attrs[.modificationDate] as? Date,
                                       size: (attrs[.size] as? Int) ?? 0))
        }
        missions = found.sorted { ($0.modified ?? .distantPast) > ($1.modified ?? .distantPast) }
    }
}
