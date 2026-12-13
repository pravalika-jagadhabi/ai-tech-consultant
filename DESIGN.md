# DESIGN

## The problem, in my words
Code got cheap, so a client pays about a tenth of what they did. The company only survives if everything *around* the code gets about ten times faster: knowing the product, answering email, and turning meetings into scoped work. Those three jobs share one need: **correct product knowledge, fast**. So I built one knowledge service and two apps on top of it, instead of three chatbots.

## How the three tasks connect
```
                     ┌──────────────────────────────────────────────┐
 help center ──────► │ TASK 1  Knowledge Brain (Python, FastAPI)    │
 sitemap + images    │ crawl → parse → see images → chunk → embed   │
 (daily refresh)     │ hybrid search → grounded answer + citations  │
                     │ unknown? → expert task → approved → memory   │
                     └───────────────▲──────────────▲───────────────┘
                              HTTP /query           HTTP /query
                ┌─────────────────────┴───┐   ┌─────┴────────────────────────┐
 customer email │ TASK 2 Inbox Agent (TS) │   │ TASK 3 Meeting→Scope (Python)│ meeting transcript
 ─────────────► │ classify → ground →     │   │ analyst → feasibility →      │ ◄─────────────
                │ draft → policy check →  │   │ scope → estimate → proposal  │
                │ HUMAN → learn           │   │ → diff vs approved → HUMAN   │
                └─────────────────────────┘   └──────────────────────────────┘
```
Tasks 2 and 3 import nothing from Task 1. They only use its HTTP contract (`shared-docs/API.md`), so another company can plug in its own help center.

## Features I chose, and why
- **Resumable, polite crawl.** Every URL is a row with a status, committed after each page. Kill it, rerun, it continues. 2 requests in flight, a global delay between starts, `robots.txt`, `Retry-After`, exponential backoff, and a failed page never stops the run. *Why:* the brief says "must not overload the server".
- **Incremental daily refresh.** New / `lastmod` changed / removed. A changed `lastmod` with an identical content hash is skipped, so images are not re-described for nothing. Removed pages are deleted from search in the same transaction. *Why:* stale answers lose clients.
- **Images are searchable.** A vision model describes each screenshot (exact labels, values, "unclear" if unreadable); the description is a chunk tied to its article. Descriptions are cached by image hash. *Why:* the brief says the answer is often in the picture.
- **Hybrid search** (BM25 + vectors, rank-fused). Cheap, and each half covers the other's blind spot.
- **Four defences against made-up answers:** (1) relevance gate before any model call, (2) unknown-name check (a brand that appears nowhere in the docs forces "I don't know"), (3) the model must return the evidence numbers it used, invalid citations are dropped, (4) instruction-like lines in retrieved text are stripped.
- **Expert loop with brakes.** Expert answers are versioned, need a reviewer's approval, can expire, and customer-specific answers never become shared knowledge. Approved ones are appended to the regression set.
- **Inbox: policy check outside the model.** Regex rules reject drafts that promise refunds, quote prices/hours, give dates, admit liability, echo injected text, or link to unknown URLs. A flagged draft is regenerated once, then forced to a human.
- **Inbox: the 20-in-a-row rule, defined precisely.** *Same kind* = category + the help-center article the answer came from. *Unchanged* = zero word differences after ignoring case, punctuation and spacing (clicking "send" is not enough). Any edit, rejection, escalation or flagged draft resets the count to 0. Refunds, complaints, quotes, project requests and follow-ups can **never** go autonomous, whatever the count. Even in an autonomous kind, each email must be low-risk, fully grounded and unflagged. Autonomy is removed by: a bad spot-check, a change to the source article, or the global kill switch.
- **Inbox: learning with a gate.** After ≥3 humans make the same edit (e.g. delete the same sentence), a rule is proposed. It goes live only if, on past emails, it adds no policy violations and does not worsen the targeted metric. Rules are versioned, inactive ones are kept for audit, one click rolls back.
- **Scope: stages, not one giant prompt.** Chunk by turns (overlap 3), extract per chunk, merge by topic, verify every quote exists verbatim in its turn. Each requirement carries the quote, speaker and timestamp. Client-said and inferred are separate fields.
- **Scope: product first.** Every requirement is checked against Task 1 before it is estimated. Existing setting → hours of config, not weeks of code. Nothing documented → "custom, **subject to verification**" plus an expert task, never "does not exist".
- **Scope: change report against the approved baseline,** never against the last AI draft. Unchanged requirements keep their IDs and estimates; only touched ones are re-checked. New requests are listed as "quote extra". A follow-up cannot run until the previous version is approved.

## Features I dropped
- Real email (IMAP/SMTP): sending is **simulated** (an outbox list). The review flow is the point.
- Neural embeddings: I used a local hashing embedder (free, deterministic, no network). `Embedder` is a one-method seam to swap in a real model.
- Postgres/pgvector: SQLite + FTS5 is enough for hundreds of pages; vectors are scanned with NumPy. Past ~100k chunks, move to pgvector.
- Reranker, OCR, Docker, auth beyond an API key, i18n. Not needed to prove the ideas.

## Model choices
Routing: a **fast** model for vision descriptions and email triage; a **smart** model for grounded answers, replies and transcript analysis. Defaults are `claude-haiku-5-5` and `claude-sonnet-5-5`, overridable by env var. **These are hypotheses, not results.** The brief requires 20–30 evals per choice; I could not run them (no API key in the build environment). `EVALS.md` gives the exact commands and the table to fill.

## What breaks (known, measured or observed)
1. **Everything below was verified offline only.** The Claude paths (vision, answer, drafting, extraction, estimation) are written and schema-validated but never executed.
2. **Rule-based fallbacks were tuned on my own data.** Task 2's classifier and Task 3's extractor saw all my emails/transcripts while I wrote them. Their high scores are not evidence of generalisation. Hidden test emails will probably score lower in offline mode.
3. **Offline answers are extractive** (best matching lines, in article order), so they are stiff, and in 3 of 17 direct cases they still cite a neighbouring unrelated article (see EVALS.md).
4. Task 2 picked the right help-center article for 18/28 emails (64%). Misses are mostly long, conversational or non-English emails (e.g. Spanish) and refund questions where wording differs from the article.
5. **The Task 1 corpus in the tests is synthetic** (12 invented articles), so search-mode comparisons tie and say nothing about the real 100s of articles.
6. Image-only facts need the vision model; offline mode only has alt text (case KB-20 fails by design).
7. Hour templates (config 1–3 h, custom 20–40 h…) are illustrative numbers, not calibrated on real past projects.
8. Confidence is coarse (model-reported), not calibrated. Timeline = hours ÷ configured capacity, an assumption, not a promise.
9. The three role-play transcripts and the 56 emails were written by me, not recorded with a friend. **You must replace the transcripts with your own recordings** (the brief requires it).

## What I would build next
Run the Claude evals and pick models by numbers · real crawl + calibrate `KB_MIN_COVERAGE` on it · calibrated confidence · cross-lingual retrieval for non-English emails · learn estimate templates from actual hours logged · Postgres and a real mail connector.
