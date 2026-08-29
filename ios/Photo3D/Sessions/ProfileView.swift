import SceneKit
import SwiftUI

/// Il risultato del taglio: segmenti 2D nel piano della sezione (u lungo la linea A–B, v in alto).
struct ProfileData: Identifiable {
    let id = UUID()
    let segments: [(CGPoint, CGPoint)]
    let lineLength: Double
}

enum ProfileMath {
    /// Sezione del modello col piano che contiene la linea A–B e la direzione di vista:
    /// il taglio è esattamente dove l'utente ha tirato la linea, come lo vede.
    nonisolated static func section(of scene: SCNScene, from a: SIMD3<Float>, to b: SIMD3<Float>,
                                    viewDirection: SIMD3<Float>) -> ProfileData {
        let ab = b - a
        var normal = simd_cross(ab, viewDirection)
        if simd_length(normal) < 1e-8 { normal = simd_cross(ab, SIMD3<Float>(0, 1, 0)) }
        if simd_length(normal) < 1e-8 { normal = SIMD3<Float>(0, 0, 1) }
        normal = simd_normalize(normal)
        let u = simd_normalize(ab)
        let v = simd_normalize(simd_cross(normal, u))

        var segments: [(CGPoint, CGPoint)] = []
        for (p0, p1, p2) in triangles(in: scene) {
            let d = [simd_dot(p0 - a, normal), simd_dot(p1 - a, normal), simd_dot(p2 - a, normal)]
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
                    CGPoint(x: CGFloat(simd_dot(p - a, u)), y: CGFloat(simd_dot(p - a, v)))
                }
                segments.append((flat(crossings[0]), flat(crossings[1])))
            }
        }
        return ProfileData(segments: segments, lineLength: Double(simd_length(ab)))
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

/// La sezione 2D: linea di taglio in basso, curva del profilo sopra, condivisibile come immagine.
struct ProfileView: View {
    let data: ProfileData
    @Environment(\.dismiss) private var dismiss
    @State private var shareImage: Image?

    var body: some View {
        NavigationStack {
            VStack(spacing: 10) {
                if data.segments.isEmpty {
                    ContentUnavailableView("Nessuna intersezione lungo questa linea.",
                                           systemImage: "scissors")
                } else {
                    drawing
                        .background(Color.white)
                        .clipShape(RoundedRectangle(cornerRadius: 8))
                        .padding(.horizontal)
                    HStack(spacing: 4) {
                        Text("Lunghezza della linea")
                        Text(verbatim: String(format: "%.3f", data.lineLength))
                        Text("(metri, se il modello è in scala)")
                            .foregroundStyle(.secondary)
                    }
                    .font(.footnote)
                }
            }
            .navigationTitle("Sezione")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Fine") { dismiss() } }
                ToolbarItem(placement: .topBarLeading) {
                    if let shareImage {
                        ShareLink(item: shareImage, preview: SharePreview("Sezione", image: shareImage))
                    }
                }
            }
            .task { renderShareImage() }
        }
    }

    private var drawing: some View {
        Canvas { context, size in
            Self.draw(data: data, in: &context, size: size)
        }
        .aspectRatio(1.6, contentMode: .fit)
    }

    @MainActor private func renderShareImage() {
        let content = Canvas { context, size in
            Self.draw(data: data, in: &context, size: size)
        }
        .frame(width: 1600, height: 1000)
        .background(Color.white)
        let renderer = ImageRenderer(content: content)
        renderer.scale = 2
        if let ui = renderer.uiImage { shareImage = Image(uiImage: ui) }
    }

    nonisolated static func draw(data: ProfileData, in context: inout GraphicsContext, size: CGSize) {
        var minX = 0.0, maxX = data.lineLength, minY = 0.0, maxY = 0.0
        for (p, q) in data.segments {
            minX = min(minX, p.x, q.x); maxX = max(maxX, p.x, q.x)
            minY = min(minY, p.y, q.y); maxY = max(maxY, p.y, q.y)
        }
        let spanX = max(maxX - minX, 1e-6), spanY = max(maxY - minY, 1e-6)
        let margin = 0.06 * min(size.width, size.height)
        let scale = min((size.width - 2 * margin) / spanX, (size.height - 2 * margin) / spanY)
        func map(_ p: CGPoint) -> CGPoint {
            CGPoint(x: margin + (p.x - minX) * scale,
                    y: size.height - margin - (p.y - minY) * scale)   // v verso l'alto
        }
        var base = Path()
        base.move(to: map(CGPoint(x: 0, y: 0)))
        base.addLine(to: map(CGPoint(x: data.lineLength, y: 0)))
        context.stroke(base, with: .color(.blue.opacity(0.5)), style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
        var path = Path()
        for (p, q) in data.segments {
            path.move(to: map(p))
            path.addLine(to: map(q))
        }
        context.stroke(path, with: .color(.black), lineWidth: 1.4)
    }
}
