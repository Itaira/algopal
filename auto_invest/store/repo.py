"""Typed repository over the ORM. All persistence goes through here."""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .. import clock
from . import models as m
from .db import init_db, make_session_factory

BAR_COLS = ["open", "high", "low", "close", "volume"]


def utcnow() -> datetime:
    return clock.utcnow_naive()


def _naive(ts) -> datetime:
    t = pd.Timestamp(ts)
    if t.tzinfo is not None:
        t = t.tz_convert("UTC").tz_localize(None)
    return t.to_pydatetime()


class Repo:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.Session = make_session_factory(engine)

    @classmethod
    def from_path(cls, path) -> Repo:
        return cls(init_db(path))

    # ---------------- bars ----------------
    def upsert_bars(self, df: pd.DataFrame, symbol: str, interval: str) -> int:
        if df is None or df.empty:
            return 0
        rows = []
        for ts, r in df[BAR_COLS].iterrows():
            if any(math.isnan(float(r[c])) for c in ["open", "high", "low", "close"]):
                continue
            rows.append(
                dict(symbol=symbol, interval=interval, ts=_naive(ts), open=float(r.open),
                     high=float(r.high), low=float(r.low), close=float(r.close),
                     volume=float(r.volume) if not math.isnan(float(r.volume)) else 0.0)
            )
        if not rows:
            return 0
        with self.Session() as s:
            stmt = sqlite_insert(m.Bar).values(rows)
            stmt = stmt.on_conflict_do_update(
                index_elements=["symbol", "interval", "ts"],
                set_={c: getattr(stmt.excluded, c) for c in BAR_COLS},
            )
            s.execute(stmt)
            s.commit()
        return len(rows)

    def get_bars(self, symbol: str, interval: str, start: datetime | None = None,
                 limit: int | None = None) -> pd.DataFrame:
        with self.Session() as s:
            q = select(m.Bar).where(m.Bar.symbol == symbol, m.Bar.interval == interval)
            if start is not None:
                q = q.where(m.Bar.ts >= _naive(start))
            q = q.order_by(m.Bar.ts.desc() if limit else m.Bar.ts.asc())
            if limit:
                q = q.limit(limit)
            rows = s.execute(q).scalars().all()
        if not rows:
            return pd.DataFrame(columns=BAR_COLS, index=pd.DatetimeIndex([], name="ts", tz="UTC"))
        df = pd.DataFrame(
            [(r.ts, r.open, r.high, r.low, r.close, r.volume) for r in rows],
            columns=["ts", *BAR_COLS],
        ).set_index("ts").sort_index()
        df.index = pd.DatetimeIndex(df.index, tz="UTC", name="ts")
        return df

    def last_bar_ts(self, symbol: str, interval: str) -> datetime | None:
        with self.Session() as s:
            q = (select(m.Bar.ts).where(m.Bar.symbol == symbol, m.Bar.interval == interval)
                 .order_by(m.Bar.ts.desc()).limit(1))
            return s.execute(q).scalar_one_or_none()

    def first_bar_ts(self, symbol: str, interval: str) -> datetime | None:
        with self.Session() as s:
            q = (select(m.Bar.ts).where(m.Bar.symbol == symbol, m.Bar.interval == interval)
                 .order_by(m.Bar.ts.asc()).limit(1))
            return s.execute(q).scalar_one_or_none()

    def symbols_with_bars(self, interval: str) -> list[str]:
        with self.Session() as s:
            q = select(m.Bar.symbol).where(m.Bar.interval == interval).distinct()
            return list(s.execute(q).scalars().all())

    # ---------------- settings ----------------
    def set_setting(self, key: str, value: Any) -> None:
        with self.Session() as s:
            s.merge(m.Setting(key=key, value_json=json.dumps(value)))
            s.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.Session() as s:
            row = s.get(m.Setting, key)
            return json.loads(row.value_json) if row else default

    # ---------------- universe / watchlist ----------------
    def set_universe(self, members: list[dict]) -> None:
        with self.Session() as s:
            s.execute(delete(m.UniverseMember))
            s.add_all([m.UniverseMember(**{k: v for k, v in mem.items()
                                          if k in ("symbol", "name", "sector", "is_etf")})
                       for mem in members])
            s.commit()

    def get_universe(self) -> list[dict]:
        with self.Session() as s:
            rows = s.execute(select(m.UniverseMember)).scalars().all()
            return [dict(symbol=r.symbol, name=r.name, sector=r.sector, is_etf=r.is_etf) for r in rows]

    def set_watchlist(self, items: list[dict]) -> None:
        now = utcnow()
        with self.Session() as s:
            s.execute(delete(m.WatchlistItem))
            s.add_all([m.WatchlistItem(updated=now, **it) for it in items])
            s.commit()

    def get_watchlist(self) -> list[dict]:
        with self.Session() as s:
            rows = s.execute(select(m.WatchlistItem).order_by(m.WatchlistItem.rank)).scalars().all()
            return [dict(symbol=r.symbol, rank=r.rank, score=r.score, adv=r.adv, atr_pct=r.atr_pct,
                         momentum=r.momentum, rvol=r.rvol, updated=r.updated.isoformat()) for r in rows]

    # ---------------- logs ----------------
    def add_log(self, agent: str, message: str, level: str = "INFO") -> None:
        with self.Session() as s:
            s.add(m.AgentLog(ts=utcnow(), agent=agent, level=level, message=message[:4000]))
            s.commit()

    def latest_logs(self, n: int = 100, agent: str | None = None, level: str | None = None) -> list[dict]:
        with self.Session() as s:
            q = select(m.AgentLog).order_by(m.AgentLog.id.desc()).limit(n)
            if agent:
                q = q.where(m.AgentLog.agent == agent)
            if level:
                q = q.where(m.AgentLog.level == level.upper())
            rows = s.execute(q).scalars().all()
            return [dict(id=r.id, ts=r.ts.isoformat(), agent=r.agent, level=r.level, message=r.message)
                    for r in reversed(rows)]

    def add_agent_run(self, agent: str, started: datetime, ok: bool, message: str = "") -> None:
        with self.Session() as s:
            s.add(m.AgentRun(agent=agent, started=started, finished=utcnow(), ok=ok, message=message[:2000]))
            s.commit()

    # ---------------- equity ----------------
    def add_equity_snapshot(self, equity: float, cash: float, day_pnl: float, drawdown: float) -> None:
        with self.Session() as s:
            s.add(m.EquitySnapshot(ts=utcnow(), equity=equity, cash=cash, day_pnl=day_pnl, drawdown=drawdown))
            s.commit()

    def equity_curve(self, limit: int = 5000) -> list[dict]:
        with self.Session() as s:
            rows = s.execute(select(m.EquitySnapshot).order_by(m.EquitySnapshot.id.desc()).limit(limit)).scalars().all()
            return [dict(ts=r.ts.isoformat(), equity=r.equity, cash=r.cash, day_pnl=r.day_pnl,
                         drawdown=r.drawdown) for r in reversed(rows)]

    def peak_equity(self) -> float | None:
        with self.Session() as s:
            from sqlalchemy import func
            return s.execute(select(func.max(m.EquitySnapshot.equity))).scalar_one_or_none()

    def day_start_equity(self, day: datetime | None = None) -> float | None:
        day = (day or utcnow()).date()
        with self.Session() as s:
            q = (select(m.EquitySnapshot.equity)
                 .where(m.EquitySnapshot.ts >= datetime(day.year, day.month, day.day))
                 .order_by(m.EquitySnapshot.id.asc()).limit(1))
            return s.execute(q).scalar_one_or_none()

    # ---------------- signals ----------------
    def save_signal(self, strategy: str, symbol: str, ts, side: str, entry: float, stop: float,
                    target: float | None, strength: float, meta: dict | None = None, acted=False) -> int:
        with self.Session() as s:
            row = m.SignalRow(strategy=strategy, symbol=symbol, ts=_naive(ts), side=side, entry=entry,
                              stop=stop, target=target, strength=strength, acted=acted,
                              meta_json=json.dumps(meta or {}, default=str))
            s.add(row)
            s.commit()
            return row.id

    def recent_signals(self, n: int = 100, strategy: str | None = None) -> list[dict]:
        with self.Session() as s:
            q = select(m.SignalRow).order_by(m.SignalRow.id.desc()).limit(n)
            if strategy:
                q = q.where(m.SignalRow.strategy == strategy)
            rows = s.execute(q).scalars().all()
            return [dict(id=r.id, strategy=r.strategy, symbol=r.symbol, ts=r.ts.isoformat(), side=r.side,
                         entry=r.entry, stop=r.stop, target=r.target, strength=r.strength, acted=r.acted,
                         meta=json.loads(r.meta_json)) for r in rows]

    # ---------------- orders ----------------
    def save_order(self, **fields) -> str:
        oid = fields.pop("id", None) or uuid.uuid4().hex[:16]
        fields.setdefault("created", utcnow())
        fields.setdefault("status", "new")
        with self.Session() as s:
            s.add(m.OrderRow(id=oid, **fields))
            s.commit()
        return oid

    def update_order(self, oid: str, **fields) -> None:
        with self.Session() as s:
            s.execute(update(m.OrderRow).where(m.OrderRow.id == oid).values(**fields))
            s.commit()

    def orders(self, status: str | None = None, n: int = 200) -> list[dict]:
        with self.Session() as s:
            q = select(m.OrderRow).order_by(m.OrderRow.created.desc()).limit(n)
            if status:
                q = q.where(m.OrderRow.status == status)
            rows = s.execute(q).scalars().all()
            return [self._order_dict(r) for r in rows]

    @staticmethod
    def _order_dict(r: m.OrderRow) -> dict:
        return dict(id=r.id, broker_id=r.broker_id, strategy=r.strategy, symbol=r.symbol, side=r.side,
                    qty=r.qty, order_type=r.order_type, limit_price=r.limit_price, stop_price=r.stop_price,
                    take_profit=r.take_profit, status=r.status, created=r.created.isoformat(),
                    filled_qty=r.filled_qty, filled_price=r.filled_price,
                    filled_at=r.filled_at.isoformat() if r.filled_at else None, parent_id=r.parent_id,
                    role=r.role, commission=r.commission)

    # ---------------- positions ----------------
    def upsert_position(self, symbol: str, strategy: str, qty: int, avg_price: float, stop: float,
                        target: float | None, opened: datetime | None = None, highest: float | None = None,
                        meta: dict | None = None, bars_held: int | None = None) -> int:
        with self.Session() as s:
            row = s.execute(select(m.PositionRow).where(m.PositionRow.symbol == symbol,
                                                        m.PositionRow.strategy == strategy,
                                                        m.PositionRow.closed.is_(None))).scalar_one_or_none()
            if row is None:
                row = m.PositionRow(symbol=symbol, strategy=strategy, qty=qty, avg_price=avg_price, stop=stop,
                                    target=target, opened=opened or utcnow(), highest=highest or avg_price,
                                    meta_json=json.dumps(meta or {}, default=str), bars_held=bars_held or 0)
                s.add(row)
            else:
                row.qty, row.avg_price, row.stop, row.target = qty, avg_price, stop, target
                if highest is not None:
                    row.highest = highest
                if meta is not None:
                    row.meta_json = json.dumps(meta, default=str)
                if bars_held is not None:
                    row.bars_held = bars_held
            s.commit()
            return row.id

    def close_position(self, symbol: str, strategy: str, exit_price: float, reason: str,
                       commission: float = 0.0) -> float | None:
        """Close the row. realized_pnl is after costs when the broker reports them: the exit `commission` and the
        entry commission stored in meta['entry_commission'] (SimBroker) are subtracted, as in the backtester."""
        with self.Session() as s:
            row = s.execute(select(m.PositionRow).where(m.PositionRow.symbol == symbol,
                                                        m.PositionRow.strategy == strategy,
                                                        m.PositionRow.closed.is_(None))).scalar_one_or_none()
            if row is None:
                return None
            row.closed = utcnow()
            row.exit_price = exit_price
            row.exit_reason = reason
            meta = json.loads(row.meta_json or "{}")
            row.realized_pnl = ((exit_price - row.avg_price) * row.qty + float(meta.get("realized_partial", 0.0))
                                - commission - float(meta.get("entry_commission", 0.0)))
            s.commit()
            return row.realized_pnl

    def open_positions(self, strategy: str | None = None) -> list[dict]:
        with self.Session() as s:
            q = select(m.PositionRow).where(m.PositionRow.closed.is_(None))
            if strategy:
                q = q.where(m.PositionRow.strategy == strategy)
            return [self._pos_dict(r) for r in s.execute(q).scalars().all()]

    def reduce_position(self, symbol: str, strategy: str, qty: int, exit_price: float, reason: str,
                        commission: float = 0.0) -> float | None:
        """Sell part of an open position; records the realized slice in meta['partials'] and closes the row when
        qty reaches zero. Returns realized P&L of the slice."""
        with self.Session() as s:
            row = s.execute(select(m.PositionRow).where(m.PositionRow.symbol == symbol,
                                                        m.PositionRow.strategy == strategy,
                                                        m.PositionRow.closed.is_(None))).scalar_one_or_none()
            if row is None or qty <= 0:
                return None
            qty = min(qty, row.qty)
            pnl = (exit_price - row.avg_price) * qty - commission
            meta = json.loads(row.meta_json or "{}")
            partials = meta.get("partials", [])
            partials.append(dict(qty=qty, price=exit_price, pnl=pnl, reason=reason, ts=utcnow().isoformat()))
            meta["partials"] = partials
            meta["realized_partial"] = float(meta.get("realized_partial", 0.0) + pnl)
            row.meta_json = json.dumps(meta, default=str)
            row.qty -= qty
            if row.qty <= 0:
                row.closed = utcnow()
                row.exit_price = exit_price
                row.exit_reason = reason
                row.realized_pnl = meta["realized_partial"] - float(meta.get("entry_commission", 0.0))
            s.commit()
            return pnl

    def closed_positions_today(self, strategy: str | None = None, day_start: datetime | None = None) -> list[dict]:
        day_start = day_start or utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        with self.Session() as s:
            q = select(m.PositionRow).where(m.PositionRow.closed.is_not(None), m.PositionRow.closed >= day_start)
            if strategy:
                q = q.where(m.PositionRow.strategy == strategy)
            return [self._pos_dict(r) for r in s.execute(q).scalars().all()]

    def positions_opened_today(self, strategy: str, day_start: datetime | None = None) -> int:
        day_start = day_start or utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        with self.Session() as s:
            from sqlalchemy import func
            q = select(func.count(m.PositionRow.id)).where(m.PositionRow.strategy == strategy,
                                                           m.PositionRow.opened >= day_start)
            return int(s.execute(q).scalar_one() or 0)

    def open_positions_symbol(self, symbol: str) -> list[dict]:
        with self.Session() as s:
            q = select(m.PositionRow).where(m.PositionRow.closed.is_(None), m.PositionRow.symbol == symbol)
            return [self._pos_dict(r) for r in s.execute(q).scalars().all()]

    def closed_positions(self, strategy: str | None = None, n: int = 500) -> list[dict]:
        with self.Session() as s:
            q = select(m.PositionRow).where(m.PositionRow.closed.is_not(None)).order_by(m.PositionRow.closed.desc()).limit(n)
            if strategy:
                q = q.where(m.PositionRow.strategy == strategy)
            return [self._pos_dict(r) for r in s.execute(q).scalars().all()]

    @staticmethod
    def _pos_dict(r: m.PositionRow) -> dict:
        return dict(id=r.id, symbol=r.symbol, strategy=r.strategy, qty=r.qty, avg_price=r.avg_price, stop=r.stop,
                    target=r.target, opened=r.opened.isoformat(), closed=r.closed.isoformat() if r.closed else None,
                    exit_price=r.exit_price, exit_reason=r.exit_reason, realized_pnl=r.realized_pnl,
                    highest=r.highest, bars_held=r.bars_held, meta=json.loads(r.meta_json))

    # ---------------- news / sentiment ----------------
    @staticmethod
    def news_id(url: str) -> str:
        return hashlib.sha1(url.encode()).hexdigest()[:40]

    def save_news(self, items: list[dict]) -> int:
        new = 0
        with self.Session() as s:
            for it in items:
                nid = self.news_id(it["url"])
                if s.get(m.NewsItem, nid):
                    continue
                s.add(m.NewsItem(id=nid, symbol=it["symbol"], title=it["title"][:1000], url=it["url"],
                                 published=_naive(it["published"]), source=it.get("source", "")))
                new += 1
            s.commit()
        return new

    def unscored_news(self, limit: int = 40) -> list[dict]:
        with self.Session() as s:
            rows = s.execute(select(m.NewsItem).where(m.NewsItem.score.is_(None))
                             .order_by(m.NewsItem.published.desc()).limit(limit)).scalars().all()
            return [dict(id=r.id, symbol=r.symbol, title=r.title, url=r.url,
                         published=r.published.isoformat(), source=r.source) for r in rows]

    def set_news_score(self, nid: str, score: int, confidence: float, reason: str, scorer: str) -> None:
        with self.Session() as s:
            s.execute(update(m.NewsItem).where(m.NewsItem.id == nid)
                      .values(score=score, confidence=confidence, reason=reason[:500], scorer=scorer,
                              scored_at=utcnow()))
            s.commit()

    def recent_news(self, n: int = 50, symbol: str | None = None) -> list[dict]:
        with self.Session() as s:
            q = select(m.NewsItem).order_by(m.NewsItem.published.desc()).limit(n)
            if symbol:
                q = q.where(m.NewsItem.symbol == symbol)
            rows = s.execute(q).scalars().all()
            return [dict(id=r.id, symbol=r.symbol, title=r.title, url=r.url, published=r.published.isoformat(),
                         source=r.source, score=r.score, confidence=r.confidence, reason=r.reason,
                         scorer=r.scorer) for r in rows]

    def sentiment_for(self, symbol: str, decay_days: float = 3.0, now: datetime | None = None) -> float:
        """Confidence-weighted mean score with exponential time decay. 0 when no scored news."""
        now = now or utcnow()
        since = now - timedelta(days=decay_days * 4)
        with self.Session() as s:
            rows = s.execute(select(m.NewsItem).where(m.NewsItem.symbol == symbol, m.NewsItem.score.is_not(None),
                                                      m.NewsItem.published >= since)).scalars().all()
        if not rows:
            return 0.0
        num = den = 0.0
        for r in rows:
            age_days = max(0.0, (now - r.published).total_seconds() / 86400)
            w = math.exp(-age_days / decay_days) * (r.confidence if r.confidence is not None else 1.0)
            num += w * r.score
            den += w
        return num / den if den else 0.0

    def negative_headlines(self, symbol: str, days: int = 3, now: datetime | None = None) -> int:
        now = now or utcnow()
        with self.Session() as s:
            rows = s.execute(select(m.NewsItem).where(m.NewsItem.symbol == symbol, m.NewsItem.score == -1,
                                                      m.NewsItem.published >= now - timedelta(days=days))).scalars().all()
            return len(rows)

    # ---------------- forecasts / backtests ----------------
    def save_forecast(self, symbol: str, kind: str, payload: dict) -> None:
        with self.Session() as s:
            row = s.execute(select(m.ForecastRow).where(m.ForecastRow.symbol == symbol,
                                                        m.ForecastRow.kind == kind)).scalar_one_or_none()
            if row is None:
                s.add(m.ForecastRow(symbol=symbol, kind=kind, ts=utcnow(), payload_json=json.dumps(payload, default=str)))
            else:
                row.ts, row.payload_json = utcnow(), json.dumps(payload, default=str)
            s.commit()

    def get_forecast(self, symbol: str, kind: str) -> dict | None:
        with self.Session() as s:
            row = s.execute(select(m.ForecastRow).where(m.ForecastRow.symbol == symbol,
                                                        m.ForecastRow.kind == kind)).scalar_one_or_none()
            return json.loads(row.payload_json) | {"ts": row.ts.isoformat()} if row else None

    def save_backtest(self, strategy: str, payload: dict) -> None:
        with self.Session() as s:
            s.add(m.BacktestRow(strategy=strategy, ts=utcnow(), payload_json=json.dumps(payload, default=str)))
            s.commit()

    def get_backtests(self) -> list[dict]:
        """Latest result per strategy."""
        with self.Session() as s:
            rows = s.execute(select(m.BacktestRow).order_by(m.BacktestRow.id.desc())).scalars().all()
        out: dict[str, dict] = {}
        for r in rows:
            if r.strategy not in out:
                out[r.strategy] = json.loads(r.payload_json) | {"ts": r.ts.isoformat(), "strategy": r.strategy}
        return list(out.values())
