package com.enzo.photo3d

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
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

    LaunchedEffect(Unit) { vm.drone.avvia() }

    fun piano(): PianoVolo? {
        val centro = vm.drone.posizione() ?: return null
        return PianoVolo(
            nome = "photo3d_${System.currentTimeMillis() / 1000}",
            centro = centro,
            latoMetri = lato.toDoubleOrNull() ?: 60.0,
            altezzaMetri = altezza.toDoubleOrNull() ?: 40.0,
            sovrapposizioneAvanti = (avanti.toDoubleOrNull() ?: 80.0) / 100,
            sovrapposizioneLato = (lateraleSovrapp.toDoubleOrNull() ?: 65.0) / 100,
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
            Text("La griglia viene centrata sulla posizione attuale del drone.",
                 style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(lato, { lato = it.filter(Char::isDigit) },
                                  label = { Text("Lato area (m)") }, modifier = Modifier.weight(1f))
                OutlinedTextField(altezza, { altezza = it.filter(Char::isDigit) },
                                  label = { Text("Quota (m)") }, modifier = Modifier.weight(1f))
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
            } ?: Text("Posizione del drone non ancora disponibile.",
                      style = MaterialTheme.typography.bodySmall)

            missione?.let { Text(it, style = MaterialTheme.typography.bodySmall) }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = stato is StatoDrone.Collegato && !occupato, onClick = {
                    val p = piano()
                    if (p == null) { messaggio = "Serve la posizione del drone (GPS agganciato)"; return@Button }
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
