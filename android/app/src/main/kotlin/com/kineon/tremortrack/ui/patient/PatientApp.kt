// The patient's app: setup, then three tabs in the same order as the iPhone app: Summary, Tremor, Account.
package com.kineon.tremortrack.ui.patient

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.kineon.tremortrack.AppModel

/** A screen pushed on top of the tabs. */
enum class Route { PHONE_TEST, MEDICAL, MEDICAL_EDIT }

/** Setup if it isn't done yet, otherwise the tabs. [route] is hoisted so the shell can hide its top-right button on pushed screens. */
@Composable
fun PatientApp(model: AppModel, route: Route?, setRoute: (Route?) -> Unit) {
    if (!model.isSetUp) OnboardingScreen(model) else MainTabs(model, route, setRoute)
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

