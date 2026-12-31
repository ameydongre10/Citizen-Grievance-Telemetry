# Civic Grievance Telemetry (Pilot: Kanpur)

A civic grievance reporting and municipal operations platform for Tier-2/3 Indian cities. Citizens report local issues via map pin, voice, or photo; duplicate complaints are clustered geospatially; SLA timers auto-escalate delays; and citizens verify fixes to prevent premature or fake closures.

---

## Website Preview

### Citizen Grievance Portal (`/`)
![Citizen Grievance Portal](docs/images/citizen-portal.png)

### Municipal GIS Command Centre (`/dashboard`)
![Municipal GIS Command Centre](docs/images/officer-dashboard.png)

---

## Workflow (How It Works)

```mermaid
flowchart LR
    A["1. Citizen Reports (/)"] --> B["2. PostGIS Clustering & Triage"]
    B --> C["3. SLA Tracking & Auto-Escalation"]
    C --> D["4. Officer Action (/dashboard & /gov-bridge)"]
    D --> E["5. Citizen Verification (/track/[token])"]
    E -->|Confirmed / 72h| F["Closed"]
    E -->|Rejected / Fake Closure| C
```

1. **Report (`/`):** Citizens drop a map pin (auto-detecting the Kanpur ward via PostGIS), pick a category (`garbage`, `water_sewage`, `pothole`, `streetlight`, `other`), describe the issue by text or bilingual voice (`EN`/`हिन्दी`), attach a photo, and verify via OTP to receive a tracking token.
2. **Cluster & Triage:** Same-category complaints within **150 m** merge into a single incident (5+ distinct citizens flag a **Red Hotspot**). Urgency (`Low` → `Critical`) is computed from category, **200 m** proximity to hospitals/schools, and hazards, with optional backend Gemini AI triage (which can raise, never lower, rule urgency).
3. **SLA & Auto-Escalation:** Category SLAs (`12h`–`72h`) run in UTC and display in IST (`Asia/Kolkata`): `< 75%` **Green**, `75–99%` **Amber**, and `>= 100%` **Red** (auto-escalated).
4. **Command Centre & Gov Bridge (`/dashboard`, `/gov-bridge`):** Ward-scoped officers triage pins on the GIS map, merge/split duplicates, resolve incidents with after-photos, and optionally hand off filings to the Government Bridge (Playwright demo simulator or manual-assisted payload).
5. **Citizen Verification (`/track/[token]`):** Resolving pauses the SLA clock for a **72h** verification window. Citizens confirm the fix (`VERIFIED_CLOSED`) or reject fake closures (`REOPENED`, resuming the SLA timer from creation and penalizing the ward's 30-day leaderboard score).

---

## Tech Stack & Routes

- **Frontend (`web/`):** Next.js (App Router), TypeScript, Tailwind CSS, Leaflet
- **Backend (`api/`):** FastAPI, SQLAlchemy, Alembic, Pydantic, Playwright, Google Gemini API
- **Database:** PostgreSQL + PostGIS

| Route | Audience | Purpose |
|---|---|---|
| `/` | Citizen | Bilingual 5-step grievance reporting flow |
| `/track/[token]` | Citizen | Live SLA countdown, timeline & fix verification |
| `/dashboard` | Officer / Admin | GIS map, deduplication, escalations & ward leaderboard |
| `/gov-bridge` | Officer / Admin | Government portal filing queue & manual handoff |
| `/mock-portal` | Demo | Simulated municipal portal for Playwright demo |

---

## Quick Start

### 1. Configure & Start Database
```powershell
git clone https://github.com/ameydongre10/Citizen-Grievance-Telemetry.git
cd Citizen-Grievance-Telemetry
Copy-Item .env.example .env
docker compose up -d
```

### 2. Run Backend (`api/`)
```powershell
cd api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\playwright install chromium
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.demo reset
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 3. Run Frontend (`web/`)
```powershell
cd web
npm install
npm run dev
```

Open `http://localhost:3000` for the Citizen Portal or `http://localhost:3000/dashboard` for the Municipal GIS Command Centre.

---

> **Built for the Hack With UP Hackathon.**
