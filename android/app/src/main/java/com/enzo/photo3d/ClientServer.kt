package com.enzo.photo3d

import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Un HTTP non-2xx dal server: porta il codice e il testo di `detail`, così chi chiama
 *  può distinguere (es. 409 = motore open non installato) senza analizzare stringhe. */
class ServerException(val codice: Int, val dettaglio: String) : IOException("HTTP $codice: $dettaglio")

/** Un piano di volo salvato sul server, come lo elenca GET /api/piani. */
data class PianoServer(val id: String, val nome: String, val blocchi: Int, val scatti: Int, val minuti: Double)

/** Parla col server photo3d (stessa API dell'app iOS). Tutte le chiamate sono bloccanti:
 *  vanno eseguite fuori dal main thread (Dispatchers.IO). */
class ClientServer(host: String, porta: Int, private val token: String? = null) {
    // host può essere l'URL completo del tunnel HTTPS
    private val base = if (host.contains("://")) host.trimEnd('/') else "http://$host:$porta"

    private fun apri(metodo: String, percorso: String, tipo: String? = null): HttpURLConnection {
        val c = URL(base + percorso).openConnection() as HttpURLConnection
        c.requestMethod = metodo
        c.connectTimeout = 8000
        c.readTimeout = 120000
        tipo?.let { c.setRequestProperty("Content-Type", it) }
        token?.takeIf { it.isNotBlank() }?.let { c.setRequestProperty("Authorization", "Bearer $it") }
        return c
    }

    private fun esegui(c: HttpURLConnection, corpo: ByteArray? = null): String {
        try {
            if (corpo != null) {
                c.doOutput = true
                c.outputStream.use { it.write(corpo) }
            }
            val codice = c.responseCode
            val testo = (if (codice in 200..299) c.inputStream else c.errorStream)
                ?.bufferedReader()?.readText() ?: ""
            if (codice !in 200..299) throw ServerException(codice, dettaglio(testo))
            return testo
        } finally {
            c.disconnect()
        }
    }

    private fun dettaglio(corpo: String): String =
        runCatching { JSONObject(corpo).opt("detail")?.toString() }.getOrNull() ?: corpo.take(160)

    fun salute(): JSONObject = JSONObject(esegui(apri("GET", "/api/health")))

    fun creaSessione(s: Sessione, dispositivo: String) {
        val corpo = JSONObject().apply {
            put("id", s.id); put("name", s.nome); put("createdAt", s.creata)
            put("preset", s.preset); put("device", dispositivo)
            put("useMasks", s.useMasks); put("engine", s.engine)
            if (s.objectPointX != null && s.objectPointY != null) {
                put("objectPoint", JSONObject().put("x", s.objectPointX!!).put("y", s.objectPointY!!))
                s.objectPhoto?.let { put("objectPhoto", it) }
            }
        }
        esegui(apri("POST", "/api/sessions", "application/json"), corpo.toString().toByteArray())
    }

    fun inviaFoto(idSessione: String, nome: String, dati: ByteArray) {
        esegui(apri("PUT", "/api/sessions/$idSessione/photos/$nome", "image/jpeg"), dati)
    }

    /**
     * La foto va sul server a flusso, senza passare per la memoria: le foto del drone pesano
     * decine di MB e HttpURLConnection, senza una lunghezza dichiarata, se le tiene tutte in RAM
     * prima di spedire — con l'avanzamento fermo a zero e il rischio di restare senza memoria.
     * `avanzamento` viene chiamata mentre i byte partono, così si vede che sta succedendo.
     */
    fun inviaFoto(idSessione: String, nome: String, file: File, avanzamento: ((Long, Long) -> Unit)? = null) {
        val c = apri("PUT", "/api/sessions/$idSessione/photos/$nome", "image/jpeg")
        val quanto = file.length()
        c.setFixedLengthStreamingMode(quanto)
        c.doOutput = true
        try {
            file.inputStream().use { dentro ->
                c.outputStream.use { fuori ->
                    val pezzo = ByteArray(64 * 1024)
                    var fatti = 0L
                    while (true) {
                        val n = dentro.read(pezzo)
                        if (n <= 0) break
                        fuori.write(pezzo, 0, n)
                        fatti += n
                        avanzamento?.invoke(fatti, quanto)
                    }
                }
            }
            val codice = c.responseCode
            val testo = (if (codice in 200..299) c.inputStream else c.errorStream)
                ?.bufferedReader()?.use { it.readText() } ?: ""
            if (codice !in 200..299) throw ServerException(codice, dettaglio(testo))
            // NIENTE disconnect() quando va bene: letta tutta la risposta, la connessione torna nel
            // serbatoio e la foto dopo la riusa. Chiuderla a ogni foto voleva dire rifare ogni volta la
            // stretta di mano (cifrata, dal tunnel) e la partenza lenta del TCP: nell'invio del
            // 2026-09-21 il 39% del tempo era tempo morto fra una foto e l'altra.
        } catch (e: Exception) {
            c.disconnect()
            throw e
        }
    }

