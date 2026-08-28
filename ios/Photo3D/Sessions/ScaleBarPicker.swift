import ImageIO
import Photo3DCore
import SwiftUI

/// Una foto tra cui scegliere per la barra di scala.
struct ScalePhotoItem: Identifiable, Hashable {
    let filename: String
    let url: URL
    var id: String { filename }
}

/// Scegli la foto dove il riferimento si vede meglio, ingrandisci (fino a 16×) e tocca
/// le due estremità di una distanza nota: il Mac triangola i punti e mette tutto in metri.
struct ScaleBarPicker: View {
    let photos: [ScalePhotoItem]
    let initialFilename: String?
    @Binding var scaleBar: ScaleBar?
    @Environment(\.dismiss) private var dismiss
    @State private var selected: ScalePhotoItem?
    @State private var image: UIImage?
    @State private var points: [NormalizedPoint] = []
    @State private var lengthText = ""
    @State private var zoom: CGFloat = 1
    @GestureState private var pinch: CGFloat = 1
    @State private var pan: CGSize = .zero
    @GestureState private var drag: CGSize = .zero

    private var totalZoom: CGFloat { min(16, max(1, zoom * pinch)) }

    var body: some View {
        NavigationStack {
            VStack(spacing: 10) {
                Text("Scegli la foto dove il riferimento si vede meglio: pizzica per ingrandire, poi tocca le due estremità.")
                    .font(.footnote).foregroundStyle(.secondary)
                    .padding(.horizontal)
                GeometryReader { geo in
                    ZStack {
                        if let image {
                            let rect = ObjectPointPicker.fittedRect(imageSize: image.size, in: geo.size)
                            zoomable(image: image, rect: rect, size: geo.size)
                        } else {
                            ProgressView()
                        }
                    }
                    .frame(width: geo.size.width, height: geo.size.height)
                }
                .clipped()
                .overlay(alignment: .topTrailing) {
                    if totalZoom > 1.01 {
                        Text("\(totalZoom, format: .number.precision(.fractionLength(0)))×")
                            .font(.caption.monospacedDigit()).padding(6)
                            .background(.thinMaterial, in: Capsule()).padding(6)
                    }
                }
                ScrollViewReader { proxy in
                    ScrollView(.horizontal, showsIndicators: false) {
                        LazyHStack(spacing: 6) {
                            ForEach(photos) { item in
                                ScaleThumbCell(item: item, isSelected: item == selected,
                                               hasBar: scaleBar?.photo == item.filename)
                                    .onTapGesture { select(item) }
                                    .id(item.id)
                            }
                        }
                        .padding(.horizontal, 8)
                    }
                    .frame(height: 60)
                    .onAppear {
                        if let sel = selected { proxy.scrollTo(sel.id, anchor: .center) }
                    }
                }
                HStack {
                    Text("Distanza reale")
                    TextField("130", text: $lengthText)
                        .keyboardType(.decimalPad)
                        .frame(width: 90)
                        .textFieldStyle(.roundedBorder)
                    Text("mm")
                    Spacer()
                }
                .padding(.horizontal)
            }
            .padding(.bottom)
            .navigationTitle("Barra di scala")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .destructiveAction) {
                    Button("Rimuovi") { scaleBar = nil; dismiss() }
                        .disabled(scaleBar == nil)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Fatto") {
                        if points.count == 2, let sel = selected,
                           let mm = Double(lengthText.replacingOccurrences(of: ",", with: ".")), mm > 0 {
                            scaleBar = ScaleBar(a: points[0], b: points[1], photo: sel.filename, lengthMM: mm)
                        }
                        dismiss()
                    }
                    .disabled(points.count != 2 || Double(lengthText.replacingOccurrences(of: ",", with: ".")) == nil)
                }
            }
            .task {
                if let bar = scaleBar {
                    lengthText = String(format: "%g", bar.lengthMM)
                }
                let start = photos.first { $0.filename == scaleBar?.photo }
                    ?? photos.first { $0.filename == initialFilename }
                    ?? photos[photos.count / 2]
                select(start)
            }
        }
    }

    /// Immagine + segnaposto in un unico blocco trasformato: i tocchi arrivano in coordinate
    /// LOCALI (non trasformate), quindi la normalizzazione non dipende da zoom e pan.
    private func zoomable(image: UIImage, rect: CGRect, size: CGSize) -> some View {
        let tap = SpatialTapGesture().onEnded { v in
            guard rect.contains(v.location) else { return }
            let p = NormalizedPoint(x: Double((v.location.x - rect.minX) / rect.width),
                                    y: Double((v.location.y - rect.minY) / rect.height))
            if points.count >= 2 { points = [p] } else { points.append(p) }
        }
        let doubleTap = SpatialTapGesture(count: 2).onEnded { _ in
            withAnimation(.snappy) {
                if zoom > 1 { zoom = 1; pan = .zero } else { zoom = 4 }
            }
        }
        let magnify = MagnificationGesture()
            .updating($pinch) { v, state, _ in state = v }
            .onEnded { v in
                zoom = min(16, max(1, zoom * v))
                if zoom <= 1.01 { zoom = 1; pan = .zero }
            }
        let panGesture = DragGesture(minimumDistance: 12)
            .updating($drag) { v, state, _ in if totalZoom > 1 { state = v.translation } }
            .onEnded { v in
                if totalZoom > 1 {
                    pan.width += v.translation.width
                    pan.height += v.translation.height
                }
            }
        return ZStack {
            Image(uiImage: image).resizable().scaledToFit()
                .frame(width: size.width, height: size.height)
            ForEach(Array(points.enumerated()), id: \.offset) { _, p in
                Circle().strokeBorder(.yellow, lineWidth: 4 / totalZoom)
                    .background(Circle().fill(.yellow.opacity(0.3)))
                    .frame(width: 36 / totalZoom, height: 36 / totalZoom)
                    .position(x: rect.minX + p.x * rect.width, y: rect.minY + p.y * rect.height)
            }
            if points.count == 2 {
                Path { path in
                    path.move(to: CGPoint(x: rect.minX + points[0].x * rect.width,
                                          y: rect.minY + points[0].y * rect.height))
                    path.addLine(to: CGPoint(x: rect.minX + points[1].x * rect.width,
                                             y: rect.minY + points[1].y * rect.height))
                }
                .stroke(.yellow, lineWidth: 3 / totalZoom)
            }
        }
        .scaleEffect(totalZoom)
        .offset(x: pan.width + drag.width, y: pan.height + drag.height)
        .gesture(ExclusiveGesture(doubleTap, tap))
        .simultaneousGesture(magnify)
        .simultaneousGesture(panGesture)
    }

    private func select(_ item: ScalePhotoItem) {
        selected = item
        zoom = 1
        pan = .zero
        if let bar = scaleBar, bar.photo == item.filename {
            points = [bar.a, bar.b]
        } else {
            points = []
        }
        image = nil
        let url = item.url
        Task {
            let img = await Task.detached { UIImage(contentsOfFile: url.path) }.value
            if selected == item { image = img }
        }
    }
}

/// Miniatura leggera (ImageIO, ~96px) per la striscia di scelta foto.
private struct ScaleThumbCell: View {
    let item: ScalePhotoItem
    let isSelected: Bool
    let hasBar: Bool
    @State private var thumb: UIImage?

    var body: some View {
        ZStack {
            if let thumb {
                Image(uiImage: thumb).resizable().scaledToFill()
            } else {
                Color.gray.opacity(0.15)
            }
        }
        .frame(width: 72, height: 54)
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6)
            .strokeBorder(isSelected ? Color.accentColor : .clear, lineWidth: 3))
        .overlay(alignment: .topTrailing) {
            if hasBar {
                Image(systemName: "ruler.fill").font(.caption2).padding(2)
                    .background(.yellow, in: Circle()).foregroundStyle(.black).padding(2)
            }
        }
        .task(id: item.url) {
            let url = item.url
            thumb = await Task.detached {
                guard let src = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
                let opts: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                             kCGImageSourceThumbnailMaxPixelSize: 96,
                                             kCGImageSourceCreateThumbnailWithTransform: true]
                return CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary).map { UIImage(cgImage: $0) }
            }.value
        }
    }
}
