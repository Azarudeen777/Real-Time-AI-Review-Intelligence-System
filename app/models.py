"""
models.py — HuggingFace NLP Pipeline (Singleton)

Models loaded ONCE at startup to avoid repeated disk I/O.
  • Sentiment        → nlptown/bert-base-multilingual-uncased-sentiment
                       (5-star review model — trained on REAL product reviews,
                        far more accurate than the tweet-based cardiffnlp model)
  • Irony            → cardiffnlp/twitter-roberta-base-irony
                       (kept, but with higher threshold + keyword fallback)
  • Language detect  → langdetect (lightweight library, no model download)
  • Translation      → deep-translator (GoogleTranslator wrapper)
  • ABSA             → keyword-based per-sentence sentiment (practical approach)
"""
import logging
import re
from functools import lru_cache
from typing import Dict, List, Tuple, Optional

logger = logging.getLogger(__name__)

# Import irony-aware sentiment correction
from app.utils import effective_sentiment

# ─── Common aspect keywords (Google Maps / restaurant / service context) ──────
ASPECT_KEYWORDS: Dict[str, List[str]] = {
    "food":        ["food", "meal", "dish", "taste", "flavor", "cuisine", "menu", "eat",
                    "biryani", "dosa", "pizza", "burger", "rice", "curry", "noodle",
                    "chicken", "mutton", "fish", "dessert", "sweet", "spicy", "bland"],
    "service":     ["service", "staff", "waiter", "waitress", "server", "host", "rude",
                    "friendly", "attentive", "polite", "manager", "helpful", "ignore"],
    "price":       ["price", "cost", "expensive", "cheap", "affordable", "value",
                    "worth", "overpriced", "bill", "charge", "money", "budget"],
    "ambiance":    ["ambiance", "atmosphere", "vibe", "decor", "music", "noise", "cozy",
                    "interior", "lighting", "beautiful", "theme", "aesthetic"],
    "cleanliness": ["clean", "dirty", "hygiene", "sanitary", "filthy", "spotless",
                    "neat", "messy", "stain", "smell", "washroom", "toilet", "restroom"],
    "location":    ["location", "parking", "accessible", "nearby", "distance", "area",
                    "convenient", "far", "close", "address", "directions"],
    "wait_time":   ["wait", "slow", "fast", "quick", "delayed", "rush", "long queue",
                    "queue", "time", "minutes", "hours", "prompt", "late", "early"],
}

# Negative sentiment keywords — used to double-check model predictions
_NEG_KEYWORDS = re.compile(
    r"\b(terrible|horrible|awful|worst|disgusting|pathetic|waste|avoid|never"
    r"|disappointed|disappointing|poor|bad|rude|cold food|stale|rotten"
    r"|overpriced|not worth|don'?t go|stay away|regret|hate|sucks?|trash"
    r"|unacceptable|inedible|tasteless|bland|mediocre|lousy|dreadful"
    r"|nasty|gross|yuck|ugh|nightmare|scam|fraud|cheat|ripoff|rip.off)\b",
    re.IGNORECASE,
)
_POS_KEYWORDS = re.compile(
    r"\b(excellent|amazing|wonderful|fantastic|outstanding|perfect|best"
    r"|love|loved|delicious|great|superb|brilliant|awesome|incredible"
    r"|recommend|must.visit|gem|heavenly|phenomenal|top.notch)\b",
    re.IGNORECASE,
)


