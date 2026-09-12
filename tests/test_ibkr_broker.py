"""IBKRBroker against a hand-written FakeIB (no network). Uses real ib_async Order/Trade/OrderStatus
objects so the adapter is exercised with the same data shapes the live client produces."""
import pytest
from ib_async import AccountValue, OrderStatus, Position, Stock, Trade

from auto_invest.broker.base import BrokerError, MissingStopError, OrderRequest
from auto_invest.broker.ibkr import IBKRBroker
from auto_invest.config import Settings
from auto_invest.store.repo import Repo

ACCT_VALUES = [
    AccountValue("DU123456", "TotalCashValue", "50000.5", "USD", ""),
    AccountValue("DU123456", "NetLiquidation", "120000.25", "USD", ""),
    AccountValue("DU123456", "BuyingPower", "200000", "USD", ""),
    AccountValue("DU123456", "NetLiquidation", "999", "EUR", ""),  # must not win over USD
]


class FakeIB:
    def __init__(self, accounts=("DU123456",), account_values=None, positions=None):
        self.accounts = list(accounts)
        self._account_values = list(account_values or ACCT_VALUES)
        self._positions = list(positions or [])
        self.connected = False
        self.connect_calls: list[tuple] = []
        self.market_data_type = None
        self._next_id = 100
        self._trades: list[Trade] = []
        self.placed: list = []      # every Order passed to placeOrder, in order
        self.modified: list = []    # orders re-placed with an existing orderId
        self.cancelled: list[int] = []

    # --- connection ---
    async def connectAsync(self, host, port, clientId=1, timeout=4, **kw):
        self.connect_calls.append((host, port, clientId))
        self.connected = True

    def isConnected(self):
        return self.connected

    def disconnect(self):
        self.connected = False

    def managedAccounts(self):
        return list(self.accounts)

    def reqMarketDataType(self, t):
        self.market_data_type = t

    # --- account ---
    def accountValues(self, account=""):
        return list(self._account_values)

    async def accountSummaryAsync(self, account=""):
        return list(self._account_values)

    def positions(self, account=""):
        return list(self._positions)

    # --- orders ---
    def placeOrder(self, contract, order):
        self.placed.append(order)
        if order.orderId:
            for t in self._trades:
                if t.order.orderId == order.orderId:
                    self.modified.append(order)
                    t.order = order
                    return t
        order.orderId = self._next_id
        self._next_id += 1
        trade = Trade(contract, order, OrderStatus(orderId=order.orderId, status="PreSubmitted"))
        self._trades.append(trade)
        return trade

    def cancelOrder(self, order, manualCancelOrderTime=""):
        for t in self._trades:
            if t.order.orderId == order.orderId:
                if not t.isDone():
                    t.orderStatus.status = "Cancelled"
                self.cancelled.append(order.orderId)
                return t
        return None

    def trades(self):
        return list(self._trades)

    def openTrades(self):
        return [t for t in self._trades if not t.isDone()]

    # --- test helpers ---
    def fill(self, trade: Trade, price: float):
        trade.orderStatus.status = "Filled"
        trade.orderStatus.filled = trade.order.totalQuantity
        trade.orderStatus.remaining = 0
        trade.orderStatus.avgFillPrice = price


def settings(**kw) -> Settings:
    base = dict(broker="ibkr", ibkr_port=7497, ibkr_client_id=3, _env_file=None)
    base.update(kw)
    return Settings(**base)


def mk(ib=None, **kw):
    repo = Repo.from_path(":memory:")
    ib = ib or FakeIB()
    return repo, ib, IBKRBroker(settings(**kw), repo, ib=ib)


async def connected(ib=None, **kw):
    repo, ib, b = mk(ib, **kw)
    await b.connect()
    return repo, ib, b


def bracket_req(**kw):
    base = dict(symbol="AAA", qty=10, side="buy", stop_loss=95.0, take_profit=110.0, strategy="t")
    base.update(kw)
    return OrderRequest(**base)


# ---------------- connect / live gate ----------------
async def test_connect_refuses_live_port_without_gates():
    for port in (7496, 4001):
        _, ib, b = mk(ibkr_port=port)
        with pytest.raises(BrokerError, match="LIVE"):
            await b.connect()
        assert ib.connect_calls == [] and not b.is_connected
    assert b.mode == "IBKR PAPER"


