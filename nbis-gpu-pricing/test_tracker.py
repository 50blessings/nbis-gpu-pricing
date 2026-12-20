import pandas as pd
import pytest

import run
from tracker import breakeven_math, price_comparisons, price_database
from tracker.scrapers import competitor_prices, fetch_and_parse, nebius_prices

TS = "2026-12-01T00:00:00+00:00"


def test_reads_dollar_prices_and_from_floors():
    got = fetch_and_parse.prices_in("from $0.99 / $8.50")
    assert [(p.value, p.is_floor) for p in got] == [(0.99, True), (8.50, False)]


def test_nebius_table_row():
    rows = nebius_prices.parse_docs_markdown(r"| NVIDIA B200 NVLink | \$8.50 | 1 GPU hour |", TS)
    assert (rows[0]["gpu"], rows[0]["usd_per_gpu_hr"]) == ("B200", 8.50)


def test_spot_history_is_saved_once_and_charted(tmp_path, monkeypatch):
    from tracker import build_report
    points = [{"timestamp": "2026-12-18T12:00:00Z", "value": "2.3"}, {"timestamp": "2026-12-18T13:00:00Z", "value": "2.4"}]
    rows = nebius_prices.parse_spot_series({"items": [
        {"productTitle": "Preemptible NVIDIA H100 NVLink", "region": "eu-north1", "currency": "usd", "points": points},
        {"productTitle": "Preemptible NVIDIA RTX PRO 6000", "region": "eu-south1", "currency": "usd", "points": points},
    ]}, TS)
    assert [(r["gpu"], r["usd_per_gpu_hr"]) for r in rows] == [("H100", 2.3), ("H100", 2.4)]
    rows += nebius_prices.parse_docs_markdown(r"| NVIDIA H100 | \$4.50 |", TS)
    assert price_database.insert_rows(rows, tmp_path / "p.db") == 3
    assert price_database.insert_rows(rows, tmp_path / "p.db") == 0
    monkeypatch.setattr(build_report, "OUT_DIR", tmp_path / "report")
    page = build_report.build(tmp_path / "p.db")["page"]
    assert "How have Nebius spot prices moved?" in page.read_text()
    assert (tmp_path / "report" / "spot_summary.csv").exists()


def test_spot_summary_numbers():
    spot = pd.DataFrame({"ts_utc": pd.date_range(TS, periods=4, freq="h"), "gpu": "H100", "region": "r",
                         "usd_per_gpu_hr": [1.0, 1.0, 3.0, 5.0]})
    now = pd.DataFrame({"gpu": ["H100"], "Nebius": [4.0], "RunPod": [4.5], "Lambda": [2.0],
                        "Nebius spot from": [0.8]})
    row = price_comparisons.spot_summary(spot, now).iloc[0]
    assert (row["now"], row["median"], row["longest stretch above rival (h)"]) == (5.0, 2.0, 2)
    assert round(row["median spot / cost"], 2) == 1.42
    assert (row["median below on-demand %"], row["cheapest rival on-demand"], row["hours above rival %"]) == (50, 2, 50)


def test_lambda_price_is_divided_by_gpu_count():
    payload = {"data": {"gpu_8x_h100_sxm5": {"instance_type": {"price_cents_per_hour": 3672}}}}
    assert competitor_prices.parse_lambda_api(payload, TS)[0]["usd_per_gpu_hr"] == 4.59


def test_saving_twice_adds_nothing(tmp_path):
    rows = nebius_prices.parse_docs_markdown(r"| NVIDIA B200 | \$8.50 |", TS)
    assert price_database.insert_rows(rows, tmp_path / "p.db") == 1
    assert price_database.insert_rows(rows, tmp_path / "p.db") == 0


def test_higher_price_needs_less_utilisation():
    a = breakeven_math.assumptions_for("H100")
    assert breakeven_math.breakeven_utilisation(6.0, a) < breakeven_math.breakeven_utilisation(4.0, a)


def test_watch_rejects_hammering_sites():
    with pytest.raises(SystemExit):
        run.main(["watch", "--hours", "0"])


def test_report_is_current_only_unless_history_asked(tmp_path, monkeypatch):
    from tracker import build_report
    rows = nebius_prices.parse_docs_markdown(r"| NVIDIA B200 | \$8.50 |", TS)
    rows += [dict(rows[0], provider="RunPod", usd_per_gpu_hr=10.0, variant="SXM")]
    price_database.insert_rows(rows, tmp_path / "p.db")
    monkeypatch.setattr(build_report, "OUT_DIR", tmp_path / "report")
    res = build_report.build(tmp_path / "p.db", history=True)
    assert (tmp_path / "report" / "price_history.csv").exists()
    res = build_report.build(tmp_path / "p.db")
    assert res["page"].name == "report.html"
    assert (tmp_path / "report" / "report_history.html").exists()
    assert "How have prices moved?" not in res["page"].read_text()
    assert "<h1>GPU prices, " in res["page"].read_text()
    assert round(res["current"]["Nebius vs others %"].iloc[0]) == -15
    for name in ("current_prices", "breakeven"):
        assert (tmp_path / "report" / f"{name}.csv").exists()
        assert (tmp_path / "report" / f"{name}.png").exists()
    assert res["page"].exists()
