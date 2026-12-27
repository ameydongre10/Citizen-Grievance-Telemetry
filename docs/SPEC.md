# Product Specification (`SPEC.md`)

## 1. Overview

A civic grievance platform for Tier-2/3 Indian cities (pilot city: **Kanpur**).
- Citizens report civic issues by text, voice, or photo.
- Duplicate reports in close proximity are clustered into a single incident.
- SLA timers track resolution deadlines and automatically escalate delays.
- Citizens verify fixes after resolution, exposing fake or premature closures.
- **No WhatsApp** integration.

## 2. Tech Stack (Fixed — Do Not Substitute)

- **Frontend (`web/`)**: Next.js (App Router), TypeScript, Tailwind CSS, Leaflet
- **Backend (`api/`)**: Python FastAPI, SQLAlchemy, Alembic, Pydantic
- **Database**: PostgreSQL + PostGIS (via `docker-compose.yml`)
- **AI**: Google Gemini API, called **only from the backend** (`api/`)
- **Automation**: Playwright (Python, in `api/`)

## 3. Routes

| Route | Audience | Purpose |
|---|---|---|
| `/` | Citizen | Grievance reporting page (and Phase 1 health indicator) |
| `/track/[token]` | Citizen | Track incident status, SLA, timeline, and verify fix |
| `/dashboard` | Officer | Officer login and command-centre grievance dashboard |
| `/gov-bridge` | Officer | Government portal filing bridge and automation queue |
| `/mock-portal` | Demo | Simulated municipal portal target for Playwright demo |

## 4. Categories & Configurable SLA Hours

| Category Key | Default SLA (hours) |
|---|---|
| `garbage` | 12 |
| `water_sewage` | 24 |
| `pothole` | 72 |
| `streetlight` | 48 |
| `other` | 72 |

SLA hours per category must be configurable (not hardcoded into irreversible migrations).

## 5. Status Models

### 5.1 Workflow Status
- `SUBMITTED`
- `ASSIGNED`
- `RESOLVED_PENDING_VERIFICATION`
- `VERIFIED_CLOSED`
- `UNVERIFIED_CLOSED`
- `REOPENED`
- `REJECTED` (requires a rejection reason)

### 5.2 Filing Status (Government Bridge)
Separate from Workflow Status and **never blocks the workflow**:
- `NOT_STARTED`
- `QUEUED`
- `FILED`
- `FAILED`
- `NEEDS_HUMAN`

## 6. Time & SLA Rules

- **Storage & Display**: Store all timestamps in **UTC**. Display all timestamps in **`Asia/Kolkata`** (IST).
- **SLA Percent**:
  $$\text{SLA\%} = \frac{\text{elapsed}}{\text{allowed}} \times 100$$
- **Thresholds**:
  - **Green**: `< 75%`
  - **Amber**: `75% <= SLA% < 100%`
  - **Red (auto-escalated)**: `>= 100%`
- **Clock Semantics**:
  - The SLA clock starts at incident creation (`created_at`).
  - It stops at resolve time (`resolved_at`) while status is `RESOLVED_PENDING_VERIFICATION` or closed (`VERIFIED_CLOSED`, `UNVERIFIED_CLOSED`).
  - On reopen (`REOPENED`), it counts continuously **from creation again**, including the time the incident appeared resolved.

## 7. Urgency Rules

Levels (ordered): `Low` < `Medium` < `High` < `Critical`.

1. **Base level by category**:
   - `water_sewage` → `High`
   - `pothole` → `Medium`
   - All other categories (`garbage`, `streetlight`, `other`) → `Low`
2. **Proximity boost**: Raise by 1 level if within **200 m** of a hospital or school.
3. **Hazard boost**: Raise by 1 level if a hazard is present (e.g., open manhole, live wire, sewage overflow).
4. **Cap**: Maximum level is `Critical`.
5. **AI constraint**: Gemini AI triage may **raise** urgency based on report content, but may **never lower** the rule-computed urgency.

## 8. Clustering & Impact

- **Clustering criteria** — A new report clusters into an existing incident when all hold:
  1. Same `category`.
  2. Within **150 m** of the incident's **first point** (the anchor coordinates never move).
  3. The incident is still open or reopened (not closed or rejected).
- **Impact score**:
  $$\text{Impact} = \min\left(100,\ \text{round}\left(20 \times \log_2(n + 1)\right)\right)$$
  where $n$ is the number of **distinct citizens** linked to the incident.
- **Hotspot**: Rendered as a **Red hotspot** when $n \ge 5$.

## 9. Ward Score (Last 30 Days)

Calculated per ward over a rolling **30-day** window:

$$\text{Ward Score} = \text{clamp}_{[0, 100]}\Big(0.30 \times \text{speed} + 0.35 \times \text{SLA compliance} + 0.35 \times \text{verification pass rate} - \min(30,\ 5 \times \text{fake closures})\Big)$$

Where:
- **Speed**: Average of $\max\left(0,\ 1 - \frac{\text{elapsed}}{2 \times \text{SLA}}\right) \times 100$ across resolved incidents.
- **SLA compliance**: $\frac{\text{resolved within SLA}}{\text{resolved} + \text{open breached}} \times 100$
- **Verification pass rate**: $\frac{\text{verified}}{\text{verified} + \text{reopened}} \times 100$
- **Fake closures**: Count of incidents where citizen verification exposed an invalid/fake closure.
- **Insufficient data rule**:
  - If there are **fewer than 5 items**, display `"Not enough data"`.
  - A missing factor (e.g., denominator is 0) is **never** treated as `0` or `100` (do not fabricate a score when a component cannot be computed).

## 10. Phase 1 Scope

Phase 1 delivers project foundation only:
- Monorepo structure (`web/`, `api/`, `docs/`), `docker-compose.yml`, `.env.example`, `README.md`, `AGENTS.md`, `docs/SPEC.md`, `docs/DESIGN.md`.
- PostgreSQL + PostGIS database via Docker Compose.
- `GET /health` endpoint in `api/` verifying database connectivity.
- Minimal `/` web page in `web/` displaying the live `/health` result using the Tailwind theme tokens defined in `docs/DESIGN.md`.
- **No feature endpoints, database domain tables, or product UI beyond `/health` in Phase 1.**
