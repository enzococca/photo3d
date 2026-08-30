import Foundation
import Observation

/// Prepara e aggiorna l'ambiente Python del server usando `uv`, senza chiedere nulla all'utente:
/// base leggera all'avvio, riconoscimento oggetto (torch/SAM2, ~1 GB) solo su richiesta.
@MainActor @Observable
final class PythonEnvironment {
    enum State: Equatable {
        case notReady
        case preparing(String)
        case ready
        case failed(String)
    }

    private(set) var state: State = .notReady
    private(set) var masksInstalled = false
    private(set) var log: [String] = []

    /// ~/Library/Application Support/Photo3D
    let supportDirectory: URL
    /// copia di lavoro del sorgente del server (il bundle è di sola lettura)
    var projectDirectory: URL { supportDirectory.appending(path: "project") }
    var weightsURL: URL { supportDirectory.appending(path: "weights/sam2.1_s.pt") }

    private var uvURL: URL?

    init() {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        supportDirectory = base.appending(path: "Photo3D")
        try? FileManager.default.createDirectory(at: supportDirectory, withIntermediateDirectories: true)
        masksInstalled = FileManager.default.fileExists(atPath: sitePackagesTorch.path)
    }

    private var sitePackagesTorch: URL {
        projectDirectory.appending(path: ".venv/lib/python3.13/site-packages/torch")
    }

    // MARK: - Preparazione

    func prepare() async {
        AppLog.write("prepare: inizio")
        do {
            state = .preparing(String(localized: "Looking for uv…"))
            let uv = try await locateOrDownloadUV()
            uvURL = uv
            state = .preparing(String(localized: "Copying the server…"))
            try syncSourceFromBundle()
            state = .preparing(String(localized: "Installing the base dependencies…"))
            // --inexact: non rimuove quello che c'è già (senza, disinstallerebbe torch a ogni avvio)
            try await run(uv, ["sync", "--no-dev", "--inexact"], in: projectDirectory)
            masksInstalled = FileManager.default.fileExists(atPath: sitePackagesTorch.path)
            state = .ready
            AppLog.write("prepare: pronto (maschere: \(masksInstalled))")
        } catch {
            AppLog.write("prepare: ERRORE \(error.localizedDescription)")
            state = .failed(error.localizedDescription)
        }
    }

    func installMasks() async {
        do {
            let uv: URL
            if let existing = uvURL {
                uv = existing
            } else {
                uv = try await locateOrDownloadUV()
                uvURL = uv
            }
            state = .preparing(String(localized: "Downloading torch and SAM2 (~1 GB)…"))
            try await run(uv, ["sync", "--extra", "masks", "--no-dev", "--inexact"], in: projectDirectory)
            if !FileManager.default.fileExists(atPath: weightsURL.path) {
                state = .preparing(String(localized: "Downloading the SAM2 weights (88 MB)…"))
                try await downloadWeights()
            }
            masksInstalled = true
            state = .ready
        } catch {
            state = .failed(error.localizedDescription)
        }
    }

    /// Percorso dei pesi da passare al server: quelli scaricati, o quelli già presenti sul Mac.
    func resolvedWeightsPath() -> URL? {
        let candidates = [
            weightsURL,
            URL(fileURLWithPath: "/Volumes/extesione4T/lagoi/Lagoi2026/scripts/maschere/sam2.1_s.pt"),
        ]
        return candidates.first { FileManager.default.fileExists(atPath: $0.path) }
    }

    // MARK: - Interno

    private func syncSourceFromBundle() throws {
        guard let bundled = Bundle.main.url(forResource: "server", withExtension: nil) else {
            throw Failure(String(localized: "Server source not found in the bundle"))
        }
        try FileManager.default.createDirectory(at: projectDirectory, withIntermediateDirectories: true)
        for item in ["photo3d_server", "pyproject.toml", "uv.lock"] {
            let src = bundled.appending(path: item)
            let dst = projectDirectory.appending(path: item)
            guard FileManager.default.fileExists(atPath: src.path) else { continue }
            try? FileManager.default.removeItem(at: dst)
            try FileManager.default.copyItem(at: src, to: dst)
        }
    }

