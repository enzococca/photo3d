package com.enzo.photo3d

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.MediaActionSound
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale

/**
 * La voce e i suoni del volo: chi pilota ha gli occhi sul drone, non sul telefono.
 *
 * Parla nella lingua del telefono (la stessa delle scritte) e fa il rumore dell'otturatore a ogni
 * scatto, quello di sistema, così si sente che la camera sta lavorando. Se il sintetizzatore non
 * c'è o la lingua manca, si tace e basta: niente deve mai fermare un volo.
 */
class Voce(private val contesto: Context) {
    private val prefs = contesto.getSharedPreferences("photo3d", Context.MODE_PRIVATE)
    private var tts: TextToSpeech? = null
    private var pronto = false
    private var otturatore: MediaActionSound? = null
    private var ultimoScatto = 0L

    var attiva: Boolean
        get() = prefs.getBoolean("voce.attiva", true)
        set(v) { prefs.edit().putBoolean("voce.attiva", v).apply() }

    fun avvia() {
        if (tts != null) return
        tts = runCatching {
            TextToSpeech(contesto) { esito ->
                if (esito != TextToSpeech.SUCCESS) return@TextToSpeech
                val motore = tts ?: return@TextToSpeech
                // la lingua del telefono; se non c'è la voce, si ripiega sull'inglese
                val scelta = motore.setLanguage(Locale.getDefault())
                if (scelta == TextToSpeech.LANG_MISSING_DATA || scelta == TextToSpeech.LANG_NOT_SUPPORTED) {
                    motore.setLanguage(Locale.ENGLISH)
                }
                runCatching {
                    motore.setAudioAttributes(AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                }
                motore.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(id: String?) {}
                    override fun onDone(id: String?) {}
                    @Deprecated("l'interfaccia vecchia lo vuole", ReplaceWith(""))
                    override fun onError(id: String?) {}
                })
                pronto = true
            }
        }.getOrNull()
        otturatore = runCatching { MediaActionSound().apply { load(MediaActionSound.SHUTTER_CLICK) } }.getOrNull()
    }

    /** Dice una frase. Le cose urgenti passano avanti alla coda, il resto si accoda. */
    fun parla(testo: String, urgente: Boolean = false) {
        if (!attiva || !pronto || testo.isBlank()) return
        val modo = if (urgente) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD
        runCatching { tts?.speak(testo, modo, null, "photo3d") }
    }

    /**
     * Il rumore dell'otturatore. Gli scatti fitti non si accavallano: al massimo uno ogni 300 ms,
     * altrimenti su una strisciata a intervallo corto diventerebbe un ronzio.
     */
    fun scatto() {
        if (!attiva) return
        val ora = System.currentTimeMillis()
        if (ora - ultimoScatto < 300) return
        ultimoScatto = ora
        val suono = otturatore
        if (suono != null) runCatching { suono.play(MediaActionSound.SHUTTER_CLICK) }
        else runCatching {
            val g = android.media.ToneGenerator(AudioManager.STREAM_NOTIFICATION, 70)
            g.startTone(android.media.ToneGenerator.TONE_PROP_BEEP, 80)
        }
    }

    fun chiudi() {
        runCatching { tts?.stop(); tts?.shutdown() }
        runCatching { otturatore?.release() }
        tts = null
        otturatore = null
        pronto = false
    }
}

/** Le parole di un annuncio, nella lingua del telefono; null se è solo un rumore (lo scatto). */
fun frase(contesto: Context, a: Annuncio): String? = when (a) {
    Annuncio.DecolloConCasa -> contesto.getString(R.string.voce_decollo_casa)
    Annuncio.DecolloSenzaCasa -> contesto.getString(R.string.voce_decollo_senza_casa)
    Annuncio.CasaRegistrata -> contesto.getString(R.string.voce_casa_registrata)
    Annuncio.Rientro -> contesto.getString(R.string.voce_rientro)
    Annuncio.Atterrato -> contesto.getString(R.string.voce_atterrato)
    is Annuncio.TrattaFinita -> contesto.getString(R.string.voce_tratta_finita, a.scatti)
    is Annuncio.Interrotta ->
        if (a.motivo.isNullOrBlank()) contesto.getString(R.string.voce_interrotta)
        else contesto.getString(R.string.voce_interrotta_motivo, a.motivo)
    is Annuncio.Batteria -> contesto.getString(R.string.voce_batteria, a.percento)
    is Annuncio.PochiSatelliti -> contesto.getString(R.string.voce_pochi_satelliti, a.quanti)
    Annuncio.PosizionePersa -> contesto.getString(R.string.voce_posizione_persa)
    is Annuncio.Problema -> contesto.getString(R.string.voce_problema, a.testo)
    is Annuncio.Scatti -> null
}

/** Quali annunci passano davanti alla coda: quelli che riguardano la sicurezza del volo. */
fun urgente(a: Annuncio): Boolean = a is Annuncio.Interrotta || a is Annuncio.PosizionePersa ||
    a is Annuncio.PochiSatelliti || a == Annuncio.DecolloSenzaCasa || (a is Annuncio.Batteria && a.percento <= 20)
