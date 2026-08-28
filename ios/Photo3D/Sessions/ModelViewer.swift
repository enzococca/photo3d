import Photo3DCore
import SceneKit
import SwiftUI
import UniformTypeIdentifiers

extension URL: @retroactive Identifiable {
    public var id: String { absoluteString }
}

/// Mostra il modello ricostruito (OBJ + texture) girabile con le dita.
struct ModelViewer: View {
    let url: URL                    // cartella con model.obj/mtl/jpg già scompattati
    @Environment(\.dismiss) private var dismiss
    @State private var scene: SCNScene?
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Group {
                if let scene {
                    SceneView(scene: scene, options: [.allowsCameraControl, .autoenablesDefaultLighting])
                        .background(Color.black)
                } else if let error {
                    ContentUnavailableView("Modello non leggibile", systemImage: "cube.transparent", description: Text(error))
                } else {
                    ProgressView("Carico il modello…")
                }
            }
            .ignoresSafeArea(edges: .bottom)
            .navigationTitle("Modello 3D")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } } }
            .task { await load() }
        }
    }

    private func load() async {
        let objURL = url
        let result: Result<SCNScene, Error> = await Task.detached(priority: .userInitiated) {
            do { return .success(try SCNScene(url: objURL, options: [.checkConsistency: false])) }
            catch { return .failure(error) }
        }.value
        switch result {
        case .success(let s):
            s.background.contents = UIColor.black
            scene = s
        case .failure(let e):
            error = e.localizedDescription
        }
    }
}

/// Scarica i file del modello (obj+mtl+texture) in una cartella temporanea, pronti per SceneKit.
@MainActor @Observable
final class ModelDownloader {
    enum State: Equatable { case idle, downloading(Int, Int), ready(URL), failed(String) }
    private(set) var state: State = .idle

    var isBusy: Bool { if case .downloading = state { return true }; return false }

    func fetch(sessionID: UUID, endpoint: ServerEndpoint) {
        guard !isBusy else { return }
        let names = ["model.obj", "model.mtl", "model.jpg"]
        state = .downloading(0, names.count)
        Task {
            do {
                let client = ServerClient(endpoint: endpoint)
                let dir = FileManager.default.temporaryDirectory.appending(path: "model-\(sessionID.uuidString)")
                try? FileManager.default.removeItem(at: dir)
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                var done = 0
                for name in names {
                    let (tmp, response) = try await URLSession.shared.download(
                        for: client.modelFileRequest(sessionID: sessionID, filename: name))
                    let code = (response as? HTTPURLResponse)?.statusCode ?? 0
                    if code == 404 && name != "model.obj" {
                        continue          // mtl/texture possono mancare: il modello resta visibile
                    }
                    guard (200..<300).contains(code) else { throw ServerClientError.httpStatus(code, name) }
                    try FileManager.default.moveItem(at: tmp, to: dir.appending(path: name))
                    done += 1
                    state = .downloading(done, names.count)
                }
                let obj = dir.appending(path: "model.obj")
                guard FileManager.default.fileExists(atPath: obj.path) else {
                    throw ServerClientError.httpStatus(404, "model.obj non disponibile")
                }
                state = .ready(obj)
            } catch {
                state = .failed(error.localizedDescription)
            }
        }
    }

    func reset() { state = .idle }
}
