import Foundation

/// Lancia un comando esterno leggendone l'output riga per riga.
///
/// Punti delicati imparati sul campo: stdin va chiuso (un figlio che lo legge resterebbe fermo),
/// la pipe va svuotata da un callback su coda separata (leggerla dall'actor principale blocca), e
/// l'attesa della fine passa da `terminationHandler`, non da `waitUntilExit()`.
enum ProcessRunner {
    static func run(
        executable: String,
        arguments: [String],
        directory: URL? = nil,
        extraEnvironment: [String: String] = [:],
        onLine: @escaping @Sendable (String) -> Void
    ) async throws -> Int32 {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        if let directory { process.currentDirectoryURL = directory }

        var env = ProcessInfo.processInfo.environment
        let extraPath = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        env["PATH"] = (env["PATH"].map { $0 + ":" } ?? "") + extraPath
        env["HOME"] = env["HOME"] ?? NSHomeDirectory()
        for (key, value) in extraEnvironment { env[key] = value }
        process.environment = env

        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        process.standardInput = FileHandle.nullDevice

        let collector = LineCollector(onLine: onLine)
        pipe.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            if data.isEmpty { return }
            collector.append(data)
        }

        return try await withCheckedThrowingContinuation { continuation in
            process.terminationHandler = { finished in
                pipe.fileHandleForReading.readabilityHandler = nil
                let rest = pipe.fileHandleForReading.availableData
                if !rest.isEmpty { collector.append(rest) }
                collector.flush()
                continuation.resume(returning: finished.terminationStatus)
            }
            do {
                try process.run()
            } catch {
                pipe.fileHandleForReading.readabilityHandler = nil
                continuation.resume(throwing: error)
            }
        }
    }

    /// Spezza in righe i pezzi che arrivano dalla pipe (thread-safe).
    private final class LineCollector: @unchecked Sendable {
        private var buffer = Data()
        private let lock = NSLock()
        private let onLine: @Sendable (String) -> Void

        init(onLine: @escaping @Sendable (String) -> Void) { self.onLine = onLine }

        func append(_ data: Data) {
            lock.lock()
            buffer.append(data)
            var lines: [String] = []
            while let index = buffer.firstIndex(of: 0x0A) {
                let line = buffer[buffer.startIndex..<index]
                buffer.removeSubrange(buffer.startIndex...index)
                lines.append(String(decoding: line, as: UTF8.self))
            }
            lock.unlock()
            for line in lines { onLine(line) }
        }

        func flush() {
            lock.lock()
            let rest = buffer
            buffer.removeAll()
            lock.unlock()
            let text = String(decoding: rest, as: UTF8.self).trimmingCharacters(in: .newlines)
            if !text.isEmpty { onLine(text) }
        }
    }
}

/// Diario dell'app su file: serve a capire cosa è successo quando l'app parte da Finder.
enum AppLog {
    private static let url: URL = {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appending(path: "Photo3D")
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        return base.appending(path: "app.log")
    }()
    private static let lock = NSLock()

    static func write(_ message: String) {
        let line = "\(ISO8601DateFormatter().string(from: Date())) \(message)\n"
        lock.lock()
        defer { lock.unlock() }
        if let handle = try? FileHandle(forWritingTo: url) {
            handle.seekToEndOfFile()
            handle.write(Data(line.utf8))
            try? handle.close()
        } else {
            try? Data(line.utf8).write(to: url)
        }
    }
}
