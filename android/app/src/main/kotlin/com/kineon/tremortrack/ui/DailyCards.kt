// Daily tremor summary from the backend (/v2/patients/{pid}/daily, app/sense/daily.py): time worn, minutes of
// tremor, its rhythm, worst hour, bouts and alerts per day. Twin of iOS DailyViews.swift. Needs the server sign-in.
package com.kineon.tremortrack.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.BarChart
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.AccountRole
import com.kineon.tremorkit.DaySummary
import com.kineon.tremortrack.AppModel
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

/** "1 h 12 min", "35 min", "0 min". */
fun minutesText(m: Double): String {
    val total = m.roundToInt()
    return when {
        total < 60 -> "$total min"
        total % 60 == 0 -> "${total / 60} h"
        else -> "${total / 60} h ${total % 60} min"
    }
}

private fun dayLabel(s: String): String = runCatching {
    val d = LocalDate.parse(s)
    val today = LocalDate.now()
    when (d) {
        today -> "Today"
        today.minusDays(1) -> "Yesterday"
        else -> d.format(DateTimeFormatter.ofPattern("EEE d MMM", Locale.getDefault()))
    }
}.getOrDefault(s)

private fun hourRange(h: Int) = "%02d:00–%02d:00".format(h, (h + 1) % 24)

/** Today, hour by hour, and the last two weeks. [role] only changes the sign-in hint. */
@Composable
fun DailySummaryCards(model: AppModel, role: AccountRole) {
    val session = model.serverSession
    LaunchedEffect(session.token, session.patientId, session.account?.id) {
        session.loadAccount()
        session.loadDaily()
    }
    val daily = session.daily
    val today = daily?.days?.firstOrNull()
    if (session.account == null || daily == null || today == null) {
        KCard {
            CardHeader("Daily summary", Icons.Filled.BarChart, Kc.Teal)
            Text(when {
                session.account == null && role == AccountRole.PATIENT ->
                    "Sign in to the Kineon server (Account, Guardian alerts) to see your tremor time per day."
                session.account == null -> "Sign in above to see your patient's tremor time per day."
                else -> session.error ?: "Loading…"
            }, color = secondaryText)
        }
        return
    }
    KCard {
        CardHeader(dayLabel(today.date), Icons.Filled.BarChart, Kc.Teal)
        session.replay?.let { ReplayBanner(it) }
        if (today.wornMinutes == 0.0) {
            Text("No watch readings yet", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text("Wear the watch and keep the phone nearby; readings appear here as they are scored.", color = secondaryText)
        } else {
            Text(minutesText(today.tremorMinutes), fontSize = 34.sp, fontWeight = FontWeight.SemiBold)
            Text("of tremor" + (today.tremorShare?.let { ", ${(it * 100).roundToInt()}% of the time worn" } ?: ""),
                color = secondaryText)
            StatRow("Worn" to minutesText(today.wornMinutes),
                "Typical rhythm" to (today.medianHz?.let { "%.1f Hz".format(it) } ?: "–"))
            StatRow("Worst hour" to (today.worstHour?.let(::hourRange) ?: "–"),
                "Strength (score)" to (today.medianScore?.let { s ->
                    "${s.roundToInt()}" + (today.highScore?.let { ", up to ${it.roundToInt()}" } ?: "") } ?: "–"))
            StatRow("Bouts" to (if (today.tremorBouts == 0) "None"
                    else "${today.tremorBouts}, longest ${minutesText(today.longestBoutMinutes)}"),
                "Not sure" to minutesText(today.possibleTremorMinutes))
            StatRow("Alerts" to (if (today.alerts == 0) "None" else "${today.alerts}"),
                "Not enough data" to minutesText(today.wornMinutes - today.judgedMinutes))
        }
    }
    if (today.tremorMinutes > 0) {
        KCard {
            CardHeader("Hour by hour", Icons.Filled.BarChart, Kc.Teal)
            Bars(today.hourlyTremorMinutes, highlight = today.worstHour)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                listOf("0", "6", "12", "18", "24").forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = secondaryText) }
            }
        }
    }
    KCard {
        CardHeader("Last ${daily.days.size} days", Icons.Filled.BarChart, Kc.Teal)
        Bars(daily.days.reversed().map { it.tremorMinutes }, highlight = null)
        daily.days.take(7).forEach { d -> DayRow(d) }
    }
    if (daily.illustrative) Text("Illustrative data from an invented demo patient.", color = secondaryText,
        style = MaterialTheme.typography.bodySmall)
    Text("From watch readings of about 10 seconds each. \"Not sure\" is shown apart and never added to tremor time. " +
        "A summary for your doctor, not a diagnosis.", color = secondaryText, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun StatRow(a: Pair<String, String>, b: Pair<String, String>) {
    Row(Modifier.fillMaxWidth()) {
        listOf(a, b).forEach { (title, value) ->
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.labelMedium, color = secondaryText)
                Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

/** Plain bar chart, tallest bar full height; [highlight] picks one bar out in orange. */
@Composable
private fun Bars(values: List<Double>, highlight: Int?) {
    val top = values.maxOrNull()?.takeIf { it > 0 } ?: 1.0
    Row(Modifier.fillMaxWidth().height(110.dp), horizontalArrangement = Arrangement.spacedBy(2.dp),
        verticalAlignment = Alignment.Bottom) {
        values.forEachIndexed { i, v ->
            Box(Modifier.weight(1f).fillMaxHeight((v / top).toFloat().coerceIn(0.02f, 1f))
                .background(if (i == highlight) Kc.Orange else Kc.Teal, RoundedCornerShape(3.dp)))
        }
    }
}

@Composable
private fun DayRow(d: DaySummary) {
    HorizontalDivider()
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(dayLabel(d.date), Modifier.width(110.dp))
        Text(if (d.wornMinutes == 0.0) "Not worn" else minutesText(d.tremorMinutes), fontWeight = FontWeight.Medium,
            modifier = Modifier.weight(1f))
        d.medianHz?.let { Text("%.1f Hz".format(it), color = secondaryText) }
        if (d.alerts > 0) Text("  • alert", color = Kc.Red)
    }
}
