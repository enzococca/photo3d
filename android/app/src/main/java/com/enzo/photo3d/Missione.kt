package com.enzo.photo3d

import org.json.JSONArray
import org.json.JSONObject
import org.w3c.dom.Document
import org.w3c.dom.Element
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

/*
 * La missione di volo come la vede il rilievo: un PERCORSO (lista di punti con quota, camera,
 * velocità), spezzato in TRATTE che stanno in una batteria, scritto e letto nel formato KMZ
 * di DJI (WPML) e nei formati del GIS (KML, GeoJSON).
 *
 * Qui non c'è niente di Android né dell'SDK DJI: è logica pura, e si prova sul Mac.
 */

// ------------------------------------------------------------------ geometria

/** Metri per grado di latitudine; per la longitudine si accorcia col coseno della latitudine. */
internal const val METRI_PER_GRADO = 111_320.0

internal fun metriPerGradoLon(lat: Double): Double = METRI_PER_GRADO * cos(lat * PI / 180.0)

fun distanzaMetri(a: PuntoVolo, b: PuntoVolo): Double {
    val dx = (b.lon - a.lon) * metriPerGradoLon((a.lat + b.lat) / 2)
    val dy = (b.lat - a.lat) * METRI_PER_GRADO
    return sqrt(dx * dx + dy * dy)
}

fun lunghezzaMetri(punti: List<PuntoVolo>): Double =
    punti.zipWithNext { a, b -> distanzaMetri(a, b) }.sum()

fun centroide(punti: List<PuntoVolo>): PuntoVolo =
    PuntoVolo(punti.map { it.lat }.average(), punti.map { it.lon }.average())

/** Il punto a frazione t (0..1) del segmento a→b. */
internal fun interpola(a: PuntoVolo, b: PuntoVolo, t: Double) =
    PuntoVolo(a.lat + (b.lat - a.lat) * t, a.lon + (b.lon - a.lon) * t)

/** Dove cade p lungo il segmento a→b: la frazione t (può uscire da 0..1) e la distanza in
 *  metri dal segmento stesso. */
internal fun proietta(p: PuntoVolo, a: PuntoVolo, b: PuntoVolo): Pair<Double, Double> {
    val k = metriPerGradoLon(a.lat)
    val bx = (b.lon - a.lon) * k
    val by = (b.lat - a.lat) * METRI_PER_GRADO
    val px = (p.lon - a.lon) * k
    val py = (p.lat - a.lat) * METRI_PER_GRADO
    val l2 = bx * bx + by * by
    if (l2 < 1e-9) return 0.0 to sqrt(px * px + py * py)
    val t = (px * bx + py * by) / l2
    val tc = t.coerceIn(0.0, 1.0)
    val dx = px - bx * tc
    val dy = py - by * tc
    return t to sqrt(dx * dx + dy * dy)
}

/**
 * Douglas-Peucker: toglie i punti allineati entro `tolleranzaMetri`. Sulla griglia a serpentina
 * restano solo le svolte; su un anello disegnato con duecento vertici ne restano quanti bastano
 * a stare sul cerchio. Serve perché il drone vuole waypoint, non scatti: DJI Fly ne accetta
 * un centinaio per missione.
 */
fun semplifica(punti: List<PuntoVolo>, tolleranzaMetri: Double): List<PuntoVolo> {
    if (punti.size < 3) return punti
    val tieni = BooleanArray(punti.size)
    tieni[0] = true
    tieni[punti.size - 1] = true
    val pila = ArrayDeque<Pair<Int, Int>>()
    pila.addLast(0 to punti.size - 1)
    while (pila.isNotEmpty()) {
        val (da, a) = pila.removeLast()
        var peggiore = -1
        var dmax = 0.0
        for (i in da + 1 until a) {
            val d = proietta(punti[i], punti[da], punti[a]).second
            if (d > dmax) { dmax = d; peggiore = i }
        }
        if (peggiore >= 0 && dmax > tolleranzaMetri) {
            tieni[peggiore] = true
            pila.addLast(da to peggiore)
            pila.addLast(peggiore to a)
        }
    }
    return punti.filterIndexed { i, _ -> tieni[i] }
}

/** Rimette un punto ogni `passoMetri` lungo la traccia, svolte comprese: serve quando si vuole
 *  uno scatto per punto su un percorso importato, che porta solo le svolte. */
fun densifica(punti: List<PuntoVolo>, passoMetri: Double): List<PuntoVolo> {
    if (punti.size < 2 || passoMetri <= 0.5) return punti
    val uscita = mutableListOf(punti.first())
    for (i in 1 until punti.size) {
        val a = punti[i - 1]
        val b = punti[i]
        val lunghezza = distanzaMetri(a, b)
        var percorsi = passoMetri
        while (percorsi < lunghezza - 1e-9) {
            uscita += interpola(a, b, percorsi / lunghezza)
            percorsi += passoMetri
        }
        // la svolta resta un waypoint: tagliarla farebbe volare il drone in diagonale fra due strisciate
        if (distanzaMetri(uscita.last(), b) > passoMetri * 0.3 || i == punti.lastIndex) uscita += b
    }
    return uscita
}

// ------------------------------------------------------------------ il percorso

/** Come si scattano le foto lungo il percorso. */
enum class ModoScatto {
    /** La camera scatta da sola a intervallo di tempo; i waypoint sono solo le svolte. È il modo
     *  che regge sui rilievi grandi: 36 waypoint per 650 foto. */
    INTERVALLO,
    /** Un waypoint per ogni foto, con l'azione «scatta» a bordo: più preciso ma pesante, e
     *  DJI Fly ne accetta un centinaio per missione. */
    PER_PUNTO,
}

/** Gli intervalli che la camera DJI accetta per lo scatto a tempo, in secondi. */
val INTERVALLI_DJI = listOf(2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 20.0, 30.0, 60.0)

/** Secondi persi a ogni svolta (rallenta, gira, riaccelera): entrano nella stima dei minuti. */
private const val SECONDI_PER_SVOLTA = 4.0

/** Quanti waypoint stanno in una missione senza mettere in difficoltà telecomando e drone. */
const val MAX_PUNTI_PER_TRATTA = 100

/** Cose che possono rovinare il volo e vanno dette prima di decollare. */
enum class Avviso { QUOTA_OLTRE_120, TERRENO_OLTRE_120, VELOCITA_RIDOTTA, PIU_TRATTE, PUNTI_POCHI }

/**
 * Un percorso da volare: i punti, la quota sul decollo, l'inclinazione della camera, la velocità
 * voluta e il passo fra gli scatti. Da qui escono scatti, minuti, batterie, tratte e il KMZ.
 */
