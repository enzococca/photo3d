package com.enzo.photo3d

import android.app.Activity
import android.content.Intent
import android.os.Bundle

/** Riceve l'aggancio del telecomando DJI via USB e porta in primo piano l'app.
 *  Senza un'attività che dichiari USB_ACCESSORY_ATTACHED col filtro dei telecomandi DJI, Android
 *  non propone mai Photo3D né le dà il permesso sull'accessorio: l'SDK non vede il telecomando e
 *  la schermata Drone resta su «Collega il telefono al telecomando». È lo schema dell'esempio
 *  ufficiale di DJI (UsbAttachActivity), ma senza svuotare il task: una sessione aperta resta dov'è. */
class UsbAttachActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        startActivity(Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT))
        finish()
    }
}
