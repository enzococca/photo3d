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
