"""Application settings loaded from environment / .env (pydantic-settings)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

LIVE_CONFIRMATION = "I_UNDERSTAND"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Execution
    broker: Literal["sim", "ibkr"] = "sim"
    sim_starting_cash: float = 100_000.0
    ibkr_host: str = "127.0.0.1"
    ibkr_port: int = 7497  # TWS paper; 4002 = Gateway paper
    ibkr_client_id: int = 7
    ibkr_live: bool = False
    confirm_real_money: str = ""

    # Intelligence
    anthropic_api_key: str | None = None
    sentiment_model: str = "claude-opus-5"

    # Massive (ex-Polygon) intraday history backfill
    massive_api_key: str | None = None
    massive_base_url: str = "https://api.massive.com"

    # Risk / behaviour
    risk_profile: str = "moderate"
    universe_size: int = 60
    auto_start: bool = True
    data_provider: Literal["yf", "fake"] = "yf"
    daily_execution: Literal["next_open", "immediate"] = "next_open"

    # Fast intraday layer
    fast_tick_seconds: float = 5.0
    watchdog_interval_s: float = 900.0                     # behaviour watchdog cadence
    watchdog_auto_pause: bool = True                       # pause a bot automatically at critical risk (>= 0.9)
    intraday_watchlist_size: int = 30
    stream: Literal["auto", "polling", "ibkr"] = "auto"   # auto: ibkr when BROKER=ibkr, else polling
    commission_per_share: float = 0.005                    # IBKR Pro; set 0 for IBKR Lite (US residents)
    min_commission: float = 1.0
    slippage_pct: float = 0.0005
    # Interest on idle cash: annual rate paid by the SimBroker (credited daily) and used by backtests when the
    # T-bill history is off or unavailable. 0.04 ~ the 13-week T-bill in Sept 2026 (3.9%).
    cash_yield: float = 0.04
    cash_yield_history: bool = True        # backtests use the 13-week T-bill history (^IRX) day by day

    # Infra
    data_dir: Path = Path("data")
    port: int = 8000
    log_level: str = "INFO"

    @property
    def is_live_allowed(self) -> bool:
        """Real money is only allowed with BOTH gates set explicitly."""
        return bool(self.ibkr_live) and self.confirm_real_money == LIVE_CONFIRMATION

    @property
    def db_path(self) -> Path:
        return self.data_dir / "auto_invest.db"

    @property
    def mode_label(self) -> str:
        if self.broker == "sim":
            return "SIM"
        return "IBKR LIVE" if self.is_live_allowed else "IBKR PAPER"


@lru_cache
def get_settings() -> Settings:
    return Settings()
