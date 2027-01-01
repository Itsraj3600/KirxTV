package com.kirxtv.app.ui.detail

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Theaters
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.model.MediaFileDto
import com.kirxtv.core.network.model.TitleDetailResponse

@Composable
fun TitleDetailScreen(
    tmdbId: Int,
    api: KirxApi,
    onWatchNow: (detail: TitleDetailResponse, file: MediaFileDto) -> Unit,
    onOpenPlans: () -> Unit,
    onBack: () -> Unit
) {
    val context = LocalContext.current
    var detail by remember { mutableStateOf<TitleDetailResponse?>(null) }

    LaunchedEffect(tmdbId) {
        runCatching { detail = api.getTitleDetail(tmdbId) }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
    ) {
        val d = detail
        if (d == null) {
            CircularProgressIndicator(
                color = KirxColors.Accent,
                modifier = Modifier.align(Alignment.Center)
            )
            return@Box
        }

        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = 48.dp)
        ) {
            // Full-bleed 300dp backdrop melting into #000000
            item {
                Box(modifier = Modifier.fillMaxWidth().height(300.dp)) {
                    AsyncImage(
                        model = if (d.backdropPath.isNotBlank()) "https://image.tmdb.org/t/p/w780${d.backdropPath}"
                        else if (d.posterPath.isNotBlank()) "https://image.tmdb.org/t/p/w500${d.posterPath}"
                        else "",
                        contentDescription = d.title,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize().background(KirxColors.SurfaceCard)
                    )
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(
                                Brush.verticalGradient(
                                    colorStops = arrayOf(
                                        0.0f to Color.Black.copy(alpha = 0.4f),
                                        0.55f to Color.Transparent,
                                        1.0f to KirxColors.Canvas
                                    )
                                )
                            )
                    )
                    // Floating circular frosted-glass Back button
                    Surface(
                        color = Color.Black.copy(alpha = 0.55f),
                        shape = CircleShape,
                        modifier = Modifier
                            .statusBarsPadding()
                            .padding(KirxSpacing.Medium)
                            .align(Alignment.TopStart)
                            .border(1.dp, Color.White.copy(alpha = 0.18f), CircleShape)
                    ) {
                        IconButton(onClick = onBack) {
                            Icon(
                                Icons.AutoMirrored.Filled.ArrowBack,
                                contentDescription = "Back",
                                tint = Color.White
                            )
                        }
                    }
                }
            }

            item {
                Column(modifier = Modifier.padding(horizontal = KirxSpacing.Medium)) {
                    Text(d.title, style = MaterialTheme.typography.displayLarge)
                    Spacer(Modifier.height(10.dp))

                    // Metadata chips
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        val chips = buildList {
                            if (d.releaseDate.length >= 4) add(d.releaseDate.take(4))
                            if (d.voteAverage > 0.0) add("★ ${String.format("%.1f", d.voteAverage)}")
                            d.files.firstOrNull()?.quality?.let { add(it) }
                            d.genres.take(3).forEach { add(it) }
                        }
                        items(chips) { chip ->
                            Surface(
                                color = KirxColors.SurfaceElevated,
                                shape = RoundedCornerShape(8.dp),
                                modifier = Modifier.border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(8.dp))
                            ) {
                                Text(
                                    text = chip,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = KirxColors.TextPrimary,
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                                )
                            }
                        }
                    }

                    Spacer(Modifier.height(KirxSpacing.Medium))

                    // Primary Watch Now (or Unlock with Pro -> Plans) + Frosted Trailer
                    val defaultFile = d.files.firstOrNull()
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Button(
                            onClick = {
                                if (d.canStream && defaultFile != null) {
                                    onWatchNow(d, defaultFile)
                                } else {
                                    onOpenPlans()
                                }
                            },
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (d.canStream) KirxColors.Accent else Color.White,
                                contentColor = if (d.canStream) Color.White else Color.Black
                            ),
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f).height(48.dp)
                        ) {
                            Icon(
                                if (d.canStream) Icons.Default.PlayArrow else Icons.Default.Lock,
                                contentDescription = null
                            )
                            Spacer(Modifier.width(6.dp))
                            Text(
                                if (d.canStream) "Watch Now" else "Unlock with Pro",
                                fontWeight = FontWeight.Bold
                            )
                        }

                        if (d.trailerYoutubeKey.isNotBlank()) {
                            OutlinedButton(
                                onClick = {
                                    runCatching {
                                        val intent = Intent(
                                            Intent.ACTION_VIEW,
                                            Uri.parse("https://www.youtube.com/watch?v=${d.trailerYoutubeKey}")
                                        )
                                        context.startActivity(intent)
                                    }
                                },
                                colors = ButtonDefaults.outlinedButtonColors(
                                    containerColor = KirxColors.SurfaceElevated,
                                    contentColor = Color.White
                                ),
                                border = BorderStroke(1.dp, KirxColors.HairlineBorder),
                                shape = RoundedCornerShape(10.dp),
                                modifier = Modifier.height(48.dp)
                            ) {
                                Icon(Icons.Default.Theaters, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Trailer")
                            }
                        }
                    }

                    if (d.overview.isNotBlank()) {
                        Spacer(Modifier.height(KirxSpacing.Medium))
                        Text(d.overview, style = MaterialTheme.typography.bodyMedium)
                    }

                    // Horizontal Cast chips
                    if (d.cast.isNotEmpty()) {
                        Spacer(Modifier.height(KirxSpacing.Large))
                        Text("Cast", style = MaterialTheme.typography.headlineMedium)
                        Spacer(Modifier.height(10.dp))
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(d.cast.take(10)) { actor ->
                                Surface(
                                    color = KirxColors.SurfaceCard,
                                    shape = RoundedCornerShape(20.dp),
                                    modifier = Modifier.border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(20.dp))
                                ) {
                                    Text(
                                        text = actor,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = KirxColors.TextPrimary,
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp)
                                    )
                                }
                            }
                        }
                    }

                    // Quality / File selector (only when subscribed)
                    if (d.canStream && d.files.size > 1) {
                        Spacer(Modifier.height(KirxSpacing.Large))
                        Text("Available Qualities", style = MaterialTheme.typography.headlineMedium)
                        Spacer(Modifier.height(KirxSpacing.Unit))
                        d.files.forEach { file ->
                            Surface(
                                color = KirxColors.SurfaceCard,
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 4.dp)
                                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(12.dp))
                            ) {
                                Row(
                                    modifier = Modifier.padding(KirxSpacing.Medium),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Column(Modifier.weight(1f)) {
                                        Text(
                                            "${file.quality}${if (file.codec.isNotBlank()) " • ${file.codec}" else ""}",
                                            style = MaterialTheme.typography.titleMedium
                                        )
                                        if (file.audioLangs.isNotEmpty()) {
                                            Text(file.audioLangs.joinToString(", "), style = MaterialTheme.typography.labelSmall)
                                        }
                                    }
                                    TextButton(onClick = { onWatchNow(d, file) }) {
                                        Text("Play", color = KirxColors.Accent, fontWeight = FontWeight.Bold)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
