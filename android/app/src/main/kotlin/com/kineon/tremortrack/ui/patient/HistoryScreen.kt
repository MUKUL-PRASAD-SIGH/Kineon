// The Tremor tab: a live accelerometer waveform at the top, whose 10-second windows are scored and added to the history
// below it (the recording is shaded on the history chart). Then tremor after doses, by time of day, and the medication
// log. Both can be exported as a PDF or chart image. Twin of HistoryView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ShowChart
import androidx.compose.material.icons.filled.FiberManualRecord
import androidx.compose.material.icons.filled.Image
import androidx.compose.material.icons.filled.Medication
import androidx.compose.material.icons.filled.PictureAsPdf
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.LivePhoneDay
import com.kineon.tremorkit.ScoreDisplay
import com.kineon.tremorkit.ScoreStatus
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.UsualComparison
import com.kineon.tremortrack.AppModel
import com.kineon.tremortrack.LiveTremor
import com.kineon.tremortrack.ReportExport
import com.kineon.tremortrack.TremorReportData
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Duration
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.roundToInt

private enum class Span(val label: String, val seconds: Long) { DAY("D", 86_400), WEEK("W", 7 * 86_400), MONTH("M", 30 * 86_400) }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HistoryScreen(model: AppModel, modifier: Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val zone = ZoneId.systemDefault()
    var range by rememberSaveable { mutableStateOf(Span.WEEK) }
    var selectedAt by remember { mutableStateOf<Instant?>(null) }
    var menu by remember { mutableStateOf(false) }
    var refreshing by remember { mutableStateOf(false) }

    val now = Instant.now()
    val since = now.minusSeconds(range.seconds)
    val timeline = model.timeline
    val points = timeline?.points.orEmpty().mapNotNull { p ->
        val s = p.result.tremorScore
        if (p.at.isBefore(since) || p.result.status != ScoreStatus.OK || s == null) null
        else ChartPoint(p.at, s, p.result.bandLow, p.result.bandHigh)
    }.sortedBy { it.at }
    val plotted = plotted(points, range, zone)
    val selected = selectedAt?.let { s -> plotted.minByOrNull { abs(Duration.between(it.at, s).toMillis()) } }
    val doses = timeline?.doses.orEmpty().filter { !it.takenAt.isBefore(since) }.sortedByDescending { it.takenAt }
    val withheld = timeline?.points.orEmpty().count { !it.at.isBefore(since) && it.result.status != ScoreStatus.OK }
    val average = if (points.isEmpty()) null else points.map { it.score }.average()
    val dayMonth = DateTimeFormatter.ofPattern("d MMM")
    val rangeText = if (range == Span.DAY) "Last 24 hours" else "${since.local(dayMonth)} – ${now.local(dayMonth)}"
    val live = model.live
    val liveSpan = live.session?.takeIf { !it.start.isBefore(since) }?.let { s ->
        val end = s.end ?: now
        s.start to maxOf(end, s.start.plusSeconds(range.seconds / 150))
    }

    // Average score by hours since the most recent dose (within 6 hours).
    val doseTimes = timeline?.doses.orEmpty().map { it.takenAt }.sorted()
    val afterDose = points.mapNotNull { p ->
        val last = doseTimes.lastOrNull { !it.isAfter(p.at) } ?: return@mapNotNull null
        val h = Duration.between(last, p.at).toHours().toInt()
        if (h < 6) h to p.score else null
    }.groupBy({ it.first }, { it.second }).map { (h, v) -> h to v.average() }.sortedBy { it.first }
    // Average score per three-hour block of the day.
    val pattern = points.groupBy { it.at.atZone(zone).hour / 3 }
        .map { (k, v) -> k * 3 to v.map { it.score }.average() }.sortedBy { it.first }

    fun export(kind: ReportExport.Kind) {
        val data = TremorReportData(
            patientName = model.account?.name, patientId = model.patientId ?: "unknown", session = live.snapshot(),
            simulated = live.simulated && live.session != null, history = points.map { it.at to it.score },
            historyLabel = rangeText, doses = doses.map { it.takenAt }, usual = model.usual,
            illustrative = timeline?.illustrative == true,
        )
        val file = ReportExport.file(context, data, kind)
        if (file != null) ReportExport.share(context, file, kind)
        else Toast.makeText(context, "Couldn't create the export", Toast.LENGTH_SHORT).show()
    }

    Washed {
        PullToRefreshBox(refreshing, { scope.launch { refreshing = true; model.refresh(); refreshing = false } },
            modifier.fillMaxSize().statusBarsPadding()) {
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
                    Text("Tremor", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold,
                        modifier = Modifier.weight(1f).padding(start = 4.dp))
                    Box {
                        IconButton({ menu = true }, enabled = live.state != LiveTremor.State.RUNNING) {
                            Icon(Icons.Filled.Share, "Export")
                        }
                        DropdownMenu(menu, { menu = false }) {
                            DropdownMenuItem({ Text("PDF Report") }, { menu = false; export(ReportExport.Kind.PDF) },
                                leadingIcon = { Icon(Icons.Filled.PictureAsPdf, null) })
                            DropdownMenuItem({ Text("Chart Image") }, { menu = false; export(ReportExport.Kind.IMAGE) },
                                leadingIcon = { Icon(Icons.Filled.Image, null) })
                        }
                    }
                }

                LiveCard(model)

                val patientId = model.patientId
                val token = model.serverSession.token
                if (!model.onDeviceDemo && patientId != null && token != null) {
                    val trendDays = remember(timeline) {
                        timeline?.points.orEmpty()
                            .groupBy { it.at.atOffset(ZoneOffset.UTC).toLocalDate() }
                            .map { (day, readings) ->
                                val scores = readings.mapNotNull { reading ->
                                    reading.result.tremorScore.takeIf { reading.result.status == ScoreStatus.OK }
                                }
                                LivePhoneDay(
                                    day.toString(), readings.size, scores.size,
                                    if (scores.isEmpty()) null else scores.average(), scores.minOrNull(), scores.maxOrNull(),
                                )
                            }
                    }
                    PhoneTrends(trendDays, now, token, patientId) {
                        model.serverSession.illustrativeLiveTrends(patientId)
                    }
                }

                SectionTitle("History")
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                    Span.entries.forEachIndexed { i, s ->
                        SegmentedButton(range == s, { range = s; selectedAt = null },
                            SegmentedButtonDefaults.itemShape(i, Span.entries.size)) { Text(s.label) }
                    }
                }

                KCard {
                    Column {
                        Text(if (selected == null || range != Span.DAY) "AVERAGE" else "READING",
                            style = MaterialTheme.typography.labelMedium, color = secondaryText, fontWeight = FontWeight.SemiBold)
                        BigValue(selected?.score?.roundToInt()?.toString() ?: fmt(average), "/ 100")
                        Text(selected?.at?.local(DateTimeFormatter.ofPattern("EEEE HH:mm")) ?: rangeText,
                            style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                        if (selected == null && points.isNotEmpty()) {
                            Text("${points.size} readings · lowest ${fmt(points.minOf { it.score })} · highest ${fmt(points.maxOf { it.score })}" +
                                if (withheld > 0) " · $withheld not enough data" else "",
                                style = MaterialTheme.typography.labelMedium, color = secondaryText, modifier = Modifier.padding(top = 2.dp))
                        }
                    }
                    if (points.isEmpty()) {
                        Column(Modifier.fillMaxWidth().height(220.dp), horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center) {
                            Icon(Icons.AutoMirrored.Filled.ShowChart, null, tint = secondaryText, modifier = Modifier.size(40.dp))
                            Text("No readings", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                            Text("Readings from live recordings and the phone test appear here.", color = secondaryText,
                                textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium)
                        }
                    } else {
                        HistoryChart(plotted, since, now, model.usual, liveSpan,
                            if (range == Span.DAY) doses.map { it.takenAt } else emptyList(), selected, { selectedAt = it })
                        Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
                            Legend(Kc.Teal, "Tremor")
                            if (range == Span.DAY && doses.isNotEmpty()) Legend(Kc.Indigo, "Dose")
                            if (model.usual != null) Text("‒ ‒  Your usual", style = MaterialTheme.typography.labelMedium, color = secondaryText)
                            if (liveSpan != null) Legend(Kc.Red.copy(alpha = 0.5f), "Live")
                        }
                    }
                }

                SectionTitle("Daily summary")
                DailySummaryCards(model, com.kineon.tremorkit.AccountRole.PATIENT)

                if (afterDose.size >= 3) {
                    SectionTitle("After a dose")
                    KCard {
                        val low = afterDose.minBy { it.second }
                        val high = afterDose.maxBy { it.second }
                        fun label(h: Int) = if (h == 0) "0–1 h" else "$h–${h + 1} h"
                        Text("Lowest ${label(low.first)} after a dose, highest ${label(high.first)} after",
                            style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text("Average score by time since your last dose", style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                        BarChart(afterDose.map { (h, v) -> Bar(label(h), v, if (UsualComparison.of(v, model.usual) == UsualComparison.HIGHER) Kc.Orange else Kc.Indigo) },
                            model.usual, max(50.0, afterDose.maxOf { it.second } + 12), showValues = true)
                        Text("A rise before the next dose is worth showing your neurologist.",
                            style = MaterialTheme.typography.bodySmall, color = secondaryText)
                    }
                }

                if (range != Span.DAY && pattern.size >= 3) {
                    SectionTitle("By time of day")
                    KCard {
                        val hourFmt = DateTimeFormatter.ofPattern("h a")
                        fun label(h: Int) = LocalTime.of(h, 0).format(hourFmt).lowercase()
                        val peak = pattern.maxBy { it.second }
                        Text("Highest around ${label(peak.first)}", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text("Average score for each part of the day", style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                        BarChart(pattern.map { (h, v) -> Bar(label(h), v, if (UsualComparison.of(v, model.usual) == UsualComparison.HIGHER) Kc.Orange else Kc.Teal) },
                            model.usual, max(50.0, pattern.maxOf { it.second } + 10), showValues = false)
                    }
                }

                if (doses.isNotEmpty()) {
                    SectionTitle("Medication")
                    KCard {
                        doses.take(8).forEachIndexed { i, d ->
                            if (i > 0) HorizontalDivider(Modifier.padding(start = 44.dp))
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                IconTile(Icons.Filled.Medication, Kc.Indigo, 32.dp)
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(d.label, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                                    if (d.tags.isNotEmpty()) Text(d.tags.joinToString(" · ") { it.title },
                                        style = MaterialTheme.typography.labelMedium, color = secondaryText)
                                }
                                Text(d.takenAt.local(DateTimeFormatter.ofPattern("EEE HH:mm")), color = secondaryText,
                                    style = MaterialTheme.typography.bodyMedium)
                            }
                        }
                    }
                }

                if (timeline?.illustrative == true) IllustrativeNote()
                Disclaimer(Modifier.padding(top = 4.dp))
            }
        }
    }
}

private fun fmt(v: Double?) = v?.roundToInt()?.toString() ?: "–"

/** Raw readings for a day, 4-hour averages for a week, daily averages for a month. */
private fun plotted(points: List<ChartPoint>, range: Span, zone: ZoneId): List<ChartPoint> {
    val block = when (range) { Span.DAY -> 0L; Span.WEEK -> 4 * 3600L; Span.MONTH -> 86_400L }
    if (block == 0L) return points
    return points.groupBy { p ->
        val tz = zone.rules.getOffset(p.at).totalSeconds
        floor((p.at.epochSecond + tz).toDouble() / block).toLong()
    }.map { (k, v) ->
        val tz = zone.rules.getOffset(v.first().at).totalSeconds
        ChartPoint(Instant.ofEpochSecond(k * block - tz + block / 2), v.map { it.score }.average(),
            v.minOf { it.score }, v.maxOf { it.score })
    }.sortedBy { it.at }
}

@Composable
private fun Legend(color: Color, text: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(7.dp).clip(CircleShape).background(color))
        Spacer(Modifier.width(4.dp))
        Text(text, style = MaterialTheme.typography.labelMedium, color = secondaryText)
    }
}

