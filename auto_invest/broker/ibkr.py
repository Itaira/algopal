"""IBKRBroker: ib_async adapter against TWS / IB Gateway.

Real money is gated twice: live ports (7496 TWS live, 4001 Gateway live) are refused unless
Settings.is_live_allowed, and a connected account that is not a paper account (IBKR paper accounts
start with "DU") is refused unless live is allowed. Bracket entries are parent + protective stop
(+ optional take-profit) wired with parentId / one OCA group and transmit flags; the protective
children are GTC so they survive overnight. Positions and orders are mirrored into the Repo the
same way SimBroker does, so the dashboard and orchestrator see one store regardless of broker.
Every IB call is wrapped so only BrokerError escapes.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from ib_async import IB, LimitOrder, MarketOrder, Stock, StopLimitOrder, StopOrder

from ..config import Settings
from ..store.repo import Repo
from .base import Account, BrokerError, BrokerOrder, BrokerPosition, OrderRequest, validate_entry

log = logging.getLogger(__name__)

LIVE_PORTS = (7496, 4001)
PAPER_ACCOUNT_PREFIX = "DU"
_UNSET = 1e300  # ib_async UNSET_DOUBLE is float max; anything above this is "unset"

_STATUS_MAP = {
    "Filled": "filled",
    "Submitted": "working",
    "PreSubmitted": "working",
    "PendingSubmit": "working",
    "ApiPending": "working",
    "PendingCancel": "working",
    "Cancelled": "cancelled",
    "ApiCancelled": "cancelled",
    "Inactive": "rejected",
    "ValidationError": "rejected",
}
_TIF_MAP = {"day": "DAY", "gtc": "GTC", "ioc": "IOC", "opg": "OPG"}
_ORDER_TYPE_MAP = {"MKT": "market", "LMT": "limit", "STP": "stop", "STP LMT": "stop_limit"}
_DONE = {"Filled", "Cancelled", "ApiCancelled", "Inactive"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _price(v) -> float | None:
    """Translate ib_async's UNSET_DOUBLE sentinel to None."""
    if v is None:
        return None
    v = float(v)
    return None if v >= _UNSET else v


def _stock(symbol: str) -> Stock:
    return Stock(symbol, "SMART", "USD")


