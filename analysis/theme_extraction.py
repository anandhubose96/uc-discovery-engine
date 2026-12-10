"""Batch LLM theme extraction over the normalized dataset.

For each item of user-written text, we ask the model to extract:
  - themes: controlled-vocabulary-ish tags (list of strings)
  - journey_stage: pre_booking | during_service | post_service | repeat_decision | unclear
  - rebook_signal: positive | negative | neutral | unclear  (does this text suggest
    the person would/did book again, or not, or doesn't say)
  - quote: the single most telling short verbatim excerpt (<= 25 words)
  - outside_app_mention: true/false - mentions going to a local provider, neighbour,
    family, WhatsApp group etc. instead of / alongside the app

Providers:
  gemini     (default) Google Gemini API, free tier via Google AI Studio
             (GEMINI_API_KEY). No credit card needed. Recommended.
  anthropic  Claude API (ANTHROPIC_API_KEY). Paid, small one-time signup credit only.

Run modes:
  --dry-run        Don't call any API; produce deterministic placeholder output so
                   the rest of the pipeline (aggregation, dashboard) can be built &
                   tested before you have a key.
  --provider NAME  gemini (default) or anthropic.

Usage:
  python -m analysis.theme_extraction --dry-run
  python -m analysis.theme_extraction --limit 300
  python -m analysis.theme_extraction --provider anthropic --limit 300
"""
import argparse
import json
import os
import random
import time
from pathlib import Path

NORMALIZED_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "normalized.jsonl"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed.jsonl"

BATCH_SIZE = 20
GEMINI_MODEL = "gemini-3.5-flash-lite"
ANTHROPIC_MODEL = "claude-opus-4-5-20251101"
# Kept for app/streamlit_app.py's live-demo import; reflects whichever provider is active.
MODEL = GEMINI_MODEL

SYSTEM_PROMPT = """You are a product research analyst. You will be given a numbered list \
of short pieces of user-written text (app reviews, complaints, social comments) about \
Urban Company, an Indian home-services marketplace (cleaning, AC repair, plumbing, salon, etc).

For EACH numbered item, extract:
- "themes": 1-4 short tags (lower_snake_case) naming the concrete topic(s) raised \
(e.g. "professional_no_show", "price_perceived_high", "quality_inconsistent", \
"booking_flow_friction", "trust_in_professional", "reminder_would_help", \
"no_memory_of_app_when_need_arises", "warranty_claim_denied", "good_experience_no_repeat_need", \
"switched_to_local_provider", "switched_to_family_recommendation"). Invent new tags \
when none of these fit; keep them specific and reusable across items.
- "journey_stage": one of pre_booking, during_service, post_service, repeat_decision, unclear
- "rebook_signal": one of positive (suggests they did/would book again), negative \
(suggests they would not / did not), neutral, unclear
- "quote": the single most telling verbatim excerpt, max 25 words, exact substring of the input
- "outside_app_mention": true if the text mentions turning to a local provider, neighbour, \
family, or a WhatsApp/community group instead of or alongside the app, else false

Return ONLY a JSON array with one object per input item, in the same order, each shaped as:
{"themes": [...], "journey_stage": "...", "rebook_signal": "...", "quote": "...", "outside_app_mention": true|false}
No prose, no markdown fences, just the JSON array.
"""

DRY_RUN_THEME_POOL = [
    "professional_no_show", "price_perceived_high", "quality_inconsistent",
    "booking_flow_friction", "trust_in_professional", "no_memory_of_app_when_need_arises",
    "warranty_claim_denied", "good_experience_no_repeat_need", "switched_to_local_provider",
]


def _dry_run_batch(items: list[dict]) -> list[dict]:
    rng = random.Random(42)
    out = []
    for item in items:
        words = item["text"].split()
        quote = " ".join(words[: min(len(words), 12)])
        out.append(
            {
                "themes": rng.sample(DRY_RUN_THEME_POOL, k=rng.randint(1, 2)),
                "journey_stage": rng.choice(["pre_booking", "during_service", "post_service", "repeat_decision", "unclear"]),
                "rebook_signal": rng.choice(["positive", "negative", "neutral", "unclear"]),
                "quote": quote,
                "outside_app_mention": rng.random() < 0.1,
            }
        )
    return out


