// Medical Details: a read-only summary in cards, with a full-screen editor behind "Edit". Twin of MedicalView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Description
import androidx.compose.material.icons.filled.Emergency
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.MedicalServices
import androidx.compose.material.icons.filled.Medication
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material.icons.filled.Psychology
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material.icons.filled.WaterDrop
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.AppModel
import com.kineon.tremortrack.CareContact
import com.kineon.tremortrack.EmergencyContact
import com.kineon.tremortrack.MedicalInfo
import com.kineon.tremortrack.Medication
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MedicalDetailsScreen(model: AppModel, onBack: () -> Unit, onEdit: () -> Unit) {
    val m = model.medical
    Washed(Kc.Red) {
        Column(Modifier.fillMaxSize().safeDrawingPadding()) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(4.dp)) {
                IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
                Text("Medical Details", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f))
                if (!m.isEmpty) TextButton(onEdit) { Text("Edit") }
            }
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                if (m.isEmpty) {
                    Column(Modifier.fillMaxWidth().padding(top = 60.dp), horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Icon(Icons.Filled.MedicalServices, null, tint = Kc.Red, modifier = Modifier.size(48.dp))
                        Text("No medical details", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                        Text("Add your diagnosis, medication and emergency contacts, so they're ready when your doctor or family needs them.",
                            color = secondaryText, textAlign = TextAlign.Center)
                        Button(onEdit) { Text("Add Medical Details") }
                    }
                    return@Column
                }
                KCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconTile(Icons.Filled.MedicalServices, Kc.Red, 52.dp)
                        Spacer(Modifier.width(14.dp))
                        Column {
                            Text(model.account?.name ?: "Medical Details", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                            Text(listOfNotNull(m.age?.let { "$it years" }, m.sex?.title, m.bloodType?.let { "Blood ${it.label}" })
                                .joinToString(" · "), color = secondaryText)
                        }
                    }
                    m.updatedAt?.let { Text("Updated ${it.shortAgo().lowercase()}", style = MaterialTheme.typography.labelSmall, color = secondaryText) }
                }
                if (m.birth != null || m.heightCm != null || m.weightKg != null || m.dominantHand != null) {
                    KCard {
                        CardHeader("About You", Icons.Filled.Person, Kc.Blue)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            m.birth?.let { Fact("Born", it.format(DateTimeFormatter.ofPattern("d MMM yyyy"))) }
                            m.heightCm?.let { Fact("Height", "${it.toInt()} cm") }
                            m.weightKg?.let { Fact("Weight", "${trimNumber(it)} kg") }
                            m.dominantHand?.let { Fact("Writes with", if (it == MedicalInfo.Side.BOTH) "Both hands" else "${it.title} hand") }
                        }
                    }
                }
                if (m.diagnosis != null || m.symptoms.isNotEmpty() || m.hasDBS) {
                    KCard {
                        CardHeader("Condition", Icons.Filled.Psychology, Kc.Purple)
                        m.diagnosisText?.let { Text(it, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold) }
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            m.symptomsSinceYear?.let { Fact("Symptoms since", "$it") }
                            m.diagnosedYear?.let { Fact("Diagnosed", "$it") }
                            m.affectedSide?.let { Fact("Side affected", if (it == MedicalInfo.Side.BOTH) "Both sides" else "${it.title} side") }
                            m.stage?.let { Fact("Stage", "$it of 5") }
                            if (m.hasDBS) Fact("Deep brain stimulation", m.dbsSinceYear?.let { "Since $it" } ?: "Yes")
                        }
                        if (m.symptoms.isNotEmpty()) {
                            Text("Symptoms", style = MaterialTheme.typography.labelMedium, color = secondaryText)
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                for (s in MedicalInfo.Symptom.entries.filter { it in m.symptoms }) {
                                    Surface(shape = RoundedCornerShape(50), color = Kc.Purple.copy(alpha = 0.12f)) {
                                        Text(s.title, color = Kc.Purple, style = MaterialTheme.typography.labelMedium,
                                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp))
                                    }
                                }
                            }
                        }
                    }
                }
                if (m.medications.isNotEmpty()) {
                    KCard {
                        CardHeader("Medication", Icons.Filled.Medication, Kc.Indigo)
                        m.medications.forEachIndexed { i, med ->
                            if (i > 0) HorizontalDivider(Modifier.padding(start = 48.dp))
                            Row(verticalAlignment = Alignment.Top) {
                                IconTile(if (med.form == Medication.DoseForm.LIQUID) Icons.Filled.WaterDrop else Icons.Filled.Medication, Kc.Indigo, 34.dp)
                                Spacer(Modifier.width(12.dp))
                                Column {
                                    Text(med.displayName, fontWeight = FontWeight.SemiBold)
                                    Text(med.schedule, color = secondaryText, style = MaterialTheme.typography.bodyMedium)
                                    med.withFood?.let { Text(if (it) "With food" else "On an empty stomach", color = secondaryText,
                                        style = MaterialTheme.typography.labelMedium) }
                                    if (med.notes.isNotEmpty()) Text(med.notes, color = secondaryText, style = MaterialTheme.typography.labelMedium)
                                }
                            }
                        }
                    }
                }
                if (m.allergies.isNotEmpty() || m.otherConditions.isNotEmpty()) {
                    KCard {
                        CardHeader("Allergies & Other Conditions", Icons.Filled.Warning, Kc.Orange)
                        if (m.allergies.isNotEmpty()) Fact("Allergies and reactions", m.allergies)
                        if (m.otherConditions.isNotEmpty()) Fact("Other conditions", m.otherConditions)
                    }
                }
                if (!m.neurologist.isEmpty || !m.familyDoctor.isEmpty) {
                    KCard {
                        CardHeader("Care Team", Icons.Filled.MedicalServices, Kc.Teal)
                        if (!m.neurologist.isEmpty) Person("Neurologist", m.neurologist.name, m.neurologist.clinic, m.neurologist.phone)
                        if (!m.neurologist.isEmpty && !m.familyDoctor.isEmpty) HorizontalDivider()
                        if (!m.familyDoctor.isEmpty) Person("Family doctor", m.familyDoctor.name, m.familyDoctor.clinic, m.familyDoctor.phone)
                    }
                }
                if (m.emergencyContacts.isNotEmpty()) {
                    KCard {
                        CardHeader("Emergency Contacts", Icons.Filled.Emergency, Kc.Red)
                        m.emergencyContacts.forEachIndexed { i, c ->
                            if (i > 0) HorizontalDivider()
                            Person(c.relationship.ifEmpty { "Contact" }, c.name, "", c.phone)
                        }
                    }
                }
                if (m.notes.isNotEmpty()) {
                    KCard {
                        CardHeader("Notes", Icons.Filled.Description, Kc.Gray)
                        Text(m.notes)
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(horizontal = 4.dp)) {
                    Icon(Icons.Filled.Lock, null, tint = secondaryText, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Stored on this phone. You can share a copy with a doctor from Account.",
                        style = MaterialTheme.typography.bodySmall, color = secondaryText)
                }
            }
        }
    }
}

