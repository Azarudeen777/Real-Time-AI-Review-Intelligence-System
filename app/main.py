"""
main.py — FastAPI Backend Entry Point

Endpoints:
  POST /analyze   — scrape + NLP + DB + alert pipeline
  GET  /status    — real-time job status polling
  GET  /results   — paginated stored results
  GET  /stats     — aggregated counts for dashboard charts
  GET  /aspects   — per-aspect sentiment breakdown
  GET  /health    — liveness probe

Models are loaded once at startup; scraping runs in a thread pool.
"""
import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import List, Optional, Dict

# ── In-memory job status store ─────────────────────────────────────────────
# Maps job_id -> {stage, progress, message, done, error}
_jobs: Dict[str, dict] = {}

from fastapi import FastAPI, Depends, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, validator
from sqlalchemy.orm import Session
from dotenv import load_dotenv

from app.db import (
    init_db, get_db, save_review, save_analysis,
    get_recent_results, get_stats, get_aspect_stats,
    clear_all_data, clear_place_data,
)
from app.models import ModelPipeline
from app.scraper import scrape_sync, ScraperError
from app.alerts import send_critical_alert
from app.utils import setup_logging, detect_bot, compute_batch_severity, compute_single_severity

load_dotenv()
setup_logging()
logger = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Real-Time AI Review Analysis API",
    version="1.0.0",
    description="Scrape → NLP → DB → Alert pipeline for Google Maps reviews.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # Streamlit runs on a different port
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared thread-pool for blocking scraper calls
_executor = ThreadPoolExecutor(max_workers=2)


# ── Startup ───────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup():
    # ── Database init (non-fatal) ─────────────────────────────────────────────
    try:
        init_db()
        # Clear all stale data on every restart so the dashboard starts fresh
        clear_all_data()
    except Exception as db_err:
        logger.error(
            f"Database connection failed: {db_err}\n"
            "   -> Check MYSQL_USER / MYSQL_PASSWORD / MYSQL_HOST in your .env file."
        )

    # Pre-load models in background so first request isn't slow
    import asyncio
    loop = asyncio.get_event_loop()
    loop.run_in_executor(_executor, ModelPipeline.get)
    logger.info("FastAPI started -- models loading in background.")


# ── Request / Response Schemas ────────────────────────────────────────────────
class AnalyzeRequest(BaseModel):
    query:       str
    max_reviews: int  = 30    # default 30; max 500
    headless:    bool = True

    @validator("max_reviews")
    def clamp_max_reviews(cls, v):
        return max(1, min(v, 500))   # clamp to [1, 500]


class ReviewResult(BaseModel):
    text:             str
    rating:           Optional[float]
    reviewer_name:    Optional[str]
    sentiment:        str
    sentiment_score:  float
    aspects:          dict
    irony_flag:       bool
    language:         str
    translated_text:  str
    bot_flag:         bool
    severity_level:   str
    issue_description: str


class AnalyzeResponse(BaseModel):
    query:            str
    total_scraped:    int
    overall_severity: str
    batch_issue:      str
    results:          List[ReviewResult]


# ── Helper: strip business owner replies from scraped review text ──────────
import re as _re
_OWNER_REPLY_RE = _re.compile(
    r"(?:^|\n)Dear\s+\w[\w\s]{0,50},?\s*\n"
    r"(?:Thank you|Thanks|We appreciate|We.re glad|Greetings)[\s\S]*$",
    _re.IGNORECASE | _re.MULTILINE,
)


def _strip_owner_reply(text: str) -> str:
    """
    Google Maps review cards often include the business owner's reply
    concatenated after the actual customer review. This strips the reply
    so NLP only analyses the real customer sentiment.
    """
    # Pattern: "Dear <Name>, \n Thank you for..." at the end
    cleaned = _OWNER_REPLY_RE.sub("", text).strip()
    # If stripping removed everything, use original
    return cleaned if len(cleaned) > 10 else text.strip()


