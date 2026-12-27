# Civic Grievance Platform (Pilot: Kanpur)

Web platform for citizen grievance reporting, geospatial clustering, SLA tracking & auto-escalation, municipal GIS command-centre triage, government portal handoff, and citizen-led verification for Tier-2/3 Indian cities (pilot: **Kanpur**).

Read [AGENTS.md](AGENTS.md), [docs/SPEC.md](docs/SPEC.md), and [docs/DESIGN.md](docs/DESIGN.md) before making any changes.

---

## Prerequisites

- **Docker & Docker Compose** (for PostgreSQL 16 + PostGIS 3.4)
- **Python 3.11+**
- **Node.js 20+** and **npm**
- Playwright Chromium browser binaries (installed via `playwright install chromium` inside `api/.venv` for government-bridge demo and E2E tests)

---

## 1. Fresh Clone Setup & Local Run

### Step 1: Clone & Configure Environment

```powershell
git clone https://github.com/ameydongre10/Citizen-Grievance-Telemetry.git
cd Citizen-Grievance-Telemetry
Copy-Item .env.example .env
```

Inspect `.env` and customize values if needed (`POSTGRES_PORT`, `JWT_SECRET`, `GEMINI_API_KEY`, and `SEED_*_PASSWORD`).
If Next.js runs against an API on a non-default origin, create `web/.env.local` with `NEXT_PUBLIC_API_URL=http://localhost:8000` and `NEXT_PUBLIC_DEMO_MODE=true`.

### Step 2: Start PostgreSQL + PostGIS

```powershell
docker compose up -d
docker compose ps
```

### Step 3: Set Up Backend (`api/`), Migrate & Seed SAMPLE Data

```powershell
cd api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\playwright install chromium
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.demo reset
```

- `python -m app.demo reset` wipes any old local transactions and seeds the 4 `SAMPLE` Kanpur ward polygons, `SAMPLE` POIs, 1 `SAMPLE` admin, and 2 `SAMPLE` officers (it is blocked in production and when `DEMO_MODE=false`).
- Start the FastAPI server:

```powershell
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Verify health & OpenAPI docs:
- `http://localhost:8000/health`
- `http://localhost:8000/docs`

### Step 4: Set Up & Run Frontend (`web/`)

In a second terminal from the repository root:

```powershell
cd web
npm install
npm run build
npm run start -- -p 3000
```

*(For hot-reload development, use `npm run dev` instead of `npm run build` + `npm run start`.)*

### Step 5: Main Routes

| Route | Audience | Purpose |
|---|---|---|
| `/` | Citizen | 5-step bilingual (`en`/`hi`) grievance reporting flow + footer health indicator |
| `/track/[token]` | Citizen | Live incident tracking (`Asia/Kolkata`), SLA countdown, and fix verification/reopen |
| `/dashboard` | Officer / Admin | Municipal GIS Command Centre (Map, Deduplication, Escalation Queue, Ward Leaderboard) |
| `/gov-bridge` | Officer / Admin | Government portal filing queue, Playwright automation monitor & manual handoff |
| `/mock-portal` | Demo only | Fictional Demo Grievance Portal (`DEMO-` references; disabled when `DEMO_MODE=false`) |
| `/styleguide` | Engineering | Design system tokens and UI component states |

---

## 2. Scheduled Workers & Demo Controls

- **SLA Escalation & 72h Auto-Close Sweep** (safe to run repeatedly via cron/Task Scheduler):
  ```powershell
  cd api
  .\.venv\Scripts\python -m app.services.escalation
  ```
- **Government Bridge Worker** (picks due `QUEUED`/`FAILED` jobs with `FOR UPDATE SKIP LOCKED`):
  ```powershell
  cd api
  .\.venv\Scripts\python -m app.services.bridge_worker
  ```
- **Demo-Only Clock Control & SAMPLE Reset** (blocked in `ENVIRONMENT=production` and when `DEMO_MODE=false`):
  ```powershell
  cd api
  .\.venv\Scripts\python -m app.demo advance-clock --hours 25
  .\.venv\Scripts\python -m app.demo reset
  ```
  Signed-in staff on `/dashboard` also see a clearly labeled `DEMO CLOCK` bar (`+25h`, `+73h`, `Reset SAMPLE`) strictly when `NEXT_PUBLIC_DEMO_MODE=true`.

---

## 3. Replacing SAMPLE Wards with Municipal GeoJSON

Replace synthetic `SAMPLE-*` boundaries with real GeoJSON `FeatureCollection` ward boundaries before production:

```powershell
cd api
.\.venv\Scripts\python -m app.services.wards path\to\wards.geojson
```

---

## 4. Verification Commands

Run backend lint & full test suite (includes Phase 8 security, failure, and 15-citizen Playwright E2E tests when PostGIS and built `web/` exist):

```powershell
cd api
.\.venv\Scripts\ruff check .
.\.venv\Scripts\pytest -v
```

Run frontend lint & production build:

```powershell
cd web
npm run lint
npm run build
```

---

## 5. Production Deployment Checklist

1. Set `ENVIRONMENT=production` and `DEMO_MODE=false` (API refuses startup if `DEMO_MODE=true` in production; `DEMO_OTP_CODE`, `/mock-portal-api`, and `/demo/*` are disabled).
2. Set a strong `JWT_SECRET` (minimum 32 random characters). Startup fails if missing or shorter than 32 characters.
3. Set explicit HTTPS origins in `CORS_ORIGINS` (e.g., `https://grievance.example.gov.in`). Wildcard `*` is rejected in production.
4. Set `NEXT_PUBLIC_API_URL` at frontend build time and `NEXT_PUBLIC_DEMO_MODE=false`.
5. Store uploads on persistent volume (`UPLOAD_DIR`) behind a reverse proxy (HTTPS/TLS) enforcing request size limits and forwarding `X-Forwarded-For`.
6. Import real city ward GeoJSON boundaries (`python -m app.services.wards`) and provision real officer accounts instead of `SAMPLE` seed fixtures (`app.seed` and `app.demo` refuse `ENVIRONMENT=production`).
7. Schedule `python -m app.services.escalation` every 5–15 minutes to auto-escalate SLA breaches and auto-close 72h pending verifications.

---

## 6. Known Limitations

- **Demo Portal Only**: `/mock-portal` and `MockPortalAdapter` target only this repository's local simulator (`DEMO-` references). Real municipal portals use `ManualAssistedAdapter` (`NEEDS_HUMAN` state with copy-ready payload and manual reference entry) — automated scraping or CAPTCHA/OTP bypassing of external government websites is strictly unsupported.
- **Sample Ward Boundaries & Accounts**: The included Kanpur wards, schools/hospitals (`SAMPLE-*`), and default staff accounts are synthetic placeholders for local development and testing only.
- **Mock OTP Delivery**: No real SMS gateway is wired. Demo OTP code (`000000`) works only when `DEMO_MODE=true` outside production; real deployments must integrate an SMS provider into `create_otp_challenge`.
- **Browser-Dependent Voice Input**: Citizen voice-to-text (`hi-IN` Devanagari / `en-IN`) uses the Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`). Browsers without support (e.g., Firefox or restricted WebViews) hide the microphone button, display a clear fallback message, and allow normal keyboard typing.
- **In-Memory Rate Limiter**: `SlidingWindowRateLimiter` stores IP/phone request windows per API worker process; multi-replica production deployments should move rate limiting to Redis or an ingress gateway.
- **Gemini Key Optional at Dev Time**: If `GEMINI_API_KEY` is blank or Gemini fails/times out, reports fall back cleanly to keyword hazard rules + user-selected category (`ai_used=false`).
