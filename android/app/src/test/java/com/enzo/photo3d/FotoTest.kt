package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Quali foto scaricare dalla scheda del drone: non quelle dei voli di ieri. */
class FotoTest {
    private val decollo = quandoInMillisecondi(2026, 9, 18, 10, 0, 0)!!
    private fun foto(nome: String, quando: Long?, byte: Long = 1000) = FotoDrone(nome, byte, quando)
    private val diOggi = listOf(
        foto("DJI_0101.JPG", quandoInMillisecondi(2026, 9, 18, 10, 2, 0)),
        foto("DJI_0102.JPG", quandoInMillisecondi(2026, 9, 18, 10, 5, 0)),
    )
    private val diIeri = listOf(
        foto("DJI_0001.JPG", quandoInMillisecondi(2026, 9, 17, 16, 0, 0)),
        foto("DJI_0002.JPG", quandoInMillisecondi(2026, 9, 17, 16, 1, 0)),
    )

    @Test
    fun `la data del drone diventa un istante`() {
        val t = quandoInMillisecondi(2026, 9, 18, 10, 30, 15)!!
        val c = java.util.Calendar.getInstance()
        c.timeInMillis = t
        assertEquals(2026, c.get(java.util.Calendar.YEAR))
        assertEquals(8, c.get(java.util.Calendar.MONTH))        // gennaio è 0
        assertEquals(18, c.get(java.util.Calendar.DAY_OF_MONTH))
        assertEquals(30, c.get(java.util.Calendar.MINUTE))
        // dati assurdi o mancanti: nessuna data, invece di un istante inventato
        assertNull(quandoInMillisecondi(null, 9, 18, 0, 0, 0))
        assertNull(quandoInMillisecondi(1999, 9, 18, 0, 0, 0))
        assertNull(quandoInMillisecondi(2026, 13, 18, 0, 0, 0))
    }

    @Test
    fun `si scaricano solo le foto del volo appena fatto`() {
        val s = scegliFoto(diIeri + diOggi, decollo, { false })
        assertEquals(listOf("DJI_0101.JPG", "DJI_0102.JPG"), s.daPrendere.map { it.nome })
        assertEquals(2, s.piuVecchie)
        assertEquals(0, s.giaPrese)
    }

    @Test
    fun `il margine perdona qualche minuto prima del decollo`() {
        // lo scatto di prova fatto tre minuti prima di premere Decolla non va perso
        val prova = foto("DJI_0100.JPG", quandoInMillisecondi(2026, 9, 18, 9, 57, 0))
        val s = scegliFoto(listOf(prova) + diOggi, decollo, { false })
        assertEquals(3, s.daPrendere.size)
        // ma mezz'ora prima è un altro volo
        val prima = foto("DJI_0099.JPG", quandoInMillisecondi(2026, 9, 18, 9, 20, 0))
        assertEquals(3, scegliFoto(listOf(prima) + diOggi + listOf(prova), decollo, { false }).daPrendere.size)
    }

    @Test
    fun `quelle gia su disco si saltano sempre`() {
        val s = scegliFoto(diOggi, decollo, { it.nome == "DJI_0101.JPG" })
        assertEquals(listOf("DJI_0102.JPG"), s.daPrendere.map { it.nome })
        assertEquals(1, s.giaPrese)
    }

    @Test
    fun `senza ora del decollo si prende tutto`() {
        val s = scegliFoto(diIeri + diOggi, null, { false })
        assertEquals(4, s.daPrendere.size)
        assertEquals(0, s.piuVecchie)
    }

    @Test
    fun `se nessuna foto ha la data non si butta via niente`() {
        // certe camere non datano i file: meglio scaricarne troppe che perderne
        val senzaData = listOf(foto("A.JPG", null), foto("B.JPG", null))
        val s = scegliFoto(senzaData, decollo, { false })
        assertEquals(2, s.daPrendere.size)
        assertEquals(2, s.senzaData)
        assertEquals(0, s.piuVecchie)
        // se invece qualcuna ce l'ha, quelle senza data si tengono comunque
        val miste = senzaData + diOggi + diIeri
        val m = scegliFoto(miste, decollo, { false })
        assertTrue(m.daPrendere.map { it.nome }.containsAll(listOf("A.JPG", "B.JPG", "DJI_0101.JPG")))
        assertEquals(2, m.piuVecchie)
    }
}

