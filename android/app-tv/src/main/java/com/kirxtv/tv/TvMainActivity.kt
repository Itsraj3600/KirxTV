package com.kirxtv.tv

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.kirxtv.core.design.components.ForcedUpdateOverlay
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.design.theme.KirxTheme
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.auth.KirxNetworkClient
import com.kirxtv.core.network.auth.TokenStore
import com.kirxtv.core.network.model.*
import com.kirxtv.core.player.ui.KirxPlayerScreen
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class TvMainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val tokenStore = TokenStore(applicationContext)
        val api = KirxNetworkClient.create(BuildConfig.API_BASE_URL, tokenStore)

        setContent {
            KirxTheme(pureBlackMode = false) {
                TvAppRoot(api = api, baseUrl = BuildConfig.API_BASE_URL, tokenStore = tokenStore)
            }
        }
    }
}

@Composable
private fun TvAppRoot(api: KirxApi, baseUrl: String, tokenStore: TokenStore) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var loggedIn by remember { mutableStateOf(!tokenStore.accessToken.isNullOrBlank()) }
    var home by remember { mutableStateOf<HomeResponse?>(null) }
    var updateInfo by remember { mutableStateOf<AppReleaseDto?>(null) }
    var forceUpdate by remember { mutableStateOf(false) }

    var playingTitle by remember { mutableStateOf<String?>(null) }
    var playingUrl by remember { mutableStateOf<String?>(null) }
    var playingFiles by remember { mutableStateOf<List<MediaFileDto>>(emptyList()) }
    var playingFileId by remember { mutableIntStateOf(0) }

    LaunchedEffect(Unit) {
        runCatching {
            val upd = api.checkUpdates("android_tv", BuildConfig.VERSION_CODE)
            if (upd.updateAvailable) updateInfo = upd.latest
            if (upd.forceUpdate && upd.latest != null) forceUpdate = true
        }
    }

    if (forceUpdate && updateInfo != null) {
        val rel = updateInfo!!
        val fullUrl = if (rel.apkUrl.startsWith("http")) rel.apkUrl
        else "${baseUrl.trimEnd('/')}${rel.apkUrl}"
        ForcedUpdateOverlay(
            appName = "KirxTV TV",
            currentVersionName = BuildConfig.VERSION_NAME,
            newVersionName = rel.versionName,
            changelog = rel.changelog,
            downloadUrl = fullUrl,
            expectedSha256 = rel.sha256
        )
        return
    }

    if (!loggedIn) {
        TvQrLoginScreen(api = api, tokenStore = tokenStore, onLoggedIn = { loggedIn = true })
        return
    }

    if (playingTitle != null && playingUrl != null) {
        KirxPlayerScreen(
            title = playingTitle!!,
            initialStreamUrl = playingUrl!!,
            availableFiles = playingFiles,
            currentFileId = playingFileId,
            allowExternalDisplay = true,
            onAuthorizeFile = { fid ->
                runCatching {
                    val auth = api.authorizeStream(AuthorizeStreamRequest(fid))
                    "${baseUrl.trimEnd('/')}${auth.streamUrl}"
                }.getOrNull()
            },
            onProgressHeartbeat = { _, _ -> },
            onEnterPip = {},
            onBack = {
                playingTitle = null
                playingUrl = null
            }
        )
        return
    }

    LaunchedEffect(loggedIn) {
        runCatching { home = api.getHome() }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.XLarge),
        verticalArrangement = Arrangement.spacedBy(KirxSpacing.Large)
    ) {
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("KirxTV  v${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.displayLarge, color = KirxColors.Accent)
                updateInfo?.let { rel ->
                    Button(
                        onClick = {
                            runCatching {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(rel.apkUrl)))
                            }
                        }
                    ) {
                        Text("Update to v${rel.versionName}")
                    }
                }
            }
        }

        val onSelectTitle: (TitleDto) -> Unit = { title ->
            scope.launch {
                runCatching {
                    val detail = api.getTitleDetail(title.tmdbId)
                    val first = detail.files.firstOrNull() ?: return@runCatching
                    val auth = api.authorizeStream(AuthorizeStreamRequest(first.id))
                    playingTitle = detail.title
                    playingFiles = detail.files
                    playingFileId = first.id
                    playingUrl = "${baseUrl.trimEnd('/')}${auth.streamUrl}"
                }
            }
        }

        home?.forYou?.takeIf { it.isNotEmpty() }?.let { items ->
            item { TvFocusableRail("For You", items, onSelectTitle) }
        }
        home?.recentlyAdded?.takeIf { it.isNotEmpty() }?.let { items ->
            item { TvFocusableRail("Recently Added", items, onSelectTitle) }
        }
        home?.trending?.takeIf { it.isNotEmpty() }?.let { items ->
            item { TvFocusableRail("Trending", items, onSelectTitle) }
        }
    }
}