data class Percorso(
    val nome: String,
    val punti: List<PuntoVolo>,
    /** Metri sopra il punto di decollo. */
    val quota: Double,
    /** Inclinazione della camera: -90 a picco, verso 0 all'orizzonte. */
    val inclinazione: Double = -90.0,
    /** Velocità massima voluta dall'operatore, m/s. Quella vera può essere più bassa. */
    val velocita: Double = 5.0,
    /** Distanza fra due scatti consecutivi lungo la strisciata, in metri. */
    val passoFoto: Double,
    val modoScatto: ModoScatto = ModoScatto.INTERVALLO,
    /** Il punto verso cui tenere il muso per tutto il percorso (anelli): null = segue la rotta. */
    val poi: PuntoVolo? = null,
    /** L'intervallo minimo fra due scatti che la camera regge, in secondi. */
    val intervalloMinimo: Double = 2.0,
    /** Gli scatti annunciati dal file da cui il percorso è stato importato, se c'erano. */
    val scattiDichiarati: Int? = null,
    /**
     * Il volo che segue il terreno: una quota per ogni punto invece della sola [quota]. Il KMZ le
     * scrive punto per punto (wpml:executeHeight), così il dettaglio non cambia dove il suolo sale.
     */
    val quote: List<Double>? = null,
) {
    /** Le quote per punto valgono solo se sono tante quanti i punti: altrimenti sono di un'altra rotta. */
    val quoteValide: List<Double>? get() = quote?.takeIf { it.size == punti.size }

    /** La quota di un waypoint: la sua, se il volo segue il terreno; altrimenti quella unica. */
    fun quotaDelPunto(i: Int): Double = quoteValide?.getOrNull(i) ?: quota

    /** La quota più alta davvero volata: seguendo il terreno non è quella nominale. */
    val quotaMassima: Double get() = quoteValide?.maxOrNull() ?: quota

    /** Le quote di un pezzo di rotta: tagliate come i punti, o nessuna se il volo è piano. */
    private fun quoteDa(da: Int, a: Int): List<Double>? =
        quoteValide?.subList(da.coerceIn(0, punti.size), a.coerceIn(da.coerceIn(0, punti.size), punti.size))

    val lunghezzaMetri: Double get() = lunghezzaMetri(punti)

    /** Le svolte vere del percorso: dove la rotta cambia direzione di più di un metro. */
    val svolte: Int get() = max(0, semplifica(punti, 1.0).size - 2)

    /**
     * Intervallo dello scatto a tempo: il più corto fra quelli DJI che, alla velocità voluta, non
     * stringe il passo sotto quello richiesto, e mai sotto il minimo della camera. Con passo 23,6 m
     * a 5 m/s servirebbero 4,7 s: la camera dà 5 s, e la velocità scende a 4,7 m/s.
     */
    val intervallo: Double? get() {
        if (modoScatto != ModoScatto.INTERVALLO) return null
        val ideale = max(passoFoto / max(velocita, 0.1), intervalloMinimo)
        return INTERVALLI_DJI.firstOrNull { it >= ideale - 1e-9 } ?: INTERVALLI_DJI.last()
    }

    /** La velocità con cui si vola davvero: quella voluta, o quella che l'intervallo di scatto impone. */
    val velocitaEffettiva: Double get() = when (modoScatto) {
        ModoScatto.INTERVALLO -> min(velocita, passoFoto / intervallo!!)
        ModoScatto.PER_PUNTO -> min(velocita, passoFoto / max(intervalloMinimo, 0.1))
    }

    /** Il passo reale fra gli scatti: uguale a quello richiesto, o più stretto se si vola piano. */
    val passoEffettivo: Double get() = when (modoScatto) {
        ModoScatto.INTERVALLO -> velocitaEffettiva * intervallo!!
        ModoScatto.PER_PUNTO -> passoFoto
    }

    /**
     * Quanti scatti fa questo percorso. Con `senzaVirate` (scatto a tempo e camera spenta nei
     * raccordi fra le strisciate) si contano solo i tratti dove la camera lavora: il tempo di volo
     * non cambia — il drone le virate le fa lo stesso — ma le foto sì, e con loro lo spazio sulla
     * scheda e il tempo per scaricarle.
     */
    fun scatti(senzaVirate: Boolean = false): Int = when (modoScatto) {
        ModoScatto.PER_PUNTO -> punti.size
        ModoScatto.INTERVALLO -> {
            val utile = if (senzaVirate) lunghezzaSenzaVirate else lunghezzaMetri
            (utile / max(passoEffettivo, 0.5)).roundToInt() + 1
        }
    }

    /** La lunghezza dei soli tratti dove si fotografa: le strisciate, senza i raccordi fra una e l'altra. */
    val lunghezzaSenzaVirate: Double get() =
        (0 until punti.lastIndex).filter { !segmentoDiVirata(punti, it) }
            .sumOf { distanzaMetri(punti[it], punti[it + 1]) }

    /** Minuti lungo il percorso, svolte comprese; senza andata dal decollo e rientro. */
    fun minuti(): Double =
        (lunghezzaMetri / max(velocitaEffettiva, 0.1) + svolte * SECONDI_PER_SVOLTA) / 60.0

    fun batterie(minutiBatteria: Double): Double = minuti() / max(minutiBatteria, 1.0)

    fun avvisi(minutiBatteria: Double): List<Avviso> = buildList {
        // Seguendo il terreno la distanza dal suolo resta quella voluta: il limite di legge (dal
        // suolo) è rispettato, ma un DJI di serie non sale oltre 120 m SOPRA IL DECOLLO. Va detto
        // in un altro modo, perché il rimedio è un altro: alzare il limite nel drone.
        if (quoteValide != null) {
            if (quotaMassima > 120.0) add(Avviso.TERRENO_OLTRE_120)
            if (quota > 120.0) add(Avviso.QUOTA_OLTRE_120)
        } else if (quota > 120.0) add(Avviso.QUOTA_OLTRE_120)
        if (velocitaEffettiva < velocita - 0.05) add(Avviso.VELOCITA_RIDOTTA)
        if (tratte(minutiBatteria).size > 1) add(Avviso.PIU_TRATTE)
        if (punti.size < 2) add(Avviso.PUNTI_POCHI)
    }

    /**
     * Spezza il percorso in tratte che stanno in una batteria e sotto il tetto di waypoint.
     * Ogni tratta è un KMZ a sé: finisce col rientro, si cambia batteria, si carica la prossima.
     * Con lo scatto a intervallo la tratta nuova riparte dall'ultimo punto della vecchia, così
     * il tratto fra i due si vola con la camera accesa; scattando per punto riparte dal punto dopo.
     */
    fun tratte(minutiBatteria: Double, maxPunti: Int = MAX_PUNTI_PER_TRATTA): List<Tratta> {
        if (punti.size < 3) return listOf(Tratta(1, 1, 0, punti.lastIndex.coerceAtLeast(0), this))
        val limite = max(minutiBatteria, 1.0) * 60.0
        val v = max(velocitaEffettiva, 0.1)
        val svolta = BooleanArray(punti.size) { i ->
            i in 1 until punti.lastIndex && proietta(punti[i], punti[i - 1], punti[i + 1]).second > 1.0
        }
        val intervalli = mutableListOf<Pair<Int, Int>>()
        var inizio = 0
        var tempo = 0.0
        var i = 1
        while (i < punti.size) {
            val costo = distanzaMetri(punti[i - 1], punti[i]) / v + (if (svolta[i]) SECONDI_PER_SVOLTA else 0.0)
            val troppi = i - inizio + 1 > maxPunti
            if ((tempo + costo > limite || troppi) && i - 1 > inizio) {
                intervalli += inizio to i - 1
                tempo = 0.0
                if (modoScatto == ModoScatto.INTERVALLO) {
                    inizio = i - 1          // lo stesso tratto si riesamina dentro la tratta nuova
                } else {
                    inizio = i              // il punto i non è ancora stato fotografato
                    i++
                }
                continue
            }
            tempo += costo
            i++
        }
        intervalli += inizio to punti.lastIndex
        return intervalli.mapIndexed { k, (da, a) ->
            Tratta(k + 1, intervalli.size, da, a,
                   copy(nome = if (intervalli.size == 1) nome else "$nome ${k + 1}/${intervalli.size}",
                        punti = punti.subList(da, a + 1), quote = quoteDa(da, a + 1), scattiDichiarati = null))
        }
    }

    /**
     * Quel che resta da volare quando il drone è tornato dopo aver toccato il punto `raggiunto`.
     * Se si sa dov'era quando ha smesso, si riparte da lì, arretrando di `margineMetri` per non
     * lasciare buchi; altrimenti dall'ultimo punto raggiunto, rifacendo al più una strisciata.
     */
    fun daRipresa(raggiunto: Int, doveEra: PuntoVolo? = null, margineMetri: Double = 20.0): Percorso {
        if (punti.size < 2) return this
        val i = raggiunto.coerceIn(0, punti.lastIndex)
        if (modoScatto == ModoScatto.PER_PUNTO) {
            return copy(punti = punti.subList(i, punti.size), quote = quoteDa(i, punti.size))
        }
        if (i >= punti.lastIndex) {
            return copy(punti = punti.subList(punti.lastIndex - 1, punti.size),
                        quote = quoteDa(punti.lastIndex - 1, punti.size))
        }
        val a = punti[i]
        val b = punti[i + 1]
        if (doveEra != null) {
            val (t, distanza) = proietta(doveEra, a, b)
            if (distanza < 30.0 && t > 0.0 && t < 1.0) {
                val indietro = (t - margineMetri / max(distanzaMetri(a, b), 1.0)).coerceAtLeast(0.0)
                if (indietro > 0.0) {
                    // il punto nuovo sta fra i e i+1: la sua quota si interpola come la posizione
                    val quoteRipresa = quote?.let {
                        listOf(it[i] + (it[i + 1] - it[i]) * indietro) + it.subList(i + 1, it.size)
                    }
                    return copy(punti = listOf(interpola(a, b, indietro)) + punti.subList(i + 1, punti.size),
                                quote = quoteRipresa)
                }
            }
        }
        return copy(punti = punti.subList(i, punti.size), quote = quoteDa(i, punti.size))
    }
}

