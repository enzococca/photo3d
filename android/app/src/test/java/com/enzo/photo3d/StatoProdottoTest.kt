package com.enzo.photo3d

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** «Collegato» solo con un drone vero: UNRECOGNIZED è il telecomando senza drone. */
class StatoProdottoTest {
    @Test
    fun unDroneVeroERiconosciuto() {
        assertTrue(droneRiconosciuto("DJI_MINI_4_PRO"))
        assertTrue(droneRiconosciuto("dji_mini_3"))
    }

    @Test
    fun ilTelecomandoSenzaDroneNo() {
        assertFalse(droneRiconosciuto("UNRECOGNIZED"))
        assertFalse(droneRiconosciuto("UNKNOWN"))
        assertFalse(droneRiconosciuto("NOT_SUPPORTED_3"))
        assertFalse(droneRiconosciuto(null))
        assertFalse(droneRiconosciuto(" "))
    }
}
