# GPU cloud price tracker

Collects public GPU rental prices (H100, H200, B200, B300) from Nebius, Lambda, RunPod, Voltage Park and,
with a key, Vast.ai. It answers what a GPU costs today, how Nebius spot prices moved over the last 30 days,
and how busy a GPU must be to pay for itself. On request it also shows the price history built up from your
daily collections.

The application files are in `nbis-gpu-pricing/`. Run the commands below from the repository root; each
command changes into the application directory first. File paths in this guide are relative to that directory.

## Run it

```bash
cd nbis-gpu-pricing
pip install -r requirements.txt
python3 run.py collect     # fetch prices and save them
python3 run.py report      # build report/report.html
python3 run.py history     # or: report/report_history.html, with price history
open report/report.html    # macOS; or double-click the file
```

## What you get

**Open `report/report.html`. That is the result.** `history` writes `report/report_history.html` instead: the same
page plus your day-by-day price history. Each page is titled with the date and time it was built.

| Question | Chart | Data | Command |
|---|---|---|---|
| What does a GPU cost today? | `current_prices.png` | `current_prices.csv` | `report` or `history` |
| How have Nebius spot prices moved (30 days)? | `spot_history.png` | `spot_history.csv`, `spot_summary.csv` (the table) | `report` or `history` |
| How busy must a GPU be to pay for itself? | `breakeven.png` | `breakeven.csv` | `report` or `history` |
| How have prices moved since you started collecting? | `price_history.png` | `price_history.csv` | `history` |

Price history grows with each `collect`, so run it daily (or use `watch`, below).

Nebius spot history comes from the undocumented API behind the graph on nebius.com/spot-prices (no key needed).
It only goes back 30 days, so collect at least that often to keep an unbroken history.

How it fits together: `collect` saves to `data/prices.db` (SQLite, built into Python), and `report` reads that
file to make everything in `report/`. Delete `report/` any time; keep `prices.db`, which is your price history.

## Run it in the background

```bash
cd nbis-gpu-pricing
mkdir -p data && nohup python3 -u run.py watch > data/watch.log 2>&1 &
pkill -f "run.py watch"
```

It does not survive a restart, and pauses while the computer sleeps.

All commands: `--help` (from `nbis-gpu-pricing/`).
Tests: `cd nbis-gpu-pricing && python3 -m pytest -q`

## Optional keys

Set as environment variables before running: `LAMBDA_API_KEY`, `RUNPOD_API_KEY`, `VAST_API_KEY`.
Without a Vast.ai key that site is skipped.

## Files

| File | Does |
|---|---|
| `run.py` | commands and background loop |
| `tracker/settings.py` | assumptions you can change |
| `tracker/price_database.py` | saves prices |
| `tracker/price_comparisons.py` | today's and historical price tables |
| `tracker/breakeven_math.py` | breakeven |
| `tracker/draw_charts.py` | charts |
| `tracker/build_report.py` | the report page |
| `tracker/scrapers/` | one file per source group, plus shared fetching |

## Things to note

* Costs (capex, power, opex) in `settings.py` are assumptions, not facts.
* Only on-demand prices for up to 8 GPUs are compared; "starts at" prices are left out of medians.
* Check each provider's terms before running; do not resell their data. Student project, not investment advice.
