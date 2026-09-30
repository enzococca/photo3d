package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Le quote dalle tegole terrarium, decodificate sul telefono come le decodifica il server. */
class TerrenoOnlineTest {
    private fun pixel(q: Double): Int {
        val v = q + 32768.0
        val r = (v / 256).toInt(); val g = (v % 256).toInt(); val b = ((v - Math.floor(v)) * 256).toInt()
        return (255 shl 24) or (r shl 16) or (g shl 8) or b
    }

    /** Un mondo dove la quota vale 300 m più il numero della riga della tegola: cresce verso sud. */
    private fun mondo(zoomVuoti: Set<Int> = emptySet()) = TerrenoOnline.Sorgente { z, _, _ ->
        if (z in zoomVuoti) Tegola(IntArray(256 * 256) { 255 shl 24 }, 256)     // tutta nera: un buco
        else Tegola(IntArray(256 * 256) { i -> pixel(300.0 + i / 256) }, 256)
    }

    @Test
    fun `la quota si legge dai colori del pixel`() {
        val t = Tegola(intArrayOf(pixel(412.5), pixel(-32768.0), pixel(-10.25)), 3)
        assertEquals(412.5, t.quota(0, 0)!!, 0.01)
        assertNull(t.quota(1, 0))                       // il nero è «manca», non -32768 m
        assertEquals(-10.25, t.quota(2, 0)!!, 0.01)
        assertNull(t.quota(7, 0))                       // fuori dalla tegola
    }

    @Test
    fun `il pixel del mondo e quello di sempre`() {
        val (x, y) = TerrenoOnline.pixelDelMondo(0.0, 0.0, 1)
        assertEquals(256.0, x, 1e-9); assertEquals(256.0, y, 1e-9)
        val (x2, _) = TerrenoOnline.pixelDelMondo(35.8277, 36.9588, 13)
        assertEquals((36.9588 + 180) / 360 * 8192 * 256, x2, 1e-6)
    }

    @Test
    fun `una tegola vuota fa provare gli altri zoom, e si scarica una volta sola`() {
        val s = mondo(zoomVuoti = setOf(13))
        val q = s.quota(35.8277, 36.9588)
        assertNotNull(q)
        assertTrue(q!! >= 300.0)
        val prima = s.scaricate
        s.quota(35.8277, 36.9589)               // stesso punto del mondo, stesse tegole
        assertEquals(prima, s.scaricate)
        assertNull(mondo(zoomVuoti = TerrenoOnline.ZOOM_DI_RIPIEGO.toSet()).quota(35.8277, 36.9588))
    }

    @Test
    fun `la griglia attorno al piano ha margine, maglia e riferimento come quella del server`() {
        val s = mondo()
        val rif = PuntoVolo(35.8277, 36.9588)
        val punti = listOf(rif, PuntoVolo(35.8287, 36.9598))            // ~110 × 90 m
        val g = TerrenoOnline.griglia(punti, rif, s)!!
        // 150 m di margine per lato più l'area: circa 410 m a nord-sud, a passi di 20 m
        assertTrue(g.righe in 20..24)
        assertTrue(g.colonne in 18..24)
        assertEquals(20.0, g.passoLat * METRI_PER_GRADO, 0.01)
        assertTrue(g.sud < rif.lat - 140.0 / METRI_PER_GRADO)
        assertEquals(g.righe * g.colonne, g.quote.size)
        assertTrue(g.quote.all { it != null })
        assertEquals(rif, g.riferimento)
        assertEquals(s.quota(rif.lat, rif.lon)!!, g.suoloRiferimento, 0.1)
        assertNotNull(g.suolo(rif))
    }

    @Test
    fun `senza quote la griglia non si inventa`() {
        val rif = PuntoVolo(35.8277, 36.9588)
        assertNull(TerrenoOnline.griglia(listOf(rif), rif, mondo(zoomVuoti = TerrenoOnline.ZOOM_DI_RIPIEGO.toSet())))
    }

    @Test
    fun `un area enorme allarga la maglia invece di fare troppi nodi`() {
        val rif = PuntoVolo(35.80, 36.95)
        val g = TerrenoOnline.griglia(listOf(rif, PuntoVolo(35.83, 36.99)), rif, mondo())!!   // ~3,3 × 3,6 km
        assertTrue(g.righe * g.colonne <= TerrenoOnline.NODI_MASSIMI)
        assertTrue(g.passoLat * METRI_PER_GRADO > 20.0)
    }

    @Test
    fun `le tegole della zona coprono il centro e sono poche`() {
        val centro = PuntoVolo(35.8277, 36.9588)
        val z13 = TerrenoOnline.tegoleDellaZona(centro, 5000.0, 13)
        val (px, py) = TerrenoOnline.pixelDelMondo(centro.lat, centro.lon, 13)
        assertTrue(z13.contains(Triple(13, (px / 256).toInt(), (py / 256).toInt())))
        assertTrue(z13.size in 4..16)                     // 10 km per lato: tegole da ~4 km
        assertTrue(TerrenoOnline.tegoleDellaZona(centro, 2000.0, 15).size in 9..36)
        val tutte = TerrenoOnline.tegolePerLavorareOffline(centro)
        assertTrue(tutte.size in 20..80)
        assertEquals(tutte.size, tutte.distinct().size)
        assertTrue(tutte.map { it.first }.toSet() == setOf(10, 11, 12, 13, 15))
    }

    @Test
    fun `preparare la zona scarica solo quel che manca e conta le mancate`() {
        val cartella = java.nio.file.Files.createTempDirectory("terreno").toFile()
        val centro = PuntoVolo(35.8277, 36.9588)
        var chieste = 0
        val (prese, mancate) = TerrenoOnline.preparaZona(centro, cartella, { z, _, _ -> chieste++; if (z == 10) null else byteArrayOf(1, 2, 3) })
        val totali = TerrenoOnline.tegolePerLavorareOffline(centro).size
        assertEquals(totali, chieste)
        assertEquals(totali, prese + mancate)
        assertTrue(mancate >= 1 && mancate <= 4)
        assertEquals(prese, cartella.listFiles()!!.size)
        // la seconda volta si chiedono solo le mancate
        chieste = 0
        val (prese2, _) = TerrenoOnline.preparaZona(centro, cartella, { _, _, _ -> chieste++; byteArrayOf(9) })
        assertEquals(mancate, chieste)
        assertEquals(mancate, prese2)
        cartella.deleteRecursively()
    }
}