/** Un pezzo di percorso che sta in una batteria: dal punto `da` al punto `a` compresi. */
data class Tratta(val numero: Int, val totale: Int, val da: Int, val a: Int, val percorso: Percorso)

/** La griglia diventa un percorso: le svolte sole (scatto a intervallo) o tutti gli scatti. */
fun PianoVolo.percorso(modo: ModoScatto, intervalloMinimo: Double, nome: String = this.nome): Percorso {
    val scatti = punti()
    return Percorso(
        nome = nome,
        punti = if (modo == ModoScatto.PER_PUNTO) scatti else semplifica(scatti, 1.0),
        quota = altezzaMetri,
        inclinazione = inclinazioneGradi,
        velocita = velocita,
        passoFoto = passoFoto,
        modoScatto = modo,
        intervalloMinimo = intervalloMinimo,
        scattiDichiarati = scatti.size,
    )
}

// ------------------------------------------------------------------ KMZ (WPML di DJI)

/** I codici con cui il WPML nomina drone e camera. 68 è quello che DJI Fly scrive per il Mini 4 Pro. */
data class CodiciWpml(
    val drone: Int = 68,
    val sottoDrone: Int = 0,
    val payload: Int? = null,
    /** I droni Enterprise vogliono anche quota di sicurezza e camera dichiarata nel file. */
    val enterprise: Boolean = false,
)

/**
 * Scrive il KMZ nella forma che DJI Fly stessa produce per i droni consumer: `template.kml`
 * con la configurazione e i punti, `waylines.wpml` con i punti da volare. È il formato che il
 * Mini 4 Pro accetta di sicuro, sia caricato dall'app col Mobile SDK sia copiato nella cartella
 * dei waypoint di DJI Fly.
 */
object Wpml {
    const val NS = "http://www.dji.com/wpmz/1.0.2"
    const val TEMPLATE = "wpmz/template.kml"
    const val WAYLINES = "wpmz/waylines.wpml"

    fun kmz(p: Percorso, codici: CodiciWpml = CodiciWpml(),
            adesso: Long = System.currentTimeMillis(), autore: String = "Photo3D"): ByteArray {
        val uscita = ByteArrayOutputStream()
        ZipOutputStream(uscita).use { zip ->
            zip.putNextEntry(ZipEntry(TEMPLATE))
            zip.write(template(p, codici, adesso, autore).toByteArray())
            zip.closeEntry()
            zip.putNextEntry(ZipEntry(WAYLINES))
            zip.write(waylines(p, codici).toByteArray())
            zip.closeEntry()
        }
        return uscita.toByteArray()
    }

    internal fun num(x: Double): String {
        if (abs(x - x.roundToInt()) < 1e-9) return x.roundToInt().toString()
        return String.format(Locale.US, "%.6f", x).trimEnd('0').trimEnd('.')
    }

    private fun coord(x: Double): String = String.format(Locale.US, "%.8f", x)

