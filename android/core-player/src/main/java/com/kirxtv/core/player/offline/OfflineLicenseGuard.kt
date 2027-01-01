@file:OptIn(androidx.media3.common.util.UnstableApi::class)

package com.kirxtv.core.player.offline

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import android.util.Base64
import androidx.media3.datasource.AesCipherDataSink
import androidx.media3.datasource.AesCipherDataSource
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.FileDataSource
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.google.crypto.tink.subtle.Ed25519Verify
import com.kirxtv.core.network.model.OfflineLicenseResponse
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL

sealed class OfflineAccessState {
    data class Allowed(val remainingSeconds: Long) : OfflineAccessState()
    data class Locked(val reason: String) : OfflineAccessState()
}

/**
 * Clock-Tamper-Proof Offline License Guard (Spec Section 3C):
 * - Uses pinned server Ed25519 public key (NEVER trusts license.publicKeyB64)
 * - Uses Google Tink Ed25519Verify for Android 8-15 (API 26+) compatibility
 * - Parses expires_at, max_offline_hours, device_id strictly from verified payload bytes
 * - Enforces monotonic elapsedRealtime + high-water wall clock anti-rollback check
 */
class OfflineLicenseGuard(
    context: Context,
    private val pinnedPublicKeyB64: String
) {
    private val prefs = EncryptedSharedPreferences.create(
        context,
        "kirxtv_offline_clock_guard",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    fun recordOnlineTimeSync(serverTimeSec: Long) {
        val elapsedMs = SystemClock.elapsedRealtime()
        val wallMs = System.currentTimeMillis()
        val prevHighWater = prefs.getLong("high_water_wall_ms", 0L)
        prefs.edit()
            .putLong("last_server_time_sec", serverTimeSec)
            .putLong("last_elapsed_ms", elapsedMs)
            .putLong("high_water_wall_ms", maxOf(prevHighWater, wallMs))
            .apply()
    }

    fun evaluateLicense(
        licensePayloadB64: String,
        signatureB64: String,
        expectedDeviceId: String
    ): OfflineAccessState {
        if (pinnedPublicKeyB64.isBlank()) {
            return OfflineAccessState.Locked("Offline public key is not configured.")
        }

        // 1. Cryptographically verify Ed25519 signature using Tink (Android 8-15)
        val verifiedJson = verifyAndParsePayload(pinnedPublicKeyB64, licensePayloadB64, signatureB64)
            ?: return OfflineAccessState.Locked("Invalid offline license signature.")

        val verifiedDeviceId = verifiedJson.optString("device_id", "")
        if (verifiedDeviceId != expectedDeviceId) {
            return OfflineAccessState.Locked("License is bound to a different device.")
        }

        val expiresAtSec = verifiedJson.optLong("expires_at", 0L)
        val maxOfflineHours = verifiedJson.optInt("max_offline_hours", 48)
        val issuedServerTimeSec = verifiedJson.optLong("issued_server_time", 0L)

        val lastServerSec = prefs.getLong("last_server_time_sec", issuedServerTimeSec)
        val lastElapsedMs = prefs.getLong("last_elapsed_ms", -1L)
        val highWaterWallMs = prefs.getLong("high_water_wall_ms", 0L)

        val nowElapsedMs = SystemClock.elapsedRealtime()
        val nowWallMs = System.currentTimeMillis()

        // 2. Clock rollback detection
        if (highWaterWallMs > 0L && nowWallMs < highWaterWallMs) {
            return OfflineAccessState.Locked("Device clock rollback detected. Reconnect online.")
        }

        // 3. Device rebooted while offline
        if (lastElapsedMs < 0L || nowElapsedMs < lastElapsedMs) {
            return OfflineAccessState.Locked("Device rebooted while offline. Reconnect online.")
        }

        val offlineElapsedSec = (nowElapsedMs - lastElapsedMs) / 1000L
        val trustedNowSec = lastServerSec + offlineElapsedSec

        // 4. Max offline duration check
        if (offlineElapsedSec > maxOfflineHours * 3600L) {
            return OfflineAccessState.Locked("Offline window (${maxOfflineHours}h) exceeded.")
        }

        // 5. License / plan expiry check
        val remaining = expiresAtSec - trustedNowSec
        if (remaining <= 0L) {
            return OfflineAccessState.Locked("Offline license expired. Renew or reconnect.")
        }

        prefs.edit().putLong("high_water_wall_ms", maxOf(highWaterWallMs, nowWallMs)).apply()
        return OfflineAccessState.Allowed(remaining)
    }

    companion object {
        fun verifyAndParsePayload(
            pinnedPublicKeyB64: String,
            payloadB64: String,
            signatureB64: String
        ): JSONObject? = runCatching {
            val rawPub = Base64.decode(pinnedPublicKeyB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
            val payloadBytes = Base64.decode(payloadB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
            val sigBytes = Base64.decode(signatureB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)

            val verifier = Ed25519Verify(rawPub)
            verifier.verify(sigBytes, payloadBytes)
            JSONObject(String(payloadBytes, Charsets.UTF_8))
        }.getOrNull()

        fun createEncryptedFileDataSourceFactory(contentKeyB64: String): DataSource.Factory {
            val keyBytes = Base64.decode(contentKeyB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
            return DataSource.Factory {
                AesCipherDataSource(keyBytes, FileDataSource())
            }
        }
    }
}

/**
 * Streams a signed HTTP media URL through Media3 AesCipherDataSink into private app storage.
 */
class OfflineDownloadManager(private val context: Context) {
    private val offlineDir: File = File(context.filesDir, "offline").apply { mkdirs() }

    fun getEncryptedFile(mediaFileId: Int): File = File(offlineDir, "$mediaFileId.enc")

    suspend fun downloadEncrypted(
        streamUrl: String,
        license: OfflineLicenseResponse
    ): File = withContext(Dispatchers.IO) {
        val outFile = getEncryptedFile(license.payload.mediaFileId)
        val keyBytes = Base64.decode(
            license.contentKeyB64,
            Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING
        )

        val fileSink = object : androidx.media3.datasource.DataSink {
            private var fos: FileOutputStream? = null
            override fun open(dataSpec: DataSpec) {
                fos = FileOutputStream(outFile)
            }
            override fun write(buffer: ByteArray, offset: Int, length: Int) {
                fos?.write(buffer, offset, length)
            }
            override fun close() {
                fos?.flush()
                fos?.close()
                fos = null
            }
        }

        val cipherSink = AesCipherDataSink(keyBytes, fileSink, ByteArray(8192))
        val conn = URL(streamUrl).openConnection() as HttpURLConnection
        try {
            conn.connect()
            cipherSink.open(DataSpec(Uri.fromFile(outFile)))
            conn.inputStream.use { input ->
                val buf = ByteArray(8192)
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    cipherSink.write(buf, 0, read)
                }
            }
        } finally {
            cipherSink.close()
            conn.disconnect()
        }
        outFile
    }
}
