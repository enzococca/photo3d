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
) {
    fun prossimoNome(): String = "IMG_%04d.jpg".format(foto.size + 1)

    fun json(): JSONObject = JSONObject().apply {
        put("id", id); put("nome", nome); put("creata", creata)
        put("preset", preset); put("engine", engine); put("tipo", tipo)
        put("useMasks", useMasks)
        objectPointX?.let { put("objectPointX", it) }
        objectPointY?.let { put("objectPointY", it) }
        objectPhoto?.let { put("objectPhoto", it) }
        put("foto", JSONArray(foto)); put("stato", stato)
    }

    companion object {
        const val OGGETTO = "oggetto"
        const val DRONE = "drone"

        fun iso(d: Date): String =
            SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).format(d)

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
        )
    }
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
        fun da(j: JSONObject): StatoServer {
            val stats = j.optJSONObject("stats")
            fun statInt(k: String): Int? =
                stats?.opt(k)?.let { v -> (v as? Number)?.toInt() }
            return StatoServer(
                status = j.optString("status", "?"),
                stage = j.optString("stage").ifEmpty { null },
                progress = j.optDouble("progress", 0.0),
                camerasAligned = statInt("camerasAligned"),
                camerasTotal = statInt("camerasTotal"),
                faces = statInt("faces"),
                error = j.optString("error").ifEmpty { null },
                engine = j.optString("engine").ifEmpty { null },
            )
        }
    }
}
