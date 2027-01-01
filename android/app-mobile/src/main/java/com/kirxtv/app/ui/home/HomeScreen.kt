package com.kirxtv.app.ui.home

import androidx.compose.animation.core.*
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.design.theme.LocalPureBlackMode
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.model.CampaignDto
import com.kirxtv.core.network.model.HomeResponse
import com.kirxtv.core.network.model.TitleDto
import kotlinx.coroutines.launch

@Composable
fun HomeScreen(
    api: KirxApi,
    onTitleClick: (Int) -> Unit,
    onOpenPlans: () -> Unit
) {
    val scope = rememberCoroutineScope()
    val pureBlack = LocalPureBlackMode.current
    val screenHeight = LocalConfiguration.current.screenHeightDp.dp
    val heroHeight = (screenHeight * 0.62f).coerceIn(380.dp, 540.dp)

    var loading by remember { mutableStateOf(true) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var home by remember { mutableStateOf<HomeResponse?>(null) }
    var campaign by remember { mutableStateOf<CampaignDto?>(null) }
    var dismissBanner by remember { mutableStateOf(false) }

    fun loadHome() {
        scope.launch {
            loading = true
            errorMsg = null
            runCatching { api.getHome() }
                .onSuccess { home = it }
                .onFailure { errorMsg = "Couldn't reach tv.kirxt.xyz" }
            runCatching { campaign = api.getConfig().campaigns.firstOrNull() }
            loading = false
        }
    }

    LaunchedEffect(Unit) { loadHome() }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
    ) {
        when {
            loading -> HomeShimmerSkeleton(heroHeight)
            errorMsg != null -> HomeEmptyOrErrorState(
                title = errorMsg!!,
                subtitle = "Check your connection or homelab tunnel and try again.",
                onRetry = { loadHome() }
            )
            home?.hero == null && (home?.recentlyAdded.isNullOrEmpty()) -> HomeEmptyOrErrorState(
                title = "Your KirxTV Library is Empty",
                subtitle = "Index your Telegram channels from the Admin Dashboard, then tap Refresh.",
                onRetry = { loadHome() }
            )
            else -> {
                val data = home!!
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(bottom = 104.dp),
                    verticalArrangement = Arrangement.spacedBy(KirxSpacing.Large)
                ) {
                    // Full-bleed 62% Hero bleeding smoothly under status bar
                    data.hero?.let { hero ->
                        item {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(heroHeight)
                                    .clickable { onTitleClick(hero.tmdbId) }
                            ) {
                                AsyncImage(
                                    model = hero.fullBackdropUrl().ifBlank { hero.fullPosterUrl() },
                                    contentDescription = hero.title,
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier.fillMaxSize()
                                )
                                // Subtle ambient glow behind hero ONLY (never whole screen)
                                if (!pureBlack) {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxSize()
                                            .background(
                                                Brush.radialGradient(
                                                    colors = listOf(
                                                        KirxColors.Accent.copy(alpha = 0.14f),
                                                        Color.Transparent
                                                    )
                                                )
                                            )
                                    )
                                }
                                // Multi-stop cinematic vertical scrim: Transparent -> 40% Black -> 100% #000000
                                Box(
                                    modifier = Modifier
                                        .fillMaxSize()
                                        .background(
                                            Brush.verticalGradient(
                                                colorStops = arrayOf(
                                                    0.0f to Color.Black.copy(alpha = 0.45f),
                                                    0.35f to Color.Transparent,
                                                    0.72f to Color.Black.copy(alpha = 0.55f),
                                                    1.0f to KirxColors.Canvas
                                                )
                                            )
                                        )
                                )

                                // Hero Title, Metadata & Action Buttons
                                Column(
                                    modifier = Modifier
                                        .align(Alignment.BottomCenter)
                                        .fillMaxWidth()
                                        .padding(horizontal = KirxSpacing.Medium, vertical = KirxSpacing.Medium),
                                    horizontalAlignment = Alignment.CenterHorizontally
                                ) {
                                    Text(
                                        text = hero.title,
                                        style = MaterialTheme.typography.displayLarge,
                                        maxLines = 2,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                    Spacer(Modifier.height(6.dp))
                                    val metaParts = buildList {
                                        if (hero.releaseDate.length >= 4) add(hero.releaseDate.take(4))
                                        if (hero.voteAverage > 0.0) add("★ ${String.format("%.1f", hero.voteAverage)}")
                                        hero.genres.take(2).forEach { add(it) }
                                    }
                                    Text(
                                        text = metaParts.joinToString("  •  "),
                                        style = MaterialTheme.typography.labelMedium,
                                        color = KirxColors.TextSecondary
                                    )
                                    Spacer(Modifier.height(KirxSpacing.Medium))
                                    Row(
                                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        Button(
                                            onClick = { onTitleClick(hero.tmdbId) },
                                            colors = ButtonDefaults.buttonColors(
                                                containerColor = Color.White,
                                                contentColor = Color.Black
                                            ),
                                            shape = RoundedCornerShape(10.dp),
                                            modifier = Modifier
                                                .weight(1f)
                                                .height(48.dp)
                                        ) {
                                            Icon(Icons.Default.PlayArrow, contentDescription = null)
                                            Spacer(Modifier.width(4.dp))
                                            Text("Play", fontWeight = FontWeight.Bold)
                                        }
                                        OutlinedButton(
                                            onClick = { onTitleClick(hero.tmdbId) },
                                            colors = ButtonDefaults.outlinedButtonColors(
                                                containerColor = Color.White.copy(alpha = 0.14f),
                                                contentColor = Color.White
                                            ),
                                            border = androidx.compose.foundation.BorderStroke(
                                                1.dp,
                                                Color.White.copy(alpha = 0.22f)
                                            ),
                                            shape = RoundedCornerShape(10.dp),
                                            modifier = Modifier
                                                .weight(1f)
                                                .height(48.dp)
                                        ) {
                                            Icon(Icons.Default.Info, contentDescription = null, modifier = Modifier.size(18.dp))
                                            Spacer(Modifier.width(6.dp))
                                            Text("Details", fontWeight = FontWeight.SemiBold)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // Dismissible Festival Campaign Banner
                    if (campaign != null && !dismissBanner) {
                        item {
                            Surface(
                                color = KirxColors.SurfaceSheet,
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = KirxSpacing.Medium)
                                    .border(1.dp, KirxColors.Warning.copy(alpha = 0.45f), RoundedCornerShape(12.dp))
                            ) {
                                Row(
                                    modifier = Modifier.padding(KirxSpacing.Medium),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Column(Modifier.weight(1f)) {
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

                    data.continueWatching.takeIf { it.isNotEmpty() }?.let { items ->
                        item { CinematicPosterRail("Continue Watching", items, showProgress = true, onTitleClick) }
                    }
                    data.forYou.takeIf { it.isNotEmpty() }?.let { items ->
                        item { CinematicPosterRail("For You", items, showProgress = false, onTitleClick) }
                    }
                    data.recentlyAdded.takeIf { it.isNotEmpty() }?.let { items ->
                        item { CinematicPosterRail("Recently Added", items, showProgress = false, onTitleClick) }
                    }
                    data.trending.takeIf { it.isNotEmpty() }?.let { items ->
                        item { CinematicPosterRail("Trending Now", items, showProgress = false, onTitleClick) }
                    }
                }
            }
        }

        // Floating Translucent Top Bar (Kirx white + TV crimson + Pro badge)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .padding(horizontal = KirxSpacing.Medium, vertical = 12.dp)
                .align(Alignment.TopCenter),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                text = buildAnnotatedString {
                    withStyle(SpanStyle(color = Color.White, fontWeight = FontWeight.Bold, fontSize = 24.sp)) {
                        append("Kirx")
                    }
                    withStyle(SpanStyle(color = KirxColors.Accent, fontWeight = FontWeight.Bold, fontSize = 24.sp)) {
                        append("TV")
                    }
                }
            )
            Surface(
                color = KirxColors.Accent.copy(alpha = 0.22f),
                shape = CircleShape,
                modifier = Modifier
                    .border(1.dp, KirxColors.Accent.copy(alpha = 0.65f), CircleShape)
                    .clickable { onOpenPlans() }
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Icon(Icons.Default.Star, contentDescription = null, tint = KirxColors.Warning, modifier = Modifier.size(14.dp))
                    Text("PRO", style = MaterialTheme.typography.labelMedium, color = Color.White, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

@Composable
private fun CinematicPosterRail(
    heading: String,
    titles: List<TitleDto>,
    showProgress: Boolean,
    onTitleClick: (Int) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(
            text = heading,
            style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier.padding(horizontal = KirxSpacing.Medium)
        )
        LazyRow(
            contentPadding = PaddingValues(horizontal = KirxSpacing.Medium),
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            items(titles, key = { it.tmdbId }) { title ->
                Column(
                    modifier = Modifier
                        .width(128.dp)
                        .clickable { onTitleClick(title.tmdbId) }
                ) {
                    Box(
                        modifier = Modifier
                            .width(128.dp)
                            .height(192.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .background(KirxColors.SurfaceCard)
                            .border(1.dp, Color.White.copy(alpha = 0.10f), RoundedCornerShape(12.dp))
                    ) {
                        AsyncImage(
                            model = title.fullPosterUrl(),
                            contentDescription = title.title,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize()
                        )
                        if (title.voteAverage > 0.0) {
                            Surface(
                                color = Color.Black.copy(alpha = 0.72f),
                                shape = RoundedCornerShape(6.dp),
                                modifier = Modifier
                                    .align(Alignment.TopEnd)
                                    .padding(6.dp)
                            ) {
                                Text(
                                    text = "★ ${String.format("%.1f", title.voteAverage)}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = KirxColors.Warning,
                                    modifier = Modifier.padding(horizontal = 5.dp, vertical = 2.dp)
                                )
                            }
                        }
                        if (showProgress && title.progress != null && title.progress!!.durationMs > 0) {
                            val pct = (title.progress!!.positionMs.toFloat() / title.progress!!.durationMs.toFloat()).coerceIn(0.05f, 1f)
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
                                        .fillMaxWidth(pct)
                                        .background(KirxColors.Accent)
                                )
                            }
                        }
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = title.title,
                        style = MaterialTheme.typography.labelMedium,
                        color = KirxColors.TextPrimary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
        }
    }
}

@Composable
private fun HomeShimmerSkeleton(heroHeight: androidx.compose.ui.unit.Dp) {
    val transition = rememberInfiniteTransition(label = "shimmer")
    val alpha by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 0.75f,
        animationSpec = infiniteRepeatable(tween(900), RepeatMode.Reverse),
        label = "shimmerAlpha"
    )
    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(KirxSpacing.Large)
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(heroHeight)
                .background(KirxColors.SurfaceCard.copy(alpha = alpha))
        )
        Row(
            modifier = Modifier.padding(horizontal = KirxSpacing.Medium),
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            repeat(3) {
                Box(
                    modifier = Modifier
                        .width(128.dp)
                        .height(192.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(KirxColors.SurfaceSheet.copy(alpha = alpha))
                )
            }
        }
    }
}

@Composable
private fun HomeEmptyOrErrorState(
    title: String,
    subtitle: String,
    onRetry: () -> Unit
) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .padding(KirxSpacing.Large),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            color = KirxColors.SurfaceCard,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(16.dp))
        ) {
            Column(
                modifier = Modifier.padding(KirxSpacing.Large),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Text(title, style = MaterialTheme.typography.headlineMedium, color = KirxColors.TextPrimary)
                Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = KirxColors.TextSecondary)
                Button(
                    onClick = onRetry,
                    colors = ButtonDefaults.buttonColors(containerColor = KirxColors.Accent),
                    shape = RoundedCornerShape(10.dp)
                ) {
                    Icon(Icons.Default.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Retry", fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}
