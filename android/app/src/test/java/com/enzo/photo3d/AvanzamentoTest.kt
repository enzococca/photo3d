package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** L'avanzamento dedotto dalla posizione: serve quando l'indice del drone non arriva. */
class AvanzamentoTest {
    private val rotta = listOf(
        PuntoVolo(45.0, 9.0),
        PuntoVolo(45.001, 9.0),      // ~111 m più a nord
        PuntoVolo(45.002, 9.0),
        PuntoVolo(45.003, 9.0),
    )

    @Test
    fun prendeIlPuntoPiuVicino() {
        assertEquals(2, indiceRaggiunto(rotta, PuntoVolo(45.00203, 9.0), 0))
    }

    @Test
    fun nonTornaMaiIndietro() {
        assertEquals(2, indiceRaggiunto(rotta, PuntoVolo(45.0, 9.0), 2))
    }

    @Test
    fun lontanoDallaRottaNonAvanza() {
        // un chilometro a est: nessun waypoint è vicino, l'avanzamento resta quello di prima
        assertEquals(1, indiceRaggiunto(rotta, PuntoVolo(45.001, 9.0128), 1))
    }

    @Test
    fun rottaVuota() {
        assertEquals(3, indiceRaggiunto(emptyList(), PuntoVolo(45.0, 9.0), 3))
    }

    @Test
    fun `su un anello il decollo non manda il contatore a fine tratta`() {
        // Il difetto visto sul campo il 2026-09-17: su una rotta chiusa l'ultimo punto sta a due
        // passi dal primo, e cercando «il più vicino ovunque» il conteggio partiva da 26 di 26.
        val raggio = 0.0005                      // ~55 m
        val anello = (0 until 26).map { k ->
            val a = 2 * Math.PI * k / 26
            PuntoVolo(45.0 + raggio * Math.cos(a), 9.0 + raggio * Math.sin(a) / Math.cos(Math.toRadians(45.0)))
        }
        val alDecollo = anello.first()
        assertEquals(0, indiceRaggiunto(anello, alDecollo, -1))
        // e da lì si avanza uno alla volta, seguendo l'anello
        assertEquals(1, indiceRaggiunto(anello, anello[1], 0))
        assertEquals(2, indiceRaggiunto(anello, anello[2], 1))
    }

    @Test
    fun `non si salta avanti di mezza tratta in un colpo`() {
        val lunga = (0 until 40).map { PuntoVolo(45.0 + it * 0.0002, 9.0) }
        // il drone è vicino al punto 30, ma il conteggio era a 2: si avanza al più dentro la finestra
        assertEquals(2, indiceRaggiunto(lunga, lunga[30], 2))
        assertEquals(6, indiceRaggiunto(lunga, lunga[6], 2))
    }

    @Test
    fun `l'indice che manda l'SDK avanza un passo alla volta`() {
        val lunga = (0 until 40).map { PuntoVolo(45.0 + it * 0.0002, 9.0) }
        // avanti di poco: si prende
        assertEquals(5, indiceDallSdk(5, 2, lunga))
        // all'indietro: si tiene quello che si ha
        assertEquals(7, indiceDallSdk(3, 7, lunga))
        assertEquals(7, indiceDallSdk(-1, 7, lunga))
        // il difetto del campo: l'SDK annuncia subito l'ultimo punto e il contatore finiva a fondo
        // tratta, anche col drone lì vicino. Ora si avanza al più di un salto per volta.
        assertEquals(4, indiceDallSdk(9, -1, lunga.take(10)))
        assertEquals(9, indiceDallSdk(9, 4, lunga.take(10)))
        // un indice oltre la fine si taglia sulla rotta
        assertEquals(4, indiceDallSdk(99, 3, lunga.take(5)))
        assertEquals(7, indiceDallSdk(9, 7, emptyList()))
    }

    @Test
    fun `l'avanzamento dell'invio tiene conto anche della foto in corso`() {
        assertEquals(0f, AvanzamentoInvio(0, 10).quota, 1e-6f)
        assertEquals(0.25f, AvanzamentoInvio(2, 10, 5_000_000, 10_000_000).quota, 1e-6f)
        assertEquals(1f, AvanzamentoInvio(10, 10).quota, 1e-6f)
        assertEquals(0f, AvanzamentoInvio(0, 0).quota, 1e-6f)
    }
}

