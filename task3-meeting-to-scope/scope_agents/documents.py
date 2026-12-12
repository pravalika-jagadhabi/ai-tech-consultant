"""Agents 3 and 5: Scope writer and Proposal/Review. Pure functions over structured data so the documents can never
disagree with the requirement list, and review() checks consistency before a human ever sees the draft."""
from __future__ import annotations
import re
from .models import Draft, Requirement

ACCEPT = {
    "search_filters": ["Customers can filter search results by each agreed attribute", "Filters work on desktop and mobile and can be cleared"],
    "price_filter": ["Customers can limit results to a minimum and maximum price", "Results update without a page error; empty state is shown when nothing matches"],
    "ai_search": ["On a list of example searches agreed with the client, relevant results appear in the top 5 in at least the agreed share of cases"],
    "search_quality": ["On a list of agreed failing searches, the expected products appear on the first page"],
    "mobile_ux": ["Agreed mobile screens render without horizontal scroll on the agreed devices", "The agreed navigation pattern is usable with one hand"],
    "order_notifications": ["The agreed recipients receive an email within 5 minutes of each completed order"],
    "payment_integration": ["A test payment succeeds and fails gracefully in the agreed provider's sandbox", "Successful payments appear in the admin transaction list"],
    "checkout": ["The agreed checkout steps are completed end to end in a test order"],
}


def acceptance(req: Requirement) -> list[str]:
    base = ACCEPT.get(req.topic, [f"The client confirms in writing that '{req.title[:80]}' behaves as described"])
    if req.feasibility and req.feasibility.klass.startswith("existing"):
        base = [f"The setting is enabled and verified on the live site"] + base
    return base


def _active(draft: Draft) -> list[Requirement]:
    return [r for r in draft.requirements if r.status != "withdrawn"]


def build_scope(draft: Draft, project: str) -> str:
    reqs = _active(draft)
    agreed = [r for r in reqs if r.status == "confirmed" and r.priority != "optional"]
    unclear = [r for r in reqs if r.status in ("unclear", "disputed")]
    optional = [r for r in reqs if r.status == "confirmed" and r.priority == "optional"]
    removed = [r for r in draft.requirements if r.status == "withdrawn"]
    L = [f"# Scope of Work: {project}", "", f"_Draft. Not agreed until approved by our team and confirmed by the client. Meetings: {', '.join(draft.meetings)}_", ""]
    L += ["## 1. Project objective", "Improve the client's website according to the requirements below, using existing product capabilities wherever they exist, and custom work only for the gaps.", ""]
    L += ["## 2. Current problem"] + [f"- {r.title}  _(source: {r.evidence[0].meeting} {r.evidence[0].ts})_" for r in reqs[:6] if r.evidence] + [""]
    L += ["## 3. Agreed requirements"] + [f"- **{r.id}** [{r.priority}] {r.title}" for r in agreed] + [""]
    L += ["## 4. Proposed solution"]
    for r in agreed + unclear:
        f = r.feasibility
        how = {"existing_configuration": "Use an existing product setting (no custom code).",
               "existing_with_limitation": "Use the existing setting, plus a small custom extension for the documented gap.",
               "potential_custom_development": "Custom development. **Subject to verification:** no documented product capability was found.",
               "needs_clarification": "To be determined after clarification."}[f.klass] if f else "Not assessed."
        L.append(f"- **{r.id}** {how}" + (f" Docs: {f.sources[0]}" if f and f.sources else ""))
    L += ["", "## 5. Deliverables"] + [f"- {r.id}: {r.title}" for r in agreed] + [""]
    L += ["## 6. Explicit exclusions"] + [f"- {r.id} (optional, not in the baseline price): {r.title}" for r in optional] + [f"- {r.id} (removed at client request): {r.title}" for r in removed]
    L += ["- Anything not listed under Agreed requirements. New requests are quoted separately.", ""]
    L += ["## 7. Assumptions and dependencies"] + [f"- Client provides product data, content and approvals within 2 business days of each request.", "- Hour estimates are ranges; see the estimate table. Contingency is shown separately."]
    L += [f"- {r.id}: product capability not verified by an expert yet." for r in reqs if r.feasibility and r.feasibility.verify_with_expert] + [""]
    L += ["## 8. Acceptance criteria"]
    for r in agreed:
        L += [f"- **{r.id}**"] + [f"  - {a}" for a in r.acceptance]
    L += ["", "## 9. Client responsibilities", "- Confirm open questions below, supply test accounts/credentials, review each milestone promptly.", ""]
    L += ["## 10. Open questions and risks"] + [f"- {r.id} ({r.status}): {q}" for r in unclear for q in (r.questions or ["Please confirm scope."])]
    L += [f"- Deadline: {c.value} (said at {c.evidence.meeting} {c.evidence.ts}); see timeline check." for c in draft.constraints if c.kind == "deadline"]
    return "\n".join(L) + "\n"


