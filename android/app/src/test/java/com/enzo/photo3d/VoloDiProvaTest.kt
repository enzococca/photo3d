package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Dal volo di prova del 2026-09-21: il contatore fermo a «1 di 7», la quota che non si vedeva, e i
 * parametri cambiati sul telefono che non cambiavano niente su un piano che segue il terreno.
 */
class VoloDiProvaTest {
    private val base = PuntoVolo(35.8277, 36.9588)
    private fun aEst(metri: Double) = PuntoVolo(base.lat, base.lon + metri / (METRI_PER_GRADO * kotlin.math.cos(base.lat * Math.PI / 180)))

    // ---------------------------------------------------------------- gli scatti

    @Test
    fun `gli scatti si contano dai file nuovi, anche se i posti sulla scheda non si muovono`() {
        val c = ContaScatti()
        c.avvia(postiSullaScheda = 4200)
        repeat(7) { c.fileNuovo("JPEG"); c.posti(4200) }          // la stima dei posti resta ferma: succede, con una scheda grande
        assertEquals(7, c.fatti)
        assertEquals(0, c.dallaScheda)
    }

    @Test
    fun `se la camera annuncia i file valgono quelli, non la stima dei posti sulla scheda`() {
        // Dal registro del volo del 2026-09-21: 31 file annunciati e 31 foto arrivate al computer, ma i
        // posti sulla scheda erano scesi di 44 (è una stima in byte). Prendendo il più alto si leggeva 44.
        val c = ContaScatti(); c.avvia(124)
        repeat(31) { c.fileNuovo("JPEG") }
        c.posti(80)
        assertEquals(44, c.dallaScheda)
        assertEquals(31, c.fatti)
    }

    @Test
    fun `le foto si cercano prima dove la camera le salva, poi nell'altra memoria`() {
        assertEquals(listOf("INTERNAL", "SDCARD"), memorieDaProvare("INTERNAL"))     // senza microSD il Mini 4 Pro scrive dentro
        assertEquals(listOf("SDCARD", "INTERNAL"), memorieDaProvare("SDCARD"))
        assertEquals(listOf("SDCARD", "INTERNAL"), memorieDaProvare(null))
        assertEquals(listOf("SDCARD", "INTERNAL"), memorieDaProvare("UNKNOWN"))
    }

    @Test
    fun `l'ora della sessione e in UTC, come dice la Z`() {
        // 2026-09-21 07:52:24 UTC, qualunque sia il fuso del telefono: prima usciva l'ora locale con la Z attaccata
        assertEquals("2026-09-21T07:52:24Z", Sessione.iso(java.util.Date(1789977144000L)))
    }

    @Test
    fun `il RAW accanto al JPEG e i video non sono scatti in piu`() {
        val c = ContaScatti(); c.avvia(100)
        listOf("JPEG", "DNG", "JPEG", "DNG", "MP4").forEach { c.fileNuovo(it) }
        assertEquals(2, c.fatti)
    }

    @Test
    fun `se la camera non annuncia i file resta il conto dei posti sulla scheda`() {
        val c = ContaScatti(); c.avvia(100)
        c.posti(94)
        assertEquals(6, c.fatti)
        c.avvia(94)                                                // un volo nuovo riparte da zero
        assertEquals(0, c.fatti)
    }

    // ---------------------------------------------------------------- l'avanzamento

    @Test
    fun `scattando per punto il contatore non corre piu tre punti avanti al drone`() {
        val punti = (0 until 12).map { aEst(it * 8.0) }            // un waypoint ogni otto metri
        // il drone sta sul punto 2: prima, con 25 m di tolleranza, il 3 era già «raggiunto» da lì
        assertEquals(2, indiceRaggiunto(punti, aEst(16.0), raggiunto = 2))
        assertEquals(3, indiceRaggiunto(punti, aEst(22.0), raggiunto = 2))   // a due metri dal 3
        assertEquals(4.8, tolleranzaDelPunto(punti, 3), 0.01)
        // fra le svolte di una griglia, lontane, resta larga come prima
        val svolte = listOf(aEst(0.0), aEst(200.0), aEst(400.0))
        assertEquals(25.0, tolleranzaDelPunto(svolte, 1), 0.01)
    }

