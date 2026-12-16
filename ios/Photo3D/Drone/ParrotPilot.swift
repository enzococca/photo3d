import Foundation
import GroundSdk
import Photo3DCore

/// Il pilotaggio dei Parrot (Anafi, Anafi USA, Anafi Ai) dall'iPhone, con GroundSdk.
///
/// Il telefono sta sul Wi‑Fi del drone (lo SkyController via USB su iOS non c'e': serve l'MFi di Parrot), e GroundSdk lo trova da
/// solo. Il piano della tratta arriva dal server già nel dialetto MAVLink di Parrot (lo scrive
/// `formati_volo.py`, verificato sui sorgenti di GroundSdk), si carica sul drone e si avvia; il
/// drone racconta l'ultimo comando eseguito, da cui si ricava il waypoint raggiunto. La ripresa
/// dopo il cambio batteria chiede al server la stessa tratta «da» quel waypoint.
@MainActor @Observable
final class ParrotPilot {
    enum Phase: Equatable { case none, uploading, ready, flying, interrupted, finished }

    private(set) var hasDrone = false
    private(set) var connected = false
    private(set) var modelName = ""
    private(set) var batteryLevel: Int?
    private(set) var phase: Phase = .none
    private(set) var reached = -1          // ultimo waypoint raggiunto, nella tratta intera
    private(set) var message: String?
    private(set) var legIndex: Int?
    private(set) var legPoints = 0

    private let groundSdk = GroundSdk()
    private var autoConnectionRef: Ref<AutoConnection>?
    private var drone: Drone?
    private var stateRef: Ref<DeviceState>?
    private var batteryRef: Ref<BatteryInfo>?
    private var gpsRef: Ref<Gps>?
    private var flightPlanRef: Ref<FlightPlanPilotingItf>?
    private var flightPlan: FlightPlanPilotingItf?
    private var gps: Gps?

    private var waypointItems: [Int] = []   // posizione dei comandi «vai al waypoint» nel file
    private var skipped = 0                 // waypoint già volati prima della ripresa
    private var lastUploadState: FlightPlanFileUploadState = .none
    private var wasActive = false
    private var uploadContinuation: CheckedContinuation<Void, Error>?

    struct PilotError: LocalizedError {
        let text: String
        var errorDescription: String? { text }
    }

    // MARK: - Collegamento

    func start() {
        guard autoConnectionRef == nil else { return }
        autoConnectionRef = groundSdk.getFacility(Facilities.autoConnection) { [weak self] auto in
            guard let self, let auto else { return }
            if auto.state != .started { auto.start() }
            if auto.drone?.uid != self.drone?.uid { self.attach(auto.drone) }
        }
    }

    private func attach(_ newDrone: Drone?) {
        stateRef = nil; batteryRef = nil; gpsRef = nil; flightPlanRef = nil
        flightPlan = nil; gps = nil; batteryLevel = nil
        drone = newDrone
        hasDrone = newDrone != nil
        guard let newDrone else { disconnect(); return }
        modelName = Self.name(of: newDrone.model)
        stateRef = newDrone.getState { [weak self] state in
            guard let self else { return }
            let now = state?.connectionState == .connected
            if now != self.connected { self.connected = now; if !now { self.disconnect() } }
        }
        batteryRef = newDrone.getInstrument(Instruments.batteryInfo) { [weak self] info in
            self?.batteryLevel = info?.batteryLevel
        }
        gpsRef = newDrone.getInstrument(Instruments.gps) { [weak self] g in self?.gps = g }
        flightPlanRef = newDrone.getPilotingItf(PilotingItfs.flightPlan) { [weak self] itf in
            self?.flightPlan = itf
            self?.observe(itf)
        }
    }

    private func disconnect() {
        connected = false
        if phase == .flying { phase = .interrupted; message = String(localized: "Collegamento perso: il drone rientra da solo.") }
    }

    static func name(of model: Drone.Model) -> String {
        switch model {
        case .anafi4k: return "Parrot Anafi"
        case .anafiThermal: return "Parrot Anafi Thermal"
        case .anafiUa, .anafiUsa: return "Parrot Anafi USA"
        case .anafi2: return "Parrot Anafi Ai"
        default: return "Parrot \(model)"
        }
    }

    var position: (Double, Double)? {
        guard let loc = gps?.lastKnownLocation else { return nil }
        return (loc.coordinate.latitude, loc.coordinate.longitude)
    }

    // MARK: - Il piano di volo

