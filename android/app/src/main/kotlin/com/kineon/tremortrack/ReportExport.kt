// The exportable tremor report: the live recording's waveform and scores, then the history chart. Twin of TremorReport.swift.
// Drawn on the phone to a PDF or a PNG image and shared with the share sheet.
// It is not signed: the verified, signed report comes from the clinic dashboard (export with consent).
package com.kineon.tremortrack

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Picture
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import androidx.core.content.FileProvider
import com.kineon.tremorkit.ScoreDisplay
import com.kineon.tremorkit.ScoreStatus
import com.kineon.tremorkit.Source
import java.io.File
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.roundToInt

data class TremorReportData(
    val patientName: String?,
    val patientId: String,
    val session: LiveTremor.Session?,
    val simulated: Boolean,
    val history: List<Pair<Instant, Double>>,
    val historyLabel: String,
    val doses: List<Instant>,
    val usual: Double?,
    val illustrative: Boolean,
    val created: Instant = Instant.now(),
)

object ReportExport {
    enum class Kind(val ext: String, val mime: String) { PDF("pdf", "application/pdf"), IMAGE("png", "image/png") }

    private const val WIDTH = 612f
    private const val PAD = 36f
    private val teal = Color.rgb(15, 118, 110)
    private val indigo = Color.argb(77, 79, 70, 229)
    private val orange = Color.rgb(180, 83, 9)
    private val red = Color.rgb(185, 28, 28)
    private val gray = Color.rgb(107, 114, 128)
    private val zone = ZoneId.systemDefault()
    private val dateTime = DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withZone(zone)
    private val clock = DateTimeFormatter.ofLocalizedTime(FormatStyle.MEDIUM).withZone(zone)

    /** Renders the report to a file in cacheDir/exports and returns it, or null if that failed. */
    fun file(context: Context, data: TremorReportData, kind: Kind): File? = runCatching {
        val picture = Picture()
        val height = draw(picture.beginRecording(WIDTH.toInt(), 6000), data)
        picture.endRecording()
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val stamp = DateTimeFormatter.ofPattern("yyyy-MM-dd-HHmm").withZone(zone).format(data.created)
        val safeId = data.patientId.filter { it.isLetterOrDigit() || it == '-' }
        val out = File(dir, "Kineon-$safeId-$stamp.${kind.ext}")
        when (kind) {
            Kind.PDF -> {
                val doc = PdfDocument()
                val page = doc.startPage(PdfDocument.PageInfo.Builder(WIDTH.toInt(), height.toInt(), 1).create())
                page.canvas.drawPicture(picture)
                doc.finishPage(page)
                out.outputStream().use { doc.writeTo(it) }
                doc.close()
            }
            Kind.IMAGE -> {
                val scale = 3f
                val bmp = Bitmap.createBitmap((WIDTH * scale).toInt(), (height * scale).toInt(), Bitmap.Config.ARGB_8888)
                val c = Canvas(bmp)
                c.scale(scale, scale)
                c.drawPicture(picture)
                out.outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
                bmp.recycle()
            }
        }
        out
    }.getOrNull()

    fun share(context: Context, file: File, kind: Kind) {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = kind.mime
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(send, "Share tremor report").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** Text for one live window, as in the report's list. */
    fun scoreText(w: LiveTremor.WindowScore): String {
        if (w.queued) return "Saved on phone, not yet scored"
        val r = w.result ?: return "Not scored"
        return when (val d = ScoreDisplay.of(r, Source.PHONE)) {
            is ScoreDisplay.Score -> "Score ${d.value.roundToInt()}" +
                if (d.low != null && d.high != null) " (likely ${d.low!!.roundToInt()}–${d.high!!.roundToInt()})" else ""
            is ScoreDisplay.NotEnoughData -> "Not enough data: ${d.reason}"
        }
    }

    /** Keeps the shape of a long signal: for each bucket, the sample furthest from zero. */
    fun downsample(x: List<Double>, n: Int, rate: Double = LiveTremor.RATE): List<Pair<Double, Double>> {
        if (x.size <= n) return x.mapIndexed { i, v -> i / rate to v }
        val size = x.size.toDouble() / n
        return (0 until n).map { i ->
            val lo = (i * size).toInt()
            val hi = minOf(x.size, ((i + 1) * size).toInt()).coerceAtLeast(lo + 1)
            val v = x.subList(lo, hi).maxByOrNull { abs(it) } ?: 0.0
            lo / rate to v
        }
    }

    // Drawing, in PDF points (1/72 inch) on a page 612 wide. Returns the height used.

    private fun text(size: Float, color: Int = Color.BLACK, bold: Boolean = false) = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = size
        this.color = color
        typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
    }

