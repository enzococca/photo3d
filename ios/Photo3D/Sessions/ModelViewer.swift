import Photo3DCore
import SceneKit
import SwiftUI
import UniformTypeIdentifiers

extension URL: @retroactive Identifiable {
    public var id: String { absoluteString }
}

/// Mostra il modello ricostruito, girabile con le dita; con la modalità Profilo
/// due tocchi tagliano una sezione 2D lungo la linea, come la vedi.
struct ModelViewer: View {
    let url: URL                    // model.obj nella cartella con mtl e texture
    @Environment(\.dismiss) private var dismiss
    @State private var scene: SCNScene?
    @State private var error: String?
    @State private var background = Color.white
    @State private var pickMode = false
    @State private var picked: [SCNVector3] = []
    @State private var profile: ProfileData?
    @State private var board: [ProfileData] = []
    @State private var showBoard = false
    @State private var computing = false

    var body: some View {
        NavigationStack {
            Group {
                if let scene {
                    SceneKitView(scene: scene, background: UIColor(background),
                                 pickMode: pickMode) { point, camera in
                        pickedPoint(point, camera: camera, in: scene)
                    }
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
                ToolbarItem(placement: .topBarLeading) {
                    Button {
                        pickMode.toggle()
                        if !pickMode { clearMarkers() }
                    } label: {
                        Image(systemName: pickMode ? "scissors.circle.fill" : "scissors")
                    }
                    .disabled(scene == nil)
                }
                ToolbarItem(placement: .topBarLeading) {
                    if !board.isEmpty {
                        Button { showBoard = true } label: {
                            Label("Tavola", systemImage: "rectangle.grid.1x2")
                        }
                    }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } }
            }
            .safeAreaInset(edge: .bottom) {
                if computing {
                    ProgressView("Calcolo il profilo…").padding(8)
                        .frame(maxWidth: .infinity).background(.thinMaterial)
                } else if pickMode {
                    Text("Tocca due punti sul modello: il profilo taglia lungo la linea, come la vedi.")
                        .font(.footnote).multilineTextAlignment(.center)
                        .padding(8).frame(maxWidth: .infinity).background(.thinMaterial)
                }
            }
            .onChange(of: background) { _, color in
                scene?.background.contents = UIColor(color)
            }
            .sheet(item: $profile) { data in
                ProfileView(data: data) { done in
                    var entry = done
                    entry.number = board.count + 1
                    board.append(entry)
                }
            }
            .sheet(isPresented: $showBoard) { BoardView(profiles: $board) }
            .task { await load() }
        }
    }

    private func pickedPoint(_ p: SCNVector3, camera: CameraFrame, in scene: SCNScene) {
        guard picked.count < 2, !computing else { return }
        picked.append(p)
        let (_, radius) = scene.rootNode.boundingSphere
        let marker = SCNNode(geometry: SCNSphere(radius: CGFloat(max(radius, 0.01)) * 0.012))
        marker.geometry?.firstMaterial?.diffuse.contents = UIColor.systemYellow
        marker.geometry?.firstMaterial?.emission.contents = UIColor.systemYellow
        marker.name = "p3dMarker"
        marker.position = p
        scene.rootNode.addChildNode(marker)
        guard picked.count == 2 else { return }
        let a = SIMD3<Float>(picked[0].x, picked[0].y, picked[0].z)
        let b = SIMD3<Float>(picked[1].x, picked[1].y, picked[1].z)
        computing = true
        Task.detached(priority: .userInitiated) {
            let data = ProfileMath.section(of: scene, from: a, to: b, camera: camera)
            await MainActor.run {
                computing = false
                pickMode = false
                clearMarkers()
                profile = data
            }
        }
    }

    private func clearMarkers() {
        picked = []
        scene?.rootNode.childNodes(passingTest: { n, _ in n.name == "p3dMarker" })
            .forEach { $0.removeFromParentNode() }
    }

    private func load() async {
        let objURL = url
        let result: Result<SCNScene, Error> = await Task.detached(priority: .userInitiated) {
            do {
                let scene = try SCNScene(url: objURL, options: [.checkConsistency: false])
                Self.fixMetashapeMaterials(in: scene, next: objURL)
                Self.recenterAndFrame(scene)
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

    /// Il modello viene RICENTRATO nell'origine e inquadrato da una camera esplicita:
    /// senza, un modello lontano dall'origine (es. OBJ georeferenziato di ODM) orbita
    /// attorno a un punto che non è il suo — e sembra un'immagine statica.
    nonisolated static func recenterAndFrame(_ scene: SCNScene) {
        let container = SCNNode()
        for child in scene.rootNode.childNodes { container.addChildNode(child) }
        scene.rootNode.addChildNode(container)
        let (center, radius) = container.boundingSphere
        container.pivot = SCNMatrix4MakeTranslation(center.x, center.y, center.z)
        let r = max(radius, 0.01)
        let camera = SCNCamera()
        camera.zNear = Double(r) / 500
        camera.zFar = Double(r) * 50
        let camNode = SCNNode()
        camNode.camera = camera
        camNode.position = SCNVector3(0, 0, r * 2.4)
        scene.rootNode.addChildNode(camNode)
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

/// SCNView con controllo camera di serie e, a richiesta, tocchi che pescano punti sul modello.
struct SceneKitView: UIViewRepresentable {
    let scene: SCNScene
    let background: UIColor
    let pickMode: Bool
    let onPick: (SCNVector3, CameraFrame) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onPick: onPick) }

    func makeUIView(context: Context) -> SCNView {
        let view = SCNView()
        view.scene = scene
        view.allowsCameraControl = true
        view.autoenablesDefaultLighting = true
        view.backgroundColor = background
        let tap = UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.tapped(_:)))
        view.addGestureRecognizer(tap)
        context.coordinator.view = view
        return view
    }

    func updateUIView(_ view: SCNView, context: Context) {
        if view.scene !== scene { view.scene = scene }
        view.backgroundColor = background
        context.coordinator.pickMode = pickMode
        context.coordinator.onPick = onPick
    }

    final class Coordinator: NSObject {
        weak var view: SCNView?
        var pickMode = false
        var onPick: (SCNVector3, CameraFrame) -> Void

        init(onPick: @escaping (SCNVector3, CameraFrame) -> Void) { self.onPick = onPick }

        @objc func tapped(_ g: UITapGestureRecognizer) {
            guard pickMode, let view else { return }
            let hits = view.hitTest(g.location(in: view), options: [
                SCNHitTestOption.searchMode: SCNHitTestSearchMode.closest.rawValue,
            ])
            guard let hit = hits.first else { return }
            let pov = view.pointOfView
            let frame = CameraFrame(right: pov?.simdWorldRight ?? SIMD3<Float>(1, 0, 0),
                                    up: pov?.simdWorldUp ?? SIMD3<Float>(0, 1, 0),
                                    forward: pov?.simdWorldFront ?? SIMD3<Float>(0, 0, -1))
            onPick(hit.worldCoordinates, frame)
        }
    }
}
