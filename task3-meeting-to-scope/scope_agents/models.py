from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

Status = Literal["confirmed", "unclear", "disputed", "withdrawn"]
Klass = Literal["existing_configuration", "existing_with_limitation", "potential_custom_development", "needs_clarification"]


class Evidence(BaseModel):
    meeting: str
    turn_id: str
    ts: str
    speaker: str
    quote: str


class Feasibility(BaseModel):
    klass: Klass
    kb_status: str
    kb_answer: str = ""
    sources: list[str] = []
    verify_with_expert: bool = False
    escalation_id: int | None = None


class Requirement(BaseModel):
    id: str
    topic: str
    title: str
    detail: list[str] = []
    status: Status = "confirmed"
    priority: Literal["must", "should", "optional"] = "should"
    origin: Literal["client_explicit", "inferred"] = "client_explicit"
    evidence: list[Evidence] = []
    questions: list[str] = []
    feasibility: Feasibility | None = None
    acceptance: list[str] = []
    change: Literal["new", "modified", "removed", "unchanged"] = "new"


class Task(BaseModel):
    req_id: str
    name: str
    low: float
    likely: float
    high: float
    kind: Literal["config", "custom", "discovery"]
    assumptions: list[str] = []

    @property
    def expected(self) -> float:  # PERT
        return round((self.low + 4 * self.likely + self.high) / 6, 2)


class Constraint(BaseModel):
    kind: Literal["deadline", "budget"]
    value: str
    evidence: Evidence


class Totals(BaseModel):
    low: float = 0
    likely: float = 0
    high: float = 0
    expected: float = 0
    contingency_pct: float = 15
    total_with_contingency: float = 0
    weeks: float | None = None
    price: str | None = None


class ChangeReport(BaseModel):
    baseline_version: int
    added: list[str] = []
    removed: list[str] = []
    modified: list[str] = []
    unchanged: list[str] = []
    out_of_scope: list[str] = []
    deadline_change: str | None = None
    hours_delta: float = 0.0
    summary: str = ""


class Draft(BaseModel):
    requirements: list[Requirement] = []
    constraints: list[Constraint] = []
    tasks: list[Task] = []
    totals: Totals = Totals()
    scope_md: str = ""
    proposal_md: str = ""
    review_issues: list[str] = []
    open_questions: list[str] = []
    change_report: ChangeReport | None = None
    meetings: list[str] = []
    mode: str = "offline-heuristic"
