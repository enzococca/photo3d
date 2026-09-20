package com.enzo.photo3d

import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** «Sessioni sul computer»: le elaborazioni che stanno sul server si adottano anche sul telefono, come su iPhone. */
class SessioniDalServerTest {
    private val risposta = JSONArray("""[
      {"id":"0F1B2C3D-0000-4000-8000-000000000001","name":"Tell Tuqan volo 1","createdAt":"2026-09-20T08:00:00Z","preset":"high",
       "status":"done","progress":100,"stage":"done","error":null,"device":"DJI Mini 4 Pro","engine":"metashape","photoCount":103},
      {"id":"0f1b2c3d-0000-4000-8000-000000000002","name":"Vaso","createdAt":"2026-09-19T10:00:00Z","preset":"medium",
       "status":"processing","progress":40,"stage":"buildDepthMaps","error":null,"device":"iPhone 17 Pro","engine":null,"photoCount":16},
      {"name":"senza id"}
    ]""")

    @Test
    fun `si leggono nome, stato, foto e di chi sono, senza la stringa null`() {
        val lista = SessioneServer.nuove(risposta, emptyList())
        assertEquals(listOf("Tell Tuqan volo 1", "Vaso"), lista.map { it.nome })        // quella senza id si scarta
        assertEquals(103, lista[0].foto)
        assertEquals("done", lista[0].stato)
        assertNull(lista[1].motore)                                                    // null vero, non «null»
        assertTrue(lista[0].diDrone)
        assertFalse(lista[1].diDrone)
    }

    @Test
    fun `quelle che il telefono ha gia non si ripropongono, maiuscole o no`() {
        val mia = Sessione(id = "0F1B2C3D-0000-4000-8000-000000000002", nome = "Vaso")
        assertEquals(listOf("Tell Tuqan volo 1"), SessioneServer.nuove(risposta, listOf(mia)).map { it.nome })
    }

    @Test
    fun `adottata tiene l'id del server, non ha foto qui e dice quante ce ne sono la`() {
        val s = SessioneServer.nuove(risposta, emptyList())[0].adottata()
        assertEquals("0F1B2C3D-0000-4000-8000-000000000001", s.id)
        assertEquals(Sessione.DRONE, s.tipo)
        assertEquals("uploaded", s.stato)
        assertTrue(s.foto.isEmpty())
        assertEquals(103, s.quanteFoto)
        // e si salva e si rilegge uguale: è così che resta nell'elenco
        val riletta = Sessione.da(s.json())
        assertEquals(103, riletta.fotoSulServer)
        assertEquals("high", riletta.preset)
        val oggetto = SessioneServer.nuove(risposta, emptyList())[1].adottata()
        assertEquals(Sessione.OGGETTO, oggetto.tipo)
        assertEquals("metashape", oggetto.engine)                                      // motore mancante: quello di serie
    }
}
