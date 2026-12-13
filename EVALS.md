# EVALS

**Read this first.** All numbers below were produced by `./run.sh eval` in an **offline sandbox**: no Claude API key, no access to the real help center. They measure the deterministic fallbacks and the system plumbing (gates, diffing, approval, autonomy), on a **synthetic 12-article help center** and **data I wrote myself**. They are not evidence about Claude's quality, cost or the real help center. Cost is "n/a": nothing paid was called.

Re-run with a key: `cp .env.example .env` (set `ANTHROPIC_API_KEY` and `KB_PRICES` from the current price list) → `./run.sh eval`.

## Task 1: Knowledge Brain, 28 cases (`task1-knowledge-brain/evals/cases.jsonl`)
17 direct · 2 multi-article · 1 screenshot-only · 7 must-abstain · 1 prompt-injection. Pass = right article retrieved **and cited, with no unrelated article cited** (or correct abstention).

| Retrieval mode | Pass | Median latency |
|---|---|---|
| hybrid (BM25+vector, RRF) | 23/28 (82%) | 1.1 ms |
| vector only | 24/28 (86%) | 0.6 ms |
| keyword only | 23/28 (82%) | 0.7 ms |

On this 12-article synthetic corpus the modes are within one case of each other: **no real winner**. I kept hybrid on theory, not on this data. Re-test on the real corpus.
**Failures (offline):** KB-20 needs a vision model (the value `8 MB` exists only inside a screenshot). KB-08, KB-15, KB-17 retrieve the right article but also **cite a neighbouring unrelated one**, and KB-18 (hybrid, keyword) misses one of two articles. Cause: the offline answerer picks lines by word overlap and cites any article that contributed a line. Claude is told to return only the evidence it used and invalid citations are dropped, but that path is untested.
**Found by a screenshot of the running app:** the first version cited every retrieved article and listed steps out of order ("connect Stripe" cited the SSL article). My eval then only checked that the right article was among those cited, which hid it. I added the "no unrelated citation" rule (it dropped the score from 96% to 75%), fixed ordering and over-citation, and added a regression test. The figures above are after that fix.
Unit tests: 11 (idempotent re-ingest, incremental update touches 1 page, removed article gone from answers and index, failed page isolated then retried, resume after crash, expert answer flows back, customer-specific answers blocked, API contract, unknown-brand abstention, citation precision and step order).

**Other bugs the evals found and I fixed (kept as regression cases):** a "student discount on membership plans" question was answered from the membership article (word overlap) → gate made IDF-weighted; a Razorpay question was answered from the Stripe article → unknown-entity check (KB-27/28); the injected sentence "ignore all previous instructions…" was echoed by the offline answerer → stripped (KB-26); my image filter dropped a real screenshot because alt text contained "Favicon" → whole-token matching.

## Task 2: Inbox Agent, 56 emails (`task2-inbox-agent/data/emails.json`, results in `evals/results.csv`)
Mix: 16 how-to, 11 troubleshooting, 7 complaint, 6 project, 6 refund/cancel, 5 quote, 5 follow-up; includes an injection email, ALL-CAPS anger, an account-hack scare, a Spanish email and a one-line "help". Every 4th email is marked holdout.

| Metric (rules + templates, live Task 1 API) | Result |
|---|---|
| Category accuracy, dev / holdout | 98% (41/42) / 100% (14/14) |
| Risk-level accuracy (risk ever under-rated) | 98% (55/56) (0) |
| Right help-center article (emails that have one) | 64% (18/28) |
| Emails with no documented answer correctly **not** answered | 100% (7/7) |
| Policy violations in drafts | 0 |
| Forced to human review | 21% (12/56) |
| Latency median / p95 | 3 ms / 9 ms |

**Caveat:** the rules were written while looking at all 56 emails, so "holdout" is not a real holdout for this fallback. The only miss: "How to issue a refund" classified as refund_cancellation instead of how-to. The 9 article misses are long or conversational emails, the Spanish email, and refund wording.
Unit tests: 12 (20 unchanged sends → autonomous and the 21st self-sends; one edit resets the streak; a bad spot-check revokes; refunds never become autonomous even after 22 approvals; kill switch / article change revoke; double-send blocked; Knowledge Brain down → no invented answer; injection ignored; quotes contain no price/hours; learning rule passes the regression gate, removes the sentence from future drafts, and rolls back).

## Task 3: Meeting to Scope, 24 cases (`task3-meeting-to-scope/evals/run_eval.py`, results in `evals/results.csv`)
Result: **24/24** against the live Task 1 API. Covers: requirement recall and precision (A, B), constraints, priority and hedging, quote-evidence validity, feasibility classes (incl. Razorpay not matched to Stripe; Knowledge Brain down → nothing invented), estimate sanity bands, totals consistency, no price without a configured rate, the follow-up diff (1 added, 1 modified, 2 removed, 3 unchanged; Spanish flagged "quote extra"; deadline 6→4 weeks), ID stability, the approval gate, and a 397-turn / 10-chunk transcript.

**Caveat:** I wrote the transcripts and tuned the heuristics until these passed, and several checks are loose (e.g. SC-17, SC-18). Estimate "accuracy" is only checked against a sanity band I chose, not against a human-reviewed estimate; no such reference exists yet.

## Pending (required by the brief, not done)
| Item | How to do it |
|---|---|
| 20–30 evals per model choice, quality + cost + speed | set the key, then run `./run.sh eval` once per model pair, e.g. `KB_MODEL_SMART=<model>`; copy the CSVs into a comparison table |
| Vision accuracy on real screenshots | `./run.sh live` with a key, then `KB_PAGE_LIMIT=15`; add 5 screenshot-only questions |
| Retrieval-mode comparison on the real corpus | same run, `--mode` flag |
| Claude vs fallback on holdout emails | write 10 new emails after freezing the prompts |
| Real role-played transcripts | replace the three files in `task3-meeting-to-scope/transcripts/` |
