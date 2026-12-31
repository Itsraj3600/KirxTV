package com.kirxtv.core.design.theme

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

/**
 * Pure AMOLED 8-Point Design System Tokens (Spec Section 5).
 * Zero muddy drop shadows; crisp 1dp hairline borders.
 */
object KirxColors {
    // Layered AMOLED Elevation Scale
    val Canvas = Color(0xFF000000)         // Layer 0: Pure OLED off-pixel black
    val SurfaceCard = Color(0xFF0B0B0F)    // Layer 1: Cards / Rails
    val SurfaceSheet = Color(0xFF14141B)   // Layer 2: Sheets / Modals / Player Controls
    val SurfaceElevated = Color(0xFF1E1E28)// Layer 3: Inputs / Active Chips / TV Focus

    // Brand & Semantic
    val Accent = Color(0xFFE50914)         // KirxTV Crimson
    val Success = Color(0xFF22C55E)
    val Warning = Color(0xFFF59E0B)

    // Hairline Borders
    val HairlineBorder = Color(0x14FFFFFF) // rgba(255, 255, 255, 0.08)

    // Text Opacity Hierarchy
    val TextPrimary = Color(0xFFFFFFFF)    // 100%
    val TextSecondary = Color(0xADFFFFFF)  // 68%
    val TextMuted = Color(0x6BFFFFFF)      // 42%
}

object KirxSpacing {
    val Half = 4.dp    // Tight chips / icon badges
    val Unit = 8.dp    // 1x 8pt grid
    val Medium = 16.dp // 2x
    val Large = 24.dp  // 3x
    val XLarge = 32.dp // 4x
    val TouchMin = 48.dp
}