/** The live recording: waveform, frequency, intensity and the latest 10-second score, with Start / Stop. */
@Composable
private fun LiveCard(model: AppModel) {
    val live = model.live
    val running = live.state == LiveTremor.State.RUNNING
    val view = LocalView.current
    DisposableEffect(running) {
        view.keepScreenOn = running
        onDispose { view.keepScreenOn = false }
    }
    val elapsed by produceState(0L, running, live.session?.start) {
        while (running) {
            value = live.session?.let { Duration.between(it.start, Instant.now()).seconds } ?: 0L
            delay(500)
        }
    }

    KCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.FiberManualRecord, null, tint = Kc.Red, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(6.dp))
            Text("Live", color = Kc.Red, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.weight(1f))
            if (running) {
                Text("● %d:%02d".format(elapsed / 60, elapsed % 60), color = Kc.Red, fontWeight = FontWeight.SemiBold,
                    style = MaterialTheme.typography.bodySmall)
            } else if (live.simulated) {
                Text("Simulated signal", color = Kc.Orange, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodySmall)
            }
        }

        Box(contentAlignment = Alignment.Center) {
            Waveform(live.trace, running, Modifier.height(140.dp))
            if (live.state == LiveTremor.State.IDLE) {
                Text("Rest your forearm on a table or your leg and hold the phone in the hand you're testing.",
                    color = secondaryText, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(horizontal = 24.dp))
            }
        }

        Row(Modifier.padding(vertical = 2.dp)) {
            Metric("Frequency", live.frequencyHz?.let { "%.1f".format(it) } ?: "–", "Hz", Modifier.weight(1f))
            Metric("Intensity", live.intensityMg?.roundToInt()?.toString() ?: "–", "mg", Modifier.weight(1f))
            Metric("Score", lastScore(live), "/ 100", Modifier.weight(1f))
        }

        val scores = live.session?.scores.orEmpty()
        if (scores.isNotEmpty()) {
            val scroll = rememberScrollState()
            androidx.compose.runtime.LaunchedEffect(scores.size) { scroll.animateScrollTo(scroll.maxValue) }
            Row(Modifier.horizontalScroll(scroll), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                for (w in scores) Chip(w, model.usual)
            }
        }

        val full = Modifier.fillMaxWidth().height(48.dp)
        if (running) {
            OutlinedButton({ live.stop() }, full) {
                Icon(Icons.Filled.Stop, null, tint = Kc.Red)
                Spacer(Modifier.width(6.dp))
                Text("Stop", color = Kc.Red, fontWeight = FontWeight.SemiBold)
            }
        } else {
            Button({ model.patientId?.let { live.start(it) } }, full, enabled = model.patientId != null,
                colors = ButtonDefaults.buttonColors(containerColor = Kc.Red)) {
                Icon(Icons.Filled.FiberManualRecord, null)
                Spacer(Modifier.width(6.dp))
                Text(if (live.state == LiveTremor.State.STOPPED) "Record Again" else "Start Live Recording", fontWeight = FontWeight.SemiBold)
            }
        }
        Text(
            if (live.state == LiveTremor.State.STOPPED) "This recording is shaded in your history below. Use Export to share it as a PDF or chart."
            else "Every 10 seconds is scored and added to your history below.",
            style = MaterialTheme.typography.bodySmall, color = secondaryText,
        )
    }
}

