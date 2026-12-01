// Live tremor from the phone accelerometer: a scrolling waveform, frequency and intensity once a second, and every
// 10 seconds of signal posted to the server as a phone window, so live readings join the history. Twin of LiveTremor.swift.
// On an emulator a synthetic signal is used and labelled as such.
package com.kineon.tremortrack

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.kineon.tremorkit.MotionSample
import com.kineon.tremorkit.MotionSource
import com.kineon.tremorkit.MotionWindow
import com.kineon.tremorkit.ScoreResult
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.Vec3
import com.kineon.tremorkit.WindowBuffer
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.launch
import java.time.Duration
import java.time.Instant
import java.util.UUID
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

class LiveTremor(
    private val source: () -> MotionSource,
    val simulated: Boolean,
    private val scope: CoroutineScope,
    private val onCompletedWindow: () -> Unit,
) {
    companion object {
        const val RATE = 50.0
        const val TRACE_SECONDS = 10.0
        /** Recording stops on its own after this long, to bound memory and battery. */
        const val MAX_SECONDS = 15.0 * 60
        /**
         * Below this RMS (milli-g) the hand is effectively still and no frequency is shown.
         * shortcut: chosen from typical phone sensor noise (1–3 mg); not tuned on patients.
         */
        const val STILL_MG = 4.0

        /** The strongest frequency between 2.5 and 12.5 Hz, by a direct Fourier sum at 0.25 Hz steps. */
        fun dominantFrequency(x: List<Double>, rate: Double): Double? {
            var bestF: Double? = null
            var bestP = 0.0
            var f = 2.5
            while (f <= 12.5 + 1e-9) {
                var re = 0.0
                var im = 0.0
                val w = 2 * PI * f / rate
                for ((i, v) in x.withIndex()) {
                    re += v * cos(w * i); im += v * sin(w * i)
                }
                val p = re * re + im * im
                if (p > bestP) { bestP = p; bestF = f }
                f += 0.25
            }
            return bestF
        }
    }

    enum class State { IDLE, RUNNING, STOPPED }

    data class WindowScore(
        val at: Instant,
        val result: ScoreResult?,
        /** Saved on the phone because the server couldn't be reached; it uploads later. */
        val queued: Boolean,
        val id: String = UUID.randomUUID().toString(),
    )

    data class Session(
        val start: Instant,
        val end: Instant? = null,
        val scores: List<WindowScore> = emptyList(),
        /** High-passed acceleration magnitude in milli-g at 50 Hz. Filled when the recording stops. */
        val signal: List<Double> = emptyList(),
        val frequencies: List<Double> = emptyList(),
        val intensities: List<Double> = emptyList(),
    ) {
        val duration: Duration get() = Duration.between(start, end ?: Instant.now())
        val medianFrequency: Double? get() = frequencies.median()
        val medianIntensity: Double? get() = intensities.median()
    }

    var state by mutableStateOf(State.IDLE); private set
    /** The last 10 seconds of signal, milli-g, for the waveform. */
    var trace by mutableStateOf<List<Double>>(emptyList()); private set
    var frequencyHz by mutableStateOf<Double?>(null); private set
    var intensityMg by mutableStateOf<Double?>(null); private set
    var session by mutableStateOf<Session?>(null); private set

    /** Posts a finished window. Returns the score (null if refused by the server or queued) and whether it was queued. */
    var onWindow: (suspend (MotionWindow) -> Pair<ScoreResult?, Boolean>)? = null

    private var job: Job? = null
    private var filter = HighPass()
    private val recent = ArrayDeque<Double>()
    private var signal = ArrayList<Double>()
    private var frequencies = ArrayList<Double>()
    private var intensities = ArrayList<Double>()
    private var buffer: WindowBuffer? = null
    private var count = 0

    fun start(patientId: String) {
        if (state == State.RUNNING) return
        filter = HighPass(); recent.clear(); signal = ArrayList(); frequencies = ArrayList(); intensities = ArrayList(); count = 0
        trace = emptyList(); frequencyHz = null; intensityMg = null
        buffer = WindowBuffer(patientId, WindowBuffer.DEFAULT_SECONDS, Source.PHONE)
        session = Session(start = Instant.now())
        state = State.RUNNING
        val src = source()
        job = scope.launch {
            try {
                src.samples().collect { consume(it) }
            } catch (_: CancellationException) {
            } catch (_: Exception) {
            } finally {
                finish()
            }
        }
    }

    fun stop() { job?.cancel() }

    /** The recording so far, including its signal, for export. */
    fun snapshot(): Session? {
        val s = session ?: return null
        return if (state == State.RUNNING) s.copy(signal = signal.toList(), frequencies = frequencies.toList(),
            intensities = intensities.toList()) else s
    }

    private fun consume(s: MotionSample) {
        val a = s.accel
        val v = filter.next(sqrt(a.x * a.x + a.y * a.y + a.z * a.z)) * 1000
        signal.add(v)
        recent.addLast(v)
        val keep = (TRACE_SECONDS * RATE).toInt()
        while (recent.size > keep) recent.removeFirst()
        count++
        if (count % 4 == 0) trace = recent.toList()               // about 12 updates a second
        if (count % RATE.toInt() == 0) updateMetrics()           // once a second
        buffer?.append(s, Instant.now())?.let { window ->
            onCompletedWindow()
            send(window)
        }
        if (count / RATE >= MAX_SECONDS) job?.cancel()
    }

    private fun updateMetrics() {
        val n = 256
        if (recent.size < n) return
        val x = recent.toList().takeLast(n)
        val mean = x.average()
        val rms = sqrt(x.sumOf { (it - mean) * (it - mean) } / n)
        intensityMg = rms
        if (rms < STILL_MG) { frequencyHz = null; return }
        val f = dominantFrequency(x.map { it - mean }, RATE)
        frequencyHz = f
        intensities.add(rms)
        if (f != null) frequencies.add(f)
    }

    private fun send(w: MotionWindow) {
        val post = onWindow ?: return
        scope.launch {
            val (r, queued) = post(w)
            session = session?.let { it.copy(scores = it.scores + WindowScore(w.startedAt, r, queued)) }
        }
    }

    private fun finish() {
        // A last partial window is sent only if it's long enough for the scorer (5 s).
        buffer?.let { b -> if (b.elapsed >= 5) b.flush()?.let { send(it) } }
        buffer = null
        session = session?.copy(end = Instant.now(), signal = signal.toList(), frequencies = frequencies.toList(),
            intensities = intensities.toList())
        state = State.STOPPED
    }
}

