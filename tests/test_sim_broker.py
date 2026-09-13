import pytest

from auto_invest.broker.base import MissingStopError, OrderRequest
from auto_invest.broker.sim import SimBroker
from auto_invest.store.repo import Repo


def mk(cash=100_000.0):
    repo = Repo.from_path(":memory:")
    b = SimBroker(repo, starting_cash=cash)
    b.set_prices({"AAA": 100.0})
    return repo, b


async def test_bracket_buy_costs_and_stop_fill():
    repo, b = mk()
    o = await b.submit_bracket(OrderRequest("AAA", 100, "buy", stop_loss=95, take_profit=110, strategy="t"))
    assert o.status == "filled" and o.filled_price == pytest.approx(100.05)
    assert b.cash == pytest.approx(100_000 - 100.05 * 100 - 1.0)
    assert len(repo.open_positions()) == 1
    acct = await b.get_account()
    assert acct.equity == pytest.approx(b.cash + 100 * 100.0)
    fills = b.on_bar("AAA", {"open": 99, "high": 99.5, "low": 94, "close": 94.5})
    assert len(fills) == 1 and fills[0].role == "stop"
    assert fills[0].filled_price == pytest.approx(95 * (1 - 0.0005))    # traded through the stop: fills at the stop
    assert repo.open_positions() == [] and repo.closed_positions()[0]["exit_reason"] == "stop"
    # realized P&L is after both commissions, like the backtester's
    assert repo.closed_positions()[0]["realized_pnl"] == pytest.approx((95 * (1 - 0.0005) - 100.05) * 100 - 2.0)


async def test_gap_below_the_stop_fills_at_the_open():
    _, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=95, take_profit=110))
    fills = b.on_bar("AAA", {"open": 93, "high": 96, "low": 92, "close": 95.5})
    assert fills[0].role == "stop" and fills[0].filled_price == pytest.approx(93 * (1 - 0.0005))


async def test_gap_above_the_target_fills_at_the_open_or_quote():
    _, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=95, take_profit=110))
    fills = b.on_bar("AAA", {"open": 112, "high": 113, "low": 111, "close": 112})
    assert fills[0].role == "target" and fills[0].filled_price == pytest.approx(112 * (1 - 0.0005))
    _, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=95, take_profit=110))
    fills = b.set_prices({"AAA": 111.0})                                 # a quote above the limit fills at the quote
    assert fills[0].role == "target" and fills[0].filled_price == pytest.approx(111 * (1 - 0.0005))


async def test_target_fill_and_stop_priority():
    _, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=95, take_profit=110))
    fills = b.on_bar("AAA", {"open": 100, "high": 111, "low": 99, "close": 110.5})
    assert fills[0].role == "target" and fills[0].filled_price == pytest.approx(110 * (1 - 0.0005))
    _, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=95, take_profit=110))
    fills = b.on_bar("AAA", {"open": 100, "high": 111, "low": 94, "close": 100})
    assert fills[0].role == "stop"  # conservative: stop wins when both are hit


async def test_entry_without_stop_is_refused():
    _, b = mk()
    with pytest.raises(MissingStopError):
        await b.submit_bracket(OrderRequest("AAA", 10, "buy"))
    o = await b.submit_bracket(OrderRequest("AAA", 10_000, "buy", stop_loss=95))
    assert o.status == "rejected" and "insufficient" in o.reason


async def test_buy_stop_entry_fills_when_crossed():
    _, b = mk()
    o = await b.submit_bracket(OrderRequest("AAA", 10, "buy", order_type="stop", stop_price=102, stop_loss=97))
    assert o.status == "working"
    b.set_prices({"AAA": 101})
    assert b.process_working_orders() == []
    b.set_prices({"AAA": 103})
    fills = b.process_working_orders()
    assert len(fills) == 1 and fills[0].filled_price == pytest.approx(103 * 1.0005)


async def test_restart_restores_positions_and_cash():
    repo, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=95, strategy="s"))
    cash = b.cash
    b2 = SimBroker(repo, starting_cash=1.0)
    assert b2.cash == cash and "AAA" in b2.positions and b2.positions["AAA"]["stop"] == 95
    assert await b2.update_stop("AAA", 98)
    assert repo.open_positions()[0]["stop"] == 98
    out = await b2.flatten_all("kill")
    assert len(out) == 1 and b2.positions == {}


async def test_partial_exit_reduces_position_and_records_pnl():
    repo, b = mk()
    await b.submit_bracket(OrderRequest("AAA", 100, "buy", stop_loss=95, strategy="s"))
    b.set_prices({"AAA": 105})
    o = await b.submit_exit("AAA", 40, "partial")
    assert o.filled_qty == 40 and b.positions["AAA"]["qty"] == 60
    pos = repo.open_positions("s")[0]
    assert pos["qty"] == 60 and pos["meta"]["partials"][0]["qty"] == 40
    assert pos["meta"]["realized_partial"] == pytest.approx((105 * (1 - 0.0005) - 100.05) * 40 - 1.0)
    b.set_prices({"AAA": 110})
    await b.submit_exit("AAA", 60, "exit")
    closed = repo.closed_positions("s")[0]
    assert closed["realized_pnl"] == pytest.approx(pos["meta"]["realized_partial"] + (110 * (1 - 0.0005) - 100.05) * 60
                                                   - 1.0 - 1.0)            # exit and entry commissions
    assert repo.closed_positions_today("s") and repo.positions_opened_today("s") == 1
