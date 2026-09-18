package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Document
import org.w3c.dom.Element
import java.io.ByteArrayInputStream
import java.util.Locale
import java.util.zip.ZipInputStream
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Il banco di prova è Tell Tuqan: il piano di volo scritto a mano dice 18 strisciate a passo
 * 47 m e 648 scatti a 110 m col Mini 4 Pro. Se il modulo ritrova quei numeri, i conti tornano.
 */
class MissioneTest {
    private val mini4 = ProfiloCamera.MINI4PRO
    private val centro = PuntoVolo(35.8277, 36.9588)

    private fun rettangolo(larghezzaM: Double, altezzaM: Double): List<PuntoVolo> {
        val dLat = altezzaM / 2 / METRI_PER_GRADO
        val dLon = larghezzaM / 2 / metriPerGradoLon(centro.lat)
        return listOf(PuntoVolo(centro.lat - dLat, centro.lon - dLon), PuntoVolo(centro.lat - dLat, centro.lon + dLon),
                      PuntoVolo(centro.lat + dLat, centro.lon + dLon), PuntoVolo(centro.lat + dLat, centro.lon - dLon))
    }

    /** Il blocco A del piano: nadirale a 110 m, 80/70, strisciate nord-sud su 846 × 822 m. */
    private fun bloccoA() = PianoVolo(
        nome = "A", centro = centro, altezzaMetri = 110.0, sovrapposizioneAvanti = 0.80,
        sovrapposizioneLato = 0.70, velocita = 5.0, camera = mini4, orientamentoGradi = 0.0,
        inclinazioneGradi = -90.0, poligono = rettangolo(846.0, 822.0))

    @Test
    fun `la griglia del tell ritrova le 18 strisciate e i 650 scatti del piano`() {
        val piano = bloccoA()
        assertEquals(47.3, piano.passoStrisciata, 0.5)
        assertEquals(23.6, piano.passoFoto, 0.5)
        assertEquals(1.95, mini4.gsdCm(110.0, alta = true), 0.02)
        assertEquals(3.91, mini4.gsdCm(110.0, alta = false), 0.03)
        val scatti = piano.punti()
        assertTrue("scatti: ${scatti.size}", scatti.size in 620..660)
        val percorso = piano.percorso(ModoScatto.INTERVALLO, mini4.intervalloMinimo(true))
        assertEquals(36, percorso.punti.size)          // 18 strisciate, due capi ciascuna
        assertEquals(15.6, percorso.lunghezzaMetri / 1000, 0.6)
    }

    @Test
    fun `scatto a intervallo a 48 MP ogni 5 secondi e velocita che scende a 4,7`() {
        val p = bloccoA().percorso(ModoScatto.INTERVALLO, 5.0)
        assertEquals(5.0, p.intervallo!!, 1e-9)
        assertEquals(4.72, p.velocitaEffettiva, 0.05)
        assertTrue("scatti: ${p.scatti()}", p.scatti() in 600..700)
        assertTrue("minuti: ${p.minuti()}", p.minuti() in 48.0..65.0)
        val avvisi = p.avvisi(18.0)
        assertTrue(Avviso.VELOCITA_RIDOTTA in avvisi)
        assertTrue(Avviso.PIU_TRATTE in avvisi)
        assertTrue(Avviso.QUOTA_OLTRE_120 !in avvisi)
        // a 12 MP la camera regge 2 s ma il passo chiede comunque 4,7 s: si resta a 5
        val p12 = bloccoA().percorso(ModoScatto.INTERVALLO, 2.0)
        assertEquals(5.0, p12.intervallo!!, 1e-9)
        // un anello a passo 11 m a 4 m/s: 3 secondi e 3,7 m/s, come dice il piano
        val anello = p.copy(passoFoto = 11.0, velocita = 4.0, intervalloMinimo = 2.0)
        assertEquals(3.0, anello.intervallo!!, 1e-9)
        assertEquals(3.67, anello.velocitaEffettiva, 0.05)
    }

