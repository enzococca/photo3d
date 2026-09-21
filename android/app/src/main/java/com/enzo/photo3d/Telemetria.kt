package com.enzo.photo3d

import java.util.Locale
import kotlin.math.sqrt

/** I numeri del volo che servono con gli occhi sul video: letti dall'SDK DJI in diretta.
 *  Null finché il drone non li manda (a terra, o prima dell'aggancio). */
data class Telemetria(
    val batteria: Int? = null,          // %
    val quota: Double? = null,          // m sopra il punto di decollo
    val velocita: Double? = null,       // m/s orizzontale
    val distanza: Double? = null,       // m dal punto di decollo
    val satelliti: Int? = null,
    val tempoVolo: Int? = null,         // s
    val inVolo: Boolean = false,
    val rientro: Boolean = false,       // ritorno al punto di decollo in corso
    val posizione: PuntoVolo? = null,   // dove sta adesso: la mappa lo insegue
    /** Quando è arrivata l'ultima posizione (orologio di sistema): serve a dire se è viva o vecchia. */
    val posizioneMs: Long? = null,
    /** Il punto di casa registrato dal drone: senza, il ritorno a casa non sa dove andare. */
    val casa: PuntoVolo? = null,
)

/**
 * Il waypoint raggiunto, dedotto dalla posizione del drone.
 *
 * Si avanza SOLO sui punti successivi, e di pochi alla volta. Cercare il punto più vicino su tutta
 * la rotta sembrava più furbo, ma su un anello — dove l'ultimo punto sta a due passi dal primo — al
 * decollo il più vicino è l'ultimo: il contatore partiva già a «26 di 26» (prova sul campo del
 * 2026-09-17), e la ripresa sarebbe ripartita dalla fine invece che da dove si era rimasti.
 */
fun indiceRaggiunto(punti: List<PuntoVolo>, dove: PuntoVolo, raggiunto: Int,
                    tolleranzaMetri: Double = 25.0, finestra: Int = 4): Int {
    if (punti.isEmpty()) return raggiunto
    val da = maxOf(raggiunto + 1, 0)
    val a = minOf(punti.lastIndex, raggiunto + finestra)
    if (da > a) return raggiunto
    // il più VICINO dentro la finestra, non il più avanti: su una rotta fitta, dove più punti
    // stanno dentro la tolleranza, prendere l'ultimo farebbe correre il conteggio davanti al drone
    var nuovo = raggiunto
    var minima = Double.MAX_VALUE
    for (i in da..a) {
        val d = distanzaMetri(punti[i], dove)
        if (d < minima) { minima = d; nuovo = i }
    }
    return if (minima <= tolleranzaDelPunto(punti, nuovo, tolleranzaMetri)) nuovo else raggiunto
}

/**
 * Quanto vicino bisogna passare a un waypoint per dirlo raggiunto. Venticinque metri vanno bene fra le
 * svolte di una griglia, ma scattando per punto i waypoint stanno a otto-dieci metri: con venticinque
 * il contatore correva tre punti avanti al drone. Qui è poco più di metà della distanza dal vicino, mai
 * meno di quattro metri (il GPS, e un aggiornamento al secondo a cinque metri al secondo).
 */
fun tolleranzaDelPunto(punti: List<PuntoVolo>, i: Int, massima: Double = 25.0): Double {
    if (i !in punti.indices) return massima
    val vicini = listOfNotNull(punti.getOrNull(i - 1), punti.getOrNull(i + 1)).map { distanzaMetri(it, punti[i]) }
    val piuVicino = vicini.minOrNull() ?: return massima
    return (piuVicino * 0.6).coerceIn(4.0, massima)
}

/**
 * Il PRIMO waypoint è raggiunto solo se il drone è anche alla sua quota. Decollando a due passi
 * dall'inizio della rotta la posizione lo dava per raggiunto da terra, e lo scatto a tempo partiva
 * «da subito», in salita, invece che sul primo punto.
 */
fun primoPuntoInQuota(quotaDrone: Double?, quotaDelPunto: Double): Boolean {
    if (quotaDrone == null) return true                     // la quota non arriva: ci si fida della posizione
    return kotlin.math.abs(quotaDrone - quotaDelPunto) <= maxOf(4.0, quotaDelPunto * 0.15)
}

/**
 * L'indice che manda l'SDK, reso credibile: dentro la rotta, mai all'indietro e **mai più avanti di
 * un salto alla volta**, che è quello che conta.
 *
 * Serve solo quando la posizione del drone non arriva: finché arriva comanda quella, che non
 * sbaglia. Prova sul campo del 2026-09-17: su una tratta di 10 waypoint il contatore partiva da
 * 10 di 10 perché l'SDK annunciava subito l'ultimo indice. Restare indietro non fa danni; saltare
 * a fondo tratta sì, perché poi la ripresa ripartirebbe dalla fine.
 */
fun indiceDallSdk(indice: Int, raggiunto: Int, punti: List<PuntoVolo>, saltoMassimo: Int = 5): Int {
    if (indice < 0 || punti.isEmpty()) return raggiunto
    val dentro = indice.coerceAtMost(punti.lastIndex)
    if (dentro <= raggiunto) return raggiunto
    return minOf(dentro, raggiunto + saltoMassimo)
}

