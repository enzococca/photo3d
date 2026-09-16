package com.enzo.photo3d

import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Il telefono sta orizzontale nella pinza del telecomando: la schermata Drone deve chiedere
 *  l'orizzontale da sola, e l'app deve gestire la rotazione senza essere ricreata. */
class OrientamentoTest {
    private fun file(nome: String) = listOf(File(nome), File("app/$nome")).first { it.exists() }.readText()

    @Test
    fun laSchermataDroneChiedeLOrizzontale() {
        val s = file("src/main/java/com/enzo/photo3d/SchermataDrone.kt")
        assertTrue(s.contains("SCREEN_ORIENTATION_SENSOR_LANDSCAPE"))
        assertTrue("torna libero all'uscita", s.contains("SCREEN_ORIENTATION_UNSPECIFIED"))
    }

    @Test
    fun laRotazioneNonRicreaLApp() {
        val m = file("src/main/AndroidManifest.xml")
        assertTrue(m.contains("android:configChanges=\"orientation|screenSize"))
    }
}