    private fun stroke(color: Int, width: Float, dash: Boolean = false) = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        this.color = color
        strokeWidth = width
        if (dash) pathEffect = DashPathEffect(floatArrayOf(3f, 3f), 0f)
    }

    /** Draws wrapped text and returns the new y. */
    private fun Canvas.wrapped(s: String, x: Float, y: Float, width: Float, p: Paint): Float {
        var line = ""
        var yy = y
        for (word in s.split(" ")) {
            val trial = if (line.isEmpty()) word else "$line $word"
            if (p.measureText(trial) > width && line.isNotEmpty()) {
                drawText(line, x, yy, p); yy += p.textSize * 1.3f; line = word
            } else line = trial
        }
        if (line.isNotEmpty()) { drawText(line, x, yy, p); yy += p.textSize * 1.3f }
        return yy
    }

    private fun draw(c: Canvas, d: TremorReportData): Float {
        c.drawColor(Color.WHITE)
        val right = WIDTH - PAD
        val inner = right - PAD
        var y = PAD + 18f
        c.drawText("Kineon tremor report", PAD, y, text(22f, bold = true))
        val created = dateTime.format(d.created)
        val small = text(11f, gray)
        c.drawText(created, right - small.measureText(created), y - 8f, small)
        y += 18f
        c.drawText(listOfNotNull(d.patientName, "Patient ID ${d.patientId}").joinToString(" · "), PAD, y, text(12f, gray))
        y += 24f

        if (d.simulated) {
            c.drawText("Live recording uses a SIMULATED signal (no usable motion sensor on this device).", PAD, y, text(11f, orange, true)); y += 16f
        }
        if (d.illustrative) {
            c.drawText("History is ILLUSTRATIVE data from an invented demo patient.", PAD, y, text(11f, orange, true)); y += 16f
        }
        if (d.simulated || d.illustrative) y += 8f

        val s = d.session
        if (s != null && s.signal.isNotEmpty()) y = liveSection(c, s, y, inner) + 18f

        // History
        c.drawText("Tremor history", PAD, y, text(15f, bold = true))
        c.drawText(d.historyLabel, PAD + text(15f, bold = true).measureText("Tremor history") + 8f, y, small)
        y += 12f
        if (d.history.isEmpty()) {
            y += 12f
            c.drawText("No scored readings in this period.", PAD, y, text(12f, gray))
            y += 10f
        } else {
            val top = y
            val h = 170f
            val box = RectF(PAD, top, right, top + h)
            c.drawRect(box, stroke(Color.rgb(229, 231, 235), 0.5f))
            val t0 = d.history.first().first.toEpochMilli().toDouble()
            val t1 = max(t0 + 1, d.history.last().first.toEpochMilli().toDouble())
            fun px(t: Instant) = (PAD + (t.toEpochMilli() - t0) / (t1 - t0) * inner).toFloat()
            fun py(v: Double) = (top + h - v / 100.0 * h).toFloat()
            for (dose in d.doses) {
                val x = px(dose)
                if (x in PAD..right) c.drawLine(x, top, x, top + h, stroke(indigo, 1f))
            }
            if (s != null) {
                val span = (t1 - t0) / 120
                val x0 = px(s.start).coerceIn(PAD, right)
                val endMs = max((s.end ?: d.created).toEpochMilli().toDouble(), s.start.toEpochMilli() + span)
                val x1 = (PAD + (endMs - t0) / (t1 - t0) * inner).toFloat().coerceIn(PAD, right)
                if (x1 > x0) {
                    c.drawRect(x0, top, max(x1, x0 + 2f), top + h, Paint().apply { color = Color.argb(64, 185, 28, 28) })
                    c.drawText("Live", x0, top - 2f, text(9f, red, true))
                }
            }
            d.usual?.let { u -> c.drawLine(PAD, py(u), right, py(u), stroke(gray, 1f, dash = true)) }
            val line = Path()
            var prev: Instant? = null
            for ((at, v) in d.history) {
                val gap = prev != null && java.time.Duration.between(prev, at).seconds > 8 * 3600
                if (prev == null || gap) line.moveTo(px(at), py(v)) else line.lineTo(px(at), py(v))
                prev = at
            }
            c.drawPath(line, stroke(teal, 1.5f))
            for (v in listOf(0, 50, 100)) c.drawText("$v", right + 4f, py(v.toDouble()) + 3f, text(8f, gray))
            y = top + h + 16f
            val scores = d.history.map { it.second }
            val summary = "${scores.size} readings · average ${scores.average().roundToInt()} · lowest ${scores.min().roundToInt()} · " +
                "highest ${scores.max().roundToInt()}" + (d.usual?.let { " · usual ${it.roundToInt()}" } ?: "") +
                (if (d.doses.isEmpty()) "" else " · ${d.doses.size} doses (purple lines)")
            y = c.wrapped(summary, PAD, y, inner, small)
        }

        y += 8f
        c.drawLine(PAD, y, right, y, stroke(Color.rgb(229, 231, 235), 0.5f))
        y += 14f
        y = c.wrapped(
            "Scores are 0–100 tremor intensity from 10-second windows; refusals (\"not enough data\") are never shown as zero. " +
                "Kineon tracks tremor. It doesn't diagnose. This file was exported from the patient's phone and is not signed; " +
                "for a verified report use the clinic dashboard.",
            PAD, y, inner, text(9f, gray),
        )
        return y + PAD
    }

    private fun liveSection(c: Canvas, s: LiveTremor.Session, y0: Float, inner: Float): Float {
        var y = y0
        val right = PAD + inner
        val title = text(15f, bold = true)
        c.drawText("Live recording", PAD, y, title)
        val secs = s.duration.seconds
        c.drawText("${dateTime.format(s.start)} · ${secs / 60}:${"%02d".format(secs % 60)}",
            PAD + title.measureText("Live recording") + 8f, y, text(11f, gray))
        y += 12f
        val top = y
        val h = 150f
        val points = downsample(s.signal, 1600)
        val peak = max(LiveTremor.STILL_MG * 3, (points.maxOfOrNull { abs(it.second) } ?: 0.0) * 1.1)
        val tMax = max(1.0, points.lastOrNull()?.first ?: 1.0)
        c.drawRect(PAD, top, right, top + h, stroke(Color.rgb(229, 231, 235), 0.5f))
        c.drawLine(PAD, top + h / 2, right, top + h / 2, stroke(Color.rgb(229, 231, 235), 0.5f))
        val path = Path()
        points.forEachIndexed { i, (t, v) ->
            val x = (PAD + t / tMax * inner).toFloat()
            val yy = (top + h / 2 - v / peak * h / 2).toFloat()
            if (i == 0) path.moveTo(x, yy) else path.lineTo(x, yy)
        }
        c.drawPath(path, stroke(teal, 0.6f))
        val axis = text(8f, gray)
        c.drawText("milli-g (±${peak.roundToInt()})", PAD + 2f, top + 10f, axis)
        c.drawText("${tMax.roundToInt()} s", right - axis.measureText("${tMax.roundToInt()} s") - 2f, top + h - 3f, axis)
        y = top + h + 22f

        val stats = listOf(
            "Typical frequency" to (s.medianFrequency?.let { "%.1f Hz".format(it) } ?: "–"),
            "Typical intensity" to (s.medianIntensity?.let { "${it.roundToInt()} mg" } ?: "–"),
            "Windows scored" to "${s.scores.count { it.result?.status == ScoreStatus.OK }} of ${s.scores.size}",
        )
        var x = PAD
        for ((label, value) in stats) {
            c.drawText(label, x, y, text(9f, gray))
            c.drawText(value, x, y + 16f, text(14f, bold = true))
            x += 150f
        }
        y += 34f
        // shortcut: only the last 30 windows are listed so a 15-minute recording still fits one readable page.
        val shown = s.scores.takeLast(30)
        if (s.scores.size > shown.size) {
            c.drawText("… ${s.scores.size - shown.size} earlier windows not listed", PAD, y, text(10f, gray)); y += 13f
        }
        val row = text(10f)
        for (w in shown) {
            c.drawText(clock.format(w.at), PAD, y, row)
            c.drawText(scoreText(w), PAD + 90f, y, row)
            y += 13f
        }
        return y
    }
}
