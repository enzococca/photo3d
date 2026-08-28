import CoreImage
import CoreImage.CIFilterBuiltins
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

/// Dalla maschera bianco/nero ricava il contorno dell'oggetto.
///
/// Il bordo si ottiene con il **gradiente morfologico** (dilatazione meno erosione): è il vero
/// perimetro della forma. Il tentativo precedente — rimpicciolire la maschera e sottrarla — su
/// sagome frastagliate produceva filamenti sparsi che non seguivano l'oggetto.
enum MaskOutline {
    static func render(mask: UIImage, color: UIColor = .systemYellow, edgeRadius: Double = 2) -> UIImage? {
        guard let cg = mask.cgImage else { return nil }
        let source = CIImage(cgImage: cg)
        let edges = source.applyingFilter("CIMorphologyGradient", parameters: [kCIInputRadiusKey: edgeRadius])
        let solid = CIImage(color: CIColor(color: color)).cropped(to: source.extent)

        // velo sull'oggetto: rende leggibile la selezione anche in miniatura
        let veil = solid
            .applyingFilter("CIBlendWithMask", parameters: ["inputMaskImage": source])
            .applyingFilter("CIColorMatrix", parameters: ["inputAVector": CIVector(x: 0, y: 0, z: 0, w: 0.28)])
        let line = solid.applyingFilter("CIBlendWithMask", parameters: ["inputMaskImage": edges])
        let composed = line.composited(over: veil)

        guard let out = context.createCGImage(composed, from: source.extent) else { return nil }
        return UIImage(cgImage: out)
    }

    private static let context = CIContext(options: [.useSoftwareRenderer: false])
}
