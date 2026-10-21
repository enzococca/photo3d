package com.enzo.photo3d

import android.Manifest
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CameraAlt
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.ui.platform.LocalView
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import java.io.File
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: android.os.Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { MaterialTheme { App() } }
    }
}

/** Nome del motore mostrato nel riassunto della sessione ("metashape"/"odm"/"open"/"ppg"). */
fun nomeMotore(engine: String): String = when (engine) {
    "odm" -> "WebODM"
    "open" -> "Open"
    "ppg" -> "PyArchInit"
    else -> "Metashape"
}

@Composable
fun App(vm: AppVM = viewModel()) {
    val nav = rememberNavController()
    LaunchedEffect(Unit) { vm.scoperta.avvia(); vm.sincronizzaPiani() }   // anche i piani rimasti «da mandare»
    NavHost(nav, startDestination = "lista") {
        composable("lista") {
            Lista(vm, apri = { nav.navigate("dettaglio/$it") },
                  cattura = { nav.navigate("cattura/$it") },
                  drone = { nav.navigate("drone/$it") })
        }
        composable("cattura/{id}") { back ->
            Cattura(vm, back.arguments?.getString("id") ?: "") { nav.popBackStack() }
        }
        composable("drone/{id}") { back ->
            SchermataDrone(vm, back.arguments?.getString("id") ?: "") { nav.popBackStack() }
        }
        composable("dettaglio/{id}") { back ->
            Dettaglio(vm, back.arguments?.getString("id") ?: "",
                      cattura = { nav.navigate("cattura/$it") },
                      apriDrone = { nav.navigate("drone/$it") },
                      chiudi = { nav.popBackStack() })
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)
@Composable
fun Lista(vm: AppVM, apri: (String) -> Unit, cattura: (String) -> Unit, drone: (String) -> Unit) {
    val sessioni by vm.sessioni.collectAsState()
    var daEliminare by remember { mutableStateOf<Sessione?>(null) }
    var dalComputer by remember { mutableStateOf<List<SessioneServer>?>(null) }
    val nessunMacTesto = stringResource(R.string.nessun_mac)
    var erroreLista by remember { mutableStateOf<String?>(null) }
    val servente by vm.scoperta.servente.collectAsState()
    var nuova by remember { mutableStateOf(false) }
    var impostazioni by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.ricarica(); vm.controllaAggiornamenti() }
    Scaffold(
        topBar = {
            TopAppBar(title = { Text(stringResource(R.string.app_nome)) }, actions = {
                // le elaborazioni che stanno sul computer, fatte da qualunque dispositivo: come «Sessioni sul Mac» su iPhone
                TextButton(onClick = {
                    vm.sessioniDalServer { lista, errore ->
                        if (lista == null) erroreLista = errore ?: nessunMacTesto
                        else dalComputer = lista
                    }
                }) { Text(stringResource(R.string.dal_computer)) }
                IconButton(onClick = { impostazioni = true }) { Icon(Icons.Default.Settings, stringResource(R.string.impostazioni)) }
                IconButton(onClick = { nuova = true }) { Icon(Icons.Default.Add, stringResource(R.string.nuova)) }
            })
        }
    ) { pad ->
        Column(Modifier.padding(pad)) {
            val manuale = vm.scoperta.manuale
            Text(
                when {
                    manuale != null -> stringResource(R.string.server_manuale_riga, manuale.host, manuale.porta)
                    servente != null -> stringResource(R.string.server_trovato, servente!!.nome, servente!!.host)
                    else -> stringResource(R.string.nessun_mac)
                },
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)
            )
            StrisciaAggiornamento(vm)
            if (sessioni.isNotEmpty()) {
                Text(stringResource(R.string.tieni_premuto_per_eliminare), style = MaterialTheme.typography.labelSmall,
                     modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp))
            }
            LazyColumn {
                items(sessioni, key = { it.id }) { s ->
                    ListItem(
                        headlineContent = { Text(s.nome) },
                        supportingContent = { Text(stringResource(R.string.sessione_riassunto,
                            s.quanteFoto, s.preset, nomeMotore(s.engine))) },
                        trailingContent = if (s.tipo == Sessione.DRONE) {
                            { Text(stringResource(R.string.drone),
                                   style = MaterialTheme.typography.labelSmall) }
                        } else null,
                        modifier = Modifier.combinedClickable(onClick = { apri(s.id) },
                                                              onLongClick = { daEliminare = s })
                    )
                    HorizontalDivider()
                }
            }
        }
    }
    daEliminare?.let { s ->
        ConfermaEliminazione(s, annulla = { daEliminare = null }) { daEliminare = null; vm.elimina(s.id) }
    }
    dalComputer?.let { lista ->
        AlertDialog(onDismissRequest = { dalComputer = null },
            title = { Text(stringResource(R.string.sessioni_sul_computer)) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(stringResource(if (lista.isEmpty()) R.string.sessioni_tutte_qui else R.string.sessioni_spiega),
                         style = MaterialTheme.typography.bodySmall)
                    lista.forEach { s ->
                        ListItem(
                            headlineContent = { Text(s.nome) },
                            supportingContent = { Text(stringResource(R.string.sessione_server_riga, s.foto,
                                stringResource(nomeStato(s.stato)), s.dispositivo ?: "—")) },
                            modifier = Modifier.clickable { dalComputer = null; apri(vm.adotta(s)) })
                        HorizontalDivider()
                    }
                }
            },
            confirmButton = { TextButton(onClick = { dalComputer = null }) { Text(stringResource(R.string.annulla)) } })
    }
    erroreLista?.let { testo ->
        AlertDialog(onDismissRequest = { erroreLista = null }, text = { Text(testo) },
            confirmButton = { TextButton(onClick = { erroreLista = null }) { Text("OK") } })
    }
    if (nuova) NuovaSessione(vm, chiudi = { nuova = false }, cattura = cattura, drone = drone)
    if (impostazioni) Impostazioni(vm) { impostazioni = false }
}

