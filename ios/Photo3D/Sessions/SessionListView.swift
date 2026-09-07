import Photo3DCore
import SwiftUI

struct SessionListView: View {
    @Environment(SessionStore.self) private var store
    @Environment(AppSettings.self) private var settings
    @Environment(ServerDiscovery.self) private var discovery
    @State private var showNewSession = false
    @State private var showSettings = false
    @State private var showServerBrowser = false
    @State private var showDrone = false
    @State private var path: [UUID] = []
    @State private var capturing: CaptureSession?
    @State private var importing: CaptureSession?
    @State private var importingFiles: CaptureSession?

    var body: some View {
        NavigationStack(path: $path) {
            List {
                Section { ServerStatusBar() }
                Section { UpdateBanner() }
                Section("Sessioni") {
                    if store.sessions.isEmpty {
                        ContentUnavailableView(
                            "Nessuna sessione", systemImage: "camera",
                            description: Text("Tocca + per iniziare a fotografare un oggetto.")
                        )
                    }
                    ForEach(store.sessions) { session in
                        NavigationLink(value: session.id) { SessionRow(session: session) }
                    }
                    .onDelete { offsets in
                        offsets.map { store.sessions[$0] }.forEach(store.delete)
                    }
                }
            }
            .navigationTitle("Photo3D")
            .navigationDestination(for: UUID.self) { id in SessionDetailView(sessionID: id) }
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { showSettings = true } label: { Image(systemName: "gearshape") }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showServerBrowser = true } label: { Image(systemName: "externaldrive.badge.wifi") }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showDrone = true } label: { Image(systemName: "airplane") }
                        .accessibilityLabel("Drone")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showNewSession = true } label: { Image(systemName: "plus") }
                }
            }
            .sheet(isPresented: $showNewSession) {
                NewSessionSheet { session, start in
                    switch start {
                    case .capture: capturing = session
                    case .library: importing = session
                    case .files: importingFiles = session
                    }
                }
            }
            .fullScreenCover(item: $capturing) { session in
                CaptureView(sessionID: session.id)
            }
            .sheet(item: $importing) { session in
                PhotoImporter { datas in
                    for data in datas { _ = try? store.addPhoto(to: session.id, data: data) }
                    if var s = store.session(id: session.id) { s.localStatus = .captured; store.update(s) }
                }
            }
            .sheet(item: $importingFiles) { session in
                FileImporter { datas in
                    for data in datas { _ = try? store.addPhoto(to: session.id, data: data) }
                    if var s = store.session(id: session.id) { s.localStatus = .captured; store.update(s) }
                }
            }
            .sheet(isPresented: $showSettings) { SettingsView() }
            .sheet(isPresented: $showServerBrowser) {
                ServerSessionsSheet(endpoint: settings.endpoint(discovered: discovery.servers)) { id in
                    path = [id]
                }
            }
            .sheet(isPresented: $showDrone) {
                DroneView(endpoint: settings.endpoint(discovered: discovery.servers))
            }
        }
        .task {
            discovery.start()
            #if DEBUG
            // Ganci per gli screenshot automatici dal simulatore (non attivi in produzione).
            let env = ProcessInfo.processInfo.environment
            if let raw = env["P3D_OPEN_SESSION"], let id = UUID(uuidString: raw) {
                try? await Task.sleep(for: .seconds(1))
                path = [id]
            } else if env["P3D_OPEN"] == "settings" {
                try? await Task.sleep(for: .seconds(1))
                showSettings = true
            } else if env["P3D_OPEN"] == "new" {
                try? await Task.sleep(for: .seconds(1))
                showNewSession = true
            }
            #endif
        }
    }
}

struct SessionRow: View {
    let session: CaptureSession

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(session.name).font(.headline)
            HStack {
                Text(session.createdAt.formatted(date: .abbreviated, time: .shortened))
                Text("·")
                Text("\(session.photoCount) foto")
                Spacer()
                Text(LocalizedStringKey(session.localStatus.label))
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 8).padding(.vertical, 3)
                    .background(.thinMaterial, in: Capsule())
            }
            .font(.subheadline)
            .foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }
}

struct ServerStatusBar: View {
    @Environment(ServerDiscovery.self) private var discovery
    @Environment(AppSettings.self) private var settings
    @State private var health: ServerHealth?
    @State private var unreachable = false

    private var endpoint: ServerEndpoint? { settings.endpoint(discovered: discovery.servers) }

    var body: some View {
        HStack(spacing: 12) {
            Circle().fill(color).frame(width: 10, height: 10)
            VStack(alignment: .leading, spacing: 2) {
                title.font(.headline)
                subtitle.font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }
        }
        .task(id: endpoint) { await poll() }
    }

    private var color: Color {
        if health != nil { return .green }
        return endpoint == nil ? .red : (unreachable ? .orange : .gray)
    }

    private var title: Text {
        if let health { return Text("Mac: \(health.name)") }
        if let endpoint {
            return unreachable ? Text("Server non raggiungibile") : Text("Connessione a \(endpoint.displayName)…")
        }
        return settings.serverMode == .manual ? Text("Indirizzo manuale non impostato") : Text("Nessun Mac trovato")
    }

    private var subtitle: Text {
        if let health {
            return health.metashapeAvailable
                ? Text("Salva in \(health.root)")
                : Text("Salva in \(health.root) — Metashape non trovato!")
        }
        return Text("Avvia `uv run photo3d-server` sul Mac, stessa rete Wi‑Fi.")
    }

    private func poll() async {
        health = nil
        unreachable = false
        guard let endpoint else { return }
        let client = ServerClient(endpoint: endpoint)
        while !Task.isCancelled {
            do {
                health = try await client.health()
                unreachable = false
            } catch {
                health = nil
                unreachable = true
            }
            try? await Task.sleep(for: .seconds(5))
        }
    }
}
