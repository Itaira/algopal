"""Tests for MassiveProvider: rate limiting, pagination, RTH filtering, 429 backoff, resumable backfill.
No network access — HTTP is mocked via a fake `requests.Session`."""
from __future__ import annotations

import itertools
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from auto_invest.data.massive_provider import MassiveProvider, MassiveRateLimiter, restrict_to_regular_hours
from auto_invest.store.repo import Repo

NY = ZoneInfo("America/New_York")


def _bar(ts_ms: int, o=100.0, h=101.0, l=99.0, c=100.5, v=1000.0) -> dict:
    return {"t": ts_ms, "o": o, "h": h, "l": l, "c": c, "v": v}


def _et_ms(d: date, hh: int, mm: int) -> int:
    """Epoch ms for an America/New_York wall-clock time on date `d` (DST-safe)."""
    return int(datetime(d.year, d.month, d.day, hh, mm, tzinfo=NY).timestamp() * 1000)


def _recent_weekday(d: date) -> date:
    while d.weekday() >= 5:  # roll weekends back to Friday
        d -= timedelta(days=1)
    return d


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, headers=None):
        self.status_code = status_code
        self._json = json_data or {}
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400 and self.status_code != 429:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


class FakeSession:
    """Replays a queue of canned responses per call, recording every request made."""

    def __init__(self, responses: list[FakeResponse]):
        self.responses = list(responses)
        self.calls: list[tuple[str, dict | None]] = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append((url, params))
        assert headers["Authorization"] == "Bearer test-key"
        return self.responses.pop(0)


def _repo() -> Repo:
    return Repo.from_path(":memory:")


# -------- rate limiter --------

def test_rate_limiter_sleeps_when_over_budget(monkeypatch):
    limiter = MassiveRateLimiter(max_per_minute=2, window_s=60.0)
    times = itertools.chain([0.0, 0.0, 0.0, 10.0], itertools.repeat(10.0))
    monkeypatch.setattr("time.monotonic", lambda: next(times))
    sleeps = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))
    limiter.wait()
    limiter.wait()
    limiter.wait()  # third call within the window must sleep
    assert len(sleeps) == 1
    assert sleeps[0] == pytest.approx(60.05, abs=0.01)


# -------- RTH filtering --------

def test_restrict_to_regular_hours_drops_extended_hours_and_weekends():
    monday = _recent_weekday(date(2026, 6, 1))  # 2026-06-01 is a Monday
    saturday = monday + timedelta(days=5)
    idx = pd.DatetimeIndex([
        datetime(monday.year, monday.month, monday.day, 4, 0, tzinfo=NY),   # pre-market
        datetime(monday.year, monday.month, monday.day, 9, 30, tzinfo=NY),  # RTH open
        datetime(monday.year, monday.month, monday.day, 16, 5, tzinfo=NY),  # post-market
        datetime(saturday.year, saturday.month, saturday.day, 10, 0, tzinfo=NY),  # weekend
    ]).tz_convert("UTC")
    df = pd.DataFrame({"open": [1, 2, 3, 4], "high": [1, 2, 3, 4], "low": [1, 2, 3, 4], "close": [1, 2, 3, 4],
                       "volume": [1, 2, 3, 4]}, index=idx)
    out = restrict_to_regular_hours(df)
    assert len(out) == 1
    assert out["close"].iloc[0] == 2


# -------- fetch_range: pagination + auth --------

def test_fetch_range_follows_next_url_and_filters_rth():
    d1, d2 = date(2026, 6, 1), date(2026, 6, 2)
    page1 = FakeResponse(200, {
        "status": "OK",
        "results": [_bar(_et_ms(d1, 9, 30)), _bar(_et_ms(d1, 4, 0))],  # one RTH, one pre-market
        "next_url": "https://api.massive.com/v2/aggs/ticker/AAPL/range/5/minute/next?cursor=abc",
    })
    page2 = FakeResponse(200, {
        "status": "OK",
        "results": [_bar(_et_ms(d2, 9, 30))],
    })
    session = FakeSession([page1, page2])
    provider = MassiveProvider(_repo(), api_key="test-key", session=session)
    df = provider.fetch_range("AAPL", d1, d2)
    assert len(df) == 2  # the pre-market bar was dropped
    assert len(session.calls) == 2
    # first call carries the query params; the second follows next_url with no extra params
    assert session.calls[0][1] is not None
    assert session.calls[1][0] == page1._json["next_url"]
    assert session.calls[1][1] is None


