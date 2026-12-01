package com.kineon.tremortrack

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import android.graphics.Color
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.DisposableEffect
import com.kineon.tremortrack.ui.isDark
import com.kineon.tremortrack.ui.KineonTheme
import com.kineon.tremortrack.ui.Root

class MainActivity : ComponentActivity() {
    private val model get() = (application as KineonApp).model

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            // Status and navigation bar icons follow the chosen look, not just the phone's.
            val dark = isDark(model.themeMode)
            DisposableEffect(dark) {
                val style = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { dark }
                enableEdgeToEdge(statusBarStyle = style, navigationBarStyle = style)
                onDispose {}
            }
            KineonTheme(model.themeMode) { Root(model) }
        }
    }

    // Retry queued readings while the app is open, as the iPhone app does.
    override fun onStart() {
        super.onStart()
        model.onForeground()
    }

    override fun onStop() {
        model.onBackground()
        super.onStop()
    }
}
