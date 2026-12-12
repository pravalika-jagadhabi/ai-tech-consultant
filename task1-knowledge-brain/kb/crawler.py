"""Polite, resumable, incremental ingestion.

Politeness: robots.txt respected, bounded concurrency, delay between requests, Retry-After honoured, exponential backoff.
Resumable: every URL is a row in `pages`; status is committed after each page. Kill it any time, run again, it continues.
Incremental: new / changed (lastmod or content-hash) / removed / failed are the only pages touched.
Idempotent: chunks are replaced in one transaction keyed by URL, never appended."""
from __future__ import annotations
import asyncio, json, random, time
import urllib.robotparser
from dataclasses import dataclass, field, asdict
from xml.etree import ElementTree as ET
import httpx
from .config import Settings
from .store import Store
from .parser import parse_article
from .chunker import chunk_article
from .vision import describe_images
from .embed import Embedder
from .llm import LLM

NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


@dataclass
class Report:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    failed: int = 0
    retried_ok: int = 0
    images_described: int = 0
    errors: list[str] = field(default_factory=list)

    def dict(self):
        return asdict(self)


def parse_sitemap(xml: str) -> list[tuple[str, str | None]]:
    root = ET.fromstring(xml)
    seen: dict[str, str | None] = {}
    for u in root.findall(".//sm:url", NS) or root.findall(".//url"):
        loc = u.find("sm:loc", NS) if u.find("sm:loc", NS) is not None else u.find("loc")
        lm = u.find("sm:lastmod", NS) if u.find("sm:lastmod", NS) is not None else u.find("lastmod")
        if loc is not None and loc.text and loc.text.strip().startswith("http"):
            seen[loc.text.strip()] = lm.text.strip() if lm is not None and lm.text else None
    return list(seen.items())  # dict => duplicates removed


class Crawler:
    def __init__(self, cfg: Settings, store: Store, llm: LLM, emb: Embedder, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg, self.store, self.llm, self.emb, self.transport = cfg, store, llm, emb, transport
        self._last = 0.0
        self._lock = asyncio.Lock()
        self.running = False
        self.progress = {"total": 0, "done": 0}

    async def _polite_get(self, client: httpx.AsyncClient, url: str) -> httpx.Response:
        for attempt in range(1, self.cfg.max_attempts + 1):
            async with self._lock:  # global pacing: at most 1 request start per delay window
                wait = self._last + self.cfg.delay_seconds - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._last = time.monotonic()
            try:
                r = await client.get(url)
                if r.status_code in (429, 500, 502, 503, 504):
                    ra = r.headers.get("retry-after")
                    delay = float(ra) if ra and ra.isdigit() else (2 ** attempt) + random.random()
                    if attempt == self.cfg.max_attempts:
                        r.raise_for_status()
                    await asyncio.sleep(min(delay, 60) if self.cfg.delay_seconds else 0)
                    continue
                r.raise_for_status()  # 4xx (not 429) = permanent: raised, not retried
                return r
            except (httpx.TransportError, httpx.TimeoutException):
                if attempt == self.cfg.max_attempts:
                    raise
                await asyncio.sleep((2 ** attempt) if self.cfg.delay_seconds else 0)
        raise RuntimeError("unreachable")

    async def run(self) -> Report:
        rep = Report()
        self.running = True
        run_id = self.store.db.execute("INSERT INTO runs(started,state) VALUES(?,?)", (time.time(), "running")).lastrowid
        try:
            async with httpx.AsyncClient(headers={"User-Agent": self.cfg.user_agent}, timeout=self.cfg.timeout,
                                         transport=self.transport, follow_redirects=True) as client:
                robots = urllib.robotparser.RobotFileParser()
                try:
                    base = self.cfg.sitemap_url.split("/", 3)
                    rr = await client.get(f"{base[0]}//{base[2]}/robots.txt")
                    robots.parse(rr.text.splitlines() if rr.status_code == 200 else [])
                except Exception:
                    robots.parse([])
                sm = await self._polite_get(client, self.cfg.sitemap_url)
                entries = parse_sitemap(sm.text)
                if self.cfg.page_limit:
                    entries = entries[: self.cfg.page_limit]
                current = {u for u, _ in entries}
                # removed pages: stop appearing in answers immediately
                for row in self.store.active_pages():
                    if row["url"] not in current:
                        self.store.deactivate_url(row["url"])
                        rep.removed += 1
                todo: list[str] = []
                for url, lastmod in entries:
                    row = self.store.page(url)
                    if row is None or not row["active"]:
                        self.store.upsert_page(url, lastmod=lastmod, status="pending", active=1, attempts=0)
                        todo.append(url); rep.added += 1
                    elif row["status"] == "pending" or (row["status"] == "failed" and (row["attempts"] or 0) < 6):
                        todo.append(url)           # resume / retry (give up on pages failing 6 runs in a row)
                    elif row["status"] == "failed":
                        rep.failed += 1
                    elif lastmod is None or lastmod != row["lastmod"]:
                        self.store.upsert_page(url, lastmod=lastmod, status="pending", attempts=0)
                        todo.append(url)           # candidate: content hash decides if it is a real update
                    else:
                        rep.unchanged += 1
                self.progress = {"total": len(todo), "done": 0}
                sem = asyncio.Semaphore(self.cfg.concurrency)

                async def work(url: str):
                    async with sem:
                        if not robots.can_fetch(self.cfg.user_agent, url):
                            self.store.upsert_page(url, status="failed", error="blocked by robots.txt")
                            rep.failed += 1
                            return
                        await self._ingest_one(client, url, rep)
                        self.progress["done"] += 1
                await asyncio.gather(*(work(u) for u in todo))
        finally:
            self.running = False
            self.store.db.execute("UPDATE runs SET finished=?, state=?, report=? WHERE id=?",
                                  (time.time(), "finished", json.dumps(rep.dict()), run_id))
        return rep

    async def _ingest_one(self, client: httpx.AsyncClient, url: str, rep: Report):
        row = self.store.page(url)
        was_failed = row["status"] == "failed"
        had_hash = row["content_hash"]
        self.store.upsert_page(url, attempts=(row["attempts"] or 0) + 1)
        try:
            r = await self._polite_get(client, url)
            art = parse_article(url, r.text)
            if had_hash and art.content_hash == had_hash:       # lastmod moved but content did not
                self.store.upsert_page(url, status="done", error=None)
                rep.unchanged += 1
                return
            imgs = [i for s in art.sections for i in s.images]
            descs = await describe_images(imgs, client, self.store, self.llm, self.cfg.max_images_per_article)
            rep.images_described += len(descs)
            chunks = chunk_article(art, descs)
            vecs = self.emb.embed([c["text"] for c in chunks])
            self.store.replace_chunks(url, chunks, vecs)
            self.store.upsert_page(url, status="done", content_hash=art.content_hash, title=art.title, error=None)
            if had_hash:
                rep.updated += 1
            elif was_failed:
                rep.retried_ok += 1
        except Exception as e:  # failure isolation: record, move on
            self.store.upsert_page(url, status="failed", error=f"{type(e).__name__}: {e}"[:300])
            rep.failed += 1
            rep.errors.append(f"{url}: {type(e).__name__}")
