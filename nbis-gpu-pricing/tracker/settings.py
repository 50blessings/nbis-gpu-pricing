"""Shared constants and ASSUMPTIONS. Everything labelled ASSUMPTION is a scenario input,
not an observed fact; change it in one place and every downstream number updates."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("GPU_TRACKER_DB", ROOT / "data" / "prices.db"))  # override if your folder is on a network/cloud drive

USER_AGENT = (
    "gpu-price-tracker/0.1 (student research project; reads public pricing pages)"
)

GPUS = ["H100", "H200", "B200", "B300"]

# Tier vocabulary (stored in prices.tier)
TIER_ON_DEMAND = "on_demand"            # self-serve list price per GPU-hour
TIER_SPOT_FLOOR = "preemptible_from"    # published "from" price for preemptible/spot (a floor, not live)
TIER_SPOT_LIVE = "spot_live"            # live spot observation by region
TIER_MARKET_MEDIAN = "marketplace_median"  # marketplaces (Vast.ai): median of rentable offers
TIER_CLUSTER = "cluster_commit"         # published cluster / term pricing

SOURCE_OFFICIAL = "official_page"
SOURCE_API = "api"
SOURCE_THIRD_PARTY = "third_party"

# ---------------------------------------------------------------------------
# FINANCE ASSUMPTIONS (ASSUMPTION - replace with sourced numbers where you find them).
# All-in capex per GPU = server share + networking + installation, not just the chip.
# ---------------------------------------------------------------------------
CAPEX_PER_GPU_USD = {"H100": 30_000, "H200": 35_000, "B200": 50_000, "B300": 60_000}
CAPEX_RANGE_PCT = 0.20           # +/- hardware cost shown in the breakeven table
DEPRECIATION_YEARS = 5           # straight line
COST_OF_CAPITAL = 0.10           # annual financing charge on capex
POWER_KW_PER_GPU = {"H100": 1.3, "H200": 1.3, "B200": 1.8, "B300": 1.9}  # server-level share
PUE = 1.3
ELECTRICITY_USD_PER_KWH = 0.08
FIXED_OPEX_USD_PER_GPU_HR = 0.25  # colo space, network, staff, support - incurred even if idle

HOURS_PER_YEAR = 8760
