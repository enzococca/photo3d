package com.enzo.photo3d

import android.app.Application
import android.content.Context

/**
 * L'SDK DJI arriva compresso: le sue classi esistono solo dopo `Helper.install`, che va
 * chiamato qui, prima di qualunque altra cosa. Senza, al primo uso l'app cade con
 * "Didn't find class dji.v5.manager.SDKManager".
 */
class Photo3DApp : Application() {
    override fun attachBaseContext(base: Context) {
        super.attachBaseContext(base)
        if (BuildConfig.DRONE) {
            runCatching { com.cySdkyc.clx.Helper.install(this) }
        }
    }
}
