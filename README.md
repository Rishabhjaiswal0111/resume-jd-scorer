# JD × Resume Scorer

Upload a Job Description PDF and a Resume PDF → get a **score (0–100)**, **pros**, **cons**, a **per-criterion breakdown**, and the **exact LLM cost of the run**.

Design rule: **the LLM grades criteria, deterministic code computes the score** (see `docs/adr/0001-llm-grades-code-scores.md`).
Full roadmap: [`docs/PLAN.md`](docs/PLAN.md). What was built, decided and why: [`docs/PROJECT_LOG.md`](docs/PROJECT_LOG.md).

---

## Stack

| Part | Tech |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic, structlog, uv |
| Database | PostgreSQL 16 (Docker) |
| File storage | Local disk in dev, MinIO/S3 later |
| Frontend | Vite, React 19, TypeScript, Tailwind v4 + shadcn/ui, TanStack Query, React Router |
| Tooling | ruff, mypy, pytest, ESLint, Prettier, Vitest, pre-commit, GitHub Actions |

## Quickstart

> **Windows users:** do the one-time setup in [`docs/SETUP_WINDOWS.md`](docs/SETUP_WINDOWS.md) first (WSL2 + Docker Desktop). Run every command below **inside Ubuntu (WSL)**, with the repo in `~/code/jd-scorer`, not on a Windows drive.

```bash
cp .env.example .env          # then fill in API keys when Phase 1 starts
make setup                    # installs backend (uv) + frontend (pnpm) deps + pre-commit
make up                       # starts Postgres in Docker (MinIO is opt-in, see docker-compose.yml)
make migrate                  # applies DB migrations
make dev-api                  # API on http://localhost:8000  (docs at /docs)
make dev-web                  # UI  on http://localhost:5173  (in a second terminal)
```

Open http://localhost:5173 — the header badge shows **API: ok** when the frontend can reach the backend.

## Using the app

```bash
make start   # Docker, Postgres, migrations, API and web; opens the browser
make demo    # demo account demo@jdscorer.app / demo1234 with jobs and ~40 resumes (reset=1 to rebuild)
```

**Windows demo app:** `make demo-app` (once) puts **JD Scorer Demo.exe** on the Desktop (and in the Start menu). Double-click it before a demo: it checks WSL, tools, Docker, Postgres, the database, API, web, the demo sign-ins (team, candidates, the admin console, institutes, students on their own plans) and waiting LLM prompts, starts what isn't running, opens the browser, and says what to do when a step fails (**Copy report** gives the full log). **Rebuild demo data** runs `make demo`, `make demo-candidates` and `make demo-plans`; **Accounts** lists every sign-in from `docs/demo-accounts.md`. Once ready, **Open as** opens any of the four demo logins (ops, demo team, college student, individual student) in a private window of your default browser (or a normal tab), already signed in, each on its own `*.localhost` address so they stay signed in side by side (`docs/demo-accounts.md`, Demo logins). `make demo-ready` runs the same checks in a terminal.

**Manual LLM mode, answered automatically:** with `LLM_DEFAULT_MODEL=manual/...`, `make start` and the demo app start `scripts/llm_answerer.py`. It answers each waiting prompt with headless Claude Code (`claude -p`, your Claude sign-in, no tools, the prompt's JSON schema enforced): about 10 s per prompt, up to 3 at once. `make answerer` shows its status and recent answers (`do=start|stop|run`); the model is `MANUAL_ANSWER_MODEL` (default `sonnet`).

Sign in (the sign-in page has a **Use the demo account** button outside production). Every demo sign-in (admin, 12 candidates by programme) and what each one shows: [docs/demo-accounts.md](docs/demo-accounts.md).

- **Jobs:** add a job description (PDF, or paste it from a job portal) and check the preview before adding it. Each job is a card that stays there. Inside a job, drop one or many resume PDFs: each becomes a candidate card that is scored in the background and ranked best first. Open a candidate for the scorecard next to the resume.
- **Interview prep:** each job gets a prep pack (company profile, recent news, role and skill videos). Approve it, then send a candidate a private prep link; what they open and watch shows on the job and the candidate.
- **Openings:** recent openings in India gathered from ~70 top companies' own careers sites (free, no keys), filtered by track (MBA / engineering), role, city, company and level, with posted and **apply by** dates. Add an opening by hand, **Publish** the ones candidates should see, and share one link: candidates read them there and apply on the company's page. Admins maintain the company list under **Companies**; recruiters see it read-only. Flow, screen by screen: [`docs/screenshots/openings/`](docs/screenshots/openings/README.md).
- **Search:** every resume you upload goes into your candidate database. Search it by keywords or any pasted text (even a whole JD), see which terms matched and where, select people and **Add to job**: they are scored against that job like an upload. From a job, **Find in database** opens search with that job's requirements ready.

Scoring runs in background workers inside the API process (Postgres is the queue), so uploads return at once and cards fill in. LLM cost is admin data: it is kept in the `llm_calls` ledger and shown by the CLI, not on the page. The pipeline is also available from the terminal: `make score jd=JD.pdf resume=RESUME.pdf`.

Which model does the grading is set by `LLM_DEFAULT_MODEL` in `.env`:

| Value | Needs | Cost |
|---|---|---|
| `anthropic/claude-haiku-5-5` (default) | `ANTHROPIC_API_KEY` from console.anthropic.com | ~$0.001-0.003 per resume |
| `openrouter/deepseek/deepseek-v4.1-flash` | `OPENROUTER_API_KEY` | below $0.001 per resume |
| `manual/claude-session` | nothing | $0: each prompt is saved to `backend/var/manual_llm/<hash>.request.md`; write the JSON answer to the matching `.response.json` and press **Retry** |

Run `make seed-prices` once per model so every call's cost can be computed.

Debugging data loading in the UI: `VITE_SHOW_QUERY_DEVTOOLS=true make dev-web` shows the TanStack Query devtools button (bottom-left). It is off by default and never part of production builds.

## Everyday commands

| Command | What it does |
|---|---|
| `make check` | lint + typecheck + tests for backend and frontend (what CI runs) |
| `make test` | all tests |
| `make lint` / `make format` | lint / auto-format everything |
| `make openings` | gather openings from every company's careers site now (also runs on its own every 12 h) |
| `make global-search` | Global search (job boards, docs/adr/0017): credits used this month, the searches and schedule (default: 4 graduate role titles every 72 h, at most 40 of 200 credits), and the latest calls with any error |
| `make openings-rederive` | re-work out cities / job type / role from stored data after editing `companies.toml` cities or `roles.toml` |
| `make opening id=<id or URL>` | everything stored about one opening (debugging) |
| `make admin email=…` / `make users` | make someone an admin / list accounts and roles |
| `make timings` | how long each stage takes, from stored data |
| `make revision m="add documents table"` | new Alembic migration (autogenerate) |
| `make gen-api` | regenerate frontend API types from the backend's OpenAPI schema |
| `make down` | stop Docker services (data kept in volumes) |
| `make nuke` | stop Docker services **and delete their data** |

## Repository layout

```
backend/   FastAPI app (app/), migrations (alembic/), tests (tests/)
frontend/  Vite React app (src/)
eval/      golden JD/resume pairs for scoring quality checks (Phase 4)
docs/      PLAN.md, ADRs, setup guide
```

## First-run checklist

- [ ] `make setup` succeeded → commit the generated `backend/uv.lock` and `frontend/pnpm-lock.yaml` (CI installs with frozen lockfiles)
- [ ] `make check` is green
- [ ] Push to GitHub and confirm the CI workflow passes

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for code conventions.
