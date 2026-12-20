"""Matplotlib charts (light mode, validated categorical slots from the project palette)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
import numpy as np

from . import settings as C
from . import breakeven_math as finance

BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SERIES = [BLUE, ORANGE, AQUA, MAGENTA, YELLOW]


def _style(ax, title: str, subtitle: str = ""):
    ax.set_facecolor("white")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=12, color=INK, fontweight="bold", pad=22 if subtitle else 10)
    if subtitle:
        ax.text(0, 1.03, subtitle, transform=ax.transAxes, fontsize=9, color=INK2)


def _save(fig, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def current_prices(table, out: Path):
    providers = [p for p in ["Nebius", "RunPod", "Lambda", "Vast.ai"] if p in table]
    gpus = list(table["gpu"])
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    w = 0.8 / (len(providers) + 1)
    x = np.arange(len(gpus))
    for i, p in enumerate(providers):
        vals = list(table[p])
        bars = ax.bar(x + (i - len(providers) / 2) * w + w / 2, vals, w * 0.92, color=SERIES[i], label=p)
        for b, v in zip(bars, vals):
            if not np.isnan(v):
                ax.text(b.get_x() + b.get_width() / 2, v + 0.12, f"{v:.2f}", ha="center", fontsize=7.5, color=INK)
    fv = list(table["Nebius spot from"])
    bars = ax.bar(x + (len(providers) / 2) * w + w / 2, fv, w * 0.92, facecolor="white", edgecolor=BLUE,
                  hatch="////", linewidth=1.2, label="Nebius spot, published 'from' price")
    for b, v in zip(bars, fv):
        if not np.isnan(v):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.12, f"{v:.2f}", ha="center", fontsize=7.5, color=INK)
    ax.set_xticks(x, gpus)
    ax.set_ylabel("USD per GPU-hour", color=INK2, fontsize=9)
    _style(ax, "On-demand price per GPU-hour, by provider",
           "Single-node, SXM/HGX-class list prices. Voltage Park excluded: 'starts at' price, configuration unstated.")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    return _save(fig, out)


def price_history(history, out: Path):
    """On-demand list price over time, one panel per GPU, one step line per provider (comparable rows only)."""
    import pandas as pd

    d = history.assign(ts=pd.to_datetime(history["ts_utc"], utc=True, format="ISO8601"))
    gpus = [g for g in C.GPUS if g in set(d["gpu"])]
    fig, axes = plt.subplots(len(gpus), 1, figsize=(8.4, 2.3 * len(gpus)), sharex=True, squeeze=False)
    providers = ["Nebius", "RunPod", "Lambda", "Vast.ai"]
    for ax, gpu in zip(axes[:, 0], gpus):
        for i, p in enumerate(providers):
            s = d[(d.gpu == gpu) & (d.provider == p)].set_index("ts")["usd_per_gpu_hr"].sort_index()
            if s.empty:
                continue
            ax.step(s.index, s.values, where="post", color=SERIES[i], linewidth=2, label=p)
            ax.plot(s.index, s.values, "o", color=SERIES[i], markersize=3)
        _style(ax, gpu)
        ax.set_ylabel("USD / GPU-hr", color=INK2, fontsize=8)
        ax.legend(frameon=False, fontsize=7.5, loc="upper left", ncol=4)
    axes[0, 0].set_title(f"On-demand price per GPU-hour over time: {gpus[0]}", loc="left", fontsize=12, color=INK,
                         fontweight="bold", pad=22)
    axes[0, 0].text(0, 1.06, "Dots are observations (one per collection); lines hold the "
                    "last seen price.", transform=axes[0, 0].transAxes, fontsize=8.5, color=INK2)
    day = pd.Timedelta("1D")  # without this, a single day of data gets a multi-year axis
    axes[0, 0].set_xlim(d["ts"].min() - day, d["ts"].max() + day)
    loc = AutoDateLocator(maxticks=8)
    axes[0, 0].xaxis.set_major_locator(loc)
    axes[0, 0].xaxis.set_major_formatter(ConciseDateFormatter(loc))
    fig.tight_layout()
    return _save(fig, out)


def spot_history(history, out: Path):
    """Nebius spot price over time, one panel per GPU, one line per region."""
    gpus = [g for g in C.GPUS if g in set(history["gpu"])]
    fig, axes = plt.subplots(len(gpus), 1, figsize=(8.4, 2.3 * len(gpus)), sharex=True, squeeze=False)
    for ax, gpu in zip(axes[:, 0], gpus):
        for i, (region, s) in enumerate(history[history.gpu == gpu].groupby("region")):
            ax.step(s["ts_utc"], s["usd_per_gpu_hr"], where="post", color=SERIES[i % len(SERIES)],
                    linewidth=1.5, label=region)
        _style(ax, f"Nebius spot price: {gpu}")
        ax.set_ylabel("USD / GPU-hr", color=INK2, fontsize=8)
        ax.legend(frameon=False, fontsize=7.5, loc="upper left", ncol=5)
        ax.margins(y=0.25)  # room for the legend
    loc = AutoDateLocator(maxticks=8)
    axes[0, 0].xaxis.set_major_locator(loc)
    axes[0, 0].xaxis.set_major_formatter(ConciseDateFormatter(loc))
    fig.tight_layout()
    return _save(fig, out)


def breakeven_chart(list_prices: dict[str, float], out: Path):
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    for i, gpu in enumerate(C.GPUS):
        a = finance.assumptions_for(gpu)
        prices = np.linspace(max(a.power_hr + 0.3, 1.5), 14, 120)
        be = np.array([finance.breakeven_utilisation(p, a) for p in prices]) * 100
        be[be > 100] = np.nan
        ax.plot(prices, be, color=SERIES[i], linewidth=2, label=gpu)
        lp = list_prices.get(gpu)
        if lp:
            ub = finance.breakeven_utilisation(lp, a) * 100
            ax.plot([lp], [ub], "o", color=SERIES[i], markersize=8, markeredgecolor="white", markeredgewidth=2)
            ax.annotate(f"{ub:.0f}%", (lp, ub), textcoords="offset points", xytext=(6, 6), fontsize=8, color=INK)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Price, USD per rented GPU-hour", color=INK2, fontsize=9)
    ax.set_ylabel("Breakeven utilisation (%)", color=INK2, fontsize=9)
    _style(ax, "Breakeven utilisation by price (scenario assumptions)",
           "Dots mark Nebius on-demand list price. 5-year straight-line depreciation, 10% cost of capital (assumptions).")
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="upper right")
    return _save(fig, out)
