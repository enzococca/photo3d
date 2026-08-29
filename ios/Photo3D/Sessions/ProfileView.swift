import SceneKit
import SwiftUI

/// Orientamento della camera al momento del secondo tocco.
struct CameraFrame {
    var right: SIMD3<Float>
    var up: SIMD3<Float>
    var forward: SIMD3<Float>
}

/// Un profilo tagliato: due modalità, misure, estremità 3D e nome da tavola (A–A1, B–B1…).
struct ProfileData: Identifiable {
    enum Mode: String, CaseIterable, Identifiable {
        case parallel   // piano PARALLELO allo schermo: il profilo come lo vedi (vasi)
        case along      // piano che contiene la linea e la vista: sezione lungo la linea (terreni)
        var id: String { rawValue }
        var label: String {
            switch self {
            case .parallel: "Come lo vedo"
            case .along: "Lungo la linea"
            }
        }
    }

    let id = UUID()
    let segments: [Mode: [(CGPoint, CGPoint)]]
    let lineLength: Double
    let a: SIMD3<Float>
    let b: SIMD3<Float>
    var mode: Mode = .parallel
    var number = 1
    var showDimensions = true

    var current: [(CGPoint, CGPoint)] { segments[mode] ?? [] }

    /// A, B, … Z, poi A1, B1, …: la lettera della sezione; le estremità sono X e X1.
    var letter: String {
        let idx = max(number - 1, 0)
        let base = String(UnicodeScalar(65 + idx % 26)!)
        let cycle = idx / 26
        return cycle == 0 ? base : "\(base)\(cycle)"
    }

    var title: String { "Sezione \(letter)–\(letter)1" }

    var extent: (width: Double, height: Double) {
        var minX = Double.infinity, maxX = -Double.infinity
        var minY = Double.infinity, maxY = -Double.infinity
        for (p, q) in current {
            minX = min(minX, p.x, q.x); maxX = max(maxX, p.x, q.x)
            minY = min(minY, p.y, q.y); maxY = max(maxY, p.y, q.y)
        }
        guard maxX > minX else { return (0, 0) }
        return (maxX - minX, maxY - minY)
    }
}

enum ProfileMath {
    /// Entrambi i tagli in un passaggio: gli assi 2D sono ancorati alla CAMERA
    /// (x = destra, y = alto), così il disegno non esce mai capovolto.
    nonisolated static func section(of scene: SCNScene, from a: SIMD3<Float>, to b: SIMD3<Float>,
                                    camera: CameraFrame) -> ProfileData {
        let tris = triangles(in: scene)
        let ab = b - a
        let mid = (a + b) / 2

        let parallel = slice(tris, origin: mid, normal: camera.forward,
                             xAxis: camera.right, yAxis: camera.up)

        var n = simd_cross(ab, camera.forward)
        if simd_length(n) < 1e-8 { n = simd_cross(ab, camera.up) }
        if simd_length(n) < 1e-8 { n = SIMD3<Float>(0, 0, 1) }
        n = simd_normalize(n)
        var u = simd_normalize(ab)
        if simd_dot(u, camera.right) < 0 { u = -u }
        var v = simd_normalize(simd_cross(n, u))
        if simd_dot(v, camera.up) < -0.05 {
            v = -v
        } else if abs(simd_dot(v, camera.up)) <= 0.05, simd_dot(v, camera.forward) > 0 {
            v = -v      // asse quasi in profondita': il "vicino a te" va in alto
        }
        let along = slice(tris, origin: a, normal: n, xAxis: u, yAxis: v)

        return ProfileData(segments: [.parallel: parallel, .along: along],
                           lineLength: Double(simd_length(ab)), a: a, b: b)
    }

    nonisolated private static func slice(_ tris: [(SIMD3<Float>, SIMD3<Float>, SIMD3<Float>)],
                                          origin: SIMD3<Float>, normal: SIMD3<Float>,
                                          xAxis: SIMD3<Float>, yAxis: SIMD3<Float>) -> [(CGPoint, CGPoint)] {
        var out: [(CGPoint, CGPoint)] = []
        for (p0, p1, p2) in tris {
            let d = [simd_dot(p0 - origin, normal), simd_dot(p1 - origin, normal), simd_dot(p2 - origin, normal)]
            let pts = [p0, p1, p2]
            var crossings: [SIMD3<Float>] = []
            for i in 0..<3 {
                let j = (i + 1) % 3
                if (d[i] < 0) != (d[j] < 0) {
                    let t = d[i] / (d[i] - d[j])
                    crossings.append(pts[i] + (pts[j] - pts[i]) * t)
                }
            }
            if crossings.count == 2 {
                func flat(_ p: SIMD3<Float>) -> CGPoint {
                    CGPoint(x: CGFloat(simd_dot(p - origin, xAxis)),
                            y: CGFloat(simd_dot(p - origin, yAxis)))
                }
                out.append((flat(crossings[0]), flat(crossings[1])))
            }
        }
        return out
    }

