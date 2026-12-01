// JVM tests for the app's own logic: sign-in checks, patient ID suggestion, medical record mapping, the next dose,
// and the live recording's signal maths. Run with `./gradlew :app:testDebugUnitTest`.
package com.kineon.tremortrack

import com.kineon.tremorkit.MedicalRecord
import com.kineon.tremorkit.TremorJson
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

class AppLogicTest {
    @Test
    fun validatesEmailAndPhone() {
        assertNull(Validate.email("a@b.co"))
        assertNotNull(Validate.email("a@b."))
        assertNotNull(Validate.email("ab.co"))
        assertNotNull(Validate.email("a b@c.co"))
        assertNull(Validate.phone("+91 98765 43210"))
        assertNotNull(Validate.phone("12345"))
    }

    @Test
    fun suggestsUrlSafePatientIds() {
        assertEquals("raghu-rao", Account("Raghu Rao", "x", Account.Method.EMAIL).suggestedPatientId)
        assertEquals("anika-s", Account("  Anika  S. ", "x", Account.Method.EMAIL).suggestedPatientId)
        assertEquals("RR", Account("raghu rao", "x", Account.Method.EMAIL).initials)
        assertEquals("?", Account("", "x", Account.Method.EMAIL).initials)
        assertNull(com.kineon.tremorkit.SetupInput.patientIdProblem(Account("Dr. Ünal Öz", "x", Account.Method.EMAIL).suggestedPatientId))
    }

    @Test
    fun medicalRecordUsesBackendValues() {
        val m = MedicalInfo(
            birthDate = "1960-05-04", sex = MedicalInfo.Sex.FEMALE, bloodType = MedicalInfo.BloodType.AB_NEG,
            dominantHand = MedicalInfo.Side.RIGHT, diagnosis = MedicalInfo.Diagnosis.OTHER, diagnosisOther = "Holmes tremor",
            symptoms = setOf(MedicalInfo.Symptom.STIFFNESS, MedicalInfo.Symptom.REST_TREMOR), hasDBS = true,
            medications = listOf(Medication(name = "Propranolol", form = Medication.DoseForm.CAPSULE, times = listOf(480, 1200))),
        )
        val r = m.toRecord()
        assertEquals("1960-05-04", r.birthDate)
        assertEquals("female", r.sex)
        assertEquals("AB−", r.bloodType)
        assertEquals("right", r.dominantHand)
        assertEquals("Holmes tremor", r.diagnosis)
        assertEquals(listOf("Stiffness", "Tremor at rest"), r.symptoms)
        assertEquals("capsule", r.medications.single().form)
        // The wire record has no phone-only ids, so it matches the MedicalRecord schema exactly.
        val obj = TremorJson.parseToJsonElement(TremorJson.encodeToString(MedicalRecord.serializer(), r)).jsonObject
        assertFalse("id" in obj["medications"].toString())
        assertTrue(MedicalInfo().isEmpty)
        assertTrue(MedicalInfo(updatedAt = Instant.now()).isEmpty)
        assertFalse(m.isEmpty)
    }

    @Test
    fun nextDoseIsTodayOrTomorrow() {
        val m = MedicalInfo(medications = listOf(Medication(name = "Levodopa", times = listOf(8 * 60, 20 * 60))))
        val noon = Instant.parse("2026-11-24T12:00:00Z")
        assertEquals("Levodopa" to Instant.parse("2026-11-24T20:00:00Z"), m.nextDose(noon, ZoneOffset.UTC))
        val late = Instant.parse("2026-11-24T21:00:00Z")
        assertEquals(Instant.parse("2026-11-25T08:00:00Z"), m.nextDose(late, ZoneOffset.UTC)?.second)
        assertNull(MedicalInfo(medications = listOf(Medication(name = ""))).nextDose(noon, ZoneOffset.UTC))
    }

    @Test
    fun scheduleText() {
        assertTrue(Medication(amount = "2", times = emptyList()).schedule.startsWith("2 tablets"))
        assertTrue(Medication(amount = "½", times = emptyList()).schedule.startsWith("½ tablet"))
    }

    @Test
    fun dominantFrequencyFindsTheTremor() {
        val x = List(256) { 10 * sin(2 * PI * 5.0 * it / 50.0) }
        val f = LiveTremor.dominantFrequency(x, 50.0)!!
        assertTrue("got $f", abs(f - 5.0) <= 0.25)
    }

    @Test
    fun highPassRemovesGravity() {
        val hp = HighPass()
        var last = 0.0
        repeat(500) { last = hp.next(1.0) }
        assertTrue(abs(last) < 1e-6)
    }

    @Test
    fun accountKeyIgnoresCaseAndPhoneFormatting() {
        assertEquals(Account.key("Raghu@Example.com "), Account.key("raghu@example.com"))
        assertEquals(Account.key("+91 98765-43210"), Account.key("919876543210"))
    }

    @Test
    fun median() {
        assertNull(emptyList<Double>().median())
        assertEquals(2.0, listOf(3.0, 1.0, 2.0).median()!!, 0.0)
        assertEquals(2.5, listOf(4.0, 1.0, 2.0, 3.0).median()!!, 0.0)
    }
}