    private fun missionConfig(codici: CodiciWpml, velocitaTrasferimento: Double): String = buildString {
        append("    <wpml:missionConfig>\n")
        append("      <wpml:flyToWaylineMode>safely</wpml:flyToWaylineMode>\n")
        append("      <wpml:finishAction>goHome</wpml:finishAction>\n")
        append("      <wpml:exitOnRCLost>executeLostAction</wpml:exitOnRCLost>\n")
        append("      <wpml:executeRCLostAction>goBack</wpml:executeRCLostAction>\n")
        if (codici.enterprise) append("      <wpml:takeOffSecurityHeight>20</wpml:takeOffSecurityHeight>\n")
        append("      <wpml:globalTransitionalSpeed>${num(velocitaTrasferimento)}</wpml:globalTransitionalSpeed>\n")
        append("      <wpml:droneInfo>\n")
        append("        <wpml:droneEnumValue>${codici.drone}</wpml:droneEnumValue>\n")
        append("        <wpml:droneSubEnumValue>${codici.sottoDrone}</wpml:droneSubEnumValue>\n")
        append("      </wpml:droneInfo>\n")
        if (codici.enterprise && codici.payload != null) {
            append("      <wpml:payloadInfo>\n")
            append("        <wpml:payloadEnumValue>${codici.payload}</wpml:payloadEnumValue>\n")
            append("        <wpml:payloadSubEnumValue>0</wpml:payloadSubEnumValue>\n")
            append("        <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>\n")
            append("      </wpml:payloadInfo>\n")
        }
        append("    </wpml:missionConfig>\n")
    }

    private val INTESTAZIONE = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" +
        "<kml xmlns=\"http://www.opengis.net/kml/2.2\" xmlns:wpml=\"$NS\">\n"

    /** Alle svolte il drone si ferma (scatto a intervallo su strisciate dritte) o passa in curva. */
    private fun svoltaFerma(p: Percorso) = p.modoScatto == ModoScatto.INTERVALLO && p.poi == null
    private fun modoSvolta(p: Percorso) = if (svoltaFerma(p)) "toPointAndStopWithDiscontinuityCurvature"
                                          else "toPointAndPassWithContinuityCurvature"
    /** DJI Fly scrive sempre 0 e disegna storto chi scrive 1; agli Enterprise il tratto dritto si chiede. */
    private fun dritto(p: Percorso, codici: CodiciWpml) = if (svoltaFerma(p) && codici.enterprise) 1 else 0
    private fun heading(p: Percorso) = if (p.poi != null) "towardPOI" else "followWayline"
    private fun poiTesto(p: Percorso) =
        p.poi?.let { "${coord(it.lat)},${coord(it.lon)},0.000000" } ?: "0.000000,0.000000,0.000000"

    /**
     * Il template della missione: configurazione, cartella del modello «waypoint» e gli stessi punti
     * di waylines.wpml. DJI Fly vola da waylines.wpml ma ricostruisce la missione dal template
     * quando la risalva sul telecomando o la sincronizza col cloud: col template senza punti la
     * missione risalvata usciva scombinata (FlyPath, issue #13). Gli Enterprise vogliono anche i
     * parametri globali che la specifica WPML mette nel template.
     */
    fun template(p: Percorso, codici: CodiciWpml, adesso: Long, autore: String): String = buildString {
        append(INTESTAZIONE)
        append("  <Document>\n")
        append("    <wpml:author>${xml(autore)}</wpml:author>\n")
        append("    <wpml:createTime>$adesso</wpml:createTime>\n")
        append("    <wpml:updateTime>$adesso</wpml:updateTime>\n")
        append(missionConfig(codici, 10.0))
        append("    <Folder>\n")
        append("      <wpml:templateType>waypoint</wpml:templateType>\n")
        append("      <wpml:templateId>0</wpml:templateId>\n")
        append("      <wpml:waylineCoordinateSysParam>\n")
        append("        <wpml:coordinateMode>WGS84</wpml:coordinateMode>\n")
        append("        <wpml:heightMode>relativeToStartPoint</wpml:heightMode>\n")
        append("        <wpml:positioningType>GPS</wpml:positioningType>\n")
        append("      </wpml:waylineCoordinateSysParam>\n")
        append("      <wpml:autoFlightSpeed>${num(p.velocitaEffettiva)}</wpml:autoFlightSpeed>\n")
        append("      <wpml:globalHeight>${num(p.quota)}</wpml:globalHeight>\n")
        append("      <wpml:caliFlightEnable>0</wpml:caliFlightEnable>\n")
        append("      <wpml:gimbalPitchMode>usePointSetting</wpml:gimbalPitchMode>\n")
        if (codici.enterprise) {
            append("      <wpml:globalWaypointTurnMode>${modoSvolta(p)}</wpml:globalWaypointTurnMode>\n")
            append("      <wpml:globalUseStraightLine>${dritto(p, codici)}</wpml:globalUseStraightLine>\n")
            append("      <wpml:globalWaypointHeadingParam>\n")
            append("        <wpml:waypointHeadingMode>${heading(p)}</wpml:waypointHeadingMode>\n")
            append("        <wpml:waypointHeadingAngle>0</wpml:waypointHeadingAngle>\n")
            append("        <wpml:waypointPoiPoint>${poiTesto(p)}</wpml:waypointPoiPoint>\n")
            append("        <wpml:waypointHeadingPoiIndex>0</wpml:waypointHeadingPoiIndex>\n")
            append("      </wpml:globalWaypointHeadingParam>\n")
        }
        append(placemarks(p, codici, template = true))
        append("    </Folder>\n")
        append("  </Document>\n")
        append("</kml>\n")
    }

    /** I punti da volare, come li scrive DJI Fly. */
    fun waylines(p: Percorso, codici: CodiciWpml): String = buildString {
        append(INTESTAZIONE)
        append("  <Document>\n")
        append(missionConfig(codici, 10.0))
        append("    <Folder>\n")
        append("      <wpml:templateId>0</wpml:templateId>\n")
        append("      <wpml:executeHeightMode>relativeToStartPoint</wpml:executeHeightMode>\n")
        append("      <wpml:waylineId>0</wpml:waylineId>\n")
        append("      <wpml:distance>${num(p.lunghezzaMetri)}</wpml:distance>\n")
        append("      <wpml:duration>${num(p.minuti() * 60)}</wpml:duration>\n")
        append("      <wpml:autoFlightSpeed>${num(p.velocitaEffettiva)}</wpml:autoFlightSpeed>\n")
        append(placemarks(p, codici))
        append("    </Folder>\n")
        append("  </Document>\n")
        append("</kml>\n")
    }

