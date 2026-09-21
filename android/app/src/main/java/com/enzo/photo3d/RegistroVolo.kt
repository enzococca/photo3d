package com.enzo.photo3d

import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * La scatola nera del volo: un CSV per volo, con quel che il drone manda e quel che l'app decide.
 *
 * Senza, un difetto visto sul campo («il contatore resta a 1 di 7», «la quota non si vede») si può
 * solo indovinare dal codice: sul campo non c'è nessuno a guardare i registri di Android. Il file
 * parte con la missione, prende una riga di telemetria al secondo e una per ogni evento (avvio,
 * waypoint, scatto, comandi alla camera, errori dell'SDK), e viaggia verso il computer insieme alle
 * foto della sessione. Se ne tengono gli ultimi trenta.
 */
class RegistroVolo(private val radice: File) {
    private var file: File? = null
    private var inizio = 0L
    private var ultimaTelemetria = 0L

    val aperto: Boolean get() = file != null

    @Synchronized
    fun apri(idSessione: String?, piano: String, adesso: Long = System.currentTimeMillis()): File? = runCatching {
        val cartella = File(radice, idSessione ?: SENZA_SESSIONE).apply { mkdirs() }
        val f = File(cartella, "volo-" + SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date(adesso)) + ".csv")
        f.writeText(INTESTAZIONE + "\n")
        file = f; inizio = adesso; ultimaTelemetria = 0L
        sfoltisci()
        evento("avvio", piano, adesso)
        f
    }.getOrNull()

    /** Una cosa successa: si scrive subito. */
    @Synchronized
    fun evento(tipo: String, testo: String, adesso: Long = System.currentTimeMillis()) {
        scrivi(riga(adesso - inizio, tipo, testo = testo))
    }

    /** Lo stato del volo: al più una riga al secondo, o il file di un volo di venti minuti peserebbe megabyte. */
    @Synchronized
    fun telemetria(t: Telemetria, m: StatoMissione, scattiDaiFile: Int, scattiDallaScheda: Int,
                   adesso: Long = System.currentTimeMillis()) {
        if (file == null || adesso - ultimaTelemetria < 1000) return
        ultimaTelemetria = adesso
        scrivi(riga(adesso - inizio, "stato", m.fase.name, m.raggiunto, m.punti, m.scatti, scattiDaiFile, scattiDallaScheda,
                    t.quota, t.posizione, t.batteria, t.inVolo, t.rientro || m.rientroChiesto,
                    t.posizioneMs?.let { adesso - it }, testo = m.messaggio ?: ""))
    }

    @Synchronized
    fun chiudi(motivo: String) { if (file != null) { evento("fine", motivo); file = null } }

    private fun scrivi(riga: String) { runCatching { file?.appendText(riga + "\n") } }

    private fun sfoltisci() {
        val tutti = radice.walkTopDown().filter { it.isFile && it.name.startsWith("volo-") }.sortedByDescending { it.lastModified() }.toList()
        tutti.drop(DA_TENERE).forEach { it.delete() }
    }

    /** I registri di una sessione, dal più recente: si mandano al computer con le foto. */
    fun della(idSessione: String): List<File> =
        File(radice, idSessione).listFiles { f -> f.name.startsWith("volo-") && f.name.endsWith(".csv") }
            ?.sortedByDescending { it.lastModified() } ?: emptyList()

    /** L'ultimo registro scritto, di qualunque sessione: è quello che si condivide dopo un volo andato storto. */
    fun ultimo(): File? = radice.walkTopDown().filter { it.isFile && it.name.startsWith("volo-") }.maxByOrNull { it.lastModified() }

    companion object {
        const val SENZA_SESSIONE = "senza-sessione"
        const val DA_TENERE = 30
        const val INTESTAZIONE = "ms;tipo;fase;raggiunto;punti;scatti;scatti_file;scatti_scheda;quota;lat;lon;batteria;in_volo;rientro;eta_posizione_ms;testo"

        /** Una riga del registro. Niente Android dentro: si prova. Il testo non porta mai a capo né punti e virgola. */
        fun riga(ms: Long, tipo: String, fase: String? = null, raggiunto: Int? = null, punti: Int? = null, scatti: Int? = null,
                 scattiFile: Int? = null, scattiScheda: Int? = null, quota: Double? = null, posizione: PuntoVolo? = null,
                 batteria: Int? = null, inVolo: Boolean? = null, rientro: Boolean? = null, etaPosizioneMs: Long? = null,
                 testo: String = ""): String {
            fun n(x: Any?) = x?.toString() ?: ""
            return listOf(ms.toString(), tipo, n(fase), n(raggiunto), n(punti), n(scatti), n(scattiFile), n(scattiScheda),
                          quota?.let { String.format(Locale.US, "%.1f", it) } ?: "",
                          posizione?.let { String.format(Locale.US, "%.7f", it.lat) } ?: "",
                          posizione?.let { String.format(Locale.US, "%.7f", it.lon) } ?: "",
                          n(batteria), inVolo?.let { if (it) "1" else "0" } ?: "", rientro?.let { if (it) "1" else "0" } ?: "",
                          n(etaPosizioneMs), testo.replace(';', ',').replace('\n', ' ').replace('\r', ' ').take(240))
                .joinToString(";")
        }
    }
}