# ── Helper: run pipeline on one review ───────────────────────────────────────
def _process_review(
    raw: dict,
    query: str,
    all_texts: List[str],
    pipeline: ModelPipeline,
    db: Session,
) -> Optional[dict]:
    """Save raw review to DB, run NLP, save analysis, return dict."""
    text = (raw.get("text") or "").strip()
    if not text:
        return None

    # Strip the business owner's reply so NLP analyses only the customer review
    customer_text = _strip_owner_reply(text)

    # ── STEP 4: Log real model input so data flow is auditable ────────────────
    logger.debug(f"MODEL INPUT: {customer_text[:200]}")

    rating   = raw.get("rating")
    name     = raw.get("reviewer_name")
    ts_str   = raw.get("timestamp")
    ts       = None
    if ts_str:
        try:
            ts = datetime.strptime(ts_str, "%Y-%m-%dT%H:%M:%S")
        except Exception:
            pass

    # ── Save raw review ───────────────────────────────────────────────────────
    rev_row = save_review(db, customer_text, rating, name, "google_maps", query, ts)

    # ── NLP (analyse the cleaned customer text, not the owner reply) ──────────
    nlp = pipeline.analyze(customer_text)

    # ── Bot detection ─────────────────────────────────────────────────────────
    is_bot, bot_reason = detect_bot(customer_text, rating or 0, nlp["sentiment"], all_texts)

    # ── Per-review severity ───────────────────────────────────────────────────
    sev, sev_desc = compute_single_severity(
        nlp["sentiment"], nlp["irony"], nlp["aspects"], customer_text
    )

    # ── Save analysis ─────────────────────────────────────────────────────────
    save_analysis(
        db,
        review_id=rev_row.id,
        sentiment=nlp["sentiment"],
        sentiment_score=nlp["sentiment_score"],
        aspects=nlp["aspects"],
        irony_flag=nlp["irony"],
        language=nlp["language"],
        translated_text=nlp["translated_text"],
        bot_flag=is_bot,
        severity_level=sev,
        issue_description=sev_desc,
    )

    return {
        "text":             customer_text,
        "rating":           rating,
        "reviewer_name":    name,
        "sentiment":        nlp["sentiment"],
        "sentiment_score":  nlp["sentiment_score"],
        "aspects":          nlp["aspects"],
        "irony_flag":       nlp["irony"],
        "language":         nlp["language"],
        "translated_text":  nlp["translated_text"],
        "bot_flag":         is_bot,
        "severity_level":   sev,
        "issue_description": sev_desc,
    }


# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/status")
def get_status(job_id: str):
    """Poll real-time progress for an /analyze job."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _run_full_pipeline(job_id: str, req_query: str, req_max: int, req_headless: bool):
    """
    Full pipeline executed in a background thread so /analyze/start
    can return the job_id immediately.
    """
    from app.db import get_db as _get_db
    db = next(_get_db())
    try:
        _jobs[job_id]["message"]  = f"Opening Google Maps for '{req_query}'..."
        _jobs[job_id]["progress"] = 5

        # ── Clear old results for this place so dashboard shows only fresh data ─
        try:
            clear_place_data(db, req_query)
        except Exception:
            pass

        # ── Real scrape — raises ScraperError if 0 reviews found ─────────────
        try:
            raw_reviews = scrape_sync(req_query, req_max, req_headless)
        except ScraperError as se:
            logger.error(f"Scraper returned no real reviews: {se}")
            _jobs[job_id]["done"]    = True
            _jobs[job_id]["error"]   = str(se)
            _jobs[job_id]["message"] = (
                f"No real data available for '{req_query}'. "
                "Try a more specific place name (city + place, e.g. 'Taj Hotel Mumbai')."
            )
            return

        scraped_count = len(raw_reviews)

        # ── STEP 1 & 4: Log raw reviews BEFORE model processing ───────────────
        logger.info(f"RAW SCRAPE — {scraped_count} real reviews for '{req_query}'")
        for idx, r in enumerate(raw_reviews[:3]):   # log first 3 as sample
            logger.info(f"  SAMPLE[{idx}]: {(r.get('text',''))[:120]}")

        _jobs[job_id]["stage"]    = "nlp"
        _jobs[job_id]["progress"] = 40
        _jobs[job_id]["message"]  = f"✅ Scraped {scraped_count} real reviews — running NLP…"

        pipeline  = ModelPipeline.get()
        all_texts = [r.get("text", "") for r in raw_reviews]
        processed = []

        for idx, raw in enumerate(raw_reviews):
            result = _process_review(raw, req_query, all_texts, pipeline, db)
            if result:
                processed.append(result)
            pct = 40 + int((idx + 1) / max(len(raw_reviews), 1) * 50)
            _jobs[job_id]["progress"] = pct
            _jobs[job_id]["message"]  = f"🤖 Analysing review {idx + 1}/{len(raw_reviews)}…"

        _jobs[job_id]["stage"]    = "severity"
        _jobs[job_id]["progress"] = 92
        _jobs[job_id]["message"]  = "📊 Computing batch severity…"

        batch_sev, batch_issue = compute_batch_severity(processed)

        if batch_sev == "critical":
            send_critical_alert(req_query, batch_issue, processed)

        _jobs[job_id]["stage"]    = "done"
        _jobs[job_id]["progress"] = 100
        _jobs[job_id]["message"]  = f"✅ Done! {len(processed)} real reviews analysed."
        _jobs[job_id]["done"]     = True
        _jobs[job_id]["result"]   = {
            "query":            req_query,
            "total_scraped":    len(processed),
            "overall_severity": batch_sev,
            "batch_issue":      batch_issue,
            "results":          processed,
        }
    except Exception as exc:
        logger.error(f"Pipeline error: {exc}", exc_info=True)
        _jobs[job_id]["done"]  = True
        _jobs[job_id]["error"] = str(exc)
        _jobs[job_id]["message"] = f"❌ Pipeline failed: {exc}"
    finally:
        db.close()


@app.post("/analyze/start")
async def analyze_start(req: AnalyzeRequest):
    """
    Immediately returns a job_id. The full scrape+NLP pipeline runs
    in a background thread. Poll GET /status?job_id=<id> for progress.
    """
    import asyncio
    loop = asyncio.get_event_loop()

    job_id = str(uuid.uuid4())
    _jobs[job_id] = {
        "job_id":   job_id,
        "query":    req.query,
        "stage":    "scraping",
        "progress": 0,
        "message":  f"🕷️ Queued — launching browser for '{req.query}'…",
        "done":     False,
        "error":    None,
        "result":   None,
    }

    loop.run_in_executor(
        _executor,
        _run_full_pipeline,
        job_id, req.query, req.max_reviews, req.headless,
    )

    return {"job_id": job_id, "status": "started"}


# NOTE: The old blocking POST /analyze endpoint has been removed.
# The frontend uses POST /analyze/start (async job-based) + GET /status polling.
# Keeping a duplicate blocking endpoint caused race conditions and stale data
# when both were called concurrently. Use /analyze/start for all new requests.


@app.get("/results")
def results(
    place_query: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """Return recent stored results, optionally filtered by place."""
    return get_recent_results(db, limit=limit, place_query=place_query)


@app.get("/stats")
def stats(
    place_query: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Aggregated counts for dashboard charts."""
    return get_stats(db, place_query=place_query)


