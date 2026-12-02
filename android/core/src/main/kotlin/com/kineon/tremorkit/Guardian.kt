// The guardian's live view and emergencies: what to notify and every string shown. A line-by-line port of
// TremorKit Guardian.swift (GuardianWatch, GuardianText); the expected text is pinned by GuardianTest, as in
// GuardianTests.swift. Spec: docs/guardian-app.md.
package com.kineon.tremorkit

import kotlinx.serialization.Serializable
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

/** Something the guardian should be told about, found by comparing polls. */
sealed interface GuardianEvent {
    data class EmergencyStarted(val emergency: Emergency) : GuardianEvent
    data class AllClear(val emergency: Emergency) : GuardianEvent
}

/**
 * Remembers which emergencies the guardian has been told about, so each start and each "all clear" is announced
 * once, even across app restarts (save it as JSON).
 */
@Serializable
data class GuardianWatch(
    val announcedOpen: Set<String> = emptySet(),
    val announcedClosed: Set<String> = emptySet(),
) {
    /**
     * The events in this poll that have not been announced yet, and the updated watch. An emergency that closed
     * before the guardian ever saw it open is not announced at all.
     */
    fun events(live: GuardianLive): Pair<List<GuardianEvent>, GuardianWatch> {
        val e = live.emergency ?: return emptyList<GuardianEvent>() to this
        if (e.state == EmergencyState.OPEN) {
            if (e.id in announcedOpen) return emptyList<GuardianEvent>() to this
            return listOf(GuardianEvent.EmergencyStarted(e)) to copy(announcedOpen = announcedOpen + e.id)
        }
        if (e.id !in announcedOpen || e.id in announcedClosed) return emptyList<GuardianEvent>() to this
        return listOf(GuardianEvent.AllClear(e)) to copy(announcedClosed = announcedClosed + e.id)
    }
}

/** Every string the guardian sees. Copied exactly from GuardianText in Guardian.swift. */
object GuardianText {
    /** The emergency number for a region code: 112 in India and most of Europe. */
    fun emergencyNumber(region: String?): String = when (region?.uppercase()) {
        "US", "CA" -> "911"
        "GB" -> "999"
        "AU" -> "000"
        else -> "112"
    }

    private val clock = DateTimeFormatter.ofPattern("h:mm a", Locale.US)

    fun time(at: Instant, zone: ZoneId = ZoneId.systemDefault()): String = clock.format(at.atZone(zone))

    fun place(l: PatientLocation): String {
        val acc = l.accuracyM?.let { " (within ${it.roundToInt()} m)" } ?: ""
        return String.format(Locale.US, "%.5f, %.5f", l.latitude, l.longitude) + acc
    }

    /** "4 tremor readings, peak 53 of 100, 5.0 Hz" */
    fun measures(e: Emergency): String {
        val parts = mutableListOf("${e.tremorWindows} tremor reading${if (e.tremorWindows == 1) "" else "s"}")
        e.peakScore?.let { parts += "peak ${it.roundToInt()} of 100" }
        e.dominantHz?.let { parts += String.format(Locale.US, "%.1f Hz", it) }
        return parts.joinToString(", ")
    }

    /** The notification for an event: (title, body). No diagnosis, and SIMULATED when it is one. */
    fun notification(event: GuardianEvent, patientName: String, zone: ZoneId = ZoneId.systemDefault()): Pair<String, String> =
        when (event) {
            is GuardianEvent.EmergencyStarted -> {
                val e = event.emergency
                val title = (if (e.simulated) "SIMULATED · " else "") + "Tremor emergency: $patientName"
                val place = e.location?.let { "Location: ${place(it)}." } ?: "Location not shared."
                val body = "Tremor-like movement since ${time(e.startedAt, zone)} (${measures(e)}). $place " +
                    "Open Kineon Guardian and check on $patientName."
                title to body
            }
            is GuardianEvent.AllClear -> {
                val e = event.emergency
                ((if (e.simulated) "SIMULATED · " else "") + "All clear: $patientName") to allClearLine(e, patientName)
            }
        }

