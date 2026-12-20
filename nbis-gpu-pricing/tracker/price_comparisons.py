"""The price tables. Both take the DataFrame from price_database.read_prices()."""
from __future__ import annotations

import pandas as pd

from .breakeven_math import assumptions_for
from .settings import (GPUS, SOURCE_THIRD_PARTY, TIER_CLUSTER, TIER_MARKET_MEDIAN, TIER_ON_DEMAND,
                       TIER_SPOT_FLOOR, TIER_SPOT_LIVE)

KEY = ["provider", "gpu", "variant", "tier", "region", "min_gpus", "term_days"]
SUBJECT = "Nebius"
# Comparable = like-for-like single-GPU, full-price, SXM/HGX-class or marketplace median.
COMPARABLE_VARIANTS = {"SXM", "HGX", "marketplace"}


LIST_TIERS = {TIER_ON_DEMAND, TIER_SPOT_FLOOR, TIER_MARKET_MEDIAN, TIER_CLUSTER}


def latest(df: pd.DataFrame, as_of: pd.Timestamp | None = None, include_third_party: bool = True,
           max_age_days: int = 7) -> pd.DataFrame:
    """Most recent observation per series key at or before `as_of`.

    Stale list-price series are dropped: a series whose last observation is more than `max_age_days`
    older than that provider's newest list-price observation is treated as discontinued (e.g. a page
    row superseded by an API row that uses a different key). Dated spot observations are kept,
    because they are point-in-time readings, not a quote that can be 'current'."""
    d = df if as_of is None else df[df["ts_utc"] <= as_of]
    if not include_third_party:
        d = d[d["source_type"] != SOURCE_THIRD_PARTY]
    snap = d.sort_values("ts_utc").groupby(KEY, as_index=False).tail(1)
    is_list = snap["tier"].isin(LIST_TIERS)
    newest = d[d["tier"].isin(LIST_TIERS)].groupby("provider")["ts_utc"].max()
    cutoff = snap["provider"].map(newest) - pd.Timedelta(days=max_age_days)
    stale = is_list & (snap["ts_utc"] < cutoff)
    return snap[~stale].reset_index(drop=True)


def comparable_on_demand(snap: pd.DataFrame) -> pd.DataFrame:
    s = snap[(snap["tier"].isin([TIER_ON_DEMAND, TIER_MARKET_MEDIAN])) & (snap["min_gpus"] <= 8)]
    s = s[(s["is_floor_price"] == 0) & (s["variant"].isin(COMPARABLE_VARIANTS))]
    s = s[s["source_type"] != SOURCE_THIRD_PARTY]
    # cheapest single-node size per provider/GPU/variant (a provider's best like-for-like offer)
    idx = s.groupby(["provider", "gpu", "variant"])["usd_per_gpu_hr"].idxmin()
    return s.loc[idx]


def current_prices(df: pd.DataFrame) -> pd.DataFrame:
    """One row per GPU: each provider's cheapest like-for-like price today, and how Nebius compares."""
    snap = latest(df, include_third_party=False)
    comp = comparable_on_demand(snap)
    if comp.empty:
        return pd.DataFrame()
    t = comp.pivot_table(index="gpu", columns="provider", values="usd_per_gpu_hr", aggfunc="min")
    t = t.reindex([g for g in GPUS if g in t.index])
    others = t.drop(columns="Nebius", errors="ignore")
    spot = snap[(snap["provider"] == "Nebius") & (snap["tier"] == TIER_SPOT_FLOOR)].set_index("gpu")["usd_per_gpu_hr"]
    t["Nebius spot from"] = spot.groupby(level=0).min().reindex(t.index)
    if "Nebius" in t:
        t["Nebius vs others %"] = (t["Nebius"] / others.median(axis=1) - 1) * 100
    t.columns.name = None
    return t.reset_index()


def price_history(df: pd.DataFrame) -> pd.DataFrame:
    """Every collected on-demand price over time (comparable rows only)."""
    d = df[(df["tier"] == TIER_ON_DEMAND) & (df["source_type"] != SOURCE_THIRD_PARTY) & (df["is_floor_price"] == 0)
           & (df["min_gpus"] <= 8) & ~df["variant"].isin(["PCIe", "NVL"])]
    return (d.groupby(["ts_utc", "gpu", "provider"], as_index=False)["usd_per_gpu_hr"].min()
            .sort_values(["gpu", "provider", "ts_utc"]).reset_index(drop=True))


def spot_history(df: pd.DataFrame) -> pd.DataFrame:
    """Nebius hourly spot price by GPU and region."""
    d = df[(df["provider"] == SUBJECT) & (df["tier"] == TIER_SPOT_LIVE)]
    return d[["ts_utc", "gpu", "region", "usd_per_gpu_hr"]].sort_values(["gpu", "region", "ts_utc"]).reset_index(drop=True)


def spot_summary(spot: pd.DataFrame, now: pd.DataFrame) -> pd.DataFrame:
    """One row per GPU and region over the last 30 days of spot_history(), set against today's on-demand prices."""
    spot = spot[spot["ts_utc"] > spot["ts_utc"].max() - pd.Timedelta(days=30)]
    prices = now.set_index("gpu") if "gpu" in now else pd.DataFrame()
    rivals = prices.drop(columns=["Nebius", "Nebius spot from", "Nebius vs others %"], errors="ignore").min(axis=1)
    nebius = prices.get("Nebius", pd.Series(dtype=float))
    rows = []
    for (gpu, region), s in spot.groupby(["gpu", "region"])["usd_per_gpu_hr"]:
        median, rival = s.median(), rivals.get(gpu, float("nan"))
        a, above = assumptions_for(gpu), s > rival
        longest = above.groupby((~above).cumsum()).sum().max()  # one point per hour
        rows.append({
            "gpu": gpu, "region": region, "now": s.iloc[-1], "median": median,
            "swing %": s.std(ddof=0) / s.mean() * 100,
            "median below on-demand %": (1 - median / nebius.get(gpu, float("nan"))) * 100,
            "cheapest rival on-demand": rival,
            "hours above rival %": above.mean() * 100 if pd.notna(rival) else float("nan"),
            "longest stretch above rival (h)": longest if pd.notna(rival) else float("nan"),
            "median spot / cost": median / (a.fixed_hr + a.power_hr),
        })
    return pd.DataFrame(rows)