/** A one-pole high-pass at about 1 Hz: removes gravity and slow arm movement, keeps tremor (3–12 Hz). */
class HighPass {
    private val alpha = 0.888
    private var lastX: Double? = null
    private var lastY = 0.0

    fun next(x: Double): Double {
        val px = lastX
        lastX = x
        if (px == null) return 0.0
        lastY = alpha * (lastY + x - px)
        return lastY
    }
}

/** A continuous synthetic tremor for emulators: about 5 Hz, waxing and waning, with sensor noise. */
class LiveSyntheticSource : MotionSource {
    override fun samples(): Flow<MotionSample> = flow {
        var i = 0
        while (true) {
            repeat(5) {
                val t = i / LiveTremor.RATE
                val amp = 0.035 + 0.025 * sin(2 * PI * t / 9)
                val wobble = amp * sin(2 * PI * 5.2 * t)
                val noise = Random.nextDouble(-0.003, 0.003)
                emit(MotionSample(t, Vec3(wobble * 0.6 + noise, wobble * 0.3, 1 + wobble * 0.7 + noise)))
                i++
            }
            delay(100)
        }
    }
}

fun List<Double>.median(): Double? {
    if (isEmpty()) return null
    val s = sorted()
    return if (size % 2 == 1) s[size / 2] else (s[size / 2 - 1] + s[size / 2]) / 2
}
