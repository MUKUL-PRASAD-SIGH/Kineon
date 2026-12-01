// Kineon server sign-in, guardian invites (patient side) and tremor alerts (guardian side).
// Twin of the dashboard's /account and /guardian pages; ServerSession.kt holds the state.
package com.kineon.tremortrack.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Key
import androidx.compose.material.icons.filled.NotificationsActive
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
import com.kineon.tremorkit.TremorAlert
import com.kineon.tremortrack.AppModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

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
            delay(30_000)
        }
    }
    KCard {
        CardHeader("Tremor alerts", Icons.Filled.NotificationsActive, Kc.Red)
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
                    status.sustained -> "Tremor-like movement is going on right now."
                    else -> "Nothing sustained right now."
                }, fontWeight = FontWeight.SemiBold, color = if (status?.sustained == true) Kc.Red else MaterialTheme.colorScheme.onSurface)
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