    @Test
    fun `le tratte stanno in una batteria e si passano il testimone`() {
        val p = bloccoA().percorso(ModoScatto.INTERVALLO, 5.0)
        val tratte = p.tratte(15.0)
        assertTrue("tratte: ${tratte.size}", tratte.size in 3..6)
        tratte.forEach {
            assertTrue("minuti: ${it.percorso.minuti()}", it.percorso.minuti() <= 15.5)
            assertTrue(it.percorso.punti.size <= MAX_PUNTI_PER_TRATTA)
            assertEquals(it.percorso.punti, p.punti.subList(it.da, it.a + 1))
        }
        assertEquals(0, tratte.first().da)
        assertEquals(p.punti.lastIndex, tratte.last().a)
        tratte.zipWithNext { a, b -> assertEquals(a.a, b.da) }     // il capo della strisciata in comune
        assertEquals(tratte.size, tratte.first().totale)

        val perPunto = bloccoA().percorso(ModoScatto.PER_PUNTO, 2.0)
        val t2 = perPunto.tratte(15.0)
        t2.forEach { assertTrue(it.percorso.punti.size <= MAX_PUNTI_PER_TRATTA) }
        t2.zipWithNext { a, b -> assertEquals(a.a + 1, b.da) }    // il punto dopo: quello prima è già fotografato
        assertEquals(perPunto.punti.size, t2.sumOf { it.percorso.punti.size })
        assertTrue(t2.size >= perPunto.punti.size / MAX_PUNTI_PER_TRATTA)
    }

    @Test
    fun `la ripresa riparte dal punto giusto`() {
        val p = bloccoA().percorso(ModoScatto.INTERVALLO, 5.0)
        val senza = p.daRipresa(7)
        assertEquals(p.punti.size - 7, senza.punti.size)
        assertEquals(p.punti[7], senza.punti[0])
        // era a metà della strisciata 6→7 (820 m): riparte 20 m prima di dov'era, sulla stessa linea
        val meta = interpola(p.punti[6], p.punti[7], 0.5)
        val con = p.daRipresa(6, meta)
        assertEquals(p.punti.size - 6, con.punti.size)
        assertEquals(20.0, distanzaMetri(con.punti[0], meta), 1.0)
        val (t, scarto) = proietta(con.punti[0], p.punti[6], p.punti[7])
        assertTrue("t = $t", t in 0.45..0.5)
        assertTrue(scarto < 0.5)
        assertEquals(p.punti[7], con.punti[1])
        // sul raccordo corto fra due strisciate (47 m) il margine lo riporta al capo della strisciata
        val raccordo = interpola(p.punti[7], p.punti[8], 0.3)
        assertEquals(p.punti[7], p.daRipresa(7, raccordo).punti[0])
        // se era lontano dal tratto (già in rientro) si riparte dal punto raggiunto
        val lontano = PuntoVolo(centro.lat + 0.02, centro.lon)
        assertEquals(p.punti[7], p.daRipresa(7, lontano).punti[0])
        // scattando per punto si rifà il punto raggiunto
        val pp = bloccoA().percorso(ModoScatto.PER_PUNTO, 2.0)
        assertEquals(pp.punti.size - 100, pp.daRipresa(100).punti.size)
        assertEquals(pp.punti[100], pp.daRipresa(100).punti[0])
    }