private fun trimNumber(v: Double) = if (v % 1.0 == 0.0) "${v.toInt()}" else "%.1f".format(v)

@Composable
private fun Fact(title: String, value: String) {
    Column {
        Text(title, style = MaterialTheme.typography.labelMedium, color = secondaryText)
        Text(value, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun Person(role: String, name: String, detail: String, phone: String) {
    val context = LocalContext.current
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(role, style = MaterialTheme.typography.labelMedium, color = secondaryText)
            Text(name.ifEmpty { phone }, fontWeight = FontWeight.SemiBold)
            if (detail.isNotEmpty()) Text(detail, color = secondaryText, style = MaterialTheme.typography.bodyMedium)
        }
        val digits = phone.filter { it.isDigit() || it == '+' }
        if (digits.length >= 6) {
            FilledTonalIconButton({ context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$digits"))) }) {
                Icon(Icons.Filled.Phone, "Call ${name.ifEmpty { role }}", tint = Kc.Green)
            }
        }
    }
}

// Editor

private val years: List<Int> = (LocalDate.now().year downTo LocalDate.now().year - 70).toList()

@OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
fun MedicalEditorScreen(initial: MedicalInfo, onCancel: () -> Unit, onSave: (MedicalInfo) -> Unit) {
    var d by remember { mutableStateOf(initial) }
    var confirmDiscard by remember { mutableStateOf(false) }
    var pickBirth by remember { mutableStateOf(false) }
    fun cancel() { if (d != initial) confirmDiscard = true else onCancel() }
    BackHandler(onBack = ::cancel)

    Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(4.dp)) {
            IconButton(::cancel) { Icon(Icons.Filled.Close, "Cancel") }
            Text("Medical Details", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
            TextButton({
                onSave(d.copy(
                    medications = d.medications.filter { it.name.isNotBlank() },
                    emergencyContacts = d.emergencyContacts.filter { it.name.isNotEmpty() || it.phone.isNotEmpty() },
                ))
            }) { Text("Save", fontWeight = FontWeight.SemiBold) }
        }
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            EditSection("About You") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Date of birth", Modifier.weight(1f))
                    if (d.birth != null) {
                        OutlinedButton({ pickBirth = true }) { Text(d.birth!!.format(DateTimeFormatter.ofPattern("d MMM yyyy"))) }
                        IconButton({ d = d.copy(birthDate = null) }) { Icon(Icons.Filled.Close, "Clear date of birth") }
                    } else TextButton({ pickBirth = true }) { Text("Add") }
                }
                Picker("Sex", d.sex?.title, listOf<Pair<String, MedicalInfo.Sex?>>("Not set" to null) +
                    MedicalInfo.Sex.entries.map { it.title to it }) { d = d.copy(sex = it) }
                NumberField("Height (cm)", d.heightCm) { d = d.copy(heightCm = it) }
                NumberField("Weight (kg)", d.weightKg) { d = d.copy(weightKg = it) }
                Picker("Blood type", d.bloodType?.label, listOf<Pair<String, MedicalInfo.BloodType?>>("Not set" to null) +
                    MedicalInfo.BloodType.entries.map { it.label to it }) { d = d.copy(bloodType = it) }
                Picker("Writing hand", d.dominantHand?.title, sides()) { d = d.copy(dominantHand = it) }
            }

            EditSection("Condition", "Stage is the Hoehn and Yahr stage your neurologist records. Leave it as Not known if you're unsure.") {
                Picker("Diagnosis", d.diagnosis?.title, listOf<Pair<String, MedicalInfo.Diagnosis?>>("Not set" to null) +
                    MedicalInfo.Diagnosis.entries.map { it.title to it }) { d = d.copy(diagnosis = it) }
                if (d.diagnosis == MedicalInfo.Diagnosis.OTHER) {
                    OutlinedTextField(d.diagnosisOther, { d = d.copy(diagnosisOther = it) }, Modifier.fillMaxWidth(),
                        label = { Text("Name of the condition") }, singleLine = true)
                }
                YearPicker("Symptoms started", d.symptomsSinceYear) { d = d.copy(symptomsSinceYear = it) }
                if (d.diagnosis != MedicalInfo.Diagnosis.NOT_YET) YearPicker("Year diagnosed", d.diagnosedYear) { d = d.copy(diagnosedYear = it) }
                Picker("Side most affected", d.affectedSide?.title, sides()) { d = d.copy(affectedSide = it) }
                if (d.diagnosis == MedicalInfo.Diagnosis.PARKINSONS) {
                    Picker("Stage", d.stage?.let { MedicalInfo.stageTitle(it) },
                        listOf<Pair<String, Int?>>("Not known" to null) + (1..5).map { MedicalInfo.stageTitle(it) to it }) { d = d.copy(stage = it) }
                }
                Text("Symptoms", style = MaterialTheme.typography.labelMedium, color = secondaryText)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (s in MedicalInfo.Symptom.entries) {
                        FilterChip(s in d.symptoms, { d = d.copy(symptoms = if (s in d.symptoms) d.symptoms - s else d.symptoms + s) },
                            label = { Text(s.title) })
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Deep brain stimulation", Modifier.weight(1f))
                    Switch(d.hasDBS, { d = d.copy(hasDBS = it) })
                }
                if (d.hasDBS) YearPicker("Implanted in", d.dbsSinceYear) { d = d.copy(dbsSinceYear = it) }
            }

            EditSection("Medication", "Your medications also appear as quick picks when you log a dose.") {
                d.medications.forEachIndexed { i, med ->
                    if (i > 0) HorizontalDivider()
                    MedicationEditor(med, onChange = { new -> d = d.copy(medications = d.medications.map { if (it.id == med.id) new else it }) },
                        onDelete = { d = d.copy(medications = d.medications.filter { it.id != med.id }) })
                }
                TextButton({ d = d.copy(medications = d.medications + Medication()) }) {
                    Icon(Icons.Filled.Add, null); Spacer(Modifier.width(6.dp)); Text("Add Medication")
                }
            }

            EditSection("Allergies & Other Conditions") {
                OutlinedTextField(d.allergies, { d = d.copy(allergies = it) }, Modifier.fillMaxWidth(),
                    label = { Text("Allergies and reactions") }, placeholder = { Text("e.g. penicillin: rash") })
                OutlinedTextField(d.otherConditions, { d = d.copy(otherConditions = it) }, Modifier.fillMaxWidth(),
                    label = { Text("Other conditions") }, placeholder = { Text("e.g. diabetes, high blood pressure") })
            }

            CareEditor("Neurologist", d.neurologist) { d = d.copy(neurologist = it) }
            CareEditor("Family Doctor", d.familyDoctor) { d = d.copy(familyDoctor = it) }

            EditSection("Emergency Contacts") {
                d.emergencyContacts.forEachIndexed { i, c ->
                    if (i > 0) HorizontalDivider()
                    fun set(n: EmergencyContact) { d = d.copy(emergencyContacts = d.emergencyContacts.map { if (it.id == c.id) n else it }) }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Contact ${i + 1}", Modifier.weight(1f), fontWeight = FontWeight.Medium)
                        IconButton({ d = d.copy(emergencyContacts = d.emergencyContacts.filter { it.id != c.id }) }) {
                            Icon(Icons.Filled.Delete, "Remove contact")
                        }
                    }
                    OutlinedTextField(c.name, { set(c.copy(name = it)) }, Modifier.fillMaxWidth(), label = { Text("Name") }, singleLine = true)
                    OutlinedTextField(c.relationship, { set(c.copy(relationship = it)) }, Modifier.fillMaxWidth(),
                        label = { Text("Relationship") }, placeholder = { Text("e.g. Daughter") }, singleLine = true)
                    OutlinedTextField(c.phone, { set(c.copy(phone = it)) }, Modifier.fillMaxWidth(), label = { Text("Phone") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone))
                }
                TextButton({ d = d.copy(emergencyContacts = d.emergencyContacts + EmergencyContact()) }) {
                    Icon(Icons.Filled.Add, null); Spacer(Modifier.width(6.dp)); Text("Add Emergency Contact")
                }
            }

            EditSection("Notes") {
                OutlinedTextField(d.notes, { d = d.copy(notes = it) }, Modifier.fillMaxWidth(), minLines = 3,
                    placeholder = { Text("Anything else your doctor or family should know") })
            }
        }
    }

    if (pickBirth) {
        val today = LocalDate.now()
        val start = d.birth ?: today.minusYears(60)
        val state = rememberDatePickerState(
            initialSelectedDateMillis = start.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli(),
            selectableDates = object : SelectableDates {
                override fun isSelectableDate(utcTimeMillis: Long) =
                    !Instant.ofEpochMilli(utcTimeMillis).atZone(ZoneOffset.UTC).toLocalDate().isAfter(today)
            },
        )
        DatePickerDialog(
            onDismissRequest = { pickBirth = false },
            confirmButton = {
                TextButton({
                    state.selectedDateMillis?.let {
                        d = d.copy(birthDate = Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate().toString())
                    }
                    pickBirth = false
                }) { Text("OK") }
            },
            dismissButton = { TextButton({ pickBirth = false }) { Text("Cancel") } },
        ) { DatePicker(state) }
    }
    if (confirmDiscard) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text("Discard changes?") },
            confirmButton = { TextButton({ confirmDiscard = false; onCancel() }) { Text("Discard", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ confirmDiscard = false }) { Text("Keep editing") } },
        )
    }
}

