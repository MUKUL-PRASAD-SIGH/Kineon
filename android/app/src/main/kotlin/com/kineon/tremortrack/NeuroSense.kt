package com.kineon.tremortrack

import com.kineon.tremorkit.MotionWindow
import com.kineon.tremorkit.ScoreResult
import com.kineon.tremorkit.TremorJson
import com.kineon.tremorkit.Vec3
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.io.IOException

internal object NeuroSense {
    @Serializable
    private data class NativeWindow(
        @SerialName("sample_rate_hz") val sampleRateHz: Double,
        val accel: List<Vec3>,
    )

    private val available by lazy {
        try {
            System.loadLibrary("kineon_neurosense")
            true
        } catch (_: UnsatisfiedLinkError) {
            false
        }
    }

    suspend fun score(window: MotionWindow): ScoreResult = withContext(Dispatchers.Default) {
        if (!available) throw IOException("The on-device scorer could not be loaded.")
        val request = TremorJson.encodeToString(NativeWindow(window.sampleRateHz, window.accel))
        val response = scoreJson(request.encodeToByteArray())
            ?: throw IOException("The on-device scorer could not read this window.")
        TremorJson.decodeFromString<ScoreResult>(response.decodeToString())
    }

    private external fun scoreJson(input: ByteArray): ByteArray?
}
