package com.kirxtv.app

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.kirxtv.app.ui.auth.AuthScreen
import com.kirxtv.app.ui.auth.TasteOnboardingScreen
import com.kirxtv.app.ui.detail.TitleDetailScreen
import com.kirxtv.app.ui.home.HomeScreen
import com.kirxtv.app.ui.search.ComingSoonScreen
import com.kirxtv.app.ui.search.SearchAndRequestScreen
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.auth.TokenStore
import com.kirxtv.core.network.model.AuthorizeStreamRequest
import com.kirxtv.core.network.model.MediaFileDto
import com.kirxtv.core.network.model.SaveProgressRequest
import com.kirxtv.core.network.model.TitleDetailResponse
import com.kirxtv.core.player.ui.KirxPlayerScreen
import kotlinx.coroutines.launch

private enum class MainTab { Home, ComingSoon, Search, Settings }

@Composable
fun KirxApp(
    api: KirxApi,
    baseUrl: String,
    tokenStore: TokenStore,
    pureBlackMode: Boolean,
    onTogglePureBlack: (Boolean) -> Unit,
    onEnterPip: () -> Unit
) {
    val scope = rememberCoroutineScope()
    var isAuthenticated by remember { mutableStateOf(!tokenStore.accessToken.isNullOrBlank()) }
    var needsOnboarding by remember { mutableStateOf(false) }
    var activeTab by remember { mutableStateOf(MainTab.Home) }
    var selectedTitleId by remember { mutableStateOf<Int?>(null) }

    // Active playback state
    var playingDetail by remember { mutableStateOf<TitleDetailResponse?>(null) }
    var playingFile by remember { mutableStateOf<MediaFileDto?>(null) }
    var playingStreamUrl by remember { mutableStateOf<String?>(null) }

    if (!isAuthenticated) {
        AuthScreen(
            api = api,
            tokenStore = tokenStore,
            onAuthSuccess = { isNew ->
                isAuthenticated = true
                needsOnboarding = isNew
            }
        )
        return
    }

    if (needsOnboarding) {
        TasteOnboardingScreen(api = api, onDone = { needsOnboarding = false })
        return
    }

    // Full-screen Media3 Player
    if (playingDetail != null && playingFile != null && playingStreamUrl != null) {
        val detail = playingDetail!!
        val file = playingFile!!
        KirxPlayerScreen(
            title = detail.title,
            initialStreamUrl = playingStreamUrl!!,
            availableFiles = detail.files,
            currentFileId = file.id,
            allowExternalDisplay = tokenStore.allowExternalDisplay,
            onAuthorizeFile = { fileId ->
                runCatching {
                    val auth = api.authorizeStream(AuthorizeStreamRequest(fileId))
                    "${baseUrl.trimEnd('/')}${auth.streamUrl}"
                }.getOrNull()
            },
            onProgressHeartbeat = { pos, dur ->
                runCatching {
                    api.saveProgress(
                        SaveProgressRequest(
                            tmdbId = detail.tmdbId,
                            seasonNum = file.seasonNum ?: 0,
                            episodeNum = file.episodeNum ?: 0,
                            positionMs = pos,
                            durationMs = dur,
                            completed = dur > 0 && pos >= (dur * 0.92)
                        )
                    )
                }
            },
            onEnterPip = onEnterPip,
            onBack = {
                playingDetail = null
                playingFile = null
                playingStreamUrl = null
            }
        )
        return
    }

    // Title Detail Screen
    selectedTitleId?.let { tid ->
        TitleDetailScreen(
            tmdbId = tid,
            api = api,
            onWatchNow = { detail, file ->
                scope.launch {
                    runCatching {
                        val auth = api.authorizeStream(AuthorizeStreamRequest(file.id))
                        playingDetail = detail
                        playingFile = file
                        playingStreamUrl = "${baseUrl.trimEnd('/')}${auth.streamUrl}"
                    }
                }
            },
            onBack = { selectedTitleId = null }
        )
        return
    }

    Scaffold(
        containerColor = KirxColors.Canvas,
        bottomBar = {
            NavigationBar(containerColor = KirxColors.SurfaceCard) {
                NavigationBarItem(
                    selected = activeTab == MainTab.Home,
                    onClick = { activeTab = MainTab.Home },
                    icon = { Icon(Icons.Default.Home, contentDescription = "Home") },
                    label = { Text("Home") }
                )
                NavigationBarItem(
                    selected = activeTab == MainTab.ComingSoon,
                    onClick = { activeTab = MainTab.ComingSoon },
                    icon = { Icon(Icons.Default.DateRange, contentDescription = "Soon") },
                    label = { Text("Soon") }
                )
                NavigationBarItem(
                    selected = activeTab == MainTab.Search,
                    onClick = { activeTab = MainTab.Search },
                    icon = { Icon(Icons.Default.Search, contentDescription = "Search") },
                    label = { Text("Search") }
                )
                NavigationBarItem(
                    selected = activeTab == MainTab.Settings,
                    onClick = { activeTab = MainTab.Settings },
                    icon = { Icon(Icons.Default.Settings, contentDescription = "Settings") },
                    label = { Text("Settings") }
                )
            }
        }
    ) { padding ->
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
            when (activeTab) {
                MainTab.Home -> HomeScreen(api = api, onTitleClick = { selectedTitleId = it })
                MainTab.ComingSoon -> ComingSoonScreen(api = api)
                MainTab.Search -> SearchAndRequestScreen(api = api, onTitleClick = { selectedTitleId = it })
                MainTab.Settings -> Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(KirxColors.Canvas)
                        .padding(KirxSpacing.Large),
                    verticalArrangement = Arrangement.spacedBy(KirxSpacing.Medium)
                ) {
                    Text("Settings", style = MaterialTheme.typography.headlineLarge)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text("Pure Black AMOLED Mode", style = MaterialTheme.typography.titleMedium)
                            Text("Disable ambient poster glow for strict #000000", style = MaterialTheme.typography.bodyMedium)
                        }
                        Switch(checked = pureBlackMode, onCheckedChange = onTogglePureBlack)
                    }
                    OutlinedButton(
                        onClick = {
                            tokenStore.clearSession()
                            isAuthenticated = false
                        }
                    ) {
                        Text("Sign Out")
                    }
                }
            }
        }
    }
}
