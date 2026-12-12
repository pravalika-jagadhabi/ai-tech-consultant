"""HTML -> normalised Article. Keeps heading structure and the position of every image."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, field
from urllib.parse import urljoin
from bs4 import BeautifulSoup, Tag

NOISE = ["nav", "header", "footer", "aside", "script", "style", "noscript", "form"]
MAIN_SELECTORS = ["article", ".article-body", "#article", "main", "#content", ".content"]


@dataclass
class Section:
    heading: str
    paragraphs: list[str] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)  # {src, alt, context}


@dataclass
class Article:
    url: str
    title: str
    sections: list[Section]
    content_hash: str

    @property
    def text(self) -> str:
        return "\n".join(f"{s.heading}\n" + "\n".join(s.paragraphs) for s in self.sections)


def parse_article(url: str, html: str) -> Article:
    soup = BeautifulSoup(html, "lxml")
    for t in soup.select(",".join(NOISE)):
        t.decompose()
    root = next((soup.select_one(s) for s in MAIN_SELECTORS if soup.select_one(s)), soup.body or soup)
    h1 = root.find("h1") or soup.find("h1")
    title = (h1.get_text(" ", strip=True) if h1 else (soup.title.get_text(strip=True) if soup.title else url))
    sections = [Section(heading=title)]
    for el in root.descendants:
        if not isinstance(el, Tag):
            continue
        if el.name in ("h2", "h3", "h4"):
            sections.append(Section(heading=el.get_text(" ", strip=True)))
        elif el.name in ("p", "pre", "blockquote"):
            txt = el.get_text(" ", strip=True)
            if txt:
                sections[-1].paragraphs.append(txt)
        elif el.name == "li" and not el.find(["p", "li"]):
            txt = el.get_text(" ", strip=True)
            if txt:
                sections[-1].paragraphs.append("- " + txt)
        elif el.name == "tr":
            cells = [c.get_text(" ", strip=True) for c in el.find_all(["th", "td"])]
            if cells:
                sections[-1].paragraphs.append(" | ".join(cells))
        elif el.name == "img" and el.get("src"):
            prev = el.find_previous(["p", "li"])
            sections[-1].images.append({"src": urljoin(url, el["src"]), "alt": el.get("alt", ""),
                                        "context": prev.get_text(" ", strip=True) if prev else ""})
    sections = [s for s in sections if s.paragraphs or s.images]
    h = hashlib.sha256((title + "\n" + "\n".join(f"{s.heading}|{'|'.join(s.paragraphs)}|{[i['src'] for i in s.images]}"
                                                  for s in sections)).encode()).hexdigest()
    return Article(url=url, title=title, sections=sections, content_hash=h)
