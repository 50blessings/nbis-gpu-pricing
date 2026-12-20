"""RunPod, Lambda, Voltage Park (public pricing pages) and Vast.ai (API, needs a free key)."""
from __future__ import annotations

import os
import re
import statistics

from ..settings import (SOURCE_API, SOURCE_OFFICIAL, TIER_CLUSTER, TIER_MARKET_MEDIAN, TIER_ON_DEMAND,
                      TIER_SPOT_LIVE, USER_AGENT)
from .fetch_and_parse import first_price_after, html_to_lines, obs, polite_get, prices_in

# ------------------------------------------------------------------ RunPod
RUNPOD_URL = "https://www.runpod.io/pricing"
RUNPOD_RULES = {
    ("H100", "SXM"): re.compile(r"H100\s*SXM", re.I),
    ("H100", "PCIe"): re.compile(r"H100\s*PCIe", re.I),
    ("H100", "NVL"): re.compile(r"H100\s*NVL", re.I),
    ("H200", "SXM"): re.compile(r"\bH200\b", re.I),
    ("B200", "SXM"): re.compile(r"\bB200\b", re.I),
    ("B300", "SXM"): re.compile(r"\bB300\b", re.I),
}


def _parse_with_rules(text: str, rules: dict, provider: str, url: str, ts: str, *, window: int = 4,
                      start: str | None = None, **extra) -> list[dict]:
    lines = html_to_lines(text)
    if start:  # skip page sections before this heading (e.g. Lambda's cluster table)
        lines = lines[next((i for i, ln in enumerate(lines) if start.lower() in ln.lower()), 0):]
    out = []
    for (gpu, variant), _ in rules.items():
        found = first_price_after(lines, rules, (gpu, variant), window=window)
        if found:
            out.append(obs(provider, gpu, TIER_ON_DEMAND, found.value, ts, url,
                           source_type=SOURCE_OFFICIAL, variant=variant, is_floor=found.is_floor, **extra))
    return out


def parse_runpod(text: str, ts: str) -> list[dict]:
    # Pod (per-GPU) prices appear before the Serverless section; first occurrence = pod price.
    # Live page puts name, VRAM, RAM, vCPU count, 'vCPUs', '$', price on separate lines: price is 6 lines down.
    return _parse_with_rules(text, RUNPOD_RULES, "RunPod", RUNPOD_URL, ts, window=7,
                             notes="Pod price; page labels Secure Cloud")


RUNPOD_GQL = "https://api.runpod.io/graphql"
RUNPOD_QUERY = """query { gpuTypes { id displayName memoryInGb securePrice communityPrice
  secureSpotPrice communitySpotPrice oneWeekPrice oneMonthPrice threeMonthPrice sixMonthPrice oneYearPrice } }"""
_RP_GPU = re.compile(r"\b(H100|H200|B200|B300)\b", re.I)
# field -> (tier, note). Commitment fields are assumed to be $/GPU-hr (VERIFY against your account).
_RP_FIELDS = {
    "securePrice": (TIER_ON_DEMAND, "Secure Cloud on-demand"),
    "secureSpotPrice": (TIER_SPOT_LIVE, "Secure Cloud spot (interruptible)"),
    "oneMonthPrice": (TIER_CLUSTER, "1-month commitment (units assumed $/GPU-hr; verify)"),
    "threeMonthPrice": (TIER_CLUSTER, "3-month commitment (units assumed $/GPU-hr; verify)"),
    "sixMonthPrice": (TIER_CLUSTER, "6-month commitment (units assumed $/GPU-hr; verify)"),
    "oneYearPrice": (TIER_CLUSTER, "1-year commitment (units assumed $/GPU-hr; verify)"),
}
_RP_TERM_DAYS = {"oneMonthPrice": 30, "threeMonthPrice": 90, "sixMonthPrice": 180, "oneYearPrice": 365}


def _rp_variant(display: str) -> str:
    d = display.upper()
    return "PCIe" if "PCIE" in d else "NVL" if "NVL" in d else "SXM"


