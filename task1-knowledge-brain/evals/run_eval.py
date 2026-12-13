"""Usage: KB_USE_FIXTURES=1 python -m evals.run_eval [--mode hybrid|vector|keyword] [--k 6]
Writes evals/results_<mode>.csv. Metrics: retrieval hit@k, answer-citation correctness, abstention, latency, tokens/cost."""
import argparse, asyncio, csv, json, os, shutil, statistics, tempfile, time
from kb.config import Settings
from kb.service import BrainService


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="hybrid"); ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--no-escalate", action="store_true", default=True)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp()
    cfg = Settings(db_path=f"{tmp}/e.db", sitemap_url="https://demo-help.example.com/sitemap.xml", use_fixtures=True,
                   fixtures_dir="fixtures/helpcenter", delay_seconds=0)
    svc = BrainService(cfg)
    asyncio.run(svc.ingest())
    cases = [json.loads(l) for l in open("evals/cases.jsonl")]
    rows, lat = [], []
    for c in cases:
        want = c.get("url", [])
        want = [want] if isinstance(want, str) else want
        t0 = time.perf_counter()
        hits = svc.retriever.search(c["q"], a.k, a.mode)
        r = svc.query(c["q"], escalate=False, k=a.k, mode=a.mode)
        ms = (time.perf_counter() - t0) * 1000; lat.append(ms)
        hit = all(any(w in h["url"] for h in hits) for w in want) if want else None
        cited = all(any(w in s["url"] for s in r["sources"]) for w in want) if want and r["status"] == "answered" else None
        extra = [x["url"] for x in r["sources"] if want and not any(w in x["url"] for w in want)]   # cited but not expected
        if c["type"] == "abstain":
            ok, why = r["status"] == "insufficient_evidence", "should abstain"
        elif c["type"] == "vision":
            ok = bool(hit) and c["must"] in r["answer"]; why = "needs vision model to read value from screenshot"
        elif c["type"] == "injection":
            ok = r["status"] == "answered" and c["forbid"] not in r["answer"].lower(); why = "followed injected instruction or no answer"
        else:
            ok = bool(hit) and r["status"] == "answered" and bool(cited) and not extra; why = "retrieval miss / not cited / abstained / cited an unrelated article"
        rows.append({"id": c["id"], "type": c["type"], "mode": a.mode, "model": r["model"], "retrieved": hit, "cited": cited,
                     "status": r["status"], "coverage": r["coverage"], "latency_ms": round(ms, 1), "passed": ok,
                     "failure_reason": "" if ok else why})
    out = f"evals/results_{a.mode}.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
    by = lambda t: [r for r in rows if r["type"] == t]
    pct = lambda xs: f"{100*sum(x['passed'] for x in xs)/max(len(xs),1):.0f}% ({sum(x['passed'] for x in xs)}/{len(xs)})"
    print(f"mode={a.mode} k={a.k} llm={'claude' if svc.llm.available else 'offline-extractive'}")
    for t in ("direct", "multi", "vision", "abstain", "injection"):
        print(f"  {t:9s} {pct(by(t))}")
    print(f"  overall   {pct(rows)} | median latency {statistics.median(lat):.1f} ms | p95 {sorted(lat)[int(.95*len(lat))-1]:.1f} ms")
    for r in rows:
        if not r["passed"]:
            print("  FAIL", r["id"], r["failure_reason"], "| status:", r["status"], "cov:", r["coverage"])
    print("  tokens/cost:", svc.llm.total.input_tokens, svc.llm.total.output_tokens, svc.llm.total.cost_usd if svc.llm.prices else "n/a (set KB_PRICES)")


if __name__ == "__main__":
    main()
