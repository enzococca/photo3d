import AVFoundation
import Observation
import UIKit

/// Gestisce AVCaptureSession: grandangolo posteriore, JPEG alla massima risoluzione, rotazione corretta.
/// Lo stato osservabile viene aggiornato solo sul main thread.
@Observable
final class CameraService: NSObject {
    /// Fattore di zoom bloccato per tutti gli scatti (camera grandangolare fisica, niente cambio lente).
    static let lockedZoomFactor: CGFloat = 1.0

    let session = AVCaptureSession()
    private(set) var isRunning = false
    private(set) var isCapturing = false
    private(set) var errorMessage: String?
    var onPhoto: ((Data) -> Void)?

    @ObservationIgnored private let sessionQueue = DispatchQueue(label: "photo3d.camera.session")
    @ObservationIgnored private let photoOutput = AVCapturePhotoOutput()
    @ObservationIgnored private var device: AVCaptureDevice?
    @ObservationIgnored private var isConfigured = false
    @ObservationIgnored private weak var previewLayer: AVCaptureVideoPreviewLayer?
    @ObservationIgnored private var rotationCoordinator: AVCaptureDevice.RotationCoordinator?
    @ObservationIgnored private var rotationObservation: NSKeyValueObservation?

    func start() async {
        let status = AVCaptureDevice.authorizationStatus(for: .video)
        var granted = status == .authorized
        if status == .notDetermined {
            granted = await AVCaptureDevice.requestAccess(for: .video)
        }
        guard granted else {
            errorMessage = "Accesso alla fotocamera negato: abilitalo in Impostazioni › Privacy › Fotocamera."
            return
        }
        sessionQueue.async { [self] in
            if !isConfigured { configureSession() }
            guard isConfigured else { return }
            if !session.isRunning { session.startRunning() }
            let running = session.isRunning
            DispatchQueue.main.async { self.isRunning = running }
        }
    }

    func stop() {
        sessionQueue.async { [self] in
            if session.isRunning { session.stopRunning() }
            DispatchQueue.main.async { self.isRunning = false }
        }
    }

    /// Da chiamare sul main thread quando la preview esiste.
    func attach(previewLayer: AVCaptureVideoPreviewLayer) {
        self.previewLayer = previewLayer
        previewLayer.session = session
        setupRotationCoordinatorIfPossible()
    }

    func capture() {
        guard isConfigured, !isCapturing else { return }
        isCapturing = true
        sessionQueue.async { [self] in
            let settings = AVCapturePhotoSettings(format: [AVVideoCodecKey: AVVideoCodecType.jpeg])
            settings.maxPhotoDimensions = photoOutput.maxPhotoDimensions
            settings.photoQualityPrioritization = .quality
            if photoOutput.isContentAwareDistortionCorrectionSupported {
                settings.isAutoContentAwareDistortionCorrectionEnabled = false
            }
            // Ribadisce lo zoom prima di ogni scatto: nessuna variazione tra una foto e l'altra.
            if let device, device.videoZoomFactor != Self.lockedZoomFactor,
               (try? device.lockForConfiguration()) != nil {
                device.videoZoomFactor = Self.lockedZoomFactor
                device.unlockForConfiguration()
            }
            if let angle = rotationCoordinator?.videoRotationAngleForHorizonLevelCapture,
               let connection = photoOutput.connection(with: .video),
               connection.isVideoRotationAngleSupported(angle) {
                connection.videoRotationAngle = angle
            }
            photoOutput.capturePhoto(with: settings, delegate: self)
        }
    }

    // MARK: - Private

    private func configureSession() {
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        session.sessionPreset = .photo

        guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
              let input = try? AVCaptureDeviceInput(device: device),
              session.canAddInput(input) else {
            report("Fotocamera posteriore non disponibile (nel simulatore non c'è).")
            return
        }
        session.addInput(input)

        guard session.canAddOutput(photoOutput) else {
            report("Impossibile configurare l'uscita foto.")
            return
        }
        session.addOutput(photoOutput)
        photoOutput.maxPhotoQualityPrioritization = .quality
        if let best = device.activeFormat.supportedMaxPhotoDimensions.max(by: {
            Int($0.width) * Int($0.height) < Int($1.width) * Int($1.height)
        }) {
            photoOutput.maxPhotoDimensions = best
        }
        // La correzione "content-aware" cambia la geometria foto per foto: va spenta per la fotogrammetria.
        if photoOutput.isContentAwareDistortionCorrectionSupported {
            photoOutput.isContentAwareDistortionCorrectionEnabled = false
        }

        if (try? device.lockForConfiguration()) != nil {
            // Zoom fisso a 1x per tutta la sessione: la focale deve restare identica in ogni scatto.
            device.videoZoomFactor = Self.lockedZoomFactor
            if device.isFocusModeSupported(.continuousAutoFocus) { device.focusMode = .continuousAutoFocus }
            if device.isExposureModeSupported(.continuousAutoExposure) { device.exposureMode = .continuousAutoExposure }
            device.unlockForConfiguration()
        }

        self.device = device
        isConfigured = true
        DispatchQueue.main.async { self.setupRotationCoordinatorIfPossible() }
    }

    private func setupRotationCoordinatorIfPossible() {
        guard rotationCoordinator == nil, let device, let previewLayer else { return }
        let coordinator = AVCaptureDevice.RotationCoordinator(device: device, previewLayer: previewLayer)
        rotationCoordinator = coordinator
        rotationObservation = coordinator.observe(\.videoRotationAngleForHorizonLevelPreview, options: [.initial, .new]) {
            [weak previewLayer] coordinator, _ in
            guard let connection = previewLayer?.connection else { return }
            let angle = coordinator.videoRotationAngleForHorizonLevelPreview
            if connection.isVideoRotationAngleSupported(angle) { connection.videoRotationAngle = angle }
        }
    }

    private func report(_ message: String) {
        DispatchQueue.main.async { self.errorMessage = message }
    }
}

extension CameraService: @unchecked Sendable {}

extension CameraService: AVCapturePhotoCaptureDelegate {
    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        let data = error == nil ? photo.fileDataRepresentation() : nil
        let message = error?.localizedDescription
        DispatchQueue.main.async {
            self.isCapturing = false
            if let data {
                self.onPhoto?(data)
            } else {
                self.errorMessage = message ?? "Scatto non riuscito"
            }
        }
    }
}
