package com.enzo.photo3d

import android.Manifest
import android.content.pm.PackageManager
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import java.util.concurrent.Executors

/** Quello che c'è dentro il QR del server: indirizzo, porta e (se attiva) parola d'ordine. */
data class ServerLetto(val host: String, val porta: Int, val token: String?)

object QRLettura {
    /** Accetta "http://172.16.13.84:8765", "172.16.13.84:8765", il solo indirizzo, oppure
     *  l'indirizzo pubblico di un tunnel "https://xyz.trycloudflare.com". La parola
     *  d'ordine viaggia come parametro `t`. */
    fun leggi(codice: String): ServerLetto? {
        var testo = codice.trim()
        if (testo.startsWith("https://", ignoreCase = true)) {
            val senzaSchema = testo.removePrefix("https://").removePrefix("HTTPS://")
            val token = parametro(senzaSchema)
            val host = senzaSchema.substringBefore("?").trimEnd('/')
            if (host.isEmpty()) return null
            return ServerLetto("https://$host", 443, token)
        }
        testo = testo.removePrefix("http://").removePrefix("HTTP://")
        val token = parametro(testo)
        val corpo = testo.substringBefore("?").trimEnd('/')
        val pezzi = corpo.split(":")
        val host = pezzi.firstOrNull().orEmpty()
        if (host.isEmpty()) return null
        val porta = pezzi.getOrNull(1)?.toIntOrNull() ?: 8765
        return ServerLetto(host, porta, token)
    }

    private fun parametro(testo: String): String? =
        testo.substringAfter("?", "").split("&")
            .firstOrNull { it.startsWith("t=") }
            ?.removePrefix("t=")
            ?.let { runCatching { java.net.URLDecoder.decode(it, "UTF-8") }.getOrDefault(it) }   // i QR vecchi portano %2D
            ?.takeIf { it.isNotBlank() }
}

/** Inquadra il QR mostrato dalla finestra del server: compila indirizzo e parola d'ordine. */
@Composable
fun ScansionaQR(chiudi: () -> Unit, letto: (ServerLetto) -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    var permesso by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
            == PackageManager.PERMISSION_GRANTED)
    }
    val chiedi = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.RequestPermission()) { permesso = it }
    LaunchedEffect(Unit) { if (!permesso) chiedi.launch(Manifest.permission.CAMERA) }
    var consegnato by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize()) {
        Text(stringResource(R.string.inquadra_qr_server), Modifier.padding(16.dp),
             style = MaterialTheme.typography.bodyMedium)
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (permesso) {
                AndroidView(factory = { ctx ->
                    val vista = PreviewView(ctx)
                    val futuro = ProcessCameraProvider.getInstance(ctx)
                    val esecutore = Executors.newSingleThreadExecutor()
                    val lettore = BarcodeScanning.getClient()
                    futuro.addListener({
                        val fornitore = futuro.get()
                        val anteprima = androidx.camera.core.Preview.Builder().build()
                        anteprima.surfaceProvider = vista.surfaceProvider
                        val analisi = ImageAnalysis.Builder()
                            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
                        analisi.setAnalyzer(esecutore) { immagine: ImageProxy ->
                            val grezza = immagine.image
                            if (grezza == null || consegnato) { immagine.close(); return@setAnalyzer }
                            val input = InputImage.fromMediaImage(
                                grezza, immagine.imageInfo.rotationDegrees)
                            lettore.process(input)
                                .addOnSuccessListener { codici ->
                                    val testo = codici.firstOrNull { it.format == Barcode.FORMAT_QR_CODE }
                                        ?.rawValue
                                    if (!consegnato && testo != null) {
                                        QRLettura.leggi(testo)?.let {
                                            consegnato = true
                                            fornitore.unbindAll()
                                            letto(it)
                                        }
                                    }
                                }
                                .addOnCompleteListener { immagine.close() }
                        }
                        fornitore.unbindAll()
                        fornitore.bindToLifecycle(lifecycle, CameraSelector.DEFAULT_BACK_CAMERA,
                                                  anteprima, analisi)
                    }, ContextCompat.getMainExecutor(ctx))
                    vista
                }, modifier = Modifier.fillMaxSize())
            } else {
                Text(stringResource(R.string.serve_permesso),
                     Modifier.align(Alignment.Center), style = MaterialTheme.typography.bodyMedium)
            }
        }
        TextButton(onClick = chiudi, modifier = Modifier.align(Alignment.CenterHorizontally).padding(12.dp)) {
            Text(stringResource(R.string.annulla))
        }
    }
}
