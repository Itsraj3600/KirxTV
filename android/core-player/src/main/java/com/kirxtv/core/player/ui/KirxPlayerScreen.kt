@file:OptIn(
    androidx.media3.common.util.UnstableApi::class,
    androidx.compose.material3.ExperimentalMaterial3Api::class
)

package com.kirxtv.core.player.ui

import android.app.Activity
import android.content.Context
import android.media.AudioManager
import android.view.WindowManager
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.*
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.model.MediaFileDto
import com.kirxtv.core.player.guard.ExternalDisplayGuard
import kotlinx.coroutines.delay

/**
 * Native Media3 Player Screen with:
 * - YouTube gestures: double-tap +/-10s, hold 2x speed, left-swipe brightness, right-swipe volume
 * - Multi-file Quality switcher preserving exact currentPosition
 * - Embedded Audio & Subtitle track selector
 * - FLAG_SECURE + DisplayManager external display blocker
 * - 15-second progress heartbeat + 7-minute silent token refresh hook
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
    onBack: () -> Unit
) {
    val context = LocalContext.current
    val activity = context as? Activity

    var isLocked by remember { mutableStateOf(false) }
    var showControls by remember { mutableStateOf(true) }
    var showQualitySheet by remember { mutableStateOf(false) }
    var showTrackSheet by remember { mutableStateOf(false) }
    var activeFileId by remember { mutableIntStateOf(currentFileId) }
    var is2xSpeed by remember { mutableStateOf(false) }
    var externalDisplayBlocked by remember { mutableStateOf(false) }
    var seekFeedback by remember { mutableStateOf<String?>(null) }

    val exoPlayer = remember {
        ExoPlayer.Builder(context).build().apply {
            setMediaItem(MediaItem.fromUri(initialStreamUrl))
            prepare()
            playWhenReady = true
        }
    }

    // Apply FLAG_SECURE & DisplayManager external display guard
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
            activity?.let { ExternalDisplayGuard.clearFlagSecure(it) }
            exoPlayer.release()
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

    // Auto-clear seek toast
    LaunchedEffect(seekFeedback) {
        if (seekFeedback != null) {
            delay(900L)
            seekFeedback = null
        }
    }

    val audioManager = remember { context.getSystemService(Context.AUDIO_SERVICE) as AudioManager }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
    ) {
        if (externalDisplayBlocked) {
            Column(
                modifier = Modifier
                    .align(Alignment.Center)
                    .padding(KirxSpacing.Large),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Icon(
                    imageVector = Icons.Default.CastConnected,
                    contentDescription = null,
                    tint = KirxColors.Accent,
                    modifier = Modifier.size(48.dp)
                )
                Spacer(Modifier.height(KirxSpacing.Medium))
                Text(
                    text = "Upgrade to Pro/TV Plan to watch on external displays.",
                    style = MaterialTheme.typography.headlineMedium,
                    color = KirxColors.TextPrimary
                )
                Spacer(Modifier.height(KirxSpacing.Medium))
                Button(onClick = onBack) { Text("Back") }
            }
            return@Box
        }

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
                        onTap = { showControls = !showControls },
                        onDoubleTap = { offset ->
                            if (isLocked) return@detectTapGestures
                            val delta = if (offset.x < size.width / 2) -10_000L else 10_000L
                            val target = (exoPlayer.currentPosition + delta).coerceAtLeast(0L)
                            exoPlayer.seekTo(target)
                            seekFeedback = if (delta < 0) "-10s" else "+10s"
                        },
                        onPress = {
                            if (isLocked) return@detectTapGestures
                            val pressJob = kotlinx.coroutines.coroutineScope {
                                // Hold for 2x speed
                                exoPlayer.playbackParameters = PlaybackParameters(2.0f)
                                is2xSpeed = true
                                tryAwaitRelease()
                                exoPlayer.playbackParameters = PlaybackParameters(1.0f)
                                is2xSpeed = false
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

        if (is2xSpeed) {
            Surface(
                color = KirxColors.SurfaceSheet.copy(alpha = 0.85f),
                shape = RoundedCornerShape(KirxSpacing.Unit),
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .padding(top = KirxSpacing.Large)
            ) {
                Text(
                    "2x Speed",
                    style = MaterialTheme.typography.labelMedium,
                    color = KirxColors.TextPrimary,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                )
            }
        }

        seekFeedback?.let { msg ->
            Surface(
                color = KirxColors.SurfaceSheet.copy(alpha = 0.85f),
                shape = RoundedCornerShape(KirxSpacing.Unit),
                modifier = Modifier.align(Alignment.Center)
            ) {
                Text(
                    msg,
                    style = MaterialTheme.typography.headlineMedium,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                )
            }
        }

        if (showControls) {
            // Top bar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color.Black.copy(alpha = 0.55f))
                    .padding(KirxSpacing.Medium)
                    .align(Alignment.TopCenter),
                verticalAlignment = Alignment.CenterVertically
            ) {
                IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back", tint = Color.White)
                }
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.weight(1f)
                )
                if (!isLocked) {
                    IconButton(onClick = onEnterPip) {
                        Icon(Icons.Default.PictureInPictureAlt, contentDescription = "PiP", tint = Color.White)
                    }
                    IconButton(onClick = { showTrackSheet = true }) {
                        Icon(Icons.Default.Subtitles, contentDescription = "Audio/Subtitles", tint = Color.White)
                    }
                    IconButton(onClick = { showQualitySheet = true }) {
                        Icon(Icons.Default.Settings, contentDescription = "Quality", tint = Color.White)
                    }
                }
                IconButton(onClick = { isLocked = !isLocked }) {
                    Icon(
                        if (isLocked) Icons.Default.Lock else Icons.Default.LockOpen,
                        contentDescription = "Lock Screen",
                        tint = Color.White
                    )
                }
            }

            // Center Play/Pause
            if (!isLocked) {
                IconButton(
                    onClick = {
                        if (exoPlayer.isPlaying) exoPlayer.pause() else exoPlayer.play()
                    },
                    modifier = Modifier
                        .align(Alignment.Center)
                        .size(64.dp)
                        .background(KirxColors.SurfaceSheet.copy(alpha = 0.7f), RoundedCornerShape(32.dp))
                ) {
                    Icon(
                        imageVector = if (exoPlayer.isPlaying) Icons.Default.Pause else Icons.Default.PlayArrow,
                        contentDescription = "Play/Pause",
                        tint = Color.White,
                        modifier = Modifier.size(36.dp)
                    )
                }
            }
        }

        // Quality Switcher Sheet (swaps signed stream URL at exact currentPosition)
        if (showQualitySheet) {
            val scope = rememberCoroutineScope()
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
                                    if (!selected) {
                                        val pos = exoPlayer.currentPosition
                                        val wasPlaying = exoPlayer.isPlaying
                                        scope.launch {
                                            val newUrl = onAuthorizeFile(file.id)
                                            if (!newUrl.isNullOrBlank()) {
                                                activeFileId = file.id
                                                exoPlayer.setMediaItem(MediaItem.fromUri(newUrl), pos)
                                                exoPlayer.prepare()
                                                exoPlayer.playWhenReady = wasPlaying
                                            }
                                        }
                                    }
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text(
                                    text = "${file.quality} ${if (file.codec.isNotBlank()) "(${file.codec})" else ""}" +
                                        if (selected) "  ✓" else "",
                                    color = if (selected) KirxColors.Accent else KirxColors.TextPrimary
                                )
                            }
                        }
                    }
                },
                confirmButton = {
                    TextButton(onClick = { showQualitySheet = false }) { Text("Close") }
                }
            )
        }

        // Audio / Subtitle Track Selector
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
                        }.forEachIndexed { _, group ->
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
                confirmButton = {
                    TextButton(onClick = { showTrackSheet = false }) { Text("Close") }
                }
            )
        }
    }
}