    /// Carica sul drone il file MAVLink della tratta (già nel dialetto di Parrot).
    func upload(mavlink: Data, legIndex: Int, legPoints: Int, skipped: Int = 0) async throws {
        guard connected, let flightPlan else { throw PilotError(text: String(localized: "Parrot non collegato, o piano di volo non disponibile.")) }
        let text = String(decoding: mavlink, as: UTF8.self)
        waypointItems = Self.waypointItems(in: text)
        guard !waypointItems.isEmpty else { throw PilotError(text: String(localized: "Il file del piano non ha waypoint.")) }
        let url = FileManager.default.temporaryDirectory.appending(path: "photo3d_\(Int(Date().timeIntervalSince1970)).mavlink")
        try mavlink.write(to: url, options: .atomic)
        self.legIndex = legIndex
        self.legPoints = legPoints
        self.skipped = skipped
        phase = .uploading
        message = String(localized: "Invio del piano al drone…")
        lastUploadState = .none
        try await withCheckedThrowingContinuation { (c: CheckedContinuation<Void, Error>) in
            uploadContinuation = c
            flightPlan.uploadFlightPlan(filepath: url.path)
        }
    }

    /// Decolla e vola la tratta caricata.
    func takeOff() throws {
        guard let flightPlan else { throw PilotError(text: String(localized: "Parrot non collegato.")) }
        guard phase == .ready, flightPlan.flightPlanFileIsKnown else { throw PilotError(text: String(localized: "Prepara prima il piano.")) }
        if !flightPlan.unavailabilityReasons.isEmpty {
            let reasons = flightPlan.unavailabilityReasons.map { "\($0)" }.sorted().joined(separator: ", ")
            throw PilotError(text: String(localized: "Il Parrot non può partire: \(reasons)"))
        }
        wasActive = false
        guard flightPlan.activate(restart: true) else {
            throw PilotError(text: String(localized: "Avvio non riuscito: \(flightPlan.latestActivationError)"))
        }
        phase = .flying
        reached = -1
        message = String(localized: "Missione in corso")
    }

    /// Ferma il piano e fa rientrare il drone, per il cambio batteria.
    func stop() {
        guard let drone else { return }
        if flightPlan?.state == .active { _ = flightPlan?.deactivate() }
        let rth = drone.getPilotingItf(PilotingItfs.returnHome)?.activate() ?? false
        phase = .interrupted
        message = rth ? "Piano fermato: il Parrot rientra al punto di decollo." : "Piano fermato: il Parrot resta fermo in aria, fallo rientrare col telecomando."
    }

    /// I waypoint, nel file, sono i comandi 16: la loro posizione dice quale è stato raggiunto.
    static func waypointItems(in mavlink: String) -> [Int] {
        var items: [Int] = []
        for line in mavlink.split(separator: "\n").dropFirst() {
            let fields = line.split(separator: "\t", omittingEmptySubsequences: false)
            if fields.count > 3, let index = Int(fields[0]), fields[3] == "16" { items.append(index) }
        }
        return items
    }

    private func observe(_ itf: FlightPlanPilotingItf?) {
        guard let itf else { return }
        if itf.latestUploadState != lastUploadState {
            lastUploadState = itf.latestUploadState
            switch itf.latestUploadState {
            case .uploaded:
                if let c = uploadContinuation { uploadContinuation = nil; phase = .ready; message = String(localized: "Piano caricato: pronto al decollo"); c.resume() }
            case .failed:
                if let c = uploadContinuation { uploadContinuation = nil; phase = .none; c.resume(throwing: PilotError(text: String(localized: "Il drone ha rifiutato il file del piano."))) }
            default: break
            }
        }
        let active = itf.state == .active
        if active && phase == .flying, let executed = itf.latestMissionItemExecuted {
            let index = waypointItems.filter { $0 <= Int(executed) }.count - 1
            if index >= 0 { reached = max(reached, index + skipped) }
            if itf.isPaused { message = String(localized: "Piano di volo in pausa sul drone") }
        }
        if wasActive && !active && phase == .flying {
            if let last = waypointItems.last, let executed = itf.latestMissionItemExecuted, Int(executed) >= last {
                phase = .finished; reached = legPoints - 1; message = String(localized: "Tratta finita: il drone rientra.")
            } else {
                phase = .interrupted; message = String(localized: "Interrotta: riprendi dal punto \(reached + 1).")
            }
        }
        wasActive = active
    }
}
