// First run: a short welcome, then setup (clinic server and patient ID). Twin of OnboardingView.swift.
package com.kineon.tremortrack.ui.patient

import com.kineon.tremortrack.ui.*
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Cancel
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.Medication
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.PhoneAndroid
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.AppModel
import kotlinx.coroutines.launch

@Composable
fun OnboardingScreen(model: AppModel) {
    var step by rememberSaveable { mutableIntStateOf(0) }
    when (step) {
        0 -> Welcome { step = 1 }
        1 -> HealthBasicsScreen(model, onBack = { step = 0 }) { step = 2 }
        else -> {
            BackHandler { step = 1 }
            SetupForm(model) { step = 1 }
        }
    }
}

@Composable
private fun Welcome(next: () -> Unit) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 28.dp).padding(top = 40.dp),
            verticalArrangement = Arrangement.spacedBy(28.dp),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Icon(Icons.Filled.GraphicEq, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(52.dp))
                Text("Welcome to Kineon", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
                Text("Measure your tremor through the day, so your neurologist sees more than one short visit.",
                    style = MaterialTheme.typography.titleMedium, color = secondaryText)
            }
            Feature(Icons.Filled.PhoneAndroid, "Measured with your phone",
                "Your phone reads movement 50 times a second during the 30-second test and live recordings.")
            Feature(Icons.Filled.PanTool, "Everyday movement isn't counted",
                "Brushing, walking and eating are set aside. Only tremor is scored.")
            Feature(Icons.Filled.Medication, "Doses next to readings",
                "Log each dose with one tap and see how your tremor follows it.")
            Feature(Icons.Filled.Shield, "You decide who sees it",
                "Share live readings with your clinic, and stop sharing any time.")
        }
        Column(Modifier.padding(horizontal = 24.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(next, Modifier.fillMaxWidth().height(52.dp)) { Text("Continue", fontWeight = FontWeight.SemiBold) }
            Disclaimer()
        }
    }
}

@Composable
private fun Feature(icon: ImageVector, title: String, text: String) {
    Row(verticalAlignment = Alignment.Top) {
        Icon(icon, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(30.dp))
        Spacer(Modifier.width(16.dp))
        Column {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(text, style = MaterialTheme.typography.bodyMedium, color = secondaryText)
        }
    }
}

@Composable
private fun SetupForm(model: AppModel, back: () -> Unit) {
    val scope = rememberCoroutineScope()
    var check by remember { mutableStateOf<AppModel.ConnectionCheck?>(null) }
    var checking by remember { mutableStateOf(false) }
    var finishing by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(4.dp)) {
            IconButton(back) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("STEP 2 OF 2", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = secondaryText)
            Text(if (model.onDeviceDemo) "Set up on this phone" else "Connect",
                style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(8.dp))

            if (!model.onDeviceDemo) {
                Text("Clinic server", style = MaterialTheme.typography.titleSmall, color = secondaryText)
                OutlinedTextField(
                    model.serverText, { model.updateServerText(it); check = null }, Modifier.fillMaxWidth(),
                    placeholder = { Text("http://192.168.1.10:8000") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                )
                OutlinedButton(
                    { scope.launch { checking = true; check = model.testConnection(); checking = false } },
                    Modifier.fillMaxWidth(), enabled = !checking && model.server != null,
                ) {
                    Text("Test Connection")
                    Spacer(Modifier.weight(1f))
                    when {
                        checking -> CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        check?.ok == true -> Icon(Icons.Filled.CheckCircle, "Connected", tint = Kc.Green)
                        check?.ok == false -> Icon(Icons.Filled.Cancel, "Not connected", tint = Kc.Red)
                    }
                }
                val serverNote = when {
                    check != null && check?.ok == false -> check!!.message
                    model.server == null && model.serverText.isNotEmpty() -> "Enter the full address, starting with http://"
                    else -> "The address your clinic gave you."
                }
                Text(serverNote, style = MaterialTheme.typography.bodySmall, color = secondaryText)

                Spacer(Modifier.height(12.dp))
            } else {
                Text("The demo scores recordings on this phone and saves the results here.", color = secondaryText)
            }
            Text("Patient ID", style = MaterialTheme.typography.titleSmall, color = secondaryText)
            OutlinedTextField(model.patientIdText, { model.updatePatientIdText(it) }, Modifier.fillMaxWidth(),
                placeholder = { Text("Patient ID") }, singleLine = true, isError = model.patientIdText.isNotEmpty() && model.patientProblem != null)
            Text(
                if (model.patientIdText.isEmpty()) "Readings are saved under this ID."
                else model.patientProblem ?: "Readings are saved under this ID.",
                style = MaterialTheme.typography.bodySmall, color = secondaryText,
            )
        }
        Button(
            { scope.launch { finishing = true; model.finishSetup(); finishing = false } },
            Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp).height(52.dp),
            enabled = (model.onDeviceDemo || model.server != null) && model.patientId != null && !finishing,
        ) {
            if (finishing) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
            else Text("Done", fontWeight = FontWeight.SemiBold)
        }
    }
}
