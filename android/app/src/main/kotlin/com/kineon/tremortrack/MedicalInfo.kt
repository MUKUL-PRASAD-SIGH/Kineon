// The patient's medical details, modelled on a medical ID plus what matters for tremor care:
// diagnosis, affected side, medication schedule, DBS, care team and emergency contacts. Twin of MedicalInfo.swift.
// Kept in this app's private storage. The patient can attach a copy to a specific doctor access link.
package com.kineon.tremortrack

import com.kineon.tremorkit.InstantSerializer
import com.kineon.tremorkit.MedicalRecord
import com.kineon.tremorkit.RecordCareContact
import com.kineon.tremorkit.RecordEmergencyContact
import com.kineon.tremorkit.RecordMedication
import com.kineon.tremorkit.TremorJson
import kotlinx.serialization.Serializable
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.Period
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.UUID

@Serializable
data class MedicalInfo(
    // About you
    /** "yyyy-MM-dd". */
    val birthDate: String? = null,
    val sex: Sex? = null,
    val heightCm: Double? = null,
    val weightKg: Double? = null,
    val bloodType: BloodType? = null,
    val dominantHand: Side? = null,

    // Condition
    val diagnosis: Diagnosis? = null,
    val diagnosisOther: String = "",
    val symptomsSinceYear: Int? = null,
    val diagnosedYear: Int? = null,
    val affectedSide: Side? = null,
    val symptoms: Set<Symptom> = emptySet(),
    /** Hoehn and Yahr, 1–5, as recorded by the neurologist. */
    val stage: Int? = null,
    val hasDBS: Boolean = false,
    val dbsSinceYear: Int? = null,

    // Medication and other health
    val medications: List<Medication> = emptyList(),
    val allergies: String = "",
    val otherConditions: String = "",

    // People
    val neurologist: CareContact = CareContact(),
    val familyDoctor: CareContact = CareContact(),
    val emergencyContacts: List<EmergencyContact> = emptyList(),

    val notes: String = "",
    @Serializable(with = InstantSerializer::class) val updatedAt: Instant? = null,
) {
    val isEmpty: Boolean get() = copy(updatedAt = null) == MedicalInfo()

    val birth: LocalDate? get() = birthDate?.let { runCatching { LocalDate.parse(it) }.getOrNull() }

    val age: Int? get() = birth?.let { Period.between(it, LocalDate.now()).years }

    val diagnosisText: String? get() = diagnosis?.let { if (it == Diagnosis.OTHER && diagnosisOther.isNotEmpty()) diagnosisOther else it.title }

    /** The next scheduled dose today or tomorrow, from the medication schedule. */
    fun nextDose(now: Instant = Instant.now(), zone: ZoneId = ZoneId.systemDefault()): Pair<String, Instant>? {
        val today = now.atZone(zone).toLocalDate()
        return (0L..1L).flatMap { day ->
            medications.filter { it.name.isNotEmpty() }.flatMap { m ->
                m.times.map { t -> m.name to today.plusDays(day).atStartOfDay(zone).plusMinutes(t.toLong()).toInstant() }
            }
        }.filter { it.second.isAfter(now) }.minByOrNull { it.second }
    }

    /** One line for the Account tab, e.g. "Parkinson's disease · 2 medications · 1 emergency contact". */
    val summary: String
        get() {
            val parts = mutableListOf<String>()
            diagnosisText?.let { parts.add(it) }
            if (medications.isNotEmpty()) parts.add("${medications.size} medication${if (medications.size == 1) "" else "s"}")
            if (emergencyContacts.isNotEmpty()) {
                parts.add("${emergencyContacts.size} emergency contact${if (emergencyContacts.size == 1) "" else "s"}")
            }
            return if (parts.isEmpty()) "Add your diagnosis, medication and emergency contacts" else parts.joinToString(" · ")
        }

    /** The copy that goes to a doctor's link, in the backend's MedicalRecord shape. */
    fun toRecord(): MedicalRecord = MedicalRecord(
        birthDate = birth?.toString(), sex = sex?.wire, heightCm = heightCm, weightKg = weightKg,
        bloodType = bloodType?.label, dominantHand = dominantHand?.wire, diagnosis = diagnosisText,
        symptomsSinceYear = symptomsSinceYear, diagnosedYear = diagnosedYear, affectedSide = affectedSide?.wire,
        symptoms = symptoms.map { it.title }.sorted(), stage = stage, hasDbs = hasDBS, dbsSinceYear = dbsSinceYear,
        medications = medications.map {
            RecordMedication(it.name, it.strength, it.form.wire, it.amount, it.times, it.withFood, it.notes)
        },
        allergies = allergies, otherConditions = otherConditions,
        neurologist = neurologist.toRecord(), familyDoctor = familyDoctor.toRecord(),
        emergencyContacts = emergencyContacts.map { RecordEmergencyContact(it.name, it.relationship, it.phone) },
        notes = notes, updatedAt = updatedAt,
    )

    enum class Sex(val title: String) {
        FEMALE("Female"), MALE("Male"), OTHER("Other");
        val wire get() = name.lowercase()
    }

    enum class BloodType(val label: String) {
        A_POS("A+"), A_NEG("A−"), B_POS("B+"), B_NEG("B−"), AB_POS("AB+"), AB_NEG("AB−"), O_POS("O+"), O_NEG("O−")
    }

    enum class Side(val title: String) {
        LEFT("Left"), RIGHT("Right"), BOTH("Both");
        val wire get() = name.lowercase()
    }

    enum class Diagnosis(val title: String) {
        PARKINSONS("Parkinson's disease"),
        ESSENTIAL_TREMOR("Essential tremor"),
        DYSTONIC_TREMOR("Dystonic tremor"),
        DRUG_INDUCED("Drug-induced tremor"),
        NOT_YET("Not diagnosed yet"),
        OTHER("Other"),
    }

    enum class Symptom(val title: String) {
        REST_TREMOR("Tremor at rest"),
        ACTION_TREMOR("Tremor when moving"),
        STIFFNESS("Stiffness"),
        SLOWNESS("Slowness of movement"),
        BALANCE("Balance problems or falls"),
        FREEZING("Freezing when walking"),
        DYSKINESIA("Involuntary movements (dyskinesia)"),
        SPEECH("Speech changes"),
        SWALLOWING("Difficulty swallowing"),
        SLEEP("Sleep problems"),
        MOOD("Low mood or anxiety"),
    }

    companion object {
        /** Hoehn and Yahr stages in plain words. */
        fun stageTitle(s: Int): String = when (s) {
            1 -> "Stage 1 · one side only"
            2 -> "Stage 2 · both sides, balance fine"
            3 -> "Stage 3 · balance affected, independent"
            4 -> "Stage 4 · needs some help"
            else -> "Stage 5 · needs a wheelchair or bed"
        }

        fun load(file: File): MedicalInfo =
            runCatching { TremorJson.decodeFromString(serializer(), file.readText()) }.getOrDefault(MedicalInfo())
    }

    fun save(file: File) {
        runCatching {
            val tmp = File(file.parentFile, file.name + ".tmp")
            tmp.writeText(TremorJson.encodeToString(serializer(), this))
            if (!tmp.renameTo(file)) { file.delete(); tmp.renameTo(file) }
        }
    }
}

