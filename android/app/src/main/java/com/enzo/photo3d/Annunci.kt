package com.enzo.photo3d

/**
 * Che cosa vale la pena dire ad alta voce mentre il drone vola.
 *
 * Chi pilota guarda il drone, non lo schermo: il decollo, il punto di casa registrato o no, il
 * rientro, la batteria che scende e i guai vanno detti. Qui c'è solo la decisione — confrontando
 * com'era prima e com'è adesso — così si può provarla senza telefono; le parole e il suono li
 * mettono Voce.kt e la schermata.
 */
sealed interface Annuncio {
    /** Decollato, e il drone sa dove tornare. */
    data object DecolloConCasa : Annuncio
    /** Decollato senza punto di casa: il ritorno non saprebbe dove andare. */
    data object DecolloSenzaCasa : Annuncio
    /** Il punto di casa è arrivato dopo il decollo. */
    data object CasaRegistrata : Annuncio
    data object Rientro : Annuncio
    data object Atterrato : Annuncio
    data class TrattaFinita(val scatti: Int) : Annuncio
    data class Interrotta(val motivo: String?) : Annuncio
    data class Batteria(val percento: Int) : Annuncio
    data class PochiSatelliti(val quanti: Int) : Annuncio
    data object PosizionePersa : Annuncio
    data class Problema(val testo: String) : Annuncio
    /** Uno scatto: non si parla, si fa il rumore dell'otturatore. */
    data class Scatti(val quanti: Int) : Annuncio
}

/** Lo stato che conta per gli annunci, messo insieme da missione e telemetria. */
data class StatoVolo(
    val fase: FaseMissione = FaseMissione.NESSUNA,
    val raggiunto: Int = -1,
    val punti: Int = 0,
    val messaggio: String? = null,
    /** Vero se il messaggio racconta un guaio: «missione in corso» non va annunciato come problema. */
    val problema: Boolean = false,
    val inVolo: Boolean = false,
    val rientro: Boolean = false,
    val batteria: Int? = null,
    val satelliti: Int? = null,
    val conCasa: Boolean = false,
    val conPosizione: Boolean = false,
    /** Vero quando il drone scatta a ogni waypoint: allora ogni punto in più è uno scatto. */
    val scattoPerPunto: Boolean = false,
    /** Gli scatti contati dalla camera: quando ci sono, l'otturatore suona su questi. */
    val scattiFatti: Int = 0,
)

/**
 * È ora di tornare a casa da soli?
 *
 * Sotto la soglia il drone deve rientrare senza aspettare che qualcuno guardi lo schermo, ma non di
 * soprassalto: si annuncia e si lascia qualche secondo per annullare, perché a volte il pilota sta
 * già rientrando a mano o è a due passi dal punto di decollo.
 */
fun rientroAutomaticoDaAvviare(batteria: Int?, soglia: Int, inVolo: Boolean,
                               giaInRientro: Boolean, annullatoDallUtente: Boolean): Boolean {
    if (soglia <= 0 || !inVolo || giaInRientro || annullatoDallUtente) return false
    return batteria != null && batteria <= soglia
}

/** Quanti secondi di preavviso prima che il drone torni a casa da solo. */
const val SECONDI_PREAVVISO = 15

/** Le soglie di batteria da annunciare: sotto il 30% si dice ogni cinque punti percentuali. */
val SOGLIE_BATTERIA = listOf(50, 30, 25, 20, 15, 10, 5)

/** Sotto questi satelliti la posizione non è da fidarsi. */
const val SATELLITI_POCHI = 8

/**
 * Che cosa dire passando da `prima` a `dopo`. Niente stato nascosto: due fotografie, una lista di
 * annunci. Se `prima` è null è il primo giro e non si annuncia nulla, altrimenti all'apertura della
 * schermata partirebbe una filastrocca.
 */
fun annunci(prima: StatoVolo?, dopo: StatoVolo): List<Annuncio> {
    if (prima == null) return emptyList()
    val fuori = mutableListOf<Annuncio>()

    if (prima.fase != FaseMissione.IN_VOLO && dopo.fase == FaseMissione.IN_VOLO) {
        fuori += if (dopo.conCasa) Annuncio.DecolloConCasa else Annuncio.DecolloSenzaCasa
    }
    // il punto di casa arriva spesso qualche secondo dopo il decollo: quando arriva si dice
    if (dopo.fase == FaseMissione.IN_VOLO && !prima.conCasa && dopo.conCasa &&
        prima.fase == FaseMissione.IN_VOLO) {
        fuori += Annuncio.CasaRegistrata
    }
    if (!prima.rientro && dopo.rientro) fuori += Annuncio.Rientro
    if (prima.inVolo && !dopo.inVolo) fuori += Annuncio.Atterrato

    if (prima.fase != FaseMissione.FINITA && dopo.fase == FaseMissione.FINITA) {
        fuori += Annuncio.TrattaFinita(dopo.punti)
    }
    if (prima.fase != FaseMissione.INTERROTTA && dopo.fase == FaseMissione.INTERROTTA) {
        fuori += Annuncio.Interrotta(dopo.messaggio)
    } else if (dopo.problema && dopo.messaggio != null && dopo.messaggio != prima.messaggio &&
               dopo.fase == FaseMissione.IN_VOLO) {
        // solo i guai veri: al decollo «missione in corso» e «scatto avviato» facevano dire
        // «problema» quando non c'era nessun problema (prova sul campo del 2026-09-18)
        fuori += Annuncio.Problema(dopo.messaggio)
    }

    val vecchia = prima.batteria
    val nuova = dopo.batteria
    if (dopo.inVolo && vecchia != null && nuova != null && nuova < vecchia) {
        SOGLIE_BATTERIA.firstOrNull { it in nuova until vecchia }?.let { fuori += Annuncio.Batteria(it) }
    }
    if (dopo.inVolo && dopo.satelliti != null && dopo.satelliti < SATELLITI_POCHI &&
        (prima.satelliti == null || prima.satelliti >= SATELLITI_POCHI)) {
        fuori += Annuncio.PochiSatelliti(dopo.satelliti)
    }
    if (dopo.fase == FaseMissione.IN_VOLO && prima.conPosizione && !dopo.conPosizione) {
        fuori += Annuncio.PosizionePersa
    }

    // L'otturatore segue gli scatti veri, quando la camera li conta; se non li conta si torna ai
    // waypoint, che scattando per punto sono la stessa cosa.
    val nuoviScatti = dopo.scattiFatti - prima.scattiFatti
    if (nuoviScatti > 0) {
        fuori += Annuncio.Scatti(nuoviScatti)
    } else if (dopo.scattiFatti == 0 && dopo.scattoPerPunto && dopo.fase == FaseMissione.IN_VOLO &&
               dopo.raggiunto > prima.raggiunto) {
        fuori += Annuncio.Scatti(dopo.raggiunto - prima.raggiunto)
    }
    return fuori
}
