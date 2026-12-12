"""Task 3 evaluation. 24 cases. Uses the live Knowledge Brain if reachable, otherwise canned responses that mimic its contract
(printed at the top so you always know which). Writes evals/results.csv.  Run: python -m evals.run_eval"""
from __future__ import annotations
import csv, os, sys, tempfile, time
os.environ.setdefault("SCOPE_HOURS_PER_WEEK", "30")
from scope_agents.kb_client import KnowledgeClient
from scope_agents.llm import LLM
from scope_agents.models import Draft
from scope_agents.transcript import chunk, parse
from scope_agents.workflow import ApprovalError, Workflow

T = lambda n: open(os.path.join(os.path.dirname(__file__), "..", "transcripts", n)).read()
A, B, C = T("meeting_A_website_improvements.txt"), T("meeting_B_ecommerce_workflow.txt"), T("meeting_C_followup_to_A.txt")


class CannedKb(KnowledgeClient):
    """Mimics Task 1 responses for known topics; used only when the real API is down."""
    def query(self, q: str) -> dict:
        ql = q.lower()
        if "razorpay" in ql or "upi" in ql or "multiple languages" in ql or "checkout" in ql or "booking" in ql:
            return {"status": "insufficient_evidence", "answer": "", "sources": [], "escalation_id": 1}
        if "semantic" in ql:
            return {"status": "answered", "answer": "Search is keyword based. There is no built-in AI or semantic search; this needs custom development.", "sources": [{"url": "kb://search"}], "escalation_id": None}
        if "price range" in ql:
            return {"status": "answered", "answer": "Price range filters are not built in; they need a custom field of type Number plus the Range filter widget.", "sources": [{"url": "kb://search"}], "escalation_id": None}
        return {"status": "answered", "answer": "Open Admin > Settings and enable the option.", "sources": [{"url": "kb://settings"}], "escalation_id": None}


class DeadKb(KnowledgeClient):
    def query(self, q): return {"status": "unavailable", "answer": "", "sources": [], "escalation_id": None}


def live() -> bool:
    try:
        import httpx
        return httpx.get(os.environ.get("KB_URL", "http://localhost:8001") + "/health", timeout=2).status_code == 200
    except Exception:
        return False


KB_MODE = "live Task 1 API" if live() else "canned Task 1 responses (API not running)"
mk = lambda kb=None: Workflow(tempfile.mkdtemp() + "/s.db", kb or (KnowledgeClient() if live() else CannedKb()), LLM())
topics = lambda d: {r.topic: r for r in d.requirements}
get = lambda wf, v: Draft.model_validate_json(wf.version(v)["payload"])
CASES: list[tuple[str, str, callable]] = []
case = lambda cid, desc: (lambda f: CASES.append((cid, desc, f)) or f)


def meet(text, label="A", kb=None):
    wf = mk(kb); p = wf.create_project("P"); v = wf.process_meeting(p, label, "2026-12-01", text); return wf, p, v, get(wf, v)


@case("SC-01", "A: extracts all 6 expected requirement topics (recall)")
def _():
    d = meet(A)[3]; want = {"search_quality", "search_filters", "price_filter", "ai_search", "mobile_menu", "mobile_search_bar"}
    return want <= set(topics(d)), f"found {sorted(topics(d))}"

@case("SC-02", "A: no extra topics beyond the 6 expected (precision)")
def _():
    d = meet(A)[3]; extra = set(topics(d)) - {"search_quality", "search_filters", "price_filter", "ai_search", "mobile_menu", "mobile_search_bar"}
    return not extra, f"extra {sorted(extra)}"

@case("SC-03", "B: extracts checkout, payment, notifications")
def _():
    d = meet(B, "B")[3]; return {"checkout", "payment_integration", "order_notifications"} <= set(topics(d)), str(sorted(topics(d)))

@case("SC-04", "A: deadline 6 weeks and budget $5,000 captured")
def _():
    c = {(x.kind, x.value) for x in meet(A)[3].constraints}; return ("deadline", "6 weeks") in c and ("budget", "$5,000") in c, str(c)

