// Shared code for the Android app, the Kotlin twin of ios/TremorKit. Plain JVM so the tests run anywhere.
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("org.jetbrains.kotlin.jvm")
    id("org.jetbrains.kotlin.plugin.serialization")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    api("org.jetbrains.kotlinx:kotlinx-serialization-json:1.9.0")
    api("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.10.2")
    api("com.squareup.okhttp3:okhttp:4.12.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.10.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}

tasks.test {
    // ContractTest reads the same file the Swift ContractTests and the dashboard use.
    systemProperty("kineon.contract", rootProject.file("../contracts/openapi.json").absolutePath)
    // LiveBackendTest only runs when this is set, e.g. KINEON_LIVE_URL=http://localhost:8000 ./gradlew :core:test
    System.getenv("KINEON_LIVE_URL")?.let { systemProperty("kineon.liveUrl", it) }
}