async def test_connect_refuses_live_port_with_only_one_gate():
    _, ib, b = mk(ibkr_port=7496, ibkr_live=True)  # no CONFIRM_REAL_MONEY
    with pytest.raises(BrokerError):
        await b.connect()
    assert ib.connect_calls == []


async def test_connect_paper_port():
    _, ib, b = await connected(ibkr_host="10.0.0.5")
    assert ib.connect_calls == [("10.0.0.5", 7497, 3)]
    assert b.is_connected and b.account == "DU123456" and b.mode == "IBKR PAPER"
    assert ib.market_data_type == 3
    await b.disconnect()
    assert not b.is_connected


async def test_connect_live_with_both_gates(capsys):
    ib = FakeIB(accounts=("U9999999",))
    _, ib, b = await connected(ib, ibkr_port=7496, ibkr_live=True, confirm_real_money="I_UNDERSTAND")
    assert b.mode == "IBKR LIVE" and ib.connect_calls[0][1] == 7496
    assert "LIVE" in capsys.readouterr().out


async def test_connect_refuses_non_paper_account_without_gates():
    ib = FakeIB(accounts=("U9999999",))
    _, ib, b = mk(ib)  # paper port, but the login is a real account
    with pytest.raises(BrokerError, match="U9999999"):
        await b.connect()
    assert not ib.connected  # disconnected again


async def test_connect_wraps_ib_exceptions():
    class Boom(FakeIB):
        async def connectAsync(self, *a, **kw):
            raise TimeoutError("nope")
    _, _, b = mk(Boom())
    with pytest.raises(BrokerError, match="nope"):
        await b.connect()


# ---------------- bracket ----------------
async def test_bracket_builds_three_linked_orders():
    repo, ib, b = await connected()
    o = await b.submit_bracket(bracket_req())
    assert len(ib.placed) == 3
    parent, stop, target = ib.placed
    assert parent.action == "BUY" and parent.orderType == "MKT" and parent.totalQuantity == 10
    assert parent.tif == "DAY" and parent.transmit is False
    assert stop.action == "SELL" and stop.orderType == "STP" and stop.auxPrice == 95.0
    assert target.action == "SELL" and target.orderType == "LMT" and target.lmtPrice == 110.0
    assert stop.parentId == parent.orderId == target.parentId and parent.orderId
    assert stop.ocaGroup == target.ocaGroup and stop.ocaGroup and stop.ocaType == target.ocaType == 1
    assert (parent.transmit, stop.transmit, target.transmit) == (False, False, True)
    assert stop.tif == target.tif == "GTC"
    assert stop.totalQuantity == target.totalQuantity == 10
    assert isinstance(ib._trades[0].contract, Stock) and ib._trades[0].contract.symbol == "AAA"
    assert ib._trades[0].contract.exchange == "SMART" and ib._trades[0].contract.currency == "USD"
    # returned BrokerOrder
    assert o.id == str(parent.orderId) and o.role == "entry" and o.status == "working"
    assert o.children == [str(stop.orderId), str(target.orderId)]
    # persisted rows: parent + both children
    rows = {r["id"]: r for r in repo.orders()}
    assert rows[o.id]["status"] == "working" and rows[o.id]["stop_price"] == 95.0 and rows[o.id]["role"] == "entry"
    assert rows[str(stop.orderId)]["role"] == "stop" and rows[str(stop.orderId)]["parent_id"] == o.id
    assert rows[str(target.orderId)]["role"] == "target"
    assert repo.open_positions() == []  # nothing filled yet
    assert set(b.brackets["AAA"]) >= {"parent", "stop", "target", "strategy", "qty"}


async def test_bracket_without_take_profit_has_two_orders():
    _, ib, b = await connected()
    await b.submit_bracket(bracket_req(take_profit=None))
    assert len(ib.placed) == 2
    parent, stop = ib.placed
    assert (parent.transmit, stop.transmit) == (False, True) and stop.parentId == parent.orderId
    assert b.brackets["AAA"]["target"] is None


async def test_bracket_entry_types_and_tif():
    _, ib, b = await connected()
    await b.submit_bracket(bracket_req(order_type="stop", stop_price=100.0, tif="gtc"))
    assert ib.placed[0].orderType == "STP" and ib.placed[0].auxPrice == 100.0 and ib.placed[0].tif == "GTC"
    _, ib, b = await connected()
    await b.submit_bracket(bracket_req(order_type="limit", limit_price=101.0))
    assert ib.placed[0].orderType == "LMT" and ib.placed[0].lmtPrice == 101.0 and ib.placed[0].tif == "DAY"


