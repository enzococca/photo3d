import Photo3DCore
import SwiftUI

/// Miniatura con sopra il contorno della maschera calcolata dal Mac: si vede a colpo d'occhio
/// cosa è stato tenuto (oggetto) e cosa scartato (sfondo), foto per foto.
struct MaskedThumbnail: View {
    let photoURL: URL
    let filename: String
    let sessionID: UUID
    let endpoint: ServerEndpoint?
    let coverage: Double?
    let failed: Bool

    @State private var photo: UIImage?
    @State private var maskOutline: UIImage?

    var body: some View {
        ZStack {
            Rectangle().fill(.quaternary)
            if let photo {
                Image(uiImage: photo).resizable().scaledToFill()
            }
            if let maskOutline {
                Image(uiImage: maskOutline).resizable().scaledToFill().opacity(0.95)
            }
            VStack {
                Spacer()
                HStack(spacing: 3) {
                    Spacer()
                    if failed {
                        Label("no", systemImage: "exclamationmark.triangle.fill")
                            .labelStyle(.iconOnly).font(.system(size: 9))
                            .padding(3).background(.orange, in: Circle()).foregroundStyle(.white)
                    } else if let coverage {
                        Text("\(Int(coverage))%")
                            .font(.system(size: 9, weight: .semibold))
                            .padding(.horizontal, 4).padding(.vertical, 2)
                            .background(.black.opacity(0.55), in: Capsule())
                            .foregroundStyle(.white)
                    }
                }
            }
            .padding(3)
        }
        .aspectRatio(1, contentMode: .fit)
        .clipped()
        .task(id: TaskKey(url: photoURL, endpoint: endpoint, coverage: coverage)) {
            await load()
        }
    }

    private struct TaskKey: Hashable {
        let url: URL
        let endpoint: ServerEndpoint?
        let coverage: Double?
    }

    private func load() async {
        let url = photoURL
        if photo == nil {
            photo = await Task.detached(priority: .utility) { ThumbnailLoader.load(url: url, maxPixel: 240) }.value
        }
        guard let endpoint, coverage != nil, !failed else { return }
        let request = ServerClient(endpoint: endpoint).maskPreviewRequest(sessionID: sessionID, photoFilename: filename)
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let http = response as? HTTPURLResponse, http.statusCode == 200,
              let mask = UIImage(data: data) else { return }
        maskOutline = await Task.detached(priority: .utility) { MaskOutline.render(mask: mask) }.value
    }
}

/// Trasforma una maschera bianco/nero nel solo contorno colorato (con un velo sull'oggetto).
enum MaskOutline {
    static func render(mask: UIImage, color: UIColor = .systemYellow) -> UIImage? {
        guard let cg = mask.cgImage else { return nil }
        let size = CGSize(width: cg.width, height: cg.height)
        let renderer = UIGraphicsImageRenderer(size: size, format: {
            let f = UIGraphicsImageRendererFormat.default(); f.opaque = false; f.scale = 1; return f
        }())
        return renderer.image { ctx in
            let rect = CGRect(origin: .zero, size: size)
            // velo sull'oggetto
            ctx.cgContext.saveGState()
            ctx.cgContext.clip(to: rect, mask: cg)
            color.withAlphaComponent(0.22).setFill()
            ctx.cgContext.fill(rect)
            ctx.cgContext.restoreGState()
            // contorno: differenza tra la maschera e la stessa rimpicciolita
            ctx.cgContext.saveGState()
            ctx.cgContext.clip(to: rect, mask: cg)
            color.setFill()
            ctx.cgContext.fill(rect)
            ctx.cgContext.restoreGState()
            ctx.cgContext.setBlendMode(.destinationOut)
            let inset = max(size.width, size.height) * 0.012
            let inner = rect.insetBy(dx: inset, dy: inset)
            if let scaled = cg.cropping(to: rect) {
                ctx.cgContext.saveGState()
                ctx.cgContext.clip(to: inner, mask: scaled)
                UIColor.black.setFill()
                ctx.cgContext.fill(inner)
                ctx.cgContext.restoreGState()
            }
        }
    }
}
