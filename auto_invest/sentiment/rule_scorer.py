"""Free lexicon-based headline scorer (fallback when no Anthropic key). Returns -1/0/+1 per headline."""
from __future__ import annotations

import re
from dataclasses import dataclass

POSITIVE = {
    "beat", "beats", "tops", "surge", "surges", "soars", "jumps", "rally", "rallies", "record", "upgrade",
    "upgraded", "outperform", "raises guidance", "raised guidance", "buyback", "dividend increase", "strong",
    "growth", "profit", "profits", "wins", "approval", "approved", "partnership", "expands", "exceeds",
    "bullish", "breakout", "all-time high", "accelerates", "boosts", "boost", "gains", "positive",
}
NEGATIVE = {
    "miss", "misses", "missed", "falls", "fall", "plunge", "plunges", "tumbles", "slump", "slumps", "drops",
    "downgrade", "downgraded", "underperform", "cuts guidance", "cut guidance", "lowers guidance", "lawsuit",
    "probe", "investigation", "recall", "layoffs", "bankruptcy", "default", "fraud", "sec charges", "warning",
    "warns", "weak", "loss", "losses", "decline", "declines", "bearish", "breakdown", "halted", "delisted",
    "negative", "disappoints", "disappointing", "fine", "fined", "penalty", "outage", "breach", "hack",
}
_NEGATORS = {"not", "no", "never", "despite", "fails to", "failed to"}


@dataclass
class ScoredItem:
    id: str
    score: int          # -1 | 0 | 1
    confidence: float   # 0..1
    reason: str


def score_text(text: str) -> tuple[int, float, str]:
    t = " " + re.sub(r"[^a-z0-9\- ]+", " ", text.lower()) + " "
    pos = [w for w in POSITIVE if re.search(rf"\b{re.escape(w)}\b", t)]
    neg = [w for w in NEGATIVE if re.search(rf"\b{re.escape(w)}\b", t)]
    negated = any(re.search(rf"\b{re.escape(n)}\b", t) for n in _NEGATORS)
    net = len(pos) - len(neg)
    if negated and net != 0:
        net = -net  # crude negation flip ("fails to beat")
    if net > 0:
        return 1, min(1.0, 0.4 + 0.2 * abs(net)), f"positive terms: {', '.join(pos[:3])}"
    if net < 0:
        return -1, min(1.0, 0.4 + 0.2 * abs(net)), f"negative terms: {', '.join(neg[:3])}"
    return 0, 0.3, "no strong sentiment terms"


class RuleScorer:
    name = "rule"

    def score_headlines(self, items: list[dict]) -> list[ScoredItem]:
        out = []
        for it in items:
            s, c, r = score_text(it.get("title", ""))
            out.append(ScoredItem(id=it["id"], score=s, confidence=c, reason=r))
        return out
