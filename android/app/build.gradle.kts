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

android {
    namespace = "com.enzo.photo3d"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.enzo.photo3d"
        minSdk = 26
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"
        buildConfigField("String", "DATA_BUILD", "\"${dataBuild()}\"")
        buildConfigField("Boolean", "DRONE", "${chiaveDji.isNotEmpty()}")
        manifestPlaceholders["djiApiKey"] = chiaveDji
        ndk { abiFilters += listOf("arm64-v8a") }   // il pacchetto DJI è nativo
        multiDexEnabled = true
    }

    buildTypes {
        getByName("release") { isMinifyEnabled = false }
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
}
