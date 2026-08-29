import Photo3DCore
import SwiftUI

/// Punti di controllo SENZA aprire WebODM o Metashape sul Mac: tocchi il punto sulla foto
/// (zoom fino a 16×), scrivi Est/Nord/Quota, e il server prepara il gcp_list.txt che
/// georeferenzia il modello con entrambi i motori.
struct GCPSheet: View {
    let sessionID: UUID
    let client: ServerClient?
    let photos: [ScalePhotoItem]
    @Environment(\.dismiss) private var dismiss
    @State private var crs = "EPSG:32633"
    @State private var points: [GCPPoint] = []
    @State private var showPicker = false
    @State private var pendingTap: PendingTap?
    @State private var message: String?
    @State private var working = false

    struct PendingTap: Identifiable {
        let id = UUID()
        var photo: String
        var point: NormalizedPoint
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Sistema di riferimento") {
                    TextField("EPSG:32633", text: $crs)
                        .autocorrectionDisabled().textInputAutocapitalization(.characters)
                }
                Section("Punti di controllo") {
                    if points.isEmpty {
                        Text("Tocca il punto sulla foto dove vedi il riferimento a terra, poi scrivi le sue coordinate.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    ForEach(points) { p in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: "E \(p.east)  N \(p.north)  Q \(p.alt)")
                                .font(.callout.monospacedDigit())
                            Text(verbatim: "\(p.photo)  (\(String(format: "%.3f", p.x)), \(String(format: "%.3f", p.y)))")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    .onDelete { points.remove(atOffsets: $0) }
                    Button {
                        showPicker = true
                    } label: {
                        Label("Aggiungi punto sulla foto…", systemImage: "plus.viewfinder")
                    }
                    .disabled(photos.isEmpty)
                }
                if let message {
                    Section { Text(message).font(.footnote).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Punti di controllo")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    if working {
                        ProgressView()
                    } else {
                        Button("Salva sul Mac") { save() }.disabled(client == nil)
                    }
                }
            }
            .sheet(isPresented: $showPicker) {
                GCPPhotoPicker(photos: photos) { filename, point in
                    pendingTap = PendingTap(photo: filename, point: point)
                }
            }
            .sheet(item: $pendingTap) { tap in
                CoordinateEntrySheet(photo: tap.photo) { east, north, alt in
                    points.append(GCPPoint(photo: tap.photo, x: tap.point.x, y: tap.point.y,
                                           east: east, north: north, alt: alt))
                }
            }
            .task { await load() }
        }
    }

    private func load() async {
        guard let client else { return }
        guard let (data, resp) = try? await URLSession.shared.data(for: client.gcpPointsGetRequest(sessionID: sessionID)),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let stored = try? JSONDecoder().decode(GCPPoints.self, from: data) else { return }
        crs = stored.crs
        points = stored.points
    }

    private func save() {
        guard let client else { return }
        working = true
        message = nil
        Task {
            defer { working = false }
            do {
                let body = GCPPoints(crs: crs.trimmingCharacters(in: .whitespaces), points: points)
                let (_, resp) = try await URLSession.shared.data(
                    for: client.gcpPointsRequest(sessionID: sessionID, body: body))
                guard (resp as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
                dismiss()
            } catch {
                message = "Errore: \(error.localizedDescription)"
            }
        }
    }
}

/// Scegli la foto e tocca il punto: stessa striscia+zoom della barra di scala, un solo tocco.
private struct GCPPhotoPicker: View {
    let photos: [ScalePhotoItem]
    var onPick: (String, NormalizedPoint) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var selected: ScalePhotoItem?
    @State private var image: UIImage?

    var body: some View {
        NavigationStack {
            VStack(spacing: 10) {
                Text("Pizzica per ingrandire, poi tocca il punto del riferimento a terra.")
                    .font(.footnote).foregroundStyle(.secondary).padding(.horizontal)
                ZStack {
                    if let image {
                        ZoomableTapView(image: image, points: []) { p in
                            if let selected {
                                onPick(selected.filename, p)
                                dismiss()
                            }
                        }
                    } else {
                        ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
                ScrollView(.horizontal, showsIndicators: false) {
                    LazyHStack(spacing: 6) {
                        ForEach(photos) { item in
                            ScaleThumbCell(item: item, isSelected: item == selected, hasBar: false)
                                .onTapGesture { select(item) }
                        }
                    }
                    .padding(.horizontal, 8)
                }
                .frame(height: 60)
            }
            .padding(.bottom)
            .navigationTitle("Tocca il punto")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
            }
            .task { if selected == nil, let first = photos.first { select(first) } }
        }
    }

    private func select(_ item: ScalePhotoItem) {
        selected = item
        image = nil
        let url = item.url
        Task {
            let img = await Task.detached { UIImage(contentsOfFile: url.path) }.value
            if selected == item { image = img }
        }
    }
}

/// Est / Nord / Quota del punto appena toccato.
private struct CoordinateEntrySheet: View {
    let photo: String
    var onDone: (Double, Double, Double) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var east = ""
    @State private var north = ""
    @State private var alt = ""

    private func value(_ s: String) -> Double? {
        Double(s.replacingOccurrences(of: ",", with: "."))
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    LabeledContent("Foto") { Text(verbatim: photo) }
                    TextField("Est / X", text: $east).keyboardType(.numbersAndPunctuation)
                    TextField("Nord / Y", text: $north).keyboardType(.numbersAndPunctuation)
                    TextField("Quota / Z", text: $alt).keyboardType(.numbersAndPunctuation)
                }
            }
            .navigationTitle("Coordinate del punto")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Annulla") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Aggiungi") {
                        if let e = value(east), let n = value(north), let q = value(alt) {
                            onDone(e, n, q)
                            dismiss()
                        }
                    }
                    .disabled(value(east) == nil || value(north) == nil || value(alt) == nil)
                }
            }
        }
        .presentationDetents([.medium])
    }
}
