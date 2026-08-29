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
    @State private var background = Color.white

    var body: some View {
        NavigationStack {
            Group {
                if let scene {
                    SceneView(scene: scene, options: [.allowsCameraControl, .autoenablesDefaultLighting])
                        .background(background)
                } else if let error {
                    ContentUnavailableView("Modello non leggibile", systemImage: "cube.transparent", description: Text(error))
                } else {
                    ProgressView("Carico il modello…")
                }
            }
            .ignoresSafeArea(edges: .bottom)
            .navigationTitle("Modello 3D")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    ColorPicker("Sfondo", selection: $background, supportsOpacity: false)
                        .labelsHidden()
                }
                ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } }
            }
            .onChange(of: background) { _, color in
                scene?.background.contents = UIColor(color)
            }
            .task { await load() }
        }
    }

    private func load() async {
        let objURL = url
        let result: Result<SCNScene, Error> = await Task.detached(priority: .userInitiated) {
            do {
                let scene = try SCNScene(url: objURL, options: [.checkConsistency: false])
                Self.fixMetashapeMaterials(in: scene, next: objURL)
                return .success(scene)
            } catch {
                return .failure(error)
            }
        }.value
        switch result {
        case .success(let s):
            s.background.contents = UIColor(background)
            scene = s
        case .failure(let e):
            error = e.localizedDescription
        }
    }

    /// L'.mtl di Metashape (`illum 0`) viene importato con **emissione bianca piena**, che brucia
    /// a bianco qualunque colore; e la texture arriva come *stringa* ("model.jpg") cercata nel
    /// bundle dell'app, quindi mai trovata. Qui: emissione a zero e immagine caricata dalla
    /// cartella del modello.
    nonisolated static func fixMetashapeMaterials(in scene: SCNScene, next objURL: URL) {
        let folder = objURL.deletingLastPathComponent()
        var cache: [String: UIImage] = [:]
        scene.rootNode.enumerateChildNodes { node, _ in
            guard let geometry = node.geometry else { return }
            for material in geometry.materials {
                material.emission.contents = UIColor.black
                material.selfIllumination.contents = UIColor.black
                material.lightingModel = .lambert
                material.isDoubleSided = true
                if material.diffuse.contents is UIImage { continue }
                var name = "model.jpg"
                if let text = material.diffuse.contents as? String, !text.isEmpty { name = text }
                let image: UIImage?
                if let cached = cache[name] {
                    image = cached
                } else {
                    image = UIImage(contentsOfFile: folder.appending(path: name).path)
                        ?? UIImage(contentsOfFile: folder.appending(path: "model.jpg").path)
                    if let image { cache[name] = image }
                }
                if let image { material.diffuse.contents = image }
            }
        }
    }
}

/// Scarica i file del modello (obj+mtl+texture) in una cartella temporanea, pronti per SceneKit.
@MainActor @Observable
final class ModelDownloader {
    enum State: Equatable { case idle, downloading(Int, Int), ready(URL), failed(String) }
    private(set) var state: State = .idle

    var isBusy: Bool { if case .downloading = state { return true }; return false }

    /// Avanzamento in byte del file in corso (0…1): senza, un obj da 17 MB su Wi-Fi lenta
    /// sembrava "fermo 0 su 3" per minuti.
    private(set) var fraction: Double = 0

    func fetch(sessionID: UUID, endpoint: ServerEndpoint, cacheDir: URL? = nil) {
        guard !isBusy else { return }
        if let cacheDir {
            let cached = cacheDir.appending(path: "model.obj")
            if FileManager.default.fileExists(atPath: cached.path) {
                state = .ready(cached)      // già scaricato: niente rete
                return
            }
        }
        let names = ["model.obj", "model.mtl", "model.jpg"]
        state = .downloading(0, names.count)
        fraction = 0
        Task {
            do {
                let client = ServerClient(endpoint: endpoint)
                let dir = cacheDir ?? FileManager.default.temporaryDirectory.appending(path: "model-\(sessionID.uuidString)")
                try? FileManager.default.removeItem(at: dir)
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                var done = 0
                for name in names {
                    fraction = 0
                    let (tmp, response) = try await Self.download(
                        client.modelFileRequest(sessionID: sessionID, filename: name)) { [weak self] p in
                        Task { @MainActor in self?.fraction = p }
                    }
                    let code = response.statusCode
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

    /// Download con avanzamento osservato via `task.progress` (l'API async non lo espone).
    private static func download(_ request: URLRequest,
                                 onProgress: @escaping @Sendable (Double) -> Void)
        async throws -> (URL, HTTPURLResponse) {
        try await withCheckedThrowingContinuation { cont in
            let task = URLSession.shared.downloadTask(with: request) { tmp, response, error in
                if let error {
                    cont.resume(throwing: error)
                } else if let tmp, let http = response as? HTTPURLResponse {
                    // il file temporaneo muore col completion handler: va spostato subito
                    let safe = FileManager.default.temporaryDirectory
                        .appending(path: "dl-\(UUID().uuidString)")
                    do {
                        try FileManager.default.moveItem(at: tmp, to: safe)
                        cont.resume(returning: (safe, http))
                    } catch {
                        cont.resume(throwing: error)
                    }
                } else {
                    cont.resume(throwing: URLError(.badServerResponse))
                }
            }
            let observation = task.progress.observe(\.fractionCompleted) { p, _ in
                onProgress(p.fractionCompleted)
            }
            task.resume()
            _ = observation   // tenuta viva dalla chiusura del task
        }
    }
}
