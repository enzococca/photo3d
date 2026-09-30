package com.enzo.photo3d

import android.Manifest
import androidx.compose.runtime.saveable.rememberSaveable
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import java.io.File
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Il drone in pochi gesti: collega il telecomando, scegli o importa il piano, manda la tratta,
 * decolla; se il drone rientra prima della fine, riprendi da dove ha lasciato. Poi le foto.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SchermataDrone(vm: AppVM, idSessione: String, chiudi: () -> Unit) {
    val stato by vm.drone.stato.collectAsState()
    val scarico by vm.drone.scarico.collectAsState()
    val scelta by vm.sceltaFoto.collectAsState()
    var soloQuestoVolo by remember { mutableStateOf(true) }
    // il terreno attorno al sito, se il piano lo porta con sé: serve a riportare le quote al punto
    // in cui il drone decolla davvero
    var terrenoPiano by remember { mutableStateOf<TerrenoDelPiano?>(null) }
    var saltaVirate by remember { mutableStateOf(vm.drone.saltaVirate) }
    var sogliaRientro by remember { mutableStateOf(vm.drone.sogliaRientro) }

    val missione by vm.drone.missione.collectAsState()
    val telemetria by vm.drone.telemetria.collectAsState()
    var vistaVolo by remember { mutableStateOf(false) }
    var seguiDrone by remember { mutableStateOf(true) }
    var messaggio by remember { mutableStateOf<String?>(null) }
    var lato by remember { mutableStateOf("60") }
    var altezza by remember { mutableStateOf("40") }
    var avanti by remember { mutableStateOf("80") }
    var lateraleSovrapp by remember { mutableStateOf("65") }
    var velocita by remember { mutableStateOf("5") }
    var minutiBatteria by remember { mutableStateOf("18") }
    var modo by remember { mutableStateOf(ModoScatto.INTERVALLO) }
    var altaRisoluzione by remember { mutableStateOf(false) }
    var occupato by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf(ProfiloCamera.MINI4PRO) }
    var menuCamera by remember { mutableStateOf(false) }
    var orientamento by remember { mutableStateOf(0f) }
    var inclinazione by remember { mutableStateOf(-90f) }
    var posDrone by remember { mutableStateOf<PuntoVolo?>(null) }
    // la posizione dai dati in diretta (molte volte al secondo); il giro ogni due secondi resta di scorta
    val posizioneViva = telemetria.posizione ?: posDrone
    var occhioAperto by remember { mutableStateOf(false) }
    var centro by remember { mutableStateOf<PuntoVolo?>(null) }
    var inquadra by remember { mutableStateOf<PuntoVolo?>(null) }   // dove riportare la mappa
    // vero appena il centro è deciso: dal GPS, dal drone, dal dito dell'utente o da un file
    var centroDeciso by remember { mutableStateOf(false) }
    var seguiMappa by remember { mutableStateOf(true) }
    var satellite by remember { mutableStateOf(true) }
    // i blocchi disegnati qui (griglie, anelli, percorsi): quale si sta lavorando e che cosa si tocca sulla mappa
    val etichetteBlocco = mapOf(TipoBlocco.GRIGLIA to stringResource(R.string.blocco_griglia),
                                TipoBlocco.ANELLO to stringResource(R.string.blocco_anello),
                                TipoBlocco.PERCORSO to stringResource(R.string.blocco_percorso))
    var blocchi by remember { mutableStateOf(listOf(Blocco(TipoBlocco.GRIGLIA, etichetteBlocco.getValue(TipoBlocco.GRIGLIA) + " 1"))) }
    var bloccoScelto by remember { mutableStateOf(0) }
    var modoDisegno by remember { mutableStateOf<ModoDisegno?>(null) }
    var raggio by remember { mutableStateOf("30") }
    var scaricoTerreno by remember { mutableStateOf(false) }
    // i percorsi letti da un file (KML, KMZ, GeoJSON) e quale si sta volando: -1 è la griglia
    var importati by remember { mutableStateOf<List<Percorso>>(emptyList()) }
    var scelto by remember { mutableStateOf(-1) }
    var versoCentro by remember { mutableStateOf<Boolean?>(null) }
    var trattaScelta by remember { mutableStateOf(1) }
    // un volo lasciato a metà in una sessione precedente: si può riprendere da lì
    var ripresa by remember { mutableStateOf(vm.drone.avanzamentoSalvato(idSessione)) }
    // i testi mostrati dentro i callback vanno letti qui: stringResource vive solo nelle viste
    val testoServePosizione = stringResource(R.string.serve_pos_breve)
    val provaVoceTesto = stringResource(R.string.voce_prova_detta)
    val testoTrattaSconosciuta = stringResource(R.string.tratta_sconosciuta)
    val testoNienteDaRiprendere = stringResource(R.string.niente_da_riprendere)
    val testoNessunaFoto = stringResource(R.string.nessuna_foto)
    val testoFotoAggiunte = stringResource(R.string.foto_aggiunte)
    val testoPianoImportato = stringResource(R.string.piano_importato)
    val testoPianoVuoto = stringResource(R.string.piano_non_letto)
    val testoPianoErrore = stringResource(R.string.piano_errore)
    val testoTrattaFinita = stringResource(R.string.tratta_finita)
    val testoVoloCompleto = stringResource(R.string.volo_completo)
    val testoCondividiPiano = stringResource(R.string.condividi_piano)
    val testoNessunPianoServer = stringResource(R.string.nessun_piano_server)
    val testoPianoRicordato = stringResource(R.string.piano_ricordato)
    val testoPianoDimenticato = stringResource(R.string.piano_dimenticato)
    val testoNessunRegistro = stringResource(R.string.nessun_registro)
    val testoTerrenoNonDisponibile = stringResource(R.string.terreno_non_disponibile)
    val testoTerrenoScaricato = stringResource(R.string.terreno_scaricato)
    val testoPianoInAttesa = stringResource(R.string.piano_in_attesa_msg)
    val testoZonaPronta = stringResource(R.string.zona_pronta)
    val testoZonaErrore = stringResource(R.string.zona_errore)
    val testoPianoSalvatoServer = stringResource(R.string.piano_salvato_server)
    val testoPianoSalvatoErrore = stringResource(R.string.piano_salvato_errore)
    val nomeSessione = remember { vm.archivio.carica(idSessione)?.nome ?: "piano" }
    // i piani disegnati sul computer col pianificatore del server
    var pianiServer by remember { mutableStateOf<List<PianoServer>?>(null) }
    var pianoDaEliminare by remember { mutableStateOf<PianoServer?>(null) }
    var cercoPiani by remember { mutableStateOf(false) }

    // quando il drone si presenta, il profilo giusto si sceglie da solo
    LaunchedEffect(stato) {
        (stato as? StatoDrone.Collegato)?.let { camera = ProfiloCamera.perModello(it.modello) }
    }

    // Lo schermo non si spegne mentre c'è qualcosa in ballo: in volo si guarda la mappa, e uno
    // schermo che si spegne mentre scarica interrompe il trasferimento dal drone.
    val vista = androidx.compose.ui.platform.LocalView.current
    val daTenereAcceso = missione.fase == FaseMissione.IN_VOLO || missione.fase == FaseMissione.CARICAMENTO ||
                         missione.fase == FaseMissione.INTERROTTA || scarico != null
    DisposableEffect(daTenereAcceso) {
        vista.keepScreenOn = daTenereAcceso
        onDispose { vista.keepScreenOn = false }
    }

    LaunchedEffect(Unit) { vm.drone.avvia() }
    // la posizione del drone, ogni due secondi: alimenta il pallino verde sulla mappa
    LaunchedEffect(Unit) {
        while (true) {
            posDrone = vm.drone.posizioneDrone()
            // il drone ha il GPS migliore: appena si presenta, la mappa va da lui
            posDrone?.let {
                if (!centroDeciso) { centroDeciso = true; centro = it; inquadra = it }
            }
            kotlinx.coroutines.delay(2000)
        }
    }

    // Il GPS del telefono: dichiarare il permesso nel manifest non basta, senza il sì
    // dell'utente le API di posizione non rispondono e la mappa resta a (0,0), cioè in
    // mezzo all'Atlantico al largo dell'Africa.
    val contesto = LocalContext.current
    var permessoPosizione by remember { mutableStateOf(vm.drone.permessoPosizione()) }
    // il piano disegnato che aspetta il computer spento: si vede qui e parte da solo appena il computer c'è
    var inAttesaDelComputer by remember { mutableStateOf(PianiSalvati.inAttesa(contesto, idSessione)) }
    LaunchedEffect(Unit) { vm.sincronizzaPiani { _, _ -> inAttesaDelComputer = PianiSalvati.inAttesa(contesto, idSessione) } }
    // la zona preparata per lavorare senza rete: (fatte, totali) mentre scarica, l'esito dopo
    var preparoZona by remember { mutableStateOf<Pair<Int, Int>?>(null) }
    var esitoZona by remember { mutableStateOf<String?>(null) }
    val chiediPosizione = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { esiti -> permessoPosizione = esiti.values.any { it } }
    LaunchedEffect(Unit) {
        if (!permessoPosizione) chiediPosizione.launch(arrayOf(
            Manifest.permission.ACCESS_FINE_LOCATION,
            Manifest.permission.ACCESS_COARSE_LOCATION))
    }

    // il centro parte dal drone (o dal telefono), poi lo comanda la mappa; se non c'è
    // posizione si riparte dall'ultimo volo preparato, così non si finisce in mezzo al mare
    val preferenze = contesto.getSharedPreferences("photo3d", Context.MODE_PRIVATE)
    LaunchedEffect(Unit) {
        if (centro == null) {
            val lat = preferenze.getFloat("ultimaLat", Float.NaN).toDouble()
            val lon = preferenze.getFloat("ultimaLon", Float.NaN).toDouble()
            // (0,0) salvato da una vecchia sessione è il punto nullo, non un luogo
            if (!lat.isNaN() && !lon.isNaN() &&
                (kotlin.math.abs(lat) > 0.0001 || kotlin.math.abs(lon) > 0.0001)) {
                centro = PuntoVolo(lat, lon); inquadra = centro
            }
        }
    }
    // l'ultimo punto noto spesso è vuoto su un telefono appena acceso: si chiede il GPS
    // e si aspetta il primo fix buono, che poi porta la mappa dove siamo davvero
    DisposableEffect(permessoPosizione) {
        if (!permessoPosizione) return@DisposableEffect onDispose { }
        vm.drone.posizione()?.let { centroDeciso = true; centro = it; inquadra = it }
        val ascolto = if (centroDeciso) null else vm.drone.ascoltaPosizioneTelefono { p ->
            if (!centroDeciso) { centroDeciso = true; centro = p; inquadra = p }
        }
        onDispose { ascolto?.close() }
    }
    LaunchedEffect(centro) {
        centro?.let {
            preferenze.edit().putFloat("ultimaLat", it.lat.toFloat())
                .putFloat("ultimaLon", it.lon.toFloat()).apply()
        }
    }

    fun numero(testo: String, seManca: Double): Double = testo.replace(',', '.').toDoubleOrNull() ?: seManca
    val minutiPerBatteria = numero(minutiBatteria, 18.0).coerceAtLeast(3.0)

    /** Il blocco coi valori dei campi: i campi sono l'editor del blocco scelto. */
    fun conCampi(b: Blocco): Blocco = b.copy(
        quota = numero(altezza, b.quota), avanti = numero(avanti, b.avanti), lato = numero(lateraleSovrapp, b.lato),
        velocita = numero(velocita, b.velocita), inclinazione = inclinazione.toDouble(), orientamento = orientamento.toDouble(),
        latoMetri = numero(lato, b.latoMetri), raggio = numero(raggio, b.raggio))
    /** I blocchi con quello scelto aggiornato dai campi: da fare prima di cambiare blocco o di salvare. */
    fun blocchiCoiCampi(): List<Blocco> = blocchi.mapIndexed { i, b -> if (i == bloccoScelto) conCampi(b) else b }
    val centroPiano: PuntoVolo? = centro ?: vm.drone.posizione()
    fun bloccoAttuale(): Blocco? = if (scelto < 0) blocchi.getOrNull(bloccoScelto)?.let { conCampi(it) } else null
    fun pianoDisegnato(): PianoDisegnato = PianoDisegnato(nomeSessione, camera, altaRisoluzione, minutiPerBatteria, modo,
                                                          blocchiCoiCampi(), centroPiano, terrenoPiano)

    /** Un percorso importato con la camera e il modo di scatto attuali, ma con i suoi parametri. */
    fun conCamera(base: Percorso): Percorso = base.copy(
        passoFoto = camera.improntaCortaMetri(base.quota) * (1 - numero(avanti, 80.0) / 100),
        modoScatto = modo, intervalloMinimo = camera.intervalloMinimo(altaRisoluzione),
        punti = if (modo == ModoScatto.PER_PUNTO) densifica(base.punti, camera.improntaCortaMetri(base.quota) * (1 - numero(avanti, 80.0) / 100)) else base.punti,
    )

    /** Il percorso che si sta per volare: il blocco importato scelto, coi valori dei campi, o la griglia. */
    fun percorsoAttuale(): Pair<Percorso?, Regolazione> {
        val base = importati.getOrNull(scelto)
        if (base != null) {
            val quota = numero(altezza, base.quota)
            val passo = camera.improntaCortaMetri(quota) * (1 - numero(avanti, 80.0) / 100)
            val poi = when (versoCentro) {
                true -> base.poi ?: centroide(base.punti)
                false -> null
                null -> base.poi
            }
            // Quota e passo dei campi valgono anche se il piano segue il terreno: le quote per punto si
            // spostano o si rifanno sul terreno che il piano porta con sé (prima venivano ignorate in
            // silenzio). Solo coi punti speciali restano quelle del piano, e sotto i campi lo si dice.
            val (regolato, esito) = regolaImportato(base, quota, passo, modo, terrenoPiano)
            return regolato.copy(inclinazione = inclinazione.toDouble(), velocita = numero(velocita, 5.0),
                                 intervalloMinimo = camera.intervalloMinimo(altaRisoluzione), poi = poi) to esito
        }
        return bloccoAttuale()?.percorso(centroPiano, camera, modo, altaRisoluzione, terrenoPiano) to Regolazione.Libera
    }

    // Le quote del terreno per i blocchi disegnati qui: dalla rete, una volta (la spunta o il tasto),
    // poi restano col piano. Il riferimento è il centro del piano: in volo le quote si riportano
    // al decollo vero come per i piani del server.
    val ambito = rememberCoroutineScope()
    fun scaricaTerreno(daSolo: Boolean = false) {
        val piano = pianoDisegnato()
        val c = piano.centro ?: run { if (!daSolo) messaggio = testoServePosizione; return }
        val punti = piano.blocchi.flatMap { it.percorso(c, camera, ModoScatto.INTERVALLO, false, null)?.punti ?: emptyList() }
        scaricoTerreno = true
        ambito.launch {
            // le tegole restano in filesDir: quelle scaricate a casa (o con «Prepara la zona») valgono sul campo senza rete
            val nuovo = withContext(Dispatchers.IO) {
                runCatching { TerrenoOnline.griglia(punti, c, TerrenoOnline.sorgenteDallaRete(File(contesto.filesDir, "terreno"))) }.getOrNull()
            }
            scaricoTerreno = false
            if (nuovo == null) { if (!daSolo) messaggio = testoTerrenoNonDisponibile }
            else { terrenoPiano = nuovo; messaggio = if (daSolo) testoTerrenoScaricato else null }
        }
    }

    // quando si sceglie un blocco importato, i campi prendono i suoi valori e la mappa va lì
    LaunchedEffect(scelto, importati) {
        importati.getOrNull(scelto)?.let { p ->
            altezza = p.quota.roundToInt().toString()
            inclinazione = p.inclinazione.toFloat()
            velocita = Wpml.num(p.velocita)
            versoCentro = null
            trattaScelta = 1
            centroDeciso = true
            inquadra = centroide(p.punti)
        }
    }

    // quando si sceglie un blocco disegnato qui, i campi prendono i suoi valori
    fun caricaCampi(b: Blocco) {
        altezza = Wpml.num(b.quota); avanti = Wpml.num(b.avanti); lateraleSovrapp = Wpml.num(b.lato)
        velocita = Wpml.num(b.velocita); inclinazione = b.inclinazione.toFloat(); orientamento = b.orientamento.toFloat()
        lato = Wpml.num(b.latoMetri); raggio = Wpml.num(b.raggio)
    }
    LaunchedEffect(bloccoScelto, scelto, blocchi.size) {
        if (scelto >= 0) return@LaunchedEffect
        blocchi.getOrNull(bloccoScelto)?.let { caricaCampi(it) }
    }

    var accogliDopo by remember { mutableStateOf<Pair<PianiImportati, String>?>(null) }
    // il file del piano: una traccia diventa un percorso, un poligono l'area della griglia
    val importaPiano = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        uri ?: return@rememberLauncherForActivityResult
        val nome = nomeFile(contesto, uri)
        runCatching {
            val dati = contesto.contentResolver.openInputStream(uri)!!.use { it.readBytes() }
            LettorePiani.leggi(nome, dati, camera, numero(avanti, 80.0) / 100, altaRisoluzione, numero(altezza, 50.0))
                .also { PianiSalvati.ricorda(contesto, idSessione, nome, dati) }
        }.onSuccess { letto -> accogliDopo = letto to nome }
         .onFailure { messaggio = testoPianoErrore.format(it.message ?: it.javaClass.simpleName) }
    }

    /** Un piano letto (da file o dal server) entra nello stato della schermata. */
    fun accogli(letto: PianiImportati, nome: String) {
        if (letto.vuoto) { messaggio = testoPianoVuoto; return }
        if (letto.percorsi.isNotEmpty()) { importati = letto.percorsi; scelto = 0 }
        terrenoPiano = letto.terreno ?: terrenoPiano
        letto.aree.firstOrNull()?.let { area ->
            // l'area del file diventa l'area della griglia disegnata qui
            val i = blocchi.indexOfFirst { it.tipo == TipoBlocco.GRIGLIA }
            if (i >= 0) { blocchi = blocchi.mapIndexed { k, b -> if (k == i) b.copy(area = area) else b }; bloccoScelto = i }
            else {
                blocchi = blocchi + Blocco(TipoBlocco.GRIGLIA, nomeNuovoBlocco(TipoBlocco.GRIGLIA, blocchi, etichetteBlocco.getValue(TipoBlocco.GRIGLIA)), area = area)
                bloccoScelto = blocchi.lastIndex
            }
            modoDisegno = null
            if (letto.percorsi.isEmpty()) {
                scelto = -1; centroDeciso = true
                centro = centroide(area); inquadra = centro
            }
        }
        ripresa = null
        messaggio = testoPianoImportato.format(letto.percorsi.size, letto.aree.size, nome)
    }

    // il risultato di un file o del server arriva in un callback: passa da uno stato e si accoglie qui
    accogliDopo?.let { (letto, nome) -> accogliDopo = null; accogli(letto, nome) }

    // il piano ricordato sul telefono torna da solo all'apertura della schermata
    var ripristinato by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        if (ripristinato || importati.isNotEmpty()) return@LaunchedEffect
        ripristinato = true
        // prima il piano disegnato qui (blocchi, camera, terreno), poi il file importato o scaricato
        PianiSalvati.disegnato(contesto, idSessione)?.let { PianoDisegnato.daTesto(it) }?.let { p ->
            if (p.blocchi.isNotEmpty()) {
                blocchi = p.blocchi; bloccoScelto = 0
                // i campi si caricano qui: con un blocco solo l'effetto sopra non vedrebbe nessun cambiamento
                caricaCampi(p.blocchi[0])
                camera = p.camera; altaRisoluzione = p.alta; modo = p.modo; minutiBatteria = Wpml.num(p.minutiBatteria)
                terrenoPiano = p.terreno ?: terrenoPiano
                p.centro?.let { centro = it; centroDeciso = true; inquadra = it }
            }
        }
        PianiSalvati.ricordato(contesto, idSessione)?.let { (nome, dati) ->
            runCatching { LettorePiani.leggi(nome, dati, camera, numero(avanti, 80.0) / 100, altaRisoluzione, numero(altezza, 50.0)) }
                .onSuccess { letto -> if (!letto.vuoto) { accogli(letto, nome); messaggio = testoPianoRicordato.format(nome.removeSuffix(".kml")) } }
                .onFailure { PianiSalvati.dimentica(contesto, idSessione) }
        }
    }
    // il piano disegnato resta col progetto: si salva da solo a ogni ritocco (dopo il ripristino, non prima)
    LaunchedEffect(blocchi, bloccoScelto, altezza, avanti, lateraleSovrapp, velocita, inclinazione, orientamento, lato, raggio,
                   camera, modo, altaRisoluzione, minutiBatteria, centro, terrenoPiano) {
        if (!ripristinato) return@LaunchedEffect
        kotlinx.coroutines.delay(700)
        runCatching { PianiSalvati.ricordaDisegnato(contesto, idSessione, pianoDisegnato().json().toString()) }
    }

    val (percorso, regolazione) = percorsoAttuale()
    val tratte = percorso?.tratte(minutiPerBatteria) ?: emptyList()

    // Senza rete la spunta «segue il terreno» resta accesa e le quote arrivano da sole appena la rete
    // torna (o la zona è stata preparata): si riprova ogni mezzo minuto, senza disturbare.
    val terrenoManca = scelto < 0 && !scaricoTerreno && blocchi.any { it.segueTerreno } &&
        terrenoPiano?.let { t -> (percorso?.punti ?: emptyList()).all { t.suolo(it) != null } } != true
    LaunchedEffect(terrenoManca) {
        if (!terrenoManca) return@LaunchedEffect
        while (true) {
            kotlinx.coroutines.delay(30_000)
            scaricaTerreno(daSolo = true)
        }
    }

    // La voce e i suoni: chi pilota guarda il drone, non lo schermo
    val voce = remember { Voce(contesto) }
    var voceAttiva by remember { mutableStateOf(voce.attiva) }
    var statoVoce by remember { mutableStateOf(StatoVoce.DA_AVVIARE) }
    var statoDetto by remember { mutableStateOf<StatoVolo?>(null) }
    DisposableEffect(Unit) {
        voce.avvia { statoVoce = it }
        onDispose { voce.chiudi() }
    }
    LaunchedEffect(missione, telemetria, percorso) {
        val adesso = StatoVolo(
            fase = missione.fase, raggiunto = missione.raggiunto, punti = missione.punti,
            messaggio = missione.messaggio, problema = missione.problema,
            inVolo = telemetria.inVolo, rientro = telemetria.rientro || missione.rientroChiesto,
            batteria = telemetria.batteria, satelliti = telemetria.satelliti,
            conCasa = telemetria.casa != null, conPosizione = telemetria.posizione != null,
            scattoPerPunto = percorso?.modoScatto == ModoScatto.PER_PUNTO,
            scattiFatti = missione.scatti,
        )
        annunci(statoDetto, adesso).forEach { a ->
            if (a is Annuncio.Scatti) voce.scatto() else frase(contesto, a)?.let { voce.parla(it, urgente(a)) }
        }
        statoDetto = adesso
    }
    // Batteria agli sgoccioli: il rientro automatico lo decide e lo esegue il gestore del drone, che
    // vive quanto l'app. Qui si mostra il conto alla rovescia, lo si annuncia e si offre «Annulla»:
    // se la schermata non c'è, il drone rientra lo stesso.
    val testoRientroFra = stringResource(R.string.voce_rientro_fra)
    val testoRientroAnnullato = stringResource(R.string.voce_rientro_annullato)
    val testoRientroRifiutato = stringResource(R.string.voce_rientro_rifiutato)
    val contoRientro by vm.drone.contoRientro.collectAsState()
    val esitoRientro by vm.drone.esitoRientro.collectAsState()
    LaunchedEffect(contoRientro == null) {
        if (contoRientro != null) {
            voce.parla(String.format(testoRientroFra, telemetria.batteria ?: 0, SECONDI_PREAVVISO), urgente = true)
        }
    }
    LaunchedEffect(esitoRientro) {
        esitoRientro?.let { voce.parla(String.format(testoRientroRifiutato, it), urgente = true); messaggio = it }
    }

    // Scattando a tempo gli scatti non seguono i waypoint: il clic segue la cadenza della camera,
    // così si sente che sta lavorando anche quando il drone vola dritto per minuti.
    LaunchedEffect(missione.fase, telemetria.inVolo, telemetria.rientro, missione.rientroChiesto,
                   percorso?.intervallo, voceAttiva) {
        val ogni = percorso?.takeIf { it.modoScatto == ModoScatto.INTERVALLO }?.intervallo ?: return@LaunchedEffect
        // durante il rientro la camera non scatta più (l'app ferma lo scatto): non deve nemmeno
        // sentirsi. Sul campo continuava a fare clic mentre il drone tornava a casa.
        if (missione.scatti > 0) return@LaunchedEffect      // li conta la camera: suonano quelli veri
        while (missione.fase == FaseMissione.IN_VOLO && telemetria.inVolo &&
               !telemetria.rientro && !missione.rientroChiesto) {
            kotlinx.coroutines.delay((ogni * 1000).toLong().coerceAtLeast(500))
            voce.scatto()
        }
    }

    if (tratte.isNotEmpty() && trattaScelta > tratte.size) trattaScelta = tratte.size
    val tratta = tratte.getOrNull((trattaScelta - 1).coerceAtLeast(0))

    // a tratta finita si passa alla successiva: cambio batteria e si ricarica
    LaunchedEffect(missione.fase) {
        if (missione.fase == FaseMissione.FINITA) {
            ripresa = null
            if (trattaScelta < tratte.size) {
                messaggio = testoTrattaFinita.format(trattaScelta, trattaScelta + 1)
                trattaScelta += 1
            } else {
                messaggio = testoVoloCompleto
            }
        }
    }

    // «Riprendi» dopo un rientro o un Ferma. Se il punto raggiunto non si conosce (l'indice del drone
    // può non arrivare mai) riparte dall'inizio della tratta, invece di lasciare il pulsante inutile.
    fun riprendiOra(riferisci: (String) -> Unit = { messaggio = it }) {
        // L'avanzamento salvato su disco si rilegge ADESSO, non quello letto all'apertura della
        // schermata: caricare una missione azzera il conteggio in memoria, e così un primo
        // tentativo andato male faceva ripartire il volo da capo invece che da dove era rimasto
        // (prova sul campo del 2026-09-18: «riprende a fare le foto da 0»).
        val salvata = vm.drone.avanzamentoSalvato(idSessione)
        val numero = when {
            missione.fase == FaseMissione.INTERROTTA -> trattaScelta
            salvata != null -> salvata.tratta
            // prima usciva in silenzio: si premeva «Riprendi» e non succedeva niente
            else -> { riferisci(testoNienteDaRiprendere); return }
        }
        val raggiunto = maxOf(missione.raggiunto, salvata?.raggiunto ?: -1)
        val dove = missione.fermatoA ?: salvata?.fermatoA
        val t = tratte.getOrNull(numero - 1) ?: run { riferisci(testoTrattaSconosciuta); return }
        trattaScelta = numero
        occupato = true
        // dopo il cambio batteria si può aver spostato il decollo: le quote si riportano a dove si è ora
        val (daVolare, correzione) = riportaAlDecollo(t.percorso, terrenoPiano,
                        decolloVero(telemetria.inVolo, telemetria.casa, vm.drone.posizioneDrone()))
        val nota = testoCorrezione(contesto, correzione)
        vm.drone.riprendiMissione(idSessione, t.numero, daVolare, raggiunto.coerceAtLeast(0), dove,
                                  camera.codici) { _, testo ->
            occupato = false; riferisci(listOfNotNull(testo, nota).joinToString("\n")) }
    }

    // al decollo la vista di volo si apre da sola: video, dati e comandi di stop senza scorrere
    LaunchedEffect(missione.fase) {
        if (missione.fase == FaseMissione.IN_VOLO && vm.drone.haVideo) vistaVolo = true
    }
    if (vistaVolo) {
        VistaVolo(drone = vm.drone, collegato = stato is StatoDrone.Collegato, missione = missione, t = telemetria,
                  rotta = percorso?.punti ?: emptyList(), tratta = tratta?.let { it.da..it.a },
                  poi = percorso?.poi, posDrone = posizioneViva,
                  scattiTratta = tratta?.percorso?.scatti(saltaVirate) ?: percorso?.scatti(saltaVirate) ?: 0,
                  inclinazioneCamera = percorso?.inclinazione,
                  quotaPiano = percorso?.let { p ->
                      if (p.quoteValide == null) null
                      else p.quotaDelPunto((missione.raggiunto + 1).coerceIn(0, p.punti.lastIndex))
                  },
                  riprendi = if (missione.fase == FaseMissione.INTERROTTA && !occupato && tratte.isNotEmpty())
                                 { { esito: (String) -> Unit -> riprendiOra(esito) } } else null,
                  chiudi = { vistaVolo = false }, esito = { messaggio = it })
    }

    pianoDaEliminare?.let { p ->
        AlertDialog(onDismissRequest = { pianoDaEliminare = null },
            title = { Text(stringResource(R.string.elimina_piano_titolo, p.nome)) },
            text = { Text(stringResource(R.string.elimina_piano_spiega)) },
            confirmButton = { TextButton(onClick = {
                pianoDaEliminare = null
                vm.eliminaPiano(p.id) { errore ->
                    if (errore != null) messaggio = testoPianoErrore.format(errore)
                    else pianiServer = pianiServer?.filter { it.id != p.id }?.takeIf { it.isNotEmpty() }
                }
            }) { Text(stringResource(R.string.elimina), color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { pianoDaEliminare = null }) { Text(stringResource(R.string.annulla)) } })
    }

    pianiServer?.let { lista ->
        AlertDialog(onDismissRequest = { pianiServer = null },
            title = { Text(stringResource(R.string.piani_sul_server)) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    lista.forEach { p ->
                      Row(verticalAlignment = Alignment.CenterVertically) {
                        TextButton(modifier = Modifier.weight(1f), onClick = {
                            pianiServer = null
                            vm.scaricaPiano(p.id) { dati, errore ->
                                if (dati == null) { messaggio = testoPianoErrore.format(errore ?: ""); return@scaricaPiano }
                                runCatching {
                                    LettorePiani.leggi(p.nome + ".kml", dati, camera, numero(avanti, 80.0) / 100,
                                                       altaRisoluzione, numero(altezza, 50.0))
                                        .also { PianiSalvati.ricorda(contesto, idSessione, p.nome + ".kml", dati) }
                                }.onSuccess { letto -> accogliDopo = letto to p.nome }
                                 .onFailure { messaggio = testoPianoErrore.format(it.message ?: "") }
                            }
                        }) {
                            Text(stringResource(R.string.piano_server_riga, p.nome, p.blocchi, p.scatti),
                                 modifier = Modifier.fillMaxWidth())
                        }
                        TextButton(onClick = { pianoDaEliminare = p }) {
                            Text("✕", color = MaterialTheme.colorScheme.error)
                        }
                      }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { pianiServer = null }) { Text(stringResource(R.string.annulla)) } })
    }

    // la tastiera si chiude toccando fuori dai campi, non solo col tasto Indietro
    val fuoco = LocalFocusManager.current

    // Il telefono sta orizzontale nella pinza del telecomando: qui lo schermo si gira da solo, anche
    // se la rotazione automatica del telefono è spenta, e torna libero quando si esce.
    DisposableEffect(Unit) {
        val attivita = contesto as? android.app.Activity
        val prima = attivita?.requestedOrientation
        attivita?.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        onDispose { attivita?.requestedOrientation = prima ?: android.content.pm.ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED }
    }
    val orizzontale = LocalConfiguration.current.orientation == android.content.res.Configuration.ORIENTATION_LANDSCAPE

    // La mappa: in verticale sopra i comandi, in orizzontale nel pannello di sinistra, alta quanto lo schermo.
    val bloccoInMappa = bloccoAttuale()
    val griglia = bloccoInMappa?.griglia(centroPiano, camera)
    // i punti che si stanno disegnando: l'area della griglia o i punti del percorso del blocco scelto
    val vertici = when (bloccoInMappa?.tipo) {
        TipoBlocco.GRIGLIA -> bloccoInMappa.area
        TipoBlocco.PERCORSO -> bloccoInMappa.punti
        else -> emptyList()
    }
    // il centro della mappa comanda solo la griglia senza area e l'anello senza centro suo
    val seguiIlCentro = seguiMappa && modoDisegno == null && scelto < 0 && bloccoInMappa?.let {
        (it.tipo == TipoBlocco.GRIGLIA && it.area.size < 3) || (it.tipo == TipoBlocco.ANELLO && it.centro == null) } == true
    val inVolo = missione.fase == FaseMissione.IN_VOLO || missione.fase == FaseMissione.INTERROTTA ||
                 missione.fase == FaseMissione.FINITA
    val mappaBlocco: @Composable (Modifier) -> Unit = { mod ->
        Box(mod.clip(RoundedCornerShape(8.dp))) {
            MappaVolo(rotta = percorso?.punti ?: emptyList(),
                      perimetro = griglia?.perimetro() ?: emptyList(),
                      scatti = when {
                          percorso == null -> emptyList()
                          modo == ModoScatto.PER_PUNTO -> percorso.punti
                          else -> griglia?.punti() ?: emptyList()
                      },
                      tratta = tratta?.let { it.da..it.a },
                      volati = if (inVolo) missione.raggiunto + 1 else 0,
                      poi = percorso?.poi,
                      seguiCentroMappa = seguiIlCentro,
                      inquadra = inquadra, posizioneDrone = posizioneViva, seguiDrone = seguiDrone && inVolo,
                      satellite = satellite, disegno = modoDisegno != null, vertici = vertici,
                      chiudiDisegno = modoDisegno != ModoDisegno.PERCORSO || bloccoInMappa?.chiuso == true,
                      modifier = Modifier.fillMaxSize(),
                      // toccare la mappa mette via anche la tastiera: nel video restava
                      // aperta anche mentre si trascinava la mappa, coprendo mezzo schermo
                      toccata = { centroDeciso = true; fuoco.clearFocus() },
                      verticeAggiunto = { v ->
                          val i = bloccoScelto
                          when (modoDisegno) {
                              ModoDisegno.AREA -> blocchi = blocchi.mapIndexed { k, b -> if (k == i) b.copy(area = b.area + v) else b }
                              ModoDisegno.PERCORSO -> blocchi = blocchi.mapIndexed { k, b -> if (k == i) b.copy(punti = b.punti + v) else b }
                              ModoDisegno.CENTRO -> { blocchi = blocchi.mapIndexed { k, b -> if (k == i) b.copy(centro = v) else b }; modoDisegno = null }
                              null -> {}
                          }
                      }) { nuovo -> centro = nuovo }
            FilterChip(selected = satellite, onClick = { satellite = !satellite },
                       label = { Text(if (satellite) stringResource(R.string.satellite) else stringResource(R.string.mappa)) },
                       modifier = Modifier.align(Alignment.TopEnd).padding(8.dp))
        }
    }
    Scaffold(topBar = {
        TopAppBar(title = { Text(stringResource(R.string.drone)) }, actions = { TextButton(onClick = chiudi) { Text(stringResource(R.string.chiudi)) } })
    }) { pad ->
        val comandi: @Composable ColumnScope.() -> Unit = {
            // La schermata è una procedura: cinque passi nell'ordine in cui si lavora sul campo, ognuno
            // con la sua spunta quando è fatto. Prima era un elenco di comandi senza un prima e un dopo.
            val collegato = stato is StatoDrone.Collegato
            TitoloPasso(1, stringResource(R.string.passo_collega), fatto = collegato, attivo = !collegato,
                        riassunto = (stato as? StatoDrone.Collegato)?.let { c ->
                            c.batteria?.let { b -> "${c.modello} · $b%" } ?: c.modello } ?: "")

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
                is StatoDrone.SoloTelecomando ->
                    Text(stringResource(R.string.drone_non_agganciato), color = MaterialTheme.colorScheme.error)
                is StatoDrone.Collegato -> Text(
                    if (s.batteria != null) stringResource(R.string.collegato_batteria, s.modello, s.batteria)
                    else stringResource(R.string.collegato, s.modello))
            }

            TitoloPasso(2, stringResource(R.string.passo_piano), fatto = percorso != null,
                        attivo = collegato && percorso == null,
                        riassunto = percorso?.let { p -> p.nome + (if (p.segueTerreno) " ⛰" else "") + (if (p.puntiSpeciali > 0) " ★" else "") } ?: "")
            Text(stringResource(R.string.passo_piano_spiega), style = MaterialTheme.typography.bodySmall)

            // ---- il piano: da file o disegnato qui
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { importaPiano.launch(arrayOf("*/*")) }) {
                    Text(stringResource(R.string.importa_piano))
                }
                OutlinedButton(enabled = !cercoPiani, onClick = {
                    cercoPiani = true
                    vm.drone.let { _ -> vm.pianiDalServer { lista, errore ->
                        cercoPiani = false
                        if (lista == null) messaggio = testoPianoErrore.format(errore ?: "")
                        else if (lista.isEmpty()) messaggio = testoNessunPianoServer
                        else pianiServer = lista
                    } }
                }) { Text(stringResource(R.string.piano_dal_server)) }
                OutlinedButton(enabled = percorso != null, onClick = {
                    val p = percorso ?: return@OutlinedButton
                    val tutti = if (importati.isEmpty()) listOf(p)
                                else importati.mapIndexed { i, base -> if (i == scelto) p else conCamera(base) }
                    val file = vm.drone.esporta(nomeSessione, tutti, minutiPerBatteria, camera.codici)
                    val uri = ArrayList(file.map { FileProvider.getUriForFile(contesto, "com.enzo.photo3d.files", it) })
                    contesto.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND_MULTIPLE).apply {
                        type = "application/octet-stream"
                        putParcelableArrayListExtra(Intent.EXTRA_STREAM, uri)
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }, testoCondividiPiano))
                }) { Text(stringResource(R.string.esporta_kmz)) }
            }
            // La scatola nera dell'ultimo volo: se sul campo qualcosa non torna, questo file dice che cosa
            // ha mandato il drone e che cosa ha deciso l'app, secondo per secondo. Va anche al computer
            // insieme alle foto; da qui lo si manda a mano quando le foto non si inviano.
            TextButton(onClick = {
                val ultimo = vm.drone.registro.ultimo()
                if (ultimo == null) { messaggio = testoNessunRegistro; return@TextButton }
                val uri = FileProvider.getUriForFile(contesto, "com.enzo.photo3d.files", ultimo)
                contesto.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).apply {
                    type = "text/csv"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }, null))
            }) { Text(stringResource(R.string.condividi_registro)) }
            // l'esito di «Piano dal server» e dell'importazione si legge qui, sotto i pulsanti: in fondo
            // alla schermata non lo vedeva nessuno e sembrava che il pulsante non facesse nulla
            messaggio?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            if (importati.isNotEmpty()) {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = scelto < 0, onClick = { scelto = -1; trattaScelta = 1 },
                               label = { Text(stringResource(R.string.griglia_disegnata)) })
                    importati.forEachIndexed { i, p ->
                        // «⛰» sul blocco che segue il terreno: le quote per punto arrivano dal piano
                        FilterChip(selected = scelto == i, onClick = { if (scelto < 0) blocchi = blocchiCoiCampi(); scelto = i },
                                   label = { Text(p.nome + (if (p.segueTerreno) " ⛰" else "") + (if (p.puntiSpeciali > 0) " ★" else "")) })
                    }
                }
                // Sta su una riga sua: in fondo a quella che scorre, con più blocchi, finiva fuori dallo
                // schermo e sembrava che un piano non si potesse togliere (campo, 2026-09-20).
                OutlinedButton(onClick = {
                    PianiSalvati.dimentica(contesto, idSessione)
                    importati = emptyList(); scelto = -1; ripresa = null
                    terrenoPiano = if (blocchi.any { it.segueTerreno }) terrenoPiano else null
                    messaggio = testoPianoDimenticato
                }) { Text(stringResource(R.string.dimentica_piano), color = MaterialTheme.colorScheme.error) }
                // Lo stato del terreno si dice SEMPRE: quando il piano non lo seguiva non compariva
                // niente, e non si capiva se l'app non lo sapesse o il piano non lo volesse.
                percorso?.let { p ->
                    val q = p.quoteValide?.takeIf { p.segueTerreno }
                    Text(if (q != null)
                             stringResource(R.string.segue_terreno_da_a, q.min().roundToInt(), q.max().roundToInt())
                         else stringResource(R.string.terreno_quota_fissa, p.quota.roundToInt()),
                         style = MaterialTheme.typography.bodySmall)
                    // i punti speciali si dicono qui, con la quota più bassa a cui il drone scenderà:
                    // è la cosa da sapere prima di decollare
                    if (p.puntiSpeciali > 0) {
                        Text(stringResource(R.string.punti_speciali_nel_piano, p.puntiSpeciali,
                                            p.quotaMinima.roundToInt()),
                             style = MaterialTheme.typography.bodySmall)
                    }
                    // che cosa hanno fatto altezza e sovrapposizione dei campi a questo blocco: prima, su un
                    // piano che segue il terreno, non facevano niente e non lo diceva nessuno
                    when (val r = regolazione) {
                        is Regolazione.Spostate -> Text(stringResource(R.string.quote_spostate, r.delta.roundToInt()),
                                                        style = MaterialTheme.typography.bodySmall)
                        is Regolazione.Rifatte -> Text(
                            if (r.senzaSuolo == 0) stringResource(R.string.quote_rifatte, r.punti)
                            else stringResource(R.string.quote_rifatte_in_parte, r.punti, r.senzaSuolo),
                            style = MaterialTheme.typography.bodySmall)
                        Regolazione.BloccataDaiPuntiSpeciali -> Text(stringResource(R.string.quote_bloccate_speciali),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                        Regolazione.Libera -> {}
                    }
                }
                if (scelto >= 0) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = percorso?.poi != null, onCheckedChange = { versoCentro = it })
                        Text(stringResource(R.string.verso_centro), style = MaterialTheme.typography.bodySmall)
                    }
                }
            }

            if (centro == null && scelto < 0) {
                Text(stringResource(if (!permessoPosizione) R.string.posizione_negata
                                    else R.string.nessuna_posizione),
                     style = MaterialTheme.typography.bodySmall)
                if (!permessoPosizione) {
                    TextButton(onClick = { chiediPosizione.launch(arrayOf(
                        Manifest.permission.ACCESS_FINE_LOCATION,
                        Manifest.permission.ACCESS_COARSE_LOCATION)) }) {
                        Text(stringResource(R.string.consenti_posizione))
                    }
                }
            }
            if (!orizzontale) mappaBlocco(Modifier.fillMaxWidth().height(300.dp))
            if (satellite) {
                Text(stringResource(R.string.attribuzione),
                     style = MaterialTheme.typography.labelSmall)
            }
            // Sul campo la rete può mancare: con «Prepara la zona» la mappa satellitare e le quote del terreno
            // attorno al centro restano sul telefono, e disegno, terreno e volo vanno anche senza niente.
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton(enabled = preparoZona == null && centroPiano != null, onClick = {
                    val c = centroPiano ?: return@TextButton
                    preparoZona = 0 to 1
                    esitoZona = null
                    ambito.launch {
                        val esito = withContext(Dispatchers.IO) {
                            runCatching {
                                val terreno = TerrenoOnline.preparaZona(c, File(contesto.filesDir, "terreno")) { f, t -> preparoZona = f to t }
                                val mappa = MappaOffline.scarica(c, 1500.0) { f, t -> preparoZona = f to t }
                                (terreno.first + mappa.first) to (terreno.second + mappa.second)
                            }.getOrNull()
                        }
                        preparoZona = null
                        esitoZona = if (esito == null) testoZonaErrore else testoZonaPronta.format(esito.first, esito.second)
                    }
                }) { Text(stringResource(R.string.prepara_zona)) }
                preparoZona?.let { (f, t) ->
                    Text(stringResource(R.string.zona_avanzamento, f, t), style = MaterialTheme.typography.bodySmall)
                }
            }
            (esitoZona ?: stringResource(R.string.zona_spiega)).let { Text(it, style = MaterialTheme.typography.labelSmall) }

            // ---- i blocchi disegnati qui: griglie, anelli, percorsi
            if (scelto < 0) {
                val blocco = blocchi.getOrNull(bloccoScelto)
                Text(stringResource(R.string.blocchi_spiega), style = MaterialTheme.typography.bodySmall)
                var menuBlocco by remember { mutableStateOf(false) }
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    blocchi.forEachIndexed { i, b ->
                        FilterChip(selected = i == bloccoScelto,
                                   onClick = { if (i != bloccoScelto) { blocchi = blocchiCoiCampi(); bloccoScelto = i; modoDisegno = null; trattaScelta = 1 } },
                                   label = { Text(b.nome + (if (b.segueTerreno) " ⛰" else "")) })
                    }
                    Box {
                        OutlinedButton(onClick = { menuBlocco = true }) { Text(stringResource(R.string.aggiungi_blocco)) }
                        DropdownMenu(expanded = menuBlocco, onDismissRequest = { menuBlocco = false }) {
                            TipoBlocco.values().forEach { t ->
                                DropdownMenuItem(text = { Text(etichetteBlocco.getValue(t)) }, onClick = {
                                    menuBlocco = false
                                    val nuovo = Blocco(t, nomeNuovoBlocco(t, blocchi, etichetteBlocco.getValue(t)))
                                    blocchi = blocchiCoiCampi() + nuovo
                                    bloccoScelto = blocchi.lastIndex
                                    // un percorso si comincia a toccare subito; griglia e anello partono dal centro della mappa
                                    modoDisegno = if (t == TipoBlocco.PERCORSO) ModoDisegno.PERCORSO else null
                                    trattaScelta = 1
                                })
                            }
                        }
                    }
                }
                fun aggiorna(cambia: (Blocco) -> Blocco) { blocchi = blocchi.mapIndexed { k, b -> if (k == bloccoScelto) cambia(b) else b } }
                when (blocco?.tipo) {
                    TipoBlocco.GRIGLIA -> {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            if (modoDisegno != ModoDisegno.AREA) {
                                OutlinedButton(onClick = { modoDisegno = ModoDisegno.AREA; aggiorna { it.copy(area = emptyList()) } }) {
                                    Text(stringResource(R.string.disegna_area))
                                }
                                if (blocco.area.size >= 3) {
                                    TextButton(onClick = { aggiorna { it.copy(area = emptyList()) } }) { Text(stringResource(R.string.cancella_area)) }
                                }
                            } else {
                                Text(stringResource(R.string.tocca_vertici, blocco.area.size), style = MaterialTheme.typography.bodySmall)
                                Spacer(Modifier.weight(1f))
                                TextButton(onClick = { aggiorna { it.copy(area = it.area.dropLast(1)) } }, enabled = blocco.area.isNotEmpty()) {
                                    Text(stringResource(R.string.annulla_punto))
                                }
                                Button(onClick = { modoDisegno = null }, enabled = blocco.area.size >= 3) { Text(stringResource(R.string.fine)) }
                            }
                        }
                        if (blocco.area.size >= 3) {
                            Text(stringResource(R.string.area_disegnata), style = MaterialTheme.typography.bodySmall)
                        } else {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Checkbox(checked = seguiMappa, onCheckedChange = { seguiMappa = it })
                                Text(stringResource(R.string.segui_mappa), style = MaterialTheme.typography.bodySmall)
                            }
                            Text(stringResource(R.string.area_lato, lato.toIntOrNull() ?: 60), style = MaterialTheme.typography.bodySmall)
                            Slider(value = (lato.toFloatOrNull() ?: 60f).coerceIn(20f, 1500f),
                                   onValueChange = { lato = it.toInt().toString() }, valueRange = 20f..1500f)
                        }
                        Text(stringResource(R.string.direzione_strisciate, orientamento.toInt()), style = MaterialTheme.typography.bodySmall)
                        Slider(value = orientamento, onValueChange = { orientamento = it }, valueRange = 0f..179f)
                    }
                    TipoBlocco.ANELLO -> {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            if (modoDisegno == ModoDisegno.CENTRO) {
                                Text(stringResource(R.string.tocca_centro), style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                                TextButton(onClick = { modoDisegno = null }) { Text(stringResource(R.string.annulla)) }
                            } else {
                                Text(stringResource(if (blocco.centro == null) R.string.centro_anello_mappa else R.string.centro_anello_fisso),
                                     style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                                if (blocco.centro == null) {
                                    TextButton(onClick = { modoDisegno = ModoDisegno.CENTRO }) { Text(stringResource(R.string.segna_centro)) }
                                } else {
                                    TextButton(onClick = { aggiorna { it.copy(centro = null) } }) { Text(stringResource(R.string.libera_centro)) }
                                }
                            }
                        }
                        if (blocco.centro == null) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Checkbox(checked = seguiMappa, onCheckedChange = { seguiMappa = it })
                                Text(stringResource(R.string.segui_mappa), style = MaterialTheme.typography.bodySmall)
                            }
                        }
                        Text(stringResource(R.string.raggio_anello) + ": " + (raggio.toIntOrNull() ?: 30) + " m", style = MaterialTheme.typography.bodySmall)
                        Slider(value = (raggio.toFloatOrNull() ?: 30f).coerceIn(5f, 300f),
                               onValueChange = { raggio = it.toInt().toString() }, valueRange = 5f..300f)
                    }
                    TipoBlocco.PERCORSO -> {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            if (modoDisegno != ModoDisegno.PERCORSO) {
                                OutlinedButton(onClick = { modoDisegno = ModoDisegno.PERCORSO }) { Text(stringResource(R.string.disegna_percorso)) }
                                if (blocco.punti.isNotEmpty()) {
                                    TextButton(onClick = { aggiorna { it.copy(punti = emptyList()) } }) { Text(stringResource(R.string.cancella_percorso)) }
                                }
                            } else {
                                Text(stringResource(R.string.tocca_punti, blocco.punti.size), style = MaterialTheme.typography.bodySmall)
                                Spacer(Modifier.weight(1f))
                                TextButton(onClick = { aggiorna { it.copy(punti = it.punti.dropLast(1)) } }, enabled = blocco.punti.isNotEmpty()) {
                                    Text(stringResource(R.string.annulla_punto))
                                }
                                Button(onClick = { modoDisegno = null }, enabled = blocco.punti.size >= 2) { Text(stringResource(R.string.fine)) }
                            }
                        }
                        if (blocco.punti.size >= 2) {
                            Text(stringResource(R.string.percorso_disegnato, blocco.punti.size, lunghezzaMetri(blocco.punti).roundToInt()),
                                 style = MaterialTheme.typography.bodySmall)
                        }
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = blocco.chiuso, onCheckedChange = { on -> aggiorna { it.copy(chiuso = on) } })
                            Text(stringResource(R.string.percorso_chiuso), style = MaterialTheme.typography.bodySmall)
                        }
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = blocco.versoCentro, onCheckedChange = { on -> aggiorna { it.copy(versoCentro = on) } })
                            Text(stringResource(R.string.verso_centro), style = MaterialTheme.typography.bodySmall)
                        }
                    }
                    null -> {}
                }
                if (blocco != null) {
                    // il terreno: la spunta scarica le quote (serve internet), poi restano col piano
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = blocco.segueTerreno, onCheckedChange = { on ->
                            aggiorna { it.copy(segueTerreno = on) }
                            if (on) scaricaTerreno()
                        })
                        Text(stringResource(R.string.segue_terreno_spunta), style = MaterialTheme.typography.bodySmall)
                    }
                    if (blocco.segueTerreno) {
                        val t = terrenoPiano
                        val copre = t != null && (percorso?.punti ?: emptyList()).all { t.suolo(it) != null }
                        when {
                            scaricoTerreno -> Row(verticalAlignment = Alignment.CenterVertically) {
                                CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                                Spacer(Modifier.width(8.dp))
                                Text(stringResource(R.string.terreno_scarico), style = MaterialTheme.typography.bodySmall)
                            }
                            t == null || !copre -> Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(stringResource(if (t == null) R.string.terreno_non_disponibile else R.string.terreno_non_copre),
                                     style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error, modifier = Modifier.weight(1f))
                                TextButton(onClick = { scaricaTerreno() }) { Text(stringResource(R.string.scarica_terreno)) }
                            }
                            else -> {
                                val note = t.quote.filterNotNull()
                                Text(stringResource(R.string.terreno_pronto, note.min().roundToInt(), note.max().roundToInt(), t.suoloRiferimento.roundToInt()),
                                     style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(enabled = !occupato && blocchi.any { it.pronto(centroPiano) }, onClick = {
                            blocchi = blocchiCoiCampi()
                            // prima sul telefono, segnato «da mandare»: col computer spento parte da solo quando si vede
                            PianiSalvati.ricordaDisegnato(contesto, idSessione, pianoDisegnato().json().toString())
                            PianiSalvati.segnaDaInviare(contesto, idSessione)
                            inAttesaDelComputer = true
                            occupato = true
                            vm.sincronizzaPiani { _, errore ->
                                occupato = false
                                inAttesaDelComputer = PianiSalvati.inAttesa(contesto, idSessione)
                                messaggio = when {
                                    !inAttesaDelComputer -> testoPianoSalvatoServer.format(PianiSalvati.inviato(contesto, idSessione) ?: "")
                                    errore != null && vm.scoperta.attuale() != null -> testoPianoSalvatoErrore.format(errore)
                                    else -> testoPianoInAttesa
                                }
                            }
                        }) { Text(stringResource(R.string.salva_sul_computer)) }
                        OutlinedButton(onClick = {
                            val resto = blocchi.filterIndexed { k, _ -> k != bloccoScelto }
                            blocchi = resto.ifEmpty { listOf(Blocco(TipoBlocco.GRIGLIA, etichetteBlocco.getValue(TipoBlocco.GRIGLIA) + " 1")) }
                            bloccoScelto = bloccoScelto.coerceIn(0, blocchi.lastIndex); modoDisegno = null; trattaScelta = 1
                        }) { Text(stringResource(R.string.togli_blocco), color = MaterialTheme.colorScheme.error) }
                    }
                    if (inAttesaDelComputer) {
                        Text(stringResource(R.string.piano_in_attesa_computer), style = MaterialTheme.typography.bodySmall,
                             color = MaterialTheme.colorScheme.tertiary)
                    }
                    Text(stringResource(R.string.piano_del_progetto), style = MaterialTheme.typography.labelSmall)
                }
            }

            TitoloPasso(3, stringResource(R.string.passo_regola), fatto = percorso != null && tratte.isNotEmpty(),
                        attivo = false,
                        riassunto = percorso?.let { p ->
                            stringResource(R.string.passo_regola_riassunto, p.scatti(saltaVirate),
                                           p.minuti().roundToInt().coerceAtLeast(1), tratte.size) } ?: "")
            Text(stringResource(R.string.passo_regola_spiega), style = MaterialTheme.typography.bodySmall)
            Text(stringResource(R.string.inclinazione_camera, inclinazione.toInt()),
                 style = MaterialTheme.typography.bodySmall)
            Slider(value = inclinazione, onValueChange = { inclinazione = it }, valueRange = -90f..0f)

            if (stato is StatoDrone.Collegato && vm.drone.haVideo) {
                Row(verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                    modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.camera_drone),
                         style = MaterialTheme.typography.bodySmall)
                    Switch(checked = occhioAperto, onCheckedChange = { occhioAperto = it })
                }
                // in orizzontale il video sta nel pannello di sinistra, sotto la mappa
                if (occhioAperto && !vistaVolo && !orizzontale) {
                    VideoDrone(vm.drone, Modifier.fillMaxWidth().aspectRatio(16f / 9f))
                }
            }

            val bloccoDeiCampi = if (scelto < 0) blocchi.getOrNull(bloccoScelto) else null
            if (bloccoDeiCampi != null && bloccoDeiCampi.tipo != TipoBlocco.PERCORSO && bloccoDeiCampi.area.size < 3 && bloccoDeiCampi.centro == null) {
                Text(if (vm.drone.posizioneDrone() != null)
                         stringResource(R.string.griglia_su_drone)
                     else stringResource(R.string.griglia_su_telefono),
                     style = MaterialTheme.typography.bodySmall)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (bloccoDeiCampi?.tipo == TipoBlocco.GRIGLIA && bloccoDeiCampi.area.size < 3)
                    CampoNumero(lato, { lato = it }, stringResource(R.string.lato_area), Modifier.weight(1f))
                if (bloccoDeiCampi?.tipo == TipoBlocco.ANELLO)
                    CampoNumero(raggio, { raggio = it }, stringResource(R.string.raggio_anello), Modifier.weight(1f))
                CampoNumero(altezza, { altezza = it }, stringResource(R.string.quota), Modifier.weight(1f))
                CampoNumero(velocita, { velocita = it }, stringResource(R.string.velocita), Modifier.weight(1f), decimali = true)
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
                CampoNumero(avanti, { avanti = it }, stringResource(R.string.sovr_avanti), Modifier.weight(1f))
                CampoNumero(lateraleSovrapp, { lateraleSovrapp = it },
                            stringResource(R.string.sovr_lato), Modifier.weight(1f))
                CampoNumero(minutiBatteria, { minutiBatteria = it }, stringResource(R.string.minuti_batteria), Modifier.weight(1f))
            }
            // come si scatta: la camera a tempo (poche svolte, tante foto) o un waypoint per foto
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = modo == ModoScatto.INTERVALLO, onClick = { modo = ModoScatto.INTERVALLO },
                           label = { Text(stringResource(R.string.modo_intervallo)) })
                FilterChip(selected = modo == ModoScatto.PER_PUNTO, onClick = { modo = ModoScatto.PER_PUNTO },
                           label = { Text(stringResource(R.string.modo_per_punto)) })
                if (camera.haAltaRisoluzione) {
                    FilterChip(selected = altaRisoluzione, onClick = { altaRisoluzione = !altaRisoluzione },
                               label = { Text("${camera.megapixelAlta ?: 48} MP") })
                }
            }

            // ---- i conti
            percorso?.let { p ->
                val n = p.scatti(saltaVirate)
                val min = p.minuti().roundToInt().coerceAtLeast(1)
                Text(stringResource(R.string.riepilogo_volo,
                        pluralStringResource(R.plurals.scatti_n, n, n),
                        pluralStringResource(R.plurals.minuti_volo, min, min),
                        String.format(Locale.getDefault(), "%.1f", p.batterie(minutiPerBatteria)),
                        String.format(Locale.getDefault(), "%.1f", camera.gsdCm(p.quota, altaRisoluzione))),
                     style = MaterialTheme.typography.bodySmall)
                Text(if (p.modoScatto == ModoScatto.INTERVALLO)
                         stringResource(R.string.scatto_ogni, Wpml.num(p.intervallo ?: 0.0),
                                        String.format(Locale.getDefault(), "%.1f", p.velocitaEffettiva),
                                        String.format(Locale.getDefault(), "%.0f", p.passoEffettivo))
                     else stringResource(R.string.scatto_per_punto_riga,
                                         String.format(Locale.getDefault(), "%.1f", p.velocitaEffettiva), p.punti.size),
                     style = MaterialTheme.typography.bodySmall)
                p.avvisi(minutiPerBatteria).forEach { avviso ->
                    Text(when (avviso) {
                            Avviso.QUOTA_OLTRE_120 -> stringResource(R.string.avviso_quota)
                            Avviso.TERRENO_OLTRE_120 -> stringResource(R.string.avviso_terreno_120,
                                                                       p.quotaMassima.roundToInt())
                            Avviso.VELOCITA_RIDOTTA -> stringResource(R.string.avviso_velocita,
                                Wpml.num(p.intervallo ?: p.intervalloMinimo),
                                String.format(Locale.getDefault(), "%.1f", p.velocitaEffettiva))
                            Avviso.PIU_TRATTE -> stringResource(R.string.avviso_tratte, tratte.size)
                            Avviso.PUNTI_POCHI -> stringResource(R.string.avviso_punti)
                         },
                         color = if (avviso == Avviso.QUOTA_OLTRE_120 || avviso == Avviso.TERRENO_OLTRE_120)
                                     MaterialTheme.colorScheme.error
                                 else MaterialTheme.colorScheme.tertiary,
                         style = MaterialTheme.typography.bodySmall)
                }
            } ?: Text(stringResource(R.string.serve_posizione),
                      style = MaterialTheme.typography.bodySmall)

            // ---- il volo, tratta per tratta
            TitoloPasso(4, stringResource(R.string.passo_vola), fatto = missione.fase == FaseMissione.FINITA,
                        attivo = collegato && percorso != null && missione.fase != FaseMissione.FINITA,
                        riassunto = if (missione.fase != FaseMissione.NESSUNA)
                            stringResource(R.string.avanzamento_volo, (missione.raggiunto + 1).coerceAtLeast(0), missione.punti)
                        else "")
            Text(stringResource(R.string.passo_vola_spiega), style = MaterialTheme.typography.bodySmall)
            // Le quote di un volo che segue il terreno dipendono da dove si decolla: qui si dice, PRIMA
            // di preparare, dove si è rispetto al punto previsto e che cosa succede alle quote.
            (tratta?.percorso ?: percorso)?.let { p ->
                val anteprima = riportaAlDecollo(p, terrenoPiano,
                                                 decolloVero(telemetria.inVolo, telemetria.casa, posizioneViva)).second
                testoCorrezione(contesto, anteprima)?.let { riga ->
                    Text(riga, style = MaterialTheme.typography.bodySmall,
                         color = if (anteprima is CorrezioneDecollo.Fatta) MaterialTheme.colorScheme.tertiary
                                 else MaterialTheme.colorScheme.error)
                }
            }
            tratta?.let { t ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton(enabled = trattaScelta > 1, onClick = { trattaScelta -= 1 }) { Text("◀") }
                    Text(stringResource(R.string.tratta_riga, t.numero, t.totale, t.da + 1, t.a + 1,
                                        t.percorso.minuti().roundToInt().coerceAtLeast(1)),
                         style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                    TextButton(enabled = trattaScelta < tratte.size, onClick = { trattaScelta += 1 }) { Text("▶") }
                }
            }
            if (missione.fase != FaseMissione.NESSUNA) {
                val scattiQui = tratta?.percorso?.scatti(saltaVirate) ?: percorso?.scatti(saltaVirate) ?: 0
                Text(stringResource(R.string.avanzamento_volo, (missione.raggiunto + 1).coerceAtLeast(0), missione.punti) +
                     (if (scattiQui > missione.punti) stringResource(R.string.avanzamento_scatti, scattiQui) else "") +
                     (if (missione.scatti > 0) stringResource(R.string.scatti_fatti, missione.scatti) else "") +
                     " · " + stringResource(when (missione.fase) {
                         FaseMissione.CARICAMENTO -> R.string.fase_caricamento
                         FaseMissione.PRONTA -> R.string.fase_pronta
                         FaseMissione.IN_VOLO -> R.string.fase_in_volo
                         FaseMissione.INTERROTTA -> R.string.fase_interrotta
                         FaseMissione.FINITA -> R.string.fase_finita
                         FaseMissione.NESSUNA -> R.string.nessuna_missione
                     }), style = MaterialTheme.typography.bodySmall)
                missione.messaggio?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            }
            val ripresaSalvata = ripresa
            if (ripresaSalvata != null && missione.fase == FaseMissione.NESSUNA && tratte.size >= ripresaSalvata.tratta) {
                Text(stringResource(R.string.ripresa_salvata, ripresaSalvata.raggiunto + 1, ripresaSalvata.tratta),
                     style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.tertiary)
            }

            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = stato is StatoDrone.Collegato && !occupato && tratta != null, onClick = {
                    val t = tratta
                    if (t == null) { messaggio = testoServePosizione; return@Button }
                    occupato = true
                    ripresa = null
                    // le quote si contano da dove il drone decolla davvero: si riportano a quel punto
                    val (daVolare, correzione) = riportaAlDecollo(t.percorso, terrenoPiano,
                        decolloVero(telemetria.inVolo, telemetria.casa, vm.drone.posizioneDrone()))
                    val nota = testoCorrezione(contesto, correzione)
                    if (correzione is CorrezioneDecollo.Fatta && kotlin.math.abs(correzione.scartoMetri) >= 2.0 ||
                        correzione is CorrezioneDecollo.FuoriArea || correzione is CorrezioneDecollo.SenzaTerreno) {
                        nota?.let { voce.parla(it, urgente = correzione !is CorrezioneDecollo.Fatta) }
                    }
                    vm.drone.preparaMissione(idSessione, t.numero, daVolare, camera.codici) { _, testo ->
                        occupato = false; messaggio = listOfNotNull(testo, nota).joinToString("\n")
                    }
                }) { Text(stringResource(R.string.prepara_tratta, tratta?.numero ?: trattaScelta)) }
                Button(enabled = stato is StatoDrone.Collegato && !occupato && missione.fase == FaseMissione.PRONTA, onClick = {
                    vm.drone.avviaMissione { _, testo -> messaggio = testo }
                }) { Text(stringResource(R.string.decolla)) }
                OutlinedButton(enabled = stato is StatoDrone.Collegato, onClick = {
                    vm.drone.fermaMissione { _, testo -> messaggio = testo }
                }) { Text(stringResource(R.string.ferma)) }
                if (vm.drone.haVideo) {
                    OutlinedButton(enabled = stato is StatoDrone.Collegato, onClick = { vistaVolo = true }) {
                        Text(stringResource(R.string.vv_apri))
                    }
                }
            }
            // la ripresa: dopo un rientro in questa sessione, o da un volo lasciato a metà l'altra volta
            val daInterruzione = missione.fase == FaseMissione.INTERROTTA
            if (daInterruzione || (ripresaSalvata != null && missione.fase == FaseMissione.NESSUNA)) {
                Button(enabled = stato is StatoDrone.Collegato && !occupato && tratte.isNotEmpty(),
                       onClick = { riprendiOra() }) { Text(stringResource(R.string.riprendi_volo)) }
            }

            Text(stringResource(R.string.passo_vola_opzioni), style = MaterialTheme.typography.labelLarge)
            contoRientro?.let { quanti ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(stringResource(R.string.rientro_fra, quanti),
                         color = MaterialTheme.colorScheme.error,
                         style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                    Button(onClick = {
                        vm.drone.annullaRientroAutomatico()
                        voce.parla(testoRientroAnnullato)
                    }) { Text(stringResource(R.string.rientro_annulla)) }
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.rientro_soglia), style = MaterialTheme.typography.bodySmall,
                     modifier = Modifier.weight(1f))
                OutlinedTextField(
                    value = sogliaRientro.toString(),
                    onValueChange = {
                        val n = it.filter { c -> c.isDigit() }.take(2).toIntOrNull() ?: 0
                        sogliaRientro = n.coerceIn(0, 50)
                        vm.drone.sogliaRientro = sogliaRientro
                    },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.width(90.dp),
                )
            }
            // Una spunta per riga: in orizzontale la colonna dei comandi è stretta e tre spunte in
            // fila schiacciavano le scritte a una lettera per riga (visto sul campo il 2026-09-18).
            Row(verticalAlignment = Alignment.CenterVertically) {
                // la spunta ha senso solo scattando a tempo: altrove si spegne, e sotto si dice perché
                val aTempo = percorso?.modoScatto == ModoScatto.INTERVALLO
                Checkbox(checked = saltaVirate && aTempo, enabled = aTempo,
                         onCheckedChange = { saltaVirate = it; vm.drone.saltaVirate = it })
                Text(stringResource(R.string.salta_virate), style = MaterialTheme.typography.bodySmall,
                     modifier = Modifier.weight(1f))
            }
            // Sotto la spunta c'è SEMPRE scritto che cosa fa qui: prima, quando non cambiava niente,
            // restava muta e sembrava rotta (campo, 2026-09-18).
            percorso?.let { p ->
                val tutti = p.scatti(false)
                val senza = p.scatti(true)
                Text(when {
                         p.modoScatto != ModoScatto.INTERVALLO -> stringResource(R.string.salta_virate_per_punto)
                         tutti == senza -> stringResource(R.string.salta_virate_nessuna)
                         saltaVirate -> stringResource(R.string.salta_virate_risparmio, senza, tutti, tutti - senza)
                         else -> stringResource(R.string.salta_virate_spenta, tutti, tutti - senza)
                     },
                     style = MaterialTheme.typography.bodySmall,
                     color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = seguiDrone, onCheckedChange = { seguiDrone = it })
                Text(stringResource(R.string.segui_drone), style = MaterialTheme.typography.bodySmall,
                     modifier = Modifier.weight(1f))
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = voceAttiva, onCheckedChange = { voceAttiva = it; voce.attiva = it })
                Text(stringResource(R.string.voce_etichetta), style = MaterialTheme.typography.bodySmall,
                     modifier = Modifier.weight(1f))
                if (voceAttiva) {
                    TextButton(onClick = {
                        voce.avvia { statoVoce = it }
                        voce.parla(provaVoceTesto)
                        statoVoce = voce.stato
                    }) { Text(stringResource(R.string.voce_prova)) }
                }
            }
            // se la voce non è pronta si dice perché: sul campo taceva e non si capiva se fosse
            // spenta, senza sintetizzatore o col volume multimediale a zero
            if (voceAttiva && statoVoce != StatoVoce.PRONTA) {
                Text(spiegaVoce(contesto, statoVoce), style = MaterialTheme.typography.bodySmall,
                     color = MaterialTheme.colorScheme.error)
            }

            TitoloPasso(5, stringResource(R.string.passo_foto), fatto = false,
                        attivo = missione.fase == FaseMissione.FINITA || missione.fase == FaseMissione.INTERROTTA,
                        riassunto = scarico?.let { (fatte, totali) -> "$fatte / $totali" } ?: "")
            Text(stringResource(R.string.piano_facoltativo),
                 style = MaterialTheme.typography.bodySmall)
            scarico?.let { (fatte, totali) ->
                LinearProgressIndicator(progress = { fatte.toFloat() / totali.coerceAtLeast(1) },
                                        modifier = Modifier.fillMaxWidth())
                Text(stringResource(R.string.scarico_stato, fatte, totali),
                     style = MaterialTheme.typography.bodySmall)
                TextButton(onClick = { vm.drone.annullaScarico() }) { Text(stringResource(R.string.scarico_ferma)) }
            }
            if (vm.drone.haScaricoFoto) {
                Text(stringResource(R.string.scarico_lento), style = MaterialTheme.typography.bodySmall)
            }
            if (vm.drone.haScaricoFoto) {
                // Sulla scheda ci sono anche i voli dei giorni prima: di regola si prendono solo le
                // foto di questo volo, contate dall'ora del decollo.
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = soloQuestoVolo, onCheckedChange = { soloQuestoVolo = it })
                    Text(stringResource(R.string.solo_questo_volo), style = MaterialTheme.typography.bodySmall)
                }
                Button(enabled = stato is StatoDrone.Collegato && scarico == null, onClick = {
                    vm.importaDalDrone(idSessione, soloQuestoVolo) { quante ->
                        messaggio = if (quante > 0) testoFotoAggiunte.format(quante) else testoNessunaFoto
                    }
                }) { Text(stringResource(R.string.riprendi_foto)) }
                scelta?.let { s ->
                    val parti = buildList {
                        if (s.piuVecchie > 0) add(stringResource(R.string.foto_piu_vecchie, s.piuVecchie))
                        if (s.giaPrese > 0) add(stringResource(R.string.foto_gia_prese, s.giaPrese))
                        if (s.senzaData > 0) add(stringResource(R.string.foto_senza_data, s.senzaData))
                        if (s.preseTutte) add(stringResource(R.string.foto_prese_tutte))
                    }
                    if (parti.isNotEmpty()) {
                        Text(parti.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                    }
                }
            } else {
                Text(stringResource(R.string.parrot_foto), style = MaterialTheme.typography.bodySmall)
            }

            messaggio?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        }

        val sfondo = Modifier.padding(pad)
            .imePadding()                       // la tastiera non copre più i comandi
            .pointerInput(Unit) { detectTapGestures { fuoco.clearFocus() } }
        if (orizzontale) {
            // col telefono nella pinza: mappa e video a sinistra, comandi a destra, tutto in vista
            Row(sfondo.fillMaxSize().padding(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Column(Modifier.weight(0.55f).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    mappaBlocco(Modifier.fillMaxWidth().weight(1f))
                    if (occhioAperto && !vistaVolo && stato is StatoDrone.Collegato && vm.drone.haVideo) {
                        VideoDrone(vm.drone, Modifier.fillMaxWidth().aspectRatio(16f / 9f))
                    }
                }
                Column(Modifier.weight(0.45f).fillMaxHeight().verticalScroll(rememberScrollState()),
                       verticalArrangement = Arrangement.spacedBy(12.dp)) { comandi() }
            }
        } else {
            Column(sfondo.padding(16.dp).verticalScroll(rememberScrollState()),
                   verticalArrangement = Arrangement.spacedBy(12.dp)) { comandi() }
        }
    }
}

