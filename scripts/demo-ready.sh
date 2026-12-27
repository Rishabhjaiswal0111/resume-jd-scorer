#!/usr/bin/env bash
# Get the app ready for a demo, checking (and fixing where it can) each step in order.
# Used by the Windows "JD Scorer Demo" app (windows/DemoLauncher.cs); also fine by hand.
#
#   scripts/demo-ready.sh            check + start everything, verify demo sign-ins
#   scripts/demo-ready.sh stop       stop API, web and Postgres (data is kept)
#   scripts/demo-ready.sh rebuild    rebuild demo data (make demo, demo-candidates, demo-plans)
#
# Besides normal output it prints machine-readable lines for the Windows app:
#   @@step|<id>|<run|ok|warn|fail>|<message>
#   @@hint|<what to do>
#   @@info|<one line to show under the result>
#   @@login|<key>|<label>|<email>|<password>|<url that signs in and opens the app>
#   @@done|<ok|warn|fail>
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)

API=http://localhost:8000
WEB=http://localhost:5173
RUN=var/run
LOGS=var/logs
mkdir -p "$RUN" "$LOGS"
if [ -z "${DEMO_READY_INNER:-}" ]; then # keep a copy of everything in var/logs/demo-ready.log
  DEMO_READY_INNER=1 bash "$0" "$@" 2>&1 | tee "$LOGS/demo-ready.log"
  exit "${PIPESTATUS[0]}"
fi

# Non-interactive WSL shells (wsl.exe -- bash script) don't read .bashrc: add uv and nvm.
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
export NVM_DIR="$HOME/.nvm"
# shellcheck disable=SC1091
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" >/dev/null 2>&1
export COREPACK_ENABLE_DOWNLOAD_PROMPT=0

WARNED=0
T0=0
step() { T0=$SECONDS; echo "@@step|$1|run|$2"; }
ok() { echo "@@step|$1|ok|$2 ($((SECONDS - T0))s)"; }
warn() { WARNED=1; echo "@@step|$1|warn|$2"; [ -n "${3:-}" ] && echo "@@hint|$3"; }
fail() { # id, message, hint, [log file to show]
  echo "@@step|$1|fail|$2"
  echo "@@hint|$3"
  if [ -n "${4:-}" ] && [ -f "$4" ]; then
    echo "---- last lines of $4 ----"
    tail -n 25 "$4"
    echo "---------------------------"
  fi
  echo "@@done|fail"
  exit 1
}

api_ready() { curl -sf -m 3 "$API/api/v1/readyz" >/dev/null 2>&1; }
web_ready() { curl -sf -m 3 -o /dev/null "$WEB" 2>/dev/null; }
port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
start_bg() { # name, log, command...  (own process group, so stop kills reloaders too)
  local name=$1 log=$2; shift 2
  setsid nohup "$@" >"$log" 2>&1 &
  echo $! >"$RUN/$name.pid"
}
wait_for() { # check function, seconds
  for _ in $(seq 1 "$2"); do $1 && return 0; sleep 1; done
  return 1
}

# ---------------------------------------------------------------- stop
if [ "${1:-}" = "stop" ]; then
  step stop "Stopping API, web and Postgres"
  scripts/stop.sh
  ok stop "Stopped (data is kept)"
  echo "@@done|ok"
  exit 0
fi

# ---------------------------------------------------------------- rebuild
if [ "${1:-}" = "rebuild" ]; then
  step rebuild "Rebuilding demo data"
  api_ready || fail rebuild "The API isn't running" "Click 'Get demo ready' first, then rebuild."
  make demo || fail rebuild "make demo failed" "Read the log above; copy the report and paste it to Claude."
  make demo-candidates || fail rebuild "make demo-candidates failed" \
    "Read the log above; copy the report and paste it to Claude."
  make demo-plans || fail rebuild "make demo-plans failed" \
    "Read the log above; copy the report and paste it to Claude."
  ok rebuild "Demo data rebuilt"
  N=$(scripts/pending.sh --count)
  if [ "$N" -gt 0 ]; then
    warn rebuild "$N LLM prompt(s) now waiting (manual mode)" \
      "Ask Claude Code to answer the pending prompts, then run 'Rebuild demo data' again to add prep activity."
  fi
  [ "$WARNED" = 1 ] && echo "@@done|warn" || echo "@@done|ok"
  exit 0
fi

# ---------------------------------------------------------------- ready
echo "Project: $ROOT"

