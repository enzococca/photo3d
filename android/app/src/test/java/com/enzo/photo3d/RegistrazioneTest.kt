package com.enzo.photo3d

import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** L'SDK DJI v5 si registra solo se l'app chiama registerApp() a inizializzazione finita:
 *  senza, la schermata Drone resta ferma su «Registrazione con DJI…». */
class RegistrazioneTest {
    private fun sorgente() = listOf(File("src/main/java/com/enzo/photo3d/Drone.kt"), File("app/src/main/java/com/enzo/photo3d/Drone.kt"))
        .first { it.exists() }.readText()

    @Test
    fun aInizializzazioneFinitaSiRegistra() {
        val s = sorgente()
        val i = s.indexOf("DJISDKInitEvent.INITIALIZE_COMPLETE")
        assertTrue("manca il controllo di INITIALIZE_COMPLETE", i >= 0)
        assertTrue("manca registerApp() dopo INITIALIZE_COMPLETE", s.indexOf("registerApp()", i) in i..(i + 400))
    }

    @Test
    fun conLaReteDiNuovoSiRiprova() {
        assertTrue(sorgente().contains("DJINetworkManager.getInstance().addNetworkStatusListener"))
    }
}
