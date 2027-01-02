@file:OptIn(
    androidx.media3.common.util.UnstableApi::class,
    androidx.compose.material3.ExperimentalMaterial3Api::class
)

package com.kirxtv.core.player.ui

import android.app.Activity
import android.content.Context
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.media.AudioManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.Player
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.model.MediaFileDto
import com.kirxtv.core.player.guard.ExternalDisplayGuard
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private fun formatDuration(ms: Long): String {
    val totalSec = (ms / 1000L).coerceAtLeast(0L)
    val hrs = totalSec / 3600L
    val mins = (totalSec % 3600L) / 60L
    val secs = totalSec % 60L
    return if (hrs > 0) String.format("%d:%02d:%02d", hrs, mins, secs)
    else String.format("%d:%02d", mins, secs)
}

private fun computeEndsAt(remainingMs: Long, speed: Float): String {
    val effectiveMs = (remainingMs.coerceAtLeast(0L) / speed.coerceAtLeast(0.5f)).toLong()
    val endMillis = System.currentTimeMillis() + effectiveMs
    return SimpleDateFormat("h:mm a", Locale.getDefault()).format(Date(endMillis))
}

/**
 * YouTube / Netflix-style Portrait-First Inline 16:9 + Fullscreen Landscape Media3 Player:
 * - Preserves the exact same ExoPlayer instance across portrait <-> fullscreen transitions
 * - Live 500ms scrubber (buffered + played crimson track), watched/total, -left, and "Ends at h:mm a"
 * - Center -10s / Play-Pause (with buffering spinner) / +10s
 * - Speed (1x/1.25x/1.5x/2x), Quality switcher at exact currentPosition, Audio/Subtitles, Lock, PiP, Fullscreen
 * - Auto-hides controls after 4s of inactivity while playing
 * - FLAG_SECURE + DisplayManager external display blocker
 */