    /** Why an emergency is over, in one sentence. */
    fun allClearLine(e: Emergency, patientName: String): String = when {
        e.state == EmergencyState.FALSE_ALARM && e.resolvedBy == "patient" ->
            "$patientName says it was a false alarm" + (e.reason?.let { " ($it)." } ?: ".")
        e.state == EmergencyState.FALSE_ALARM -> "Marked as a false alarm."
        e.state == EmergencyState.CONFIRMED -> "Marked as tremor. It is in $patientName's history for their doctor."
        e.state == EmergencyState.ENDED -> "No tremor-like movement for 10 minutes."
        else -> "Still going."
    }

    /** The headline on the guardian's home screen. */
    fun headline(live: GuardianLive?, patientName: String): String = when (live?.state) {
        null -> "Connecting…"
        GuardianState.EMERGENCY ->
            (if (live.emergency?.simulated == true) "SIMULATED · " else "") + "Emergency: check on $patientName"
        GuardianState.WATCHING -> "Watching $patientName"
        GuardianState.QUIET -> "All quiet"
    }

    fun detail(live: GuardianLive?, patientName: String): String {
        if (live == null) return ""
        return when (live.state) {
            GuardianState.EMERGENCY -> "Tremor-like movement for about a minute."
            GuardianState.WATCHING -> "Some tremor-like movement just now. Not an emergency yet."
            GuardianState.QUIET -> {
                val e = live.emergency
                when {
                    e != null && e.state != EmergencyState.OPEN -> allClearLine(e, patientName)
                    live.watchSeenAt == null -> "No watch readings from $patientName yet."
                    else -> "Nothing sustained. Readings arrive about every 10 seconds while $patientName wears the watch."
                }
            }
        }
    }

    /** The newest reading, never as a zero: a score, or why there is none. */
    fun reading(p: TimelinePoint): String = when (val d = ScoreDisplay.of(p.result, Source.WATCH)) {
        is ScoreDisplay.Score -> "Tremor score ${d.value.roundToInt()} of 100" +
            (p.result.dominantHz?.let { String.format(Locale.US, " · %.1f Hz", it) } ?: "")
        is ScoreDisplay.NotEnoughData -> "Not counted: ${d.reason}"
    }

    /** How an emergency ended, for the history list. */
    fun outcome(e: Emergency, patientName: String): String = when {
        e.state == EmergencyState.OPEN -> "Open now"
        e.state == EmergencyState.FALSE_ALARM && e.resolvedBy == "patient" ->
            "False alarm, said $patientName" + (e.reason?.let { ": $it" } ?: "")
        e.state == EmergencyState.FALSE_ALARM -> "False alarm" + (e.note?.let { ": $it" } ?: "")
        e.state == EmergencyState.CONFIRMED -> "Tremor confirmed" + (e.note?.let { ": $it" } ?: "")
        else -> "Ended by itself"
    }

    /** When the watch last sent a reading. After 15 minutes it says why there may be nothing new. */
    fun watchSeen(at: Instant?, now: Instant = Instant.now()): String {
        if (at == null) return "No watch readings yet"
        val minutes = Duration.between(at, now).seconds / 60
        return when {
            minutes < 1 -> "Watch reading just now"
            minutes < 15 -> "Last watch reading $minutes min ago"
            minutes < 120 -> "No watch reading for $minutes min: the watch may be off, charging or away from the phone"
            else -> "No watch reading for ${minutes / 60} h: the watch may be off, charging or away from the phone"
        }
    }

    /** "1 h 25 min", "12 min", "under 1 min" */
    fun duration(minutes: Double): String {
        val m = minutes.roundToInt()
        if (m < 1) return if (minutes > 0) "under 1 min" else "0 min"
        return if (m >= 60) "${m / 60} h ${m % 60} min" else "$m min"
    }

    /** The model's answer, e.g. "Model: Not tremor · 2% tremor-like · rules 23". */
    fun model(d: ModelDecision): String {
        val name = when (d.decision) {
            "tremor" -> "Tremor"
            "not_tremor" -> "Not tremor"
            "not_sure" -> "Not sure"
            "quality" -> "Bad signal"
            else -> "Rules only"
        }
        val pct = d.probability?.let { " · ${(it * 100).roundToInt()}% tremor-like" } ?: ""
        val rules = if (d.rulesStatus == ScoreStatus.OK) " · rules ${(d.rulesScore ?: 0.0).roundToInt()}" else ""
        return "Model: $name$pct$rules"
    }
}
