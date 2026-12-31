package com.kirxtv.core.network.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class LoginRequest(
    val email: String,
    val password: String,
    @SerialName("device_id") val deviceId: String,
    @SerialName("device_name") val deviceName: String = "Android Phone",
    @SerialName("device_class") val deviceClass: String = "mobile"
)

@Serializable
data class RegisterRequest(
    val email: String,
    val password: String,
    @SerialName("display_name") val displayName: String = "",
    @SerialName("device_id") val deviceId: String,
    @SerialName("device_name") val deviceName: String = "Android Phone",
    @SerialName("device_class") val deviceClass: String = "mobile"
)

@Serializable
data class RefreshRequest(
    @SerialName("refresh_token") val refreshToken: String
)

@Serializable
data class UserDto(
    val id: Int,
    val email: String,
    val role: String = "user",
    val plan: String = "free"
)

@Serializable
data class AuthResponse(
    val user: UserDto? = null,
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in") val expiresIn: Int = 1800
)

@Serializable
data class TasteOnboardingRequest(
    @SerialName("preferred_languages") val preferredLanguages: List<String>,
    @SerialName("preferred_genres") val preferredGenres: List<String>,
    @SerialName("seed_tmdb_ids") val seedTmdbIds: List<Int> = emptyList()
)

@Serializable
data class CampaignDto(
    val id: Int,
    val title: String,
    val subtitle: String = "",
    @SerialName("banner_image_url") val bannerImageUrl: String = "",
    @SerialName("promo_code") val promoCode: String? = null
)

@Serializable
data class AppConfigResponse(
    @SerialName("country_code") val countryCode: String = "DEFAULT",
    val campaigns: List<CampaignDto> = emptyList()
)

@Serializable
data class WatchProgressDto(
    @SerialName("season_num") val seasonNum: Int = 0,
    @SerialName("episode_num") val episodeNum: Int = 0,
    @SerialName("position_ms") val positionMs: Long = 0L,
    @SerialName("duration_ms") val durationMs: Long = 0L
)

@Serializable
data class TitleDto(
    @SerialName("tmdb_id") val tmdbId: Int,
    @SerialName("media_type") val mediaType: String = "movie",
    val title: String,
    @SerialName("original_title") val originalTitle: String = "",
    val overview: String = "",
    @SerialName("release_date") val releaseDate: String = "",
    @SerialName("poster_path") val posterPath: String = "",
    @SerialName("backdrop_path") val backdropPath: String = "",
    @SerialName("vote_average") val voteAverage: Double = 0.0,
    val genres: List<String> = emptyList(),
    val languages: List<String> = emptyList(),
    val cast: List<String> = emptyList(),
    @SerialName("trailer_youtube_key") val trailerYoutubeKey: String = "",
    @SerialName("is_upcoming") val isUpcoming: Boolean = false,
    val progress: WatchProgressDto? = null
) {
    fun fullPosterUrl(): String =
        if (posterPath.startsWith("http")) posterPath
        else if (posterPath.isNotBlank()) "https://image.tmdb.org/t/p/w500$posterPath"
        else ""

    fun fullBackdropUrl(): String =
        if (backdropPath.startsWith("http")) backdropPath
        else if (backdropPath.isNotBlank()) "https://image.tmdb.org/t/p/w780$backdropPath"
        else fullPosterUrl()
}

@Serializable
data class HomeResponse(
    val hero: TitleDto? = null,
    @SerialName("continue_watching") val continueWatching: List<TitleDto> = emptyList(),
    @SerialName("for_you") val forYou: List<TitleDto> = emptyList(),
    @SerialName("recently_added") val recentlyAdded: List<TitleDto> = emptyList(),
    val trending: List<TitleDto> = emptyList()
)

@Serializable
data class SearchResponse(
    val query: String = "",
    val count: Int = 0,
    val results: List<TitleDto> = emptyList()
)

