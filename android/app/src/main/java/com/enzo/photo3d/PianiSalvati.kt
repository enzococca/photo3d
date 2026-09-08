package com.enzo.photo3d

import android.content.Context
import java.io.File

/** Il piano di volo caricato (da file o dal server) resta sul telefono: alla riapertura si
 *  ritrova com'era, finché non lo si dimentica apposta. Si conserva il file originale e il suo
 *  nome, e lo si rilegge con i parametri del momento. */
object PianiSalvati {
    private fun cartella(c: Context) = File(c.filesDir, "piano").apply { mkdirs() }
    private fun dati(c: Context) = File(cartella(c), "piano.dati")
    private fun nome(c: Context) = File(cartella(c), "piano.nome")

    fun ricorda(c: Context, nomeFile: String, contenuto: ByteArray) {
        dati(c).writeBytes(contenuto)
        nome(c).writeText(nomeFile)
    }

    fun ricordato(c: Context): Pair<String, ByteArray>? =
        if (dati(c).isFile && nome(c).isFile) nome(c).readText() to dati(c).readBytes() else null

    fun dimentica(c: Context) {
        dati(c).delete()
        nome(c).delete()
    }
}