/**
 * La riga dell'aggiornamento: compare solo quando c'è davvero una versione nuova, e
 * accompagna scarico e installazione senza rubare la schermata a chi vuole solo scattare.
 */
/** Eliminare toglie dal TELEFONO foto e sessione, per sempre; quel che è già sul computer resta lì. */
@Composable
fun ConfermaEliminazione(s: Sessione, annulla: () -> Unit, elimina: () -> Unit) {
    AlertDialog(onDismissRequest = annulla,
        title = { Text(stringResource(R.string.elimina_titolo, s.nome)) },
        text = { Text(stringResource(R.string.elimina_spiega, s.foto.size)) },
        confirmButton = { TextButton(onClick = elimina) {
            Text(stringResource(R.string.elimina), color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton(onClick = annulla) { Text(stringResource(R.string.annulla)) } })
}

@Composable
fun StrisciaAggiornamento(vm: AppVM) {
    val stato by vm.aggiornatore.stato.collectAsState()
    if (stato is StatoAggiornamento.Fermo) return
    Surface(color = MaterialTheme.colorScheme.secondaryContainer,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
            shape = MaterialTheme.shapes.medium) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            when (val s = stato) {
                is StatoAggiornamento.Disponibile -> {
                    Text(stringResource(R.string.aggiornamento_pronto, s.quale.versione,
                                        s.quale.megaByte),
                         style = MaterialTheme.typography.bodyMedium)
                    if (s.quale.note.isNotBlank()) {
                        Text(s.quale.note, style = MaterialTheme.typography.bodySmall)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { vm.scaricaAggiornamento(s.quale) }) {
                            Text(stringResource(R.string.aggiorna_ora))
                        }
                        TextButton(onClick = { vm.aggiornatore.dimentica() }) {
                            Text(stringResource(R.string.piu_tardi))
                        }
                    }
                }
                is StatoAggiornamento.Scarico -> {
                    Text(stringResource(R.string.aggiornamento_scarico,
                             (s.fatti / 1_048_576).toInt(), (s.totali / 1_048_576).toInt()),
                         style = MaterialTheme.typography.bodySmall)
                    LinearProgressIndicator(
                        progress = { s.fatti.toFloat() / s.totali.coerceAtLeast(1) },
                        modifier = Modifier.fillMaxWidth())
                }
                is StatoAggiornamento.Pronto -> {
                    // Android chiede il permesso di installare da questa app la prima volta:
                    // se manca, installa() porta nella schermata giusta e qui si resta pronti
                    Text(stringResource(R.string.aggiornamento_scaricato, s.quale.versione),
                         style = MaterialTheme.typography.bodyMedium)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { vm.aggiornatore.installa(s.file) }) {
                            Text(stringResource(R.string.installa))
                        }
                        TextButton(onClick = { vm.aggiornatore.dimentica() }) {
                            Text(stringResource(R.string.piu_tardi))
                        }
                    }
                }
                is StatoAggiornamento.Errore -> {
                    Text(s.messaggio, style = MaterialTheme.typography.bodySmall,
                         color = MaterialTheme.colorScheme.error)
                    TextButton(onClick = { vm.aggiornatore.dimentica() }) {
                        Text(stringResource(R.string.chiudi))
                    }
                }
                StatoAggiornamento.Fermo -> Unit
            }
        }
    }
}