/** Il nome del file scelto, per dire da dove viene il piano. */
private fun nomeFile(contesto: Context, uri: Uri): String {
    runCatching {
        contesto.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                val i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (i >= 0) c.getString(i)?.let { return it }
            }
        }
    }
    return uri.lastPathSegment ?: "piano"
}

/**
 * Un numero e basta: tastierino numerico, una riga sola e il tasto "Fine" che chiude la
 * tastiera. Con la tastiera normale il tasto invio andava a capo e restava aperta, coprendo
 * metà schermo.
 */
@Composable
private fun CampoNumero(valore: String, alCambio: (String) -> Unit,
                        etichetta: String, modifier: Modifier = Modifier, decimali: Boolean = false) {
    val fuoco = LocalFocusManager.current
    OutlinedTextField(
        value = valore,
        onValueChange = { alCambio(it.filter { c -> c.isDigit() || (decimali && (c == '.' || c == ',')) }) },
        label = { Text(etichetta) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = if (decimali) KeyboardType.Decimal else KeyboardType.Number,
                                          imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { fuoco.clearFocus() }),
        modifier = modifier,
    )
}

/** L'etichetta del profilo: dalle risorse quando il nome contiene parole da tradurre. */
@Composable
private fun ProfiloCamera.etichetta(): String {
    val base = idNome?.let { stringResource(it) } ?: nome
    return if (soloDjiFly) stringResource(R.string.cam_solo_fly, base) else base
}

