// SOS, emergency contacts and the required health details at sign-up. Twin of EmergencyContactView.swift and
// HealthBasicsView.swift. Calls go through the dialer only; Kineon never contacts anyone by itself.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.ContactsContract
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Circle
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Emergency
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.PersonAdd
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremortrack.AppModel
import com.kineon.tremortrack.EmergencyContact
import com.kineon.tremortrack.MedicalInfo
import com.kineon.tremortrack.Medication
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale

/** "tel:" digits for a phone number, or null when it is too short to dial. */
fun callUri(phone: String): Uri? {
    val digits = phone.filter { it.isDigit() || it == '+' }
    return if (digits.length >= 6) Uri.parse("tel:$digits") else null
}

/** Opens the dialer with the number filled in. The person still has to press call. */
fun Context.dial(uri: Uri) {
    runCatching { startActivity(Intent(Intent.ACTION_DIAL, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

/** The emergency number for the phone's region: 112 in India and most of Europe. */
val emergencyNumber: String
    get() = when (Locale.getDefault().country) {
        "US", "CA" -> "911"
        "GB" -> "999"
        "AU" -> "000"
        else -> "112"
    }

internal fun EmergencyContact.valid() =
    name.isNotBlank() && phone.count { it.isDigit() } in 6..15

private fun EmergencyContact.detail() = listOf(relationship, phone).filter { it.isNotEmpty() }.joinToString(" · ")

/** The system contact picker. It needs no Contacts permission: the person chooses what to share. */
@Composable
fun rememberContactPicker(picked: (name: String, phone: String?) -> Unit): () -> Unit {
    val context = LocalContext.current
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val uri = result.data?.data ?: return@rememberLauncherForActivityResult
        runCatching {
            context.contentResolver.query(
                uri, arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER),
                null, null, null,
            )?.use { c -> if (c.moveToFirst()) picked(c.getString(0).orEmpty(), c.getString(1)) }
        }
    }
    return { runCatching { launcher.launch(Intent(Intent.ACTION_PICK, ContactsContract.CommonDataKinds.Phone.CONTENT_URI)) } }
}

@Composable
private fun Monogram(name: String, size: Int, bg: Brush, textColor: Color = Color.White, sp: Int = 16) {
    Box(Modifier.size(size.dp).clip(CircleShape).background(bg), contentAlignment = Alignment.Center) {
        Text(name.take(1).uppercase(), color = textColor, fontSize = sp.sp, fontWeight = FontWeight.SemiBold)
    }
}

/** A contact row on the Account tab: monogram, name, relationship and number, and a green call button. */
@Composable
fun ContactRow(c: EmergencyContact, onClick: () -> Unit) {
    val context = LocalContext.current
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick), verticalAlignment = Alignment.CenterVertically) {
        Monogram(c.name, 36, Brush.verticalGradient(listOf(Color(0xFFA3A3A3), Color(0xFF8A8A8A))))
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(c.name)
            Text(c.detail(), style = MaterialTheme.typography.bodyMedium, color = secondaryText)
        }
        callUri(c.phone)?.let { uri ->
            Box(
                Modifier.size(34.dp).clip(CircleShape).background(Kc.Green).clickable { context.dial(uri) },
                contentAlignment = Alignment.Center,
            ) { Icon(Icons.Filled.Call, "Call ${c.name}", tint = Color.White, modifier = Modifier.size(18.dp)) }
        }
    }
}

