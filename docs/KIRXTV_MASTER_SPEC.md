# KirxTV — Master Technical & Product Specification (v1.0)

> **Brand:** KirxTV (`com.kirxtv.app`)  
> **Architecture:** Self-Hosted Docker Media Backend + Native Android App (Phone → TV → Desktop)  
> **Target Scale:** Private 15–20 user deployment (modularly architected to scale via `MediaSource` abstraction)  
> **Core Constraints:** Zero MongoDB · Embedded SQLite ≤ 1 GB hard cap · Zero-trust server-gated streaming · Pure AMOLED 8pt Design System

---

## 1. Repository Structure (Monorepo)

```text
kirxtv/
├─ docs/
│  └─ KIRXTV_MASTER_SPEC.md       # Single source of truth
├─ backend/                       # Python 3.12 + FastAPI + SQLite FTS5 + ByteStreamer + Docker
│  ├─ app/
│  │  ├─ main.py                  # FastAPI + lifespan (bot pool, IMAP poller, scheduler)
│  │  ├─ config.py                # Validated Pydantic settings (.env only for secrets)
│  │  ├─ db/                      # aiosqlite connection, WAL/FTS5 migrations, size guard
│  │  ├─ media/                   # MediaSource interface + Telegram ByteStreamer + indexer
│  │  ├─ metadata/                # TMDb client + filename parser + local recommendation engine
│  │  ├─ security/                # JWT, HMAC stream tokens, Ed25519 offline licenses, Play Integrity
│  │  ├─ billing/                 # Country pricing, promos, orders, IMAP Interac/UPI verifier, vouchers
│  │  ├─ notifications/           # FCM push + Admin Telegram Bot (approve orders, handle requests)
│  │  └─ routes/                  # Modular FastAPI routers
│  ├─ Dockerfile
│  ├─ docker-compose.yml
│  └─ .env.example
├─ web-portal/                    # Clean landing/APK download page + Checkout page + Admin Dashboard
└─ android/                       # Kotlin + Jetpack Compose + Media3 (Phone v1, TV module v2)
   ├─ core-network/
   ├─ core-player/                # Media3 + FFmpeg decoder + AES offline + anti-mirror/capture
   ├─ core-design/                # AMOLED 8pt tokens, typography, Ambient Light Mode
   ├─ app-mobile/
   └─ app-tv/                     # Phase 5 (D-pad Compose TV, shares ~80% code)
```

---

## 2. Backend Stack & SQLite (≤ 1 GB Hard Limit)

### Stack
- **Runtime:** `python:3.12-slim` (Bookworm), FastAPI, `uvicorn` + `uvloop`, `aiohttp`
- **Database:** Embedded SQLite 3 + FTS5 via `aiosqlite` stored on Docker volume `/data/kirxtv.db` (zero external DB container)
- **Media Engine:** Reuses multi-client `ByteStreamer` pattern (3–6 bot tokens round-robin, HTTP 206 Partial Content, 512 KB–1 MB chunk prefetch) behind an abstract `MediaSource` interface (future-proofed for local disk/S3/Storage Box hot-cache)
- **GeoIP:** Local MaxMind `GeoLite2-Country.mmdb` (no external IP API calls)
- **Push Alerts:** Firebase Cloud Messaging (`firebase-admin`)
- **Reverse Proxy:** Caddy (auto HTTPS) on a cheap 1 Gbps VPS (or homelab + WireGuard)

