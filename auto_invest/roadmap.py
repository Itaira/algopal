"""The profitability roadmap lives in docs/profitability-roadmap.md as a markdown checklist. This module reads it
for the dashboard and writes checkbox changes back, so the markdown file stays the single source of truth.

Format understood:
    ## Phase N — Title          (any "## " heading starts a phase)
    optional paragraph lines     (the phase's note)
    - [ ] **Item title.** text   (item; continuation lines are indented by two spaces)
    - [x] ...                    (done)
Lines before the first "## " heading are the document intro; a line starting with "**Success criteria" is
returned separately."""
from __future__ import annotations

import re
import threading
from pathlib import Path

ROADMAP_PATH = Path(__file__).resolve().parents[1] / "docs" / "profitability-roadmap.md"
_ITEM = re.compile(r"^- \[( |x|X)\] (.*)$")
_BOLD = re.compile(r"^\*\*(.+?)\*\*\s*(.*)$")
_lock = threading.Lock()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def parse(path: Path = ROADMAP_PATH) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    title, intro, criteria, footer = "", [], "", []
    phases: list[dict] = []
    item: dict | None = None
    para: str | None = None
    for n, raw in enumerate(lines):
        line = raw.rstrip()
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            item = None
            heading = line[3:].strip()
            m = re.match(r"^(Phase\s+\d+)\s*[—–-]\s*(.+)$", heading)
            phases.append(dict(id=_slug(m.group(1)) if m else _slug(heading), label=m.group(1) if m else "",
                               title=m.group(2) if m else heading, note="", items=[]))
            continue
        m = _ITEM.match(line)
        if m and phases:
            body = m.group(2).strip()
            b = _BOLD.match(body)
            item_title = (b.group(1) if b else body).rstrip(".")
            item = dict(id=f"{phases[-1]['id']}--{_slug(item_title)}", title=item_title, text=(b.group(2) if b else ""),
                        done=m.group(1).lower() == "x", line=n)
            phases[-1]["items"].append(item)
            continue
        if item is not None and line.startswith("  ") and line.strip():
            item["text"] = f"{item['text']} {line.strip()}".strip()
            continue
        item = None
        if not phases:
            if not line.strip():
                para = None
            elif line.startswith("**Success criteria"):
                para = "criteria"
                criteria = re.sub(r"^\*\*Success criteria[^*]*\*\*\s*", "", line)
            elif para == "criteria":
                criteria += " " + line.strip()
            else:
                para = "intro"
                intro.append(line.strip())
            continue
        if not line.strip():
            continue
        if phases[-1]["items"]:
            footer.append(line.strip())
        else:
            phases[-1]["note"] = f"{phases[-1]['note']} {line.strip()}".strip()
    for p in phases:
        p["done"] = sum(1 for i in p["items"] if i["done"])
        p["total"] = len(p["items"])
    total = sum(p["total"] for p in phases)
    done = sum(p["done"] for p in phases)
    nxt = next((dict(phase=p["id"], id=i["id"], title=i["title"]) for p in phases for i in p["items"] if not i["done"]), None)
    return dict(title=title, intro=" ".join(intro), criteria=criteria.strip(), footer=" ".join(footer), phases=phases,
                done=done, total=total, next=nxt, path=str(path.name))


def set_done(item_id: str, done: bool, path: Path = ROADMAP_PATH) -> dict:
    """Tick or untick one item in the markdown file. Raises KeyError for an unknown item."""
    with _lock:
        data = parse(path)
        target = next((i for p in data["phases"] for i in p["items"] if i["id"] == item_id), None)
        if target is None:
            raise KeyError(item_id)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        old = lines[target["line"]]
        lines[target["line"]] = re.sub(r"^- \[( |x|X)\]", "- [x]" if done else "- [ ]", old, count=1)
        path.write_text("".join(lines), encoding="utf-8")
    return parse(path)
