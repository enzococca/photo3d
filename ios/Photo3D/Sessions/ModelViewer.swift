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
    var cloudRequest: URLRequest?   // nuvola di punti colorata, scaricata solo se la chiedi
    @Environment(\.dismiss) private var dismiss
    @State private var scene: SCNScene?
    @State private var sceneNuvola: SCNScene?
    @State private var modo: ModoVista = .mesh
    @State private var caricoNuvola = false
    @State private var frazioneNuvola: Double?
    @State private var erroreNuvola: String?

    enum ModoVista: String, CaseIterable { case mesh = "Mesh", nuvola = "Nuvola" }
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
                if modo == .nuvola, let sceneNuvola {
                    SceneKitView(scene: sceneNuvola, background: UIColor(background),
                                 pickMode: false) { _, _ in }
                } else if modo == .nuvola, caricoNuvola {
                    if let frazioneNuvola {
                        ProgressView(value: frazioneNuvola) { Text("Scarico la nuvola…") }
                            .frame(maxWidth: 280)
                    } else {
                        ProgressView("Scarico la nuvola…")
                    }
                } else if modo == .nuvola, let erroreNuvola {
                    ContentUnavailableView("Nuvola non disponibile", systemImage: "aqi.medium",
                                           description: Text(erroreNuvola))
                } else if let scene {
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
                ToolbarItem(placement: .principal) {
                    if cloudRequest != nil || nuvolaInCache != nil {
                        Picker("Vista", selection: $modo) {
                            ForEach(ModoVista.allCases, id: \.self) { Text($0.rawValue) }
                        }
                        .pickerStyle(.segmented)
                        .frame(maxWidth: 220)
                        .onChange(of: modo) { _, nuovo in
                            if nuovo == .nuvola { Task { await caricaNuvola() } }
                        }
                    }
                }
                ToolbarItem(placement: .topBarLeading) {
                    Button {
                        pickMode.toggle()
                        if !pickMode { clearMarkers() }
                    } label: {
                        Image(systemName: pickMode ? "scissors.circle.fill" : "scissors")
                    }
                    .disabled(scene == nil || modo == .nuvola)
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
                    board.append(done)
                    renumberAndMark()
                }
            }
            .sheet(isPresented: $showBoard) { BoardView(profiles: $board) }
            .onChange(of: board.map(\.id)) { _, _ in renumberAndMark() }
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

    /// Rinumera le sezioni (A, B, C…) e ridisegna sul modello le linee di taglio con le
    /// etichette alle estremità (A e A1), come in una tavola di scavo.
    private func renumberAndMark() {
        for i in board.indices { board[i].number = i + 1 }
        guard let scene else { return }
        scene.rootNode.childNodes(passingTest: { n, _ in n.name?.hasPrefix("p3dSection-") == true })
            .forEach { $0.removeFromParentNode() }
        let (_, radius) = scene.rootNode.boundingSphere
        for p in board {
            scene.rootNode.addChildNode(Self.sectionLineNode(for: p, radius: CGFloat(max(radius, 0.01))))
        }
    }

    nonisolated static func sectionLineNode(for p: ProfileData, radius: CGFloat) -> SCNNode {
        let group = SCNNode()
        group.name = "p3dSection-\(p.id)"
        let dist = simd_length(p.b - p.a)
        let line = SCNNode(geometry: SCNCylinder(radius: radius * 0.004, height: CGFloat(dist)))
        line.geometry?.firstMaterial?.diffuse.contents = UIColor.systemRed
        line.geometry?.firstMaterial?.emission.contents = UIColor.systemRed
        line.simdPosition = (p.a + p.b) / 2
        if dist > 1e-6 {
            line.simdOrientation = simd_quatf(from: SIMD3<Float>(0, 1, 0), to: simd_normalize(p.b - p.a))
        }
        group.addChildNode(line)
        for (pos, label) in [(p.a, p.letter), (p.b, p.letter + "1")] {
            let dot = SCNNode(geometry: SCNSphere(radius: radius * 0.009))
            dot.geometry?.firstMaterial?.diffuse.contents = UIColor.systemRed
            dot.geometry?.firstMaterial?.emission.contents = UIColor.systemRed
            dot.simdPosition = pos
            group.addChildNode(dot)
            let text = SCNText(string: label, extrusionDepth: 0)
            text.font = UIFont.boldSystemFont(ofSize: 11)
            text.flatness = 0.3
            text.firstMaterial?.diffuse.contents = UIColor.systemRed
            text.firstMaterial?.emission.contents = UIColor.systemRed
            let tn = SCNNode(geometry: text)
            let s = Float(radius) * 0.005
            tn.simdScale = SIMD3(s, s, s)
            tn.simdPosition = pos + SIMD3<Float>(0, Float(radius) * 0.03, 0)
            tn.constraints = [SCNBillboardConstraint()]
            group.addChildNode(tn)
        }
        return group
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

    /// Nuvola già scaricata accanto all'obj, se c'è.
    private var nuvolaInCache: URL? {
        let f = url.deletingLastPathComponent().appending(path: "nuvola.ply")
        return FileManager.default.fileExists(atPath: f.path) ? f : nil
    }

    private func caricaNuvola() async {
        guard sceneNuvola == nil, !caricoNuvola else { return }
        caricoNuvola = true
        defer { caricoNuvola = false }
        do {
            let file: URL
            if let pronta = nuvolaInCache {
                file = pronta
            } else if let richiesta = cloudRequest {
                // byte per byte, così la barra dice la verità anche sul tunnel lento
                let (flusso, risposta) = try await URLSession.shared.bytes(for: richiesta)
                guard (risposta as? HTTPURLResponse)?.statusCode == 200 else {
                    throw URLError(.fileDoesNotExist)
                }
                let attesi = risposta.expectedContentLength
                var dati = Data()
                if attesi > 0 { dati.reserveCapacity(Int(attesi)) }
                var daUltimo = 0
                for try await byte in flusso {
                    dati.append(byte)
                    daUltimo += 1
                    if daUltimo >= 262_144 {   // aggiorna la barra ogni 256 KB
                        daUltimo = 0
                        if attesi > 0 { frazioneNuvola = Double(dati.count) / Double(attesi) }
                    }
                }
                frazioneNuvola = nil
                let dest = url.deletingLastPathComponent().appending(path: "nuvola.ply")
                try dati.write(to: dest)
                file = dest
            } else {
                erroreNuvola = "Questa sessione non ha una nuvola esportata."
                return
            }
            let dati = try Data(contentsOf: file)
            let scena: SCNScene = try await Task.detached(priority: .userInitiated) {
                let nuvola = try NuvolaPLY.carica(da: dati)
                let scena = Self.scenaAPunti(nuvola)
                Self.recenterAndFrame(scena)
                return scena
            }.value
            scena.background.contents = UIColor(background)
            sceneNuvola = scena
            erroreNuvola = nil
        } catch {
            erroreNuvola = error.localizedDescription
        }
    }

    /// Geometria a punti con colore per vertice: la nuvola si mostra così com'è,
    /// senza luci (lightingModel constant) perché i colori sono già quelli veri.
    private static func scenaAPunti(_ nuvola: NuvolaPLY) -> SCNScene {
        let vertici = SCNGeometrySource(vertices: nuvola.punti.map { SCNVector3($0.x, $0.y, $0.z) })
        var sorgenti = [vertici]
        if let colori = nuvola.colori {
            let dati = colori.withUnsafeBufferPointer { Data(buffer: $0) }
            sorgenti.append(SCNGeometrySource(
                data: dati, semantic: .color, vectorCount: colori.count,
                usesFloatComponents: true, componentsPerVector: 3,
                bytesPerComponent: MemoryLayout<Float>.size, dataOffset: 0,
                dataStride: MemoryLayout<SIMD3<Float>>.stride))
        }
        let elemento = SCNGeometryElement(indices: Array(0..<Int32(nuvola.punti.count)),
                                          primitiveType: .point)
        elemento.pointSize = 4
        elemento.minimumPointScreenSpaceRadius = 1
        elemento.maximumPointScreenSpaceRadius = 8
        let geometria = SCNGeometry(sources: sorgenti, elements: [elemento])
        let materiale = SCNMaterial()
        materiale.lightingModel = .constant
        geometria.materials = [materiale]
        let scena = SCNScene()
        scena.rootNode.addChildNode(SCNNode(geometry: geometria))
        return scena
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