    nonisolated static func triangles(in scene: SCNScene) -> [(SIMD3<Float>, SIMD3<Float>, SIMD3<Float>)] {
        var tris: [(SIMD3<Float>, SIMD3<Float>, SIMD3<Float>)] = []
        scene.rootNode.enumerateHierarchy { node, _ in
            guard let geometry = node.geometry,
                  let source = geometry.sources(for: .vertex).first else { return }
            let wt = node.simdWorldTransform
            let stride = source.dataStride
            let offset = source.dataOffset
            var verts = [SIMD3<Float>]()
            verts.reserveCapacity(source.vectorCount)
            source.data.withUnsafeBytes { raw in
                for i in 0..<source.vectorCount {
                    let base = offset + i * stride
                    let x = raw.loadUnaligned(fromByteOffset: base, as: Float.self)
                    let y = raw.loadUnaligned(fromByteOffset: base + 4, as: Float.self)
                    let z = raw.loadUnaligned(fromByteOffset: base + 8, as: Float.self)
                    let w = wt * SIMD4<Float>(x, y, z, 1)
                    verts.append(SIMD3(w.x, w.y, w.z))
                }
            }
            for element in geometry.elements where element.primitiveType == .triangles {
                let size = element.bytesPerIndex
                element.data.withUnsafeBytes { raw in
                    for t in 0..<element.primitiveCount {
                        var ids = [0, 0, 0]
                        for k in 0..<3 {
                            let off = (t * 3 + k) * size
                            ids[k] = size == 2
                                ? Int(raw.loadUnaligned(fromByteOffset: off, as: UInt16.self))
                                : Int(raw.loadUnaligned(fromByteOffset: off, as: UInt32.self))
                        }
                        if ids.allSatisfy({ $0 < verts.count }) {
                            tris.append((verts[ids[0]], verts[ids[1]], verts[ids[2]]))
                        }
                    }
                }
            }
        }
        return tris
    }
}

/// La sezione 2D: scelta del taglio, quote accendibili, condivisione, aggiunta alla tavola.
struct ProfileView: View {
    @State var data: ProfileData
    var onAddToBoard: ((ProfileData) -> Void)?
    @Environment(\.dismiss) private var dismiss
    @State private var shareImage: Image?

    var body: some View {
        NavigationStack {
            VStack(spacing: 10) {
                Picker("Taglio", selection: $data.mode) {
                    ForEach(ProfileData.Mode.allCases) { Text(LocalizedStringKey($0.label)).tag($0) }
                }
                .pickerStyle(.segmented)
                .padding(.horizontal)
                if data.current.isEmpty {
                    ContentUnavailableView("Nessuna intersezione lungo questa linea.",
                                           systemImage: "scissors")
                } else {
                    ProfileCanvas(data: data)
                        .background(Color.white)
                        .clipShape(RoundedRectangle(cornerRadius: 8))
                        .padding(.horizontal)
                    if data.showDimensions {
                        let ext = data.extent
                        HStack(spacing: 14) {
                            measure("Larghezza", ext.width)
                            measure("Altezza", ext.height)
                            measure("Linea A–B", data.lineLength)
                        }
                        .font(.footnote)
                        Text("(metri, se il modello è in scala)").font(.caption2).foregroundStyle(.secondary)
                    }
                }
            }
            .navigationTitle(Text(verbatim: data.title))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } }
                ToolbarItem(placement: .topBarLeading) {
                    if let shareImage {
                        ShareLink(item: shareImage, preview: SharePreview("Sezione", image: shareImage))
                    }
                }
                ToolbarItem(placement: .topBarLeading) {
                    Button {
                        data.showDimensions.toggle()
                    } label: {
                        Image(systemName: data.showDimensions ? "ruler.fill" : "ruler")
                    }
                }
                ToolbarItem(placement: .topBarLeading) {
                    if onAddToBoard != nil {
                        Button {
                            onAddToBoard?(data)
                            dismiss()
                        } label: { Label("Aggiungi alla tavola", systemImage: "rectangle.stack.badge.plus") }
                    }
                }
            }
            .task(id: "\(data.mode.rawValue)-\(data.showDimensions)") { renderShareImage() }
        }
    }

    private func measure(_ label: LocalizedStringKey, _ value: Double) -> some View {
        HStack(spacing: 4) {
            Text(label).foregroundStyle(.secondary)
            Text(verbatim: String(format: "%.3f", value)).monospacedDigit()
        }
    }

    @MainActor private func renderShareImage() {
        let ext = data.extent
        let content = VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: data.title)
                .font(.system(size: 30, weight: .semibold)).foregroundStyle(.black)
            ProfileCanvas(data: data).frame(width: 1600, height: 1000)
            if data.showDimensions {
                Text(verbatim: String(format: "L %.3f × H %.3f — linea %.3f",
                                      ext.width, ext.height, data.lineLength))
                    .font(.system(size: 28, design: .monospaced)).foregroundStyle(.black)
            }
        }
        .padding(24)
        .background(Color.white)
        let renderer = ImageRenderer(content: content)
        renderer.scale = 2
        if let ui = renderer.uiImage { shareImage = Image(uiImage: ui) }
    }
}

/// Disegno della sezione, con le quote solo se richieste.
struct ProfileCanvas: View {
    let data: ProfileData

