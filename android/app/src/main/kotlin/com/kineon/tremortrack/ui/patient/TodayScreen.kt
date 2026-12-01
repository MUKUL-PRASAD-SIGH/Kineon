// Home: the latest tremor reading, today's trend, this week against last, doses, and the test. Twin of TodayView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Emergency
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Medication
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.Schedule
import androidx.compose.material.icons.filled.Sync
import androidx.compose.material.icons.filled.Watch
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.DoseEvent
import com.kineon.tremorkit.ScoreDisplay
import com.kineon.tremorkit.ScoreStatus
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.Timeline
import com.kineon.tremorkit.UsualComparison
import com.kineon.tremortrack.AppModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.roundToInt

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TodayScreen(model: AppModel, modifier: Modifier, onTest: () -> Unit) {
    var loggingDose by rememberSaveable { mutableStateOf(false) }
    var emergency by rememberSaveable { mutableStateOf(false) }
    var refreshing by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val timeline = model.timeline

    Washed {
        PullToRefreshBox(refreshing, { scope.launch { refreshing = true; model.refresh(); refreshing = false } },
            modifier.fillMaxSize().statusBarsPadding()) {
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(verticalAlignment = Alignment.Top) {
                    IconButton({ emergency = true }, Modifier.padding(top = 4.dp)) {
                        Icon(Icons.Filled.Emergency, "Emergency call", tint = Kc.Red)
                    }
                    Box(Modifier.weight(1f)) { Greeting(model.account?.firstName) }
                    IconButton({ loggingDose = true }) { Icon(Icons.Filled.Medication, "Log dose") }
                    Spacer(Modifier.width(44.dp))
                }
                if (model.pendingUploads > 0) QueueRow(model)
                TremorCard(model)
                WeekCompare.of(timeline)?.let {
                    SectionTitle("Highlights")
                    WeekCard(it)
                }
                SectionTitle("Medication")
                DoseCard(timeline?.doses.orEmpty(), model.medical.nextDose()) { loggingDose = true }
                SectionTitle("Measure")
                RowCard(Icons.Filled.PanTool, Kc.Teal, "30-second tremor test", "Rest your arm and hold the phone", onClick = onTest)
                RowCard(Icons.Filled.Watch, Kc.Gray, "Smartwatch",
                    "Wear OS support is planned. For now, measure with the phone test or a live recording.")
                if (timeline?.illustrative == true) IllustrativeNote()
                Disclaimer(Modifier.padding(top = if (timeline?.illustrative == true) 0.dp else 16.dp))
            }
        }
    }
    if (loggingDose) DoseLogSheet(model) { loggingDose = false }
    if (emergency) EmergencyCallSheet(model) { emergency = false }
}

@Composable
fun IllustrativeNote() {
    Row(Modifier.fillMaxWidth().padding(top = 12.dp), horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Filled.Info, null, tint = secondaryText, modifier = Modifier.padding(end = 6.dp))
        Text("Illustrative data from an invented demo patient.", style = MaterialTheme.typography.bodySmall, color = secondaryText)
    }
}

/** "Good evening, Aniket" under today's date. Updates on the minute so it changes with the time of day. */
@Composable
private fun Greeting(name: String?) {
    val now by produceState(LocalDateTime.now()) {
        while (true) { delay(60_000); value = LocalDateTime.now() }
    }
    val greeting = when (now.hour) {
        in 5..11 -> "Good morning"
        in 12..16 -> "Good afternoon"
        else -> "Good evening"
    }
    Column(Modifier.padding(start = 4.dp, top = 8.dp)) {
        Text(now.format(DateTimeFormatter.ofPattern("EEEE d MMMM")).uppercase(),
            style = MaterialTheme.typography.labelLarge, color = secondaryText, fontWeight = FontWeight.SemiBold)
        Text(if (name != null) "$greeting, $name" else greeting, style = MaterialTheme.typography.headlineLarge,
            fontWeight = FontWeight.Bold, maxLines = 2)
    }
}

