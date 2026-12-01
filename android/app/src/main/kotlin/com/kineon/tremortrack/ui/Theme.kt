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
    // Soft but legible: near-black text, and a mid grey for captions that still clears 4.5:1 on the page and cards.
    onBackground = Color(0xFF1C1C1E),
    onSurface = Color(0xFF1C1C1E),
    onSurfaceVariant = Color(0xFF55595F),
    outline = Color(0xFF8A8E94),
    outlineVariant = Color(0xFFD1D3D8),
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
    // Off-white rather than pure white keeps it soft; captions are a light grey, not the dim default.
    onBackground = Color(0xFFF2F2F7),
    onSurface = Color(0xFFF2F2F7),
    onSurfaceVariant = Color(0xFFB4B7BE),
    outline = Color(0xFF8E9198),
    outlineVariant = Color(0xFF3A3A3C),
    surfaceContainer = Color(0xFF1C1C1E),
    surfaceContainerLow = Color(0xFF1C1C1E),
    surfaceContainerHigh = Color(0xFF2C2C2E),
    error = Color(0xFFF87171),
)

/** Whether [mode] resolves to dark right now. */
@Composable
fun isDark(mode: String): Boolean = when (mode) { "light" -> false; "dark" -> true; else -> isSystemInDarkTheme() }

@Composable
fun KineonTheme(mode: String = "system", content: @Composable () -> Unit) {
    val dark = when (mode) { "light" -> false; "dark" -> true; else -> isSystemInDarkTheme() }
    MaterialTheme(colorScheme = if (dark) Dark else Light, content = content)
}
