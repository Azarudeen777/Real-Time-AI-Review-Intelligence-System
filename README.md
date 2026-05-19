# Real-Time AI Review Analysis System

A production-style pipeline that scrapes Google Maps reviews, processes them through a multi-model NLP stack, stores results in MySQL, detects critical issues, and displays live insights on a Streamlit dashboard.

---

## 🏗️ Architecture

```
User Input (Streamlit)
      │
      ▼
FastAPI  POST /analyze
      │
      ├──► Playwright (Google Maps scraper)
      │
      ├──► HuggingFace Models
      │         • Sentiment (RoBERTa)
      │         • Irony detection (RoBERTa)
      │         • Language detect (langdetect)
      │         • Translation (deep-translator)
      │         • ABSA (keyword + sentence sentiment)
      │
      ├──► MySQL (SQLAlchemy)
      │
      ├──► Severity Engine → critical → SMTP Email Alert
      │
      └──► JSON Response → Streamlit Dashboard (auto-refresh)
```

---

## ⚙️ Setup

### 1. Prerequisites

| Tool | Version |
|------|---------|
| Python | ≥ 3.10 |
| MySQL  | ≥ 8.0  |

### 2. Clone & Install

```powershell
cd d:\xypher_hackathon
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure Environment

```powershell
copy .env.example .env
# Edit .env with your MySQL credentials and Gmail App Password
```

**Gmail App Password** — follow these steps:
1. Go to https://myaccount.google.com/security
2. Enable **2-Step Verification**
3. Search "App passwords" → select **Mail** → **Windows Computer**
4. Copy the 16-character password into `.env` as `SMTP_PASSWORD`

### 4. Create Database

```powershell
mysql -u root -p < schema.sql
```

> Or using MySQL Workbench: open `schema.sql` and execute it.

### 5. Run the API (Terminal 1)

```powershell
# Option A — double-click
run_api.bat

# Option B — manually
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 6. Run the Dashboard (Terminal 2)

```powershell
# Option A — double-click
run_dashboard.bat

# Option B — manually
streamlit run frontend/streamlit_app.py --server.port 8501
```

Open http://localhost:8501 in your browser.

---

## 🚀 Usage

1. Enter a **place name** in the sidebar (e.g. `"Starbucks New York"`)
2. Adjust **Max Reviews** slider (5–60)
3. Click **🚀 Analyze Now**
4. Wait for scraping (~30–60 s for 20 reviews)
5. Dashboard auto-refreshes with live charts + review cards

---

## 🔌 API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/analyze` | Full pipeline trigger |
| `GET`  | `/results?place_query=…` | Paginated stored results |
| `GET`  | `/stats?place_query=…` | Aggregated counts |
| `GET`  | `/aspects?place_query=…` | Per-aspect sentiment |
| `GET`  | `/health` | Liveness probe |

### POST /analyze — Request Body

```json
{
  "query": "Starbucks New York",
  "max_reviews": 20,
  "headless": true
}
```

### POST /analyze — Response

```json
{
  "query": "Starbucks New York",
  "total_scraped": 18,
  "overall_severity": "high",
  "batch_issue": "62% of reviews are negative. 'service' repeatedly negative.",
  "results": [
    {
      "text": "Waited 30 minutes and the coffee was cold.",
      "rating": 2.0,
      "sentiment": "negative",
      "sentiment_score": 0.9712,
      "aspects": {"service": "negative", "food": "negative"},
      "irony_flag": false,
      "language": "en",
      "translated_text": "Waited 30 minutes and the coffee was cold.",
      "bot_flag": false,
      "severity_level": "high",
      "issue_description": "Multiple negative aspects: service, food."
    }
  ]
}
```

---

## 📁 Project Structure

```
d:\xypher_hackathon\
├── app/
│   ├── __init__.py
│   ├── main.py       ← FastAPI + pipeline orchestration
│   ├── models.py     ← HuggingFace NLP models (singleton)
│   ├── scraper.py    ← Playwright Google Maps scraper
│   ├── db.py         ← MySQL + SQLAlchemy ORM
│   ├── alerts.py     ← SMTP email alerts
│   └── utils.py      ← Severity detection + bot heuristics
├── frontend/
│   └── streamlit_app.py ← Live dashboard
├── schema.sql        ← MySQL DDL
├── requirements.txt
├── .env.example
├── run_api.bat
└── run_dashboard.bat
```

---

## 🧠 NLP Models Used

| Task | Model |
|------|-------|
| Sentiment | `cardiffnlp/twitter-roberta-base-sentiment-latest` |
| Irony | `cardiffnlp/twitter-roberta-base-irony` |
| Language Detection | `langdetect` library |
| Translation | `deep-translator` (GoogleTranslator) |
| ABSA | Keyword extraction + sentence-level sentiment |

> First run downloads ~1 GB of model weights. Subsequent runs use the local cache.

---

## 🚨 Severity Rules

| Level | Condition |
|-------|-----------|
| **Critical** | ≥60% negative + ≥2 ironic reviews |
| **High** | ≥60% negative OR same negative aspect repeated ≥3× |
| **Medium** | >40% negative |
| **Low** | Otherwise |

Critical severity automatically sends an HTML email alert.

---

## 🐛 Troubleshooting

| Issue | Fix |
|-------|-----|
| MySQL connection refused | Start MySQL service: `net start mysql` |
| `playwright install` fails | Run as Administrator |
| Google Maps scraper gets 0 results | Try with `headless=False` to see the browser; selectors may have changed |
| Email not sent | Check `SMTP_EMAIL`, `SMTP_PASSWORD` in `.env`; enable 2FA + App Password |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` again |
