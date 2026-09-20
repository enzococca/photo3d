package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * I punti speciali: una foto di dettaglio, una panoramica, un video in mezzo al piano di volo.
 *
 * Li decide il server e arrivano nel KML; l'app li deve rileggere, riscrivere nel KMZ tali e quali
 * e — soprattutto — non farci niente di pericoloso: mai ripartire da un waypoint basso, mai
 * spezzarne uno fra due batterie, mai spostare le quote sbagliate col punto di decollo.
 */
class PuntiSpecialiTest {
    private fun risorsa(nome: String) = javaClass.classLoader!!.getResourceAsStream(nome)!!.readBytes().toString(Charsets.UTF_8)

    /** La rotta come la legge l'app dal KML del server, coi parametri con cui il server l'ha scritta. */
    private fun dalServer(modo: ModoScatto = ModoScatto.INTERVALLO): Percorso =
        LettorePiani.daKml("speciali", risorsa("speciali_server.kml"), ProfiloCamera.MINI4PRO).percorsi.single()
            .copy(passoFoto = 20.0, velocita = 5.0, modoScatto = modo, intervalloMinimo = 2.0)

    /** I Placemark del file, senza le coordinate: nel KML hanno una cifra in meno che nel file del server. */
    private fun placemark(wpml: String): List<String> =
        wpml.substringAfter("<Placemark>").substringBeforeLast("</Folder>").split("<Placemark>")
            .map { blocco -> blocco.lines().filterNot { Regex("""^\s*-?\d+\.\d+,-?\d+\.\d+\s*$""").matches(it) }.joinToString("\n") }

    // ---------------------------------------------------------------- dal KML

    @Test
    fun `i punti speciali arrivano dal KML del server`() {
        val p = dalServer()
        assertEquals(33, p.punti.size)
        assertNotNull(p.sosteValide)
        assertEquals(3, p.puntiSpeciali)
        assertEquals(1 + 8, p.fotoSpeciali)
        // le quote per punto ci sono, ma sono solo le discese: NON è un volo che segue il terreno
        assertTrue(p.quotePiane)
        assertFalse(p.segueTerreno)
        assertEquals(15.0, p.quotaMinima, 0.01)
        assertEquals(60.0, p.quotaMassima, 0.01)
    }

    @Test
    fun `il file che scrive l'app e quello che scrive il server, a tempo`() {
        val atteso = placemark(risorsa("speciali_server_intervallo.wpml"))
        val scritto = placemark(Wpml.waylines(dalServer(ModoScatto.INTERVALLO), CodiciWpml()))
        assertEquals(atteso.size, scritto.size)
        atteso.zip(scritto).forEachIndexed { i, (a, s) -> assertEquals("waypoint $i", a, s) }
    }

    @Test
    fun `il file che scrive l'app e quello che scrive il server, per punto`() {
        val atteso = placemark(risorsa("speciali_server_per_punto.wpml"))
        val scritto = placemark(Wpml.waylines(dalServer(ModoScatto.PER_PUNTO), CodiciWpml()))
        assertEquals(atteso.size, scritto.size)
        atteso.zip(scritto).forEachIndexed { i, (a, s) -> assertEquals("waypoint $i", a, s) }
    }

    @Test
    fun `scattando a tempo nessun takePhoto, che farebbe partire una raffica`() {
        val p = dalServer(ModoScatto.INTERVALLO)
        val testo = Wpml.waylines(p, CodiciWpml())
        assertFalse(testo.contains(">takePhoto<"))
        val attese = Regex("""<wpml:hoverTime>([\d.]+)</wpml:hoverTime>""").findAll(testo).map { it.groupValues[1].toDouble() }.toList()
        assertEquals(9, attese.size)
        assertTrue(attese.all { it >= p.intervallo!! + 1 })
    }

    @Test
    fun `il KML esportato dall'app si rilegge coi suoi punti speciali`() {
        val p = dalServer()
        val riletto = LettorePiani.daKml("x", Kml.scrivi(listOf(p), "x"), ProfiloCamera.MINI4PRO).percorsi.single()
        assertEquals(p.sosteValide, riletto.sosteValide)
        assertEquals(p.quote, riletto.quote)
        assertTrue(riletto.quotePiane)
    }

    // ---------------------------------------------------------------- batterie e ripresa

    @Test
    fun `non si riprende mai da meta di un punto speciale`() {
        val p = dalServer()
        p.punti.indices.forEach { raggiunto ->
            val ripresa = p.daRipresa(raggiunto, doveEra = p.punti[raggiunto])
            val primo = ripresa.sosta(0)
            assertTrue("da $raggiunto si ripartirebbe da un waypoint basso", primo?.bassa != true)
            assertTrue("da $raggiunto si ripartirebbe da metà di un punto speciale", primo == null || primo.capo)
            assertEquals(60.0, ripresa.quotaDelPunto(0), 0.01)
            assertEquals(ripresa.punti.size, ripresa.soste?.size)
            assertEquals(ripresa.punti.size, ripresa.quote?.size)
        }
    }

