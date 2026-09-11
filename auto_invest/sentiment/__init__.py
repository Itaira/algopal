from __future__ import annotations

from ..config import Settings
from .claude_scorer import ClaudeScorer
from .rule_scorer import RuleScorer, ScoredItem

__all__ = ["ClaudeScorer", "RuleScorer", "ScoredItem", "get_scorer"]


def get_scorer(settings: Settings, client=None):
    """Claude when an API key is configured, otherwise the free rule scorer."""
    if settings.anthropic_api_key:
        return ClaudeScorer(settings.anthropic_api_key, model=settings.sentiment_model, client=client)
    return RuleScorer()
