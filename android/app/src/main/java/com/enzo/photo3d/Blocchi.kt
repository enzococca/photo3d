package com.enzo.photo3d

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * I blocchi di un piano disegnato sul telefono: una griglia, un anello, un percorso punto per
 * punto. Sono gli stessi del pianificatore del computer, con le stesse chiavi nel JSON: un piano
 * disegnato qui si salva sul server e si riapre là, e le sue quote le rifà il server se servono.
 */
enum class TipoBlocco(val chiave: String) {
    GRIGLIA("griglia"), ANELLO("anello"), PERCORSO("percorso");

    companion object {
        fun da(chiave: String?): TipoBlocco = values().firstOrNull { it.chiave == chiave } ?: GRIGLIA
    }
}

/** Sotto i 10 m e sopra i 500 m dal decollo non si vola: gli stessi limiti del server. */
const val QUOTA_MINIMA_VOLO = 10.0
const val TETTO_SUL_DECOLLO = 500.0
/** Un anello si vola come sul computer: 36 vertici, da nord in senso orario. */
const val VERTICI_ANELLO = 36

data class Blocco(
    val tipo: TipoBlocco,
    val nome: String,
    /** Griglia: l'area disegnata; vuota = il quadrato di [latoMetri] attorno al centro del piano. */
    val area: List<PuntoVolo> = emptyList(),
    val latoMetri: Double = 60.0,
    /** Direzione delle strisciate della griglia, in gradi: 0 = nord-sud. */
    val orientamento: Double = 0.0,
    /** Anello: il centro (null = quello del piano) e il raggio in metri. */
    val centro: PuntoVolo? = null,
    val raggio: Double = 30.0,
    /** Percorso: i punti toccati in ordine; chiuso torna al primo; versoCentro guarda il centro. */
    val punti: List<PuntoVolo> = emptyList(),
    val chiuso: Boolean = false,
    val versoCentro: Boolean = false,
    /** Metri sopra il decollo (o sopra il suolo, se segue il terreno). */
    val quota: Double = 40.0,
    /** Sovrapposizioni in percento, come nei campi della schermata. */
    val avanti: Double = 80.0,
    val lato: Double = 65.0,
    val velocita: Double = 5.0,
    val inclinazione: Double = -90.0,
    /** Le quote per punto seguono il suolo: servono le quote del terreno, scaricate dal telefono. */
    val segueTerreno: Boolean = false,
    val attivo: Boolean = true,
) {
    /** Il centro che comanda questo blocco: il suo, o quello del piano. */
    fun centroDi(centroPiano: PuntoVolo?): PuntoVolo? = centro ?: centroPiano

    /** C'è abbastanza da calcolare un volo? Griglia e anello vogliono un centro, il percorso due punti. */
    fun pronto(centroPiano: PuntoVolo?): Boolean = when (tipo) {
        TipoBlocco.GRIGLIA -> area.size >= 3 || centroPiano != null
        TipoBlocco.ANELLO -> centroDi(centroPiano) != null
        TipoBlocco.PERCORSO -> punti.size >= 2
    }

    /** La griglia del telefono con i parametri di questo blocco (per l'area e i pallini degli scatti). */
    fun griglia(centroPiano: PuntoVolo?, camera: ProfiloCamera): PianoVolo? {
        if (tipo != TipoBlocco.GRIGLIA) return null
        val c = if (area.size >= 3) centroide(area) else centroPiano ?: return null
        return PianoVolo(nome = nome, centro = c, latoMetri = latoMetri, altezzaMetri = quota,
                         sovrapposizioneAvanti = avanti / 100, sovrapposizioneLato = lato / 100,
                         velocita = velocita, camera = camera, orientamentoGradi = orientamento,
                         inclinazioneGradi = inclinazione, poligono = if (area.size >= 3) area else emptyList())
    }

    /** Il bordo da disegnare sulla mappa: solo la griglia ne ha uno. */
    fun perimetro(centroPiano: PuntoVolo?, camera: ProfiloCamera): List<PuntoVolo> =
        griglia(centroPiano, camera)?.perimetro() ?: emptyList()

    /** Il percorso da volare, con le quote sul terreno se il blocco le vuole e il terreno c'è. */
    fun percorso(centroPiano: PuntoVolo?, camera: ProfiloCamera, modo: ModoScatto, alta: Boolean,
                 terreno: TerrenoDelPiano?): Percorso? {
        if (!pronto(centroPiano)) return null
        val passo = camera.improntaCortaMetri(quota) * (1 - avanti / 100)
        val minimo = camera.intervalloMinimo(alta)
        val base = when (tipo) {
            TipoBlocco.GRIGLIA -> griglia(centroPiano, camera)!!.percorso(modo, minimo)
            TipoBlocco.ANELLO -> {
                val c = centroDi(centroPiano)!!
                val vertici = anello(c, raggio, VERTICI_ANELLO)
                Percorso(nome = nome, punti = if (modo == ModoScatto.PER_PUNTO) densifica(vertici, passo) else vertici,
                         quota = quota, inclinazione = inclinazione, velocita = velocita, passoFoto = passo,
                         modoScatto = modo, poi = c, intervalloMinimo = minimo)
            }
            TipoBlocco.PERCORSO -> {
                val chiusi = if (chiuso && punti.size >= 3 && distanzaMetri(punti.first(), punti.last()) > 0.5)
                                 punti + punti.first() else punti
                Percorso(nome = nome, punti = if (modo == ModoScatto.PER_PUNTO) densifica(chiusi, passo) else chiusi,
                         quota = quota, inclinazione = inclinazione, velocita = velocita, passoFoto = passo,
                         modoScatto = modo, poi = if (versoCentro) centroide(punti) else null, intervalloMinimo = minimo)
            }
        }
        if (!segueTerreno || terreno == null) return base
        return base.copy(quote = quoteSulTerreno(base.punti, quota, terreno))
    }

    /** Il blocco come lo scrive il pianificatore del computer. */
    fun json(centroPiano: PuntoVolo?, camera: ProfiloCamera, modo: ModoScatto, alta: Boolean,
             terreno: TerrenoDelPiano?): JSONObject {
        val j = JSONObject()
        j.put("tipo", tipo.chiave).put("nome", nome).put("attivo", attivo)
        j.put("quota", quota).put("avanti", avanti).put("lato", lato).put("velocita", velocita)
        j.put("inclinazione", inclinazione).put("modo", if (modo == ModoScatto.PER_PUNTO) "per_punto" else "intervallo")
        j.put("seguiTerreno", segueTerreno)
        when (tipo) {
            TipoBlocco.GRIGLIA -> {
                // il server vuole sempre l'area: il quadrato attorno al centro si scrive per esteso
                j.put("area", coordinate(perimetro(centroPiano, camera)))
                j.put("orientamento", orientamento).put("latoMetri", latoMetri)
            }
            TipoBlocco.ANELLO -> {
                centroDi(centroPiano)?.let { j.put("centro", JSONArray().put(it.lat).put(it.lon)) }
                j.put("raggio", raggio).put("vertici", VERTICI_ANELLO)
            }
            TipoBlocco.PERCORSO -> {
                j.put("punti", coordinate(punti)).put("chiuso", chiuso).put("versoCentro", versoCentro)
            }
        }
        if (segueTerreno && terreno != null) {
            percorso(centroPiano, camera, modo, alta, terreno)?.quoteValide?.let { q ->
                j.put("quote", JSONArray().apply { q.forEach { put(it) } })
            }
        }
        return j
    }

    companion object {
        fun da(j: JSONObject): Blocco {
            val tipo = TipoBlocco.da(j.optString("tipo", "griglia"))
            val centro = j.optJSONArray("centro")?.takeIf { it.length() >= 2 }?.let { PuntoVolo(it.getDouble(0), it.getDouble(1)) }
            return Blocco(
                tipo = tipo, nome = j.optString("nome", tipo.chiave),
                area = punti(j.optJSONArray("area")), latoMetri = j.optDouble("latoMetri", 60.0),
                orientamento = j.optDouble("orientamento", 0.0),
                centro = centro, raggio = j.optDouble("raggio", 30.0),
                punti = punti(j.optJSONArray("punti")), chiuso = j.optBoolean("chiuso", false),
                versoCentro = j.optBoolean("versoCentro", false),
                quota = j.optDouble("quota", 40.0), avanti = j.optDouble("avanti", 80.0), lato = j.optDouble("lato", 65.0),
                velocita = j.optDouble("velocita", 5.0), inclinazione = j.optDouble("inclinazione", -90.0),
                segueTerreno = j.optBoolean("seguiTerreno", false), attivo = j.optBoolean("attivo", true),
            )
        }

        private fun punti(a: JSONArray?): List<PuntoVolo> {
            a ?: return emptyList()
            return (0 until a.length()).mapNotNull { i ->
                a.optJSONArray(i)?.takeIf { it.length() >= 2 }?.let { PuntoVolo(it.getDouble(0), it.getDouble(1)) }
            }
        }

        private fun coordinate(p: List<PuntoVolo>): JSONArray =
            JSONArray().apply { p.forEach { put(JSONArray().put(it.lat).put(it.lon)) } }
    }
}