@Composable
fun Impostazioni(vm: AppVM, chiudi: () -> Unit) {
    var scanner by remember { mutableStateOf(false) }
    var host by remember { mutableStateOf(vm.scoperta.manuale?.host ?: "") }
    var porta by remember { mutableStateOf((vm.scoperta.manuale?.porta ?: 8765).toString()) }
    var token by remember { mutableStateOf(vm.scoperta.token) }
    AlertDialog(
        onDismissRequest = chiudi,
        title = { Text(stringResource(R.string.server_manuale)) },
        text = {
            val fuoco = LocalFocusManager.current
            // una riga a testa e il tasto "Fine": con la tastiera normale l'invio andava a
            // capo e la tastiera restava aperta sopra i pulsanti
            fun tastiera(tipo: KeyboardType) = KeyboardOptions(keyboardType = tipo, imeAction = ImeAction.Done)
            val chiudiTastiera = KeyboardActions(onDone = { fuoco.clearFocus() })
            Column {
                OutlinedTextField(host, { host = it }, label = { Text(stringResource(R.string.indirizzo)) },
                                  singleLine = true, keyboardOptions = tastiera(KeyboardType.Uri),
                                  keyboardActions = chiudiTastiera)
                OutlinedTextField(porta, { porta = it.filter(Char::isDigit) }, label = { Text(stringResource(R.string.porta)) },
                                  singleLine = true, keyboardOptions = tastiera(KeyboardType.Number),
                                  keyboardActions = chiudiTastiera)
                OutlinedTextField(token, { token = it }, label = { Text(stringResource(R.string.token)) },
                                  singleLine = true, keyboardOptions = tastiera(KeyboardType.Text),
                                  keyboardActions = chiudiTastiera)
                TextButton(onClick = { scanner = true }) { Text(stringResource(R.string.inquadra_qr)) }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                vm.scoperta.manuale = if (host.isBlank()) null
                    else Servente("manuale", host.trim(), porta.toIntOrNull() ?: 8765)
                vm.scoperta.token = token
                chiudi()
            }) { Text(stringResource(R.string.salva)) }
        },
        dismissButton = { TextButton(onClick = chiudi) { Text(stringResource(R.string.annulla)) } }
    )
    if (scanner) {
        Dialog(onDismissRequest = { scanner = false }) {
            Surface(shape = MaterialTheme.shapes.large) {
                Box(Modifier.height(520.dp)) {
                    ScansionaQR(chiudi = { scanner = false }) { letto ->
                        host = letto.host
                        porta = letto.porta.toString()
                        letto.token?.let { token = it }
                        scanner = false
                    }
                }
            }
        }
    }
}