async def test_bracket_requires_stop():
    _, ib, b = await connected()
    with pytest.raises(MissingStopError):
        await b.submit_bracket(bracket_req(stop_loss=None))
    assert ib.placed == []


async def test_bracket_wraps_ib_exception():
    class Boom(FakeIB):
        def placeOrder(self, contract, order):
            raise RuntimeError("tws down")
    _, _, b = await connected(Boom())
    with pytest.raises(BrokerError, match="tws down"):
        await b.submit_bracket(bracket_req())


async def test_sync_opens_position_on_parent_fill_and_closes_on_stop():
    repo, ib, b = await connected()
    o = await b.submit_bracket(bracket_req(meta={"why": "test"}))
    parent_t, stop_t, _ = ib._trades
    ib.fill(parent_t, 100.5)
    fills = await b.sync()
    assert [f.id for f in fills] == [o.id] and fills[0].status == "filled"
    pos = repo.open_positions()
    assert len(pos) == 1
    assert pos[0]["symbol"] == "AAA" and pos[0]["qty"] == 10 and pos[0]["avg_price"] == 100.5
    assert pos[0]["stop"] == 95.0 and pos[0]["target"] == 110.0 and pos[0]["strategy"] == "t"
    assert pos[0]["meta"] == {"why": "test"}
    assert repo.orders(status="filled")[0]["id"] == o.id
    await b.sync()  # idempotent
    assert len(repo.open_positions()) == 1
    # stop child fills -> position closed with reason "stop", tracking dropped
    ib.fill(stop_t, 94.8)
    fills = await b.sync()
    assert [f.role for f in fills] == ["stop"]
    assert repo.open_positions() == []
    closed = repo.closed_positions()[0]
    assert closed["exit_reason"] == "stop" and closed["exit_price"] == 94.8
    assert closed["realized_pnl"] == pytest.approx((94.8 - 100.5) * 10)
    assert "AAA" not in b.brackets
    assert {r["id"]: r["status"] for r in repo.orders()}[str(stop_t.order.orderId)] == "filled"


async def test_sync_target_fill_closes_with_reason_target():
    repo, ib, b = await connected()
    await b.submit_bracket(bracket_req())
    parent_t, _, target_t = ib._trades
    ib.fill(parent_t, 100.0)
    await b.sync()
    ib.fill(target_t, 110.0)
    await b.sync()
    assert repo.closed_positions()[0]["exit_reason"] == "target" and "AAA" not in b.brackets


async def test_sync_drops_cancelled_entry():
    repo, ib, b = await connected()
    await b.submit_bracket(bracket_req())
    ib._trades[0].orderStatus.status = "Cancelled"
    await b.sync()
    assert "AAA" not in b.brackets and repo.open_positions() == []
    parent_id = str(ib._trades[0].order.orderId)
    assert {r["id"]: r["status"] for r in repo.orders()}[parent_id] == "cancelled"


async def test_immediate_fill_creates_position_in_submit():
    class InstantFill(FakeIB):
        def placeOrder(self, contract, order):
            t = super().placeOrder(contract, order)
            if order.action == "BUY":
                self.fill(t, 99.0)
            return t
    repo, _, b = await connected(InstantFill())
    o = await b.submit_bracket(bracket_req())
    assert o.status == "filled" and o.filled_price == 99.0 and o.filled_qty == 10
    assert repo.open_positions()[0]["avg_price"] == 99.0


# ---------------- stop update / exits ----------------
async def test_update_stop_modifies_child_and_store():
    repo, ib, b = await connected()
    await b.submit_bracket(bracket_req())
    parent_t, stop_t, _ = ib._trades
    ib.fill(parent_t, 100.0)
    await b.sync()
    assert await b.update_stop("AAA", 98.0) is True
    assert len(ib.modified) == 1 and ib.modified[0].orderId == stop_t.order.orderId
    assert ib.modified[0].auxPrice == 98.0 and ib.modified[0].orderType == "STP"
    assert len(ib._trades) == 3  # modified in place, no new order
    assert repo.open_positions()[0]["stop"] == 98.0
    assert await b.update_stop("ZZZ", 1.0) is False


