// The guardian's app: sign-in (shared LoginScreen) is handled by the shell; this is setup, then home.
// After the server sign-in and the patient's invite code, home shows the patient's watch live (GuardianLiveCard):
// readings from the patient's iPhone reach this phone through the Kineon server on the laptop.
package com.kineon.tremortrack.ui.guardian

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
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import kotlinx.coroutines.launch
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.material3.OutlinedButton
import androidx.compose.material.icons.filled.Dns
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.AppModel
import com.kineon.tremorkit.ScoreDisplay
import com.kineon.tremorkit.Source
import com.kineon.tremortrack.GuardianProfile
import com.kineon.tremortrack.ui.*

@Composable
fun GuardianApp(model: AppModel) {
    if (model.guardianProfile == null) GuardianSetup(model) else GuardianHome(model)
}

private val relationships = listOf("Daughter", "Son", "Wife", "Husband", "Partner", "Mother", "Father", "Sister", "Brother", "Friend", "Carer")

/** Who does the guardian look after? Required before home. */
@Composable
private fun GuardianSetup(model: AppModel) {
    var patient by remember { mutableStateOf("") }
    var relationship by remember { mutableStateOf("") }
    var logOut by remember { mutableStateOf(false) }
    Washed(Kc.Indigo) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(top = 56.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("STEP 1 OF 1", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = secondaryText)
                Text("Who do you look after?", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
                Text("Kineon will show their tremor here once they share it with you. This stays on this phone.", color = secondaryText)
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(patient, { patient = it }, Modifier.fillMaxWidth(), label = { Text("Their name") }, singleLine = true)
                OutlinedTextField(relationship, { relationship = it }, Modifier.fillMaxWidth(),
                    label = { Text("Relationship, e.g. Daughter") }, singleLine = true)
                androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (r in relationships) {
                        androidx.compose.material3.AssistChip({ relationship = r }, { Text(r) })
                    }
                }
            }
            Button(
                { model.saveGuardianProfile(GuardianProfile(patient.trim(), relationship.trim())) },
                Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp).height(52.dp),
                enabled = patient.isNotBlank(),
            ) { Text("Continue", fontWeight = FontWeight.SemiBold) }
            TextButton({ logOut = true }, Modifier.align(Alignment.CenterHorizontally)) { Text("Log Out") }
        }
    }
    if (logOut) LogOutDialog({ logOut = false }) { model.signOutGuardian() }
}

@Composable
private fun LogOutDialog(dismiss: () -> Unit, confirm: () -> Unit) {
    AlertDialog(
        onDismissRequest = dismiss,
        title = { Text("Log out of Kineon?") },
        text = { Text("The details you entered as a guardian on this phone are deleted.") },
        confirmButton = { TextButton({ dismiss(); confirm() }) { Text("Log Out", color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton(dismiss) { Text("Cancel") } },
    )
}

@Composable
private fun GuardianHome(model: AppModel) {
    val account = model.guardianAccount
    val profile = model.guardianProfile
    val linked = model.linkedPatient()
    var logOut by remember { mutableStateOf(false) }
    Washed(Kc.Indigo) {
        Column(
            Modifier.fillMaxSize().statusBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(account?.firstName?.let { "Hello, $it" } ?: "Hello", style = MaterialTheme.typography.headlineLarge,
                fontWeight = FontWeight.Bold, modifier = Modifier.padding(start = 4.dp, top = 56.dp))
            KCard {
                CardHeader("Looking after", Icons.Filled.Person, Kc.Indigo)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Filled.Person, Kc.Indigo, 44.dp)
                    Spacer(Modifier.width(14.dp))
                    Column {
                        Text(linked?.name ?: profile?.patientName.orEmpty(), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                        if (!profile?.relationship.isNullOrEmpty()) Text(profile!!.relationship, color = secondaryText)
                    }
                }
            }
            GuardianServerCard(model)
            GuardianLiveCard(model)
            GuardianLivePhoneReadingCard(model)
            if (model.serverSession.liveReadingAccess != true) {
                GuardianRelayDemoCard(model.guardianRelayDemo, "guardian")
            }
            GuardianAlertsCard(model)
            DailySummaryCards(model, com.kineon.tremorkit.AccountRole.GUARDIAN)
            if (linked == null) AddPatientCard(model) else ReadingsCard(model, linked)
            KCard {
                CardHeader("Account", Icons.Filled.Shield, Kc.Indigo)
                Text(account?.name.orEmpty(), fontWeight = FontWeight.Medium)
                Text(account?.contact.orEmpty(), color = secondaryText)
                TextButton({ model.switchRole("patient") }) {
                    Icon(Icons.Filled.Person, null); Spacer(Modifier.width(8.dp))
                    Text(if (model.account != null) "Switch to Patient" else "Sign in as a Patient")
                }
            }
            Button({ logOut = true }, Modifier.fillMaxWidth(),
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.surfaceContainer,
                    contentColor = MaterialTheme.colorScheme.error)) { Text("Log Out") }
            Disclaimer()
        }
    }
    if (logOut) LogOutDialog({ logOut = false }) { model.signOutGuardian() }
}

