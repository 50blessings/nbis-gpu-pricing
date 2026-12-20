"""Shared collector plumbing: polite fetching and tolerant text parsing.

Parsing is deliberately text-based (visible text / markdown rows, not CSS selectors) so a
site redesign breaks fewer things.
"""
from __future__ import annotations

import re
import urllib.robotparser
from dataclasses import dataclass
from urllib.parse import urlparse

from ..settings import USER_AGENT

# Plausible range for one GPU-hour of H100/B300-class compute. Anything outside is a parse error.
MIN_PRICE, MAX_PRICE = 0.30, 40.0

PRICE_RE = re.compile(
    r"(?P<pre>from\s+|starts?\s+at\s+|starting\s+at\s+)?\\?\$\s*(?P<num>\d{1,3}(?:\.\d{1,4})?)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Price:
    value: float
    is_floor: bool  # preceded by "from" / "starts at"


def prices_in(text: str) -> list[Price]:
    out = []
    for m in PRICE_RE.finditer(text):
        v = float(m.group("num"))
        if MIN_PRICE <= v <= MAX_PRICE:
            out.append(Price(v, bool(m.group("pre"))))
    return out


def allowed_by_robots(url: str) -> bool:
    import requests

    p = urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = requests.get(f"{p.scheme}://{p.netloc}/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=15)
        if r.status_code >= 400:
            return True  # no robots.txt published
        rp.parse(r.text.splitlines())
        return rp.can_fetch(USER_AGENT, url)
    except Exception:
        return False  # if we cannot confirm permission, do not fetch


def polite_get(url: str, *, respect_robots: bool = True) -> str:
    """GET a public page, honouring robots.txt, and return the body text."""
    import requests

    if respect_robots and not allowed_by_robots(url):
        raise PermissionError(f"robots.txt does not allow fetching {url}")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"}, timeout=30)
    resp.raise_for_status()
    return resp.text


def html_to_lines(html: str) -> list[str]:
    """Visible text, one cell/element per line. Falls back to raw text for markdown/plain input."""
    if "<html" not in html[:2000].lower() and "<div" not in html[:2000].lower() and "<table" not in html.lower():
        return [ln.strip() for ln in html.splitlines() if ln.strip()]
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return [ln.strip() for ln in soup.get_text("\n").splitlines() if ln.strip()]


def first_price_after(
    lines: list[str], rules: dict[str, re.Pattern], key: str, window: int = 4
) -> Price | None:
    """Find the first occurrence of rules[key] that has a price within `window` lines, without
    crossing into another rule's row. Cells split across lines (HTML) and table rows both work."""
    pat = rules[key]
    others = [p for k, p in rules.items() if k != key]
    for i, line in enumerate(lines):
        if not pat.search(line):
            continue
        chunk = [line]
        for nxt in lines[i + 1 : i + 1 + window]:
            if any(o.search(nxt) for o in others):
                break
            chunk.append(nxt)
        found = prices_in("\n".join(chunk))
        if found:
            return found[0]
    return None


def obs(provider: str, gpu: str, tier: str, price: float, ts: str, url: str, *, source_type: str,
        variant: str = "", region: str = "", min_gpus: int = 1, term_days: int = 0, includes_cpu_ram: int = 1,
        is_floor: bool = False, notes: str = "") -> dict:
    return dict(
        ts_utc=ts, provider=provider, gpu=gpu, variant=variant, tier=tier, region=region,
        usd_per_gpu_hr=price, min_gpus=min_gpus, term_days=term_days, includes_cpu_ram=includes_cpu_ram,
        is_floor_price=int(is_floor), source_type=source_type, source_url=url, notes=notes,
    )

