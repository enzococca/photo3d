import Photo3DCore
import SwiftUI

struct SessionListView: View {
    @Environment(SessionStore.self) private var store
    @Environment(AppSettings.self) private var settings
    @State private var showNewSession = false
    @State private var showSettings = false
    @State private var capturing: CaptureSession?

    var body: some View {
        NavigationStack {
            List {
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
                    Button { showNewSession = true } label: { Image(systemName: "plus") }
                }
            }
            .sheet(isPresented: $showNewSession) {
                NewSessionSheet { session in capturing = session }
            }
            .fullScreenCover(item: $capturing) { session in
                CaptureView(sessionID: session.id)
            }
            .sheet(isPresented: $showSettings) { SettingsView() }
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
                Text(session.localStatus.label)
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