step tools "Checking tools (uv, Node, pnpm, Docker, make)"
missing=()
for t in uv node pnpm docker make curl; do command -v "$t" >/dev/null 2>&1 || missing+=("$t"); done
[ ${#missing[@]} -eq 0 ] || fail tools "Missing: ${missing[*]}" \
  "Run the one-time setup in Ubuntu: bash scripts/setup-wsl.sh (see README)."
ok tools "uv, node $(node -v), pnpm $(pnpm -v), docker, make found"

step deps "Checking settings and dependencies"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi
uv --directory backend sync -q >"$LOGS/deps.log" 2>&1 \
  || fail deps "Python dependencies failed to install" "Check your internet connection and retry." "$LOGS/deps.log"
pnpm --dir frontend install --prefer-offline >>"$LOGS/deps.log" 2>&1 \
  || fail deps "Frontend dependencies failed to install" "Check your internet connection and retry." "$LOGS/deps.log"
ok deps ".env present, Python and frontend packages installed"

step docker "Checking Docker"
if ! docker info >/dev/null 2>&1; then
  DESKTOP="/mnt/c/Program Files/Docker/Docker/Docker Desktop.exe"
  if [ -x "$DESKTOP" ]; then
    echo "Docker is not running; starting Docker Desktop (can take a minute)..."
    # Detach fully: the launcher must not hold our output pipe open, or this script never ends.
    (cd /mnt/c && setsid "$DESKTOP" </dev/null >/dev/null 2>&1 &) </dev/null >/dev/null 2>&1
  fi
  wait_for "docker info" 150 >/dev/null 2>&1 \
    || fail docker "Docker did not start" \
      "Open Docker Desktop and wait for 'Engine running'. If it is running, enable Settings > Resources > WSL integration > Ubuntu-24.04, then retry."
fi
ok docker "Docker is running"

step postgres "Starting Postgres"
docker compose --env-file .env up -d --wait postgres >"$LOGS/postgres.log" 2>&1 \
  || fail postgres "Postgres failed to start" \
    "Port 5432 may be used by another Postgres, or Docker is unhealthy. Restart Docker Desktop and retry." \
    "$LOGS/postgres.log"
ok postgres "Postgres is healthy"

step migrate "Updating the database"
uv --directory backend run alembic upgrade head >"$LOGS/migrate.log" 2>&1 \
  || fail migrate "Database migration failed" "Copy the report and paste it to Claude." "$LOGS/migrate.log"
ok migrate "Database is up to date ($(uv --directory backend run alembic current 2>/dev/null | awk 'NF{print $1; exit}'))"

# Openings stored before a derived field existed (e.g. skills, for "Best fit") get it now.
step derive "Checking openings' skills"
UNDERIVED=$(docker compose --env-file .env exec -T postgres psql -U "${POSTGRES_USER:-jdscorer}" \
  -d "${POSTGRES_DB:-jdscorer}" -tAc "select count(*) from openings where skills is null" 2>/dev/null || echo 0)
if [ "${UNDERIVED:-0}" -gt 0 ]; then
  make openings-rederive >"$LOGS/rederive.log" 2>&1 \
    || fail derive "Working out openings' skills failed" "Copy the report and paste it to Claude." "$LOGS/rederive.log"
  ok derive "Skills worked out for $UNDERIVED openings"
else
  ok derive "Every opening has its skills"
fi

step api "Starting the API"
if api_ready; then
  ok api "API already running at $API"
else
  port_busy 8000 && fail api "Port 8000 is taken by something that isn't the API" \
    "Click Stop, then retry. If it persists, find it in Ubuntu with: ss -ltnp | grep 8000"
  start_bg api "$LOGS/api.log" uv --directory backend run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
  wait_for api_ready 90 || fail api "API did not start within 90s" \
    "Read the API log below; copy the report and paste it to Claude." "$LOGS/api.log"
  ok api "API running at $API"
fi

step web "Starting the web app"
if web_ready; then
  ok web "Web already running at $WEB"
else
  port_busy 5173 && fail web "Port 5173 is taken by something that isn't the web app" \
    "Click Stop, then retry. If it persists, find it in Ubuntu with: ss -ltnp | grep 5173"
  start_bg web "$LOGS/web.log" pnpm --dir frontend dev
  wait_for web_ready 90 || fail web "Web app did not start within 90s" \
    "Read the web log below; copy the report and paste it to Claude." "$LOGS/web.log"
  ok web "Web running at $WEB"
fi

step accounts "Checking demo sign-ins"
JAR=$(mktemp)
sign_in() { # email password -> 0 if they sign in
  local code
  code=$(curl -s -m 10 -c "$JAR" -o /dev/null -w '%{http_code}' -H 'content-type: application/json' \
    -d "{\"email\":\"$1\",\"password\":\"$2\"}" "$API/api/v1/auth/login")
  curl -s -m 5 -b "$JAR" -o /dev/null -X POST "$API/api/v1/auth/logout" || true
  [ "$code" = 200 ]
}
# The four demo logins (ops, demo team, college student, individual student), each with its
# own password: from the API (backend/app/services/demo_logins.py), the one source.
LOGINS=$(curl -s -m 10 "$API/api/v1/auth/demo-logins" | python3 -c '
import json, sys
for d in json.load(sys.stdin):
    print("|".join([d["key"], d["label"], d["email"], d["password"], "1" if d["ready"] else "0"]))
' 2>/dev/null)
[ -n "$LOGINS" ] || { rm -f "$JAR"; fail accounts "The API didn't list the demo logins" \
  "Copy the report and paste it to Claude." "$LOGS/api.log"; }
bad=()
WEB_HOST=${WEB#http://}
while IFS='|' read -r key label email password ready; do
  if [ "$ready" = 1 ] && sign_in "$email" "$password"; then
    # For the demo app: each login opens on its own host, so all stay signed in at once.
    echo "@@login|$key|$label|$email|$password|http://$key.$WEB_HOST/api/v1/auth/demo-login/$key"
    echo "  $label: $email / $password"
  else
    bad+=("$label ($email)")
  fi
done <<<"$LOGINS"
# The rest of the demo data: a few candidates and one of each kind from make demo-plans.
for e in siobhan.o.briain yuki.petrov elena.kowal noah.sutherland fatima.okoye; do
  sign_in "$e@students.example.edu" demo1234 || bad+=("$e")
done
for e in head@hill.demo.jdscorer.app kavya@demo.jdscorer.app meera@demo.jdscorer.app; do
  sign_in "$e" demo1234 || bad+=("$e")
done
rm -f "$JAR"
if [ ${#bad[@]} -gt 0 ]; then
  warn accounts "Demo account(s) missing or with another password: ${bad[*]}" \
    "Click 'Rebuild demo data' to make every demo account."
else
  ok accounts "The 4 demo logins and the demo data's accounts sign in"
fi

step llm "Checking the LLM"
MODEL=$(grep -E '^LLM_DEFAULT_MODEL=' .env | cut -d= -f2 | awk '{print $1}')
MODEL=${MODEL:-anthropic/claude-haiku-5-5}
ANSWER_MODEL=$(grep -E '^MANUAL_ANSWER_MODEL=' .env | cut -d= -f2 | awk '{print $1}')
if [[ "$MODEL" == manual/* ]]; then
  # Manual mode: answer prompts automatically with Claude Code (scripts/llm_answerer.py).
  if ! command -v claude >/dev/null 2>&1; then
    warn llm "Manual mode, and Claude Code isn't installed: new JDs and resumes will wait" \
      "Install Claude Code in Ubuntu (curl -fsSL https://claude.ai/install.sh | bash) and sign in, then retry."
  elif ! (cd /tmp && claude auth status 2>/dev/null) | grep -q '"loggedIn": true'; then
    warn llm "Manual mode, and Claude Code isn't signed in: new JDs and resumes will wait" \
      "In Ubuntu run: claude   (sign in once), then retry."
  else
    python3 scripts/llm_answerer.py start >/dev/null
    sleep 1
    if python3 scripts/llm_answerer.py status | grep -q running; then
      N=$(scripts/pending.sh --count)
      ok llm "Manual mode: Claude Code answers prompts automatically (${ANSWER_MODEL:-sonnet})$([ "$N" -gt 0 ] && echo ", $N waiting now")"
    else
      fail llm "The automatic answerer did not start" "Copy the report and paste it to Claude." "$LOGS/llm-answerer.log"
    fi
  fi
else
  echo "@@step|llm|ok|Model: $MODEL"
fi

echo
echo "App:      $WEB"
echo "API docs: $API/docs"
echo "Logins:   see above, or docs/demo-accounts.md (Demo logins)"
echo "@@info|Each opens already signed in, on its own address   (Accounts lists every sign-in)"
[ "$WARNED" = 1 ] && echo "@@done|warn" || echo "@@done|ok"
