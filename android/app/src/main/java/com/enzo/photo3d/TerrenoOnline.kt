package com.enzo.photo3d

import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.tan

/**
 * Le quote del terreno scaricate dal telefono, per i piani disegnati qui.
 *
 * Sono le stesse tegole «terrarium» dei dati aperti su AWS (Copernicus/SRTM, circa 30 m) che usa
 * il server: gratuite, senza chiavi, e ogni pixel porta la quota nei suoi colori. Serve la rete
 * mentre si pianifica; poi la griglia resta col piano e il volo non ha più bisogno di niente.
 * Senza rete non si inventa nulla: si dice che le quote non ci sono e il piano vola a quota fissa.
 */

/** Sotto questa quota non c'è terra emersa: è il «dato mancante» del formato (pixel nero = -32768). */
const val QUOTA_MINIMA_VALIDA = -500.0

/** Una tegola decodificata: i pixel ARGB, riga per riga. */
class Tegola(val pixel: IntArray, val lato: Int) {
    fun quota(px: Int, py: Int): Double? {
        val c = pixel.getOrNull(py * lato + px) ?: return null
        val r = (c shr 16) and 255
        val g = (c shr 8) and 255
        val b = c and 255
        val q = r * 256 + g + b / 256.0 - 32768.0
        return if (q > QUOTA_MINIMA_VALIDA) q else null
    }

    /** Una tegola tutta nera è un buco nel dato, non un terreno a -32768 m. */
    val vuota: Boolean get() = pixel.all { (it and 0xFFFFFF) == 0 }
}

object TerrenoOnline {
    const val TEGOLE = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/%d/%d/%d.png"
    /** ~16 m per pixel alle nostre latitudini: più fitto del dato (30 m). */
    const val ZOOM = 13
    /** Il dato ha buchi (su Tell Tuqan la tegola 14 è vuota): si riprova con altri tagli. */
    val ZOOM_DI_RIPIEGO = listOf(13, 15, 12, 11, 10)
    /** La griglia che il piano si porta dietro: come la scrive il server nel KML. */
    const val PASSO_GRIGLIA_M = 20.0
    const val MARGINE_GRIGLIA_M = 150.0
    const val NODI_MASSIMI = 6000

    /** Chi consegna le tegole: la rete (con la cache su disco) in produzione, un finto nei test. */
    class Sorgente(private val scarica: (z: Int, x: Int, y: Int) -> Tegola?) {
        private val viste = HashMap<Triple<Int, Int, Int>, Tegola?>()
        var scaricate = 0
            private set

        fun tegola(z: Int, x: Int, y: Int): Tegola? {
            val chiave = Triple(z, x, y)
            // anche il «non c'è» si ricorda: getOrPut rifarebbe la richiesta a ogni tegola vuota
            if (chiave in viste) return viste[chiave]
            scaricate++
            return scarica(z, x, y)?.takeIf { !it.vuota }.also { viste[chiave] = it }
        }

        /** La quota sul livello del mare in quel punto, o null se il dato non c'è a nessuno zoom. */
        fun quota(lat: Double, lon: Double): Double? {
            for (z in ZOOM_DI_RIPIEGO) quotaAZoom(lat, lon, z)?.let { return it }
            return null
        }

        private fun quotaAZoom(lat: Double, lon: Double, z: Int): Double? {
            val (px, py) = pixelDelMondo(lat, lon, z)
            val t = tegola(z, floor(px / 256).toInt().mod(1 shl z), floor(py / 256).toInt()) ?: return null
            return t.quota(px.toInt().mod(256), py.toInt().mod(256))
        }
    }

    /** Il pixel del mondo (a quello zoom) sotto un punto: le tegole sono 256 pixel di lato. */
    fun pixelDelMondo(lat: Double, lon: Double, z: Int): Pair<Double, Double> {
        val n = (1 shl z) * 256.0
        val x = (lon + 180.0) / 360.0 * n
        val rad = lat.coerceIn(-85.0, 85.0) * PI / 180.0
        val y = (1.0 - ln(tan(rad) + 1 / cos(rad)) / PI) / 2.0 * n
        return x to y
    }

    /**
     * La griglia del suolo attorno ai punti del piano, riferita a [riferimento] (dove si conta di
     * decollare): 150 m di margine, maglia di 20 m (più larga se i nodi sarebbero troppi). Null se
     * più di metà delle quote manca, o manca quella del riferimento.
     */
    fun griglia(punti: List<PuntoVolo>, riferimento: PuntoVolo, sorgente: Sorgente): TerrenoDelPiano? {
        val tutti = punti + riferimento
        val lat0 = tutti.map { it.lat }.average()
        val mLat = METRI_PER_GRADO
        val mLon = metriPerGradoLon(lat0)
        val sud = tutti.minOf { it.lat } - MARGINE_GRIGLIA_M / mLat
        val nord = tutti.maxOf { it.lat } + MARGINE_GRIGLIA_M / mLat
        val ovest = tutti.minOf { it.lon } - MARGINE_GRIGLIA_M / mLon
        val est = tutti.maxOf { it.lon } + MARGINE_GRIGLIA_M / mLon
        var passo = PASSO_GRIGLIA_M
        var righe: Int
        var colonne: Int
        while (true) {
            righe = ((nord - sud) * mLat / passo).toInt() + 2
            colonne = ((est - ovest) * mLon / passo).toInt() + 2
            if (righe * colonne <= NODI_MASSIMI) break
            passo *= 1.25
        }
        val passoLat = passo / mLat
        val passoLon = passo / mLon
        val suoloRiferimento = sorgente.quota(riferimento.lat, riferimento.lon) ?: return null
        val quote = ArrayList<Double?>(righe * colonne)
        var note = 0
        for (r in 0 until righe) for (c in 0 until colonne) {
            val q = sorgente.quota(sud + r * passoLat, ovest + c * passoLon)
            if (q != null) note++
            quote += q?.let { Math.round(it * 10) / 10.0 }
        }
        if (note < quote.size * 0.5) return null
        return TerrenoDelPiano(sud, ovest, passoLat, passoLon, righe, colonne, quote,
                               suoloRiferimento = Math.round(suoloRiferimento * 10) / 10.0, riferimento = riferimento)
    }

    /** Le tegole dalla rete, tenute su disco: la stessa area non si riscarica. Solo fuori dal main thread. */
    fun sorgenteDallaRete(cartellaCache: File): Sorgente = Sorgente { z, x, y ->
        cartellaCache.mkdirs()
        val file = File(cartellaCache, "$z-$x-$y.png")
        val byte = if (file.isFile) file.readBytes() else runCatching {
            val c = URL(String.format(TEGOLE, z, x, y)).openConnection() as HttpURLConnection
            c.connectTimeout = 15000; c.readTimeout = 20000
            c.setRequestProperty("User-Agent", "Photo3D/1.0")
            try {
                if (c.responseCode !in 200..299) null
                else c.inputStream.use { it.readBytes() }.also { file.writeBytes(it) }
            } finally { c.disconnect() }
        }.getOrNull() ?: return@Sorgente null
        val bitmap = android.graphics.BitmapFactory.decodeByteArray(byte, 0, byte.size) ?: return@Sorgente null
        val lato = bitmap.width
        val pixel = IntArray(lato * bitmap.height)
        bitmap.getPixels(pixel, 0, lato, 0, 0, lato, bitmap.height)
        bitmap.recycle()
        Tegola(pixel, lato)
    }
}
