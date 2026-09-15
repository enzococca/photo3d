package com.enzo.photo3d

/** Il tipo di prodotto che l'SDK DJI riporta per il drone collegato (nome dell'enum ProductType).
 *  «UNRECOGNIZED» è il valore di partenza: l'SDK vede il telecomando ma non ha ancora identificato
 *  un drone (spento, o telecomando mai associato); «UNKNOWN» e «NOT_SUPPORTED_n» non sono droni
 *  pilotabili. Solo un tipo vero permette di dire «Collegato» e di abilitare i comandi di volo. */
fun droneRiconosciuto(tipo: String?): Boolean {
    val t = tipo?.trim()?.uppercase() ?: return false
    return t.isNotEmpty() && t != "UNRECOGNIZED" && t != "UNKNOWN" && !t.startsWith("NOT_SUPPORTED")
}
