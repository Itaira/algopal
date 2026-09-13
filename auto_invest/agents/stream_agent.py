"""StreamAgent: keeps the 1-minute bar stream fresh every fast tick, pushes the latest prices into the
SimBroker (so stops, targets and buy-stop entries fill intrabar) and cancels stale entry orders."""
from __future__ import annotations

from datetime import datetime

from .. import clock
from ..broker.sim import SimBroker
from .base import BaseAgent
from .market_hours import is_market_open, minutes_to_close, session_date


class StreamAgent(BaseAgent):
    def __init__(self, orch, interval_s: float = 5.0):
        super().__init__("stream", interval_s, orch.repo)
        self.orch = orch

    async def run_once(self) -> str:
        stream = self.orch.stream
        held = [p["symbol"] for p in self.repo.open_positions()]
        stream.subscribe(held)
        if not is_market_open() and stream.last_update is not None:
            cancelled = await self._cancel_stale_entries()
            return "market closed" + (f", {cancelled} expired entries cancelled" if cancelled else "")
        await stream.update()
        prices = {s: stream.last_price(s) for s in stream.subscribed}
        prices = {s: p for s, p in prices.items() if p}
        self.orch.prices.update(prices)
        fills = []
        if isinstance(self.orch.broker, SimBroker) and prices:
            fills = self.orch.broker.set_prices(prices) + self.orch.broker.process_working_orders()
        for f in fills:
            self.log(f"{f.role.upper()} {f.request.side} {f.filled_qty} {f.request.symbol} @ {f.filled_price:.2f} ({f.request.strategy})")
        cancelled = await self._cancel_stale_entries()
        return f"{len(stream.subscribed)} symbols, {len(fills)} fills, {cancelled} stale entries cancelled"

    async def _cancel_stale_entries(self) -> int:
        """Intraday buy-stops expire after entry_valid_bars minutes or 30 minutes before the close. Daily bots'
        buy-stops are day orders: valid for the whole session they were placed in (the backtester's next bar),
        cancelled once it has closed."""
        n = 0
        now = clock.now()
        late = minutes_to_close() <= 30    # from 15:30 ET, or 12:30 on an early-close day
        today = session_date()
        for o in await self.orch.broker.get_open_orders():
            if o.role != "entry" or o.request.order_type != "stop":
                continue
            valid = o.request.meta.get("entry_valid_bars")
            created = o.request.meta.get("created_at")
            if o.request.meta.get("timeframe") == "daily":
                placed = session_date(datetime.fromisoformat(created)) if created else today
                expired = placed < today or (placed == today and not is_market_open() and minutes_to_close() <= 0)
                if expired and await self.orch.broker.cancel(o.id):
                    n += 1
                    self.log(f"day order expired: {o.request.symbol} ({o.request.strategy})")
                continue
            age_min = (now - datetime.fromisoformat(created)).total_seconds() / 60 if created else 0
            if late or (valid and age_min > float(valid)):
                if await self.orch.broker.cancel(o.id):
                    n += 1
                    self.log(f"cancelled stale entry {o.request.symbol} ({o.request.strategy})")
        return n
