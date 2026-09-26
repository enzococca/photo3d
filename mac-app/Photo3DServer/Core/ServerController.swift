import Foundation
import Observation
import os

/// Avvia e ferma `photo3d-server` (il bottone dell'app) e tiene lo stato leggibile a colpo d'occhio.
@MainActor @Observable
final class ServerController {
    enum Status: Equatable {
        case stopped
        case starting
        case running
        case failed(String)
    }

    private(set) var status: Status = .stopped
    private(set) var addresses: [String] = []
    private(set) var rootPath: String = ""
    private(set) var metashapeOK = false
    private(set) var log: [String] = []

    var isRunning: Bool { status == .running || status == .starting }

    private var process: Process?
    /// Il server appena fermato: il prossimo avvio aspetta che sia uscito davvero.
    private var precedente: Process?
    private let environment: PythonEnvironment

    init(environment: PythonEnvironment) {
        self.environment = environment
    }

    #if DEBUG
    static func previewRunning(environment: PythonEnvironment) -> ServerController {
        let c = ServerController(environment: environment)
        c.status = .running
        c.addresses = ["http://172.16.13.84:8765"]
        c.rootPath = "/Volumes/extesione4T/Photo3D"
        c.metashapeOK = true
        return c
    }
    #endif

    func start(root: URL, port: Int, uv: URL? = nil) {
        guard !isRunning else { return }
        status = .starting
        Task { await startChecked(root: root, port: port, uv: uv) }
    }

    /// macOS chiede il permesso per i volumi esterni: se non è concesso, qualunque lettura resta
    /// appesa (e il server figlio si pianterebbe in silenzio). Meglio scoprirlo qui e dirlo chiaro.
    private func startChecked(root: URL, port: Int, uv: URL?) async {
        guard await portaLibera(port) else { return }
        let path = root.path
        // La sonda vive in un Task SGANCIATO e corre contro il timeout via continuation:
        // un TaskGroup qui non funziona, perché aspetterebbe anche il figlio rimasto appeso
        // dentro FileManager (successo davvero: permesso TCC del volume esterno mai risposto,
        // gruppo che non ritorna, app ferma su "starting" senza un rigo di log).
        let reachable: Bool = await withCheckedContinuation { seguito in
            let consegnato = OSAllocatedUnfairLock(initialState: false)
            @Sendable func consegna(_ valore: Bool) {
                let primo = consegnato.withLock { fatto -> Bool in
                    if fatto { return false }
                    fatto = true
                    return true
                }
                if primo { seguito.resume(returning: valore) }
            }
            Task.detached {
                let fm = FileManager()
                try? fm.createDirectory(atPath: path, withIntermediateDirectories: true)
                consegna((try? fm.contentsOfDirectory(atPath: path)) != nil)
            }
            Task.detached {
                try? await Task.sleep(for: .seconds(4))
                consegna(false)
            }
        }
        guard reachable else {
            AppLog.write("accesso alla cartella \(path) non concesso o troppo lento")
            status = .failed(String(format: String(localized: "Cannot reach %@. If macOS asked for access to the external volume, press Allow and try again; or pick another folder with “Change…”."), path))
            return
        }
        launch(root: root, port: port, uv: uv)
    }