    @Test
    fun `il primo punto non e raggiunto da terra`() {
        assertFalse(primoPuntoInQuota(quotaDrone = 1.5, quotaDelPunto = 60.0))     // decollato lì accanto, ancora giù
        assertFalse(primoPuntoInQuota(quotaDrone = 40.0, quotaDelPunto = 60.0))    // sta salendo
        assertTrue(primoPuntoInQuota(quotaDrone = 57.0, quotaDelPunto = 60.0))
        assertTrue(primoPuntoInQuota(quotaDrone = 12.0, quotaDelPunto = 15.0))     // a quote basse il margine è di quattro metri
        assertTrue(primoPuntoInQuota(quotaDrone = null, quotaDelPunto = 60.0))     // la quota non arriva: vale la posizione
        // …e finché non è raggiunto, lo scatto a tempo non parte
        val punti = listOf(aEst(0.0), aEst(100.0), aEst(100.0 + 1e-6))
        assertFalse(deveScattare(FaseMissione.IN_VOLO, inRientro = false, raggiunto = -1, punti = punti, saltaVirate = false))
        assertTrue(deveScattare(FaseMissione.IN_VOLO, inRientro = false, raggiunto = 0, punti = punti, saltaVirate = false))
        assertFalse(deveScattare(FaseMissione.IN_VOLO, inRientro = true, raggiunto = 0, punti = punti, saltaVirate = false))   // mai nel rientro
    }

    // ---------------------------------------------------------------- i parametri cambiati sul telefono

    private fun pendio() = TerrenoDelPiano(sud = 35.82, ovest = 36.95, passoLat = 0.001, passoLon = 0.001, righe = 21, colonne = 21,
        quote = List(21 * 21) { 300.0 + (it % 21) * 3.0 },              // sale di 3 m a colonna, verso est
        suoloRiferimento = 300.0 + 8.8 * 3.0, riferimento = base)

    private fun cheSegueIlTerreno(): Percorso {
        val punti = (0..10).map { aEst(it * 10.0) }
        val t = pendio()
        return Percorso("griglia", punti, quota = 40.0, passoFoto = 10.0, modoScatto = ModoScatto.PER_PUNTO,
                        quote = punti.map { 40.0 + (t.suolo(it)!! - t.suoloRiferimento) })
    }

    @Test
    fun `cambiando la quota tutte le quote del terreno si spostano di altrettanto`() {
        val p = cheSegueIlTerreno()
        val (dopo, esito) = regolaImportato(p, quota = 55.0, passo = 10.0, modo = ModoScatto.PER_PUNTO, terreno = pendio())
        assertEquals(Regolazione.Spostate(15.0), esito)
        assertEquals(p.punti, dopo.punti)
        p.quote!!.zip(dopo.quote!!).forEach { (a, b) -> assertEquals(a + 15.0, b, 0.01) }
        assertEquals(55.0, dopo.quota, 0.01)
    }

    @Test
    fun `cambiando il passo i punti si rifanno e ognuno prende la quota dal terreno del piano`() {
        val p = cheSegueIlTerreno()
        val t = pendio()
        val (dopo, esito) = regolaImportato(p, quota = 40.0, passo = 5.0, modo = ModoScatto.PER_PUNTO, terreno = t)
        assertTrue(esito is Regolazione.Rifatte && (esito as Regolazione.Rifatte).senzaSuolo == 0)
        assertEquals(21, dopo.punti.size)                                  // un punto ogni cinque metri su cento
        assertEquals(dopo.punti.size, dopo.quote!!.size)
        dopo.punti.zip(dopo.quote!!).forEach { (q, z) -> assertEquals(40.0, z - (t.suolo(q)!! - t.suoloRiferimento), 0.05) }
        assertEquals(21, dopo.scatti())
    }

