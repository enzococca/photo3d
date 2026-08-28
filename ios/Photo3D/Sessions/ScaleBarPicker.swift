import Photo3DCore
import SwiftUI

/// Tocca le due estremità della barra di scala (o di qualsiasi distanza nota) su una foto
/// e dichiara quanto misura: il Mac triangola i punti sul modello e mette tutto in metri.
struct ScaleBarPicker: View {
    let imageURL: URL
    let photoFilename: String
    @Binding var scaleBar: ScaleBar?
    @Environment(\.dismiss) private var dismiss
    @State private var image: UIImage?
    @State private var points: [NormalizedPoint] = []
    @State private var lengthText = ""

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                Text("Tocca le due estremità della barra di scala nella foto.")
                    .font(.footnote).foregroundStyle(.secondary)
                GeometryReader { geo in
                    ZStack {
                        if let image {
                            let rect = ObjectPointPicker.fittedRect(imageSize: image.size, in: geo.size)
                            Image(uiImage: image).resizable().scaledToFit()
                            ForEach(Array(points.enumerated()), id: \.offset) { _, p in
                                Circle().strokeBorder(.yellow, lineWidth: 4)
                                    .background(Circle().fill(.yellow.opacity(0.3)))
                                    .frame(width: 36, height: 36)
                                    .position(x: rect.minX + p.x * rect.width, y: rect.minY + p.y * rect.height)
                            }
                            if points.count == 2 {
                                Path { path in
                                    path.move(to: CGPoint(x: rect.minX + points[0].x * rect.width,
                                                          y: rect.minY + points[0].y * rect.height))
                                    path.addLine(to: CGPoint(x: rect.minX + points[1].x * rect.width,
                                                             y: rect.minY + points[1].y * rect.height))
                                }
                                .stroke(.yellow, lineWidth: 3)
                            }
                            Color.clear.contentShape(Rectangle())
                                .onTapGesture { loc in
                                    guard rect.contains(loc) else { return }
                                    let p = NormalizedPoint(x: Double((loc.x - rect.minX) / rect.width),
                                                            y: Double((loc.y - rect.minY) / rect.height))
                                    if points.count >= 2 { points = [p] } else { points.append(p) }
                                }
                        } else {
                            ProgressView()
                        }
                    }
                    .frame(width: geo.size.width, height: geo.size.height)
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
                        if points.count == 2, let mm = Double(lengthText.replacingOccurrences(of: ",", with: ".")), mm > 0 {
                            scaleBar = ScaleBar(a: points[0], b: points[1], photo: photoFilename, lengthMM: mm)
                        }
                        dismiss()
                    }
                    .disabled(points.count != 2 || Double(lengthText.replacingOccurrences(of: ",", with: ".")) == nil)
                }
            }
            .task {
                if let bar = scaleBar, bar.photo == photoFilename {
                    points = [bar.a, bar.b]
                    lengthText = String(format: "%g", bar.lengthMM)
                }
                let url = imageURL
                image = await Task.detached { UIImage(contentsOfFile: url.path) }.value
            }
        }
    }
}
