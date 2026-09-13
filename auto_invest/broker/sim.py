"""SimBroker: demo-money execution with IBKR-like costs. Fills market orders at the last known price
plus slippage; bracket stop/target children are checked against every bar/quote pushed via on_bar()/
set_prices(). Positions and orders are persisted through Repo so restarts keep state."""
from __future__ import annotations

import uuid
from datetime import datetime

from .. import clock
from ..backtest.cash import growth
from ..market_calendar import ET
from ..store.repo import Repo
from .base import Account, BrokerOrder, BrokerPosition, OrderRequest, validate_entry


def _now() -> datetime:
    return clock.utcnow_naive()


class SimBroker:
    mode = "SIM"

    def __init__(self, repo: Repo, starting_cash: float = 100_000.0, slippage_pct: float = 0.0005,
                 commission_per_share: float = 0.005, min_commission: float = 1.0, cash_yield: float = 0.0):
        self.repo = repo
        self.cash_yield = float(cash_yield)       # annual rate paid on idle cash (T-bill rate), credited daily
        self.slippage = slippage_pct
        self.comm_ps = commission_per_share
        self.min_comm = min_commission
        self.prices: dict[str, float] = {}
        self.orders: dict[str, BrokerOrder] = {}
        self._connected = False
        self.cash = float(repo.get_setting("sim_cash", starting_cash))
        self.starting_cash = float(repo.get_setting("sim_starting_cash", starting_cash))
        repo.set_setting("sim_starting_cash", self.starting_cash)
        self.interest_earned = float(repo.get_setting("sim_interest_earned", 0.0))
        # positions: symbol -> dict(qty, avg_price, stop, target, strategy, entry_order)
        self.positions: dict[str, dict] = {}
        for p in repo.open_positions():
            self.positions[p["symbol"]] = dict(qty=p["qty"], avg_price=p["avg_price"], stop=p["stop"],
                                               target=p["target"], strategy=p["strategy"], highest=p["highest"])
            self.prices.setdefault(p["symbol"], p["avg_price"])

    # ---------- lifecycle ----------
    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    # ---------- prices ----------
    def set_prices(self, prices: dict[str, float]) -> list[BrokerOrder]:
        """Update marks and evaluate stops/targets on the new price. Returns fills."""
        fills = []
        for sym, px in prices.items():
            if px is None or px <= 0:
                continue
            self.prices[sym] = float(px)
            fills.extend(self._check_exits(sym, low=px, high=px, close=px))
        return fills

    def on_bar(self, symbol: str, bar) -> list[BrokerOrder]:
        """Evaluate stop/target against a completed bar (open/high/low/close). Stop wins if both hit."""
        self.prices[symbol] = float(bar["close"])
        return self._check_exits(symbol, low=float(bar["low"]), high=float(bar["high"]), close=float(bar["close"]))

    def _check_exits(self, symbol: str, low: float, high: float, close: float) -> list[BrokerOrder]:
        pos = self.positions.get(symbol)
        if not pos:
            return []
        pos["highest"] = max(pos.get("highest", pos["avg_price"]), high)
        if pos["stop"] is not None and low <= pos["stop"]:
            px = min(pos["stop"], close) if low < pos["stop"] else pos["stop"]  # gap-through fills worse
            return [self._fill_exit(symbol, px, "stop")]
        if pos["target"] is not None and high >= pos["target"]:
            return [self._fill_exit(symbol, pos["target"], "target")]
        return []

    # ---------- costs ----------
    def _commission(self, qty: int) -> float:
        return max(self.min_comm, qty * self.comm_ps)

    def _fill_price(self, symbol: str, side: str, ref: float | None = None) -> float:
        px = ref if ref is not None else self.prices.get(symbol)
        if px is None:
            raise ValueError(f"no price for {symbol}; call set_prices first")
        return px * (1 + self.slippage) if side == "buy" else px * (1 - self.slippage)

    # ---------- interest ----------
    def accrue_interest(self) -> float:
        """Credit interest on idle cash for every calendar day since the last accrual (actual/365, compounded
        daily, ET dates). The first call only starts the count. Returns the amount credited now."""
        today = clock.now().astimezone(ET).date()
        last = self.repo.get_setting("sim_interest_date")
        if last == today.isoformat():
            return 0.0
        self.repo.set_setting("sim_interest_date", today.isoformat())
        if last is None:
            return 0.0
        days = (today - datetime.fromisoformat(last).date()).days
        amount = self.cash * growth(self.cash_yield, days) if self.cash > 0 else 0.0
        if amount > 0:
            self.cash += amount
            self.interest_earned += amount
            self.repo.set_setting("sim_interest_earned", self.interest_earned)
            self._persist_cash()
        return amount

    # ---------- account ----------
    def equity(self) -> float:
        return self.cash + sum(p["qty"] * self.prices.get(s, p["avg_price"]) for s, p in self.positions.items())

    async def get_account(self) -> Account:
        eq = self.equity()
        return Account(cash=self.cash, equity=eq, buying_power=self.cash, mode=self.mode)

    async def get_positions(self) -> list[BrokerPosition]:
        return [BrokerPosition(symbol=s, qty=p["qty"], avg_price=p["avg_price"],
                               market_price=self.prices.get(s, p["avg_price"])) for s, p in self.positions.items()]

    # ---------- orders ----------
    async def submit_bracket(self, req: OrderRequest) -> BrokerOrder:
        validate_entry(req)
        if req.symbol not in self.prices and req.ref_price:
            self.prices[req.symbol] = float(req.ref_price)
        oid = uuid.uuid4().hex[:16]
        order = BrokerOrder(id=oid, request=req)
        self.orders[oid] = order
        if req.symbol in self.positions:
            order.status, order.reason = "rejected", "already in position"
            self._persist_order(order)
            return order
        ref = None
        if req.order_type == "limit":
            ref = req.limit_price
        elif req.order_type == "stop":
            # a buy-stop is filled once price is at/above the trigger; for sim we fill at the trigger when the
            # current price is already above it, else it stays working until set_prices crosses it
            cur = self.prices.get(req.symbol)
            if cur is None or cur < req.stop_price:
                order.status = "working"
                self._persist_order(order)
                return order
            ref = max(req.stop_price, cur)
        px = self._fill_price(req.symbol, req.side, ref)
        cost = px * req.qty + self._commission(req.qty)
        if cost > self.cash:
            order.status, order.reason = "rejected", f"insufficient cash: need {cost:.2f}, have {self.cash:.2f}"
            self._persist_order(order)
            return order
        self.cash -= cost
        order.status, order.filled_qty, order.filled_price, order.filled_at = "filled", req.qty, px, _now()
        order.commission = self._commission(req.qty)
        self.positions[req.symbol] = dict(qty=req.qty, avg_price=px, stop=req.stop_loss, target=req.take_profit,
                                          strategy=req.strategy, highest=px)
        self.repo.upsert_position(req.symbol, req.strategy, req.qty, px, req.stop_loss, req.take_profit,
                                  meta=req.meta)
        self._persist_order(order)
        self._persist_cash()
        return order

    def process_working_orders(self) -> list[BrokerOrder]:
        """Fill buy-stop entries whose trigger has been crossed by the latest price."""
        fills = []
        for order in list(self.orders.values()):
            if order.status != "working" or order.role != "entry":
                continue
            req = order.request
            cur = self.prices.get(req.symbol)
            if cur is not None and req.order_type == "stop" and cur >= req.stop_price:
                px = self._fill_price(req.symbol, "buy", max(req.stop_price, cur))
                cost = px * req.qty + self._commission(req.qty)
                if cost > self.cash or req.symbol in self.positions:
                    order.status, order.reason = "rejected", "insufficient cash or already in position"
                else:
                    self.cash -= cost
                    order.status, order.filled_qty, order.filled_price, order.filled_at = "filled", req.qty, px, _now()
                    order.commission = self._commission(req.qty)
                    self.positions[req.symbol] = dict(qty=req.qty, avg_price=px, stop=req.stop_loss,
                                                      target=req.take_profit, strategy=req.strategy, highest=px)
                    self.repo.upsert_position(req.symbol, req.strategy, req.qty, px, req.stop_loss, req.take_profit,
                                              meta=req.meta)
                    fills.append(order)
                self._persist_order(order)
        if fills:
            self._persist_cash()
        return fills

    def _fill_exit(self, symbol: str, ref_price: float, reason: str, qty: int | None = None) -> BrokerOrder:
        pos = self.positions[symbol]
        qty = pos["qty"] if qty is None else min(int(qty), pos["qty"])
        px = self._fill_price(symbol, "sell", ref_price)
        comm = self._commission(qty)
        self.cash += px * qty - comm
        req = OrderRequest(symbol=symbol, qty=qty, side="sell", strategy=pos["strategy"])
        order = BrokerOrder(id=uuid.uuid4().hex[:16], request=req, status="filled", filled_qty=qty,
                            filled_price=px, filled_at=_now(), commission=comm, role=reason, reason=reason)
        self.orders[order.id] = order
        if qty >= pos["qty"]:
            self.positions.pop(symbol)
            self.repo.close_position(symbol, pos["strategy"], px, reason)
        else:
            pos["qty"] -= qty
            self.repo.reduce_position(symbol, pos["strategy"], qty, px, reason)
        self._persist_order(order)
        self._persist_cash()
        return order

    async def submit_exit(self, symbol: str, qty: int, reason: str = "exit") -> BrokerOrder:
        """Sell qty shares (partial if qty < held) at the current price."""
        if symbol not in self.positions:
            raise ValueError(f"no position in {symbol}")
        return self._fill_exit(symbol, self.prices[symbol], reason, qty=qty)

    async def update_stop(self, symbol: str, new_stop: float) -> bool:
        pos = self.positions.get(symbol)
        if not pos:
            return False
        pos["stop"] = new_stop
        self.repo.upsert_position(symbol, pos["strategy"], pos["qty"], pos["avg_price"], new_stop, pos["target"],
                                  highest=pos.get("highest"))
        return True

    async def cancel(self, order_id: str) -> bool:
        o = self.orders.get(order_id)
        if o and o.status in ("new", "working"):
            o.status = "cancelled"
            self._persist_order(o)
            return True
        return False

    async def get_open_orders(self) -> list[BrokerOrder]:
        return [o for o in self.orders.values() if o.status in ("new", "working")]

    async def get_order(self, order_id: str) -> BrokerOrder | None:
        return self.orders.get(order_id)

    async def flatten_all(self, reason: str = "flatten") -> list[BrokerOrder]:
        out = []
        for sym in list(self.positions):
            out.append(self._fill_exit(sym, self.prices.get(sym, self.positions[sym]["avg_price"]), reason))
        for o in list(self.orders.values()):
            if o.status in ("new", "working"):
                o.status = "cancelled"
                self._persist_order(o)
        return out

    # ---------- persistence ----------
    def _persist_cash(self):
        self.repo.set_setting("sim_cash", self.cash)

    def _persist_order(self, o: BrokerOrder):
        r = o.request
        existing = {x["id"] for x in self.repo.orders(n=5000)}
        fields = dict(strategy=r.strategy, symbol=r.symbol, side=r.side, qty=r.qty, order_type=r.order_type,
                      limit_price=r.limit_price, stop_price=r.stop_loss if o.role == "entry" else None,
                      take_profit=r.take_profit, status=o.status, filled_qty=o.filled_qty,
                      filled_price=o.filled_price, filled_at=o.filled_at, role=o.role, commission=o.commission)
        if o.id in existing:
            self.repo.update_order(o.id, **fields)
        else:
            self.repo.save_order(id=o.id, broker_id=o.id, **fields)
