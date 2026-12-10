# AI Discovery Engine — Urban Company Retention

Built for the NextLeap Product Manager Fellowship graduation project (Part 1:
"Build an AI-Powered Discovery Engine"). It analyzes public customer feedback
about Urban Company to surface *why customers don't come back within 90 days*
of a completed booking — without touching Urban Company's own logged-in data.

## What this is

A small pipeline + dashboard with five stages:

```
collectors/  -->  analysis/normalize.py  -->  analysis/theme_extraction.py
(raw public      (merges all sources      (LLM extracts themes, journey
 data)            into one record          stage, rebook signal, quote
                   stream)                  per item)
                                                   |
                                                   v
                                     analysis/canonicalize_themes.py
                                     (collapses free-form tags onto a
                                      fixed 13-theme taxonomy)
                                                   |
                                                   v
                                        analysis/aggregate.py
                                     (ranks opportunity areas)
                                                   |
                                                   v
                                        app/streamlit_app.py
                                     (dashboard + live demo)
```

### Data sources (collectors/)

| Source | Script | What it pulls | Notes |
|---|---|---|---|
| Google Play Store | `play_store.py` | Reviews via `google-play-scraper` | Public API, no auth |
| Apple App Store | `app_store.py` | Reviews via Apple's official RSS feed | Public, no auth |
| consumercomplaints.in | `complaints.py` | Listed complaints (static HTML) | Public pages |
| YouTube | `youtube.py` | Comments on home-services review videos, via `yt-dlp` | No API key needed |
| Reddit | `reddit.py` | — | **Not used.** Reddit now blocks anonymous requests (403). We did not spoof browser headers to bypass that — see "Known limitations" below. |

Current volume: **3,389 normalized items**, all of which were themed.

| Source | Raw collected | After dedup + length filter |
|---|---|---|
| Google Play Store | 3,000 | 2,179 |
| consumercomplaints.in | 600 | 600 |
| YouTube (31 videos) | 560 comments | 560 |
| Apple App Store | 50 | 50 |
| **Total** | **4,210** | **3,389** |

The App Store figure is small because Apple's public RSS feed only exposes the
most recent ~50 reviews per storefront — not a sampling choice, a hard ceiling
on that source.

The public dashboard repo keeps filtered runtime assets: the aggregate summary,
the eight research-question answers with contact-bearing quotes removed, and a
Q&A corpus that omits complaint-forum records and records containing contact
details. Raw downloads, intermediate pipeline outputs, and golden-set examples
stay local; the collector and analysis code remain available to rerun the
pipeline.

### Why Gemini, not Claude

The theme-extraction step calls an LLM in batches of 20 items. It defaults to
**Google Gemini** (`gemini-3.5-flash-lite`, via a free Google AI Studio key —
no credit card) because Anthropic's API has no reliable free tier at this
volume. Claude is still supported as a fallback (`--provider anthropic`) if
you ever want to compare output quality.

### The canonical taxonomy

Free-form tagging across ~187 batches produced 3,086 near-duplicate raw tags
(e.g. `poor_customer_support` / `customer_support_unresponsive` /
`customer_support_poor` were all separate). `canonicalize_themes.py` maps
every raw tag onto one of a fixed, hand-designed set of 13 buckets:

`price_and_fees_concerns` · `professional_no_show_or_delay` ·
`service_quality_inconsistent` · `service_quality_positive` ·
`professional_conduct_negative` · `professional_conduct_positive` ·
`customer_support_poor` · `refund_and_warranty_issues` ·
`booking_app_friction` · `switched_to_alternative` ·
`satisfied_no_repeat_need_yet` · `off_topic_or_inquiry` · `other_misc`

This taxonomy was derived by hand from the actual top-150 raw tags, not
invented by the model — worth citing in the Evidence Log as a place human
judgment overrode/organized raw AI output.

## Setup (one-time)

