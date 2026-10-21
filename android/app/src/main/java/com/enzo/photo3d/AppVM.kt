package com.enzo.photo3d

import android.app.Application
import org.json.JSONObject
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * A che punto è l'invio al Mac: quante foto sono partite, quanti byte di quella in corso, e una
 * riga da mostrare. Senza, la barra restava a zero senza dire se stava creando la sessione, se
 * stava spedendo una foto grossa o se era piantata.
 */
data class AvanzamentoInvio(val fatte: Int, val totale: Int, val byteFatti: Long = 0,
                            val byteTotali: Long = 0, val riga: String = "",
                            /** I byte sono quelli di TUTTO l'invio (più foto viaggiano insieme), non della foto in corso. */
                            val suTutto: Boolean = false) {
    /** Da 0 a 1, tenendo conto anche della foto in corso. */
    val quota: Float
        get() {
            if (suTutto) return if (byteTotali > 0) (byteFatti.toDouble() / byteTotali).toFloat().coerceIn(0f, 1f) else 0f
            if (totale <= 0) return 0f
            val dentro = if (byteTotali > 0) byteFatti.toDouble() / byteTotali else 0.0
            return ((fatte + dentro) / totale).toFloat().coerceIn(0f, 1f)
        }
}

/**
 * Le foto ancora da mandare: quelle che il server non ha, o ha con un altro peso (un invio interrotto
 * a metà). Prima, dopo un'interruzione, si ricominciava dalla prima foto.
 */
fun daInviare(locali: List<Pair<String, Long>>, sulServer: Map<String, Long>): List<String> =
    locali.filter { (nome, byte) -> sulServer[nome] != byte }.map { it.first }

/** Quante foto viaggiano insieme: riempiono la linea anche quando ogni richiesta ha i suoi tempi morti. */
const val INVII_INSIEME = 3

/** 409 dalla creazione sessione: il motore («open» o «ppg») non è ancora sul server, proponi di installarlo. */
data class ProponiInstallazione(val idSessione: String, val megaByte: Int, val motore: String = "open")

/**
 * Lo stato da mostrare dopo una richiesta al server. Se il server risponde, è il suo. Se dice che la
 * sessione non la conosce (404: mai inviata), niente. Ma se la richiesta è solo FALLITA — il Wi-Fi
 * che singhiozza, il server occupato a elaborare — resta quello di prima: far sparire «Vedi il
 * modello» per un pacchetto perso fa saltare la schermata, e sembra che il modello non ci sia più.
 */
fun statoDopoLaRichiesta(precedente: StatoServer?, esito: Result<StatoServer>?): StatoServer? {
    if (esito == null) return precedente                       // nessun server a cui chiedere, adesso
    esito.getOrNull()?.let { return it }
    val errore = esito.exceptionOrNull()
    return if (errore is ServerException && errore.codice == 404) null else precedente
}

class AppVM(app: Application) : AndroidViewModel(app) {
    val archivio = Archivio(app)
    val drone = DroneManager(app)
    val scoperta = Scoperta(app)
    val aggiornatore = Aggiornatore(app)

    val sessioni = MutableStateFlow(archivio.elenca())
    val invio = MutableStateFlow<AvanzamentoInvio?>(null)
    val statoServer = MutableStateFlow<StatoServer?>(null)
    val errore = MutableStateFlow<String?>(null)
    val proponiInstallazione = MutableStateFlow<ProponiInstallazione?>(null)
    /** Messaggio corrente dell'installazione del motore in corso, null quando non è in corso. */
    val installazione = MutableStateFlow<String?>(null)

    fun ricarica() { sessioni.value = archivio.elenca() }

    /** Via dal telefono la sessione e le sue foto. Quel che è già arrivato al computer resta lì. */
    fun elimina(id: String) {
        archivio.elimina(id)
        ricarica()
    }

    /** Le sessioni del computer che questo telefono non ha ancora: null se il server non risponde. */
    fun sessioniDalServer(al: (List<SessioneServer>?, String?) -> Unit) {
        val c = client() ?: run { al(null, getApplication<Application>().getString(R.string.nessun_mac)); return }
        viewModelScope.launch(Dispatchers.IO) {
            val esito = runCatching { SessioneServer.nuove(c.sessioni(), archivio.elenca()) }
            withContext(Dispatchers.Main) { al(esito.getOrNull(), esito.exceptionOrNull()?.message) }
        }
    }

    /**
     * Rilancia sul computer l'elaborazione di una sessione le cui foto stanno già là (adottata, o
     * inviata da questo telefono): serve dopo aver segnato i GCP o cambiato motore, senza rimandare niente.
     */
    fun rielabora(s: Sessione, al: (String?) -> Unit) {
        val c = client() ?: run { al(getApplication<Application>().getString(R.string.nessun_mac)); return }
        viewModelScope.launch(Dispatchers.IO) {
            val esito = runCatching { c.chiudi(s.id, s.quanteFoto) }
            withContext(Dispatchers.Main) { al(esito.exceptionOrNull()?.let { it.message ?: "errore" }) }
        }
    }

