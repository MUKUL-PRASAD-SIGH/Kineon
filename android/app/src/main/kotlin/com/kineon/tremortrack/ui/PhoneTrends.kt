package com.kineon.tremortrack.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ShowChart
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.LivePhoneDay
import java.io.IOException
import java.time.DayOfWeek
import java.time.Instant
import java.time.ZoneOffset
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle as DateTextStyle
import java.time.temporal.TemporalAdjusters
import java.util.Locale
import kotlin.math.roundToInt

private val weekLabel = DateTimeFormatter.ofPattern("d MMM")
private val monthLabel = DateTimeFormatter.ofPattern("MMM yyyy")
private val seriesColors = listOf(Color(0xFF009786), Color(0xFF7466E2), Color(0xFFD07821), Color(0xFFC44C84))

@Composable
internal fun PhoneTrends(
    days: List<LivePhoneDay>,
    now: Instant,
    token: String?,
    patientId: String?,
    loadIllustrativeHistory: suspend () -> List<LivePhoneDay>,
) {
    val date = now.atOffset(ZoneOffset.UTC).toLocalDate()
    val monday = date.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
    val month = YearMonth.from(date)
    var monthly by remember { mutableStateOf(false) }
    var illustrativeDays by remember(token, patientId, date) { mutableStateOf(emptyList<LivePhoneDay>()) }
    LaunchedEffect(token, patientId, date) {
        illustrativeDays = try {
            loadIllustrativeHistory()
        } catch (_: IOException) {
            emptyList()
        }
    }
    val recordedDates = remember(days) { days.map { it.day }.toSet() }
    val pastIllustrativeDays = remember(illustrativeDays, recordedDates, date) {
        illustrativeDays.filter { it.day < date.toString() && it.day !in recordedDates }
    }
    val series = remember(days, pastIllustrativeDays, monday, month, monthly) {
        val byDate = (pastIllustrativeDays + days).associateBy { it.day }
        List(4) { index ->
            if (monthly) {
                val period = month.minusMonths(index.toLong())
                List(period.lengthOfMonth()) { day -> byDate[period.atDay(day + 1).toString()] }
            } else {
                val start = monday.minusWeeks(index.toLong())
                List(7) { day -> byDate[start.plusDays(day.toLong()).toString()] }
            }
        }
    }
    val current = series.first().filterNotNull().filter { it.day in recordedDates }
    val recorded = current.sumOf { it.windows }
    val scored = current.sumOf { it.scoredWindows }
    val average = if (scored > 0) current.sumOf { (it.averageScore ?: 0.0) * it.scoredWindows } / scored else null
    val low = current.mapNotNull { it.minScore }.minOrNull()
    val high = current.mapNotNull { it.maxScore }.maxOrNull()
    KCard {
        CardHeader(if (monthly) "Monthly tremor trends" else "Weekly tremor trends", Icons.AutoMirrored.Filled.ShowChart, Kc.Indigo)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(!monthly, { monthly = false }, { Text("Weekly") })
            FilterChip(monthly, { monthly = true }, { Text("Monthly") })
        }
        Text(if (monthly) "Daily average score out of 100 · calendar months (UTC)"
            else "Daily average score out of 100 · weeks start Monday (UTC)", color = secondaryText)
        if (pastIllustrativeDays.isNotEmpty()) {
            Text("Includes illustrative history", style = MaterialTheme.typography.labelMedium, color = secondaryText)
        }
        if (series.none { period -> period.any { it?.averageScore != null } }) {
            Text("Waiting for scored live windows to plot.", color = secondaryText)
        } else {
            TrendScoreChart(series, monthly)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                series.forEachIndexed { index, period ->
                    val start = monday.minusWeeks(index.toLong())
                    val name = when {
                        monthly -> monthLabel.format(month.minusMonths(index.toLong()))
                        index == 0 -> "This week"
                        else -> "${weekLabel.format(start)}–${weekLabel.format(start.plusDays(6))}"
                    }
                    val suffix = if (period.none { it?.averageScore != null }) " · no scores" else ""
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("●", color = seriesColors[index], style = MaterialTheme.typography.labelMedium)
                        Text("$name$suffix", style = MaterialTheme.typography.labelMedium, color = secondaryText)
                    }
                }
            }
        }
        if (recorded > 0) {
            val period = if (monthly) "this month" else "this week"
            Text("$scored of $recorded sensor windows scored $period", style = MaterialTheme.typography.titleSmall)
            if (average != null && low != null && high != null) {
                Text("Average ${average.roundToInt()} · range ${low.roundToInt()}–${high.roundToInt()}", color = secondaryText)
            }
        }
    }
}

@Composable
private fun TrendScoreChart(series: List<List<LivePhoneDay?>>, monthly: Boolean) {
    val measurer = rememberTextMeasurer()
    val muted = secondaryText
    val axis = TextStyle(color = muted, fontSize = 10.sp)
    val chartDescription = if (monthly) "Daily average tremor scores for four calendar months"
        else "Daily average tremor scores for four calendar weeks"
    val labels = if (monthly) listOf(1, 5, 10, 15, 20, 25, 31).map { (it - 1) to it.toString() }
        else DayOfWeek.entries.mapIndexed { index, day -> index to day.getDisplayName(DateTextStyle.SHORT, Locale.getDefault()) }
    Canvas(Modifier.fillMaxWidth().height(172.dp).semantics { contentDescription = chartDescription }) {
        val left = 25.dp.toPx()
        val right = size.width - 10.dp.toPx()
        val top = 10.dp.toPx()
        val bottom = size.height - 22.dp.toPx()
        fun x(day: Int) = left + day * (right - left) / (if (monthly) 30 else 6)
        fun y(score: Double) = bottom - score.coerceIn(0.0, 100.0).toFloat() * (bottom - top) / 100

        for (value in listOf(0, 25, 50, 75, 100)) {
            val at = y(value.toDouble())
            drawLine(muted.copy(alpha = 0.22f), Offset(left, at), Offset(right, at), 1.dp.toPx())
            val label = measurer.measure("$value", axis)
            drawText(label, topLeft = Offset(0f, at - label.size.height / 2f))
        }
        for ((i, text) in labels) {
            val label = measurer.measure(text, axis)
            drawText(label, topLeft = Offset(x(i) - label.size.width / 2f, bottom + 4.dp.toPx()))
        }
        for (index in series.indices.reversed()) {
            val color = seriesColors[index]
            var previous: Offset? = null
            series[index].forEachIndexed { day, reading ->
                val point = reading?.averageScore?.let { Offset(x(day), y(it)) }
                if (point != null) {
                    previous?.let { drawLine(color, it, point, 2.dp.toPx()) }
                    drawCircle(color, 3.dp.toPx(), point)
                }
                previous = point
            }
        }
    }
}