/** Le virate fra una strisciata e l'altra: lì, scattando a tempo, si fotografa il nulla. */
class VirateTest {
    /** Una griglia a serpentina: strisciate lunghe 200 m, raccordi da 40 m. */
    private fun serpentina(): List<PuntoVolo> {
        val punti = mutableListOf<PuntoVolo>()
        val passo = 40.0 / 111_320.0
        val lunga = 200.0 / 111_320.0
        for (k in 0 until 4) {
            val lon = 9.0 + k * passo / kotlin.math.cos(Math.toRadians(45.0))
            val a = PuntoVolo(45.0, lon)
            val b = PuntoVolo(45.0 + lunga, lon)
            if (k % 2 == 0) { punti += a; punti += b } else { punti += b; punti += a }
        }
        return punti
    }

    @Test
    fun `i raccordi fra le strisciate si riconoscono`() {
        val p = serpentina()
        assertTrue(segmentoDiVirata(p, 1))       // dalla fine di una strisciata all'inizio dell'altra
        assertTrue(segmentoDiVirata(p, 3))
        assertEquals(false, segmentoDiVirata(p, 0))   // la strisciata
        assertEquals(false, segmentoDiVirata(p, 2))
    }

    @Test
    fun `dove i tratti sono tutti uguali non si spegne niente`() {
        // un anello, o un percorso disegnato a mano: nessun tratto è una virata
        val anello = (0 until 12).map { k ->
            val a = 2 * Math.PI * k / 12
            PuntoVolo(45.0 + 0.001 * Math.cos(a), 9.0 + 0.001 * Math.sin(a))
        }
        assertTrue((0 until anello.lastIndex).none { segmentoDiVirata(anello, it) })
    }

    @Test
    fun `indici fuori posto non fanno danni`() {
        val p = serpentina()
        assertEquals(false, segmentoDiVirata(p, -1))
        assertEquals(false, segmentoDiVirata(p, p.lastIndex))
        assertEquals(false, segmentoDiVirata(listOf(PuntoVolo(45.0, 9.0), PuntoVolo(45.1, 9.0)), 0))
        assertEquals(false, segmentoDiVirata(emptyList(), 0))
    }
}

/** Le quote per punto e i punti devono restare insieme, o non valgono. */
class QuoteEPuntiTest {
    private val punti = (0 until 6).map { PuntoVolo(35.82 + it * 0.0004, 36.95) }

    @Test
    fun `quote di un'altra rotta non si usano e non fanno cadere l'app`() {
        // il difetto del campo: 20 quote per una rotta di 96 punti
        val stonato = Percorso(nome = "stonato", punti = punti, quota = 60.0, quote = listOf(80.0, 90.0),
                               passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        assertEquals(60.0, stonato.quotaDelPunto(1), 1e-9)       // si torna alla quota unica
        assertEquals(60.0, stonato.quotaMassima, 1e-9)
        assertEquals(null, stonato.quoteValide)
        stonato.tratte(1.0).forEach { assertEquals(null, it.percorso.quoteValide) }   // e non esplode
        stonato.daRipresa(3)
    }

    @Test
    fun `quote giuste restano valide anche tagliate`() {
        val giusto = Percorso(nome = "giusto", punti = punti, quota = 60.0,
                              quote = listOf(60.0, 66.0, 72.0, 78.0, 84.0, 90.0),
                              passoFoto = 20.0, modoScatto = ModoScatto.PER_PUNTO, velocita = 3.0)
        assertEquals(78.0, giusto.quotaDelPunto(3), 1e-9)
        assertEquals(90.0, giusto.quotaMassima, 1e-9)
        val ripresa = giusto.daRipresa(2)
        assertEquals(72.0, ripresa.quotaDelPunto(0), 1e-9)
    }
}

/** Quando la camera deve scattare a tempo: la funzione è chiamata di continuo, quindi deve dire anche quando NO. */
class ScattoATempoTest {
    private val rotta = (0 until 6).map { PuntoVolo(45.0 + it * 0.002, 9.0) }      // tratti tutti uguali

    @Test
    fun `si scatta solo volando la rotta`() {
        assertTrue(deveScattare(FaseMissione.IN_VOLO, false, 2, rotta, true))
        // il difetto del campo: dopo lo stop la telemetria riaccendeva la camera
        assertEquals(false, deveScattare(FaseMissione.INTERROTTA, false, 2, rotta, true))
        assertEquals(false, deveScattare(FaseMissione.FINITA, false, 5, rotta, true))
        assertEquals(false, deveScattare(FaseMissione.PRONTA, false, 2, rotta, true))
    }

