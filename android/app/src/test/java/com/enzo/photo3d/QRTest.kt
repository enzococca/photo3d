package com.enzo.photo3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Il QR della finestra del server: indirizzo, porta e token, anche con i trattini codificati. */
class QRTest {
    @Test
    fun ilTokenConITrattiniCodificatiSiDecodifica() {
        val letto = QRLettura.leggi("http://192.168.1.81:8765?t=550e8400%2De29b%2D41d4%2Da716%2D446655440000")!!
        assertEquals("192.168.1.81", letto.host); assertEquals(8765, letto.porta)
        assertEquals("550e8400-e29b-41d4-a716-446655440000", letto.token)
    }

    @Test
    fun ilTokenInChiaroRestaUguale() {
        assertEquals("abc-def", QRLettura.leggi("192.168.1.81:8765?t=abc-def")!!.token)
        assertNull(QRLettura.leggi("192.168.1.81:8765")!!.token)
        assertEquals("https://xyz.trycloudflare.com", QRLettura.leggi("https://xyz.trycloudflare.com?t=k%2D1")!!.host)
    }
}