async def test_submit_exit_cancels_children_and_sells():
    repo, ib, b = await connected()
    await b.submit_bracket(bracket_req())
    parent_t, stop_t, target_t = ib._trades
    ib.fill(parent_t, 100.0)
    await b.sync()
    b.set_prices({"AAA": 103.0})
    o = await b.submit_exit("AAA", 10, reason="signal")
    assert sorted(ib.cancelled) == sorted([stop_t.order.orderId, target_t.order.orderId])
    sell = ib.placed[-1]
    assert sell.action == "SELL" and sell.orderType == "MKT" and sell.totalQuantity == 10
    assert o.role == "exit" and o.reason == "signal" and o.status == "working"
    assert "AAA" not in b.brackets
    closed = repo.closed_positions()[0]
    assert closed["exit_reason"] == "signal" and closed["exit_price"] == 103.0  # ref price until filled
    ib.fill(ib._trades[-1], 102.5)
    fills = await b.sync()
    assert fills and fills[0].id == o.id and fills[0].filled_price == 102.5
    assert {r["id"]: r for r in repo.orders()}[o.id]["filled_price"] == 102.5


async def test_flatten_all_cancels_and_sells_positions():
    positions = [
        Position("DU123456", Stock("AAA", "SMART", "USD"), 10, 100.0),
        Position("DU123456", Stock("BBB", "SMART", "USD"), 5, 50.0),
    ]
    ib = FakeIB(positions=positions)
    repo, ib, b = await connected(ib)
    await b.submit_bracket(bracket_req())
    ib.fill(ib._trades[0], 100.0)
    await b.sync()
    repo.upsert_position("BBB", "other", 5, 50.0, 45.0, None)  # opened in an earlier session
    out = await b.flatten_all("panic")
    assert sorted(o.request.symbol for o in out) == ["AAA", "BBB"]
    assert all(o.role == "exit" and o.request.side == "sell" for o in out)
    sells = [o for o in ib.placed if o.action == "SELL" and o.orderType == "MKT"]
    assert sorted(o.totalQuantity for o in sells) == [5, 10]
    assert len(ib.cancelled) == 2  # stop + target children
    assert repo.open_positions() == [] and b.brackets == {}
    reasons = {p["symbol"]: p["exit_reason"] for p in repo.closed_positions()}
    assert reasons == {"AAA": "panic", "BBB": "panic"}


async def _filled_bracket(qty=100, **kw):
    """Connected broker with a filled 100-share bracket; returns (repo, ib, b, parent_t, stop_t, target_t)."""
    repo, ib, b = await connected()
    await b.submit_bracket(bracket_req(qty=qty, **kw))
    parent_t, stop_t, target_t = (list(ib._trades) + [None])[:3]
    ib.fill(parent_t, 100.0)
    await b.sync()
    return repo, ib, b, parent_t, stop_t, target_t


