"""Orchestrator. Stages: parse -> analyse (chunked) -> merge with approved baseline -> feasibility (Task 1) -> estimate -> scope -> proposal -> review.
Versioning: every run creates a DRAFT version. Only a human can approve; only an approved version can be sent or used as baseline."""
from __future__ import annotations
import json, sqlite3, time
from .analyst import analyse
from .documents import acceptance, build_proposal, build_scope, review
from .estimator import estimate, totals
from .feasibility import check
from .kb_client import KnowledgeClient
from .llm import LLM
from .models import ChangeReport, Draft, Evidence, Requirement
from .transcript import parse

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, created REAL);
CREATE TABLE IF NOT EXISTS transcripts(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INT, label TEXT, meeting_date TEXT, text TEXT, created REAL);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INT, n INT, status TEXT, payload TEXT, approved_by TEXT, approved_at REAL, sent_at REAL, created REAL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INT, version_id INT, actor TEXT, action TEXT, at REAL);
"""


class ApprovalError(Exception):
    pass


class Workflow:
    def __init__(self, db_path: str = "scope.sqlite3", kb: KnowledgeClient | None = None, llm: LLM | None = None):
        self.db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.kb, self.llm = kb or KnowledgeClient(), llm or LLM()

    # ---- helpers ----
    def _audit(self, pid, vid, actor, action):
        self.db.execute("INSERT INTO audit(project_id,version_id,actor,action,at) VALUES(?,?,?,?,?)", (pid, vid, actor, action, time.time()))

    def create_project(self, name: str) -> int:
        return self.db.execute("INSERT INTO projects(name,created) VALUES(?,?)", (name, time.time())).lastrowid

    def project_name(self, pid: int) -> str:
        r = self.db.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise KeyError(pid)
        return r["name"]

    def version(self, vid: int):
        r = self.db.execute("SELECT * FROM versions WHERE id=?", (vid,)).fetchone()
        if not r:
            raise KeyError(vid)
        return r

    def baseline(self, pid: int) -> tuple[int, Draft] | None:
        r = self.db.execute("SELECT * FROM versions WHERE project_id=? AND status IN ('approved','sent') ORDER BY n DESC LIMIT 1", (pid,)).fetchone()
        return (r["n"], Draft.model_validate_json(r["payload"])) if r else None

    # ---- main entry ----
    def process_meeting(self, pid: int, label: str, meeting_date: str, text: str) -> int:
        name = self.project_name(pid)
        self.db.execute("INSERT INTO transcripts(project_id,label,meeting_date,text,created) VALUES(?,?,?,?,?)", (pid, label, meeting_date, text, time.time()))
        turns = parse(text, label)
        base = self.baseline(pid)
        prior_n = self.db.execute("SELECT COALESCE(MAX(n),0) FROM versions WHERE project_id=?", (pid,)).fetchone()[0]
        if prior_n and not base:
            raise ApprovalError("A follow-up meeting must be compared against an APPROVED baseline; approve the previous version first.")
        base_draft = base[1] if base else None
        extracted, cons, mode = analyse(turns, label, self.llm, base_draft.requirements if base_draft else None)
        reqs, changed = self._merge(base_draft, extracted)
        for r in reqs:                                           # only new/modified items are re-checked and re-estimated
            if r.id in changed and r.status != "withdrawn":
                r.feasibility = check(r, self.kb)
                r.acceptance = acceptance(r)
        tasks = [t for r in reqs if r.status != "withdrawn" for t in ([] if r.id in changed else [x for x in base_draft.tasks if x.req_id == r.id]) ] if base_draft else []
        for r in reqs:
            if r.id in changed and r.status != "withdrawn" and not (r.priority == "optional" and r.status == "confirmed"):
                tasks += estimate(r)
        draft = Draft(requirements=reqs, constraints=(base_draft.constraints if base_draft else []) + cons if not (base_draft and cons) else self._latest_constraints(base_draft, cons),
                      tasks=tasks, meetings=(base_draft.meetings if base_draft else []) + [label], mode=mode)
        draft.totals = totals(draft.tasks, draft.constraints)
        draft.open_questions = [f"{r.id}: {q}" for r in reqs if r.status in ("unclear", "disputed") for q in (r.questions or ["Please confirm scope."])]
        if base_draft:
            draft.change_report = self._diff(base[0], base_draft, draft)
        draft.scope_md = build_scope(draft, name)
        draft.proposal_md = build_proposal(draft, name)
        draft.review_issues = review(draft)
        n = prior_n + 1
        vid = self.db.execute("INSERT INTO versions(project_id,n,status,payload,created) VALUES(?,?,?,?,?)", (pid, n, "draft", draft.model_dump_json(), time.time())).lastrowid
        self._audit(pid, vid, "system", f"draft v{n} generated from {label} ({mode})")
        return vid

    @staticmethod
    def _latest_constraints(base: Draft, new):
        kinds = {c.kind for c in new}
        return [c for c in base.constraints if c.kind not in kinds] + new     # a newer deadline/budget replaces the older one

    def _merge(self, base: Draft | None, ext) -> tuple[list[Requirement], set[str]]:
        reqs: list[Requirement] = [r.model_copy(deep=True) for r in base.requirements] if base else []
        for r in reqs:
            r.change = "unchanged"
        by_topic = {r.topic: r for r in reqs}
        nxt = len(reqs) + 1
        changed: set[str] = set()
        for e in ext:
            r = by_topic.get(e.topic)
            if r is None:
                if e.action == "remove":
                    continue                                    # client dropped something we never had
                r = Requirement(id=f"REQ-{nxt:03d}", topic=e.topic, title=e.title, detail=e.detail, status=e.status, priority=e.priority,  # type: ignore[arg-type]
                                evidence=e.evidence, questions=e.questions, change="new")
                nxt += 1
                reqs.append(r); by_topic[e.topic] = r; changed.add(r.id)
                continue
            if not base:
                continue
            if e.action == "remove":
                r.status, r.change = "withdrawn", "removed"; r.evidence += e.evidence; changed.add(r.id)
            elif e.action == "change":
                r.title, r.detail, r.change = e.title or r.title, r.detail + [d for d in e.detail if d not in r.detail], "modified"
                r.evidence += e.evidence; r.priority = e.priority; r.status = e.status; changed.add(r.id)
        if not base:
            for r in reqs:
                changed.add(r.id)
        return reqs, changed

    def _diff(self, base_n: int, base: Draft, new: Draft) -> ChangeReport:
        rep = ChangeReport(baseline_version=base_n)
        old_hours = {r.id: sum(t.expected for t in base.tasks if t.req_id == r.id) for r in base.requirements}
        new_hours = {r.id: sum(t.expected for t in new.tasks if t.req_id == r.id) for r in new.requirements}
        for r in new.requirements:
            {"new": rep.added, "removed": rep.removed, "modified": rep.modified, "unchanged": rep.unchanged}[r.change].append(r.id)
            d = new_hours.get(r.id, 0) - old_hours.get(r.id, 0)
            if r.change == "new" or (r.change == "modified" and d > 0.05):
                rep.out_of_scope.append(r.id)            # not in the approved baseline => quote extra
        rep.hours_delta = round(sum(new_hours.values()) - sum(old_hours.values()), 2)
        od = next((c.value for c in base.constraints if c.kind == "deadline"), None)
        nd = next((c.value for c in new.constraints if c.kind == "deadline"), None)
        if od != nd:
            rep.deadline_change = f"{od or 'none'} -> {nd or 'none'}"
        rep.summary = f"{len(rep.added)} added, {len(rep.modified)} modified, {len(rep.removed)} removed, {len(rep.unchanged)} unchanged; {len(rep.out_of_scope)} to quote extra; net {rep.hours_delta:+.1f} h"
        return rep

    # ---- human gate ----
    def approve(self, vid: int, reviewer: str) -> None:
        v = self.version(vid)
        if not reviewer.strip():
            raise ApprovalError("reviewer name required")
        self.db.execute("UPDATE versions SET status='approved', approved_by=?, approved_at=? WHERE id=?", (reviewer, time.time(), vid))
        self._audit(v["project_id"], vid, reviewer, "approved")

    def send(self, vid: int) -> str:
        v = self.version(vid)
        if v["status"] not in ("approved",):
            raise ApprovalError(f"version is '{v['status']}': nothing reaches the client until a human approves it")
        d = Draft.model_validate_json(v["payload"])
        self.db.execute("UPDATE versions SET status='sent', sent_at=? WHERE id=?", (time.time(), vid))
        self._audit(v["project_id"], vid, "system", "sent (simulated email)")
        return d.proposal_md
