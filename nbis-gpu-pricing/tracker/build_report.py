"""Write report/: one web page, plus a chart and a CSV of the same name for each of its sections.
The price history built up by daily collections is added only when asked for, as report_history.html."""
from __future__ import annotations

from base64 import b64encode
from datetime import datetime

from . import breakeven_math as finance, draw_charts as charts, price_comparisons as metrics, price_database as db
from .settings import ROOT

OUT_DIR = ROOT / "report"


def build(db_path=None, history: bool = False) -> dict:
    df = db.read_prices(db_path) if db_path else db.read_prices()
    if df.empty:
        raise SystemExit("Database is empty. Run: python3 run.py collect")
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    now = metrics.current_prices(df)
    nebius = now.set_index("gpu")["Nebius"].dropna().to_dict() if "Nebius" in now else {}
    breakeven = finance.breakeven_table(nebius)

    charts.current_prices(now, OUT_DIR / "current_prices.png")
    charts.breakeven_chart(nebius, OUT_DIR / "breakeven.png")

    sections = [
        ("current_prices", "What does a GPU cost today?",
         "USD per GPU-hour. 'Nebius vs others %' above 0 means Nebius charges more than the median of the rest. "
         "A blank means no comparable price was found.", now),
    ]
    spot = metrics.spot_history(df)
    if not spot.empty:
        charts.spot_history(spot, OUT_DIR / "spot_history.png")
        sections.append(("spot_history", "How have Nebius spot prices moved?",
                         "Preemptible (interruptible) price by region over the last 30 days, USD per GPU-hour.</p><ul>"
                         "<li><b>now</b>: latest price.</li>"
                         "<li><b>median</b>: the typical price.</li>"
                         "<li><b>swing %</b>: standard deviation as a share of the average; higher is less predictable.</li>"
                         "<li><b>median below on-demand %</b>: typical saving against Nebius's normal price.</li>"
                         "<li><b>cheapest rival on-demand</b>: lowest normal price among competitors today.</li>"
                         "<li><b>hours above rival %</b>: how often spot cost more than that rival price.</li>"
                         "<li><b>longest stretch above rival (h)</b>: the longest run of such hours.</li>"
                         "<li><b>median spot / cost</b>: typical price divided by the estimated hourly cost of the GPU "
                         "(a guess, from tracker/settings.py); 1 means selling at cost.</li>"
                         "</ul><p>spot_history.csv has every hour.", spot))
    sections.append(("breakeven", "How busy must a GPU be to pay for itself?",
         "Share of all hours it must be rented at the Nebius price. Costs are guesses from tracker/settings.py.",
         breakeven))
    if history:
        past = metrics.price_history(df)
        charts.price_history(past, OUT_DIR / "price_history.png")
        sections.append(("price_history", "How have prices moved?",
                         "One point per collection, so this fills in over time. The table shows the latest 20 rows; "
                         "the CSV has all of them.", past))
    title = f"GPU prices, {datetime.now().astimezone():%d %b %Y %H:%M %Z}"
    page = [f"<!doctype html><meta charset='utf-8'><title>{title}</title>",
            "<style>body{font:15px system-ui;max-width:900px;margin:2em auto;padding:0 1em}img{max-width:100%}"
            "table{border-collapse:collapse}td,th{border:1px solid #ddd;padding:4px 10px;text-align:right}</style>",
            f"<h1>{title}</h1><p>Latest data: {df['ts_utc'].max():%d %b %Y %H:%M} UTC</p>"]
    for name, title, note, table in sections:
        table.to_csv(OUT_DIR / f"{name}.csv", index=False)
        shown = table
        if name == "price_history":
            shown = table.sort_values("ts_utc").tail(20)
        elif name == "spot_history":
            shown = metrics.spot_summary(table, now)
            shown.to_csv(OUT_DIR / "spot_summary.csv", index=False)
        chart = b64encode((OUT_DIR / f"{name}.png").read_bytes()).decode()  # each page keeps its own charts
        page.append(f"<h2>{title}</h2><p>{note}</p><img src='data:image/png;base64,{chart}' alt='{title}'>"
                    f"{shown.to_html(index=False, float_format='%.2f', na_rep='')}"
                    f"<p><a href='{name}.csv'>{name}.csv</a></p>")
    out = OUT_DIR / ("report_history.html" if history else "report.html")
    out.write_text("".join(page), encoding="utf-8")
    return dict(page=out, current=now, breakeven=breakeven)