def parse_runpod_api(payload: dict, ts: str) -> list[dict]:
    out = []
    for g in (payload.get("data") or {}).get("gpuTypes") or []:
        name = f"{g.get('displayName', '')} {g.get('id', '')}"
        m = _RP_GPU.search(name)
        if not m:
            continue
        gpu, variant = m.group(1).upper(), _rp_variant(name)
        for field, (tier, note) in _RP_FIELDS.items():
            v = g.get(field)
            if isinstance(v, (int, float)) and 0.3 <= v <= 40:
                days = _RP_TERM_DAYS.get(field)
                out.append(obs("RunPod", gpu, tier, float(v), ts, RUNPOD_GQL, source_type=SOURCE_API,
                               variant=variant, term_days=days or 0, notes=note))
    return out


def collect_runpod(ts: str) -> list[dict]:
    key = os.environ.get("RUNPOD_API_KEY")
    if key:
        import requests
        r = requests.post(RUNPOD_GQL, json={"query": RUNPOD_QUERY}, timeout=30,
                          headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT})
        r.raise_for_status()
        rows = parse_runpod_api(r.json(), ts)
        if rows:
            return rows
    return parse_runpod(polite_get(RUNPOD_URL), ts)


# ------------------------------------------------------------------ Lambda
LAMBDA_URL = "https://lambda.com/pricing"
LAMBDA_RULES = {
    ("H100", "SXM"): re.compile(r"\bH100\b", re.I),
    ("H200", "SXM"): re.compile(r"\bH200\b", re.I),
    ("B200", "SXM"): re.compile(r"\bB200\b", re.I),
    ("B300", "SXM"): re.compile(r"\bB300\b", re.I),
}


def parse_lambda(text: str, ts: str) -> list[dict]:
    # The 1-Click Cluster table (16+ GPUs, 2wk-1yr terms) comes first on the page; start at the instances table.
    return _parse_with_rules(text, LAMBDA_RULES, "Lambda", LAMBDA_URL, ts, window=6, start="Instances pricing",
                             notes="On-demand instance table (8x HGX), per GPU")


_LAMBDA_CLUSTER_GPU = re.compile(r"^NVIDIA\s+(?:HGX\s+)?(H100|H200|B200|B300)$", re.I)


def parse_lambda_clusters(text: str, ts: str) -> list[dict]:
    """1-Click Cluster rows: 'NVIDIA H100 | 2 weeks – 1 year | 64 | $5.85'. Rows priced '—' (contact sales) are skipped.
    term_days stays 0 because the terms are a 2-week-to-1-year range."""
    lines = html_to_lines(text)
    end = next((i for i, ln in enumerate(lines) if "instances pricing" in ln.lower()), len(lines))
    out = []
    for i, line in enumerate(lines[:end - 3]):
        m = _LAMBDA_CLUSTER_GPU.match(line)
        term, count, price = lines[i + 1 : i + 4]
        n = re.fullmatch(r"(\d+)\+?", count)
        p = prices_in(price)
        if m and n and p and re.search(r"week|year", term, re.I):
            out.append(obs("Lambda", m.group(1).upper(), TIER_CLUSTER, p[0].value, ts, LAMBDA_URL,
                           source_type=SOURCE_OFFICIAL, variant="SXM", min_gpus=int(n.group(1)),
                           notes=f"1-Click Cluster, {term} terms (InfiniBand cluster, not comparable to 1x on-demand)"))
    return out


LAMBDA_API = "https://cloud.lambda.ai/api/v1/instance-types"
_LAMBDA_NAME = re.compile(r"gpu_(\d+)x_(h100|h200|b200|b300)(?:_(\w+))?", re.I)


def _lambda_variant(suffix: str | None) -> str:
    s = (suffix or "").lower()
    if s.startswith("sxm"):
        return "SXM"
    if s.startswith("pcie"):
        return "PCIe"
    return s.upper()


