"""Start the platform: python run.py  (reads .env; dashboard at http://localhost:8000)"""
from __future__ import annotations

import uvicorn

from auto_invest.app import create_app
from auto_invest.config import get_settings


def main():
    s = get_settings()
    print(f"KINETIC Bots starting in {s.mode_label} mode (broker={s.broker}, data={s.data_provider}, "
          f"profile={s.risk_profile}) -> http://localhost:{s.port}")
    uvicorn.run(create_app(s), host="0.0.0.0", port=s.port, log_level=s.log_level.lower())


if __name__ == "__main__":
    main()
