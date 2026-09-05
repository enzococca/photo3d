package com.enzo.photo3d

import android.content.Context
import android.graphics.Color
import android.preference.PreferenceManager
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import org.osmdroid.config.Configuration
import org.osmdroid.tileprovider.tilesource.OnlineTileSourceBase
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.tileprovider.tilesource.XYTileSource
import org.osmdroid.util.MapTileIndex
import org.osmdroid.events.MapEventsReceiver
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.overlay.MapEventsOverlay
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polygon
import org.osmdroid.views.overlay.Polyline

/**
 * Anteprima del volo su mappa: l'area, il percorso a serpentina e i punti di scatto.
 * La mappa si sposta e si ingrandisce con le dita; il centro della griglia è il centro
 * dello schermo, così "spostare la griglia" è semplicemente spostare la mappa.
 */
/** Ortofoto satellitare (Esri World Imagery): sul campo serve vedere il terreno, non le strade. */
val SATELLITE: OnlineTileSourceBase = object : XYTileSource(
    "Esri World Imagery", 0, 20, 256, "",
    arrayOf("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/"),
    "© Esri, Maxar, Earthstar Geographics"
) {
    override fun getTileURLString(pMapTileIndex: Long): String =
        baseUrl + MapTileIndex.getZoom(pMapTileIndex) + "/" +
                MapTileIndex.getY(pMapTileIndex) + "/" + MapTileIndex.getX(pMapTileIndex)
}

@Composable
fun MappaVolo(
    piano: PianoVolo?,
    seguiCentroMappa: Boolean,
    inquadra: PuntoVolo? = null,
    satellite: Boolean = true,
    disegno: Boolean = false,
    vertici: List<PuntoVolo> = emptyList(),
    posizioneDrone: PuntoVolo? = null,
    modifier: Modifier = Modifier,
    toccata: () -> Unit = {},
    verticeAggiunto: (PuntoVolo) -> Unit = {},
    centroSpostato: (PuntoVolo) -> Unit,
) {
    val context = LocalContext.current
    val mappa = remember { creaMappa(context) }

    // ogni posizione nuova (telefono, drone, ultimo volo) riporta la mappa lì: senza,
    // osmdroid resta a (0,0), l'Atlantico al largo dell'Africa. Lo stesso punto due volte
    // non muove niente, così una panoramica fatta a mano non viene annullata.
    LaunchedEffect(inquadra) {
        val punto = inquadra ?: return@LaunchedEffect
        fun vaiLi() {
            mappa.controller.setZoom(18.5)
            mappa.controller.setCenter(GeoPoint(punto.lat, punto.lon))
        }
        // prima del primo layout osmdroid non sa quanto è grande e butta via il centro:
        // in quel caso si aspetta che la vista esista davvero
        if (mappa.isLayoutOccurred) vaiLi() else mappa.addOnFirstLayoutListener { _, _, _, _, _ -> vaiLi() }
    }

    DisposableEffect(Unit) {
        onDispose { mappa.onDetach() }
    }

    // il primo dito sulla mappa dice "da qui comando io": da lì in poi nessuna posizione
    // che arriva in ritardo può più strappare via l'inquadratura scelta a mano.
    // Il listener risponde false, così la mappa continua a gestire i suoi gesti.
    val toccataOra by rememberUpdatedState(toccata)
    DisposableEffect(mappa) {
        mappa.setOnTouchListener { _, evento ->
            if (evento.actionMasked == android.view.MotionEvent.ACTION_DOWN) toccataOra()
            false
        }
        onDispose { mappa.setOnTouchListener(null) }
    }

    AndroidView(factory = { mappa }, modifier = modifier, update = { vista ->
        val sorgente = if (satellite) SATELLITE else TileSourceFactory.MAPNIK
        if (vista.tileProvider.tileSource.name() != sorgente.name()) vista.setTileSource(sorgente)
        // il piano si ridisegna a ogni modifica (area, quota, sovrapposizioni, rotazione)
        vista.overlays.clear()

        // mentre si disegna, ogni tocco sulla mappa aggiunge un vertice
        if (disegno) {
            vista.overlays.add(MapEventsOverlay(object : MapEventsReceiver {
                override fun singleTapConfirmedHelper(p: GeoPoint?): Boolean {
                    p?.let { verticeAggiunto(PuntoVolo(it.latitude, it.longitude)) }
                    return true
                }
                override fun longPressHelper(p: GeoPoint?): Boolean = false
            }))
            if (vertici.isNotEmpty()) {
                val tracciato = Polyline().apply {
                    setPoints(vertici.map { GeoPoint(it.lat, it.lon) } +
                              if (vertici.size > 2) listOf(GeoPoint(vertici[0].lat, vertici[0].lon)) else emptyList())
                    outlinePaint.color = Color.argb(230, 255, 193, 7)
                    outlinePaint.strokeWidth = 5f
                }
                vista.overlays.add(tracciato)
                vertici.forEach { v ->
                    vista.overlays.add(Marker(vista).apply {
                        position = GeoPoint(v.lat, v.lon)
                        setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                        icon = PallinoScatto(vista.context, Color.argb(240, 255, 193, 7))
                        setInfoWindow(null)
                    })
                }
            }
        }
        // il drone, dove sta adesso: pallino verde che segue la telemetria
        posizioneDrone?.let { d ->
            vista.overlays.add(Marker(vista).apply {
                position = GeoPoint(d.lat, d.lon)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = PallinoScatto(vista.context, Color.argb(255, 76, 175, 80))
                setInfoWindow(null)
            })
        }
        piano?.let { p ->
            val perimetro = Polygon().apply {
                points = p.perimetro().map { GeoPoint(it.lat, it.lon) } +
                         listOf(p.perimetro().first().let { GeoPoint(it.lat, it.lon) })
                fillPaint.color = Color.argb(40, 33, 150, 243)
                outlinePaint.color = Color.argb(200, 33, 150, 243)
                outlinePaint.strokeWidth = 4f
            }
            val punti = p.punti()
            val percorso = Polyline().apply {
                setPoints(punti.map { GeoPoint(it.lat, it.lon) })
                outlinePaint.color = Color.argb(220, 244, 67, 54)
                outlinePaint.strokeWidth = 5f
            }
            vista.overlays.add(perimetro)
            vista.overlays.add(percorso)
            // un pallino per ogni scatto: con griglie fitte se ne mostra uno ogni tot,
            // altrimenti la mappa diventa illeggibile e lenta
            val passo = maxOf(1, punti.size / 120)
            punti.filterIndexed { i, _ -> i % passo == 0 }.forEach { punto ->
                vista.overlays.add(Marker(vista).apply {
                    position = GeoPoint(punto.lat, punto.lon)
                    setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                    icon = PallinoScatto(vista.context)
                    setInfoWindow(null)
                })
            }
        }
        vista.invalidate()
    })

    // quando la mappa si sposta, il centro della griglia la segue. Un solo ascoltatore per
    // tutta la vita della mappa: aggiungerne uno a ogni cambio lasciava in giro i vecchi,
    // che continuavano a spostare la griglia anche a "segui mappa" spento.
    val seguiOra by rememberUpdatedState(seguiCentroMappa)
    val spostaOra by rememberUpdatedState(centroSpostato)
    DisposableEffect(mappa) {
        val ascoltatore = object : org.osmdroid.events.MapListener {
            override fun onScroll(e: org.osmdroid.events.ScrollEvent?): Boolean {
                if (seguiOra) {
                    val c = mappa.mapCenter
                    // (0,0) è il centro di una mappa che non è ancora stata posizionata:
                    // se lo accettassimo, cancellerebbe il punto scelto o l'ultimo volo.
                    if (kotlin.math.abs(c.latitude) > 0.0001 || kotlin.math.abs(c.longitude) > 0.0001) {
                        spostaOra(PuntoVolo(c.latitude, c.longitude))
                    }
                }
                return false
            }
            override fun onZoom(e: org.osmdroid.events.ZoomEvent?): Boolean = false
        }
        mappa.addMapListener(ascoltatore)
        onDispose { mappa.removeMapListener(ascoltatore) }
    }
}