### SQLite Performance & 1 GB Guardrails (Run on Every Connection/Startup)

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA temp_store = MEMORY;
PRAGMA mmap_size = 268435456;       -- 256 MB mmap
PRAGMA cache_size = -64000;         -- 64 MB RAM cache
PRAGMA foreign_keys = ON;
PRAGMA auto_vacuum = INCREMENTAL;
PRAGMA max_page_count = 230000;     -- Hard ~920 MB ceiling (4 KB pages)
```

- **Storage Rules:** Never store image blobs in SQLite (store TMDb relative paths like `/poster.jpg`). Deduplicate indexed files strictly on `file_unique_id`. Nightly job prunes expired sessions, old order logs (>90d), and runs `PRAGMA incremental_vacuum` + `INSERT INTO media_fts(media_fts) VALUES('optimize')`. Admin Telegram Bot alerts at 80% and 90% of cap.

### Core Database Schema
- `users`: `id`, `email` (normalized unique), `password_hash`, `google_sub`, `display_name`, `country_code`, `role` (`user|admin`), `trial_used` (bool), `trial_device_hash`, `fcm_token`, `is_banned`, `created_at`
- `sessions`: `id`, `user_id`, `device_id`, `device_name`, `device_class` (`mobile|tv|pc`), `refresh_token_hash`, `last_ip`, `last_active_at`, `revoked_at`
- `plans`: `id`, `code` (`free|mobile|pro_family`), `name`, `max_screens`, `max_resolution` (`0|720|1080|2160`), `allow_tv` (bool), `allow_pc` (bool), `allow_external_display` (bool), `allow_downloads` (bool), `duration_days`
- `plan_prices`: `id`, `plan_id`, `country_code` (`CA|IN|DEFAULT`), `currency` (`CAD|INR|USD`), `amount_minor` (cents/paise)
- `subscriptions`: `id`, `user_id`, `plan_id`, `status` (`active|trial|expired|revoked`), `starts_at`, `expires_at`, `source` (`interac|upi|voucher|trial|admin`)
- `orders`: `id`, `order_code` (`KX-XXXX`), `user_id`, `plan_id`, `promo_code_id`, `method` (`interac|upi|voucher`), `currency`, `base_amount_minor`, `discount_minor`, `unique_amount_minor` (exact cents/paise for auto-match), `utr_or_ref`, `status` (`pending|verified|rejected|expired`), `expires_at`, `verified_at`
- `promo_codes`: `id`, `code` (unique), `discount_type` (`percent|flat`), `discount_value`, `country_code` (nullable), `plan_code` (nullable), `first_time_only`, `max_uses`, `used_count`, `per_user_limit`, `starts_at`, `ends_at`, `is_active`
- `campaigns`: `id`, `title`, `subtitle`, `banner_image_url`, `promo_code_id`, `country_code`, `starts_at`, `ends_at`, `priority`, `is_active` (festival banners—auto-shown/hidden without app updates)
- `vouchers`: `id`, `code_hash`, `plan_id`, `duration_days`, `redeemed_by_user_id`, `redeemed_at`, `expires_at`
- `titles`: `tmdb_id` (PK), `media_type` (`movie|tv`), `title`, `original_title`, `overview`, `release_date`, `poster_path`, `backdrop_path`, `vote_average`, `genres_json`, `languages_json`, `cast_json`, `trailer_youtube_key`, `similar_tmdb_ids_json`, `is_upcoming` (bool), `available_at`, `updated_at`
- `media_files`: `id`, `tmdb_id` (FK), `season_num`, `episode_num`, `source_type` (`telegram|local|s3`), `source_ref` (`file_id`), `file_unique_id` (UNIQUE), `file_name`, `file_size`, `mime_type`, `quality` (`480p|720p|1080p|2160p`), `audio_langs_json`, `codec`, `duration_sec`, `added_at`
- `media_fts` (FTS5 Virtual Table): Indexes `titles.title`, `titles.original_title`, `titles.cast_json`, `media_files.file_name` using `unicode61` tokenizer for <5 ms instant search.
- `watch_progress`: `user_id`, `tmdb_id`, `season_num`, `episode_num`, `position_ms`, `duration_ms`, `completed` (bool), `updated_at`
- `taste_profiles`: `user_id` (PK), `preferred_languages_json`, `genre_weights_json`, `seed_tmdb_ids_json`, `updated_at`
- `upcoming_reminders`: `user_id`, `tmdb_id`, `notified_at`
- `movie_requests`: `tmdb_id` (PK), `media_type`, `title`, `release_year`, `poster_path`, `vote_count`, `status` (`open|fulfilled|declined`), `fulfilled_at` + `request_votes` (`user_id`, `tmdb_id`)
- `offline_licenses`: `id`, `user_id`, `device_id`, `media_file_id`, `content_key_wrapped`, `expires_at`, `max_offline_hours`, `revoked_at`
- `app_releases`: `id`, `platform` (`android_mobile|android_tv|desktop`), `version_code`, `version_name`, `apk_url`, `sha256`, `min_supported_code`, `changelog`, `created_at`

---

## 3. Zero-Trust Security, Anti-Crack & Offline Protection

### A. Stopping Subscription Cracks (MovieBox Vulnerability Prevention)
- **No Client-Side Trust:** Unsubscribed users never receive `media_files` stream URLs or Telegram IDs—only `titles` metadata + `trailer_youtube_key`.
- **Short-Lived Signed Stream Tokens:** `POST /api/stream/authorize` verifies active subscription, `device_class` eligibility, `max_resolution`, and concurrent stream count (`max_screens`). Issues an HMAC-SHA256 token valid for 10 minutes, bound to `(user_id, device_id, media_file_id, max_res)`. Client silently refreshes every 7 minutes during playback.
- **Concurrent Stream Enforcement:** In-memory active stream registry keyed by `user_id` → `{device_id: last_byte_timestamp}`. Exceeding `max_screens` returns `409 STREAM_LIMIT_REACHED`.
- **App Integrity & Transport:** Android Play Integrity API verification at login & trial claim (blocks re-signed APKs, emulators, rooted/Frida environments) + TLS Certificate Pinning + R8/ProGuard obfuscation.
- **First-Time Free Trial Guard:** Server enforces `trial_used = false` across normalized email (`+alias`/dots stripped) AND Play Integrity device attestation hash.

### B. Enforcing "Phone-Only" Plan (Anti-Mirroring & Anti-Recording)
- **Screenshots & Screen Recording:** Apply `WindowManager.LayoutParams.FLAG_SECURE` on the Player Activity (blocks screenshots; recorders capture pure black) + detect active `MediaProjection`.
- **External Display & Casting Block:** When `plan.allow_external_display == false`:
  - Hide all Cast / DLNA / AirPlay UI controls.
  - Register `DisplayManager.DisplayListener` during playback. If any non-default display (`DISPLAY_FLAG_PRESENTATION`, `VirtualDisplay`, Miracast, Smart View, Chromecast screen mirror, USB-C HDMI, Scrcpy) connects, immediately stop ExoPlayer and show `"Upgrade to Pro/TV Plan to watch on external displays."`
  - Server rejects TV/PC logins (`403 PLAN_DEVICE_NOT_ALLOWED`).

### C. Clock-Tamper-Proof Encrypted Offline Downloads
- **AES-256 Encryption:** Downloads stored in private app storage encrypted via Media3 `AesCipherDataSource` with per-file key protected by Android Keystore.
- **Ed25519 Signed Offline License:** Server signs `{ media_file_id, user_id, device_id, expires_at: min(plan_expires_at, now + 7d), max_offline_hours: 48, issued_server_time }`. App verifies signature offline using bundled public key.
- **Monotonic Anti-Clock-Rollback Check:**
  - On every online sync, store `(last_server_time, last_elapsed_realtime)` + `high_water_wall_time` in `EncryptedSharedPreferences`.
  - Offline current time = `last_server_time + (SystemClock.elapsedRealtime() - last_elapsed_realtime)`.
  - Hard Lock Conditions: `trusted_now >= expires_at` OR `System.currentTimeMillis() < high_water_wall_time` (user rolled clock back) OR device rebooted while offline (`elapsedRealtime < last_elapsed_realtime`) OR offline duration > `max_offline_hours` → refuse decryption until online re-verification.

---

## 4. Payments, Country Pricing & Auto-Verification

### Configuration (Stored Strictly in Backend `.env` — Never Hardcoded in Repo/APK)

```env
CANADA_INTERAC_EMAIL=your-interac-email@example.com
INDIA_UPI_VPA=your-upi-id@bank
INDIA_UPI_PAYEE_NAME=KirxTV
IMAP_HOST=imap.gmail.com
IMAP_USER=your-interac-email@example.com
IMAP_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
```

### Checkout & Auto-Verification Flow
- **Country Detection:** GeoIP determines `CA` (CAD), `IN` (INR), or `DEFAULT` (USD). Server applies any valid `promo_code` and computes final amount server-side only.
- **Unique-Cent / Unique-Paise Allocation:** Pending orders (valid 30 min) receive a deterministic unused minor-unit offset (e.g., `$5.03 CAD` or `₹149.17 INR`) + Order Code `KX-4821`.
- **Canada (Interac e-Transfer — Autodeposit ON):**
  - Web/App payment screen displays tap-to-copy Email, Exact Amount (`$5.03`), and Memo (`KX-4821`).
  - Backend IMAP worker polls Gmail every 45s for `From: notify@payments.interac.ca` with verified `Authentication-Results: spf=pass dkim=pass`, parses amount + memo/sender, matches pending order → auto-activates subscription + sends FCM push.
- **India (Direct UPI):**
  - Payment screen displays Dynamic UPI QR Code prominently + `"Pay with UPI App"` intent button (`upi://pay?pa=...&am=149.17&cu=INR&tn=KX-4821`) + tap-to-copy UPI ID + optional 12-digit UTR input.
  - Backend IMAP worker watches SBI/bank credit alert emails matching exact paise (`₹149.17`) or submitted UTR → auto-activates subscription + sends FCM push.
