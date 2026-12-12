"""Hybrid retrieval: FTS5 BM25 + vector cosine, fused with Reciprocal Rank Fusion. Active chunks only."""
from __future__ import annotations
import re
import numpy as np
from .embed import Embedder, content_terms, _stem
from .store import Store


class Retriever:
    def __init__(self, store: Store, emb: Embedder):
        self.store, self.emb = store, emb

    def search(self, question: str, k: int = 6, mode: str = "hybrid") -> list[dict]:
        pool = max(k * 4, 20)
        sem: list[tuple[int, float]] = []
        if mode in ("hybrid", "vector"):
            ids, mat = self.store.all_active_vectors()
            if ids:
                sims = mat @ self.emb.embed([question])[0]
                order = np.argsort(-sims)[:pool]
                sem = [(ids[i], float(sims[i])) for i in order if sims[i] > 0]
        kw: list[int] = []
        if mode in ("hybrid", "keyword"):
            terms = [t for t in dict.fromkeys(re.sub(r"[^a-z0-9]", "", t) for t in content_terms(question)) if t]
            if terms:
                q = " OR ".join(f'"{t}"' for t in terms)
                kw = [r["id"] for r in self.store.fts(q, pool)]
        scores: dict[int, float] = {}
        for rank, (cid, _) in enumerate(sem):
            scores[cid] = scores.get(cid, 0) + 1 / (60 + rank)
        for rank, cid in enumerate(kw):
            scores[cid] = scores.get(cid, 0) + 1 / (60 + rank)
        sim_by_id = dict(sem)
        top = sorted(scores, key=scores.get, reverse=True)[:k]
        out = []
        for cid in top:
            c = self.store.chunk(cid)
            out.append({"chunk_id": cid, "url": c["url"], "title": c["title"], "heading": c["heading"],
                        "kind": c["kind"], "text": c["text"], "image_url": c["image_url"],
                        "score": scores[cid], "cosine": sim_by_id.get(cid, 0.0)})
        return out


def coverage(question: str, hits: list[dict], store: Store | None = None) -> float:
    """IDF-weighted share of the question's content words found in the top evidence.
    A term that appears nowhere in the corpus (e.g. 'student' in 'student discount') carries the most weight, so a
    question that only overlaps on generic words ('membership plans') does not pass the relevance gate."""
    import math
    if store is not None and _unknown_entity(question, store):
        return 0.0
    raw = [re.sub(r"[^a-z0-9]", "", t) for t in content_terms(question)]
    raw = [t for t in dict.fromkeys(raw) if t]
    if not raw:
        return 0.0
    if len(raw) < 2:  # one lonely term is too weak to confirm relevance unless it is in the top article's title/heading
        top = hits[0] if hits else None
        if not top or _stem(raw[0]) not in {_stem(t) for t in content_terms(f"{top['title']} {top['heading']}")}:
            return 0.0
    blob = " ".join(h["text"] for h in hits[:4]).lower()
    blob_terms = {_stem(t) for t in content_terms(blob)}
    n = 1
    if store is not None:
        n = max(store.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], 1)
    got = tot = 0.0
    for t in raw:
        df = 0
        if store is not None:
            try:
                df = store.db.execute("SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH ?", (f'"{t}"',)).fetchone()[0]
            except Exception:
                df = 0
        w = math.log(1 + n / (1 + df))
        tot += w
        if _stem(t) in blob_terms:
            got += w
    return got / tot if tot else 0.0


def _unknown_entity(question: str, store: Store) -> bool:
    """A capitalised mid-sentence word (brand, product, protocol: 'Razorpay', 'Salesforce', 'UPI') that appears nowhere in the
    documentation means the question is about something we have no evidence for, even if the other words match well."""
    for sent in re.split(r"(?<=[.!?])\s+", question):
        for w in re.findall(r"[A-Za-z][A-Za-z0-9]+", sent)[1:]:
            if w[0].isupper():
                try:
                    if store.db.execute("SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH ?", (f'"{w.lower()}"',)).fetchone()[0] == 0:
                        return True
                except Exception:
                    pass
    return False
