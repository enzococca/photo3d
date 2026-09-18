package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Che cosa la app dice ad alta voce mentre il drone vola, e che cosa invece si tiene. */
class AnnunciTest {
    private val fermo = StatoVolo(fase = FaseMissione.PRONTA, punti = 20, batteria = 95, satelliti = 14)
    private val inVolo = fermo.copy(fase = FaseMissione.IN_VOLO, inVolo = true, conPosizione = true)

    @Test
    fun `al primo giro non si dice niente`() {
        // altrimenti aprendo la schermata partirebbe una filastrocca di stati già vecchi
        assertEquals(emptyList<Annuncio>(), annunci(null, inVolo))
    }

    @Test
    fun `al decollo si dice se il punto di casa c'e`() {
        assertEquals(listOf(Annuncio.DecolloSenzaCasa), annunci(fermo, inVolo))
        assertEquals(listOf(Annuncio.DecolloConCasa), annunci(fermo, inVolo.copy(conCasa = true)))
        // e se la casa arriva dopo, si dice appena arriva
        assertEquals(listOf(Annuncio.CasaRegistrata), annunci(inVolo, inVolo.copy(conCasa = true)))
        assertTrue(urgente(Annuncio.DecolloSenzaCasa))
    }

    @Test
    fun `rientro, atterraggio e fine tratta`() {
        assertEquals(listOf(Annuncio.Rientro), annunci(inVolo, inVolo.copy(rientro = true)))
        assertEquals(emptyList<Annuncio>(), annunci(inVolo.copy(rientro = true), inVolo.copy(rientro = true)))
        assertEquals(listOf(Annuncio.Atterrato), annunci(inVolo, inVolo.copy(inVolo = false)))
        assertEquals(listOf(Annuncio.TrattaFinita(20)),
                     annunci(inVolo, inVolo.copy(fase = FaseMissione.FINITA)))
    }

    @Test
    fun `i guai si dicono, e passano avanti`() {
        val rotto = inVolo.copy(fase = FaseMissione.INTERROTTA, messaggio = "segnale perso")
        assertEquals(listOf(Annuncio.Interrotta("segnale perso")), annunci(inVolo, rotto))
        assertTrue(urgente(Annuncio.Interrotta("x")))
        // un messaggio nuovo mentre vola è un problema da dire, ma solo se è davvero un guaio
        assertEquals(listOf(Annuncio.Problema("vento forte")),
                     annunci(inVolo, inVolo.copy(messaggio = "vento forte", problema = true)))
        // al decollo l'app scrive «missione in corso» e «scatto avviato»: non sono problemi
        assertEquals(emptyList<Annuncio>(),
                     annunci(inVolo, inVolo.copy(messaggio = "Missione in corso")))
        assertEquals(emptyList<Annuncio>(),
                     annunci(inVolo, inVolo.copy(messaggio = "Scatto ogni 3 s avviato")))
        // la posizione che sparisce è grave: la mappa non lo segue più e il conteggio si ferma
        assertEquals(listOf(Annuncio.PosizionePersa), annunci(inVolo, inVolo.copy(conPosizione = false)))
        assertTrue(urgente(Annuncio.PosizionePersa))
    }

    @Test
    fun `la batteria si annuncia alle soglie, una volta sola`() {
        assertEquals(emptyList<Annuncio>(), annunci(inVolo.copy(batteria = 60), inVolo.copy(batteria = 55)))
        assertEquals(listOf(Annuncio.Batteria(50)), annunci(inVolo.copy(batteria = 52), inVolo.copy(batteria = 49)))
        assertEquals(emptyList<Annuncio>(), annunci(inVolo.copy(batteria = 49), inVolo.copy(batteria = 48)))
        assertEquals(listOf(Annuncio.Batteria(20)), annunci(inVolo.copy(batteria = 21), inVolo.copy(batteria = 19)))
        assertTrue(urgente(Annuncio.Batteria(20)))
        // a terra non si parla di batteria
        assertEquals(emptyList<Annuncio>(),
                     annunci(fermo.copy(batteria = 52), fermo.copy(batteria = 49)))
        // e una batteria che risale (cambio pacco) non annuncia niente
        assertEquals(emptyList<Annuncio>(), annunci(inVolo.copy(batteria = 19), inVolo.copy(batteria = 100)))
    }

