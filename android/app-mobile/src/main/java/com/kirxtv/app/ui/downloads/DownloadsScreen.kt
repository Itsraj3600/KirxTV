package com.kirxtv.app.ui.downloads

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DownloadDone
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.kirxtv.app.BuildConfig
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.auth.TokenStore
import com.kirxtv.core.network.model.OfflineLicenseResponse
import com.kirxtv.core.player.offline.OfflineAccessState
import com.kirxtv.core.player.offline.OfflineLicenseGuard

data class DownloadedItemUi(
    val title: String,
    val quality: String,
    val license: OfflineLicenseResponse
)

@Composable
fun DownloadsScreen(
    tokenStore: TokenStore,
    items: List<DownloadedItemUi> = emptyList()
) {
    val context = LocalContext.current
    val guard = remember { OfflineLicenseGuard(context, BuildConfig.OFFLINE_PUBLIC_KEY_B64) }
    val deviceId = remember { tokenStore.getOrCreateDeviceId() }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.Medium)
    ) {
        Text("Encrypted Downloads", style = MaterialTheme.typography.headlineLarge)
        Spacer(Modifier.height(KirxSpacing.Half))
        Text(
            "Protected by AES-256 & Ed25519 anti-clock-rollback licenses.",
            style = MaterialTheme.typography.bodyMedium
        )
        Spacer(Modifier.height(KirxSpacing.Medium))

        if (items.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("No offline downloads yet.", style = MaterialTheme.typography.bodyMedium)
            }
            return
        }

        LazyColumn(verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
            items(items) { item ->
                val state = guard.evaluateLicense(
                    licensePayloadB64 = item.license.licensePayloadB64,
                    signatureB64 = item.license.signatureB64,
                    expectedDeviceId = deviceId
                )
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
                        Icon(
                            imageVector = if (state is OfflineAccessState.Allowed) Icons.Default.DownloadDone else Icons.Default.Lock,
                            contentDescription = null,
                            tint = if (state is OfflineAccessState.Allowed) KirxColors.Success else KirxColors.Accent
                        )
                        Spacer(Modifier.width(KirxSpacing.Medium))
                        Column(Modifier.weight(1f)) {
                            Text("${item.title} (${item.quality})", style = MaterialTheme.typography.titleMedium)
                            val subtitle = when (state) {
                                is OfflineAccessState.Allowed -> {
                                    val hrs = state.remainingSeconds / 3600
                                    "Expires in ${hrs}h"
                                }
                                is OfflineAccessState.Locked -> state.reason
                            }
                            Text(subtitle, style = MaterialTheme.typography.labelMedium)
                        }
                    }
                }
            }
        }
    }
}
