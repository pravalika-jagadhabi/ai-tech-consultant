"""Agent 2: Product Feasibility. Asks Task 1 whether the product already does it. Absence of evidence is NOT proof of absence."""
from __future__ import annotations
import re
from .kb_client import KnowledgeClient
from .models import Feasibility, Requirement

TOPIC_QUERY = {
    "search_filters": "How do I enable search filters on the directory search?",
    "price_filter": "Can I filter search results by price range?",
    "ai_search": "Does the platform support AI semantic search?",
    "search_quality": "What search settings are available?",
    "mobile_menu": "Mobile layout and menu settings, bottom tab bar",
    "mobile_search_bar": "How do I make the search bar stay visible on mobile?",
    "mobile_ux": "Mobile layout and menu settings, sticky search bar",
    "order_notifications": "How do I get an email when a new order is paid?",
    "payment_integration": "How do I connect the Stripe payment gateway?",
    "domain_ssl": "How do I connect a custom domain and SSL?",
    "branding_logo": "How do I change the website logo?",
    "multi_language": "Does the platform support multiple languages or translation?",
    "booking": "Does the platform support booking appointments?",
    "dashboard": "Is there a member dashboard with reports?",
    "checkout": "How do I customise the checkout process?",
}
def _terms(t: str) -> set[str]:
    stop = {"how", "can", "the", "does", "this", "that", "with", "for", "and", "our", "are", "you", "your", "from", "when", "use", "what", "will", "have", "want", "need", "like", "also", "platform", "support"}
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", t.lower()) if w not in stop}


GAP = re.compile(r"(not built in|no built-in|there is no|not supported|needs? (a )?custom|custom development|cannot be|does not support)", re.I)


def check(req: Requirement, kb: KnowledgeClient) -> Feasibility:
    q = TOPIC_QUERY.get(req.topic, req.title)
    if req.topic == "payment_integration":      # ask about the provider the client actually named, not the one we happen to document
        m = re.search(r"razorpay|paypal|stripe|square|adyen|paytm|payu|upi", " ".join([req.title] + req.detail), re.I)
        if m:
            q = f"How do I connect the {m[0].title() if m[0].islower() else m[0]} payment gateway?"
    res = kb.query(q)
    status = res.get("status", "error")
    srcs = [s["url"] for s in res.get("sources", [])]
    if status == "answered":
        # only judge gap-lines that are about THIS requirement (the answer may also mention neighbouring features)
        mine = _terms(q + " " + req.title)
        lines = [l for l in res["answer"].split("\n") if len(_terms(l) & mine) >= 2]
        klass = "existing_with_limitation" if any(GAP.search(l) for l in lines) else "existing_configuration"
        return Feasibility(klass=klass, kb_status=status, kb_answer=res["answer"], sources=srcs, escalation_id=res.get("escalation_id"))
    if status == "insufficient_evidence":
        # nothing documented: plan as custom work BUT force expert verification before the client sees a price
        return Feasibility(klass="potential_custom_development", kb_status=status, verify_with_expert=True, escalation_id=res.get("escalation_id"))
    return Feasibility(klass="needs_clarification", kb_status=status, verify_with_expert=True)