    /** I Placemark dei waypoint, uguali nei due file; nel template gli Enterprise vogliono anche la quota. */
    private fun placemarks(p: Percorso, codici: CodiciWpml, template: Boolean = false): String = buildString {
        val v = p.velocitaEffettiva
        val modoGruppo = if (codici.enterprise) "sequence" else "parallel"
        var gruppo = 0
        var azione = 0
        val modoSvolta = modoSvolta(p)
        p.punti.forEachIndexed { i, punto ->
            append("      <Placemark>\n")
            append("        <Point>\n")
            append("          <coordinates>\n")
            append("            ${coord(punto.lon)},${coord(punto.lat)}\n")
            append("          </coordinates>\n")
            append("        </Point>\n")
            append("        <wpml:index>$i</wpml:index>\n")
            if (template && codici.enterprise) {
                // la quota nella forma della specifica WPML per il template degli Enterprise
                append("        <wpml:ellipsoidHeight>${num(p.quotaDelPunto(i))}</wpml:ellipsoidHeight>\n")
                append("        <wpml:height>${num(p.quotaDelPunto(i))}</wpml:height>\n")
                append("        <wpml:useGlobalHeight>0</wpml:useGlobalHeight>\n")
                append("        <wpml:useGlobalSpeed>0</wpml:useGlobalSpeed>\n")
                append("        <wpml:useGlobalHeadingParam>0</wpml:useGlobalHeadingParam>\n")
                append("        <wpml:useGlobalTurnParam>0</wpml:useGlobalTurnParam>\n")
            }
            append("        <wpml:executeHeight>${num(p.quotaDelPunto(i))}</wpml:executeHeight>\n")
            append("        <wpml:waypointSpeed>${num(v)}</wpml:waypointSpeed>\n")
            append("        <wpml:waypointHeadingParam>\n")
            append("          <wpml:waypointHeadingMode>${heading(p)}</wpml:waypointHeadingMode>\n")
            append("          <wpml:waypointHeadingAngle>0</wpml:waypointHeadingAngle>\n")
            append("          <wpml:waypointPoiPoint>${poiTesto(p)}</wpml:waypointPoiPoint>\n")
            append("          <wpml:waypointHeadingAngleEnable>0</wpml:waypointHeadingAngleEnable>\n")
            append("          <wpml:waypointHeadingPathMode>followBadArc</wpml:waypointHeadingPathMode>\n")
            append("          <wpml:waypointHeadingPoiIndex>0</wpml:waypointHeadingPoiIndex>\n")
            append("        </wpml:waypointHeadingParam>\n")
            append("        <wpml:waypointTurnParam>\n")
            append("          <wpml:waypointTurnMode>$modoSvolta</wpml:waypointTurnMode>\n")
            append("          <wpml:waypointTurnDampingDist>0</wpml:waypointTurnDampingDist>\n")
            append("        </wpml:waypointTurnParam>\n")
            append("        <wpml:useStraightLine>${dritto(p, codici)}</wpml:useStraightLine>\n")
            if (i == 0) {
                // al primo punto la camera si mette all'inclinazione voluta, e ci resta
                gruppo++; azione++
                append(gruppoAzioni(gruppo, i, modoGruppo) {
                    """
            <wpml:action>
              <wpml:actionId>$azione</wpml:actionId>
              <wpml:actionActuatorFunc>gimbalRotate</wpml:actionActuatorFunc>
              <wpml:actionActuatorFuncParam>
                <wpml:gimbalHeadingYawBase>aircraft</wpml:gimbalHeadingYawBase>
                <wpml:gimbalRotateMode>absoluteAngle</wpml:gimbalRotateMode>
                <wpml:gimbalPitchRotateEnable>1</wpml:gimbalPitchRotateEnable>
                <wpml:gimbalPitchRotateAngle>${num(p.inclinazione)}</wpml:gimbalPitchRotateAngle>
                <wpml:gimbalRollRotateEnable>0</wpml:gimbalRollRotateEnable>
                <wpml:gimbalRollRotateAngle>0</wpml:gimbalRollRotateAngle>
                <wpml:gimbalYawRotateEnable>0</wpml:gimbalYawRotateEnable>
                <wpml:gimbalYawRotateAngle>0</wpml:gimbalYawRotateAngle>
                <wpml:gimbalRotateTimeEnable>0</wpml:gimbalRotateTimeEnable>
                <wpml:gimbalRotateTime>0</wpml:gimbalRotateTime>
                <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>
              </wpml:actionActuatorFuncParam>
            </wpml:action>
"""
                })
            }
            if (p.modoScatto == ModoScatto.PER_PUNTO) {
                gruppo++; azione++
                val extra = if (codici.enterprise)
                    "                <wpml:fileSuffix>${xml(suffisso(p.nome))}</wpml:fileSuffix>\n" +
                    "                <wpml:useGlobalPayloadLensIndex>1</wpml:useGlobalPayloadLensIndex>\n" else ""
                append(gruppoAzioni(gruppo, i, modoGruppo) {
                    """
            <wpml:action>
              <wpml:actionId>$azione</wpml:actionId>
              <wpml:actionActuatorFunc>takePhoto</wpml:actionActuatorFunc>
              <wpml:actionActuatorFuncParam>
                <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>
$extra              </wpml:actionActuatorFuncParam>
            </wpml:action>
"""
                })
            }
            append("        <wpml:waypointGimbalHeadingParam>\n")
            append("          <wpml:waypointGimbalPitchAngle>${num(p.inclinazione)}</wpml:waypointGimbalPitchAngle>\n")
            append("          <wpml:waypointGimbalYawAngle>0</wpml:waypointGimbalYawAngle>\n")
            append("        </wpml:waypointGimbalHeadingParam>\n")
            append("      </Placemark>\n")
        }
    }

    private fun gruppoAzioni(id: Int, indice: Int, modo: String, azioni: () -> String): String = buildString {
        append("        <wpml:actionGroup>\n")
        append("          <wpml:actionGroupId>$id</wpml:actionGroupId>\n")
        append("          <wpml:actionGroupStartIndex>$indice</wpml:actionGroupStartIndex>\n")
        append("          <wpml:actionGroupEndIndex>$indice</wpml:actionGroupEndIndex>\n")
        append("          <wpml:actionGroupMode>$modo</wpml:actionGroupMode>\n")
        append("          <wpml:actionTrigger>\n")
        append("            <wpml:actionTriggerType>reachPoint</wpml:actionTriggerType>\n")
        append("          </wpml:actionTrigger>\n")
        append(azioni().trimStart('\n'))
        append("        </wpml:actionGroup>\n")
    }

    /** Il suffisso che finisce nel nome dei file: solo lettere e cifre, corto. */
    private fun suffisso(nome: String): String =
        nome.filter { it.isLetterOrDigit() }.take(8).ifEmpty { "P3D" }

    internal fun xml(s: String): String = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace("\"", "&quot;")
}

// ------------------------------------------------------------------ KML per il GIS

/** La frase che nel KML dichiara un volo che segue il terreno: la scrive il server e la scriviamo noi. */
const val SEGNO_TERRENO = "segue il terreno"

