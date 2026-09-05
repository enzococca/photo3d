package com.enzo.photo3d

import android.app.Application
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import androidx.core.content.ContextCompat
import com.dji.wpmzsdk.common.data.Template
import com.dji.wpmzsdk.manager.WPMZManager
import dji.sdk.keyvalue.key.FlightControllerKey
import dji.sdk.keyvalue.key.KeyTools
import dji.sdk.keyvalue.key.ProductKey
import dji.sdk.keyvalue.value.camera.MediaFileType
import dji.sdk.wpmz.value.mission.*
import dji.v5.common.callback.CommonCallbacks
import dji.v5.common.error.IDJIError
import dji.v5.common.register.DJISDKInitEvent
import dji.v5.manager.KeyManager
import dji.v5.manager.SDKManager
import dji.v5.manager.aircraft.waypoint3.WaypointMissionManager
import dji.v5.manager.datacenter.MediaDataCenter
import dji.v5.manager.interfaces.ICameraStreamManager
import dji.sdk.keyvalue.value.common.ComponentIndexType
import android.view.Surface
import dji.v5.manager.datacenter.media.MediaFile
import dji.v5.manager.datacenter.media.MediaFileDownloadListener
import dji.v5.manager.datacenter.media.PullMediaFileListParam
import dji.v5.manager.interfaces.SDKManagerCallback
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.io.File
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.PI

/** Stato del collegamento col drone, raccontato in italiano semplice. */
sealed interface StatoDrone {
    data object NonConfigurato : StatoDrone           // manca la chiave DJI nella build
    data object Registrazione : StatoDrone
    data class Errore(val messaggio: String) : StatoDrone
    data object InAttesa : StatoDrone                 // SDK pronto, telecomando non collegato
    data class Collegato(val modello: String, val batteria: Int?) : StatoDrone
}

private data class Quadrupla(val a: Double, val b: Double, val c: Double, val d: Double)

/** Un punto del piano di volo. */
data class PuntoVolo(val lat: Double, val lon: Double)

/**
 * La camera del drone, quel tanto che basta alla griglia: larghezza del sensore e focale
 * reale danno l'impronta a terra, da cui passo di scatto e distanza fra le strisciate.
 * I valori sono quelli dichiarati da DJI; se il tuo drone monta un'ottica diversa puoi
 * correggerli a mano nella schermata.
 */
data class ProfiloCamera(
    val nome: String,
    val larghezzaSensoreMm: Double,
    val focaleMm: Double,
    /** Se c'è, l'etichetta va letta dalle risorse: il nome contiene parole da tradurre. */
    val idNome: Int? = null,
) {
    companion object {
        // I modelli coperti dal Mobile SDK v5 (l'unico che permette a un'app di pilotare).
        val TUTTI = listOf(
            ProfiloCamera("Mini 3 / Mini 3 Pro", 9.6, 6.4),          // 1/1.3", 24 mm equiv.
            ProfiloCamera("Mini 4 Pro", 9.6, 6.4),                   // 1/1.3", 24 mm equiv.
            ProfiloCamera("Mavic 3E / 3M", 17.3, 12.3, R.string.cam_mavic3e), // 4/3", 24 mm equiv.
            ProfiloCamera("Mavic 3T", 6.4, 4.4, R.string.cam_mavic3t),         // 1/2", 24 mm equiv.
            ProfiloCamera("Matrice 30 / 30T", 6.4, 4.4, R.string.cam_m30),
            ProfiloCamera("Matrice 4E / 4T", 17.3, 12.3),
            ProfiloCamera("Matrice 300 / 350 + P1 (35 mm)", 35.9, 35.0),
            ProfiloCamera("Other drone", 9.6, 6.4, R.string.cam_altro),
        )

        /** Sceglie il profilo dal modello annunciato dal drone collegato. */
        fun perModello(modello: String?): ProfiloCamera {
            val m = (modello ?: "").uppercase()
            return when {
                m.contains("MINI_4") || m.contains("MINI 4") -> TUTTI[1]
                m.contains("MINI_3") || m.contains("MINI 3") -> TUTTI[0]
                m.contains("M3E") || m.contains("MAVIC_3_ENTERPRISE") || m.contains("M3M") -> TUTTI[2]
                m.contains("M3T") || m.contains("THERMAL") -> TUTTI[3]
                m.contains("M30") -> TUTTI[4]
                m.contains("M4E") || m.contains("M4T") || m.contains("MATRICE_4") -> TUTTI[5]
                m.contains("M300") || m.contains("M350") -> TUTTI[6]
                else -> TUTTI[1]
            }
        }
    }
}

