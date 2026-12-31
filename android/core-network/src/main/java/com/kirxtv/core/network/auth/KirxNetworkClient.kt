package com.kirxtv.core.network.auth

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.model.RefreshRequest
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.util.UUID
import java.util.concurrent.TimeUnit

class TokenStore(context: Context) {
    private val prefs: SharedPreferences = EncryptedSharedPreferences.create(
        context,
        "kirxtv_secure_auth",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    var accessToken: String?
        get() = prefs.getString("access_token", null)
        set(value) = prefs.edit().putString("access_token", value).apply()

    var refreshToken: String?
        get() = prefs.getString("refresh_token", null)
        set(value) = prefs.edit().putString("refresh_token", value).apply()

    var allowExternalDisplay: Boolean
        get() = prefs.getBoolean("allow_external_display", false)
        set(value) = prefs.edit().putBoolean("allow_external_display", value).apply()

    var pureBlackMode: Boolean
        get() = prefs.getBoolean("pure_black_mode", false)
        set(value) = prefs.edit().putBoolean("pure_black_mode", value).apply()

    fun getOrCreateDeviceId(): String {
        val existing = prefs.getString("device_id", null)
        if (existing != null) return existing
        val created = "and-${UUID.randomUUID()}"
        prefs.edit().putString("device_id", created).apply()
        return created
    }

    fun clearSession() {
        prefs.edit().remove("access_token").remove("refresh_token").apply()
    }
}

object KirxNetworkClient {
    private val json = Json {
        ignoreUnknownKeys = true
        coerceInputValues = true
    }

    fun create(baseUrl: String, tokenStore: TokenStore): KirxApi {
        val normalizedBase = if (baseUrl.endsWith("/")) baseUrl else "$baseUrl/"

        // Separate plain Retrofit for token refresh to avoid interceptor deadlock
        val refreshApi = Retrofit.Builder()
            .baseUrl(normalizedBase)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(KirxApi::class.java)

        val authInterceptor = Interceptor { chain ->
            val token = tokenStore.accessToken
            val req = if (!token.isNullOrBlank()) {
                chain.request().newBuilder()
                    .header("Authorization", "Bearer $token")
                    .build()
            } else {
                chain.request()
            }
            chain.proceed(req)
        }

        val tokenAuthenticator = Authenticator { _, response ->
            if (response.request.header("X-Kirx-Retry") != null) return@Authenticator null
            val refresh = tokenStore.refreshToken ?: return@Authenticator null
            synchronized(this) {
                val refreshed = runCatching {
                    runBlocking { refreshApi.refresh(RefreshRequest(refresh)) }
                }.getOrNull() ?: run {
                    tokenStore.clearSession()
                    return@Authenticator null
                }
                tokenStore.accessToken = refreshed.accessToken
                tokenStore.refreshToken = refreshed.refreshToken
                response.request.newBuilder()
                    .header("Authorization", "Bearer ${refreshed.accessToken}")
                    .header("X-Kirx-Retry", "1")
                    .build()
            }
        }

        val okHttp = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .addInterceptor(authInterceptor)
            .authenticator(tokenAuthenticator)
            .build()

        return Retrofit.Builder()
            .baseUrl(normalizedBase)
            .client(okHttp)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(KirxApi::class.java)
    }
}