class IBKRBroker:
    def __init__(self, settings: Settings, repo: Repo, ib: IB | None = None):
        self.settings = settings
        self.repo = repo
        self.ib = ib if ib is not None else IB()
        self.account: str = ""
        self.prices: dict[str, float] = {}
        # symbol -> dict(parent=Trade, stop=Trade, target=Trade|None, strategy, qty, req, opened)
        self.brackets: dict[str, dict] = {}
        self.orders: dict[str, BrokerOrder] = {}
        # order id -> dict(trade, order, symbol, strategy, partial); partial exits leave the bracket tracked
        self._pending_exits: dict[str, dict] = {}

    # ---------- mode / lifecycle ----------
    @property
    def mode(self) -> str:
        return "IBKR LIVE" if self.settings.is_live_allowed else "IBKR PAPER"

    @property
    def is_connected(self) -> bool:
        try:
            return bool(self.ib.isConnected())
        except Exception:
            return False

    async def connect(self) -> None:
        s = self.settings
        if s.ibkr_port in LIVE_PORTS and not s.is_live_allowed:
            raise BrokerError(
                f"refusing to connect to IBKR LIVE port {s.ibkr_port}: set IBKR_LIVE=true and "
                f"CONFIRM_REAL_MONEY=I_UNDERSTAND to trade real money (paper ports: 7497 / 4002)")
        if s.is_live_allowed:
            msg = f"*** IBKR LIVE MODE: REAL MONEY on {s.ibkr_host}:{s.ibkr_port} ***"
            log.warning(msg)
            print(msg, flush=True)
        try:
            await self.ib.connectAsync(s.ibkr_host, s.ibkr_port, clientId=s.ibkr_client_id, timeout=15)
        except Exception as e:
            raise BrokerError(f"IBKR connect failed ({s.ibkr_host}:{s.ibkr_port}): {e}") from e
        self.account = self._detect_account()
        if not s.is_live_allowed and self.account and not self.account.startswith(PAPER_ACCOUNT_PREFIX):
            self._safe_disconnect()
            raise BrokerError(
                f"connected account {self.account!r} is not a paper account (expected a DU* id) but live "
                f"trading is not enabled; refusing. Point IBKR_PORT at a paper login or set the live gates")
        try:
            self.ib.reqMarketDataType(3)  # delayed data is fine; quotes come from the data provider
        except Exception as e:  # pragma: no cover - purely best effort
            log.debug("reqMarketDataType(3) failed: %s", e)
        try:
            self._rebuild_brackets()
        except Exception as e:  # pragma: no cover - best effort reconciliation
            log.warning("could not rebuild bracket tracking from open orders: %s", e)
        log.info("IBKR connected (%s) account=%s", self.mode, self.account or "?")

    def _detect_account(self) -> str:
        try:
            accts = list(self.ib.managedAccounts() or [])
        except Exception:
            accts = []
        if accts:
            return str(accts[0])
        try:
            for v in self.ib.accountValues():
                if getattr(v, "account", ""):
                    return str(v.account)
        except Exception as e:
            log.debug("account detection via accountValues failed: %s", e)
        return ""

    def _safe_disconnect(self) -> None:
        try:
            self.ib.disconnect()
        except Exception as e:
            log.debug("disconnect raised: %s", e)

    async def disconnect(self) -> None:
        self._safe_disconnect()

    # ---------- account / positions ----------
    def set_prices(self, prices: dict[str, float]) -> None:
        """Marks pushed by the orchestrator; used as fallback exit reference prices."""
        for k, v in prices.items():
            if v is not None and v > 0:
                self.prices[k] = float(v)

    async def _account_values(self) -> list:
        vals = []
        try:
            vals = list(self.ib.accountValues(self.account) or [])
            if not any(v.tag in ("NetLiquidation", "TotalCashValue") for v in vals):
                vals = list(await self.ib.accountSummaryAsync(self.account) or [])
        except Exception as e:
            raise BrokerError(f"IBKR account values failed: {e}") from e
        return vals

    @staticmethod
    def _pick(vals: list, tag: str) -> float:
        by_ccy = {}
        for v in vals:
            if v.tag == tag:
                try:
                    by_ccy.setdefault(v.currency, float(v.value))
                except (TypeError, ValueError):
                    continue
        for ccy in ("USD", "BASE", ""):
            if ccy in by_ccy:
                return by_ccy[ccy]
        return next(iter(by_ccy.values()), 0.0)

    async def get_account(self) -> Account:
        vals = await self._account_values()
        return Account(cash=self._pick(vals, "TotalCashValue"), equity=self._pick(vals, "NetLiquidation"),
                       buying_power=self._pick(vals, "BuyingPower"), mode=self.mode)

    def _stk_positions(self) -> list:
        try:
            return [p for p in self.ib.positions() if getattr(p.contract, "secType", "") == "STK"
                    and float(p.position) != 0]
        except Exception as e:
            raise BrokerError(f"IBKR positions failed: {e}") from e

    async def get_positions(self) -> list[BrokerPosition]:
        out = []
        for p in self._stk_positions():
            sym = p.contract.symbol
            out.append(BrokerPosition(symbol=sym, qty=int(p.position), avg_price=float(p.avgCost),
                                      market_price=self.prices.get(sym, float(p.avgCost))))
        return out

    # ---------- order mapping ----------
    def _trade_to_order(self, trade, req: OrderRequest | None = None, role: str | None = None,
                        children: list[str] | None = None, reason: str = "") -> BrokerOrder:
        o, st = trade.order, trade.orderStatus
        if req is None:
            req = OrderRequest(symbol=trade.contract.symbol, qty=int(o.totalQuantity), side=o.action.lower(),
                               order_type=_ORDER_TYPE_MAP.get(o.orderType, "market"),
                               limit_price=_price(o.lmtPrice), stop_price=_price(o.auxPrice),
                               tif=(o.tif or "DAY").lower())
        if role is None:
            if o.parentId:
                role = "stop" if o.orderType == "STP" else "target"
            else:
                role = "entry" if o.action == "BUY" else "exit"
        status = _STATUS_MAP.get(st.status, "new")
        filled_qty = int(st.filled or 0)
        if status == "filled" and filled_qty == 0:
            filled_qty = int(o.totalQuantity)
        commission = 0.0
        for f in trade.fills or []:
            cr = getattr(f, "commissionReport", None)
            if cr is not None and cr.commission and float(cr.commission) < _UNSET:
                commission += float(cr.commission)
        return BrokerOrder(id=str(o.orderId), request=req, status=status, filled_qty=filled_qty,
                           filled_price=float(st.avgFillPrice) if filled_qty and st.avgFillPrice else None,
                           filled_at=_now() if status == "filled" else None, commission=commission,
                           children=list(children or []), role=role,
                           parent_id=str(o.parentId) if o.parentId else None, reason=reason)

    def _refresh(self, order: BrokerOrder, trade) -> BrokerOrder:
        fresh = self._trade_to_order(trade, req=order.request, role=order.role, children=order.children,
                                     reason=order.reason)
        fresh.filled_at = order.filled_at or fresh.filled_at
        self.orders[fresh.id] = fresh
        return fresh

    # ---------- persistence (mirrors SimBroker) ----------
    def _persist_order(self, o: BrokerOrder) -> None:
        r = o.request
        existing = {x["id"] for x in self.repo.orders(n=5000)}
        fields = dict(strategy=r.strategy, symbol=r.symbol, side=r.side, qty=r.qty, order_type=r.order_type,
                      limit_price=r.limit_price, stop_price=r.stop_loss if o.role == "entry" else r.stop_price,
                      take_profit=r.take_profit, status=o.status, filled_qty=o.filled_qty,
                      filled_price=o.filled_price, filled_at=o.filled_at, role=o.role, commission=o.commission,
                      parent_id=o.parent_id)
        if o.id in existing:
            self.repo.update_order(o.id, **fields)
        else:
            self.repo.save_order(id=o.id, broker_id=o.id, **fields)

    def _store_position(self, symbol: str, strategy: str | None = None) -> dict | None:
        rows = self.repo.open_positions_symbol(symbol)
        if strategy:
            rows = [r for r in rows if r["strategy"] == strategy] or rows
        return rows[0] if rows else None

    # ---------- bracket entry ----------
    async def submit_bracket(self, req: OrderRequest) -> BrokerOrder:
        validate_entry(req)
        if req.side != "buy":
            raise BrokerError("IBKRBroker.submit_bracket only supports long entries")
        if req.symbol in self.brackets and not self.brackets[req.symbol]["parent"].isDone():
            raise BrokerError(f"bracket already working for {req.symbol}")
        tif = _TIF_MAP.get(req.tif.lower(), "DAY")
        qty = int(req.qty)
        if req.order_type == "market":
            parent = MarketOrder("BUY", qty, tif=tif)
        elif req.order_type == "limit":
            if req.limit_price is None:
                raise BrokerError("limit entry needs limit_price")
            parent = LimitOrder("BUY", qty, req.limit_price, tif=tif)
        elif req.order_type == "stop":
            if req.stop_price is None:
                raise BrokerError("stop entry needs stop_price")
            parent = StopOrder("BUY", qty, req.stop_price, tif=tif)
        elif req.order_type == "stop_limit":
            if req.stop_price is None or req.limit_price is None:
                raise BrokerError("stop_limit entry needs stop_price and limit_price")
            parent = StopLimitOrder("BUY", qty, lmtPrice=req.limit_price, stopPrice=req.stop_price, tif=tif)
        else:
            raise BrokerError(f"unsupported order_type {req.order_type}")
        parent.transmit = False
        oca = f"ai-{req.symbol}-{uuid.uuid4().hex[:8]}"
        stop = StopOrder("SELL", qty, req.stop_loss, tif="GTC", ocaGroup=oca, ocaType=1, transmit=False)
        target = None
        if req.take_profit is not None:
            target = LimitOrder("SELL", qty, req.take_profit, tif="GTC", ocaGroup=oca, ocaType=1, transmit=False)
        (target or stop).transmit = True  # last leg transmits the whole bracket

        contract = _stock(req.symbol)
        try:
            parent_trade = self.ib.placeOrder(contract, parent)
            pid = parent_trade.order.orderId
            stop.parentId = pid
            stop_trade = self.ib.placeOrder(contract, stop)
            target_trade = None
            if target is not None:
                target.parentId = pid
                target_trade = self.ib.placeOrder(contract, target)
        except Exception as e:
            raise BrokerError(f"IBKR bracket for {req.symbol} failed: {e}") from e
        await asyncio.sleep(0)  # let ib_async deliver immediate status callbacks

        children = [str(stop_trade.order.orderId)] + ([str(target_trade.order.orderId)] if target_trade else [])
        self.brackets[req.symbol] = dict(parent=parent_trade, stop=stop_trade, target=target_trade,
                                         strategy=req.strategy, qty=qty, req=req, opened=False)
        order = self._trade_to_order(parent_trade, req=req, role="entry", children=children)
        self.orders[order.id] = order
        self._persist_order(order)
        for role, t in (("stop", stop_trade), ("target", target_trade)):
            if t is not None:
                child = self._trade_to_order(t, role=role)
                child.request.strategy = req.strategy
                self.orders[child.id] = child
                self._persist_order(child)
        if order.status == "filled":
            self._open_from_fill(req.symbol)
        return order

    def _open_from_fill(self, symbol: str) -> None:
        br = self.brackets.get(symbol)
        if not br or br.get("opened"):
            return
        req, parent = br["req"], br["parent"]
        px = float(parent.orderStatus.avgFillPrice or 0) or (req.ref_price or req.limit_price or req.stop_price
                                                              or 0.0)
        if not self._store_position(symbol, req.strategy):
            self.repo.upsert_position(symbol, req.strategy, br["qty"], px, req.stop_loss, req.take_profit,
                                      meta=req.meta)
        br["opened"] = True
        self.prices.setdefault(symbol, px)

    # ---------- reconciliation ----------
    async def sync(self) -> list[BrokerOrder]:
        """Reconcile tracked brackets/exits against IB statuses; mirror into the store. Returns fills."""
        fills: list[BrokerOrder] = []
        for sym, br in list(self.brackets.items()):
            parent = br["parent"]
            pstatus = parent.orderStatus.status
            porder = self.orders.get(str(parent.order.orderId))
            if porder is not None and porder.status != _STATUS_MAP.get(pstatus, porder.status):
                porder = self._refresh(porder, parent)
                self._persist_order(porder)
                if porder.status == "filled":
                    fills.append(porder)
            if pstatus == "Filled":
                self._open_from_fill(sym)
            elif pstatus in _DONE:
                self._drop_bracket(sym)  # cancelled/rejected entry: children die with it
                continue
            for role in ("stop", "target"):
                t = br.get(role)
                if t is None:
                    continue
                corder = self.orders.get(str(t.order.orderId))
                mapped = _STATUS_MAP.get(t.orderStatus.status)
                if corder is not None and mapped and corder.status != mapped:
                    corder = self._refresh(corder, t)
                    self._persist_order(corder)
                if t.orderStatus.status == "Filled":
                    px = float(t.orderStatus.avgFillPrice or 0) or (
                        _price(t.order.auxPrice) if role == "stop" else _price(t.order.lmtPrice)) or 0.0
                    self.repo.close_position(sym, br["strategy"], px, role)
                    if corder is not None:
                        corder.reason = role
                        fills.append(corder)
                    self._drop_bracket(sym)
                    break
        for oid, ex in list(self._pending_exits.items()):
            t = ex["trade"]
            mapped = _STATUS_MAP.get(t.orderStatus.status, "new")
            if mapped != ex["order"].status:
                ex["order"] = self._refresh(ex["order"], t)
                self._persist_order(ex["order"])
            if mapped == "filled":
                fills.append(ex["order"])
            if t.orderStatus.status in _DONE:
                self._pending_exits.pop(oid, None)
        return fills

    def _drop_bracket(self, symbol: str) -> None:
        self.brackets.pop(symbol, None)

    def _rebuild_brackets(self) -> None:
        """After a reconnect, re-track open bracket children from IB so sync()/update_stop keep working."""
        trades = [t for t in self.ib.openTrades() if getattr(t.contract, "secType", "") == "STK"]
        by_id = {t.order.orderId: t for t in trades}
        for t in trades:
            o = t.order
            if o.action != "SELL" or not o.parentId:
                continue
            sym = t.contract.symbol
            br = self.brackets.get(sym)
            if br is None:
                pos = self._store_position(sym)
                parent = by_id.get(o.parentId)
                br = self.brackets[sym] = dict(parent=parent, stop=None, target=None,
                                               strategy=pos["strategy"] if pos else "",
                                               qty=int(o.totalQuantity),
                                               req=OrderRequest(symbol=sym, qty=int(o.totalQuantity), side="buy",
                                                                strategy=pos["strategy"] if pos else ""),
                                               opened=pos is not None)
            role = "stop" if o.orderType == "STP" else "target"
            br[role] = t
            if role == "stop":
                br["req"].stop_loss = _price(o.auxPrice)
            else:
                br["req"].take_profit = _price(o.lmtPrice)

    # ---------- exits ----------
    def _cancel_children(self, symbol: str) -> None:
        br = self.brackets.get(symbol)
        if not br:
            return
        for role in ("stop", "target"):
            t = br.get(role)
            if t is not None and not t.isDone():
                try:
                    self.ib.cancelOrder(t.order)
                except Exception as e:
                    raise BrokerError(f"IBKR cancel {role} for {symbol} failed: {e}") from e
                co = self.orders.get(str(t.order.orderId))
                if co is not None:
                    co.status = "cancelled"
                    self._persist_order(co)

    async def _market_sell(self, symbol: str, qty: int, strategy: str, reason: str,
                           partial: bool = False) -> BrokerOrder:
        """Place a MKT SELL for qty. Full exits close the store row; partial ones reduce it (meta['partials']).
        Until the fill arrives the store carries the reference price; sync() records the real fill on the order."""
        try:
            trade = self.ib.placeOrder(_stock(symbol), MarketOrder("SELL", int(qty), tif="DAY"))
        except Exception as e:
            raise BrokerError(f"IBKR exit for {symbol} failed: {e}") from e
        await asyncio.sleep(0)
        req = OrderRequest(symbol=symbol, qty=int(qty), side="sell", strategy=strategy, tif="day")
        order = self._trade_to_order(trade, req=req, role="exit", reason=reason)
        self.orders[order.id] = order
        self._persist_order(order)
        pos = self._store_position(symbol, strategy)
        if order.status == "filled" and order.filled_price:
            px = order.filled_price
        else:
            px = self.prices.get(symbol) or (pos["avg_price"] if pos else 0.0)
            self._pending_exits[order.id] = dict(trade=trade, order=order, symbol=symbol, strategy=strategy,
                                                 partial=partial)
        if pos:
            if partial:
                self.repo.reduce_position(symbol, pos["strategy"], int(qty), float(px), reason)
            else:
                self.repo.close_position(symbol, pos["strategy"], float(px), reason)
        return order

    def _resize_children(self, symbol: str, new_qty: int) -> None:
        """Modify the working stop / take-profit children to new_qty (same orderId => modify in IB)."""
        br = self.brackets.get(symbol)
        if not br:
            return
        for role in ("stop", "target"):
            t = br.get(role)
            if t is None or t.isDone():
                continue
            order = t.order
            order.totalQuantity = int(new_qty)
            try:
                br[role] = self.ib.placeOrder(t.contract, order)
            except Exception as e:
                raise BrokerError(f"IBKR resize {role} for {symbol} to {new_qty} failed: {e}") from e
            co = self.orders.get(str(order.orderId))
            if co is not None:
                co.request.qty = int(new_qty)
                self._persist_order(co)
        br["qty"] = int(new_qty)

    async def submit_exit(self, symbol: str, qty: int, reason: str = "exit") -> BrokerOrder:
        """Sell qty shares. qty < held is a partial exit: the bracket stays working, its stop / take-profit
        children are shrunk to the remainder and the store row is reduced. Otherwise the whole position is
        closed and the children cancelled."""
        br = self.brackets.get(symbol)
        strategy = br["strategy"] if br else ""
        pos = self._store_position(symbol, strategy or None)
        if not strategy:
            strategy = pos["strategy"] if pos else ""
        held = int(pos["qty"]) if pos else (int(br["qty"]) if br and br.get("opened") else 0)
        qty = int(qty)
        if 0 < qty < held:
            self._resize_children(symbol, held - qty)  # shrink protection first: never leave a stop > holding
            return await self._market_sell(symbol, qty, strategy, reason, partial=True)
        self._cancel_children(symbol)
        self._drop_bracket(symbol)
        return await self._market_sell(symbol, qty, strategy, reason)

    async def update_stop(self, symbol: str, new_stop: float) -> bool:
        br = self.brackets.get(symbol)
        if not br or br.get("stop") is None or br["stop"].isDone():
            return False
        st = br["stop"]
        order = st.order
        order.auxPrice = float(new_stop)
        try:
            br["stop"] = self.ib.placeOrder(st.contract, order)  # same orderId => modify in IB
        except Exception as e:
            raise BrokerError(f"IBKR update_stop for {symbol} failed: {e}") from e
        br["req"].stop_loss = float(new_stop)
        pos = self._store_position(symbol, br["strategy"])
        avg = pos["avg_price"] if pos else float(br["parent"].orderStatus.avgFillPrice or 0) or 0.0
        qty = pos["qty"] if pos else br["qty"]
        self.repo.upsert_position(symbol, br["strategy"], qty, avg, float(new_stop), br["req"].take_profit,
                                  highest=pos.get("highest") if pos else None)
        so = self.orders.get(str(order.orderId))
        if so is not None:
            so.request.stop_price = float(new_stop)
            self._persist_order(so)
        return True

    # ---------- generic order ops ----------
    def _find_trade(self, order_id: str):
        try:
            for t in self.ib.trades():
                if str(t.order.orderId) == str(order_id):
                    return t
        except Exception as e:
            raise BrokerError(f"IBKR trades lookup failed: {e}") from e
        return None

    async def cancel(self, order_id: str) -> bool:
        t = self._find_trade(order_id)
        if t is None or t.isDone():
            return False
        try:
            self.ib.cancelOrder(t.order)
        except Exception as e:
            raise BrokerError(f"IBKR cancel {order_id} failed: {e}") from e
        o = self.orders.get(str(order_id))
        if o is not None:
            o.status = "cancelled"
            self._persist_order(o)
        return True

    async def get_open_orders(self) -> list[BrokerOrder]:
        try:
            trades = list(self.ib.openTrades())
        except Exception as e:
            raise BrokerError(f"IBKR open orders failed: {e}") from e
        out = []
        for t in trades:
            known = self.orders.get(str(t.order.orderId))
            out.append(self._refresh(known, t) if known else self._trade_to_order(t))
        return out

    async def get_order(self, order_id: str) -> BrokerOrder | None:
        t = self._find_trade(order_id)
        known = self.orders.get(str(order_id))
        if t is None:
            return known
        return self._refresh(known, t) if known else self._trade_to_order(t)

    async def flatten_all(self, reason: str = "flatten") -> list[BrokerOrder]:
        try:
            open_trades = list(self.ib.openTrades())
        except Exception as e:
            raise BrokerError(f"IBKR open orders failed: {e}") from e
        for t in open_trades:
            try:
                self.ib.cancelOrder(t.order)
            except Exception as e:
                raise BrokerError(f"IBKR cancel {t.order.orderId} failed: {e}") from e
            o = self.orders.get(str(t.order.orderId))
            if o is not None:
                o.status = "cancelled"
                self._persist_order(o)
        self.brackets.clear()
        out = []
        for p in self._stk_positions():
            sym, qty = p.contract.symbol, int(p.position)
            if qty <= 0:
                continue  # long-only system; never buy to cover here
            rows = self.repo.open_positions_symbol(sym)
            strategy = rows[0]["strategy"] if rows else ""
            order = await self._market_sell(sym, qty, strategy, reason)
            px = order.filled_price or self.prices.get(sym) or float(p.avgCost)
            for r in rows[1:]:  # close any additional store rows for the same symbol
                self.repo.close_position(sym, r["strategy"], float(px), reason)
            out.append(order)
        return out