    /** Le foto che il server ha già di questa sessione, col loro peso: vuoto se la sessione non c'è. */
    fun fotoSulServer(idSessione: String): Map<String, Long> = runCatching {
        val foto = JSONObject(esegui(apri("GET", "/api/sessions/$idSessione"))).optJSONObject("photos") ?: return emptyMap()
        foto.keys().asSequence().associateWith { foto.optLong(it, -1L) }
    }.getOrDefault(emptyMap())

    fun chiudi(idSessione: String, attese: Int) {
        val corpo = JSONObject().put("expectedPhotoCount", attese)
        esegui(apri("POST", "/api/sessions/$idSessione/finish", "application/json"),
               corpo.toString().toByteArray())
    }

    fun stato(idSessione: String): StatoServer =
        StatoServer.da(JSONObject(esegui(apri("GET", "/api/sessions/$idSessione"))))

    /** Avvia l'installazione di un motore sul server, «open» o «ppg» (202, con lo stato iniziale). */
    fun installaMotore(motore: String = "open"): JSONObject {
        val corpo = JSONObject().put("soloScarica", false)
        return JSONObject(esegui(apri("POST", "/api/engines/$motore/install", "application/json"),
            corpo.toString().toByteArray()))
    }

    /** Avanzamento dell'installazione in corso: {stato, messaggio, percentuale, righe}. */
    fun statoInstallazione(motore: String = "open"): JSONObject =
        JSONObject(esegui(apri("GET", "/api/engines/$motore/install")))

    /** I piani di volo salvati sul server dal pianificatore: id, nome, blocchi, scatti. */
    fun piani(): List<PianoServer> {
        val lista = org.json.JSONArray(esegui(apri("GET", "/api/piani")))
        return (0 until lista.length()).map { i ->
            val j = lista.getJSONObject(i)
            PianoServer(j.getString("id"), j.optString("nome", j.getString("id")), j.optInt("blocchi", 0),
                        j.optInt("scatti", 0), j.optDouble("minuti", 0.0))
        }
    }

    /** Un registro di volo (la scatola nera in CSV) nella cartella della sessione sul computer. */
    fun inviaRegistro(idSessione: String, nome: String, dati: ByteArray) {
        esegui(apri("PUT", "/api/sessions/$idSessione/registri/$nome", "text/csv"), dati)
    }

    /** Tutte le sessioni che il server conosce, da qualunque dispositivo: la risposta grezza. */
    fun sessioni(): org.json.JSONArray = org.json.JSONArray(esegui(apri("GET", "/api/sessions")))

    /** Un piano disegnato sul telefono va fra quelli del server, nel formato del pianificatore: torna l'id. */
    fun salvaPiano(piano: JSONObject): String {
        val nome = piano.optString("nome", "piano")
        val risposta = esegui(apri("PUT", "/api/piani/${java.net.URLEncoder.encode(nome, "UTF-8")}", "application/json"),
                              piano.toString().toByteArray())
        return JSONObject(risposta).optString("id", nome)
    }

    /** Toglie dal server un piano salvato. */
    fun eliminaPiano(id: String) {
        esegui(apri("DELETE", "/api/piani/${java.net.URLEncoder.encode(id, "UTF-8")}"))
    }

    /** Il KML del piano, che l'app legge come un file importato. */
    fun pianoKml(id: String): ByteArray {
        val c = apri("GET", "/api/piani/${java.net.URLEncoder.encode(id, "UTF-8")}/piano.kml")
        try {
            if (c.responseCode !in 200..299) throw ServerException(c.responseCode, "piano non trovato")
            return c.inputStream.use { it.readBytes() }
        } finally { c.disconnect() }
    }

    /** Scarica la nuvola di punti colorata (PLY) in un file locale e lo restituisce. */
    fun scaricaNuvola(idSessione: String, destinazione: File): File {
        val c = apri("GET", "/api/sessions/$idSessione/pointcloud.ply")
        try {
            if (c.responseCode !in 200..299) throw IOException("HTTP ${c.responseCode}")
            destinazione.parentFile?.mkdirs()
            c.inputStream.use { ingresso ->
                destinazione.outputStream().use { uscita -> ingresso.copyTo(uscita) }
            }
            return destinazione
        } finally { c.disconnect() }
    }

    /** Scarica l'export (obj+mtl+texture) in un file locale e lo restituisce. */
    fun scaricaExport(idSessione: String, destinazione: File): File {
        val c = apri("GET", "/api/sessions/$idSessione/export.zip")
        try {
            if (c.responseCode !in 200..299) throw IOException("HTTP ${c.responseCode}")
            destinazione.parentFile?.mkdirs()
            c.inputStream.use { ingresso ->
                destinazione.outputStream().use { uscita -> ingresso.copyTo(uscita) }
            }
            return destinazione
        } finally {
            c.disconnect()
        }
    }
}
