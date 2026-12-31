package com.kirxtv.core.network.api

import com.kirxtv.core.network.model.*
import retrofit2.http.*

interface KirxApi {
    @POST("/api/auth/register")
    suspend fun register(@Body body: RegisterRequest): AuthResponse

    @POST("/api/auth/login")
    suspend fun login(@Body body: LoginRequest): AuthResponse

    @POST("/api/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequest): AuthResponse

    @GET("/api/config")
    suspend fun getConfig(): AppConfigResponse

    @POST("/api/onboarding/taste")
    suspend fun saveTaste(@Body body: TasteOnboardingRequest): Map<String, String>

    @GET("/api/home")
    suspend fun getHome(): HomeResponse

    @GET("/api/search")
    suspend fun search(
        @Query("q") query: String,
        @Query("lang") lang: String? = null,
        @Query("quality") quality: String? = null
    ): SearchResponse

    @GET("/api/titles/{tmdbId}")
    suspend fun getTitleDetail(@Path("tmdbId") tmdbId: Int): TitleDetailResponse

    @POST("/api/stream/authorize")
    suspend fun authorizeStream(@Body body: AuthorizeStreamRequest): AuthorizeStreamResponse

    @POST("/api/progress")
    suspend fun saveProgress(@Body body: SaveProgressRequest): Map<String, String>

    @GET("/api/upcoming")
    suspend fun getUpcoming(): UpcomingResponse

    @POST("/api/upcoming/{tmdbId}/remind")
    suspend fun setReminder(@Path("tmdbId") tmdbId: Int): ReminderResponse

    @GET("/api/requests/tmdb-search")
    suspend fun searchTmdb(@Query("q") query: String): TmdbSearchResponse

    @POST("/api/requests")
    suspend fun createRequest(@Body body: CreateMovieRequest): MovieRequestResponse

    // Milestone 4: Billing & Offline Downloads
    @GET("/api/plans")
    suspend fun getPlans(): PlansResponse

    @POST("/api/trials/activate")
    suspend fun activateTrial(@Body body: TrialActivateRequest): Map<String, String>

    @POST("/api/promos/validate")
    suspend fun validatePromo(@Body body: PromoValidateRequest): PromoValidateResponse

    @POST("/api/orders")
    suspend fun createOrder(@Body body: CreateOrderRequest): OrderResponse

    @POST("/api/orders/{code}/submit-ref")
    suspend fun submitOrderRef(
        @Path("code") orderCode: String,
        @Body body: SubmitRefRequest
    ): Map<String, String>

    @GET("/api/orders/{code}/status")
    suspend fun getOrderStatus(@Path("code") orderCode: String): OrderStatusResponse

    @POST("/api/vouchers/redeem")
    suspend fun redeemVoucher(@Body body: RedeemVoucherRequest): Map<String, String>

    @POST("/api/downloads/license")
    suspend fun issueOfflineLicense(@Body body: OfflineLicenseRequest): OfflineLicenseResponse

    @POST("/api/downloads/sync-time")
    suspend fun syncServerTime(): SyncTimeResponse

    // Milestone 5: TV QR Code Login & In-App Self-Updater
    @POST("/api/auth/tv-code")
    suspend fun createTvCode(@Body body: TvCodeRequest): TvCodeResponse

    @POST("/api/auth/tv-code/approve")
    suspend fun approveTvCode(@Body body: TvCodeApproveRequest): Map<String, String>

    @GET("/api/auth/tv-code/{code}/poll")
    suspend fun pollTvCode(
        @Path("code") code: String,
        @Query("poll_secret") pollSecret: String
    ): TvPollResponse

    @GET("/api/updates")
    suspend fun checkUpdates(
        @Query("platform") platform: String,
        @Query("current_version_code") currentVersionCode: Int
    ): UpdateCheckResponse
}
