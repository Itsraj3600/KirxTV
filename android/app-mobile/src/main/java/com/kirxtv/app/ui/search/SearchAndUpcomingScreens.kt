package com.kirxtv.app.ui.search

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.model.CreateMovieRequest
import com.kirxtv.core.network.model.TitleDto
import com.kirxtv.core.network.model.TmdbSearchItemDto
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
        if (showRequestTab) {
            runCatching { tmdbResults = api.searchTmdb(query).results }
        } else {
            runCatching {
                catalogResults = api.search(query, lang = selectedLang, quality = selectedQuality).results
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.Medium)
    ) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) },
            placeholder = { Text(if (showRequestTab) "Search TMDb to request..." else "Search movies, cast, files...") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(KirxSpacing.Unit))

        // Mode toggle: Catalog FTS5 vs Request from TMDb
        Row(horizontalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
            FilterChip(
                selected = !showRequestTab,
                onClick = { showRequestTab = false },
                label = { Text("Library") }
            )
            FilterChip(
                selected = showRequestTab,
                onClick = { showRequestTab = true },
                label = { Text("Request from TMDb") }
            )
        }

        if (!showRequestTab) {
            Spacer(Modifier.height(KirxSpacing.Half))
            Row(horizontalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
                listOf("2160p" to "4K", "1080p" to "1080p").forEach { (qVal, label) ->
                    FilterChip(
                        selected = selectedQuality == qVal,
                        onClick = { selectedQuality = if (selectedQuality == qVal) null else qVal },
                        label = { Text(label) }
                    )
                }
                listOf("Hindi", "English").forEach { lang ->
                    FilterChip(
                        selected = selectedLang == lang,
                        onClick = { selectedLang = if (selectedLang == lang) null else lang },
                        label = { Text(lang) }
                    )
                }
            }
        }

        Spacer(Modifier.height(KirxSpacing.Medium))
        LazyColumn(verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
            if (!showRequestTab) {
                items(catalogResults, key = { it.tmdbId }) { item ->
                    Surface(
                        color = KirxColors.SurfaceCard,
                        shape = RoundedCornerShape(KirxSpacing.Unit),
                        modifier = Modifier
                            .fillMaxWidth()
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
                            .clickable { onTitleClick(item.tmdbId) }
                    ) {
                        Column(Modifier.padding(KirxSpacing.Medium)) {
                            Text(item.title, style = MaterialTheme.typography.titleMedium)
                            Text(
                                item.releaseDate.take(4) + " • " + item.genres.take(2).joinToString(", "),
                                style = MaterialTheme.typography.labelMedium
                            )
                        }
                    }
                }
                if (query.isNotBlank() && catalogResults.isEmpty()) {
                    item {
                        TextButton(onClick = { showRequestTab = true }) {
                            Text("Not here? Request \"$query\" from TMDb →", color = KirxColors.Accent)
                        }
                    }
                }
            } else {
                items(tmdbResults, key = { it.tmdbId }) { item ->
                    val alreadyRequested = item.tmdbId in requestedIds
                    Surface(
                        color = KirxColors.SurfaceCard,
                        shape = RoundedCornerShape(KirxSpacing.Unit),
                        modifier = Modifier
                            .fillMaxWidth()
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
                    ) {
                        Row(
                            modifier = Modifier.padding(KirxSpacing.Medium),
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
            .padding(KirxSpacing.Medium),
        verticalArrangement = Arrangement.spacedBy(KirxSpacing.Medium)
    ) {
        item { Text("Coming Soon", style = MaterialTheme.typography.headlineLarge) }
        items(upcoming, key = { it.tmdbId }) { item ->
            Surface(
                color = KirxColors.SurfaceCard,
                shape = RoundedCornerShape(KirxSpacing.Unit),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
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
                        Spacer(Modifier.width(KirxSpacing.Half))
                        Text(if (item.tmdbId in reminded) "Reminded" else "Remind Me")
                    }
                }
            }
        }
    }
}
