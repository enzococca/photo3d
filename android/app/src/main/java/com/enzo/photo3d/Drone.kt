package com.enzo.photo3d

import android.app.Application
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import android.view.Surface
import androidx.core.content.ContextCompat
import com.dji.wpmzsdk.manager.WPMZManager
import dji.sdk.keyvalue.key.CameraKey
import dji.sdk.keyvalue.key.FlightControllerKey
import dji.sdk.keyvalue.key.KeyTools
import dji.sdk.keyvalue.key.ProductKey
import dji.sdk.keyvalue.value.camera.CameraMode
import dji.sdk.keyvalue.value.camera.MediaFileType
import dji.sdk.keyvalue.value.camera.PhotoIntervalShootSettings
import dji.sdk.keyvalue.value.common.ComponentIndexType
import dji.sdk.keyvalue.value.common.EmptyMsg
import dji.v5.common.callback.CommonCallbacks
import dji.v5.common.error.IDJIError
import dji.v5.common.register.DJISDKInitEvent
import dji.v5.manager.KeyManager
import dji.v5.manager.SDKManager
import dji.v5.manager.aircraft.waypoint3.WaylineExecutingInfoListener
import dji.v5.manager.aircraft.waypoint3.WaypointMissionExecuteStateListener
import dji.v5.manager.aircraft.waypoint3.WaypointMissionManager
import dji.v5.manager.aircraft.waypoint3.model.WaylineExecutingInfo
import dji.v5.manager.aircraft.waypoint3.model.WaypointMissionExecuteState
import dji.v5.manager.datacenter.MediaDataCenter
import dji.v5.manager.datacenter.media.MediaFile
import dji.v5.manager.datacenter.media.MediaFileDownloadListener
import dji.v5.manager.datacenter.media.PullMediaFileListParam
import dji.v5.manager.interfaces.ICameraStreamManager
import dji.v5.manager.interfaces.SDKManagerCallback
import dji.v5.network.DJINetworkManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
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
    data object SoloTelecomando : StatoDrone          // telecomando collegato, drone spento o non associato
}

/** In che punto è la missione caricata sul drone. */
enum class FaseMissione { NESSUNA, CARICAMENTO, PRONTA, IN_VOLO, INTERROTTA, FINITA }

/**
 * Lo stato della tratta caricata: quanti punti ha, fino a dove è arrivato il drone, e dov'era
 * quando ha smesso. È quello che serve a riprendere da dove si è lasciato dopo il cambio batteria.
 */
data class StatoMissione(
    val fase: FaseMissione = FaseMissione.NESSUNA,
    val nome: String? = null,
    val punti: Int = 0,
    /** L'ultimo waypoint toccato, nella numerazione della tratta caricata; -1 se nessuno. */
    val raggiunto: Int = -1,
    val fermatoA: PuntoVolo? = null,
    val messaggio: String? = null,
    /** Vero solo se `messaggio` racconta un guaio: la voce annuncia questi, non «missione in corso». */
    val problema: Boolean = false,
    /** Gli scatti fatti da quando il volo è partito, contati dalla camera (non stimati). */
    val scatti: Int = 0,
    /** Il rientro l'abbiamo chiesto noi: vale come «sta tornando» anche se l'SDK non lo dice. */
    val rientroChiesto: Boolean = false,
)

/** L'avanzamento ricordato su disco per una sessione: sopravvive alla chiusura dell'app. */
data class AvanzamentoSalvato(val tratta: Int, val raggiunto: Int, val fermatoA: PuntoVolo?)

private data class Quadrupla(val a: Double, val b: Double, val c: Double, val d: Double)

/** Un punto del piano di volo. */
data class PuntoVolo(val lat: Double, val lon: Double)

/**
 * La camera del drone, quel tanto che basta al piano: sensore e focale reale danno l'impronta a
 * terra (il lato lungo attraverso la strisciata, il lato corto lungo la rotta), i pixel danno il
 * GSD, l'intervallo minimo dice quanto in fretta si può volare scattando a tempo. I valori sono
 * quelli dichiarati da DJI; se il tuo drone monta un'ottica diversa puoi correggerli a mano.
 */
