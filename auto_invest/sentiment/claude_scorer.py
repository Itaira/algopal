"""Claude-based headline scorer. Batches headlines, asks for structured JSON, caches the fixed system
prompt, and falls back to the rule scorer on any error. See docs/research.md section 7: sentiment is a
filter/tilt, not a standalone signal."""
from __future__ import annotations

import json
import logging

from .rule_scorer import RuleScorer, ScoredItem

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a sell-side equity news analyst scoring headlines for a systematic trading desk.
For each headline, decide the likely effect on the named stock's price over the next 1-5 trading days.

Score: 1 = clearly positive (beats, raised guidance, approvals, buybacks, upgrades, strong demand),
-1 = clearly negative (misses, cut guidance, probes, lawsuits, downgrades, recalls, dilution),
0 = neutral, ambiguous, generic market commentary, or already-priced-in noise.
Confidence: 0.0-1.0. Be conservative: most headlines are 0. Only use +/-1 when the headline itself is a
material, company-specific event. Reason: at most 12 words.

Respond ONLY with a JSON object: {"scores": [{"id": "<id>", "score": -1|0|1, "confidence": <float>, "reason": "<text>"}, ...]}
Include every id exactly once."""

SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "score": {"type": "integer", "enum": [-1, 0, 1]},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "score", "confidence", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["scores"],
    "additionalProperties": False,
}


class ClaudeScorer:
    name = "claude"

    def __init__(self, api_key: str, model: str = "claude-opus-5", batch_size: int = 20, client=None):
        self.model = model
        self.batch_size = batch_size
        self.fallback = RuleScorer()
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key)
        self.client = client

    def _call(self, items: list[dict]) -> list[ScoredItem]:
        lines = [f'- id={it["id"]} | {it.get("symbol", "")} | {it.get("published", "")} | {it["title"]}' for it in items]
        user = "Score these headlines:\n" + "\n".join(lines)
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=2048,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        )
        if getattr(resp, "stop_reason", None) == "refusal":
            raise RuntimeError("model refused")
        text = "".join(getattr(b, "text", "") for b in resp.content)
        data = json.loads(text)
        by_id = {s["id"]: s for s in data["scores"]}
        out = []
        for it in items:
            s = by_id.get(it["id"])
            if s is None:
                r = self.fallback.score_headlines([it])[0]
                out.append(r)
            else:
                out.append(ScoredItem(id=it["id"], score=int(max(-1, min(1, s["score"]))),
                                      confidence=float(max(0.0, min(1.0, s["confidence"]))),
                                      reason=str(s.get("reason", ""))[:200]))
        return out

    def score_headlines(self, items: list[dict]) -> list[ScoredItem]:
        out: list[ScoredItem] = []
        for i in range(0, len(items), self.batch_size):
            batch = items[i:i + self.batch_size]
            try:
                out.extend(self._call(batch))
            except Exception as e:  # noqa: BLE001
                log.warning("Claude scoring failed (%s); falling back to rule scorer for %d items", e, len(batch))
                for r in self.fallback.score_headlines(batch):
                    r.reason = f"[fallback] {r.reason}"
                    out.append(r)
        return out
