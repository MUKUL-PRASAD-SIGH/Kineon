// The Account tab: who is signed in, medical details, patient ID, server, live sharing with a doctor, uploads, log out.
// Twin of AccountView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.AddCircle
import androidx.compose.material.icons.filled.Cancel
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.CloudUpload
import androidx.compose.material.icons.filled.Dns
import androidx.compose.material.icons.filled.MedicalServices
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material.icons.filled.Tag
import androidx.compose.material.icons.filled.Watch
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kineon.tremorkit.ApiException
import com.kineon.tremorkit.ScoreStatus
import com.kineon.tremortrack.AppModel
import com.kineon.tremortrack.EmergencyContact
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.roundToInt

@Composable
fun AccountScreen(model: AppModel, modifier: Modifier, onMedical: () -> Unit) {
    val scope = rememberCoroutineScope()
    var check by remember { mutableStateOf<AppModel.ConnectionCheck?>(null) }
    var checking by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var sharingError by remember { mutableStateOf<String?>(null) }
    var sharingStatus by remember { mutableStateOf<String?>(null) }
    var code by remember { mutableStateOf("") }
    var recordToShare by remember { mutableStateOf<AppModel.DoctorApproval?>(null) }
    var confirmLogout by remember { mutableStateOf(false) }
    var editingContact by remember { mutableStateOf<Pair<EmergencyContact, Boolean>?>(null) }

    fun sharing(success: String, action: suspend () -> Unit) = scope.launch {
        busy = true; sharingError = null; sharingStatus = null
        try {
            action()
            sharingStatus = success
        } catch (e: CancellationException) {
            throw e
        } catch (_: ApiException.NotFound) {
            sharingError = "This request could not be found or has expired. Ask your doctor for a new code."
        } catch (e: ApiException.Http) {
            sharingError = when (e.status) {
                403 -> "The code was rejected. Check it with your doctor or ask for a new one."
                422 -> "The server could not accept these details. Review your medical record and try again."
                else -> "Could not complete the request. Check the connection and try again."
            }
        } catch (_: Exception) {
            sharingError = "Could not complete the request. Check the connection and try again."
        } finally {
            busy = false
        }
    }

    Washed {
        Column(
            modifier.fillMaxSize().statusBarsPadding().imePadding().verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp).padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("Account", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold,
                modifier = Modifier.padding(top = 8.dp, start = 4.dp))
            ProfileHeader(model)

            Group {
                Row(Modifier.fillMaxWidth().clickable(onClick = onMedical).padding(vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Filled.MedicalServices, Kc.Red, 40.dp)
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Medical Details", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text(model.medical.summary, style = MaterialTheme.typography.bodyMedium, color = secondaryText, maxLines = 2)
                    }
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = secondaryText)
                }
            }

            Header("Guardian access")
            Group {
                Text("Patient code", style = MaterialTheme.typography.labelMedium, color = secondaryText)
                Text(model.patientCode?.let { "${it.take(3)} ${it.drop(3)}" } ?: "–", fontSize = 34.sp, fontWeight = FontWeight.SemiBold,
                    letterSpacing = 4.sp)
                HorizontalDivider()
                TextButton({ model.switchRole("guardian") }) {
                    Icon(Icons.Filled.Shield, null); Spacer(Modifier.width(8.dp))
                    Text(if (model.guardianAccount != null) "Switch to Guardian" else "Sign in as a Guardian")
                }
            }
            Footer("Give this code to your guardian. In their Guardian home they enter it to add you. Switching keeps you signed in here.")
            GuardianInviteCard(model)
            DoctorShareCard(model)
            GuardianRelayDemoCard(model.guardianRelayDemo, "patient")

            Header("Emergency Contacts")
            Group {
                model.medical.emergencyContacts.forEachIndexed { i, c ->
                    if (i > 0) HorizontalDivider()
                    ContactRow(c) { editingContact = c to false }
                }
                if (model.medical.emergencyContacts.isNotEmpty()) HorizontalDivider()
                TextButton({ editingContact = EmergencyContact() to true }) {
                    Icon(Icons.Filled.AddCircle, null); Spacer(Modifier.width(6.dp)); Text("Add Emergency Contact")
                }
            }
            Footer(if (model.medical.emergencyContacts.isEmpty()) "Add someone to call if you need help, like a family member or carer."
                   else "Tap a contact to edit or remove it.")

            model.account?.let { account ->
                Header("Account")
                Group {
                    var name by remember(account.name) { mutableStateOf(account.name) }
                    OutlinedTextField(name, { name = it; model.rename(it.trim()) }, Modifier.fillMaxWidth(),
                        label = { Text("Name") }, singleLine = true)
                    Fact(if (account.method.name == "PHONE") "Phone" else "Email", account.contact)
                    Fact("Signed in with", account.method.title)
                    Fact("Member since", account.since.local(mediumDate))
                }
                Footer("Demo sign-in: these details are kept on this phone only.")
            }

            Header("Readings")
            Group {
                OutlinedTextField(model.patientIdText, { model.updatePatientIdText(it) }, Modifier.fillMaxWidth(),
                    label = { Text("Patient ID") }, leadingIcon = { Icon(Icons.Filled.Tag, null) }, singleLine = true,
                    isError = model.patientProblem != null)
                model.patientProblem?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            }
            Footer(if (model.onDeviceDemo) "Readings are scored and saved on this phone."
                else "Readings are saved on this phone and synced under this patient ID.")

            if (!model.onDeviceDemo) {
                Header("Clinic server")
                Group {
                    OutlinedTextField(model.serverText, { model.updateServerText(it); check = null }, Modifier.fillMaxWidth(),
                        label = { Text("Server") }, placeholder = { Text("http://<laptop-lan-ip>:8000") },
                        leadingIcon = { Icon(Icons.Filled.Dns, null) }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Status", Modifier.weight(1f))
                        val (text, tint) = when (model.serverReachable) {
                            true -> "Connected" to Kc.Green
                            false -> "Not reachable" to Kc.Orange
                            null -> "Checking…" to Kc.Gray
                        }
                        Box(Modifier.size(8.dp).clip(CircleShape).background(tint))
                        Spacer(Modifier.width(6.dp))
                        Text(text)
                    }
                    OutlinedButton({ scope.launch { checking = true; check = model.testConnection(); checking = false } },
                        enabled = !checking && model.server != null) { Text(if (checking) "Checking…" else "Test connection") }
                    check?.let {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(if (it.ok) Icons.Filled.CheckCircle else Icons.Filled.Cancel, null, tint = if (it.ok) Kc.Green else Kc.Red,
                                modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(6.dp))
                            Text(it.message, color = if (it.ok) Kc.Green else Kc.Red, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                Footer("Only use a server on a network you trust. It has no sign-in.")

                Header("Live sharing with a doctor")
                Group {
                    OutlinedTextField(code, { v -> code = v.filter { it.isDigit() }.take(6) }, Modifier.fillMaxWidth(),
                        label = { Text("Six-digit code") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword))
                    Button({
                        val c = code
                        sharing("Approved. Ask your doctor to confirm on their dashboard.") { model.approveDoctor(c); code = "" }
                    }, enabled = !busy && code.length == 6 && model.patientId != null && model.server != null) {
                        Text("Approve live sharing")
                    }
                    sharingStatus?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                    sharingError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                }
                Footer("Enter your doctor's code to approve live tremor sharing. After they confirm, your readings and medical details are saved in your clinic file. Ending live sharing leaves the saved file available.")

                val approvals = model.doctorApprovals
                if (approvals.isNotEmpty()) {
                    Header("Approved requests")
                    Group {
                        approvals.forEachIndexed { i, a ->
                            if (i > 0) HorizontalDivider()
                            Text(a.approvedAt.local(DateTimeFormatter.ofPattern("d MMM, HH:mm").withZone(ZoneId.systemDefault())))
                            TextButton({ recordToShare = a }, enabled = !busy) {
                                Text(if (a.sharedRecord) "Send updated medical record" else "Share medical record")
                            }
                            TextButton({
                                sharing("Live sharing stopped. Your saved file remains available.") { model.endDoctorAccess(a) }
                            }, enabled = !busy) { Text("Stop live sharing", color = MaterialTheme.colorScheme.error) }
                        }
                    }
                }
            }

            Header("Smartwatch")
            Group {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Filled.Watch, Kc.Gray, 30.dp)
                    Spacer(Modifier.width(12.dp))
                    Text("Wear OS support is planned. Readings on Android come from this phone for now.",
                        style = MaterialTheme.typography.bodyMedium, color = secondaryText)
                }
            }

            if (!model.onDeviceDemo) {
                Header("Uploads")
                Group {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconTile(Icons.Filled.CloudUpload, Kc.Orange, 30.dp)
                        Spacer(Modifier.width(12.dp))
                        Text("Waiting to upload", Modifier.weight(1f))
                        Text("${model.pendingUploads}")
                    }
                    OutlinedButton({ scope.launch { model.sendPending() } }, enabled = model.pendingUploads > 0) { Text("Send now") }
                }
            }
            if (model.historyStorageFailed) {
                Text("Reading history could not be saved on this phone.", color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall)
            }

            Spacer(Modifier.height(8.dp))
            Button({ confirmLogout = true }, Modifier.fillMaxWidth(),
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.surfaceContainer,
                    contentColor = MaterialTheme.colorScheme.error)) { Text("Log Out") }
            Disclaimer()
        }
    }

    editingContact?.let { (c, isNew) ->
        EmergencyContactEditor(c, isNew, onDismiss = { editingContact = null }, save = { model.saveEmergencyContact(it) },
            delete = if (isNew) null else ({ model.removeEmergencyContacts(setOf(c.id)) }))
    }
    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("Log out of Kineon?") },
            text = { Text(if (model.onDeviceDemo) "Readings stay on this phone. Medical details are deleted."
                else "Your readings and clinic sharing stay on the server. Medical details on this phone are deleted.") },
            confirmButton = { TextButton({ confirmLogout = false; model.signOut() }) { Text("Log Out", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ confirmLogout = false }) { Text("Cancel") } },
        )
    }
    recordToShare?.let { approval ->
        AlertDialog(
            onDismissRequest = { recordToShare = null },
            title = { Text("Share your medical record?") },
            text = { Text("Your doctor will receive the current medical details saved on this phone, including medications, allergies and notes.") },
            confirmButton = {
                TextButton({ recordToShare = null; sharing("Medical record shared.") { model.updateDoctorRecord(approval) } }) {
                    Text("Share record")
                }
            },
            dismissButton = { TextButton({ recordToShare = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Header(text: String) {
    Text(text.uppercase(), style = MaterialTheme.typography.labelMedium, color = secondaryText,
        modifier = Modifier.padding(start = 16.dp, top = 12.dp))
}

@Composable
private fun Footer(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = secondaryText, modifier = Modifier.padding(horizontal = 16.dp))
}

@Composable
private fun Group(content: @Composable ColumnScope.() -> Unit) {
    Surface(shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
}

@Composable
private fun Fact(label: String, value: String) {
    Row {
        Text(label, Modifier.weight(1f))
        Text(value, color = secondaryText, maxLines = 1)
    }
}

/** A monogram, the name and contact, and one strip of figures. */
@Composable
private fun ProfileHeader(model: AppModel) {
    val points = model.timeline?.points.orEmpty()
    val readings = points.count { it.result.status == ScoreStatus.OK }
    val zone = ZoneId.systemDefault()
    val days = points.map { it.at.atZone(zone).toLocalDate() }.toSet().size
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(
            Modifier.size(84.dp).clip(CircleShape).background(Brush.verticalGradient(listOf(Color(0xFFA8A8A8), Color(0xFF858585)))),
            contentAlignment = Alignment.Center,
        ) { Text(model.account?.initials ?: "?", color = Color.White, fontSize = 34.sp, fontWeight = FontWeight.Medium) }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(model.account?.name ?: "Not signed in", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
            model.account?.contact?.let { Text(it, color = secondaryText, style = MaterialTheme.typography.bodyMedium) }
        }
        Surface(shape = RoundedCornerShape(22.dp), color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth()) {
            Row(Modifier.padding(vertical = 12.dp)) {
                Figure("$readings", "Readings", Modifier.weight(1f))
                Figure("$days", if (days == 1) "Day tracked" else "Days tracked", Modifier.weight(1f))
                Figure(model.usual?.roundToInt()?.toString() ?: "–", "Usual score", Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun Figure(value: String, label: String, modifier: Modifier) {
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
        Text(label, style = MaterialTheme.typography.labelMedium, color = secondaryText)
    }
}
