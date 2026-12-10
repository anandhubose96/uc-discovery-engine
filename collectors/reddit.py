"""Collect public Reddit posts + top comments mentioning Urban Company / home
services in India, via Reddit's public, unauthenticated .json endpoints
(no login, no PRAW credentials needed). These are the same pages a logged-out
browser can view.
"""
import json
import time
from pathlib import Path

import requests

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "reddit_posts.jsonl"
HEADERS = {"User-Agent": "ucresearch-study/1.0 (educational, non-commercial)"}

SEARCH_QUERIES = [
    "Urban Company",
    "UrbanClap",
    "Urban Company review",
    "Urban Company experience",
    "home cleaning service India",
    "AC service at home India",
    "plumber booking app India",
    "salon at home app India",
]

SUBREDDITS = [
    "india",
    "bangalore",
    "mumbai",
    "delhi",
    "Chennai",
    "IndiaHousewives",
    "indianhomemakers",
    "developersIndia",
]


def _search_reddit(query: str, subreddit: str | None = None, limit: int = 50) -> list[dict]:
    base = f"https://www.reddit.com/r/{subreddit}/search.json" if subreddit else "https://www.reddit.com/search.json"
    params = {"q": query, "sort": "relevance", "limit": limit, "restrict_sr": "on" if subreddit else "off"}
    try:
        resp = requests.get(base, params=params, headers=HEADERS, timeout=20)
        if resp.status_code != 200:
            return []
        return resp.json().get("data", {}).get("children", [])
    except Exception:
        return []


def _fetch_top_comments(permalink: str, limit: int = 15) -> list[str]:
    try:
        resp = requests.get(
            f"https://www.reddit.com{permalink}.json",
            params={"limit": limit, "sort": "top"},
            headers=HEADERS,
            timeout=20,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        comments_listing = data[1]["data"]["children"] if len(data) > 1 else []
        out = []
        for c in comments_listing:
            body = c.get("data", {}).get("body")
            if body and body not in ("[deleted]", "[removed]"):
                out.append(body)
        return out[:limit]
    except Exception:
        return []


def collect() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen_ids = set()
    collected = 0

    with OUT_PATH.open("w", encoding="utf-8") as f:
        tasks = [(q, None) for q in SEARCH_QUERIES] + [(q, sr) for q in SEARCH_QUERIES[:3] for sr in SUBREDDITS]
        for query, subreddit in tasks:
            children = _search_reddit(query, subreddit)
            for child in children:
                post = child.get("data", {})
                post_id = post.get("id")
                if not post_id or post_id in seen_ids:
                    continue
                seen_ids.add(post_id)
                comments = _fetch_top_comments(post.get("permalink", ""))
                record = {
                    "source": "reddit",
                    "id": post_id,
                    "subreddit": post.get("subreddit"),
                    "query_matched": query,
                    "title": post.get("title"),
                    "text": post.get("selftext"),
                    "score": post.get("score"),
                    "num_comments": post.get("num_comments"),
                    "created_utc": post.get("created_utc"),
                    "permalink": f"https://www.reddit.com{post.get('permalink', '')}",
                    "top_comments": comments,
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                collected += 1
                time.sleep(1.5)
            time.sleep(1.5)

    return collected


if __name__ == "__main__":
    n = collect()
    print(f"Collected {n} Reddit threads -> {OUT_PATH}")