async def test_partial_exit_sells_slice_resizes_children_and_reduces_store():
    repo, ib, b, parent_t, stop_t, target_t = await _filled_bracket()
    b.set_prices({"AAA": 105.0})
    o = await b.submit_exit("AAA", 40, reason="partial")
    # a MKT SELL for the slice only; children are modified (same orderId), not cancelled
    sell = ib.placed[-1]
    assert sell.action == "SELL" and sell.orderType == "MKT" and sell.totalQuantity == 40
    assert o.role == "exit" and o.reason == "partial" and o.request.qty == 40 and o.status == "working"
    assert ib.cancelled == []
    assert [m.orderId for m in ib.modified] == [stop_t.order.orderId, target_t.order.orderId]
    assert stop_t.order.totalQuantity == 60 and target_t.order.totalQuantity == 60
    assert stop_t.order.auxPrice == 95.0 and target_t.order.lmtPrice == 110.0  # prices untouched
    assert len(ib._trades) == 4  # parent + 2 children + the partial sell; no new child orders
    assert "AAA" in b.brackets and b.brackets["AAA"]["qty"] == 60
    assert b.brackets["AAA"]["stop"] is stop_t and b.brackets["AAA"]["target"] is target_t
    # store: open row reduced to 60 with the slice recorded in meta['partials'] at the reference price
    pos = repo.open_positions()
    assert len(pos) == 1 and pos[0]["qty"] == 60 and pos[0]["avg_price"] == 100.0
    partials = pos[0]["meta"]["partials"]
    assert len(partials) == 1 and partials[0]["qty"] == 40 and partials[0]["price"] == 105.0
    assert partials[0]["reason"] == "partial" and partials[0]["pnl"] == pytest.approx(5.0 * 40)
    assert pos[0]["meta"]["realized_partial"] == pytest.approx(200.0)
    assert repo.closed_positions() == []
    rows = {r["id"]: r for r in repo.orders()}
    assert rows[str(stop_t.order.orderId)]["qty"] == 60 and rows[str(target_t.order.orderId)]["qty"] == 60
    assert rows[o.id]["role"] == "exit" and rows[o.id]["qty"] == 40 and rows[o.id]["status"] == "working"
    # the fill arrives: sync() records the real price on the order and keeps the position open
    assert o.id in b._pending_exits
    ib.fill(ib._trades[-1], 104.5)
    fills = await b.sync()
    assert [f.id for f in fills] == [o.id] and fills[0].filled_price == 104.5 and fills[0].filled_qty == 40
    assert {r["id"]: r for r in repo.orders()}[o.id]["filled_price"] == 104.5
    assert o.id not in b._pending_exits
    assert len(repo.open_positions()) == 1 and repo.open_positions()[0]["qty"] == 60
    assert await b.sync() == []  # idempotent; bracket still tracked
    assert "AAA" in b.brackets
    # the remainder: a full exit cancels the (resized) children and closes the row
    b.set_prices({"AAA": 108.0})
    o2 = await b.submit_exit("AAA", 60, reason="exit")
    assert ib.placed[-1].totalQuantity == 60 and ib.placed[-1].action == "SELL"
    assert sorted(ib.cancelled) == sorted([stop_t.order.orderId, target_t.order.orderId])
    assert "AAA" not in b.brackets and repo.open_positions() == []
    closed = repo.closed_positions()[0]
    assert closed["exit_reason"] == "exit" and closed["exit_price"] == 108.0 and closed["qty"] == 60
    assert closed["meta"]["partials"][0]["qty"] == 40
    assert closed["realized_pnl"] == pytest.approx(200.0 + 8.0 * 60)
    ib.fill(ib._trades[-1], 107.9)
    fills = await b.sync()
    assert [f.id for f in fills] == [o2.id] and fills[0].filled_price == 107.9


async def test_partial_exit_reduce_to_zero_via_second_partial_closes_row():
    repo, ib, b, _, stop_t, target_t = await _filled_bracket()
    b.set_prices({"AAA": 105.0})
    await b.submit_exit("AAA", 40, reason="partial")
    await b.submit_exit("AAA", 30, reason="partial")
    assert stop_t.order.totalQuantity == target_t.order.totalQuantity == 30
    assert repo.open_positions()[0]["qty"] == 30 and len(repo.open_positions()[0]["meta"]["partials"]) == 2
    # qty >= held is a full exit even when the caller calls it "partial"
    await b.submit_exit("AAA", 30, reason="partial")
    assert repo.open_positions() == [] and "AAA" not in b.brackets
    assert sorted(ib.cancelled) == sorted([stop_t.order.orderId, target_t.order.orderId])
    assert repo.closed_positions()[0]["realized_pnl"] == pytest.approx(5.0 * 100)


async def test_partial_exit_without_take_profit_resizes_stop_only():
    repo, ib, b, _, stop_t, target_t = await _filled_bracket(take_profit=None)
    assert target_t is None and b.brackets["AAA"]["target"] is None
    b.set_prices({"AAA": 105.0})
    await b.submit_exit("AAA", 25, reason="partial")
    assert [m.orderId for m in ib.modified] == [stop_t.order.orderId] and stop_t.order.totalQuantity == 75
    assert repo.open_positions()[0]["qty"] == 75 and b.brackets["AAA"]["qty"] == 75


async def test_stop_fill_after_partial_closes_remainder_via_sync():
    repo, ib, b, _, stop_t, _ = await _filled_bracket()
    b.set_prices({"AAA": 105.0})
    await b.submit_exit("AAA", 40, reason="partial")
    ib.fill(ib._trades[-1], 105.0)
    await b.sync()
    assert await b.update_stop("AAA", 99.0) is True  # trailing still works on the remainder
    assert stop_t.order.totalQuantity == 60 and stop_t.order.auxPrice == 99.0
    assert repo.open_positions()[0]["qty"] == 60 and repo.open_positions()[0]["stop"] == 99.0
    ib.fill(stop_t, 98.8)
    fills = await b.sync()
    assert [f.role for f in fills] == ["stop"] and fills[0].filled_qty == 60
    assert "AAA" not in b.brackets and repo.open_positions() == []
    closed = repo.closed_positions()[0]
    assert closed["exit_reason"] == "stop" and closed["exit_price"] == 98.8
    assert closed["realized_pnl"] == pytest.approx(5.0 * 40 + (98.8 - 100.0) * 60)


