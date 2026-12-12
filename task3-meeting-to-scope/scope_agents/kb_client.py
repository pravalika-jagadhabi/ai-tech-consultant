"""Task 3's only door to product knowledge: Task 1's HTTP API."""
from __future__ import annotations
import os, uuid
import httpx


class KnowledgeClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout: float = 8.0, retries: int = 2):
        self.base = base_url or os.environ.get("KB_URL", "http://localhost:8001")
        self.key = api_key or os.environ.get("KB_API_KEY", "")
        self.timeout, self.retries = timeout, retries

    def query(self, question: str) -> dict:
        err = "unknown"
        for attempt in range(self.retries + 1):
            try:
                r = httpx.post(f"{self.base}/query", timeout=self.timeout,
                               headers={"x-request-id": uuid.uuid4().hex[:12], **({"x-api-key": self.key} if self.key else {})},
                               json={"question": question[:1900], "requester": "scope-agent", "escalate": True})
                if 400 <= r.status_code < 500:
                    err = f"HTTP {r.status_code}"
                    break
                r.raise_for_status()
                return r.json()
            except httpx.HTTPError as e:
                err = type(e).__name__
        return {"status": "unavailable", "answer": "", "sources": [], "escalation_id": None, "error": err}
