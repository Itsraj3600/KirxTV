package com.kirxtv.core.player.offline

import android.content.Context
import android.os.SystemClock
import android.util.Base64
import androidx.media3.datasource.AesCipherDataSource
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.FileDataSource
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.kirxtv.core.network.model.OfflineLicenseResponse
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec

sealed class OfflineAccessState {
    data class Allowed(val remainingSeconds: Long) : OfflineAccessState()
    data class Locked(val reason: String) : OfflineAccessState()
}

/**
 * Clock-Tamper-Proof Offline License Guard (Spec Section 3C):
 * - Verifies Ed25519 license signature offline
 * - Computes trusted_now = last_server_time + (elapsedRealtime - last_elapsed_realtime)
 * - Hard-locks on expiry, clock rollback, offline reboot, or > max_offline_hours
 */
class OfflineLicenseGuard(context: Context) {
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

    fun evaluateLicense(license: OfflineLicenseResponse): OfflineAccessState {
        // 1. Verify Ed25519 signature
        if (!verifyEd25519Signature(license.publicKeyB64, license.licensePayloadB64, license.signatureB64)) {
            return OfflineAccessState.Locked("Invalid offline license signature")
        }

        val lastServerSec = prefs.getLong("last_server_time_sec", license.payload.issuedServerTime)
        val lastElapsedMs = prefs.getLong("last_elapsed_ms", -1L)
        val highWaterWallMs = prefs.getLong("high_water_wall_ms", 0L)

        val nowElapsedMs = SystemClock.elapsedRealtime()
        val nowWallMs = System.currentTimeMillis()

        // 2. Clock rollback detection
        if (highWaterWallMs > 0L && nowWallMs < highWaterWallMs) {
            return OfflineAccessState.Locked("Device clock rollback detected. Reconnect online to verify.")
        }

        // 3. Device rebooted while offline
        if (lastElapsedMs < 0L || nowElapsedMs < lastElapsedMs) {
            return OfflineAccessState.Locked("Device rebooted while offline. Reconnect online to verify.")
        }

        val offlineElapsedSec = (nowElapsedMs - lastElapsedMs) / 1000L
        val trustedNowSec = lastServerSec + offlineElapsedSec

        // 4. Max offline duration check
        val maxOfflineSec = license.payload.maxOfflineHours * 3600L
        if (offlineElapsedSec > maxOfflineSec) {
            return OfflineAccessState.Locked("Offline window (${license.payload.maxOfflineHours}h) exceeded.")
        }

        // 5. License / plan expiry check
        val remaining = license.payload.expiresAt - trustedNowSec
        if (remaining <= 0L) {
            return OfflineAccessState.Locked("Offline license expired. Renew or reconnect online.")
        }

        // Advance high-water mark
        prefs.edit().putLong("high_water_wall_ms", maxOf(highWaterWallMs, nowWallMs)).apply()
        return OfflineAccessState.Allowed(remaining)
    }

    companion object {
        // ASN.1 X.509 SubjectPublicKeyInfo prefix for raw 32-byte Ed25519 public key
        private val ED25519_X509_PREFIX = byteArrayOf(
            0x30, 0x2A, 0x30, 0x05, 0x06, 0x03, 0x2B, 0x65, 0x70, 0x03, 0x21, 0x00
        )

        fun verifyEd25519Signature(
            publicKeyB64: String,
            payloadB64: String,
            signatureB64: String
        ): Boolean = runCatching {
            val rawPub = Base64.decode(publicKeyB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
            val payloadBytes = Base64.decode(payloadB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
            val sigBytes = Base64.decode(signatureB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)

            val x509Key = ED25519_X509_PREFIX + rawPub
            val pubKey = KeyFactory.getInstance("Ed25519").generatePublic(X509EncodedKeySpec(x509Key))
            val verifier = Signature.getInstance("Ed25519")
            verifier.initVerify(pubKey)
            verifier.update(payloadBytes)
            verifier.verify(sigBytes)
        }.getOrDefault(false)

        /**
         * Creates a Media3 AesCipherDataSource factory for decrypting AES-256 local files.
         */
        fun createEncryptedFileDataSourceFactory(contentKeyB64: String): DataSource.Factory {
            val keyBytes = Base64.decode(contentKeyB64, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
            return DataSource.Factory {
                AesCipherDataSource(keyBytes, FileDataSource())
            }
        }
    }
}