    @Test
    fun `il KMZ ha i due file di DJI, un waypoint per svolta e il codice del Mini 4 Pro`() {
        val p = bloccoA().percorso(ModoScatto.INTERVALLO, 5.0)
        val kmz = Wpml.kmz(p, mini4.codici, adesso = 1_700_000_000_000L)
        val voci = unzip(kmz)
        assertEquals(setOf(Wpml.TEMPLATE, Wpml.WAYLINES), voci.keys)
        val modello = xml(voci[Wpml.TEMPLATE]!!)
        assertEquals("68", testo(modello, "droneEnumValue"))
        assertEquals("1700000000000", testo(modello, "createTime"))
        val linee = xml(voci[Wpml.WAYLINES]!!)
        assertEquals(36, elementi(linee, "Placemark").size)
        assertEquals("68", testo(linee, "droneEnumValue"))
        // il template ha gli stessi punti: DJI Fly ricostruisce la missione da lì quando la risalva
        assertEquals("waypoint", testo(modello, "templateType"))
        assertEquals("110", testo(modello, "globalHeight"))
        assertEquals("usePointSetting", testo(modello, "gimbalPitchMode"))
        assertEquals(36, elementi(modello, "Placemark").size)
        assertEquals(elementi(linee, "coordinates").map { it.textContent.trim() },
                     elementi(modello, "coordinates").map { it.textContent.trim() })
        assertTrue(elementi(modello, "height").isEmpty() && elementi(modello, "globalWaypointTurnMode").isEmpty())
        assertEquals("goBack", testo(linee, "executeRCLostAction"))
        assertEquals("110", testo(linee, "executeHeight"))
        assertEquals("relativeToStartPoint", testo(linee, "executeHeightMode"))
        assertEquals("followWayline", testo(linee, "waypointHeadingMode"))
        assertEquals("toPointAndStopWithDiscontinuityCurvature", testo(linee, "waypointTurnMode"))
        assertEquals("-90", testo(linee, "gimbalPitchRotateAngle"))
        val funzioni = elementi(linee, "actionActuatorFunc").map { it.textContent.trim() }
        assertEquals(listOf("gimbalRotate"), funzioni)      // niente scatti a bordo: scatta la camera a tempo
        assertEquals(0, elementi(linee, "takeOffSecurityHeight").size)   // il Mini non lo vuole, come in DJI Fly
        assertEquals((0 until 36).map { it.toString() }, elementi(linee, "index").map { it.textContent.trim() })
        // il file si rilegge e dà lo stesso percorso
        val riletto = LettorePiani.leggi("prova.kmz", kmz, mini4).percorsi.single()
        assertEquals(36, riletto.punti.size)
        assertEquals(110.0, riletto.quota, 1e-6)
        assertEquals(-90.0, riletto.inclinazione, 1e-6)
        assertEquals(ModoScatto.INTERVALLO, riletto.modoScatto)
        assertEquals(p.velocitaEffettiva, riletto.velocita, 1e-3)
        assertNull(riletto.poi)
        riletto.punti.zip(p.punti).forEach { (a, b) -> assertTrue(distanzaMetri(a, b) < 0.01) }
    }

    @Test
    fun `scattando per punto ogni waypoint porta l'azione di scatto`() {
        val tratta = bloccoA().percorso(ModoScatto.PER_PUNTO, 2.0).tratte(15.0).first()
        val kmz = Wpml.kmz(tratta.percorso, mini4.codici)
        val linee = xml(unzip(kmz)[Wpml.WAYLINES]!!)
        val funzioni = elementi(linee, "actionActuatorFunc").map { it.textContent.trim() }
        assertEquals(tratta.percorso.punti.size, funzioni.count { it == "takePhoto" })
        assertEquals(1, funzioni.count { it == "gimbalRotate" })
        assertEquals("toPointAndPassWithContinuityCurvature", testo(linee, "waypointTurnMode"))
        assertEquals(ModoScatto.PER_PUNTO, LettorePiani.leggi("x.kmz", kmz, mini4).percorsi.single().modoScatto)
        // per gli Enterprise entrano quota di sicurezza, camera e suffisso dei file
        val enterprise = Wpml.kmz(tratta.percorso, ProfiloCamera.MAVIC3E.codici)
        val l2 = xml(unzip(enterprise)[Wpml.WAYLINES]!!)
        assertEquals("20", testo(l2, "takeOffSecurityHeight"))
        assertEquals("66", testo(l2, "payloadEnumValue"))
        assertEquals("77", testo(l2, "droneEnumValue"))
        assertEquals("sequence", testo(l2, "actionGroupMode"))
        assertTrue(elementi(l2, "fileSuffix").isNotEmpty())
        // nel template gli Enterprise hanno anche quota e parametri globali della specifica WPML
        val t2 = xml(unzip(enterprise)[Wpml.TEMPLATE]!!)
        assertEquals(tratta.percorso.punti.size, elementi(t2, "height").size)
        assertEquals(tratta.percorso.punti.size, elementi(t2, "executeHeight").size)
        assertEquals(testo(l2, "waypointTurnMode"), testo(t2, "globalWaypointTurnMode"))
        assertEquals("0", testo(t2, "globalUseStraightLine"))
        assertEquals("waypoint", testo(t2, "templateType"))
    }

