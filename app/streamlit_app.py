"""AI Discovery Engine dashboard.

Two parts:
1. Static findings: opportunity-area ranking from the batch theme-extraction
   pipeline, run ahead of time over ~3.7k+ public reviews/comments/complaints.
2. Live demo: paste any new piece of customer text (a review, a comment) and
   watch the same extraction logic classify it in real time, via the
   Anthropic API — this is the part mentors can actually interact with.
"""
import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SUMMARY_PATH = ROOT / "data" / "processed" / "theme_summary_public.json"

st.set_page_config(page_title="Urban Company Retention — AI Discovery Engine", layout="wide")

st.title("AI Discovery Engine — Why customers don't come back within 90 days")
st.caption(
    "Public App Store / Play Store reviews, consumer-complaint forum posts, and YouTube "
    "comments about Urban Company, analyzed for themes that bear on repeat booking."
)

# ---------------------------------------------------------------------------
# Section 1: static batch findings
# ---------------------------------------------------------------------------
if not SUMMARY_PATH.exists():
    st.warning("No analysis results found yet — run the pipeline (collect → normalize → theme_extraction → aggregate) first.")
else:
    data = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    themes = data["themes"]

    col1, col2, col3 = st.columns(3)
    col1.metric("Items analyzed", data["total_items_analyzed"])
    col2.metric("Distinct themes found", data["total_themes"])
    top_theme = next(iter(themes), None)
    col3.metric("Top opportunity theme", top_theme or "—")

    st.subheader("Opportunity areas, ranked")
    st.caption("opportunity_score = how often a theme comes up x how often it skews negative-for-rebooking. High + common + negative ranks highest.")

    rows = []
    for name, stats in themes.items():
        rows.append(
            {
                "theme": name,
                "mentions": stats["count"],
                "negative_share": stats["negative_share"],
                "opportunity_score": stats["opportunity_score"],
                "outside_app_mentions": stats["outside_app_mention_count"],
            }
        )
    df = pd.DataFrame(rows).sort_values("opportunity_score", ascending=False)
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.bar_chart(df.set_index("theme")["opportunity_score"])

    st.subheader("Drill into a theme")
    selected = st.selectbox("Theme", options=list(themes.keys()))
    if selected:
        stats = themes[selected]
        st.write(f"**{stats['count']} mentions** across sources: {stats['source_breakdown']}")
        st.write(f"**Rebook signal breakdown:** {stats['signal_breakdown']}")
        st.write("**Example quotes:**")
        for q in stats["example_quotes"]:
            st.markdown(f"> {q}")

st.divider()

# ---------------------------------------------------------------------------
# Section 1b: the brief's 8 research questions, answered from real data
# ---------------------------------------------------------------------------
RESEARCH_Q_PATH = ROOT / "data" / "processed" / "research_questions_public.json"
st.subheader("What the brief asked the engine to help answer")
st.caption(
    "Each answer is grounded in sampled real quotes from the dataset, not invented. "
    "Where public review data genuinely can't answer a question, the engine says so explicitly — "
    "see the note on bias and silent churners below the table."
)
if RESEARCH_Q_PATH.exists():
    research_qs = json.loads(RESEARCH_Q_PATH.read_text(encoding="utf-8"))
    for i, item in enumerate(research_qs, start=1):
        with st.expander(f"{i}. {item['question']}  ({item['matching_count']} matching items)"):
            st.write(item["answer"])
            if item.get("quotes_used"):
                st.write("**Sample quotes used:**")
                for q in item["quotes_used"][:5]:
                    st.markdown(f"> {q}")
else:
    st.info("Run `python -m analysis.answer_questions` to generate this section.")