/** Il nome con cui il terreno del piano viaggia dentro il KML (lo scrive il server). */
const val DATO_TERRENO = "photo3d:terreno"

object Kml {
    /** Un KML con una traccia per percorso, apribile in Google Earth e in QGIS. */
    fun scrivi(percorsi: List<Percorso>, titolo: String): String = buildString {
        append("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n")
        append("<kml xmlns=\"http://www.opengis.net/kml/2.2\"><Document><name>${Wpml.xml(titolo)}</name>\n")
        percorsi.forEach { p ->
            val descrizione = String.format(Locale.US,
                "quota %s m, camera %s gradi, %d scatti, %.0f min, velocita %s m/s%s",
                Wpml.num(p.quota), Wpml.num(p.inclinazione), p.scatti(), p.minuti(), Wpml.num(p.velocitaEffettiva),
                p.intervallo?.let { ", scatto ogni ${Wpml.num(it)} s" } ?: ", uno scatto per punto") +
                (p.quote?.let { ", segue il terreno da ${Wpml.num(it.min())} a ${Wpml.num(it.max())} m" } ?: "")
            append("<Placemark><name>${Wpml.xml(p.nome)}</name><description>${Wpml.xml(descrizione)}</description>\n")
            append("<LineString><altitudeMode>relativeToGround</altitudeMode><tessellate>1</tessellate><coordinates>")
            p.punti.forEachIndexed { i, it -> append(String.format(Locale.US, "%.7f,%.7f,%s ", it.lon, it.lat, Wpml.num(p.quotaDelPunto(i)))) }
            append("</coordinates></LineString></Placemark>\n")
            p.poi?.let {
                append("<Placemark><name>${Wpml.xml(p.nome)} - centro</name><Point><coordinates>")
                append(String.format(Locale.US, "%.7f,%.7f,0", it.lon, it.lat))
                append("</coordinates></Point></Placemark>\n")
            }
        }
        append("</Document></kml>\n")
    }
}

// ------------------------------------------------------------------ import da file

/** Quel che c'era in un file di piano: percorsi da volare e aree da riempire con la griglia. */
data class PianiImportati(val percorsi: List<Percorso>, val aree: List<List<PuntoVolo>>,
                          /** Il terreno che il piano si porta dietro, se segue il terreno ed è scritto da noi. */
                          val terreno: TerrenoDelPiano? = null) {
    val vuoto: Boolean get() = percorsi.isEmpty() && aree.isEmpty()
}

/**
 * Legge KML, KMZ (sia il WPML di DJI sia un KML compresso) e GeoJSON. Una traccia diventa un
 * percorso; un poligono diventa un'area. La quota si prende dal file se c'è, altrimenti da
 * `quotaSeManca`; il passo fra gli scatti viene dalla camera, che il file non conosce.
 */
object LettorePiani {
    fun leggi(nomeFile: String, dati: ByteArray, camera: ProfiloCamera, sovrapposizioneAvanti: Double = 0.8,
              altaRisoluzione: Boolean = false, quotaSeManca: Double = 50.0): PianiImportati {
        val nome = nomeFile.substringAfterLast('/').substringBeforeLast('.')
        if (dati.size >= 2 && dati[0] == 'P'.code.toByte() && dati[1] == 'K'.code.toByte()) {
            return daKmz(nome, dati, camera, sovrapposizioneAvanti, altaRisoluzione, quotaSeManca)
        }
        val testo = dati.toString(Charsets.UTF_8)
        val primo = testo.trimStart().firstOrNull()
        return if (primo == '{' || primo == '[') daGeoJson(nome, testo, camera, sovrapposizioneAvanti, altaRisoluzione, quotaSeManca)
               else daKml(nome, testo, camera, sovrapposizioneAvanti, altaRisoluzione, quotaSeManca)
    }

