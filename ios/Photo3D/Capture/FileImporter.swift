import SwiftUI
import UniformTypeIdentifiers

/// Importa le foto dall'app File: scheda SD del drone, chiavetta, iCloud, cartelle intere.
/// Le foto restano dove sono (nessuna copia nel rullino) e arrivano già convertite in JPEG.
struct FileImporter: UIViewControllerRepresentable {
    var onImport: ([Data]) -> Void
    @Environment(\.dismiss) private var dismiss

    func makeUIViewController(context: Context) -> UIDocumentPickerViewController {
        // .folder permette di scegliere la cartella DCIM della scheda in un colpo solo
        let picker = UIDocumentPickerViewController(
            forOpeningContentTypes: [.image, .folder], asCopy: false)
        picker.allowsMultipleSelection = true
        picker.shouldShowFileExtensions = true
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: UIDocumentPickerViewController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject, UIDocumentPickerDelegate {
        let parent: FileImporter
        init(_ parent: FileImporter) { self.parent = parent }

        func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
            parent.dismiss()
        }

        func documentPicker(_ controller: UIDocumentPickerViewController,
                            didPickDocumentsAt urls: [URL]) {
            Task {
                let dati = await Self.leggi(urls)
                await MainActor.run {
                    parent.onImport(dati)
                    parent.dismiss()
                }
            }
        }

        /// Legge file e cartelle scelti. Le risorse fuori dall'app vanno aperte con
        /// `startAccessingSecurityScopedResource`, altrimenti la lettura fallisce in silenzio.
        private static func leggi(_ urls: [URL]) async -> [Data] {
            await Task.detached(priority: .userInitiated) {
                var jpegs: [Data] = []
                for url in urls {
                    let aperto = url.startAccessingSecurityScopedResource()
                    defer { if aperto { url.stopAccessingSecurityScopedResource() } }
                    for file in Self.immagini(in: url) {
                        guard let dati = try? Data(contentsOf: file),
                              let jpeg = HEICConverter.toJPEG(dati) else { continue }
                        jpegs.append(jpeg)
                    }
                }
                return jpegs
            }.value
        }

        /// Un file solo, oppure tutte le foto dentro la cartella (in ordine di nome).
        private static func immagini(in url: URL) -> [URL] {
            let estensioni: Set<String> = ["jpg", "jpeg", "heic", "heif", "png", "tif", "tiff", "dng"]
            var isDir: ObjCBool = false
            guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir) else { return [] }
            if !isDir.boolValue {
                return estensioni.contains(url.pathExtension.lowercased()) ? [url] : []
            }
            let contenuto = (try? FileManager.default.contentsOfDirectory(
                at: url, includingPropertiesForKeys: nil,
                options: [.skipsHiddenFiles, .skipsPackageDescendants])) ?? []
            var trovate: [URL] = []
            for voce in contenuto.sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
                var sotto: ObjCBool = false
                FileManager.default.fileExists(atPath: voce.path, isDirectory: &sotto)
                if sotto.boolValue {
                    trovate += immagini(in: voce)      // es. SD → DCIM → 100MEDIA
                } else if estensioni.contains(voce.pathExtension.lowercased()) {
                    trovate.append(voce)
                }
            }
            return trovate
        }
    }
}
