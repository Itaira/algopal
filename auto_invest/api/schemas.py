"""Pydantic request bodies for the control API."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ProfileUpdate(BaseModel):
    name: str | None = None                      # conservative | moderate | aggressive
    risk_per_trade: float | None = Field(None, ge=0.0005, le=0.05)
    max_positions: int | None = Field(None, ge=1, le=50)
    daily_loss_limit: float | None = Field(None, ge=0.005, le=0.2)
    drawdown_halve: float | None = Field(None, ge=0.01, le=0.5)
    drawdown_halt: float | None = Field(None, ge=0.02, le=0.6)
    drawdown_hard_off: float | None = Field(None, ge=0.03, le=0.8)
    max_position_pct: float | None = Field(None, ge=0.01, le=1.0)
    max_sector_pct: float | None = Field(None, ge=0.05, le=1.0)
    sentiment_veto: bool | None = None
    kelly_cap: bool | None = None


class AllocationUpdate(BaseModel):
    allocations: dict[str, float]


class StandbyRequest(BaseModel):
    on: bool


class AgentToggle(BaseModel):
    enabled: bool


class BacktestRequest(BaseModel):
    strategy: str = "all"
    years: int = Field(5, ge=1, le=15)
    symbols: list[str] | None = None


class ParamsUpdate(BaseModel):
    params: dict


class OptimizeRequest(BaseModel):
    mode: Literal["quick", "thorough"] = "quick"
    objective: Literal["sharpe", "calmar"] = "sharpe"


class RoadmapToggle(BaseModel):
    done: bool