data class ProfiloCamera(
    val nome: String,
    val larghezzaSensoreMm: Double,
    val focaleMm: Double,
    /** Se c'è, l'etichetta va letta dalle risorse: il nome contiene parole da tradurre. */
    val idNome: Int? = null,
    val altezzaSensoreMm: Double = larghezzaSensoreMm * 0.75,
    /** Pixel sul lato lungo dello scatto normale, e in alta risoluzione (48 MP) se la camera la ha. */
    val pixelLarghezza: Int = 4000,
    val pixelLarghezzaAlta: Int? = null,
    /** Secondi minimi fra due scatti a tempo, normale e in alta risoluzione. */
    val intervalloMinimoS: Double = 2.0,
    val intervalloMinimoAltaS: Double = 5.0,
    /** Come il WPML chiama questo drone e la sua camera. */
    val codici: CodiciWpml = CodiciWpml(),
    /** I megapixel dello scatto in alta risoluzione (48, 50, 100): solo per l'etichetta. */
    val megapixelAlta: Int? = null,
    /** Il Mobile SDK non lo conosce: il KMZ esportato si vola da DJI Fly, copiato nel telecomando. */
    val soloDjiFly: Boolean = false,
) {
    /** Metri di terreno nel lato lungo della foto, alla quota data: è la larghezza della strisciata. */
    fun improntaMetri(quota: Double): Double = larghezzaSensoreMm / focaleMm * quota
    /** Metri di terreno nel lato corto: è quello che avanza fra uno scatto e il seguente. */
    fun improntaCortaMetri(quota: Double): Double = altezzaSensoreMm / focaleMm * quota
    val haAltaRisoluzione: Boolean get() = pixelLarghezzaAlta != null
    fun pixel(alta: Boolean): Int = if (alta) pixelLarghezzaAlta ?: pixelLarghezza else pixelLarghezza
    fun intervalloMinimo(alta: Boolean): Double = if (alta && haAltaRisoluzione) intervalloMinimoAltaS else intervalloMinimoS
    /** Centimetri di terreno per pixel: sensore × quota / (focale × pixel). */
    fun gsdCm(quota: Double, alta: Boolean): Double = larghezzaSensoreMm * quota * 100.0 / (focaleMm * pixel(alta))

    companion object {
        // I modelli coperti dal Mobile SDK v5 (l'unico che permette a un'app di pilotare).
        // Il codice 68 è quello che DJI Fly scrive nei suoi KMZ per il Mini 4 Pro; per gli
        // Enterprise valgono i codici della specifica WPML (77 Mavic 3E, 67 M30, 60 M300).
        val MINI3 = ProfiloCamera("Mini 3 / Mini 3 Pro", 9.6, 6.7, altezzaSensoreMm = 7.2,       // 1/1.3", 24 mm equiv.
                                  pixelLarghezza = 4032, pixelLarghezzaAlta = 8064, megapixelAlta = 48)
        val MINI4PRO = ProfiloCamera("Mini 4 Pro", 9.6, 6.7, altezzaSensoreMm = 7.2,             // 1/1.3", 24 mm equiv.
                                     pixelLarghezza = 4032, pixelLarghezzaAlta = 8064, megapixelAlta = 48)
        val MAVIC3E = ProfiloCamera("Mavic 3E / 3M", 17.3, 12.29, R.string.cam_mavic3e, altezzaSensoreMm = 13.0,  // 4/3", 24 mm equiv.
                                    pixelLarghezza = 5280, codici = CodiciWpml(77, 0, 66, enterprise = true))
        val MAVIC3T = ProfiloCamera("Mavic 3T", 6.4, 4.4, R.string.cam_mavic3t, altezzaSensoreMm = 4.8,          // 1/2", 24 mm equiv.
                                    pixelLarghezza = 8000, intervalloMinimoS = 3.0,
                                    codici = CodiciWpml(77, 1, 67, enterprise = true))
        val M30 = ProfiloCamera("Matrice 30 / 30T", 6.4, 4.5, R.string.cam_m30, altezzaSensoreMm = 4.8,
                                pixelLarghezza = 4000, codici = CodiciWpml(67, 0, 52, enterprise = true))
        val M4E = ProfiloCamera("Matrice 4E / 4T", 17.3, 12.29, altezzaSensoreMm = 13.0,
                                pixelLarghezza = 5280, codici = CodiciWpml(99, 0, null, enterprise = true))   // codice da verificare
        val M300P1 = ProfiloCamera("Matrice 300 / 350 + P1 (35 mm)", 35.9, 35.0, altezzaSensoreMm = 24.0,
                                   pixelLarghezza = 8192, codici = CodiciWpml(60, 0, null, enterprise = true))
        // Parrot: si pilotano con GroundSDK (ParrotManager); il KMZ non c'entra, resta il codice di default
        val ANAFI = ProfiloCamera("Parrot Anafi / Anafi USA", 5.8, 4.3, altezzaSensoreMm = 4.3,         // 1/2.4", 21 MP, 26 mm equiv.
                                  pixelLarghezza = 5344)
        val ANAFI_AI = ProfiloCamera("Parrot Anafi Ai", 6.4, 4.4, altezzaSensoreMm = 4.8,                 // 1/2", 48 MP, 24 mm equiv.
                                     pixelLarghezza = 4000, pixelLarghezzaAlta = 8000, megapixelAlta = 48)
        // Questi DJI Fly li vola coi waypoint, ma il Mobile SDK non li conosce: il KMZ esportato si
        // copia nel telecomando (guida, «Col telecomando con lo schermo»). Il file è lo stesso del
        // Mini 4 Pro, codice 68: provato sul Mini 4 Pro, riferito funzionante su Mini 5 Pro e Mavic 3
        // Pro, dato per buono sugli altri. Sensori: 1" da 50 MP in 4:3 (13,2×9,9 mm, 24 mm equiv.
        // → 9,2 mm); Mavic 4 Pro 4/3 in 3:2 (17,3×11,5 mm), 28 mm equiv. → 14,3 mm; i 5 s a 100 MP
        // sono una stima prudente.
        val MINI5PRO = ProfiloCamera("Mini 5 Pro", 13.2, 9.2, altezzaSensoreMm = 9.9,
                                     pixelLarghezza = 4096, pixelLarghezzaAlta = 8192, megapixelAlta = 50, soloDjiFly = true)
        val AIR3 = ProfiloCamera("Air 3", 9.6, 6.7, R.string.cam_air3, altezzaSensoreMm = 7.2,
                                 pixelLarghezza = 4032, pixelLarghezzaAlta = 8064, megapixelAlta = 48, soloDjiFly = true)
        val AIR3S = ProfiloCamera("Air 3S", 13.2, 9.2, R.string.cam_air3s, altezzaSensoreMm = 9.9,
                                  pixelLarghezza = 4096, pixelLarghezzaAlta = 8192, megapixelAlta = 50, soloDjiFly = true)
        val MAVIC3 = ProfiloCamera("Mavic 3 / Classic / Pro (Hasselblad)", 17.3, 12.29, altezzaSensoreMm = 13.0,
                                   pixelLarghezza = 5280, soloDjiFly = true)
        val MAVIC4PRO = ProfiloCamera("Mavic 4 Pro (Hasselblad 28 mm)", 17.3, 14.3, altezzaSensoreMm = 11.5,
                                      pixelLarghezza = 6144, pixelLarghezzaAlta = 12288, megapixelAlta = 100, soloDjiFly = true)
        val ALTRO = ProfiloCamera("Other drone", 9.6, 6.7, R.string.cam_altro, altezzaSensoreMm = 7.2)

        val TUTTI = listOf(MINI3, MINI4PRO, MAVIC3E, MAVIC3T, M30, M4E, M300P1, ANAFI, ANAFI_AI,
                           MINI5PRO, AIR3, AIR3S, MAVIC3, MAVIC4PRO, ALTRO)

        /** Sceglie il profilo dal modello annunciato dal drone collegato. */
        fun perModello(modello: String?): ProfiloCamera {
            val m = (modello ?: "").uppercase()
            return when {
                m.contains("MINI_4") || m.contains("MINI 4") -> MINI4PRO
                m.contains("MINI_3") || m.contains("MINI 3") -> MINI3
                m.contains("M3E") || m.contains("MAVIC_3_ENTERPRISE") || m.contains("M3M") -> MAVIC3E
                m.contains("M3T") || m.contains("THERMAL") -> MAVIC3T
                m.contains("M30") -> M30
                m.contains("M4E") || m.contains("M4T") || m.contains("MATRICE_4") -> M4E
                m.contains("M300") || m.contains("M350") -> M300P1
                m.contains("ANAFI AI") || m.contains("ANAFI_2") -> ANAFI_AI
                m.contains("ANAFI") -> ANAFI
                else -> MINI4PRO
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
    val camera: ProfiloCamera = ProfiloCamera.MINI4PRO,
    /** Direzione delle strisciate, in gradi: 0 = nord-sud. Si allinea al lato lungo dell'area. */
    val orientamentoGradi: Double = 0.0,
    /** Inclinazione della camera in gradi: -90 = a picco (mappatura), 0 = orizzonte (facciate). */
    val inclinazioneGradi: Double = -90.0,
    /** Area disegnata a mano: se c'è, comanda lei al posto del quadrato attorno al centro. */
    val poligono: List<PuntoVolo> = emptyList(),
) {
    /** Quanti metri di terreno entrano nel lato lungo della foto, alla quota scelta. */
    val improntaMetri: Double get() = camera.improntaMetri(altezzaMetri)

    /** Fra uno scatto e il seguente avanza il lato CORTO della foto: la camera vola col lato
     *  lungo di traverso alla strisciata. Usare il lato lungo qui dava il 73% di sovrapposizione
     *  invece dell'80% chiesto. */
    val passoFoto: Double get() = camera.improntaCortaMetri(altezzaMetri) * (1 - sovrapposizioneAvanti)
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

    private val _missione = MutableStateFlow(StatoMissione())
    val missione: StateFlow<StatoMissione> = _missione

    private val _telemetria = MutableStateFlow(Telemetria())
    val telemetria: StateFlow<Telemetria> = _telemetria

    /** Quando è collegato un Parrot, missione e posizione passano da GroundSDK invece che da DJI. */
    var pilotaParrot = false
        private set
    private val parrot = ParrotManager(app, _missione,
        alCollegamento = { collegato ->
            if (collegato != null) { pilotaParrot = true; _stato.value = collegato }
            else { pilotaParrot = false; _stato.value = if (registrato) StatoDrone.InAttesa else if (BuildConfig.DRONE) _stato.value else StatoDrone.NonConfigurato }
        },
        ricorda = { raggiunto, dove -> ricordaAvanzamento(raggiunto, dove) },
        scorda = { idSessioneCorrente?.let { scordaAvanzamento(it) } })
    /** L'occhio del drone e lo scarico delle foto ci sono solo coi DJI. */
    val haVideo: Boolean get() = !pilotaParrot
    val haScaricoFoto: Boolean get() = !pilotaParrot

    private var registrato = false
    private var missioneAscoltata = false
    private var ultimoIndiceSdk = Int.MIN_VALUE
    /** La scatola nera del volo: si manda al computer con le foto, e da lì si capisce cosa è successo. */
    val registro = RegistroVolo(File(app.filesDir, "voli"))
    private val contaScatti = ContaScatti()
    private var inizializzato = false
    private var ascoltoProdotto = false
    private var nomeMissione: String? = null
    /** La tratta caricata sul drone, così com'è nel KMZ: serve a ricavare quel che resta da volare. */
    private var percorsoCaricato: Percorso? = null
    private var codiciCaricati: CodiciWpml = CodiciWpml()
    private var idSessioneCorrente: String? = null
    private var trattaCorrente: Int = 1
    private var scattoAcceso = false
    /** Come sta la camera adesso: quella del rilievo, o messa apposta per un punto speciale. */
    private var cameraMessa = CameraVoluta.RILIEVO
    /** Il modo in cui il pilota aveva la camera prima del punto speciale (voli per punto): ci si torna. */
    private var modoPrimaDelloSpeciale: CameraMode? = null
    /** Dopo aver rimesso la camera a tempo le si dà un attimo, prima di farla ripartire. */
    private var cameraProntaDalle = 0L
    /** I waypoint di video già serviti in questo volo: finita la ripresa il drone è ancora lì vicino. */
    private val videoFatti = mutableSetOf<Int>()
    private var videoDalle = 0L
    private var registrazioneVista = false
    private val preferenze by lazy { app.getSharedPreferences("photo3d", Context.MODE_PRIVATE) }

    // ---------- registrazione e collegamento

    fun avvia() {
        parrot.avvia()      // i Parrot non hanno chiave: GroundSDK cerca il drone da subito
        if (!BuildConfig.DRONE) { if (!pilotaParrot) _stato.value = StatoDrone.NonConfigurato; return }
        if (registrato) return
        if (!pilotaParrot) _stato.value = StatoDrone.Registrazione
        // init va chiamato una volta sola: riaprendo la schermata a registrazione non riuscita si riprova
        // soltanto a registrare
        if (inizializzato) { runCatching { SDKManager.getInstance().registerApp() }; return }
        SDKManager.getInstance().init(app, object : SDKManagerCallback {
            override fun onRegisterSuccess() {
                registrato = true
                runCatching { WPMZManager.getInstance().init(app) }
                runCatching { ascoltaMissione() }
                if (!pilotaParrot) _stato.value = StatoDrone.InAttesa
            }
            override fun onRegisterFailure(errore: IDJIError?) {
                _stato.value = StatoDrone.Errore(app.getString(R.string.registrazione_fallita,
                    errore?.description() ?: app.getString(R.string.errore_sconosciuto)))
            }
            override fun onProductConnect(prodotto: Int) { if (!pilotaParrot) { ascoltaProdotto(); aggiornaProdotto() } }
            override fun onProductDisconnect(prodotto: Int) {
                runCatching { KeyManager.getInstance().cancelListen(this@DroneManager) }
                ascoltoProdotto = false
                _telemetria.value = Telemetria()
                if (!pilotaParrot) { _stato.value = StatoDrone.InAttesa; interrompi() }
            }
            override fun onProductChanged(prodotto: Int) { if (!pilotaParrot) aggiornaProdotto() }
            // L'SDK non si registra da solo: a inizializzazione finita va chiamato registerApp(), come
            // nell'esempio ufficiale DJI («Don't forget to call the registerApp()»). Senza, lo stato restava
            // per sempre su «Registrazione con DJI…» (prima prova con l'RC-N2, 15/9/2026).
            override fun onInitProcess(evento: DJISDKInitEvent?, totale: Int) {
                if (evento == DJISDKInitEvent.INITIALIZE_COMPLETE) {
                    inizializzato = true
                    SDKManager.getInstance().registerApp()
                }
            }
            override fun onDatabaseDownloadProgress(fatto: Long, totale: Long) {}
        })
        // la prima registrazione passa dai server DJI: senza rete fallisce, e si riprova appena torna
        runCatching {
            DJINetworkManager.getInstance().addNetworkStatusListener { disponibile ->
                if (inizializzato && disponibile && !SDKManager.getInstance().isRegistered) {
                    SDKManager.getInstance().registerApp()
                }
            }
        }
    }

    /** Tipo di drone, collegamento e batteria cambiano dopo l'aggancio del telecomando: il drone si
     *  accende, si associa, la batteria scende. Letti una volta sola restavano quelli del primo istante,
     *  e con l'RC-N3 appena collegato lo stato diceva «Collegato: UNRECOGNIZED» (15/9/2026). */
    private fun ascoltaProdotto() {
        if (ascoltoProdotto) return
        ascoltoProdotto = true
        val km = runCatching { KeyManager.getInstance() }.getOrNull() ?: run { ascoltoProdotto = false; return }
        // Ogni ascoltatore si registra per conto suo: tutti dentro un solo runCatching, se una chiave non
        // era sopportata da quel drone saltavano anche tutte quelle scritte dopo, in silenzio.
        fun ascolta(nome: String, registra: () -> Unit) {
            runCatching(registra).onFailure { registro.evento("ascolto-fallito", "$nome: ${it.message}") }
        }
        run {
            ascolta("KeyProductType") {
                km.listen(KeyTools.createKey(ProductKey.KeyProductType), this) { _, _ -> aggiornaProdotto() }
            }
            ascolta("KeyConnection") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyConnection), this) { _, _ -> aggiornaProdotto() }
            }
            ascolta("KeyBatteryPowerPercent") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyBatteryPowerPercent), this) { _, nuovo ->
                    nuovo?.let { ultimaBatteria = it }; aggiornaProdotto(); aggiornaTelemetria() }
            }
            // La telemetria della vista di volo. Il valore si prende da quello che l'ascoltatore
            // CONSEGNA: `getValue` legge la copia in cache dell'SDK, che su alcune chiavi resta
            // vuota, e allora la mappa non vedeva mai muoversi il drone.
            ascolta("KeyAltitude") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyAltitude), this) { _, nuovo ->
                    nuovo?.let { ultimaQuota = it }; aggiornaTelemetria() }
            }
            ascolta("KeyAircraftVelocity") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyAircraftVelocity), this) { _, nuovo ->
                    nuovo?.let { ultimaVelocita = velocitaOrizzontale(it.x, it.y) }; aggiornaTelemetria() }
            }
            ascolta("KeyAircraftLocation") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyAircraftLocation), this) { _, nuovo ->
                    nuovo?.let { p -> valida(PuntoVolo(p.latitude, p.longitude))?.let { segnaPosizione(it) } }
                    aggiornaTelemetria()
                }
            }
            // La stessa posizione, ma con la QUOTA dentro: se KeyAltitude su quel drone non arriva (in campo
            // la quota nella vista di volo restava vuota, 2026-09-21) la si prende da qui.
            ascolta("KeyAircraftLocation3D") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyAircraftLocation3D), this) { _, nuovo ->
                    nuovo?.let { p ->
                        valida(PuntoVolo(p.latitude, p.longitude))?.let { segnaPosizione(it) }
                        p.altitude?.takeIf { !it.isNaN() }?.let { ultimaQuota3D = it }
                    }
                    aggiornaTelemetria()
                }
            }
            // Ogni foto nuova sulla scheda: è il conto giusto degli scatti, uno scatto un evento.
            ascolta("KeyNewlyGeneratedMediaFile") {
                km.listen(KeyTools.createKey(CameraKey.KeyNewlyGeneratedMediaFile), this) { _, nuovo ->
                    if (nuovo != null && _missione.value.fase == FaseMissione.IN_VOLO) {
                        contaScatti.fileNuovo(nuovo.type?.name)
                        registro.evento("file", "${nuovo.type?.name ?: "?"} n.${nuovo.file_no ?: nuovo.index ?: -1}")
                        aggiornaScatti()
                    }
                }
            }
            ascolta("KeyHomeLocation") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyHomeLocation), this) { _, nuovo ->
                    nuovo?.let { p -> valida(PuntoVolo(p.latitude, p.longitude))?.let { ultimaCasa = it } }
                    aggiornaTelemetria()
                }
            }
            // Quanti scatti restano sulla scheda: sottraendo si sa quanti ne ha fatti davvero, invece
            // di stimarli dal tempo. Serve a mostrarli e a far suonare l'otturatore quando scatta.
            ascolta("KeyCameraStorageInfos") {
                km.listen(KeyTools.createKey(CameraKey.KeyCameraStorageInfos), this) { _, nuovo ->
                    val restano = nuovo?.currentCameraStorageInfo?.availablePhotoCount
                    if (restano != null && restano >= 0) { scattiDisponibili = restano; contaScatti.posti(restano); aggiornaScatti() }
                }
            }
            ascolta("KeyGPSSatelliteCount") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyGPSSatelliteCount), this) { _, nuovo ->
                    nuovo?.let { ultimiSatelliti = it }; aggiornaTelemetria() }
            }
            ascolta("KeyFlightTimeInSeconds") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyFlightTimeInSeconds), this) { _, nuovo ->
                    nuovo?.let { ultimoTempoVolo = it }; aggiornaTelemetria() }
            }
            ascolta("KeyIsFlying") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyIsFlying), this) { _, nuovo ->
                    nuovo?.let { ultimoInVolo = it }; aggiornaTelemetria() }
            }
            ascolta("KeyGoHomeState") {
                km.listen(KeyTools.createKey(FlightControllerKey.KeyGoHomeState), this) { _, nuovo ->
                    val rientra = rientroInCorso(nuovo?.name)
                    // Tornando a casa la camera non deve continuare a scattare: se il rientro parte dal
                    // tasto del telecomando o dalla batteria bassa, l'app non lo saprebbe (sul campo il
                    // drone ha continuato a scattare per tutto il ritorno).
                    if (rientra && !ultimoRientro) fermaScatto()
                    ultimoRientro = rientra
                    aggiornaTelemetria()
                }
            }
        }
    }

    // L'ultimo valore buono di ogni dato, come l'ha consegnato l'ascoltatore: la telemetria si
    // compone da qui, e `getValue` resta solo come ripiego per il primo giro.
    @Volatile private var ultimaPosizione: PuntoVolo? = null
    // Quando la posizione è CAMBIATA l'ultima volta. Segnare l'ora a ogni lettura diceva sempre
    // «0:00 fa» anche col drone fermo o coi dati bloccati: così invece si vede se si muove davvero.
    @Volatile private var ultimaPosizioneMs: Long? = null
    @Volatile private var ultimaCasa: PuntoVolo? = null
    @Volatile private var ultimaQuota: Double? = null
    /** La quota arrivata insieme alla posizione (KeyAircraftLocation3D): fa da riserva a KeyAltitude. */
    @Volatile private var ultimaQuota3D: Double? = null
    @Volatile private var ultimaVelocita: Double? = null
    @Volatile private var ultimaBatteria: Int? = null
    @Volatile private var ultimiSatelliti: Int? = null
    @Volatile private var ultimoTempoVolo: Int? = null
    @Volatile private var ultimoInVolo: Boolean? = null
    @Volatile private var ultimoRientro: Boolean = false
    /** Quante foto stanno ancora sulla scheda: la differenza dice quante ne ha scattate. */
    @Volatile private var scattiDisponibili: Int? = null
    private var scattiAllAvvio: Int? = null

    private fun <T> valore(chiave: dji.sdk.keyvalue.key.DJIKeyInfo<T>): T? =
        runCatching { KeyManager.getInstance().getValue(KeyTools.createKey(chiave)) }.getOrNull()

    /** Ricorda la posizione, e l'ora solo se è diversa da prima: è quella che dice se si muove. */
    private fun segnaPosizione(p: PuntoVolo) {
        if (p != ultimaPosizione) {
            ultimaPosizione = p
            ultimaPosizioneMs = System.currentTimeMillis()
        }
    }

    private fun aggiornaTelemetria() {
        if (pilotaParrot) return
        val velocita = valore(FlightControllerKey.KeyAircraftVelocity)
        // anche letta da getValue, la posizione passa da segnaPosizione: così l'ora è quella del
        // cambiamento, e non finge che sia sempre appena arrivata
        valore(FlightControllerKey.KeyAircraftLocation)?.let { p ->
            valida(PuntoVolo(p.latitude, p.longitude))?.let { segnaPosizione(it) }
        }
        val qui = ultimaPosizione
        val casa = ultimaCasa
            ?: valore(FlightControllerKey.KeyHomeLocation)?.let { valida(PuntoVolo(it.latitude, it.longitude)) }
        val inVolo = ultimoInVolo ?: (valore(FlightControllerKey.KeyIsFlying) == true)
        _telemetria.value = Telemetria(
            batteria = ultimaBatteria ?: valore(FlightControllerKey.KeyBatteryPowerPercent),
            quota = ultimaQuota ?: ultimaQuota3D ?: valore(FlightControllerKey.KeyAltitude)
                ?: valore(FlightControllerKey.KeyAircraftLocation3D)?.altitude,
            velocita = ultimaVelocita ?: velocitaOrizzontale(velocita?.x, velocita?.y),
            distanza = if (qui != null && casa != null) distanzaMetri(qui, casa) else null,
            satelliti = ultimiSatelliti ?: valore(FlightControllerKey.KeyGPSSatelliteCount),
            tempoVolo = ultimoTempoVolo ?: valore(FlightControllerKey.KeyFlightTimeInSeconds),
            inVolo = inVolo,
            rientro = ultimoRientro || rientroInCorso(valore(FlightControllerKey.KeyGoHomeState)?.name),
            posizione = qui,
            posizioneMs = ultimaPosizioneMs.takeIf { qui != null },
            casa = casa,
        )
        if (qui != null) avanzamentoDallaPosizione(qui)
        if (registro.aperto) {
            registro.telemetria(_telemetria.value, _missione.value, contaScatti.daiFile, contaScatti.dallaScheda)
            // a terra, a missione non più in corso: il volo è finito, e il file si chiude
            if (!inVolo && _missione.value.fase != FaseMissione.IN_VOLO && _missione.value.fase != FaseMissione.INTERROTTA) registro.chiudi("a terra")
        }
        if (inVolo) assicuraScatto()      // rete di sicurezza: lo scatto a intervallo parte comunque
        controllaRientroAutomatico()
    }

    /** Gli scatti fatti: quanti posti sulla scheda si sono consumati dall'avvio del volo. */
    private fun aggiornaScatti() {
        if (_missione.value.fase == FaseMissione.NESSUNA) return
        val fatti = contaScatti.fatti
        if (fatti != _missione.value.scatti) {
            _missione.value = _missione.value.copy(scatti = fatti)
            idSessioneCorrente?.let { preferenze.edit().putInt("missione.$it.scatti", fatti).apply() }
        }
    }

    private var soloVoloCorrente = true

    /** Quanti scatti ha fatto l'ultimo volo di questa sessione, anche ad app riaperta. */
    private fun scattiDelVolo(idSessione: String?): Int {
        val vivi = _missione.value.scatti
        if (idSessione == null) return vivi
        // tutte le tratte della sessione, non solo l'ultima: quelle già volate più quella in corso
        val inCorso = if (vivi > 0) vivi else preferenze.getInt("missione.$idSessione.scatti", 0)
        return preferenze.getInt("missione.$idSessione.scattiPrima", 0) + inCorso
    }

    // ---- Il rientro automatico a batteria bassa.
    // Sta QUI e non nella schermata: una funzione di sicurezza non può fermarsi perché l'utente ha
    // cambiato schermata o l'app è finita in secondo piano. La schermata mostra e annuncia soltanto.
    private val ambito = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var lavoroRientro: Job? = null
    private var rientroAnnullato = false
    private var batteriaDellUltimoTentativo: Int? = null
    private val _contoRientro = MutableStateFlow<Int?>(null)
    /** I secondi che mancano al rientro automatico, o null se non è in corso. */
    val contoRientro: StateFlow<Int?> = _contoRientro
    private val _esitoRientro = MutableStateFlow<String?>(null)
    /** Com'è andato l'ultimo rientro automatico: se il drone lo rifiuta va detto forte. */
    val esitoRientro: StateFlow<String?> = _esitoRientro

    private fun controllaRientroAutomatico() {
        val t = _telemetria.value
        val m = _missione.value
        if (!t.inVolo) {                       // a terra si riarma tutto per il volo dopo
            rientroAnnullato = false
            batteriaDellUltimoTentativo = null
            return
        }
        if (lavoroRientro?.isActive == true) return
        if (!rientroAutomaticoDaAvviare(t.batteria, sogliaRientro, t.inVolo,
                                        t.rientro || m.rientroChiesto, rientroAnnullato)) return
        // se il drone ha rifiutato, si riprova solo quando la batteria è scesa ancora
        val ora = t.batteria ?: return
        batteriaDellUltimoTentativo?.let { if (ora >= it) return }
        batteriaDellUltimoTentativo = ora
        lavoroRientro = ambito.launch {
            for (k in SECONDI_PREAVVISO downTo 1) {
                _contoRientro.value = k
                delay(1000)
                if (rientroAnnullato) { _contoRientro.value = null; return@launch }
            }
            _contoRientro.value = null
            tornaACasa { riuscito, testo -> _esitoRientro.value = if (riuscito) null else testo }
        }
    }

    /** L'utente ha detto di no: per questo volo non si insiste. */
    fun annullaRientroAutomatico() {
        rientroAnnullato = true
        lavoroRientro?.cancel()
        _contoRientro.value = null
    }

    /**
     * Sotto questa percentuale di batteria il drone torna a casa da solo (0 = mai). Venti per cento
     * è il minimo prudente col Mini 4 Pro: il rientro da mezzo chilometro ne chiede una decina.
     */
    var sogliaRientro: Int
        get() = preferenze.getInt("volo.sogliaRientro", 20)
        set(v) {
            preferenze.edit().putInt("volo.sogliaRientro", v.coerceIn(0, 50)).apply()
            rientroAnnullato = false
            batteriaDellUltimoTentativo = null
        }

    /** Se salta le virate, l'utente vuole meno scatti e più batteria: lo decide assicuraScatto. */
    var saltaVirate: Boolean
        get() = preferenze.getBoolean("volo.saltaVirate", true)
        set(v) { preferenze.edit().putBoolean("volo.saltaVirate", v).apply(); assicuraScatto() }

    /** L'avanzamento letto dalla posizione: l'indice dell'SDK sul Mini 4 Pro può non arrivare mai. */
    private fun avanzamentoDallaPosizione(dove: PuntoVolo) {
        val corrente = _missione.value
        if (corrente.fase != FaseMissione.IN_VOLO) return
        val punti = percorsoCaricato?.punti ?: return
        // gli indici del percorso caricato: in una ripresa davanti ci sono i punti già volati
        val prima = corrente.raggiunto - scartiRipresa
        var locale = indiceRaggiunto(punti, dove, prima)
        // il primo punto conta solo se il drone è anche alla sua quota: decollando lì accanto lo
        // scatto a tempo partiva da terra, «da subito», invece che sul primo punto
        if (prima < 0 && locale >= 0 && !primoPuntoInQuota(_telemetria.value.quota, percorsoCaricato?.quotaDelPunto(locale) ?: 0.0)) {
            locale = prima
        }
        val raggiunto = max(corrente.raggiunto, locale + scartiRipresa)
        if (raggiunto != corrente.raggiunto) {
            _missione.value = corrente.copy(raggiunto = raggiunto, fermatoA = dove)
            registro.evento("waypoint", "raggiunto ${raggiunto + 1} di ${corrente.punti} (dalla posizione)")
            ricordaAvanzamento(raggiunto, dove)
            assicuraScatto()
        }
    }

    /** Ritorno al punto di decollo, dalla vista di volo: lo stesso del tasto sul telecomando. */
    fun tornaACasa(al: (Boolean, String) -> Unit) {
        if (pilotaParrot) { al(false, app.getString(R.string.vv_rientro_non_disponibile)); return }
        registro.evento("comando", "torna a casa")
        fermaScatto()
        KeyManager.getInstance().performAction(KeyTools.createKey(FlightControllerKey.KeyStartGoHome), EmptyMsg(),
            object : CommonCallbacks.CompletionCallbackWithParam<EmptyMsg> {
                override fun onSuccess(esito: EmptyMsg?) {
                    // lo stato di rientro dell'SDK a volte non arriva: questo basta a far parlare
                    // la voce e a spegnere l'otturatore
                    _missione.value = _missione.value.copy(rientroChiesto = true)
                    al(true, app.getString(R.string.vv_rientro_avviato))
                }
                override fun onFailure(errore: IDJIError) { al(false, errore.description()) }
            })
    }

    private fun aggiornaProdotto() {
        if (pilotaParrot) return
        val tipo = runCatching {
            KeyManager.getInstance().getValue(KeyTools.createKey(ProductKey.KeyProductType))?.name
        }.getOrNull()
        val aereoCollegato = runCatching {
            KeyManager.getInstance().getValue(KeyTools.createKey(FlightControllerKey.KeyConnection))
        }.getOrNull()
        if (!droneRiconosciuto(tipo) || aereoCollegato == false) {
            _stato.value = StatoDrone.SoloTelecomando
            return
        }
        val batteria = runCatching {
            KeyManager.getInstance().getValue(KeyTools.createKey(FlightControllerKey.KeyBatteryPowerPercent))
        }.getOrNull()
        _stato.value = StatoDrone.Collegato(tipo ?: app.getString(R.string.drone_dji), batteria)
    }

    /** Centro del piano di volo: la posizione del drone se c'è, altrimenti quella del
     *  telefono — così la griglia si può preparare anche prima di accendere il drone. */
    fun posizione(): PuntoVolo? = posizioneDrone() ?: posizioneTelefono()

    fun posizioneDrone(): PuntoVolo? = if (pilotaParrot) parrot.posizione() else ultimaPosizione ?: runCatching {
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

    /**
     * Costruisce il KMZ della tratta e lo carica sul drone. Il file è scritto nella forma che
     * DJI Fly stessa produce per il Mini 4 Pro; prima di partire lo si passa anche al controllo
     * di DJI, e se ha da dire qualcosa lo si riporta a chi vola, senza fermarsi: l'ultima parola
     * spetta al drone.
     */
    fun preparaMissione(idSessione: String, tratta: Int, percorso: Percorso, codici: CodiciWpml,
                        al: (Boolean, String) -> Unit) {
        if (pilotaParrot) {
            idSessioneCorrente = idSessione
            trattaCorrente = tratta
            parrot.preparaMissione(percorso, al)
            return
        }
        val nome = "photo3d_${System.currentTimeMillis() / 1000}"
        val kmz = File(File(app.cacheDir, "missioni").apply { mkdirs() }, "$nome.kmz")
        val esito = runCatching { kmz.writeBytes(Wpml.kmz(percorso, codici)) }
        if (esito.isFailure) {
            al(false, app.getString(R.string.piano_non_generato, esito.exceptionOrNull()?.message ?: ""))
            return
        }
        idSessioneCorrente = idSessione
        trattaCorrente = tratta
        percorsoCaricato = percorso
        codiciCaricati = codici
        scartiRipresa = 0                 // la ripresa lo rimette dopo il caricamento, se serve
        val controllo = controlloDji(kmz)
        _missione.value = StatoMissione(FaseMissione.CARICAMENTO, nome, percorso.punti.size,
                                        messaggio = app.getString(R.string.invio_piano))
        WaypointMissionManager.getInstance().pushKMZFileToAircraft(
            kmz.absolutePath,
            object : CommonCallbacks.CompletionCallbackWithProgress<Double> {
                override fun onProgressUpdate(percentuale: Double) {
                    _missione.value = _missione.value.copy(
                        messaggio = app.getString(R.string.invio_piano_perc, (percentuale * 100).toInt()))
                }
                override fun onSuccess() {
                    nomeMissione = nome
                    _missione.value = StatoMissione(FaseMissione.PRONTA, nome, percorso.punti.size,
                                                    messaggio = app.getString(R.string.piano_pronto))
                    al(true, listOfNotNull(app.getString(R.string.piano_caricato),
                                           controllo?.let { app.getString(R.string.kmz_controllo, it) }).joinToString("\n"))
                }
                override fun onFailure(errore: IDJIError) {
                    _missione.value = StatoMissione(FaseMissione.NESSUNA)
                    al(false, listOfNotNull(app.getString(R.string.invio_piano_fallito, errore.description()),
                                            controllo?.let { app.getString(R.string.kmz_controllo, it) }).joinToString("\n"))
                }
            })
    }

    /** Che cosa dice il controllo formale di DJI sul file; null se non ha niente da dire. */
    private fun controlloDji(kmz: File): String? = runCatching {
        WPMZManager.getInstance().checkValidation(kmz.absolutePath)?.value
            ?.takeIf { it.isNotEmpty() }?.joinToString("; ") { it.toString() }
    }.getOrNull()

    /** Avvia la tratta caricata: il drone decolla, va al primo punto e vola il percorso. */
    /**
     * Prima di volare ci si assicura che la telemetria stia arrivando. Se da un po' non arriva nessuna
     * posizione gli ascoltatori si rifanno da capo: costa niente, e un volo senza telemetria è un volo
     * senza quota, senza contatore dei punti e senza conto degli scatti.
     */
    private fun assicuraAscolto() {
        val ferma = ultimaPosizioneMs.let { it == null || System.currentTimeMillis() - it > 8000 }
        if (ascoltoProdotto && ferma) {
            runCatching { KeyManager.getInstance().cancelListen(this) }
            ascoltoProdotto = false
        }
        ascoltaProdotto()
    }

    fun avviaMissione(al: (Boolean, String) -> Unit) {
        if (!pilotaParrot) assicuraAscolto()
        if (pilotaParrot) { parrot.avviaMissione(al); return }
        val nome = nomeMissione ?: run { al(false, app.getString(R.string.prima_piano)); return }
        val percorso = percorsoCaricato
        // la camera si prepara a terra: modalità intervallo e cadenza; lo scatto parte sulla strisciata
        cameraMessa = CameraVoluta.RILIEVO
        modoPrimaDelloSpeciale = null
        cameraProntaDalle = 0L
        videoFatti.clear()
        if (percorso?.modoScatto == ModoScatto.INTERVALLO) preparaScattoIntervallo(percorso.intervallo ?: 3.0)
        WaypointMissionManager.getInstance().startMission(nome, object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() {
                ricordaInizioVolo(idSessioneCorrente)
                scattiAllAvvio = scattiDisponibili
                    ?: valore(CameraKey.KeyCameraStorageInfos)?.currentCameraStorageInfo?.availablePhotoCount
                contaScatti.avvia(scattiAllAvvio)
                registro.apri(idSessioneCorrente, "$nome · ${percorsoCaricato?.punti?.size ?: 0} punti · " +
                    "${percorsoCaricato?.modoScatto?.name} · posti sulla scheda ${scattiAllAvvio ?: "?"}")
                // riprendendo, i punti già volati restano fatti: il contatore continua da lì
                _missione.value = _missione.value.copy(fase = FaseMissione.IN_VOLO,
                                                       raggiunto = scartiRipresa - 1, fermatoA = null,
                                                       scatti = 0, problema = false, rientroChiesto = false,
                                                       messaggio = app.getString(R.string.missione_corso))
                al(true, app.getString(R.string.missione_avviata))
            }
            override fun onFailure(errore: IDJIError) {
                registro.evento("avvio-fallito", errore.description())
                al(false, app.getString(R.string.avvio_non_riuscito, errore.description()))
            }
        })
    }

    /**
     * Riparte da dove il drone ha smesso: quel che resta della tratta caricata diventa un KMZ
     * nuovo, che si carica e si avvia. Non ci si affida alla memoria del drone, che dopo il
     * cambio batteria può essersi svuotata: il punto raggiunto lo ricorda l'app.
     */
    fun riprendiMissione(idSessione: String, tratta: Int, percorsoTratta: Percorso, raggiunto: Int,
                         fermatoA: PuntoVolo?, codici: CodiciWpml, al: (Boolean, String) -> Unit) {
        if (pilotaParrot) {
            idSessioneCorrente = idSessione
            trattaCorrente = tratta
            parrot.riprendiMissione(percorsoTratta, raggiunto, fermatoA, al)
            return
        }
        val resto = percorsoTratta.daRipresa(raggiunto, fermatoA)
        val scartati = percorsoTratta.punti.size - resto.punti.size
        preparaMissione(idSessione, tratta, resto, codici) { ok, testo ->
            if (!ok) { al(false, testo); return@preparaMissione }
            // i punti già volati restano nel conteggio: la tratta è sempre quella
            _missione.value = _missione.value.copy(punti = percorsoTratta.punti.size)
            scartiRipresa = max(0, scartati)
            avviaMissione { avviato, esito ->
                al(avviato, if (avviato) app.getString(R.string.ripresa_da, raggiunto + 1) else esito)
            }
        }
    }

    /** Quanti punti della tratta erano già stati volati prima della ripresa: si sommano a quelli nuovi. */
    private var scartiRipresa = 0

    /**
     * Quando è partito il volo di questa sessione: serve a scaricare dalla scheda solo le foto di
     * oggi. Sopravvive alla chiusura dell'app, perché le foto si prendono spesso dopo, a casa.
     */
    /**
     * L'ora del PRIMO decollo della sessione, e resta quella. Prima ogni avvio la riscriveva: dopo un
     * «Riprendi», o alla quinta batteria, «solo le foto di questo volo» avrebbe scaricato soltanto
     * l'ultimo pezzo e lasciato sulla scheda tutto quel che era stato scattato prima.
     */
    private fun ricordaInizioVolo(idSessione: String?) {
        val id = idSessione ?: return
        val edit = preferenze.edit()
        if (preferenze.getLong("missione.$id.decollo", 0L) <= 0L) {
            edit.putLong("missione.$id.decollo", System.currentTimeMillis())
        }
        // gli scatti delle tratte già volate si sommano: servono a sapere quante foto sono di questa sessione
        val prima = preferenze.getInt("missione.$id.scattiPrima", 0) + preferenze.getInt("missione.$id.scatti", 0)
        edit.putInt("missione.$id.scattiPrima", prima).putInt("missione.$id.scatti", 0).apply()
    }

    /**
     * I nomi delle foto già prese dalla scheda per questa sessione.
     *
     * Serve perché l'archivio rinomina le foto in IMG_0001, IMG_0002…: guardando lì dentro non si
     * può sapere quali file della scheda siano già stati presi, e sul campo il drone si ritrovava
     * a riscaricare le stesse 103 foto (2026-09-18).
     */
    fun fotoGiaPrese(idSessione: String): Set<String> =
        preferenze.getStringSet("missione.$idSessione.foto", emptySet()) ?: emptySet()

    /**
     * Da chiamare quando la foto è AL SICURO nell'archivio, non quando è stata scaricata: se
     * l'archiviazione fallisse (memoria piena) una foto segnata prima sparirebbe per sempre.
     */
    fun segnaFotoPrese(idSessione: String, nomi: Collection<String>) {
        if (nomi.isEmpty()) return
        val adesso = fotoGiaPrese(idSessione).toMutableSet()
        if (adesso.addAll(nomi)) preferenze.edit().putStringSet("missione.$idSessione.foto", adesso).apply()
    }

    fun inizioVolo(idSessione: String): Long? =
        preferenze.getLong("missione.$idSessione.decollo", 0L).takeIf { it > 0 }

    fun fermaMissione(al: (Boolean, String) -> Unit) {
        if (pilotaParrot) { parrot.fermaMissione(al); return }
        val nome = nomeMissione ?: run { al(false, app.getString(R.string.nessuna_missione)); return }
        registro.evento("comando", "ferma")
        fermaScatto()
        WaypointMissionManager.getInstance().stopMission(nome, object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() {
                // Si ricorda DOVE si è fermato, non l'ultimo waypoint toccato: la ripresa riparte da
                // venti metri prima di lì, invece di rifare tutta la strisciata dall'inizio.
                val corrente = _missione.value
                val qui = posizioneDrone() ?: corrente.fermatoA
                _missione.value = corrente.copy(fase = FaseMissione.INTERROTTA, fermatoA = qui,
                                                messaggio = app.getString(R.string.missione_fermata))
                ricordaAvanzamento(corrente.raggiunto, qui)
                al(true, app.getString(R.string.missione_fermata))
            }
            override fun onFailure(errore: IDJIError) { al(false, errore.description()) }
        })
    }

    /** L'avanzamento ricordato per una sessione, se un volo si era interrotto. */
    fun avanzamentoSalvato(idSessione: String): AvanzamentoSalvato? {
        val tratta = preferenze.getInt("missione.$idSessione.tratta", 0)
        val raggiunto = preferenze.getInt("missione.$idSessione.raggiunto", -1)
        if (tratta <= 0 || raggiunto < 0) return null
        val lat = preferenze.getFloat("missione.$idSessione.lat", Float.NaN).toDouble()
        val lon = preferenze.getFloat("missione.$idSessione.lon", Float.NaN).toDouble()
        val dove = if (lat.isNaN() || lon.isNaN()) null else PuntoVolo(lat, lon)
        return AvanzamentoSalvato(tratta, raggiunto, dove)
    }

    fun scordaAvanzamento(idSessione: String) {
        preferenze.edit().remove("missione.$idSessione.tratta").remove("missione.$idSessione.raggiunto")
            .remove("missione.$idSessione.lat").remove("missione.$idSessione.lon").apply()
    }

    private fun ricordaAvanzamento(raggiunto: Int, dove: PuntoVolo?) {
        val id = idSessioneCorrente ?: return
        preferenze.edit().apply {
            putInt("missione.$id.tratta", trattaCorrente)
            putInt("missione.$id.raggiunto", raggiunto)
            if (dove != null) { putFloat("missione.$id.lat", dove.lat.toFloat()); putFloat("missione.$id.lon", dove.lon.toFloat()) }
            else { remove("missione.$id.lat"); remove("missione.$id.lon") }
        }.apply()
    }

    /** Il drone racconta dov'è arrivato e in che stato è: da qui l'app sa da dove riprendere. */
    private fun ascoltaMissione() {
        // La registrazione con DJI può riuscire più di una volta (a fine inizializzazione, e di nuovo
        // quando torna la rete): senza questo gli ascoltatori si raddoppiavano, e ogni aggiornamento
        // del drone veniva lavorato due volte. Trovato con un giro di TypeSafe sul codice, 2026-09-20.
        if (missioneAscoltata) return
        missioneAscoltata = true
        val gestore = WaypointMissionManager.getInstance()
        gestore.addWaylineExecutingInfoListener(object : WaylineExecutingInfoListener {
            override fun onWaylineExecutingInfoUpdate(info: WaylineExecutingInfo) {
                if (info.currentWaypointIndex != ultimoIndiceSdk) {
                    ultimoIndiceSdk = info.currentWaypointIndex
                    registro.evento("sdk-indice", "waypoint ${info.currentWaypointIndex}")
                }
                val corrente = _missione.value
                if (corrente.fase != FaseMissione.IN_VOLO) return
                val dove = posizioneDrone()
                // L'avanzamento buono è quello dedotto dalla POSIZIONE (aggiornaTelemetria): l'indice
                // dell'SDK serve solo quando la posizione non arriva. Sul campo, il 2026-09-17,
                // l'indice annunciava subito l'ultimo punto e il contatore partiva da 10 di 10.
                if (dove == null) {
                    val punti = percorsoCaricato?.punti ?: emptyList()
                    val locale = indiceDallSdk(info.currentWaypointIndex, corrente.raggiunto - scartiRipresa, punti)
                    val raggiunto = max(corrente.raggiunto, locale + scartiRipresa)
                    _missione.value = corrente.copy(raggiunto = raggiunto)
                } else {
                    _missione.value = corrente.copy(fermatoA = dove)
                }
                ricordaAvanzamento(_missione.value.raggiunto, dove ?: corrente.fermatoA)
                if (info.currentWaypointIndex >= 0) assicuraScatto()
            }
            override fun onWaylineExecutingInterruptReasonUpdate(errore: IDJIError?) {
                errore?.let { registro.evento("sdk-interruzione", it.description()) }
                errore?.let { _missione.value = _missione.value.copy(messaggio = it.description(), problema = true) }
            }
        })
        gestore.addWaypointMissionExecuteStateListener(object : WaypointMissionExecuteStateListener {
            override fun onMissionStateUpdate(stato: WaypointMissionExecuteState?) {
                registro.evento("sdk-stato", stato?.name ?: "null")
                val corrente = _missione.value
                when (stato) {
                    WaypointMissionExecuteState.EXECUTING -> {
                        if (corrente.fase == FaseMissione.IN_VOLO) assicuraScatto()
                    }
                    WaypointMissionExecuteState.INTERRUPTED -> {
                        if (corrente.fase == FaseMissione.IN_VOLO) {
                            fermaScatto()
                            _missione.value = corrente.copy(fase = FaseMissione.INTERROTTA,
                                fermatoA = posizioneDrone() ?: corrente.fermatoA,
                                messaggio = app.getString(R.string.fase_interrotta))
                            ricordaAvanzamento(corrente.raggiunto, _missione.value.fermatoA)
                        }
                    }
                    WaypointMissionExecuteState.FINISHED -> {
                        if (corrente.fase == FaseMissione.IN_VOLO) {
                            fermaScatto()
                            _missione.value = corrente.copy(fase = FaseMissione.FINITA, raggiunto = corrente.punti - 1,
                                                            messaggio = app.getString(R.string.fase_finita))
                            idSessioneCorrente?.let { scordaAvanzamento(it) }
                        }
                    }
                    // il drone spento o scollegato a metà volo (cambio batteria) vale come interruzione:
                    // il punto raggiunto è già ricordato, e il bottone «Riprendi» deve comparire
                    WaypointMissionExecuteState.IDLE, WaypointMissionExecuteState.DISCONNECTED -> interrompi()
                    else -> {}
                }
            }
        })
    }

    /** Il volo è finito prima della fine della tratta: si ricorda dov'era e si offre la ripresa. */
    private fun interrompi() {
        val corrente = _missione.value
        if (corrente.fase != FaseMissione.IN_VOLO) return
        fermaScatto()
        val qui = posizioneDrone() ?: corrente.fermatoA
        _missione.value = corrente.copy(fase = FaseMissione.INTERROTTA, fermatoA = qui,
                                        messaggio = app.getString(R.string.fase_interrotta))
        ricordaAvanzamento(corrente.raggiunto, qui)
    }

    // ---------- scatto a intervallo

    /** Mette la camera in scatto a tempo con la cadenza voluta; 255 scatti vuol dire «finché non fermo». */
    private fun preparaScattoIntervallo(intervalloS: Double) {
        scattoAcceso = false
        val gestore = KeyManager.getInstance()
        gestore.setValue(KeyTools.createKey(CameraKey.KeyCameraMode), CameraMode.PHOTO_INTERVAL,
            object : CommonCallbacks.CompletionCallback {
                override fun onSuccess() {
                    gestore.setValue(KeyTools.createKey(CameraKey.KeyPhotoIntervalShootSettings),
                        PhotoIntervalShootSettings(255, intervalloS), object : CommonCallbacks.CompletionCallback {
                            override fun onSuccess() {}
                            override fun onFailure(errore: IDJIError) { avvisaCamera(errore) }
                        })
                }
                override fun onFailure(errore: IDJIError) { avvisaCamera(errore) }
            })
    }

    /**
     * Una foto sola, a mano: per il dettaglio che si vuole riprendere da vicino dopo un «Ferma».
     * La camera può essere rimasta in modo «a intervallo» (col tasto del telecomando partirebbe una
     * raffica): qui la si mette in scatto singolo, si scatta, e alla ripresa la missione rimette il
     * modo che le serve.
     */
    fun scattaUnaFoto(al: (Boolean, String) -> Unit) {
        if (pilotaParrot) { al(false, app.getString(R.string.foto_a_mano_non_disponibile)); return }
        fermaScatto()
        val gestore = KeyManager.getInstance()
        fun scatta() {
            gestore.performAction(KeyTools.createKey(CameraKey.KeyStartShootPhoto), EmptyMsg(),
                object : CommonCallbacks.CompletionCallbackWithParam<EmptyMsg> {
                    override fun onSuccess(esito: EmptyMsg?) { al(true, app.getString(R.string.foto_a_mano_fatta)) }
                    override fun onFailure(errore: IDJIError) { al(false, errore.description()) }
                })
        }
        // Il modo si tocca SOLO se è «a intervallo». Nei voli per punto la camera sta nel modo scelto
        // dal pilota (magari 48 MP): cambiarlo qui vorrebbe dire finire il volo a 12 MP senza saperlo.
        if (valore(CameraKey.KeyCameraMode) == CameraMode.PHOTO_INTERVAL) {
            gestore.setValue(KeyTools.createKey(CameraKey.KeyCameraMode), CameraMode.PHOTO_NORMAL,
                object : CommonCallbacks.CompletionCallback {
                    override fun onSuccess() { scatta() }
                    override fun onFailure(errore: IDJIError) { al(false, errore.description()) }
                })
        } else scatta()
    }

    /** Fa partire lo scatto a tempo, una volta sola per volo. */
    /**
     * Accende o spegne lo scatto a tempo secondo dove si trova il drone. È l'unico posto che decide:
     * prima la virata lo spegneva e il giro dopo della telemetria lo riaccendeva, così la spunta
     * «niente scatti nelle virate» non si vedeva mai funzionare (prova sul campo del 2026-09-18).
     */
    private fun assicuraScatto() {
        val p = percorsoCaricato ?: return
        val m = _missione.value
        val locale = m.raggiunto - scartiRipresa
        // i punti speciali vogliono la camera a modo loro, anche nei voli per punto
        if (p.sosteValide != null && m.fase == FaseMissione.IN_VOLO && !(ultimoRientro || m.rientroChiesto)) {
            if (p.puntiDiVideo.isNotEmpty() && !cameraPerIlVideo(p, locale)) return
        }
        if (p.modoScatto != ModoScatto.INTERVALLO) return
        if (!deveScattare(m.fase, ultimoRientro || m.rientroChiesto, locale, p.punti, saltaVirate, p.sosteValide)) {
            fermaScatto()
            return
        }
        if (scattoAcceso) return
        scattoAcceso = true
        registro.evento("scatto-a-tempo", "avviato al waypoint ${locale + 1}")
        KeyManager.getInstance().performAction(KeyTools.createKey(CameraKey.KeyStartShootPhoto), EmptyMsg(),
            object : CommonCallbacks.CompletionCallbackWithParam<EmptyMsg> {
                override fun onSuccess(esito: EmptyMsg?) {
                    _missione.value = _missione.value.copy(problema = false,
                        messaggio = app.getString(R.string.scatto_avviato,
                                                  Wpml.num(percorsoCaricato?.intervallo ?: 0.0)))
                }
                override fun onFailure(errore: IDJIError) { scattoAcceso = false; avvisaCamera(errore) }
            })
    }

    /**
     * Il video di un punto speciale: mette la camera in video quando il drone sta arrivando sul
     * punto, e la rimette com'era quando la ripresa è finita. Torna true se la camera è quella del
     * rilievo ed è pronta.
     *
     * Quando è finita lo dice la camera (`KeyIsRecording`), non il contatore dei waypoint: quello,
     * dedotto dalla posizione, sui percorsi fitti corre qualche punto avanti al drone, e rimettere
     * la camera in foto a metà ripresa la fermerebbe. Se la ripresa non parte affatto, dopo un
     * minuto e mezzo si torna comunque al rilievo: meglio perdere un video che le foto del volo.
     */
    private fun cameraPerIlVideo(p: Percorso, locale: Int): Boolean {
        val adesso = System.currentTimeMillis()
        val gestore = KeyManager.getInstance()
        fun metti(modo: CameraMode) = gestore.setValue(KeyTools.createKey(CameraKey.KeyCameraMode), modo,
            object : CommonCallbacks.CompletionCallback {
                override fun onSuccess() {}
                override fun onFailure(errore: IDJIError) { avvisaCamera(errore) }
            })
        if (cameraMessa == CameraVoluta.RILIEVO) {
            val k = p.videoInArrivo(locale, posizioneDrone())
            if (k == null || k in videoFatti) return adesso >= cameraProntaDalle
            videoFatti += k
            fermaScatto()
            modoPrimaDelloSpeciale = valore(CameraKey.KeyCameraMode)
            metti(CameraMode.VIDEO_NORMAL)
            cameraMessa = CameraVoluta.VIDEO
            videoDalle = adesso
            registrazioneVista = false
            return false
        }
        val registra = valore(CameraKey.KeyIsRecording) == true
        if (registra) registrazioneVista = true
        val finita = registrazioneVista && !registra
        val maiPartita = !registrazioneVista && adesso - videoDalle > 90_000
        if (finita || maiPartita) {
            if (p.modoScatto == ModoScatto.INTERVALLO) preparaScattoIntervallo(p.intervallo ?: 3.0)
            else metti(modoPrimaDelloSpeciale?.takeIf { it != CameraMode.VIDEO_NORMAL } ?: CameraMode.PHOTO_NORMAL)
            cameraMessa = CameraVoluta.RILIEVO
            cameraProntaDalle = adesso + 1500
        }
        return false
    }

    private fun fermaScatto() {
        if (!scattoAcceso) return
        scattoAcceso = false
        registro.evento("scatto-a-tempo", "fermato")
        KeyManager.getInstance().performAction(KeyTools.createKey(CameraKey.KeyStopShootPhoto), EmptyMsg(),
            object : CommonCallbacks.CompletionCallbackWithParam<EmptyMsg> {
                override fun onSuccess(esito: EmptyMsg?) {}
                override fun onFailure(errore: IDJIError) {}
            })
    }

    private fun avvisaCamera(errore: IDJIError) {
        registro.evento("camera-errore", errore.description())
        _missione.value = _missione.value.copy(
            messaggio = app.getString(R.string.scatto_non_avviato, errore.description()), problema = true)
    }

    // ---------- file da portare fuori

    /**
     * Scrive nella cartella condivisibile il piano: un KMZ per tratta (pronto per DJI Fly o per
     * un'altra app di volo) e un KML con tutti i percorsi per il GIS. Torna i file scritti.
     */
    fun esporta(nomeBase: String, percorsi: List<Percorso>, minutiBatteria: Double, codici: CodiciWpml): List<File> {
        val cartella = File(app.cacheDir, "export").apply { mkdirs() }
        val base = nomeBase.filter { it.isLetterOrDigit() || it == '-' || it == '_' }.ifEmpty { "piano" }
        val file = mutableListOf<File>()
        percorsi.forEachIndexed { k, percorso ->
            val tratte = percorso.tratte(minutiBatteria)
            tratte.forEach { t ->
                val nome = if (percorsi.size == 1) base else "$base-${k + 1}"
                val nomeFile = if (tratte.size == 1) "$nome.kmz" else "$nome-tratta${t.numero}.kmz"
                file += File(cartella, nomeFile).apply { writeBytes(Wpml.kmz(t.percorso, codici)) }
            }
        }
        file += File(cartella, "$base.kml").apply { writeText(Kml.scrivi(percorsi, nomeBase)) }
        return file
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

    // ---------- foto dalla scheda del drone

    @Volatile private var scaricoAnnullato = false

    /** Ferma lo scaricamento fra una foto e l'altra: quelle già prese restano. */
    fun annullaScarico() { scaricoAnnullato = true }

    /**
     * Le foto dalla scheda del drone. Con `daQuando` si prendono solo quelle scattate da lì in poi:
     * sulla scheda ci sono anche i voli dei giorni prima, e senza filtro ne arrivavano 103 per una
     * tratta da 18 scatti (prova sul campo del 2026-09-18). `riepilogo` dice quante se ne sono
     * lasciate indietro e perché.
     */
    fun scaricaFoto(destinazione: File, idSessione: String? = null, daQuando: Long? = null,
                    soloQuestoVolo: Boolean = true,
                    riepilogo: (SceltaFoto) -> Unit = {}, al: (Int) -> Unit) {
        soloVoloCorrente = soloQuestoVolo
        scaricoAnnullato = false
        idSessioneCorrente = idSessione ?: idSessioneCorrente
        val gestore = MediaDataCenter.getInstance().mediaManager
        // enable() prima di leggere la scheda: senza, la lettura a volte torna vuota. Se fallisce si
        // prosegue lo stesso, perché fallisce spesso anche nell'esempio di DJI (issue #377).
        // Dove cercare: prima la memoria su cui la camera sta salvando, poi l'altra. Il Mini 4 Pro senza
        // microSD (o con la scheda piena) scrive nei suoi 2 GB interni: l'app guardava solo la scheda,
        // trovava zero foto e diceva «nessuna foto», mentre QuickTransfer le vedeva (campo, 2026-09-21:
        // «posti sulla scheda 124» nel registro del volo era la memoria interna).
        val attuale = valore(CameraKey.KeyCameraStorageLocation)
        val memorie = memorieDaProvare(attuale?.name)
        if (!registro.aperto) registro.apri(idSessione, "scarico delle foto · la camera salva su ${attuale?.name ?: "?"}")
        gestore.enable(object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() { elencaFoto(gestore, destinazione, idSessione, daQuando, riepilogo, al, memorie) }
            override fun onFailure(errore: IDJIError) {
                registro.evento("scarico", "enable fallito: ${errore.description()}")
                elencaFoto(gestore, destinazione, idSessione, daQuando, riepilogo, al, memorie)
            }
        })
    }

    private fun elencaFoto(gestore: dji.v5.manager.interfaces.IMediaManager, destinazione: File,
                           idSessione: String?, daQuando: Long?, riepilogo: (SceltaFoto) -> Unit,
                           al: (Int) -> Unit, memorie: List<String> = listOf("SDCARD"), quale: Int = 0) {
        val memoria = memorie.getOrElse(quale) { "SDCARD" }
        runCatching {
            gestore.setMediaFileDataSource(dji.v5.manager.datacenter.media.MediaFileListDataSource.Builder()
                .setLocation(dji.sdk.keyvalue.value.camera.CameraStorageLocation.valueOf(memoria)).build())
        }.onFailure { registro.evento("scarico", "memoria $memoria non impostata: ${it.message}") }
        gestore.pullMediaFileListFromCamera(
            PullMediaFileListParam.Builder()
                .mediaFileIndex(-1).count(-1)
                .filter(dji.v5.manager.datacenter.media.MediaFileFilter.PHOTO)
                .build(),
            object : CommonCallbacks.CompletionCallback {
                override fun onSuccess() {
                    destinazione.mkdirs()
                    val sulla = gestore.mediaFileListData.data.filter { it.fileType == MediaFileType.JPEG }
                    registro.evento("scarico", "$memoria: ${sulla.size} JPEG")
                    // niente qui: si guarda nell'altra memoria prima di dire «nessuna foto»
                    if (sulla.isEmpty() && quale + 1 < memorie.size) {
                        elencaFoto(gestore, destinazione, idSessione, daQuando, riepilogo, al, memorie, quale + 1)
                        return
                    }
                    val descritte = sulla.map { f ->
                        val d = f.date
                        FotoDrone(f.fileName, f.fileSize,
                                  quandoInMillisecondi(d?.year, d?.month, d?.day, d?.hour, d?.minute, d?.second))
                    }
                    val prese = idSessione?.let { fotoGiaPrese(it) } ?: emptySet()
                    val scelta = scegliFoto(descritte, daQuando, { foto ->
                        // già presa in un giro precedente, o già scaricata qui dopo un'interruzione
                        foto.nome in prese ||
                            File(destinazione, foto.nome).let { it.isFile && it.length() == foto.byte }
                    }, scattiDelVolo = if (soloVoloCorrente) scattiDelVolo(idSessione) else 0)
                    riepilogo(scelta)
                    registro.evento("scarico", "da prendere ${scelta.daPrendere.size}, già prese ${scelta.giaPrese}, " +
                        "più vecchie ${scelta.piuVecchie}, senza data ${scelta.senzaData}, ripiego ${scelta.preseTutte}, " +
                        "dal ${daQuando ?: "-"}, scatti del volo ${if (soloVoloCorrente) scattiDelVolo(idSessione) else 0}")
                    val nomi = scelta.daPrendere.map { it.nome }.toSet()
                    scarica(sulla.filter { it.fileName in nomi }, destinazione, idSessione, al)
                }
                override fun onFailure(errore: IDJIError) {
                    registro.evento("scarico", "$memoria: lettura fallita: ${errore.description()}")
                    if (quale + 1 < memorie.size) {
                        elencaFoto(gestore, destinazione, idSessione, daQuando, riepilogo, al, memorie, quale + 1)
                        return
                    }
                    _stato.value = StatoDrone.Errore(app.getString(R.string.lettura_scheda_fallita, errore.description()))
                    registro.chiudi("scarico fallito")
                    al(0)
                }
            })
    }

    /**
     * Una foto per volta. Prima partivano tutte insieme: sullo stesso collegamento radio si
     * ostacolano a vicenda, e DJI collega proprio questo a un crash per troppi file aperti
     * (issue #747). Il collegamento resta lento di suo: per centinaia di foto conviene la scheda.
     */
    private fun scarica(elenco: List<MediaFile>, destinazione: File, idSessione: String?, al: (Int) -> Unit) {
        destinazione.mkdirs()
        if (elenco.isEmpty()) {
            _scarico.value = null
            if (_missione.value.fase != FaseMissione.IN_VOLO) registro.chiudi("niente da scaricare")
            al(0); return
        }
        var riuscite = 0
        fun prossima(i: Int) {
            if (i >= elenco.size || scaricoAnnullato) {
                _scarico.value = null
                registro.evento("scarico", "scaricate $riuscite di ${elenco.size}" + if (scaricoAnnullato) " (annullato)" else "")
                if (_missione.value.fase != FaseMissione.IN_VOLO) registro.chiudi("scarico finito")
                al(riuscite); return
            }
            _scarico.value = i to elenco.size
            val file = elenco[i]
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
                    riuscite++
                    prossima(i + 1)
                }
                override fun onFailure(errore: IDJIError?) {
                    runCatching { flusso.close() }
                    uscita.delete()
                    prossima(i + 1)
                }
            })
        }
        prossima(0)
    }
}
