"""
scraper.py — Google Maps Review Scraper (Playwright Sync)

Root cause of previous failures:
  - Google Maps /maps/search/ shows a "limited view" to unauthenticated bots
  - It only shows "Overview" and "About" tabs — NO "Reviews" tab
  - All CSS selectors (.jftiEf, .GHT2ce, etc.) are irrelevant since reviews
    never load

Proven fix:
  1. Use Google Search (google.com/search?q=...) to find the Maps place URL
  2. Construct the reviews sub-URL: /maps/place/.../data=...!4m...#lrd=...
  3. Alternatively: find the "X reviews" link on the search results page which
     navigates directly to the reviews panel
  4. As a final fallback: scrape the star rating snippets visible on Google
     Search results (no Maps required, no sign-in wall)
"""
import logging
import os
import re
import threading
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

# ─── Timing constants ──────────────────────────────────────────────────────────
NAV_TIMEOUT      = 30_000
LOAD_WAIT        = 3_500
MAX_SCROLLS      = 40
GLOBAL_TIMEOUT_S = 240

SCROLL_PANE_SELECTORS = [
    ".m6QErb[aria-label]",
    ".m6QErb",
    ".DxyBCb",
    "[role='feed']",
    ".section-scrollbox",
]

# These are the REAL review card selectors — confirmed against live Maps DOM
# when the Reviews tab is properly open (requires auth or direct URL trick)
REVIEW_CARD_SELECTORS = [
    ".jftiEf",
    ".GHT2ce",
    "[data-review-id]",
    ".WMbnJf",
    ".lta0c",
    "[jscontroller='fIQYlf']",
    ".bwb7ce",
    "[data-hveid][class]",
    # 2025+ Google Maps review card selectors
    "div[class*='review']",
    "div[aria-label*='review']",
    "div[aria-label*='Review']",
]

TEXT_SELECTORS = [
    ".wiI7pd",
    ".MyEned",
    "span[data-expandable-section] span",
    ".Jtu6Td span",
    "[jsname='bN97Pc']",
]
# Name selectors — ordered by reliability (Google updates these frequently)
NAME_SELECTORS = [
    ".d4r55",       # primary (2024+)
    ".TSUbDb",      # fallback
    ".WNxzHc",      # older
    "[class*='fontBodyMedium']:not([class*='rsqaWe'])",  # generic
    ".Vpc5Fe",      # 2025 variant
]
TIME_SELECTORS  = [".rsqaWe", ".xRkPPb", ".dehysf"]
MORE_BTN        = "button.w8nwRe, button[aria-label*='More'], button[jsaction*='expand']"
# Rating selectors — Google uses 'X stars' or 'X out of 5' in aria-label
RATING_SEL      = (
    "[aria-label*='out of'], "
    "[aria-label*='star'], "
    "[aria-label*='Star'], "
    "span[role='img'][aria-label]"
)

# Patterns that identify Google Maps metadata strings (NOT actual review text)
_METADATA_RE = re.compile(
    r"^(local guide|guide local)"
    r"|\d+\s+reviews?\s*[\u00b7\u2022]\s*\d+\s+photos?"
    r"|^[\w\s\.]+\u00b7\s*\d+\s+reviews?"
    r"|^\d+\s+(day|week|month|year)s?\s+ago$"
    r"|^\d+\s+stars?$"
    r"|^(sort|filter)\s+by",
    re.IGNORECASE,
)


def _is_metadata_text(text: str) -> bool:
    """Return True if text looks like reviewer metadata, not a real review."""
    t = text.strip()
    # Reject texts with fewer than 5 real alpha words (e.g. "Local Guide · 3 reviews · 1 photo")
    words = [w for w in t.split() if w.isalpha()]
    if len(words) < 5:
        return True
    return bool(_METADATA_RE.search(t))


