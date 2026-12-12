# AI Tech Consultant

One shared **Knowledge Brain** (Python) that two apps call over HTTP: an **Inbox Agent** (TypeScript) that drafts customer replies and learns from human edits, and **Meeting to Scope** (Python) that turns client meetings into a scope, estimate and proposal. Nothing reaches a customer or client without a human, except low-risk email kinds a human has approved 20 times in a row unchanged.

## Run it (one command)
```bash
./run.sh            # demo: offline, synthetic help center, no API key needed
```
Then open: Knowledge Brain `:8001` (chat + `/docs`), Inbox Agent `:3000`, Meeting to Scope `:8002`.
`./run.sh stop` · `./run.sh test` · `./run.sh eval`

Needs: Python 3.11+, Node 20+. First run installs dependencies.

## Use Claude and the real help center
```bash
cp .env.example .env      # set ANTHROPIC_API_KEY; keep KB_PAGE_LIMIT=15 for the first crawl
./run.sh live             # crawls support.brilliantdirectories.com politely (1 req/s, 2 at once, resumable)
```
Remove `KB_PAGE_LIMIT` once the first 15 pages look right. `KB_DAILY_REFRESH=1` re-checks the sitemap every 24 h.

## Layout
| Folder | What | Language |
|---|---|---|
| `task1-knowledge-brain/` | crawl, image understanding, hybrid search, grounded answers, expert loop, API | Python |
| `task2-inbox-agent/` | classify, ground via Task 1, draft, review UI, learning, autonomy rule | TypeScript (strict) |
| `task3-meeting-to-scope/` | transcript → requirements → feasibility → estimate → proposal → diff | Python |

## Honest status
Built and tested **offline** (no API key, no access to the real help center from the build sandbox). Offline mode uses a deterministic fallback in every component; Claude code paths exist but have **not been run**. See `EVALS.md` for exactly what was and was not measured. Read `DESIGN.md` for decisions and known gaps.
