package com.enzo.photo3d

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.ViewGroup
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

        /** L'indirizzo della pagina del visore sul server, o null se non si sa a chi chiederlo. */
        fun indirizzo(servente: Servente?, token: String, idSessione: String, nome: String): String? {
            val s = servente ?: return null
            val base = if (s.host.contains("://")) s.host.trimEnd('/') else "http://${s.host}:${s.porta}"
            val q = StringBuilder("/modello?sessione=").append(URLEncoder.encode(idSessione, "UTF-8"))
            q.append("&nome=").append(URLEncoder.encode(nome, "UTF-8"))
            if (token.isNotBlank()) q.append("&token=").append(URLEncoder.encode(token, "UTF-8"))
            return base + q
        }

        fun apri(contesto: Context, indirizzo: String) {
            contesto.startActivity(Intent(contesto, VisoreModello::class.java).putExtra(INDIRIZZO, indirizzo))
        }
    }

    private var web: WebView? = null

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
        w.webChromeClient = WebChromeClient()        // serve al canvas WebGL
        w.loadUrl(indirizzo)
        web = w
        setContentView(w)
    }

    override fun onDestroy() {
        web?.destroy()
        web = null
        super.onDestroy()
    }
}