async def test_flatten_all_after_partial_sells_remainder():
    positions = [Position("DU123456", Stock("AAA", "SMART", "USD"), 100, 100.0)]
    repo, ib, b = await connected(FakeIB(positions=positions))
    await b.submit_bracket(bracket_req(qty=100))
    _, stop_t, target_t = ib._trades
    ib.fill(ib._trades[0], 100.0)
    await b.sync()
    b.set_prices({"AAA": 105.0})
    await b.submit_exit("AAA", 40, reason="partial")
    ib.fill(ib._trades[-1], 105.0)
    await b.sync()
    ib._positions = [Position("DU123456", Stock("AAA", "SMART", "USD"), 60, 100.0)]  # IB now reports 60
    out = await b.flatten_all("panic")
    assert [o.request.symbol for o in out] == ["AAA"] and out[0].request.qty == 60
    assert ib.placed[-1].action == "SELL" and ib.placed[-1].totalQuantity == 60
    assert sorted(ib.cancelled) == sorted([stop_t.order.orderId, target_t.order.orderId])
    assert repo.open_positions() == [] and b.brackets == {}
    closed = repo.closed_positions()[0]
    assert closed["exit_reason"] == "panic" and closed["qty"] == 60 and closed["meta"]["partials"][0]["qty"] == 40
    assert closed["realized_pnl"] == pytest.approx(5.0 * 40 + 5.0 * 60)


# ---------------- account / positions / orders ----------------
async def test_get_account_parses_values():
    _, _, b = await connected()
    a = await b.get_account()
    assert a.cash == 50000.5 and a.equity == 120000.25 and a.buying_power == 200000.0
    assert a.mode == "IBKR PAPER"


async def test_get_account_falls_back_to_summary():
    class NoValues(FakeIB):
        def accountValues(self, account=""):
            return []
    _, _, b = await connected(NoValues())
    a = await b.get_account()
    assert a.equity == 120000.25


async def test_get_positions_maps_stk_only():
    from ib_async import Forex
    positions = [
        Position("DU123456", Stock("AAA", "SMART", "USD"), 10, 100.0),
        Position("DU123456", Forex("EURUSD"), 1000, 1.1),
        Position("DU123456", Stock("GONE", "SMART", "USD"), 0, 10.0),
    ]
    _, _, b = await connected(FakeIB(positions=positions))
    b.set_prices({"AAA": 105.0})
    ps = await b.get_positions()
    assert len(ps) == 1
    p = ps[0]
    assert p.symbol == "AAA" and p.qty == 10 and p.avg_price == 100.0 and p.market_price == 105.0
    assert p.unrealized_pnl == pytest.approx(50.0)


async def test_open_orders_get_order_and_cancel():
    repo, ib, b = await connected()
    o = await b.submit_bracket(bracket_req())
    opened = await b.get_open_orders()
    assert sorted(x.id for x in opened) == sorted([o.id, *o.children])
    roles = {x.id: x.role for x in opened}
    assert roles[o.children[0]] == "stop" and roles[o.children[1]] == "target"
    got = await b.get_order(o.id)
    assert got is not None and got.status == "working" and got.request.symbol == "AAA"
    assert await b.get_order("nope") is None
    assert await b.cancel(o.id) is True
    assert ib.cancelled == [int(o.id)]
    assert (await b.get_order(o.id)).status == "cancelled"
    assert await b.cancel(o.id) is False  # already done
    assert {r["id"]: r["status"] for r in repo.orders()}[o.id] == "cancelled"


async def test_reconnect_rebuilds_bracket_tracking():
    repo, ib, b = await connected()
    await b.submit_bracket(bracket_req())
    ib.fill(ib._trades[0], 100.0)
    await b.sync()
    # a fresh broker instance on the same IB session + store picks the children back up
    b2 = IBKRBroker(settings(), repo, ib=ib)
    await b2.connect()
    br = b2.brackets["AAA"]
    assert br["stop"] is ib._trades[1] and br["target"] is ib._trades[2] and br["strategy"] == "t"
    assert await b2.update_stop("AAA", 97.0) is True
    assert repo.open_positions()[0]["stop"] == 97.0
