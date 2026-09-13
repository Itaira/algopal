"""BaseAgent: a supervised asyncio loop with pause/resume, heartbeat, backoff, and persisted logs."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime

from ..store.repo import Repo

log = logging.getLogger("agents")


class BaseAgent:
    name: str = "agent"

    def __init__(self, name: str, interval_s: float, repo: Repo):
        self.name = name
        self.interval_s = interval_s
        self.repo = repo
        self.state = "stopped"          # stopped | running | paused | error
        self.runs = 0
        self.errors = 0
        self.consecutive_errors = 0
        self.last_error: str | None = None
        self.last_run: datetime | None = None
        self.last_ok: datetime | None = None
        self.next_run: datetime | None = None
        self.last_message = ""
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._backoff = 0.0
        self.max_backoff = 900.0
        self.hold = lambda: False       # set by the orchestrator: True while the whole engine is in standby

    # ---- lifecycle ----
    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self.state = "running"
        self._task = asyncio.create_task(self._loop(), name=f"agent:{self.name}")
        self.log(f"started (every {self.interval_s:.0f}s)")

    async def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=10)
            except (TimeoutError, asyncio.CancelledError):
                self._task.cancel()
        self.state = "stopped"
        self.log("stopped")

    def pause(self, reason: str = "") -> None:
        if self.state != "paused":
            self.state = "paused"
            self.log(f"paused {reason}".strip(), "WARN")

    def resume(self) -> None:
        if self.state == "paused":
            self.state = "running"
            self._wake.set()
            self.log("resumed")

    def trigger(self) -> None:
        """Run as soon as possible."""
        self._wake.set()

    # ---- loop ----
    async def _loop(self) -> None:
        while not self._stop.is_set():
            if self.state == "paused" or self.hold():
                await self._sleep(1.0)
                continue
            started = datetime.now(UTC).replace(tzinfo=None)
            t0 = time.monotonic()
            try:
                self.last_run = started
                msg = await self.run_once()
                self.runs += 1
                self.consecutive_errors = 0
                self._backoff = 0.0
                self.last_ok = started
                self.last_message = msg or ""
                if self.state == "error":
                    self.state = "running"
                self.repo.add_agent_run(self.name, started, True, self.last_message)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.errors += 1
                self.consecutive_errors += 1
                self.last_error = f"{type(e).__name__}: {e}"
                self.state = "error"
                self._backoff = min(self.max_backoff, max(self.interval_s, self._backoff * 2 or self.interval_s))
                self.log(f"run failed: {self.last_error} (backoff {self._backoff:.0f}s)", "ERROR")
                log.exception("agent %s failed", self.name)
                self.repo.add_agent_run(self.name, started, False, self.last_error)
            elapsed = time.monotonic() - t0
            delay = max(min(1.0, self.interval_s), (self._backoff or self.interval_s) - elapsed)
            self.next_run = datetime.now(UTC).replace(tzinfo=None).replace(microsecond=0)
            self.next_run = self.next_run.fromtimestamp(self.next_run.timestamp() + delay)
            await self._sleep(delay)

    async def _sleep(self, seconds: float) -> None:
        self._wake.clear()
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=seconds)
        except TimeoutError:
            pass

    async def run_once(self) -> str | None:  # pragma: no cover - abstract
        raise NotImplementedError

    # ---- reporting ----
    def log(self, message: str, level: str = "INFO") -> None:
        getattr(log, level.lower() if level != "WARN" else "warning")("[%s] %s", self.name, message)
        try:
            self.repo.add_log(self.name, message, level)
        except Exception as e:  # noqa: BLE001
            log.debug("could not persist log line: %s", e)

    def status(self) -> dict:
        state = "standby" if self.hold() and self.state in ("running", "error") else self.state
        return dict(name=self.name, state=state, interval=self.interval_s, runs=self.runs, errors=self.errors,
                    last_error=self.last_error, last_run=self.last_run.isoformat() if self.last_run else None,
                    last_ok=self.last_ok.isoformat() if self.last_ok else None,
                    next_run=self.next_run.isoformat() if self.next_run else None, last_message=self.last_message)