- **Fallback & Vouchers:**
  - Any unmatched/delayed order with submitted UTR/receipt pings the Admin Telegram Bot with `[✅ Approve]` / `[❌ Reject]` inline buttons.
  - Redeem Keys (`/api/vouchers/redeem`) supported as a universal backup and gifting mechanism.

---

## 5. AMOLED Design System (Phone + TV + PC)

- **8-Point Spacing Grid:** All padding, gaps, radii, and touch targets snap to multiples of `8dp` (`4dp` half-step for tight chips/icons: `4 / 8 / 16 / 24 / 32 / 48dp`). Minimum touch target `48×48dp`.
- **Layered AMOLED Elevation Scale** (no muddy drop shadows; crisp `1dp` hairline borders `rgba(255,255,255,0.08)`):
  - **Layer 0 (Canvas):** `#000000` (pure OLED off-pixel black)
  - **Layer 1 (Cards / Rails):** `#0B0B0F`
  - **Layer 2 (Sheets / Modals / Player Controls):** `#14141B`
  - **Layer 3 (Inputs / Active Chips / TV Focus Surface):** `#1E1E28`
- **Brand Accent:** Crimson `#E50914` (or customizable electric accent) · **Success:** `#22C55E` · **Warning/Promo:** `#F59E0B`
- **Ambient Light Mode:** Extracts vibrant/dark-muted swatches from the active poster (Home/Details) or video frame (Player) via Android Palette API to render a soft 14–18% opacity radial ambient halo. Includes a Settings toggle for strict `#000000` Pure Black mode.
- **Visual Hierarchy & Modular Typography:**
  - **Display / Headings / Prices:** `Outfit` (SemiBold/Bold), `tabular-nums` for prices, ratings, and playback timers.
  - **Body / UI Metadata:** `Inter` (Regular/Medium).
  - **Scale:** Display `32sp` · H1 `24sp` · H2 `18sp` · Card Title `15sp` · Body `14sp` · Caption/Badge `12sp` · Micro `11sp`.
  - **Text Opacity Hierarchy:** Primary `100%` (`#FFFFFF`) · Secondary `68%` · Muted `42%`.

