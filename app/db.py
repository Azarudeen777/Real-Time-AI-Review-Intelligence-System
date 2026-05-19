"""
db.py — Database Layer
MySQL connection, ORM models, and all CRUD helpers via SQLAlchemy.
"""
import os
import logging
from datetime import datetime
from typing import Optional, List, Dict

from sqlalchemy import (
    create_engine, Column, Integer, String, Float,
    Boolean, DateTime, Text, JSON, Enum, desc
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

# ── Connection URL ────────────────────────────────────────────────────────────
DATABASE_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER','root')}:"
    f"{os.getenv('MYSQL_PASSWORD','password')}@"
    f"{os.getenv('MYSQL_HOST','localhost')}:"
    f"{os.getenv('MYSQL_PORT','3306')}/"
    f"{os.getenv('MYSQL_DB','review_analysis')}?charset=utf8mb4"
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,   # health-check before reuse
    pool_recycle=3600,    # recycle connections every hour
    echo=False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ── ORM Models ────────────────────────────────────────────────────────────────
class Review(Base):
    """Raw scraped review."""
    __tablename__ = "reviews"

    id               = Column(Integer, primary_key=True, index=True)
    text             = Column(Text, nullable=False)
    rating           = Column(Float)
    reviewer_name    = Column(String(255))
    source           = Column(String(50), default="google_maps")
    place_query      = Column(String(500))
    review_timestamp = Column(DateTime)
    created_at       = Column(DateTime, default=datetime.utcnow)


class AnalysisResult(Base):
    """AI-processed result linked to a Review."""
    __tablename__ = "analysis_results"

    id                = Column(Integer, primary_key=True, index=True)
    review_id         = Column(Integer, nullable=False, index=True)
    sentiment         = Column(String(20))          # positive / negative / neutral
    sentiment_score   = Column(Float)               # model confidence 0-1
    aspects           = Column(JSON)                # {"food": "positive", ...}
    irony_flag        = Column(Boolean, default=False)
    language          = Column(String(10))          # ISO 639-1
    translated_text   = Column(Text)
    bot_flag          = Column(Boolean, default=False)
    severity_level    = Column(
        Enum("low", "medium", "high", "critical"), default="low"
    )
    issue_description = Column(Text)
    created_at        = Column(DateTime, default=datetime.utcnow)


# ── Lifecycle ─────────────────────────────────────────────────────────────────
def init_db():
    """Create all tables if not present. Called at FastAPI startup."""
    Base.metadata.create_all(bind=engine)
    logger.info("✅ Database tables ready.")


def get_db():
    """FastAPI dependency: yields a scoped session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Write helpers ─────────────────────────────────────────────────────────────
def save_review(
    db: Session, text: str, rating: Optional[float],
    reviewer_name: Optional[str], source: str,
    place_query: str, timestamp: Optional[datetime] = None,
) -> Review:
    row = Review(
        text=text, rating=rating, reviewer_name=reviewer_name,
        source=source, place_query=place_query, review_timestamp=timestamp,
    )
    db.add(row); db.commit(); db.refresh(row)
    return row


def save_analysis(
    db: Session, review_id: int, sentiment: str, sentiment_score: float,
    aspects: Dict, irony_flag: bool, language: str, translated_text: str,
    bot_flag: bool, severity_level: str, issue_description: str,
) -> AnalysisResult:
    row = AnalysisResult(
        review_id=review_id, sentiment=sentiment,
        sentiment_score=sentiment_score, aspects=aspects,
        irony_flag=irony_flag, language=language,
        translated_text=translated_text, bot_flag=bot_flag,
        severity_level=severity_level, issue_description=issue_description,
    )
    db.add(row); db.commit(); db.refresh(row)
    return row


# ── Read helpers ──────────────────────────────────────────────────────────────
def get_recent_results(
    db: Session, limit: int = 50, place_query: Optional[str] = None
) -> List[Dict]:
    """Return merged review + analysis rows, newest first."""
    q = db.query(Review, AnalysisResult).join(
        AnalysisResult, Review.id == AnalysisResult.review_id
    )
    if place_query:
        # Case-insensitive match supporting substring matching
        clean_query = place_query.split(",")[0].strip()
        q = q.filter(
            (Review.place_query.ilike(f"%{clean_query}%")) |
            (Review.place_query.ilike(f"%{place_query}%"))
        )
    rows = q.order_by(desc(AnalysisResult.created_at)).limit(limit).all()
    return [
        {
            "id": r.id, "text": r.text, "rating": r.rating,
            "reviewer_name": r.reviewer_name, "place_query": r.place_query,
            "sentiment": a.sentiment, "sentiment_score": a.sentiment_score,
            "aspects": a.aspects, "irony_flag": a.irony_flag,
            "language": a.language, "translated_text": a.translated_text,
            "bot_flag": a.bot_flag, "severity_level": a.severity_level,
            "issue_description": a.issue_description,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for r, a in rows
    ]


def get_stats(db: Session, place_query: Optional[str] = None) -> Dict:
    """Aggregated counts for sentiment, severity, irony, and bots."""
    q = db.query(AnalysisResult)
    if place_query:
        clean_query = place_query.split(",")[0].strip()
        q = (q.join(Review, Review.id == AnalysisResult.review_id)
               .filter(
                   (Review.place_query.ilike(f"%{clean_query}%")) |
                   (Review.place_query.ilike(f"%{place_query}%"))
               ))

    sentiments = {s: q.filter(AnalysisResult.sentiment == s).count()
                  for s in ["positive", "negative", "neutral"]}
    severities = {lv: q.filter(AnalysisResult.severity_level == lv).count()
                  for lv in ["low", "medium", "high", "critical"]}
    return {
        "total": q.count(),
        "sentiments": sentiments,
        "severities": severities,
        "irony_count": q.filter(AnalysisResult.irony_flag.is_(True)).count(),
        "bot_count":   q.filter(AnalysisResult.bot_flag.is_(True)).count(),
    }


def get_aspect_stats(db: Session, place_query: Optional[str] = None) -> Dict:
    """Aggregate per-aspect sentiment counts for bar charts."""
    q = db.query(AnalysisResult)
    if place_query:
        clean_query = place_query.split(",")[0].strip()
        q = (q.join(Review, Review.id == AnalysisResult.review_id)
               .filter(
                   (Review.place_query.ilike(f"%{clean_query}%")) |
                   (Review.place_query.ilike(f"%{place_query}%"))
               ))

    aspect_totals: Dict[str, Dict] = {}
    for row in q.all():
        if not row.aspects:
            continue
        for aspect, sentiment in row.aspects.items():
            bucket = aspect_totals.setdefault(aspect, {"positive": 0, "negative": 0, "neutral": 0})
            if sentiment in bucket:
                bucket[sentiment] += 1
    return aspect_totals


# ── Clear helpers ─────────────────────────────────────────────────────────────
def clear_all_data():
    """Delete all reviews and analysis results from the database."""
    db = SessionLocal()
    try:
        db.query(AnalysisResult).delete()
        db.query(Review).delete()
        db.commit()
        logger.info("Cleared all data from database.")
    except Exception as exc:
        db.rollback()
        logger.error(f"Failed to clear data: {exc}")
    finally:
        db.close()


def clear_place_data(db: Session, place_query: str):
    """Delete all reviews and analysis results for a specific place query."""
    try:
        review_ids = [r.id for r in db.query(Review.id).filter(Review.place_query == place_query).all()]
        if review_ids:
            db.query(AnalysisResult).filter(AnalysisResult.review_id.in_(review_ids)).delete(synchronize_session=False)
            db.query(Review).filter(Review.id.in_(review_ids)).delete(synchronize_session=False)
            db.commit()
            logger.info(f"Cleared data for '{place_query}' ({len(review_ids)} reviews).")
    except Exception as exc:
        db.rollback()
        logger.error(f"Failed to clear place data: {exc}")

