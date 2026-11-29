// Kineon (TremorTrack+) for Android: a Kotlin port of the iPhone app in ios/, built against contracts/openapi.json.
//   :core  plain Kotlin/JVM (like ios/TremorKit): contract models, API client, window buffering, phone test.
//          Its tests run with `./gradlew :core:test`, no emulator or device needed.
//   :app   the Jetpack Compose phone app.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "Kineon"
include(":core", ":app")
