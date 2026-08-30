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

class AppVM(app: Application) : AndroidViewModel(app) {
    val archivio = Archivio(app)
    val drone = DroneManager(app)
    val scoperta = Scoperta(app)

    val sessioni = MutableStateFlow(archivio.elenca())
    val invio = MutableStateFlow<AvanzamentoInvio?>(null)
    val statoServer = MutableStateFlow<StatoServer?>(null)
    val errore = MutableStateFlow<String?>(null)

    fun ricarica() { sessioni.value = archivio.elenca() }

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

    fun invia(id: String) {
        val s = archivio.carica(id) ?: return
        val c = client() ?: run { errore.value = "Nessun server: impostalo o accendi il Mac"; return }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                errore.value = null
                invio.value = AvanzamentoInvio(0, s.foto.size)
                c.creaSessione(s, android.os.Build.MODEL)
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

    fun scaricaExport(id: String, al: (File?) -> Unit) {
        val c = client() ?: run { al(null); return }
        viewModelScope.launch(Dispatchers.IO) {
            val dest = File(getApplication<Application>().cacheDir, "export/modello-$id.zip")
            val esito = runCatching { c.scaricaExport(id, dest) }.getOrNull()
            withContext(Dispatchers.Main) { al(esito) }
        }
    }
}