internal fun sides() = listOf<Pair<String, MedicalInfo.Side?>>("Not set" to null) + MedicalInfo.Side.entries.map { it.title to it }

@Composable
internal fun EditSection(title: String, footer: String? = null, content: @Composable ColumnScope.() -> Unit) {
    Text(title.uppercase(), style = MaterialTheme.typography.labelMedium, color = secondaryText,
        modifier = Modifier.padding(start = 16.dp, top = 12.dp))
    Surface(shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
    if (footer != null) Text(footer, style = MaterialTheme.typography.bodySmall, color = secondaryText, modifier = Modifier.padding(horizontal = 16.dp))
}

/** A label on the left and the current choice on the right, opening a menu of options. */
@Composable
internal fun <T> Picker(label: String, current: String?, options: List<Pair<String, T>>, onPick: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (label.isEmpty()) Spacer(Modifier.weight(1f)) else Text(label, Modifier.weight(1f))
        Box {
            TextButton({ open = true }) {
                Text(current ?: options.firstOrNull()?.first ?: "", color = if (current == null) secondaryText else Color.Unspecified)
                Icon(Icons.Filled.ArrowDropDown, null)
            }
            DropdownMenu(open, { open = false }) {
                for ((text, value) in options) DropdownMenuItem({ Text(text) }, { onPick(value); open = false })
            }
        }
    }
}

