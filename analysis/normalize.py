"""Merge all raw collector outputs into one normalized record stream.

Normalized schema (one JSON object per line):
    {
        "uid": str,            # stable unique id, "<source>:<original id>"
        "source": str,         # play_store | app_store | consumer_complaints | youtube | reddit
        "text": str,           # the actual user-written text we'll analyze
        "rating": int|None,    # 1-5 star rating if the source has one
        "date": str|None,      # ISO-ish date string if available
        "url": str|None,
    }
"""
import json
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "normalized.jsonl"


def _iter_jsonl(path: Path):
    if not path.exists():
        return
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def _from_play_store():
    for r in _iter_jsonl(RAW_DIR / "play_store_reviews.jsonl"):
        if not r.get("text"):
            continue
        yield {
            "uid": f"play_store:{r['id']}",
            "source": "play_store",
            "text": r["text"],
            "rating": r.get("rating"),
            "date": r.get("date"),
            "url": None,
        }


def _from_app_store():
    for r in _iter_jsonl(RAW_DIR / "app_store_reviews.jsonl"):
        text = " ".join(filter(None, [r.get("title"), r.get("text")]))
        if not text.strip():
            continue
        yield {
            "uid": f"app_store:{r['id']}",
            "source": "app_store",
            "text": text,
            "rating": r.get("rating"),
            "date": r.get("date"),
            "url": None,
        }


def _from_complaints():
    for r in _iter_jsonl(RAW_DIR / "consumer_complaints.jsonl"):
        text = " ".join(filter(None, [r.get("title"), r.get("text")]))
        if not text.strip():
            continue
        yield {
            "uid": f"consumer_complaints:{r['id']}",
            "source": "consumer_complaints",
            "text": text,
            "rating": None,
            "date": r.get("date"),
            "url": r.get("url"),
        }


def _from_youtube():
    for r in _iter_jsonl(RAW_DIR / "youtube_comments.jsonl"):
        for i, c in enumerate(r.get("comments", [])):
            if not c.get("text"):
                continue
            yield {
                "uid": f"youtube:{r['video_id']}:{i}",
                "source": "youtube",
                "text": c["text"],
                "rating": None,
                "date": None,
                "url": r.get("video_url"),
            }


def _from_reddit():
    for r in _iter_jsonl(RAW_DIR / "reddit_posts.jsonl"):
        title_text = " ".join(filter(None, [r.get("title"), r.get("text")]))
        if title_text.strip():
            yield {
                "uid": f"reddit:{r['id']}:post",
                "source": "reddit",
                "text": title_text,
                "rating": None,
                "date": None,
                "url": r.get("permalink"),
            }
        for i, c in enumerate(r.get("top_comments", [])):
            if c.strip():
                yield {
                    "uid": f"reddit:{r['id']}:c{i}",
                    "source": "reddit",
                    "text": c,
                    "rating": None,
                    "date": None,
                    "url": r.get("permalink"),
                }


def normalize() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    count = 0
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for gen in (_from_play_store, _from_app_store, _from_complaints, _from_youtube, _from_reddit):
            for record in gen():
                if record["uid"] in seen:
                    continue
                text = record["text"].strip()
                if len(text) < 15:  # drop near-empty / low-signal entries
                    continue
                seen.add(record["uid"])
                record["text"] = text
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
    return count


if __name__ == "__main__":
    n = normalize()
    print(f"Normalized {n} records -> {OUT_PATH}")