    private func launch(root: URL, port: Int, uv: URL?) {
        addresses = []
        log.removeAll()

        let tool = uv ?? environment.supportDirectory.appending(path: "uv")
        let uvPath = FileManager.default.isExecutableFile(atPath: tool.path)
            ? tool.path : "/opt/homebrew/bin/uv"

        // Il server si lancia DIRETTAMENTE dal venv quando c'è: così è figlio nostro e
        // terminate() lo ferma davvero. Passando da `uv run`, uccidere uv lasciava il
        // python orfano sulla porta — e il riavvio successivo moriva col codice 3.
        let diretto = environment.projectDirectory.appending(path: ".venv/bin/photo3d-server")
        let eseguibile: String
        var arguments: [String]
        if FileManager.default.isExecutableFile(atPath: diretto.path) {
            eseguibile = diretto.path
            arguments = ["--root", root.path, "--port", String(port)]
        } else {
            eseguibile = uvPath
            arguments = ["run", "photo3d-server", "--root", root.path, "--port", String(port)]
        }
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = (env["PATH"] ?? "") + ":/opt/homebrew/bin:/usr/local/bin"
        if let weights = environment.resolvedWeightsPath() {
            env["PHOTO3D_SAM_WEIGHTS"] = weights.path
        }

        let process = Process()
        process.executableURL = URL(fileURLWithPath: eseguibile)
        process.arguments = arguments
        process.currentDirectoryURL = environment.projectDirectory
        process.environment = env
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        process.standardInput = FileHandle.nullDevice
        pipe.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            guard !data.isEmpty else { return }
            let text = String(decoding: data, as: UTF8.self)
            Task { @MainActor in
                for line in text.split(separator: "\n", omittingEmptySubsequences: false) where !line.isEmpty {
                    self.append(String(line))
                }
            }
        }
        process.terminationHandler = { [weak self] proc in
            Task { @MainActor in
                guard let self else { return }
                // L'addio di un server già sostituito (fermato mentre partiva il nuovo) non deve
                // toccare quello nuovo: azzerargli il riferimento lo lasciava orfano sulla porta,
                // e ogni avvio dopo moriva col codice 3 (successo davvero, il 25/9).
                guard self.process === proc else {
                    AppLog.write("server precedente terminato: codice \(proc.terminationStatus)")
                    return
                }
                self.process = nil
                AppLog.write("server terminato: codice \(proc.terminationStatus)")
                if case .failed = self.status { return }
                self.status = proc.terminationStatus == 0 || proc.terminationReason == .uncaughtSignal
                    ? .stopped
                    : .failed(self.spiegazione(codice: proc.terminationStatus, porta: port))
            }
        }
        AppLog.write("server start: \(eseguibile) \(arguments.joined(separator: " "))")
        do {
            try process.run()
            self.process = process
        } catch {
            AppLog.write("server start ERRORE: \(error.localizedDescription)")
            status = .failed(error.localizedDescription)
        }
    }

    func stop() {
        if let p = process, p.isRunning { precedente = p }
        process?.terminate()
        process = nil
        status = .stopped
        addresses = []
    }

    /// Prima di partire la porta dev'essere libera. Il server appena fermato può stare ancora
    /// uscendo (si aspetta); un photo3d-server nostro rimasto orfano si chiude da qui; un altro
    /// programma si dice chiaro, invece di lasciar morire il nuovo server col codice 3.
    private func portaLibera(_ port: Int) async -> Bool {
        if let vecchio = precedente {
            precedente = nil
            if vecchio.isRunning {
                AppLog.write("aspetto che il server precedente esca")
                for _ in 0..<80 where vecchio.isRunning { try? await Task.sleep(for: .milliseconds(100)) }
            }
        }
        guard let pid = await chiOccupa(port) else { return true }
        let comando = await rigaDiComando(pid)
        let nostro = environment.projectDirectory.appending(path: ".venv/bin/photo3d-server").path
        if comando.contains(nostro) {
            AppLog.write("porta \(port) occupata da un nostro server orfano (pid \(pid)): lo chiudo")
            kill(pid, SIGTERM)
            for _ in 0..<80 {
                if await chiOccupa(port) == nil { return true }
                try? await Task.sleep(for: .milliseconds(100))
            }
            kill(pid, SIGKILL)
            try? await Task.sleep(for: .milliseconds(300))
            if await chiOccupa(port) == nil { return true }
        }
        AppLog.write("porta \(port) occupata da pid \(pid): \(comando)")
        status = .failed(String(format: String(localized: "Port %d is already in use by another program (pid %d). Change the port, or close that program."), port, pid))
        return false
    }

    private func chiOccupa(_ port: Int) async -> Int32? {
        let righe = RigheRaccolte()
        _ = try? await ProcessRunner.run(executable: "/usr/sbin/lsof", arguments: ["-ti", "tcp:\(port)", "-sTCP:LISTEN"]) { righe.aggiungi($0) }
        return righe.tutte.compactMap { Int32($0.trimmingCharacters(in: .whitespaces)) }.first
    }

    private func rigaDiComando(_ pid: Int32) async -> String {
        let righe = RigheRaccolte()
        _ = try? await ProcessRunner.run(executable: "/bin/ps", arguments: ["-o", "command=", "-p", String(pid)]) { righe.aggiungi($0) }
        return righe.tutte.joined(separator: " ")
    }

    private func spiegazione(codice: Int32, porta: Int) -> String {
        codice == 3     // STARTUP_FAILURE di uvicorn: quasi sempre la porta era occupata
            ? String(format: String(localized: "The server could not start (code 3): port %d was probably taken. Press Start again: a leftover server of the app is closed automatically."), porta)
            : String(format: String(localized: "The server exited with code %d."), codice)
    }

    private func append(_ line: String) {
        log.append(line)
        if log.count > 400 { log.removeFirst(log.count - 400) }
        parse(line)
    }

    /// Legge il banner del server: cartella, indirizzi, stato di Metashape.
    private func parse(_ line: String) {
        let trimmed = line.trimmingCharacters(in: .whitespaces)
        if trimmed.hasPrefix("cartella:") {
            rootPath = String(trimmed.dropFirst("cartella:".count)).trimmingCharacters(in: .whitespaces)
        } else if trimmed.hasPrefix("metashape:") {
            metashapeOK = trimmed.contains("(ok)")
        } else if trimmed.hasPrefix("indirizzi:") {
            addresses = String(trimmed.dropFirst("indirizzi:".count))
                .split(separator: ",")
                .map { $0.trimmingCharacters(in: .whitespaces) }
                .filter { !$0.isEmpty }
        } else if trimmed.contains("Uvicorn running") {
            status = .running
        } else if trimmed.lowercased().contains("address already in use") {      // uvicorn lo scrive minuscolo
            status = .failed(String(localized: "The port is already in use: change it, or close the other server."))
        }
    }
}

/// Righe raccolte dal callback di ProcessRunner, che arriva da un'altra coda.
private final class RigheRaccolte: @unchecked Sendable {
    private let lock = NSLock()
    private var righe: [String] = []
    func aggiungi(_ riga: String) { lock.lock(); righe.append(riga); lock.unlock() }
    var tutte: [String] { lock.lock(); defer { lock.unlock() }; return righe }
}
