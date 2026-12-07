# Architecture

## Services
| Service | Port (local) | Owns (database) | Responsibilities |
|---|---|---|---|
| gateway | 8000 | – | single public entry; verifies JWT; rate limit (1200 req/min/IP, 20 logins/min); strips client-supplied service tokens; blocks internal endpoints; CSP and other security headers; serves `frontend/dist` with SPA fallback; `/api/health` aggregates all services |
| auth | 8101 | `auth` | users + roles, login (scrypt password hashes, HS256 JWT, 5 failures / 5 min throttle), change password, audit log |
| academic | 8102 | `academic` | departments, classes, subjects (JSON `faculty_ids`), faculty, rooms; referential integrity; `GET /snapshot` |
| schedule | 8103 | `schedule` | working-time config, timetable versions (draft / published, revision counter), CP-SAT generation, validation, cell edit, drag & drop move/swap, room assignment, substitutions |
| report | 8104 | `report` (reserved) | dashboard aggregation, workload, room utilisation, PDF + Excel export |
| ai | 8105 | `ai` (reserved) | turns a request into a short JSON action plan (NVIDIA NIM); the browser executes it through the normal APIs |

Browser → `/api/<service>/<path>` → gateway → `<service>/<path>`. Services never trust the gateway alone: each one validates the JWT itself.
Service-to-service calls forward the user's token (or use `X-Service-Token` for internal events such as audit).

## Multi-tenancy (workspaces)
Every college that signs up is a **tenant**. The tenant id travels in the signed JWT (`tid`) and every service filters on it: all tables carry `tenant_id`,
uniqueness is per tenant (`UNIQUE(tenant_id, code)` …), foreign keys are validated to belong to the same tenant, cross-tenant ids return 404/422,
the master-data cache in schedule-service is keyed by tenant, config is stored per tenant (`setting.key = config:<tenant>`), audit and users are per tenant.
Covered by `tests/test_tenancy.py` and `tests/e2e/signup_isolation.py`.

## Data model (key tables)
* academic: `department(id, code*, name, head)`, `room(id, name*, type, capacity, building)`, `classgroup(id, dept_id→, year, section, strength, room_id→, hall, mentor, semester_text; unique dept+year+section)`,
  `subject(id, code*, name, dept_id→, year, type T|L, category, hours, credits, joint, faculty_ids[])`, `faculty(id, abbr*, name, dept_id→, email, max_day, max_week, active)`
* auth: `tenant(id, name)`, `user(id, tenant_id→, name, email* (platform-wide), role, dept_id, faculty_id, active, password_hash)`, `auditlog(id, tenant_id, ts, user, service, action, entity, entity_id, detail)`
* schedule: `setting(key, value json)` (working-time config), `timetable(id, name, academic_year, term, status, rev, data json, stats json, config json snapshot)`,
  `substitution(id, date, class_id, period, subject_id, original_faculty_id, substitute_faculty_id, reason, status; unique date+class+period)`

Timetable cell: `{ "s": subject_id | "FREE", "f": [faculty ids], "r": room_id | null }`, stored per class as `[day][period]`. Ids – not names – are stored, so renaming never breaks a timetable.
Each timetable keeps the config it was generated with, so changing periods later never corrupts older versions.

## Timetable rules (enforced by the solver **and** re-checked by the server on every edit)
No faculty, class or room double-booking · exact weekly hours per subject · labs = two consecutive periods that never cross a break ·
per-faculty daily/weekly limits · one teacher (or one joint team) per subject per class · every period filled (unused ones become **Free Class**) ·
a published timetable is read-only · optimistic concurrency (`rev`) rejects stale edits with 409.
Independent classes (no shared faculty) are solved separately, so large colleges stay fast. Infeasible inputs return HTTP 422 with plain-English reasons.

## API reference (all under `/api/<service>`; JSON; `Authorization: Bearer <JWT>`)
Every CRUD collection supports `GET ?q=&sort=&order=&page=&size=&<filter>=`, `GET /{id}`, `POST`, `PATCH /{id}`, `DELETE /{id}`, `POST /bulk-delete {ids}`.

**auth**: `POST /signup` (creates a workspace + its admin), `POST /login`, `PATCH /tenant`, `GET /me`, `POST /change-password`, CRUD `/users` (admin), `GET /audit` (admin; `POST /audit` internal)
**academic**: CRUD `/departments`, `/classes`, `/subjects`, `/faculty`, `/rooms`, `GET /snapshot`, `POST /demo-data` (admin, empty workspace only)
**schedule**: `GET|PUT /config`; `GET|POST /timetables`, `GET|PATCH|DELETE /timetables/{id}`, `POST /timetables/generate` (`replace_id` = Auto Arrange),
`POST /timetables/{id}/(clone|validate|publish|unpublish|sync|assign-rooms)`, `PUT /timetables/{id}/cell`, `POST /timetables/{id}/move` (`dry_run`, `auto`); CRUD `/substitutions`
**report**: `GET /dashboard`, `/workload`, `/rooms`, `/export/{pdf|xlsx}?tid=&kind=class|faculty&ids=`
**ai**: `GET /status`, `POST /plan`
Interactive docs: each service exposes `/docs` on its own port; the gateway's is at `/api/docs`.

## Security
scrypt password hashing · JWT with expiry · RBAC on every route · login throttling + gateway rate limits · strict CSP, `X-Frame-Options: DENY`, `nosniff` ·
client-supplied service tokens stripped · internal endpoints unreachable from outside · production mode refuses default secrets / admin password ·
parameterised queries through SQLModel/SQLAlchemy · uploaded nothing, executes no user code · audit trail of every mutation.
The NVIDIA key lives only in `.env` (never in code or the browser).

## Operations
`/health` (liveness) and `/ready` (DB check) on every service · JSON logs with `x-request-id` correlation · one DB per service ·
stateless services (scale horizontally behind the gateway; SQLite is for local use, use PostgreSQL in production) · `docker-compose.yml` included.

## Known limitations / next steps
* Tables are created at start-up (`create_all`); adopt Alembic migrations before evolving schemas in production.
* Deleting a faculty member / subject that is referenced inside old timetables is blocked for faculty (eligible teacher) but old timetable JSON keeps stale ids for subjects – re-generate or sync.
* Rooms are allocated greedily after solving (the solver does not yet model room capacity); the UI reports periods without a free room.
* Single-instance in-memory rate limiter / login throttle (use Redis for multiple gateway replicas).
* Docker files were written but not executed in the authoring environment; everything else is covered by the automated tests.
