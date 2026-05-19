<div align="center">

# Real-Time AI Review Intelligence System

### AI-Powered Customer Review Analytics & Business Intelligence Platform

An enterprise-grade intelligent review analysis system designed to collect, process, analyze, and visualize customer feedback from Google Maps using Artificial Intelligence, Natural Language Processing, Machine Learning, and Real-Time Analytics.

<br>

![Python](https://img.shields.io/badge/Python-3.10-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-green)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-red)
![MySQL](https://img.shields.io/badge/MySQL-Database-orange)
![Transformers](https://img.shields.io/badge/HuggingFace-NLP-yellow)

</div>

---

# Overview

The **Real-Time AI Review Intelligence System** is a production-style AI analytics platform developed to automate customer feedback monitoring and business reputation analysis.

The system extracts reviews directly from Google Maps using scraping strategies and Chrome Extension integration. It then processes reviews through multiple NLP and AI models to perform sentiment analysis, sarcasm detection, fake review identification, multilingual translation, and aspect-based sentiment analysis.

The platform provides businesses with actionable insights through interactive dashboards, real-time analytics, automated alerts, and downloadable reports.

---

# Problem Statement

Businesses receive thousands of customer reviews daily across platforms like Google Maps. Manually analyzing these reviews is time-consuming and inefficient.

This project solves that problem by:

- Automating review collection
- Detecting negative trends instantly
- Identifying fake or spam reviews
- Understanding customer sentiment
- Highlighting critical issues in real time
- Providing business intelligence dashboards

---

# Key Features

## Review Collection System
- Real-time Google Maps review scraping
- Multi-strategy scraping engine
- Chrome Extension-based authenticated extraction
- Dynamic review scrolling and expansion
- Automated review parsing and filtering

## AI & NLP Intelligence
- Multilingual sentiment analysis
- Automatic language detection
- Review translation to English
- Sarcasm and irony detection
- Aspect-Based Sentiment Analysis (ABSA)
- Fake and bot review detection

## Business Intelligence
- Real-time analytics dashboard
- Severity-level classification
- Interactive visualizations
- Review filtering and search
- KPI tracking and summaries
- Trend analysis

## Reporting & Alerts
- Automated PDF report generation
- CSV export support
- Critical issue email alerts
- Severity-based escalation engine

---

# System Architecture

```text
Google Maps / Chrome Extension
                │
                ▼
        Review Extraction Layer
        - Playwright Scraper
        - Chrome Extension
                │
                ▼
            FastAPI Backend
                │
                ▼
        AI & NLP Processing Layer
        - Sentiment Analysis
        - Sarcasm Detection
        - Language Translation
        - Aspect Analysis
        - Bot Detection
                │
                ▼
            MySQL Database
                │
                ▼
        Streamlit Dashboard UI
                │
                ▼
      Reports & Email Alerts
```

---

# AI Models Used

## Sentiment Analysis Model
**Model:** `nlptown/bert-base-multilingual-uncased-sentiment`

Used for multilingual review sentiment classification.

### Sentiment Mapping
- 1–2 Stars → Negative
- 3 Stars → Neutral
- 4–5 Stars → Positive

---

## Sarcasm Detection Model
**Model:** `cardiffnlp/twitter-roberta-base-irony`

Detects irony and sarcasm inside customer reviews to improve sentiment accuracy.

---

## Language Detection
**Library:** `langdetect`

Automatically detects the original language of reviews before processing.

---

## Translation Engine
**Library:** `deep-translator`

Converts non-English reviews into English for standardized AI analysis.

---

# Aspect-Based Sentiment Analysis (ABSA)

The system analyzes review sentiment across multiple business aspects:

- Food
- Service
- Price
- Ambiance
- Cleanliness
- Location
- Wait Time

This helps businesses identify exactly which area needs improvement.

---

# Fake Review & Bot Detection

The project includes intelligent heuristics for detecting suspicious reviews.

### Detection Logic
- Extremely short reviews
- Repetitive text patterns
- Duplicate review similarity checks
- Contradictory rating vs sentiment analysis

---

# Severity Classification System

The platform categorizes reviews into severity levels.

| Severity | Condition |
|---|---|
| Critical | Health/safety complaints or high negative trends |
| High | Large number of negative reviews |
| Medium | Moderate negative feedback |
| Low | Normal feedback conditions |

Critical issues automatically trigger email alerts.

---

# Dashboard Features

## Analytics Dashboard
- Sentiment distribution charts
- Aspect-level analytics
- Review trend visualization
- Positive vs negative ratio
- Bot review indicators
- Irony detection indicators

## Search & Filtering
- Review keyword filtering
- Severity-based filtering
- Location-specific analytics

---

# API Endpoints

| Endpoint | Description |
|---|---|
| `/analyze/start` | Start review scraping & analysis |
| `/analyze/extension` | Analyze reviews from Chrome Extension |
| `/status` | Check job progress |
| `/results` | Fetch processed review results |
| `/stats` | Retrieve dashboard statistics |
| `/aspects` | Get aspect sentiment analytics |

---

# Installation & Setup

## Clone Repository

```bash
git clone https://github.com/your-username/ai-review-intelligence-system.git
```

## Navigate to Project Directory

```bash
cd ai-review-intelligence-system
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

## Install Playwright Browser

```bash
playwright install chromium
```

## Setup MySQL Database

```bash
mysql -u root -p < schema.sql
```

## Run FastAPI Backend

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Run Streamlit Dashboard

```bash
streamlit run frontend/streamlit_app.py --server.port 8501
```

---

# Workflow

1. User enters Google Maps location
2. Reviews are scraped using Playwright or Chrome Extension
3. Reviews are cleaned and preprocessed
4. Language detection and translation are performed
5. Sentiment and sarcasm analysis are applied
6. Aspect-based sentiment analysis is generated
7. Bot detection heuristics are executed
8. Results are stored in MySQL database
9. Dashboard visualizations are updated
10. Critical alerts and reports are generated

---

# Project Highlights

- Enterprise-style AI pipeline
- Production-oriented architecture
- Real-time analytics system
- Multilingual NLP support
- Automated intelligence reporting
- Interactive business dashboards
- Advanced review monitoring system

---

# Future Enhancements

- Multi-platform review integration
- Real-time streaming analytics
- Recommendation engine
- Voice review processing
- Docker & Kubernetes deployment
- Cloud-native microservices architecture
- User authentication & role management

---

# Conclusion

The Real-Time AI Review Intelligence System combines Artificial Intelligence, Natural Language Processing, Web Scraping, Backend Engineering, Automation, and Data Visualization into a complete intelligent business analytics platform.

The system enables organizations to monitor customer feedback efficiently, detect critical issues instantly, and make data-driven decisions using real-time AI-powered insights.

---

<div align="center">

### Intelligent Review Monitoring • AI Analytics • Business Insights

</div>