1. Open this folder (`discovery-engine/`) in VS Code.
2. `Ctrl+Shift+P` → "Python: Select Interpreter" → `.\venv\Scripts\python.exe`
   (if the venv doesn't exist yet: `python -m venv venv` then
   `.\venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-collectors.txt`)

   > `requirements.txt` holds only what the dashboard needs at runtime, because
   > Streamlit Cloud installs that file and a lean build is a reliable build.
   > `requirements-collectors.txt` adds the scraping deps needed to re-run the
   > collection pipeline. Install both for local development.
3. Get a **free** Gemini API key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
   (no credit card). Put it in `.streamlit/secrets.toml`:
   ```toml
   GEMINI_API_KEY = "AIza... or AQ...."
   ```

## Running it

`secrets.toml` is only read by the Streamlit app. Standalone scripts need the
key as an environment variable in your terminal session — set it once per
new terminal:

```powershell
$env:GEMINI_API_KEY = (Get-Content .streamlit\secrets.toml | Select-String 'GEMINI_API_KEY = "(.+)"').Matches.Groups[1].Value
```

Then, in order:

```powershell
# 1. Collect (already done — rerun only for fresher data)
python -m collectors.play_store
python -m collectors.app_store
python -m collectors.complaints
python -m collectors.youtube

# 2. Merge into one normalized stream
python -m analysis.normalize

# 3. Extract themes (test small first — costs nothing, catches issues early)
python -m analysis.theme_extraction --limit 50
python -m analysis.theme_extraction          # full run, ~15 min for 3,389 items

# 4. Collapse onto the fixed taxonomy
python -m analysis.canonicalize_themes

# 5. Rank opportunity areas
python -m analysis.aggregate

# 6. View it
streamlit run app/streamlit_app.py
```

## What you can do in the dashboard

Opens at `http://localhost:8501`.

- **Top metrics**: total items analyzed, number of distinct themes, top opportunity theme.
- **Opportunity areas, ranked**: a sortable table + bar chart of all 13 themes,
  ranked by `opportunity_score = mentions × negative_share` — i.e. themes that
  are both *common* and *skew negative for rebooking* rank highest. A common
  positive theme (like `service_quality_positive`) deliberately scores low —
  it's not an opportunity.
- **Drill into a theme**: pick any theme from the dropdown to see its mention
  count, source breakdown, rebook-signal breakdown, and 5 real example quotes.
- **Live demo**: paste any new piece of customer feedback text and watch the
  same extraction logic classify it in real time, calling the Gemini API live.
  This is the part a mentor can actually interact with, not just read.

## Golden-set validation (for the Evidence Log)

The golden-set directory is kept out of the public deployment repo because its
hand-labelled sample includes identifying details from complaint text. These
commands apply to the full local project copy only.

```powershell
python -m golden_set.sample    # already run — don't rerun if you've started labeling, it overwrites
```

Fill in `golden_set/golden_set_to_label.csv` by hand (your own judgment, using
the same 13-theme taxonomy above), then:

```powershell
python -m golden_set.compare
```

Writes `golden_set/golden_set_report.md` with agreement % and a list of
specific disagreements — use 2-3 of those for the Evidence Log's "where you
rejected/corrected AI output" section.

## Known limitations

- **Reddit excluded.** Reddit returns 403 on anonymous requests; we chose not
  to spoof browser headers to bypass that, since the brief requires using
  only sources we're permitted to access. Noted as a deliberate choice, not a
  gap.
- **Free-tier model quality.** `gemini-3.5-flash-lite` is fast and free but
  sometimes mis-tags a quote's primary theme (e.g. a service-quality complaint
  occasionally lands under `customer_support_poor`). This fuzziness is
  expected and is exactly what the golden-set comparison is meant to surface.
- **~15% of raw tags fell into `other_misc`** during canonicalization (mostly
  genuinely idiosyncratic one-off tags, plus one API batch that failed and
  wasn't retried). Fine for this stage; could be reduced by rerunning the
  failed canonicalization chunk.

## Not yet done

- Deployment (GitHub + Streamlit Community Cloud) — dashboard currently only
  runs locally.
- Part 2 (metric decomposition), Part 3 (primary research) onward — this repo
  covers Part 1 only. Part 3's survey (n = 31) lives in the project root under
  `research/survey/`, deliberately outside this repo: it is primary data
  collected from people, not a public-text source this pipeline analysed.