@Composable
private fun TremorCard(model: AppModel) {
    val display = model.latest?.let { ScoreDisplay.of(it, model.latestSource ?: Source.WATCH) }
    val timeline = model.timeline
    val zone = ZoneId.systemDefault()
    // The 24 hours up to the latest reading, so a day without readings still shows the last ones.
    val end = model.latestAt?.let { maxOf(it, Instant.now().minusSeconds(86_400L * 30)) } ?: Instant.now()
    val dayStart = end.minusSeconds(86_400)
    val recent = timeline?.points.orEmpty()
        .filter { it.at.isAfter(dayStart) && !it.at.isAfter(end) && it.result.status == ScoreStatus.OK }
        .mapNotNull { p -> p.result.tremorScore?.let { p.at to it } }
        .sortedBy { it.first }
    val recentDoses = timeline?.doses.orEmpty().map { it.takenAt }.filter { it.isAfter(dayStart) && !it.isAfter(end) }
    val recentLabel = if (end.atZone(zone).toLocalDate() == LocalDate.now(zone)) "Last 24 hours"
    else "24 hours to ${end.local(DateTimeFormatter.ofPattern("EEE HH:mm"))}"

    KCard {
        CardHeader("Tremor", Icons.Filled.GraphicEq, detail = model.latestAt?.shortAgo())
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 4.dp)) {
            when (display) {
                is ScoreDisplay.Score -> {
                    val cmp = UsualComparison.of(display.value, model.usual)
                    ScoreRing(display.value, cmp?.tint ?: Kc.Teal)
                    Spacer(Modifier.width(20.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        cmp?.let { StatusPill(it.short, it.icon, it.tint) }
                        if (display.low != null && display.high != null) {
                            Detail("Likely range", "${display.low!!.roundToInt()}–${display.high!!.roundToInt()}")
                        }
                        model.usual?.let { Detail("Your usual", "${it.roundToInt()}") }
                    }
                }
                is ScoreDisplay.NotEnoughData -> {
                    ScoreRing(null, secondaryText)
                    Spacer(Modifier.width(20.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Not enough data", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text(display.reason, style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                    }
                }
                null -> {
                    ScoreRing(null)
                    Spacer(Modifier.width(20.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("No readings yet", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text("Take the 30-second test, or start a live recording on the Tremor tab.",
                            style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                    }
                }
            }
        }
        if (recent.size >= 2) {
            TrendChart(recent, model.usual, recentDoses)
            Row {
                Text(recentLabel, style = MaterialTheme.typography.labelMedium, color = secondaryText)
                Spacer(Modifier.weight(1f))
                if (model.usual != null) Text("‒ ‒  Your usual", style = MaterialTheme.typography.labelMedium, color = secondaryText)
            }
        }
    }
}

@Composable
private fun Detail(title: String, value: String) {
    Column {
        Text(title, style = MaterialTheme.typography.labelMedium, color = secondaryText)
        Text(value, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
    }
}

/** This week's average against last week's. */
private class WeekCompare(val thisWeek: Double, val lastWeek: Double) {
    companion object {
        fun of(t: Timeline?): WeekCompare? {
            t ?: return null
            val now = Instant.now()
            fun avg(from: Instant, to: Instant): Double? {
                val s = t.points.filter { !it.at.isBefore(from) && it.at.isBefore(to) && it.result.status == ScoreStatus.OK }
                    .mapNotNull { it.result.tremorScore }
                return if (s.isEmpty()) null else s.average()
            }
            val weekAgo = now.minusSeconds(7 * 86_400L)
            val a = avg(weekAgo, now) ?: return null
            val b = avg(weekAgo.minusSeconds(7 * 86_400L), weekAgo) ?: return null
            return WeekCompare(a, b)
        }
    }

    val cmp get() = UsualComparison.of(thisWeek, lastWeek)
    val sentence get() = when (cmp) {
        UsualComparison.HIGHER -> "Your tremor has been higher this week than last week."
        UsualComparison.LOWER -> "Your tremor has been lower this week than last week."
        else -> "Your tremor this week has been about the same as last week."
    }
}

@Composable
private fun WeekCard(week: WeekCompare) {
    KCard {
        CardHeader("Tremor", Icons.Filled.GraphicEq, detail = "Weekly average")
        Text(week.sentence, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        WeekBar("This week", week.thisWeek, week.cmp?.tint ?: Kc.Teal)
        WeekBar("Last week", week.lastWeek, Kc.Gray.copy(alpha = 0.5f))
    }
}

@Composable
private fun WeekBar(label: String, v: Double, tint: Color) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.Bottom) {
            Text("${v.roundToInt()}", fontSize = 22.sp, fontWeight = FontWeight.Bold)
            Text(" avg", style = MaterialTheme.typography.labelMedium, color = secondaryText)
            Spacer(Modifier.weight(1f))
            Text(label, style = MaterialTheme.typography.labelMedium, color = secondaryText)
        }
        BoxWithConstraints(Modifier.fillMaxWidth().height(10.dp)) {
            Box(Modifier.width(maxOf(12.dp, maxWidth * (v / 100).toFloat().coerceIn(0f, 1f))).fillMaxHeight()
                .clip(RoundedCornerShape(50)).background(tint))
        }
    }
}

@Composable
private fun DoseCard(doses: List<DoseEvent>, next: Pair<String, Instant>?, log: () -> Unit) {
    val zone = ZoneId.systemDefault()
    val today = doses.filter { it.takenAt.atZone(zone).toLocalDate() == LocalDate.now(zone) }.sortedBy { it.takenAt }
    KCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconTile(Icons.Filled.Medication, Kc.Indigo)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                val last = today.lastOrNull()
                if (last != null) {
                    Text(last.label, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text("Last taken ${last.takenAt.shortAgo().lowercase()}", style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                } else {
                    Text("No dose logged today", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text("Logging doses shows how tremor follows them", style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                }
            }
            FilledIconButton(log, colors = IconButtonDefaults.filledIconButtonColors(containerColor = Kc.Indigo)) {
                Icon(Icons.Filled.Add, "Log dose", tint = Color.White)
            }
        }
        DayStrip(today.map { it.takenAt })
        if (next != null) {
            HorizontalDivider()
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.Schedule, null, tint = secondaryText, modifier = Modifier.padding(end = 6.dp))
                Text("Next", color = secondaryText, style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.weight(1f))
                Text("${next.first} at ${next.second.local(shortTime)}", style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.Medium)
            }
        }
        val tags = today.lastOrNull()?.tags.orEmpty()
        if (tags.isNotEmpty()) {
            Text(tags.joinToString(" · ") { it.title }, style = MaterialTheme.typography.bodySmall, color = secondaryText)
        }
    }
}

/** A tappable row with an icon tile, title and subtitle. */
@Composable
fun RowCard(icon: ImageVector, tint: Color, title: String, subtitle: String, onClick: (() -> Unit)? = null) {
    Surface(
        shape = RoundedCornerShape(22.dp), color = MaterialTheme.colorScheme.surfaceContainer,
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp))
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier),
    ) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            IconTile(icon, tint)
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = secondaryText)
            }
            if (onClick != null) Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = secondaryText)
        }
    }
}

@Composable
private fun QueueRow(model: AppModel) {
    val scope = rememberCoroutineScope()
    Surface(shape = RoundedCornerShape(22.dp), color = MaterialTheme.colorScheme.surfaceContainer) {
        Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.Sync, null, tint = Kc.Orange)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text("${model.pendingUploads} waiting to upload", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                Text("Saved on this phone. They'll send when the server is back.", style = MaterialTheme.typography.bodySmall,
                    color = secondaryText, textAlign = TextAlign.Start)
            }
            OutlinedButton({ scope.launch { model.sendPending() } }) { Text("Retry") }
        }
    }
}