    @Test
    fun `un anello importato guarda il centro e si alleggerisce`() {
        val raggio = 150.0
        val cerchio = (0..72).map { k ->
            val a = k * 5 * PI / 180
            PuntoVolo(centro.lat + raggio / METRI_PER_GRADO * sin(a),
                      centro.lon + raggio / metriPerGradoLon(centro.lat) * cos(a))
        }
        val kml = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>D anello alto</name>
<description>quota 75 m, camera -35gradi, GSD 2.67 cm, 190 scatti, 9 min</description>
<LineString><altitudeMode>relativeToGround</altitudeMode><coordinates>${
            cerchio.joinToString(" ") { String.format(Locale.US, "%.7f,%.7f,75", it.lon, it.lat) }
        }</coordinates></LineString></Placemark></Document></kml>"""
        val letto = LettorePiani.daKml("anelli", kml, mini4).percorsi.single()
        assertEquals("D anello alto", letto.nome)
        assertEquals(75.0, letto.quota, 1e-6)
        assertEquals(-35.0, letto.inclinazione, 1e-6)
        assertEquals(190, letto.scattiDichiarati)
        assertNotNull(letto.poi)
        assertTrue("centro a ${distanzaMetri(letto.poi!!, centro)} m", distanzaMetri(letto.poi!!, centro) < 1.0)
        assertTrue("vertici: ${letto.punti.size}", letto.punti.size in 16..50)
        assertEquals(2 * PI * raggio, letto.lunghezzaMetri, 15.0)
        val linee = xml(unzip(Wpml.kmz(letto))[Wpml.WAYLINES]!!)
        assertEquals("towardPOI", testo(linee, "waypointHeadingMode"))
        assertTrue(testo(linee, "waypointPoiPoint").startsWith("35.827"))
        assertEquals("toPointAndPassWithContinuityCurvature", testo(linee, "waypointTurnMode"))
        assertEquals("-35", testo(linee, "waypointGimbalPitchAngle"))
    }

    @Test
    fun `il piano KML del tell entra con i suoi cinque blocchi`() {
        val letto = LettorePiani.leggi("piano_volo_mini4pro.kml", risorsa("piano_volo_mini4pro.kml"), mini4,
                                       altaRisoluzione = true)
        assertEquals(5, letto.percorsi.size)
        assertTrue(letto.aree.isEmpty())
        val a = letto.percorsi[0]
        assertEquals("A  nadirale", a.nome)
        assertEquals(110.0, a.quota, 1e-6)
        assertEquals(-90.0, a.inclinazione, 1e-6)
        assertEquals(648, a.scattiDichiarati)
        assertEquals(36, a.punti.size)
        assertNull(a.poi)
        assertEquals(15.6, a.lunghezzaMetri / 1000, 0.4)
        assertEquals(648.0, a.scatti().toDouble(), 70.0)     // ricalcolati dalla camera, non copiati
        assertEquals(5.0, a.intervallo!!, 1e-9)
        val e = letto.percorsi[4]
        assertEquals("E  anello basso", e.nome)
        assertEquals(55.0, e.quota, 1e-6)
        assertEquals(-25.0, e.inclinazione, 1e-6)
        assertNotNull(e.poi)
        assertTrue("vertici anello: ${e.punti.size}", e.punti.size in 12..100)
        // tutti e cinque i blocchi si scrivono in KMZ senza errori e con i loro punti
        letto.percorsi.forEach { p ->
            val n = elementi(xml(unzip(Wpml.kmz(p))[Wpml.WAYLINES]!!), "Placemark").size
            assertEquals(p.punti.size, n)
        }
    }

    @Test
    fun `il GeoJSON porta anche velocita e scatti`() {
        val letto = LettorePiani.leggi("piano.geojson", risorsa("piano_volo_mini4pro.geojson"), mini4)
        assertEquals(5, letto.percorsi.size)
        val b = letto.percorsi[1]
        assertEquals("B  obliquo N-S", b.nome)
        assertEquals(4.5, b.velocita, 1e-6)
        assertEquals(-45.0, b.inclinazione, 1e-6)
        assertEquals(110.0, b.quota, 1e-6)
        assertEquals(325, b.scattiDichiarati)
        assertNotNull(letto.percorsi[3].poi)
        assertEquals(75.0, letto.percorsi[3].quota, 1e-6)
    }

    @Test
    fun `un poligono diventa un'area e il KML esportato si rilegge`() {
        val kml = """<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>tell</name>
<Polygon><outerBoundaryIs><LinearRing><coordinates>36.95,35.82,0 36.96,35.82,0 36.96,35.83,0 36.95,35.83,0 36.95,35.82,0</coordinates></LinearRing></outerBoundaryIs></Polygon>
</Placemark></Document></kml>"""
        val letto = LettorePiani.daKml("area", kml, mini4)
        assertTrue(letto.percorsi.isEmpty())
        assertEquals(1, letto.aree.size)
        assertEquals(4, letto.aree[0].size)            // senza il punto di chiusura

        val p = bloccoA().percorso(ModoScatto.INTERVALLO, 5.0).copy(inclinazione = -45.0)
        val esportato = Kml.scrivi(listOf(p), "Tuqan")
        val rientrato = LettorePiani.daKml("Tuqan", esportato, mini4).percorsi.single()
        assertEquals(36, rientrato.punti.size)
        assertEquals(110.0, rientrato.quota, 1e-6)
        assertEquals(-45.0, rientrato.inclinazione, 1e-6)
        assertEquals(p.velocitaEffettiva, rientrato.velocita, 0.01)
        assertEquals(p.scatti(), rientrato.scattiDichiarati)
    }

    @Test
    fun `dal GeoJSON con poligono si ricava l'area`() {
        val geo = """{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"name":"tell"},
"geometry":{"type":"Polygon","coordinates":[[[36.95,35.82],[36.96,35.82],[36.96,35.83],[36.95,35.83],[36.95,35.82]]]}}]}"""
        val letto = LettorePiani.leggi("tell.geojson", geo.toByteArray(), mini4)
        assertEquals(1, letto.aree.size)
        assertEquals(4, letto.aree[0].size)
    }

    @Test
    fun `densificare una traccia rimette uno scatto ogni passo`() {
        val p = bloccoA().percorso(ModoScatto.INTERVALLO, 5.0)      // 36 svolte
        val fitti = densifica(p.punti, p.passoFoto)
        val attesi = p.lunghezzaMetri / p.passoFoto
        assertTrue("punti: ${fitti.size}", fitti.size >= attesi.toInt() && fitti.size <= attesi.toInt() + p.punti.size)
        fitti.zipWithNext { a, b -> assertTrue(distanzaMetri(a, b) <= p.passoFoto + 0.01) }
        assertEquals(p.punti.first(), fitti.first())
        assertEquals(p.punti.last(), fitti.last())
        assertTrue(fitti.containsAll(p.punti))                 // le svolte restano waypoint
        assertEquals(p.lunghezzaMetri, lunghezzaMetri(fitti), 0.5)
    }

    @Test
    fun `la mira nella descrizione punta la camera anche su una strada`() {
        val kml = """<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>Strada</name>
