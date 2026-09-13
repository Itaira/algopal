"""Trade protections, reimplemented from freqtrade's documented rules (freqtrade is GPLv3; no code copied).

- CooldownPeriod: no new entry in a symbol for `cooldown_bars` after any exit in it.
- StoplossGuard: `slg_limit` stop-outs in a symbol within `slg_lookback` bars lock that symbol for `slg_lock`
  bars; `slg_global_limit` stop-outs across all symbols within `slg_global_lookback` bars lock the whole bot.
- LowProfitPairs: a symbol with at least `lp_limit` closed trades in `lp_lookback` bars whose summed return is
  below `lp_required` is locked for `lp_lock` bars.

Time is measured in bars of the bot's own timeframe (the backtest's timeline index), evaluated after each bar."""
from __future__ import annotations

from dataclasses import asdict, dataclass

PRESETS: dict[str, dict] = {
    "none": {},
    "cooldown": dict(cooldown_bars=5),
    "slguard": dict(slg_limit=2, slg_lookback=20, slg_lock=20, slg_global_limit=4, slg_global_lookback=3, slg_global_lock=3),
    "lowprofit": dict(lp_limit=3, lp_lookback=120, lp_required=0.0, lp_lock=60),
}
PRESETS["all"] = {**PRESETS["cooldown"], **PRESETS["slguard"], **PRESETS["lowprofit"]}


@dataclass
class ProtectionConfig:
    cooldown_bars: int = 0
    slg_limit: int = 0
    slg_lookback: int = 20
    slg_lock: int = 20
    slg_global_limit: int = 0
    slg_global_lookback: int = 3
    slg_global_lock: int = 3
    lp_limit: int = 0
    lp_lookback: int = 120
    lp_required: float = 0.0
    lp_lock: int = 60

    @classmethod
    def from_spec(cls, spec: str | None) -> ProtectionConfig:
        """"all", "cooldown+slguard", or "cooldown_bars=3,lp_limit=4" (presets and overrides can mix)."""
        cfg: dict = {}
        for part in (spec or "").replace("+", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if "=" in part:
                k, v = part.split("=", 1)
                cfg[k.strip()] = float(v) if "." in v else int(v)
            elif part in PRESETS:
                cfg.update(PRESETS[part])
            else:
                raise ValueError(f"unknown protection {part!r}; presets: {', '.join(PRESETS)}")
        return cls(**cfg)

    @property
    def active(self) -> bool:
        return bool(self.cooldown_bars or self.slg_limit or self.slg_global_limit or self.lp_limit)


class Protections:
    def __init__(self, cfg: ProtectionConfig):
        self.cfg = cfg
        self.closes: list[tuple[int, str, str, float]] = []      # (bar, symbol, reason, return)
        self.locks: dict[str, int] = {}                          # symbol or "*" -> locked until bar (exclusive)
        self.blocked: dict[str, int] = {"cooldown": 0, "slguard": 0, "slguard_global": 0, "lowprofit": 0}
        self._why: dict[str, str] = {}

    def _lock(self, key: str, until: int, why: str) -> None:
        if until > self.locks.get(key, -1):
            self.locks[key] = until
            self._why[key] = why

    def on_close(self, bar: int, symbol: str, reason: str, ret: float) -> None:
        c = self.cfg
        self.closes.append((bar, symbol, reason, ret))
        if c.cooldown_bars:
            self._lock(symbol, bar + 1 + c.cooldown_bars, "cooldown")
        if c.slg_limit and reason == "stop":
            n = sum(1 for b, s, r, _ in self.closes if s == symbol and r == "stop" and b > bar - c.slg_lookback)
            if n >= c.slg_limit:
                self._lock(symbol, bar + 1 + c.slg_lock, "slguard")
        if c.slg_global_limit and reason == "stop":
            n = sum(1 for b, _, r, _ in self.closes if r == "stop" and b > bar - c.slg_global_lookback)
            if n >= c.slg_global_limit:
                self._lock("*", bar + 1 + c.slg_global_lock, "slguard_global")
        if c.lp_limit:
            recent = [x for b, s, _, x in self.closes if s == symbol and b > bar - c.lp_lookback]
            if len(recent) >= c.lp_limit and sum(recent) < c.lp_required:
                self._lock(symbol, bar + 1 + c.lp_lock, "lowprofit")

    def allowed(self, symbol: str, bar: int) -> bool:
        for key in ("*", symbol):
            if self.locks.get(key, -1) > bar:
                self.blocked[self._why[key]] += 1
                return False
        return True

    def summary(self) -> dict:
        return dict(config={k: v for k, v in asdict(self.cfg).items() if v}, blocked=self.blocked)
