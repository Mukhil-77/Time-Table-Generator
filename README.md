# Timetable & Substitution Management Platform

A production-style, microservice version of the college timetable system: clash-free timetables from a CP-SAT solver,
a drag-and-drop **Timetable Builder**, substitutions, rooms, reports, PDF/Excel export in the college format,
role-based access, an audit log and an AI assistant — with **full CRUD for every entity**.

```
 Browser (React + TypeScript SPA)
        │  https / JSON
 ┌──────▼───────┐   JWT check · rate limit · security headers · serves the SPA
 │   gateway    │
 └─┬──┬──┬──┬──┬┘
   │  │  │  │  └────────► ai-service        request → short action plan (NVIDIA NIM)
   │  │  │  └───────────► report-service    dashboard analytics · workload · PDF / Excel
   │  │  └──────────────► schedule-service  config · timetable versions · CP-SAT · validation · drag & drop · rooms · substitutions
   │  └─────────────────► academic-service  departments · classes · subjects · faculty · rooms
   └────────────────────► auth-service      users · login (JWT) · roles · audit log
 each service owns its own database (SQLite locally, PostgreSQL in docker-compose)
```

## Quick start (Windows)
1. Install **Python 3.10+** (tick "Add python.exe to PATH").
2. **setup.bat** – creates a virtual environment, installs packages, generates strong secrets in `.env`, and asks for your
   **NVIDIA API key** (press Enter to skip; add `NVIDIA_API_KEY=` to `.env` later). `frontend/dist` is pre-built; Node is only needed to rebuild it.
3. **seed.bat** *(optional)* – sample college: 5 departments, 40 faculty, 90 subjects, 15 classes, 26 rooms and a published timetable.
   Without it the application starts **empty**. `seed.bat --clear` empties it again; `--no-generate` skips the solver.
4. **run.bat** – starts all five services and the gateway, opens http://localhost:8000.
5. **test.bat** – runs the automated tests.

Open the site and choose **Create account** (your own private workspace) or **Sign in**. Everyone who signs up gets separate data – colleges never see each other.
After `seed.bat` a demo workspace also exists: `admin@college.edu / admin123`, `coordinator@college.edu / coord1234`, `jt@college.edu / faculty1234` (change or delete these on a real deployment).
A brand-new workspace can load a sample college with one click on the dashboard.

## Vercel (one project, 7 services, one domain)
See **docs/VERCEL.md** (`vercel.json`, bindings, env vars, seeding the hosted database).

## Docker (PostgreSQL, one container per service)
```
cp .env.example .env      # set JWT_SECRET, SERVICE_TOKEN, ADMIN_PASSWORD, POSTGRES_PASSWORD, NVIDIA_API_KEY
docker compose up --build
```
With `APP_ENV=production` every service refuses to start on development secrets or the default admin password.

## Repository layout
```
libs/common/tt_common/     shared: settings, db, JWT + roles, generic CRUD router, audit + service clients, layout helpers
services/gateway/          API gateway + static hosting of the SPA
services/auth/             users, login, change-password, audit log
services/academic/         departments, classes, subjects, faculty, rooms (+ /snapshot)
services/schedule/         config, timetables, solver, ops (validation, move/swap, rooms), substitutions
services/report/           dashboard, workload, rooms, PDF/Excel export
services/ai/               natural-language request → action plan
frontend/                  React 18 + TypeScript + Vite   (src/pages, src/components, src/store, src/api)
scripts/                   run_all.py (launcher), seed.py, setup_env.py
tests/                     pytest (per service + cross-service + gateway) and tests/e2e/ui_smoke.py (Playwright)
docs/ARCHITECTURE.md       design, API reference, security, operations
```
See **docs/ARCHITECTURE.md** for the API reference and design decisions.

## Feature map (screens modelled on the reference dashboards)
| Screen | What you can do |
|---|---|
| Dashboard | counts, workload donut, room utilisation, busiest faculty, today's substitutions, conflict checklist, recent activity |
| Timetable Builder | versions, class / faculty views, filters, highlight faculty, **drag & drop** move/swap, unscheduled-lessons tray, room view, Check Conflicts, Auto Arrange, publish / unpublish, clone, rename, delete |
| Departments, Classes, Subjects, Faculty, Rooms | search, sort, filter, pagination, create / edit / delete, bulk select + bulk delete, department-grouped tick lists with Select all |
| Periods & Breaks | start time, periods, per-period lengths, working days, breaks as "after period N + minutes", **automatic closing time**, Free Class fill |
| Workload / Reports | faculty load, room utilisation, PDF (college format) and Excel exports |
| Substitutions | CRUD with availability validation against the published timetable |
| Users / Audit Log | admin only |
| AI Assistant | Auto / Ask-on-conflict / Review-every-step modes; only timetable requests; compact prompts |

## Roles
Each workspace has its own users: `admin` everything · `coordinator` manage data, timetables, substitutions, AI · `faculty` read-only, sees own timetable.
