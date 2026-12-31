package com.kirxtv.app.ui.detail

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.kirxtv.core.design.theme.AmbientHaloContainer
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
    onBack: () -> Unit
) {
    val context = LocalContext.current
    var detail by remember { mutableStateOf<TitleDetailResponse?>(null) }

    LaunchedEffect(tmdbId) {
        runCatching { detail = api.getTitleDetail(tmdbId) }
    }

    AmbientHaloContainer(
        ambientColor = KirxColors.Accent,
        modifier = Modifier.fillMaxSize()
    ) {
        val d = detail
        if (d == null) {
            CircularProgressIndicator(modifier = Modifier.align(Alignment.Center))
            return@AmbientHaloContainer
        }

        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = KirxSpacing.XLarge)
        ) {
            item {
                Box(modifier = Modifier.fillMaxWidth().height(240.dp)) {
                    AsyncImage(
                        model = if (d.backdropPath.isNotBlank()) "https://image.tmdb.org/t/p/w780${d.backdropPath}" else "",
                        contentDescription = d.title,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize().background(KirxColors.SurfaceCard)
                    )
                    IconButton(
                        onClick = onBack,
                        modifier = Modifier.padding(KirxSpacing.Medium).align(Alignment.TopStart)
                    ) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back", tint = KirxColors.TextPrimary)
                    }
                }
            }

            item {
                Column(modifier = Modifier.padding(KirxSpacing.Medium)) {
                    Text(d.title, style = MaterialTheme.typography.headlineLarge)
                    Spacer(Modifier.height(KirxSpacing.Half))
                    Text(
                        "${d.releaseDate.take(4)} • ★ ${String.format("%.1f", d.voteAverage)} • ${d.genres.joinToString(", ")}",
                        style = MaterialTheme.typography.labelMedium
                    )
                    Spacer(Modifier.height(KirxSpacing.Medium))

                    // Watch Now (gated if !canStream)
                    val defaultFile = d.files.firstOrNull()
                    Button(
                        onClick = {
                            if (d.canStream && defaultFile != null) {
                                onWatchNow(d, defaultFile)
                            }
                        },
                        enabled = d.canStream && defaultFile != null,
                        modifier = Modifier.fillMaxWidth().height(KirxSpacing.TouchMin)
                    ) {
                        Icon(
                            if (d.canStream) Icons.Default.PlayArrow else Icons.Default.Lock,
                            contentDescription = null
                        )
                        Spacer(Modifier.width(KirxSpacing.Unit))
                        Text(if (d.canStream) "Watch Now (${defaultFile?.quality ?: "HD"})" else "Subscribe to Watch")
                    }

                    // Play Trailer (always free for all users)
                    if (d.trailerYoutubeKey.isNotBlank()) {
                        Spacer(Modifier.height(KirxSpacing.Unit))
                        OutlinedButton(
                            onClick = {
                                val intent = Intent(
                                    Intent.ACTION_VIEW,
                                    Uri.parse("https://www.youtube.com/watch?v=${d.trailerYoutubeKey}")
                                )
                                context.startActivity(intent)
                            },
                            modifier = Modifier.fillMaxWidth().height(KirxSpacing.TouchMin)
                        ) {
                            Text("Play Trailer (Free)")
                        }
                    }

                    Spacer(Modifier.height(KirxSpacing.Medium))
                    Text(d.overview, style = MaterialTheme.typography.bodyMedium)

                    if (d.cast.isNotEmpty()) {
                        Spacer(Modifier.height(KirxSpacing.Medium))
                        Text("Cast: ${d.cast.take(6).joinToString(", ")}", style = MaterialTheme.typography.labelMedium)
                    }

                    // Quality / File list (only populated when subscribed)
                    if (d.canStream && d.files.size > 1) {
                        Spacer(Modifier.height(KirxSpacing.Large))
                        Text("Available Qualities", style = MaterialTheme.typography.headlineMedium)
                        Spacer(Modifier.height(KirxSpacing.Unit))
                        d.files.forEach { file ->
                            Surface(
                                color = KirxColors.SurfaceCard,
                                shape = RoundedCornerShape(KirxSpacing.Unit),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = KirxSpacing.Half)
                                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
                            ) {
                                Row(
                                    modifier = Modifier.padding(KirxSpacing.Medium),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Column(Modifier.weight(1f)) {
                                        Text("${file.quality} • ${file.codec}", style = MaterialTheme.typography.titleMedium)
                                        Text(file.audioLangs.joinToString(", "), style = MaterialTheme.typography.labelSmall)
                                    }
                                    TextButton(onClick = { onWatchNow(d, file) }) { Text("Play") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