    @Test
    fun `fermato dentro una discesa si riparte dal suo primo waypoint`() {
        val p = dalServer()
        val basso = p.punti.indices.first { p.sosta(it)?.bassa == true }
        val capo = p.inizioSicuro(basso)
        assertTrue(p.sosta(capo)!!.capo)
        assertEquals(p.punti[capo], p.daRipresa(basso, doveEra = p.punti[basso]).punti.first())
    }

    @Test
    fun `una tratta non comincia mai da un waypoint basso e non spezza un punto speciale`() {
        val p = dalServer()
        listOf(0.4, 0.6, 0.8, 1.0, 1.5, 2.0).forEach { minuti ->
            val tratte = p.tratte(minuti)
            tratte.forEach { t ->
                val primo = t.percorso.sosta(0)
                assertTrue("batteria da $minuti min, tratta ${t.numero}", primo?.bassa != true)
                assertEquals(t.percorso.punti.size, t.percorso.soste?.size)
                assertEquals(t.percorso.punti.size, t.percorso.quote?.size)
            }
            // nessun taglio cade dentro un punto speciale: il punto dopo la fine di una tratta è un
            // punto qualunque, o il primo di un punto speciale
            tratte.dropLast(1).forEach { t ->
                val dopo = p.sosta(t.a + 1)
                assertTrue("batteria da $minuti min: tratta ${t.numero} spezza un punto speciale", dopo == null || dopo.capo)
            }
        }
    }

    // ---------------------------------------------------------------- il decollo vero

    private fun pendio() = TerrenoDelPiano(sud = 35.82, ovest = 36.95, passoLat = 0.001, passoLon = 0.001,
        righe = 21, colonne = 21, quote = List(21 * 21) { 300.0 + (it / 21) * 2.0 },     // sale di 2 m a riga, verso nord
        suoloRiferimento = 300.0, riferimento = PuntoVolo(35.82, 36.96))

    @Test
    fun `in un volo piano decollare altrove non sposta il rilievo`() {
        val p = dalServer()                                   // discese «sul decollo»: le ha decise il pilota
        // su una piana: altrove vuol dire solo altrove, non più in basso (quello è il caso dopo)
        val piana = pendio().let { it.copy(quote = List(it.quote.size) { 300.0 }) }
        val (dopo, esito) = riportaAlDecollo(p, piana, PuntoVolo(35.8205, 36.96))
        assertEquals(p.quote, dopo.quote)
        assertEquals(CorrezioneDecollo.NonServe, esito)
    }

    @Test
    fun `una discesa contata dal suolo segue il decollo vero, il resto del volo piano no`() {
        val base = dalServer()
        val basso = base.punti.indices.first { base.sosta(it)?.bassa == true }
        val p = base.copy(soste = base.soste!!.mapIndexed { i, s -> if (i == basso) s!!.copy(dalSuolo = true) else s })
        // si decolla 5 righe più a nord: il suolo lì è 10 m più alto del previsto
        val (dopo, esito) = riportaAlDecollo(p, pendio(), PuntoVolo(35.825, 36.96))
        assertTrue(esito is CorrezioneDecollo.Fatta)
        p.punti.indices.forEach { i ->
            if (i == basso) assertEquals(5.0, dopo.quote!![i], 0.01)          // 15 − 10, ma mai sotto i cinque
            else assertEquals(p.quote!![i], dopo.quote!![i], 0.01)
        }
    }

    @Test
    fun `decollando piu in basso la discesa sul decollo non finisce nel suolo`() {
        // il punto basso (15 m sul decollo) sta sul pendio: decollando dal fondo, quei 15 m sono
        // contati da più giù e finirebbero sotto terra
        val base = dalServer()
        val basso = base.punti.indices.first { base.sosta(it)?.bassa == true }
        val terreno = pendio().let { t -> t.copy(riferimento = base.punti[basso], suoloRiferimento = t.suolo(base.punti[basso])!!) }
        val fondo = PuntoVolo(35.8200, 36.96)
        val (dopo, _) = riportaAlDecollo(base, terreno, fondo)
        val dalSuolo = dopo.quote!![basso] - (terreno.suolo(base.punti[basso])!! - terreno.suolo(fondo)!!)
        assertTrue("resterebbe a ${dalSuolo} m dal suolo", dalSuolo >= DISTANZA_MINIMA_DAL_SUOLO - 0.01)
    }

    // ---------------------------------------------------------------- la camera

