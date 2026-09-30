package com.enzo.photo3d

import android.content.Context
import java.io.File

/**
 * I piani di volo di ogni progetto restano sul telefono, nella cartella della sua sessione: il
 * file importato (o scaricato dal server) com'era, e il piano disegnato qui come JSON. Aprendo il
 * progetto si ritrovano com'erano, finché non li si toglie apposta. Fino alla 1.9.42 c'era un
 * piano solo per tutta l'app, che ricompariva in ogni progetto: quello vecchio lo eredita il primo
 * progetto che si apre, e poi sparisce da lì.
 */
object PianiSalvati {
    private fun radice(c: Context) = File(c.filesDir, "piani")
    private fun cartella(c: Context, idSessione: String) = File(radice(c), idSessione).apply { mkdirs() }
    private fun dati(c: Context, id: String) = File(cartella(c, id), "piano.dati")
    private fun nome(c: Context, id: String) = File(cartella(c, id), "piano.nome")
    private fun disegnatoFile(c: Context, id: String) = File(cartella(c, id), "disegnato.json")
    /** C'è finché il piano disegnato non è arrivato al computer: la voce «da mandare». */
    private fun daInviareFile(c: Context, id: String) = File(cartella(c, id), "da-inviare")
    private fun inviatoFile(c: Context, id: String) = File(cartella(c, id), "inviato.txt")
    /** Prima della 1.9.43: un piano solo per tutta l'app. */
    private fun vecchia(c: Context) = File(c.filesDir, "piano")

    fun ricorda(c: Context, idSessione: String, nomeFile: String, contenuto: ByteArray) {
        dati(c, idSessione).writeBytes(contenuto)
        nome(c, idSessione).writeText(nomeFile)
    }

    /** Il file di piano di questo progetto; se non ne ha, eredita quello vecchio di tutta l'app. */
    fun ricordato(c: Context, idSessione: String): Pair<String, ByteArray>? {
        if (!dati(c, idSessione).isFile) adottaIlVecchio(c, idSessione)
        val d = dati(c, idSessione)
        val n = nome(c, idSessione)
        return if (d.isFile && n.isFile) n.readText() to d.readBytes() else null
    }

    private fun adottaIlVecchio(c: Context, idSessione: String) {
        val v = vecchia(c)
        val vd = File(v, "piano.dati")
        val vn = File(v, "piano.nome")
        if (vd.isFile && vn.isFile) {
            ricorda(c, idSessione, vn.readText(), vd.readBytes())
        }
        v.deleteRecursively()
    }

    fun dimentica(c: Context, idSessione: String) {
        dati(c, idSessione).delete()
        nome(c, idSessione).delete()
    }

    fun ricordaDisegnato(c: Context, idSessione: String, json: String) {
        disegnatoFile(c, idSessione).writeText(json)
    }

    fun disegnato(c: Context, idSessione: String): String? =
        disegnatoFile(c, idSessione).takeIf { it.isFile }?.readText()

    fun dimenticaDisegnato(c: Context, idSessione: String) {
        disegnatoFile(c, idSessione).delete()
        daInviareFile(c, idSessione).delete()
    }

    // ---- «Salva sul computer» anche a computer spento: si segna, e parte quando il computer si vede

    fun segnaDaInviare(c: Context, idSessione: String) {
        val quando = java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", java.util.Locale.US)
            .apply { timeZone = java.util.TimeZone.getTimeZone("UTC") }.format(java.util.Date())
        daInviareFile(c, idSessione).writeText(quando)
    }

    fun inAttesa(c: Context, idSessione: String): Boolean = daInviareFile(c, idSessione).isFile

    /** Le sessioni con un piano disegnato che aspetta il computer. */
    fun daInviare(c: Context): List<String> =
        radice(c).listFiles()?.filter { File(it, "da-inviare").isFile && File(it, "disegnato.json").isFile }
            ?.map { it.name }?.sorted() ?: emptyList()

    fun segnaInviato(c: Context, idSessione: String, idServer: String) {
        daInviareFile(c, idSessione).delete()
        inviatoFile(c, idSessione).writeText(idServer)
    }

    /** Con che id il piano di questo progetto sta sul computer, se ci è arrivato. */
    fun inviato(c: Context, idSessione: String): String? = inviatoFile(c, idSessione).takeIf { it.isFile }?.readText()

    fun dimenticaTutto(c: Context, idSessione: String) {
        dimentica(c, idSessione)
        dimenticaDisegnato(c, idSessione)
    }
}
