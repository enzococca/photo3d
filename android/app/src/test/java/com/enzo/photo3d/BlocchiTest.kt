package com.enzo.photo3d

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** I blocchi disegnati sul telefono: anelli e percorsi come sul computer, e lo stesso JSON. */
class BlocchiTest {
    private val sito = PuntoVolo(35.8277, 36.9588)
    private val cam = ProfiloCamera.MINI4PRO

    @Test
    fun `l anello e un giro chiuso attorno al centro, da nord in senso orario`() {
        val giro = anello(sito, 30.0)
        assertEquals(VERTICI_ANELLO + 1, giro.size)
        assertEquals(giro.first(), giro.last())
        giro.forEach { assertEquals(30.0, distanzaMetri(sito, it), 0.3) }
        assertTrue(giro[0].lat > sito.lat && Math.abs(giro[0].lon - sito.lon) < 1e-9)   // parte da nord
        assertTrue(giro[9].lon > sito.lon)                                               // poi va a est: orario
    }

    @Test
    fun `il blocco anello vola il giro guardando il centro`() {
        val b = Blocco(TipoBlocco.ANELLO, "Anello 1", centro = sito, raggio = 40.0, quota = 30.0)
        val p = b.percorso(null, cam, ModoScatto.INTERVALLO, alta = false, terreno = null)!!
        assertEquals(sito, p.poi)
        assertEquals(37, p.punti.size)
        assertEquals(30.0, p.quota, 0.0)
        // per punto i vertici si infittiscono al passo delle foto
        val fitto = b.percorso(null, cam, ModoScatto.PER_PUNTO, alta = false, terreno = null)!!
        assertTrue(fitto.punti.size > p.punti.size)
        // senza centro suo prende quello del piano; senza nessuno dei due non c'è volo
        assertNotNull(Blocco(TipoBlocco.ANELLO, "a").percorso(sito, cam, ModoScatto.INTERVALLO, false, null))
        assertNull(Blocco(TipoBlocco.ANELLO, "a").percorso(null, cam, ModoScatto.INTERVALLO, false, null))
    }

    @Test
    fun `il percorso a mano e aperto o chiuso, e puo guardare il centro`() {
        val punti = listOf(sito, PuntoVolo(35.8280, 36.9588), PuntoVolo(35.8280, 36.9592))
        val aperto = Blocco(TipoBlocco.PERCORSO, "P", punti = punti).percorso(null, cam, ModoScatto.INTERVALLO, false, null)!!
        assertEquals(punti, aperto.punti)
        assertNull(aperto.poi)
        val chiuso = Blocco(TipoBlocco.PERCORSO, "P", punti = punti, chiuso = true, versoCentro = true)
            .percorso(null, cam, ModoScatto.INTERVALLO, false, null)!!
        assertEquals(4, chiuso.punti.size)
        assertEquals(punti.first(), chiuso.punti.last())
        assertEquals(centroide(punti), chiuso.poi)
        // con un punto solo non si vola
        assertNull(Blocco(TipoBlocco.PERCORSO, "P", punti = listOf(sito)).percorso(null, cam, ModoScatto.INTERVALLO, false, null))
    }

    @Test
    fun `la griglia senza area e il quadrato attorno al centro del piano`() {
        val b = Blocco(TipoBlocco.GRIGLIA, "Griglia 1", latoMetri = 80.0, quota = 40.0)
        assertFalse(b.pronto(null))
        val p = b.percorso(sito, cam, ModoScatto.INTERVALLO, false, null)!!
        assertTrue(p.punti.size >= 4)
        assertEquals(4, b.perimetro(sito, cam).size)
        // il JSON per il server porta l'area per esteso, anche se qui non è disegnata
        val j = b.json(sito, cam, ModoScatto.INTERVALLO, false, null)
        assertEquals("griglia", j.getString("tipo"))
        assertEquals(4, j.getJSONArray("area").length())
        assertEquals("intervallo", j.getString("modo"))
    }

    /** Un pendio che sale verso nord: 1 m ogni 20 m. */
    private fun pendio(): TerrenoDelPiano {
        val righe = 21; val colonne = 21
        val passoLat = 20.0 / 111_320.0
        val passoLon = 20.0 / (111_320.0 * Math.cos(Math.toRadians(35.8277)))
        val quote = List(righe * colonne) { i -> 250.0 + (i / colonne) * 1.0 }
        return TerrenoDelPiano(35.8260, 36.9570, passoLat, passoLon, righe, colonne, quote,
                               suoloRiferimento = 250.0, riferimento = PuntoVolo(35.8260, 36.9570))
    }