/**
 * Piano di volo a griglia per la fotogrammetria.
 *
 * Da area, altezza e sovrapposizioni ricava le strisciate e i punti di scatto. Le formule
 * partono dalla camera: con una focale equivalente e un sensore noti, l'impronta a terra
 * (footprint) dipende solo dalla quota; da lì passo fra le foto e distanza fra le strisciate.
 */
data class PianoVolo(
    val nome: String,
    val centro: PuntoVolo,
    val latoMetri: Double = 60.0,        // area quadrata attorno al centro
    val altezzaMetri: Double = 40.0,
    val sovrapposizioneAvanti: Double = 0.80,
    val sovrapposizioneLato: Double = 0.65,
    val velocita: Double = 4.0,
    val camera: ProfiloCamera = ProfiloCamera.TUTTI[1],
    /** Direzione delle strisciate, in gradi: 0 = nord-sud. Si allinea al lato lungo dell'area. */
    val orientamentoGradi: Double = 0.0,
    /** Inclinazione della camera in gradi: -90 = a picco (mappatura), 0 = orizzonte (facciate). */
    val inclinazioneGradi: Double = -90.0,
    /** Area disegnata a mano: se c'è, comanda lei al posto del quadrato attorno al centro. */
    val poligono: List<PuntoVolo> = emptyList(),
) {
    /** Quanti metri di terreno entrano nel lato lungo della foto, alla quota scelta. */
    val improntaMetri: Double get() = camera.larghezzaSensoreMm / camera.focaleMm * altezzaMetri

    val passoFoto: Double get() = improntaMetri * (1 - sovrapposizioneAvanti)
    val passoStrisciata: Double get() = improntaMetri * (1 - sovrapposizioneLato)

    /** Griglia a serpentina: le strisciate si percorrono a andata e ritorno.
     *
     *  La direzione delle strisciate si ottiene ruotando il SISTEMA DI RIFERIMENTO, non i punti
     *  già scelti: si porta il poligono nel sistema della griglia, lì si riempie e si filtra, e
     *  solo alla fine si torna nel mondo. Ruotando i punti alla fine, su un'area stretta finivano
     *  quasi tutti fuori dall'area disegnata (misurato: 75% su una trincea di 90×12 m).
     */
    fun punti(): List<PuntoVolo> {
        val metriPerGradoLat = 111_320.0
        val metriPerGradoLon = 111_320.0 * cos(centro.lat * PI / 180.0)
        val angolo = orientamentoGradi * PI / 180.0
        val cosA = kotlin.math.cos(angolo)
        val senA = kotlin.math.sin(angolo)

        // metri rispetto al centro, e passaggio nel sistema ruotato (e ritorno)
        fun locali(p: PuntoVolo) =
            (p.lon - centro.lon) * metriPerGradoLon to (p.lat - centro.lat) * metriPerGradoLat
        fun versoGriglia(x: Double, y: Double) = (x * cosA + y * senA) to (-x * senA + y * cosA)
        fun versoMondo(x: Double, y: Double) = (x * cosA - y * senA) to (x * senA + y * cosA)

        val bordo = poligono.map { locali(it) }.map { versoGriglia(it.first, it.second) }
        val (minX, maxX, minY, maxY) = if (bordo.size >= 3) {
            Quadrupla(bordo.minOf { it.first }, bordo.maxOf { it.first },
                      bordo.minOf { it.second }, bordo.maxOf { it.second })
        } else {
            val m = latoMetri / 2
            Quadrupla(-m, m, -m, m)
        }

        val larghezza = maxX - minX
        val altezza = maxY - minY
        // Strisciate e scatti stanno a MEZZO PASSO dai bordi, come nei pianificatori di volo:
        // così nessuno cade sul confine (dove il calcolo è ambiguo) e anche un'area stretta
        // ruotata riceve la sua passata.
        val strisciate = max(1, kotlin.math.round(larghezza / max(passoStrisciata, 1.0)).toInt())

        val punti = mutableListOf<PuntoVolo>()
        for (s in 0 until strisciate) {
            val x = minX + larghezza * (s + 0.5) / strisciate
            val tratti = if (bordo.size >= 3) tratti(x, bordo) else listOf(minY to maxY)
            val scatti = mutableListOf<Pair<Double, Double>>()
            for ((da, a) in tratti) {
                val lunghezza = a - da
                val quanti = max(1, kotlin.math.round(lunghezza / max(passoFoto, 0.5)).toInt())
                for (k in 0 until quanti) {
                    scatti += x to (da + lunghezza * (k + 0.5) / quanti)
                }
            }
            val ordinati = if (s % 2 == 0) scatti else scatti.reversed()
            for ((px, py) in ordinati) {
                val (xm, ym) = versoMondo(px, py)
                punti += PuntoVolo(
                    lat = centro.lat + ym / metriPerGradoLat,
                    lon = centro.lon + xm / metriPerGradoLon,
                )
            }
        }
        return punti
    }

    /** I tratti in cui la strisciata verticale in `x` sta dentro il poligono. Regge anche le
     *  forme concave: la retta può entrare e uscire più volte. */
    private fun tratti(x: Double, bordo: List<Pair<Double, Double>>): List<Pair<Double, Double>> {
        val incroci = mutableListOf<Double>()
        var j = bordo.size - 1
        for (i in bordo.indices) {
            val (xi, yi) = bordo[i]
            val (xj, yj) = bordo[j]
            if ((xi > x) != (xj > x)) {
                incroci += yi + (x - xi) * (yj - yi) / (xj - xi)
            }
            j = i
        }
        incroci.sort()
        val fuori = mutableListOf<Pair<Double, Double>>()
        var k = 0
        while (k + 1 < incroci.size) {
            if (incroci[k + 1] > incroci[k]) fuori += incroci[k] to incroci[k + 1]
            k += 2
        }
        return fuori
    }

    /** Il punto è dentro il poligono? Conteggio delle intersezioni (ray casting). */
    private fun dentro(x: Double, y: Double, bordo: List<Pair<Double, Double>>): Boolean {
        var dentro = false
        var j = bordo.size - 1
        for (i in bordo.indices) {
            val (xi, yi) = bordo[i]
            val (xj, yj) = bordo[j]
            if ((yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) dentro = !dentro
            j = i
        }
        return dentro
    }

    /** Il bordo dell'area: il poligono disegnato, oppure il quadrato attorno al centro. */
    fun perimetro(): List<PuntoVolo> {
        if (poligono.size >= 3) return poligono
        val metriPerGradoLat = 111_320.0
        val metriPerGradoLon = 111_320.0 * cos(centro.lat * PI / 180.0)
        val m = latoMetri / 2
        val angolo = orientamentoGradi * PI / 180.0
        return listOf(-m to -m, m to -m, m to m, -m to m).map { (x, y) ->
            val xr = x * kotlin.math.cos(angolo) - y * kotlin.math.sin(angolo)
            val yr = x * kotlin.math.sin(angolo) + y * kotlin.math.cos(angolo)
            PuntoVolo(centro.lat + yr / metriPerGradoLat, centro.lon + xr / metriPerGradoLon)
        }
    }

    /** Stima grossolana della durata, utile per sapere se basta una batteria. */
    fun minutiStimati(): Int {
        val punti = punti()
        val metriPerGradoLat = 111_320.0
        val metriPerGradoLon = 111_320.0 * cos(centro.lat * PI / 180.0)
        var metri = 0.0
        for (i in 1 until punti.size) {
            val dx = (punti[i].lon - punti[i - 1].lon) * metriPerGradoLon
            val dy = (punti[i].lat - punti[i - 1].lat) * metriPerGradoLat
            metri += kotlin.math.sqrt(dx * dx + dy * dy)
        }
        return ((metri / max(velocita, 0.5)) / 60).toInt() + 1
    }
}

/**
 * Collegamento col drone DJI (solo Android, Mobile SDK v5).
 *
 * Il telefono si collega **al telecomando** con un cavo USB: da lì l'SDK vede il drone.
 * Qui c'è quello che serve alla fotogrammetria: riconoscere il drone, mandargli un piano
 * di volo a griglia con scatto a intervallo, e scaricare le foto dalla scheda dentro una
 * sessione — senza lettore di schede e senza passare dal rullino.
 */
class DroneManager(private val app: Application) {
    private val _stato = MutableStateFlow<StatoDrone>(StatoDrone.NonConfigurato)
    val stato: StateFlow<StatoDrone> = _stato

    private val _scarico = MutableStateFlow<Pair<Int, Int>?>(null)     // scaricate, totali
    val scarico: StateFlow<Pair<Int, Int>?> = _scarico

    private val _missione = MutableStateFlow<String?>(null)            // messaggio d'avanzamento
    val missione: StateFlow<String?> = _missione

    private var registrato = false
    private var nomeMissione: String? = null

    // ---------- registrazione e collegamento

    fun avvia() {
        if (!BuildConfig.DRONE) { _stato.value = StatoDrone.NonConfigurato; return }
        if (registrato) return
        _stato.value = StatoDrone.Registrazione
        SDKManager.getInstance().init(app, object : SDKManagerCallback {
            override fun onRegisterSuccess() {
                registrato = true
                runCatching { WPMZManager.getInstance().init(app) }
                _stato.value = StatoDrone.InAttesa
            }
            override fun onRegisterFailure(errore: IDJIError?) {
                _stato.value = StatoDrone.Errore(app.getString(R.string.registrazione_fallita,
                    errore?.description() ?: app.getString(R.string.errore_sconosciuto)))
            }
            override fun onProductConnect(prodotto: Int) = aggiornaProdotto()
            override fun onProductDisconnect(prodotto: Int) { _stato.value = StatoDrone.InAttesa }
            override fun onProductChanged(prodotto: Int) = aggiornaProdotto()
            override fun onInitProcess(evento: DJISDKInitEvent?, totale: Int) {}
            override fun onDatabaseDownloadProgress(fatto: Long, totale: Long) {}
        })
    }

    private fun aggiornaProdotto() {
        val nome = runCatching {
            KeyManager.getInstance().getValue(KeyTools.createKey(ProductKey.KeyProductType))?.name
        }.getOrNull() ?: app.getString(R.string.drone_dji)
        val batteria = runCatching {
            KeyManager.getInstance().getValue(KeyTools.createKey(FlightControllerKey.KeyBatteryPowerPercent))
        }.getOrNull()
        _stato.value = StatoDrone.Collegato(nome, batteria)
    }

    /** Centro del piano di volo: la posizione del drone se c'è, altrimenti quella del
     *  telefono — così la griglia si può preparare anche prima di accendere il drone. */
    fun posizione(): PuntoVolo? = posizioneDrone() ?: posizioneTelefono()

    fun posizioneDrone(): PuntoVolo? = runCatching {
        val p = KeyManager.getInstance().getValue(KeyTools.createKey(FlightControllerKey.KeyAircraftLocation))
        if (p == null) null else valida(PuntoVolo(p.latitude, p.longitude))
    }.getOrNull()

    /** (0,0) è il "punto nullo" in mezzo all'Atlantico: quasi sempre significa
     *  "posizione non disponibile", non che siamo davvero lì. */
    private fun valida(p: PuntoVolo?): PuntoVolo? =
        p?.takeIf { kotlin.math.abs(it.lat) > 0.0001 || kotlin.math.abs(it.lon) > 0.0001 }

    /** Il permesso di posizione è stato concesso? Dichiararlo nel manifest non basta:
     *  senza il sì dell'utente le API di posizione lanciano SecurityException e la mappa
     *  resterebbe a (0,0), cioè in mezzo all'Atlantico. */
    fun permessoPosizione(): Boolean = listOf(
        android.Manifest.permission.ACCESS_FINE_LOCATION,
        android.Manifest.permission.ACCESS_COARSE_LOCATION,
    ).any {
        ContextCompat.checkSelfPermission(app, it) == PackageManager.PERMISSION_GRANTED
    }

    fun posizioneTelefono(): PuntoVolo? {
        if (!permessoPosizione()) return null
        return runCatching {
            val gestore = app.getSystemService(Context.LOCATION_SERVICE) as LocationManager
            gestore.allProviders
                .mapNotNull { runCatching { gestore.getLastKnownLocation(it) }.getOrNull() }
                .maxByOrNull { it.time }          // la più fresca, non la prima che capita
                ?.let { valida(PuntoVolo(it.latitude, it.longitude)) }
        }.getOrNull()
    }

    /**
     * Chiede davvero la posizione al telefono e richiama `al` al primo punto buono.
     * Serve perché su un telefono appena acceso `getLastKnownLocation` è vuoto finché
     * qualcuno non accende il GPS: senza questo, la mappa non si centra mai.
     * L'ascolto si stacca da solo al primo fix; `close()` lo stacca prima.
     */
    fun ascoltaPosizioneTelefono(al: (PuntoVolo) -> Unit): AutoCloseable {
        val gestore = app.getSystemService(Context.LOCATION_SERVICE) as LocationManager
        var finito = false
        val ascoltatore = object : LocationListener {
            override fun onLocationChanged(posizione: Location) {
                val punto = valida(PuntoVolo(posizione.latitude, posizione.longitude)) ?: return
                if (finito) return
                finito = true
                runCatching { gestore.removeUpdates(this) }
                al(punto)
            }
            override fun onProviderEnabled(fornitore: String) {}
            override fun onProviderDisabled(fornitore: String) {}
            @Deprecated("richiesto dalle versioni vecchie di Android")
            override fun onStatusChanged(fornitore: String?, stato: Int, extra: Bundle?) {}
        }
        if (permessoPosizione()) {
            listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER).forEach { f ->
                runCatching {
                    if (gestore.isProviderEnabled(f))
                        gestore.requestLocationUpdates(f, 1000L, 0f, ascoltatore, Looper.getMainLooper())
                }
            }
        }
        return AutoCloseable { finito = true; runCatching { gestore.removeUpdates(ascoltatore) } }
    }

    // ---------- piano di volo

    /** Costruisce il file di missione (KMZ) dal piano e lo carica sul drone. */
    fun preparaMissione(piano: PianoVolo, al: (Boolean, String) -> Unit) {
        val cartella = File(app.cacheDir, "missioni").apply { mkdirs() }
        val kmz = File(cartella, "${piano.nome}.kmz")
        val esito = runCatching { generaKmz(piano, kmz) }
        if (esito.isFailure) {
            al(false, app.getString(R.string.piano_non_generato, esito.exceptionOrNull()?.message ?: ""))
            return
        }
        _missione.value = app.getString(R.string.invio_piano)
        WaypointMissionManager.getInstance().pushKMZFileToAircraft(
            kmz.absolutePath,
            object : CommonCallbacks.CompletionCallbackWithProgress<Double> {
                override fun onProgressUpdate(percentuale: Double) {
                    _missione.value = app.getString(R.string.invio_piano_perc, (percentuale * 100).toInt())
                }
                override fun onSuccess() {
                    nomeMissione = kmz.nameWithoutExtension
                    _missione.value = app.getString(R.string.piano_pronto)
                    al(true, app.getString(R.string.piano_caricato))
                }
                override fun onFailure(errore: IDJIError) {
                    _missione.value = null
                    al(false, app.getString(R.string.invio_piano_fallito, errore.description()))
                }
            })
    }

    /** Avvia la missione caricata (il drone decolla e vola la griglia). */
    fun avviaMissione(al: (Boolean, String) -> Unit) {
        val nome = nomeMissione ?: run { al(false, app.getString(R.string.prima_piano)); return }
        WaypointMissionManager.getInstance().startMission(nome, object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() {
                _missione.value = app.getString(R.string.missione_corso)
                al(true, app.getString(R.string.missione_avviata))
            }
            override fun onFailure(errore: IDJIError) {
                al(false, app.getString(R.string.avvio_non_riuscito, errore.description()))
            }
        })
    }

    /** L'occhio del drone: il flusso della camera principale su una Surface dell'app.
     *  Stessa immagine che vedi in DJI Fly; qui serve a controllare l'inquadratura
     *  senza cambiare app mentre prepari o segui la missione. */
    fun mostraVideo(superficie: Surface, larghezza: Int, altezza: Int) {
        runCatching {
            MediaDataCenter.getInstance().cameraStreamManager.putCameraStreamSurface(
                ComponentIndexType.LEFT_OR_MAIN, superficie, larghezza, altezza,
                ICameraStreamManager.ScaleType.CENTER_INSIDE)
        }
    }

    fun nascondiVideo(superficie: Surface) {
        runCatching {
            MediaDataCenter.getInstance().cameraStreamManager.removeCameraStreamSurface(superficie)
        }
    }

    fun fermaMissione(al: (Boolean, String) -> Unit) {
        val nome = nomeMissione ?: run { al(false, app.getString(R.string.nessuna_missione)); return }
        WaypointMissionManager.getInstance().stopMission(nome, object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() { _missione.value = null; al(true, app.getString(R.string.missione_fermata)) }
            override fun onFailure(errore: IDJIError) { al(false, errore.description()) }
        })
    }

    /** Il KMZ con i punti della griglia: quota costante, muso avanti, gimbal a picco. */
    private fun generaKmz(piano: PianoVolo, destinazione: File) {
        val missione = WaylineMission().apply {
            createTime = System.currentTimeMillis().toDouble()
            updateTime = System.currentTimeMillis().toDouble()
            author = app.getString(R.string.app_nome)
        }
        val configurazione = WaylineMissionConfig().apply {
            flyToWaylineMode = WaylineFlyToWaylineMode.SAFELY
            finishAction = WaylineFinishedAction.GO_HOME
            exitOnRCLostBehavior = WaylineExitOnRCLostBehavior.EXCUTE_RC_LOST_ACTION
            exitOnRCLostType = WaylineExitOnRCLostAction.GO_BACK
            globalTransitionalSpeed = piano.velocita
            securityTakeOffHeight = piano.altezzaMetri
            isSecurityTakeOffHeightSet = true
            droneInfo = WaylineDroneInfo()
            payloadInfo = arrayListOf(WaylinePayloadInfo())
        }
        val puntiEsecuzione = piano.punti().mapIndexed { indice, punto ->
            WaylineExecuteWaypoint().apply {
                waypointIndex = indice
                location = WaylineLocationCoordinate2D(punto.lat, punto.lon)
                executeHeight = piano.altezzaMetri
                speed = piano.velocita
                useStraightLine = true
                yawParam = WaylineWaypointYawParam().apply {
                    yawMode = WaylineWaypointYawMode.FOLLOW_WAYLINE
                    yawPathMode = WaylineWaypointYawPathMode.FOLLOW_BAD_ARC
                }
                gimbalHeadingParam = WaylineWaypointGimbalHeadingParam().apply {
                    headingMode = WaylineWaypointGimbalHeadingMode.FOLLOW_WAYLINE
                    pitchAngle = piano.inclinazioneGradi
                }
            }
        }
        val punti = piano.punti().mapIndexed { indice, punto ->
            WaylineWaypoint().apply {
                waypointIndex = indice
                location = WaylineLocationCoordinate2D(punto.lat, punto.lon)
                height = piano.altezzaMetri
                ellipsoidHeight = piano.altezzaMetri
                useGlobalFlightHeight = true
                speed = piano.velocita
                useGlobalAutoFlightSpeed = true
                useGlobalTurnParam = true
                yawParam = WaylineWaypointYawParam().apply {
                    yawMode = WaylineWaypointYawMode.FOLLOW_WAYLINE
                    yawPathMode = WaylineWaypointYawPathMode.FOLLOW_BAD_ARC
                }
                isWaylineWaypointYawParamSet = true
                gimbalHeadingParam = WaylineWaypointGimbalHeadingParam().apply {
                    headingMode = WaylineWaypointGimbalHeadingMode.FOLLOW_WAYLINE
                    pitchAngle = piano.inclinazioneGradi   // -90 mappatura, verso 0 per gli obliqui
                }
                isWaylineWaypointGimbalHeadingParamSet = true
            }
        }
        val linea = Wayline().apply {
            waylineId = 0
            templateId = 0
            distance = 0.0
            duration = (piano.minutiStimati() * 60).toDouble()
            autoFlightSpeed = piano.velocita
            mode = WaylineExecuteAltitudeMode.RELATIVE_TO_START_POINT
            coordinateMode = WaylineExecuteCoordinateMode.WGS84
            waypoints = ArrayList(puntiEsecuzione)
        }
        val modello = Template().apply {
            templateId = 0
            transitionalSpeed = piano.velocita
            coordinateParam = WaylineCoordinateParam().apply {
                coordinateMode = WaylineCoordinateMode.WGS84
                altitudeMode = WaylineAltitudeMode.RELATIVE_TO_START_POINT
                positioningType = WaylinePositioningType.GPS
            }
            payloadParam = arrayListOf()
            autoFlightSpeed = piano.velocita
            useGlobalTransitionalSpeed = true
            waypointInfo = WaylineTemplateWaypointInfo().apply {
                waypoints = ArrayList(punti)
            }
        }
        destinazione.parentFile?.mkdirs()
        WPMZManager.getInstance().generateKMZFile(
            destinazione.absolutePath, missione, configurazione, modello)
        if (!destinazione.exists()) throw IllegalStateException(app.getString(R.string.kmz_non_creato))
    }

    // ---------- foto dalla scheda del drone

    fun scaricaFoto(destinazione: File, al: (Int) -> Unit) {
        val gestore = MediaDataCenter.getInstance().mediaManager
        gestore.pullMediaFileListFromCamera(
            PullMediaFileListParam.Builder().build(),
            object : CommonCallbacks.CompletionCallback {
                override fun onSuccess() {
                    val elenco = gestore.mediaFileListData.data
                        .filter { it.fileType == MediaFileType.JPEG }
                    scarica(elenco, destinazione, al)
                }
                override fun onFailure(errore: IDJIError) {
                    _stato.value = StatoDrone.Errore(app.getString(R.string.lettura_scheda_fallita, errore.description()))
                    al(0)
                }
            })
    }

    private fun scarica(elenco: List<MediaFile>, destinazione: File, al: (Int) -> Unit) {
        destinazione.mkdirs()
        if (elenco.isEmpty()) { al(0); return }
        _scarico.value = 0 to elenco.size
        var completate = 0
        var riuscite = 0
        elenco.forEach { file ->
            val uscita = File(destinazione, file.fileName)
            val flusso = uscita.outputStream()
            file.pullOriginalMediaFileFromCamera(0, object : MediaFileDownloadListener {
                override fun onStart() {}
                override fun onProgress(totale: Long, fatto: Long) {}
                override fun onRealtimeDataUpdate(dati: ByteArray?, posizione: Long) {
                    dati?.let { runCatching { flusso.write(it) } }
                }
                override fun onFinish() {
                    runCatching { flusso.close() }
                    completate++; riuscite++
                    _scarico.value = completate to elenco.size
                    if (completate == elenco.size) { _scarico.value = null; al(riuscite) }
                }
                override fun onFailure(errore: IDJIError?) {
                    runCatching { flusso.close() }
                    uscita.delete()
                    completate++
                    _scarico.value = completate to elenco.size
                    if (completate == elenco.size) { _scarico.value = null; al(riuscite) }
                }
            })
        }
    }
}