@Serializable
data class MediaFileDto(
    val id: Int,
    @SerialName("season_num") val seasonNum: Int? = null,
    @SerialName("episode_num") val episodeNum: Int? = null,
    @SerialName("file_name") val fileName: String,
    @SerialName("file_size") val fileSize: Long = 0L,
    @SerialName("mime_type") val mimeType: String = "video/x-matroska",
    val quality: String = "1080p",
    @SerialName("audio_langs") val audioLangs: List<String> = emptyList(),
    val codec: String = "",
    @SerialName("duration_sec") val durationSec: Int = 0
)

@Serializable
data class TitleDetailResponse(
    @SerialName("tmdb_id") val tmdbId: Int,
    @SerialName("media_type") val mediaType: String = "movie",
    val title: String,
    val overview: String = "",
    @SerialName("release_date") val releaseDate: String = "",
    @SerialName("poster_path") val posterPath: String = "",
    @SerialName("backdrop_path") val backdropPath: String = "",
    @SerialName("vote_average") val voteAverage: Double = 0.0,
    val genres: List<String> = emptyList(),
    val cast: List<String> = emptyList(),
    @SerialName("trailer_youtube_key") val trailerYoutubeKey: String = "",
    @SerialName("can_stream") val canStream: Boolean = false,
    val files: List<MediaFileDto> = emptyList()
)

@Serializable
data class AuthorizeStreamRequest(
    @SerialName("media_file_id") val mediaFileId: Int
)

@Serializable
data class AuthorizeStreamResponse(
    @SerialName("stream_url") val streamUrl: String,
    @SerialName("signed_token") val signedToken: String,
    @SerialName("expires_in") val expiresIn: Int = 600,
    @SerialName("mime_type") val mimeType: String = "video/x-matroska",
    @SerialName("allow_external_display") val allowExternalDisplay: Boolean = false
)

@Serializable
data class SaveProgressRequest(
    @SerialName("tmdb_id") val tmdbId: Int,
    @SerialName("season_num") val seasonNum: Int = 0,
    @SerialName("episode_num") val episodeNum: Int = 0,
    @SerialName("position_ms") val positionMs: Long,
    @SerialName("duration_ms") val durationMs: Long,
    val completed: Boolean = false
)

@Serializable
data class UpcomingResponse(
    val upcoming: List<TitleDto> = emptyList()
)

@Serializable
data class TmdbSearchItemDto(
    @SerialName("tmdb_id") val tmdbId: Int,
    @SerialName("media_type") val mediaType: String = "movie",
    val title: String,
    @SerialName("release_year") val releaseYear: Int? = null,
    @SerialName("poster_path") val posterPath: String = "",
    val overview: String = ""
)

@Serializable
data class TmdbSearchResponse(
    val query: String = "",
    val results: List<TmdbSearchItemDto> = emptyList()
)

@Serializable
data class CreateMovieRequest(
    @SerialName("tmdb_id") val tmdbId: Int,
    @SerialName("media_type") val mediaType: String = "movie",
    val title: String,
    @SerialName("release_year") val releaseYear: Int? = null,
    @SerialName("poster_path") val posterPath: String = ""
)

@Serializable
data class ReminderResponse(
    val status: String,
    @SerialName("tmdb_id") val tmdbId: Int
)

@Serializable
data class MovieRequestResponse(
    val status: String,
    @SerialName("tmdb_id") val tmdbId: Int,
    @SerialName("vote_count") val voteCount: Int = 1
)

// Milestone 4: Billing & Offline Download License DTOs
@Serializable
data class PlanDto(
    val id: Int,
    val code: String,
    val name: String,
    @SerialName("max_screens") val maxScreens: Int,
    @SerialName("max_resolution") val maxResolution: Int,
    @SerialName("allow_external_display") val allowExternalDisplay: Boolean = false,
    @SerialName("allow_downloads") val allowDownloads: Boolean = false,
    @SerialName("duration_days") val durationDays: Int = 30,
    val currency: String = "USD",
    @SerialName("amount_minor") val amountMinor: Int = 0
)

@Serializable
data class PlansResponse(
    @SerialName("country_code") val countryCode: String = "DEFAULT",
    val plans: List<PlanDto> = emptyList()
)

