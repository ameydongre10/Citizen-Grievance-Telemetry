# AGENTS.md

Operational rules for all engineers and AI agents working on this repository.

## Mandatory Rules

1. **Read core docs before any work.**
   Always read `AGENTS.md`, `docs/SPEC.md`, and `docs/DESIGN.md` before designing, editing, or reviewing code.

2. **Build only the current phase.**
   Do not implement future-phase features, speculative abstractions, or unrequested endpoints/UI. Complete only the active phase scope cleanly and thoroughly.

3. **Never invent APIs, packages, env variables, government endpoints, or ward data.**
   - Do not guess library APIs, configuration keys, municipal portal URLs, or Kanpur ward boundaries/names.
   - If unsure about a library or API, check the official documentation or the installed package source in `api/.venv` / `web/node_modules`.
   - If still unsure after checking, stop and ask the user.

4. **Pin the versions you actually install.**
   - In `api/requirements.txt`, pin exact installed versions (`package==x.y.z`).
   - In `web/package.json`, pin exact installed versions (no `^` or `~` ranges) matching `web/package-lock.json`.
   - In `docker-compose.yml`, pin explicit container image tags (never `:latest`).

5. **No secrets in code. No silent mock data.**
   - Never hardcode API keys, database passwords, JWT secrets, or tokens in source files or committed config. Use environment variables documented in `.env.example`.
   - Never silently inject fake/mock data into production paths or UI. Any sample or seed data must be explicitly labeled `SAMPLE` in code, filenames, and visible UI badges/headers.

6. **Stop and ask on spec ambiguity or contradiction.**
   - If `docs/SPEC.md`, `docs/DESIGN.md`, or a phase prompt is unclear, incomplete, or contradicts itself, stop and ask the user before assuming behavior.

7. **Verify before finishing.**
   Finish every task by running tests, lint, and build checks for all modified parts of the repo, then report:
   - What works (with exact commands and observed results)
   - What does not work or could not be verified (e.g., if a service or daemon is unavailable)
   - Any assumptions made

## Repository & Git Workflow

- **Repository**: `https://github.com/ameydongre10/Citizen-Grievance-Telemetry`
- After each phase passes its checks, commit and push to a branch named `phase-<number>` (e.g., `phase-8`).
- Never force-push (`git push --force` / `-f` is forbidden).
- Never commit `.env` or any secrets, credentials, or private keys.
- If you cannot push (e.g., missing credentials, network block, or permission error), say so explicitly and stop.

## Repository Layout

- `web/` — Next.js (App Router) + TypeScript + Tailwind CSS + Leaflet frontend
- `api/` — Python FastAPI + SQLAlchemy + Alembic + Pydantic backend (plus Playwright automation & Gemini API integration)
- `docs/` — Product specification (`SPEC.md`) and design system (`DESIGN.md`)
- `docker-compose.yml` — Local PostgreSQL + PostGIS database service
- `.env.example` — Template for required environment variables
- `README.md` — Setup and run instructions