<description>quota 50 m, camera -90 gradi, 40 scatti, 3 min, velocita 4 m/s, scatto ogni 3 s, mira 35.8300000,36.9600000</description>
<LineString><coordinates>36.9575,35.8270,50 36.9600,35.8272,50 36.9603,35.8284,50</coordinates></LineString></Placemark>
<Placemark><name>Contorno</name><description>quota 60 m, camera -40 gradi</description>
<LineString><coordinates>36.9575,35.8270,60 36.9600,35.8272,60 36.9603,35.8284,60 36.9580,35.8288,60 36.9575,35.8270,60</coordinates></LineString></Placemark>
</Document></kml>"""
        val letto = LettorePiani.daKml("mano", kml, mini4).percorsi
        assertEquals(PuntoVolo(35.83, 36.96), letto[0].poi)          // strada aperta, camera sulla mira
        assertNotNull(letto[1].poi)                                    // anello a mano con quattro vertici
        assertEquals(-40.0, letto[1].inclinazione, 1e-6)
    }

    // ---- attrezzi

    private fun risorsa(nome: String): ByteArray =
        javaClass.classLoader!!.getResourceAsStream(nome)!!.readBytes()

    private fun unzip(dati: ByteArray): Map<String, ByteArray> {
        val voci = mutableMapOf<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(dati)).use { zip ->
            while (true) {
                val voce = zip.nextEntry ?: break
                voci[voce.name] = zip.readBytes()
            }
        }
        return voci
    }

    private fun xml(dati: ByteArray): Document {
        val f = DocumentBuilderFactory.newInstance()
        f.isNamespaceAware = true
        return f.newDocumentBuilder().parse(ByteArrayInputStream(dati))
    }

    private fun elementi(doc: Document, nome: String): List<Element> {
        val lista = doc.getElementsByTagNameNS("*", nome)
        return (0 until lista.length).map { lista.item(it) as Element }
    }

    private fun testo(doc: Document, nome: String): String = elementi(doc, nome).first().textContent.trim()

    @Test
    fun `i droni che volano solo da DJI Fly scrivono il KMZ del Mini 4 Pro`() {
        // Mini 5 Pro, Air 3/3S, Mavic 3 e 4 Pro: il Mobile SDK non li conosce, DJI Fly vola il file
        // copiato nel telecomando. Stesso codice 68, niente Enterprise; cambia solo la camera.
        val soloFly = ProfiloCamera.TUTTI.filter { it.soloDjiFly }
        assertEquals(listOf(ProfiloCamera.MINI5PRO, ProfiloCamera.AIR3, ProfiloCamera.AIR3S,
                            ProfiloCamera.MAVIC3, ProfiloCamera.MAVIC4PRO), soloFly)
        assertTrue(soloFly.all { it.codici.drone == 68 && !it.codici.enterprise && it.codici.payload == null })
        assertTrue(ProfiloCamera.TUTTI.first() == ProfiloCamera.MINI3 && ProfiloCamera.TUTTI.last() == ProfiloCamera.ALTRO)
        // il drone collegato via SDK non è mai uno di questi
        assertEquals(ProfiloCamera.MINI4PRO, ProfiloCamera.perModello("DJI_MINI_4_PRO"))
        assertEquals(ProfiloCamera.MINI4PRO, ProfiloCamera.perModello(null))
        // 24 mm equivalenti: stessa impronta a terra del Mini 4 Pro entro il 2%, GSD un po' migliore
        for (c in listOf(ProfiloCamera.MINI5PRO, ProfiloCamera.AIR3, ProfiloCamera.AIR3S))
            assertEquals(1.0, c.improntaMetri(110.0) / mini4.improntaMetri(110.0), 0.02)
        assertTrue(ProfiloCamera.MINI5PRO.gsdCm(110.0, false) < mini4.gsdCm(110.0, false))
        assertEquals(50, ProfiloCamera.MINI5PRO.megapixelAlta)
        assertTrue(ProfiloCamera.MAVIC4PRO.gsdCm(110.0, true) < 1.5)
        val p = bloccoA().copy(camera = ProfiloCamera.MINI5PRO).percorso(ModoScatto.INTERVALLO, 5.0)
        val linee = xml(unzip(Wpml.kmz(p, ProfiloCamera.MINI5PRO.codici))[Wpml.WAYLINES]!!)
        assertEquals("68", testo(linee, "droneEnumValue"))
        assertTrue(elementi(linee, "payloadEnumValue").isEmpty())
        assertTrue(elementi(linee, "takeOffSecurityHeight").isEmpty())
        assertEquals("parallel", testo(linee, "actionGroupMode"))
    }

    @Test
    fun `il volo che segue il terreno porta la quota di ogni punto fino al KMZ`() {
        // Le quote per punto tengono costante la distanza dal suolo: il dettaglio non cambia in salita.
        val punti = (0 until 6).map { PuntoVolo(35.8200 + it * 0.0005, 36.9500) }
        val quote = listOf(60.0, 66.0, 72.0, 78.0, 84.0, 90.0)
        val p = Percorso(nome = "salita", punti = punti, quota = 60.0, quote = quote,
                         passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        assertEquals(72.0, p.quotaDelPunto(2), 1e-9)
        assertEquals(90.0, p.quotaMassima, 1e-9)
        assertEquals(60.0, p.copy(quote = null).quotaDelPunto(2), 1e-9)
        val linee = xml(unzip(Wpml.kmz(p, mini4.codici))[Wpml.WAYLINES]!!)
        val scritte = elementi(linee, "executeHeight").map { it.textContent.trim() }
        assertEquals(listOf("60", "66", "72", "78", "84", "90"), scritte)
    }

    @Test
    fun `spezzando in tratte e riprendendo il volo le quote seguono i punti`() {
        // Il difetto si pagherebbe in volo: dalla seconda batteria in poi la quota sarebbe quella
        // del primo punto della rotta intera, non di quelli che si stanno volando.
        val punti = (0 until 40).map { PuntoVolo(35.8200 + it * 0.0005, 36.9500) }
        val quote = (0 until 40).map { 60.0 + it }
        val p = Percorso(nome = "lunga", punti = punti, quota = 60.0, quote = quote,
                         passoFoto = 10.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        val tratte = p.tratte(1.0)
        assertTrue(tratte.size > 1)
        tratte.forEach { t ->
            assertEquals(t.percorso.punti.size, t.percorso.quote!!.size)
            assertEquals(60.0 + t.da, t.percorso.quotaDelPunto(0), 1e-9)
        }
        val ripresa = p.daRipresa(10)
        assertEquals(70.0, ripresa.quotaDelPunto(0), 1e-9)
        assertEquals(ripresa.punti.size, ripresa.quote!!.size)
        // e a intervallo, ripartendo da metà tratto, la quota del punto nuovo sta in mezzo
        val aTempo = p.copy(modoScatto = ModoScatto.INTERVALLO)
        val meta = aTempo.daRipresa(10, doveEra = interpola(punti[10], punti[11], 0.9), margineMetri = 20.0)
        assertEquals(meta.punti.size, meta.quote!!.size)
        assertTrue(meta.quote!!.first() > 70.0 && meta.quote!!.first() < 71.0)
        // seguendo il terreno oltre i 120 m SOPRA IL DECOLLO l'avviso è un altro: la legge (dal suolo)
        // è rispettata, ma il drone di serie lì non sale, e il rimedio è alzare il suo limite
        val salita = Percorso(nome = "alta", punti = punti.take(3), quota = 60.0, quote = listOf(60.0, 90.0, 130.0),
                              passoFoto = 20.0).avvisi(18.0)
        assertTrue(salita.contains(Avviso.TERRENO_OLTRE_120))
        assertTrue(!salita.contains(Avviso.QUOTA_OLTRE_120))
        // un volo piano a 130 m invece è proprio oltre la legge
        assertTrue(Percorso(nome = "piano", punti = punti.take(3), quota = 130.0, passoFoto = 20.0)
                       .avvisi(18.0).contains(Avviso.QUOTA_OLTRE_120))
    }

    @Test
    fun `un piano che segue il terreno torna indietro tale e quale da KML e da KMZ`() {
        val punti = (0 until 6).map { PuntoVolo(35.8200 + it * 0.0005, 36.9500) }
        val quote = listOf(60.0, 68.0, 76.0, 84.0, 92.0, 100.0)
        val p = Percorso(nome = "salita", punti = punti, quota = 60.0, quote = quote,
                         passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        val daKml = LettorePiani.daKml("x", Kml.scrivi(listOf(p), "prova"), mini4).percorsi.first()
        assertEquals(quote, daKml.quote)
        assertEquals(6, daKml.punti.size)                    // non si semplifica: ogni punto ha la sua quota
        val daKmz = LettorePiani.daWpml("x", String(unzip(Wpml.kmz(p, mini4.codici))[Wpml.WAYLINES]!!), mini4).percorsi.first()
        assertEquals(quote, daKmz.quote)
        // un volo piano non si porta dietro nessuna lista: la quota è una sola
        val piano = p.copy(quote = null)
        assertNull(LettorePiani.daKml("x", Kml.scrivi(listOf(piano), "prova"), mini4).percorsi.first().quote)
    }

    @Test
    fun `dal piano del server si vede quale tratta segue il terreno`() {
        // il pianificatore scrive le quote per punto solo sui blocchi con la spunta: il KML le
        // porta, e l'app deve distinguere la griglia che sale dal tell dall'anello a quota fissa
        val salita = Percorso(nome = "griglia sul tell",
                              punti = (0 until 6).map { PuntoVolo(35.82 + it * 0.0004, 36.95) },
                              quota = 60.0, quote = listOf(60.0, 66.0, 72.0, 78.0, 84.0, 90.0),
                              passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        val anello = Percorso(nome = "anello", punti = (0 until 6).map { k ->
            val a = 2 * Math.PI * k / 6
            PuntoVolo(35.83 + 0.0008 * Math.cos(a), 36.96 + 0.0008 * Math.sin(a))
        }, quota = 75.0, passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        val letti = LettorePiani.daKml("piano", Kml.scrivi(listOf(salita, anello), "misto"), mini4).percorsi
        assertEquals(2, letti.size)
        assertEquals(listOf(60.0, 66.0, 72.0, 78.0, 84.0, 90.0), letti[0].quote)
        assertNull(letti[1].quote)
        // e la quota che il piano chiede in un punto è quella che l'app mostra in volo
        assertEquals(72.0, letti[0].quotaDelPunto(2), 1e-9)
        assertEquals(75.0, letti[1].quotaDelPunto(2), 1e-9)
    }
}
