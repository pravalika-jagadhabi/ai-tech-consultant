"""Local, free, deterministic embedder (feature hashing of unigrams + bigrams, L2-normalised).

Why: no network or paid API needed, reproducible evals, instant. It is a lexical-semantic baseline, not a
neural model. `Embedder` is the seam: swap in Voyage/OpenAI/pgvector by implementing `embed(texts)`."""
from __future__ import annotations
import hashlib, re
import numpy as np

DIM = 768
STOP = set("hi hello hey help need please thanks thank want would like get also just a an the and or of to in on for with is are be can i my you your how do does it this that what when where which at by from as if not no".split())
_tok = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    return [t for t in _tok.findall(text.lower())]


def content_terms(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in STOP and len(t) > 1]


def _stem(t: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if t.endswith(suf) and len(t) - len(suf) >= 3:
            return t[: -len(suf)]
    return t


def _h(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big")


class Embedder:
    dim = DIM

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for i, text in enumerate(texts):
            toks = [_stem(t) for t in content_terms(text)]
            feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
            for f in feats:
                h = _h(f)
                out[i, h % DIM] += 1.0 if (h >> 63) & 1 else -1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1
        return out / norms
