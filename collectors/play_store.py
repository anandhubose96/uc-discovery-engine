"""Collect Google Play Store reviews for Urban Company's customer app.

Public endpoint, no auth/API key needed. Respects google-play-scraper's
built-in pacing; we additionally cap volume and sleep between pages.
"""
import json
import time
from pathlib import Path

from google_play_scraper import Sort, reviews

APP_ID = "com.urbanclap.urbanclap"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "play_store_reviews.jsonl"


def collect(max_reviews: int = 3000, lang: str = "en", country: str = "in") -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen_ids = set()
    collected = 0
    continuation_token = None

    with OUT_PATH.open("w", encoding="utf-8") as f:
        while collected < max_reviews:
            batch, continuation_token = reviews(
                APP_ID,
                lang=lang,
                country=country,
                sort=Sort.NEWEST,
                count=200,
                continuation_token=continuation_token,
            )
            if not batch:
                break
            for r in batch:
                if collected >= max_reviews:
                    break
                if r["reviewId"] in seen_ids:
                    continue
                seen_ids.add(r["reviewId"])
                record = {
                    "source": "play_store",
                    "id": r["reviewId"],
                    "rating": r["score"],
                    "text": r["content"],
                    "date": r["at"].isoformat() if r["at"] else None,
                    "thumbs_up": r.get("thumbsUpCount", 0),
                    "reply": r.get("replyContent"),
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                collected += 1
            if continuation_token is None or collected >= max_reviews:
                break
            time.sleep(1)

    return collected


if __name__ == "__main__":
    n = collect()
    print(f"Collected {n} Play Store reviews -> {OUT_PATH}")
