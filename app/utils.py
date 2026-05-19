"""
utils.py — Severity Detection, Bot Heuristics, and Logging Setup

Fixed in this version:
  - Bot detection: removed over-broad generic phrases, added short-text check,
    fixed repetition regex, removed false-positive triggers on normal reviews
  - Severity: added 'critical' for severe keyword + high neg aspects even without irony
  - Irony-aware sentiment: helper to flip sentiment when irony detected
"""
import re
import logging
import logging.handlers
from typing import List, Dict, Tuple
from difflib import SequenceMatcher


# ── Logging ───────────────────────────────────────────────────────────────────
def setup_logging(level: str = "INFO") -> None:
    import sys
    fmt = "%(asctime)s [%(levelname)s] %(name)s - %(message)s"

    # Use UTF-8 for stdout so emoji in log messages don't crash on Windows cp1252
    stream = logging.StreamHandler(
        stream=open(sys.stdout.fileno(), mode="w", encoding="utf-8", buffering=1, closefd=False)
        if hasattr(sys.stdout, "fileno") else sys.stdout
    )
    stream.setFormatter(logging.Formatter(fmt))

    file_handler = logging.FileHandler("review_system.log", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter(fmt))

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        root.addHandler(stream)
        root.addHandler(file_handler)
    else:
        # Already configured (e.g. basicConfig called earlier) — just ensure utf-8 file handler
        root.addHandler(file_handler)


# ── Bot Detection Heuristics ──────────────────────────────────────────────────
# Only flag patterns that are EXCLUSIVELY found in fake/bot reviews.
# Generic praise like "highly recommend" is NOT a reliable bot signal.
_BOT_PATTERNS = [
    r"(.{15,})\1{2,}",         # repeated block of 15+ chars, 3+ times in a row
    r"^[\W\s]{0,5}$",           # only punctuation / whitespace (empty-ish review)
]
_BOT_RE = re.compile("|".join(_BOT_PATTERNS), re.IGNORECASE | re.DOTALL)

# Keywords that strongly indicate a specific serious complaint (critical severity)
_CRITICAL_KEYWORDS = re.compile(
    r"\b(insects?|cockroaches?|rats?|mice|mouse|rodents?|food.?poison|vomit"
    r"|sick after|hospitali?z?e?d?|health inspector|health authorit"
    r"|health department|harassment|assault|threat|illegal|arrested?"
    r"|moulds?|molds?|sewage)\b",
    re.IGNORECASE,
)

# Minimum word count for a review to be considered genuine
_MIN_WORDS_GENUINE = 4


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def detect_bot(
    text: str,
    rating: float,
    sentiment: str,
    all_texts: List[str],
) -> Tuple[bool, str]:
    """
    Returns (is_bot, reason).
    Heuristics (ordered by specificity — conservative to avoid false positives):
      1. Very short review (< 4 words) — uninformative
      2. Repeated text block (3+ repetitions of same phrase)
      3. Near-duplicate of another review in the batch (>= 0.90 similarity)
      4. 5-star rating paired with strongly negative model sentiment
    """
    words = text.split()

    # 1. Too short to be a genuine review
    if len(words) < _MIN_WORDS_GENUINE:
        return True, f"Review too short ({len(words)} words) to be genuine."

    # 2. Repeated text pattern
    if _BOT_RE.search(text):
        return True, "Repetitive text pattern detected."

    # 3. Near-duplicate against OTHER reviews in batch
    for other in all_texts:
        if other == text:
            continue
        if _similarity(text, other) >= 0.90:
            return True, "Near-duplicate review text detected."

    # 4. Contradictory: very high rating + strongly negative model label
    if rating and rating >= 4.5 and sentiment == "negative":
        return True, "Contradictory: 5-star rating with negative sentiment."

    return False, ""


# ── Severity Detection ────────────────────────────────────────────────────────
# Batch severity rules (applied to the ENTIRE batch for one query):
#
#   CRITICAL  -> critical keywords OR (negative >= 60% AND irony >= 2)
#   HIGH      -> negative >= 60%  OR  same negative aspect repeated >= 3 times
#   MEDIUM    -> negative > 40%
#   LOW       -> otherwise

def compute_batch_severity(analyses: List[Dict]) -> Tuple[str, str]:
    """
    Given a list of per-review analysis dicts, determine overall severity.
    Returns (severity_level, issue_description).
    """
    if not analyses:
        return "low", "No reviews to evaluate."

    total = len(analyses)
    neg_count   = sum(1 for a in analyses if a.get("sentiment") == "negative")
    irony_count = sum(1 for a in analyses if a.get("irony_flag"))

    neg_ratio = neg_count / total

    # Aggregate negative aspect mentions
    aspect_neg: Dict[str, int] = {}
    for a in analyses:
        for aspect, sentiment in (a.get("aspects") or {}).items():
            if sentiment == "negative":
                aspect_neg[aspect] = aspect_neg.get(aspect, 0) + 1

    dominant_aspect = max(aspect_neg, key=aspect_neg.get) if aspect_neg else None
    dominant_count  = aspect_neg.get(dominant_aspect, 0) if dominant_aspect else 0

    # Check for critical keyword mentions across all reviews
    all_texts = " ".join(a.get("text", "") for a in analyses)
    has_critical_keyword = bool(_CRITICAL_KEYWORDS.search(all_texts))

    if has_critical_keyword or (neg_ratio >= 0.60 and irony_count >= 2):
        return "critical", (
            f"{int(neg_ratio*100)}% negative reviews"
            + (" with critical health/safety keywords detected." if has_critical_keyword else " with sarcasm detected.")
            + (f" Most affected: '{dominant_aspect}' ({dominant_count} complaints)." if dominant_aspect else "")
        )

    if neg_ratio >= 0.60 or dominant_count >= 3:
        aspect_msg = f" '{dominant_aspect}' repeatedly negative." if dominant_count >= 3 else ""
        return "high", (
            f"{int(neg_ratio*100)}% of reviews are negative.{aspect_msg}"
        )

    if neg_ratio > 0.40:
        return "medium", f"{int(neg_ratio*100)}% of reviews are negative."

    return "low", "Mostly positive feedback."


def compute_single_severity(
    sentiment: str,
    irony_flag: bool,
    aspects: Dict[str, str],
    text: str = "",
) -> Tuple[str, str]:
    """
    Per-review severity (used when storing individual results).

    Rules:
      CRITICAL -> critical keywords in text, OR negative + irony
      HIGH     -> negative + 2+ negative aspects
      MEDIUM   -> negative (any)
      LOW      -> neutral / positive
    """
    neg_aspects = [asp for asp, sent in (aspects or {}).items() if sent == "negative"]

    # Critical keyword in the individual review
    if text and _CRITICAL_KEYWORDS.search(text):
        return "critical", "Critical health/safety issue keywords detected."

    if sentiment == "negative" and irony_flag:
        return "critical", "Strong negative sentiment combined with sarcasm/irony."

    if sentiment == "negative" and len(neg_aspects) >= 2:
        return "high", f"Multiple negative aspects: {', '.join(neg_aspects)}."

    if sentiment == "negative":
        return "medium", "Negative sentiment detected."

    return "low", "No critical issues."


def effective_sentiment(sentiment: str, irony: bool) -> str:
    """
    When irony is detected on a positive-labelled text, flip to negative.
    This corrects the model's literal interpretation of sarcastic reviews.
    Used by the NLP pipeline before storing results.
    """
    if irony and sentiment == "positive":
        return "negative"
    if irony and sentiment == "neutral":
        return "negative"
    return sentiment