    private func locateOrDownloadUV() async throws -> URL {
        let local = supportDirectory.appending(path: "uv")
        let candidates = [local, URL(fileURLWithPath: "/opt/homebrew/bin/uv"),
                          URL(fileURLWithPath: "/usr/local/bin/uv"),
                          FileManager.default.homeDirectoryForCurrentUser.appending(path: ".local/bin/uv")]
        if let found = candidates.first(where: { FileManager.default.isExecutableFile(atPath: $0.path) }) {
            return found
        }
        state = .preparing(String(localized: "Downloading uv…"))
        let arch = ProcessInfo.processInfo.machineHardwareName == "x86_64" ? "x86_64" : "aarch64"
        let url = URL(string: "https://github.com/astral-sh/uv/releases/latest/download/uv-\(arch)-apple-darwin.tar.gz")!
        let (tmp, _) = try await URLSession.shared.download(from: url)
        let unpack = supportDirectory.appending(path: "uv-unpack")
        try? FileManager.default.removeItem(at: unpack)
        try FileManager.default.createDirectory(at: unpack, withIntermediateDirectories: true)
        _ = try await ProcessRunner.run(executable: "/usr/bin/tar", arguments: ["xzf", tmp.path, "-C", unpack.path]) { _ in }
        guard let found = FileManager.default.enumerator(at: unpack, includingPropertiesForKeys: nil)?
            .compactMap({ $0 as? URL }).first(where: { $0.lastPathComponent == "uv" }) else {
            throw Failure(String(localized: "uv not found in the downloaded archive"))
        }
        try? FileManager.default.removeItem(at: local)
        try FileManager.default.moveItem(at: found, to: local)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: local.path)
        return local
    }

    private func downloadWeights() async throws {
        let url = URL(string: "https://github.com/ultralytics/assets/releases/download/v8.3.0/sam2.1_s.pt")!
        try FileManager.default.createDirectory(at: weightsURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        let (tmp, response) = try await URLSession.shared.download(from: url)
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
            throw Failure(String(localized: "Could not download the model weights"))
        }
        try? FileManager.default.removeItem(at: weightsURL)
        try FileManager.default.moveItem(at: tmp, to: weightsURL)
    }

    @discardableResult
    private func run(_ tool: URL, _ arguments: [String], in directory: URL? = nil) async throws -> Int32 {
        AppLog.write("run: \(tool.path) \(arguments.joined(separator: " ")) [cwd \(directory?.path ?? "-")]")
        let status = try await ProcessRunner.run(
            executable: tool.path, arguments: arguments, directory: directory
        ) { line in
            Task { @MainActor in self.append(line) }
        }
        AppLog.write("exit \(status): \(tool.lastPathComponent) \(arguments.first ?? "")")
        if status != 0 {
            throw Failure("\(tool.lastPathComponent) \(arguments.first ?? "") ha risposto \(status)")
        }
        return status
    }

    private func append(_ line: String) {
        log.append(line)
        if log.count > 300 { log.removeFirst(log.count - 300) }
        if case .preparing = state { state = .preparing(line) }
    }

    #if DEBUG
    /// Stato finto per anteprime/snapshot (nessun processo avviato).
    static func previewReady(masksInstalled: Bool) -> PythonEnvironment {
        let env = PythonEnvironment()
        env.state = .ready
        env.masksInstalled = masksInstalled
        return env
    }
    #endif

    struct Failure: LocalizedError {
        let message: String
        init(_ message: String) { self.message = message }
        var errorDescription: String? { message }
    }
}

extension ProcessInfo {
    var machineHardwareName: String {
        var info = utsname()
        uname(&info)
        return withUnsafePointer(to: &info.machine) {
            $0.withMemoryRebound(to: CChar.self, capacity: 1) { String(cString: $0) }
        }
    }
}