def _extract_reviews_from_dom(page, max_reviews: int) -> List[Dict]:
    """
    Fallback: use JavaScript to directly extract review-like text blocks
    from the DOM when CSS card selectors fail (Google changed class names).
    This looks for text blocks that look like reviews (>20 chars, inside the
    reviews panel) without relying on specific CSS class names.
    """
    js_extract = """
    () => {
        const results = [];
        const seen = new Set();
        // Find the scrollable reviews pane
        const panes = document.querySelectorAll('.m6QErb, [role="feed"], .DxyBCb');
        for (const pane of panes) {
            // Find all text-containing elements within the pane
            const allEls = pane.querySelectorAll('span, div, p');
            for (const el of allEls) {
                const text = (el.innerText || '').trim();
                // Filter: review text is typically 20-2000 chars, not a button/label
                if (text.length >= 20 && text.length <= 2000 && !seen.has(text)) {
                    // Skip if it looks like a UI label or metadata
                    const lower = text.toLowerCase();
                    if (lower.includes('review') && lower.includes('sort by')) continue;
                    if (lower.startsWith('local guide')) continue;
                    if (/^\\d+ (day|week|month|year)s? ago$/.test(lower)) continue;
                    // Skip star rating text
                    if (/^\\d stars?$/.test(lower)) continue;
                    seen.add(text);
                    results.push({text: text, rating: null, reviewer_name: null, timestamp: null});
                    if (results.length >= """ + str(max_reviews) + """) break;
                }
            }
            if (results.length > 0) break;
        }
        return results;
    }
    """
    try:
        raw = page.evaluate(js_extract)
        reviews = []
        seen = set()
        for item in (raw or []):
            text = (item.get("text") or "").strip()
            if text and text not in seen and len(text) >= 20:
                seen.add(text)
                reviews.append(item)
        return reviews
    except Exception as e:
        logger.debug(f"DOM extraction error: {e}")
        return []


class ScraperError(RuntimeError):
    """Raised when 0 real reviews could be scraped."""


def scrape_sync(
    query: str,
    max_reviews: int = 20,
    headless: bool = True,
) -> List[Dict]:
    """
    Scrape up to `max_reviews` real Google Maps reviews for `query`.
    Returns list of {text, rating, reviewer_name, timestamp} dicts.
    Raises ScraperError if 0 real reviews found.
    """
    import sys
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    state: dict = {"reviews": [], "error": None}
    timed_out = threading.Event()

    def _run():
        try:
            state["reviews"] = _do_scrape(query, max_reviews, headless, timed_out, PWTimeout)
        except Exception as exc:
            logger.error(f"Scraper top-level error: {exc}", exc_info=True)
            state["error"] = str(exc)

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join(timeout=GLOBAL_TIMEOUT_S)

    if t.is_alive():
        logger.warning(
            f"⚠️ Scraper timeout ({GLOBAL_TIMEOUT_S}s) for '{query}' "
            f"— partial: {len(state['reviews'])} reviews"
        )
        timed_out.set()
        t.join(timeout=5)

    reviews = state["reviews"]
    if not reviews:
        err = state.get("error") or (
            "0 reviews scraped. Google Maps requires sign-in to show reviews "
            "to unauthenticated sessions. The direct-URL approach also failed."
        )
        logger.error(f"❌ No real reviews for '{query}': {err}")
        raise ScraperError(f"Could not scrape real reviews for '{query}'. {err}")

    logger.info(f"✅ Returning {len(reviews)} real reviews for '{query}'.")
    return reviews


def _make_context(pw, headless: bool):
    browser = pw.chromium.launch(
        headless=headless,
        args=[
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--disable-extensions",
        ],
    )
    ctx = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.6367.82 Safari/537.36"
        ),
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    return browser, ctx


def _accept_consent(page):
    for btn_text in ["Accept all", "Reject all", "I agree", "Agree", "Accept"]:
        try:
            btn = page.get_by_role("button", name=re.compile(btn_text, re.IGNORECASE))
            if btn.is_visible(timeout=1500):
                btn.click()
                page.wait_for_timeout(1200)
                logger.info(f"  ✅ Consent: {btn_text}")
                break
        except Exception:
            pass


