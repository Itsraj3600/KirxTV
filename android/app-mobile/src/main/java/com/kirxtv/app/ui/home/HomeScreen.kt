package com.kirxtv.app.ui.home

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.kirxtv.core.design.theme.AmbientHaloContainer
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.model.CampaignDto
import com.kirxtv.core.network.model.HomeResponse
import com.kirxtv.core.network.model.TitleDto

@Composable
fun HomeScreen(
    api: KirxApi,
    onTitleClick: (Int) -> Unit
) {
    var home by remember { mutableStateOf<HomeResponse?>(null) }
    var campaign by remember { mutableStateOf<CampaignDto?>(null) }
    var dismissBanner by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        runCatching { home = api.getHome() }
        runCatching { campaign = api.getConfig().campaigns.firstOrNull() }
    }

    AmbientHaloContainer(
        ambientColor = KirxColors.Accent,
        modifier = Modifier.fillMaxSize()
    ) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = KirxSpacing.XLarge),
            verticalArrangement = Arrangement.spacedBy(KirxSpacing.Large)
        ) {
            // Active Festival Campaign Banner (dismissible)
            if (campaign != null && !dismissBanner) {
                item {
                    Surface(
                        color = KirxColors.SurfaceSheet,
                        shape = RoundedCornerShape(KirxSpacing.Unit),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = KirxSpacing.Medium, vertical = KirxSpacing.Unit)
                            .border(1.dp, KirxColors.Warning.copy(alpha = 0.5f), RoundedCornerShape(KirxSpacing.Unit))
                    ) {
                        Row(
                            modifier = Modifier.padding(KirxSpacing.Medium),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(campaign!!.title, style = MaterialTheme.typography.titleMedium, color = KirxColors.Warning)
                                if (campaign!!.subtitle.isNotBlank()) {
                                    Text(campaign!!.subtitle, style = MaterialTheme.typography.bodyMedium)
                                }
                            }
                            TextButton(onClick = { dismissBanner = true }) { Text("Dismiss") }
                        }
                    }
                }
            }

            // Full-bleed Hero Card
            home?.hero?.let { hero ->
                item {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(280.dp)
                            .padding(horizontal = KirxSpacing.Medium)
                            .clip(RoundedCornerShape(KirxSpacing.Medium))
                            .background(KirxColors.SurfaceCard)
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Medium))
                            .clickable { onTitleClick(hero.tmdbId) }
                    ) {
                        AsyncImage(
                            model = hero.fullBackdropUrl(),
                            contentDescription = hero.title,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize()
                        )
                        Column(
                            modifier = Modifier
                                .align(Alignment.BottomStart)
                                .fillMaxWidth()
                                .background(KirxColors.Canvas.copy(alpha = 0.72f))
                                .padding(KirxSpacing.Medium)
                        ) {
                            Text(hero.title, style = MaterialTheme.typography.headlineLarge)
                            Text(
                                hero.genres.take(3).joinToString(" • "),
                                style = MaterialTheme.typography.labelMedium
                            )
                        }
                    }
                }
            }

            home?.continueWatching?.takeIf { it.isNotEmpty() }?.let { items ->
                item { TitleRail("Continue Watching", items, onTitleClick) }
            }
            home?.forYou?.takeIf { it.isNotEmpty() }?.let { items ->
                item { TitleRail("For You", items, onTitleClick) }
            }
            home?.recentlyAdded?.takeIf { it.isNotEmpty() }?.let { items ->
                item { TitleRail("Recently Added", items, onTitleClick) }
            }
            home?.trending?.takeIf { it.isNotEmpty() }?.let { items ->
                item { TitleRail("Trending", items, onTitleClick) }
            }
        }
    }
}

@Composable
private fun TitleRail(
    heading: String,
    titles: List<TitleDto>,
    onTitleClick: (Int) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
        Text(
            text = heading,
            style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier.padding(horizontal = KirxSpacing.Medium)
        )
        LazyRow(
            contentPadding = PaddingValues(horizontal = KirxSpacing.Medium),
            horizontalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)
        ) {
            items(titles, key = { it.tmdbId }) { title ->
                Column(
                    modifier = Modifier
                        .width(128.dp)
                        .clickable { onTitleClick(title.tmdbId) }
                ) {
                    AsyncImage(
                        model = title.fullPosterUrl(),
                        contentDescription = title.title,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(184.dp)
                            .clip(RoundedCornerShape(KirxSpacing.Unit))
                            .background(KirxColors.SurfaceCard)
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
                    )
                    Spacer(Modifier.height(KirxSpacing.Half))
                    Text(
                        text = title.title,
                        style = MaterialTheme.typography.labelMedium,
                        maxLines = 1
                    )
                }
            }
        }
    }
}