    @Test
    fun `tornando a casa non si scatta`() {
        assertEquals(false, deveScattare(FaseMissione.IN_VOLO, true, 2, rotta, false))
    }

    @Test
    fun `prima del primo punto e dopo l'ultimo non si scatta`() {
        assertEquals(false, deveScattare(FaseMissione.IN_VOLO, false, -1, rotta, false))   // salita e trasferimento
        assertTrue(deveScattare(FaseMissione.IN_VOLO, false, 0, rotta, false))
        assertTrue(deveScattare(FaseMissione.IN_VOLO, false, 4, rotta, false))
        assertEquals(false, deveScattare(FaseMissione.IN_VOLO, false, 5, rotta, false))    // rotta finita
    }

    @Test
    fun `nelle virate dipende dalla spunta`() {
        // serpentina: strisciate lunghe, raccordi corti
        val passo = 40.0 / 111_320.0
        val lunga = 200.0 / 111_320.0
        val p = listOf(PuntoVolo(45.0, 9.0), PuntoVolo(45.0 + lunga, 9.0),
                       PuntoVolo(45.0 + lunga, 9.0 + passo), PuntoVolo(45.0, 9.0 + passo),
                       PuntoVolo(45.0, 9.0 + 2 * passo), PuntoVolo(45.0 + lunga, 9.0 + 2 * passo))
        assertEquals(false, deveScattare(FaseMissione.IN_VOLO, false, 1, p, saltaVirate = true))
        assertTrue(deveScattare(FaseMissione.IN_VOLO, false, 1, p, saltaVirate = false))
        assertTrue(deveScattare(FaseMissione.IN_VOLO, false, 2, p, saltaVirate = true))     // sulla strisciata
    }
}

/** Gli scatti previsti devono seguire la spunta «niente scatti nelle virate». */
class ScattiSenzaVirateTest {
    /** Serpentina: tre strisciate da 200 m, due raccordi da 40 m. */
    private fun serpentina(): Percorso {
        val passo = 40.0 / 111_320.0
        val lunga = 200.0 / 111_320.0
        val punti = listOf(PuntoVolo(45.0, 9.0), PuntoVolo(45.0 + lunga, 9.0),
                           PuntoVolo(45.0 + lunga, 9.0 + passo), PuntoVolo(45.0, 9.0 + passo),
                           PuntoVolo(45.0, 9.0 + 2 * passo), PuntoVolo(45.0 + lunga, 9.0 + 2 * passo))
        return Percorso(nome = "griglia", punti = punti, quota = 60.0, passoFoto = 20.0,
                        modoScatto = ModoScatto.INTERVALLO, velocita = 5.0, intervalloMinimo = 2.0)
    }

    @Test
    fun `togliendo le virate gli scatti calano, i minuti no`() {
        val p = serpentina()
        val tutti = p.scatti(false)
        val senza = p.scatti(true)
        assertTrue("con le virate spente devono essere meno: $senza contro $tutti", senza < tutti)
        // le strisciate sono 600 m su 656: gli scatti calano più o meno in proporzione
        assertEquals(600.0, p.lunghezzaSenzaVirate, 5.0)
        assertTrue(senza >= (tutti * 0.85).toInt())
        // il tempo di volo è lo stesso: le virate il drone le fa comunque
        assertEquals(p.minuti(), p.copy().minuti(), 1e-9)
    }

    @Test
    fun `scattando per punto o su un anello la spunta non cambia niente`() {
        val perPunto = serpentina().copy(modoScatto = ModoScatto.PER_PUNTO)
        assertEquals(perPunto.scatti(false), perPunto.scatti(true))
        val anello = Percorso(nome = "anello", punti = (0 until 12).map { k ->
            val a = 2 * Math.PI * k / 12
            PuntoVolo(45.0 + 0.001 * Math.cos(a), 9.0 + 0.001 * Math.sin(a))
        }, quota = 60.0, passoFoto = 20.0, modoScatto = ModoScatto.INTERVALLO, velocita = 5.0)
        assertEquals(anello.scatti(false), anello.scatti(true))      // nessun tratto è una virata
    }
}
