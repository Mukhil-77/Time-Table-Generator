# Deploying on Vercel (multi-service project)

`vercel.json` at the repository root declares **7 services in one Vercel project, one domain**:

| Service | Root | Framework | Public? | Calls (bindings) |
|---|---|---|---|---|
| `frontend` | `frontend` | Vite (React) | **yes** – `/(.*)` (everything not under `/api`) | – |
| `gateway` | `services/gateway` | FastAPI | **yes** – `/api/(.*)` | auth, academic, schedule, report, ai |
| `auth` | `services/auth` | FastAPI | internal | – |
| `academic` | `services/academic` | FastAPI | internal | auth (audit events) |
| `schedule` | `services/schedule` | FastAPI | internal | academic, auth |
| `report` | `services/report` | FastAPI | internal | academic, schedule |
| `ai` | `services/ai` | FastAPI | internal | – |

The browser only ever talks to `https://<your-domain>/api/...` (→ gateway, which checks the JWT, rate-limits and forwards to the internal services).
A binding injects the target's internal URL into the caller as `AUTH_URL`, `ACADEMIC_URL`, `SCHEDULE_URL`, `REPORT_URL`, `AI_URL` — exactly the variables
`tt_common.settings` already reads, so the same code runs locally (`scripts/run_all.py`), in Docker and on Vercel. **Do not set those variables yourself.**

## What was wrong before
* Vercel auto-detected `app` (repo root) and `common` (`libs/common`) as FastAPI apps. Neither is deployable; both were removed.
* The services' apps live in `services/<name>/<name>_service/main.py`, which is not a default location, so each service now has an explicit `entrypoint`
  (`auth_service.main:app`, …). That was the `FASTAPI_ENTRYPOINT_NOT_FOUND` error.
* Each service is built from its own folder and cannot import `../../libs/common`. The shared library is therefore **copied into every service folder**
  (`services/<name>/tt_common`, produced by `python scripts/sync_common.py`). `libs/common` stays the single source of truth;
  `tests/test_vendored_common.py` fails if a copy drifts. **After editing `libs/common`, run `python scripts/sync_common.py` and commit.**
* SQLite files do not persist on Vercel. All services now read `DATABASE_URL` / `POSTGRES_URL` (hosted Postgres) and `postgres://` URLs are normalised for psycopg 3.

## Deploy in 3 steps (everything else is automatic)
1. **Import the repository** in Vercel (or push to the connected GitHub repo). Vercel detects `vercel.json` and builds all 7 services.
2. **Connect a database**: Project → **Storage** → add **Neon Postgres** (Marketplace) and connect it to the project. It injects `DATABASE_URL` / `POSTGRES_URL`.
   Tables are created automatically on first start. *(Without a database the sign-in page shows "Database not connected" – serverless storage is ephemeral.)*
3. **Redeploy** and open the site → **Create account**. The first person to sign up creates their own private workspace and is its administrator.

That is all: no secrets to configure. JWT and service-to-service secrets are **derived automatically from your private `DATABASE_URL`**
(stable across instances and restarts). To use your own, set `JWT_SECRET` and/or `SERVICE_TOKEN` in Project → Settings → Environment Variables – explicit values always win.

Optional variables: `NVIDIA_API_KEY` (AI Assistant), `NVIDIA_MODEL`, `ADMIN_EMAIL` + `ADMIN_PASSWORD` (pre-seed a demo workspace; not needed because people can sign up).

## Accounts and data separation (multi-tenant)
* **Create account** makes a **new workspace** (one college) and its first administrator. **Sign in** is for people who already have an account;
  signing up with an e-mail that exists tells you to sign in instead.
* Every table has a `tenant_id`; every read, write, delete, cache entry, config, timetable, substitution, report, export and audit entry is scoped to the signed-in
  user's workspace (the workspace id is inside the signed JWT, so it cannot be changed from the browser).
* Codes are unique **per workspace** (two colleges can both have a "CSE" department or an "AK" teacher); ids that point into another workspace are rejected (422);
  other workspaces' records answer **404**, exactly as if they did not exist.
* Admins invite their own staff under **Users** (coordinator / faculty); those users only ever see their own workspace.
* A new workspace starts empty; the admin can press **Load sample college** on the dashboard to get 5 departments / 40 faculty / 90 subjects / 15 classes / 26 rooms.

## Optional: load the demo workspace from your computer
`vercel env pull .env`, then `python scripts/seed.py --force` (wipes and refills only the **demo workspace**, id 1 – other colleges' workspaces are never touched).
It also creates `admin@college.edu` with `ADMIN_PASSWORD` (default `admin123` – set your own first).

## Local test of the Vercel topology
`vercel dev` runs every service together and injects the bindings. The same layout also runs without Vercel: `python scripts/run_all.py`.

## Limits to know about
* **Function duration** – timetable generation can take 20–60 s for large colleges; `gateway` and `schedule` are set to `maxDuration: 300` (allowed by your plan's limit).
* **Cold starts** – the `schedule` service imports OR-Tools; the first request after idle time is slower.
* **Rate limiter and login throttle are per instance** (in memory). For strict limits across instances put Redis/Upstash behind them.
* Request/response bodies are limited to 4.5 MB (fine for this app).
* Audit events are written synchronously on Vercel (a frozen instance would lose background threads), adding ~50 ms to mutations.

## Troubleshooting
* `FASTAPI_ENTRYPOINT_NOT_FOUND` – the service's `entrypoint` in `vercel.json` is missing/misspelled. Fallback: add `[tool.vercel] entrypoint = "auth_service.main:app"` to a `pyproject.toml` in that service's folder.
* `ModuleNotFoundError: tt_common` – run `python scripts/sync_common.py` and commit `services/*/tt_common`.
* `503 … service unavailable` from the gateway – a binding is missing for that target (check `vercel.json` `bindings`).
* `RuntimeError: Production needs a hosted database …` – connect Neon Postgres (Storage tab), or set `JWT_SECRET` and `SERVICE_TOKEN` yourself.
* Upgrading from the earlier single-college version: its tables lack `tenant_id`. Use a fresh database (or delete local `data/`); there is no automatic migration.
