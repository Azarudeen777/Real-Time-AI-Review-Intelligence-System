"""
streamlit_app.py — Live Dashboard

Sections:
  1. Sidebar: search bar, max reviews slider, Analyze button
  2. Summary cards: total, overall sentiment, severity badge
  3. Pie chart: sentiment distribution
  4. Bar chart: ABSA aspect breakdown
  5. Review cards: individual reviews with flag icons
  6. Auto-refresh every 5 s while analysis is running
"""
import time
import io
import httpx
import requests
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
from fpdf import FPDF
from streamlit_autorefresh import st_autorefresh
from streamlit_searchbox import st_searchbox
import os
from dotenv import load_dotenv

load_dotenv()

API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")

# ─── Place Autocomplete ───────────────────────────────────────────────────────
# Uses two sources for maximum coverage:
#   1. Nominatim (OSM) — cities, landmarks, addresses
#   2. Photon (Komoot) — better for businesses, restaurants, POIs
# Both are completely free with no API key required.

def _nominatim_suggestions(q: str) -> list:
    """OpenStreetMap Nominatim — broad place search, no featuretype filter."""
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q":              q,
                "format":         "json",
                "limit":          6,
                "addressdetails": 1,
                # No featuretype restriction — matches cities, landmarks,
                # waterfalls, temples, restaurants, hotels, everything
            },
            headers={
                "User-Agent":      "AI-Review-Intelligence/1.0",
                "Accept-Language": "en",      # always return English names
            },
            timeout=4,
        )
        resp.raise_for_status()
        items = []
        seen  = set()
        for r in resp.json():
            addr  = r.get("address", {})
            name  = (r.get("name") or r.get("display_name", "").split(",")[0]).strip()
            city  = (addr.get("city") or addr.get("town") or
                     addr.get("village") or addr.get("county") or "").strip()
            state = addr.get("state", "").strip()
            country = addr.get("country", "").strip()

            # Build a concise label
            parts = [p for p in [name, city or state, country] if p]
            label = ", ".join(parts)
            if label and label not in seen:
                seen.add(label)
                items.append(label)
        return items
    except Exception:
        return []


def _photon_suggestions(q: str) -> list:
    """Photon API (Komoot) — specialised in POIs, businesses, landmarks."""
    try:
        resp = requests.get(
            "https://photon.komoot.io/api/",
            params={"q": q, "limit": 6, "lang": "en"},
            headers={"User-Agent": "AI-Review-Intelligence/1.0"},
            timeout=4,
        )
        resp.raise_for_status()
        items = []
        seen  = set()
        for feat in resp.json().get("features", []):
            props   = feat.get("properties", {})
            name    = props.get("name", "").strip()
            city    = (props.get("city") or props.get("county") or "").strip()
            country = props.get("country", "").strip()
            if not name:
                continue
            parts = [p for p in [name, city, country] if p]
            label = ", ".join(parts)
            if label and label not in seen:
                seen.add(label)
                items.append(label)
        return items
    except Exception:
        return []


def place_suggestions(search_term: str) -> list:
    """
    Returns up to 8 place / business suggestions for search_term.
    Merges results from Nominatim + Photon for broadest coverage:
      - Cities, towns, villages        (Nominatim)
      - Restaurants, hotels, landmarks (Photon)
      - Natural features like waterfalls, parks (both)
    """
    q = (search_term or "").strip()
    if len(q) < 2:
        return []

    # Run both APIs and interleave results
    nom    = _nominatim_suggestions(q)
    photon = _photon_suggestions(q)

    merged = []
    seen   = set()
    for label in nom + photon:
        if label not in seen:
            seen.add(label)
            merged.append(label)
        if len(merged) >= 8:
            break

    return merged


