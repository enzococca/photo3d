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
)

/**
 * Il waypoint raggiunto, dedotto dalla posizione del drone: l'indice del punto più vicino, mai
 * indietro rispetto a quello già raggiunto. Serve perché l'indice che manda l'SDK non arriva
 * sempre (prova sul campo del 2026-09-16: il contatore restava a «Punto 0 di N», e senza punto
 * raggiunto non si poteva nemmeno riprendere il volo).
 */
fun indiceRaggiunto(punti: List<PuntoVolo>, dove: PuntoVolo, minimo: Int, tolleranzaMetri: Double = 40.0): Int {
    if (punti.isEmpty()) return minimo
    var migliore = minimo
    var distanzaMigliore = Double.MAX_VALUE
    for (i in maxOf(minimo, 0) until punti.size) {
        val d = distanzaMetri(punti[i], dove)
        if (d < distanzaMigliore) { distanzaMigliore = d; migliore = i }
    }
    return if (distanzaMigliore <= tolleranzaMetri) maxOf(migliore, minimo) else minimo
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