/** Il video della camera del drone su una Surface: il flusso si stacca da solo quando il riquadro sparisce. */
@Composable
private fun VideoDrone(drone: DroneManager, modifier: Modifier = Modifier) {
    androidx.compose.ui.viewinterop.AndroidView(
        factory = { ctx ->
            android.view.SurfaceView(ctx).apply {
                keepScreenOn = true
                holder.addCallback(object : android.view.SurfaceHolder.Callback {
                    override fun surfaceCreated(h: android.view.SurfaceHolder) {}
                    override fun surfaceChanged(h: android.view.SurfaceHolder, f: Int, w: Int, alt: Int) {
                        drone.mostraVideo(h.surface, w, alt)
                    }
                    override fun surfaceDestroyed(h: android.view.SurfaceHolder) {
                        drone.nascondiVideo(h.surface)
                    }
                })
            }
        },
        modifier = modifier
    )
}

/** La vista di volo: il video della camera con i numeri del volo e i comandi che servono in aria
 *  sempre sotto il pollice. In orizzontale, come sta il telefono nella pinza, il video prende tutta
 *  l'altezza e dati e comandi vanno nella colonna di destra. */
@Composable
private fun VistaVolo(drone: DroneManager, collegato: Boolean, missione: StatoMissione, t: Telemetria,
                      rotta: List<PuntoVolo>, tratta: IntRange?, poi: PuntoVolo?, posDrone: PuntoVolo?,
                      scattiTratta: Int, inclinazioneCamera: Double?, quotaPiano: Double?,
                      riprendi: (((String) -> Unit) -> Unit)?,
                      chiudi: () -> Unit, esito: (String) -> Unit) {
    var mappa by remember { mutableStateOf(false) }
    // l'esito dei comandi va letto QUI: prima finiva nella schermata sotto, e premendo «Torna a casa»
    // non si vedeva né il sì né il no del drone (prova sul campo del 2026-09-16)
    var esitoQui by remember { mutableStateOf<String?>(null) }
    val riferisci: (String) -> Unit = { testo -> esitoQui = testo; esito(testo) }
    val orizzontale = LocalConfiguration.current.orientation == android.content.res.Configuration.ORIENTATION_LANDSCAPE
    val nd = "—"
    val dati = listOf(
        Triple(stringResource(R.string.vv_batteria), t.batteria?.let { "$it%" } ?: nd, (t.batteria ?: 100) <= 25),
        Triple(stringResource(R.string.vv_quota), t.quota?.let { "${it.roundToInt()} m" } ?: nd, false),
        Triple(stringResource(R.string.vv_velocita),
               t.velocita?.let { String.format(Locale.getDefault(), "%.1f m/s", it) } ?: nd, false),
        Triple(stringResource(R.string.vv_distanza), t.distanza?.let { "${it.roundToInt()} m" } ?: nd, false),
        Triple(stringResource(R.string.vv_gps), t.satelliti?.toString() ?: nd,
               t.satelliti != null && t.satelliti < 8),
        Triple(stringResource(R.string.vv_tempo), tempoVolo(t.tempoVolo), false),
        // quanti scatti ha fatto e quanti ne prevede la tratta: si vede a colpo d'occhio se scatta
        Triple(stringResource(R.string.vv_scatti),
               if (scattiTratta > 0) "${missione.scatti} / $scattiTratta" else "${missione.scatti}", false),
        Triple(stringResource(R.string.vv_camera),
               inclinazioneCamera?.let { "${it.roundToInt()}°" } ?: nd, false),
        // La quota che il piano chiede QUI: se segue il terreno cambia punto per punto, e
        // confrontandola con la quota vera si vede se il drone la sta davvero seguendo.
        Triple(stringResource(R.string.vv_terreno),
               quotaPiano?.let { stringResource(R.string.vv_terreno_si, it.roundToInt()) }
                   ?: stringResource(R.string.vv_terreno_no), false),
    )
    val visuale: @Composable (Modifier) -> Unit = { mod ->
        Box(mod.clip(RoundedCornerShape(8.dp))) {
            if (mappa) {
                MappaVolo(rotta = rotta, perimetro = emptyList(), scatti = rotta, tratta = tratta,
                          volati = missione.raggiunto + 1, poi = poi, seguiCentroMappa = false,
                          // inquadratura una volta sola (la rotta): se cambiasse a ogni posizione
                          // rimetterebbe lo zoom da capo e la mappa non starebbe mai addosso al drone
                          inquadra = rotta.firstOrNull() ?: posDrone, posizioneDrone = posDrone,
                          seguiDrone = true,
                          satellite = true, disegno = false, vertici = emptyList(),
                          modifier = Modifier.fillMaxSize(), toccata = {}, verticeAggiunto = {}) { _ -> }
            } else {
                VideoDrone(drone, Modifier.fillMaxSize())
            }
            // I numeri che servono con gli occhi sull'immagine stanno SULL'immagine: nella riga sopra, che
            // scorre, la quota c'era ma chi pilota guardando il video non la vedeva (campo, 2026-09-21).
            Row(Modifier.align(Alignment.BottomStart).padding(6.dp)
                    .background(Color(0x99000000), RoundedCornerShape(6.dp)).padding(horizontal = 8.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("↑ " + (t.quota?.let { String.format(Locale.getDefault(), "%.1f m", it) } ?: nd),
                     style = MaterialTheme.typography.titleMedium, color = Color.White)
                Text("↔ " + (t.distanza?.let { "${it.roundToInt()} m" } ?: nd), color = Color.White)
                Text(t.velocita?.let { String.format(Locale.getDefault(), "%.1f m/s", it) } ?: nd, color = Color.White)
                Text(t.batteria?.let { "$it%" } ?: nd, color = if ((t.batteria ?: 100) <= 25) Color(0xFFFF6E6E) else Color.White)
                Text("◉ " + (if (scattiTratta > 0) "${missione.scatti}/$scattiTratta" else "${missione.scatti}"), color = Color.White)
            }
            if (t.rientro) {
                Text(stringResource(R.string.vv_in_rientro), color = Color.Yellow,
                     style = MaterialTheme.typography.titleMedium,
                     modifier = Modifier.align(Alignment.TopCenter).padding(8.dp))
            }
        }
    }
    val avanzamento: @Composable () -> Unit = {
        if (missione.fase != FaseMissione.NESSUNA) {
            Text(stringResource(R.string.avanzamento_volo, (missione.raggiunto + 1).coerceAtLeast(0), missione.punti) +
                 (if (scattiTratta > missione.punti) stringResource(R.string.avanzamento_scatti, scattiTratta) else "") +
                 (if (missione.scatti > 0) stringResource(R.string.scatti_fatti, missione.scatti) else ""),
                 style = MaterialTheme.typography.bodyMedium)
        }
    }
    // Dice se la posizione del drone sta arrivando: senza, la mappa non può né mostrarlo né
    // seguirlo, e il conteggio dei punti resta fermo. Meglio vederlo qui che indovinarlo dopo.
    val statoPosizione: @Composable () -> Unit = {
        val p = t.posizione
        if (p == null) {
            Text(stringResource(R.string.vv_posizione_assente), color = Color.Yellow,
                 style = MaterialTheme.typography.bodySmall)
        } else {
            var adesso by remember { mutableStateOf(System.currentTimeMillis()) }
            LaunchedEffect(Unit) {
                while (true) { adesso = System.currentTimeMillis(); kotlinx.coroutines.delay(1000) }
            }
            val eta = ((adesso - (t.posizioneMs ?: adesso)) / 1000).coerceAtLeast(0)
            Text(stringResource(R.string.vv_posizione_viva,
                                String.format(Locale.US, "%.5f, %.5f", p.lat, p.lon),
                                tempoVolo(eta.toInt())),
                 style = MaterialTheme.typography.bodySmall, color = Color(0xFFBDBDBD))
        }
    }
    val ferma: @Composable (Modifier) -> Unit = { mod ->
        Button(enabled = collegato, onClick = { drone.fermaMissione { _, testo -> riferisci(testo) } },
               colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
               modifier = mod) { Text(stringResource(R.string.ferma)) }
    }
    val casa: @Composable (Modifier) -> Unit = { mod ->
        Button(enabled = collegato, onClick = { drone.tornaACasa { _, testo -> riferisci(testo) } },
               modifier = mod) { Text(stringResource(R.string.vv_torna_a_casa)) }
    }
    val scambia: @Composable (Modifier) -> Unit = { mod ->
        OutlinedButton(onClick = { mappa = !mappa }, modifier = mod) {
            Text(stringResource(if (mappa) R.string.vv_video else R.string.vv_mappa))
        }
    }
    val chiudiTasto: @Composable (Modifier) -> Unit = { mod ->
        OutlinedButton(onClick = chiudi, modifier = mod) { Text(stringResource(R.string.vv_chiudi)) }
    }
    // Una foto a mano: dopo un «Ferma» ci si avvicina a un dettaglio coi comandi del telecomando e
    // lo si fotografa da qui, senza doversi chiedere in che modo è rimasta la camera.
    val fotoTasto: @Composable (Modifier) -> Unit = { mod ->
        if (missione.fase == FaseMissione.INTERROTTA) {
            OutlinedButton(enabled = collegato, onClick = { drone.scattaUnaFoto { _, testo -> riferisci(testo) } },
                           modifier = mod) { Text(stringResource(R.string.foto_a_mano)) }
        }
    }
    val riprendiTasto: @Composable (Modifier) -> Unit = { mod ->
        if (riprendi != null) {
            Button(enabled = collegato, onClick = { riprendi(riferisci) }, modifier = mod) {
                Text(stringResource(R.string.riprendi_volo))
            }
        }
    }
    val nota: @Composable () -> Unit = {
        esitoQui?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Color.Yellow) }
        Text(stringResource(R.string.vv_nota_tasto), style = MaterialTheme.typography.labelSmall,
             color = Color.LightGray)
    }
    androidx.compose.ui.window.Dialog(
        onDismissRequest = chiudi,
        properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false, dismissOnClickOutside = false)
    ) {
        Surface(color = Color.Black, contentColor = Color.White, modifier = Modifier.fillMaxSize()) {
            if (orizzontale) {
                Row(Modifier.fillMaxSize().padding(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    visuale(Modifier.weight(1f).fillMaxHeight())
                    Column(Modifier.width(210.dp).fillMaxHeight().verticalScroll(rememberScrollState()),
                           verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        dati.forEach { (etichetta, valore, allarme) -> DatoVolo(etichetta, valore, allarme) }
                        avanzamento()
                        statoPosizione()
                        ferma(Modifier.fillMaxWidth())
                        casa(Modifier.fillMaxWidth())
                        riprendiTasto(Modifier.fillMaxWidth())
                        fotoTasto(Modifier.fillMaxWidth())
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            scambia(Modifier.weight(1f)); chiudiTasto(Modifier.weight(1f))
                        }
                        nota()
                    }
                }
            } else {
                Column(Modifier.fillMaxSize().padding(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                        dati.forEach { (etichetta, valore, allarme) -> DatoVolo(etichetta, valore, allarme) }
                    }
                    visuale(Modifier.fillMaxWidth().weight(1f))
                    avanzamento()
                    statoPosizione()
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        ferma(Modifier.weight(1f)); casa(Modifier.weight(1f))
                    }
                    riprendiTasto(Modifier.fillMaxWidth())
                    fotoTasto(Modifier.fillMaxWidth())
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        scambia(Modifier.weight(1f)); chiudiTasto(Modifier.weight(1f))
                    }
                    nota()
                }
            }
        }
    }
}