@Composable
internal fun YearPicker(label: String, value: Int?, onPick: (Int?) -> Unit) =
    Picker(label, value?.toString(), listOf<Pair<String, Int?>>("Not set" to null) + years.map { "$it" to it }, onPick)

@Composable
private fun NumberField(label: String, value: Double?, onChange: (Double?) -> Unit) {
    var text by remember { mutableStateOf(value?.let { trimNumber(it) } ?: "") }
    OutlinedTextField(text, { t -> text = t; onChange(t.replace(',', '.').toDoubleOrNull()?.takeIf { it > 0 }) },
        Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
}

@Composable
private fun CareEditor(title: String, c: CareContact, onChange: (CareContact) -> Unit) {
    EditSection(title) {
        OutlinedTextField(c.name, { onChange(c.copy(name = it)) }, Modifier.fillMaxWidth(), label = { Text("Name") },
            placeholder = { Text("e.g. Dr. Meera Rao") }, singleLine = true)
        OutlinedTextField(c.clinic, { onChange(c.copy(clinic = it)) }, Modifier.fillMaxWidth(), label = { Text("Clinic or hospital") }, singleLine = true)
        OutlinedTextField(c.phone, { onChange(c.copy(phone = it)) }, Modifier.fillMaxWidth(), label = { Text("Phone") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone))
    }
}

@OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
internal fun MedicationEditor(med: Medication, onChange: (Medication) -> Unit, onDelete: () -> Unit) {
    var common by remember { mutableStateOf(false) }
    var editingTime by remember { mutableStateOf<Int?>(null) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(med.name.ifEmpty { "New medication" }, Modifier.weight(1f), fontWeight = FontWeight.SemiBold)
        IconButton(onDelete) { Icon(Icons.Filled.Delete, "Remove medication") }
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        OutlinedTextField(med.name, { onChange(med.copy(name = it)) }, Modifier.weight(1f), label = { Text("Name") }, singleLine = true)
        Box {
            IconButton({ common = true }) { Icon(Icons.AutoMirrored.Filled.List, "Common medicines") }
            DropdownMenu(common, { common = false }) {
                for (n in Medication.common) DropdownMenuItem({ Text(n) }, { onChange(med.copy(name = n)); common = false })
            }
        }
    }
    OutlinedTextField(med.strength, { onChange(med.copy(strength = it)) }, Modifier.fillMaxWidth(), label = { Text("Strength") },
        placeholder = { Text("e.g. 100/25 mg") }, singleLine = true)
    Picker("Form", med.form.title, Medication.DoseForm.entries.map { it.title to it }) { onChange(med.copy(form = it)) }
    OutlinedTextField(med.amount, { onChange(med.copy(amount = it)) }, Modifier.fillMaxWidth(), label = { Text("Amount per dose") }, singleLine = true)
    Text("Schedule", style = MaterialTheme.typography.labelMedium, color = secondaryText)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        med.times.forEachIndexed { i, t ->
            InputChip(false, { editingTime = i }, label = { Text(Medication.timeText(t)) },
                trailingIcon = { Icon(Icons.Filled.Close, "Change or remove time", Modifier.size(16.dp)) })
        }
        TextButton({ onChange(med.copy(times = med.times + minOf(23 * 60, (med.times.maxOrNull() ?: (8 * 60 - 360)) + 360))) }) {
            Icon(Icons.Filled.Add, null); Text("Add Time")
        }
    }
    if (med.times.isNotEmpty()) {
        Text("Tap a time to change or remove it. Use the times your neurologist prescribed.",
            style = MaterialTheme.typography.bodySmall, color = secondaryText)
    }
    Picker("Food", when (med.withFood) { true -> "With food"; false -> "Empty stomach"; null -> "Doesn't matter" },
        listOf<Pair<String, Boolean?>>("Doesn't matter" to null, "With food" to true, "Empty stomach" to false)) { onChange(med.copy(withFood = it)) }
    OutlinedTextField(med.notes, { onChange(med.copy(notes = it)) }, Modifier.fillMaxWidth(), label = { Text("Notes") },
        placeholder = { Text("e.g. Half tablet if dizzy") })

    editingTime?.let { i ->
        val t = med.times.getOrNull(i) ?: return@let
        val state = rememberTimePickerState(t / 60, t % 60)
        AlertDialog(
            onDismissRequest = { editingTime = null },
            confirmButton = {
                TextButton({
                    onChange(med.copy(times = med.times.mapIndexed { j, v -> if (j == i) state.hour * 60 + state.minute else v }))
                    editingTime = null
                }) { Text("OK") }
            },
            dismissButton = {
                Row {
                    TextButton({ onChange(med.copy(times = med.times.filterIndexed { j, _ -> j != i })); editingTime = null }) {
                        Text("Remove", color = MaterialTheme.colorScheme.error)
                    }
                    TextButton({ editingTime = null }) { Text("Cancel") }
                }
            },
            text = { TimePicker(state) },
        )
    }
}
