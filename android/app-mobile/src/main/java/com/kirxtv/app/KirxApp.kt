package com.kirxtv.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.kirxtv.app.ui.auth.AuthScreen
import com.kirxtv.app.ui.auth.TasteOnboardingScreen
import com.kirxtv.app.ui.billing.PlansCheckoutScreen
import com.kirxtv.app.ui.detail.TitleDetailScreen
import com.kirxtv.app.ui.downloads.DownloadsScreen
import com.kirxtv.app.ui.home.HomeScreen
import com.kirxtv.app.ui.search.ComingSoonScreen
import com.kirxtv.app.ui.search.SearchAndRequestScreen
import com.kirxtv.core.design.components.ForcedUpdateOverlay
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.auth.TokenStore
import com.kirxtv.core.network.model.*
import com.kirxtv.core.player.offline.OfflineLicenseGuard
import com.kirxtv.core.player.ui.KirxPlayerScreen
import kotlinx.coroutines.launch

private enum class MainTab(val label: String, val icon: ImageVector) {
    Home("Home", Icons.Default.Home),
    Search("Search", Icons.Default.Search),
    ComingSoon("Soon", Icons.Default.DateRange),
    Downloads("Downloads", Icons.Default.Download),
    Settings("Settings", Icons.Default.Settings)
}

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
    val context = LocalContext.current
    var isAuthenticated by remember { mutableStateOf(!tokenStore.accessToken.isNullOrBlank()) }
    var needsOnboarding by remember { mutableStateOf(false) }
    var activeTab by remember { mutableStateOf(MainTab.Home) }
    var showPlansOverlay by remember { mutableStateOf(false) }
    var selectedTitleId by remember { mutableStateOf<Int?>(null) }
    var forcedRelease by remember { mutableStateOf<AppReleaseDto?>(null) }

    // Startup mandatory forced-update check (before Login/Home)
    LaunchedEffect(Unit) {
        runCatching {
            val upd = api.checkUpdates("android_mobile", BuildConfig.VERSION_CODE)
            if (upd.forceUpdate && upd.latest != null) {
                forcedRelease = upd.latest
            }
        }
    }

    forcedRelease?.let { rel ->
        val fullUrl = if (rel.apkUrl.startsWith("http")) rel.apkUrl
        else "${baseUrl.trimEnd('/')}${rel.apkUrl}"
        ForcedUpdateOverlay(
            appName = "KirxTV Mobile",
            currentVersionName = BuildConfig.VERSION_NAME,
            newVersionName = rel.versionName,
            changelog = rel.changelog,
            downloadUrl = fullUrl,
            expectedSha256 = rel.sha256
        )
        return
    }

    // Sync authoritative server UTC time on app launch for anti-clock-rollback guard
    LaunchedEffect(isAuthenticated) {
        if (isAuthenticated) {
            runCatching {
                val res = api.syncServerTime()
                OfflineLicenseGuard(context, BuildConfig.OFFLINE_PUBLIC_KEY_B64)
                    .recordOnlineTimeSync(res.serverTime)
            }
        }
    }

    // Active playback state
    var playingDetail by remember { mutableStateOf<TitleDetailResponse?>(null) }
    var playingFile by remember { mutableStateOf<MediaFileDto?>(null) }
    var playingStreamUrl by remember { mutableStateOf<String?>(null) }
    var streamError by remember { mutableStateOf<String?>(null) }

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

    // Layer 1: Full-screen Media3 Player (Back closes player -> Title Detail)
    if (playingDetail != null && playingFile != null && playingStreamUrl != null) {
        val detail = playingDetail!!
        val file = playingFile!!
        BackHandler {
            playingDetail = null
            playingFile = null
            playingStreamUrl = null
        }
        KirxPlayerScreen(
            title = detail.title,
            initialStreamUrl = playingStreamUrl!!,
            availableFiles = detail.files,
            currentFileId = file.id,
            allowExternalDisplay = tokenStore.allowExternalDisplay,
            overview = detail.overview,
            cast = detail.cast,
            genres = detail.genres,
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

    // Layer 2: Plans & Billing Overlay (opened from PRO pill or Unlock with Pro)
    if (showPlansOverlay) {
        BackHandler { showPlansOverlay = false }
        PlansCheckoutScreen(api = api, tokenStore = tokenStore)
        return
    }

    // Layer 3: Title Detail Screen (Back returns to previous tab)
    selectedTitleId?.let { tid ->
        BackHandler { selectedTitleId = null }
        TitleDetailScreen(
            tmdbId = tid,
            api = api,
            onWatchNow = { detail, file ->
                scope.launch {
                    runCatching {
                        val auth = api.authorizeStream(AuthorizeStreamRequest(file.id))
                        tokenStore.allowExternalDisplay = auth.allowExternalDisplay
                        playingDetail = detail
                        playingFile = file
                        playingStreamUrl = "${baseUrl.trimEnd('/')}${auth.streamUrl}"
                    }.onFailure { exc ->
                        streamError = exc.message ?: "Unable to start stream (check subscription or screen limit)."
                    }
                }
            },
            onOpenPlans = {
                selectedTitleId = null
                showPlansOverlay = true
            },
            onBack = { selectedTitleId = null }
        )
        streamError?.let { err ->
            AlertDialog(
                onDismissRequest = { streamError = null },
                containerColor = KirxColors.SurfaceSheet,
                title = { Text("Playback Blocked") },
                text = { Text(err) },
                confirmButton = {
                    TextButton(onClick = { streamError = null }) { Text("OK", color = KirxColors.Accent) }
                }
            )
        }
        return
    }

    // Layer 4: Non-Home tabs return to Home on Back instead of closing app
    BackHandler(enabled = activeTab != MainTab.Home) {
        activeTab = MainTab.Home
    }

    Scaffold(
        containerColor = KirxColors.Canvas,
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        bottomBar = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color(0xFF09090D))
                    .navigationBarsPadding()
            ) {
                HorizontalDivider(thickness = 1.dp, color = KirxColors.HairlineBorder)
                NavigationBar(
                    containerColor = Color(0xFF09090D),
                    tonalElevation = 0.dp
                ) {
                    MainTab.entries.forEach { tab ->
                        val selected = activeTab == tab
                        NavigationBarItem(
                            selected = selected,
                            onClick = { activeTab = tab },
                            colors = NavigationBarItemDefaults.colors(
                                indicatorColor = Color.Transparent,
                                selectedIconColor = KirxColors.Accent,
                                selectedTextColor = Color.White,
                                unselectedIconColor = Color.White.copy(alpha = 0.45f),
                                unselectedTextColor = Color.White.copy(alpha = 0.45f)
                            ),
                            icon = {
                                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                    Icon(tab.icon, contentDescription = tab.label)
                                    if (selected) {
                                        Spacer(Modifier.height(3.dp))
                                        Box(
                                            modifier = Modifier
                                                .size(4.dp)
                                                .background(KirxColors.Accent, CircleShape)
                                        )
                                    }
                                }
                            },
                            label = { Text(tab.label, style = MaterialTheme.typography.labelSmall) }
                        )
                    }
                }
            }
        }
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(bottom = innerPadding.calculateBottomPadding())
        ) {
            when (activeTab) {
                MainTab.Home -> HomeScreen(
                    api = api,
                    onTitleClick = { selectedTitleId = it },
                    onOpenPlans = { showPlansOverlay = true }
                )
                MainTab.Search -> SearchAndRequestScreen(
                    api = api,
                    onTitleClick = { selectedTitleId = it }
                )
                MainTab.ComingSoon -> ComingSoonScreen(api = api)
                MainTab.Downloads -> Box(Modifier.statusBarsPadding()) {
                    DownloadsScreen(tokenStore = tokenStore)
                }
                MainTab.Settings -> Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(KirxColors.Canvas)
                        .statusBarsPadding()
                        .padding(KirxSpacing.Medium),
                    verticalArrangement = Arrangement.spacedBy(KirxSpacing.Medium)
                ) {
                    Text("Settings", style = MaterialTheme.typography.headlineLarge)
                    Text(
                        "KirxTV Mobile v${BuildConfig.VERSION_NAME} (Build ${BuildConfig.VERSION_CODE})",
                        style = MaterialTheme.typography.labelMedium,
                        color = KirxColors.TextSecondary
                    )

                    Surface(
                        color = KirxColors.SurfaceCard,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(14.dp))
                    ) {
                        Row(
                            modifier = Modifier.padding(KirxSpacing.Medium),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text("Pure Black AMOLED Mode", style = MaterialTheme.typography.titleMedium)
                                Text("Disable ambient hero glow for strict #000000", style = MaterialTheme.typography.bodyMedium)
                            }
                            Switch(checked = pureBlackMode, onCheckedChange = onTogglePureBlack)
                        }
                    }

                    // Link Android TV / Fire TV via 6-digit code
                    var tvCodeInput by remember { mutableStateOf("") }
                    var tvLinkStatus by remember { mutableStateOf<String?>(null) }
                    Surface(
                        color = KirxColors.SurfaceCard,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(14.dp))
                    ) {
                        Column(
                            modifier = Modifier.padding(KirxSpacing.Medium),
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Text("Link a TV", style = MaterialTheme.typography.headlineMedium)
                            OutlinedTextField(
                                value = tvCodeInput,
                                onValueChange = { if (it.length <= 6) tvCodeInput = it.filter(Char::isDigit) },
                                label = { Text("6-Digit TV Code") },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth()
                            )
                            Button(
                                enabled = tvCodeInput.length == 6,
                                colors = ButtonDefaults.buttonColors(containerColor = KirxColors.Accent),
                                shape = RoundedCornerShape(10.dp),
                                onClick = {
                                    scope.launch {
                                        runCatching {
                                            api.approveTvCode(TvCodeApproveRequest(tvCodeInput))
                                            tvLinkStatus = "TV linked successfully!"
                                            tvCodeInput = ""
                                        }.onFailure {
                                            tvLinkStatus = it.message ?: "Failed to link TV (Pro Family plan required)."
                                        }
                                    }
                                }
                            ) {
                                Text("Approve TV Login")
                            }
                            tvLinkStatus?.let {
                                Text(it, style = MaterialTheme.typography.labelMedium, color = KirxColors.Success)
                            }
                        }
                    }

                    OutlinedButton(
                        onClick = { showPlansOverlay = true },
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                        shape = RoundedCornerShape(10.dp)
                    ) {
                        Text("Manage Plans & Billing", color = Color.White)
                    }

                    OutlinedButton(
                        onClick = {
                            tokenStore.clearSession()
                            isAuthenticated = false
                        },
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                        shape = RoundedCornerShape(10.dp)
                    ) {
                        Text("Sign Out", color = KirxColors.Accent)
                    }
                }
            }
        }
    }
}