@Composable
private fun DatoVolo(etichetta: String, valore: String, allarme: Boolean = false) {
    Column {
        Text(etichetta, style = MaterialTheme.typography.labelSmall, color = Color.LightGray)
        Text(valore, style = MaterialTheme.typography.titleMedium, color = if (allarme) Color(0xFFFF6E6E) else Color.White)
    }
}

/**
 * Il titolo di un passo della procedura: il numero in un cerchio, il nome, a destra che cosa c'è
 * dentro e la spunta quando è fatto. Il passo da fare adesso ha il numero acceso.
 */
@Composable
private fun TitoloPasso(numero: Int, titolo: String, fatto: Boolean, attivo: Boolean, riassunto: String) {
    val sfondo = when {
        fatto -> Color(0xFF2E7D32)
        attivo -> MaterialTheme.colorScheme.primary
        else -> MaterialTheme.colorScheme.outlineVariant
    }
    Column {
        HorizontalDivider()
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(26.dp).clip(androidx.compose.foundation.shape.CircleShape).background(sfondo),
                contentAlignment = Alignment.Center) {
                Text(if (fatto) "✓" else numero.toString(), color = Color.White,
                     style = MaterialTheme.typography.labelLarge)
            }
            Text(titolo, style = MaterialTheme.typography.titleMedium)
            Text(riassunto, style = MaterialTheme.typography.bodySmall, maxLines = 1,
                 overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                 textAlign = androidx.compose.ui.text.style.TextAlign.End,
                 color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
        }
    }
}

