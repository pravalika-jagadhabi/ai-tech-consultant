"""Agent 4: Estimation. Task templates by feasibility class, scaled by risk keywords. Output is a range, never a promise.
TEMPLATE NUMBERS ARE ILLUSTRATIVE STARTING POINTS: calibrate against your own past projects (see DESIGN.md)."""
from __future__ import annotations
import math, os, re
from .models import Constraint, Requirement, Task, Totals

T = {
    "existing_configuration": [("Configure the existing setting and verify", 1, 2, 3, "config"), ("Walk the client through it", 0.5, 1, 2, "config")],
    "existing_with_limitation": [("Configure the existing setting", 1, 2, 3, "config"), ("Custom extension to cover the documented gap", 4, 8, 14, "custom"), ("Testing", 2, 3, 5, "custom")],
    "potential_custom_development": [("Requirements clarification and technical design", 2, 4, 6, "custom"), ("Backend implementation", 6, 12, 20, "custom"), ("Frontend implementation", 4, 8, 14, "custom"),
                                      ("Integration and error handling", 2, 4, 8, "custom"), ("Automated and acceptance testing", 3, 5, 9, "custom"), ("Deployment and documentation", 1, 2, 3, "custom")],
    "needs_clarification": [("Discovery: clarify the requirement and investigate", 2, 3, 5, "discovery")],
}
RISK = [(re.compile(r"\bai\b|semantic|machine", re.I), 1.6, "AI/semantic behaviour is harder to specify and test"),
        (re.compile(r"payment|integration|gateway|api|sync", re.I), 1.3, "depends on an external service")]


def estimate(req: Requirement) -> list[Task]:
    assert req.feasibility
    klass = req.feasibility.klass
    if req.status == "unclear" and klass != "existing_configuration":
        klass = "needs_clarification"           # do not estimate full build for something the client has not firmed up
    mult, notes = 1.0, []
    text = f"{req.title} {' '.join(req.detail)}"
    for pat, m, why in RISK:
        if pat.search(text) and klass in ("potential_custom_development", "existing_with_limitation"):
            mult *= m; notes.append(f"x{m}: {why}")
    out = []
    for name, lo, li, hi, kind in T[klass]:
        k = mult if kind == "custom" else 1.0
        a = [f"Basis: {klass.replace('_', ' ')} template"] + notes
        if req.feasibility.verify_with_expert:
            a.append("Product capability not verified by an expert yet")
        out.append(Task(req_id=req.id, name=name, low=round(lo * k, 1), likely=round(li * k, 1), high=round(hi * k, 1), kind=kind, assumptions=a))
    return out


def totals(tasks: list[Task], constraints: list[Constraint]) -> Totals:
    cont = float(os.environ.get("SCOPE_CONTINGENCY_PCT", "15"))
    t = Totals(low=round(sum(x.low for x in tasks), 1), likely=round(sum(x.likely for x in tasks), 1), high=round(sum(x.high for x in tasks), 1),
               expected=round(sum(x.expected for x in tasks), 2), contingency_pct=cont)
    t.total_with_contingency = round(t.expected * (1 + cont / 100), 1)
    hpw = float(os.environ.get("SCOPE_HOURS_PER_WEEK", "30"))
    t.weeks = math.ceil(t.total_with_contingency / hpw * 10) / 10 if t.total_with_contingency else 0
    rate = os.environ.get("SCOPE_HOURLY_RATE")
    if rate:
        cur = os.environ.get("SCOPE_CURRENCY", "USD")
        t.price = f"{cur} {round(t.total_with_contingency * float(rate)):,} (rate {rate}/h; excludes tax; estimate, not a quote)"
    return t
