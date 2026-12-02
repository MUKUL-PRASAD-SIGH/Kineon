// Kineon server sign-in, guardian invites (patient side) and tremor alerts (guardian side).
// Twin of the dashboard's /account and /guardian pages; ServerSession.kt holds the state.
package com.kineon.tremortrack.ui

import android.Manifest
import android.content.Intent
import androidx.core.net.toUri
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import com.kineon.tremorkit.Emergency
import com.kineon.tremorkit.EmergencyState
import com.kineon.tremorkit.GuardianState
import com.kineon.tremorkit.GuardianText
import com.kineon.tremorkit.DoctorInvite
import androidx.compose.material3.Checkbox
import androidx.compose.material.icons.filled.MedicalServices
import com.kineon.tremorkit.ClinicalReplay
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.background
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Key
import androidx.compose.material.icons.filled.NotificationsActive
import androidx.compose.material.icons.filled.Sensors
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.AccountRole
import com.kineon.tremorkit.AlertState
import com.kineon.tremorkit.AlertVerdict
import com.kineon.tremorkit.GuardianInvite
import com.kineon.tremorkit.GuardianRelayFixture
import com.kineon.tremorkit.ScoreDisplay
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.TremorAlert
import com.kineon.tremortrack.AppModel
import com.kineon.tremortrack.GuardianRelayDemo
import java.time.Instant
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

private val windowTime = DateTimeFormatter.ofPattern("EEE HH:mm:ss")

@Composable
fun GuardianRelayDemoCard(relay: GuardianRelayDemo, role: String) {
    if (!relay.visibleFor(role)) return
    KCard {
        CardHeader("Illustrative live relay", Icons.Filled.Sensors, Kc.Indigo)
        Text(relay.status)
        if (role == "patient") {
            Text("Each live recording window sends a fixed demo sample.", color = secondaryText)
        } else {
            val received = relay.receivedAt
            if (received == null) {
                Text("Waiting for the first demo sample.", color = secondaryText)
            } else {
                Text("Demo score ${GuardianRelayFixture.SAMPLE_SCORE}", fontWeight = FontWeight.SemiBold)
                Text("Received ${received.local(shortTime)}", color = secondaryText)
            }
        }
    }
}

@Composable
fun GuardianLivePhoneReadingCard(model: AppModel) {
    val session = model.serverSession
    val patientId = session.patientId ?: return
    if (session.account?.role != AccountRole.GUARDIAN) return
    var now by remember { mutableStateOf(Instant.now()) }
    LaunchedEffect(model.appInForeground, session.token, session.patientId) {
        if (!model.appInForeground) return@LaunchedEffect
        while (isActive) {
            session.refreshLiveReading()
            now = Instant.now()
            delay(if (session.liveReadingAccess == false) 15_000 else 2_000)
        }
    }
    KCard {
        CardHeader("Live phone readings", Icons.Filled.Sensors, Kc.Teal)
        val reading = session.liveReading
        when {
            session.liveReadingAccess == false ->
                Text("Live phone sharing is disabled for this pairing.", color = secondaryText)
            reading == null -> Text(when {
                session.liveReadingError -> "Cannot reach the server."
                session.liveReadingAccess == true -> "Waiting for a live recording on the patient phone."
                else -> "Checking for phone readings…"
            }, color = secondaryText)
            else -> {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                    ResultSummary(ScoreDisplay.of(reading.result, Source.PHONE))
                }
                reading.result.dominantHz?.takeIf { reading.result.tremorScore != null }?.let { frequency ->
                    Text("Dominant frequency ${"%.1f".format(frequency)} Hz", color = secondaryText)
                }
                val sampleRate = reading.sampleRateHz
                val sampleCount = reading.sampleCount
                if (sampleRate != null && sampleCount != null) {
                    Text("Motion sensor · $sampleCount samples at ${"%.1f".format(sampleRate)} Hz", color = secondaryText)
                }
                Text("Window started ${reading.at.local(windowTime)}", color = secondaryText)
                Text(when {
                    session.liveReadingError -> "Connection interrupted. Showing the last reading."
                    now.epochSecond - reading.at.epochSecond > 30 -> "Waiting for a new window."
                    else -> "Recent live reading"
                }, color = secondaryText)
            }
        }
    }
    session.liveTrends?.let { days ->
        PhoneTrends(days, now, session.token, patientId) { session.illustrativeLiveTrends(patientId) }
    }
}