/** La rete di sicurezza: meglio scaricare troppo che tornare a casa senza foto. */
class FotoOrologioSfasatoTest {
    @Test
    fun `se il filtro lascerebbe zero foto si prendono tutte`() {
        // l'orologio della camera indietro di un giorno: senza rete di sicurezza il volo sparirebbe
        val decollo = quandoInMillisecondi(2026, 9, 18, 10, 0, 0)!!
        val scattate = listOf(
            FotoDrone("DJI_0001.JPG", 1000, quandoInMillisecondi(2026, 9, 17, 10, 2, 0)),
            FotoDrone("DJI_0002.JPG", 1000, quandoInMillisecondi(2026, 9, 17, 10, 3, 0)),
        )
        val s = scegliFoto(scattate, decollo, { false })
        assertEquals(2, s.daPrendere.size)
        assertTrue(s.preseTutte)
        assertEquals(0, s.piuVecchie)
    }

    @Test
    fun `se qualcosa resta, la rete non scatta`() {
        val decollo = quandoInMillisecondi(2026, 9, 18, 10, 0, 0)!!
        val miste = listOf(
            FotoDrone("VECCHIA.JPG", 1000, quandoInMillisecondi(2026, 9, 17, 10, 0, 0)),
            FotoDrone("NUOVA.JPG", 1000, quandoInMillisecondi(2026, 9, 18, 10, 1, 0)),
        )
        val s = scegliFoto(miste, decollo, { false })
        assertEquals(listOf("NUOVA.JPG"), s.daPrendere.map { it.nome })
        assertEquals(false, s.preseTutte)
    }

    @Test
    fun `senza foto nuove non si inventa niente`() {
        val decollo = quandoInMillisecondi(2026, 9, 18, 10, 0, 0)!!
        val s = scegliFoto(listOf(FotoDrone("A.JPG", 10, decollo)), decollo, { true })
        assertTrue(s.daPrendere.isEmpty())
        assertEquals(false, s.preseTutte)
        assertEquals(1, s.giaPrese)
    }
}

/** La scheda con dentro anche i voli vecchi, e i nomi che l'archivio non conserva. */
class FotoGiaPreseTest {
    private val decollo = quandoInMillisecondi(2026, 9, 18, 10, 0, 0)!!

    @Test
    fun `quelle gia prese in un giro precedente non tornano mai`() {
        // il caso del campo: 103 foto vecchie già importate, e l'archivio le ha rinominate
        val scheda = (1..103).map { FotoDrone("DJI_%04d.JPG".format(it), 1000, null) } +
                     (104..106).map { FotoDrone("DJI_%04d.JPG".format(it), 1000, null) }
        val prese = (1..103).map { "DJI_%04d.JPG".format(it) }.toSet()
        val s = scegliFoto(scheda, decollo, { it.nome in prese })
        assertEquals(listOf("DJI_0104.JPG", "DJI_0105.JPG", "DJI_0106.JPG"), s.daPrendere.map { it.nome })
        assertEquals(103, s.giaPrese)
    }

    @Test
    fun `con l'orologio sfasato si prendono le ultime quante ne ha contate la camera`() {
        // tutte datate ieri (camera sfasata): il filtro dell'ora lascerebbe zero
        val scheda = (1..50).map { k ->
            FotoDrone("DJI_%04d.JPG".format(k), 1000, quandoInMillisecondi(2026, 9, 17, 9, 0, k % 60))
        }
        val s = scegliFoto(scheda, decollo, { false }, scattiDelVolo = 6)
        assertEquals(6, s.daPrendere.size)
        assertEquals(listOf("DJI_0045.JPG", "DJI_0050.JPG"), listOf(s.daPrendere.first().nome, s.daPrendere.last().nome))
        assertTrue(s.preseTutte)
        assertEquals(44, s.piuVecchie)
    }

    @Test
    fun `senza conteggio della camera si torna a prendere tutto`() {
        val scheda = (1..5).map { FotoDrone("DJI_%04d.JPG".format(it), 1000, quandoInMillisecondi(2026, 9, 17, 9, 0, it)) }
        val s = scegliFoto(scheda, decollo, { false }, scattiDelVolo = 0)
        assertEquals(5, s.daPrendere.size)
        assertTrue(s.preseTutte)
    }

    @Test
    fun `se il volo e gia tutto scaricato non si dice «prese tutte»`() {
        val scheda = listOf(FotoDrone("DJI_0001.JPG", 1000, decollo))
        val s = scegliFoto(scheda, decollo, { true })
        assertTrue(s.daPrendere.isEmpty())
        assertEquals(false, s.preseTutte)
        assertEquals(1, s.giaPrese)
    }
}

