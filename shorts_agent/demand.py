"""How many people read about a case right now: the daily page views of its Wikipedia article (Wikimedia REST API: free, no key).

A topic that people look up today is a topic they search for on YouTube today. topics.suggest() adds this to its ranking (TOPIC_DEMAND=0 switches it off).
"""
from __future__ import annotations

import datetime as dt
import math
import os
import urllib.parse

import httpx

CACHE: dict[str, int] = {}
URL = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{title}/daily/{start}/{end}"


def pageviews(title: str, days: int = 30) -> int:
    """Average views per day of the English Wikipedia article over the last `days` days (0 when unknown)."""
    title = (title or "").strip()
    if not title or os.getenv("TOPIC_DEMAND", "1").strip() == "0":
        return 0
    if title in CACHE:
        return CACHE[title]
    end = dt.date.today() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=days - 1)
    url = URL.format(title=urllib.parse.quote(title.replace(" ", "_"), safe=""), start=f"{start:%Y%m%d}", end=f"{end:%Y%m%d}")
    avg = 0
    try:
        r = httpx.get(url, headers={"User-Agent": f"shorts-agent/1.0 ({os.getenv('CONTACT') or 'no contact set'})"}, timeout=12)
        if r.status_code == 200:
            items = r.json().get("items", [])
            avg = int(sum(int(i.get("views", 0)) for i in items) / len(items)) if items else 0
    except Exception:
        avg = 0
    CACHE[title] = avg
    return avg


def score(visual: int, views: int) -> float:
    """The ranking number of a topic: its pictures (0-10) plus 2 per power of ten of daily readers (100 a day = 4, 1000 a day = 6)."""
    return visual + 2 * math.log10(max(0, views) + 1)
