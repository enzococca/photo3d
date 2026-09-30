package com.enzo.photo3d

import org.json.JSONObject
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.roundToInt

/** Più giù di così un punto speciale non scende: cinque metri dal suolo. */
const val DISTANZA_MINIMA_DAL_SUOLO = 5.0

/**
 * Il terreno attorno al sito, che il piano si porta dietro.
 *
 * Le quote di un volo che segue il terreno si contano da dove il drone decolla DAVVERO. Se il
 * pilota decolla altrove rispetto al punto previsto — e sul campo capita sempre: un muretto, il
 * sole negli occhi, un posto più comodo — tutte le quote vanno spostate di quanto il suolo è più
 * alto o più basso lì. Con questa griglia il telefono lo fa da solo e senza rete.
 */
data class TerrenoDelPiano(
    val sud: Double, val ovest: Double, val passoLat: Double, val passoLon: Double,
    val righe: Int, val colonne: Int, val quote: List<Double?>,
    /** La quota del suolo nel punto a cui sono riferite le quote del piano. */
    val suoloRiferimento: Double,
    val riferimento: PuntoVolo,
) {
    private fun nodo(r: Int, c: Int): Double? =
        if (r in 0 until righe && c in 0 until colonne) quote.getOrNull(r * colonne + c) else null

    /** La quota del suolo in quel punto, interpolata fra i quattro nodi vicini; null fuori dalla griglia. */
    fun suolo(p: PuntoVolo): Double? {
        val fr = (p.lat - sud) / passoLat
        val fc = (p.lon - ovest) / passoLon
        if (fr < 0 || fc < 0 || fr > righe - 1 || fc > colonne - 1) return null
        val r0 = floor(fr).toInt().coerceAtMost(righe - 2).coerceAtLeast(0)
        val c0 = floor(fc).toInt().coerceAtMost(colonne - 2).coerceAtLeast(0)
        val tr = fr - r0
        val tc = fc - c0
        val q00 = nodo(r0, c0); val q01 = nodo(r0, c0 + 1)
        val q10 = nodo(r0 + 1, c0); val q11 = nodo(r0 + 1, c0 + 1)
        val noti = listOfNotNull(q00, q01, q10, q11)
        if (noti.isEmpty()) return null
        if (noti.size < 4) return noti.average()              // un buco nel dato: si fa con quel che c'è
        return q00!! * (1 - tr) * (1 - tc) + q01!! * (1 - tr) * tc + q10!! * tr * (1 - tc) + q11!! * tr * tc
    }

    /** Il JSON con le chiavi del server (piano.json e KML): è lo stesso che [da] rilegge. */
    fun json(): JSONObject = JSONObject()
        .put("sud", sud).put("ovest", ovest).put("passoLat", passoLat).put("passoLon", passoLon)
        .put("righe", righe).put("colonne", colonne).put("passoM", Math.round(passoLat * METRI_PER_GRADO * 10) / 10.0)
        .put("quote", org.json.JSONArray().apply { quote.forEach { put(it ?: JSONObject.NULL) } })
        .put("suoloRiferimento", suoloRiferimento)
        .put("riferimento", org.json.JSONArray().put(riferimento.lat).put(riferimento.lon))

    companion object {
        /** Dal JSON che il server mette dentro il KML; null se manca qualcosa o non torna. */
        fun da(testo: String): TerrenoDelPiano? = runCatching {
            val j = JSONObject(testo)
            val righe = j.getInt("righe")
            val colonne = j.getInt("colonne")
            val a = j.getJSONArray("quote")
            if (righe < 2 || colonne < 2 || a.length() != righe * colonne) return null
            val quote = List(a.length()) { i -> if (a.isNull(i)) null else a.getDouble(i) }
            val rif = j.getJSONArray("riferimento")
            TerrenoDelPiano(j.getDouble("sud"), j.getDouble("ovest"), j.getDouble("passoLat"),
                            j.getDouble("passoLon"), righe, colonne, quote,
                            j.getDouble("suoloRiferimento"), PuntoVolo(rif.getDouble(0), rif.getDouble(1)))
        }.getOrNull()
    }
}

/**
 * Il punto da cui il drone conta le sue quote: dove è DECOLLATO, non dove si trova.
 *
 * A terra le due cose coincidono. In aria no: lo zero dell'altimetro resta quello del decollo finché
 * il drone non atterra, quindi se si ferma la missione a mezz'aria e la si riprende, le quote vanno
 * riferite alla «casa», non al punto in cui il drone sta sospeso. Usare la posizione attuale, su un
 * terreno mosso, sposterebbe le quote di decine di metri. Se in volo la casa non si conosce, meglio
 * nessuna correzione che una sbagliata.
 */
