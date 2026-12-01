// Charts drawn with Compose Canvas (no chart library), so the live waveform can redraw many times a second.
// Twins of TrendChart, ScoreRing and the history / bar charts in Components.swift and HistoryView.swift.
package com.kineon.tremortrack.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremortrack.LiveTremor
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

private val dash = PathEffect.dashPathEffect(floatArrayOf(8f, 10f))

/** An activity-style ring: the arc fills to the score out of 100, with the number in the middle. "–" when there is none. */
@Composable
fun ScoreRing(score: Double?, tint: Color = Kc.Teal, size: Dp = 116.dp, lineWidth: Dp = 13.dp) {
    val target = ((score ?: 0.0) / 100).toFloat().coerceIn(0.004f, 1f)
    val sweep by animateFloatAsState(target, spring(), label = "ring")
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(size)) {
            val w = lineWidth.toPx()
            val arc = Size(this.size.width - w, this.size.height - w)
            val tl = Offset(w / 2, w / 2)
            drawArc(tint.copy(alpha = 0.15f), 0f, 360f, false, tl, arc, style = Stroke(w))
            if (score != null) {
                drawArc(Brush.sweepGradient(listOf(tint.copy(alpha = 0.55f), tint)), -90f, 360f * sweep, false, tl, arc,
                    style = Stroke(w, cap = StrokeCap.Round))
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(score?.roundToInt()?.toString() ?: "–", fontSize = (size.value * 0.32f).sp, fontWeight = FontWeight.Bold)
            Text("of 100", style = MaterialTheme.typography.labelSmall, color = secondaryText)
        }
    }
}

private fun Instant.ms() = toEpochMilli().toDouble()