# ─── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AI Review Intelligence",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Custom CSS ───────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700;800&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* Dark gradient background */
.stApp { background: linear-gradient(135deg, #0f0c29, #302b63, #24243e); color: #e0e0e0; }

/* Sidebar */
section[data-testid="stSidebar"] {
    background: rgba(255,255,255,0.04);
    border-right: 1px solid rgba(255,255,255,0.08);
}

/* Metric cards */
.metric-card {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 16px;
    padding: 20px 24px;
    text-align: center;
    backdrop-filter: blur(12px);
    transition: transform 0.2s;
}
.metric-card:hover { transform: translateY(-3px); }
.metric-card .label { font-size: 13px; color: #9e9e9e; text-transform: uppercase; letter-spacing: 1px; }
.metric-card .value { font-size: 36px; font-weight: 800; margin: 6px 0; }

/* Severity badges */
.badge {
    display: inline-block;
    padding: 4px 14px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.5px;
}
.badge-low      { background: #1b5e20; color: #a5d6a7; }
.badge-medium   { background: #e65100; color: #ffe0b2; }
.badge-high     { background: #b71c1c; color: #ffcdd2; }
.badge-critical { background: #880e4f; color: #f48fb1; animation: pulse 1s infinite; }

@keyframes pulse {
  0%,100% { box-shadow: 0 0 0 0 rgba(255,64,129,0.5); }
  50%      { box-shadow: 0 0 0 8px rgba(255,64,129,0); }
}

/* Review card */
.review-card {
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.09);
    border-radius: 12px;
    padding: 16px 20px;
    margin-bottom: 12px;
    border-left: 4px solid #7c4dff;
}
.review-card.critical { border-left-color: #ff1744; background: rgba(255,23,68,0.07); }
.review-card.high     { border-left-color: #ff6d00; }
.review-card.medium   { border-left-color: #ffd600; }
.review-card.low      { border-left-color: #00e676; }

h1, h2, h3 { color: #fff; }
.stButton>button {
    background: linear-gradient(135deg, #7c4dff, #e040fb);
    color: #fff; border: none; border-radius: 10px;
    padding: 10px 28px; font-weight: 700; font-size: 15px;
    width: 100%;
}
.stButton>button:hover { opacity: 0.88; transform: scale(1.02); }

/* ── Searchbox autocomplete styling ─────────────────────────────────────── */
/* Wrapper */
[data-testid="stSidebar"] .streamlit-searchbox {
    margin-bottom: 4px;
}
/* Input field */
[data-testid="stSidebar"] .streamlit-searchbox input {
    background: rgba(255,255,255,0.08) !important;
    border: 1px solid rgba(124,77,255,0.5) !important;
    border-radius: 10px !important;
    color: #e0e0e0 !important;
    font-family: 'Inter', sans-serif !important;
    font-size: 14px !important;
    padding: 10px 14px !important;
    transition: border-color 0.2s, box-shadow 0.2s !important;
}
[data-testid="stSidebar"] .streamlit-searchbox input:focus {
    border-color: #7c4dff !important;
    box-shadow: 0 0 0 3px rgba(124,77,255,0.2) !important;
    outline: none !important;
}
/* Dropdown list */
[data-testid="stSidebar"] .streamlit-searchbox__dropdown-list {
    background: #1a1a2e !important;
    border: 1px solid rgba(124,77,255,0.35) !important;
    border-radius: 10px !important;
    box-shadow: 0 8px 32px rgba(0,0,0,0.5) !important;
    padding: 4px 0 !important;
    margin-top: 4px !important;
    z-index: 9999 !important;
    max-height: 280px;
    overflow-y: auto;
}
/* Each suggestion row */
[data-testid="stSidebar"] .streamlit-searchbox__dropdown-option {
    padding: 9px 16px !important;
    font-size: 13px !important;
    color: #ccc !important;
    cursor: pointer !important;
    display: flex !important;
    align-items: center !important;
    gap: 8px !important;
    border-bottom: 1px solid rgba(255,255,255,0.04) !important;
    transition: background 0.15s !important;
}
[data-testid="stSidebar"] .streamlit-searchbox__dropdown-option::before {
    content: '\1F4CD'; /* pin emoji */
    font-size: 12px;
    opacity: 0.7;
}
[data-testid="stSidebar"] .streamlit-searchbox__dropdown-option:hover,
[data-testid="stSidebar"] .streamlit-searchbox__dropdown-option--is-focused {
    background: rgba(124,77,255,0.2) !important;
    color: #fff !important;
}
</style>
""", unsafe_allow_html=True)


# ─── Helpers ─────────────────────────────────────────────────────────────────
def badge(level: str) -> str:
    return f'<span class="badge badge-{level}">{level.upper()}</span>'


def sentiment_color(s: str) -> str:
    return {"positive": "#00e676", "negative": "#ff1744", "neutral": "#ffd600"}.get(s, "#fff")


def star_str(rating) -> str:
    if rating is None:
        return "N/A"
    full  = int(rating)
    empty = 5 - full
    return "★" * full + "☆" * empty + f"  ({rating})"


def call_api(endpoint: str, **params):
    try:
        r = httpx.get(f"{API_BASE}/{endpoint}", params=params, timeout=10)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        st.error(f"API error on /{endpoint}: {e}")
        return None


# ─── Session state ────────────────────────────────────────────────────────────
# Check if "place" is in URL query parameters to pre-fill search
init_query = ""
try:
    if "place" in st.query_params:
        init_query = st.query_params["place"]
except Exception:
    pass

if "last_query" not in st.session_state:
    st.session_state.last_query = init_query


# ─── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🔍 Review Intelligence")
    st.markdown("---")

    st.markdown(
        "<p style='font-size:13px;color:#9e9e9e;margin-bottom:4px'>📍 Place / Business Name</p>",
        unsafe_allow_html=True,
    )
    query = st_searchbox(
        place_suggestions,
        placeholder="e.g. Taj Hotel, Mumbai",
        default=init_query,
        default_searchterm=init_query,
        key="place_searchbox",
        debounce=350,
        clear_on_submit=False,
    ) or ""

    # Automatically load when a suggestion is selected (no Analyze button needed)
    if query.strip() and query.strip() != st.session_state.last_query:
        st.session_state.last_query = query.strip()
        try:
            st.query_params["place"] = query.strip()
        except Exception:
            pass
        try:
            st.rerun()
        except AttributeError:
            st.experimental_rerun()

    st.markdown("---")
    st.markdown("### About")
    st.caption(
        "Real-time review intelligence powered by "
        "HuggingFace Transformers, Playwright & FastAPI."
    )




# ─── Main dashboard (populated after analysis) ────────────────────────────────
active_query = st.session_state.get("last_query", "")

st.markdown(
    f"# 🧠 AI Review Intelligence Dashboard"
    + (f"<br><small style='color:#9e9e9e'>Showing results for: <b>{active_query}</b></small>" if active_query else ""),
    unsafe_allow_html=True,
)

if not active_query:
    st.info("👈 Please select a place in the sidebar to view results.")
    st.stop()

# ── Fetch stats and results from database ─────────────────────────────────────
stats   = call_api("stats",   place_query=active_query) or {}
aspects = call_api("aspects", place_query=active_query) or {}
results = call_api("results", place_query=active_query, limit=1000) or []

if not stats.get("total"):
    st.warning("No reviews found for this place in the database. Please search and scrape reviews using the Chrome extension first.")
    st.stop()

# Helper to compute overall severity for session state report export
def compute_overall_severity(rev_list):
    sevs = [r.get("severity_level", "low") for r in rev_list]
    if "critical" in sevs: return "critical"
    if "high" in sevs: return "high"
    if "medium" in sevs: return "medium"
    return "low"

overall_sev = compute_overall_severity(results)

# Populate session state so PDF report exporter works flawlessly
st.session_state.analysis_result = {
    "query":            active_query,
    "total_scraped":    len(results),
    "overall_severity": overall_sev,
    "batch_issue":      f"Database analysis completed for {active_query}.",
    "results":          results,
}

sentiments = stats.get("sentiments", {})
severities = stats.get("severities", {})


# ── Summary cards ─────────────────────────────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns(5)
card_data = [
    (c1, "📄 Total Reviews",   stats.get("total", 0),                   "#7c4dff"),
    (c2, "😊 Positive",        sentiments.get("positive", 0),           "#00e676"),
    (c3, "😞 Negative",        sentiments.get("negative", 0),           "#ff1744"),
    (c4, "🎭 Irony Detected",  stats.get("irony_count", 0),             "#ffd600"),
    (c5, "🤖 Bot Suspected",   stats.get("bot_count", 0),               "#ff6d00"),
]
for col, label, val, color in card_data:
    with col:
        st.markdown(
            f'<div class="metric-card">'
            f'<div class="label">{label}</div>'
            f'<div class="value" style="color:{color}">{val}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

st.markdown("<br>", unsafe_allow_html=True)

# ── Overall severity alert ─────────────────────────────────────────────────────
sev_colors = {"low": "success", "medium": "warning", "high": "error", "critical": "error"}
getattr(st, sev_colors.get(overall_sev, "info"))(
    f"**Overall Severity:** {overall_sev.upper()} — Database results loaded successfully."
)

st.markdown("---")

# ── Charts ────────────────────────────────────────────────────────────────────
col_pie, col_bar = st.columns([1, 1.5])

with col_pie:
    st.markdown("### 🥧 Sentiment Distribution")
    labels = ["Positive", "Negative", "Neutral"]
    values = [sentiments.get("positive", 0), sentiments.get("negative", 0), sentiments.get("neutral", 0)]
    fig_pie = go.Figure(go.Pie(
        labels=labels, values=values,
        marker_colors=["#00e676", "#ff1744", "#ffd600"],
        hole=0.45,
        textinfo="label+percent",
        hovertemplate="%{label}: %{value}<extra></extra>",
    ))
    fig_pie.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#e0e0e0",
        legend=dict(orientation="h", yanchor="bottom", y=-0.2, x=0.5, xanchor="center"),
        margin=dict(t=10, b=10, l=0, r=0),
        height=320,
    )
    st.plotly_chart(fig_pie, use_container_width=True)

with col_bar:
    st.markdown("### 📊 Aspect-Based Sentiment")
    if aspects:
        asp_df = pd.DataFrame(
            [(asp, d.get("positive", 0), d.get("negative", 0), d.get("neutral", 0))
             for asp, d in aspects.items()],
            columns=["Aspect", "Positive", "Negative", "Neutral"],
        )
        fig_bar = go.Figure()
        for col_name, color in [("Positive", "#00e676"), ("Negative", "#ff1744"), ("Neutral", "#ffd600")]:
            fig_bar.add_trace(go.Bar(
                name=col_name, x=asp_df["Aspect"], y=asp_df[col_name],
                marker_color=color,
            ))
        fig_bar.update_layout(
            barmode="group",
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#e0e0e0",
            legend=dict(orientation="h", y=1.1, x=0.5, xanchor="center"),
            margin=dict(t=10, b=10, l=0, r=0),
            height=320,
            xaxis=dict(showgrid=False),
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.06)"),
        )
        st.plotly_chart(fig_bar, use_container_width=True)
    else:
        st.info("No aspect data yet.")

st.markdown("---")

# ── Severity bar ─────────────────────────────────────────────────────────────
st.markdown("### 🚨 Severity Breakdown (Click button below to filter reviews)")

if "selected_severity" not in st.session_state:
    st.session_state.selected_severity = "All"

sev_cols = st.columns(5)
sev_labels  = ["All", "Low", "Medium", "High", "Critical"]
sev_keys    = ["all", "low", "medium", "high", "critical"]
sev_colors2 = ["#7c4dff", "#00e676", "#ffd600", "#ff6d00", "#ff1744"]
sev_emojis  = ["📋", "🟢", "🟡", "🟠", "🔴"]

for col, lbl, key, clr, emoji in zip(sev_cols, sev_labels, sev_keys, sev_colors2, sev_emojis):
    with col:
        if key == "all":
            count = len(results)
        else:
            count = severities.get(key, 0)
            
        is_selected = st.session_state.selected_severity == lbl
        border_style = f"border: 2px solid {clr};" if is_selected else "border: 1px solid rgba(255,255,255,0.12);"
        bg_style = f"background: rgba(255,255,255,0.15);" if is_selected else "background: rgba(255,255,255,0.06);"
        
        st.markdown(
            f'<div class="metric-card" style="{border_style} {bg_style}">'
            f'<div class="label">{emoji} {lbl.upper()}</div>'
            f'<div class="value" style="color:{clr}">{count}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        
        btn_label = f"Show {lbl}"
        if is_selected:
            btn_label = f"👉 {lbl} (Active)"
            
        if st.button(btn_label, key=f"btn_sev_{key}", use_container_width=True):
            st.session_state.selected_severity = lbl
            st.rerun()

st.markdown("<br>", unsafe_allow_html=True)

# ── Individual review cards ───────────────────────────────────────────────────
st.markdown("### 📝 Individual Reviews")

if not results:
    st.info("No individual results yet.")
else:
    search_filter = st.text_input("🔎 Filter reviews by keyword", placeholder="e.g. slow, great, dirty")
    filtered = [
        r for r in results
        if not search_filter or search_filter.lower() in r.get("text", "").lower()
    ]

    # Helper function to render a list of reviews
    def render_reviews(review_list):
        if not review_list:
            st.info("No reviews in this category.")
            return
        for rev in review_list:
            sev_class = rev.get("severity_level", "low")
            flags = ""
            if rev.get("irony_flag"):   flags += " 🎭 Irony"
            if rev.get("bot_flag"):     flags += " 🤖 Bot"
            if sev_class == "critical": flags += " 🚨 Critical"

            aspect_html = ""
            for asp, sent in (rev.get("aspects") or {}).items():
                color = sentiment_color(sent)
                aspect_html += f'<span style="color:{color};margin-right:8px">● {asp}</span>'

            lang_note = ""
            if rev.get("language", "en") != "en":
                lang_note = (
                    f'<div style="font-size:12px;color:#9e9e9e;margin-top:6px">'
                    f'🌐 Original [{rev["language"].upper()}]: '
                    f'{rev.get("text","")[:120]}…</div>'
                )
                display_text = rev.get("translated_text") or rev.get("text", "")
            else:
                display_text = rev.get("text", "")

            st.markdown(
                f'<div class="review-card {sev_class}">'
                f'<div style="display:flex;justify-content:space-between;align-items:center">'
                f'  <b style="color:#e0e0e0">{rev.get("reviewer_name","Anonymous")}</b>'
                f'  <span style="color:#ffd600">{star_str(rev.get("rating"))}</span>'
                f'</div>'
                f'<p style="margin:10px 0;color:#ccc">{display_text[:400]}</p>'
                f'{lang_note}'
                f'<div style="margin-top:8px">{aspect_html}</div>'
                f'<div style="margin-top:8px;display:flex;gap:12px;align-items:center">'
                f'  <span style="color:{sentiment_color(rev.get("sentiment","neutral"))}">'
                f'    ◆ {rev.get("sentiment","").capitalize()}</span>'
                f'  {badge(sev_class)}'
                f'  <span style="font-size:12px;color:#9e9e9e">{flags}</span>'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    # Filter based on clicked severity
    sel_sev = st.session_state.selected_severity
    if sel_sev == "All":
        display_revs = filtered
    else:
        display_revs = [r for r in filtered if r.get("severity_level", "low").lower() == sel_sev.lower()]

    st.markdown(f"#### Showing {sel_sev} Reviews ({len(display_revs)})")
    render_reviews(display_revs)

st.markdown("<br>", unsafe_allow_html=True)

# ── Report Dashboard link ─────────────────────────────────────────────────────
if results or in_mem_results:
    st.markdown("---")
    st.info(
        "📥 **Ready to download your report?**  \n"
        "Head to **📥 Report Dashboard** in the left sidebar to generate and download "
        "a full PDF report with executive summary, aspect breakdown, and per-review details."
    )

# ─── Footer ───────────────────────────────────────────────────────────────────
st.markdown(
    '<hr><p style="text-align:center;color:#555;font-size:12px">'
    'Real-Time AI Review Intelligence • HuggingFace + Playwright + FastAPI + MySQL</p>',
    unsafe_allow_html=True,
)

