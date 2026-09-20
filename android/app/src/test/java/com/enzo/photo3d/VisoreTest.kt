package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** L'indirizzo del visore del modello: la pagina 3D che serve il Mac e che l'app apre. */
class VisoreTest {
    @Test
    fun `l'indirizzo porta sessione, nome e token`() {
        val url = VisoreModello.indirizzo(Servente("Mac di enzo", "192.168.1.81", 8765), "abc123", "S-1", "Tell Tuqan")
        assertEquals("http://192.168.1.81:8765/modello?sessione=S-1&nome=Tell+Tuqan&token=abc123", url)
    }

    @Test
    fun `col tunnel l'indirizzo e gia completo`() {
        val url = VisoreModello.indirizzo(Servente("tunnel", "https://esempio.trycloudflare.com/", 443), "", "S-2", "Prova")
        assertEquals("https://esempio.trycloudflare.com/modello?sessione=S-2&nome=Prova", url)
    }

    @Test
    fun `senza server non c'e niente da aprire`() {
        assertNull(VisoreModello.indirizzo(null, "abc", "S-3", "x"))
    }

    @Test
    fun `la pagina dei GCP si apre sulla sessione, col token e anche dal tunnel`() {
        val inRete = VisoreModello.indirizzoGcp(Servente("Mac", "192.168.1.20", 8765), "segreto", "ABC-1")
        assertEquals("http://192.168.1.20:8765/gcp?sessione=ABC-1&token=segreto", inRete)
        val daFuori = VisoreModello.indirizzoGcp(Servente("Mac", "https://casa.example.org/", 443), "", "ABC-1")
        assertEquals("https://casa.example.org/gcp?sessione=ABC-1", daFuori)
        assertNull(VisoreModello.indirizzoGcp(null, "segreto", "ABC-1"))
    }

    @Test
    fun `i caratteri strani non rompono l'indirizzo`() {
        val url = VisoreModello.indirizzo(Servente("m", "10.0.0.2", 8765), "a b&c", "S 4/5", "Città & dintorni")!!
        assertTrue(url.contains("sessione=S+4%2F5"))
        assertTrue(url.contains("token=a+b%26c"))
        assertTrue(url.contains("nome=Citt%C3%A0+%26+dintorni"))
    }
}

/** Lo stato della sessione letto dal server: mai la parola «null» in faccia all'utente. */
class StatoServerTest {
    @Test
    fun `un valore JSON nullo non diventa la stringa null`() {
        // org.json: optString su un valore nullo torna «null», ed è così che sul campo
        // l'app scriveva «Server: null» invece di dire com'era messa la sessione
        val j = org.json.JSONObject("""{"status": null, "stage": null, "progress": 0}""")
        val st = StatoServer.da(j)
        assertEquals("created", st.status)
        assertNull(st.stage)
    }

    @Test
    fun `gli stati del server hanno tutti una parola`() {
        val visti = listOf("created", "uploading", "queued", "processing", "done", "failed")
        assertEquals(visti.size, visti.map { nomeStato(it) }.toSet().size)   // uno diverso per ciascuno
        assertEquals(R.string.stato_sconosciuto, nomeStato("fantasia"))
        assertEquals(R.string.stato_sconosciuto, nomeStato(null))
        assertEquals(R.string.stato_fatto, nomeStato("done"))
    }

    @Test
    fun `a elaborazione riuscita non compare nessun errore`() {
        // il server manda "error": null quando è andato tutto bene: l'app mostrava «null» in rosso
        val j = org.json.JSONObject("""{"status": "done", "stage": "drone", "progress": 100,
                                        "error": null, "engine": null}""")
        val st = StatoServer.da(j)
        assertNull(st.error)
        assertNull(st.engine)
        assertEquals("done", st.status)
    }

    @Test
    fun `un errore vero si vede`() {
        val j = org.json.JSONObject("""{"status": "failed", "error": "poche foto allineate"}""")
        assertEquals("poche foto allineate", StatoServer.da(j).error)
    }

    @Test
    fun `lo stato vero passa intatto`() {
        val j = org.json.JSONObject("""{"status": "processing", "stage": "allineo", "progress": 42.5,
                                        "stats": {"camerasAligned": 30, "camerasTotal": 36, "faces": 100000}}""")
        val st = StatoServer.da(j)
        assertEquals("processing", st.status)
        assertEquals("allineo", st.stage)
        assertEquals(42.5, st.progress, 1e-9)
        assertEquals(30, st.camerasAligned)
        assertEquals(100000, st.faces)
    }
}
