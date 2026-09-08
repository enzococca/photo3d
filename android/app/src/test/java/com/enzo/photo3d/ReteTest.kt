package com.enzo.photo3d

import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Il server sul Mac è HTTP in chiaro: la configurazione di rete dell'app deve permetterlo,
 *  perché quella del GroundSDK di Parrot (stesso nome di risorsa) lo vieta a tutti tranne il drone. */
class ReteTest {
    private fun risorsa(nome: String) = listOf(File("src/main/res/xml/$nome"), File("app/src/main/res/xml/$nome")).first { it.exists() }

    @Test
    fun ilChiaroVersoIlMacEPermesso() {
        val xml = risorsa("network_security_config.xml").readText()
        assertTrue(xml.contains("<base-config cleartextTrafficPermitted=\"true\""))
        assertTrue("il drone Parrot resta raggiungibile", xml.contains("192.168.42.1"))
    }

    @Test
    fun ilManifestUsaLaNostraConfigurazione() {
        val manifesto = listOf(File("src/main/AndroidManifest.xml"), File("app/src/main/AndroidManifest.xml")).first { it.exists() }.readText()
        assertTrue(manifesto.contains("android:networkSecurityConfig=\"@xml/network_security_config\""))
        assertTrue(manifesto.contains("tools:replace=\"android:usesCleartextTraffic,android:networkSecurityConfig\""))
    }
}