@Composable
private fun TvQrLoginScreen(
    api: KirxApi,
    tokenStore: TokenStore,
    onLoggedIn: () -> Unit
) {
    var tvCode by remember { mutableStateOf<TvCodeResponse?>(null) }

    LaunchedEffect(Unit) {
        runCatching {
            tvCode = api.createTvCode(TvCodeRequest(tokenStore.getOrCreateDeviceId(), "Android TV"))
        }
    }

    LaunchedEffect(tvCode?.code) {
        val tc = tvCode ?: return@LaunchedEffect
        while (true) {
            delay(3_000L)
            val poll = runCatching { api.pollTvCode(tc.code, tc.pollSecret) }.getOrNull()
            if (poll?.status == "approved" && !poll.accessToken.isNullOrBlank()) {
                tokenStore.accessToken = poll.accessToken
                tokenStore.refreshToken = poll.refreshToken
                onLoggedIn()
                break
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.XLarge),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Text("Sign in to KirxTV on TV", style = MaterialTheme.typography.displayLarge)
        Spacer(Modifier.height(KirxSpacing.Medium))
        Text(
            "Approve this 6-digit code in your KirxTV Phone App (Pro Family Plan required):",
            style = MaterialTheme.typography.bodyMedium
        )
        Spacer(Modifier.height(KirxSpacing.Large))
        Text(
            text = tvCode?.code ?: "------",
            style = MaterialTheme.typography.displayLarge,
            color = KirxColors.Accent
        )
    }
}

@Composable
private fun TvFocusableRail(
    heading: String,
    titles: List<TitleDto>,
    onSelect: (TitleDto) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
        Text(heading, style = MaterialTheme.typography.headlineMedium)
        LazyRow(horizontalArrangement = Arrangement.spacedBy(KirxSpacing.Medium)) {
            items(titles, key = { it.tmdbId }) { title ->
                var focused by remember { mutableStateOf(false) }
                Column(
                    modifier = Modifier
                        .width(180.dp)
                        .onFocusChanged { focused = it.isFocused }
                        .focusable()
                        .background(
                            if (focused) KirxColors.SurfaceElevated else KirxColors.SurfaceCard,
                            RoundedCornerShape(KirxSpacing.Unit)
                        )
                        .border(
                            width = if (focused) 2.dp else 1.dp,
                            color = if (focused) KirxColors.Accent else KirxColors.HairlineBorder,
                            shape = RoundedCornerShape(KirxSpacing.Unit)
                        )
                        .clickable { onSelect(title) }
                        .padding(KirxSpacing.Unit)
                ) {
                    AsyncImage(
                        model = title.fullPosterUrl(),
                        contentDescription = title.title,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxWidth().height(240.dp)
                    )
                    Spacer(Modifier.height(KirxSpacing.Half))
                    Text(title.title, style = MaterialTheme.typography.titleMedium, maxLines = 1)
                }
            }
        }
    }
}
