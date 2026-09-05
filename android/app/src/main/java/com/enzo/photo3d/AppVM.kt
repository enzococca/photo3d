package com.enzo.photo3d

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

data class AvanzamentoInvio(val fatte: Int, val totale: Int)

/** 409 dalla creazione sessione: il motore open non è ancora sul server, proponi di installarlo. */
data class ProponiInstallazione(val idSessione: String, val megaByte: Int)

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

    /** Una volta per apertura: c'è una versione nuova sul repo pubblico dei pacchetti? */
    fun controllaAggiornamenti() { viewModelScope.launch { aggiornatore.controlla() } }

    fun scaricaAggiornamento(quale: Aggiornamento) {
        viewModelScope.launch { aggiornatore.scarica(quale) }
    }

    /** Le foto scaricate dal drone entrano nella sessione come le altre. */
    fun importaDalDrone(idSessione: String, al: (Int) -> Unit) {
        val sessione = archivio.carica(idSessione) ?: return al(0)
        val temporanea = java.io.File(getApplication<Application>().cacheDir, "drone").apply { mkdirs() }
        temporanea.listFiles()?.forEach { it.delete() }
        drone.scaricaFoto(temporanea) { quante ->
            var aggiunte = 0
            temporanea.listFiles()?.sortedBy { it.name }?.forEach { file ->
                runCatching { archivio.aggiungiFoto(sessione, file.readBytes()); aggiunte++ }
                file.delete()
            }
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
                invio.value = AvanzamentoInvio(0, s.foto.size)
                try {
                    c.creaSessione(s, android.os.Build.MODEL)
                } catch (e: ServerException) {
                    // L'unico 409 di POST /api/sessions è "motore open non installato": inconfondibile.
                    if (e.codice == 409) {
                        val mb = runCatching { c.salute().optInt("openDownloadMB", 0) }.getOrDefault(0)
                        proponiInstallazione.value = ProponiInstallazione(id, mb)
                        return@launch
                    }
                    throw e
                }
                s.foto.forEachIndexed { i, nome ->
                    c.inviaFoto(s.id, nome, archivio.fileFoto(s.id, nome).readBytes())
                    invio.value = AvanzamentoInvio(i + 1, s.foto.size)
                }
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

    fun annullaInstallazione() { proponiInstallazione.value = null }

    /** Installa il motore gratuito sul Mac e, se va a buon fine, riprova subito l'invio. */
    fun installaMotoreOpen() {
        val richiesta = proponiInstallazione.value ?: return
        val c = client() ?: return
        proponiInstallazione.value = null
        viewModelScope.launch(Dispatchers.IO) {
            installazione.value = ""
            var stato = "in corso"
            var messaggio = ""
            try {
                c.installaMotoreOpen()
                var tentativi = 0
                while ((stato == "in corso" || stato == "fermo") && tentativi < 600) {
                    delay(2000)
                    val j = c.statoInstallazione()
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
    fun segui(id: String) {
        viewModelScope.launch(Dispatchers.IO) {
            while (true) {
                val c = client() ?: break
                val st = runCatching { c.stato(id) }.getOrNull()
                statoServer.value = st
                if (st == null || st.status == "done" || st.status == "failed") delay(8000)
                else delay(3000)
            }
        }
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