@case("SC-05", "B: calendar deadline captured")
def _():
    c = {(x.kind, x.value) for x in meet(B, "B")[3].constraints}; return ("deadline", "March 15") in c, str(c)

@case("SC-06", "A: price filter is must-have; AI search is unclear (hedged)")
def _():
    t = topics(meet(A)[3]); return t["price_filter"].priority == "must" and t["ai_search"].status == "unclear", f"{t['price_filter'].priority}/{t['ai_search'].status}"

@case("SC-07", "B: checkout is must-have; Razorpay payment is unclear")
def _():
    t = topics(meet(B, "B")[3]); return t["checkout"].priority == "must" and t["payment_integration"].status == "unclear", f"{t['checkout'].priority}/{t['payment_integration'].status}"

@case("SC-08", "every evidence quote exists verbatim in its transcript turn")
def _():
    turns = {t.id: t.text for t in parse(A, "A")}; d = meet(A)[3]
    bad = [e.turn_id for r in d.requirements for e in r.evidence if e.quote not in turns[e.turn_id]]
    return not bad and all(r.evidence for r in d.requirements), f"bad {bad}"

@case("SC-09", "feasibility: enabling search filters is an existing configuration, not custom work")
def _():
    r = topics(meet(A)[3])["search_filters"]; return r.feasibility.klass in ("existing_configuration", "existing_with_limitation") and r.feasibility.kb_status == "answered", r.feasibility.klass

@case("SC-10", "feasibility: AI search is NOT 'existing configuration' (docs say no built-in AI)")
def _():
    k = topics(meet(A)[3])["ai_search"].feasibility.klass; return k != "existing_configuration", k

@case("SC-11", "feasibility: price filter flagged as limitation (needs extra work)")
def _():
    k = topics(meet(A)[3])["price_filter"].feasibility.klass; return k == "existing_with_limitation", k

@case("SC-12", "feasibility: order notifications is a plain setting")
def _():
    k = topics(meet(B, "B")[3])["order_notifications"].feasibility.klass; return k == "existing_configuration", k

@case("SC-13", "feasibility: Razorpay is NOT matched to the Stripe article; flagged for expert verification")
def _():
    f = topics(meet(B, "B")[3])["payment_integration"].feasibility; return f.klass == "potential_custom_development" and f.verify_with_expert, f"{f.klass} verify={f.verify_with_expert}"

@case("SC-14", "knowledge service down: no capability is invented (needs_clarification)")
def _():
    d = meet(A, kb=DeadKb())[3]; ks = {r.feasibility.klass for r in d.requirements}; return ks == {"needs_clarification"}, str(ks)

@case("SC-15", "estimates: config items cheap (<= 6 h expected), custom items >= 20 h (sanity band)")
def _():
    d = meet(B, "B")[3]; h = lambda t: sum(x.expected for x in d.tasks if x.req_id == topics(d)[t].id)
    return h("order_notifications") <= 6 and h("checkout") >= 20, f"notif {h('order_notifications'):.1f} h, checkout {h('checkout'):.1f} h"

@case("SC-16", "totals: task hours add up; contingency applied; review finds no inconsistencies")
def _():
    d = meet(A)[3]; ok = abs(sum(t.expected for t in d.tasks) - d.totals.expected) < 0.06 and d.totals.total_with_contingency > d.totals.expected
    return ok and not d.review_issues, f"issues {d.review_issues}"

@case("SC-17", "unclear AI search gets discovery only, not a full build estimate")
def _():
    d = meet(A)[3]; ts = [t for t in d.tasks if t.req_id == topics(d)["ai_search"].id]; return all(t.kind in ("discovery", "config") for t in ts) or sum(t.likely for t in ts) < 10, f"{[t.kind for t in ts]}"

@case("SC-18", "proposal never states a price when no hourly rate is configured")
def _():
    d = meet(A)[3]; return "to be added by your account manager" in d.proposal_md and "$" not in d.proposal_md.replace("$5,000", ""), "ok"

