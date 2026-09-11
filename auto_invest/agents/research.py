"""ResearchAgent: news ingestion + sentiment scoring + earnings calendar."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from ..sentiment import get_scorer
from .base import BaseAgent


class ResearchAgent(BaseAgent):
    def __init__(self, repo, provider, settings, interval_s: float = 600, scorer=None, symbols_per_run: int = 25):
        super().__init__("research", interval_s, repo)
        self.provider = provider
        self.settings = settings
        self.scorer = scorer or get_scorer(settings)
        self.symbols_per_run = symbols_per_run
        self._cursor = 0
        self.earnings: dict[str, tuple[date | None, datetime]] = {}

    def symbols(self) -> list[str]:
        wl = [w["symbol"] for w in self.repo.get_watchlist()]
        held = [p["symbol"] for p in self.repo.open_positions()]
        out = []
        for s in held + wl:
            if s not in out:
                out.append(s)
        return out

    def earnings_within(self, symbol: str, days: int) -> bool:
        d = self.earnings.get(symbol, (None, None))[0]
        return d is not None and 0 <= (d - date.today()).days <= days

    def sentiment(self, symbol: str) -> float:
        return self.repo.sentiment_for(symbol)

    def veto(self, symbol: str) -> str | None:
        """Reason string when strongly negative news should block a new long."""
        if self.repo.negative_headlines(symbol, days=3) >= 2:
            return "2+ negative headlines in 3 days"
        s = self.sentiment(symbol)
        if s <= -0.5:
            return f"sentiment {s:.2f}"
        return None

    async def run_once(self) -> str:
        syms = self.symbols()
        if not syms:
            return "no symbols yet"
        batch = syms[self._cursor:self._cursor + self.symbols_per_run]
        if not batch:
            self._cursor = 0
            batch = syms[: self.symbols_per_run]
        self._cursor += len(batch)
        new = 0
        for s in batch:
            try:
                items = self.provider.get_news(s)
                for it in items:
                    it.setdefault("symbol", s)
                new += self.repo.save_news(items)
            except Exception as e:  # noqa: BLE001
                self.log(f"news fetch failed for {s}: {e}", "WARN")
            stale = self.earnings.get(s)
            if stale is None or datetime.now(UTC) - stale[1] > timedelta(days=7):
                try:
                    self.earnings[s] = (self.provider.get_earnings_date(s), datetime.now(UTC))
                except Exception:  # noqa: BLE001
                    self.earnings[s] = (None, datetime.now(UTC))
        pending = self.repo.unscored_news(limit=60)
        scored = 0
        if pending:
            results = self.scorer.score_headlines(pending)
            for r in results:
                self.repo.set_news_score(r.id, r.score, r.confidence, r.reason, getattr(self.scorer, "name", "?"))
            scored = len(results)
        msg = f"{len(batch)} symbols, {new} new headlines, {scored} scored ({getattr(self.scorer, 'name', '?')})"
        if new or scored:
            self.log(msg)
        return msg