private fun lastScore(live: LiveTremor): String {
    val w = live.session?.scores?.lastOrNull() ?: return if (live.state == LiveTremor.State.RUNNING) "…" else "–"
    val d = w.result?.let { ScoreDisplay.of(it, Source.PHONE) }
    return if (d is ScoreDisplay.Score) "${d.value.roundToInt()}" else "–"
}

@Composable
private fun Metric(title: String, value: String, unit: String, modifier: Modifier) {
    Column(modifier) {
        Text(title, style = MaterialTheme.typography.labelMedium, color = secondaryText)
        Row(verticalAlignment = Alignment.Bottom) {
            Text(value, fontSize = 24.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.width(2.dp))
            Text(unit, style = MaterialTheme.typography.labelMedium, color = secondaryText, modifier = Modifier.padding(bottom = 3.dp))
        }
    }
}

/** One scored window: its score, "Saved" if queued, or "No data" for a refusal. Never a zero for a refusal. */
@Composable
private fun Chip(w: LiveTremor.WindowScore, usual: Double?) {
    val d = w.result?.let { ScoreDisplay.of(it, Source.PHONE) }
    val (text, tint) = when {
        w.queued -> "Saved" to Kc.Orange
        d is ScoreDisplay.Score -> "${d.value.roundToInt()}" to (UsualComparison.of(d.value, usual)?.tint ?: Kc.Teal)
        else -> "No data" to Kc.Gray
    }
    Column(
        Modifier.clip(RoundedCornerShape(10.dp)).background(tint.copy(alpha = 0.14f)).padding(horizontal = 10.dp, vertical = 5.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(text, color = tint, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodySmall)
        Text(w.at.local(DateTimeFormatter.ofPattern("HH:mm:ss")), fontSize = 9.sp, color = secondaryText)
    }
}
