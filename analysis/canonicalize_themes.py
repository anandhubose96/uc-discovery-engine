"""Collapse the raw, free-form theme tags (one LLM batch invented its own
tag spelling per batch, so near-duplicates like "poor_customer_support" /
"customer_support_unresponsive" / "customer_support_poor" all exist
separately) onto a small, fixed canonical taxonomy.

Two-step design, not one: the taxonomy below was derived by hand from the
actual top-150 raw tags (by frequency) in this dataset, NOT invented by the
model — this makes the grouping auditable and is worth noting in the
Evidence Log as a place we overrode raw AI output with human judgment.
The model's only job here is the mechanical part: classify each of the
~3,000 raw tag strings into one of these fixed buckets.
"""
import json
import os
import time
from pathlib import Path

THEMED_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed.jsonl"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed_canonical.jsonl"
MAPPING_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "theme_mapping.json"

CHUNK_SIZE = 250

CANONICAL_TAXONOMY = {
    "price_and_fees_concerns": "Cost perceived as too high, hidden/surprise fees, surge pricing, cancellation fees, value-for-money complaints",
    "professional_no_show_or_delay": "Professional didn't show up, was late, cancelled last-minute, or booking/installation got delayed or repeatedly rescheduled",
    "service_quality_inconsistent": "Poor, incomplete, or inconsistent workmanship/service quality (negative quality mentions, defects, unresolved problems)",
    "service_quality_positive": "Good/excellent/consistent service quality, fast or timely service (positive quality mentions)",
    "professional_conduct_negative": "Unprofessional, rude, or untrustworthy professional behavior; property/appliance damage, theft, fraud, safety concerns",
    "professional_conduct_positive": "Polite, skilled, punctual, trustworthy professional behavior (positive conduct mentions)",
    "customer_support_poor": "Unresponsive, unhelpful, unreachable customer support; unresolved complaints, chatbot frustration, poor communication",
    "refund_and_warranty_issues": "Refunds delayed/denied, warranty claims denied or disputed",
    "booking_app_friction": "App bugs/usability issues, booking flow friction, slot or service unavailability",
    "switched_to_alternative": "Explicitly mentions switching to or preferring a local provider, competitor, or alternative over this app",
    "satisfied_no_repeat_need_yet": "Positive experience but no expressed need to book again soon; loyalty/recommendation mentions without a repeat trigger",
    "off_topic_or_inquiry": "Pre-purchase questions, product/service inquiries, or comments not meaningfully about a completed booking experience",
    "other_misc": "Doesn't fit cleanly into any bucket above",
}

CLASSIFY_PROMPT_TEMPLATE = """You are cleaning up a noisy, free-form tag list from an earlier automated \
pass over customer feedback about an Indian home-services app (Urban Company). Many raw tags are \
near-duplicates of each other due to inconsistent free-form tagging.

Classify EACH raw tag below into exactly ONE of these fixed canonical categories:
{taxonomy}

Return ONLY a JSON object mapping each raw tag (exact string, as given) to one canonical category \
name from the list above. No prose, no markdown fences.

Raw tags to classify:
{tags}
"""


def _taxonomy_block() -> str:
    return "\n".join(f"- {k}: {v}" for k, v in CANONICAL_TAXONOMY.items())


def _classify_chunk(tags: list[str], client, model: str) -> dict:
    prompt = CLASSIFY_PROMPT_TEMPLATE.format(
        taxonomy=_taxonomy_block(), tags="\n".join(tags)
    )
    from google.genai import types

    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", max_output_tokens=8000),
    )
    raw = resp.text.strip().strip("`")
    if raw.startswith("json"):
        raw = raw[4:]
    return json.loads(raw)


def build_mapping(dry_run: bool = False) -> dict:
    raw_tags = set()
    with THEMED_PATH.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            raw_tags.update(str(t) for t in r.get("themes", []) if t)
    raw_tags = sorted(raw_tags)
    print(f"{len(raw_tags)} unique raw tags to canonicalize")

    if dry_run:
        # cheap deterministic fallback: substring match against taxonomy keys, else other_misc
        mapping = {}
        for tag in raw_tags:
            match = next((c for c in CANONICAL_TAXONOMY if c.split("_")[0] in tag), "other_misc")
            mapping[tag] = match
        return mapping

    from google import genai

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY not set. Use dry_run=True to test without it.")
    client = genai.Client(api_key=api_key)

    mapping = {}
    for i in range(0, len(raw_tags), CHUNK_SIZE):
        chunk = raw_tags[i : i + CHUNK_SIZE]
        try:
            result = _classify_chunk(chunk, client, "gemini-3.5-flash-lite")
            mapping.update(result)
        except Exception as e:
            print(f"Chunk {i // CHUNK_SIZE} failed: {str(e)[:150]}")
        time.sleep(2)
        print(f"Classified {min(i + CHUNK_SIZE, len(raw_tags))}/{len(raw_tags)} raw tags")

    # anything the model missed or mis-named falls back to other_misc
    for tag in raw_tags:
        if mapping.get(tag) not in CANONICAL_TAXONOMY:
            mapping[tag] = "other_misc"
    return mapping


def apply_mapping(mapping: dict) -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with THEMED_PATH.open(encoding="utf-8") as f_in, OUT_PATH.open("w", encoding="utf-8") as f_out:
        for line in f_in:
            r = json.loads(line)
            canonical = sorted({mapping.get(str(t), "other_misc") for t in r.get("themes", []) if t})
            r["raw_themes"] = r["themes"]
            r["themes"] = canonical
            f_out.write(json.dumps(r, ensure_ascii=False) + "\n")
            written += 1
    return written


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    mapping = build_mapping(dry_run=args.dry_run)
    MAPPING_PATH.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    n = apply_mapping(mapping)
    print(f"Wrote {n} records with canonical themes -> {OUT_PATH}")
    print(f"Mapping saved -> {MAPPING_PATH}")
