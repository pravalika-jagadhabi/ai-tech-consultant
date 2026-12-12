"""Heading-first chunking. Every chunk carries title + heading so it is understandable alone."""
from __future__ import annotations
from .parser import Article

MAX_CHARS = 900


def chunk_article(a: Article, image_descriptions: dict[str, str]) -> list[dict]:
    out: list[dict] = []
    i = 0
    for s in a.sections:
        buf: list[str] = []
        size = 0
        groups: list[str] = []
        for p in s.paragraphs:
            if size + len(p) > MAX_CHARS and buf:
                groups.append("\n".join(buf))
                buf = [buf[-1]] if not buf[-1].startswith("- ") and len(buf[-1]) < 300 else []  # 1-paragraph overlap
                size = sum(len(x) for x in buf)
            buf.append(p)
            size += len(p)
        if buf:
            groups.append("\n".join(buf))
        for g in groups:
            out.append({"idx": i, "kind": "text", "title": a.title, "heading": s.heading,
                        "text": f"{a.title} > {s.heading}\n{g}"})
            i += 1
        for img in s.images:
            desc = image_descriptions.get(img["src"])
            if desc:
                out.append({"idx": i, "kind": "image", "title": a.title, "heading": s.heading,
                            "image_url": img["src"],
                            "text": f"{a.title} > {s.heading} [screenshot]\n{desc}"})
                i += 1
    return out
