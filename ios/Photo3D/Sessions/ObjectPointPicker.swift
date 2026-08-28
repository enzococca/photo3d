import Photo3DCore
import SwiftUI

/// Tocca l'oggetto su una foto di riferimento: il punto (normalizzato, spazio raddrizzato)
/// diventa il prompt SAM2 per togliere lo sfondo su tutte le foto.
struct ObjectPointPicker: View {
    let imageURL: URL
    @Binding var point: NormalizedPoint?
    @Environment(\.dismiss) private var dismiss
    @State private var image: UIImage?
    @State private var local: NormalizedPoint?

    var body: some View {
        NavigationStack {
            VStack {
                Text("Tocca l'oggetto da ricostruire. Lo sfondo verrà rimosso.")
                    .font(.footnote).foregroundStyle(.secondary).padding(.horizontal)
                GeometryReader { geo in
                    ZStack {
                        if let image {
                            let rect = Self.fittedRect(imageSize: image.size, in: geo.size)
                            Image(uiImage: image).resizable().scaledToFit()
                            if let p = local {
                                Circle().strokeBorder(.yellow, lineWidth: 4)
                                    .background(Circle().fill(.yellow.opacity(0.25)))
                                    .frame(width: 44, height: 44)
                                    .position(x: rect.minX + p.x * rect.width, y: rect.minY + p.y * rect.height)
                            }
                            Color.clear.contentShape(Rectangle())
                                .onTapGesture { loc in
                                    guard rect.contains(loc) else { return }
                                    local = NormalizedPoint(
                                        x: Double((loc.x - rect.minX) / rect.width),
                                        y: Double((loc.y - rect.minY) / rect.height))
                                }
                        } else {
                            ProgressView()
                        }
                    }
                    .frame(width: geo.size.width, height: geo.size.height)
                }
            }
            .navigationTitle("Oggetto")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Fatto") { point = local; dismiss() }.disabled(local == nil)
                }
            }
            .task {
                local = point
                let url = imageURL
                image = await Task.detached { UIImage(contentsOfFile: url.path) }.value
            }
        }
    }

    static func fittedRect(imageSize: CGSize, in bounds: CGSize) -> CGRect {
        guard imageSize.width > 0, imageSize.height > 0 else { return .init(origin: .zero, size: bounds) }
        let scale = min(bounds.width / imageSize.width, bounds.height / imageSize.height)
        let w = imageSize.width * scale, h = imageSize.height * scale
        return CGRect(x: (bounds.width - w) / 2, y: (bounds.height - h) / 2, width: w, height: h)
    }
}
