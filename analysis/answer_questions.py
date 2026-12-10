"""Synthesize grounded answers to the brief's 8 sample discovery questions,
using real quotes and counts from themed_canonical.jsonl — not fabricated.

Each question maps to a concrete filter over the data. We pull a sample of
matching quotes, send them to Gemini with the actual question, and ask for a
short answer grounded ONLY in those quotes, with counts cited. Question 7
(segmentation by category/city/household) is answered honestly as "not
answerable with current data" rather than invented, since none of our
sources reliably carry that metadata.

Usage: python -m analysis.answer_questions
"""
import json
import os
import random
import time
from pathlib import Path

CANONICAL_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed_canonical.jsonl"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "research_questions.json"
MODEL = "gemini-3.5-flash-lite"
SAMPLE_SIZE = 25

SYNTHESIS_PROMPT = """You are a product researcher writing a findings note. Below is the research \
question, then a set of real verbatim quotes from customers of Urban Company (an Indian home-services \
app). Write a 2-4 sentence answer to the question, grounded ONLY in these quotes — do not invent \
patterns not visible here, and cite rough proportions (e.g. "most", "a recurring pattern in about half") \
rather than precise percentages since this is a sample, not the full set. If the quotes don't really \
answer the question, say so plainly instead of stretching.

Question: {question}

Quotes ({n} of {total} matching items):
{quotes}
"""


def _load_records() -> list[dict]:
    records = []
    with CANONICAL_PATH.open(encoding="utf-8") as f:
        for line in f:
            records.append(json.loads(line))
    return records


def _sample_quotes(records: list[dict], n: int, seed: int = 11) -> list[str]:
    # Use the fuller original text, not the short per-theme "quote" excerpt —
    # the quote was picked to justify a theme tag, not to capture context like
    # expectations/decision-triggers that a question may be asking about.
    rng = random.Random(seed)
    pool = [r["text"][:300] for r in records if r.get("text")]
    return rng.sample(pool, k=min(n, len(pool)))


def _synthesize(question: str, quotes: list[str], total: int, client) -> str:
    from google.genai import types

    prompt = SYNTHESIS_PROMPT.format(
        question=question, n=len(quotes), total=total, quotes="\n".join(f"- {q}" for q in quotes)
    )
    resp = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(max_output_tokens=400),
    )
    return resp.text.strip()


def build(client=None) -> list[dict]:
    records = _load_records()

    def by_stage(stage):
        return [r for r in records if r.get("journey_stage") == stage]

    def by_theme(*themes):
        theme_set = set(themes)
        return [r for r in records if theme_set & set(r.get("themes", []))]

    def by_outside_app():
        return [r for r in records if r.get("outside_app_mention")]

    def by_signal(signal):
        return [r for r in records if r.get("rebook_signal") == signal]

    questions = [
        {
            "question": "What do customers expect once a booking is complete?",
            "pool": by_stage("post_service"),
        },
        {
            "question": "How do they decide that a home service is needed, and when?",
            "pool": by_stage("pre_booking"),
        },
        {
            "question": "Who or what do they turn to when they need the same kind of service again, or a different one?",
            "pool": by_theme("switched_to_alternative") + by_outside_app(),
        },
        {
            "question": "How do customers describe why they did or did not book again, in their own words?",
            "pool": by_signal("positive") + by_signal("negative"),
        },
        {
            "question": "What do they do outside the app: local providers, neighbours, family, WhatsApp groups?",
            "pool": by_outside_app(),
        },
        {
            "question": "What separates customers who return from customers who do not, in their own accounts?",
            "pool": by_signal("positive") + by_signal("negative"),
        },
        {
            "question": "How do these patterns differ by service category, city, household type and how the customer first found Urban Company?",
            "pool": [],
            "no_data": "Not answerable with the current sources. Play Store / App Store reviews, consumer-complaint posts, and YouTube comments do not reliably carry service-category, city, or household-type metadata — reviewers mention these only incidentally and inconsistently, so any breakdown would be fabricated rather than measured. Answering this properly would need either structured metadata from Urban Company's own (permitted) data, or a primary-research step that explicitly asks respondents these fields — which Part 3's user interviews do collect (service category and total bookings per respondent).",
        },
        {
            "question": "What unmet needs emerge consistently across conversations?",
            "pool": by_theme(
                "customer_support_poor", "service_quality_inconsistent", "professional_no_show_or_delay",
                "price_and_fees_concerns", "professional_conduct_negative", "refund_and_warranty_issues",
            ),
        },
    ]

    results = []
    for q in questions:
        if "no_data" in q:
            results.append({"question": q["question"], "matching_count": 0, "quotes_used": [], "answer": q["no_data"]})
            print(f"[skipped, no data] {q['question']}")
            continue
        pool = q["pool"]
        quotes = _sample_quotes(pool, SAMPLE_SIZE)
        answer = _synthesize(q["question"], quotes, len(pool), client)
        results.append({
            "question": q["question"],
            "matching_count": len(pool),
            "quotes_used": quotes[:8],
            "answer": answer,
        })
        print(f"[{len(pool)} matching] {q['question']}\n  -> {answer[:120]}...")
        time.sleep(2)

    return results


if __name__ == "__main__":
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is not set.")
    from google import genai

    client = genai.Client(api_key=api_key)
    results = build(client)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {len(results)} answers -> {OUT_PATH}")
