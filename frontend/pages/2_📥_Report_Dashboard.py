"""
pages/2_Report_Dashboard.py — Separate PDF Report Download Page
"""
import streamlit as st
from fpdf import FPDF
from datetime import datetime

st.set_page_config(page_title="Report Dashboard", page_icon="📥", layout="wide")

# ── CSS ───────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700;800&display=swap');
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
.stApp { background: linear-gradient(135deg, #0f0c29, #302b63, #24243e); color: #e0e0e0; }
section[data-testid="stSidebar"] {
    background: rgba(255,255,255,0.04);
    border-right: 1px solid rgba(255,255,255,0.08);
}
.report-card {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(124,77,255,0.3);
    border-radius: 16px;
    padding: 20px 24px;
    margin-bottom: 14px;
    backdrop-filter: blur(12px);
}
.metric-card {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 14px;
    padding: 18px 20px;
    text-align: center;
}
.metric-card .label { font-size: 12px; color: #9e9e9e; text-transform: uppercase; letter-spacing: 1px; }
.metric-card .value { font-size: 30px; font-weight: 800; margin: 6px 0; }
.stButton>button {
    background: linear-gradient(135deg, #7c4dff, #e040fb);
    color: #fff; border: none; border-radius: 10px;
    padding: 10px 28px; font-weight: 700; font-size: 15px; width: 100%;
}
h1, h2, h3 { color: #fff; }
</style>
""", unsafe_allow_html=True)

st.markdown("# 📥 Report Dashboard")
st.markdown("Download a detailed PDF report of your last analysis.")
st.markdown("---")

# ── Pull data from session state ──────────────────────────────────────────────
result     = st.session_state.get("analysis_result") or {}
last_query = st.session_state.get("last_query", "")

if not result and not last_query:
    st.warning("⚠️ No analysis found. Go to **🏠 Main Dashboard** and run an analysis first.")
    st.stop()

reviews     = result.get("results", [])
total       = result.get("total_scraped", len(reviews))
overall_sev = result.get("overall_severity", "N/A")
batch_issue = result.get("batch_issue", "")

# Count sentiments / severities / flags from reviews
sentiments_d = {"positive": 0, "negative": 0, "neutral": 0}
severities_d = {"low": 0, "medium": 0, "high": 0, "critical": 0}
irony_n = bot_n = 0
asp_agg: dict = {}

for r in reviews:
    s = r.get("sentiment", "neutral")
    sentiments_d[s] = sentiments_d.get(s, 0) + 1
    sv = r.get("severity_level", "low")
    severities_d[sv] = severities_d.get(sv, 0) + 1
    if r.get("irony_flag"): irony_n += 1
    if r.get("bot_flag"):   bot_n   += 1
    for asp, sent in (r.get("aspects") or {}).items():
        asp_agg.setdefault(asp, {"positive": 0, "negative": 0, "neutral": 0})
        asp_agg[asp][sent] = asp_agg[asp].get(sent, 0) + 1

# ── Summary cards ─────────────────────────────────────────────────────────────
st.markdown(f"### 📍 Place: **{last_query or 'Unknown'}**")
st.markdown(f"Overall Severity: **{overall_sev.upper()}**")
st.markdown("")

c1, c2, c3, c4, c5, c6 = st.columns(6)
cards = [
    (c1, "Total Reviews",    total,                         "#7c4dff"),
    (c2, "Positive",         sentiments_d["positive"],      "#00e676"),
    (c3, "Negative",         sentiments_d["negative"],      "#ff1744"),
    (c4, "Neutral",          sentiments_d["neutral"],       "#ffd600"),
    (c5, "Irony Detected",   irony_n,                       "#ff9800"),
    (c6, "Bot Suspected",    bot_n,                         "#ff6d00"),
]
for col, label, val, color in cards:
    with col:
        st.markdown(
            f'<div class="metric-card">'
            f'<div class="label">{label}</div>'
            f'<div class="value" style="color:{color}">{val}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

st.markdown("<br>", unsafe_allow_html=True)

# ── Severity row ──────────────────────────────────────────────────────────────
st.markdown("### 🚨 Severity Breakdown")
sv1, sv2, sv3, sv4 = st.columns(4)
for col, lbl, key, clr in [
    (sv1, "Low",      "low",      "#00e676"),
    (sv2, "Medium",   "medium",   "#ffd600"),
    (sv3, "High",     "high",     "#ff6d00"),
    (sv4, "Critical", "critical", "#ff1744"),
]:
    with col:
        st.markdown(
            f'<div class="metric-card">'
            f'<div class="label">{lbl}</div>'
            f'<div class="value" style="color:{clr}">{severities_d.get(key, 0)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

st.markdown("<br>", unsafe_allow_html=True)
st.markdown("---")

# ── PDF generator ─────────────────────────────────────────────────────────────
def safe(s) -> str:
    return str(s).encode("latin-1", errors="replace").decode("latin-1")


def build_pdf() -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)

    # ── COVER ────────────────────────────────────────────────────────────────
    pdf.add_page()
    pdf.set_fill_color(15, 12, 41)
    pdf.rect(0, 0, 210, 297, "F")

    pdf.set_xy(20, 55)
    pdf.set_font("Helvetica", "B", 28)
    pdf.set_text_color(124, 77, 255)
    pdf.cell(0, 14, "AI Review Intelligence", ln=True)

    pdf.set_xy(20, 73)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(224, 224, 224)
    pdf.cell(0, 10, "Analysis Report", ln=True)

    pdf.set_xy(20, 95)
    pdf.set_font("Helvetica", "", 13)
    pdf.set_text_color(180, 180, 180)
    pdf.cell(0, 8, safe(f"Place / Business: {last_query}"), ln=True)

    pdf.set_xy(20, 108)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(130, 130, 130)
    pdf.cell(0, 6, f"Generated: {datetime.now().strftime('%d %B %Y  %H:%M')}", ln=True)

    pdf.set_draw_color(124, 77, 255)
    pdf.set_line_width(0.8)
    pdf.line(20, 122, 190, 122)

    # Executive summary table
    pdf.set_xy(20, 132)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(224, 224, 224)
    pdf.cell(0, 8, "Executive Summary", ln=True)

    rows = [
        ("Total Reviews Analysed",    str(total)),
        ("Positive",                  str(sentiments_d["positive"])),
        ("Negative",                  str(sentiments_d["negative"])),
        ("Neutral",                   str(sentiments_d["neutral"])),
        ("Irony / Sarcasm Detected",  str(irony_n)),
        ("Suspected Bot Reviews",     str(bot_n)),
        ("Severity - Critical",       str(severities_d.get("critical", 0))),
        ("Severity - High",           str(severities_d.get("high", 0))),
        ("Overall Severity",          overall_sev.upper()),
    ]
    pdf.set_font("Helvetica", "", 11)
    for label, value in rows:
        pdf.set_xy(25, pdf.get_y())
        pdf.set_text_color(160, 160, 160)
        pdf.cell(110, 8, safe(label))
        pdf.set_text_color(255, 255, 255)
        pdf.cell(0, 8, safe(value), ln=True)

    if batch_issue:
        pdf.set_xy(20, pdf.get_y() + 3)
        pdf.set_font("Helvetica", "I", 10)
        pdf.set_text_color(200, 150, 50)
        pdf.multi_cell(170, 6, safe(f"Note: {batch_issue}"))

    # ── PAGE 2: ASPECT TABLE ─────────────────────────────────────────────────
    if asp_agg:
        pdf.add_page()
        pdf.set_fill_color(15, 12, 41)
        pdf.rect(0, 0, 210, 297, "F")
        pdf.set_xy(20, 15)
        pdf.set_font("Helvetica", "B", 16)
        pdf.set_text_color(124, 77, 255)
        pdf.cell(0, 10, "Aspect-Based Sentiment Analysis", ln=True)
        pdf.set_draw_color(124, 77, 255)
        pdf.line(20, 28, 190, 28)

        pdf.set_xy(20, 34)
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(200, 200, 200)
        pdf.set_fill_color(30, 25, 60)
        for hdr, w in [("Aspect", 55), ("Positive", 35), ("Negative", 35), ("Neutral", 35), ("Dominant", 30)]:
            pdf.cell(w, 9, hdr, border=1, fill=True)
        pdf.ln()

        pdf.set_font("Helvetica", "", 10)
        for asp, d in sorted(asp_agg.items()):
            pos = d.get("positive", 0)
            neg = d.get("negative", 0)
            neu = d.get("neutral",  0)
            dom = max([(pos, "Positive"), (neg, "Negative"), (neu, "Neutral")], key=lambda x: x[0])[1]
            pdf.set_fill_color(20, 18, 48)
            pdf.set_text_color(220, 220, 220)
            for val, w in [(safe(asp.title()), 55), (str(pos), 35), (str(neg), 35), (str(neu), 35), (dom, 30)]:
                pdf.cell(w, 8, val, border=1, fill=True)
            pdf.ln()

    # ── PAGE 3+: INDIVIDUAL REVIEWS ──────────────────────────────────────────
    SEV_COLORS  = {"low": (0,230,118), "medium": (255,214,0), "high": (255,109,0), "critical": (255,23,68)}
    SENT_COLORS = {"positive": (0,230,118), "negative": (255,23,68), "neutral": (255,214,0)}

    pdf.add_page()
    pdf.set_fill_color(15, 12, 41)
    pdf.rect(0, 0, 210, 297, "F")
    pdf.set_xy(20, 15)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(124, 77, 255)
    pdf.cell(0, 10, "Individual Review Analysis", ln=True)
    pdf.set_draw_color(124, 77, 255)
    pdf.line(20, 28, 190, 28)
    pdf.set_xy(20, 34)

    for i, rev in enumerate(reviews, 1):
        name    = safe(rev.get("reviewer_name") or "Anonymous")
        text    = safe(rev.get("translated_text") or rev.get("text") or "")
        sent    = rev.get("sentiment", "neutral")
        sev     = rev.get("severity_level", "low")
        rating  = rev.get("rating")
        irony   = rev.get("irony_flag", False)
        bot     = rev.get("bot_flag",   False)
        lang    = rev.get("language",   "en")
        aspects_rev = rev.get("aspects") or {}

        if pdf.get_y() > 258:
            pdf.add_page()
            pdf.set_fill_color(15, 12, 41)
            pdf.rect(0, 0, 210, 297, "F")
            pdf.set_xy(20, 15)

        sev_rgb = SEV_COLORS.get(sev, (100, 100, 100))
        pdf.set_fill_color(*sev_rgb)
        y0 = pdf.get_y()
        pdf.rect(20, y0, 2, 26, "F")

        pdf.set_xy(25, y0 + 1)
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(200, 200, 200)
        r_str = f"  ({int(rating or 0)}/5)" if rating else ""
        pdf.cell(0, 6, safe(f"#{i}  {name}{r_str}"), ln=True)

        pdf.set_xy(25, pdf.get_y())
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(180, 180, 180)
        excerpt = text[:300] + ("..." if len(text) > 300 else "")
        pdf.multi_cell(165, 5, excerpt)

        pdf.set_xy(25, pdf.get_y() + 1)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*SENT_COLORS.get(sent, (255, 255, 255)))
        pdf.cell(40, 5, f"Sentiment: {sent.upper()}")
        pdf.set_text_color(*sev_rgb)
        pdf.cell(40, 5, f"Severity: {sev.upper()}")
        if irony:
            pdf.set_text_color(255, 214, 0)
            pdf.cell(20, 5, "IRONY")
        if bot:
            pdf.set_text_color(255, 109, 0)
            pdf.cell(20, 5, "BOT?")
        if lang != "en":
            pdf.set_text_color(100, 180, 255)
            pdf.cell(25, 5, f"[{lang.upper()}]")

        if aspects_rev:
            pdf.set_xy(25, pdf.get_y() + 5)
            pdf.set_font("Helvetica", "", 8)
            pdf.set_text_color(130, 130, 160)
            asp_str = "  ".join(f"{a}: {s}" for a, s in list(aspects_rev.items())[:5])
            pdf.cell(0, 5, safe(f"Aspects: {asp_str}"), ln=True)
        else:
            pdf.ln(5)

        pdf.set_draw_color(40, 40, 70)
        pdf.set_line_width(0.3)
        pdf.line(20, pdf.get_y() + 1, 190, pdf.get_y() + 1)
        pdf.ln(4)

    return bytes(pdf.output())


# ── Download UI ───────────────────────────────────────────────────────────────
st.markdown("### 📄 Generate & Download PDF Report")

info_col, btn_col = st.columns([3, 1])
with info_col:
    st.info(
        f"📋 **{len(reviews)}** reviews analysed for **{last_query or 'Unknown Place'}**  \n"
        "Report includes: Executive Summary · Aspect Breakdown · Per-Review Details"
    )

with btn_col:
    if st.button("📄 Generate PDF", key="rpt_generate"):
        with st.spinner("Building PDF report…"):
            try:
                pdf_bytes = build_pdf()
                fname = f"review_report_{(last_query or 'report').replace(' ','_')[:30]}.pdf"
                st.download_button(
                    label    = "⬇️ Download PDF",
                    data     = pdf_bytes,
                    file_name= fname,
                    mime     = "application/pdf",
                    key      = "rpt_download",
                )
                st.success("✅ PDF ready! Click Download PDF above.")
            except Exception as e:
                st.error(f"❌ PDF generation failed: {e}")

st.markdown("---")

# ── Preview table ─────────────────────────────────────────────────────────────
if reviews:
    import pandas as pd
    st.markdown("### 🗂️ Review Data Preview")
    df = pd.DataFrame([{
        "Reviewer":   r.get("reviewer_name", "Anonymous"),
        "Rating":     r.get("rating", "N/A"),
        "Sentiment":  r.get("sentiment", ""),
        "Severity":   r.get("severity_level", ""),
        "Irony":      "✓" if r.get("irony_flag") else "",
        "Bot":        "✓" if r.get("bot_flag")   else "",
        "Language":   r.get("language", "en").upper(),
        "Review":     (r.get("translated_text") or r.get("text") or "")[:120],
    } for r in reviews])

    st.dataframe(df, use_container_width=True, height=400)

    # Also offer CSV download
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label    = "⬇️ Download as CSV",
        data     = csv,
        file_name= f"reviews_{(last_query or 'data').replace(' ','_')[:25]}.csv",
        mime     = "text/csv",
        key      = "csv_download",
    )

st.markdown(
    '<hr><p style="text-align:center;color:#555;font-size:12px">'
    "AI Review Intelligence Report Dashboard</p>",
    unsafe_allow_html=True,
)
