// Port of ios/TremorKit/Tests/TremorKitTests/PhoneTestTests.swift.
package com.kineon.tremorkit

import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class PhoneTestTest {
    /** Emits fixed samples and ends, or, with `hang`, then waits until cancelled. */
    private class ArraySource(val recorded: List<MotionSample>, val hang: Boolean = false) : MotionSource {
        override fun samples() = flow {
            for (s in recorded) {
                emit(s)
                yield()
            }
            if (hang) awaitCancellation()
        }
    }

    /** Records the windows sent to the server and answers with a fixed result. */
    private class FakeServer(val answer: Result<ScoreResult>) {
        val sent = mutableListOf<MotionWindow>()
        fun score(w: MotionWindow): ScoreResult {
            sent.add(w)
            return answer.getOrThrow()
        }
    }

    private fun still(seconds: Double, from: Double = 0.0) =
        List((seconds * 50).toInt()) { MotionSample(from + it / 50.0, Vec3(0.0, 0.0, 1.0)) }

    private val ok = ScoreResult(ScoreStatus.OK, activity = Activity.RESTING, tremorScore = 40.0, bandLow = 35.0,
        bandHigh = 45.0, dominantHz = 6.0)

    @Test
    fun recordsThirtySecondsThenScoresOnce() = runTest {
        val server = FakeServer(Result.success(ok))
        val test = PhoneTest(SyntheticMotionSource(pace = 0.0)) { server.score(it) }
        test.run("p1")

        assertEquals(PhoneTest.Phase.Finished(ScoreDisplay.Score(40.0, 35.0, 45.0)), test.phase.value)
        assertEquals(1, server.sent.size)
        val w = server.sent.first()
        assertEquals(Source.PHONE, w.source)
        assertEquals("p1", w.patientId)
        assertTrue(abs(w.sampleRateHz - 50) < 0.01)
        assertEquals(1501, w.accel.size)  // 30 s at 50 Hz, both ends included
        assertEquals(PhoneTest.DURATION, test.elapsed.value, 0.0)
        assertEquals(0.0, test.remaining, 0.0)
    }

    @Test
    fun refusalUsesPhoneWording() = runTest {
        val server = FakeServer(Result.success(ScoreResult(ScoreStatus.INSUFFICIENT_DATA, reason = "no_motion_signal")))
        val test = PhoneTest(ArraySource(still(31.0))) { server.score(it) }
        test.run("p1")
        val expected = ScoreDisplay.reasonText("no_motion_signal", Source.PHONE)
        assertEquals(PhoneTest.Phase.Finished(ScoreDisplay.NotEnoughData(expected)), test.phase.value)
        assertTrue(expected.contains("phone"))
    }

    @Test
    fun sourceEndingEarlyScoresTheShortWindow() = runTest {
        val server = FakeServer(Result.success(ok))
        val test = PhoneTest(ArraySource(still(6.0))) { server.score(it) }
        test.run("p1")
        assertEquals(300, server.sent.first().accel.size)
        assertTrue(abs(test.elapsed.value - 299.0 / 50) < 0.01)
    }

    @Test
    fun sensorPauseRestartsTheRecording() = runTest {
        val server = FakeServer(Result.success(ok))
        val samples = still(5.0) + still(31.0, from = 10.0)  // 5 s pause after the first 5 s
        val test = PhoneTest(ArraySource(samples)) { server.score(it) }
        test.run("p1")
        assertEquals(1, test.restarts.value)
        assertEquals(1501, server.sent.first().accel.size)
    }

    @Test
    fun serverErrorIsAFailureNotARefusal() = runTest {
        val server = FakeServer(Result.failure(ApiException.Http(500, "")))
        val test = PhoneTest(ArraySource(still(31.0))) { server.score(it) }
        test.run("p1")
        assertTrue("expected Failed, got ${test.phase.value}", test.phase.value is PhoneTest.Phase.Failed)
    }

    @Test
    fun slowSensorIsAFailureAndNothingIsSent() = runTest {
        val server = FakeServer(Result.success(ok))
        val slow = List(31 * 30) { MotionSample(it / 30.0, Vec3(0.0, 0.0, 1.0)) }  // 30 Hz
        val test = PhoneTest(ArraySource(slow)) { server.score(it) }
        test.run("p1")
        assertTrue(test.phase.value is PhoneTest.Phase.Failed)
        assertTrue(server.sent.isEmpty())
    }

    @Test
    fun cancellingSendsNothing() = runTest {
        val server = FakeServer(Result.success(ok))
        val test = PhoneTest(ArraySource(still(3.0), hang = true)) { server.score(it) }
        val job = launch { test.run("p1") }
        test.elapsed.first { it >= 2 }
        assertEquals(PhoneTest.Phase.Recording, test.phase.value)
        job.cancel()
        job.join()
        assertEquals(PhoneTest.Phase.Ready, test.phase.value)
        assertTrue(server.sent.isEmpty())
    }
}