/** The SOS screen: large buttons to call each emergency contact straight away, and the local emergency number. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EmergencyCallSheet(model: AppModel, onClose: () -> Unit) {
    val context = LocalContext.current
    var adding by remember { mutableStateOf(false) }
    ModalBottomSheet(onDismissRequest = onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Icon(Icons.Filled.Emergency, null, tint = Kc.Red, modifier = Modifier.size(56.dp))
            Text("Emergency", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
            Text("Tap a name to call straight away.", color = secondaryText)

            if (model.medical.emergencyContacts.isEmpty()) {
                Text("You haven't added an emergency contact yet.", color = secondaryText, textAlign = TextAlign.Center)
                OutlinedButton({ adding = true }) {
                    Icon(Icons.Filled.Add, null); Spacer(Modifier.width(6.dp)); Text("Add Emergency Contact")
                }
            }
            for (c in model.medical.emergencyContacts) {
                val uri = callUri(c.phone) ?: continue
                CallBanner(Kc.Green, c.name, c.detail(), c.name.take(1).uppercase(), "Call ${c.name}") { context.dial(uri) }
            }
            Spacer(Modifier.height(2.dp))
            CallBanner(Kc.Red, "Call $emergencyNumber", "Emergency services", null, "Call emergency services, $emergencyNumber") {
                context.dial(Uri.parse("tel:$emergencyNumber"))
            }
            Text("Calls are made from your phone. Kineon doesn't contact anyone automatically.",
                style = MaterialTheme.typography.bodySmall, color = secondaryText, textAlign = TextAlign.Center)
        }
    }
    if (adding) EmergencyContactEditor(EmergencyContact(), isNew = true, onDismiss = { adding = false },
        save = { model.saveEmergencyContact(it) })
}

@Composable
private fun CallBanner(tint: Color, title: String, subtitle: String, letter: String?, description: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp))
            .background(Brush.verticalGradient(listOf(tint.copy(alpha = 0.88f), tint)))
            .clickable(onClick = onClick).padding(16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(52.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.25f)), contentAlignment = Alignment.Center) {
            if (letter != null) Text(letter, color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
            else Icon(Icons.Filled.Emergency, null, tint = Color.White)
        }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, color = Color.White, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            if (subtitle.isNotEmpty()) Text(subtitle, color = Color.White.copy(alpha = 0.85f), style = MaterialTheme.typography.bodyMedium)
        }
        Icon(Icons.Filled.Call, description, tint = Color.White, modifier = Modifier.size(26.dp))
    }
}

private val relationships = listOf("Daughter", "Son", "Wife", "Husband", "Partner", "Mother", "Father",
    "Sister", "Brother", "Friend", "Carer", "Neighbour")

/** Adding and editing an emergency contact, typed in or picked from Contacts. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EmergencyContactEditor(
    initial: EmergencyContact, isNew: Boolean, onDismiss: () -> Unit,
    save: (EmergencyContact) -> Unit, delete: (() -> Unit)? = null,
) {
    var c by remember { mutableStateOf(initial) }
    var menu by remember { mutableStateOf(false) }
    val pick = rememberContactPicker { name, phone -> c = c.copy(name = name, phone = phone ?: c.phone) }
    val problem = when {
        c.name.isBlank() -> "Enter a name."
        c.phone.count { it.isDigit() } !in 6..15 -> "Enter a phone number."
        else -> null
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(
            Modifier.fillMaxWidth().imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(onDismiss) { Icon(Icons.Filled.Close, "Cancel") }
                Text(if (isNew) "New Contact" else "Edit Contact", Modifier.weight(1f),
                    style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                TextButton({
                    save(c.copy(name = c.name.trim(), relationship = c.relationship.trim(), phone = c.phone.trim()))
                    onDismiss()
                }, enabled = problem == null) { Text("Save", fontWeight = FontWeight.SemiBold) }
            }
            OutlinedButton(pick, Modifier.fillMaxWidth()) {
                Icon(Icons.Filled.PersonAdd, null); Spacer(Modifier.width(8.dp)); Text("Choose from Contacts")
            }
            OutlinedTextField(c.name, { c = c.copy(name = it) }, Modifier.fillMaxWidth(), label = { Text("Name") }, singleLine = true)
            Box {
                OutlinedTextField(c.relationship, { c = c.copy(relationship = it) }, Modifier.fillMaxWidth(),
                    label = { Text("Relationship") }, singleLine = true,
                    trailingIcon = { IconButton({ menu = true }) { Icon(Icons.Filled.Add, "Choose relationship") } })
                DropdownMenu(menu, { menu = false }) {
                    for (r in relationships) DropdownMenuItem({ Text(r) }, { c = c.copy(relationship = r); menu = false })
                }
            }
            OutlinedTextField(c.phone, { c = c.copy(phone = it) }, Modifier.fillMaxWidth(), label = { Text("Phone") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone))
            if (problem != null) Text(problem, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            else Text("Kept on this phone only. Shown in Medical Details with a button to call.",
                style = MaterialTheme.typography.bodySmall, color = secondaryText)
            if (delete != null) {
                TextButton({ delete(); onDismiss() }, Modifier.fillMaxWidth()) {
                    Text("Remove Contact", color = MaterialTheme.colorScheme.error)
                }
            }
        }
    }
}

/** A field label with a red dot until it's filled in. */
@Composable
private fun Required(title: String, done: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(title)
        Spacer(Modifier.width(6.dp))
        if (done) Icon(Icons.Filled.CheckCircle, "Done", tint = Kc.Green, modifier = Modifier.size(14.dp))
        else Icon(Icons.Filled.Circle, "Required", tint = Kc.Red, modifier = Modifier.size(7.dp))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SidePicker(value: MedicalInfo.Side?, onPick: (MedicalInfo.Side) -> Unit) {
    val sides = MedicalInfo.Side.entries
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        sides.forEachIndexed { i, s ->
            SegmentedButton(value == s, { onPick(s) }, SegmentedButtonDefaults.itemShape(i, sides.size)) { Text(s.title) }
        }
    }
}