    @Test
    fun `senza il terreno del piano le quote dei punti nuovi vengono dalla rotta li accanto`() {
        val p = cheSegueIlTerreno()
        val (dopo, esito) = regolaImportato(p, quota = 40.0, passo = 5.0, modo = ModoScatto.PER_PUNTO, terreno = null)
        assertEquals(21, (esito as Regolazione.Rifatte).senzaSuolo)
        // a metà fra due waypoint vecchi la quota è la media delle loro
        assertEquals((p.quote!![0] + p.quote!![1]) / 2, dopo.quote!![1], 0.05)
    }

    @Test
    fun `coi punti speciali quota e passo restano quelli del piano, e lo si dice`() {
        val p = cheSegueIlTerreno().let { it.copy(soste = it.punti.indices.map { i -> if (i == 3) Sosta(azioni = listOf("foto"), capo = true) else null }) }
        val (dopo, esito) = regolaImportato(p, quota = 80.0, passo = 3.0, modo = ModoScatto.PER_PUNTO, terreno = pendio())
        assertEquals(Regolazione.BloccataDaiPuntiSpeciali, esito)
        assertEquals(p.punti, dopo.punti); assertEquals(p.quote, dopo.quote); assertEquals(40.0, dopo.quota, 0.01)
    }

    @Test
    fun `un volo a quota fissa si regola come sempre`() {
        val piatto = Percorso("p", listOf(aEst(0.0), aEst(100.0)), quota = 40.0, passoFoto = 10.0)
        val (dopo, esito) = regolaImportato(piatto, quota = 70.0, passo = 20.0, modo = ModoScatto.PER_PUNTO, terreno = null)
        assertEquals(Regolazione.Libera, esito)
        assertEquals(70.0, dopo.quota, 0.01); assertEquals(6, dopo.punti.size)
    }

    // ---------------------------------------------------------------- la scatola nera

    @Test
    fun `il registro del volo e un CSV che si rilegge, senza a capo ne punti e virgola nel testo`() {
        val riga = RegistroVolo.riga(12_345, "stato", "IN_VOLO", 2, 7, 3, 3, 0, 14.96, PuntoVolo(41.3985876, 14.9736722), 81, true, false, 220,
                                     "missione in corso; tutto\nbene")
        val campi = riga.split(";")
        assertEquals(RegistroVolo.INTESTAZIONE.split(";").size, campi.size)
        assertEquals(listOf("12345", "stato", "IN_VOLO", "2", "7", "3", "3", "0", "15.0", "41.3985876", "14.9736722", "81", "1", "0", "220"), campi.dropLast(1))
        assertEquals("missione in corso, tutto bene", campi.last())
    }

    @Test
    fun `una riga al secondo, gli eventi subito, e il file sta nella cartella della sessione`() {
        val radice = File(System.getProperty("java.io.tmpdir"), "p3d-voli-${System.nanoTime()}")
        try {
            val r = RegistroVolo(radice)
            val f = r.apri("SESSIONE-1", "test8 · 7 punti", adesso = 1_000_000)!!
            val t = Telemetria(quota = 15.0, posizione = base, inVolo = true)
            val m = StatoMissione(fase = FaseMissione.IN_VOLO, punti = 7, raggiunto = 0)
            r.telemetria(t, m, 0, 0, adesso = 1_000_100)
            r.telemetria(t, m, 0, 0, adesso = 1_000_600)             // mezzo secondo dopo: non si scrive
            r.evento("waypoint", "raggiunto 2 di 7", adesso = 1_000_700)
            r.telemetria(t, m.copy(raggiunto = 1), 1, 0, adesso = 1_001_200)
            r.chiudi("a terra")
            val righe = f.readLines()
            assertEquals(RegistroVolo.INTESTAZIONE, righe.first())
            assertEquals(listOf("avvio", "stato", "waypoint", "stato", "fine"), righe.drop(1).map { it.split(";")[1] })
            assertEquals(listOf(f), r.della("SESSIONE-1"))
            assertEquals(f, r.ultimo())
            assertTrue(f.name.matches(Regex("""volo-\d{8}-\d{6}\.csv""")))
        } finally { radice.deleteRecursively() }
    }
}
