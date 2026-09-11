"""SQLite engine/session factory."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base


def init_db(path: Path | str) -> Engine:
    if str(path) == ":memory:":
        url = "sqlite+pysqlite:///:memory:"
    else:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite+pysqlite:///{p}"
    kwargs = {"connect_args": {"check_same_thread": False}}
    if str(path) == ":memory:":
        kwargs["poolclass"] = StaticPool  # one shared connection so every thread sees the same in-memory DB
    engine = create_engine(url, future=True, **kwargs)

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    Base.metadata.create_all(engine)
    return engine


def make_session_factory(engine: Engine):
    return sessionmaker(engine, expire_on_commit=False, future=True)
