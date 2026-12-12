"""Thin Claude wrapper: model routing by role, token/cost accounting, graceful offline mode.

Prices are NOT hard-coded: set KB_PRICES='{"claude-haiku-5-5":[in_per_mtok,out_per_mtok],...}' from the
current price list. Without prices the system reports tokens only (never invented dollars)."""
from __future__ import annotations
import base64, json, os, time
from dataclasses import dataclass, field


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    cost_usd: float | None = 0.0

    def add(self, other: "Usage") -> None:
        self.calls += other.calls
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.seconds += other.seconds
        if self.cost_usd is None or other.cost_usd is None:
            self.cost_usd = None
        else:
            self.cost_usd += other.cost_usd


class LLM:
    def __init__(self, fast: str, smart: str):
        self.models = {"fast": fast, "smart": smart}
        self.total = Usage()
        self._client = None
        self.prices = json.loads(os.environ.get("KB_PRICES", "{}"))
        if os.environ.get("ANTHROPIC_API_KEY"):
            import anthropic
            self._client = anthropic.Anthropic()

    @property
    def available(self) -> bool:
        return self._client is not None

    def complete(self, role: str, system: str, user: str, *, max_tokens: int = 800,
                 image: tuple[bytes, str] | None = None) -> tuple[str, Usage]:
        if not self._client:
            raise RuntimeError("No ANTHROPIC_API_KEY: caller must use its offline fallback")
        model = self.models[role]
        content: list[dict] = []
        if image:
            data, media = image
            content.append({"type": "image", "source": {"type": "base64", "media_type": media,
                                                        "data": base64.b64encode(data).decode()}})
        content.append({"type": "text", "text": user})
        t0 = time.perf_counter()
        resp = self._client.messages.create(model=model, max_tokens=max_tokens, system=system,
                                            messages=[{"role": "user", "content": content}])
        dt = time.perf_counter() - t0
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        u = Usage(1, resp.usage.input_tokens, resp.usage.output_tokens, dt, self._cost(model, resp.usage))
        self.total.add(u)
        return text, u

    def _cost(self, model: str, usage) -> float | None:
        p = self.prices.get(model)
        if not p:
            return None
        return usage.input_tokens / 1e6 * p[0] + usage.output_tokens / 1e6 * p[1]