/**
 * Il tratto che il drone sta volando è una virata fra due strisciate?
 *
 * In una griglia i waypoint stanno agli estremi delle strisciate: i tratti lunghi sono le
 * strisciate, quelli corti il raccordo per passare alla successiva. Scattando a tempo, lì la
 * camera continua a fotografare il nulla: spegnerla fa risparmiare scatti e batteria.
 * Se i tratti sono tutti uguali (un anello, un percorso a mano) non si spegne niente.
 */
fun segmentoDiVirata(punti: List<PuntoVolo>, da: Int, quota: Double = 0.6, soste: List<Sosta?>? = null): Boolean {
    if (da < 0 || da >= punti.lastIndex || punti.size < 4) return false
    // I tratti di un punto speciale sono lunghi un metro: non sono virate (lì la camera deve
    // lavorare) e non devono nemmeno entrare nella mediana, o tutta la griglia sembrerebbe «lunga».
    fun speciale(i: Int) = soste?.getOrNull(i) != null || soste?.getOrNull(i + 1) != null
    if (speciale(da)) return false
    val lunghezze = (0 until punti.lastIndex).map { distanzaMetri(punti[it], punti[it + 1]) }
    val ordinate = lunghezze.filterIndexed { i, _ -> !speciale(i) }.sorted()
    if (ordinate.isEmpty()) return false
    val mediana = ordinate[ordinate.size / 2]
    if (mediana <= 1.0) return false
    return lunghezze[da] < mediana * quota
}

/**
 * La camera deve scattare a tempo, adesso? Tutta la decisione in un posto, e senza Android dentro,
 * così si può provare.
 *
 * Questa funzione viene interrogata a ogni aggiornamento di telemetria, quindi dice anche quando
 * NON scattare: basta dimenticare un caso e la camera si riaccende da sola un attimo dopo essere
 * stata spenta. È quello che succedeva al rientro — «continua a scattare anche tornando a casa» —
 * a missione finita e dopo un Ferma.
 */
fun deveScattare(fase: FaseMissione, inRientro: Boolean, raggiunto: Int, punti: List<PuntoVolo>,
                 saltaVirate: Boolean, soste: List<Sosta?>? = null): Boolean {
    if (fase != FaseMissione.IN_VOLO) return false        // non si vola la rotta: niente foto
    if (inRientro) return false                           // tornando a casa si fotografa il nulla
    if (raggiunto < 0) return false                       // non è ancora arrivato al primo punto
    if (raggiunto >= punti.lastIndex) return false        // la rotta è finita
    if (saltaVirate && segmentoDiVirata(punti, raggiunto, soste = soste)) return false
    return true
}

/** Velocità orizzontale dalle due componenti sul piano. */
fun velocitaOrizzontale(x: Double?, y: Double?): Double? =
    if (x == null || y == null) null else sqrt(x * x + y * y)

/** «2:05» per 125 secondi; «—» se il dato non c'è. */
fun tempoVolo(secondi: Int?): String =
    secondi?.takeIf { it >= 0 }?.let { String.format(Locale.ROOT, "%d:%02d", it / 60, it % 60) } ?: "—"

/** Lo stato del ritorno a casa dell'SDK (FCGoHomeState): fermo solo in IDLE, COMPLETED o UNKNOWN. */
fun rientroInCorso(stato: String?): Boolean =
    stato != null && stato !in setOf("IDLE", "COMPLETED", "UNKNOWN")


/**
 * Gli scatti fatti in volo, contati in due modi e presi dal più alto.
 *
 * La camera annuncia ogni file nuovo (`KeyNewlyGeneratedMediaFile`): è il conto giusto, uno scatto un
 * evento. I posti rimasti sulla scheda invece sono una stima che la camera aggiorna quando vuole: in
 * campo il contatore restava a «1» per tutto il volo (2026-09-21). Si tengono tutti e due, perché su
 * qualche drone l'annuncio dei file potrebbe non arrivare.
 */
class ContaScatti {
    /** Gli scatti contati dagli annunci della camera. */
    var daiFile = 0
        private set
    private var postiAllAvvio: Int? = null
    private var postiAdesso: Int? = null

    fun avvia(postiSullaScheda: Int?) { daiFile = 0; postiAllAvvio = postiSullaScheda; postiAdesso = postiSullaScheda }

    /** Un file nuovo sulla scheda: conta se è una foto (il RAW accanto al JPEG no, i video no). */
    fun fileNuovo(tipo: String?) { if (tipo == null || tipo.uppercase() in FOTO) daiFile++ }

    fun posti(restano: Int?) { if (restano != null && restano >= 0) { postiAdesso = restano; if (postiAllAvvio == null) postiAllAvvio = restano } }

    val dallaScheda: Int get() = ((postiAllAvvio ?: 0) - (postiAdesso ?: postiAllAvvio ?: 0)).coerceAtLeast(0)
    /**
     * Se la camera annuncia i file valgono quelli: nel volo del 2026-09-21 erano 31, come le foto
     * arrivate al computer, mentre i posti sulla scheda ne davano 44 (è una stima in byte, non un conto).
     * I posti sulla scheda restano il ripiego per i droni che i file non li annunciano.
     */
    val fatti: Int get() = if (daiFile > 0) daiFile else dallaScheda

    private companion object { val FOTO = setOf("JPEG", "PANORAMA", "UNKNOWN") }
}