@Serializable
data class TrialActivateRequest(
    @SerialName("device_attestation_hash") val deviceAttestationHash: String
)

@Serializable
data class PromoValidateRequest(
    val code: String,
    @SerialName("plan_code") val planCode: String
)

@Serializable
data class PromoValidateResponse(
    val valid: Boolean = false,
    val code: String = "",
    val currency: String = "USD",
    @SerialName("discount_minor") val discountMinor: Int = 0,
    @SerialName("final_amount_minor") val finalAmountMinor: Int = 0
)

@Serializable
data class CreateOrderRequest(
    @SerialName("plan_code") val planCode: String,
    val method: String,
    @SerialName("promo_code") val promoCode: String? = null
)

@Serializable
data class InteracInstructionsDto(
    val email: String = "",
    @SerialName("exact_amount") val exactAmount: String = "",
    val memo: String = ""
)

@Serializable
data class UpiInstructionsDto(
    val vpa: String = "",
    @SerialName("payee_name") val payeeName: String = "",
    @SerialName("exact_amount") val exactAmount: String = "",
    val note: String = "",
    @SerialName("upi_uri") val upiUri: String = ""
)

@Serializable
data class OrderResponse(
    @SerialName("order_code") val orderCode: String,
    val method: String,
    val currency: String,
    @SerialName("amount_display") val amountDisplay: String,
    val interac: InteracInstructionsDto? = null,
    val upi: UpiInstructionsDto? = null
)

@Serializable
data class OrderStatusResponse(
    @SerialName("order_code") val orderCode: String,
    val status: String
)

@Serializable
data class SubmitRefRequest(
    @SerialName("utr_or_ref") val utrOrRef: String
)

@Serializable
data class RedeemVoucherRequest(
    val code: String
)

@Serializable
data class OfflineLicenseRequest(
    @SerialName("media_file_id") val mediaFileId: Int
)

@Serializable
data class OfflineLicensePayloadDto(
    @SerialName("media_file_id") val mediaFileId: Int,
    @SerialName("user_id") val userId: Int,
    @SerialName("device_id") val deviceId: String,
    @SerialName("expires_at") val expiresAt: Long,
    @SerialName("max_offline_hours") val maxOfflineHours: Int = 48,
    @SerialName("issued_server_time") val issuedServerTime: Long
)

@Serializable
data class OfflineLicenseResponse(
    @SerialName("license_payload_b64") val licensePayloadB64: String,
    @SerialName("signature_b64") val signatureB64: String,
    @SerialName("public_key_b64") val publicKeyB64: String,
    @SerialName("content_key_b64") val contentKeyB64: String,
    val payload: OfflineLicensePayloadDto
)

@Serializable
data class SyncTimeResponse(
    @SerialName("server_time") val serverTime: Long
)

// Milestone 5: Android TV QR Login & In-App Self-Updater
@Serializable
data class TvCodeRequest(
    @SerialName("device_id") val deviceId: String,
    @SerialName("device_name") val deviceName: String = "Android TV"
)

@Serializable
data class TvCodeResponse(
    val code: String,
    @SerialName("poll_secret") val pollSecret: String,
    @SerialName("qr_payload") val qrPayload: String,
    @SerialName("expires_in") val expiresIn: Int = 300
)

@Serializable
data class TvCodeApproveRequest(
    val code: String
)

@Serializable
data class TvPollResponse(
    val status: String,
    @SerialName("access_token") val accessToken: String? = null,
    @SerialName("refresh_token") val refreshToken: String? = null
)

@Serializable
data class AppReleaseDto(
    @SerialName("version_code") val versionCode: Int,
    @SerialName("version_name") val versionName: String,
    @SerialName("apk_url") val apkUrl: String,
    val sha256: String,
    val changelog: String = ""
)

@Serializable
data class UpdateCheckResponse(
    @SerialName("update_available") val updateAvailable: Boolean = false,
    @SerialName("force_update") val forceUpdate: Boolean = false,
    val latest: AppReleaseDto? = null
)
