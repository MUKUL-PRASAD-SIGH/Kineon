// How a ScoreResult is shown to a patient. A refused window always reads "Not enough data", never zero.
// Twin of ios/TremorKit/Sources/TremorKit/ScoreText.swift.
package com.kineon.tremorkit

sealed interface ScoreDisplay {
    data class Score(val value: Double, val low: Double?, val high: Double?) : ScoreDisplay
    data class NotEnoughData(val reason: String) : ScoreDisplay

    companion object {
        /** `source` picks the wording of refusal reasons, so a phone test never tells the patient to check a watch. */
        fun of(r: ScoreResult, source: Source = Source.WATCH): ScoreDisplay {
            val v = r.tremorScore
            return if (r.status == ScoreStatus.OK && v != null) Score(v, r.bandLow, r.bandHigh)
            else NotEnoughData(reasonText(r.reason, source))
        }

        /** Plain-language text for each refusal reason in backend/app/sense/score.py. */
        fun reasonText(reason: String?, source: Source = Source.WATCH): String = when (reason) {
            "no_motion_signal" -> if (source == Source.WATCH)
                "The watch is not picking up movement. Check it is on your wrist and snug."
            else "The phone is not picking up movement. Hold it in the hand being tested, not on a table."
            "voluntary_movement" -> "You were moving your arm, so tremor could not be measured."
            "uncertain_activity" -> "This movement could not be told apart from tremor, so it was not scored."
            "motion_artefact_or_noise" -> if (source == Source.WATCH)
                "The signal was too noisy. Check the watch is not loose."
            else "The signal was too noisy. Hold the phone without tapping or shifting your grip."
            "sensor_saturated" -> "The movement was too strong for the sensor."
            "sample_rate_too_low" -> "The sensor was too slow for this reading."
            "window_too_short" -> "The reading was too short."
            "malformed_data" -> "The reading could not be read."
            else -> "The reading could not be scored."
        }
    }
}

/** How a score sits against the patient's own usual level. Never a judgement about health. */
enum class UsualComparison(val text: String, val short: String) {
    LOWER("Lower than your usual", "Below usual"),
    USUAL("About your usual", "About usual"),
    HIGHER("Higher than your usual", "Above usual");

    companion object {
        /** shortcut: a fixed margin of 25% of the baseline plus 5 points, chosen by eye. Needs tuning on real patients. */
        fun of(score: Double, baseline: Double?): UsualComparison? {
            val b = baseline ?: return null
            val margin = 0.25 * b + 5
            return when {
                score > b + margin -> HIGHER
                score < b - margin -> LOWER
                else -> USUAL
            }
        }
    }
}
