// Port of ios/TremorKit/Tests/TremorKitTests/TremorKitTests.swift, plus Outbox and unit checks.
package com.kineon.tremorkit

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.io.IOException
import java.time.Instant
import kotlin.math.abs

class TremorKitTest {
    // Dates as FastAPI writes them

    @Test
    fun parsesBackendDates() {
        val cases = listOf(
            "2026-11-24T10:00:00.123456+00:00" to 1_795_514_400.123456,
            "2026-11-24T10:00:00+00:00" to 1_795_514_400.0,
            "2026-11-24T10:00:00Z" to 1_795_514_400.0,
            "2026-11-24T10:00:00.5" to 1_795_514_400.5,
            "2026-11-24T15:30:00+05:30" to 1_795_514_400.0,
        )
        for ((s, expected) in cases) {
            val d = WireDate.parse(s)
            assertNotNull(s, d)
            val secs = d!!.epochSecond + d.nano / 1e9
            assertTrue("$s → $secs", abs(secs - expected) < 1e-6)
        }
    }

    @Test
    fun rejectsGarbageDates() {
        assertNull(WireDate.parse("yesterday"))
        assertNull(WireDate.parse("2026-11-24T10:00:00."))
    }

    @Test
    fun formatsUtcMilliseconds() {
        assertEquals("1970-01-01T00:00:00.000Z", WireDate.format(Instant.EPOCH))
        assertEquals("2026-11-24T10:00:00.123Z", WireDate.format(WireDate.parse("2026-11-24T10:00:00.123456+00:00")!!))
    }

    // Wire format

    @Test
    fun decodesScoreAndRefusal() {
        val ok = TremorJson.decodeFromString(ScoreResult.serializer(),
            """{"status":"ok","reason":null,"activity":"resting","tremor_score":42.1,"band_low":38.0,"band_high":46.2,"dominant_hz":5.9}""")
        assertEquals(ScoreStatus.OK, ok.status)
        assertEquals(42.1, ok.tremorScore!!, 0.0)
        assertEquals(Activity.RESTING, ok.activity)

        val refused = TremorJson.decodeFromString(ScoreResult.serializer(),
            """{"status":"insufficient_data","reason":"voluntary_movement","activity":"unknown"}""")
        assertEquals(ScoreDisplay.NotEnoughData(ScoreDisplay.reasonText("voluntary_movement")), ScoreDisplay.of(refused))
    }

    @Test
    fun modelUncertaintyHasItsOwnWording() {
        // The backend's model gate answers "not sure" with this reason; it must not read as a generic failure.
        assertNotEquals(ScoreDisplay.reasonText("no_such_reason"), ScoreDisplay.reasonText("uncertain_activity"))
    }

    @Test
    fun refusalNeverShowsZero() {
        // Even if a refused result somehow carried a number, it must not be shown as a score.
        val r = ScoreResult(ScoreStatus.INSUFFICIENT_DATA, reason = "no_motion_signal", tremorScore = 0.0)
        assertTrue(ScoreDisplay.of(r) is ScoreDisplay.NotEnoughData)
    }

    @Test
    fun encodesMotionWindowAsSnakeCaseWithTuples() {
        val w = MotionWindow("p1", Instant.EPOCH, 50.0, listOf(Vec3(0.0, 0.0, 1.0)), source = Source.PHONE)
        val obj = TremorJson.parseToJsonElement(TremorJson.encodeToString(MotionWindow.serializer(), w)).jsonObject
        assertEquals("p1", obj["patient_id"]!!.jsonPrimitive.content)
        assertEquals("1970-01-01T00:00:00.000Z", obj["started_at"]!!.jsonPrimitive.content)
        assertEquals("phone", obj["source"]!!.jsonPrimitive.content)
        val accel = obj["accel"] as JsonArray
        assertEquals(listOf(0.0, 0.0, 1.0), (accel[0] as JsonArray).map { it.jsonPrimitive.content.toDouble() })
        // Optional fields that are null are left out, not sent as null.
        assertTrue("gyro" !in obj && "heart_rate_bpm" !in obj)
    }

    @Test
    fun decodesTimelineWithDefaults() {
        val t = TremorJson.decodeFromString(Timeline.serializer(), """
            {"patient_id":"demo-patient","points":[{"at":"2026-11-20T08:00:00+00:00","result":{"status":"ok","tremor_score":30}}],
             "doses":[{"taken_at":"2026-11-20T07:30:00+00:00","label":"Levodopa"}]}
        """.trimIndent())
        assertEquals(false, t.illustrative)
        assertEquals(emptyList<DoseTag>(), t.doses.first().tags)
        assertEquals(1, t.points.size)
    }

