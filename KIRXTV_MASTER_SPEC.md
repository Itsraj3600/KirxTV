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
