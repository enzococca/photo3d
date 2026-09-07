package com.enzo.photo3d

import android.app.Application
import com.parrot.drone.groundsdk.GroundSdk
import com.parrot.drone.groundsdk.Ref
import com.parrot.drone.groundsdk.device.DeviceState
import com.parrot.drone.groundsdk.device.Drone
import com.parrot.drone.groundsdk.device.instrument.BatteryInfo
import com.parrot.drone.groundsdk.device.instrument.Gps
import com.parrot.drone.groundsdk.device.pilotingitf.Activable
import com.parrot.drone.groundsdk.device.pilotingitf.FlightPlanPilotingItf
import com.parrot.drone.groundsdk.device.pilotingitf.ReturnHomePilotingItf
import com.parrot.drone.groundsdk.facility.AutoConnection
import com.parrot.drone.groundsdk.mavlink.ChangeSpeedCommand
import com.parrot.drone.groundsdk.mavlink.MavlinkCommand
import com.parrot.drone.groundsdk.mavlink.MavlinkFiles
import com.parrot.drone.groundsdk.mavlink.MountControlCommand
import com.parrot.drone.groundsdk.mavlink.NavigateToWaypointCommand
import com.parrot.drone.groundsdk.mavlink.ReturnToLaunchCommand
import com.parrot.drone.groundsdk.mavlink.SetRoiCommand
import com.parrot.drone.groundsdk.mavlink.SetStillCaptureModeCommand
import com.parrot.drone.groundsdk.mavlink.StartPhotoCaptureCommand
import com.parrot.drone.groundsdk.mavlink.StopPhotoCaptureCommand
import com.parrot.drone.groundsdk.mavlink.TakeOffCommand
import kotlinx.coroutines.flow.MutableStateFlow
import java.io.File
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin

/**
 * Il pilotaggio dei Parrot (Anafi, Anafi USA, Anafi Ai) con GroundSDK.
 *
 * Il telefono si collega al drone dal suo Wi‑Fi o attraverso lo SkyController via USB, e
 * GroundSDK lo trova da solo (AutoConnection). La tratta diventa un piano di volo MAVLink nel
 * dialetto di Parrot, scritto dalle classi dell'SDK stesso: decollo, velocità, camera inclinata,
 * foto ogni tot metri (GPS-lapse) o una per punto, i waypoint col muso lungo la rotta o verso il
 * punto di mira, rientro. Si carica sul drone e si avvia; il drone racconta l'ultimo comando
 * eseguito, da cui si ricava il waypoint raggiunto per la ripresa dopo il cambio batteria, con
 * la stessa logica dei DJI (il pezzo che resta diventa un piano nuovo).
 *
 * Gli stati della missione sono quelli di [DroneManager], che fa da facciata: la schermata non
 * sa con quale SDK sta parlando.
 */
