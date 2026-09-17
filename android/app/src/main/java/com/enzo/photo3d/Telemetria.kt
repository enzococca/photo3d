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
    return if (minima <= tolleranzaMetri) nuovo else raggiunto
}

/**
 * L'indice che manda l'SDK vale solo se è credibile: dentro la rotta, mai all'indietro e mai più
 * avanti di un salto ragionevole, a meno che il drone non sia davvero lì. Un salto in avanti preso
 * per buono manderebbe il contatore a fondo tratta e la ripresa ripartirebbe dall'ultimo punto.
 */
fun indiceDallSdk(indice: Int, raggiunto: Int, punti: List<PuntoVolo>, dove: PuntoVolo?,
                  saltoMassimo: Int = 5, tolleranzaMetri: Double = 60.0): Int {
    if (indice < 0 || indice > punti.lastIndex) return raggiunto
    if (indice <= raggiunto) return raggiunto
    if (indice <= raggiunto + saltoMassimo) return indice
    val li = dove != null && distanzaMetri(punti[indice], dove) <= tolleranzaMetri
    return if (li) indice else raggiunto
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
