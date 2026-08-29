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
