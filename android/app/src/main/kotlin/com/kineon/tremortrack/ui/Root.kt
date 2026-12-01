// Sign-in, then setup, then three tabs in the same order as the iPhone app: Summary, Tremor, Account.
package com.kineon.tremortrack.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.Crossfade
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.ui.Alignment
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.DarkMode
import androidx.compose.material.icons.filled.LightMode
import androidx.compose.material.icons.filled.SettingsBrightness
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.AppModel

/** A screen pushed on top of the tabs. */
enum class Route { PHONE_TEST, MEDICAL, MEDICAL_EDIT }

@Composable
fun Root(model: AppModel) {
    val stage = when {
        model.account == null -> 0
        !model.isSetUp -> 1
        else -> 2
    }
    // Sign-in, setup and the pushed screens sit outside a Scaffold, so without this surface their text falls back to
    // black on the dark background. It also gives them the page colour.
    var route by rememberSaveable { mutableStateOf<Route?>(null) }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background, contentColor = MaterialTheme.colorScheme.onBackground) {
        Box(Modifier.fillMaxSize()) {
            Crossfade(stage, label = "root") { s ->
                when (s) {
                    0 -> LoginScreen(model)
                    1 -> OnboardingScreen(model)
                    else -> MainTabs(model, route) { route = it }
                }
            }
            // Pushed screens have their own top bar, so the picker steps aside there.
            if (route == null) AppearanceMenu(model.themeMode, model::updateThemeMode,
                Modifier.align(Alignment.TopEnd).statusBarsPadding().padding(end = 4.dp, top = 4.dp))
        }
    }
}

@Composable
private fun MainTabs(model: AppModel, route: Route?, setRoute: (Route?) -> Unit) {
    var tab by rememberSaveable { mutableIntStateOf(0) }

    when (route) {
        Route.PHONE_TEST -> {
            PhoneTestScreen(model, onBack = { setRoute(null) })
            return
        }
        Route.MEDICAL -> {
            BackHandler { setRoute(null) }
            MedicalDetailsScreen(model, onBack = { setRoute(null) }, onEdit = { setRoute(Route.MEDICAL_EDIT) })
            return
        }
        Route.MEDICAL_EDIT -> {
            MedicalEditorScreen(model.medical, onCancel = { setRoute(Route.MEDICAL) }) {
                model.saveMedical(it)
                setRoute(Route.MEDICAL)
            }
            return
        }
        null -> {}
    }

    Scaffold(
        bottomBar = {
            NavigationBar {
                NavigationBarItem(tab == 0, { tab = 0 }, { Icon(Icons.Filled.Favorite, null) }, label = { Text("Summary") })
                NavigationBarItem(tab == 1, { tab = 1 }, { Icon(Icons.Filled.GraphicEq, null) }, label = { Text("Tremor") })
                NavigationBarItem(tab == 2, { tab = 2 }, { Icon(Icons.Filled.AccountCircle, null) }, label = { Text("Account") })
            }
        },
    ) { inner ->
        val m = Modifier.padding(bottom = inner.calculateBottomPadding())
        when (tab) {
            0 -> TodayScreen(model, m, onTest = { setRoute(Route.PHONE_TEST) })
            1 -> HistoryScreen(model, m)
            else -> AccountScreen(model, m, onMedical = { setRoute(Route.MEDICAL) })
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
