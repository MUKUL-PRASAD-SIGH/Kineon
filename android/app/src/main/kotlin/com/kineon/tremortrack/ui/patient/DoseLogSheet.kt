// Log a dose with its time and anything that might affect tremor that day. Twin of DoseLogView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bedtime
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.Coffee
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.kineon.tremorkit.DoseEvent
import com.kineon.tremorkit.DoseTag
import com.kineon.tremortrack.AppModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

val DoseTag.title: String get() = when (this) {
    DoseTag.CAFFEINE -> "Coffee or tea"
    DoseTag.STRESS -> "Stress"
    DoseTag.SLEEP_POOR -> "Poor sleep"
}

val DoseTag.icon: ImageVector get() = when (this) {
    DoseTag.CAFFEINE -> Icons.Filled.Coffee
    DoseTag.STRESS -> Icons.Filled.Bolt
    DoseTag.SLEEP_POOR -> Icons.Filled.Bedtime
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DoseLogSheet(model: AppModel, dismiss: () -> Unit) {
    val zone = ZoneId.systemDefault()
    val scope = rememberCoroutineScope()
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    var label by remember { mutableStateOf(model.lastDoseLabel) }
    var takenAt by remember { mutableStateOf(ZonedDateTime.now(zone).withSecond(0).withNano(0)) }
    var tags by remember { mutableStateOf(setOf<DoseTag>()) }
    var saving by remember { mutableStateOf(false) }
    var queued by remember { mutableStateOf(false) }
    var pickDate by remember { mutableStateOf(false) }
    var pickTime by remember { mutableStateOf(false) }

    fun save() = scope.launch {
        saving = true
        model.lastDoseLabel = label.trim()
        val at = minOf(takenAt.toInstant(), Instant.now())
        val ok = model.logDose(DoseEvent(at, label.trim(), DoseTag.entries.filter { it in tags }))
        saving = false
        if (ok) dismiss() else { queued = true; delay(1500); dismiss() }
    }

    ModalBottomSheet(onDismissRequest = dismiss, sheetState = sheet) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).navigationBarsPadding(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                TextButton(dismiss) { Text("Cancel") }
                Spacer(Modifier.weight(1f))
                Text("Log a dose", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.weight(1f))
                TextButton(::save, enabled = !saving && label.isNotBlank()) { Text(if (saving) "Saving…" else "Save") }
            }

            Text("Medicine", style = MaterialTheme.typography.titleSmall, color = secondaryText)
            if (model.medical.medications.isNotEmpty()) {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (m in model.medical.medications) {
                        val name = m.displayName
                        FilterChip(label == name, { label = name }, label = { Text(name) })
                    }
                }
            }
            OutlinedTextField(label, { label = it }, Modifier.fillMaxWidth(), label = { Text("Name") }, singleLine = true)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Taken at", Modifier.weight(1f))
                OutlinedButton({ pickDate = true }) {
                    Text(takenAt.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM)))
                }
                Spacer(Modifier.width(8.dp))
                OutlinedButton({ pickTime = true }) { Text(takenAt.format(shortTime)) }
            }

            Text("Today I had", style = MaterialTheme.typography.titleSmall, color = secondaryText, modifier = Modifier.padding(top = 8.dp))
            for (tag in DoseTag.entries) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(tag.icon, null, tint = Kc.Indigo)
                    Spacer(Modifier.width(12.dp))
                    Text(tag.title, Modifier.weight(1f))
                    Switch(tag in tags, { on -> tags = if (on) tags + tag else tags - tag })
                }
            }
            Text("These show next to your readings, so your doctor can see what else was going on.",
                style = MaterialTheme.typography.bodySmall, color = secondaryText)
            if (queued) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.CloudOff, null, tint = Kc.Orange)
                    Spacer(Modifier.width(8.dp))
                    Text("Saved. It will upload when the server is reachable.", color = Kc.Orange)
                }
            }
            Button(::save, Modifier.fillMaxWidth().padding(bottom = 16.dp), enabled = !saving && label.isNotBlank()) {
                Text(if (saving) "Saving…" else "Save")
            }
        }
    }

    if (pickDate) {
        val today = LocalDate.now(zone)
        val state = rememberDatePickerState(
            initialSelectedDateMillis = takenAt.toLocalDate().atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli(),
            selectableDates = object : SelectableDates {
                override fun isSelectableDate(utcTimeMillis: Long) =
                    !Instant.ofEpochMilli(utcTimeMillis).atZone(ZoneOffset.UTC).toLocalDate().isAfter(today)
            },
        )
        DatePickerDialog(
            onDismissRequest = { pickDate = false },
            confirmButton = {
                TextButton({
                    state.selectedDateMillis?.let {
                        val d = Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate()
                        takenAt = takenAt.with(d)
                    }
                    pickDate = false
                }) { Text("OK") }
            },
            dismissButton = { TextButton({ pickDate = false }) { Text("Cancel") } },
        ) { DatePicker(state) }
    }
    if (pickTime) {
        val state = rememberTimePickerState(takenAt.hour, takenAt.minute)
        AlertDialog(
            onDismissRequest = { pickTime = false },
            confirmButton = {
                TextButton({ takenAt = takenAt.with(LocalTime.of(state.hour, state.minute)); pickTime = false }) { Text("OK") }
            },
            dismissButton = { TextButton({ pickTime = false }) { Text("Cancel") } },
            text = { TimePicker(state) },
        )
    }
}