with st.expander("How this engine accounts for the two biases the brief warns about"):
    st.markdown(
        """
**Bias 1 — public posts over-represent bad experiences.** All four review/complaint
sources skew negative by nature (people write reviews mainly to complain). We don't
correct this by reweighting — instead, every theme's `negative_share` is reported
*within that theme*, not as a claim about overall satisfaction, and
`service_quality_positive` (981 mentions, the single largest bucket) is shown
alongside the negative themes so the ranking isn't read as "everything is bad."

**Bias 2 — customers who simply never came back leave no trace.** This is the harder
bias: silence is invisible to any public-text source. The engine can't manufacture
signal that doesn't exist, so instead it is explicit about which of the brief's 8
questions it genuinely cannot answer from this data (see questions 1, 2 and 6 above —
all three came back as "not answerable" after the model was asked directly, rather
than being forced into a plausible-sounding but fabricated answer). That gap is
exactly why Part 3's primary research exists in this project: it can ask a silent
non-returner directly, which no public post ever will. A 31-household survey was
run against this specific gap. Where this corpus puts satisfied-with-no-repeat-need
at 84 items of 3,389 (2.5%), the survey found satisfied non-returners at 40% of
respondents who had booked — consistent with bias 2 operating exactly as described,
not with the engine being wrong. The survey is its own small convenience sample
(n = 31, one day, Bengaluru-weighted) and is reported separately from this
dashboard rather than merged into these counts.
"""
    )

st.divider()

# ---------------------------------------------------------------------------
# Section 1c: live, free-form Q&A over the real dataset
# ---------------------------------------------------------------------------
st.subheader("Ask your own question about the data")
st.caption(
    "Not limited to the 8 questions above — type anything about customer retention, "
    "complaints, or behavior, and the engine retrieves the most relevant real items "
    "(by keyword relevance, no black-box embeddings) and answers grounded in them. "
    "This public Q&A uses a privacy-filtered subset: complaint-forum posts and records "
    "with contact details are excluded."
)

user_question = st.text_input(
    "Your question",
    placeholder="e.g. 'Do customers mention warranty problems?' or 'What makes people switch to a competitor?'",
)


def _get_secret(name: str) -> str | None:
    try:
        return st.secrets.get(name, None)
    except Exception:
        return None


if st.button("Ask", type="primary"):
    gemini_key = os.environ.get("GEMINI_API_KEY") or _get_secret("GEMINI_API_KEY")
    if not user_question.strip():
        st.info("Type a question first.")
    elif not gemini_key:
        st.error("GEMINI_API_KEY is not configured on this deployment yet.")
    else:
        from google import genai
        from analysis.qa_engine import answer as qa_answer, load_records, build_index

        @st.cache_resource
        def _get_qa_index():
            records = load_records()
            return records, build_index(records)

        with st.spinner("Searching the dataset and drafting an answer..."):
            client = genai.Client(api_key=gemini_key)
            records, index = _get_qa_index()
            result = qa_answer(user_question, client, records, index)
        st.write(f"**{result['matched_count']} items matched.**")
        st.write(result["answer"])
        if result["quotes_used"]:
            with st.expander("Quotes used"):
                for q in result["quotes_used"]:
                    st.markdown(f"> {q}")

st.divider()

# ---------------------------------------------------------------------------
# Section 2: live demo
# ---------------------------------------------------------------------------
st.subheader("Try it live: classify a new piece of customer feedback")
st.caption("Paste any review, comment or complaint text (about Urban Company or a similar home-services app) and see the engine extract themes in real time.")

sample_text = st.text_area(
    "Customer feedback text",
    placeholder="e.g. 'The cleaning was fine but I just forgot to book again until the bathroom was a mess...'",
    height=100,
)

if st.button("Analyze", type="primary"):
    gemini_key = os.environ.get("GEMINI_API_KEY") or _get_secret("GEMINI_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY") or _get_secret("ANTHROPIC_API_KEY")

    if not sample_text.strip():
        st.info("Paste some text first.")
    elif not gemini_key and not anthropic_key:
        st.error("No API key configured on this deployment yet (GEMINI_API_KEY or ANTHROPIC_API_KEY).")
    else:
        from analysis.theme_extraction import SYSTEM_PROMPT, GEMINI_MODEL, ANTHROPIC_MODEL

        with st.spinner("Analyzing..."):
            if gemini_key:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=gemini_key)
                resp = client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=f"1. {sample_text[:600]}",
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        max_output_tokens=500,
                    ),
                )
                raw = resp.text.strip().strip("`")
            else:
                import anthropic

                client = anthropic.Anthropic(api_key=anthropic_key)
                resp = client.messages.create(
                    model=ANTHROPIC_MODEL,
                    max_tokens=500,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": f"1. {sample_text[:600]}"}],
                )
                raw = resp.content[0].text.strip().strip("`")
            try:
                result = json.loads(raw)[0]
                st.json(result)
            except Exception:
                st.code(raw)
