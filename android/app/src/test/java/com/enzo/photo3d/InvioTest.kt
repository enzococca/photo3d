package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Test

/** L'invio delle foto al computer: riprende da dove si era fermato, e l'avanzamento conta i byte di tutto l'invio. */
class InvioTest {
    private val locali = listOf("IMG_0001.jpg" to 4_000_000L, "IMG_0002.jpg" to 3_900_000L, "IMG_0003.jpg" to 4_100_000L)

    @Test
    fun `la prima volta si manda tutto`() {
        assertEquals(locali.map { it.first }, daInviare(locali, emptyMap()))
    }

    @Test
    fun `dopo un'interruzione si mandano solo quelle che mancano o sono arrivate a meta`() {
        val sulServer = mapOf("IMG_0001.jpg" to 4_000_000L, "IMG_0002.jpg" to 1_250_000L)       // la 2 si era fermata a metà
        assertEquals(listOf("IMG_0002.jpg", "IMG_0003.jpg"), daInviare(locali, sulServer))
    }

    @Test
    fun `se il computer le ha gia tutte non si rimanda niente`() {
        assertEquals(emptyList<String>(), daInviare(locali, locali.toMap() + ("IMG_0099.jpg" to 1L)))
    }

    @Test
    fun `con piu foto insieme la barra segue i byte di tutto l'invio`() {
        assertEquals(0.5f, AvanzamentoInvio(fatte = 3, totale = 31, byteFatti = 60_000_000, byteTotali = 120_000_000, suTutto = true).quota, 0.001f)
        assertEquals(0f, AvanzamentoInvio(0, 31, 0, 0, suTutto = true).quota, 0.001f)
        // quella di prima (una foto alla volta) resta com'era
        assertEquals(0.25f, AvanzamentoInvio(fatte = 1, totale = 4).quota, 0.001f)
        assertEquals(0.375f, AvanzamentoInvio(fatte = 1, totale = 4, byteFatti = 2_000_000, byteTotali = 4_000_000).quota, 0.001f)
    }
}