@Composable
fun NuovaSessione(vm: AppVM, chiudi: () -> Unit, cattura: (String) -> Unit,
                  drone: (String) -> Unit) {
    val nomeOggetto = stringResource(R.string.tipo_oggetto)
    val nomeDrone = stringResource(R.string.drone)
    var tipo by remember { mutableStateOf(Sessione.OGGETTO) }
    var nome by remember { mutableStateOf(nomeOggetto) }
    var preset by remember { mutableStateOf("medium") }
    var engine by remember { mutableStateOf("metashape") }
    // il nome di partenza segue il tipo, ma non tocca quello scritto a mano
    fun scegliTipo(nuovo: String) {
        if (nome == nomeOggetto || nome == nomeDrone) nome = if (nuovo == Sessione.DRONE) nomeDrone else nomeOggetto
        tipo = nuovo
    }
    AlertDialog(
        onDismissRequest = chiudi,
        title = { Text(stringResource(R.string.nuova_sessione)) },
        text = {
            // il fuoco si legge qui dentro: il dialogo ha una finestra sua, e quello di
            // fuori non chiuderebbe questa tastiera
            val fuoco = LocalFocusManager.current
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                // prima di tutto: si gira attorno a un oggetto o si vola? Da qui dipende
                // dove si finisce appena creata la sessione
                if (BuildConfig.DRONE) {
                    Text(stringResource(R.string.tipo_sessione),
                         style = MaterialTheme.typography.bodySmall)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(tipo == Sessione.OGGETTO, onClick = { scegliTipo(Sessione.OGGETTO) },
                                   label = { Text(nomeOggetto) })
                        FilterChip(tipo == Sessione.DRONE, onClick = { scegliTipo(Sessione.DRONE) },
                                   label = { Text(nomeDrone) })
                    }
                }
                OutlinedTextField(nome, { nome = it }, label = { Text(stringResource(R.string.nome)) },
                                  singleLine = true,
                                  keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                                  keyboardActions = KeyboardActions(onDone = { fuoco.clearFocus() }))
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("preview", "medium", "high").forEach { p ->
                        FilterChip(preset == p, onClick = { preset = p }, label = { Text(p) })
                    }
                }
                // due righe: quattro motori in una non stanno nella finestra di un telefono
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    FilterChip(engine == "metashape", onClick = { engine = "metashape" }, label = { Text("Metashape") })
                    FilterChip(engine == "odm", onClick = { engine = "odm" }, label = { Text("WebODM") })
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    FilterChip(engine == "open", onClick = { engine = "open" },
                               label = { Text(stringResource(R.string.motore_open)) })
                    FilterChip(engine == "ppg", onClick = { engine = "ppg" },
                               label = { Text(stringResource(R.string.motore_ppg)) })
                }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                val volo = tipo == Sessione.DRONE
                val s = Sessione(nome = nome.trim().ifEmpty { if (volo) nomeDrone else nomeOggetto },
                                 preset = preset, engine = engine, tipo = tipo,
                                 // dall'alto non c'è uno sfondo da togliere: le maschere
                                 // ritaglierebbero il terreno
                                 // (e PyArchInit le maschere non le usa)
                                 useMasks = !volo && engine != "odm" && engine != "ppg")
                vm.archivio.salva(s)
                vm.ricarica()
                chiudi()
                if (volo) drone(s.id) else cattura(s.id)
            }) { Text(stringResource(if (tipo == Sessione.DRONE) R.string.pianifica_volo
                                     else R.string.scatta)) }
        },
        dismissButton = { TextButton(onClick = chiudi) { Text(stringResource(R.string.annulla)) } }
    )
}

