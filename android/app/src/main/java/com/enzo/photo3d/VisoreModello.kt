package com.enzo.photo3d

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.ViewGroup
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import java.net.URLEncoder

/**
 * Il modello ricostruito, girabile col dito: la pagina 3D la serve il Mac (three.js sta dentro il
 * server, quindi funziona anche senza Internet) e qui si apre a schermo pieno. Su iOS c'è il
 * visore di SceneKit; su Android questo dà la stessa cosa — mesh, nuvola di punti, ricentra —
 * senza portarsi dentro un motore 3D e altri 20 MB di APK.
 */
class VisoreModello : Activity() {
    companion object {
        private const val INDIRIZZO = "indirizzo"
        private const val SCEGLI_FILE = 4711

        /** L'indirizzo della pagina del visore sul server, o null se non si sa a chi chiederlo. */
        fun indirizzo(servente: Servente?, token: String, idSessione: String, nome: String): String? {
            val s = servente ?: return null
            val base = if (s.host.contains("://")) s.host.trimEnd('/') else "http://${s.host}:${s.porta}"
            val q = StringBuilder("/modello?sessione=").append(URLEncoder.encode(idSessione, "UTF-8"))
            q.append("&nome=").append(URLEncoder.encode(nome, "UTF-8"))
            if (token.isNotBlank()) q.append("&token=").append(URLEncoder.encode(token, "UTF-8"))
            return base + q
        }

        /**
         * La pagina dei punti di controllo (GCP) di una sessione: si segnano sulle foto che stanno
         * già sul server, quindi serve solo dopo «Invia al Mac». È la stessa pagina che si apre dal
         * computer: qui si usa col dito, con lo zoom a due dita e il ritocco fine a frecce.
         */
        fun indirizzoGcp(servente: Servente?, token: String, idSessione: String): String? {
            val s = servente ?: return null
            val base = if (s.host.contains("://")) s.host.trimEnd('/') else "http://${s.host}:${s.porta}"
            val q = StringBuilder("/gcp?sessione=").append(URLEncoder.encode(idSessione, "UTF-8"))
            if (token.isNotBlank()) q.append("&token=").append(URLEncoder.encode(token, "UTF-8"))
            return base + q
        }

        fun apri(contesto: Context, indirizzo: String) {
            contesto.startActivity(Intent(contesto, VisoreModello::class.java).putExtra(INDIRIZZO, indirizzo))
        }
    }

    private var web: WebView? = null
    /** Chi aspetta il file scelto dall'utente: la pagina dei GCP importa il CSV del GNSS. */
    private var attesaFile: ValueCallback<Array<Uri>>? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(salvato: Bundle?) {
        super.onCreate(salvato)
        val indirizzo = intent.getStringExtra(INDIRIZZO) ?: run { finish(); return }
        val w = WebView(this)
        w.layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                                                ViewGroup.LayoutParams.MATCH_PARENT)
        w.settings.javaScriptEnabled = true          // il visore È JavaScript: senza non c'è niente da vedere
        w.settings.domStorageEnabled = true
        w.settings.builtInZoomControls = false
        w.settings.useWideViewPort = true
        w.settings.loadWithOverviewMode = true
        w.webViewClient = WebViewClient()
        w.webChromeClient = object : WebChromeClient() {       // serve al canvas WebGL…
            // …e a «Importa CSV»: una WebView da sola non sa aprire il selettore dei file
            override fun onShowFileChooser(vista: WebView?, esito: ValueCallback<Array<Uri>>?,
                                           parametri: FileChooserParams?): Boolean {
                attesaFile?.onReceiveValue(null)
                attesaFile = esito
                return try {
                    val scegli = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    @Suppress("DEPRECATION")
                    startActivityForResult(Intent.createChooser(scegli, null), SCEGLI_FILE)
                    true
                } catch (e: Exception) {
                    attesaFile = null
                    false
                }
            }
        }
        w.loadUrl(indirizzo)
        web = w
        // Edge-to-edge (Android 15+, targetSdk 35+): la WebView da sola finisce sotto la barra di stato
        // e sotto quella dei gesti, coi tasti del visore irraggiungibili (Pixel 9, 2026-10-09). La pagina
        // sta in una cornice che fa dei bordi del sistema un margine, e le icone in alto restano scure.
        val cornice = android.widget.FrameLayout(this).apply {
            setBackgroundColor(android.graphics.Color.WHITE)
            addView(w)
        }
        androidx.core.view.ViewCompat.setOnApplyWindowInsetsListener(cornice) { vista, insets ->
            val bordi = insets.getInsets(androidx.core.view.WindowInsetsCompat.Type.systemBars() or
                                         androidx.core.view.WindowInsetsCompat.Type.displayCutout())
            vista.setPadding(bordi.left, bordi.top, bordi.right, bordi.bottom)
            androidx.core.view.WindowInsetsCompat.CONSUMED
        }
        androidx.core.view.WindowCompat.getInsetsController(window, cornice).isAppearanceLightStatusBars = true
        setContentView(cornice)
    }

    @Deprecated("Activity semplice, senza le librerie di androidx: il vecchio giro basta e avanza")
    override fun onActivityResult(codice: Int, esito: Int, dati: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(codice, esito, dati)
        if (codice != SCEGLI_FILE) return
        val scelto = if (esito == RESULT_OK) dati?.data else null
        attesaFile?.onReceiveValue(if (scelto != null) arrayOf(scelto) else null)
        attesaFile = null
    }

    override fun onDestroy() {
        web?.destroy()
        web = null
        super.onDestroy()
    }
}