    /** Porta sul telefono una sessione del computer: da lì in poi si apre come le altre. */
    fun adotta(s: SessioneServer): String {
        archivio.salva(s.adottata())
        ricarica()
        return s.id
    }

    /** Elimina dal SERVER un piano di volo salvato dal pianificatore. */
    fun eliminaPiano(id: String, al: (String?) -> Unit) {
        val c = client() ?: run { al(getApplication<Application>().getString(R.string.nessun_mac)); return }
        viewModelScope.launch(Dispatchers.IO) {
            val esito = runCatching { c.eliminaPiano(id) }
            withContext(Dispatchers.Main) { al(esito.exceptionOrNull()?.let { it.message ?: "errore" }) }
        }
    }

    /** Una volta per apertura: c'è una versione nuova sul repo pubblico dei pacchetti? */
    fun controllaAggiornamenti() { viewModelScope.launch { aggiornatore.controlla() } }

    fun scaricaAggiornamento(quale: Aggiornamento) {
        viewModelScope.launch { aggiornatore.scarica(quale) }
    }

    /** Le foto scaricate dal drone entrano nella sessione come le altre. */
    /** L'ultimo riepilogo dello scarico: quante lasciate indietro e perché, per dirlo sullo schermo. */
    val sceltaFoto = MutableStateFlow<SceltaFoto?>(null)

    fun importaDalDrone(idSessione: String, soloQuestoVolo: Boolean = true, al: (Int) -> Unit) {
        val sessione = archivio.carica(idSessione) ?: return al(0)
        val temporanea = java.io.File(getApplication<Application>().cacheDir, "drone").apply { mkdirs() }
        temporanea.listFiles()?.forEach { it.delete() }
        val daQuando = if (soloQuestoVolo) drone.inizioVolo(idSessione) else null
        sceltaFoto.value = null
        drone.scaricaFoto(temporanea, idSessione, daQuando, soloQuestoVolo, { sceltaFoto.value = it }) { quante ->
            var aggiunte = 0
            val alSicuro = mutableListOf<String>()
            temporanea.listFiles()?.sortedBy { it.name }?.forEach { file ->
                // «già presa» solo se è davvero finita nell'archivio: altrimenti la prossima volta
                // si riscarica, invece di sparire per sempre
                if (runCatching { archivio.aggiungiFoto(sessione, file.readBytes()) }.isSuccess) {
                    aggiunte++
                    alSicuro += file.name
                }
                file.delete()
            }
            drone.segnaFotoPrese(idSessione, alSicuro)
            if (aggiunte > 0) { sessione.stato = "captured"; archivio.salva(sessione) }
            ricarica()
            al(aggiunte)
        }
    }

    private fun client(): ClientServer? =
        scoperta.attuale()?.let { ClientServer(it.host, it.porta, scoperta.token) }

    /** I piani di volo disegnati sul computer: null se il server non risponde. */
    fun pianiDalServer(al: (List<PianoServer>?, String?) -> Unit) {
        val c = client() ?: run { al(null, getApplication<Application>().getString(R.string.nessun_mac)); return }
        viewModelScope.launch(Dispatchers.IO) {
            val esito = runCatching { c.piani() }
            withContext(Dispatchers.Main) { al(esito.getOrNull(), esito.exceptionOrNull()?.message) }
        }
    }

    /** Quanti piani disegnati sul telefono aspettano il computer. */
    val pianiInAttesa = MutableStateFlow(PianiSalvati.daInviare(app).size)
    @Volatile private var sincronizzo = false

    /**
     * I piani disegnati sul telefono che aspettano il computer partono da qui, uno alla volta, nel
     * formato del pianificatore. Si chiama quando il computer si vede (Bonjour), all'apertura e da
     * «Salva sul computer»: con il computer spento non fallisce, resta tutto segnato «da mandare».
     */
    fun sincronizzaPiani(al: ((inviati: Int, errore: String?) -> Unit)? = null) {
        val app = getApplication<Application>()
        val c = client() ?: run {
            pianiInAttesa.value = PianiSalvati.daInviare(app).size
            al?.invoke(0, app.getString(R.string.nessun_mac)); return
        }
        if (sincronizzo) { al?.invoke(0, null); return }
        sincronizzo = true
        viewModelScope.launch(Dispatchers.IO) {
            var inviati = 0
            var errore: String? = null
            try {
                for (id in PianiSalvati.daInviare(app)) {
                    val testo = PianiSalvati.disegnato(app, id) ?: continue
                    runCatching { c.salvaPiano(JSONObject(testo)) }
                        .onSuccess { idServer -> PianiSalvati.segnaInviato(app, id, idServer); inviati++ }
                        .onFailure { errore = it.message ?: it.javaClass.simpleName }
                }
            } finally {
                sincronizzo = false
                pianiInAttesa.value = PianiSalvati.daInviare(app).size
            }
            withContext(Dispatchers.Main) { al?.invoke(inviati, errore) }
        }
    }

