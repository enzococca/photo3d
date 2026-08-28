import Photo3DCore
import SwiftUI

struct CaptureView: View {
    let sessionID: UUID

    @Environment(SessionStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var camera = CameraService()
    @State private var lastThumbnail: UIImage?
    @State private var flash = false
    @State private var saveError: String?

    private var session: CaptureSession? { store.session(id: sessionID) }

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            CameraPreview(service: camera).ignoresSafeArea()
            if flash { Color.white.ignoresSafeArea() }

            VStack {
                HStack {
                    Button("Fine") { finish() }
                        .buttonStyle(.borderedProminent)
                    Spacer()
                    Text("1× bloccato")
                        .font(.caption.weight(.semibold))
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .background(.ultraThinMaterial, in: Capsule())
                    Text("\(session?.photoCount ?? 0) foto")
                        .font(.headline.monospacedDigit())
                        .padding(.horizontal, 12).padding(.vertical, 6)
                        .background(.ultraThinMaterial, in: Capsule())
                }
                .padding()

                Spacer()

                if let message = camera.errorMessage ?? saveError {
                    Text(message)
                        .font(.footnote)
                        .multilineTextAlignment(.center)
                        .padding(10)
                        .background(.red.opacity(0.85), in: RoundedRectangle(cornerRadius: 8))
                        .foregroundStyle(.white)
                        .padding()
                }

                HStack {
                    thumbnail.frame(width: 64, height: 64)
                    Spacer()
                    ShutterButton(isBusy: camera.isCapturing) { camera.capture() }
                    Spacer()
                    Color.clear.frame(width: 64, height: 64)
                }
                .padding(.horizontal, 32)
                .padding(.bottom, 24)
            }
        }
        .statusBarHidden()
        .task {
            camera.onPhoto = { data in handle(data) }
            UIApplication.shared.isIdleTimerDisabled = true
            await camera.start()
        }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            camera.stop()
        }
    }

    @ViewBuilder private var thumbnail: some View {
        if let lastThumbnail {
            Image(uiImage: lastThumbnail)
                .resizable().scaledToFill()
                .frame(width: 64, height: 64)
                .clipShape(RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(.white.opacity(0.7)))
        } else {
            RoundedRectangle(cornerRadius: 8).fill(.white.opacity(0.15))
        }
    }

    private func handle(_ data: Data) {
        do {
            try store.addPhoto(to: sessionID, data: data)
            saveError = nil
        } catch {
            saveError = "Salvataggio non riuscito: \(error.localizedDescription)"
            return
        }
        flash = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.08) { flash = false }
        Task.detached(priority: .utility) {
            let thumb = UIImage(data: data)?.preparingThumbnail(of: CGSize(width: 160, height: 160))
            await MainActor.run { lastThumbnail = thumb }
        }
    }

    private func finish() {
        if var session {
            session.localStatus = .captured
            store.update(session)
        }
        dismiss()
    }
}

struct ShutterButton: View {
    let isBusy: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            ZStack {
                Circle().stroke(.white, lineWidth: 4).frame(width: 78, height: 78)
                Circle().fill(isBusy ? .gray : .white).frame(width: 64, height: 64)
            }
        }
        .disabled(isBusy)
        .accessibilityLabel("Scatta")
    }
}
