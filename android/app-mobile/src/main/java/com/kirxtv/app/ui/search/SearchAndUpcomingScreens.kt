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
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.kirxtv.core.design.components.KirxPosterCard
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
    val keyboard = LocalSoftwareKeyboardController.current
    var query by remember { mutableStateOf("") }
    var selectedQuality by remember { mutableStateOf<String?>(null) }
    var selectedLang by remember { mutableStateOf<String?>(null) }
    var showRequestTab by remember { mutableStateOf(false) }

    var loading by remember { mutableStateOf(false) }
    var searchError by remember { mutableStateOf<String?>(null) }
    var trendingFallback by remember { mutableStateOf<List<TitleDto>>(emptyList()) }
    var catalogResults by remember { mutableStateOf<List<TitleDto>>(emptyList()) }
    var tmdbResults by remember { mutableStateOf<List<TmdbSearchItemDto>>(emptyList()) }
    var requestedIds by remember { mutableStateOf<Set<Int>>(emptySet()) }
    var retryNonce by remember { mutableIntStateOf(0) }

    LaunchedEffect(Unit) {
        runCatching { trendingFallback = api.getHome().trending }
    }

    LaunchedEffect(query, selectedQuality, selectedLang, showRequestTab, retryNonce) {
        searchError = null
        if (query.isBlank()) {
            catalogResults = emptyList()
            tmdbResults = emptyList()
            loading = false
            return@LaunchedEffect
        }
        loading = true
        delay(220L)
        if (showRequestTab) {
            runCatching { api.searchTmdb(query).results }
                .onSuccess { tmdbResults = it }
                .onFailure { searchError = "TMDb search failed: ${it.message}" }
        } else {
            runCatching { api.search(query, lang = selectedLang, quality = selectedQuality).results }
                .onSuccess { catalogResults = it }
                .onFailure { searchError = "Search failed: ${it.message}" }
        }
        loading = false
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
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = {
                keyboard?.hide()
                retryNonce++
            }),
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

        if (loading) {
            Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = KirxColors.Accent)
            }
        } else if (searchError != null) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(searchError!!, color = KirxColors.Accent, style = MaterialTheme.typography.bodyMedium)
                Button(
                    onClick = { retryNonce++ },
                    colors = ButtonDefaults.buttonColors(containerColor = KirxColors.Accent)
                ) { Text("Retry") }
            }
        } else if (!showRequestTab) {
            val gridItems = if (query.isBlank()) trendingFallback else catalogResults
            if (query.isNotBlank() && catalogResults.isEmpty()) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    TextButton(onClick = { showRequestTab = true }) {
                        Text("Not in library? Request \"$query\" from TMDb →", color = KirxColors.Accent)
                    }
                }
            } else {
                if (query.isBlank() && trendingFallback.isNotEmpty()) {
                    Text(
                        "Popular on KirxTV",
                        style = MaterialTheme.typography.titleMedium,
                        color = KirxColors.TextSecondary,
                        modifier = Modifier.padding(bottom = 8.dp)
                    )
                }
                // 3-column 2:3 cinematic poster grid with KirxPosterCard fallback
                LazyVerticalGrid(
                    columns = GridCells.Fixed(3),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    contentPadding = PaddingValues(bottom = 96.dp)
                ) {
                    items(gridItems, key = { it.tmdbId }) { item ->
                        Column(modifier = Modifier.clickable { onTitleClick(item.tmdbId) }) {
                            KirxPosterCard(
                                title = item.title,
                                posterUrl = item.fullPosterUrl(),
                                year = item.releaseDate,
                                rating = item.voteAverage,
                                modifier = Modifier.fillMaxWidth().aspectRatio(2f / 3f)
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