fun decolloVero(inVolo: Boolean, casa: PuntoVolo?, posizione: PuntoVolo?): PuntoVolo? =
    if (inVolo) casa else posizione

/** Che cosa è successo riportando le quote al punto di decollo vero: va detto al pilota. */
sealed interface CorrezioneDecollo {
    /** Il piano non segue il terreno: le quote sono uguali ovunque si decolli. */
    data object NonServe : CorrezioneDecollo
    /** Il piano non porta il terreno con sé (file vecchio, o importato da altri): non si può correggere. */
    data class SenzaTerreno(val distanzaMetri: Int?) : CorrezioneDecollo
    /** Non si sa dov'è il drone: le quote restano quelle del punto previsto. */
    data object SenzaPosizione : CorrezioneDecollo
    /** Si decolla fuori dall'area di cui si conoscono le quote. */
    data class FuoriArea(val distanzaMetri: Int) : CorrezioneDecollo
    /** Fatto: quote spostate di `scartoMetri` (positivo = alzate). */
    data class Fatta(val scartoMetri: Double, val distanzaMetri: Int) : CorrezioneDecollo
}

/**
 * Riporta le quote del percorso al punto in cui il drone sta per decollare.
 *
 * `scarto = suolo del riferimento − suolo qui`: se qui il terreno è 4 m più alto del punto previsto,
 * il drone parte già 4 m più su, quindi tutte le quote — che conta da sé — vanno abbassate di 4.
 * Mai sotto i dieci metri: volare più alti del voluto non fa danni, più bassi sì.
 */
fun riportaAlDecollo(p: Percorso, terreno: TerrenoDelPiano?, qui: PuntoVolo?): Pair<Percorso, CorrezioneDecollo> {
    val quote = p.quoteValide ?: return p to CorrezioneDecollo.NonServe
    // Un volo a quota fissa vale da qualunque decollo. Se ha quote per punto è per le discese dei
    // punti speciali: quelle contate DAL SUOLO («a 12 m dal suolo») si spostano col decollo;
    // quelle «sul decollo» le ha decise il pilota e restano, ma si controlla che da QUESTO decollo
    // non finiscano a meno di cinque metri dal suolo.
    if (p.quotePiane && p.sosteValide?.none { it?.bassa == true } != false) return p to CorrezioneDecollo.NonServe
    if (terreno == null) return p to CorrezioneDecollo.SenzaTerreno(null)
    if (qui == null) return p to CorrezioneDecollo.SenzaPosizione
    val distanza = distanzaMetri(qui, terreno.riferimento).roundToInt()
    val suoloQui = terreno.suolo(qui) ?: return p to CorrezioneDecollo.FuoriArea(distanza)
    val scarto = terreno.suoloRiferimento - suoloQui
    if (kotlin.math.abs(scarto) < 0.5) {
        // in un volo a quota fissa non c'era niente da confermare: dire «quote riportate» confonderebbe
        return p to (if (p.quotePiane) CorrezioneDecollo.NonServe else CorrezioneDecollo.Fatta(0.0, distanza))
    }
    val nuove = quote.mapIndexed { i, q ->
        val s = p.sosta(i)
        when {
            // volo piano, discesa «sul decollo»: la quota resta, ma mai a meno di cinque metri dal
            // suolo visto da QUI — decollando più in basso del previsto quel punto scende con noi
            p.quotePiane && s?.bassa == true && !s.dalSuolo ->
                max(q, terreno.suolo(p.punti[i])?.let { it - suoloQui + DISTANZA_MINIMA_DAL_SUOLO } ?: q)
            p.quotePiane && s?.dalSuolo != true -> q                 // volo piano: questa quota non dipende dal suolo
            s?.bassa == true -> (q + scarto).coerceAtLeast(5.0)      // una discesa voluta: fino a cinque metri
            else -> (q + scarto).coerceAtLeast(10.0)
        }
    }
    // in un volo piano il rilievo non si è mosso: si dice «fatta» solo se qualche quota è cambiata
    if (p.quotePiane && nuove == quote) return p to CorrezioneDecollo.NonServe
    return p.copy(quote = nuove) to CorrezioneDecollo.Fatta(scarto, distanza)
}


// ------------------------------------------------------------------ i parametri cambiati sul telefono