private fun creaMappa(context: Context): MapView {
    Configuration.getInstance().apply {
        load(context, PreferenceManager.getDefaultSharedPreferences(context))
        userAgentValue = context.packageName   // OSM lo richiede: senza, i server rifiutano
        osmdroidBasePath = java.io.File(context.filesDir, "osmdroid").apply { mkdirs() }
        osmdroidTileCache = java.io.File(context.filesDir, "osmdroid/tiles").apply { mkdirs() }
        isDebugMode = BuildConfig.DEBUG
        isDebugTileProviders = BuildConfig.DEBUG
    }
    return MapView(context).apply {
        setTileSource(SATELLITE)
        setMultiTouchControls(true)
        setUseDataConnection(true)
        // zoom da mappamondo finché non si sa dove siamo: una zoomata a caso sull'oceano
        // sembrerebbe una posizione vera
        controller.setZoom(3.0)
    }
}

/** Pallino rosso per il punto di scatto. */
private class PallinoScatto(
    context: Context,
    colore: Int = Color.argb(230, 244, 67, 54),
) : android.graphics.drawable.Drawable() {
    private val pittura = android.graphics.Paint().apply {
        isAntiAlias = true
        color = colore
        style = android.graphics.Paint.Style.FILL
    }
    private val bordo = android.graphics.Paint().apply {
        isAntiAlias = true
        color = Color.WHITE
        style = android.graphics.Paint.Style.STROKE
        strokeWidth = 2f
    }
    private val raggio = 7f * context.resources.displayMetrics.density / 2

    override fun draw(canvas: android.graphics.Canvas) {
        canvas.drawCircle(raggio, raggio, raggio, pittura)
        canvas.drawCircle(raggio, raggio, raggio, bordo)
    }
    override fun getIntrinsicWidth() = (raggio * 2).toInt()
    override fun getIntrinsicHeight() = (raggio * 2).toInt()
    override fun setAlpha(alpha: Int) {}
    override fun setColorFilter(filtro: android.graphics.ColorFilter?) {}
    @Deprecated("Deprecated in Java")
    override fun getOpacity() = android.graphics.PixelFormat.TRANSLUCENT
}