/** Adds a patient made on this phone by their six-digit code, shown in the patient's Account tab. */
@Composable
private fun AddPatientCard(model: AppModel) {
    var code by remember { mutableStateOf("") }
    var wrong by remember { mutableStateOf(false) }
    KCard {
        CardHeader("Tremor readings", Icons.Filled.GraphicEq, Kc.Indigo)
        Text("Not connected yet", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        Text("Enter your patient's code to add them. They find it in their Account tab, under Guardian access.", color = secondaryText)
        OutlinedTextField(code, { v -> code = v.filter { it.isDigit() }.take(6); wrong = false }, Modifier.fillMaxWidth(),
            label = { Text("Patient code") }, singleLine = true, isError = wrong,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword))
        if (wrong) Text("No patient on this phone has that code. Check it with them.", color = MaterialTheme.colorScheme.error,
            style = MaterialTheme.typography.bodySmall)
        Button({ if (!model.linkPatient(code)) wrong = true }, Modifier.fillMaxWidth(), enabled = code.length == 6) { Text("Add patient") }
    }
}

/** The added patient's latest reading from this phone. Shows "No readings" rather than a guess. */
@Composable
private fun ReadingsCard(model: AppModel, linked: AppModel.PatientRef) {
    // Readings are held on the phone for the patient who is signed in here.
    val sameSession = model.account != null && model.patientId == linked.patientId
    val display = if (sameSession) model.latest?.let { ScoreDisplay.of(it, model.latestSource ?: Source.PHONE) } else null
    KCard {
        CardHeader("Tremor readings", Icons.Filled.GraphicEq, Kc.Indigo, detail = if (sameSession) model.latestAt?.shortAgo() else null)
        if (display != null) {
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { ResultSummary(display) }
        } else {
            Text("No readings yet", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(if (sameSession) "${linked.name} hasn't recorded a reading yet."
                else "Readings appear here while ${linked.name} is signed in on this phone.", color = secondaryText)
        }
        TextButton({ model.unlinkPatient() }) { Text("Remove patient", color = MaterialTheme.colorScheme.error) }
    }
}

/** The Kineon server on the laptop: the patient's iPhone uploads to it and this phone reads from it. */
@Composable
private fun GuardianServerCard(model: AppModel) {
    val scope = rememberCoroutineScope()
    var checking by remember { mutableStateOf(false) }
    var check by remember { mutableStateOf<AppModel.ConnectionCheck?>(null) }
    KCard {
        CardHeader("Kineon server", Icons.Filled.Dns, Kc.Indigo)
        Text("The same address the patient's iPhone uses, e.g. http://192.168.1.10:8000.", color = secondaryText)
        OutlinedTextField(model.serverText, { model.updateServerText(it); check = null }, Modifier.fillMaxWidth(),
            label = { Text("Server") }, placeholder = { Text("http://<laptop-lan-ip>:8000") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
        OutlinedButton({ scope.launch { checking = true; check = model.testConnection(); checking = false } },
            enabled = !checking && model.server != null) { Text(if (checking) "Checking…" else "Test connection") }
        check?.let { Text(it.message, color = if (it.ok) Kc.Green else Kc.Red, style = MaterialTheme.typography.bodySmall) }
    }
}