/** Un giro attorno al centro, chiuso sul primo punto: da nord, in senso orario, come sul computer. */
fun anello(centro: PuntoVolo, raggioMetri: Double, vertici: Int = VERTICI_ANELLO): List<PuntoVolo> {
    val kLon = metriPerGradoLon(centro.lat)
    val punti = (0 until vertici).map { k ->
        val a = 2 * PI * k / vertici
        PuntoVolo(centro.lat + raggioMetri * cos(a) / METRI_PER_GRADO, centro.lon + raggioMetri * sin(a) / kLon)
    }
    return punti + punti.first()
}

/**
 * La quota di ogni punto perché il drone resti a [agl] metri dal suolo: alla distanza voluta si
 * somma quanto il terreno sale (o scende) rispetto al punto di riferimento. Dove il suolo non si
 * conosce si resta ad [agl]; comunque dentro i limiti.
 */
fun quoteSulTerreno(punti: List<PuntoVolo>, agl: Double, terreno: TerrenoDelPiano): List<Double> =
    punti.map { p ->
        val suolo = terreno.suolo(p) ?: return@map agl
        ((agl + (suolo - terreno.suoloRiferimento)).coerceIn(QUOTA_MINIMA_VOLO, TETTO_SUL_DECOLLO) * 10).roundToInt() / 10.0
    }