    @Test
    fun `le virate si saltano ancora, ma non dentro un punto speciale`() {
        val p = dalServer()
        val capo = p.punti.indices.first { p.sosta(it)?.capo == true }
        // i tratti da un metro del punto speciale non sono virate: lì lo scatto a tempo deve lavorare
        assertFalse(segmentoDiVirata(p.punti, capo, soste = p.sosteValide))
        assertTrue(deveScattare(FaseMissione.IN_VOLO, false, capo, p.punti, saltaVirate = true, soste = p.sosteValide))
        // e i tratti corti dei punti speciali non falsano la mediana: senza soste, a occhio, tutto
        // il rilievo sembrerebbe fatto di tratti «lunghi» o «corti» a caso
        assertFalse(segmentoDiVirata(p.punti, 0, soste = p.sosteValide))
    }

    @Test
    fun `la camera va in video solo arrivando sul punto, non una strisciata prima`() {
        val p = dalServer()
        val k = p.puntiDiVideo.single()
        assertEquals("giro_video", p.sosta(k)!!.tipo)
        assertNull(p.videoInArrivo(k - 1, dove = p.punti[0]))                     // il contatore dice «prossimo», ma il drone è lontano
        assertEquals(k, p.videoInArrivo(k - 1, dove = p.punti[k]))
        assertEquals(k, p.videoInArrivo(k + 2, dove = p.punti[k]))                // il contatore è corso avanti: vale lo stesso
        assertEquals(k, p.videoInArrivo(k - 1, dove = null))                      // senza posizione ci si fida del contatore
        assertNull(p.videoInArrivo(0, dove = null))
    }
}

/** Un KMZ nostro, coi punti speciali, riletto dall'app: deve volare uguale e restare protetto. */
class KmzRilettoTest {
    private fun risorsa(nome: String) = javaClass.classLoader!!.getResourceAsStream(nome)!!.readBytes().toString(Charsets.UTF_8)

    private fun placemark(wpml: String): List<String> =
        wpml.substringAfter("<Placemark>").substringBeforeLast("</Folder>").split("<Placemark>")
            .map { blocco -> blocco.lines().filterNot { Regex("""^\s*-?\d+\.\d+,-?\d+\.\d+\s*$""").matches(it) }.joinToString("\n") }

    private fun riletto(file: String, modo: ModoScatto): Percorso =
        LettorePiani.daWpml("riletto", risorsa(file), ProfiloCamera.MINI4PRO).percorsi.single()
            .copy(passoFoto = 20.0, velocita = 5.0, modoScatto = modo, intervalloMinimo = 2.0, nome = "prova")

    @Test
    fun `riletto e riscritto il file e lo stesso, a tempo e per punto`() {
        listOf("speciali_server_intervallo.wpml" to ModoScatto.INTERVALLO,
               "speciali_server_per_punto.wpml" to ModoScatto.PER_PUNTO).forEach { (file, modo) ->
            val atteso = placemark(risorsa(file))
            val scritto = placemark(Wpml.waylines(riletto(file, modo), CodiciWpml()))
            assertEquals(atteso.size, scritto.size)
            atteso.zip(scritto).forEachIndexed { i, (a, s) -> assertEquals("$file, waypoint $i", a, s) }
        }
    }

    @Test
    fun `i waypoint bassi restano protetti e il volo non diventa uno che segue il terreno`() {
        val p = riletto("speciali_server_per_punto.wpml", ModoScatto.PER_PUNTO)
        assertNotNull(p.sosteValide)
        assertTrue(p.quotePiane)
        assertFalse(p.segueTerreno)
        assertEquals(60.0, p.quota, 0.01)
        val bassi = p.punti.indices.filter { p.sosta(it)?.bassa == true }
        assertTrue(bassi.isNotEmpty())
        bassi.forEach { i ->
            val capo = p.inizioSicuro(i)
            assertTrue(p.sosta(capo)!!.capo)
            assertEquals(60.0, p.quotaDelPunto(capo), 0.01)
            assertTrue(p.daRipresa(i).sosta(0)?.bassa != true)
        }
    }

    @Test
    fun `un KMZ senza punti speciali si rilegge come prima`() {
        val base = Percorso("x", (0 until 6).map { PuntoVolo(35.8277, 36.9588 + it * 0.0004) }, quota = 60.0, passoFoto = 20.0)
        listOf(ModoScatto.INTERVALLO, ModoScatto.PER_PUNTO).forEach { modo ->
            val letto = LettorePiani.daWpml("x", Wpml.waylines(base.copy(modoScatto = modo), CodiciWpml()), ProfiloCamera.MINI4PRO).percorsi.single()
            assertNull(letto.sosteValide)
            assertFalse(letto.quotePiane)
        }
    }
}