/** Sign in to the Kineon server, or create an account. A patient account uses this phone's patient ID. */
@Composable
fun ServerSignIn(model: AppModel, role: AccountRole) {
    val session = model.serverSession
    val scope = rememberCoroutineScope()
    var register by remember { mutableStateOf(false) }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(!register, { register = false }, { Text("Sign in") })
            FilterChip(register, { register = true }, { Text("Create account") })
        }
        OutlinedTextField(email, { email = it }, Modifier.fillMaxWidth(), label = { Text("Email") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email))
        OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), singleLine = true,
            label = { Text(if (register) "Password (at least 8 characters)" else "Password") },
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
        if (role == AccountRole.PATIENT && register) {
            Text("Patient ID: ${model.patientId ?: "set it in Setup first"}", color = secondaryText,
                style = MaterialTheme.typography.bodySmall)
        }
        session.error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        Button({
            busy = true
            scope.launch {
                if (register) session.register(email, password, role, if (role == AccountRole.PATIENT) model.patientId else null)
                else session.signIn(email, password)
                busy = false
            }
        }, Modifier.fillMaxWidth(), enabled = !busy && email.contains('@') && password.length >= (if (register) 8 else 1) &&
            (role == AccountRole.GUARDIAN || !register || model.patientId != null)) {
            Text(if (register) "Create account" else "Sign in")
        }
    }
}

/** Patient: invite a guardian with a one-time code, so they get tremor alerts and can answer them. */
@Composable
fun GuardianInviteCard(model: AppModel) {
    val session = model.serverSession
    val scope = rememberCoroutineScope()
    var invite by remember { mutableStateOf<GuardianInvite?>(null) }
    LaunchedEffect(session.token) { session.loadAccount() }
    KCard {
        CardHeader("Guardian alerts", Icons.Filled.Key, Kc.Indigo)
        val account = session.account
        if (!session.signedIn || account == null) {
            Text("Sign in to the Kineon server to invite a guardian. They get an alert when tremor lasts, and can tell your " +
                "doctor what happened.", color = secondaryText)
            ServerSignIn(model, AccountRole.PATIENT)
        } else if (account.role != AccountRole.PATIENT) {
            Text("This server account is a guardian account. Sign out and sign in as the patient.", color = secondaryText)
            TextButton({ scope.launch { session.signOut() } }) { Text("Sign out") }
        } else {
            Text("Signed in as ${account.email}", color = secondaryText)
            invite?.let {
                Text("${it.code.take(4)}-${it.code.drop(4)}", fontSize = 30.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 3.sp)
                Text("Give this code to your guardian. It works once, for 24 hours.", color = secondaryText,
                    style = MaterialTheme.typography.bodySmall)
            }
            Button({ scope.launch { invite = session.invite() } }, Modifier.fillMaxWidth()) { Text("Create invite code") }
            TextButton({ scope.launch { session.signOut(); invite = null } }) { Text("Sign out of the server") }
        }
    }
}

private val SHARE_DAYS = listOf(7 to "1 week", 30 to "1 month", 90 to "3 months", 180 to "6 months", 365 to "1 year")

/** Patient: consent to share with a doctor (a one-time code, for the days chosen), and see or stop each share. */
@Composable
fun DoctorShareCard(model: AppModel) {
    val session = model.serverSession
    val scope = rememberCoroutineScope()
    var days by remember { mutableStateOf(90) }
    var shareRecord by remember { mutableStateOf(true) }
    var agreed by remember { mutableStateOf(false) }
    var invite by remember { mutableStateOf<DoctorInvite?>(null) }
    val account = session.account
    if (!session.signedIn || account == null || account.role != AccountRole.PATIENT) return
    LaunchedEffect(session.token, account.id) { session.loadDoctors() }
    KCard {
        CardHeader("Share with a doctor", Icons.Filled.MedicalServices, Kc.Teal)
        Text("Your doctor creates a doctor account on the Kineon dashboard. Create a code and give it to them. " +
            "It works once, for 24 hours.", color = secondaryText)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            SHARE_DAYS.forEach { (d, label) ->
                FilterChip(days == d, { days = d; agreed = false }, label = { Text(label) })
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(shareRecord, { shareRecord = it; agreed = false })
            Text("Include my medical record (diagnosis, medicines, emergency contacts)")
        }
        Text("I let the doctor who enters this code see my tremor history, daily summaries, alerts with my guardians' " +
            "answers, and who my guardians are${if (shareRecord) ", and my medical record" else ""}, for $days days. " +
            "Kineon does not diagnose. I can stop sharing at any time here.",
            style = MaterialTheme.typography.bodySmall)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(agreed, { agreed = it })
            Text("I agree")
        }
        invite?.let {
            Text("${it.code.take(4)}-${it.code.drop(4)}", fontSize = 30.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 3.sp)
            Text("Give this code to your doctor. Access lasts ${it.accessDays} days" +
                (if (it.shareRecord) ", with your medical record." else ", without your medical record."),
                color = secondaryText, style = MaterialTheme.typography.bodySmall)
        }
        session.error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        Button({ scope.launch { invite = session.inviteDoctor(days, shareRecord); agreed = false } }, Modifier.fillMaxWidth(),
            enabled = agreed) { Text("Create doctor code") }
        HorizontalDivider()
        Text("Doctors you share with", style = MaterialTheme.typography.labelMedium, color = secondaryText)
        if (session.doctors.isEmpty()) Text("You are not sharing with a doctor.", color = secondaryText)
        session.doctors.forEach { d ->
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(d.displayName ?: d.email, fontWeight = FontWeight.Medium)
                    Text("Until ${d.expiresAt.local(mediumDate)}" + (if (d.shareRecord) " · with medical record" else ""),
                        color = secondaryText, style = MaterialTheme.typography.bodySmall)
                }
                TextButton({ scope.launch { session.stopSharing(d.doctorId) } }) { Text("Stop sharing") }
            }
        }
    }
}