/**
 * Sign-up step 1 of 2: the medical details Kineon needs before tracking starts.
 * Required: date of birth, writing hand, diagnosis, side most affected, and one emergency contact.
 * Optional here (and editable later in Medical Details): sex, year symptoms started, medicines.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HealthBasicsScreen(model: AppModel, onBack: () -> Unit, next: () -> Unit) {
    var draft by remember { mutableStateOf(model.medical) }
    var contact by remember { mutableStateOf(model.medical.emergencyContacts.firstOrNull() ?: EmergencyContact()) }
    var showProblems by remember { mutableStateOf(false) }
    var pickBirth by remember { mutableStateOf(false) }
    val pickContact = rememberContactPicker { name, phone -> contact = contact.copy(name = name, phone = phone ?: contact.phone) }
    BackHandler(onBack = onBack)

    val contactOK = contact.valid()
    val missing: String? = when {
        draft.birth == null -> "Set your date of birth."
        draft.dominantHand == null -> "Choose the hand you write with."
        draft.diagnosis == null -> "Choose your diagnosis, or \"Not diagnosed yet\"."
        draft.diagnosis == MedicalInfo.Diagnosis.OTHER && draft.diagnosisOther.isBlank() -> "Enter the name of your condition."
        draft.affectedSide == null -> "Choose the side most affected by tremor."
        !contactOK -> "Add an emergency contact with a name and phone number."
        else -> null
    }

    Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Row(Modifier.padding(4.dp)) { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Column(Modifier.padding(horizontal = 4.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("STEP 1 OF 2", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = secondaryText)
                Text("About your health", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
                Text("Your neurologist and family need these. Everything stays on this phone, and you can change it later in Account.",
                    color = secondaryText)
            }

            EditSection("About you") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.weight(1f)) { Required("Date of birth", draft.birth != null) }
                    val b = draft.birth
                    if (b != null) OutlinedButton({ pickBirth = true }) { Text(b.format(DateTimeFormatter.ofPattern("d MMM yyyy"))) }
                    else TextButton({ pickBirth = true }) { Text("Add") }
                }
                Picker("Sex", draft.sex?.title ?: "Prefer not to say",
                    listOf<Pair<String, MedicalInfo.Sex?>>("Prefer not to say" to null) + MedicalInfo.Sex.entries.map { it.title to it }) {
                    draft = draft.copy(sex = it)
                }
                Required("Hand you write with", draft.dominantHand != null)
                SidePicker(draft.dominantHand) { draft = draft.copy(dominantHand = it) }
            }

            EditSection("Your condition", "Choose \"Not diagnosed yet\" if you haven't been given a diagnosis.") {
                Required("Diagnosis", draft.diagnosis != null)
                Picker("", draft.diagnosis?.title ?: "Choose", MedicalInfo.Diagnosis.entries.map { it.title to it }) {
                    draft = draft.copy(diagnosis = it)
                }
                if (draft.diagnosis == MedicalInfo.Diagnosis.OTHER) {
                    OutlinedTextField(draft.diagnosisOther, { draft = draft.copy(diagnosisOther = it) }, Modifier.fillMaxWidth(),
                        label = { Text("Name of the condition") }, singleLine = true)
                }
                Required("Side most affected by tremor", draft.affectedSide != null)
                SidePicker(draft.affectedSide) { draft = draft.copy(affectedSide = it) }
                YearPicker("Symptoms started", draft.symptomsSinceYear) { draft = draft.copy(symptomsSinceYear = it) }
            }

            EditSection("Emergency contact", "Someone to call if you need help. You can add more later.") {
                Required("Emergency contact", contactOK)
                OutlinedButton(pickContact, Modifier.fillMaxWidth()) {
                    Icon(Icons.Filled.PersonAdd, null); Spacer(Modifier.width(8.dp)); Text("Choose from Contacts")
                }
                OutlinedTextField(contact.name, { contact = contact.copy(name = it) }, Modifier.fillMaxWidth(),
                    label = { Text("Name") }, singleLine = true)
                OutlinedTextField(contact.relationship, { contact = contact.copy(relationship = it) }, Modifier.fillMaxWidth(),
                    label = { Text("Relationship, e.g. Daughter") }, singleLine = true)
                OutlinedTextField(contact.phone, { contact = contact.copy(phone = it) }, Modifier.fillMaxWidth(),
                    label = { Text("Phone") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone))
            }

            EditSection("Medicines (optional)",
                "Add the medicines you take and when, so dose reminders and charts line up. You can do this later.") {
                draft.medications.forEachIndexed { i, med ->
                    if (i > 0) HorizontalDivider()
                    MedicationEditor(med, onChange = { new -> draft = draft.copy(medications = draft.medications.map { if (it.id == med.id) new else it }) },
                        onDelete = { draft = draft.copy(medications = draft.medications.filter { it.id != med.id }) })
                }
                TextButton({ draft = draft.copy(medications = draft.medications + Medication()) }) {
                    Icon(Icons.Filled.Add, null); Spacer(Modifier.width(6.dp)); Text("Add a Medicine")
                }
            }

            if (showProblems && missing != null) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(horizontal = 4.dp)) {
                    Icon(Icons.Filled.ErrorOutline, null, tint = Kc.Red)
                    Spacer(Modifier.width(8.dp))
                    Text(missing, color = Kc.Red)
                }
            }
            Spacer(Modifier.height(8.dp))
        }
        Button(
            {
                if (missing == null) {
                    val c = contact.copy(name = contact.name.trim(), phone = contact.phone.trim(), relationship = contact.relationship.trim())
                    val others = draft.emergencyContacts.filter { it.id != c.id }
                    val kept = draft.emergencyContacts.firstOrNull { it.id == c.id }
                    val list = if (kept != null) draft.emergencyContacts.map { if (it.id == c.id) c else it } else listOf(c) + others
                    model.saveMedical(draft.copy(emergencyContacts = list, medications = draft.medications.filter { it.name.isNotBlank() }))
                    next()
                } else showProblems = true
            },
            Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp).height(52.dp),
        ) { Text("Continue", fontWeight = FontWeight.SemiBold) }
    }

    if (pickBirth) {
        val today = LocalDate.now()
        val state = rememberDatePickerState(
            initialSelectedDateMillis = (draft.birth ?: today.minusYears(60)).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli(),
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
                        draft = draft.copy(birthDate = Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate().toString())
                    }
                    pickBirth = false
                }) { Text("OK") }
            },
            dismissButton = { TextButton({ pickBirth = false }) { Text("Cancel") } },
        ) { DatePicker(state) }
    }
}
