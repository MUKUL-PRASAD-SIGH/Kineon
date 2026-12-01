// The 30-second phone tremor test. On an emulator it plays a synthetic signal and says so on screen.
// Twin of PhoneTestView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material.icons.filled.WifiOff
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.PhoneTest
import com.kineon.tremortrack.AppModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlin.math.ceil

@Composable
fun PhoneTestScreen(model: AppModel, onBack: () -> Unit) {
    val pid = model.patientId
    val canScore = pid != null && (model.onDeviceDemo || model.api != null)
    val scope = rememberCoroutineScope()
    val test = remember(model) {
        PhoneTest(model.testSource(), model::scorePhoneTest)
    }
    val phase by test.phase.collectAsState()
    val elapsed by test.elapsed.collectAsState()
    val restarts by test.restarts.collectAsState()
    var run by remember { mutableStateOf<Job?>(null) }
    val busy = phase == PhoneTest.Phase.Recording || phase == PhoneTest.Phase.Scoring

    // Keep the screen on while recording, and stop the sensor if the screen goes away.
    val view = LocalView.current
    DisposableEffect(phase == PhoneTest.Phase.Recording) {
        view.keepScreenOn = phase == PhoneTest.Phase.Recording
        onDispose { view.keepScreenOn = false }
    }
    DisposableEffect(Unit) { onDispose { run?.cancel() } }
    val haptics = LocalHapticFeedback.current
    LaunchedEffect(phase) { if (phase == PhoneTest.Phase.Scoring) haptics.performHapticFeedback(HapticFeedbackType.LongPress) }
    BackHandler { if (phase == PhoneTest.Phase.Recording) run?.cancel() else if (!busy) onBack() }

    fun start() {
        if (pid == null || !canScore) return
        run = scope.launch { runCatching { test.run(pid) } }
    }

    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(4.dp)) {
            IconButton(onBack, enabled = !busy) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
            Text("Tremor Test", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        }
        Column(
            Modifier.weight(1f).fillMaxWidth().padding(horizontal = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
        ) {
            when (val p = phase) {
                PhoneTest.Phase.Ready -> {
                    Icon(Icons.Filled.PanTool, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(64.dp))
                    Spacer(Modifier.height(28.dp))
                    Text("Rest your arm", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                    Spacer(Modifier.height(10.dp))
                    Text("Sit down and rest your forearm on your leg or a table. Hold the phone loosely in the hand you're testing, and keep still for 30 seconds.",
                        color = secondaryText, textAlign = TextAlign.Center)
                }
                PhoneTest.Phase.Recording -> {
                    val teal = MaterialTheme.colorScheme.primary
                    val track = MaterialTheme.colorScheme.surfaceContainerHigh
                    Box(Modifier.size(200.dp), contentAlignment = Alignment.Center) {
                        Canvas(Modifier.size(200.dp)) {
                            val w = 10.dp.toPx()
                            val arc = Size(size.width - w, size.height - w)
                            drawArc(track, 0f, 360f, false, Offset(w / 2, w / 2), arc, style = Stroke(w))
                            drawArc(teal, -90f, (360 * elapsed / PhoneTest.DURATION).toFloat(), false, Offset(w / 2, w / 2), arc,
                                style = Stroke(w, cap = StrokeCap.Round))
                        }
                        Text("${ceil(test.remaining).toInt()}", fontSize = 64.sp, fontWeight = FontWeight.SemiBold)
                    }
                    Spacer(Modifier.height(28.dp))
                    Text("Keep your hand relaxed", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                    if (restarts > 0) {
                        Text("The sensor paused, so the recording started again.", color = secondaryText)
                    }
                }
                PhoneTest.Phase.Scoring -> {
                    CircularProgressIndicator()
                    Spacer(Modifier.height(14.dp))
                    Text(if (model.onDeviceDemo) "Scoring on this phone" else "Scoring",
                        style = MaterialTheme.typography.titleMedium, color = secondaryText)
                }
                is PhoneTest.Phase.Finished -> {
                    ResultSummary(p.display)
                    Spacer(Modifier.height(20.dp))
                    Disclaimer()
                }
                is PhoneTest.Phase.Failed -> {
                    Icon(Icons.Filled.WifiOff, null, tint = secondaryText, modifier = Modifier.size(44.dp))
                    Spacer(Modifier.height(12.dp))
                    Text("Couldn't finish the test", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                    Text(p.message, color = secondaryText, textAlign = TextAlign.Center)
                }
            }
        }
        if (model.simulated || model.onDeviceDemo) {
            Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.Center,
                verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.Warning, null, tint = Kc.Orange, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                val label = when {
                    model.simulated -> "Simulated signal"
                    model.onDeviceDemo -> "On-device rules · Demo"
                    else -> ""
                }
                Text(label, color = Kc.Orange, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodySmall)
            }
        }
        Box(Modifier.padding(horizontal = 24.dp, vertical = 8.dp)) {
            val full = Modifier.fillMaxWidth().height(52.dp)
            when (phase) {
                PhoneTest.Phase.Ready -> Button(::start, full, enabled = canScore) { Text("Start Test") }
                PhoneTest.Phase.Recording -> OutlinedButton({ run?.cancel() }, full) { Text("Cancel") }
                PhoneTest.Phase.Scoring -> Spacer(Modifier.height(52.dp))
                is PhoneTest.Phase.Finished -> Button(::start, full) { Text("Test Again") }
                is PhoneTest.Phase.Failed -> Button(::start, full) { Text("Try Again") }
            }
        }
    }
}
