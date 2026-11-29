// Collects motion samples into fixed-length windows for the backend scorer. Twin of WindowBuffer.swift.
// The sample rate sent is measured from the timestamps, not the requested rate, because Android sensors
// often deliver slower (or faster) than asked. A gap in the stream drops the partial window rather than stitching across it.
package com.kineon.tremorkit

import java.time.Instant

/** `t` is seconds on a monotonic clock (SensorEvent.timestamp / 1e9, time since boot). Accel in g. */
data class MotionSample(val t: Double, val accel: Vec3, val gyro: Vec3? = null)

class WindowBuffer(
    val patientId: String,
    val seconds: Double = DEFAULT_SECONDS,
    val source: Source = Source.WATCH,
) {
    companion object {
        const val DEFAULT_SECONDS = 10.0
        /** The longest pause between samples before the partial window is thrown away. */
        const val MAX_GAP = 0.5
    }

    private val samples = ArrayList<MotionSample>(600)
    private var startedAt: Instant? = null

    val count: Int get() = samples.size

    /** Seconds of signal collected so far in the current window. */
    val elapsed: Double get() = if (samples.isEmpty()) 0.0 else samples.last().t - samples.first().t

    /**
     * Adds a sample. Returns a finished window once `seconds` of signal have been collected.
     * `now` is the wall-clock time of this sample, used for `started_at`.
     */
    fun append(s: MotionSample, now: Instant = Instant.now(), heartRateBpm: Double? = null): MotionWindow? {
        val last = samples.lastOrNull()
        if (last != null && (s.t - last.t > MAX_GAP || s.t <= last.t)) reset()
        if (samples.isEmpty()) startedAt = now
        samples.add(s)
        if (elapsed < seconds) return null
        val w = makeWindow(heartRateBpm)
        reset()
        return w
    }

    /** Returns whatever has been collected, even if shorter than `seconds`, and clears the buffer. Null if fewer than two samples. */
    fun flush(heartRateBpm: Double? = null): MotionWindow? {
        val w = makeWindow(heartRateBpm)
        reset()
        return w
    }

    fun reset() {
        samples.clear()
        startedAt = null
    }

    private fun makeWindow(heartRateBpm: Double?): MotionWindow? {
        val start = startedAt ?: return null
        if (samples.size < 2 || elapsed <= 0) return null
        val rate = (samples.size - 1) / elapsed
        val gyro = if (samples.all { it.gyro != null }) samples.map { it.gyro!! } else null
        return MotionWindow(
            patientId = patientId, startedAt = start, sampleRateHz = rate,
            accel = samples.map { it.accel }, gyro = gyro, heartRateBpm = heartRateBpm, source = source,
        )
    }
}

/**
 * Turns hours of recorded data into a manageable number of windows: one 10-second window at most every
 * `every` seconds, skipping times already covered by a live session. Twin of WindowSampler.swift, kept for
 * the planned Wear OS all-day recorder.
 */
class WindowSampler(patientId: String, val every: Double = DEFAULT_EVERY) {
    companion object {
        /** shortcut: one window a minute is about 1,400 a day, enough to see dose cycles without flooding the phone. */
        const val DEFAULT_EVERY = 60.0
    }

    private val buffer = WindowBuffer(patientId, source = Source.WATCH)
    private var nextStart: Instant = Instant.MIN

    /** `date` is the sample's wall-clock time. `skip` marks samples inside a live session, which were already scored. */
    fun append(s: MotionSample, date: Instant, skip: Boolean = false): MotionWindow? {
        if (skip || date.isBefore(nextStart)) {
            if (buffer.count > 0) buffer.reset()
            return null
        }
        val w = buffer.append(s, date) ?: return null
        nextStart = w.startedAt.plusMillis((every * 1000).toLong())
        return w
    }
}