    fun daKmz(nome: String, dati: ByteArray, camera: ProfiloCamera, sovrapposizioneAvanti: Double = 0.8,
              altaRisoluzione: Boolean = false, quotaSeManca: Double = 50.0): PianiImportati {
        val voci = mutableMapOf<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(dati)).use { zip ->
            while (true) {
                val voce = zip.nextEntry ?: break
                if (!voce.isDirectory) voci[voce.name] = zip.readBytes()
                zip.closeEntry()
            }
        }
        val wpml = voci.entries.firstOrNull { it.key.endsWith("waylines.wpml") }
        if (wpml != null) return daWpml(nome, wpml.value.toString(Charsets.UTF_8), camera, sovrapposizioneAvanti, altaRisoluzione)
        val kml = voci.entries.firstOrNull { it.key.endsWith(".kml") }
            ?: return PianiImportati(emptyList(), emptyList())
        return daKml(nome, kml.value.toString(Charsets.UTF_8), camera, sovrapposizioneAvanti, altaRisoluzione, quotaSeManca)
    }

    /** Il file dei waypoint di DJI: si ricostruisce il percorso, quota e velocità comprese. */
    fun daWpml(nome: String, testo: String, camera: ProfiloCamera, sovrapposizioneAvanti: Double = 0.8,
               altaRisoluzione: Boolean = false): PianiImportati {
        val doc = analizza(testo)
        val punti = mutableListOf<PuntoVolo>()
        var quote = mutableListOf<Double>()
        var velocita = elementi(doc.documentElement, "autoFlightSpeed").firstOrNull()?.textContent?.trim()?.toDoubleOrNull()
        var poi: PuntoVolo? = null
        var inclinazione: Double? = null
        var conScatto = false
        elementi(doc.documentElement, "Placemark").forEach { pm ->
            val coordinate = elementi(pm, "coordinates").firstOrNull()?.textContent ?: return@forEach
            val p = leggiCoordinate(coordinate).firstOrNull() ?: return@forEach
            punti += p.first
            elementi(pm, "executeHeight").firstOrNull()?.textContent?.trim()?.toDoubleOrNull()?.let { quote += it }
            if (velocita == null) velocita = elementi(pm, "waypointSpeed").firstOrNull()?.textContent?.trim()?.toDoubleOrNull()
            if (poi == null && elementi(pm, "waypointHeadingMode").firstOrNull()?.textContent?.trim() == "towardPOI") {
                elementi(pm, "waypointPoiPoint").firstOrNull()?.textContent?.split(',')?.let { c ->
                    val lat = c.getOrNull(0)?.trim()?.toDoubleOrNull()
                    val lon = c.getOrNull(1)?.trim()?.toDoubleOrNull()
                    if (lat != null && lon != null && (abs(lat) > 1e-6 || abs(lon) > 1e-6)) poi = PuntoVolo(lat, lon)
                }
            }
            if (inclinazione == null) {
                inclinazione = elementi(pm, "gimbalPitchRotateAngle").firstOrNull()?.textContent?.trim()?.toDoubleOrNull()
                    ?: elementi(pm, "waypointGimbalPitchAngle").firstOrNull()?.textContent?.trim()?.toDoubleOrNull()
            }
            if (elementi(pm, "actionActuatorFunc").any { it.textContent.trim() == "takePhoto" }) conScatto = true
        }
        if (punti.size < 2) return PianiImportati(emptyList(), emptyList())
        val perPunto = quotePerPunto(quote, punti)
        val quota = if (quote.isEmpty()) 50.0 else quote.sorted()[quote.size / 2]
        val percorso = Percorso(
            nome = nome, punti = punti, quota = quota, quote = perPunto, inclinazione = inclinazione ?: -90.0,
            velocita = velocita ?: 5.0,
            passoFoto = camera.improntaCortaMetri(quota) * (1 - sovrapposizioneAvanti),
            modoScatto = if (conScatto) ModoScatto.PER_PUNTO else ModoScatto.INTERVALLO,
            poi = poi, intervalloMinimo = camera.intervalloMinimo(altaRisoluzione),
        )
        return PianiImportati(listOf(percorso), emptyList())
    }

    fun daKml(nome: String, testo: String, camera: ProfiloCamera, sovrapposizioneAvanti: Double = 0.8,
              altaRisoluzione: Boolean = false, quotaSeManca: Double = 50.0): PianiImportati {
        val doc = analizza(testo)
        val percorsi = mutableListOf<Percorso>()
        val aree = mutableListOf<List<PuntoVolo>>()
        val placemark = elementi(doc.documentElement, "Placemark")
        placemark.forEachIndexed { k, pm ->
            val nomeVoce = elementi(pm, "name").firstOrNull()?.textContent?.trim()?.ifEmpty { null }
                ?: "$nome ${k + 1}"
            val descrizione = elementi(pm, "description").firstOrNull()?.textContent ?: ""
            elementi(pm, "LineString").forEach { linea ->
                val coordinate = elementi(linea, "coordinates").firstOrNull()?.textContent ?: return@forEach
                val letti = leggiCoordinate(coordinate)
                if (letti.size < 2) return@forEach
                val quoteFile = letti.mapNotNull { it.second }.filter { it > 0.5 }
                val quota = numeroDopo(descrizione, "quota") ?: (if (quoteFile.isEmpty()) quotaSeManca else quoteFile.sorted()[quoteFile.size / 2])
                percorsi += costruisci(nomeVoce, letti.map { it.first }, quota,
                                       inclinazione = numeroDopo(descrizione, "camera"),
                                       velocita = numeroDopo(descrizione, "velocit"),
                                       scatti = numeroDopo(descrizione, "scatti", prima = true)?.roundToInt(),
                                       camera, sovrapposizioneAvanti, altaRisoluzione, mira = mira(descrizione),
                                       quote = quotePerPunto(letti.map { it.second }, letti.map { it.first },
                                                             descrizione.contains(SEGNO_TERRENO, ignoreCase = true)))
            }
            elementi(pm, "Polygon").forEach { poligono ->
                val esterno = elementi(poligono, "outerBoundaryIs").firstOrNull() ?: poligono
                val coordinate = elementi(esterno, "coordinates").firstOrNull()?.textContent ?: return@forEach
                val anello = leggiCoordinate(coordinate).map { it.first }
                if (anello.size >= 3) aree += senzaChiusura(anello)
            }
        }
        // il terreno attorno al sito, se il piano lo porta con sé: serve a riportare le quote al
        // punto in cui il drone decolla davvero
        val terreno = elementi(doc.documentElement, "Data")
            .firstOrNull { it.getAttribute("name") == DATO_TERRENO }
            ?.let { dato -> elementi(dato, "value").firstOrNull()?.textContent }
            ?.let { TerrenoDelPiano.da(it) }
        return PianiImportati(percorsi, aree, terreno)
    }

    fun daGeoJson(nome: String, testo: String, camera: ProfiloCamera, sovrapposizioneAvanti: Double = 0.8,
                  altaRisoluzione: Boolean = false, quotaSeManca: Double = 50.0): PianiImportati {
        val radice = JSONObject(testo)
        val geometrie: List<Pair<JSONObject, JSONObject>> = when (radice.optString("type")) {
            "FeatureCollection" -> {
                val f = radice.optJSONArray("features") ?: JSONArray()
                (0 until f.length()).mapNotNull { i ->
                    val feat = f.optJSONObject(i) ?: return@mapNotNull null
                    val g = feat.optJSONObject("geometry") ?: return@mapNotNull null
                    g to (feat.optJSONObject("properties") ?: JSONObject())
                }
            }
            "Feature" -> listOfNotNull(radice.optJSONObject("geometry")?.let { it to (radice.optJSONObject("properties") ?: JSONObject()) })
            else -> listOf(radice to JSONObject())
        }
        val percorsi = mutableListOf<Percorso>()
        val aree = mutableListOf<List<PuntoVolo>>()
        geometrie.forEachIndexed { k, (g, prop) ->
            val nomeVoce = listOf("blocco", "name", "nome", "Name").firstNotNullOfOrNull { prop.optString(it).ifEmpty { null } }
                ?: "$nome ${k + 1}"
            val quotaProp = listOf("quota_m", "quota", "altitude", "height").firstNotNullOfOrNull { numero(prop, it) }
            val inclinazione = listOf("camera_gradi", "gimbal", "inclinazione", "pitch").firstNotNullOfOrNull { numero(prop, it) }
            val velocita = listOf("velocita_ms", "velocita", "speed").firstNotNullOfOrNull { numero(prop, it) }
            val scatti = listOf("scatti", "photos").firstNotNullOfOrNull { numero(prop, it) }?.roundToInt()
            val miraProp = prop.optJSONArray("mira")
            val mira = if (miraProp != null && miraProp.length() == 2) PuntoVolo(miraProp.getDouble(0), miraProp.getDouble(1)) else null
            fun linea(coordinate: JSONArray, suffisso: String) {
                val letti = leggiCoordinateJson(coordinate)
                if (letti.size < 2) return
                val quoteFile = letti.mapNotNull { it.second }.filter { it > 0.5 }
                val quota = quotaProp ?: (if (quoteFile.isEmpty()) quotaSeManca else quoteFile.sorted()[quoteFile.size / 2])
                percorsi += costruisci(nomeVoce + suffisso, letti.map { it.first }, quota, inclinazione, velocita, scatti,
                                       camera, sovrapposizioneAvanti, altaRisoluzione, mira)
            }
            when (g.optString("type")) {
                "LineString" -> g.optJSONArray("coordinates")?.let { linea(it, "") }
                "MultiLineString" -> g.optJSONArray("coordinates")?.let { parti ->
                    (0 until parti.length()).forEach { i -> parti.optJSONArray(i)?.let { linea(it, if (parti.length() > 1) " ${i + 1}" else "") } }
                }
                "Polygon" -> g.optJSONArray("coordinates")?.optJSONArray(0)?.let { anello ->
                    val punti = leggiCoordinateJson(anello).map { it.first }
                    if (punti.size >= 3) aree += senzaChiusura(punti)
                }
                "MultiPolygon" -> g.optJSONArray("coordinates")?.let { poligoni ->
                    (0 until poligoni.length()).forEach { i ->
                        poligoni.optJSONArray(i)?.optJSONArray(0)?.let { anello ->
                            val punti = leggiCoordinateJson(anello).map { it.first }
                            if (punti.size >= 3) aree += senzaChiusura(punti)
                        }
                    }
                }
            }
        }
        return PianiImportati(percorsi, aree)
    }

    // ---- pezzi comuni

    /** «mira 35.8277000,36.9588000» nella descrizione: dove guarda la camera. */
    internal fun mira(testo: String): PuntoVolo? {
        val m = Regex("mira\\s*(-?\\d+(?:\\.\\d+)?)\\s*,\\s*(-?\\d+(?:\\.\\d+)?)", RegexOption.IGNORE_CASE).find(testo) ?: return null
        return PuntoVolo(m.groupValues[1].toDouble(), m.groupValues[2].toDouble())
    }

    /** Una traccia chiusa è un anello, anche disegnato a mano con pochi vertici: si vola guardando
     *  il centro, o la mira se il file la porta. */
    /**
     * Le quote lette punto per punto valgono solo se ci sono tutte e cambiano davvero: un volo
     * piano non se le porta dietro, e una quota sola per tutti è già quella nominale.
     */
    fun quotePerPunto(quote: List<Double?>, punti: List<PuntoVolo>,
                      dichiarato: Boolean = false): List<Double>? {
        if (quote.size != punti.size || quote.any { it == null || it <= 0.5 }) return null
        val valori = quote.filterNotNull()
        // Col «dichiarato» (il file dice che il volo segue il terreno) si tengono anche se sono
        // tutte uguali: sopra una piana è proprio quello che deve venire, e senza questa riga
        // l'app diceva «quota fissa» su un piano che invece segue il terreno (campo, 2026-09-18).
        return if (dichiarato || (valori.max() - valori.min()) > 2.0) valori else null
    }

    private fun costruisci(nome: String, punti: List<PuntoVolo>, quota: Double, inclinazione: Double?,
                           velocita: Double?, scatti: Int?, camera: ProfiloCamera,
                           sovrapposizioneAvanti: Double, altaRisoluzione: Boolean, mira: PuntoVolo? = null,
                           quote: List<Double>? = null): Percorso {
        val chiuso = punti.size >= 4 && distanzaMetri(punti.first(), punti.last()) < 3.0
        // con una quota per punto la rotta non si semplifica: togliere un punto toglierebbe la sua quota
        val puliti = if (quote != null) punti else semplifica(punti, 1.0)
        // il centro dell'anello si calcola senza il punto di chiusura, che altrimenti pesa doppio
        val anello = if (chiuso) punti.dropLast(1) else punti
        return Percorso(
            nome = nome, punti = puliti, quota = quota, quote = quote, inclinazione = inclinazione ?: -90.0,
            velocita = velocita ?: 5.0,
            passoFoto = camera.improntaCortaMetri(quota) * (1 - sovrapposizioneAvanti),
            modoScatto = ModoScatto.INTERVALLO,
            poi = mira ?: if (chiuso) centroide(anello) else null,
            intervalloMinimo = camera.intervalloMinimo(altaRisoluzione),
            scattiDichiarati = scatti,
        )
    }

    private fun senzaChiusura(anello: List<PuntoVolo>): List<PuntoVolo> =
        if (anello.size > 3 && distanzaMetri(anello.first(), anello.last()) < 0.5) anello.dropLast(1) else anello

    private fun numero(prop: JSONObject, chiave: String): Double? =
        if (prop.has(chiave)) prop.optDouble(chiave).takeIf { !it.isNaN() } else null

    /** «quota 110 m» → 110; «camera -45gradi» → -45; con `prima` legge «648 scatti». */
    internal fun numeroDopo(testo: String, parola: String, prima: Boolean = false): Double? {
        val r = if (prima) Regex("(-?\\d+(?:[.,]\\d+)?)\\s*$parola", RegexOption.IGNORE_CASE)
                else Regex("$parola\\w*\\s*:?\\s*(-?\\d+(?:[.,]\\d+)?)", RegexOption.IGNORE_CASE)
        return r.find(testo)?.groupValues?.get(1)?.replace(',', '.')?.toDoubleOrNull()
    }

    /** «lon,lat[,quota] lon,lat[,quota] …» → punti con la quota se c'era. */
    internal fun leggiCoordinate(testo: String): List<Pair<PuntoVolo, Double?>> =
        testo.trim().split(Regex("\\s+")).mapNotNull { terna ->
            val c = terna.split(',')
            val lon = c.getOrNull(0)?.trim()?.toDoubleOrNull() ?: return@mapNotNull null
            val lat = c.getOrNull(1)?.trim()?.toDoubleOrNull() ?: return@mapNotNull null
            PuntoVolo(lat, lon) to c.getOrNull(2)?.trim()?.toDoubleOrNull()
        }

    private fun leggiCoordinateJson(coordinate: JSONArray): List<Pair<PuntoVolo, Double?>> =
        (0 until coordinate.length()).mapNotNull { i ->
            val c = coordinate.optJSONArray(i) ?: return@mapNotNull null
            if (c.length() < 2) return@mapNotNull null
            PuntoVolo(c.getDouble(1), c.getDouble(0)) to (if (c.length() > 2) c.optDouble(2).takeIf { !it.isNaN() } else null)
        }

    private fun analizza(testo: String): Document {
        val fabbrica = DocumentBuilderFactory.newInstance()
        fabbrica.isNamespaceAware = true
        runCatching { fabbrica.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
        runCatching { fabbrica.isExpandEntityReferences = false }
        return fabbrica.newDocumentBuilder().parse(ByteArrayInputStream(testo.toByteArray(Charsets.UTF_8)))
    }

    /** I discendenti con quel nome, qualunque sia il prefisso di namespace. */
    private fun elementi(radice: Element, nome: String): List<Element> {
        val lista = radice.getElementsByTagNameNS("*", nome)
        return (0 until lista.length).map { lista.item(it) as Element }
    }
}