    @Test
    fun `seguendo il terreno ogni punto prende la sua quota, dentro i limiti`() {
        val t = pendio()
        val nord = PuntoVolo(35.8260 + 200.0 / 111_320.0, 36.9580)       // 200 m a nord: suolo 10 m più alto
        val quote = quoteSulTerreno(listOf(PuntoVolo(35.8260, 36.9580), nord, PuntoVolo(35.0, 36.0)), 40.0, t)
        assertEquals(40.0, quote[0], 0.1)
        assertEquals(50.0, quote[1], 0.1)
        assertEquals(40.0, quote[2], 0.0)                                  // fuori dalla griglia: quota fissa
        // sotto i 10 m dal decollo non si scende
        assertEquals(QUOTA_MINIMA_VOLO, quoteSulTerreno(listOf(PuntoVolo(35.8260, 36.9580)), 5.0, t)[0], 0.0)
        // il blocco le mette nel percorso solo se le vuole, e il piano risulta «segue il terreno»
        val b = Blocco(TipoBlocco.PERCORSO, "P", punti = listOf(PuntoVolo(35.8260, 36.9580), nord), quota = 40.0, segueTerreno = true)
        val p = b.percorso(null, cam, ModoScatto.INTERVALLO, false, t)!!
        assertTrue(p.segueTerreno)
        assertEquals(listOf(40.0, 50.0), p.quoteValide)
        assertNull(b.copy(segueTerreno = false).percorso(null, cam, ModoScatto.INTERVALLO, false, t)!!.quote)
        assertNull(b.percorso(null, cam, ModoScatto.INTERVALLO, false, null)!!.quote)   // senza terreno: piatto
    }

    @Test
    fun `il piano si scrive come quello del computer e si rilegge uguale`() {
        val blocchi = listOf(
            Blocco(TipoBlocco.GRIGLIA, "Griglia 1", area = listOf(sito, PuntoVolo(35.8280, 36.9588), PuntoVolo(35.8280, 36.9595)), orientamento = 30.0),
            Blocco(TipoBlocco.ANELLO, "Anello 1", centro = sito, raggio = 25.0, quota = 20.0, inclinazione = -45.0),
            Blocco(TipoBlocco.PERCORSO, "Percorso 1", punti = listOf(sito, PuntoVolo(35.8281, 36.9590)), chiuso = true, versoCentro = true, segueTerreno = true),
        )
        val piano = PianoDisegnato("Tell Tuqan", ProfiloCamera.MAVIC3E, alta = true, minutiBatteria = 22.0,
                                   modo = ModoScatto.PER_PUNTO, blocchi = blocchi, centro = sito)
        val j = piano.json()
        assertEquals("mavic3e", j.getString("camera"))
        assertEquals("telefono", j.getString("origine"))
        assertEquals(3, j.getJSONArray("blocchi").length())
        val a = j.getJSONArray("blocchi").getJSONObject(1)
        assertEquals("anello", a.getString("tipo"))
        assertEquals(sito.lat, a.getJSONArray("centro").getDouble(0), 1e-9)
        assertEquals(25.0, a.getDouble("raggio"), 0.0)
        assertEquals(36, a.getInt("vertici"))
        val pr = j.getJSONArray("blocchi").getJSONObject(2)
        assertTrue(pr.getBoolean("chiuso") && pr.getBoolean("versoCentro") && pr.getBoolean("seguiTerreno"))
        assertFalse(pr.has("quote"))                                       // senza terreno le quote le farà il server

        val riletto = PianoDisegnato.da(JSONObject(j.toString()))
        assertEquals(piano.copy(blocchi = piano.blocchi.map { it }), riletto.copy(blocchi = riletto.blocchi))
        assertEquals(blocchi.map { it.tipo }, riletto.blocchi.map { it.tipo })
        assertEquals(blocchi[0].area, riletto.blocchi[0].area)
        assertEquals(blocchi[1].centro, riletto.blocchi[1].centro)
        assertEquals(blocchi[2].punti, riletto.blocchi[2].punti)
        assertEquals(ModoScatto.PER_PUNTO, riletto.modo)
        assertNull(PianoDisegnato.daTesto("non è json"))
    }

    @Test
    fun `i nomi dei blocchi nuovi si numerano per tipo`() {
        val prima = listOf(Blocco(TipoBlocco.GRIGLIA, "Griglia 1"), Blocco(TipoBlocco.ANELLO, "Anello 1"))
        assertEquals("Griglia 2", nomeNuovoBlocco(TipoBlocco.GRIGLIA, prima, "Griglia"))
        assertEquals("Percorso 1", nomeNuovoBlocco(TipoBlocco.PERCORSO, prima, "Percorso"))
    }

    @Test
    fun `le camere hanno il nome del server e tornano indietro`() {
        assertEquals("mini4pro", ProfiloCamera.MINI4PRO.idServer())
        assertEquals("altro", ProfiloCamera.ALTRO.idServer())
        assertEquals(ProfiloCamera.AIR3S, cameraDaIdServer("air3s"))
        assertEquals(ProfiloCamera.MINI4PRO, cameraDaIdServer("boh"))
    }
}
