"""BrainService: owns store, retriever, crawler, escalations. The API is a thin layer on top."""
from __future__ import annotations
import json, os, time
import numpy as np
from .config import Settings
from .store import Store
from .embed import Embedder
from .llm import LLM
from .retrieval import Retriever
from .crawler import Crawler
from .answer import answer as _answer
from .fixtures import fixture_transport


class BrainService:
    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or Settings()
        self.store = Store(self.cfg.db_path)
        self.emb = Embedder()
        self.llm = LLM(self.cfg.model_fast, self.cfg.model_smart)
        self.retriever = Retriever(self.store, self.emb)
        transport = fixture_transport(self.cfg.fixtures_dir) if self.cfg.use_fixtures else None
        self.crawler = Crawler(self.cfg, self.store, self.llm, self.emb, transport)

    # ---- query ---------------------------------------------------
    def query(self, question: str, escalate: bool = True, requester: str | None = None, k: int | None = None,
              mode: str = "hybrid") -> dict:
        res = _answer(question, self.retriever, self.llm, self.cfg, k, mode)
        res["escalation_id"] = None
        if res["status"] in ("insufficient_evidence", "error") and escalate:
            res["escalation_id"] = self.create_escalation(question, res["status"], requester=requester)
        return res

    # ---- escalation loop ----------------------------------------
    def create_escalation(self, question: str, reason: str, evidence: list | None = None, requester: str | None = None) -> int:
        dup = self.store.db.execute("SELECT id FROM escalations WHERE question=? AND status='open'", (question,)).fetchone()
        if dup:
            return dup["id"]
        cur = self.store.db.execute(
            "INSERT INTO escalations(question,reason,evidence,created_at,requester) VALUES(?,?,?,?,?)",
            (question, reason, json.dumps(evidence or []), time.time(), requester))
        return cur.lastrowid

    def resolve_escalation(self, eid: int, answer: str, expert: str, scope: str = "general", expires_at: str | None = None):
        row = self.store.db.execute("SELECT * FROM escalations WHERE id=?", (eid,)).fetchone()
        if not row:
            raise KeyError(eid)
        self.store.db.execute(
            "UPDATE escalations SET status='answered', answer=?, expert=?, scope=?, expires_at=?, version=version+1, resolved_at=? WHERE id=?",
            (answer, expert, scope, expires_at, time.time(), eid))
        return self.store.db.execute("SELECT * FROM escalations WHERE id=?", (eid,)).fetchone()

    def approve_escalation(self, eid: int, reviewer: str):
        """Only reviewed, general-scope expert answers become searchable knowledge (versioned: re-approving replaces)."""
        row = self.store.db.execute("SELECT * FROM escalations WHERE id=?", (eid,)).fetchone()
        if not row or row["status"] not in ("answered", "approved"):
            raise ValueError("escalation has no expert answer to approve")
        if row["scope"] != "general":
            raise ValueError("customer-specific answers are not added to shared knowledge")
        url = f"expert://escalation/{eid}"
        text = f"Expert answer (v{row['version']}, by {row['expert']}, reviewed by {reviewer})\nQ: {row['question']}\nA: {row['answer']}"
        chunk = {"idx": 0, "kind": "expert", "title": f"Expert answer #{eid}", "heading": row["question"], "text": text}
        self.store.replace_chunks(url, [chunk], self.emb.embed([text]), kinds=("expert",))
        self.store.db.execute("UPDATE escalations SET status='approved' WHERE id=?", (eid,))
        os.makedirs(os.path.dirname(self.cfg.escalation_log) or ".", exist_ok=True)
        with open(self.cfg.escalation_log, "a") as f:  # question joins the regression set
            f.write(json.dumps({"question": row["question"], "expected_url": url, "source": "escalation"}) + "\n")

    def expire_expert_answers(self):
        today = time.strftime("%Y-%m-%d")
        for r in self.store.db.execute("SELECT id FROM escalations WHERE status='approved' AND expires_at IS NOT NULL AND expires_at<?", (today,)).fetchall():
            self.store._drop(f"expert://escalation/{r['id']}")
            self.store.db.execute("UPDATE escalations SET status='rejected' WHERE id=?", (r["id"],))

    # ---- ingestion -----------------------------------------------
    async def ingest(self) -> dict:
        rep = await self.crawler.run()
        self.expire_expert_answers()
        return rep.dict()