def build_proposal(draft: Draft, project: str) -> str:
    reqs = _active(draft)
    t = draft.totals
    L = [f"# Proposal: {project}", "", "## Executive summary",
         f"We reviewed your requests and checked what your current platform already does. {sum(1 for r in reqs if r.feasibility and r.feasibility.klass == 'existing_configuration')} of {len(reqs)} items can be met by settings that already exist, which is the lowest-cost route. The rest need custom work or more information.", "",
         "## Scope and deliverables"] + [f"- {r.id}: {r.title}" for r in reqs if r.status == "confirmed" and r.priority != "optional"]
    L += ["", "## Effort and pricing assumptions", "| Item | Task | Low h | Likely h | High h |", "|---|---|---|---|---|"]
    L += [f"| {x.req_id} | {x.name} | {x.low} | {x.likely} | {x.high} |" for x in draft.tasks]
    L += [f"| | **Total** | **{t.low}** | **{t.likely}** | **{t.high}** |", "",
          f"Expected effort (weighted): **{t.expected} h**, plus {t.contingency_pct:.0f}% contingency = **{t.total_with_contingency} h**.",
          f"Price: {t.price}" if t.price else "Price: to be added by your account manager (hourly rate is not configured).", "",
          "## Timeline and milestones", f"Indicative duration: about **{t.weeks} weeks** at the configured team capacity. This is an assumption, not a delivery commitment; dates are fixed only after approval.", "",
          "## Client responsibilities", "Provide data, content, test accounts and timely approvals.", "",
          "## Exclusions and dependencies"]
    L += [f"- {r.id} requires verification of existing product capability before it is priced firmly." for r in reqs if r.feasibility and r.feasibility.verify_with_expert]
    L += ["- Items marked optional or unclear are not in this price.", "", "## Risks and open questions"] + [f"- {q}" for q in draft.open_questions]
    if draft.change_report:
        c = draft.change_report
        L += ["", "## Changes since the approved scope", f"- Added: {', '.join(c.added) or 'none'}", f"- Removed: {', '.join(c.removed) or 'none'}", f"- Modified: {', '.join(c.modified) or 'none'}",
              f"- Quoted separately (outside the approved scope): {', '.join(c.out_of_scope) or 'none'}", f"- Net change in expected effort: {c.hours_delta:+.1f} h"]
    L += ["", "## Approval and next steps", "Reply to confirm the scope. Work starts after written approval."]
    return "\n".join(L) + "\n"


def review(draft: Draft) -> list[str]:
    """Consistency checks between structured data and the two documents. Any issue blocks the 'ready' flag in the UI."""
    issues: list[str] = []
    live = [r for r in _active(draft) if r.status != "disputed" and not (r.priority == "optional" and r.status == "confirmed")]
    task_ids = {x.req_id for x in draft.tasks}
    for r in live:
        if r.id not in task_ids:
            issues.append(f"{r.id} has no estimate tasks")
        if r.id not in draft.proposal_md or r.id not in draft.scope_md:
            issues.append(f"{r.id} missing from scope or proposal")
        if r.feasibility and r.feasibility.verify_with_expert and "Subject to verification" not in draft.scope_md and r.feasibility.klass == "potential_custom_development":
            issues.append(f"{r.id} is unverified custom work but the scope does not say so")
    if abs(sum(x.expected for x in draft.tasks) - draft.totals.expected) > 0.05:
        issues.append("task hours do not add up to the total")
    for c in draft.constraints:
        m = re.match(r"(\d+)\s*weeks", c.value)
        if c.kind == "deadline" and m and draft.totals.weeks and draft.totals.weeks > int(m.group(1)):
            issues.append(f"Estimated {draft.totals.weeks} weeks exceeds client deadline of {c.value}: negotiate scope or date")
    if not draft.totals.price and re.search(r"[$€£₹]\s?\d", draft.proposal_md):
        issues.append("proposal states a price but no hourly rate is configured")
    return issues