@Composable
fun KirxPlayerScreen(
    title: String,
    initialStreamUrl: String,
    availableFiles: List<MediaFileDto>,
    currentFileId: Int,
    allowExternalDisplay: Boolean,
    onAuthorizeFile: suspend (Int) -> String?,
    onProgressHeartbeat: suspend (positionMs: Long, durationMs: Long) -> Unit,
    onEnterPip: () -> Unit,
    onBack: () -> Unit,
    overview: String = "",
    cast: List<String> = emptyList(),
    genres: List<String> = emptyList()
) {
    val context = LocalContext.current
    val activity = context as? Activity
    val scope = rememberCoroutineScope()
    val config = LocalConfiguration.current

    var isFullscreen by remember { mutableStateOf(config.orientation == Configuration.ORIENTATION_LANDSCAPE) }
    var isLocked by remember { mutableStateOf(false) }
    var showControls by remember { mutableStateOf(true) }
    var lastInteractionMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    var showQualitySheet by remember { mutableStateOf(false) }
    var showTrackSheet by remember { mutableStateOf(false) }
    var activeFileId by remember { mutableIntStateOf(currentFileId) }
    var playbackSpeed by remember { mutableFloatStateOf(1.0f) }
    var isHold2x by remember { mutableStateOf(false) }
    var externalDisplayBlocked by remember { mutableStateOf(false) }
    var seekFeedback by remember { mutableStateOf<String?>(null) }

    // Live 500ms player state
    var isPlaying by remember { mutableStateOf(true) }
    var isBuffering by remember { mutableStateOf(true) }
    var positionMs by remember { mutableLongStateOf(0L) }
    var bufferedMs by remember { mutableLongStateOf(0L) }
    var durationMs by remember { mutableLongStateOf(0L) }
    var isScrubbing by remember { mutableStateOf(false) }
    var scrubPositionMs by remember { mutableLongStateOf(0L) }

    // Sync fullscreen with physical rotation
    LaunchedEffect(config.orientation) {
        if (config.orientation == Configuration.ORIENTATION_LANDSCAPE) {
            isFullscreen = true
        }
    }

    // Apply orientation & immersive system bar hiding on fullscreen toggle
    LaunchedEffect(isFullscreen) {
        val act = activity ?: return@LaunchedEffect
        val controller = WindowCompat.getInsetsController(act.window, act.window.decorView)
        if (isFullscreen) {
            act.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            controller.hide(WindowInsetsCompat.Type.systemBars())
        } else {
            act.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
            controller.show(WindowInsetsCompat.Type.systemBars())
        }
    }

    // Back in fullscreen returns to inline portrait player; Back in portrait exits Watch screen
    BackHandler {
        if (isFullscreen) {
            isFullscreen = false
        } else {
            onBack()
        }
    }

    val exoPlayer = remember {
        ExoPlayer.Builder(context).build().apply {
            setMediaItem(MediaItem.fromUri(initialStreamUrl))
            prepare()
            playWhenReady = true
        }
    }

    // Listener for play/pause & buffering state
    DisposableEffect(exoPlayer) {
        val listener = object : Player.Listener {
            override fun onIsPlayingChanged(playing: Boolean) {
                isPlaying = playing
            }
            override fun onPlaybackStateChanged(state: Int) {
                isBuffering = state == Player.STATE_BUFFERING
                if (exoPlayer.duration > 0) durationMs = exoPlayer.duration
            }
        }
        exoPlayer.addListener(listener)
        onDispose { exoPlayer.removeListener(listener) }
    }

    // Apply FLAG_SECURE & DisplayManager guard; restore orientation & system bars on exit
    DisposableEffect(allowExternalDisplay) {
        activity?.let { ExternalDisplayGuard.applyFlagSecure(it) }
        val guard = ExternalDisplayGuard(
            context = context,
            allowExternalDisplay = allowExternalDisplay,
            onBlockedDisplayDetected = {
                exoPlayer.stop()
                externalDisplayBlocked = true
            }
        )
        guard.start()
        onDispose {
            guard.stop()
            activity?.let { act ->
                ExternalDisplayGuard.clearFlagSecure(act)
                act.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                WindowCompat.getInsetsController(act.window, act.window.decorView)
                    .show(WindowInsetsCompat.Type.systemBars())
            }
            exoPlayer.release()
        }
    }

    // Live 500ms timing & 4-second auto-hide loop
    LaunchedEffect(exoPlayer) {
        while (true) {
            if (!isScrubbing) {
                positionMs = exoPlayer.currentPosition.coerceAtLeast(0L)
            }
            bufferedMs = exoPlayer.bufferedPosition.coerceAtLeast(0L)
            if (exoPlayer.duration > 0) durationMs = exoPlayer.duration
            if (showControls && isPlaying && !isScrubbing && (System.currentTimeMillis() - lastInteractionMs) > 4_000L) {
                showControls = false
            }
            delay(500L)
        }
    }

    // 15-second watch progress heartbeat
    LaunchedEffect(exoPlayer) {
        while (true) {
            delay(15_000L)
            if (exoPlayer.isPlaying && exoPlayer.duration > 0) {
                onProgressHeartbeat(exoPlayer.currentPosition, exoPlayer.duration)
            }
        }
    }

    // 7-minute silent signed-token refresh at exact currentPosition
    LaunchedEffect(activeFileId) {
        while (true) {
            delay(420_000L)
            val pos = exoPlayer.currentPosition
            val wasPlaying = exoPlayer.isPlaying
            val refreshedUrl = onAuthorizeFile(activeFileId)
            if (!refreshedUrl.isNullOrBlank()) {
                exoPlayer.setMediaItem(MediaItem.fromUri(refreshedUrl), pos)
                exoPlayer.prepare()
                exoPlayer.playWhenReady = wasPlaying
            }
        }
    }

    LaunchedEffect(seekFeedback) {
        if (seekFeedback != null) {
            delay(850L)
            seekFeedback = null
        }
    }

    val audioManager = remember { context.getSystemService(Context.AUDIO_SERVICE) as AudioManager }
    val activeFile = availableFiles.firstOrNull { it.id == activeFileId }
    val displayPos = if (isScrubbing) scrubPositionMs else positionMs
    val remainingMs = (durationMs - displayPos).coerceAtLeast(0L)
    val endsAtText = remember(remainingMs / 30_000L, playbackSpeed) {
        if (durationMs > 0) computeEndsAt(remainingMs, playbackSpeed) else "--:--"
    }

    fun switchToFile(fileId: Int) {
        if (fileId == activeFileId) return
        val pos = exoPlayer.currentPosition
        val wasPlaying = exoPlayer.isPlaying
        scope.launch {
            val newUrl = onAuthorizeFile(fileId)
            if (!newUrl.isNullOrBlank()) {
                activeFileId = fileId
                exoPlayer.setMediaItem(MediaItem.fromUri(newUrl), pos)
                exoPlayer.prepare()
                exoPlayer.playWhenReady = wasPlaying
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .let { if (!isFullscreen) it.statusBarsPadding() else it }
    ) {
        // Video Container: 16:9 inline in portrait, full screen in landscape
        Box(
            modifier = if (isFullscreen) Modifier.fillMaxSize()
            else Modifier.fillMaxWidth().aspectRatio(16f / 9f).background(Color.Black)
        ) {
            if (externalDisplayBlocked) {
                Column(
                    modifier = Modifier.align(Alignment.Center).padding(KirxSpacing.Large),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    Icon(Icons.Default.CastConnected, contentDescription = null, tint = KirxColors.Accent, modifier = Modifier.size(40.dp))
                    Spacer(Modifier.height(8.dp))
                    Text("Upgrade to Pro/TV Plan for external displays.", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(8.dp))
                    Button(onClick = onBack, colors = ButtonDefaults.buttonColors(containerColor = KirxColors.Accent)) {
                        Text("Back")
                    }
                }
            } else {
                AndroidView(
                    factory = { ctx ->
                        PlayerView(ctx).apply {
                            player = exoPlayer
                            useController = false
                        }
                    },
                    modifier = Modifier
                        .fillMaxSize()
                        .pointerInput(isLocked) {
                            detectTapGestures(
                                onTap = {
                                    showControls = !showControls
                                    lastInteractionMs = System.currentTimeMillis()
                                },
                                onDoubleTap = { offset ->
                                    if (!isLocked) {
                                        val delta = if (offset.x < size.width / 2) -10_000L else 10_000L
                                        val target = (exoPlayer.currentPosition + delta).coerceAtLeast(0L)
                                        exoPlayer.seekTo(target)
                                        positionMs = target
                                        seekFeedback = if (delta < 0) "-10s" else "+10s"
                                    }
                                },
                                onPress = {
                                    if (!isLocked) {
                                        exoPlayer.playbackParameters = PlaybackParameters(2.0f)
                                        isHold2x = true
                                        tryAwaitRelease()
                                        exoPlayer.playbackParameters = PlaybackParameters(playbackSpeed)
                                        isHold2x = false
                                    }
                                }
                            )
                        }
                        .pointerInput(isLocked) {
                            detectVerticalDragGestures { change, dragAmount ->
                                if (isLocked) return@detectVerticalDragGestures
                                val isLeftSide = change.position.x < size.width / 2
                                if (isLeftSide && activity != null) {
                                    val lp = activity.window.attributes
                                    val cur = if (lp.screenBrightness < 0f) 0.5f else lp.screenBrightness
                                    lp.screenBrightness = (cur - dragAmount / 1000f).coerceIn(0.05f, 1.0f)
                                    activity.window.attributes = lp
                                } else {
                                    val maxVol = audioManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
                                    val curVol = audioManager.getStreamVolume(AudioManager.STREAM_MUSIC)
                                    val step = if (dragAmount < 0) 1 else -1
                                    audioManager.setStreamVolume(
                                        AudioManager.STREAM_MUSIC,
                                        (curVol + step).coerceIn(0, maxVol),
                                        0
                                    )
                                }
                            }
                        }
                )

                if (isHold2x) {
                    Surface(
                        color = KirxColors.SurfaceSheet.copy(alpha = 0.85f),
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier.align(Alignment.TopCenter).padding(top = 12.dp)
                    ) {
                        Text("2x Speed", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
                    }
                }

                seekFeedback?.let { msg ->
                    Surface(
                        color = KirxColors.SurfaceSheet.copy(alpha = 0.85f),
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier.align(Alignment.Center)
                    ) {
                        Text(msg, style = MaterialTheme.typography.headlineMedium, modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp))
                    }
                }

                if (isBuffering && !showControls) {
                    CircularProgressIndicator(
                        color = KirxColors.Accent,
                        modifier = Modifier.align(Alignment.Center).size(36.dp)
                    )
                }

                if (showControls) {
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(Color.Black.copy(alpha = 0.45f))
                    ) {
                        // Top Bar
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 8.dp, vertical = 6.dp)
                                .align(Alignment.TopCenter),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            IconButton(onClick = { if (isFullscreen) isFullscreen = false else onBack() }) {
                                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back", tint = Color.White)
                            }
                            Text(
                                text = title,
                                style = MaterialTheme.typography.titleMedium,
                                color = Color.White,
                                maxLines = 1,
                                modifier = Modifier.weight(1f)
                            )
                            IconButton(onClick = { isLocked = !isLocked; lastInteractionMs = System.currentTimeMillis() }) {
                                Icon(
                                    if (isLocked) Icons.Default.Lock else Icons.Default.LockOpen,
                                    contentDescription = "Lock",
                                    tint = Color.White
                                )
                            }
                        }

                        // Center Controls (-10s / Play-Pause or Spinner / +10s)
                        if (!isLocked) {
                            Row(
                                modifier = Modifier.align(Alignment.Center),
                                horizontalArrangement = Arrangement.spacedBy(24.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                IconButton(
                                    onClick = {
                                        lastInteractionMs = System.currentTimeMillis()
                                        val target = (exoPlayer.currentPosition - 10_000L).coerceAtLeast(0L)
                                        exoPlayer.seekTo(target)
                                        positionMs = target
                                    }
                                ) {
                                    Icon(Icons.Default.Replay10, contentDescription = "-10s", tint = Color.White, modifier = Modifier.size(32.dp))
                                }

                                Box(
                                    modifier = Modifier
                                        .size(56.dp)
                                        .background(Color.Black.copy(alpha = 0.55f), CircleShape),
                                    contentAlignment = Alignment.Center
                                ) {
                                    if (isBuffering) {
                                        CircularProgressIndicator(color = KirxColors.Accent, modifier = Modifier.size(28.dp), strokeWidth = 3.dp)
                                    } else {
                                        IconButton(
                                            onClick = {
                                                lastInteractionMs = System.currentTimeMillis()
                                                if (exoPlayer.isPlaying) exoPlayer.pause() else exoPlayer.play()
                                            }
                                        ) {
                                            Icon(
                                                if (isPlaying) Icons.Default.Pause else Icons.Default.PlayArrow,
                                                contentDescription = "Play/Pause",
                                                tint = Color.White,
                                                modifier = Modifier.size(34.dp)
                                            )
                                        }
                                    }
                                }

                                IconButton(
                                    onClick = {
                                        lastInteractionMs = System.currentTimeMillis()
                                        val target = (exoPlayer.currentPosition + 10_000L).coerceAtMost(durationMs.coerceAtLeast(1L))
                                        exoPlayer.seekTo(target)
                                        positionMs = target
                                    }
                                ) {
                                    Icon(Icons.Default.Forward10, contentDescription = "+10s", tint = Color.White, modifier = Modifier.size(32.dp))
                                }
                            }

                            // Bottom Netflix/YouTube Scrubber + Live Timing + Quick Action Strip
                            Column(
                                modifier = Modifier
                                    .align(Alignment.BottomCenter)
                                    .fillMaxWidth()
                                    .padding(horizontal = 12.dp, vertical = 6.dp)
                            ) {
                                // Live Timing Row
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween
                                ) {
                                    Text(
                                        text = "${formatDuration(displayPos)} / ${formatDuration(durationMs)}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = Color.White
                                    )
                                    Text(
                                        text = "-${formatDuration(remainingMs)} left • Ends at $endsAtText",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = KirxColors.TextSecondary
                                    )
                                }

                                // Interactive Crimson Seekbar with Buffered Track
                                val maxDur = durationMs.coerceAtLeast(1L).toFloat()
                                Slider(
                                    value = displayPos.toFloat().coerceIn(0f, maxDur),
                                    onValueChange = { newVal ->
                                        isScrubbing = true
                                        scrubPositionMs = newVal.toLong()
                                        lastInteractionMs = System.currentTimeMillis()
                                    },
                                    onValueChangeFinished = {
                                        exoPlayer.seekTo(scrubPositionMs)
                                        positionMs = scrubPositionMs
                                        isScrubbing = false
                                    },
                                    valueRange = 0f..maxDur,
                                    colors = SliderDefaults.colors(
                                        thumbColor = KirxColors.Accent,
                                        activeTrackColor = KirxColors.Accent,
                                        inactiveTrackColor = Color.White.copy(alpha = 0.25f)
                                    ),
                                    modifier = Modifier.fillMaxWidth().height(26.dp)
                                )

                                // Bottom Quick-Action Strip
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    val speeds = listOf(1.0f, 1.25f, 1.5f, 2.0f)
                                    TextButton(
                                        onClick = {
                                            lastInteractionMs = System.currentTimeMillis()
                                            val nextIdx = (speeds.indexOf(playbackSpeed) + 1) % speeds.size
                                            playbackSpeed = speeds[nextIdx]
                                            exoPlayer.playbackParameters = PlaybackParameters(playbackSpeed)
                                        },
                                        contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp)
                                    ) {
                                        Text("${playbackSpeed}x", style = MaterialTheme.typography.labelMedium, color = Color.White)
                                    }

                                    TextButton(
                                        onClick = { showQualitySheet = true; lastInteractionMs = System.currentTimeMillis() },
                                        contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp)
                                    ) {
                                        Text(activeFile?.quality ?: "Auto", style = MaterialTheme.typography.labelMedium, color = Color.White)
                                    }

                                    IconButton(onClick = { showTrackSheet = true; lastInteractionMs = System.currentTimeMillis() }, modifier = Modifier.size(32.dp)) {
                                        Icon(Icons.Default.Subtitles, contentDescription = "Audio & Subtitles", tint = Color.White, modifier = Modifier.size(18.dp))
                                    }

                                    IconButton(onClick = onEnterPip, modifier = Modifier.size(32.dp)) {
                                        Icon(Icons.Default.PictureInPictureAlt, contentDescription = "PiP", tint = Color.White, modifier = Modifier.size(18.dp))
                                    }

                                    IconButton(onClick = { isFullscreen = !isFullscreen; lastInteractionMs = System.currentTimeMillis() }, modifier = Modifier.size(32.dp)) {
                                        Icon(
                                            if (isFullscreen) Icons.Default.FullscreenExit else Icons.Default.Fullscreen,
                                            contentDescription = "Fullscreen",
                                            tint = Color.White,
                                            modifier = Modifier.size(22.dp)
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // Portrait Inline Details Panel (scrollable underneath the 16:9 player)
        if (!isFullscreen) {
            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .padding(horizontal = KirxSpacing.Medium),
                contentPadding = PaddingValues(vertical = KirxSpacing.Medium),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                item {
                    Text(title, style = MaterialTheme.typography.headlineLarge)
                    Spacer(Modifier.height(6.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Surface(
                            color = KirxColors.Accent.copy(alpha = 0.2f),
                            shape = RoundedCornerShape(6.dp),
                            modifier = Modifier.border(1.dp, KirxColors.Accent.copy(alpha = 0.6f), RoundedCornerShape(6.dp))
                        ) {
                            Text(
                                "Ends at $endsAtText",
                                style = MaterialTheme.typography.labelMedium,
                                color = Color.White,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
                            )
                        }
                        activeFile?.quality?.let { q ->
                            Surface(color = KirxColors.SurfaceElevated, shape = RoundedCornerShape(6.dp)) {
                                Text(q, style = MaterialTheme.typography.labelMedium, color = KirxColors.TextPrimary, modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
                            }
                        }
                    }
                }

                if (availableFiles.size > 1) {
                    item {
                        Text("Quality", style = MaterialTheme.typography.titleMedium)
                        Spacer(Modifier.height(6.dp))
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(availableFiles, key = { it.id }) { file ->
                                val selected = file.id == activeFileId
                                FilterChip(
                                    selected = selected,
                                    onClick = { switchToFile(file.id) },
                                    label = { Text(file.quality) },
                                    colors = FilterChipDefaults.filterChipColors(
                                        containerColor = KirxColors.SurfaceCard,
                                        labelColor = KirxColors.TextSecondary,
                                        selectedContainerColor = KirxColors.Accent.copy(alpha = 0.22f),
                                        selectedLabelColor = Color.White
                                    ),
                                    border = FilterChipDefaults.filterChipBorder(
                                        enabled = true, selected = selected,
                                        borderColor = KirxColors.HairlineBorder, selectedBorderColor = KirxColors.Accent
                                    )
                                )
                            }
                        }
                    }
                }

                if (overview.isNotBlank()) {
                    item { Text(overview, style = MaterialTheme.typography.bodyMedium) }
                }

                if (cast.isNotEmpty()) {
                    item {
                        Text("Cast", style = MaterialTheme.typography.titleMedium)
                        Spacer(Modifier.height(6.dp))
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(cast.take(10)) { actor ->
                                Surface(
                                    color = KirxColors.SurfaceCard,
                                    shape = RoundedCornerShape(20.dp),
                                    modifier = Modifier.border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(20.dp))
                                ) {
                                    Text(actor, style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp))
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showQualitySheet) {
        AlertDialog(
            onDismissRequest = { showQualitySheet = false },
            containerColor = KirxColors.SurfaceSheet,
            title = { Text("Select Quality") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
                    availableFiles.forEach { file ->
                        val selected = file.id == activeFileId
                        TextButton(
                            onClick = {
                                showQualitySheet = false
                                switchToFile(file.id)
                            },
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Text(
                                text = "${file.quality} ${if (file.codec.isNotBlank()) "(${file.codec})" else ""}" +
                                    if (selected) "  ✓" else "",
                                color = if (selected) KirxColors.Accent else KirxColors.TextPrimary,
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal
                            )
                        }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { showQualitySheet = false }) { Text("Close") } }
        )
    }

    if (showTrackSheet) {
        val trackGroups = exoPlayer.currentTracks.groups
        AlertDialog(
            onDismissRequest = { showTrackSheet = false },
            containerColor = KirxColors.SurfaceSheet,
            title = { Text("Audio & Subtitles") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
                    trackGroups.filter {
                        it.type == C.TRACK_TYPE_AUDIO || it.type == C.TRACK_TYPE_TEXT
                    }.forEach { group ->
                        val typeLabel = if (group.type == C.TRACK_TYPE_AUDIO) "Audio" else "Subtitle"
                        for (i in 0 until group.length) {
                            val fmt = group.getTrackFormat(i)
                            val lang = fmt.language ?: "Track ${i + 1}"
                            TextButton(
                                onClick = {
                                    val params = exoPlayer.trackSelectionParameters.buildUpon()
                                        .setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, i))
                                        .build()
                                    exoPlayer.trackSelectionParameters = params
                                    showTrackSheet = false
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text("$typeLabel: $lang", color = KirxColors.TextPrimary)
                            }
                        }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { showTrackSheet = false }) { Text("Close") } }
        )
    }
}
