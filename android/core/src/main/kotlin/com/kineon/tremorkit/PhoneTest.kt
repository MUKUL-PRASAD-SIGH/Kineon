// The 30-second phone tremor test: record one window from a motion source, then score it once.
// Twin of PhoneTest.swift. Sensor-agnostic so it runs under `./gradlew :core:test`; the SensorManager source
// lives in the app.
package com.kineon.tremorkit

import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.transformWhile
import kotlin.coroutines.cancellation.CancellationException
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** A stream of motion samples. Cancelling the collector must stop the sensor. */
fun interface MotionSource {
    fun samples(): Flow<MotionSample>
}

class PhoneTest(
    private val source: MotionSource,
    private val score: suspend (MotionWindow) -> ScoreResult,
) {
    companion object {
        const val DURATION = 30.0
        /**
         * shortcut: below this measured rate the recording is not sent. The scorer accepts 25 Hz, but the plan asks for
         * 45 Hz on Android because budget phones deliver unsteady rates. Check on real phones and log the rate per device.
         */
        const val MIN_SAMPLE_RATE_HZ = 45.0
    }

    sealed interface Phase {
        data object Ready : Phase
        data object Recording : Phase
        data object Scoring : Phase
        data class Finished(val display: ScoreDisplay) : Phase
        /** The test could not produce a result, e.g. the server was unreachable. Not a refusal by the scorer. */
        data class Failed(val message: String) : Phase
    }

    private val _phase = MutableStateFlow<Phase>(Phase.Ready)
    val phase: StateFlow<Phase> = _phase.asStateFlow()

    /** Seconds of signal recorded so far. Updated about ten times a second. */
    private val _elapsed = MutableStateFlow(0.0)
    val elapsed: StateFlow<Double> = _elapsed.asStateFlow()

    /** How many times a sensor pause threw away the recording and started it again. */
    private val _restarts = MutableStateFlow(0)
    val restarts: StateFlow<Int> = _restarts.asStateFlow()

    val remaining: Double get() = max(0.0, DURATION - _elapsed.value)

    /** Records and scores one test. Cancel the calling coroutine to abandon it; nothing is sent and the phase returns to Ready. */
    suspend fun run(patientId: String) {
        val buffer = WindowBuffer(patientId, DURATION, Source.PHONE)
        var window: MotionWindow? = null
        _phase.value = Phase.Recording
        _elapsed.value = 0.0
        _restarts.value = 0

        try {
            source.samples().transformWhile<MotionSample, Unit> { s ->
                val before = buffer.count
                val w = buffer.append(s)
                if (w != null) {
                    window = w
                } else {
                    // WindowBuffer starts again from this sample after a gap.
                    if (before > 1 && buffer.count == 1) _restarts.value += 1
                    if (abs(buffer.elapsed - _elapsed.value) >= 0.1 || buffer.count == 1) _elapsed.value = buffer.elapsed
                }
                window == null
            }.collect()
        } catch (e: CancellationException) {
            _phase.value = Phase.Ready
            throw e
        } catch (e: Exception) {
            _phase.value = Phase.Failed("The motion sensor stopped: ${e.message ?: e.javaClass.simpleName}")
            return
        }

        // The source ended before 30 seconds: score what there is. The server refuses it if it is too short.
        val w = window ?: buffer.flush()
        if (w == null) {
            _phase.value = Phase.Failed("The motion sensor sent no readings.")
            return
        }
        _elapsed.value = min(DURATION, (w.accel.size - 1) / w.sampleRateHz)
        if (w.sampleRateHz < MIN_SAMPLE_RATE_HZ) {
            _phase.value = Phase.Failed(
                "This phone's motion sensor sent only ${w.sampleRateHz.toInt()} readings a second. " +
                    "Kineon needs at least ${MIN_SAMPLE_RATE_HZ.toInt()}."
            )
            return
        }
        _phase.value = Phase.Scoring
        try {
            val r = score(w)
            _phase.value = Phase.Finished(ScoreDisplay.of(r, Source.PHONE))
        } catch (e: CancellationException) {
            _phase.value = Phase.Ready
            throw e
        } catch (e: Exception) {
            _phase.value = Phase.Failed("Could not reach the server: ${e.message ?: e.javaClass.simpleName}")
        }
    }

    fun reset() {
        _phase.value = Phase.Ready
        _elapsed.value = 0.0
        _restarts.value = 0
    }
}

/**
 * Plays a synthetic signal at real-time pace, for emulators, whose accelerometer reads a fixed value.
 * Anything recorded from it must be labelled "Simulated signal" on screen.
 */
class SyntheticMotionSource(
    private val tremorHz: Double? = 6.0,
    private val tremorAmp: Double = 0.1,
    /** Seconds between emitted batches. Zero plays the whole signal at once, for tests. */
    private val pace: Double = 0.1,
) : MotionSource {
    override fun samples(): Flow<MotionSample> = flow {
        val accel = SyntheticSignal.samples(PhoneTest.DURATION + 1, tremorHz, tremorAmp)
        val rate = SyntheticSignal.SAMPLE_RATE
        val batch = max(1, (pace * rate).toInt())
        for ((i, a) in accel.withIndex()) {
            emit(MotionSample(i / rate, a))
            if (pace > 0 && i % batch == batch - 1) delay((pace * 1000).toLong())
        }
    }
}