/** Scores as a line over a soft fill, with the usual level dashed and doses as thin marks. */
@Composable
fun TrendChart(points: List<Pair<Instant, Double>>, usual: Double?, doses: List<Instant> = emptyList(),
               tint: Color = Kc.Teal, height: Dp = 90.dp) {
    val muted = secondaryText
    Canvas(Modifier.fillMaxWidth().height(height).semantics { contentDescription = "Tremor scores over time" }) {
        if (points.size < 2) return@Canvas
        val t0 = points.first().first.ms()
        val t1 = max(t0 + 1, points.last().first.ms())
        fun x(t: Instant) = ((t.ms() - t0) / (t1 - t0) * size.width).toFloat()
        fun y(v: Double) = (size.height - v / 100 * size.height).toFloat()
        for (d in doses) {
            val xx = x(d)
            if (xx in 0f..size.width) drawLine(Kc.Indigo.copy(alpha = 0.35f), Offset(xx, 0f), Offset(xx, size.height), 2f)
        }
        val line = Path()
        points.forEachIndexed { i, (t, v) -> if (i == 0) line.moveTo(x(t), y(v)) else line.lineTo(x(t), y(v)) }
        val area = Path().apply {
            addPath(line)
            lineTo(x(points.last().first), size.height)
            lineTo(x(points.first().first), size.height)
            close()
        }
        drawPath(area, Brush.verticalGradient(listOf(tint.copy(alpha = 0.32f), tint.copy(alpha = 0.02f))))
        drawPath(line, tint, style = Stroke(2.5.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        val last = points.last()
        drawCircle(tint, 5.dp.toPx(), Offset(x(last.first), y(last.second)))
        drawCircle(Color.White, 2.dp.toPx(), Offset(x(last.first), y(last.second)))
        if (usual != null) drawLine(muted.copy(alpha = 0.7f), Offset(0f, y(usual)), Offset(size.width, y(usual)), 2f, pathEffect = dash)
    }
}

data class ChartPoint(val at: Instant, val score: Double, val low: Double?, val high: Double?)

/**
 * The history chart: readings over [from, to], split where there is a long gap, the usual level dashed, the live
 * recording shaded red, doses as indigo lines, and a tapped point with its likely range.
 */
@Composable
fun HistoryChart(
    points: List<ChartPoint>, from: Instant, to: Instant, usual: Double?, live: Pair<Instant, Instant>?,
    doses: List<Instant>, selected: ChartPoint?, onSelect: (Instant?) -> Unit, height: Dp = 230.dp,
) {
    val measurer = rememberTextMeasurer()
    val muted = secondaryText
    val axis = TextStyle(fontSize = 10.sp, color = muted)
    val gutter = 28.dp
    Canvas(
        Modifier.fillMaxWidth().height(height)
            .pointerInput(from, to) {
                val w = size.width - gutter.toPx()
                fun at(x: Float) = Instant.ofEpochMilli((from.ms() + (x / w).coerceIn(0f, 1f) * (to.ms() - from.ms())).toLong())
                detectTapGestures { onSelect(if (it.x > w) null else at(it.x)) }
            }
            .pointerInput(from, to) {
                val w = size.width - gutter.toPx()
                fun at(x: Float) = Instant.ofEpochMilli((from.ms() + (x / w).coerceIn(0f, 1f) * (to.ms() - from.ms())).toLong())
                detectDragGestures(onDragEnd = {}) { change, _ -> onSelect(at(change.position.x)) }
            }
            .semantics { contentDescription = "Tremor history chart" }
    ) {
        val w = size.width - gutter.toPx()
        val h = size.height - 6.dp.toPx()
        val top = 6.dp.toPx()
        val span = max(1.0, to.ms() - from.ms())
        fun x(t: Instant) = ((t.ms() - from.ms()) / span * w).toFloat()
        fun y(v: Double) = (top + h - v / 100 * h).toFloat()

        for (v in listOf(0, 50, 100)) {
            drawLine(muted.copy(alpha = 0.15f), Offset(0f, y(v.toDouble())), Offset(w, y(v.toDouble())), 1f)
            val m = measurer.measure("$v", axis)
            drawText(m, topLeft = Offset(w + 6.dp.toPx(), y(v.toDouble()) - m.size.height / 2f))
        }
        if (live != null) {
            val x0 = x(live.first).coerceIn(0f, w)
            val x1 = x(live.second).coerceIn(0f, w)
            drawRect(Kc.Red.copy(alpha = 0.12f), Offset(x0, top), Size(max(2f, x1 - x0), h))
            drawText(measurer.measure("Live", TextStyle(fontSize = 10.sp, color = Kc.Red, fontWeight = FontWeight.SemiBold)),
                topLeft = Offset(x0, 0f))
        }
        for (d in doses) {
            val xx = x(d)
            if (xx in 0f..w) {
                drawLine(Kc.Indigo.copy(alpha = 0.25f), Offset(xx, top), Offset(xx, top + h), 2f)
                drawCircle(Kc.Indigo, 3.dp.toPx(), Offset(xx, top + 3.dp.toPx()))
            }
        }
        // Runs split at gaps longer than 8 hours, so lines never join across days with no data.
        val runs = mutableListOf(mutableListOf<ChartPoint>())
        for ((i, p) in points.withIndex()) {
            if (i > 0 && Duration.between(points[i - 1].at, p.at).toHours() >= 8) runs.add(mutableListOf())
            runs.last().add(p)
        }
        for (run in runs) {
            if (run.isEmpty()) continue
            val line = Path()
            run.forEachIndexed { i, p -> if (i == 0) line.moveTo(x(p.at), y(p.score)) else line.lineTo(x(p.at), y(p.score)) }
            if (run.size == 1) {
                drawCircle(Kc.Teal, 3.dp.toPx(), Offset(x(run[0].at), y(run[0].score)))
                continue
            }
            val area = Path().apply {
                addPath(line); lineTo(x(run.last().at), top + h); lineTo(x(run.first().at), top + h); close()
            }
            drawPath(area, Brush.verticalGradient(listOf(Kc.Teal.copy(alpha = 0.3f), Kc.Teal.copy(alpha = 0.02f)), top, top + h))
            drawPath(line, Kc.Teal, style = Stroke(2.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
        if (usual != null) drawLine(muted.copy(alpha = 0.6f), Offset(0f, y(usual)), Offset(w, y(usual)), 2f, pathEffect = dash)
        if (selected != null) {
            val sx = x(selected.at)
            drawLine(muted.copy(alpha = 0.4f), Offset(sx, top), Offset(sx, top + h), 2f)
            if (selected.low != null && selected.high != null) {
                drawRoundRect(Kc.Teal.copy(alpha = 0.25f), Offset(sx - 4.dp.toPx(), y(selected.high)),
                    Size(8.dp.toPx(), max(2f, y(selected.low) - y(selected.high))), CornerRadius(4.dp.toPx()))
            }
            drawCircle(Kc.Teal, 5.dp.toPx(), Offset(sx, y(selected.score)))
        }
    }
}

data class Bar(val label: String, val value: Double, val tint: Color)

/** Bars with labels underneath, an optional value on top, and the usual level dashed. */
@Composable
fun BarChart(bars: List<Bar>, usual: Double?, yMax: Double, showValues: Boolean, height: Dp = 160.dp) {
    val measurer = rememberTextMeasurer()
    val muted = secondaryText
    val label = TextStyle(fontSize = 10.sp, color = muted)
    Canvas(Modifier.fillMaxWidth().height(height)) {
        if (bars.isEmpty()) return@Canvas
        val bottomPad = 16.dp.toPx()
        val topPad = if (showValues) 14.dp.toPx() else 4.dp.toPx()
        val h = size.height - bottomPad - topPad
        val slot = size.width / bars.size
        fun y(v: Double) = (topPad + h - v / yMax * h).toFloat()
        for ((i, b) in bars.withIndex()) {
            val bw = slot * 0.6f
            val x = i * slot + (slot - bw) / 2
            drawRoundRect(Brush.verticalGradient(listOf(b.tint.copy(alpha = 0.75f), b.tint), y(b.value), topPad + h),
                Offset(x, y(b.value)), Size(bw, topPad + h - y(b.value)), CornerRadius(6.dp.toPx()))
            val m = measurer.measure(b.label, label)
            drawText(m, topLeft = Offset(i * slot + (slot - m.size.width) / 2, size.height - m.size.height))
            if (showValues) {
                val v = measurer.measure("${b.value.roundToInt()}", label.copy(fontWeight = FontWeight.SemiBold))
                drawText(v, topLeft = Offset(i * slot + (slot - v.size.width) / 2, y(b.value) - v.size.height))
            }
        }
        if (usual != null) drawLine(muted.copy(alpha = 0.6f), Offset(0f, y(usual)), Offset(size.width, y(usual)), 2f, pathEffect = dash)
    }
}

/** A scrolling line of the last 10 seconds of signal. */
@Composable
fun Waveform(trace: List<Double>, active: Boolean, modifier: Modifier = Modifier) {
    val muted = secondaryText
    Canvas(
        modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp))
            .background(MaterialTheme.colorScheme.surfaceContainerHigh)
            .semantics { contentDescription = "Live tremor waveform" }
    ) {
        val mid = size.height / 2
        for (f in listOf(0.25f, 0.5f, 0.75f)) {
            drawLine(muted.copy(alpha = 0.15f), Offset(0f, size.height * f), Offset(size.width, size.height * f), 1f,
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(4f, 6f)))
        }
        if (trace.size < 2) {
            drawLine(muted.copy(alpha = if (active) 0.3f else 0.2f), Offset(0f, mid), Offset(size.width, mid), 3f)
            return@Canvas
        }
        val total = (LiveTremor.TRACE_SECONDS * LiveTremor.RATE).toInt()
        val peak = max(LiveTremor.STILL_MG * 4, (trace.maxOfOrNull { abs(it) } ?: 0.0) * 1.15)
        val dx = size.width / (total - 1)
        val offset = (total - trace.size) * dx
        val line = Path()
        trace.forEachIndexed { i, v ->
            val p = Offset(offset + i * dx, (mid - v / peak * mid).toFloat())
            if (i == 0) line.moveTo(p.x, p.y) else line.lineTo(p.x, p.y)
        }
        drawPath(line, Brush.horizontalGradient(listOf(Kc.Red.copy(alpha = 0.35f), Kc.Red), offset, size.width),
            style = Stroke(1.6.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

/** Today from midnight to midnight, with a dot per dose and a fill up to now. */
@Composable
fun DayStrip(doses: List<Instant>) {
    val zone = ZoneId.systemDefault()
    val start = LocalDate.now(zone).atStartOfDay(zone).toInstant()
    val track = MaterialTheme.colorScheme.surfaceContainerHigh
    val ring = MaterialTheme.colorScheme.surfaceContainer
    Column(verticalArrangement = Arrangement.spacedBy(4.dp),
        modifier = Modifier.semantics { contentDescription = "${doses.size} doses today" }) {
        Canvas(Modifier.fillMaxWidth().height(14.dp)) {
            fun x(t: Instant) = (size.width * min(1.0, max(0.0, (t.ms() - start.ms()) / 86_400_000.0))).toFloat()
            val cy = size.height / 2
            val bar = 6.dp.toPx()
            drawRoundRect(track, Offset(0f, cy - bar / 2), Size(size.width, bar), CornerRadius(bar / 2))
            drawRoundRect(Kc.Indigo.copy(alpha = 0.25f), Offset(0f, cy - bar / 2), Size(x(Instant.now()), bar), CornerRadius(bar / 2))
            for (d in doses) {
                drawCircle(ring, 7.dp.toPx(), Offset(x(d), cy))
                drawCircle(Kc.Indigo, 5.5.dp.toPx(), Offset(x(d), cy))
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            for (t in listOf("12 am", "6 am", "12 pm", "6 pm", "12 am")) {
                Text(t, style = MaterialTheme.typography.labelSmall, color = secondaryText.copy(alpha = 0.7f))
            }
        }
    }
}