def _parse_json_array(raw: str, expected_len: int) -> list[dict]:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw
    parsed = json.loads(raw)
    if len(parsed) != expected_len:
        raise ValueError(f"Expected {expected_len} results, got {len(parsed)}")
    return parsed


def _anthropic_batch(items: list[dict], client, model: str) -> list[dict]:
    numbered = "\n".join(f"{i+1}. {it['text'][:600]}" for i, it in enumerate(items))
    resp = client.messages.create(
        model=model,
        max_tokens=4000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": numbered}],
    )
    return _parse_json_array(resp.content[0].text, len(items))


def _gemini_batch(items: list[dict], client, model: str) -> list[dict]:
    from google.genai import types

    numbered = "\n".join(f"{i+1}. {it['text'][:600]}" for i, it in enumerate(items))
    resp = client.models.generate_content(
        model=model,
        contents=numbered,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            max_output_tokens=4000,
        ),
    )
    return _parse_json_array(resp.text, len(items))


def _make_client(provider: str):
    if provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise SystemExit("GEMINI_API_KEY is not set. Get a free one at https://aistudio.google.com/apikey, or use --dry-run.")
        from google import genai

        return genai.Client(api_key=api_key)
    elif provider == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise SystemExit("ANTHROPIC_API_KEY is not set. Use --dry-run to test without it.")
        import anthropic

        return anthropic.Anthropic(api_key=api_key)
    raise SystemExit(f"Unknown provider: {provider}")


def run(dry_run: bool, limit: int | None, provider: str, model: str | None) -> int:
    records = []
    with NORMALIZED_PATH.open(encoding="utf-8") as f:
        for line in f:
            records.append(json.loads(line))
    if limit:
        records = records[:limit]

    client = None
    if not dry_run:
        client = _make_client(provider)
    if model is None:
        model = GEMINI_MODEL if provider == "gemini" else ANTHROPIC_MODEL

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    failed_batches = []
    with OUT_PATH.open("w", encoding="utf-8") as out_f:
        for i in range(0, len(records), BATCH_SIZE):
            batch = records[i : i + BATCH_SIZE]
            results = None
            for attempt in range(4):
                try:
                    if dry_run:
                        results = _dry_run_batch(batch)
                    elif provider == "gemini":
                        results = _gemini_batch(batch, client, model)
                    else:
                        results = _anthropic_batch(batch, client, model)
                    break
                except Exception as e:
                    wait = 5 * (2 ** attempt)
                    print(f"Batch {i // BATCH_SIZE} attempt {attempt+1} failed: {str(e)[:150]} -- retrying in {wait}s")
                    time.sleep(wait)
            if results is None:
                print(f"Batch {i // BATCH_SIZE} failed after retries, skipping.")
                failed_batches.append(i // BATCH_SIZE)
                continue
            for record, result in zip(batch, results):
                merged = {**record, **result}
                out_f.write(json.dumps(merged, ensure_ascii=False) + "\n")
                written += 1
            out_f.flush()
            if not dry_run:
                time.sleep(2 if provider == "gemini" else 0.5)  # stay well under free-tier RPM
            print(f"Processed {min(i + BATCH_SIZE, len(records))}/{len(records)}")

    if failed_batches:
        print(f"WARNING: {len(failed_batches)} batches failed permanently: {failed_batches}")
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--provider", default="gemini", choices=["gemini", "anthropic"])
    parser.add_argument("--model", default=None)
    args = parser.parse_args()
    n = run(dry_run=args.dry_run, limit=args.limit, provider=args.provider, model=args.model)
    print(f"Wrote {n} themed records -> {OUT_PATH}")
