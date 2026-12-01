// The shell: pick Patient or Guardian, then that role's own sign-in, setup and screens.
// Whoever is already signed in on this phone goes straight to their app.
package com.kineon.tremortrack.ui

import androidx.compose.animation.Crossfade
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.DarkMode
import androidx.compose.material.icons.filled.LightMode
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.SettingsBrightness
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.AppModel
import com.kineon.tremortrack.ui.guardian.GuardianApp
import com.kineon.tremortrack.ui.patient.PatientApp
import com.kineon.tremortrack.ui.patient.Route

enum class Role { PATIENT, GUARDIAN }

private val patientLogin = LoginStyle(Icons.Filled.Person, Kc.Teal, "Patient",
    "Sign in to track your tremor and share it with your neurologist and Guardian.")
private val guardianLogin = LoginStyle(Icons.Filled.Shield, Kc.Indigo, "Guardian",
    "Sign in to look after a Loved one.")

@Composable
fun Root(model: AppModel) {
    // Both roles can stay signed in on one phone; the app opens on the one used last. The sign-in screen for a
    // role is open while model.pickedRole is set (from the landing page, or "Switch to ...").
    // The landing page starts on "Log in"; "No account? Sign up" switches it.
    var signUp by rememberSaveable { mutableStateOf(false) }
    var route by rememberSaveable { mutableStateOf<Route?>(null) }
    val stage = when {
        model.pickedRole == "patient" -> Role.PATIENT.name
        model.pickedRole == "guardian" -> Role.GUARDIAN.name
        model.activeRole == "guardian" && model.guardianAccount != null -> "guardian"
        model.activeRole == "patient" && model.account != null -> "patient"
        model.account != null -> "patient"
        model.guardianAccount != null -> "guardian"
        else -> "landing"
    }
    // Sign-in, setup and the pushed screens sit outside a Scaffold, so without this surface their text falls back to
    // black on the dark background. It also gives them the page colour.
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background, contentColor = MaterialTheme.colorScheme.onBackground) {
        Box(Modifier.fillMaxSize()) {
            Crossfade(stage, label = "root") { s ->
                when (s) {
                    "patient" -> PatientApp(model, route) { route = it }
                    "guardian" -> GuardianApp(model)
                    Role.PATIENT.name -> LoginScreen(patientLogin, signUp, { model.pickedRole = null }, { signUp = !signUp },
                        { model.findAccount("patient", it) }) { model.pickedRole = null; model.signIn(it) }
                    Role.GUARDIAN.name -> LoginScreen(guardianLogin, signUp, { model.pickedRole = null }, { signUp = !signUp },
                        { model.findAccount("guardian", it) }) { model.pickedRole = null; model.signInGuardian(it) }
                    else -> RoleChooser(signUp, onSwitch = { signUp = !signUp }) { model.pickedRole = it.name.lowercase() }
                }
            }
            // Pushed screens have their own top bar, so the picker steps aside there.
            if (route == null || stage != "patient") AppearanceMenu(model.themeMode, model::updateThemeMode,
                Modifier.align(Alignment.TopEnd).statusBarsPadding().padding(end = 4.dp, top = 4.dp))
        }
    }
}

/** A small button in the top right corner: follow the phone's appearance (the default), or force light or dark. */
@Composable
fun AppearanceMenu(mode: String, onPick: (String) -> Unit, modifier: Modifier = Modifier) {
    var open by remember { mutableStateOf(false) }
    val options = listOf(
        Triple("system", "Match phone", Icons.Filled.SettingsBrightness),
        Triple("light", "Light", Icons.Filled.LightMode),
        Triple("dark", "Dark", Icons.Filled.DarkMode),
    )
    Box(modifier) {
        IconButton({ open = true }) {
            val current = options.first { it.first == mode }
            Icon(current.third, "Appearance: ${current.second}")
        }
        DropdownMenu(open, { open = false }) {
            for ((value, label, icon) in options) {
                DropdownMenuItem(
                    { Text(label) },
                    { onPick(value); open = false },
                    leadingIcon = { Icon(icon, null) },
                    trailingIcon = { if (value == mode) Icon(Icons.Filled.Check, "Selected") },
                )
            }
        }
    }
}
