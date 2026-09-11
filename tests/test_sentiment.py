import json
from types import SimpleNamespace

from auto_invest.config import Settings
from auto_invest.sentiment import get_scorer
from auto_invest.sentiment.claude_scorer import ClaudeScorer
from auto_invest.sentiment.rule_scorer import RuleScorer, score_text


def test_rule_scorer_signs():
    assert score_text("Acme beats earnings expectations, raises guidance")[0] == 1
    assert score_text("Acme misses revenue estimates, shares fall")[0] == -1
    assert score_text("Acme to present at conference")[0] == 0
    assert score_text("Acme fails to beat expectations")[0] == -1
    out = RuleScorer().score_headlines([{"id": "a", "title": "Acme upgraded by analyst"}])
    assert out[0].score == 1 and 0 < out[0].confidence <= 1


class FakeMessages:
    def __init__(self, payload, raise_exc=False):
        self.payload, self.raise_exc, self.calls = payload, raise_exc, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.raise_exc:
            raise RuntimeError("boom")
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(text=json.dumps(self.payload))])


def test_claude_scorer_parses_and_batches():
    items = [{"id": f"n{i}", "symbol": "AAA", "title": "t", "published": "2025"} for i in range(25)]
    payload = {"scores": [{"id": f"n{i}", "score": 1 if i % 2 else -1, "confidence": 0.8, "reason": "r"} for i in range(25)]}
    fm = FakeMessages(payload)
    sc = ClaudeScorer("k", model="claude-opus-5", client=SimpleNamespace(messages=fm))
    out = sc.score_headlines(items)
    assert len(out) == 25 and out[1].score == 1 and out[0].score == -1
    assert len(fm.calls) == 2 and fm.calls[0]["model"] == "claude-opus-5"
    assert fm.calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_claude_scorer_falls_back_on_error_and_missing_ids():
    items = [{"id": "x", "symbol": "AAA", "title": "Acme beats estimates"}, {"id": "y", "symbol": "AAA", "title": "meh"}]
    sc = ClaudeScorer("k", client=SimpleNamespace(messages=FakeMessages({}, raise_exc=True)))
    out = sc.score_headlines(items)
    assert out[0].score == 1 and out[0].reason.startswith("[fallback]")
    sc = ClaudeScorer("k", client=SimpleNamespace(messages=FakeMessages({"scores": [{"id": "y", "score": 0, "confidence": 0.2, "reason": ""}]})))
    out = sc.score_headlines(items)
    assert out[0].score == 1 and out[1].score == 0  # x missing -> rule fallback, y from model


def test_get_scorer_selection():
    assert isinstance(get_scorer(Settings(_env_file=None, anthropic_api_key=None)), RuleScorer)
    sc = get_scorer(Settings(_env_file=None, anthropic_api_key="k", sentiment_model="claude-sonnet-5"),
                    client=SimpleNamespace(messages=None))
    assert isinstance(sc, ClaudeScorer) and sc.model == "claude-sonnet-5"