def test_get_retries_on_429_then_succeeds(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    d1 = date(2026, 6, 1)
    responses = [
        FakeResponse(429, {}, headers={"Retry-After": "1"}),
        FakeResponse(200, {"status": "OK", "results": [_bar(_et_ms(d1, 9, 30))]}),
    ]
    session = FakeSession(responses)
    provider = MassiveProvider(_repo(), api_key="test-key", session=session)
    df = provider.fetch_range("AAPL", d1, d1)
    assert len(df) == 1
    assert len(session.calls) == 2


def test_get_raises_without_api_key():
    provider = MassiveProvider(_repo(), api_key=None, session=FakeSession([]))
    with pytest.raises(RuntimeError):
        provider.fetch_range("AAPL", date(2026, 6, 1), date(2026, 6, 1))


# -------- backfill: resumable, upserts into the shared "5m" bar cache --------

def test_backfill_writes_to_shared_bar_cache_and_is_resumable(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    repo = _repo()
    today = _recent_weekday(date.today())
    response = FakeResponse(200, {"status": "OK", "results": [
        _bar(_et_ms(today, 9, 30)), _bar(_et_ms(today, 9, 35)),
    ]})
    session = FakeSession([response])
    provider = MassiveProvider(repo, api_key="test-key", session=session)

    stats = provider.backfill(["AAPL"], years=0.01, coverage_days=0)
    assert stats["AAPL"]["rows_written"] == 2
    assert not stats["AAPL"]["skipped"]
    # bars land in the same table/interval yfinance's 5-minute cache uses
    cached = repo.get_bars("AAPL", "5m")
    assert len(cached) == 2

    # rerunning with a cache that already covers the (tiny) requested window makes no HTTP calls
    session2 = FakeSession([])
    provider2 = MassiveProvider(repo, api_key="test-key", session=session2)
    stats2 = provider2.backfill(["AAPL"], years=0.01, coverage_days=30)
    assert stats2["AAPL"]["skipped"]
    assert stats2["AAPL"]["rows_written"] == 0
    assert session2.calls == []


def test_write_bars_chunks_large_frames(monkeypatch):
    """A single multi-thousand-row upsert would exceed SQLite's default bound parameter limit; _write_bars
    must split it into several upsert_bars calls."""
    repo = _repo()
    provider = MassiveProvider(repo, api_key="test-key", session=FakeSession([]))
    idx = pd.date_range("2026-06-01", periods=1200, freq="5min", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}, index=idx)
    calls = []
    real_upsert = repo.upsert_bars

    def counting_upsert(chunk, symbol, interval):
        calls.append(len(chunk))
        return real_upsert(chunk, symbol, interval)

    monkeypatch.setattr(repo, "upsert_bars", counting_upsert)
    written = provider._write_bars(df, "AAPL", "5m", chunk_size=500)
    assert written == 1200
    assert calls == [500, 500, 200]
    assert len(repo.get_bars("AAPL", "5m")) == 1200


def test_get_intraday_falls_back_to_yfinance_when_not_5m(monkeypatch):
    repo = _repo()
    provider = MassiveProvider(repo, api_key="test-key", session=FakeSession([]))
    called = {}

    def fake_get_intraday(symbols, interval="5m", days=30):
        called["args"] = (symbols, interval, days)
        return {s: pd.DataFrame() for s in symbols}

    monkeypatch.setattr(provider._yf, "get_intraday", fake_get_intraday)
    provider.get_intraday(["AAPL"], interval="1m", days=7)
    assert called["args"] == (["AAPL"], "1m", 7)
