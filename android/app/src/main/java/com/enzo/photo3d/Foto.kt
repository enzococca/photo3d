package com.enzo.photo3d

import java.util.Calendar
import java.util.TimeZone

/**
 * Le foto sulla scheda del drone, ridotte a quel che serve per decidere se scaricarle.
 * Tenere fuori l'SDK permette di provare la scelta senza telefono.
 */
data class FotoDrone(val nome: String, val byte: Long, val quando: Long?)

/**
 * Data e ora di uno scatto in millisecondi. Il drone le dà separate (anno, mese, giorno…) e sul
 * suo fuso: si prende l'orologio locale, che è quello con cui l'operatore ragiona.
 */
fun quandoInMillisecondi(anno: Int?, mese: Int?, giorno: Int?, ora: Int?, minuto: Int?, secondo: Int?): Long? {
    if (anno == null || mese == null || giorno == null) return null
    if (anno < 2000 || mese !in 1..12 || giorno !in 1..31) return null
    val c = Calendar.getInstance(TimeZone.getDefault())
    c.clear()
    c.set(anno, mese - 1, giorno, ora ?: 0, minuto ?: 0, secondo ?: 0)
    return c.timeInMillis
}

/** Quante foto restano fuori e perché: la schermata lo dice, invece di far contare all'utente. */
data class SceltaFoto(val daPrendere: List<FotoDrone>, val giaPrese: Int, val piuVecchie: Int,
                      val senzaData: Int, val preseTutte: Boolean = false)

/**
 * Quali foto scaricare davvero.
 *
 * Sulla scheda ci sono anche i voli dei giorni prima: la prova sul campo del 2026-09-18 ne ha
 * scaricate 103 per una tratta da 18 scatti. Con `daQuando` (l'ora del decollo) si prendono solo
 * quelle del volo appena fatto, arretrando di qualche minuto per sicurezza. Le foto già su disco
 * si saltano sempre. Se nessuna foto porta la data — certe camere non la danno — non si butta via
 * niente: si scaricano tutte e lo si dice.
 */
fun scegliFoto(tutte: List<FotoDrone>, daQuando: Long?, giaPresa: (FotoDrone) -> Boolean,
               margineMinuti: Int = 5): SceltaFoto {
    val nuove = tutte.filterNot { giaPresa(it) }
    val giaPrese = tutte.size - nuove.size
    if (daQuando == null) return SceltaFoto(nuove, giaPrese, 0, nuove.count { it.quando == null })
    val limite = daQuando - margineMinuti * 60_000L
    val conData = nuove.filter { it.quando != null }
    if (conData.isEmpty()) return SceltaFoto(nuove, giaPrese, 0, nuove.size)
    val tenute = nuove.filter { it.quando == null || it.quando >= limite }
    // Se il filtro non lascerebbe NIENTE mentre sulla scheda ci sono foto nuove, quasi certamente
    // l'orologio della camera è sfasato: meglio scaricarle tutte che tornare a casa a mani vuote.
    if (tenute.isEmpty()) return SceltaFoto(nuove, giaPrese, 0, nuove.count { it.quando == null }, preseTutte = true)
    return SceltaFoto(tenute, giaPrese, nuove.size - tenute.size, tenute.count { it.quando == null })
}
