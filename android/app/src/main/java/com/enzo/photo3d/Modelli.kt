package com.enzo.photo3d

import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

/** Una sessione di scatto, compatibile col server photo3d (stessi campi dell'app iOS). */
data class Sessione(
    val id: String = UUID.randomUUID().toString().uppercase(),
    var nome: String,
    val creata: String = iso(Date()),
    var preset: String = "medium",
    var engine: String = "metashape",
    var tipo: String = OGGETTO,        // oggetto | drone: decide dove si va appena creata
    var useMasks: Boolean = true,
    var objectPointX: Double? = null,
    var objectPointY: Double? = null,
    var objectPhoto: String? = null,
    var foto: MutableList<String> = mutableListOf(),
    var stato: String = "capturing",   // capturing | captured | uploaded
    /** Quante foto ha la sessione SUL COMPUTER: serve a quelle adottate dal server, che qui non ne hanno. */
    var fotoSulServer: Int = 0,
) {
    /** Le foto da dire all'utente: quelle del telefono, o quelle del computer se la sessione viene da lì. */
    val quanteFoto: Int get() = maxOf(foto.size, fotoSulServer)

    fun prossimoNome(): String = "IMG_%04d.jpg".format(foto.size + 1)

    fun json(): JSONObject = JSONObject().apply {
        put("id", id); put("nome", nome); put("creata", creata)
        put("preset", preset); put("engine", engine); put("tipo", tipo)
        put("useMasks", useMasks)
        objectPointX?.let { put("objectPointX", it) }
        objectPointY?.let { put("objectPointY", it) }
        objectPhoto?.let { put("objectPhoto", it) }
        put("foto", JSONArray(foto)); put("stato", stato)
        if (fotoSulServer > 0) put("fotoSulServer", fotoSulServer)
    }

    companion object {
        const val OGGETTO = "oggetto"
        const val DRONE = "drone"

        /** L'ora in UTC, come dice la «Z» in fondo. Senza il fuso era l'ora LOCALE con la Z attaccata: il
         *  computer la leggeva due ore avanti, e la cartella della sessione prendeva un'ora mai esistita. */
        fun iso(d: Date): String =
            SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply { timeZone = java.util.TimeZone.getTimeZone("UTC") }.format(d)

        fun da(j: JSONObject): Sessione = Sessione(
            id = j.getString("id"),
            nome = j.getString("nome"),
            creata = j.optString("creata", iso(Date())),
            preset = j.optString("preset", "medium"),
            engine = j.optString("engine", "metashape"),
            tipo = j.optString("tipo", OGGETTO),   // le sessioni vecchie sono oggetti
            useMasks = j.optBoolean("useMasks", true),
            objectPointX = if (j.has("objectPointX")) j.getDouble("objectPointX") else null,
            objectPointY = if (j.has("objectPointY")) j.getDouble("objectPointY") else null,
            objectPhoto = j.optString("objectPhoto").ifEmpty { null },
            foto = MutableList(j.optJSONArray("foto")?.length() ?: 0) { i -> j.getJSONArray("foto").getString(i) },
            stato = j.optString("stato", "capturing"),
            fotoSulServer = j.optInt("fotoSulServer", 0),
        )
    }
}

/** Come si chiama, in parole, lo stato che manda il server. */
fun nomeStato(stato: String?): Int = when (stato) {
    "created" -> R.string.stato_creata
    "uploading" -> R.string.stato_invio
    "queued" -> R.string.stato_coda
    "processing" -> R.string.stato_elaborazione
    "done" -> R.string.stato_fatto
    "failed" -> R.string.stato_fallito
    else -> R.string.stato_sconosciuto
}

/** Lo stato della sessione visto dal server (GET /api/sessions/{id}). */
data class StatoServer(
    val status: String,
    val stage: String?,
    val progress: Double,
    val camerasAligned: Int?,
    val camerasTotal: Int?,
    val faces: Int?,
    val error: String?,
    val engine: String?,
) {
    companion object {
        /** Il testo di una chiave, o null: sia se manca, sia se è nullo, sia se è vuoto. */
        private fun testo(j: JSONObject, chiave: String): String? =
            if (j.isNull(chiave)) null else j.optString(chiave).ifEmpty { null }

        fun da(j: JSONObject): StatoServer {
            val stats = j.optJSONObject("stats")
            fun statInt(k: String): Int? =
                stats?.opt(k)?.let { v -> (v as? Number)?.toInt() }
            return StatoServer(
                // attenzione: optString su un valore JSON nullo torna la STRINGA "null", non il
                // ripiego. In campo l'app scriveva «Server: null» invece di dire com'era messa.
                status = testo(j, "status") ?: "created",
                stage = testo(j, "stage"),
                progress = j.optDouble("progress", 0.0),
                camerasAligned = statInt("camerasAligned"),
                camerasTotal = statInt("camerasTotal"),
                faces = statInt("faces"),
                // stessa trappola di status: senza questo, a elaborazione riuscita compariva
                // un «null» in rosso, come se ci fosse stato un errore
                error = testo(j, "error"),
                engine = testo(j, "engine"),
            )
        }
    }
}


/**
 * Una sessione come la elenca il server (`GET /api/sessions`): fatta da questo telefono, da un
 * iPhone o da un altro Android. Con «Sessioni sul computer» la si adotta anche qui — stato, modello,
 * GCP, condivisione — senza riavere le foto, che restano sul computer. È quel che su iPhone fa
 * «Sessioni sul Mac».
 */
data class SessioneServer(val id: String, val nome: String, val stato: String, val foto: Int,
                          val dispositivo: String?, val motore: String?, val preset: String?, val creata: String?) {
    /** Un volo o un oggetto? Lo dice il dispositivo che l'ha fatta: i droni si chiamano da soli. */
    val diDrone: Boolean get() = dispositivo?.let { d ->
        listOf("dji", "mini ", "mavic", "air 3", "anafi", "parrot", "drone").any { d.lowercase().contains(it) }
    } ?: false

    /** La sessione da tenere sul telefono: stesso id del server, nessuna foto qui, già «inviata». */
    fun adottata(): Sessione = Sessione(
        id = id, nome = nome, creata = creata ?: Sessione.iso(Date()), preset = preset ?: "medium",
        engine = motore ?: "metashape", tipo = if (diDrone) Sessione.DRONE else Sessione.OGGETTO,
        stato = "uploaded", fotoSulServer = foto)

    companion object {
        private fun testo(j: JSONObject, k: String): String? = if (j.isNull(k)) null else j.optString(k).ifEmpty { null }

        fun da(j: JSONObject): SessioneServer? {
            val id = testo(j, "id") ?: return null
            return SessioneServer(id, testo(j, "name") ?: id, testo(j, "status") ?: "created", j.optInt("photoCount", 0),
                                  testo(j, "device"), testo(j, "engine"), testo(j, "preset"), testo(j, "createdAt"))
        }

        /** Dalla risposta del server, solo quelle che il telefono non ha già (l'id non guarda le maiuscole). */
        fun nuove(risposta: JSONArray, locali: List<Sessione>): List<SessioneServer> {
            val gia = locali.map { it.id.uppercase() }.toSet()
            return (0 until risposta.length()).mapNotNull { i -> risposta.optJSONObject(i)?.let { da(it) } }
                .filter { it.id.uppercase() !in gia }
        }
    }
}
