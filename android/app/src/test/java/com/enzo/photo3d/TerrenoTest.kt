package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Le quote si contano da dove il drone decolla davvero: il telefono le riporta a quel punto. */
class TerrenoTest {
    /** Un pendio che sale verso nord: 1 m ogni 20 m. La riga 0 è il sud. */
    private fun pendio(): TerrenoDelPiano {
        val righe = 11; val colonne = 11
        val passoLat = 20.0 / 111_320.0
        val passoLon = 20.0 / (111_320.0 * Math.cos(Math.toRadians(35.82)))
        val quote = List(righe * colonne) { i -> 250.0 + (i / colonne) * 1.0 }
        return TerrenoDelPiano(35.8200, 36.9500, passoLat, passoLon, righe, colonne, quote,
                               suoloRiferimento = 250.0, riferimento = PuntoVolo(35.8200, 36.9500))
    }
    private val rotta = Percorso(nome = "griglia", punti = (0 until 5).map { PuntoVolo(35.8205 + it * 0.0002, 36.9510) },
                                 quota = 60.0, quote = listOf(60.0, 61.0, 62.0, 63.0, 64.0),
                                 passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)

    @Test
    fun `il suolo si legge interpolando fra i nodi`() {
        val t = pendio()
        assertEquals(250.0, t.suolo(PuntoVolo(35.8200, 36.9500))!!, 0.01)
        // cento metri più a nord: cinque nodi, cinque metri più su
        assertEquals(255.0, t.suolo(PuntoVolo(35.8200 + 100.0 / 111_320.0, 36.9505))!!, 0.05)
        // a metà fra due nodi
        assertEquals(250.5, t.suolo(PuntoVolo(35.8200 + 10.0 / 111_320.0, 36.9505))!!, 0.05)
        // fuori dalla griglia non si inventa
        assertNull(t.suolo(PuntoVolo(35.9000, 36.9500)))
        assertNull(t.suolo(PuntoVolo(35.8100, 36.9500)))
    }

    @Test
    fun `decollando piu in alto le quote si abbassano di altrettanto`() {
        // il pilota si è messo cento metri più a nord del previsto, dove il terreno è 5 m più alto:
        // il drone parte già 5 m più su, quindi le quote (che conta da sé) scendono di 5
        val qui = PuntoVolo(35.8200 + 100.0 / 111_320.0, 36.9500)
        val (corretto, esito) = riportaAlDecollo(rotta, pendio(), qui)
        assertTrue(esito is CorrezioneDecollo.Fatta)
        esito as CorrezioneDecollo.Fatta
        assertEquals(-5.0, esito.scartoMetri, 0.1)
        assertEquals(100, esito.distanzaMetri)
        assertEquals(listOf(55.0, 56.0, 57.0, 58.0, 59.0), corretto.quote!!.map { Math.round(it).toDouble() })
        assertEquals(rotta.punti, corretto.punti)               // i punti non si toccano
    }

    @Test
    fun `decollando dal punto previsto non cambia niente`() {
        val (corretto, esito) = riportaAlDecollo(rotta, pendio(), PuntoVolo(35.8200, 36.9500))
        assertEquals(CorrezioneDecollo.Fatta(0.0, 0), esito)
        assertEquals(rotta.quote, corretto.quote)
    }

    @Test
    fun `mai sotto i dieci metri`() {
        // decollo dalla cima, duecento metri più a nord: dieci metri più su. Una rotta bassa non scende sotto 10
        val bassa = rotta.copy(quote = listOf(12.0, 13.0, 14.0, 15.0, 16.0))
        val (corretto, _) = riportaAlDecollo(bassa, pendio(), PuntoVolo(35.8200 + 200.0 / 111_320.0, 36.9500))
        assertTrue(corretto.quote!!.all { it >= 10.0 })
    }

    @Test
    fun `quando non si puo correggere lo si dice, senza toccare le quote`() {
        val piano = rotta.copy(quote = null)
        assertEquals(CorrezioneDecollo.NonServe, riportaAlDecollo(piano, pendio(), PuntoVolo(35.82, 36.95)).second)
        assertEquals(CorrezioneDecollo.SenzaTerreno(null), riportaAlDecollo(rotta, null, PuntoVolo(35.82, 36.95)).second)
        assertEquals(CorrezioneDecollo.SenzaPosizione, riportaAlDecollo(rotta, pendio(), null).second)
        val (uguale, fuori) = riportaAlDecollo(rotta, pendio(), PuntoVolo(35.9000, 36.9500))
        assertTrue(fuori is CorrezioneDecollo.FuoriArea)
        assertEquals(rotta.quote, uguale.quote)
    }

    @Test
    fun `il terreno arriva dentro il KML del server`() {
        val json = """{"sud":35.82,"ovest":36.95,"passoLat":0.00018,"passoLon":0.00022,"righe":2,"colonne":2,
                       "quote":[250.0,251.0,null,253.5],"suoloRiferimento":250.0,"riferimento":[35.82,36.95]}"""
        val kml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?><kml xmlns=\"http://www.opengis.net/kml/2.2\"><Document>" +
                  "<name>p</name><ExtendedData><Data name=\"photo3d:terreno\"><value>" +
                  json.replace("\"", "&quot;") + "</value></Data></ExtendedData>" +
                  "<Placemark><name>A</name><description>quota 60 m, camera -90 gradi, segue il terreno da 60 a 64 m</description>" +
                  "<LineString><coordinates>36.951,35.8205,60 36.951,35.8207,62 36.951,35.8209,64 </coordinates></LineString></Placemark>" +
                  "</Document></kml>"
        val letto = LettorePiani.daKml("p", kml, ProfiloCamera.MINI4PRO)
        val t = letto.terreno
        assertNotNull(t)
        assertEquals(2, t!!.righe)
        assertEquals(listOf(250.0, 251.0, null, 253.5), t.quote)
        assertEquals(250.0, t.suoloRiferimento, 1e-9)
        assertEquals(listOf(60.0, 62.0, 64.0), letto.percorsi.single().quote)
        // un KML qualunque non ha terreno, e va bene così
        assertNull(LettorePiani.daKml("p", kml.replace("photo3d:terreno", "altro"), ProfiloCamera.MINI4PRO).terreno)
        assertNull(TerrenoDelPiano.da("{}"))
        assertNull(TerrenoDelPiano.da("non è json"))
    }
}

/** Da dove si contano le quote: dal decollo, non da dove il drone sta sospeso. */
class DecolloVeroTest {
    private val casa = PuntoVolo(35.8200, 36.9500)
    private val sospeso = PuntoVolo(35.8290, 36.9500)       // un chilometro più a nord, sopra il tell

    @Test
    fun `a terra il decollo e dove sta il drone`() {
        assertEquals(sospeso, decolloVero(inVolo = false, casa = casa, posizione = sospeso))
        assertEquals(null, decolloVero(inVolo = false, casa = casa, posizione = null))
    }

    @Test
    fun `in aria il decollo e la casa, non il punto dove sta sospeso`() {
        // il caso chiesto sul campo: Ferma a mezz'aria, scendo, scatto, Riprendi. Lo zero delle quote
        // è rimasto al decollo: usare la posizione attuale sposterebbe tutto del dislivello fra i due
        assertEquals(casa, decolloVero(inVolo = true, casa = casa, posizione = sospeso))
    }

    @Test
    fun `in aria senza casa non si corregge niente`() {
        assertEquals(null, decolloVero(inVolo = true, casa = null, posizione = sospeso))
    }
}