@Serializable
data class Medication(
    val id: String = UUID.randomUUID().toString(),
    val name: String = "",
    /** e.g. "100/25 mg". */
    val strength: String = "",
    val form: DoseForm = DoseForm.TABLET,
    /** Per dose, e.g. "1" or "½". */
    val amount: String = "1",
    /** Minutes after midnight. */
    val times: List<Int> = listOf(8 * 60),
    val withFood: Boolean? = null,
    val notes: String = "",
) {
    enum class DoseForm {
        TABLET, CAPSULE, LIQUID, PATCH, INJECTION, INHALER, OTHER;
        val title get() = name.lowercase().replaceFirstChar { it.uppercase() }
        val wire get() = name.lowercase()
    }

    val displayName: String get() = listOf(name, strength).filter { it.isNotEmpty() }.joinToString(" ")

    /** "1 tablet · 8:00 AM, 2:00 PM, 8:00 PM". */
    val schedule: String
        get() {
            val t = times.sorted().joinToString(", ") { timeText(it) }
            val plural = if (amount == "1" || amount == "½") "" else "s"
            return "$amount ${form.title.lowercase()}$plural" + if (t.isEmpty()) "" else " · $t"
        }

    companion object {
        private val short = DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT)
        fun timeText(minutes: Int): String = LocalTime.of(minutes / 60, minutes % 60).format(short)

        val common = listOf(
            "Levodopa/Carbidopa", "Levodopa/Benserazide", "Pramipexole", "Ropinirole", "Rasagiline", "Selegiline",
            "Safinamide", "Entacapone", "Opicapone", "Amantadine", "Trihexyphenidyl", "Propranolol", "Primidone",
        )
    }
}

@Serializable
data class CareContact(val name: String = "", val clinic: String = "", val phone: String = "") {
    val isEmpty: Boolean get() = name.isEmpty() && clinic.isEmpty() && phone.isEmpty()
    fun toRecord() = RecordCareContact(name, clinic, phone)
}

@Serializable
data class EmergencyContact(
    val id: String = UUID.randomUUID().toString(),
    val name: String = "",
    val relationship: String = "",
    val phone: String = "",
)
