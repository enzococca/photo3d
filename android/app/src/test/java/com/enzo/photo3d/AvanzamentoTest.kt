package com.enzo.photo3d

import org.junit.Assert.assertEquals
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
}
