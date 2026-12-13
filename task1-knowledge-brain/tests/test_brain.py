import asyncio, re
import pytest

run = lambda c: asyncio.get_event_loop_policy().new_event_loop().run_until_complete(c)


def test_full_ingest_and_grounded_answer(svc):
    rep = run(svc.ingest())
    assert rep["added"] == 12 and rep["failed"] == 0
    assert svc.store.counts()["image_chunks"] >= 5
    r = svc.query("How do I refund a member payment?")
    assert r["status"] == "answered"
    assert any("refunds" in s["url"] for s in r["sources"])


def test_abstains_and_escalates_when_unknown(svc):
    run(svc.ingest())
    r = svc.query("What is the capital of Mongolia?")
    assert r["status"] == "insufficient_evidence" and r["needs_human"] and r["escalation_id"]
    assert svc.query("What is the capital of Mongolia?")["escalation_id"] == r["escalation_id"]  # no duplicate tasks


def test_ingest_is_idempotent(svc):
    run(svc.ingest()); before = svc.store.counts()["chunks"]
    rep = run(svc.ingest())
    assert svc.store.counts()["chunks"] == before and rep["unchanged"] == 12 and rep["updated"] == 0


def test_incremental_update_touches_only_changed_page(svc):
    run(svc.ingest())
    f = svc.root / "articles" / "payments__refunds.html"
    f.write_text(f.read_text().replace("90 days", "60 days"))
    sm = svc.root / "sitemap.xml"
    t = sm.read_text()
    sm.write_text(t.replace("refunds.html</loc><lastmod>2026-12-01", "refunds.html</loc><lastmod>2026-12-09"))
    rep = run(svc.ingest())
    assert rep["updated"] == 1 and rep["unchanged"] == 11
    r = svc.query("How long after payment can I refund?")
    assert "60 days" in r["answer"] and "90 days" not in r["answer"]


def test_removed_article_stops_appearing(svc):
    run(svc.ingest())
    sm = svc.root / "sitemap.xml"
    sm.write_text(re.sub(r"<url><loc>[^<]*logo[^<]*</loc><lastmod>[^<]*</lastmod></url>", "", sm.read_text()))
    rep = run(svc.ingest())
    assert rep["removed"] == 1
    r = svc.query("How do I change the website logo upload?")
    assert not any("change-logo" in s["url"] for s in r["sources"])
    assert svc.store.db.execute("SELECT COUNT(*) FROM chunks WHERE url LIKE '%change-logo%'").fetchone()[0] == 0


def test_failure_isolated_and_retried(svc):
    f = svc.root / "articles" / "members__import-members.html"
    saved = f.read_text(); f.unlink()
    rep = run(svc.ingest())
    assert rep["failed"] == 1 and svc.store.counts()["pages_done"] == 11
    f.write_text(saved)
    rep = run(svc.ingest())
    assert rep["retried_ok"] == 1 and svc.store.counts()["pages_done"] == 12


def test_resume_after_interruption(svc):
    run(svc.ingest())
    # simulate a crash: two pages left in 'pending' with chunks missing
    urls = [r["url"] for r in svc.store.active_pages()][:2]
    for u in urls:
        svc.store._drop(u); svc.store.upsert_page(u, status="pending", content_hash=None)
    rep = run(svc.ingest())
    assert svc.store.counts()["pages_done"] == 12 and rep["unchanged"] == 10


def test_expert_answer_flows_back_and_customer_specific_blocked(svc):
    run(svc.ingest())
    q = "Do you offer a student discount on membership plans?"
    r = svc.query(q); assert r["status"] == "insufficient_evidence"
    eid = r["escalation_id"]
    svc.resolve_escalation(eid, "Yes, 50 percent student discount on yearly membership plans with a valid student card.", "alice")
    svc.approve_escalation(eid, "bob")
    r2 = svc.query(q)
    assert r2["status"] == "answered" and r2["sources"][0]["from_expert"]
    e2 = svc.create_escalation("Special deal for Acme Corp?", "x")
    svc.resolve_escalation(e2, "Acme gets 20 percent off.", "alice", scope="customer_specific")
    with pytest.raises(ValueError):
        svc.approve_escalation(e2, "bob")


def test_api_contract(svc):
    from fastapi.testclient import TestClient
    from kb.api import create_app
    run(svc.ingest())
    c = TestClient(create_app(svc))
    assert c.get("/health").json()["status"] == "ok"
    assert c.post("/query", json={"question": "x"}).status_code == 422
    j = c.post("/query", json={"question": "How do I connect Stripe?"}).json()
    assert j["status"] == "answered" and j["sources"] and "x-request-id" in c.post("/query", json={"question": "How do I connect Stripe?"}).headers


def test_unknown_brand_is_not_answered_from_a_neighbouring_article(svc):
    run(svc.ingest())
    assert svc.query("How do I connect the Razorpay payment gateway?", escalate=False)["status"] == "insufficient_evidence"
    assert svc.query("How do I connect the Stripe payment gateway?", escalate=False)["status"] == "answered"


def test_answer_cites_only_articles_it_used_and_keeps_step_order(svc):
    run(svc.ingest())
    r = svc.query("How do I connect Stripe?", escalate=False)
    assert [s["url"].split("/")[-1] for s in r["sources"]] == ["payments__set-up-stripe.html"]
    assert r["answer"].index("Choose Stripe") < r["answer"].index("Publishable Key")
