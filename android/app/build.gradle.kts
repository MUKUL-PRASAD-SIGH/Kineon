// The Kineon Android phone app (Jetpack Compose), the Android twin of ios/TremorTrack.
// AGP 9 compiles Kotlin itself, so there is no separate kotlin-android plugin here.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

val onDeviceDemo = providers.gradleProperty("kineonOnDeviceDemo").map(String::toBoolean).orElse(false).get()
val nativeOutput = layout.buildDirectory.dir("generated/neurosense")

android {
    namespace = "com.kineon.tremortrack"
    compileSdk = 36

    defaultConfig {
        applicationId = if (onDeviceDemo) "com.kineon.tremortrack.patientdemo" else "com.kineon.tremortrack"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("boolean", "ON_DEVICE_DEMO", onDeviceDemo.toString())
        manifestPlaceholders["kineonAppLabel"] = if (onDeviceDemo) "Kineon Patient Demo" else "@string/app_name"
        manifestPlaceholders["kineonCleartext"] = (!onDeviceDemo).toString()
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        if (onDeviceDemo) {
            ndk.abiFilters.add("arm64-v8a")
        }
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

    buildFeatures {
        compose = true
        buildConfig = true
    }

    if (onDeviceDemo) sourceSets["main"].jniLibs.directories.add(nativeOutput.get().asFile.absolutePath)
}

if (onDeviceDemo) {
    val nativeCore = rootProject.file("../core/neurosense")
    val bridge = project.file("src/main/cpp/neurosense_jni.c")
    val buildScript = rootProject.file("build-neurosense.sh")
    val compileNeuroSense = tasks.register<Exec>("compileNeuroSense") {
        inputs.files(buildScript, bridge, nativeCore.resolve("Cargo.toml"), nativeCore.resolve("Cargo.lock"))
        inputs.dir(nativeCore.resolve("src"))
        inputs.dir(nativeCore.resolve("include"))
        outputs.dir(nativeOutput)
        commandLine("bash", buildScript, nativeOutput.get().asFile, layout.buildDirectory.dir("rust").get().asFile)
    }
    tasks.configureEach {
        if (name == "mergeDebugJniLibFolders" || name == "mergeReleaseJniLibFolders") dependsOn(compileNeuroSense)
    }
}

dependencies {
    implementation(project(":core"))

    implementation(platform("androidx.compose:compose-bom:2025.08.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material:material-icons-extended:1.7.8")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.core:core-ktx:1.16.0")

    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.7.0")
}
