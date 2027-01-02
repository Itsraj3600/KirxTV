package com.kirxtv.core.design.components

import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Non-dismissible AMOLED Forced Auto-Updater screen for Android Mobile & Android TV.
 * Intercepts BackHandler {}, downloads APK with live progress, verifies SHA-256,
 * and launches Android's native package installer via FileProvider.
 */
@Composable
fun ForcedUpdateOverlay(
    appName: String,
    currentVersionName: String,
    newVersionName: String,
    changelog: String,
    downloadUrl: String,
    expectedSha256: String
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    // Non-dismissible: swallow system Back button
    BackHandler(enabled = true) { }

    var downloading by remember { mutableStateOf(false) }
    var progress by remember { mutableFloatStateOf(0f) }
    var statusText by remember { mutableStateOf<String?>(null) }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.Large),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            color = KirxColors.SurfaceCard,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, KirxColors.Accent.copy(alpha = 0.55f), RoundedCornerShape(16.dp))
        ) {
            Column(
                modifier = Modifier.padding(KirxSpacing.Large),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Text("Update Required", style = MaterialTheme.typography.headlineLarge, color = KirxColors.Accent)
                Text(
                    "$appName v$currentVersionName → v$newVersionName",
                    style = MaterialTheme.typography.titleMedium,
                    color = Color.White,
                    fontWeight = FontWeight.Bold
                )
                if (changelog.isNotBlank()) {
                    Text(changelog, style = MaterialTheme.typography.bodyMedium, color = KirxColors.TextSecondary)
                }

                if (downloading) {
                    LinearProgressIndicator(
                        progress = { progress },
                        color = KirxColors.Accent,
                        trackColor = KirxColors.SurfaceElevated,
                        modifier = Modifier.fillMaxWidth().height(8.dp)
                    )
                }

                statusText?.let {
                    Text(it, style = MaterialTheme.typography.labelMedium, color = KirxColors.Warning)
                }

                Button(
                    enabled = !downloading,
                    colors = ButtonDefaults.buttonColors(containerColor = KirxColors.Accent),
                    shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.fillMaxWidth().height(48.dp),
                    onClick = {
                        scope.launch {
                            downloading = true
                            progress = 0f
                            statusText = "Downloading update..."
                            runCatching {
                                val apkFile = withContext(Dispatchers.IO) {
                                    val dir = File(context.cacheDir, "updates").apply { mkdirs() }
                                    val outFile = File(dir, "kirxtv-update.apk")
                                    val conn = URL(downloadUrl).openConnection() as HttpURLConnection
                                    conn.connect()
                                    val total = conn.contentLengthLong.coerceAtLeast(1L)
                                    val digest = MessageDigest.getInstance("SHA-256")
                                    var readTotal = 0L
                                    conn.inputStream.use { input ->
                                        FileOutputStream(outFile).use { output ->
                                            val buf = ByteArray(16384)
                                            while (true) {
                                                val n = input.read(buf)
                                                if (n <= 0) break
                                                output.write(buf, 0, n)
                                                digest.update(buf, 0, n)
                                                readTotal += n
                                                progress = (readTotal.toFloat() / total.toFloat()).coerceIn(0f, 1f)
                                            }
                                        }
                                    }
                                    conn.disconnect()
                                    val actualSha = digest.digest().joinToString("") { "%02x".format(it) }
                                    if (expectedSha256.isNotBlank() && !actualSha.equals(expectedSha256, ignoreCase = true)) {
                                        outFile.delete()
                                        error("SHA-256 verification failed! Update aborted.")
                                    }
                                    outFile
                                }
                                statusText = "Launching installer..."
                                val uri = FileProvider.getUriForFile(
                                    context,
                                    "${context.packageName}.fileprovider",
                                    apkFile
                                )
                                val installIntent = Intent(Intent.ACTION_VIEW).apply {
                                    setDataAndType(uri, "application/vnd.android.package-archive")
                                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                                }
                                context.startActivity(installIntent)
                            }.onFailure { exc ->
                                statusText = exc.message ?: "Download failed. Tap to retry."
                            }
                            downloading = false
                        }
                    }
                ) {
                    Text(if (downloading) "Downloading..." else "Download & Install v$newVersionName", fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}
