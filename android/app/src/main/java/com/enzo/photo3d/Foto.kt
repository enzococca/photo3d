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
 * Tre regole, in ordine, imparate sul campo (18 settembre 2026):
 * 1. quelle già prese non si riprendono mai — l'archivio le rinomina, quindi le ricorda l'app;
 * 2. se si sa a che ora si è decollato, si prendono quelle scattate da lì in poi: sulla scheda ci
 *    sono anche i voli dei giorni prima, e per una tratta da 18 scatti ne arrivavano 103;
 * 3. se il filtro dell'ora non lascia niente — l'orologio della camera può essere sfasato — si
 *    prendono le ULTIME `scattiDelVolo` per numero di file, che è quanto ha contato la camera;
 *    e se non si sa nemmeno quello, si prende tutto: meglio qualche foto di troppo che nessuna.
 */
fun scegliFoto(tutte: List<FotoDrone>, daQuando: Long?, giaPresa: (FotoDrone) -> Boolean,
               margineMinuti: Int = 5, scattiDelVolo: Int = 0): SceltaFoto {
    val nuove = tutte.filterNot { giaPresa(it) }
    val giaPrese = tutte.size - nuove.size
    fun ripiego(): SceltaFoto {
        if (scattiDelVolo > 0 && nuove.size > scattiDelVolo) {
            val ultime = nuove.sortedBy { it.nome }.takeLast(scattiDelVolo)
            return SceltaFoto(ultime, giaPrese, nuove.size - ultime.size,
                              ultime.count { it.quando == null }, preseTutte = true)
        }
        return SceltaFoto(nuove, giaPrese, 0, nuove.count { it.quando == null }, preseTutte = true)
    }
    if (daQuando == null) {
        return if (nuove.isEmpty()) SceltaFoto(emptyList(), giaPrese, 0, 0) else ripiego()
    }
    val limite = daQuando - margineMinuti * 60_000L
    val conData = nuove.filter { it.quando != null }
    if (conData.isEmpty()) {
        return if (nuove.isEmpty()) SceltaFoto(emptyList(), giaPrese, 0, 0) else ripiego()
    }
    val tenute = nuove.filter { it.quando == null || it.quando >= limite }
    if (tenute.isEmpty()) return ripiego()
    return SceltaFoto(tenute, giaPrese, nuove.size - tenute.size, tenute.count { it.quando == null })
}


/**
 * In che ordine cercare le foto nel drone: prima la memoria su cui la camera sta salvando, poi l'altra.
 * Il Mini 4 Pro ha la microSD e due giga interni; senza scheda scrive dentro, e chi guarda solo la
 * scheda trova zero foto.
 */
fun memorieDaProvare(attuale: String?): List<String> =
    (listOfNotNull(attuale?.takeIf { it == "SDCARD" || it == "INTERNAL" }) + listOf("SDCARD", "INTERNAL")).distinct()