    @Test
    fun approveBodyUsesSnakeCaseRecord() {
        val body = LinkApprove("p1", "123456", MedicalRecord(hasDbs = true, familyDoctor = RecordCareContact(name = "Dr. Rao")))
        val obj = TremorJson.parseToJsonElement(TremorJson.encodeToString(LinkApprove.serializer(), body)).jsonObject
        val record = obj["record"]!!.jsonObject
        assertEquals("true", record["has_dbs"]!!.jsonPrimitive.content)
        assertEquals("Dr. Rao", record["family_doctor"]!!.jsonObject["name"]!!.jsonPrimitive.content)
    }

    // Window buffer

    @Test
    fun bufferEmitsTenSecondWindowAtMeasuredRate() {
        val b = WindowBuffer("p1")
        var out: MotionWindow? = null
        // 45 Hz actual delivery, slower than the 50 Hz asked for.
        for (i in 0..460) {
            if (out != null) break
            out = b.append(MotionSample(i / 45.0, Vec3(0.0, 0.0, 1.0)))
        }
        val w = out!!
        assertTrue(abs(w.sampleRateHz - 45) < 0.01)
        assertEquals(451, w.accel.size)
        assertNull(w.gyro)
        assertEquals(0, b.count)
    }

    @Test
    fun bufferDropsPartialWindowOnGap() {
        val b = WindowBuffer("p1")
        for (i in 0 until 100) b.append(MotionSample(i / 50.0, Vec3(0.0, 0.0, 1.0)))
        b.append(MotionSample(10.0, Vec3(0.0, 0.0, 1.0)))  // 8 s pause
        assertEquals(1, b.count)
    }

    @Test
    fun flushReturnsShortWindowForPhoneTest() {
        val b = WindowBuffer("p1", 30.0, Source.PHONE)
        for (i in 0 until 300) b.append(MotionSample(i / 50.0, Vec3(0.0, 0.0, 1.0), Vec3(0.0, 0.0, 0.0)))
        val w = b.flush()!!
        assertEquals(Source.PHONE, w.source)
        assertEquals(300, w.accel.size)
        assertEquals(300, w.gyro?.size)
    }

    @Test
    fun samplerTakesOneWindowPerMinute() {
        val s = WindowSampler("p1")
        val t0 = Instant.parse("2026-11-24T10:00:00Z")
        var windows = 0
        for (i in 0 until 50 * 131) {
            val w = s.append(MotionSample(i / 50.0, Vec3(0.0, 0.0, 1.0)), t0.plusMillis(i * 20L))
            if (w != null) windows++
        }
        assertEquals(3, windows)  // at 0 s, 60 s and 120 s
    }

    // Synthetic signal

    @Test
    fun syntheticSignalIsRepeatableAndHasGravity() {
        val a = SyntheticSignal.samples(2.0, 6.0, 0.1, seed = 7)
        val b = SyntheticSignal.samples(2.0, 6.0, 0.1, seed = 7)
        assertEquals(a, b)
        assertEquals(100, a.size)
        val meanZ = a.map { it.z }.average()
        assertTrue(abs(meanZ - 1) < 0.05)
    }

    // Outbox

    @Test
    fun outboxKeepsDosesWhenFull() {
        val box = Outbox()
        val dose = DoseEvent(Instant.EPOCH, "Levodopa")
        box.append(Outbox.Item.Dose("p1", dose))
        repeat(Outbox.LIMIT + 10) { box.append(Outbox.Item.Window(SyntheticSignal.window("p1", seconds = 0.1))) }
        assertEquals(Outbox.LIMIT, box.count)
        assertTrue(box.items.first() is Outbox.Item.Dose)
    }

    @Test
    fun outboxDrainStopsAtFirstFailureAndKeepsOrder() = runTest {
        val box = Outbox()
        for (i in 1..3) box.append(Outbox.Item.Dose("p1", DoseEvent(Instant.ofEpochSecond(i.toLong()), "d$i")))
        var calls = 0
        val sent = box.drain { calls++; if (calls == 2) throw IOException("offline") }
        assertEquals(1, sent)
        assertEquals(listOf("d2", "d3"), box.items.map { (it as Outbox.Item.Dose).dose.label })
    }

    @Test
    fun outboxSurvivesSaveAndLoad() {
        val file = File.createTempFile("outbox", ".json").also { it.deleteOnExit() }
        val box = Outbox()
        box.append(Outbox.Item.Window(SyntheticSignal.window("p1", seconds = 0.2, startedAt = Instant.EPOCH)))
        box.append(Outbox.Item.Dose("p1", DoseEvent(Instant.EPOCH, "Levodopa", listOf(DoseTag.CAFFEINE))))
        box.save(file)
        val back = Outbox.load(file)
        assertEquals(box.items, back.items)
        assertEquals(0, Outbox.load(File(file.parentFile, "missing-${System.nanoTime()}.json")).count)
    }
}