@case("SC-19", "follow-up: detects 1 added (Spanish), 1 modified (price), 2 removed (AI, bottom tab), 3 unchanged")
def _():
    wf, p, v, _d = meet(A); wf.approve(v, "dana"); c = get(wf, wf.process_meeting(p, "C", "2026-12-08", C)).change_report
    t = lambda d, topic: next(r.id for r in d.requirements if r.topic == topic)
    d1 = _d; ok = (len(c.added) == 1 and c.modified == [t(d1, "price_filter")] and sorted(c.removed) == sorted([t(d1, "ai_search"), t(d1, "mobile_menu")]) and len(c.unchanged) == 3)
    return ok, c.summary

@case("SC-20", "follow-up: new Spanish request flagged out-of-scope (quote extra); removals are not")
def _():
    wf, p, v, d1 = meet(A); wf.approve(v, "dana"); d2 = get(wf, wf.process_meeting(p, "C", "2026-12-08", C))
    ml = topics(d2)["multi_language"].id; return d2.change_report.out_of_scope == [ml], str(d2.change_report.out_of_scope)

@case("SC-21", "follow-up: deadline change 6 weeks -> 4 weeks reported; removed items leave the estimate")
def _():
    wf, p, v, d1 = meet(A); wf.approve(v, "dana"); d2 = get(wf, wf.process_meeting(p, "C", "2026-12-08", C))
    gone = {r.id for r in d2.requirements if r.status == "withdrawn"}
    return d2.change_report.deadline_change == "6 weeks -> 4 weeks" and not any(t.req_id in gone for t in d2.tasks), str(d2.change_report.deadline_change)

@case("SC-22", "unchanged requirements keep their ids and are not re-estimated")
def _():
    wf, p, v, d1 = meet(A); wf.approve(v, "dana"); d2 = get(wf, wf.process_meeting(p, "C", "2026-12-08", C))
    same = topics(d1)["search_filters"].id == topics(d2)["search_filters"].id
    h = lambda d: [(t.name, t.likely) for t in d.tasks if t.req_id == topics(d)["search_filters"].id]
    return same and h(d1) == h(d2), "ids and tasks identical"

@case("SC-23", "approval gate: draft cannot be sent; approved can; follow-up needs an approved baseline")
def _():
    wf, p, v, _d = meet(A)
    try: wf.send(v); return False, "unapproved draft was sent"
    except ApprovalError: pass
    try: wf.process_meeting(p, "C", "2026-12-08", C); return False, "follow-up ran against an unapproved draft"
    except ApprovalError: pass
    wf.approve(v, "dana"); return bool(wf.send(v)), "blocked, blocked, then sent after approval"

@case("SC-24", "long transcript (≈400 turns) is chunked, evidence ids stay valid, same requirement topics found")
def _():
    body = "\n".join(l for l in A.splitlines())
    filler = "\n".join(f"[{i//60:02d}:{i%60:02d}] Sam (Consultant): Let me note that down and confirm one more detail about item {i}." for i in range(380))
    long = body.splitlines()[0] + "\n" + filler + "\n" + "\n".join(body.splitlines()[1:])
    turns = parse(long, "A"); chunks = chunk(turns, max_chars=3000)
    wf, p, v, d = meet(long); ids = {t.id for t in turns}
    return len(chunks) > 3 and set(topics(d)) >= {"search_filters", "price_filter", "mobile_menu"} and all(e.turn_id in ids for r in d.requirements for e in r.evidence), f"{len(turns)} turns, {len(chunks)} chunks"


def main() -> int:
    print(f"Knowledge Brain: {KB_MODE} | LLM: {'claude' if LLM().available else 'offline heuristics'}")
    rows, fails = [], 0
    for cid, desc, fn in CASES:
        t0 = time.perf_counter()
        try: ok, detail = fn()
        except Exception as e: ok, detail = False, f"EXC {type(e).__name__}: {e}"
        ms = (time.perf_counter() - t0) * 1000; fails += not ok
        rows.append({"id": cid, "description": desc, "passed": ok, "detail": detail, "latency_ms": round(ms)})
        print(f"{'PASS' if ok else 'FAIL'} {cid} {desc} | {detail} | {ms:.0f} ms")
    out = os.path.join(os.path.dirname(__file__), "results.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0]); w.writeheader(); w.writerows(rows)
    print(f"\n{len(rows) - fails}/{len(rows)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