/** Shown wherever a clinical replay's readings appear: they are a real patient's recording, not this watch's. */
@Composable
fun ReplayBanner(r: ClinicalReplay) {
    Column(Modifier.fillMaxWidth().background(Kc.Indigo.copy(alpha = 0.12f), RoundedCornerShape(10.dp)).padding(10.dp)) {
        Text(if (r.running) "Clinical replay playing" else "Clinical replay", color = Kc.Indigo,
            fontWeight = FontWeight.SemiBold)
        Text(r.label, style = MaterialTheme.typography.bodySmall)
        Text("${r.case.title}: ${r.case.person}", style = MaterialTheme.typography.bodySmall, color = secondaryText)
        val grade = when (r.currentClinicianGrade) { 0 -> "no tremor"; 1 -> "slight tremor"; 2 -> "mild tremor"; else -> null }
        Text("${r.played} of ${r.total} windows" + (r.currentExercise?.let { " · $it" } ?: "") +
            (grade?.let { " · clinician: $it" } ?: ""), style = MaterialTheme.typography.bodySmall, color = secondaryText)
        Text("Source: ${r.case.source.dataset} (${r.case.source.licence})", style = MaterialTheme.typography.labelSmall,
            color = secondaryText)
    }
}

private val CAUSES = listOf(
    "brushing" to "Brushing", "electric_toothbrush" to "Electric toothbrush", "eating_with_hand" to "Eating",
    "cooking" to "Cooking", "washing" to "Washing", "writing" to "Writing or typing", "walking" to "Walking",
    "vehicle" to "In a vehicle", "phone_or_device" to "Vibrating device", "cold_or_shivering" to "Cold or shivering",
    "loose_watch" to "Loose watch", "other" to "Something else",
)

