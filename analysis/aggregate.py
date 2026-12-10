"""Aggregate themed.jsonl into per-theme opportunity summaries for the dashboard.

Opportunity score (simple, explainable heuristic — document this choice in the
Evidence Log): frequency * negative_share, i.e. themes that are both common AND
skew negative-for-rebooking rank highest. This deliberately does NOT use volume
alone, since a common positive theme is not an "opportunity."
"""
import json
from collections import defaultdict
from pathlib import Path

# A free-tier model asked for several enum fields in one JSON response will
# occasionally put a *theme* value in the journey_stage field (we saw exactly
# one such row in 3,389). The JSON is well-formed, so nothing upstream catches
# it. Anything outside these vocabularies is folded into "unclear" rather than
# being allowed to invent a spurious category in the summary.
VALID_SIGNALS = {"positive", "negative", "neutral", "unclear"}
VALID_STAGES = {"pre_booking", "during_service", "post_service", "repeat_decision", "unclear"}


def _clean_enum(value: object, allowed: set[str]) -> str:
    value = str(value or "").strip().lower()
    return value if value in allowed else "unclear"

THEMED_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed_canonical.jsonl"
_FALLBACK_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed.jsonl"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "theme_summary.json"


def aggregate() -> dict:
    path = THEMED_PATH if THEMED_PATH.exists() else _FALLBACK_PATH
    records = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            records.append(json.loads(line))

    by_theme = defaultdict(list)
    for r in records:
        for theme in r.get("themes", []):
            by_theme[theme].append(r)

    summary = {}
    for theme, items in by_theme.items():
        total = len(items)
        signal_counts = defaultdict(int)
        stage_counts = defaultdict(int)
        source_counts = defaultdict(int)
        outside_app = 0
        for it in items:
            signal_counts[_clean_enum(it.get("rebook_signal"), VALID_SIGNALS)] += 1
            stage_counts[_clean_enum(it.get("journey_stage"), VALID_STAGES)] += 1
            source_counts[it.get("source", "unknown")] += 1
            if it.get("outside_app_mention"):
                outside_app += 1
        negative_share = signal_counts["negative"] / total if total else 0
        quotes = [it["quote"] for it in items if it.get("quote")][:5]
        summary[theme] = {
            "count": total,
            "negative_share": round(negative_share, 3),
            "opportunity_score": round(total * negative_share, 2),
            "signal_breakdown": dict(signal_counts),
            "stage_breakdown": dict(stage_counts),
            "source_breakdown": dict(source_counts),
            "outside_app_mention_count": outside_app,
            "example_quotes": quotes,
        }

    ranked = dict(sorted(summary.items(), key=lambda kv: kv[1]["opportunity_score"], reverse=True))

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "total_items_analyzed": len(records),
                "total_themes": len(ranked),
                "themes": ranked,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    return ranked


if __name__ == "__main__":
    ranked = aggregate()
    print(f"Aggregated {len(ranked)} themes -> {OUT_PATH}")
    for name, stats in list(ranked.items())[:10]:
        print(f"  {name:40s} n={stats['count']:4d}  opp_score={stats['opportunity_score']:6.1f}")
