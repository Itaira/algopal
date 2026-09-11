"""Broker protocol shared by SimBroker and IBKRBroker. Entries MUST carry a stop."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol, runtime_checkable

Side = Literal["buy", "sell"]
OrderType = Literal["market", "limit", "stop", "stop_limit"]


@dataclass
class Account:
    cash: float
    equity: float
    buying_power: float
    mode: str = "SIM"


@dataclass
class BrokerPosition:
    symbol: str
    qty: int
    avg_price: float
    market_price: float

    @property
    def unrealized_pnl(self) -> float:
        return (self.market_price - self.avg_price) * self.qty

    @property
    def notional(self) -> float:
        return self.market_price * self.qty


@dataclass
class OrderRequest:
    symbol: str
    qty: int
    side: Side
    order_type: OrderType = "market"
    limit_price: float | None = None
    stop_price: float | None = None      # for stop/stop_limit entries, the trigger
    stop_loss: float | None = None       # bracket child: protective stop
    take_profit: float | None = None     # bracket child: target
    strategy: str = ""
    tif: str = "day"
    ref_price: float | None = None       # last known price (SimBroker fallback when no quote yet)
    meta: dict = field(default_factory=dict)


@dataclass
class BrokerOrder:
    id: str
    request: OrderRequest
    status: str = "new"                  # new|working|filled|cancelled|rejected
    filled_qty: int = 0
    filled_price: float | None = None
    filled_at: datetime | None = None
    commission: float = 0.0
    children: list[str] = field(default_factory=list)
    role: str = "entry"                  # entry|stop|target|exit
    parent_id: str | None = None
    reason: str = ""


class BrokerError(Exception):
    pass


class MissingStopError(BrokerError):
    pass


@runtime_checkable
class Broker(Protocol):
    mode: str

    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    @property
    def is_connected(self) -> bool: ...
    async def get_account(self) -> Account: ...
    async def get_positions(self) -> list[BrokerPosition]: ...
    async def submit_bracket(self, req: OrderRequest) -> BrokerOrder: ...
    async def submit_exit(self, symbol: str, qty: int, reason: str = "") -> BrokerOrder: ...
    async def cancel(self, order_id: str) -> bool: ...
    async def get_open_orders(self) -> list[BrokerOrder]: ...
    async def get_order(self, order_id: str) -> BrokerOrder | None: ...
    async def flatten_all(self, reason: str = "flatten") -> list[BrokerOrder]: ...
    async def update_stop(self, symbol: str, new_stop: float) -> bool: ...


def validate_entry(req: OrderRequest) -> None:
    if req.qty <= 0:
        raise BrokerError("qty must be positive")
    if req.side == "buy" and (req.stop_loss is None or req.stop_loss <= 0):
        raise MissingStopError(f"entry for {req.symbol} has no stop-loss; refusing")
    ref = req.limit_price or req.stop_price
    if req.side == "buy" and ref is not None and req.stop_loss >= ref:
        raise BrokerError(f"stop {req.stop_loss} must be below entry {ref}")