/** Che cosa è successo applicando quota e sovrapposizione del telefono a un blocco importato: va detto. */
sealed interface Regolazione {
    /** Volo a quota fissa e senza punti speciali: quota e passo sono quelli dei campi, senza altro da dire. */
    data object Libera : Regolazione
    /** Le quote che seguono il terreno sono state tutte alzate o abbassate di `delta` metri. */
    data class Spostate(val delta: Double) : Regolazione
    /** I punti sono cambiati (altro passo, altro modo): le quote sono state rifatte sul terreno del piano. */
    data class Rifatte(val punti: Int, val senzaSuolo: Int) : Regolazione
    /** Il blocco ha punti speciali: i suoi waypoint sono contati, quota e passo restano quelli del piano. */
    data object BloccataDaiPuntiSpeciali : Regolazione
}

/** La quota lungo la rotta originale nel punto più vicino a `p`: interpolata fra i due waypoint del tratto. */
internal fun quotaLungoLaRotta(base: Percorso, p: PuntoVolo): Double {
    val quote = base.quoteValide ?: return base.quota
    if (base.punti.size < 2) return quote.firstOrNull() ?: base.quota
    var migliore = Double.MAX_VALUE
    var quota = quote[0]
    for (i in 0 until base.punti.lastIndex) {
        val (t, d) = proietta(p, base.punti[i], base.punti[i + 1])
        if (d < migliore) { migliore = d; quota = quote[i] + (quote[i + 1] - quote[i]) * t.coerceIn(0.0, 1.0) }
    }
    return quota
}

/**
 * Il blocco importato coi parametri scelti sul telefono.
 *
 * Prima, se il piano seguiva il terreno, altezza e sovrapposizione dei campi venivano IGNORATE in
 * silenzio: «cambio i parametri e il risultato resta quello caricato dal server» (campo, 2026-09-21).
 * Era prudenza — le quote per punto valgono solo per QUEI punti — ma il telefono ha quel che serve
 * per fare le cose per bene: cambiando la quota, tutte le quote si spostano di altrettanto (la
 * distanza dal suolo cambia ovunque allo stesso modo); cambiando il passo i punti si rifanno, e ogni
 * punto nuovo prende la sua quota dal terreno che il piano si porta dietro (o, dove il terreno manca,
 * da quella della rotta originale lì accanto). Coi punti speciali invece non si tocca niente, e lo si dice.
 */
fun regolaImportato(base: Percorso, quota: Double, passo: Double, modo: ModoScatto,
                    terreno: TerrenoDelPiano?): Pair<Percorso, Regolazione> {
    if (base.sosteValide != null) return base.copy(modoScatto = modo) to Regolazione.BloccataDaiPuntiSpeciali
    val quote = base.quoteValide
    if (quote == null || !base.segueTerreno) {
        return base.copy(quota = quota, passoFoto = passo, modoScatto = modo,
                         punti = if (modo == ModoScatto.PER_PUNTO) densifica(base.punti, passo) else base.punti) to Regolazione.Libera
    }
    val delta = quota - base.quota
    // i punti si rifanno solo se il passo è davvero un altro: quelli del server hanno già il loro
    val tratti = (0 until base.punti.lastIndex).map { distanzaMetri(base.punti[it], base.punti[it + 1]) }.sorted()
    val passoDelPiano = tratti.getOrNull(tratti.size / 2) ?: passo
    val stessoPasso = modo != ModoScatto.PER_PUNTO || kotlin.math.abs(passo - passoDelPiano) <= passoDelPiano * 0.15
    if (stessoPasso) {
        val nuove = quote.map { (it + delta).coerceIn(10.0, 500.0) }
        return base.copy(quota = quota, passoFoto = passo, modoScatto = modo, quote = nuove) to
            (if (kotlin.math.abs(delta) < 0.5) Regolazione.Libera else Regolazione.Spostate(delta))
    }
    val punti = densifica(semplifica(base.punti, 1.0), passo)
    var senzaSuolo = 0
    val nuove = punti.map { p ->
        val suolo = terreno?.suolo(p)
        val q = if (suolo != null && terreno != null) quota + (suolo - terreno.suoloRiferimento)
                else { senzaSuolo++; quotaLungoLaRotta(base, p) + delta }
        q.coerceIn(10.0, 500.0)
    }
    return base.copy(quota = quota, passoFoto = passo, modoScatto = modo, punti = punti, quote = nuove,
                     scattiDichiarati = null) to Regolazione.Rifatte(punti.size, senzaSuolo)
}
