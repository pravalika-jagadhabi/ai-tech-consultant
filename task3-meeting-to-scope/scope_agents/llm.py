from __future__ import annotations
import json, os, re, time


class LLM:
    """Claude wrapper with model routing. No key => `available` False and every agent uses its deterministic fallback."""

    def __init__(self):
        self.models = {"fast": os.environ.get("SCOPE_MODEL_FAST", "claude-haiku-5-5"),
                       "smart": os.environ.get("SCOPE_MODEL_SMART", "claude-sonnet-5-5")}
        self.client = None
        self.usage = {"calls": 0, "input": 0, "output": 0, "seconds": 0.0}
        if os.environ.get("ANTHROPIC_API_KEY"):
            import anthropic
            self.client = anthropic.Anthropic()

    @property
    def available(self) -> bool:
        return self.client is not None

    def json(self, role: str, system: str, user: str, max_tokens: int = 2000):
        if not self.client:
            raise RuntimeError("offline")
        t0 = time.perf_counter()
        r = self.client.messages.create(model=self.models[role], max_tokens=max_tokens, system=system,
                                        messages=[{"role": "user", "content": user}])
        self.usage["calls"] += 1
        self.usage["input"] += r.usage.input_tokens
        self.usage["output"] += r.usage.output_tokens
        self.usage["seconds"] += time.perf_counter() - t0
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
        if not m:
            raise ValueError("no JSON in model output")
        return json.loads(m.group(1))
