package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** I conti della vista di volo. */
class TelemetriaTest {
    @Test
    fun velocitaSulPiano() {
        assertEquals(5.0, velocitaOrizzontale(3.0, 4.0)!!, 1e-9)
        assertNull(velocitaOrizzontale(null, 4.0))
    }

    @Test
    fun tempoInMinutiESecondi() {
        assertEquals("2:05", tempoVolo(125))
        assertEquals("0:00", tempoVolo(0))
        assertEquals("—", tempoVolo(null))
    }

    @Test
    fun rientroSoloQuandoIlDroneStaTornando() {
        assertTrue(rientroInCorso("CRUISE"))
        assertTrue(rientroInCorso("ASCENDING"))
        assertFalse(rientroInCorso("IDLE"))
        assertFalse(rientroInCorso("COMPLETED"))
        assertFalse(rientroInCorso(null))
    }
}
