#!/usr/bin/env bash
# One command for everything.   ./run.sh [demo|live|test|eval|stop]
#   demo (default): offline synthetic help center, works with no API key and no internet
#   live          : crawls the real sitemap (set KB_PAGE_LIMIT=15 first!), uses Claude if ANTHROPIC_API_KEY is set
set -euo pipefail
cd "$(dirname "$0")"
MODE="${1:-demo}"
[ -f .env ] && set -a && . ./.env && set +a
KB_PORT="${KB_PORT:-8001}"; INBOX_PORT="${INBOX_PORT:-3000}"; SCOPE_PORT="${SCOPE_PORT:-8002}"
export KB_URL="http://localhost:$KB_PORT"
mkdir -p .run

setup() {
  python3 -m pip install -q -r task1-knowledge-brain/requirements.txt -r task3-meeting-to-scope/requirements.txt pillow --break-system-packages 2>/dev/null \
    || python3 -m pip install -q -r task1-knowledge-brain/requirements.txt -r task3-meeting-to-scope/requirements.txt pillow
  (cd task2-inbox-agent && npm install --silent --no-audit --no-fund)
}
stop() { for f in .run/*.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null || true; rm -f "$f"; done; }
start_bg() { # name, dir, command...
  local name=$1 dir=$2; shift 2
  local log="$PWD/.run/$name.log" pidf="$PWD/.run/$name.pid"
  ( cd "$dir" && exec setsid nohup "$@" > "$log" 2>&1 < /dev/null ) &
  echo $! > "$pidf"
}
wait_http() { for _ in $(seq 1 60); do curl -sf "$1" >/dev/null 2>&1 && return 0; sleep 1; done; echo "timeout waiting for $1 (see .run/*.log)"; return 1; }

kb_env() {
  if [ "$MODE" != "live" ]; then
    export KB_USE_FIXTURES=1 KB_SITEMAP_URL=https://demo-help.example.com/sitemap.xml KB_DELAY_SECONDS=0
    (cd task1-knowledge-brain && python3 fixtures/make_fixtures.py >/dev/null)
  fi
  export KB_DB_PATH="${KB_DB_PATH:-$PWD/.run/kb.sqlite3}"
}
start_kb() {
  kb_env
  start_bg kb task1-knowledge-brain python3 -m uvicorn main:app --port "$KB_PORT"
  wait_http "$KB_URL/health"
  curl -s -X POST "$KB_URL/ingestion/run" >/dev/null || true
  echo -n "Ingesting help center"
  for _ in $(seq 1 3600); do
    sleep 1; echo -n "."
    s=$(curl -s "$KB_URL/ingestion/status")
    if echo "$s" | python3 -c 'import sys,json; d=json.load(sys.stdin); sys.exit(0 if (not d["running"] and d["last_run"] and d["last_run"]["finished"]) else 1)'; then break; fi
  done; echo; curl -s "$KB_URL/health"; echo
}

case "$MODE" in
  stop) stop ;;
  test)
    setup; kb_env
    (cd task1-knowledge-brain && python3 -m pytest -q tests)
    (cd task2-inbox-agent && npx tsc --noEmit && npx vitest run)
    start_kb
    (cd task3-meeting-to-scope && python3 -m pytest -q tests)
    stop ;;
  eval)
    setup; start_kb
    echo "== Task 1"; (cd task1-knowledge-brain && for m in hybrid vector keyword; do python3 -m evals.run_eval --mode $m; done)
    echo "== Task 2"; (cd task2-inbox-agent && npx tsx src/evalRun.ts)
    echo "== Task 3"; (cd task3-meeting-to-scope && python3 -m evals.run_eval)
    stop ;;
  demo|live)
    setup; stop; start_kb
    start_bg inbox task2-inbox-agent env PORT="$INBOX_PORT" npx tsx src/server.ts
    start_bg scope task3-meeting-to-scope python3 -m uvicorn main:app --port "$SCOPE_PORT"
    wait_http "http://localhost:$INBOX_PORT/api/health"; wait_http "http://localhost:$SCOPE_PORT/health"
    cat <<MSG

  Task 1  Knowledge Brain   http://localhost:$KB_PORT      (chat UI;  API docs: /docs)
  Task 2  Inbox Agent       http://localhost:$INBOX_PORT      (review inbox; click "+5 samples")
  Task 3  Meeting to Scope  http://localhost:$SCOPE_PORT      (paste task3-meeting-to-scope/transcripts/*.txt)

  Stop everything:  ./run.sh stop        Logs: .run/*.log
MSG
    ;;
  *) echo "usage: $0 [demo|live|test|eval|stop]"; exit 1 ;;
esac