/** Che cosa dire al pilota su dove sta decollando rispetto al punto previsto; null se non c'è niente da dire. */
private fun testoCorrezione(contesto: android.content.Context, c: CorrezioneDecollo): String? = when (c) {
    CorrezioneDecollo.NonServe -> null
    CorrezioneDecollo.SenzaPosizione -> contesto.getString(R.string.decollo_senza_posizione)
    is CorrezioneDecollo.SenzaTerreno -> contesto.getString(R.string.decollo_senza_terreno)
    is CorrezioneDecollo.FuoriArea -> contesto.getString(R.string.decollo_fuori_area, c.distanzaMetri)
    is CorrezioneDecollo.Fatta -> when {
        kotlin.math.abs(c.scartoMetri) < 0.5 -> contesto.getString(R.string.decollo_giusto, c.distanzaMetri)
        c.scartoMetri < 0 -> contesto.getString(R.string.decollo_piu_alto, c.distanzaMetri,
                                                kotlin.math.abs(c.scartoMetri).roundToInt())
        else -> contesto.getString(R.string.decollo_piu_basso, c.distanzaMetri, c.scartoMetri.roundToInt())
    }
}

/** Che cosa aggiunge un tocco sulla mappa: un angolo dell'area, un punto del percorso, il centro dell'anello. */
private enum class ModoDisegno { AREA, PERCORSO, CENTRO }
