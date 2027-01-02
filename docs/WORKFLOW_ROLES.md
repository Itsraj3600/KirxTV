# KirxTV — Two-Machine Development & Deployment Workflow

This repository uses a strict two-machine split to keep development fast and production stable:

## 1. Kirat's PC — Dev Agent (Code / Build / Push)
- **Role:** All feature development, UI/UX work, bug fixes, unit tests (`pytest`), independent per-platform versioning (`versions.json`), and pushing to GitHub `main`.
- **Rules:**
  - **Never** commit real secrets, `.env` files, or `.jks` keystores.
  - **Never** run production Docker containers or host live services on this PC.
  - **Only** bump the version in `versions.json` for the specific platform modified (`android_mobile`, `android_tv`, or `desktop`).
  - Push all verified changes to `origin/main`; GitHub Actions automatically builds changed platform binaries (`APK` / `EXE`).

## 2. Homelab Server — Production Host (Auto-Pull / Host Only)
- **Role:** Runs the live Docker stack (`kirxtv-backend` + Caddy / Cloudflare Tunnel + nightly SQLite `.backup`) serving `https://tv.kirxt.xyz`.
- **Deployment:** Auto-pulls `origin/main` and redeploys within ~60 seconds of every push.
- **Secrets & Data:** Owns the live `backend/.env` and persistent `/data/kirxtv.db` + `/data/releases/` volumes.