/** Guardian: link a patient, see their tremor alerts, and answer each one after calling them. */
@Composable
fun GuardianAlertsCard(model: AppModel) {
    val session = model.serverSession
    val scope = rememberCoroutineScope()
    var code by remember { mutableStateOf("") }
    var answering by remember { mutableStateOf<TremorAlert?>(null) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(session.token, session.patientId) {
        session.loadAccount()
        if (Build.VERSION.SDK_INT >= 33 && session.signedIn) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
        while (isActive && session.signedIn) {  // refresh while this card is on screen
            session.refreshAlerts()
            delay(if (session.replay?.running == true) 5_000 else 30_000)  // quicker while a replay plays
        }
    }
    KCard {
        CardHeader("Tremor alerts", Icons.Filled.NotificationsActive, Kc.Red)
        session.replay?.let { ReplayBanner(it) }
        val account = session.account
        when {
            !session.signedIn || account == null -> {
                Text("Sign in to the Kineon server to get your patient's tremor alerts.", color = secondaryText)
                ServerSignIn(model, AccountRole.GUARDIAN)
            }
            account.role != AccountRole.GUARDIAN -> {
                Text("This server account is a patient account. Sign out and sign in as a guardian.", color = secondaryText)
                TextButton({ scope.launch { session.signOut() } }) { Text("Sign out") }
            }
            account.patients.isEmpty() -> {
                Text("Ask your patient for their invite code (Account tab, Guardian alerts) and enter it here.", color = secondaryText)
                OutlinedTextField(code, { code = it.uppercase() }, Modifier.fillMaxWidth(), label = { Text("Invite code") },
                    singleLine = true)
                session.error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                Button({ scope.launch { if (session.link(code)) code = "" } }, Modifier.fillMaxWidth(),
                    enabled = code.filter { it.isLetterOrDigit() }.length == 8) { Text("Link patient") }
            }
            else -> {
                val status = session.status
                Text(when {
                    status == null -> "Checking…"
                    status.sustained -> "Tremor has kept a steady rhythm for several minutes. An alert is open."
                    status.concern -> "Watching: tremor-like movement for about a minute. Not confirmed yet, so no alert."
                    else -> "Nothing sustained right now."
                }, fontWeight = FontWeight.SemiBold, color = when {
                    status?.sustained == true -> Kc.Red
                    status?.concern == true -> Kc.Orange
                    else -> MaterialTheme.colorScheme.onSurface
                })
                Text(if (session.doctors.isEmpty()) "Your answers are saved for their doctor; the patient has not shared with a doctor yet."
                    else "Your answers go to ${session.doctors.joinToString { it.displayName ?: it.email }} (shared by the patient).",
                    color = secondaryText, style = MaterialTheme.typography.bodySmall)
                val open = session.alerts.filter { it.status == AlertState.OPEN }
                if (open.isEmpty()) Text("No alerts waiting for an answer.", color = secondaryText)
                open.forEach { a ->
                    HorizontalDivider()
                    Text("Started ${a.startedAt.local(shortTime)} · ${a.tremorWindows} readings at or above ${a.threshold.toInt()}",
                        style = MaterialTheme.typography.bodyMedium)
                    Button({ answering = a }, Modifier.fillMaxWidth()) { Text("I called them. Answer") }
                }
                val done = session.alerts.filter { it.status != AlertState.OPEN }.take(3)
                if (done.isNotEmpty()) {
                    HorizontalDivider()
                    Text("Recently answered", style = MaterialTheme.typography.labelMedium, color = secondaryText)
                    done.forEach { a ->
                        Text("${a.startedAt.local(shortTime)}: ${a.status.name.lowercase().replace('_', ' ')}" +
                            (a.cause?.let { " ($it)" } ?: ""), color = secondaryText, style = MaterialTheme.typography.bodySmall)
                    }
                }
                TextButton({ scope.launch { session.signOut() } }) { Text("Sign out of the server") }
            }
        }
    }
    answering?.let { a -> AnswerDialog(a, { answering = null }) { v -> scope.launch { if (session.answer(a.id, v)) answering = null } } }
}

@Composable
private fun AnswerDialog(alert: TremorAlert, dismiss: () -> Unit, send: (AlertVerdict) -> Unit) {
    var cause by remember { mutableStateOf("brushing") }
    var note by remember { mutableStateOf("") }
    var medication by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = dismiss,
        title = { Text("What was it?") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("If it was a false positive, what were they doing?", style = MaterialTheme.typography.bodySmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    CAUSES.forEach { (value, name) -> FilterChip(cause == value, { cause = value }, { Text(name) }) }
                }
                OutlinedTextField(note, { note = it.take(500) }, Modifier.fillMaxWidth(), label = { Text("Note for the doctor") })
                OutlinedTextField(medication, { medication = it.take(300) }, Modifier.fillMaxWidth(),
                    label = { Text("Medication note") }, singleLine = true)
            }
        },
        confirmButton = {
            Column(horizontalAlignment = androidx.compose.ui.Alignment.End) {
                Button({ send(AlertVerdict(AlertState.TREMOR_CONFIRMED, note = note.ifBlank { null },
                    medicationNote = medication.ifBlank { null })) }) { Text("It was tremor") }
                OutlinedButton({ send(AlertVerdict(AlertState.FALSE_POSITIVE, cause = cause, note = note.ifBlank { null },
                    medicationNote = medication.ifBlank { null })) }) { Text("False positive") }
                TextButton({ send(AlertVerdict(AlertState.UNSURE, note = note.ifBlank { null },
                    medicationNote = medication.ifBlank { null })) }) { Text("Not sure") }
            }
        },
        dismissButton = { TextButton(dismiss) { Text("Later") } },
    )
}

