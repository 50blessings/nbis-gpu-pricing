"""SQLite storage. One row per observed price; INSERT OR IGNORE keeps re-runs idempotent."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from .settings import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc           TEXT NOT NULL,           -- ISO-8601 UTC observation time
    provider         TEXT NOT NULL,
    gpu              TEXT NOT NULL,           -- H100 | H200 | B200 | B300
    variant          TEXT NOT NULL DEFAULT '',-- SXM | PCIe | NVL | HGX ...
    tier             TEXT NOT NULL,
    region           TEXT NOT NULL DEFAULT '',
    usd_per_gpu_hr   REAL NOT NULL,
    min_gpus         INTEGER NOT NULL DEFAULT 1,
    term_days        INTEGER NOT NULL DEFAULT 0, -- commitment term in days (0 = none / on-demand)
    includes_cpu_ram INTEGER NOT NULL DEFAULT 1,
    is_floor_price   INTEGER NOT NULL DEFAULT 0, -- 1 = "from"/"starts at" price, not a firm quote
    source_type      TEXT NOT NULL,
    source_url       TEXT NOT NULL,
    notes            TEXT NOT NULL DEFAULT '',
    UNIQUE (ts_utc, provider, gpu, variant, tier, region, min_gpus, term_days)
);
CREATE INDEX IF NOT EXISTS idx_prices_lookup ON prices (provider, gpu, tier, ts_utc);
"""

COLUMNS = [
    "ts_utc", "provider", "gpu", "variant", "tier", "region", "usd_per_gpu_hr",
    "min_gpus", "term_days", "includes_cpu_ram", "is_floor_price", "source_type", "source_url", "notes",
]


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def connect(path: Path | str = DB_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path))
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def insert_rows(rows: Iterable[dict], path: Path | str = DB_PATH) -> int:
    """Insert observation dicts; returns the number of NEW rows."""
    n = 0
    with connect(path) as con:
        for r in rows:
            vals = {
                "variant": "", "region": "", "min_gpus": 1, "term_days": 0, "includes_cpu_ram": 1,
                "is_floor_price": 0, "notes": "", **r,
            }
            cur = con.execute(
                f"INSERT OR IGNORE INTO prices ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                [vals[c] for c in COLUMNS],
            )
            n += cur.rowcount
    return n


def read_prices(path: Path | str = DB_PATH) -> pd.DataFrame:
    with connect(path) as con:
        df = pd.read_sql_query("SELECT * FROM prices", con)
    if not df.empty:
        df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True)
    return df
