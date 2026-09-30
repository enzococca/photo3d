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
 * Anteprima del volo su mappa: l'area, il percorso, la tratta scelta in evidenza, la parte già
 * volata in verde, i punti di scatto e il centro verso cui guarda la camera negli anelli.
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
    /** Il percorso intero, svolta per svolta (o scatto per scatto). */
    rotta: List<PuntoVolo>,
    perimetro: List<PuntoVolo> = emptyList(),
    /** I punti di scatto da segnare con un pallino; con griglie fitte se ne mostra uno ogni tot. */
    scatti: List<PuntoVolo> = emptyList(),
    /** La tratta scelta, come intervallo di indici sulla rotta: si disegna più marcata. */
    tratta: IntRange? = null,
    /** Quanti punti della tratta il drone ha già toccato: quel pezzo si colora di verde. */
    volati: Int = 0,
    /** Il centro verso cui guarda la camera (anelli). */
    poi: PuntoVolo? = null,
    seguiCentroMappa: Boolean,
    inquadra: PuntoVolo? = null,
    satellite: Boolean = true,
    disegno: Boolean = false,
    vertici: List<PuntoVolo> = emptyList(),
    /** Il tracciato che si disegna torna al primo punto (un'area, un giro) o resta aperto (una strada). */
    chiudiDisegno: Boolean = true,
    posizioneDrone: PuntoVolo? = null,
    /** In volo la mappa sta addosso al drone: centro su di lui a ogni posizione nuova. */
    seguiDrone: Boolean = false,
    modifier: Modifier = Modifier,
    toccata: () -> Unit = {},
    verticeAggiunto: (PuntoVolo) -> Unit = {},
    centroSpostato: (PuntoVolo) -> Unit,
) {
    val context = LocalContext.current
    val mappa = remember { creaMappa(context) }

    // ogni posizione nuova (telefono, drone, ultimo volo, piano importato) riporta la mappa lì:
    // senza, osmdroid resta a (0,0), l'Atlantico al largo dell'Africa. Lo stesso punto due volte
    // non muove niente, così una panoramica fatta a mano non viene annullata.
    LaunchedEffect(inquadra) {
        val punto = inquadra ?: return@LaunchedEffect
        fun vaiLi() {
            mappa.controller.setZoom(if (rotta.size > 50 || lunghezzaMetri(rotta) > 1500) 16.0 else 18.5)
            mappa.controller.setCenter(GeoPoint(punto.lat, punto.lon))
        }
        // prima del primo layout osmdroid non sa quanto è grande e butta via il centro:
        // in quel caso si aspetta che la vista esista davvero
        if (mappa.isLayoutOccurred) vaiLi() else mappa.addOnFirstLayoutListener { _, _, _, _, _ -> vaiLi() }
    }

    // in volo il drone resta al centro: la mappa lo insegue a ogni posizione nuova, e se era
    // troppo lontana si avvicina, così si vede davvero dove si muove
    LaunchedEffect(posizioneDrone, seguiDrone) {
        if (!seguiDrone) return@LaunchedEffect
        val p = posizioneDrone ?: return@LaunchedEffect
        fun insegui() {
            if (mappa.zoomLevelDouble < 17.0) mappa.controller.setZoom(17.0)
            // setCenter e non animateTo: le posizioni arrivano più volte al secondo e ogni
            // animazione annullava quella prima di arrivare, così la mappa non si muoveva mai
            // (prova sul campo del 2026-09-17: «il drone non si segue dalla mappa»)
            mappa.controller.setCenter(GeoPoint(p.lat, p.lon))
        }
        if (mappa.isLayoutOccurred) insegui() else mappa.addOnFirstLayoutListener { _, _, _, _, _ -> insegui() }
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

    // Il marcatore del drone vive quanto la mappa e si limita a spostarsi: rifare tutti gli
    // overlay a ogni posizione (che arriva più volte al secondo) su una rotta di mille punti
    // ingolfava la mappa. Il resto del piano si ridisegna solo quando cambia davvero.
    val marcatoreDrone = remember { mutableStateOf<Polygon?>(null) }
    val firmaPiano = remember { mutableStateOf<List<Any?>?>(null) }

    AndroidView(factory = { mappa }, modifier = modifier, update = { vista ->
        val sorgente = if (satellite) SATELLITE else TileSourceFactory.MAPNIK
        if (vista.tileProvider.tileSource.name() != sorgente.name()) vista.setTileSource(sorgente)
        val firma = listOf(satellite, disegno, chiudiDisegno, vertici.size, vertici.lastOrNull(), rotta.size,
                           rotta.firstOrNull(), rotta.lastOrNull(), perimetro.size, scatti.size,
                           tratta, volati, poi)
        val daRifare = firmaPiano.value != firma
        if (daRifare) {
            firmaPiano.value = firma
            marcatoreDrone.value = null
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
                              if (chiudiDisegno && vertici.size > 2) listOf(GeoPoint(vertici[0].lat, vertici[0].lon)) else emptyList())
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
        if (perimetro.size >= 3) {
            vista.overlays.add(Polygon().apply {
                points = perimetro.map { GeoPoint(it.lat, it.lon) } + listOf(GeoPoint(perimetro.first().lat, perimetro.first().lon))
                fillPaint.color = Color.argb(40, 33, 150, 243)
                outlinePaint.color = Color.argb(200, 33, 150, 243)
                outlinePaint.strokeWidth = 4f
            })
        }
        if (rotta.size >= 2) {
            // il percorso intero, leggero; poi la tratta scelta, marcata; poi il pezzo già volato, verde
            vista.overlays.add(Polyline().apply {
                setPoints(rotta.map { GeoPoint(it.lat, it.lon) })
                outlinePaint.color = Color.argb(if (tratta == null) 220 else 110, 244, 67, 54)
                outlinePaint.strokeWidth = if (tratta == null) 5f else 3f
            })
            tratta?.let { t ->
                val da = t.first.coerceIn(0, rotta.lastIndex)
                val a = t.last.coerceIn(da, rotta.lastIndex)
                vista.overlays.add(Polyline().apply {
                    setPoints(rotta.subList(da, a + 1).map { GeoPoint(it.lat, it.lon) })
                    outlinePaint.color = Color.argb(230, 244, 67, 54)
                    outlinePaint.strokeWidth = 7f
                })
                if (volati >= 2) {
                    val fine = (da + volati - 1).coerceIn(da, a)
                    vista.overlays.add(Polyline().apply {
                        setPoints(rotta.subList(da, fine + 1).map { GeoPoint(it.lat, it.lon) })
                        outlinePaint.color = Color.argb(240, 76, 175, 80)
                        outlinePaint.strokeWidth = 7f
                    })
                }
            }
        }
        // un pallino per ogni scatto: con griglie fitte se ne mostra uno ogni tot,
        // altrimenti la mappa diventa illeggibile e lenta
        if (scatti.isNotEmpty()) {
            val passo = maxOf(1, scatti.size / 120)
            scatti.filterIndexed { i, _ -> i % passo == 0 }.forEach { punto ->
                vista.overlays.add(Marker(vista).apply {
                    position = GeoPoint(punto.lat, punto.lon)
                    setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                    icon = PallinoScatto(vista.context)
                    setInfoWindow(null)
                })
            }
        }
        // il centro dell'anello: dove guarda la camera
        poi?.let { c ->
            vista.overlays.add(Marker(vista).apply {
                position = GeoPoint(c.lat, c.lon)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = PallinoScatto(vista.context, Color.argb(255, 255, 152, 0), grande = true)
                setInfoWindow(null)
            })
        }
        }
        // Il drone, dove sta adesso. Disegnato come un cerchio geografico (la stessa macchina che
        // disegna le rotte, che si vede di sicuro) invece che come marcatore con icona: sul campo
        // il marcatore non compariva mai, mentre le rotte sì (prova del 2026-09-18).
        marcatoreDrone.value?.let { vista.overlays.remove(it) }
        marcatoreDrone.value = null
        posizioneDrone?.let { dove ->
            val centro = GeoPoint(dove.lat, dove.lon)
            val cerchio = Polygon(vista).apply {
                points = Polygon.pointsAsCircle(centro, 6.0)     // sei metri: si vede senza coprire la rotta
                fillPaint.color = Color.argb(200, 76, 175, 80)
                outlinePaint.color = Color.WHITE
                outlinePaint.strokeWidth = 3f
                setInfoWindow(null)
            }
            vista.overlays.add(cerchio)
            marcatoreDrone.value = cerchio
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

/** Pallino rosso per il punto di scatto; più grande per drone e centro dell'anello. */
private class PallinoScatto(
    context: Context,
    colore: Int = Color.argb(230, 244, 67, 54),
    grande: Boolean = false,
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
    private val raggio = (if (grande) 11f else 7f) * context.resources.displayMetrics.density / 2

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

/**
 * Le tegole satellitari attorno al sito, scaricate nella cache di osmdroid: sul campo la rete può
 * mancare, e una mappa vuota non serve a disegnare niente. Satellite dallo zoom 13 al 18 (quello a
 * cui si disegnano i percorsi) per 1,5 km attorno al centro: qualche centinaio di tegole.
 */
object MappaOffline {
    const val ZOOM_MIN = 13
    const val ZOOM_MAX = 18

    /** Le tegole del quadrato di [raggioM] attorno al centro, a tutti gli zoom. */
    fun tegole(centro: PuntoVolo, raggioM: Double): List<Long> {
        val dLat = raggioM / METRI_PER_GRADO
        val dLon = raggioM / metriPerGradoLon(centro.lat)
        val riquadro = org.osmdroid.util.BoundingBox(centro.lat + dLat, centro.lon + dLon, centro.lat - dLat, centro.lon - dLon)
        return org.osmdroid.tileprovider.cachemanager.CacheManager.getTilesCoverage(riquadro, ZOOM_MIN, ZOOM_MAX)
    }

    /** Scarica quelle che mancano nella cache della mappa; fuori dal main thread. Torna (scaricate, mancate). */
    fun scarica(centro: PuntoVolo, raggioM: Double, avanzamento: (fatte: Int, totali: Int) -> Unit): Pair<Int, Int> {
        val gestore = org.osmdroid.tileprovider.cachemanager.CacheManager(
            SATELLITE, org.osmdroid.tileprovider.modules.SqlTileWriter(), ZOOM_MIN, ZOOM_MAX)
        val tutte = tegole(centro, raggioM)
        var scaricate = 0
        var mancate = 0
        tutte.forEachIndexed { i, t ->
            if (!gestore.checkTile(t)) { if (gestore.loadTile(SATELLITE, t)) scaricate++ else mancate++ }
            avanzamento(i + 1, tutte.size)
        }
        return scaricate to mancate
    }
}
