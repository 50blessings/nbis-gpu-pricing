"""Collector registry. Each collector takes a UTC timestamp string and returns observation dicts."""
from __future__ import annotations

from . import competitor_prices as competitors, nebius_prices as nebius

REGISTRY = {
    "nebius": nebius.collect,
    "nebius-spot": nebius.collect_spot,
    "runpod": competitors.collect_runpod,
    "lambda": competitors.collect_lambda,
    "voltagepark": competitors.collect_voltagepark,
    "vast": competitors.collect_vast,
}


def run_all(ts: str, only: list[str] | None = None) -> tuple[list[dict], dict[str, str]]:
    """Run every collector independently; one failing site never stops the others."""
    rows, status = [], {}
    for name, fn in REGISTRY.items():
        if only and name not in only:
            continue
        try:
            got = fn(ts)
            rows.extend(got)
            status[name] = f"ok ({len(got)} rows)"
        except Exception as exc:
            status[name] = f"FAILED: {type(exc).__name__}: {exc}"
    return rows, status