def parse_lambda_api(payload: dict, ts: str) -> list[dict]:
    """GET /instance-types -> {'data': {name: {'instance_type': {'price_cents_per_hour': int, ...}}}}.
    Prices are per INSTANCE, so divide by the GPU count encoded in the name (gpu_8x_h100_sxm5)."""
    out = []
    for name, entry in (payload.get("data") or {}).items():
        m = _LAMBDA_NAME.fullmatch(name)
        if not m:
            continue
        n, gpu, suffix = int(m.group(1)), m.group(2).upper(), m.group(3)
        cents = (entry.get("instance_type") or {}).get("price_cents_per_hour")
        if not cents:
            continue
        out.append(obs("Lambda", gpu, TIER_ON_DEMAND, round(cents / 100 / n, 4), ts, LAMBDA_API,
                       source_type=SOURCE_API, variant=_lambda_variant(suffix), min_gpus=n,
                       notes=f"{name}; instance ${cents/100:.2f}/h / {n} GPUs"))
    return out


def collect_lambda(ts: str) -> list[dict]:
    key = os.environ.get("LAMBDA_API_KEY")
    if key:
        import requests
        r = requests.get(LAMBDA_API, headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT}, timeout=30)
        r.raise_for_status()
        rows = parse_lambda_api(r.json(), ts)
    else:
        rows = []
    page = polite_get(LAMBDA_URL)  # cluster prices are only on the page, not in the API
    return (rows or parse_lambda(page, ts)) + parse_lambda_clusters(page, ts)


# ------------------------------------------------------------------ Voltage Park
VP_URL = "https://www.voltagepark.com/pricing"


def parse_voltagepark(text: str, ts: str) -> list[dict]:
    lines = html_to_lines(text)
    rules = {"H100": re.compile(r"\bH100\b", re.I)}
    p = first_price_after(lines, rules, "H100", window=6)
    if not p:
        return []
    return [obs("Voltage Park", "H100", TIER_ON_DEMAND, p.value, ts, VP_URL, source_type=SOURCE_OFFICIAL,
                variant="", is_floor=True, notes="'starts at' marketing price; configuration not stated")]


def collect_voltagepark(ts: str) -> list[dict]:
    return parse_voltagepark(polite_get(VP_URL), ts)


# ------------------------------------------------------------------ Vast.ai (API)
VAST_URL = "https://console.vast.ai/api/v0/bundles/"
VAST_NAMES = {
    "H100": ["H100 SXM", "H100 NVL", "H100 PCIE"],
    "H200": ["H200", "H200 NVL"],
    "B200": ["B200"],
    "B300": ["B300"],
}


def summarise_offers(offers: list[dict]) -> tuple[float, float, int] | None:
    """(median, p10, n) of per-GPU hourly price across offers."""
    per_gpu = sorted(o["dph_total"] / max(int(o.get("num_gpus", 1)), 1) for o in offers if o.get("dph_total"))
    if len(per_gpu) < 3:
        return None
    p10 = per_gpu[max(int(0.1 * len(per_gpu)) - 1, 0)]
    return statistics.median(per_gpu), p10, len(per_gpu)


def collect_vast(ts: str) -> list[dict]:
    key = os.environ.get("VAST_API_KEY")
    if not key:
        print("[vast] VAST_API_KEY not set (free account key); skipping.")
        return []
    import requests

    rows = []
    for gpu, names in VAST_NAMES.items():
        body = {"limit": 500, "type": "on-demand", "rentable": {"eq": True},
                "gpu_name": {"in": names}, "num_gpus": {"gte": 1}}
        r = requests.post(VAST_URL, json=body, timeout=45,
                          headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT})
        r.raise_for_status()
        s = summarise_offers(r.json().get("offers", []))
        if s:
            med, p10, n = s
            rows.append(obs("Vast.ai", gpu, TIER_MARKET_MEDIAN, round(med, 4), ts, VAST_URL,
                            source_type=SOURCE_API, variant="marketplace", includes_cpu_ram=1,
                            notes=f"median of {n} rentable on-demand offers; p10={p10:.2f}"))
    return rows
