import AVFoundation
import SwiftUI

/// Inquadra il QR mostrato dalla finestra di Photo3D Server sul Mac:
/// compila host e porta da solo, senza scrivere indirizzi a mano.
struct QRScannerView: UIViewControllerRepresentable {
    var onCode: (String) -> Void

    func makeUIViewController(context: Context) -> ScannerController {
        let controller = ScannerController()
        controller.onCode = onCode
        return controller
    }

    func updateUIViewController(_ controller: ScannerController, context: Context) {}

    final class ScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
        var onCode: ((String) -> Void)?
        private let session = AVCaptureSession()
        private var delivered = false

        override func viewDidLoad() {
            super.viewDidLoad()
            view.backgroundColor = .black
            guard let device = AVCaptureDevice.default(for: .video),
                  let input = try? AVCaptureDeviceInput(device: device),
                  session.canAddInput(input) else { return }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            let layer = AVCaptureVideoPreviewLayer(session: session)
            layer.videoGravity = .resizeAspectFill
            layer.frame = view.bounds
            view.layer.addSublayer(layer)
        }

        override func viewDidLayoutSubviews() {
            super.viewDidLayoutSubviews()
            view.layer.sublayers?.first { $0 is AVCaptureVideoPreviewLayer }?.frame = view.bounds
        }

        override func viewWillAppear(_ animated: Bool) {
            super.viewWillAppear(animated)
            let session = session
            DispatchQueue.global(qos: .userInitiated).async { session.startRunning() }
        }

        override func viewWillDisappear(_ animated: Bool) {
            super.viewWillDisappear(animated)
            session.stopRunning()
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput,
                            didOutput metadataObjects: [AVMetadataObject],
                            from connection: AVCaptureConnection) {
            guard !delivered,
                  let object = metadataObjects.first as? AVMetadataMachineReadableCodeObject,
                  let code = object.stringValue else { return }
            delivered = true
            session.stopRunning()
            onCode?(code)
        }
    }
}

enum ScannedServer {
    /// Accetta "http://172.16.13.84:8765", "172.16.13.84:8765", il solo host, oppure
    /// l'indirizzo pubblico di un tunnel "https://xyz.trycloudflare.com".
    /// Il QR del Mac aggiunge la parola d'ordine come parametro `t`.
    static func parse(_ code: String) -> (host: String, port: Int, token: String?)? {
        var text = code.trimmingCharacters(in: .whitespacesAndNewlines)
        if let url = URL(string: text), let scheme = url.scheme, let host = url.host {
            let token = URLComponents(string: text)?.queryItems?.first(where: { $0.name == "t" })?.value
            if scheme == "https" {
                // tunnel: l'indirizzo completo fa da host, la porta non serve
                var base = "https://" + host
                if let port = url.port, port != 443 { base += ":\(port)" }
                return (base, 443, token)
            }
            return (host, url.port ?? 8765, token)
        }
        text = text.replacingOccurrences(of: "http://", with: "")
        var token: String?
        if let taglio = text.firstIndex(of: "?") {
            let coda = String(text[text.index(after: taglio)...])
            token = URLComponents(string: "x://y?" + coda)?.queryItems?
                .first(where: { $0.name == "t" })?.value
            text = String(text[..<taglio])
        }
        let parts = text.split(separator: ":")
        guard let host = parts.first, !host.isEmpty else { return nil }
        let port = parts.count > 1 ? Int(parts[1]) ?? 8765 : 8765
        return (String(host), port, token)
    }
}

#if DEBUG
/// Prove rapide del parser (il pacchetto di test non vede il target dell'app).
enum ScannedServerProve {
    static func esegui() {
        assert(ScannedServer.parse("http://172.16.13.84:8765")?.host == "172.16.13.84")
        assert(ScannedServer.parse("172.16.13.84:8765")?.port == 8765)
        let conToken = ScannedServer.parse("http://172.16.13.84:8765?t=abc123")
        assert(conToken?.token == "abc123" && conToken?.host == "172.16.13.84")
        let tunnel = ScannedServer.parse("https://xyz.trycloudflare.com?t=seg-ret-o")
        assert(tunnel?.host == "https://xyz.trycloudflare.com" && tunnel?.token == "seg-ret-o")
    }
}
#endif