/** Il nome del prossimo blocco di quel tipo: «Anello 2» se un anello c'è già. */
fun nomeNuovoBlocco(tipo: TipoBlocco, esistenti: List<Blocco>, etichetta: String): String =
    "$etichetta ${esistenti.count { it.tipo == tipo } + 1}"

/** Come il server chiama questa camera; «altro» per quelle che non conosce. */
fun ProfiloCamera.idServer(): String = when (this) {
    ProfiloCamera.MINI4PRO -> "mini4pro"
    ProfiloCamera.MINI3 -> "mini3"
    ProfiloCamera.MAVIC3E -> "mavic3e"
    ProfiloCamera.MAVIC3T -> "mavic3t"
    ProfiloCamera.M30 -> "m30"
    ProfiloCamera.M4E -> "m4e"
    ProfiloCamera.M300P1 -> "m300p1"
    ProfiloCamera.ANAFI -> "anafi"
    ProfiloCamera.ANAFI_AI -> "anafi_ai"
    ProfiloCamera.MINI5PRO -> "mini5pro"
    ProfiloCamera.AIR3 -> "air3"
    ProfiloCamera.AIR3S -> "air3s"
    ProfiloCamera.MAVIC3 -> "mavic3"
    ProfiloCamera.MAVIC4PRO -> "mavic4pro"
    else -> "altro"
}

fun cameraDaIdServer(id: String?): ProfiloCamera =
    ProfiloCamera.TUTTI.firstOrNull { it.idServer() == id } ?: ProfiloCamera.MINI4PRO

/**
 * Il piano disegnato sul telefono: i blocchi e quel che vale per tutti (camera, modo di scatto,
 * batteria). Si scrive nel formato del pianificatore del computer, così «Salva sul computer»
 * lo mette fra i piani del server e la pagina web lo riapre com'è.
 */
data class PianoDisegnato(
    val nome: String,
    val camera: ProfiloCamera,
    val alta: Boolean,
    val minutiBatteria: Double,
    val modo: ModoScatto,
    val blocchi: List<Blocco>,
    /** Il centro del piano: quello della griglia senza area e degli anelli senza centro proprio. */
    val centro: PuntoVolo?,
    /** Le quote del suolo scaricate dal telefono, se un blocco segue il terreno: viaggiano col piano. */
    val terreno: TerrenoDelPiano? = null,
) {
    fun json(): JSONObject {
        val j = JSONObject()
        j.put("nome", nome).put("camera", camera.idServer()).put("alta", alta)
        j.put("minutiBatteria", minutiBatteria).put("origine", "telefono")
        centro?.let { j.put("centro", JSONArray().put(it.lat).put(it.lon)) }
        j.put("blocchi", JSONArray().apply { blocchi.forEach { put(it.json(centro, camera, modo, alta, terreno)) } })
        terreno?.let { t ->
            // la griglia del suolo e il punto a cui le quote sono riferite, con le chiavi del server:
            // così il computer non rifà quote che il telefono ha già, e il volo le riporta al decollo vero
            j.put("terreno", t.json())
            j.put("decollo", JSONArray().put(t.riferimento.lat).put(t.riferimento.lon))
            j.put("puntoDecollo", JSONArray().put(t.riferimento.lat).put(t.riferimento.lon))
            j.put("seguiTerreno", blocchi.any { it.segueTerreno })
        }
        return j
    }

    companion object {
        fun da(j: JSONObject): PianoDisegnato {
            val blocchi = j.optJSONArray("blocchi")?.let { a -> (0 until a.length()).mapNotNull { i -> a.optJSONObject(i)?.let { Blocco.da(it) } } }
                ?: emptyList()
            val modo = if (j.optJSONArray("blocchi")?.optJSONObject(0)?.optString("modo") == "per_punto")
                           ModoScatto.PER_PUNTO else ModoScatto.INTERVALLO
            return PianoDisegnato(
                nome = j.optString("nome", "piano"), camera = cameraDaIdServer(j.optString("camera", null)),
                alta = j.optBoolean("alta", false), minutiBatteria = j.optDouble("minutiBatteria", 18.0),
                modo = modo, blocchi = blocchi,
                centro = j.optJSONArray("centro")?.takeIf { it.length() >= 2 }?.let { PuntoVolo(it.getDouble(0), it.getDouble(1)) },
                terreno = j.optJSONObject("terreno")?.let { TerrenoDelPiano.da(it.toString()) },
            )
        }

        fun daTesto(testo: String): PianoDisegnato? = runCatching { da(JSONObject(testo)) }.getOrNull()
    }
}
