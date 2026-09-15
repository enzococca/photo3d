package com.enzo.photo3d

import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Il telecomando DJI arriva via USB come accessorio: l'app deve dichiararsi per riceverlo,
 *  altrimenti Android non chiede il permesso e l'SDK non lo vede mai. */
class UsbTest {
    private fun manifesto() = listOf(File("src/main/AndroidManifest.xml"), File("app/src/main/AndroidManifest.xml"))
        .first { it.exists() }.readText()

    @Test
    fun lAppRiceveIlTelecomandoDji() {
        val m = manifesto()
        assertTrue(m.contains("android:name=\".UsbAttachActivity\""))
        assertTrue(m.contains("android.hardware.usb.action.USB_ACCESSORY_ATTACHED"))
        assertTrue("il filtro dei telecomandi DJI", m.contains("android:resource=\"@xml/accessory_filter\""))
    }
}
