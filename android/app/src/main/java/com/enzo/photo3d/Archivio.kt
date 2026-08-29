package com.enzo.photo3d

import android.content.Context
import org.json.JSONObject
import java.io.File

/** Sessioni e foto su disco (filesDir/sessioni/<id>/). */
class Archivio(context: Context) {
    private val radice = File(context.filesDir, "sessioni").apply { mkdirs() }

    fun cartella(id: String): File = File(radice, id).apply { mkdirs() }
    fun cartellaFoto(id: String): File = File(cartella(id), "photos").apply { mkdirs() }
    fun fileFoto(id: String, nome: String): File = File(cartellaFoto(id), nome)

    fun salva(s: Sessione) {
        File(cartella(s.id), "session.json").writeText(s.json().toString(2))
    }

    fun elenca(): List<Sessione> =
        radice.listFiles { f -> f.isDirectory }?.mapNotNull { dir ->
            runCatching {
                Sessione.da(JSONObject(File(dir, "session.json").readText()))
            }.getOrNull()
        }?.sortedByDescending { it.creata } ?: emptyList()

    fun carica(id: String): Sessione? =
        runCatching { Sessione.da(JSONObject(File(cartella(id), "session.json").readText())) }.getOrNull()

    fun aggiungiFoto(s: Sessione, dati: ByteArray): Sessione {
        val nome = s.prossimoNome()
        fileFoto(s.id, nome).writeBytes(dati)
        s.foto.add(nome)
        salva(s)
        return s
    }

    fun elimina(id: String) { cartella(id).deleteRecursively() }
}
