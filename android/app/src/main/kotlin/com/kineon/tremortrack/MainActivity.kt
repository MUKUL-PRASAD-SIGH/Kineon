package com.kineon.tremortrack

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.kineon.tremortrack.ui.KineonTheme
import com.kineon.tremortrack.ui.Root

class MainActivity : ComponentActivity() {
    private val model get() = (application as KineonApp).model

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { KineonTheme { Root(model) } }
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