    init {
        // appena il computer compare in rete, quel che aspettava parte da solo
        viewModelScope.launch { scoperta.servente.collect { if (it != null) sincronizzaPiani() } }
    }

    /** Il KML di un piano del server, pronto per l'importazione. */
    fun scaricaPiano(id: String, al: (ByteArray?, String?) -> Unit) {
        val c = client() ?: run { al(null, getApplication<Application>().getString(R.string.nessun_mac)); return }
        viewModelScope.launch(Dispatchers.IO) {
            val esito = runCatching { c.pianoKml(id) }
            withContext(Dispatchers.Main) { al(esito.getOrNull(), esito.exceptionOrNull()?.message) }
        }
    }

    fun invia(id: String) {
        val s = archivio.carica(id) ?: return
        val c = client() ?: run { errore.value = "Nessun server: impostalo o accendi il Mac"; return }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                errore.value = null
                val app = getApplication<Application>()
                invio.value = AvanzamentoInvio(0, s.foto.size, riga = app.getString(R.string.invio_sessione))
                try {
                    c.creaSessione(s, android.os.Build.MODEL)
                } catch (e: ServerException) {
                    // L'unico 409 di POST /api/sessions è "motore non installato": inconfondibile.
                    if (e.codice == 409) {
                        val motore = if (s.engine == "ppg") "ppg" else "open"
                        val mb = runCatching { c.salute().optInt(motore + "DownloadMB", 0) }.getOrDefault(0)
                        proponiInstallazione.value = ProponiInstallazione(id, mb, motore)
                        return@launch
                    }
                    throw e
                }
                // Solo quelle che il computer non ha già: un invio interrotto riprende, non ricomincia.
                val pesi = s.foto.map { it to archivio.fileFoto(s.id, it).length() }
                val mancano = daInviare(pesi, c.fotoSulServer(s.id))
                val giaLa = s.foto.size - mancano.size
                val byteTotali = pesi.filter { it.first in mancano }.sumOf { it.second }.coerceAtLeast(1)
                val byteFatti = java.util.concurrent.atomic.AtomicLong(0)
                val fatte = java.util.concurrent.atomic.AtomicInteger(giaLa)
                val ultimoAvviso = java.util.concurrent.atomic.AtomicLong(0)
                fun avvisa(forza: Boolean = false) {
                    // la riga si aggiorna al più due volte al secondo: scriverla a ogni pezzo farebbe più
                    // lavoro del trasferimento stesso
                    val ora = System.currentTimeMillis()
                    if (!forza && ora - ultimoAvviso.get() < 500) return
                    ultimoAvviso.set(ora)
                    invio.value = AvanzamentoInvio(fatte.get(), s.foto.size, byteFatti.get(), byteTotali,
                        app.getString(R.string.invio_foto_insieme, fatte.get(), s.foto.size,
                                      megabyte(byteFatti.get()), megabyte(byteTotali)) +
                            (if (giaLa > 0) app.getString(R.string.invio_gia_sul_computer, giaLa) else ""),
                        suTutto = true)
                }
                avvisa(forza = true)
                // Tre foto insieme sulla stessa connessione tenuta aperta: dal tunnel ogni richiesta ha i
                // suoi tempi morti, e una sola foto alla volta lasciava la linea vuota per più di un terzo del tempo.
                val semaforo = kotlinx.coroutines.sync.Semaphore(INVII_INSIEME)
                kotlinx.coroutines.coroutineScope {
                    mancano.map { nome ->
                        async(Dispatchers.IO) {
                            semaforo.acquire()
                            try {
                                val file = archivio.fileFoto(s.id, nome)
                                var tentativo = 0
                                while (true) {
                                    var diQuesta = 0L
                                    try {
                                        c.inviaFoto(s.id, nome, file) { fatti, _ ->
                                            byteFatti.addAndGet(fatti - diQuesta); diQuesta = fatti; avvisa()
                                        }
                                        break
                                    } catch (e: java.io.IOException) {
                                        // la rete che singhiozza non butta via l'invio: si riprova quella foto
                                        byteFatti.addAndGet(-diQuesta)
                                        if (e is ServerException || ++tentativo >= 3) throw e
                                        delay(1500L * tentativo)
                                    }
                                }
                                fatte.incrementAndGet(); avvisa(forza = true)
                            } finally { semaforo.release() }
                        }
                    }.forEach { it.await() }
                }
                // i registri dei voli di questa sessione vanno col resto: mai un motivo per far fallire l'invio
                runCatching { drone.registro.della(s.id).forEach { f -> c.inviaRegistro(s.id, f.name, f.readBytes()) } }
                c.chiudi(s.id, s.foto.size)
                s.stato = "uploaded"
                archivio.salva(s)
                withContext(Dispatchers.Main) { ricarica() }
            } catch (e: Exception) {
                errore.value = getApplication<Application>().getString(R.string.invio_fallito, e.message ?: "")
            } finally {
                invio.value = null
            }
        }
    }

    /** «12,4 MB»: i byte come li legge una persona. */
    private fun megabyte(byte: Long): String =
        String.format(java.util.Locale.getDefault(), "%.1f MB", byte / 1_000_000.0)

    fun annullaInstallazione() { proponiInstallazione.value = null }

    /** Installa sul computer il motore proposto e, se va a buon fine, riprova subito l'invio. */
    fun installaMotore() {
        val richiesta = proponiInstallazione.value ?: return
        val c = client() ?: return
        proponiInstallazione.value = null
        viewModelScope.launch(Dispatchers.IO) {
            installazione.value = ""
            var stato = "in corso"
            var messaggio = ""
            try {
                c.installaMotore(richiesta.motore)
                var tentativi = 0
                while ((stato == "in corso" || stato == "fermo") && tentativi < 600) {
                    delay(2000)
                    val j = c.statoInstallazione(richiesta.motore)
                    stato = j.optString("stato", "fallito")
                    messaggio = j.optString("messaggio", "")
                    installazione.value = messaggio
                    tentativi++
                }
                installazione.value = null
                if (stato == "fatto") {
                    invia(richiesta.idSessione)
                } else {
                    errore.value = getApplication<Application>().getString(R.string.motore_installazione_fallita, messaggio)
                }
            } catch (e: Exception) {
                installazione.value = null
                errore.value = getApplication<Application>().getString(R.string.invio_fallito, e.message ?: "")
            }
        }
    }

    /** Interroga lo stato finché la sessione non esce dalla coda (o l'utente lascia la pagina). */
    /** Il giro che chiede lo stato al server: UNO solo alla volta, per la sessione che si sta guardando. */
    private var giroDelloStato: Job? = null

    /** Di quale sessione è lo `statoServer` di adesso: la scheda di un'altra non lo deve mostrare. */
    val sessioneSeguita = MutableStateFlow<String?>(null)

    /**
     * Segue sul server la sessione che si sta guardando. Prima il giro non si fermava mai: aprendo
     * una seconda sessione ne partiva un altro, e tutti scrivevano nello stesso `statoServer` — il
     * blocco «Sul Mac: fatto…» compariva e spariva a ogni giro, con la griglia delle foto che saltava
     * su e giù (video dal campo, 2026-09-20). Ora aprirne una ferma quella di prima.
     */
    fun segui(id: String) {
        giroDelloStato?.cancel()
        statoServer.value = null                       // lo stato di un'altra sessione qui non c'entra
        sessioneSeguita.value = id
        giroDelloStato = viewModelScope.launch(Dispatchers.IO) {
            while (isActive) {
                val c = client()
                val esito = if (c == null) null else runCatching { c.stato(id) }
                // nel frattempo si è passati a un'altra sessione: questa risposta non va scritta
                if (!isActive || sessioneSeguita.value != id) break
                val st = statoDopoLaRichiesta(statoServer.value, esito)
                statoServer.value = st
                if (st == null || st.status == "done" || st.status == "failed") delay(8000)
                else delay(3000)
            }
        }
    }

    /** Uscendo dalla sessione si smette di chiedere: niente giri dimenticati in sottofondo. */
    fun smettiDiSeguire() {
        giroDelloStato?.cancel()
        giroDelloStato = null
        sessioneSeguita.value = null
        statoServer.value = null
    }

    fun scaricaNuvola(id: String, al: (File?) -> Unit) {
        val c = client() ?: run { al(null); return }
        viewModelScope.launch(Dispatchers.IO) {
            val dest = File(getApplication<Application>().cacheDir, "export/nuvola-$id.ply")
            val esito = runCatching { c.scaricaNuvola(id, dest) }.getOrNull()
            withContext(Dispatchers.Main) { al(esito) }
        }
    }

    fun scaricaExport(id: String, al: (File?) -> Unit) {
        val c = client() ?: run { al(null); return }
        viewModelScope.launch(Dispatchers.IO) {
            val dest = File(getApplication<Application>().cacheDir, "export/modello-$id.zip")
            val esito = runCatching { c.scaricaExport(id, dest) }.getOrNull()
            withContext(Dispatchers.Main) { al(esito) }
        }
    }
}
