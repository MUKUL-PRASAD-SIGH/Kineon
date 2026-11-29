// Synthetic accelerometer windows in g, a Kotlin port of backend/tests/synth.py (via SyntheticSignal.swift).
// For emulators (whose accelerometer reads a fixed value) and tests only. Anything built from it must be
// labelled "Simulated signal" on screen so it can never pass as a real recording in a demo.
package com.kineon.tremorkit

import java.time.Instant
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.sin
import kotlin.math.sqrt

object SyntheticSignal {
    const val SAMPLE_RATE = 50.0

    /** Same parameters as `synth.window`: a tremor sine, a 1.8 Hz walking sway, Gaussian noise, gravity on z. */
    fun samples(
        seconds: Double = 10.0, tremorHz: Double? = null, tremorAmp: Double = 0.0,
        noise: Double = 0.005, walkAmp: Double = 0.0, seed: Long = 0,
    ): List<Vec3> {
        val rng = SplitMix64(seed.toULong())
        val n = (seconds * SAMPLE_RATE).toInt()
        return List(n) { i ->
            val t = i / SAMPLE_RATE
            var x = rng.gaussian(noise)
            var y = rng.gaussian(noise)
            var z = 1.0 + rng.gaussian(noise)
            if (tremorHz != null) {
                val s = tremorAmp * sin(2 * PI * tremorHz * t)
                x += s; y += 0.6 * s; z += 0.4 * s
            }
            if (walkAmp > 0) {
                val s = walkAmp * sin(2 * PI * 1.8 * t)
                x += 0.5 * s; y += 0.3 * s; z += s
            }
            Vec3(x, y, z)
        }
    }

    /** Gait, as `synth.walking`: a 1.8 Hz fundamental plus harmonics inside the 3–12 Hz band. The scorer should withhold it. */
    fun walking(seconds: Double = 10.0, hz: Double = 1.8, amp: Double = 0.4, seed: Long = 0): List<Vec3> {
        val rng = SplitMix64(seed.toULong())
        return List((seconds * SAMPLE_RATE).toInt()) { i ->
            val t = i / SAMPLE_RATE
            var s = 0.0
            for ((k, w) in listOf(1.0 to 1.0, 2.0 to 0.5, 3.0 to 0.3)) s += amp * w * sin(2 * PI * k * hz * t)
            Vec3(0.5 * s + rng.gaussian(0.01), 0.3 * s + rng.gaussian(0.01), 1 + s + rng.gaussian(0.01))
        }
    }

    fun window(
        patientId: String, startedAt: Instant = Instant.now(), source: Source = Source.WATCH,
        seconds: Double = 10.0, tremorHz: Double? = null, tremorAmp: Double = 0.0, walkAmp: Double = 0.0, seed: Long = 0,
    ) = MotionWindow(
        patientId = patientId, startedAt = startedAt, sampleRateHz = SAMPLE_RATE,
        accel = samples(seconds, tremorHz, tremorAmp, walkAmp = walkAmp, seed = seed), source = source,
    )
}

/** Small seeded generator so synthetic windows repeat exactly (same sequence as the Swift version). */
internal class SplitMix64(seed: ULong) {
    private var state: ULong = seed + 0x9E3779B97F4A7C15uL

    fun next(): ULong {
        state += 0x9E3779B97F4A7C15uL
        var z = state
        z = (z xor (z shr 30)) * 0xBF58476D1CE4E5B9uL
        z = (z xor (z shr 27)) * 0x94D049BB133111EBuL
        return z xor (z shr 31)
    }

    fun uniform(): Double = (next() shr 11).toDouble() / (1uL shl 53).toDouble()

    /** Box-Muller. */
    fun gaussian(sd: Double): Double {
        val u1 = max(uniform(), Double.MIN_VALUE)
        val u2 = uniform()
        return sd * sqrt(-2 * ln(u1)) * cos(2 * PI * u2)
    }
}
