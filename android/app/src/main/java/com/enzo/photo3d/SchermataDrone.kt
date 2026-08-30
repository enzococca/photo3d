package com.enzo.photo3d

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Modifier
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
    var centro by remember { mutableStateOf<PuntoVolo?>(null) }
    var seguiMappa by remember { mutableStateOf(true) }
    var satellite by remember { mutableStateOf(true) }

    // quando il drone si presenta, il profilo giusto si sceglie da solo
    LaunchedEffect(stato) {
        (stato as? StatoDrone.Collegato)?.let { camera = ProfiloCamera.perModello(it.modello) }
    }

    LaunchedEffect(Unit) { vm.drone.avvia() }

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
        )
    }

    Scaffold(topBar = {
        TopAppBar(title = { Text("Drone") }, actions = { TextButton(onClick = chiudi) { Text("Chiudi") } })
    }) { pad ->
        Column(Modifier.padding(pad).padding(16.dp).verticalScroll(rememberScrollState()),
               verticalArrangement = Arrangement.spacedBy(12.dp)) {

            when (val s = stato) {
                is StatoDrone.NonConfigurato ->
                    Text("Questa copia dell'app non ha la chiave DJI: la parte drone è spenta.")
                is StatoDrone.Registrazione -> Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    Spacer(Modifier.width(8.dp)); Text("Registrazione con DJI…")
                }
                is StatoDrone.Errore -> Text(s.messaggio, color = MaterialTheme.colorScheme.error)
                is StatoDrone.InAttesa ->
                    Text("Collega il telefono al telecomando con il cavo USB e accendi drone e radiocomando.")
                is StatoDrone.Collegato ->
                    Text("Collegato: ${s.modello}" + (s.batteria?.let { " · batteria $it%" } ?: ""))
            }

            HorizontalDivider()
            Text("Piano di volo", style = MaterialTheme.typography.titleMedium)

            if (centro == null) {
                Text("Nessuna posizione: accendi il GPS, oppure tocca la mappa qui sotto e trascinala sul sito.",
                     style = MaterialTheme.typography.bodySmall)
            }
            Box(Modifier.fillMaxWidth().height(300.dp).clip(RoundedCornerShape(8.dp))) {
                MappaVolo(piano = piano(), seguiCentroMappa = seguiMappa, satellite = satellite,
                          modifier = Modifier.fillMaxSize()) { nuovo -> centro = nuovo }
                FilterChip(selected = satellite, onClick = { satellite = !satellite },
                           label = { Text(if (satellite) "Satellite" else "Mappa") },
                           modifier = Modifier.align(Alignment.TopEnd).padding(8.dp))
            }
            if (satellite) {
                Text("Immagini © Esri, Maxar, Earthstar Geographics",
                     style = MaterialTheme.typography.labelSmall)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = seguiMappa, onCheckedChange = { seguiMappa = it })
                Text("Sposta la griglia col centro della mappa", style = MaterialTheme.typography.bodySmall)
            }
            Text("Area: ${lato.toIntOrNull() ?: 60} m di lato", style = MaterialTheme.typography.bodySmall)
            Slider(value = (lato.toFloatOrNull() ?: 60f).coerceIn(20f, 300f),
                   onValueChange = { lato = it.toInt().toString() },
                   valueRange = 20f..300f)
            Text("Direzione delle strisciate: ${orientamento.toInt()}°",
                 style = MaterialTheme.typography.bodySmall)
            Slider(value = orientamento, onValueChange = { orientamento = it }, valueRange = 0f..90f)

            Text(if (vm.drone.posizioneDrone() != null)
                     "La griglia è centrata sulla posizione del drone."
                 else "Drone senza GPS: la griglia usa la posizione del telefono, così puoi già preparare il volo.",
                 style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(lato, { lato = it.filter(Char::isDigit) },
                                  label = { Text("Lato area (m)") }, modifier = Modifier.weight(1f))
                OutlinedTextField(altezza, { altezza = it.filter(Char::isDigit) },
                                  label = { Text("Quota (m)") }, modifier = Modifier.weight(1f))
            }
            ExposedDropdownMenuBox(expanded = menuCamera, onExpandedChange = { menuCamera = it }) {
                OutlinedTextField(
                    value = camera.nome, onValueChange = {}, readOnly = true,
                    label = { Text("Drone / camera") },
                    trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = menuCamera) },
                    modifier = Modifier.menuAnchor(MenuAnchorType.PrimaryNotEditable).fillMaxWidth())
                ExposedDropdownMenu(expanded = menuCamera, onDismissRequest = { menuCamera = false }) {
                    ProfiloCamera.TUTTI.forEach { profilo ->
                        DropdownMenuItem(text = { Text(profilo.nome) },
                                         onClick = { camera = profilo; menuCamera = false })
                    }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(avanti, { avanti = it.filter(Char::isDigit) },
                                  label = { Text("Sovrapp. avanti %") }, modifier = Modifier.weight(1f))
                OutlinedTextField(lateraleSovrapp, { lateraleSovrapp = it.filter(Char::isDigit) },
                                  label = { Text("Sovrapp. laterale %") }, modifier = Modifier.weight(1f))
            }
            piano()?.let { p ->
                Text("≈ ${p.punti().size} scatti · ${p.minutiStimati()} minuti di volo · " +
                     "impronta a terra ${"%.0f".format(p.improntaMetri)} m",
                     style = MaterialTheme.typography.bodySmall)
            } ?: Text("Serve una posizione: accendi il GPS del telefono o aspetta l'aggancio del drone.",
                      style = MaterialTheme.typography.bodySmall)

            missione?.let { Text(it, style = MaterialTheme.typography.bodySmall) }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = stato is StatoDrone.Collegato && !occupato, onClick = {
                    val p = piano()
                    if (p == null) { messaggio = "Serve una posizione: GPS del telefono o del drone"; return@Button }
                    occupato = true
                    vm.drone.preparaMissione(p) { ok, testo -> occupato = false; messaggio = testo }
                }) { Text("Prepara il volo") }
                Button(enabled = stato is StatoDrone.Collegato && !occupato, onClick = {
                    vm.drone.avviaMissione { _, testo -> messaggio = testo }
                }) { Text("Decolla") }
                OutlinedButton(enabled = stato is StatoDrone.Collegato, onClick = {
                    vm.drone.fermaMissione { _, testo -> messaggio = testo }
                }) { Text("Ferma") }
            }

            HorizontalDivider()
            Text("Foto", style = MaterialTheme.typography.titleMedium)
            Text("Il piano di volo è facoltativo: puoi volare a mano con DJI Fly e poi riprendere qui le foto dalla scheda del drone.",
                 style = MaterialTheme.typography.bodySmall)
            scarico?.let { (fatte, totali) ->
                LinearProgressIndicator(progress = { fatte.toFloat() / totali.coerceAtLeast(1) },
                                        modifier = Modifier.fillMaxWidth())
                Text("Scarico $fatte di $totali", style = MaterialTheme.typography.bodySmall)
            }
            Button(enabled = stato is StatoDrone.Collegato && scarico == null, onClick = {
                vm.importaDalDrone(idSessione) { quante ->
                    messaggio = if (quante > 0) "Aggiunte $quante foto alla sessione"
                                else "Nessuna foto trovata sulla scheda"
                }
            }) { Text("Riprendi le foto dal drone") }

            messaggio?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        }
    }
}
