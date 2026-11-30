// Kineon's design tokens (KINEON_PLAN.md, "Professional UI/UX system"): calm clinical teal, big numbers, and status
// that never relies on colour alone. Same values as the iOS and web palettes.
package com.kineon.tremortrack.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object Kc {
    val Teal = Color(0xFF0F766E)
    val TealDark = Color(0xFF2DD4BF)
    /** Good / scored. */
    val Green = Color(0xFF15803D)
    /** Caution / abstained, and "higher than usual". */
    val Orange = Color(0xFFB45309)
    /** Critical / bad signal, and the live recording. */
    val Red = Color(0xFFB91C1C)
    val Indigo = Color(0xFF4F46E5)
    val Purple = Color(0xFF7E22CE)
    val Blue = Color(0xFF1D4ED8)
    val Gray = Color(0xFF6B7280)
}

private val Light = lightColorScheme(
    primary = Kc.Teal,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFCCFBF1),
    onPrimaryContainer = Color(0xFF042F2E),
    secondary = Kc.Indigo,
    background = Color(0xFFF2F2F7),
    surface = Color(0xFFF2F2F7),
    surfaceContainer = Color.White,
    surfaceContainerLow = Color.White,
    surfaceContainerHigh = Color(0xFFF7F7FA),
    error = Kc.Red,
)

private val Dark = darkColorScheme(
    primary = Kc.TealDark,
    onPrimary = Color(0xFF042F2E),
    primaryContainer = Color(0xFF134E4A),
    onPrimaryContainer = Color(0xFFCCFBF1),
    secondary = Color(0xFF818CF8),
    background = Color.Black,
    surface = Color.Black,
    surfaceContainer = Color(0xFF1C1C1E),
    surfaceContainerLow = Color(0xFF1C1C1E),
    surfaceContainerHigh = Color(0xFF2C2C2E),
    error = Color(0xFFF87171),
)

@Composable
fun KineonTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Dark else Light, content = content)
}
