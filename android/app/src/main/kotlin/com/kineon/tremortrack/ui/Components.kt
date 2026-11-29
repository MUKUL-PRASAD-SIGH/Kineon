// Shared pieces of the Android UI. Twin of Components.swift: content on plain grouped backgrounds,
// tinted icon tiles, big rounded numbers, and refusals that always read "Not enough data", never zero.
package com.kineon.tremortrack.ui

import android.text.format.DateUtils
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.TrendingDown
import androidx.compose.material.icons.automirrored.filled.TrendingUp
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.ScoreDisplay
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.UsualComparison
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlin.math.roundToInt

val secondaryText: Color @Composable get() = MaterialTheme.colorScheme.onSurfaceVariant

/** A content panel on the grouped background. */
@Composable
fun KCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(22.dp),
        color = MaterialTheme.colorScheme.surfaceContainer,
        tonalElevation = 0.dp,
        shadowElevation = 1.dp,
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
}

/** A card header: tinted icon and title on the left, a detail (usually a time) on the right. */
@Composable
fun CardHeader(title: String, icon: ImageVector, tint: Color = MaterialTheme.colorScheme.primary, detail: String? = null) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, tint = tint, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(6.dp))
        Text(title, color = tint, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.weight(1f))
        if (detail != null) Text(detail, style = MaterialTheme.typography.bodySmall, color = secondaryText)
    }
}

@Composable
fun SectionTitle(text: String) {
    Text(text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
        modifier = Modifier.padding(top = 10.dp, start = 4.dp))
}

/** A large rounded number with a small unit. */
@Composable
fun BigValue(value: String, unit: String) {
    Row(verticalAlignment = Alignment.Bottom) {
        Text(value, fontSize = 44.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.width(3.dp))
        Text(unit, style = MaterialTheme.typography.titleMedium, color = secondaryText, modifier = Modifier.padding(bottom = 8.dp))
    }
}

/** A rounded-square icon tile. */
@Composable
fun IconTile(icon: ImageVector, tint: Color, size: Dp = 36.dp) {
    Box(
        Modifier.size(size).clip(RoundedCornerShape(size * 0.27f))
            .background(Brush.verticalGradient(listOf(tint.copy(alpha = 0.85f), tint))),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, null, tint = Color.White, modifier = Modifier.size(size * 0.55f))
    }
}

/** A capsule label for "Above usual" and similar: colour, icon and text together. */
@Composable
fun StatusPill(text: String, icon: ImageVector, tint: Color) {
    Row(
        Modifier.clip(RoundedCornerShape(50)).background(tint.copy(alpha = 0.14f)).padding(horizontal = 10.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, null, tint = tint, modifier = Modifier.size(14.dp))
        Spacer(Modifier.width(4.dp))
        Text(text, color = tint, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
    }
}

val UsualComparison.tint: Color get() = when (this) {
    UsualComparison.HIGHER -> Kc.Orange
    UsualComparison.LOWER -> Kc.Green
    UsualComparison.USUAL -> Kc.Teal
}

val UsualComparison.icon: ImageVector get() = when (this) {
    UsualComparison.HIGHER -> Icons.AutoMirrored.Filled.TrendingUp
    UsualComparison.LOWER -> Icons.AutoMirrored.Filled.TrendingDown
    UsualComparison.USUAL -> Icons.Filled.Remove
}

/** The grouped background with a soft tint behind the top of the screen. */
@Composable
fun Washed(tint: Color = MaterialTheme.colorScheme.primary, content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        Box(
            Modifier.fillMaxWidth().height(380.dp)
                .background(Brush.verticalGradient(listOf(tint.copy(alpha = 0.22f), tint.copy(alpha = 0.06f), Color.Transparent)))
        )
        content()
    }
}

/** A score with its likely range, or "Not enough data" with the reason. Never a zero for a refusal. */
@Composable
fun ResultSummary(display: ScoreDisplay) {
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        when (display) {
            is ScoreDisplay.Score -> {
                Text("${display.value.roundToInt()}", fontSize = 80.sp, fontWeight = FontWeight.SemiBold)
                Text("Tremor score out of 100", style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                if (display.low != null && display.high != null) {
                    Text("Likely between ${display.low!!.roundToInt()} and ${display.high!!.roundToInt()}",
                        style = MaterialTheme.typography.bodySmall, color = secondaryText)
                }
            }
            is ScoreDisplay.NotEnoughData -> {
                Icon(Icons.Filled.GraphicEq, null, tint = secondaryText, modifier = Modifier.size(40.dp))
                Text("Not enough data", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                Text(display.reason, style = MaterialTheme.typography.bodyMedium, color = secondaryText, textAlign = TextAlign.Center)
            }
        }
    }
}

@Composable
fun Disclaimer(modifier: Modifier = Modifier) {
    Text("Kineon tracks tremor. It doesn't diagnose.", style = MaterialTheme.typography.bodySmall,
        color = secondaryText.copy(alpha = 0.7f), textAlign = TextAlign.Center, modifier = modifier.fillMaxWidth())
}

val Source.label: String get() = if (this == Source.WATCH) "Watch" else "Phone test"

private val zone get() = ZoneId.systemDefault()
private val weekdayTime = DateTimeFormatter.ofPattern("EEE HH:mm")
val shortTime: DateTimeFormatter = DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT)
val mediumDate: DateTimeFormatter = DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM)

/** "Now", "5 min. ago", "Tue 18:20". */
fun Instant.shortAgo(now: Instant = Instant.now()): String {
    val s = now.epochSecond - epochSecond
    if (s < 60) return "Now"
    val day = atZone(zone).toLocalDate()
    if (day == now.atZone(zone).toLocalDate()) {
        return DateUtils.getRelativeTimeSpanString(toEpochMilli(), now.toEpochMilli(), DateUtils.MINUTE_IN_MILLIS,
            DateUtils.FORMAT_ABBREV_RELATIVE).toString()
    }
    return weekdayTime.format(atZone(zone))
}

fun Instant.local(f: DateTimeFormatter): String = f.format(atZone(zone))
