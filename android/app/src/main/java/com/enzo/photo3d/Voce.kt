package com.enzo.photo3d

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.MediaActionSound
import android.media.ToneGenerator
import android.speech.tts.TextToSpeech
import java.util.Locale

/** Come sta messa la voce: serve a dirlo sullo schermo, invece di lasciare l'utente nel dubbio. */
enum class StatoVoce { DA_AVVIARE, PRONTA, SENZA_MOTORE, LINGUA_MANCANTE, VOLUME_A_ZERO }

/**
 * La voce e i suoni del volo: chi pilota ha gli occhi sul drone, non sul telefono.
 *
 * Prova sul campo del 2026-09-17: l'otturatore si sentiva, la voce no. L'otturatore passa dai suoni
 * di sistema, la voce dal volume multimediale, che sul telefono può essere a zero: adesso lo si
 * controlla e lo si dice. E se il telefono non ha un sintetizzatore, invece di tacere si fanno dei
 * bip — due per un avviso, tre per una cosa urgente — così qualcosa si sente comunque.
 */
class Voce(private val contesto: Context) {
    private val prefs = contesto.getSharedPreferences("photo3d", Context.MODE_PRIVATE)
    private val audio = contesto.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
    private var tts: TextToSpeech? = null
    private var otturatore: MediaActionSound? = null
    private var ultimoScatto = 0L
    /** Come è andata l'accensione del sintetizzatore: la schermata la mostra. */
    var stato: StatoVoce = StatoVoce.DA_AVVIARE
        private set

    var attiva: Boolean
        get() = prefs.getBoolean("voce.attiva", true)
        set(v) { prefs.edit().putBoolean("voce.attiva", v).apply() }

    /** Il volume multimediale, da 0 a 1: a zero la voce non si sentirebbe comunque. */
    fun volumeVoce(): Float {
        val a = audio ?: return 1f
        val massimo = a.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
        return a.getStreamVolume(AudioManager.STREAM_MUSIC).toFloat() / massimo
    }

    fun avvia(quandoPronta: (StatoVoce) -> Unit = {}) {
        otturatore = otturatore ?: runCatching {
            MediaActionSound().apply { load(MediaActionSound.SHUTTER_CLICK) }
        }.getOrNull()
        if (tts != null) { quandoPronta(stato); return }
        tts = runCatching {
            TextToSpeech(contesto) { esito ->
                val motore = tts
                stato = when {
                    esito != TextToSpeech.SUCCESS || motore == null -> StatoVoce.SENZA_MOTORE
                    else -> {
                        val scelta = motore.setLanguage(Locale.getDefault())
                        val ripiego = if (scelta == TextToSpeech.LANG_MISSING_DATA ||
                                          scelta == TextToSpeech.LANG_NOT_SUPPORTED)
                            motore.setLanguage(Locale.ENGLISH) else scelta
                        if (ripiego == TextToSpeech.LANG_MISSING_DATA ||
                            ripiego == TextToSpeech.LANG_NOT_SUPPORTED) StatoVoce.LINGUA_MANCANTE
                        else {
                            // la voce esce dal volume multimediale: è quello che va alzato
                            runCatching {
                                motore.setAudioAttributes(AudioAttributes.Builder()
                                    .setUsage(AudioAttributes.USAGE_MEDIA)
                                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                            }
                            if (volumeVoce() <= 0f) StatoVoce.VOLUME_A_ZERO else StatoVoce.PRONTA
                        }
                    }
                }
                quandoPronta(stato)
            }
        }.getOrNull()
        if (tts == null) { stato = StatoVoce.SENZA_MOTORE; quandoPronta(stato) }
    }

    /** Vero se il sintetizzatore può parlare (il volume basso non gli impedisce di provarci). */
    private fun puoParlare(): Boolean = stato == StatoVoce.PRONTA || stato == StatoVoce.VOLUME_A_ZERO

    /**
     * Dice una frase. Le cose urgenti passano avanti alla coda. Senza sintetizzatore si fa un bip:
     * meno preciso, ma si sente, ed è sempre meglio del silenzio.
     */
    fun parla(testo: String, urgente: Boolean = false) {
        if (!attiva || testo.isBlank()) return
        if (stato == StatoVoce.VOLUME_A_ZERO && volumeVoce() > 0f) stato = StatoVoce.PRONTA
        if (!puoParlare()) { bip(if (urgente) 3 else 2); return }
        val modo = if (urgente) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD
        val esito = runCatching { tts?.speak(testo, modo, null, "photo3d") }.getOrNull()
        if (esito == null || esito == TextToSpeech.ERROR) bip(if (urgente) 3 else 2)
    }

    /**
     * Due o tre bip: il ripiego quando il telefono non sa parlare. Su un filo a parte, perché la
     * pausa fra un bip e l'altro bloccherebbe lo schermo proprio mentre il drone vola.
     */
    fun bip(quanti: Int) {
        Thread {
            runCatching {
                val g = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80)
                repeat(quanti) {
                    g.startTone(ToneGenerator.TONE_PROP_BEEP, 120)
                    Thread.sleep(160)
                }
                g.release()
            }
        }.start()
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
        if (suono != null) runCatching { suono.play(MediaActionSound.SHUTTER_CLICK) } else bip(1)
    }

    fun chiudi() {
        runCatching { tts?.stop(); tts?.shutdown() }
        runCatching { otturatore?.release() }
        tts = null
        otturatore = null
        stato = StatoVoce.DA_AVVIARE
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

/** Che cosa scrivere accanto alla spunta «voce e suoni», perché non resti un mistero se non parla. */
fun spiegaVoce(contesto: Context, stato: StatoVoce): String = contesto.getString(when (stato) {
    StatoVoce.PRONTA -> R.string.voce_stato_pronta
    StatoVoce.DA_AVVIARE -> R.string.voce_stato_avvio
    StatoVoce.SENZA_MOTORE -> R.string.voce_stato_senza_motore
    StatoVoce.LINGUA_MANCANTE -> R.string.voce_stato_lingua
    StatoVoce.VOLUME_A_ZERO -> R.string.voce_stato_volume
})