---

## 6. Core REST API Contract

| Group | Endpoints |
| :--- | :--- |
| **Auth** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/google`, `POST /api/auth/refresh`, `POST /api/auth/logout`, `GET /api/auth/devices`, `DELETE /api/auth/devices/{id}`, `POST /api/auth/tv-code` (v2) |
| **Config & Offers** | `GET /api/config` (active festival banners, country, feature flags, update check) |
| **Discovery & Taste** | `POST /api/onboarding/taste`, `GET /api/home` (hero, continue watching, for-you, trending, rails), `GET /api/search?q=&lang=&quality=`, `GET /api/titles/{tmdb_id}` (returns trailer always; file quality list only if subscribed) |
| **Coming Soon & Requests** | `GET /api/upcoming`, `POST /api/upcoming/{tmdb_id}/remind`, `GET /api/requests/tmdb-search?q=`, `POST /api/requests`, `GET /api/requests/mine` |
| **Playback & Sync** | `POST /api/stream/authorize`, `GET /api/stream/{signed_token}` (HTTP 206 Range), `POST /api/progress` |
| **Offline Downloads** | `POST /api/downloads/license`, `POST /api/downloads/sync-time` |
| **Billing & Promos** | `GET /api/plans`, `POST /api/trials/activate`, `POST /api/promos/validate`, `POST /api/orders`, `POST /api/orders/{code}/submit-ref`, `GET /api/orders/{code}/status`, `POST /api/vouchers/redeem` |
| **Admin** | `GET /api/admin/stats` (DB size vs 1 GB, active streams, revenue), `POST /api/admin/orders/{code}/approve`, `POST /api/admin/vouchers`, `CRUD /api/admin/promos`, `CRUD /api/admin/campaigns`, `POST /api/admin/index/trigger` |

---

## 7. Android App Screen Map & Player Spec

### Screens (Jetpack Compose)
- **Splash & Auth:** Minimal KirxTV AMOLED splash → Email/Google Login → 2-step Taste Onboarding (Languages + Genres + 3 favorite titles).
- **Home:** Active Festival Offer banner (dismissible) → Full-bleed Hero with Ambient Glow → Continue Watching → Because You Like [Genre/Title] → Recently Added → Language Rails.
- **Coming Soon:** Chronological launch calendar with poster cards, release countdowns, trailer preview, and `"Remind Me"` bell button.
- **Search + Request:** Instant FTS5 results + filter chips (`4K`, `1080p`, `Hindi`, `English`). If 0 results (or via footer CTA), seamless `"Not here? Request from TMDb"` tab with 1-tap upvote/request.
- **Title Detail:** Backdrop + Ambient Glow, rating/cast/runtime, Play Trailer (free for all), Watch Now (locked badge for free users → Plans sheet), Download (encrypted), Episode selector (for TV shows).
- **Native Player (Media3 / ExoPlayer + Jellyfin FFmpeg Extension):**
  - YouTube-style UX: double-tap ±10s, hold 2× speed, brightness/volume swipe, lock screen, PiP, Ambient Mode toggle.
  - Quality Gear: Multi-file quality switcher (`480p` / `720p` / `1080p` / `4K`) swapping signed stream URLs at exact `currentPosition`.
  - Audio & Subtitles: Embedded MKV tracks + external `.srt`/`.vtt` support.
  - Guards: `FLAG_SECURE`, `DisplayManager` external-display blocker, token auto-refresh, progress heartbeat every 15s.
- **Downloads:** Encrypted local library showing remaining offline expiry countdown per title; auto-locks on expiry/clock tamper.
- **Plans & Checkout:** Country-aware plans, Free Trial CTA (if eligible), Promo Code input, Direct Interac (CA) / Dynamic UPI QR (IN) / Redeem Key screen with live payment-status polling.

---

## 8. Milestone Execution Plan for Antigravity (AGY)

Build strictly one milestone at a time. Do not start the next milestone until the current **Done Criteria** pass.

### Milestone 1 — Backend Core & Streaming (`backend/`)
FastAPI scaffold, SQLite WAL + FTS5 + 1 GB `max_page_count` guard, migrated `ByteStreamer` (`multi_clients`), channel indexer + filename parser + TMDb metadata grouping, JWT Auth, and signed stream tokens (`/api/stream/{token}`).
- **Done when:** `docker compose up` boots cleanly, indexes a test channel, searches in `<10 ms` via `/api/search`, and streams a movie with instant seeking in VLC using a signed token (and returns `403` without a subscription).

### Milestone 2 — Billing, Auto-Verification & Notifications (`backend/`)
Country pricing (GeoLite2), Free Trials, Promo Codes + Festival Campaigns, Vouchers, Interac & UPI unique-cent/paise Order engine + IMAP email watcher, Admin Telegram Bot (Approve/Reject + request alerts + DB size alerts), Coming Soon sync, and Movie Request auto-fulfill + FCM push.
- **Done when:** Creating a CA/IN order generates unique cents/paise + UPI QR, sending a real test transfer auto-activates the subscription via IMAP within 60s, and invalid promo/expired trials are rejected.

### Milestone 3 — Android Core App & Player (`android/app-mobile`)
AMOLED 8pt + Ambient Light design tokens, Auth + Taste Onboarding, Home, Search + TMDb Request, Coming Soon, Title Detail (Trailers for free users), Media3 + FFmpeg Player with multi-file quality switching, `FLAG_SECURE`, and `DisplayManager` external-display blocking.
- **Done when:** APK compiles via `./gradlew assembleDebug`, plays movies smoothly on a real Android phone, blocks screenshots/mirroring on Mobile plan, and seamlessly swaps quality at the same timestamp.

### Milestone 4 — Encrypted Offline Downloads & Billing UI (`android/` + `web-portal/`)
Media3 AES-256 downloads + Ed25519 offline license + `elapsedRealtime` anti-clock-rollback lock, In-app Plans/Promo/Interac/UPI QR checkout, plus lightweight Web Admin Dashboard & clean APK Download Landing Page.
- **Done when:** Downloading a movie on an expiring plan locks automatically after expiry even in Airplane Mode with the phone clock rolled back.

### Milestone 5 — Production Deploy & Android TV (`android/app-tv`)
Deploy `backend/` behind Caddy HTTPS on VPS, configure automated SQLite `.backup` to homelab/NAS, add Android TV / Fire TV Compose TV UI + QR Code login + 5-digit Downloader APK release + in-app self-updater.

---

## Copy-Paste Kickoff Prompt for Antigravity (AGY — Milestone 1)

> "Read `docs/KIRXTV_MASTER_SPEC.md` completely. We are executing **Milestone 1 ONLY (`backend/`)**. Create the Python 3.12 FastAPI + Docker project with SQLite WAL/FTS5 (enforcing `max_page_count=230000`), abstract `MediaSource` + Telegram multi-client `ByteStreamer` (ported cleanly from my `Itsraj3600/URL` repo without MongoDB/umongo/OpenCV bloat), filename quality/language parser, TMDb grouping, JWT auth, and HMAC-SHA256 device-bound signed streaming endpoints. Do not build Android or billing yet. Write tests and verify with `docker compose up`."
