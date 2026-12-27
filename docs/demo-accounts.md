# Demo accounts

Sign-ins for trying every role on a local copy. All data is synthetic (the `eval/stress` corpus and `@students.example.edu` addresses), so there are no real people. Checked against the dev database on 2026-11-30; the plans section on 2026-12-11.

## Open the app

```bash
make start            # Docker, Postgres, migrations, API and web
make demo-ready       # the same, plus checks the demo sign-ins and waiting LLM prompts
```

On Windows: double-click **JD Scorer Demo** (installed by `make demo-app`). Keep its window open, minimised, during the demo.

- **App:** http://localhost:5173
- **API docs:** http://localhost:8000/docs
- **Stop:** `make stop` (data is kept)

## Demo logins

One login per kind of user, each with its own email and password, so a demo never mixes them up. On Windows, **JD Scorer Demo** shows an **Open as** button for each once the demo is ready: it opens your default browser in a private window (InPrivate / Incognito; untick **Private window** for a normal tab), already signed in, on its own address (`ops.localhost`, `demo.localhost`, `college.localhost`, `student.localhost`), so all four stay signed in side by side in one browser. By hand: http://ops.localhost:5173/api/v1/auth/demo-login/ops (and `demo`, `college`, `student`). Not available in production.

| Login | Email | Password | What it shows |
|---|---|---|---|
| Ops (our team) | `ops@jdscorer.app` | `ops-demo-2026` | The admin console (Today, clients, plans, switches), the company list and syncs |
| Demo team (a placement cell) | `demo@jdscorer.app` | `demo1234` | Demo Institute's admin: Jobs, Openings, Search, Analytics, Programmes, prep, the Institute page |
| College student | `college@demo.jdscorer.app` | `college-demo-2026` | Riya Menon, Demo Institute, MBA 2027 · Marketing: Assistant Brand Manager (36) and Business Operations Analyst (22), prep, practice |
| Individual student | `student@demo.jdscorer.app` | `student-demo-2026` | Dev Malhotra, own Standard plan: 2 jobs (46, 45), tracker, Fixes (12) on Assistant Manager - Unit Supply Chain. **Find jobs:** Role / Level / City filters, **Best fit** (with missing skills), tick and **Add**; **My jobs:** Best match sort, Apply links, **CSV** |

The four come from `backend/app/services/demo_logins.py`; `make demo-plans` makes them and resets their passwords to these.

## Team

- **Ops only (the platform admin):** the admin console, gathering openings from careers sites, and changing the company list.
- **The demo team and recruiters:** Jobs, Openings (publish), Search, Analytics, Programmes, and prep controls.
- **A recruiter-only account:** `recruiter@jdscorer.app` exists, but its password isn't recorded anywhere. To set one (the CLI asks for the password), run in `backend/`:
  ```bash
  uv run python -m app.cli users add recruiter@jdscorer.app "Demo Recruiter"
  ```

## Candidates

All passwords are `demo1234`. Candidates start on **Jobs for you**.

| Email | Programme | What it shows |
|---|---|---|
| `siobhan.o.briain@students.example.edu` | MBA 2027 · Marketing | Strong fit (94) on Assistant Brand Manager; most prep activity; 2 resumes |
| `yuki.petrov@students.example.edu` | MBA 2027 · Strategy | 2 jobs: Strong fit (92) on Business Analyst (Consulting), whose prep awaits approval; prep used on the other |
| `elena.kowal@students.example.edu` | MBA 2027 · Operations | Strong fit (89) on Business Operations Analyst; prep opened |
| `ananya.brennan@students.example.edu` | MBA 2027 · Finance | 2 jobs; Strong fit (77) |
| `noah.sutherland@students.example.edu` | MBA 2027 · Marketing | Strong fit (94) but prep never opened; appears in **To do** |
| `tomas.thornton@students.example.edu` | MBA 2027 · Operations | Strong fit (93) but prep never opened; appears in **To do** |
| `mateo.varga@students.example.edu` | PGDM 2027 · Business Analytics | Possible fit (51); 2 jobs |
| `leah.kaur@students.example.edu` | PGDM 2027 · Marketing | Weak fit (44); reported a prep video |
| `priya.tanaka@students.example.edu` | MBA 2027 · Marketing | Weak fit (36); a little prep |
| `isla.mensah@students.example.edu` | PGDM 2027 · General Management | Weak fit (49); waiting on prep approval |
| `kofi.brennan@students.example.edu` | PGDM 2027 · Operations | Weak fit (33); prep not opened |
| `fatima.okoye@students.example.edu` | MBA 2027 · Product Management | No resume yet: shows the upload screen; appears in **To do** |

## Institutes, plans and the admin console

