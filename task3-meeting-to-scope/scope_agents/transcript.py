"""Parse transcripts into turns with stable ids, and split long ones into overlapping chunks."""
from __future__ import annotations
import re
from dataclasses import dataclass

LINE = re.compile(r"^\[(\d+:\d+(?::\d+)?)\]\s*([^:(]+?)\s*\((Client|Consultant)\):\s*(.*)$")


@dataclass
class Turn:
    id: str
    ts: str
    speaker: str
    role: str
    text: str


def parse(text: str, meeting: str) -> list[Turn]:
    turns: list[Turn] = []
    for line in text.splitlines():
        m = LINE.match(line.strip())
        if m:
            turns.append(Turn(f"{meeting}-T{len(turns)+1:03d}", m[1], m[2].strip(), m[3], m[4].strip()))
        elif line.strip() and turns:          # continuation line of previous speaker
            turns[-1].text += " " + line.strip()
    if not turns:
        raise ValueError("no turns found: expected lines like '[00:12] Maria (Client): text'")
    return turns


def chunk(turns: list[Turn], max_chars: int = 6000, overlap_turns: int = 3) -> list[list[Turn]]:
    """Split on turn boundaries (never mid-sentence); repeat the last few turns so context is not lost at the seam."""
    chunks: list[list[Turn]] = []
    cur: list[Turn] = []
    size = 0
    for t in turns:
        if cur and size + len(t.text) > max_chars:
            chunks.append(cur)
            cur = cur[-overlap_turns:]
            size = sum(len(x.text) for x in cur)
        cur.append(t)
        size += len(t.text)
    if cur:
        chunks.append(cur)
    return chunks
