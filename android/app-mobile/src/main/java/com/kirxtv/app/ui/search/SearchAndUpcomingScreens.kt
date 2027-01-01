package com.kirxtv.app.ui.search

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.model.CreateMovieRequest
import com.kirxtv.core.network.model.TitleDto
import com.kirxtv.core.network.model.TmdbSearchItemDto
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun SearchAndRequestScreen(
    api: KirxApi,
    onTitleClick: (Int) -> Unit
) {
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf("") }
    var selectedQuality by remember { mutableStateOf<String?>(null) }
    var selectedLang by remember { mutableStateOf<String?>(null) }
    var showRequestTab by remember { mutableStateOf(false) }

    var catalogResults by remember { mutableStateOf<List<TitleDto>>(emptyList()) }
    var tmdbResults by remember { mutableStateOf<List<TmdbSearchItemDto>>(emptyList()) }
    var requestedIds by remember { mutableStateOf<Set<Int>>(emptySet()) }

    LaunchedEffect(query, selectedQuality, selectedLang, showRequestTab) {
        if (query.isBlank()) {
            catalogResults = emptyList()
            tmdbResults = emptyList()
            return@LaunchedEffect
        }
        delay(220L)
        if (showRequestTab) {
            runCatching { tmdbResults = api.searchTmdb(query).results }
        } else {
            runCatching {
                catalogResults = api.search(query, lang = selectedLang, quality = selectedQuality).results
            }
        }
    }

    val chipColors = FilterChipDefaults.filterChipColors(
        containerColor = KirxColors.SurfaceCard,
        labelColor = KirxColors.TextSecondary,
        selectedContainerColor = KirxColors.Accent.copy(alpha = 0.20f),
        selectedLabelColor = Color.White
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .statusBarsPadding()
            .padding(horizontal = KirxSpacing.Medium, vertical = 12.dp)
    ) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            leadingIcon = { Icon(Icons.Default.Search, contentDescription = null, tint = KirxColors.TextSecondary) },
            placeholder = {
                Text(
                    if (showRequestTab) "Search TMDb to request..." else "Search movies, cast, files...",
                    color = KirxColors.TextMuted
                )
            },
            singleLine = true,
            shape = RoundedCornerShape(28.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = KirxColors.Accent,
                unfocusedBorderColor = KirxColors.HairlineBorder,
                focusedContainerColor = KirxColors.SurfaceCard,
                unfocusedContainerColor = KirxColors.SurfaceCard
            ),
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(10.dp))

        // Mode toggle: Library vs Request from TMDb
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(
                selected = !showRequestTab,
                onClick = { showRequestTab = false },
                label = { Text("Library") },
                colors = chipColors,
                border = FilterChipDefaults.filterChipBorder(
                    enabled = true,
                    selected = !showRequestTab,
                    borderColor = KirxColors.HairlineBorder,
                    selectedBorderColor = KirxColors.Accent
                )
            )
            FilterChip(
                selected = showRequestTab,
                onClick = { showRequestTab = true },
                label = { Text("Request from TMDb") },
                colors = chipColors,
                border = FilterChipDefaults.filterChipBorder(
                    enabled = true,
                    selected = showRequestTab,
                    borderColor = KirxColors.HairlineBorder,
                    selectedBorderColor = KirxColors.Accent
                )
            )
        }

        if (!showRequestTab) {
            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.padding(top = 4.dp)
            ) {
                items(listOf("2160p" to "4K", "1080p" to "1080p")) { (qVal, label) ->
                    val sel = selectedQuality == qVal
                    FilterChip(
                        selected = sel,
                        onClick = { selectedQuality = if (sel) null else qVal },
                        label = { Text(label) },
                        colors = chipColors,
                        border = FilterChipDefaults.filterChipBorder(
                            enabled = true, selected = sel,
                            borderColor = KirxColors.HairlineBorder, selectedBorderColor = KirxColors.Accent
                        )
                    )
                }
                items(listOf("Hindi", "English")) { lang ->
                    val sel = selectedLang == lang
                    FilterChip(
                        selected = sel,
                        onClick = { selectedLang = if (sel) null else lang },
                        label = { Text(lang) },
                        colors = chipColors,
                        border = FilterChipDefaults.filterChipBorder(
                            enabled = true, selected = sel,
                            borderColor = KirxColors.HairlineBorder, selectedBorderColor = KirxColors.Accent
                        )
                    )
                }
            }
        }

        Spacer(Modifier.height(12.dp))

        if (!showRequestTab) {
            if (query.isNotBlank() && catalogResults.isEmpty()) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    TextButton(onClick = { showRequestTab = true }) {
                        Text("Not in library? Request \"$query\" from TMDb →", color = KirxColors.Accent)
                    }
                }
            } else {
                // 3-column 2:3 cinematic poster grid
                LazyVerticalGrid(
                    columns = GridCells.Fixed(3),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    contentPadding = PaddingValues(bottom = 96.dp)
                ) {
                    items(catalogResults, key = { it.tmdbId }) { item ->
                        Column(modifier = Modifier.clickable { onTitleClick(item.tmdbId) }) {
                            AsyncImage(
                                model = item.fullPosterUrl(),
                                contentDescription = item.title,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .aspectRatio(2f / 3f)
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(KirxColors.SurfaceCard)
                                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(10.dp))
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                item.title,
                                style = MaterialTheme.typography.labelMedium,
                                color = KirxColors.TextPrimary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                }
            }
        } else {
            LazyColumn(
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(bottom = 96.dp)
            ) {
                items(tmdbResults, key = { it.tmdbId }) { item ->
                    val alreadyRequested = item.tmdbId in requestedIds
                    Surface(
                        color = KirxColors.SurfaceCard,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(12.dp))
                    ) {
                        Row(
                            modifier = Modifier.padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(item.title, style = MaterialTheme.typography.titleMedium)
                                Text(
                                    "${item.mediaType.uppercase()} • ${item.releaseYear ?: ""}",
                                    style = MaterialTheme.typography.labelMedium
                                )
                            }
                            Button(
                                enabled = !alreadyRequested,
                                colors = ButtonDefaults.buttonColors(containerColor = KirxColors.Accent),
                                shape = RoundedCornerShape(8.dp),
                                onClick = {
                                    scope.launch {
                                        runCatching {
                                            api.createRequest(
                                                CreateMovieRequest(
                                                    tmdbId = item.tmdbId,
                                                    mediaType = item.mediaType,
                                                    title = item.title,
                                                    releaseYear = item.releaseYear,
                                                    posterPath = item.posterPath
                                                )
                                            )
                                            requestedIds = requestedIds + item.tmdbId
                                        }
                                    }
                                }
                            ) {
                                Text(if (alreadyRequested) "Requested" else "Request")
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun ComingSoonScreen(api: KirxApi) {
    val scope = rememberCoroutineScope()
    var upcoming by remember { mutableStateOf<List<TitleDto>>(emptyList()) }
    var reminded by remember { mutableStateOf<Set<Int>>(emptySet()) }

    LaunchedEffect(Unit) {
        runCatching { upcoming = api.getUpcoming().upcoming }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .statusBarsPadding()
            .padding(horizontal = KirxSpacing.Medium, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
        contentPadding = PaddingValues(bottom = 96.dp)
    ) {
        item { Text("Coming Soon", style = MaterialTheme.typography.headlineLarge) }
        if (upcoming.isEmpty()) {
            item {
                Text(
                    "No upcoming titles scheduled yet.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = KirxColors.TextSecondary
                )
            }
        }
        items(upcoming, key = { it.tmdbId }) { item ->
            Surface(
                color = KirxColors.SurfaceCard,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(12.dp))
            ) {
                Row(
                    modifier = Modifier.padding(KirxSpacing.Medium),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(item.title, style = MaterialTheme.typography.titleMedium)
                        Text(item.releaseDate, style = MaterialTheme.typography.labelMedium)
                    }
                    OutlinedButton(
                        onClick = {
                            scope.launch {
                                runCatching {
                                    api.setReminder(item.tmdbId)
                                    reminded = reminded + item.tmdbId
                                }
                            }
                        }
                    ) {
                        Icon(Icons.Default.Notifications, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text(if (item.tmdbId in reminded) "Reminded" else "Remind Me")
                    }
                }
            }
        }
    }
}