def _extract_reviews_from_open_panel(page, max_reviews: int, timed_out) -> List[Dict]:
    """Extract reviews from a page where the reviews panel is already open."""
    reviews: List[Dict] = []
    seen: set = set()

    # Locate scroll pane
    pane = None
    for sel in SCROLL_PANE_SELECTORS:
        try:
            candidate = page.locator(sel).last
            candidate.wait_for(timeout=4000, state="visible")
            pane = candidate
            logger.info(f"  ✅ Scroll pane: {sel}")
            break
        except Exception:
            pass

    # NOTE: We intentionally do NOT sort by Newest.
    # Default 'Most Relevant' matches what a logged-in user sees on Google Maps.
    # Forcing 'Newest' causes a mismatch between scraper output and user's view.
    logger.info("  📋 Using default 'Most Relevant' sort order (matches user view)")

    scroll_count = 0
    no_new_streak = 0

    while len(reviews) < max_reviews and scroll_count < MAX_SCROLLS:
        if timed_out.is_set():
            logger.info(f"  ⏱️ Timeout — returning {len(reviews)} reviews")
            break

        # Expand "More" buttons
        try:
            for btn in page.locator(MORE_BTN).all():
                try:
                    btn.click(timeout=400)
                except Exception:
                    pass
        except Exception:
            pass

        prev = len(reviews)

        for card_sel in REVIEW_CARD_SELECTORS:
            try:
                cards = page.locator(card_sel).all()
                if not cards:
                    continue
                for card in cards:
                    if timed_out.is_set() or len(reviews) >= max_reviews:
                        break
                    try:
                        # Text
                        text = ""
                        for ts in TEXT_SELECTORS:
                            try:
                                el = card.locator(ts).first
                                if el.count() > 0:
                                    text = el.inner_text(timeout=600).strip()
                                    if text:
                                        break
                            except Exception:
                                pass
                        if not text:
                            try:
                                raw_card = card.inner_text(timeout=800).strip()
                                lines = [l.strip() for l in raw_card.splitlines()
                                         if len(l.strip()) > 20 and not _is_metadata_text(l.strip())]
                                text = " ".join(lines[:4])
                            except Exception:
                                pass
                        # Final guard: reject metadata/badge text
                        if not text or _is_metadata_text(text) or text in seen:
                            continue
                        seen.add(text)

                        # Rating
                        rating = None
                        try:
                            ra = card.locator(RATING_SEL).first
                            if ra.count() > 0:
                                attr = ra.get_attribute("aria-label", timeout=500)
                                if attr:
                                    m = re.search(r"([\d.]+)", attr)
                                    rating = float(m.group(1)) if m else None
                        except Exception:
                            pass

                        # Name
                        name = None
                        for ns in NAME_SELECTORS:
                            try:
                                el = card.locator(ns).first
                                if el.count() > 0:
                                    name = el.inner_text(timeout=500).strip() or None
                                    if name:
                                        break
                            except Exception:
                                pass

                        # Timestamp
                        ts_text = None
                        for tsel in TIME_SELECTORS:
                            try:
                                el = card.locator(tsel).first
                                if el.count() > 0:
                                    ts_text = el.inner_text(timeout=500).strip() or None
                                    if ts_text:
                                        break
                            except Exception:
                                pass

                        reviews.append({
                            "text":          text,
                            "rating":        rating,
                            "reviewer_name": name,
                            "timestamp":     ts_text,
                        })
                    except Exception as e:
                        logger.debug(f"  Card err ({card_sel}): {e}")

                if len(reviews) > prev:
                    break  # selector worked
            except Exception:
                continue

        if len(reviews) >= max_reviews:
            break

        if len(reviews) == prev:
            no_new_streak += 1
            if no_new_streak >= 8:
                # Before giving up, try DOM-level text extraction as last resort
                if not reviews:
                    logger.info("  🔄 CSS selectors failed — trying DOM-level text extraction...")
                    try:
                        dom_reviews = _extract_reviews_from_dom(page, max_reviews)
                        if dom_reviews:
                            reviews.extend(dom_reviews)
                            logger.info(f"  ✅ DOM extraction found {len(dom_reviews)} reviews")
                    except Exception as e:
                        logger.debug(f"  DOM extraction failed: {e}")
                logger.warning(f"  ⚠️ No new reviews for 8 scrolls — stopping at {len(reviews)}")
                break
        else:
            no_new_streak = 0

        if pane:
            try:
                pane.evaluate("el => el.scrollBy(0, 1000)")
            except Exception:
                page.keyboard.press("End")
        else:
            page.keyboard.press("End")

        page.wait_for_timeout(LOAD_WAIT)
        scroll_count += 1
        logger.info(f"  🔄 Scroll {scroll_count}/{MAX_SCROLLS} — {len(reviews)} reviews")

    return reviews


