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
    @SerialName("mime_type") val mimeType: String = "video/x-matroska"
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
