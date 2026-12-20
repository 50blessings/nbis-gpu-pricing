"""Nebius list prices (on-demand + preemptible 'from') and spot price history.

List prices: docs.nebius.com/compute/resources/pricing.md, falling back to nebius.com/prices.
Spot: the no-login API behind the graph on nebius.com/spot-prices. It is undocumented, so it can change
without notice, and it only goes back 30 days.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from ..settings import (SOURCE_API, SOURCE_OFFICIAL, TIER_ON_DEMAND, TIER_SPOT_FLOOR, TIER_SPOT_LIVE)
from .fetch_and_parse import html_to_lines, obs, polite_get, prices_in

PROVIDER = "Nebius"
DOCS_URL = "https://docs.nebius.com/compute/resources/pricing.md"
PRICES_URL = "https://nebius.com/prices"
GPU_RE = re.compile(r"\b(H100|H200|B200|B300)\b", re.I)
EXCLUDE_RE = re.compile(r"GB200|GB300|NVL72", re.I)


def parse_docs_markdown(text: str, ts: str, url: str = DOCS_URL) -> list[dict]:
    """Table rows such as '| NVIDIA B200 NVLink | \\$8.50 | 1 GPU hour |'. USD only: skip other currencies."""
    seen: set[tuple[str, str]] = set()
    rows = []
    for line in text.splitlines():
        if "|" not in line or "₪" in line or "€" in line or "£" in line:
            continue
        m = GPU_RE.search(line)
        if not m or EXCLUDE_RE.search(line):
            continue
        prices = prices_in(line)
        if not prices:
            continue
        gpu = m.group(1).upper()
        tier = TIER_SPOT_FLOOR if "preemptible" in line.lower() else TIER_ON_DEMAND
        if (gpu, tier) in seen:  # the page repeats tables per tab; keep the first (USD) one
            continue
        seen.add((gpu, tier))
        rows.append(obs(PROVIDER, gpu, tier, prices[0].value, ts, url, source_type=SOURCE_OFFICIAL,
                        variant="HGX", is_floor=(tier == TIER_SPOT_FLOOR),
                        notes="bundled GPU+vCPU+RAM per Oct-2025 billing change"))
    return rows


def parse_prices_page(text_or_html: str, ts: str, url: str = PRICES_URL) -> list[dict]:
    lines = html_to_lines(text_or_html)
    rows, seen = [], set()
    for i, line in enumerate(lines):
        m = re.search(r"HGX\s+(H100|H200|B200|B300)\b", line, re.I)
        if not m:
            continue
        gpu = m.group(1).upper()
        block = [line]
        for nxt in lines[i + 1 : i + 9]:
            if re.search(r"\bNVIDIA\b", nxt):
                break
            block.append(nxt)
        found = prices_in("\n".join(block))
        on_demand = max((p.value for p in found if not p.is_floor), default=None)
        for p in found:
            # Mid-2026 rows were '$2.15 | $3.85' (preemptible, on-demand) with no 'from': the highest price is on-demand.
            tier = TIER_ON_DEMAND if p.value == on_demand and not p.is_floor else TIER_SPOT_FLOOR
            if (gpu, tier) in seen:
                continue
            seen.add((gpu, tier))
            rows.append(obs(PROVIDER, gpu, tier, p.value, ts, url, source_type=SOURCE_OFFICIAL,
                            variant="HGX", is_floor=p.is_floor,
                            notes="bundled GPU+vCPU+RAM per Oct-2025 billing change"))
    return rows


def collect(ts: str) -> list[dict]:
    try:
        rows = parse_docs_markdown(polite_get(DOCS_URL), ts)
        if len({r["gpu"] for r in rows if r["tier"] == TIER_ON_DEMAND}) >= 3:
            return rows
    except Exception as exc:  # fall through to the prices page
        print(f"[nebius] docs source failed: {exc}")
    return parse_prices_page(polite_get(PRICES_URL), ts)


# ---------------------------------------------------------------------------- spot history
SPOT_URL = "https://api.nebius.cloud/billing/v1alpha1/spot-price"


def parse_spot_series(payload: dict, ts: str, url: str = SPOT_URL) -> list[dict]:
    """One row per hourly point. Each row is stamped with the point's own time, so re-runs add only new hours."""
    rows = []
    for item in payload.get("items", []):
        title = item.get("productTitle", "")
        m = GPU_RE.search(title)
        if not m or EXCLUDE_RE.search(title) or item.get("currency") != "usd":
            continue
        for point in item.get("points", []):
            rows.append(obs(PROVIDER, m.group(1).upper(), TIER_SPOT_LIVE, float(point["value"]),
                            point["timestamp"].replace("Z", "+00:00"), url, source_type=SOURCE_API,
                            variant="HGX", region=item["region"]))
    return rows


def collect_spot(ts: str) -> list[dict]:
    skus = [i["skuId"] for i in json.loads(polite_get(f"{SPOT_URL}?pageSize=100"))["items"]
            if GPU_RE.search(i["productTitle"]) and not EXCLUDE_RE.search(i["productTitle"])]
    end = datetime.fromisoformat(ts)
    start = end - timedelta(days=30) + timedelta(hours=1)  # the API rejects anything older than 30 days
    query = (f"filters.startTime={start:%Y-%m-%dT%H:%M:%SZ}&filters.endTime={end:%Y-%m-%dT%H:%M:%SZ}"
             "&aggregation.granularity=GRANULARITY_HOUR_1&aggregation.method=METHOD_LAST_PRICE")
    rows = []
    for i in range(0, len(skus), 4):  # four per request, like the site's own graph
        ids = "".join(f"&filters.skuIds={s}" for s in skus[i:i + 4])
        rows += parse_spot_series(json.loads(polite_get(f"{SPOT_URL}/list-series?{query}{ids}")), ts)
    return rows