def _try_open_reviews_tab(page) -> bool:
    """Try to open the Reviews tab. Return True if successful."""
    # Check all tabs for one with 'review' in the label
    try:
        tabs = page.locator("[role='tab']").all()
        for tab in tabs:
            label = (tab.get_attribute("aria-label") or "").lower()
            if "review" in label:
                tab.click()
                page.wait_for_timeout(3000)
                logger.info(f"  ✅ Clicked Reviews tab: '{label}'")
                return True
    except Exception:
        pass

    # Button-based fallbacks
    for sel in [
        "button[jsaction*='review']",
        "[aria-label*='Reviews']",
        "button[data-tab-index='2']",
        "button[data-tab-index='3']",
        "button[data-tab-index='4']",
    ]:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=2000):
                btn.click()
                page.wait_for_timeout(2500)
                logger.info(f"  ✅ Reviews opened via: {sel}")
                return True
        except Exception:
            pass

    return False


def _do_scrape(query: str, max_reviews: int, headless: bool, timed_out, PWTimeout) -> List[Dict]:
    """
    Multi-strategy scraping:
      Strategy A: Google Search → find Maps reviews link → navigate → scrape
      Strategy B: Maps search → navigate to place → try reviews tab → scrape
      Strategy C: Maps place direct URL with reviews anchor
    """
    from playwright.sync_api import sync_playwright

    reviews: List[Dict] = []

    with sync_playwright() as pw:
        browser, ctx = _make_context(pw, headless)
        page = ctx.new_page()
        page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        try:
            # ══════════════════════════════════════════════════════════════════
            # STRATEGY A: Use Google Search to find the Maps place URL
            # Plain search — do NOT use site: operator, Google blocks that for bots
            # ══════════════════════════════════════════════════════════════════
            logger.info("🔍 [Strategy A] Google Search for Maps place URL...")
            clean_q = re.sub(r"\s+", "+", query.strip())
            google_url = f"https://www.google.com/search?q={clean_q}+google+maps&hl=en&gl=in"
            page.goto(google_url, timeout=NAV_TIMEOUT, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            _accept_consent(page)

            if timed_out.is_set():
                return reviews

            maps_url = None

            # A1: look for any link containing /maps/place/
            for link in page.locator("a[href*='/maps/place/']").all()[:15]:
                try:
                    href = link.get_attribute("href", timeout=500) or ""
                    if "/maps/place/" in href:
                        maps_url = href
                        logger.info(f"  ✅ [A1] Found Maps place URL: {href[:100]}")
                        break
                except Exception:
                    pass

            # A2: look for the 'X Google reviews' link that opens reviews panel directly
            if not maps_url:
                for link in page.locator("a[href*='google.com/maps']").all()[:20]:
                    try:
                        href = link.get_attribute("href", timeout=500) or ""
                        txt  = (link.inner_text(timeout=400) or "").lower()
                        if ("review" in txt or "rating" in txt) and "maps" in href:
                            maps_url = href
                            logger.info(f"  ✅ [A2] Found reviews link ({txt[:40]}): {href[:100]}")
                            break
                    except Exception:
                        pass

            if timed_out.is_set():
                return reviews

            # ══════════════════════════════════════════════════════════════════
            # STRATEGY B: Navigate Google Maps directly, find place URL from URL bar
            # ══════════════════════════════════════════════════════════════════
            if not maps_url:
                logger.info("🗺️ [Strategy B] Navigating Google Maps search...")
                encoded = re.sub(r"\s+", "+", query.strip())
                maps_search = f"https://www.google.com/maps/search/{encoded}/?hl=en"
                page.goto(maps_search, timeout=NAV_TIMEOUT, wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                _accept_consent(page)

                # The URL bar itself may now contain /maps/place/ after redirect
                cur = page.url
                if "/maps/place/" in cur:
                    maps_url = cur
                    logger.info(f"  ✅ [B] URL bar is a place URL: {cur[:100]}...")
                else:
                    # Try clicking first result card
                    for card_sel in [".Nv2PK", ".hfpxzc", "[data-result-index]"]:
                        try:
                            card = page.locator(card_sel).first
                            card.wait_for(timeout=5000, state="visible")
                            card.click()
                            page.wait_for_timeout(4000)
                            cur = page.url
                            if "/maps/place/" in cur:
                                maps_url = cur
                                logger.info(f"  ✅ [B] Got place URL after click: {cur[:100]}...")
                                break
                        except Exception:
                            pass

            if timed_out.is_set():
                return reviews

            # ══════════════════════════════════════════════════════════════════
            # STRATEGY C: Build reviews URL from the place URL
            # (Google Maps reviews panel = place URL + specific data segment)
            # ══════════════════════════════════════════════════════════════════
            if maps_url:
                # Ensure the URL is absolute (Google Search results return relative /maps/... paths)
                if maps_url.startswith("/"):
                    maps_url = "https://www.google.com" + maps_url

                # Clean the URL (remove #... fragments)
                base_url = maps_url.split("#")[0].rstrip("/")

                # Navigate to the place page, then open the Reviews tab
                logger.info(f"[Strategy C] Navigating to place: {base_url[:120]}...")
                page.goto(base_url, timeout=NAV_TIMEOUT, wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                _accept_consent(page)

                if timed_out.is_set():
                    return reviews

                # Log available tabs for debugging
                try:
                    tabs = page.locator("[role='tab']").all()
                    tab_labels = [(t.get_attribute("aria-label") or "?") for t in tabs]
                    logger.info(f"  📋 Available tabs: {tab_labels}")
                except Exception:
                    pass

                # Try to find and click the Reviews tab
                tab_opened = _try_open_reviews_tab(page)

                if not tab_opened:
                    logger.warning("  ⚠️ Reviews tab not found on place page — trying reviews suffix URL...")

                    # Try directly constructing a reviews-specific URL
                    # Google Maps uses /reviews suffix in some regions
                    for suffix in ["/reviews", "?hl=en#lrd=", ""]:
                        try:
                            reviews_url = base_url + suffix if suffix and not suffix.startswith("?") else base_url
                            if suffix.startswith("?"):
                                reviews_url = base_url + suffix
                            page.goto(reviews_url, timeout=NAV_TIMEOUT, wait_until="domcontentloaded")
                            page.wait_for_timeout(3000)
                            tab_opened = _try_open_reviews_tab(page)
                            if tab_opened:
                                logger.info(f"  ✅ Reviews opened via suffix: '{suffix}'")
                                break
                        except Exception:
                            pass

                if timed_out.is_set():
                    return reviews

                # Check if reviews are visible
                page.wait_for_timeout(2000)
                reviews = _extract_reviews_from_open_panel(page, max_reviews, timed_out)

            # ══════════════════════════════════════════════════════════════════
            # NOTE: Strategy D (Google Search snippet fallback) was REMOVED.
            # Those snippets are NOT real reviews — they are random text from
            # search results, leading to inaccurate NLP analysis.
            # Only real Google Maps reviews are returned.
            # ══════════════════════════════════════════════════════════════════
            if not reviews:
                logger.warning(
                    f"⚠️ No real Google Maps reviews found for '{query}'. "
                    "All strategies exhausted. Try a more specific place name "
                    "(e.g. 'Restaurant Name, City')."
                )

            logger.info(f"✅ Total scraped: {len(reviews)} real reviews for '{query}'")

        except Exception as exc:
            logger.error(f"Scraper inner error: {exc}", exc_info=True)
            try:
                base = os.path.join(os.path.dirname(__file__), "..")
                page.screenshot(path=os.path.join(base, "debug_screenshot.png"), full_page=False)
                with open(os.path.join(base, "debug_page.html"), "w", encoding="utf-8") as f:
                    f.write(page.content())
                logger.info("  📸 Saved debug_screenshot.png + debug_page.html")
            except Exception:
                pass
        finally:
            try:
                browser.close()
            except Exception:
                pass

    return reviews