class ModelPipeline:
    """Singleton that loads all HuggingFace pipelines once."""

    _instance: Optional["ModelPipeline"] = None

    def __init__(self):
        from transformers import pipeline as hf_pipeline
        logger.info("⏳ Loading NLP models (first run downloads ~1 GB)…")

        # ── Sentiment: nlptown 5-star review model ─────────────────────────────
        # This model is TRAINED ON REAL REVIEWS (Amazon, Yelp, etc.)
        # and outputs 1-5 star ratings — much more accurate for review text
        # than the tweet-based cardiffnlp model.
        self.sentiment = hf_pipeline(
            "sentiment-analysis",
            model="nlptown/bert-base-multilingual-uncased-sentiment",
            truncation=True, max_length=512,
        )
        logger.info("  ✅ Sentiment model loaded (nlptown/bert-base-multilingual-uncased-sentiment)")

        # ── Irony detection ────────────────────────────────────────────────────
        self.irony = hf_pipeline(
            "text-classification",
            model="cardiffnlp/twitter-roberta-base-irony",
            truncation=True, max_length=512,
        )
        logger.info("  ✅ Irony model loaded")
        logger.info("✅ All models ready.")

    @classmethod
    def get(cls) -> "ModelPipeline":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # ── Sentiment ─────────────────────────────────────────────────────────────
    def analyze_sentiment(self, text: str) -> Tuple[str, float]:
        """
        Returns (label, score).
        
        The nlptown model outputs 1-5 stars:
          1 star = very negative
          2 stars = negative
          3 stars = neutral
          4 stars = positive
          5 stars = very positive
          
        We map these to: negative / neutral / positive
        with confidence-aware adjustments, mixed-sentiment detection,
        and keyword cross-checking.
        """
        try:
            result = self.sentiment(text[:512])[0]
            raw_label = result["label"]  # e.g. "1 star", "5 stars"
            raw_score = result["score"]
            
            # Parse star rating from label
            star_match = re.search(r"(\d)", raw_label)
            stars = int(star_match.group(1)) if star_match else 3
            
            # ── Keyword counts (used for cross-checking) ──────────────────────
            text_lower = text.lower()
            neg_matches = len(_NEG_KEYWORDS.findall(text_lower))
            pos_matches = len(_POS_KEYWORDS.findall(text_lower))
            
            # ── Map stars to sentiment with WIDER neutral zone ────────────────
            # Key fix: star=4 with low confidence (< 0.6) is neutral, not positive.
            # This prevents mixed reviews like "Nice but could be better" from
            # being classified as positive.
            if stars <= 2:
                label = "negative"
            elif stars == 3:
                label = "neutral"
            elif stars == 4 and raw_score < 0.6:
                # Low-confidence 4-star = the model is unsure → neutral
                label = "neutral"
            else:  # confident 4 or 5
                label = "positive"
            
            # ── Mixed sentiment detection ─────────────────────────────────────
            # If text has BOTH strong positive AND strong negative keywords,
            # it's a mixed review → classify as neutral regardless of model output
            if neg_matches >= 1 and pos_matches >= 1:
                # Truly mixed — "Nice ambiance but terrible food"
                if abs(neg_matches - pos_matches) <= 1:
                    label = "neutral"
                    raw_score = max(raw_score * 0.6, 0.45)
                    logger.debug(
                        f"Mixed sentiment detected: {pos_matches} pos + "
                        f"{neg_matches} neg keywords → neutral"
                    )
                elif neg_matches > pos_matches:
                    label = "negative"
                else:
                    label = "positive"

            # Confidence-aware scoring: use star rating for a more
            # nuanced confidence value
            if stars in (1, 5):
                score = raw_score  # High confidence at extremes
            elif stars in (2, 4):
                score = raw_score * 0.9  # Slightly lower confidence
            else:
                score = raw_score * 0.7  # 3 stars = less certain

            # ── Keyword cross-check (only when not mixed) ─────────────────────
            # If model says positive but text has ONLY negative keywords,
            # or vice versa, correct the prediction
            if label == "positive" and neg_matches >= 2 and pos_matches == 0:
                logger.debug(f"Keyword override: positive→negative ({neg_matches} neg keywords)")
                label = "negative"
                score = 0.85
            elif label == "negative" and pos_matches >= 2 and neg_matches == 0:
                logger.debug(f"Keyword override: negative→positive ({pos_matches} pos keywords)")
                label = "positive"
                score = 0.85
            elif label == "neutral" and neg_matches >= 2 and pos_matches == 0:
                label = "negative"
                score = 0.75
            elif label == "neutral" and pos_matches >= 2 and neg_matches == 0:
                label = "positive"
                score = 0.75
            
            # ── Hedging / "but" pattern detection ─────────────────────────────
            # Reviews with "but", "however", "although" followed by complaint
            # are often neutral/negative, not positive
            _HEDGE_RE = re.compile(
                r"\b(but|however|although|though|yet)\b",
                re.IGNORECASE,
            )
            if label == "positive" and _HEDGE_RE.search(text) and neg_matches >= 1:
                label = "neutral"
                score = min(score, 0.55)
                logger.debug("Hedge pattern detected → downgrading to neutral")

            logger.debug(
                f"Sentiment raw='{raw_label}' stars={stars} "
                f"→ '{label}' score={score:.3f} "
                f"(neg_kw={neg_matches}, pos_kw={pos_matches})"
            )
            return label, round(score, 4)
            
        except Exception as exc:
            logger.error(f"Sentiment error: {exc}")
            return "neutral", 0.5

    # ── Irony ─────────────────────────────────────────────────────────────────
    def detect_irony(self, text: str) -> bool:
        """
        Returns True if irony/sarcasm is detected.
        Uses model + keyword-based sarcasm patterns for better accuracy.
        Higher threshold (0.80) to reduce false positives on review text.
        """
        try:
            result = self.irony(text[:512])[0]
            model_irony = result["label"].lower() == "irony" and result["score"] > 0.80
        except Exception as exc:
            logger.error(f"Irony model error: {exc}")
            model_irony = False
        
        # Keyword-based sarcasm detection (catches patterns models miss)
        # FIXED: removed "not.*recommend" pattern which caused false positives
        # on normal reviews like "I would not recommend skipping this place"
        sarcasm_patterns = [
            r"\b(yeah right|oh sure|how wonderful|what a joy|so great)\b",
            r"\"(great|amazing|wonderful|excellent)\"\s*(\.|\!|$)",  # quoted praise
            r"\b(amazing|great|wonderful)\b.*\b(sarcas|not really|just kidding|lol)\b",
            # Exclamatory praise followed by a strong complaint
            r"(amazing|great|wonderful|perfect|excellent).*!.*\b(but|however|not|terrible|awful|worst|cold|rude|dirty|disgusting)\b",
        ]
        text_lower = text.lower()
        keyword_irony = any(re.search(p, text_lower, re.IGNORECASE) for p in sarcasm_patterns)
        
        return model_irony or keyword_irony

    # ── Language Detection (langdetect) ───────────────────────────────────────
    def detect_language(self, text: str) -> str:
        """Returns ISO 639-1 language code e.g. 'en', 'fr'."""
        try:
            from langdetect import detect
            return detect(text)
        except Exception:
            return "en"

    # ── Translation (deep-translator → Google Translate) ──────────────────────
    def translate_to_english(self, text: str, src_lang: str) -> str:
        """Translates text to English. Returns original on failure."""
        if src_lang == "en":
            return text
        try:
            from deep_translator import GoogleTranslator
            return GoogleTranslator(source=src_lang, target="en").translate(text[:4500])
        except Exception as exc:
            logger.warning(f"Translation skipped ({exc}): returning original.")
            return text

    # ── ABSA — Keyword-Based Sentence Sentiment ───────────────────────────────
    def analyze_aspects(self, text: str) -> Dict[str, str]:
        """
        For each known aspect, extract sentences mentioning its keywords,
        run sentiment on those sentences, and return {aspect: sentiment}.
        Only aspects that appear in the text are included.
        
        Uses a keyword-polarity-first approach: if the sentence containing
        the aspect keyword also contains strong polarity words, use those
        directly instead of running the model (which can be fooled by
        mixed-aspect reviews).
        """
        sentences = re.split(r"[.!?;]+", text.lower())
        result: Dict[str, str] = {}

        # Sentence-level polarity keywords for faster, more accurate ABSA
        _sent_neg = re.compile(
            r"\b(terrible|horrible|awful|worst|bad|poor|rude|cold|stale"
            r"|dirty|slow|overpriced|tasteless|bland|disgusting|pathetic"
            r"|waste|nasty|gross|mediocre|lousy|disappointing|not clean"
            r"|not good|not worth|not working|broken|delayed)\b",
            re.IGNORECASE,
        )
        _sent_pos = re.compile(
            r"\b(excellent|amazing|wonderful|great|fantastic|perfect|best"
            r"|delicious|superb|brilliant|awesome|love|friendly|fast"
            r"|clean|spacious|beautiful|cozy|phenomenal|outstanding)\b",
            re.IGNORECASE,
        )

        for aspect, keywords in ASPECT_KEYWORDS.items():
            relevant = [s.strip() for s in sentences if any(kw in s for kw in keywords)]
            if not relevant:
                continue
            combined = " ".join(relevant)
            
            # Count polarity keywords in the relevant sentences
            neg_count = len(_sent_neg.findall(combined))
            pos_count = len(_sent_pos.findall(combined))
            
            # Use keyword polarity if clear signal; otherwise fall back to model
            if neg_count > 0 and pos_count == 0:
                aspect_sent = "negative"
            elif pos_count > 0 and neg_count == 0:
                aspect_sent = "positive"
            elif neg_count > 0 and pos_count > 0:
                # Mixed within this aspect — classify by dominant polarity
                aspect_sent = "negative" if neg_count > pos_count else (
                    "positive" if pos_count > neg_count else "neutral"
                )
            else:
                # No strong keywords — use the model
                aspect_sent, _ = self.analyze_sentiment(combined[:512])
            
            result[aspect] = aspect_sent

        return result

    # ── Full Pipeline ─────────────────────────────────────────────────────────
    def analyze(self, text: str) -> Dict:
        """
        Run the complete pipeline on a single review text.
        Returns a dict matching the API response schema.
        """
        lang            = self.detect_language(text)
        translated      = self.translate_to_english(text, lang)
        work_text       = translated if lang != "en" else text

        sentiment, score = self.analyze_sentiment(work_text)
        irony           = self.detect_irony(work_text)

        # Correct for sarcasm: if irony detected and model says positive/neutral,
        # flip to negative (the true underlying sentiment)
        sentiment = effective_sentiment(sentiment, irony)

        aspects         = self.analyze_aspects(work_text)

        return {
            "sentiment":      sentiment,
            "sentiment_score": score,
            "irony":          irony,
            "language":       lang,
            "translated_text": translated,
            "aspects":        aspects,
        }

    # ── Batch ─────────────────────────────────────────────────────────────────
    def analyze_batch(self, texts: List[str]) -> List[Dict]:
        return [self.analyze(t) for t in texts]