/**
 * The patient's watch, live, for the guardian (GET /v2/patients/{pid}/live every 5 s, docs/guardian-app.md): the
 * status, the newest reading with the model's answer, and an open emergency with its location, a call button and
 * the guardian's answer. Readings come from the patient's iPhone through the Kineon server. A simulated emergency
 * (the watch's Simulate page) is always marked SIMULATED.
 */
@Composable
fun GuardianLiveCard(model: AppModel) {
    val session = model.serverSession
    val account = session.account
    val pid = session.patientId
    if (!session.signedIn || account?.role != AccountRole.GUARDIAN || pid == null) return
    val name = model.guardianProfile?.patientName?.takeIf { it.isNotBlank() } ?: pid
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var now by remember { mutableStateOf(Instant.now()) }
    var answering by remember { mutableStateOf<Emergency?>(null) }
    LaunchedEffect(session.token, pid, name) {
        while (isActive && session.signedIn) {
            session.refreshLive(name)
            now = Instant.now()
            delay(5_000)
        }
    }
    val live = session.live
    val tint = when (live?.state) {
        GuardianState.EMERGENCY -> Kc.Red
        GuardianState.WATCHING -> Kc.Orange
        GuardianState.QUIET -> Kc.Green
        null -> Kc.Gray
    }
    KCard {
        CardHeader("Live from the watch", Icons.Filled.Sensors, tint,
            detail = if (session.liveUnreachable) "Server unreachable" else session.liveUpdatedAt?.let { "Updated ${it.local(shortTime)}" })
        Text(GuardianText.headline(live, name), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = tint)
        GuardianText.detail(live, name).takeIf { it.isNotEmpty() }?.let { Text(it, color = secondaryText) }
        if (live != null) Text(GuardianText.watchSeen(live.watchSeenAt, now), color = secondaryText, style = MaterialTheme.typography.bodySmall)
        live?.reading?.let { p ->
            HorizontalDivider()
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (live.readingSimulated) SimulatedBadge()
                Text("Newest reading, ${p.at.local(shortTime)}", style = MaterialTheme.typography.labelMedium, color = secondaryText)
            }
            Text(GuardianText.reading(p), fontWeight = FontWeight.SemiBold)
            live.decision?.let { Text(GuardianText.model(it), color = secondaryText, style = MaterialTheme.typography.bodySmall) }
        }
        live?.emergency?.takeIf { it.state == EmergencyState.OPEN }?.let { e ->
            HorizontalDivider()
            if (e.simulated) SimulatedBadge()
            Text("Since ${GuardianText.time(e.startedAt)} · ${GuardianText.measures(e)}", fontWeight = FontWeight.Medium)
            val loc = e.location
            if (loc == null) Text("Location not shared.", color = secondaryText)
            else {
                Text("Location: ${GuardianText.place(loc)}", color = secondaryText)
                OutlinedButton({
                    val uri = "geo:${loc.latitude},${loc.longitude}?q=${loc.latitude},${loc.longitude}".toUri()
                    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, uri)) }
                }, Modifier.fillMaxWidth()) { Text("Open in Maps") }
            }
            val number = GuardianText.emergencyNumber(LocalConfiguration.current.locales[0].country)
            OutlinedButton({ runCatching { context.startActivity(Intent(Intent.ACTION_DIAL, "tel:$number".toUri())) } },
                Modifier.fillMaxWidth()) { Text("Call emergency services ($number)") }
            Button({ answering = e }, Modifier.fillMaxWidth()) { Text("I checked on them") }
        }
    }
    answering?.let { e ->
        EmergencyAnswerDialog(name, { answering = null }) { verdict, note ->
            scope.launch { if (session.answerEmergency(e.id, verdict, note, name)) answering = null }
        }
    }
}

@Composable
private fun SimulatedBadge() {
    Text("SIMULATED", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 11.sp,
        modifier = Modifier.background(Kc.Orange, RoundedCornerShape(6.dp)).padding(horizontal = 8.dp, vertical = 2.dp))
}

@Composable
private fun EmergencyAnswerDialog(name: String, dismiss: () -> Unit, send: (verdict: String, note: String) -> Unit) {
    var note by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = dismiss,
        title = { Text("What did you find?") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Your answer goes into $name's history for their doctor.", color = secondaryText)
                OutlinedTextField(note, { note = it.take(1000) }, Modifier.fillMaxWidth(), label = { Text("Note (optional)") })
            }
        },
        confirmButton = { TextButton({ send("confirmed", note) }) { Text("It was tremor") } },
        dismissButton = { TextButton({ send("false_alarm", note) }) { Text("It was a false alarm") } },
    )
}
