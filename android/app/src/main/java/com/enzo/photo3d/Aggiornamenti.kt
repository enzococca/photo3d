package com.enzo.photo3d

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * L'app si accorge da sola quando esce una versione nuova.
 *
 * Il sorgente sta in un repo privato, che l'app non potrebbe leggere senza portarsi dietro
 * un token; i pacchetti pronti stanno invece in un repo pubblico, che si interroga senza
 * credenziali. Da lì si scarica l'APK e si apre l'installatore di Android: l'ultimo sì lo
 * dà sempre l'utente, un'app non può installarsi da sola di nascosto.
 */
const val REPO_PACCHETTI = "enzococca/photo3d-releases"

/** Che cosa c'è di nuovo, se c'è. */
data class Aggiornamento(
    val versione: String,
    val note: String,
    val indirizzoApk: String,
    val byte: Long,
) {
    val megaByte: Int get() = (byte / 1_048_576).toInt()
}

/** A che punto è l'aggiornamento, per raccontarlo in una riga sola. */
sealed interface StatoAggiornamento {
    data object Fermo : StatoAggiornamento
    data class Disponibile(val quale: Aggiornamento) : StatoAggiornamento
    data class Scarico(val fatti: Long, val totali: Long) : StatoAggiornamento
    data class Pronto(val file: File, val quale: Aggiornamento) : StatoAggiornamento
    data class Errore(val messaggio: String) : StatoAggiornamento
}

class Aggiornatore(private val app: Application) {
    private val _stato = MutableStateFlow<StatoAggiornamento>(StatoAggiornamento.Fermo)
    val stato: StateFlow<StatoAggiornamento> = _stato

    private val cartella: File get() = File(app.cacheDir, "aggiornamenti").apply { mkdirs() }

    /** Chiede al repo pubblico qual è l'ultima versione e la confronta con questa. */
    suspend fun controlla() = withContext(Dispatchers.IO) {
        // se un aggiornamento è già stato trovato o scaricato non si ricomincia da capo
        if (_stato.value !is StatoAggiornamento.Fermo) return@withContext
        runCatching {
            val c = (URL("https://api.github.com/repos/$REPO_PACCHETTI/releases/latest")
                .openConnection() as HttpURLConnection).apply {
                connectTimeout = 8000
                readTimeout = 15000
                setRequestProperty("Accept", "application/vnd.github+json")
            }
            val testo = try {
                if (c.responseCode !in 200..299) return@withContext
                c.inputStream.bufferedReader().readText()
            } finally { c.disconnect() }

            val j = JSONObject(testo)
            val versione = j.optString("tag_name").removePrefix("v")
            if (versione.isBlank() || !piuRecente(versione, BuildConfig.VERSION_NAME)) return@withContext

            val apk = (0 until (j.optJSONArray("assets")?.length() ?: 0))
                .map { j.getJSONArray("assets").getJSONObject(it) }
                .firstOrNull { it.optString("name").endsWith(".apk") } ?: return@withContext

            _stato.value = StatoAggiornamento.Disponibile(Aggiornamento(
                versione = versione,
                note = j.optString("body").trim().lines().take(6).joinToString("\n"),
                indirizzoApk = apk.optString("browser_download_url"),
                byte = apk.optLong("size"),
            ))
        }
        // un controllo andato male non è una notizia: si riproverà alla prossima apertura
        Unit
    }

    /** Scarica l'APK nella cache, raccontando l'avanzamento. */
    suspend fun scarica(quale: Aggiornamento) = withContext(Dispatchers.IO) {
        val destinazione = File(cartella, "photo3d-${quale.versione}.apk")
        // già scaricato per intero da un tentativo precedente: si salta il download
        if (destinazione.length() == quale.byte && quale.byte > 0) {
            _stato.value = StatoAggiornamento.Pronto(destinazione, quale); return@withContext
        }
        cartella.listFiles()?.forEach { it.delete() }   // una versione alla volta: l'APK è grosso
        _stato.value = StatoAggiornamento.Scarico(0, quale.byte)
        val esito = runCatching {
            val c = (URL(quale.indirizzoApk).openConnection() as HttpURLConnection).apply {
                connectTimeout = 8000
                readTimeout = 60000
                instanceFollowRedirects = true
            }
            try {
                if (c.responseCode !in 200..299) error("HTTP ${c.responseCode}")
                val totali = if (quale.byte > 0) quale.byte else c.contentLengthLong
                var fatti = 0L
                var ultimoAvviso = 0L
                c.inputStream.use { entrata ->
                    destinazione.outputStream().use { uscita ->
                        val buffer = ByteArray(64 * 1024)
                        while (true) {
                            val letti = entrata.read(buffer)
                            if (letti < 0) break
                            uscita.write(buffer, 0, letti)
                            fatti += letti
                            // si aggiorna ogni mezzo mega: più spesso servirebbe solo a
                            // far ridisegnare la schermata di continuo
                            if (fatti - ultimoAvviso > 512 * 1024) {
                                ultimoAvviso = fatti
                                _stato.value = StatoAggiornamento.Scarico(fatti, totali)
                            }
                        }
                    }
                }
            } finally { c.disconnect() }
        }
        if (esito.isSuccess) {
            _stato.value = StatoAggiornamento.Pronto(destinazione, quale)
        } else {
            destinazione.delete()
            _stato.value = StatoAggiornamento.Errore(
                app.getString(R.string.aggiornamento_fallito,
                    esito.exceptionOrNull()?.message ?: app.getString(R.string.errore_sconosciuto)))
        }
    }

    /**
     * Apre l'installatore di Android sull'APK scaricato. Android chiede prima il permesso
     * di installare da questa app: senza, l'installatore non si apre proprio e si finisce
     * nella schermata delle impostazioni giusta.
     */
    fun installa(file: File): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            !app.packageManager.canRequestPackageInstalls()) {
            app.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${app.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return false
        }
        val uri = FileProvider.getUriForFile(app, "com.enzo.photo3d.files", file)
        app.startActivity(Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        })
        return true
    }

    fun dimentica() { _stato.value = StatoAggiornamento.Fermo }
}

/**
 * "1.10.0" viene dopo "1.9.0": il confronto è numero per numero, non alfabetico.
 * Un pezzo che non è un numero (le build di prova, "0.0.0") vale zero.
 */
fun piuRecente(candidata: String, installata: String): Boolean {
    fun pezzi(v: String) = v.split(".", "-").map { it.toIntOrNull() ?: 0 }
    val a = pezzi(candidata)
    val b = pezzi(installata)
    for (i in 0 until maxOf(a.size, b.size)) {
        val x = a.getOrElse(i) { 0 }
        val y = b.getOrElse(i) { 0 }
        if (x != y) return x > y
    }
    return false
}