    var body: some View {
        Canvas { context, size in
            Self.draw(data: data, in: &context, size: size)
        }
        .aspectRatio(1.6, contentMode: .fit)
    }

    nonisolated static func draw(data: ProfileData, in context: inout GraphicsContext, size: CGSize) {
        let segs = data.current
        guard !segs.isEmpty else { return }
        var minX = Double.infinity, maxX = -Double.infinity
        var minY = Double.infinity, maxY = -Double.infinity
        for (p, q) in segs {
            minX = min(minX, p.x, q.x); maxX = max(maxX, p.x, q.x)
            minY = min(minY, p.y, q.y); maxY = max(maxY, p.y, q.y)
        }
        let spanX = max(maxX - minX, 1e-6), spanY = max(maxY - minY, 1e-6)
        let margin = 0.11 * min(size.width, size.height)
        let scale = min((size.width - 2 * margin) / spanX, (size.height - 2 * margin) / spanY)
        func map(_ p: CGPoint) -> CGPoint {
            CGPoint(x: margin + (p.x - minX) * scale,
                    y: size.height - margin - (p.y - minY) * scale)
        }
        var path = Path()
        for (p, q) in segs {
            path.move(to: map(p))
            path.addLine(to: map(q))
        }
        context.stroke(path, with: .color(.black), lineWidth: 1.4)

        guard data.showDimensions else { return }
        let bl = map(CGPoint(x: minX, y: minY)), br = map(CGPoint(x: maxX, y: minY))
        let tr = map(CGPoint(x: maxX, y: maxY))
        let dimColor = GraphicsContext.Shading.color(.blue.opacity(0.65))
        var wLine = Path()
        wLine.move(to: CGPoint(x: bl.x, y: bl.y + margin * 0.45))
        wLine.addLine(to: CGPoint(x: br.x, y: br.y + margin * 0.45))
        context.stroke(wLine, with: dimColor, style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        context.draw(Text(verbatim: String(format: "%.3f", spanX)).font(.caption2).foregroundStyle(.blue),
                     at: CGPoint(x: (bl.x + br.x) / 2, y: bl.y + margin * 0.68))
        var hLine = Path()
        hLine.move(to: CGPoint(x: br.x + margin * 0.45, y: br.y))
        hLine.addLine(to: CGPoint(x: tr.x + margin * 0.45, y: tr.y))
        context.stroke(hLine, with: dimColor, style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        context.draw(Text(verbatim: String(format: "%.3f", spanY)).font(.caption2).foregroundStyle(.blue),
                     at: CGPoint(x: br.x + margin * 0.78, y: (br.y + tr.y) / 2))
    }
}

/// La tavola: sezioni nominate come sul modello (A–A1, B–B1…), quote globali on/off.
struct BoardView: View {
    @Binding var profiles: [ProfileData]
    @Environment(\.dismiss) private var dismiss
    @State private var shareImage: Image?

    private var allDims: Bool { profiles.allSatisfy(\.showDimensions) }

    var body: some View {
        NavigationStack {
            List {
                ForEach(profiles) { p in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(verbatim: p.title).font(.headline)
                        ProfileCanvas(data: p)
                        if p.showDimensions {
                            let ext = p.extent
                            Text(verbatim: String(format: "L %.3f × H %.3f — linea %.3f",
                                                  ext.width, ext.height, p.lineLength))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                .onDelete { profiles.remove(atOffsets: $0) }
                .onMove { profiles.move(fromOffsets: $0, toOffset: $1) }
            }
            .navigationTitle("Tavola dei profili")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) { EditButton() }
                ToolbarItem(placement: .topBarLeading) {
                    Button {
                        let target = !allDims
                        for i in profiles.indices { profiles[i].showDimensions = target }
                    } label: {
                        Image(systemName: allDims ? "ruler.fill" : "ruler")
                    }
                }
                ToolbarItem(placement: .topBarLeading) {
                    if let shareImage {
                        ShareLink(item: shareImage, preview: SharePreview("Tavola dei profili", image: shareImage))
                    }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } }
            }
            .task(id: "\(profiles.count)-\(allDims)") { renderShareImage() }
        }
    }

    @MainActor private func renderShareImage() {
        guard !profiles.isEmpty else { shareImage = nil; return }
        let content = VStack(alignment: .leading, spacing: 18) {
            ForEach(profiles) { p in
                VStack(alignment: .leading, spacing: 4) {
                    Text(verbatim: p.title)
                        .font(.system(size: 30, weight: .semibold)).foregroundStyle(.black)
                    ProfileCanvas(data: p).frame(width: 1500, height: 900)
                    if p.showDimensions {
                        let ext = p.extent
                        Text(verbatim: String(format: "L %.3f × H %.3f — linea %.3f",
                                              ext.width, ext.height, p.lineLength))
                            .font(.system(size: 24, design: .monospaced)).foregroundStyle(.black)
                    }
                }
            }
        }
        .padding(30)
        .background(Color.white)
        let renderer = ImageRenderer(content: content)
        renderer.scale = 2
        if let ui = renderer.uiImage { shareImage = Image(uiImage: ui) }
    }
}