@app.get("/aspects")
def aspects(
    place_query: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Per-aspect sentiment breakdown."""
    return get_aspect_stats(db, place_query=place_query)


@app.get("/health")
def health():
    from app.models import ModelPipeline
    ready = ModelPipeline._instance is not None
    return {
        "status":       "ok",
        "models_ready": ready,
        "timestamp":    datetime.utcnow().isoformat(),
    }


@app.post("/clear")
def clear_data():
    """Wipe all reviews and analysis results from the database."""
    clear_all_data()
    _jobs.clear()
    return {"status": "cleared"}


@app.delete("/clear/{place_query}")
def clear_place(place_query: str, db: Session = Depends(get_db)):
    """Clear all stored data for a specific place query."""
    clear_place_data(db, place_query)
    return {"status": "cleared", "place_query": place_query}


# ── Chrome Extension: Direct Review Analysis (no scraping) ─────────────────
class ExtensionReview(BaseModel):
    text:          str
    rating:        Optional[float] = None
    reviewer_name: Optional[str]   = None
    timestamp:     Optional[str]   = None


class ExtensionRequest(BaseModel):
    query:    str
    reviews:  List[ExtensionReview]
    clear_db: Optional[bool] = True


def _process_review_no_db(
    raw: dict,
    all_texts: List[str],
    pipeline: ModelPipeline,
) -> Optional[dict]:
    """Run NLP on a single review WITHOUT database access (for extension)."""
    text = (raw.get("text") or "").strip()
    if not text:
        return None

    customer_text = _strip_owner_reply(text)

    # ── Log real model input (extension path) ─────────────────────────────────
    logger.debug(f"MODEL INPUT (extension): {customer_text[:200]}")

    rating = raw.get("rating")
    name   = raw.get("reviewer_name")

    nlp = pipeline.analyze(customer_text)
    is_bot, _ = detect_bot(customer_text, rating or 0, nlp["sentiment"], all_texts)
    sev, sev_desc = compute_single_severity(
        nlp["sentiment"], nlp["irony"], nlp["aspects"], customer_text
    )

    return {
        "text":             customer_text,
        "rating":           rating,
        "reviewer_name":    name,
        "sentiment":        nlp["sentiment"],
        "sentiment_score":  nlp["sentiment_score"],
        "aspects":          nlp["aspects"],
        "irony_flag":       nlp["irony"],
        "language":         nlp["language"],
        "translated_text":  nlp["translated_text"],
        "bot_flag":         is_bot,
        "severity_level":   sev,
        "issue_description": sev_desc,
    }


@app.post("/analyze/extension")
async def analyze_extension(req: ExtensionRequest):
    """
    Analyse pre-extracted reviews from the Chrome extension.

    The extension runs in the user's authenticated browser, so it gets
    REAL reviews from Google Maps with zero bot-detection issues.
    This endpoint skips scraping entirely — just runs NLP on the reviews.
    """
    import asyncio
    loop = asyncio.get_event_loop()

    if not req.reviews:
        raise HTTPException(status_code=400, detail="No reviews provided.")

    logger.info(
        f"🧩 Extension: analysing {len(req.reviews)} reviews for '{req.query}'"
    )

    # Wait for models to be ready
    pipeline = await loop.run_in_executor(_executor, ModelPipeline.get)

    raw_list = [r.dict() for r in req.reviews]
    all_texts = [r.text for r in req.reviews]

    processed = []
    for raw in raw_list:
        result = _process_review_no_db(raw, all_texts, pipeline)
        if result:
            processed.append(result)

    batch_sev, batch_issue = compute_batch_severity(processed)

    # Also try to save to DB (non-fatal)
    try:
        db = next(get_db())
        if req.clear_db:
            try:
                clear_place_data(db, req.query)
            except Exception:
                pass
        for raw, nlp_result in zip(raw_list, processed):
            try:
                rev_row = save_review(
                    db,
                    nlp_result["text"],
                    nlp_result.get("rating"),
                    nlp_result.get("reviewer_name"),
                    "chrome_extension",
                    req.query,
                    None,
                )
                save_analysis(
                    db,
                    review_id=rev_row.id,
                    sentiment=nlp_result["sentiment"],
                    sentiment_score=nlp_result["sentiment_score"],
                    aspects=nlp_result["aspects"],
                    irony_flag=nlp_result["irony_flag"],
                    language=nlp_result["language"],
                    translated_text=nlp_result["translated_text"],
                    bot_flag=nlp_result["bot_flag"],
                    severity_level=nlp_result["severity_level"],
                    issue_description=nlp_result["issue_description"],
                )
            except Exception:
                pass
        db.commit()
        db.close()
    except Exception as db_err:
        logger.warning(f"Extension DB save failed (non-fatal): {db_err}")

    logger.info(
        f"✅ Extension analysis done: {len(processed)} reviews, "
        f"severity={batch_sev}"
    )

    return {
        "query":            req.query,
        "total_scraped":    len(processed),
        "overall_severity": batch_sev,
        "batch_issue":      batch_issue,
        "results":          processed,
    }
