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

    var body: some View {
        NavigationStack {
            VStack(spacing: 10) {
                Text("Scegli la foto dove il riferimento si vede meglio: pizzica per ingrandire, poi tocca le due estremità.")
                    .font(.footnote).foregroundStyle(.secondary)
                    .padding(.horizontal)
                ZStack {
                    if let image {
                        ZoomableTapView(image: image, points: points) { p in
                            if points.count >= 2 { points = [p] } else { points.append(p) }
                        }
                    } else {
                        ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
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

    private func select(_ item: ScalePhotoItem) {
        selected = item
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
