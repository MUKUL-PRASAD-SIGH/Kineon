// The guardian live view: what is announced, every string, and the /live poll. Port of GuardianTests.swift,
// with the same expected text, so the iPhone and Android guardians say the same things.
package com.kineon.tremorkit

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset

class GuardianTest {
    private val t0: Instant = Instant.ofEpochSecond(1_800_000_000)
    private val utc = ZoneOffset.UTC

    private fun emergency(state: EmergencyState, simulated: Boolean = false, by: String? = null, reason: String? = null,
                          location: PatientLocation? = null) =
        Emergency("e1", "p1", simulated, t0, t0.plusSeconds(40), 4, 52.6, 5.04, state, location, by, reason)

    private fun live(e: Emergency?, state: GuardianState = GuardianState.EMERGENCY) =
        GuardianLive("p1", if (e?.state == EmergencyState.OPEN) GuardianState.EMERGENCY else state, emergency = e)

    @Test
    fun eachEmergencyIsAnnouncedOnceThenAllClearOnce() {
        var watch = GuardianWatch()
        val open = emergency(EmergencyState.OPEN)
        watch.events(live(open)).let { (events, w) -> assertEquals(listOf(GuardianEvent.EmergencyStarted(open)), events); watch = w }
        watch.events(live(open)).let { (events, w) -> assertTrue(events.isEmpty()); watch = w }  // already told
        val closed = emergency(EmergencyState.FALSE_ALARM, by = "patient", reason = "brushing teeth")
        watch.events(live(closed, GuardianState.QUIET)).let { (events, w) -> assertEquals(listOf(GuardianEvent.AllClear(closed)), events); watch = w }
        assertTrue(watch.events(live(closed, GuardianState.QUIET)).first.isEmpty())
    }

    @Test
    fun anEmergencyThatClosedUnseenIsNotAnnounced() {
        val watch = GuardianWatch()
        assertTrue(watch.events(live(emergency(EmergencyState.ENDED, by = "timeout"), GuardianState.QUIET)).first.isEmpty())
        assertTrue(watch.events(live(null, GuardianState.QUIET)).first.isEmpty())
    }

    @Test
    fun theWatchSurvivesARestart() {
        val (_, watch) = GuardianWatch().events(live(emergency(EmergencyState.OPEN)))
        val restored = Json.decodeFromString(GuardianWatch.serializer(), Json.encodeToString(GuardianWatch.serializer(), watch))
        assertTrue(restored.events(live(emergency(EmergencyState.OPEN))).first.isEmpty())
    }

    @Test
    fun theNotificationHasTheFullDetailsAndSaysSimulated() {
        val loc = PatientLocation(12.97160, 77.59460, 15.0, t0)
        val (title, body) = GuardianText.notification(
            GuardianEvent.EmergencyStarted(emergency(EmergencyState.OPEN, location = loc)), "Aniket", utc)
        assertEquals("Tremor emergency: Aniket", title)
        assertEquals("Tremor-like movement since 8:00 AM (4 tremor readings, peak 53 of 100, 5.0 Hz). " +
            "Location: 12.97160, 77.59460 (within 15 m). Open Kineon Guardian and check on Aniket.", body)
        val (simTitle, simBody) = GuardianText.notification(
            GuardianEvent.EmergencyStarted(emergency(EmergencyState.OPEN, simulated = true)), "Aniket", utc)
        assertEquals("SIMULATED · Tremor emergency: Aniket", simTitle)
        assertTrue(simBody.contains("Location not shared."))
    }

    @Test
    fun allClearSaysWhy() {
        val (title, body) = GuardianText.notification(
            GuardianEvent.AllClear(emergency(EmergencyState.FALSE_ALARM, by = "patient", reason = "brushing teeth")), "Aniket")
        assertEquals("All clear: Aniket", title)
        assertEquals("Aniket says it was a false alarm (brushing teeth).", body)
        assertEquals("No tremor-like movement for 10 minutes.",
            GuardianText.allClearLine(emergency(EmergencyState.ENDED, by = "timeout"), "A"))
    }

