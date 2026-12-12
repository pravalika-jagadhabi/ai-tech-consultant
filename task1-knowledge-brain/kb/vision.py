"""Screenshot understanding. Claude (fast/vision model) describes what the image shows; result cached by image hash.
Without an API key we store alt text only and mark the mode, so nothing pretends to be vision output."""
from __future__ import annotations
import hashlib, re, time
import httpx
from .llm import LLM
from .store import Store

SKIP_TOKENS = {"icon", "icons", "avatar", "sprite", "pixel", "spacer", "emoji", "favicon"}


def is_decorative(src: str) -> bool:
    """Whole filename tokens only ('favicon' in alt text or 'logo-upload.png' must not trigger it)."""
    name = src.split("?")[0].rsplit("/", 1)[-1].lower()
    return bool(SKIP_TOKENS & set(re.split(r"[^a-z0-9]+", name)))
SYSTEM = ("You describe help-center screenshots for a search index. Be concrete: list exact visible UI labels, "
          "buttons, settings names, values and the step being shown, in 2-4 short sentences. "
          "Only state what you can read. If text is blurry or cut off, say 'unclear' instead of guessing.")


async def describe_images(images: list[dict], client: httpx.AsyncClient, store: Store, llm: LLM,
                          limit: int) -> dict[str, str]:
    out: dict[str, str] = {}
    for img in images[:limit * 3]:
        if len(out) >= limit:
            break
        src = img["src"]
        if is_decorative(src):
            continue
        try:
            r = await client.get(src)
            r.raise_for_status()
        except Exception:
            if img.get("alt"):
                out[src] = f"Screenshot (image not retrievable). Alt text: {img['alt']}"
            continue
        sha = hashlib.sha256(r.content).hexdigest()
        row = store.db.execute("SELECT * FROM images WHERE url=?", (src,)).fetchone()
        if row and row["sha256"] == sha and (row["mode"] == "vision" or not llm.available):
            out[src] = row["description"]
            continue
        media = r.headers.get("content-type", "image/png").split(";")[0]
        if llm.available and media in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            try:
                text, _ = llm.complete("fast", SYSTEM,
                                       f"Article context: {img.get('context','')[:300]}\nAlt text: {img.get('alt','')}\nDescribe the screenshot.",
                                       max_tokens=300, image=(r.content, media))
                desc, mode = text.strip(), "vision"
            except Exception as e:  # vision failure must not fail the article
                desc, mode = f"Screenshot. Alt text: {img.get('alt','')} (vision failed: {type(e).__name__})", "alt"
        else:
            desc, mode = f"Screenshot. Alt text: {img.get('alt','') or 'none'} (alt text only, no vision model run)", "alt"
        store.db.execute("INSERT OR REPLACE INTO images VALUES(?,?,?,?,?)", (src, sha, desc, mode, time.time()))
        out[src] = desc
    return out