@Composable
fun Cattura(vm: AppVM, id: String, fine: () -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    var permesso by remember { mutableStateOf(
        ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED) }
    val chiedi = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { permesso = it }
    LaunchedEffect(Unit) { if (!permesso) chiedi.launch(Manifest.permission.CAMERA) }
    var contatore by remember { mutableStateOf(vm.archivio.carica(id)?.foto?.size ?: 0) }
    var erroreScatto by remember { mutableStateOf<String?>(null) }
    val scatto = remember { ImageCapture.Builder().setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY).build() }
    // Lo scatto deve farsi sentire: lampo bianco sull'anteprima, clic dell'otturatore, vibrazione,
    // tasto fermo finché la foto non è salvata. Prima il tasto non dava nessun segno («non so se ha
    // scattato», tester con Pixel 9, 2026-10-09).
    val lampo = remember { Animatable(0f) }
    val ambito = rememberCoroutineScope()
    val vistaCamera = LocalView.current
    var inScatto by remember { mutableStateOf(false) }
    val suono = remember { android.media.MediaActionSound().apply { load(android.media.MediaActionSound.SHUTTER_CLICK) } }
    DisposableEffect(Unit) { onDispose { suono.release() } }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        if (permesso) {
            AndroidView(factory = { ctx ->
                val vista = PreviewView(ctx)
                val futuro = ProcessCameraProvider.getInstance(ctx)
                futuro.addListener({
                    val fornitore = futuro.get()
                    val anteprima = androidx.camera.core.Preview.Builder().build()
                    anteprima.surfaceProvider = vista.surfaceProvider
                    fornitore.unbindAll()
                    val camera = fornitore.bindToLifecycle(
                        lifecycle, CameraSelector.DEFAULT_BACK_CAMERA, anteprima, scatto)
                    // REQUISITO: la focale non cambia mai tra gli scatti — zoom inchiodato a 1x.
                    camera.cameraControl.setZoomRatio(1f)
                }, ContextCompat.getMainExecutor(ctx))
                vista
            }, modifier = Modifier.fillMaxSize())
        }
        if (lampo.value > 0f) {
            Box(Modifier.fillMaxSize().background(Color.White.copy(alpha = lampo.value)))
        }
        Text("$contatore", color = Color.White, style = MaterialTheme.typography.headlineMedium,
             modifier = Modifier.align(Alignment.TopEnd).safeDrawingPadding().padding(18.dp))
        erroreScatto?.let {
            Text(stringResource(R.string.foto_non_riuscita, it), color = Color.White,
                 style = MaterialTheme.typography.bodyMedium,
                 modifier = Modifier.align(Alignment.Center).padding(24.dp)
                     .background(Color(0xCCB3261E)).padding(12.dp))
        }
        Row(Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(24.dp),
            horizontalArrangement = Arrangement.spacedBy(24.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = fine) { Text(stringResource(R.string.fine), color = Color.White) }
            FilledIconButton(enabled = !inScatto, onClick = {
                val s = vm.archivio.carica(id) ?: return@FilledIconButton
                erroreScatto = null
                inScatto = true
                vistaCamera.performHapticFeedback(android.view.HapticFeedbackConstants.KEYBOARD_TAP)
                suono.play(android.media.MediaActionSound.SHUTTER_CLICK)
                ambito.launch { lampo.snapTo(0.85f); lampo.animateTo(0f, tween(260)) }
                val destinazione = vm.archivio.fileFoto(s.id, s.prossimoNome())
                val opzioni = ImageCapture.OutputFileOptions.Builder(destinazione).build()
                scatto.takePicture(opzioni, ContextCompat.getMainExecutor(context),
                    object : ImageCapture.OnImageSavedCallback {
                        override fun onImageSaved(esito: ImageCapture.OutputFileResults) {
                            s.foto.add(destinazione.name)
                            s.stato = "captured"
                            vm.archivio.salva(s)
                            contatore = s.foto.size
                            inScatto = false
                            vm.ricarica()
                        }
                        // Una foto non riuscita (memoria piena, camera occupata) va detta: prima l'errore
                        // si buttava via, il contatore restava fermo e non si capiva perché.
                        override fun onError(e: ImageCaptureException) {
                            destinazione.delete()                       // niente file a metà nella sessione
                            erroreScatto = e.message ?: e.imageCaptureError.toString()
                            inScatto = false
                        }
                    })
            }, modifier = Modifier.size(76.dp)) {
                if (inScatto) CircularProgressIndicator(Modifier.size(28.dp), strokeWidth = 3.dp)
                else Icon(Icons.Default.CameraAlt, stringResource(R.string.scatta))
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Dettaglio(vm: AppVM, id: String, cattura: (String) -> Unit, apriDrone: (String) -> Unit = {},
              chiudi: () -> Unit = {}) {
    val context = LocalContext.current
    var sessione by remember { mutableStateOf(vm.archivio.carica(id)) }
    val invio by vm.invio.collectAsState()
    // mentre le foto salgono al Mac, o il Mac sta elaborando, lo schermo resta acceso: spegnendosi
    // il caricamento si interrompeva a metà
    val vistaSessione = androidx.compose.ui.platform.LocalView.current
    val statoGrezzo by vm.statoServer.collectAsState()
    val seguita by vm.sessioneSeguita.collectAsState()
    // solo lo stato di QUESTA sessione: aprendo un volo da 103 foto compariva «13 su 16» di un altro progetto
    val stato = statoGrezzo.takeIf { seguita == id }
    val errore by vm.errore.collectAsState()
    val proponiInstallazione by vm.proponiInstallazione.collectAsState()
    val lavoroInCorso = invio != null || stato?.status in listOf("uploading", "queued", "processing")
    DisposableEffect(lavoroInCorso) {
        vistaSessione.keepScreenOn = lavoroInCorso
        onDispose { vistaSessione.keepScreenOn = false }
    }
    val installazione by vm.installazione.collectAsState()
    var fotoScelta by remember { mutableStateOf<String?>(null) }
    val titoloCondivisione = stringResource(R.string.condividi)
    val nessunServerTesto = stringResource(R.string.nessun_mac)
    val importa = rememberLauncherForActivityResult(
        ActivityResultContracts.PickMultipleVisualMedia()) { uris: List<Uri> ->
        var s = sessione ?: return@rememberLauncherForActivityResult
        uris.forEach { uri ->
            context.contentResolver.openInputStream(uri)?.use { flusso ->
                val bmp = BitmapFactory.decodeStream(flusso) ?: return@use
                val uscita = java.io.ByteArrayOutputStream()
                bmp.compress(android.graphics.Bitmap.CompressFormat.JPEG, 92, uscita)
                s = vm.archivio.aggiungiFoto(s, uscita.toByteArray())
            }
        }
        s.stato = "captured"; vm.archivio.salva(s); sessione = s; vm.ricarica()
    }
    // si segue la sessione finché la si guarda, e uscendo si smette
    DisposableEffect(id) {
        vm.segui(id)
        onDispose { vm.smettiDiSeguire() }
    }
    val s = sessione ?: return
    var daEliminare by remember { mutableStateOf(false) }
    if (daEliminare) {
        ConfermaEliminazione(s, annulla = { daEliminare = false }) {
            daEliminare = false
            vm.elimina(s.id)
            chiudi()
        }
    }
    Scaffold(topBar = { TopAppBar(title = { Text(s.nome) }, actions = {
        // mentre si invia o si elabora non si elimina: si toglierebbero le foto da sotto il caricamento
        TextButton(enabled = !lavoroInCorso, onClick = { daEliminare = true }) {
            Text(stringResource(R.string.elimina), color = if (lavoroInCorso) Color.Unspecified else MaterialTheme.colorScheme.error)
        }
    }) }) { pad ->
        LazyColumn(Modifier.padding(pad).padding(horizontal = 16.dp),
                   verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item {
                Text(stringResource(R.string.sessione_riassunto, s.quanteFoto, s.preset,
                    nomeMotore(s.engine)))
                // una sessione adottata dal computer qui non ha foto: va detto, o la griglia vuota sembra un guasto
                if (s.foto.isEmpty() && s.fotoSulServer > 0) {
                    Text(stringResource(R.string.foto_sul_computer, s.fotoSulServer),
                         style = MaterialTheme.typography.bodySmall)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    // in una sessione di volo il drone è il gesto principale, non l'ultimo
                    if (BuildConfig.DRONE && s.tipo == Sessione.DRONE) {
                        Button(onClick = { apriDrone(s.id) }) { Text(stringResource(R.string.drone)) }
                    }
                    OutlinedButton(onClick = { cattura(s.id) }) { Text(stringResource(R.string.scatta)) }
                    OutlinedButton(onClick = {
                        importa.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    }) { Text(stringResource(R.string.dalla_galleria)) }
                    if (BuildConfig.DRONE && s.tipo != Sessione.DRONE) {
                        OutlinedButton(onClick = { apriDrone(s.id) }) { Text(stringResource(R.string.drone)) }
                    }
                }
            }
            item {
                if (s.useMasks) {
                    Text(s.objectPhoto?.let { stringResource(R.string.oggetto_toccato, it) }
                             ?: stringResource(R.string.maschere_attive),
                         style = MaterialTheme.typography.bodySmall)
                }
            }
            item {
                invio?.let {
                    LinearProgressIndicator(progress = { it.quota }, modifier = Modifier.fillMaxWidth())
                    if (it.riga.isNotEmpty()) Text(it.riga, style = MaterialTheme.typography.bodySmall)
                }
                errore?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                installazione?.let { messaggio ->
                    LinearProgressIndicator()
                    Text(stringResource(R.string.motore_installazione_corso), style = MaterialTheme.typography.bodySmall)
                    if (messaggio.isNotEmpty()) Text(messaggio, style = MaterialTheme.typography.bodySmall)
                }
                Button(enabled = invio == null && installazione == null && s.foto.isNotEmpty(),
                       onClick = { vm.invia(s.id) }) {
                    Text(if (s.stato == "uploaded") stringResource(R.string.invia_di_nuovo) else stringResource(R.string.invia_al_mac))
                }
            }
            item {
                stato?.let { st ->
                    Text(stringResource(R.string.stato_riga, stringResource(nomeStato(st.status))) +
                         // la fase e la percentuale servono mentre lavora: a cose fatte ripeterebbero
                         // lo stato in inglese («fatto · done 100%»)
                         (st.stage?.takeIf { st.status == "processing" || st.status == "queued" }
                             ?.let { " · $it ${st.progress.toInt()}%" } ?: ""))
                    st.error?.let { Text(it, color = MaterialTheme.colorScheme.error,
                                         style = MaterialTheme.typography.bodySmall) }
                    // I punti di controllo si segnano sulle foto che stanno già sul server: appena
                    // sono arrivate, prima o dopo l'elaborazione. La pagina è quella del server.
                    if (st.status != "uploading") {
                        OutlinedButton(onClick = {
                            val indirizzo = VisoreModello.indirizzoGcp(vm.scoperta.attuale(), vm.scoperta.token, s.id)
                            if (indirizzo == null) vm.errore.value = nessunServerTesto
                            else VisoreModello.apri(context, indirizzo)
                        }) { Text(stringResource(R.string.punti_di_controllo)) }
                    }
                    // a cose finite (o fallite) l'elaborazione si può rilanciare dal telefono: le foto sono già là
                    if (st.status == "done" || st.status == "failed") {
                        OutlinedButton(onClick = { vm.rielabora(s) { guasto -> vm.errore.value = guasto } }) {
                            Text(stringResource(R.string.rielabora))
                        }
                    }
                    if (st.status == "done") {
                        Text(stringResource(R.string.camere_facce,
                                 st.camerasAligned ?: 0, st.camerasTotal ?: 0, st.faces ?: 0))
                        // il modello si guarda qui, senza scaricarlo: la pagina 3D la serve il Mac
                        Button(onClick = {
                            val indirizzo = VisoreModello.indirizzo(vm.scoperta.attuale(), vm.scoperta.token,
                                                                    s.id, s.nome)
                            if (indirizzo == null) vm.errore.value = nessunServerTesto
                            else VisoreModello.apri(context, indirizzo)
                        }) { Text(stringResource(R.string.vedi_modello)) }
                        OutlinedButton(onClick = {
                            vm.scaricaExport(s.id) { file ->
                                if (file == null) return@scaricaExport
                                val uri = FileProvider.getUriForFile(context, "com.enzo.photo3d.files", file)
                                context.startActivity(Intent.createChooser(
                                    Intent(Intent.ACTION_SEND).apply {
                                        type = "application/zip"
                                        putExtra(Intent.EXTRA_STREAM, uri)
                                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                    }, titoloCondivisione))
                            }
                        }) { Text(stringResource(R.string.condividi_modello)) }
                        OutlinedButton(onClick = {
                            vm.scaricaNuvola(s.id) { file ->
                                if (file == null) return@scaricaNuvola
                                val uri = FileProvider.getUriForFile(context, "com.enzo.photo3d.files", file)
                                context.startActivity(Intent.createChooser(
                                    Intent(Intent.ACTION_SEND).apply {
                                        type = "application/octet-stream"
                                        putExtra(Intent.EXTRA_STREAM, uri)
                                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                    }, titoloCondivisione))
                            }
                        }) { Text(stringResource(R.string.condividi_nuvola)) }
                    }
                }
            }
            item {
                LazyVerticalGrid(columns = GridCells.Adaptive(90.dp),
                                 modifier = Modifier.height(360.dp),
                                 verticalArrangement = Arrangement.spacedBy(4.dp),
                                 horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    items(s.foto) { nome ->
                        Miniatura(vm.archivio.fileFoto(s.id, nome),
                                  evidenziata = nome == s.objectPhoto,
                                  tocco = { fotoScelta = nome })
                    }
                }
            }
        }
    }
    fotoScelta?.let { nome ->
        ToccaOggetto(file = vm.archivio.fileFoto(s.id, nome), chiudi = { fotoScelta = null }) { x, y ->
            s.objectPointX = x; s.objectPointY = y; s.objectPhoto = nome
            vm.archivio.salva(s); sessione = vm.archivio.carica(id); fotoScelta = null
        }
    }
    proponiInstallazione?.let { proposta ->
        AlertDialog(
            onDismissRequest = { vm.annullaInstallazione() },
            title = { Text(stringResource(R.string.motore_non_installato)) },
            text = { Text(stringResource(if (proposta.motore == "ppg") R.string.motore_ppg_assente
                                         else R.string.motore_open_assente)) },
            confirmButton = {
                TextButton(onClick = { vm.installaMotore() }) {
                    Text(stringResource(R.string.installa_motore, proposta.megaByte))
                }
            },
            dismissButton = { TextButton(onClick = { vm.annullaInstallazione() }) { Text(stringResource(R.string.annulla)) } }
        )
    }
}

@Composable
fun Miniatura(file: File, evidenziata: Boolean, tocco: () -> Unit) {
    val bmp = remember(file.path) {
        val opts = BitmapFactory.Options().apply { inSampleSize = 8 }
        BitmapFactory.decodeFile(file.path, opts)
    }
    bmp?.let {
        Image(it.asImageBitmap(), contentDescription = null,
              contentScale = ContentScale.Crop,
              modifier = Modifier.aspectRatio(1f)
                  .background(if (evidenziata) Color.Yellow else Color.Transparent)
                  .padding(if (evidenziata) 2.dp else 0.dp)
                  .clickable(onClick = tocco))
    }
}

/** Tocca l'oggetto sulla foto: coordinate normalizzate 0..1 come sull'app iOS. */
@Composable
fun ToccaOggetto(file: File, chiudi: () -> Unit, scelto: (Double, Double) -> Unit) {
    val bmp = remember(file.path) { BitmapFactory.decodeFile(file.path) } ?: return
    var misura by remember { mutableStateOf(androidx.compose.ui.unit.IntSize.Zero) }
    AlertDialog(
        onDismissRequest = chiudi,
        title = { Text(stringResource(R.string.tocca_oggetto)) },
        text = {
            Image(bmp.asImageBitmap(), contentDescription = null,
                  contentScale = ContentScale.Fit,
                  modifier = Modifier.fillMaxWidth()
                      .onSizeChanged { misura = it }
                      .pointerInput(Unit) {
                          detectTapGestures { pos ->
                              // l'immagine è in Fit: calcola l'area davvero occupata
                              val rapportoFoto = bmp.width.toFloat() / bmp.height
                              val rapportoVista = misura.width.toFloat() / misura.height.coerceAtLeast(1)
                              var larghezza = misura.width.toFloat()
                              var altezza = misura.height.toFloat()
                              if (rapportoVista > rapportoFoto) larghezza = altezza * rapportoFoto
                              else altezza = larghezza / rapportoFoto
                              val sx = (misura.width - larghezza) / 2f
                              val sy = (misura.height - altezza) / 2f
                              val x = ((pos.x - sx) / larghezza).toDouble()
                              val y = ((pos.y - sy) / altezza).toDouble()
                              if (x in 0.0..1.0 && y in 0.0..1.0) scelto(x, y)
                          }
                      })
        },
        confirmButton = { TextButton(onClick = chiudi) { Text(stringResource(R.string.annulla)) } }
    )
}