    @Test
    fun aRefusedReadingIsNeverAZero() {
        val refused = TimelinePoint(t0, ScoreResult(ScoreStatus.INSUFFICIENT_DATA, reason = "voluntary_movement"))
        assertTrue(GuardianText.reading(refused).startsWith("Not counted: "))
        assertFalse(GuardianText.reading(refused).contains("0"))
        val scored = TimelinePoint(t0, ScoreResult(ScoreStatus.OK, tremorScore = 52.6, dominantHz = 5.04))
        assertEquals("Tremor score 53 of 100 · 5.0 Hz", GuardianText.reading(scored))
        assertEquals("112", GuardianText.emergencyNumber("IN"))
        assertEquals("911", GuardianText.emergencyNumber("us"))
    }

    @Test
    fun historyLinesSayHowItEndedAndWhenTheWatchWasLastSeen() {
        assertEquals("False alarm, said Aniket: brushing teeth",
            GuardianText.outcome(emergency(EmergencyState.FALSE_ALARM, by = "patient", reason = "brushing teeth"), "Aniket"))
        assertEquals("Ended by itself", GuardianText.outcome(emergency(EmergencyState.ENDED, by = "timeout"), "A"))
        assertEquals("No watch readings yet", GuardianText.watchSeen(null))
        assertEquals("Watch reading just now", GuardianText.watchSeen(t0, t0.plusSeconds(20)))
        assertEquals("Last watch reading 5 min ago", GuardianText.watchSeen(t0, t0.plusSeconds(5 * 60)))
        assertTrue(GuardianText.watchSeen(t0, t0.plusSeconds(40 * 60)).startsWith("No watch reading for 40 min"))
        assertEquals("1 h 25 min", GuardianText.duration(85.0))
        assertEquals("under 1 min", GuardianText.duration(0.3))
    }

    @Test
    fun theLivePollAndTheAnswerUseTheBearerToken() = runTest {
        val server = MockWebServer().apply { start() }
        try {
            val api = ApiClient(server.url("/").toString())
            server.enqueue(MockResponse().setBody("""{"patient_id":"p1","state":"emergency",
                "reading":{"at":"2026-12-02T08:00:00Z","result":{"status":"ok","tremor_score":52.7,"dominant_hz":5.0}},
                "reading_simulated":true,
                "decision":{"patient_id":"simulated-p1","started_at":"2026-12-02T08:00:00Z","source":"watch",
                  "decision":"tremor","probability":0.999,"rules_status":"ok","rules_score":52.7,"final_status":"ok"},
                "emergency":{"id":"e9","patient_id":"p1","simulated":true,"started_at":"2026-12-02T07:59:40Z",
                  "last_seen_at":"2026-12-02T08:00:00Z","tremor_windows":3,"peak_score":52.9,"dominant_hz":5.0,"state":"open"},
                "watch_seen_at":null}"""))
            val l = api.guardianLive("tok", "p1")
            assertEquals(GuardianState.EMERGENCY, l.state)
            assertTrue(l.readingSimulated && l.emergency!!.simulated)
            assertEquals("SIMULATED · Emergency: check on Aniket", GuardianText.headline(l, "Aniket"))
            assertEquals("Model: Tremor · 100% tremor-like · rules 53", GuardianText.model(l.decision!!))
            val poll = server.takeRequest()
            assertEquals("/v2/patients/p1/live", poll.path)
            assertEquals("Bearer tok", poll.getHeader("Authorization"))

            server.enqueue(MockResponse().setBody("""{"id":"e9","patient_id":"p1","simulated":true,
                "started_at":"2026-12-02T07:59:40Z","last_seen_at":"2026-12-02T08:00:00Z","tremor_windows":3,
                "state":"false_alarm","resolved_by":"guardian","note":"testing"}"""))
            val e = api.answerEmergency("tok", "e9", "false_alarm", "testing")
            assertEquals(EmergencyState.FALSE_ALARM, e.state)
            val answer = server.takeRequest()
            assertEquals("/v2/emergencies/e9/answer", answer.path)
            assertTrue(answer.body.readUtf8().contains("\"verdict\":\"false_alarm\""))
        } finally {
            server.shutdown()
        }
    }
}
