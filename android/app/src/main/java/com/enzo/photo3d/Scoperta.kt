package com.enzo.photo3d

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

data class Servente(val nome: String, val host: String, val porta: Int)

/** Trova il server photo3d in rete (_photo3d._tcp) con NSD; in più c'è
 *  l'indirizzo manuale, salvato nelle preferenze, che vince su tutto. */
class Scoperta(private val context: Context) {
    private val prefs = context.getSharedPreferences("photo3d", Context.MODE_PRIVATE)
    private val trovato = MutableStateFlow<Servente?>(null)
    val servente: StateFlow<Servente?> = trovato
    private var nsd: NsdManager? = null
    private var ascoltatore: NsdManager.DiscoveryListener? = null

    var token: String
        get() = prefs.getString("token", "") ?: ""
        set(value) { prefs.edit().putString("token", value.trim()).apply() }

    var manuale: Servente?
        get() {
            val host = prefs.getString("host", null) ?: return null
            return Servente("manuale", host, prefs.getInt("porta", 8765))
        }
        set(value) {
            prefs.edit().apply {
                if (value == null) { remove("host"); remove("porta") }
                else { putString("host", value.host); putInt("porta", value.porta) }
            }.apply()
        }

    fun attuale(): Servente? = manuale ?: trovato.value

    fun avvia() {
        if (nsd != null) return
        val gestore = context.getSystemService(Context.NSD_SERVICE) as NsdManager
        nsd = gestore
        val a = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(tipo: String) {}
            override fun onDiscoveryStopped(tipo: String) {}
            override fun onStartDiscoveryFailed(tipo: String, errore: Int) {}
            override fun onStopDiscoveryFailed(tipo: String, errore: Int) {}
            override fun onServiceLost(info: NsdServiceInfo) { trovato.value = null }
            override fun onServiceFound(info: NsdServiceInfo) {
                gestore.resolveService(info, object : NsdManager.ResolveListener {
                    override fun onResolveFailed(i: NsdServiceInfo, errore: Int) {}
                    override fun onServiceResolved(i: NsdServiceInfo) {
                        val host = i.host?.hostAddress ?: return
                        trovato.value = Servente(i.serviceName, host, i.port)
                    }
                })
            }
        }
        ascoltatore = a
        runCatching { gestore.discoverServices("_photo3d._tcp", NsdManager.PROTOCOL_DNS_SD, a) }
    }

    fun ferma() {
        ascoltatore?.let { runCatching { nsd?.stopServiceDiscovery(it) } }
        ascoltatore = null
        nsd = null
    }
}
