"""Collect comments from YouTube videos about home-services / cleaning in
India, via yt-dlp (reads public video + comment metadata, no API key needed).
"""
import json
from pathlib import Path

import yt_dlp

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "youtube_comments.jsonl"

SEARCH_TERMS = [
    "Urban Company review",
    "UrbanClap experience India",
    "home deep cleaning service India review",
    "AC service at home India vlog",
    "salon at home India review",
]
VIDEOS_PER_SEARCH = 8
MAX_COMMENTS_PER_VIDEO = 40


def _search_video_urls(term: str, n: int) -> list[str]:
    ydl_opts = {"quiet": True, "extract_flat": True, "skip_download": True}
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch{n}:{term}", download=False)
        entries = info.get("entries", []) if info else []
        return [f"https://www.youtube.com/watch?v={e['id']}" for e in entries if e and e.get("id")]


def _fetch_comments(video_url: str, limit: int) -> dict | None:
    ydl_opts = {
        "quiet": True,
        "skip_download": True,
        "getcomments": True,
        "extractor_args": {"youtube": {"max_comments": [str(limit)]}},
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
        if not info:
            return None
        comments = [
            {"text": c.get("text"), "likes": c.get("like_count", 0)}
            for c in (info.get("comments") or [])[:limit]
        ]
        return {
            "source": "youtube",
            "video_id": info.get("id"),
            "video_title": info.get("title"),
            "video_url": video_url,
            "comments": comments,
        }
    except Exception:
        return None


def collect() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen_videos = set()
    collected = 0

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for term in SEARCH_TERMS:
            try:
                urls = _search_video_urls(term, VIDEOS_PER_SEARCH)
            except Exception:
                continue
            for url in urls:
                if url in seen_videos:
                    continue
                seen_videos.add(url)
                record = _fetch_comments(url, MAX_COMMENTS_PER_VIDEO)
                if record and record["comments"]:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
                    collected += 1

    return collected


if __name__ == "__main__":
    n = collect()
    print(f"Collected comments for {n} videos -> {OUT_PATH}")
