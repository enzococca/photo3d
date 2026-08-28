import PhotosUI
import SwiftUI

/// Selettore foto dalla libreria (PHPicker, selezione multipla). Converte tutto in JPEG con EXIF.
struct PhotoImporter: UIViewControllerRepresentable {
    var onImport: ([Data]) -> Void
    @Environment(\.dismiss) private var dismiss

    func makeUIViewController(context: Context) -> PHPickerViewController {
        var config = PHPickerConfiguration(photoLibrary: .shared())
        config.filter = .images
        config.selectionLimit = 0          // 0 = illimitato
        config.preferredAssetRepresentationMode = .current
        let picker = PHPickerViewController(configuration: config)
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: PHPickerViewController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject, PHPickerViewControllerDelegate {
        let parent: PhotoImporter
        init(_ parent: PhotoImporter) { self.parent = parent }

        func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
            let providers = results.map(\.itemProvider)
            Task {
                var jpegs: [Data] = []
                for provider in providers {
                    if let data = await Self.loadImageData(provider), let jpeg = HEICConverter.toJPEG(data) {
                        jpegs.append(jpeg)
                    }
                }
                await MainActor.run {
                    parent.onImport(jpegs)
                    parent.dismiss()
                }
            }
        }

        private static func loadImageData(_ provider: NSItemProvider) async -> Data? {
            await withCheckedContinuation { continuation in
                let type = UTType.image.identifier
                guard provider.hasItemConformingToTypeIdentifier(type) else {
                    continuation.resume(returning: nil)
                    return
                }
                provider.loadDataRepresentation(forTypeIdentifier: type) { data, _ in
                    continuation.resume(returning: data)
                }
            }
        }
    }
}
