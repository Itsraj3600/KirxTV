package com.kirxtv.core.design.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.SubcomposeAsyncImage
import coil.request.ImageRequest
import com.kirxtv.core.design.theme.KirxColors

/**
 * Reusable 2:3 AMOLED Poster Card with smooth Coil crossfade and a sleek
 * layered AMOLED fallback card (#14141B -> #0B0B0F + crimson top accent + title/year)
 * whenever posterUrl is empty or fails to load.
 */
@Composable
fun KirxPosterCard(
    title: String,
    posterUrl: String,
    year: String = "",
    rating: Double = 0.0,
    progressFraction: Float? = null,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    val shape = RoundedCornerShape(12.dp)

    Box(
        modifier = modifier
            .clip(shape)
            .background(KirxColors.SurfaceCard)
            .border(1.dp, Color.White.copy(alpha = 0.10f), shape)
    ) {
        if (posterUrl.isBlank()) {
            PosterFallbackPlaceholder(title = title, year = year)
        } else {
            SubcomposeAsyncImage(
                model = ImageRequest.Builder(context)
                    .data(posterUrl)
                    .crossfade(true)
                    .build(),
                contentDescription = title,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
                loading = { PosterFallbackPlaceholder(title = title, year = year) },
                error = { PosterFallbackPlaceholder(title = title, year = year) }
            )
        }

        if (rating > 0.0) {
            Surface(
                color = Color.Black.copy(alpha = 0.74f),
                shape = RoundedCornerShape(6.dp),
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(6.dp)
            ) {
                Text(
                    text = "★ ${String.format("%.1f", rating)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = KirxColors.Warning,
                    modifier = Modifier.padding(horizontal = 5.dp, vertical = 2.dp)
                )
            }
        }

        if (progressFraction != null && progressFraction > 0f) {
            Box(
                modifier = Modifier
                    .align(Alignment.BottomStart)
                    .fillMaxWidth()
                    .height(3.dp)
                    .background(Color.White.copy(alpha = 0.25f))
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxHeight()
                        .fillMaxWidth(progressFraction.coerceIn(0.05f, 1f))
                        .background(KirxColors.Accent)
                )
            }
        }
    }
}

@Composable
private fun PosterFallbackPlaceholder(title: String, year: String) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    colors = listOf(KirxColors.SurfaceSheet, KirxColors.SurfaceCard)
                )
            )
    ) {
        // Subtle crimson top accent bar
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(3.dp)
                .background(KirxColors.Accent.copy(alpha = 0.85f))
                .align(Alignment.TopCenter)
        )
        Column(
            modifier = Modifier
                .align(Alignment.Center)
                .padding(horizontal = 10.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = KirxColors.TextPrimary,
                textAlign = TextAlign.Center,
                maxLines = 3,
                overflow = TextOverflow.Ellipsis
            )
            if (year.isNotBlank()) {
                Surface(
                    color = KirxColors.SurfaceElevated,
                    shape = RoundedCornerShape(6.dp)
                ) {
                    Text(
                        text = year.take(4),
                        style = MaterialTheme.typography.labelSmall,
                        color = KirxColors.TextSecondary,
                        modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                    )
                }
            }
        }
    }
}
