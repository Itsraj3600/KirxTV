package com.kirxtv.core.design.theme

import android.graphics.Bitmap
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.palette.graphics.Palette
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

val LocalPureBlackMode = compositionLocalOf { false }

private val KirxDarkColorScheme = darkColorScheme(
    primary = KirxColors.Accent,
    onPrimary = KirxColors.TextPrimary,
    primaryContainer = KirxColors.Accent,
    onPrimaryContainer = KirxColors.TextPrimary,
    secondary = KirxColors.Accent,
    onSecondary = KirxColors.TextPrimary,
    secondaryContainer = KirxColors.Accent.copy(alpha = 0.22f),
    onSecondaryContainer = KirxColors.TextPrimary,
    tertiary = KirxColors.Warning,
    background = KirxColors.Canvas,
    onBackground = KirxColors.TextPrimary,
    surface = KirxColors.SurfaceCard,
    onSurface = KirxColors.TextPrimary,
    surfaceVariant = KirxColors.SurfaceSheet,
    onSurfaceVariant = KirxColors.TextSecondary,
    outline = KirxColors.HairlineBorder
)

@Composable
fun KirxTheme(
    pureBlackMode: Boolean = false,
    content: @Composable () -> Unit
) {
    CompositionLocalProvider(LocalPureBlackMode provides pureBlackMode) {
        MaterialTheme(
            colorScheme = KirxDarkColorScheme,
            typography = KirxTypography,
            content = content
        )
    }
}

/**
 * Extract vibrant/dark-muted swatch from poster or video frame via Android Palette API.
 */
suspend fun extractAmbientColor(bitmap: Bitmap): Color = withContext(Dispatchers.Default) {
    val palette = Palette.from(bitmap).generate()
    val rgb = palette.getVibrantColor(
        palette.getDarkMutedColor(0xFFE50914.toInt())
    )
    Color(rgb)
}

/**
 * Ambient Light Mode container rendering a soft 16% radial halo over pure #000000 canvas.
 * Automatically collapses to strict #000000 when Pure Black Mode is enabled.
 */
@Composable
fun AmbientHaloContainer(
    ambientColor: Color,
    modifier: Modifier = Modifier,
    content: @Composable BoxScope.() -> Unit
) {
    val pureBlack = LocalPureBlackMode.current
    val bgModifier = if (pureBlack) {
        modifier.background(KirxColors.Canvas)
    } else {
        modifier.background(
            Brush.verticalGradient(
                colors = listOf(
                    ambientColor.copy(alpha = 0.16f),
                    KirxColors.Canvas
                )
            )
        )
    }
    Box(modifier = bgModifier, content = content)
}