    @Test
    fun `i satelliti pochi si dicono una volta sola`() {
        assertEquals(listOf(Annuncio.PochiSatelliti(5)), annunci(inVolo, inVolo.copy(satelliti = 5)))
        assertEquals(emptyList<Annuncio>(),
                     annunci(inVolo.copy(satelliti = 5), inVolo.copy(satelliti = 6)))
        // tornati buoni e poi di nuovo pochi: si ridice
        assertEquals(listOf(Annuncio.PochiSatelliti(4)),
                     annunci(inVolo.copy(satelliti = 12), inVolo.copy(satelliti = 4)))
    }

    @Test
    fun `l'otturatore suona sugli scatti veri contati dalla camera`() {
        val volo = inVolo.copy(scattiFatti = 4)
        assertEquals(listOf(Annuncio.Scatti(2)), annunci(volo, volo.copy(scattiFatti = 6)))
        assertEquals(emptyList<Annuncio>(), annunci(volo, volo))
        // il conto che si azzera (nuova tratta) non fa suonare niente
        assertEquals(emptyList<Annuncio>(), annunci(volo, volo.copy(scattiFatti = 0)))
        // e se la camera li conta, i waypoint non suonano più: sennò si sentirebbe doppio
        val perPunto = inVolo.copy(scattoPerPunto = true, raggiunto = 3, scattiFatti = 4)
        assertEquals(listOf(Annuncio.Scatti(1)),
                     annunci(perPunto, perPunto.copy(raggiunto = 5, scattiFatti = 5)))
    }

    @Test
    fun `lo scatto fa rumore solo quando c'e uno scatto per punto`() {
        val perPunto = inVolo.copy(scattoPerPunto = true, raggiunto = 3)
        assertEquals(listOf(Annuncio.Scatti(2)), annunci(perPunto, perPunto.copy(raggiunto = 5)))
        assertEquals(emptyList<Annuncio>(), annunci(perPunto, perPunto))
        // a intervallo gli scatti non seguono i waypoint: niente rumore finto
        val aTempo = inVolo.copy(scattoPerPunto = false, raggiunto = 3)
        assertEquals(emptyList<Annuncio>(), annunci(aTempo, aTempo.copy(raggiunto = 5)))
        // e a terra nemmeno
        val aTerra = perPunto.copy(fase = FaseMissione.PRONTA)
        assertEquals(emptyList<Annuncio>(), annunci(aTerra, aTerra.copy(raggiunto = 4)))
    }
}

/** Il rientro automatico quando la batteria scende: deve scattare, ma non di soprassalto. */
class RientroAutomaticoTest {
    @Test
    fun `sotto la soglia, in volo, si rientra`() {
        assertTrue(rientroAutomaticoDaAvviare(19, 20, inVolo = true, giaInRientro = false, annullatoDallUtente = false))
        assertTrue(rientroAutomaticoDaAvviare(20, 20, inVolo = true, giaInRientro = false, annullatoDallUtente = false))
    }

    @Test
    fun `sopra la soglia non si fa niente`() {
        assertEquals(false, rientroAutomaticoDaAvviare(21, 20, true, giaInRientro = false, annullatoDallUtente = false))
        assertEquals(false, rientroAutomaticoDaAvviare(null, 20, true, giaInRientro = false, annullatoDallUtente = false))
    }

    @Test
    fun `a terra, gia in rientro o annullato dall'utente non si insiste`() {
        assertEquals(false, rientroAutomaticoDaAvviare(10, 20, inVolo = false, giaInRientro = false, annullatoDallUtente = false))
        assertEquals(false, rientroAutomaticoDaAvviare(10, 20, inVolo = true, giaInRientro = true, annullatoDallUtente = false))
        assertEquals(false, rientroAutomaticoDaAvviare(10, 20, inVolo = true, giaInRientro = false, annullatoDallUtente = true))
    }

    @Test
    fun `con la soglia a zero il rientro automatico e spento`() {
        assertEquals(false, rientroAutomaticoDaAvviare(5, 0, inVolo = true, giaInRientro = false, annullatoDallUtente = false))
    }
}
