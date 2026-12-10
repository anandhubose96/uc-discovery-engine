"""Live question-answering over the discovery-engine dataset.

Given ANY free-form question (not just the brief's 8 fixed ones), retrieve
the most relevant real items from themed_canonical.jsonl using a simple,
transparent TF-IDF-style keyword overlap (no embeddings/vector DB needed at
this data size — ~3,400 short documents), then ask Gemini to synthesize a
short answer grounded ONLY in those retrieved quotes.

This is deliberately explainable: no black-box similarity model, just word
overlap weighted by how rare/informative each word is across the corpus —
worth noting in the Evidence Log as a transparent-by-design choice.
"""
import json
import math
import re
from collections import Counter
from pathlib import Path

CANONICAL_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "themed_canonical_public.jsonl"
MODEL = "gemini-3.5-flash-lite"

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "do", "does", "did", "how", "what", "when",
    "where", "why", "who", "which", "to", "of", "in", "on", "for", "and", "or", "with", "they",
    "them", "their", "it", "its", "this", "that", "these", "those", "i", "you", "he", "she", "we",
    "be", "have", "has", "had", "not", "no", "so", "as", "at", "by", "from", "about", "into",
    "customers", "customer", "company", "urban", "app",
}


def _tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z']+", text.lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 2]


def load_records() -> list[dict]:
    records = []
    with CANONICAL_PATH.open(encoding="utf-8") as f:
        for line in f:
            records.append(json.loads(line))
    return records


def build_index(records: list[dict]) -> dict:
    """Precompute document frequency per word, for IDF weighting."""
    doc_freq = Counter()
    doc_tokens = []
    for r in records:
        tokens = set(_tokenize(r.get("text", "")))
        doc_tokens.append(tokens)
        doc_freq.update(tokens)
    n_docs = len(records)
    idf = {w: math.log(n_docs / (1 + df)) for w, df in doc_freq.items()}
    return {"idf": idf, "doc_tokens": doc_tokens}


def search(question: str, records: list[dict], index: dict, top_k: int = 30) -> list[dict]:
    q_tokens = set(_tokenize(question))
    if not q_tokens:
        return []
    idf = index["idf"]
    scored = []
    for r, tokens in zip(records, index["doc_tokens"]):
        overlap = q_tokens & tokens
        if not overlap:
            continue
        score = sum(idf.get(w, 0) for w in overlap)
        scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scored[:top_k]]


ANSWER_PROMPT = """You are a product researcher answering a question using real customer feedback \
about Urban Company, an Indian home-services app. Answer the question in 2-5 sentences, grounded \
ONLY in the quotes below — do not invent patterns not visible here. Cite rough proportions (e.g. \
"most", "a recurring pattern in several") rather than precise percentages, since this is a retrieved \
sample, not the full dataset. If these quotes don't actually address the question, say so plainly.

Question: {question}

Retrieved items ({n} most relevant, by keyword match):
{quotes}
"""


def answer(question: str, client, records: list[dict] = None, index: dict = None) -> dict:
    if records is None:
        records = load_records()
    if index is None:
        index = build_index(records)
    hits = search(question, records, index, top_k=30)
    if not hits:
        return {
            "answer": "No items in the dataset matched any meaningful keyword from this question — try rephrasing, or it may genuinely be outside what this dataset covers.",
            "matched_count": 0,
            "quotes_used": [],
        }
    from google.genai import types

    quote_block = "\n".join(f"- {h['text'][:280]}" for h in hits[:20])
    prompt = ANSWER_PROMPT.format(question=question, n=min(20, len(hits)), quotes=quote_block)
    resp = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(max_output_tokens=400),
    )
    return {
        "answer": resp.text.strip(),
        "matched_count": len(hits),
        "quotes_used": [h["text"][:280] for h in hits[:8]],
    }
