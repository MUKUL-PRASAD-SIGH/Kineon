// End-to-end against a running backend, like LiveBackendTests.swift. Skipped unless KINEON_LIVE_URL is set, e.g.
//   (cd backend && KINEON_DB=/tmp/live.sqlite3 uv run uvicorn app.main:app --port 8000) &
//   cd android && KINEON_LIVE_URL=http://localhost:8000 ./gradlew :core:test
// Use a throwaway KINEON_DB: these tests write windows, doses and consents for a test patient.
package com.kineon.tremorkit

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import java.time.Instant
import java.util.UUID

class LiveBackendTest {
    private val url: String? = System.getProperty("kineon.liveUrl")
    private lateinit var api: ApiClient
    private val pid = "tremorkit-android-${UUID.randomUUID().toString().take(8)}"

    @Before
    fun setUp() {
        assumeTrue("set KINEON_LIVE_URL to run against a backend", url != null)
        api = ApiClient(url!!)
    }

    @Test
    fun tremorWindowIsScored() = runTest {
        val r = api.postWindow(SyntheticSignal.window(pid, tremorHz = 6.0, tremorAmp = 0.1))
        assertEquals(ScoreStatus.OK, r.status)
        assertTrue((r.dominantHz ?: 0.0) in 5.0..7.0)
        assertTrue(r.bandLow!! <= r.tremorScore!! && r.tremorScore!! <= r.bandHigh!!)
    }

    @Test
    fun stillWindowIsRefusedNotZero() = runTest {
        val w = MotionWindow(pid, Instant.now(), 50.0, List(500) { Vec3(0.0, 0.0, 1.0) })
        val r = api.postWindow(w)
        assertEquals(ScoreStatus.INSUFFICIENT_DATA, r.status)
        assertEquals("no_motion_signal", r.reason)
        assertNull(r.tremorScore)
    }

    @Test
    fun walkingIsWithheld() = runTest {
        val w = MotionWindow(pid, Instant.now(), SyntheticSignal.SAMPLE_RATE, SyntheticSignal.walking(), source = Source.PHONE)
        val r = api.postPhoneTest(w)
        assertEquals("voluntary_movement", r.reason)
    }

    @Test
    fun doseTimelineBaselineConsentRoundTrip() = runTest {
        api.postWindow(SyntheticSignal.window(pid, tremorHz = 6.0, tremorAmp = 0.1))
        api.postDose(pid, DoseEvent(Instant.now(), "Test dose", listOf(DoseTag.CAFFEINE)))
        val t = api.timeline(pid)
        assertTrue(t.points.isNotEmpty())
        assertEquals(listOf(DoseTag.CAFFEINE), t.doses.first().tags)
        assertFalse(t.illustrative)
        api.baseline(pid)
        val c = api.giveConsent(pid)
        api.withdrawConsent(pid, c.consentId)
        val second = runCatching { api.withdrawConsent(pid, c.consentId) }
        assertTrue(second.exceptionOrNull() is ApiException.NotFound)
    }

    @Test
    fun phoneTestScoresAndLandsOnTimeline() = runTest {
        val test = PhoneTest(SyntheticMotionSource(pace = 0.0)) { api.postPhoneTest(it) }
        test.run(pid)
        val phase = test.phase.value
        assertTrue("expected a score, got $phase", phase is PhoneTest.Phase.Finished && phase.display is ScoreDisplay.Score)
        assertEquals(1, api.timeline(pid).points.size)
    }

    @Test
    fun unknownPatientIs404() = runTest {
        val r = runCatching { api.timeline("nobody-${UUID.randomUUID()}") }
        assertTrue(r.exceptionOrNull() is ApiException.NotFound)
    }

    /**
     * The relay the demo shows: the patient's iPhone uploads watch windows to the laptop's server, and the Android
     * guardian, linked by the patient's invite code, sees them live with a SIMULATED emergency, then answers it.
     */
    @Test
    fun iPhonePatientToAndroidGuardianRelay() = runTest {
        val tag = UUID.randomUUID().toString().take(8)
        val patient = api.register(RegisterRequest("p-$tag@example.com", "relay-pass-1", AccountRole.PATIENT, pid))
        api.postWindow(MotionWindow(pid, Instant.now(), 50.0, List(500) { Vec3(0.0, 0.0, 1.0) }))  // the patient's first upload
        val invite = api.inviteGuardian(patient.token, pid)
        val guardian = api.register(RegisterRequest("g-$tag@example.com", "relay-pass-1", AccountRole.GUARDIAN, null))
        assertEquals(listOf(pid), api.linkPatient(guardian.token, invite.code).patients)

        // The watch's Simulate page, relayed by the iPhone as simulated-<patient id>: three 5 Hz windows.
        repeat(3) { api.postWindow(SyntheticSignal.window("simulated-$pid", tremorHz = 5.0, tremorAmp = 0.16)) }
        val live = api.guardianLive(guardian.token, pid)
        assertEquals(GuardianState.EMERGENCY, live.state)
        assertTrue(live.readingSimulated)
        val e = live.emergency!!
        assertTrue(e.simulated && e.state == EmergencyState.OPEN)
        assertEquals("SIMULATED · Emergency: check on Aniket", GuardianText.headline(live, "Aniket"))
        val (events, _) = GuardianWatch().events(live)
        assertEquals(listOf(GuardianEvent.EmergencyStarted(e)), events)

        assertEquals(EmergencyState.FALSE_ALARM, api.answerEmergency(guardian.token, e.id, "false_alarm", "testing").state)
        val after = api.guardianLive(guardian.token, pid)
        // Answered: no longer an emergency (still "watching" while the last tremor-like windows are under a minute old).
        assertTrue(after.state != GuardianState.EMERGENCY)
        assertEquals(EmergencyState.FALSE_ALARM, after.emergency?.state)
        assertEquals("Marked as a false alarm.", GuardianText.allClearLine(after.emergency!!, "Aniket"))
    }
}