Made by `make demo-plans` (see "Rebuild the demo"; the Windows app's **Rebuild demo data** runs it too). These passwords are `demo1234` (the ops login is above). One email per row: the Windows app's Accounts window reads these tables.

| Role | Email | Password | What it shows |
|---|---|---|---|
| Institute admin, Hill College of Management | `head@hill.demo.jdscorer.app` | `demo1234` | Institute: a 30-day trial on day 22, 3 of 50 students, invite code, 30 checks per student (set by our team, shown read-only) |
| Institute admin, Coastal Business School | `head@coastal.demo.jdscorer.app` | `demo1234` | Institute: Intensive, 200 seats, no students yet |
| Student, Standard | `kavya@demo.jdscorer.app` | `demo1234` | My jobs with readiness and tracker; Fixes (12) on Assistant Manager - Unit Supply Chain; every company in Find jobs |
| Student, Free | `meera@demo.jdscorer.app` | `demo1234` | 10 companies followed, jobs a day later; 1 fix, the rest locked; 2 extra jobs for inviting Arjun |
| Student, Trial | `arjun@demo.jdscorer.app` | `demo1234` | The 7-day trial; joined with Meera's invite |
| Student, email not confirmed | `rohan@demo.jdscorer.app` | `demo1234` | The code screen (dev shows the code); Free until confirmed |
| Student of Hill College | `neha@hill.demo.jdscorer.app` | `demo1234` | Student in an institute: the jobs it publishes |
| Student of Hill College | `aditya@hill.demo.jdscorer.app` | `demo1234` | Student in an institute: the jobs it publishes |
| Student of Hill College | `farah@hill.demo.jdscorer.app` | `demo1234` | Student in an institute: the jobs it publishes |

`demo@jdscorer.app` is **Demo Institute**'s admin (Standard plan), not the platform admin. `make billing who=<email or institute>` explains any account's plan and usage.

## Test accounts

These are from earlier live checks and have no programme. Each uses the password `secret-123`.

| Email | State |
|---|---|
| `live-asha@students.example.com` | 2 jobs checked |
| `live-bilal@students.example.com` | 1 job (Not eligible) |
| `live-chen@students.example.com` | No resume |

## Where to look

| To see | Sign in as | Go to |
|---|---|---|
| The to-do list, programme comparison, drill-down | `demo@jdscorer.app` | Analytics → Programmes → click a programme |
| One job by programme | `demo@jdscorer.app` | Analytics → Jobs → Business Operations Analyst |
| Approving prep, hide/block, show nothing | `demo@jdscorer.app` | Jobs → Business Analyst (Consulting) → Interview prep |
| A candidate's match and prep | `siobhan.o.briain@…` | Assistant Brand Manager |
| Interview practice (gaps first) | `siobhan.o.briain@…` | Assistant Manager - Unit Supply Chain (Diageo, 50) → Practice: 2 of 15 practised, one drafted answer (from demo v3) |
| The questions candidates practise | `demo@jdscorer.app` | Jobs → Assistant Manager - Unit Supply Chain → Interview prep; Analytics → that job for "Practised 2 of 15" |
| Checking a job with another resume | `siobhan.o.briain@…` | a job → Use another resume |
| A first-time candidate | `fatima.okoye@…` | Jobs for you |
| Sign-up with a programme | (signed out) | http://localhost:5173/signup |
| The admin console | `ops@jdscorer.app` | Admin → Clients → Hill College of Management |
| Ops: look up an email, start or stop a trial | `ops@jdscorer.app` | Admin → Today → `meera@demo.jdscorer.app` |
| A trial offer for someone not signed up yet | `ops@jdscorer.app` | Admin → Today → `nisha@demo.jdscorer.app` (14 days; it starts if Nisha signs up) |
| An institute's own page | `head@hill.demo.jdscorer.app` | Institute |
| Resume fixes (all) | `kavya@demo.jdscorer.app` | Jobs → Assistant Manager - Unit Supply Chain → Fixes |
| Free: the feed a day later, the plan page | `meera@demo.jdscorer.app` | Jobs → Find jobs; Plan |
| Sign-up with an institute code | (signed out) | http://localhost:5173/signup?code=… (`make billing who="Hill College of Management"` shows the code) |

## Rebuild the demo

```bash
make demo              # the admin account and its jobs (reset=1 rebuilds from scratch)
make demo-candidates   # the 12 candidates, their programmes, matches and prep activity
make demo-plans        # institutes, students on their own plans, fixes, console history
```

- **Order:** run `make demo-candidates` after `make demo`, and `make demo-plans` after that (run it again once its jobs are scored, to ask for Kavya's fixes). Run it again once scoring and prep have finished to add the prep activity. It's safe to repeat.
- **Windows app:** **Rebuild demo data** in JD Scorer Demo runs all three in this order (`scripts/demo-ready.sh rebuild`). **Get demo ready** checks one sign-in of each kind: the team admin, five candidates, the platform admin, an institute admin, and a Standard and a Free student.
- **Manual mode:** the LLM runs in manual mode here. JD reads and match checks wait in `backend/var/manual_llm/` until answered. `make start` and the demo app start the automatic answerer (`make answerer`), which answers each one in about 10 s with Claude Code. `make pending` lists any still waiting.
- **Data changes:** scores and activity above change if the data is rebuilt or used.
