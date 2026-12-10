"""Collect Apple App Store reviews for Urban Company via Apple's public RSS feed.

This is Apple's official customer-reviews RSS endpoint (no auth/scraping of
logged-in pages involved). Apple caps this feed at ~10 pages per country/sort.
"""
import json
import time
from pathlib import Path

import requests

APP_ID = "1032480595"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "app_store_reviews.jsonl"
COUNTRIES = ["in", "us", "ae"]  # India (primary market) + a couple of others for breadth
MAX_PAGES = 10


def _fetch_page(country: str, page: int) -> list[dict]:
    url = (
        f"https://itunes.apple.com/{country}/rss/customerreviews/"
        f"id={APP_ID}/sortBy=mostRecent/page={page}/json"
    )
    resp = requests.get(url, timeout=20, headers={"User-Agent": "research-script/1.0"})
    if resp.status_code != 200:
        return []
    data = resp.json()
    entries = data.get("feed", {}).get("entry", [])
    # First entry on page 1 is sometimes just app metadata, not a review
    out = []
    for e in entries:
        if "im:rating" not in e:
            continue
        out.append(
            {
                "source": "app_store",
                "country": country,
                "id": e.get("id", {}).get("label"),
                "rating": int(e.get("im:rating", {}).get("label", 0)),
                "title": e.get("title", {}).get("label"),
                "text": e.get("content", {}).get("label"),
                "date": e.get("updated", {}).get("label"),
            }
        )
    return out


def collect() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen_ids = set()
    collected = 0
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for country in COUNTRIES:
            for page in range(1, MAX_PAGES + 1):
                batch = _fetch_page(country, page)
                if not batch:
                    break
                new = 0
                for r in batch:
                    if r["id"] in seen_ids:
                        continue
                    seen_ids.add(r["id"])
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    collected += 1
                    new += 1
                if new == 0:
                    break
                time.sleep(1)
    return collected


if __name__ == "__main__":
    n = collect()
    print(f"Collected {n} App Store reviews -> {OUT_PATH}")
