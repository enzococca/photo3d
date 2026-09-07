import java.text.SimpleDateFormat
import java.util.Properties
import java.util.Date
import java.util.Locale

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

fun dataBuild(): String = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.ITALY).format(Date())

/** La chiave DJI sta in local.properties (fuori da git): senza, l'app funziona lo stesso
 *  e la parte drone resta spenta. */
val chiaveDji: String = Properties().apply {
    val file = rootProject.file("local.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}.getProperty("djiAppKey", "")

/** La cartella fuori da git dove stanno chiave di firma e password. */
val casaPhoto3d = File(System.getProperty("user.home"), ".photo3d")

/**
 * La chiave con cui si firma l'APK. Deve essere SEMPRE la stessa: Android rifiuta di
 * aggiornare un'app installata se la firma cambia, e l'aggiornamento automatico morirebbe
 * lì. Sulla CI arriva dai Secrets, su questo Mac da ~/.photo3d.
 */
val archivioChiavi: File? = (System.getenv("ANDROID_KEYSTORE_FILE")?.let { File(it) }
    ?: File(casaPhoto3d, "photo3d-release.jks")).takeIf { it.exists() }
val passwordChiavi: String? = System.getenv("ANDROID_KEYSTORE_PASSWORD")
    ?: File(casaPhoto3d, "keystore-password.txt").takeIf { it.exists() }?.readText()?.trim()
val aliasChiave: String = System.getenv("ANDROID_KEY_ALIAS") ?: "photo3d"

/**
 * La versione dell'app viene dal tag che si sta compilando (v1.5.0 -> 1.5.0), così l'app
 * sa confrontarsi con l'ultima Release e dire se è vecchia. Fuori dai tag si usa l'ultimo
 * tag raggiunto dal commit; senza nemmeno quello resta 0.0.0, cioè "sempre da aggiornare".
 */
val versioneApp: String = (System.getenv("PHOTO3D_VERSION")?.takeIf { it.isNotBlank() }
    ?: runCatching {
        val processo = ProcessBuilder("git", "describe", "--tags", "--abbrev=0")
            .directory(rootProject.projectDir).redirectErrorStream(true).start()
        processo.inputStream.bufferedReader().readText().trim().takeIf { processo.waitFor() == 0 }
    }.getOrNull().orEmpty()).removePrefix("v").ifBlank { "0.0.0" }

/** Il numero che Android confronta per decidere se è un aggiornamento: 1.4.0 -> 10400. */
fun codiceVersione(v: String): Int {
    val pezzi = v.split(".", "-").mapNotNull { it.toIntOrNull() }
    val (maggiore, minore, correzione) = listOf(0, 1, 2).map { pezzi.getOrElse(it) { 0 } }
    return maggiore * 10000 + minore * 100 + correzione
}

android {
    namespace = "com.enzo.photo3d"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.enzo.photo3d"
        minSdk = 26
        targetSdk = 37
        versionCode = codiceVersione(versioneApp)
        versionName = versioneApp
        buildConfigField("String", "DATA_BUILD", "\"${dataBuild()}\"")
        buildConfigField("Boolean", "DRONE", "${chiaveDji.isNotEmpty()}")
        manifestPlaceholders["djiApiKey"] = chiaveDji
        ndk { abiFilters += listOf("arm64-v8a") }   // il pacchetto DJI è nativo
        multiDexEnabled = true
    }

    signingConfigs {
        create("rilascio") {
            if (archivioChiavi != null && passwordChiavi != null) {
                storeFile = archivioChiavi
                storePassword = passwordChiavi
                keyAlias = aliasChiave
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD") ?: passwordChiavi
            }
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            // senza chiave l'APK esce non firmato: meglio accorgersene compilando che
            // scoprirlo sul telefono
            signingConfig = if (archivioChiavi != null) signingConfigs.getByName("rilascio") else null
        }
    }

    buildFeatures { compose = true; buildConfig = true }
    packaging {
        resources {
            excludes += setOf("META-INF/rxjava.properties", "META-INF/proguard/*",
                              "META-INF/INDEX.LIST", "META-INF/DEPENDENCIES")
            pickFirsts += setOf("**/libc++_shared.so", "**/libdjivideo.so", "**/libSDKRelativeJNI.so",
                                "**/libFlyForbid.so", "**/libduml_vision_bokeh.so", "**/libyuv2.so",
                                "**/libGroudStation.so", "**/libFRCorkscrew.so", "**/libUpgradeVerify.so",
                                "**/libFR.so", "**/libDJIFlySafeCore.so", "**/libdjifs_jni.so",
                                "**/libsfjni.so", "**/libDJICommonJNI.so", "**/libDJICSDKCommon.so",
                                "**/libDJIUpgradeCore.so", "**/libDJIUpgradeJNI.so")
        }
        // DJI e Parrot (GroundSDK) portano entrambi la libc++ condivisa: se ne tiene una sola
        jniLibs { pickFirsts += setOf("**/libc++_shared.so") }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlin { jvmToolchain(21) }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material3)
    implementation(libs.compose.material.icons)
    implementation(libs.camera.core)
    implementation(libs.camera.camera2)
    implementation(libs.camera.lifecycle)
    implementation(libs.camera.view)
    implementation(libs.mlkit.barcode)
    // Pilotaggio DJI (solo Android): l'SDK è enorme, entra solo se serve
    implementation(libs.dji.aircraft)
    compileOnly(libs.dji.aircraft.provided)
    runtimeOnly(libs.dji.network)
    implementation(libs.osmdroid)   // mappa OpenStreetMap: nessuna chiave da registrare
    // Parrot: il pilotaggio di Anafi, Anafi USA e Anafi Ai (piano di volo MAVLink caricato dall'app)
    implementation(libs.parrot.groundsdk)
    runtimeOnly(libs.parrot.arsdkengine)
    // prove sulla logica pura del piano di volo (griglia, KMZ, import, tratte): girano sul Mac
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20220924")   // org.json vero: quello di android.jar è vuoto
}
