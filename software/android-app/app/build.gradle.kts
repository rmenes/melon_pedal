import java.util.Properties

// TONE3000 publishable client id: TONE3000_CLIENT_ID in local.properties (not in git), a Gradle property or
// the environment (GitHub Actions secret). Empty = the TONE3000 screen says it isn't set up.
val localProps = Properties().apply {
    rootProject.file("local.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) }
}
val tone3000ClientId: String = (localProps.getProperty("TONE3000_CLIENT_ID")
    ?: providers.gradleProperty("TONE3000_CLIENT_ID").orNull
    ?: System.getenv("TONE3000_CLIENT_ID") ?: "").trim()

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.melonaudio.pedal"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.melonaudio.pedal"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "0.6"
        buildConfigField("String", "TONE3000_CLIENT_ID", "\"" + tone3000ClientId.replace("\"", "") + "\"")
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui-tooling-preview")
    debugImplementation("androidx.compose.ui:ui-tooling")
}