class ParrotManager(
    private val app: Application,
    private val missione: MutableStateFlow<StatoMissione>,
    /** Il drone si è collegato (stato con nome e batteria) o scollegato (null). */
    private val alCollegamento: (StatoDrone.Collegato?) -> Unit,
    private val ricorda: (raggiunto: Int, dove: PuntoVolo?) -> Unit,
    private val scorda: () -> Unit,
) {
    private var sdk: GroundSdk? = null
    private var autoRef: Ref<AutoConnection>? = null
    private var drone: Drone? = null
    private var statoRef: Ref<DeviceState>? = null
    private var batteriaRef: Ref<BatteryInfo>? = null
    private var gpsRef: Ref<Gps>? = null
    private var pianoRef: Ref<FlightPlanPilotingItf>? = null
    private var piano: FlightPlanPilotingItf? = null
    private var gps: Gps? = null
    private var batteria: Int? = null

    var collegato = false
        private set

    private var percorsoCaricato: Percorso? = null
    /** La posizione, nel file, dei comandi «vai al waypoint»: da lì si legge il punto raggiunto. */
    private var indiciWaypoint: List<Int> = emptyList()
    private var scartiRipresa = 0
    private var attesaCaricamento: ((Boolean, String) -> Unit)? = null
    private var ultimoCaricamento = FlightPlanPilotingItf.UploadState.NONE
    private var eraAttivo = false

    // ---------- collegamento

    /** Apre la sessione GroundSDK e lascia che trovi il drone: si può chiamare più volte. */
    fun avvia() {
        if (sdk != null) return
        val sessione = runCatching { GroundSdk.newSession(app, null).also { it.resume() } }.getOrNull() ?: return
        sdk = sessione
        autoRef = sessione.getFacility(AutoConnection::class.java) { auto ->
            if (auto == null) return@getFacility
            if (auto.status != AutoConnection.Status.STARTED) auto.start()
            val d = auto.drone
            if (d?.uid != drone?.uid) cambiaDrone(d)
        }
    }

    private fun cambiaDrone(d: Drone?) {
        listOf(statoRef, batteriaRef, gpsRef, pianoRef).forEach { runCatching { it?.close() } }
        statoRef = null; batteriaRef = null; gpsRef = null; pianoRef = null
        piano = null; gps = null; batteria = null
        drone = d
        if (d == null) { scollega(); return }
        statoRef = d.getState { stato ->
            val ora = stato?.connectionState == DeviceState.ConnectionState.CONNECTED
            if (ora != collegato) { collegato = ora; if (ora) annuncia() else scollega() }
        }
        batteriaRef = d.getInstrument(BatteryInfo::class.java) { info ->
            batteria = info?.charge     // percentuale di carica
            if (collegato) annuncia()
        }
        gpsRef = d.getInstrument(Gps::class.java) { g -> gps = g }
        pianoRef = d.getPilotingItf(FlightPlanPilotingItf::class.java) { itf ->
            piano = itf
            osserva(itf)
        }
    }

    private fun annuncia() = alCollegamento(StatoDrone.Collegato(nomeModello(), batteria))

    private fun scollega() {
        val eraCollegato = collegato
        collegato = false
        if (eraCollegato) alCollegamento(null)
        interrompi()
    }

    /** Il nome del modello per la schermata; contiene «Anafi» così il profilo camera si sceglie da solo. */
    private fun nomeModello(): String = when (val m = drone?.model?.name ?: "") {
        "ANAFI_4K" -> "Parrot Anafi"
        "ANAFI_THERMAL" -> "Parrot Anafi Thermal"
        "ANAFI_UA", "ANAFI_USA" -> "Parrot Anafi USA"
        "ANAFI_2" -> "Parrot Anafi Ai"
        "" -> "Parrot"
        else -> "Parrot " + m.replace('_', ' ').lowercase().replaceFirstChar { it.uppercase() }
    }

    fun posizione(): PuntoVolo? = runCatching {
        gps?.lastKnownLocation?.let { PuntoVolo(it.latitude, it.longitude) }
    }.getOrNull()

    // ---------- il piano di volo

    /** Scrive il piano della tratta con le classi di GroundSDK e lo carica sul drone. */
    fun preparaMissione(percorso: Percorso, al: (Boolean, String) -> Unit) {
        val itf = piano ?: run { al(false, app.getString(R.string.parrot_non_pronto)); return }
        val nome = "photo3d_${System.currentTimeMillis() / 1000}"
        val file = File(File(app.cacheDir, "missioni").apply { mkdirs() }, "$nome.mavlink")
        val (comandi, indici) = comandi(percorso)
        val esito = runCatching { MavlinkFiles.generate(file, comandi) }
        if (esito.isFailure) {
            al(false, app.getString(R.string.piano_non_generato, esito.exceptionOrNull()?.message ?: ""))
            return
        }
        percorsoCaricato = percorso
        indiciWaypoint = indici
        scartiRipresa = 0
        attesaCaricamento = al
        ultimoCaricamento = FlightPlanPilotingItf.UploadState.NONE
        missione.value = StatoMissione(FaseMissione.CARICAMENTO, nome, percorso.punti.size,
                                       messaggio = app.getString(R.string.invio_piano))
        itf.uploadFlightPlan(file)
    }

    /** Il piano nel dialetto di Parrot, e le posizioni dei waypoint dentro. */
    internal fun comandi(p: Percorso): Pair<List<MavlinkCommand>, List<Int>> {
        val out = mutableListOf<MavlinkCommand>()
        val indici = mutableListOf<Int>()
        val v = p.velocitaEffettiva
        val intervallo = p.modoScatto == ModoScatto.INTERVALLO
        val passo = max(if (intervallo) v * (p.intervallo ?: 2.0) else p.passoFoto, 1.0)
        out += TakeOffCommand()
        out += ChangeSpeedCommand(ChangeSpeedCommand.SpeedType.GROUND_SPEED, v)
        out += MountControlCommand(p.inclinazione)
        p.poi?.let { out += SetRoiCommand(it.lat, it.lon, 0.0) }
        if (intervallo) {
            out += SetStillCaptureModeCommand(SetStillCaptureModeCommand.Mode.GPSLAPSE, passo)
            out += StartPhotoCaptureCommand(0.0, 0, StartPhotoCaptureCommand.Format.RECTILINEAR)
        }
        p.punti.forEachIndexed { i, punto ->
            indici += out.size
            out += NavigateToWaypointCommand(punto.lat, punto.lon, p.quota, muso(p, i), 0.0, 1.0)
            if (!intervallo) out += StartPhotoCaptureCommand(0.0, 1, StartPhotoCaptureCommand.Format.RECTILINEAR)
        }
        if (intervallo) out += StopPhotoCaptureCommand()
        out += ReturnToLaunchCommand()
        return out to indici
    }

    /** Dove guarda il drone al punto i: verso il punto di mira, o lungo la rotta. */
    private fun muso(p: Percorso, i: Int): Double = when {
        p.poi != null -> rottaGradi(p.punti[i], p.poi)
        i + 1 < p.punti.size -> rottaGradi(p.punti[i], p.punti[i + 1])
        i > 0 -> rottaGradi(p.punti[i - 1], p.punti[i])
        else -> 0.0
    }

    fun avviaMissione(al: (Boolean, String) -> Unit) {
        val itf = piano ?: run { al(false, app.getString(R.string.parrot_non_pronto)); return }
        if (percorsoCaricato == null || !itf.isFlightPlanFileKnown) { al(false, app.getString(R.string.prima_piano)); return }
        val motivi = itf.unavailabilityReasons
        if (itf.state == Activable.State.UNAVAILABLE || motivi.isNotEmpty()) {
            al(false, app.getString(R.string.parrot_non_disponibile,
                motivi.joinToString(", ") { it.name.lowercase().replace('_', ' ') }))
            return
        }
        eraAttivo = false
        if (itf.activate(true)) {
            missione.value = missione.value.copy(fase = FaseMissione.IN_VOLO, raggiunto = -1, fermatoA = null,
                                                 messaggio = app.getString(R.string.missione_corso))
            al(true, app.getString(R.string.missione_avviata))
        } else {
            al(false, app.getString(R.string.avvio_non_riuscito, itf.latestActivationError.name.lowercase().replace('_', ' ')))
        }
    }

    /** Come per i DJI: quel che resta della tratta diventa un piano nuovo, che si carica e si avvia. */
    fun riprendiMissione(percorsoTratta: Percorso, raggiunto: Int, fermatoA: PuntoVolo?, al: (Boolean, String) -> Unit) {
        val resto = percorsoTratta.daRipresa(raggiunto, fermatoA)
        val scartati = percorsoTratta.punti.size - resto.punti.size
        preparaMissione(resto) { ok, testo ->
            if (!ok) { al(false, testo); return@preparaMissione }
            missione.value = missione.value.copy(punti = percorsoTratta.punti.size)
            scartiRipresa = max(0, scartati)
            avviaMissione { avviato, esito ->
                al(avviato, if (avviato) app.getString(R.string.ripresa_da, raggiunto + 1) else esito)
            }
        }
    }

    /** Ferma il piano e fa rientrare il drone: come a fine tratta, per il cambio batteria. */
    fun fermaMissione(al: (Boolean, String) -> Unit) {
        val itf = piano ?: run { al(false, app.getString(R.string.nessuna_missione)); return }
        if (itf.state == Activable.State.ACTIVE) itf.deactivate()
        val rientro = runCatching { drone?.getPilotingItf(ReturnHomePilotingItf::class.java)?.activate() }.getOrNull() == true
        val corrente = missione.value
        missione.value = corrente.copy(fase = FaseMissione.INTERROTTA, fermatoA = posizione() ?: corrente.fermatoA,
                                       messaggio = app.getString(R.string.missione_fermata))
        ricorda(corrente.raggiunto, missione.value.fermatoA)
        al(true, app.getString(if (rientro) R.string.parrot_fermato else R.string.parrot_fermato_hover))
    }

    /** Il drone racconta caricamento, stato del piano e ultimo comando eseguito. */
    private fun osserva(itf: FlightPlanPilotingItf?) {
        if (itf == null) return
        val caricamento = itf.latestUploadState
        if (caricamento != ultimoCaricamento) {
            ultimoCaricamento = caricamento
            when (caricamento) {
                FlightPlanPilotingItf.UploadState.UPLOADED -> attesaCaricamento?.let { al ->
                    attesaCaricamento = null
                    missione.value = missione.value.copy(fase = FaseMissione.PRONTA, messaggio = app.getString(R.string.piano_pronto))
                    al(true, app.getString(R.string.piano_caricato))
                }
                FlightPlanPilotingItf.UploadState.FAILED -> attesaCaricamento?.let { al ->
                    attesaCaricamento = null
                    missione.value = StatoMissione(FaseMissione.NESSUNA)
                    al(false, app.getString(R.string.invio_piano_fallito, app.getString(R.string.parrot_rifiuta_piano)))
                }
                else -> {}
            }
        }
        val attivo = itf.state == Activable.State.ACTIVE
        val corrente = missione.value
        if (attivo && corrente.fase == FaseMissione.IN_VOLO) {
            val eseguito = itf.latestMissionItemExecuted
            val indice = indiciWaypoint.count { it <= eseguito } - 1
            if (indice >= 0) {
                val dove = posizione()
                val raggiunto = indice + scartiRipresa
                missione.value = corrente.copy(raggiunto = max(corrente.raggiunto, raggiunto), fermatoA = dove ?: corrente.fermatoA)
                ricorda(missione.value.raggiunto, dove)
            }
            if (itf.isPaused) missione.value = missione.value.copy(messaggio = app.getString(R.string.parrot_in_pausa))
        }
        if (eraAttivo && !attivo && corrente.fase == FaseMissione.IN_VOLO) {
            val ultimo = indiciWaypoint.lastOrNull() ?: -1
            if (ultimo >= 0 && itf.latestMissionItemExecuted >= ultimo) {
                missione.value = corrente.copy(fase = FaseMissione.FINITA, raggiunto = corrente.punti - 1,
                                               messaggio = app.getString(R.string.fase_finita))
                scorda()
            } else {
                missione.value = corrente.copy(fase = FaseMissione.INTERROTTA, fermatoA = posizione() ?: corrente.fermatoA,
                                               messaggio = app.getString(R.string.fase_interrotta))
                ricorda(corrente.raggiunto, missione.value.fermatoA)
            }
        }
        eraAttivo = attivo
    }

    private fun interrompi() {
        val corrente = missione.value
        if (corrente.fase != FaseMissione.IN_VOLO) return
        missione.value = corrente.copy(fase = FaseMissione.INTERROTTA, messaggio = app.getString(R.string.fase_interrotta))
        ricorda(corrente.raggiunto, corrente.fermatoA)
        eraAttivo = false
    }

    companion object {
        /** La direzione da a verso b, in gradi da nord in senso orario. */
        fun rottaGradi(a: PuntoVolo, b: PuntoVolo): Double {
            val lat1 = Math.toRadians(a.lat)
            val lat2 = Math.toRadians(b.lat)
            val dLon = Math.toRadians(b.lon - a.lon)
            val x = sin(dLon) * cos(lat2)
            val y = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dLon)
            return (Math.toDegrees(atan2(x, y)) + 360.0) % 360.0
        }
    }
}
