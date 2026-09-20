package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.IOException

/**
 * Lo stato della sessione che si sta guardando. Dal campo (video del 2026-09-20): aprendo una
 * sessione il blocco «Sul Mac: fatto…» compariva e spariva di continuo, e mostrava i numeri di un
 * altro progetto. Qui si prova la parte che decide che cosa mostrare dopo ogni richiesta.
 */
class StatoSeguitoTest {
    private fun stato(status: String, camere: Int? = null) =
        StatoServer(status, null, 100.0, camere, 16, 235747, null, "metashape")

    @Test
    fun `se il server risponde si mostra quel che dice`() {
        val nuovo = stato("done", 13)
        assertEquals(nuovo, statoDopoLaRichiesta(stato("processing"), Result.success(nuovo)))
        assertEquals(nuovo, statoDopoLaRichiesta(null, Result.success(nuovo)))
    }

    @Test
    fun `una richiesta fallita non fa sparire quel che c'era`() {
        val prima = stato("done", 13)
        assertEquals(prima, statoDopoLaRichiesta(prima, Result.failure(IOException("timeout"))))
        assertEquals(prima, statoDopoLaRichiesta(prima, Result.failure(ServerException(503, "occupato"))))
        assertEquals(prima, statoDopoLaRichiesta(prima, null))                 // nessun server, adesso
    }

    @Test
    fun `una sessione che il server non conosce non ha uno stato`() {
        assertNull(statoDopoLaRichiesta(stato("done", 13), Result.failure(ServerException(404, "Sessione sconosciuta"))))
        assertNull(statoDopoLaRichiesta(null, Result.failure(IOException("timeout"))))
    }
}
