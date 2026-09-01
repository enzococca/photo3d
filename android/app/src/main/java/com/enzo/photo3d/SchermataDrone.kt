package com.enzo.photo3d

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.draw.clip
import android.content.Context
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp

/**
 * Il drone in tre gesti: collega il telecomando, manda il piano di volo, riprendi le foto.
 * Tutto quello che serve alla fotogrammetria, niente di più.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SchermataDrone(vm: AppVM, idSessione: String, chiudi: () -> Unit) {
    val stato by vm.drone.stato.collectAsState()
    val scarico by vm.drone.scarico.collectAsState()
    val missione by vm.drone.missione.collectAsState()
    var messaggio by remember { mutableStateOf<String?>(null) }
    var lato by remember { mutableStateOf("60") }
    var altezza by remember { mutableStateOf("40") }
    var avanti by remember { mutableStateOf("80") }
    var lateraleSovrapp by remember { mutableStateOf("65") }
    var occupato by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf(ProfiloCamera.TUTTI[1]) }
    var menuCamera by remember { mutableStateOf(false) }
    var orientamento by remember { mutableStateOf(0f) }
    var inclinazione by remember { mutableStateOf(-90f) }
    var posDrone by remember { mutableStateOf<PuntoVolo?>(null) }
    var occhioAperto by remember { mutableStateOf(false) }
    var centro by remember { mutableStateOf<PuntoVolo?>(null) }
    var seguiMappa by remember { mutableStateOf(true) }
    var satellite by remember { mutableStateOf(true) }
    var disegno by remember { mutableStateOf(false) }
    var vertici by remember { mutableStateOf<List<PuntoVolo>>(emptyList()) }
    // i testi mostrati dentro i callback vanno letti qui: stringResource vive solo nelle viste
    val testoServePosizione = stringResource(R.string.serve_pos_breve)
    val testoNessunaFoto = stringResource(R.string.nessuna_foto)
    val testoFotoAggiunte = stringResource(R.string.foto_aggiunte)

    // quando il drone si presenta, il profilo giusto si sceglie da solo
    LaunchedEffect(stato) {
        (stato as? StatoDrone.Collegato)?.let { camera = ProfiloCamera.perModello(it.modello) }
    }

    LaunchedEffect(Unit) { vm.drone.avvia() }
    // la posizione del drone, ogni due secondi: alimenta il pallino verde sulla mappa
    LaunchedEffect(Unit) {
        while (true) {
            posDrone = vm.drone.posizioneDrone()
            kotlinx.coroutines.delay(2000)
        }
    }

    // il centro parte dal drone (o dal telefono), poi lo comanda la mappa; se non c'è
    // posizione si riparte dall'ultimo volo preparato, così non si finisce in mezzo al mare
    val preferenze = LocalContext.current.getSharedPreferences("photo3d", Context.MODE_PRIVATE)
    LaunchedEffect(Unit) {
        if (centro == null) {
            centro = vm.drone.posizione() ?: run {
                val lat = preferenze.getFloat("ultimaLat", Float.NaN)
                val lon = preferenze.getFloat("ultimaLon", Float.NaN)
                if (!lat.isNaN() && !lon.isNaN()) PuntoVolo(lat.toDouble(), lon.toDouble()) else null
            }
        }
    }
    LaunchedEffect(centro) {
        centro?.let {
            preferenze.edit().putFloat("ultimaLat", it.lat.toFloat())
                .putFloat("ultimaLon", it.lon.toFloat()).apply()
        }
    }

    fun piano(): PianoVolo? {
        val c = centro ?: vm.drone.posizione() ?: return null
        return PianoVolo(
            nome = "photo3d_${System.currentTimeMillis() / 1000}",
            centro = c,
            latoMetri = lato.toDoubleOrNull() ?: 60.0,
            altezzaMetri = altezza.toDoubleOrNull() ?: 40.0,
            sovrapposizioneAvanti = (avanti.toDoubleOrNull() ?: 80.0) / 100,
            sovrapposizioneLato = (lateraleSovrapp.toDoubleOrNull() ?: 65.0) / 100,
            camera = camera,
            orientamentoGradi = orientamento.toDouble(),
            inclinazioneGradi = inclinazione.toDouble(),
            poligono = if (vertici.size >= 3) vertici else emptyList(),
        )
    }

    Scaffold(topBar = {
        TopAppBar(title = { Text(stringResource(R.string.drone)) }, actions = { TextButton(onClick = chiudi) { Text(stringResource(R.string.chiudi)) } })
    }) { pad ->
        Column(Modifier.padding(pad).padding(16.dp).verticalScroll(rememberScrollState()),
               verticalArrangement = Arrangement.spacedBy(12.dp)) {

            when (val s = stato) {
                is StatoDrone.NonConfigurato ->
                    Text(stringResource(R.string.senza_chiave))
                is StatoDrone.Registrazione -> Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    Spacer(Modifier.width(8.dp)); Text(stringResource(R.string.registrazione_dji))
                }
                is StatoDrone.Errore -> Text(s.messaggio, color = MaterialTheme.colorScheme.error)
                is StatoDrone.InAttesa ->
                    Text(stringResource(R.string.collega_telecomando))
                is StatoDrone.Collegato -> Text(
                    if (s.batteria != null) stringResource(R.string.collegato_batteria, s.modello, s.batteria)
                    else stringResource(R.string.collegato, s.modello))
            }

            HorizontalDivider()
            Text(stringResource(R.string.piano_volo), style = MaterialTheme.typography.titleMedium)

            if (centro == null) {
                Text(stringResource(R.string.nessuna_posizione),
                     style = MaterialTheme.typography.bodySmall)
            }
            Box(Modifier.fillMaxWidth().height(300.dp).clip(RoundedCornerShape(8.dp))) {
                MappaVolo(piano = piano(), seguiCentroMappa = seguiMappa && !disegno,
                          posizioneDrone = posDrone,
                          satellite = satellite, disegno = disegno, vertici = vertici,
                          modifier = Modifier.fillMaxSize(),
                          verticeAggiunto = { v -> vertici = vertici + v }) { nuovo -> centro = nuovo }
                FilterChip(selected = satellite, onClick = { satellite = !satellite },
                           label = { Text(if (satellite) stringResource(R.string.satellite) else stringResource(R.string.mappa)) },
                           modifier = Modifier.align(Alignment.TopEnd).padding(8.dp))
            }
            if (satellite) {
                Text(stringResource(R.string.attribuzione),
                     style = MaterialTheme.typography.labelSmall)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                if (!disegno) {
                    OutlinedButton(onClick = { disegno = true; vertici = emptyList() }) {
                        Text(stringResource(R.string.disegna_area))
                    }
                    if (vertici.size >= 3) {
                        TextButton(onClick = { vertici = emptyList() }) {
                            Text(stringResource(R.string.cancella_area))
                        }
                    }
                } else {
                    Text(stringResource(R.string.tocca_vertici, vertici.size),
                         style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.weight(1f))
                    TextButton(onClick = { vertici = vertici.dropLast(1) },
                               enabled = vertici.isNotEmpty()) {
                        Text(stringResource(R.string.annulla_punto))
                    }
                    Button(onClick = { disegno = false }, enabled = vertici.size >= 3) {
                        Text(stringResource(R.string.fine))
                    }
                }
            }
            if (vertici.size >= 3) {
                Text(stringResource(R.string.area_disegnata), style = MaterialTheme.typography.bodySmall)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = seguiMappa, onCheckedChange = { seguiMappa = it })
                Text(stringResource(R.string.segui_mappa), style = MaterialTheme.typography.bodySmall)
            }
            if (vertici.size < 3) {
                Text(stringResource(R.string.area_lato, lato.toIntOrNull() ?: 60),
                     style = MaterialTheme.typography.bodySmall)
                Slider(value = (lato.toFloatOrNull() ?: 60f).coerceIn(20f, 300f),
                       onValueChange = { lato = it.toInt().toString() },
                       valueRange = 20f..300f)
            }
            Text(stringResource(R.string.direzione_strisciate, orientamento.toInt()),
                 style = MaterialTheme.typography.bodySmall)
            Slider(value = orientamento, onValueChange = { orientamento = it }, valueRange = 0f..90f)

            Text(stringResource(R.string.inclinazione_camera, inclinazione.toInt()),
                 style = MaterialTheme.typography.bodySmall)
            Slider(value = inclinazione, onValueChange = { inclinazione = it }, valueRange = -90f..0f)

            if (stato is StatoDrone.Collegato) {
                Row(verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                    modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.camera_drone),
                         style = MaterialTheme.typography.bodySmall)
                    Switch(checked = occhioAperto, onCheckedChange = { occhioAperto = it })
                }
                if (occhioAperto) {
                    // la Surface vive quanto il riquadro: alla chiusura il flusso si stacca
                    androidx.compose.ui.viewinterop.AndroidView(
                        factory = { ctx ->
                            android.view.SurfaceView(ctx).apply {
                                holder.addCallback(object : android.view.SurfaceHolder.Callback {
                                    override fun surfaceCreated(h: android.view.SurfaceHolder) {}
                                    override fun surfaceChanged(h: android.view.SurfaceHolder,
                                                                 f: Int, w: Int, alt: Int) {
                                        vm.drone.mostraVideo(h.surface, w, alt)
                                    }
                                    override fun surfaceDestroyed(h: android.view.SurfaceHolder) {
                                        vm.drone.nascondiVideo(h.surface)
                                    }
                                })
                            }
                        },
                        modifier = Modifier.fillMaxWidth().aspectRatio(16f / 9f)
                    )
                }
            }

            Text(if (vm.drone.posizioneDrone() != null)
                     stringResource(R.string.griglia_su_drone)
                 else stringResource(R.string.griglia_su_telefono),
                 style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(lato, { lato = it.filter(Char::isDigit) },
                                  label = { Text(stringResource(R.string.lato_area)) }, modifier = Modifier.weight(1f))
                OutlinedTextField(altezza, { altezza = it.filter(Char::isDigit) },
                                  label = { Text(stringResource(R.string.quota)) }, modifier = Modifier.weight(1f))
            }
            ExposedDropdownMenuBox(expanded = menuCamera, onExpandedChange = { menuCamera = it }) {
                OutlinedTextField(
                    value = camera.etichetta(), onValueChange = {}, readOnly = true,
                    label = { Text(stringResource(R.string.drone_camera)) },
                    trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = menuCamera) },
                    modifier = Modifier.menuAnchor(MenuAnchorType.PrimaryNotEditable).fillMaxWidth())
                ExposedDropdownMenu(expanded = menuCamera, onDismissRequest = { menuCamera = false }) {
                    ProfiloCamera.TUTTI.forEach { profilo ->
                        DropdownMenuItem(text = { Text(profilo.etichetta()) },
                                         onClick = { camera = profilo; menuCamera = false })
                    }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(avanti, { avanti = it.filter(Char::isDigit) },
                                  label = { Text(stringResource(R.string.sovr_avanti)) }, modifier = Modifier.weight(1f))
                OutlinedTextField(lateraleSovrapp, { lateraleSovrapp = it.filter(Char::isDigit) },
                                  label = { Text(stringResource(R.string.sovr_lato)) }, modifier = Modifier.weight(1f))
            }
            piano()?.let { p ->
                Text(stringResource(R.string.stima_volo,
                    pluralStringResource(R.plurals.scatti_n, p.punti().size, p.punti().size),
                    pluralStringResource(R.plurals.minuti_volo, p.minutiStimati(), p.minutiStimati()),
                                    p.improntaMetri.toInt()),
                     style = MaterialTheme.typography.bodySmall)
            } ?: Text(stringResource(R.string.serve_posizione),
                      style = MaterialTheme.typography.bodySmall)

            missione?.let { Text(it, style = MaterialTheme.typography.bodySmall) }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = stato is StatoDrone.Collegato && !occupato, onClick = {
                    val p = piano()
                    if (p == null) { messaggio = testoServePosizione; return@Button }
                    occupato = true
                    vm.drone.preparaMissione(p) { ok, testo -> occupato = false; messaggio = testo }
                }) { Text(stringResource(R.string.prepara_volo)) }
                Button(enabled = stato is StatoDrone.Collegato && !occupato, onClick = {
                    vm.drone.avviaMissione { _, testo -> messaggio = testo }
                }) { Text(stringResource(R.string.decolla)) }
                OutlinedButton(enabled = stato is StatoDrone.Collegato, onClick = {
                    vm.drone.fermaMissione { _, testo -> messaggio = testo }
                }) { Text(stringResource(R.string.ferma)) }
            }

            HorizontalDivider()
            Text(stringResource(R.string.foto), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.piano_facoltativo),
                 style = MaterialTheme.typography.bodySmall)
            scarico?.let { (fatte, totali) ->
                LinearProgressIndicator(progress = { fatte.toFloat() / totali.coerceAtLeast(1) },
                                        modifier = Modifier.fillMaxWidth())
                Text(stringResource(R.string.scarico_stato, fatte, totali),
                     style = MaterialTheme.typography.bodySmall)
            }
            Button(enabled = stato is StatoDrone.Collegato && scarico == null, onClick = {
                vm.importaDalDrone(idSessione) { quante ->
                    messaggio = if (quante > 0) testoFotoAggiunte.format(quante) else testoNessunaFoto
                }
            }) { Text(stringResource(R.string.riprendi_foto)) }

            messaggio?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        }
    }
}

/** L'etichetta del profilo: dalle risorse quando il nome contiene parole da tradurre. */
@Composable
private fun ProfiloCamera.etichetta(): String = idNome?.let { stringResource(it) } ?: nome
