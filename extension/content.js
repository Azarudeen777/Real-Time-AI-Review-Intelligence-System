/**
 * content.js — Google Maps Review Extractor (v3 — Production Ready)
 *
 * Injected into Google Maps pages. Extracts reviews from the DOM
 * using the user's authenticated browser session.
 */

(() => {
  'use strict';

  const API_BASE = 'http://localhost:8000';

  // ── Review card CSS selectors ─────────────────────────────────────────────
  const CARD_SELECTORS = [
    '.jftiEf',
    '.GHT2ce',
    '[data-review-id]',
    '.WMbnJf',
    '.bwb7ce',
    '.lta0c',
    '[jscontroller="fIQYlf"]',
  ];
  const TEXT_SELECTORS  = [
    '.wiI7pd',
    '.MyEned',
    'span[data-expandable-section] span',
    '.Jtu6Td span',
    '.review-full-text',
  ];
  const NAME_SELECTORS  = ['.d4r55', '.TSUbDb', '.WNxzHc', '.Vpc5Fe'];
  const RATING_SELECTOR = "[aria-label*='star'], [aria-label*='Star'], [aria-label*='out of'], span[role='img'][aria-label]";
  const TIME_SELECTORS  = ['.rsqaWe', '.xRkPPb', '.dehysf'];
  const MORE_BTN        = "button.w8nwRe, button[aria-label*='More'], button[jsaction*='expand']";

  // Scroll pane selectors (ordered from most specific to least specific)
  const SCROLL_PANE_SELECTORS = [
    '.m6QErb[aria-label*="review" i]',
    '.m6QErb[aria-label*="Review" i]',
    '[jsaction*="pane.review"]',
    '.m6QErb[aria-label]',
    '.m6QErb.DxyBCb',
    '.m6QErb',
    '.DxyBCb',
    "[role='feed']",
  ];

  // ── Metadata filter — rejects reviewer badge text, not real reviews ────────
  const METADATA_RE = /^(local guide|guide local)|\d+\s+reviews?\s*[·•]\s*\d+\s+photos?|^\d+\s+(day|week|month|year)s?\s+ago$|^\d+\s+stars?$/i;

  function isMetadataText(text) {
    const t = text.trim();
    const words = t.split(/\s+/).filter(w => /^[a-zA-Z]+$/.test(w));
    if (words.length < 5) return true;  // too few real words — not a review
    return METADATA_RE.test(t);
  }

  // ── Utility helpers ───────────────────────────────────────────────────────
  function getPlaceName() {
    const h1 = document.querySelector('h1.DUwDvf, h1.fontHeadlineLarge');
    if (h1) return h1.innerText.trim();
    const title = document.title.replace(' - Google Maps', '').trim();
    return title || 'Unknown Place';
  }

  function openReviewsTab() {
    // 1. Try finding a tab element role="tab" containing "review"
    const tabs = document.querySelectorAll('[role="tab"]');
    for (const tab of tabs) {
      const label = (tab.getAttribute('aria-label') || tab.textContent || '').toLowerCase();
      if (label.includes('review')) {
        const isSelected = tab.getAttribute('aria-selected') === 'true';
        if (!isSelected) {
          try {
            tab.click();
            return true;
          } catch (e) { /* ignore */ }
        }
        return false;
      }
    }

    // 2. Try button with jsaction matching review or aria-label containing reviews
    const reviewButtons = document.querySelectorAll('button[jsaction*="review"], [aria-label*="reviews" i], [aria-label*="Reviews" i]');
    for (const btn of reviewButtons) {
      try {
        btn.click();
        return true;
      } catch (e) { /* ignore */ }
    }
    return false;
  }

  function getTotalReviewCount() {
    // Helper to check if an element is inside a review card to avoid matching reviewer stats
    function isInsideReviewCard(el) {
      for (const sel of CARD_SELECTORS) {
        if (el.closest(sel)) return true;
      }
      return false;
    }

    // Advanced localization-friendly number parser
    function parseLocalizedInt(str) {
      let clean = str.trim().toUpperCase();
      let multiplier = 1;
      if (clean.includes('K')) {
        multiplier = 1000;
        clean = clean.replace('K', '');
      } else if (clean.includes('M')) {
        multiplier = 1000000;
        clean = clean.replace('M', '');
      }
      
      // Remove all spaces/non-breaking spaces
      clean = clean.replace(/[\s\u00A0]/g, '');
      
      if (multiplier > 1) {
        // Decimal value
        clean = clean.replace(',', '.');
        const val = parseFloat(clean);
        return isNaN(val) ? null : Math.round(val * multiplier);
      } else {
        // Integer value. Strip commas and dots
        clean = clean.replace(/[,.]/g, '');
        const val = parseInt(clean, 10);
        return isNaN(val) ? null : val;
      }
    }

    // Regex pattern supporting digits, spaces, commas, dots, and suffixes, followed by reviews in multiple languages
    const textPattern = /([\d\s,.]+K?)\s*(reviews|rezensionen|bewertungen|avis|opiniones|reseñas|recensioni|avaliações|opinio|reviews?)/i;
    // Parenthetical numbers next to rating, e.g. (2,201) or (2.200) or (230)
    const parenPattern = /\(([\d\s,.]+K?)\)/;

    // 1. Try role="tab" elements containing reviews count
    const tabs = document.querySelectorAll('[role="tab"]');
    for (const tab of tabs) {
      const label = tab.getAttribute('aria-label') || tab.textContent || '';
      const match = label.match(textPattern) || label.match(parenPattern);
      if (match) {
        const val = parseLocalizedInt(match[1]);
        if (val && val > 0) return val;
      }
    }

    // 2. Try specific header rating containers (e.g. F7nice, fontBodyMedium, etc.)
    const ratingContainers = document.querySelectorAll('.F7nice, .fontBodyMedium, .fontBodySmall, .fontHeadlineLarge, .jANrlb');
    for (const el of ratingContainers) {
      if (isInsideReviewCard(el)) continue;
      const text = (el.textContent || '').trim();
      const match = text.match(parenPattern) || text.match(textPattern);
      if (match) {
        const val = parseLocalizedInt(match[1]);
        if (val && val > 0) return val;
      }
    }

    // 3. Search all aria-labels on the page (excluding those inside review cards)
    const allAriaElements = document.querySelectorAll('[aria-label]');
    for (const el of allAriaElements) {
      if (isInsideReviewCard(el)) continue;
      const aria = el.getAttribute('aria-label') || '';
      const match = aria.match(textPattern) || aria.match(parenPattern);
      if (match) {
        const val = parseLocalizedInt(match[1]);
        if (val && val > 0) return val;
      }
    }

    // 4. Search all buttons and links text (excluding those inside review cards)
    const candidates = document.querySelectorAll('button, a, span, div, h1, h2');
    for (const el of candidates) {
      if (isInsideReviewCard(el)) continue;
      const text = (el.textContent || '').trim();
      const match = text.match(textPattern) || text.match(parenPattern);
      if (match) {
        const val = parseLocalizedInt(match[1]);
        if (val && val > 0) return val;
      }
    }

    return null;
  }

  function sleep(ms) {
    return new Promise(r => setTimeout(r, ms));
  }

  // ── Dynamic / robust scroll pane detection ────────────────────────────────
  function findScrollPane() {
    // 1. Look for scrollable ancestors of any visible review card
    for (const cardSel of CARD_SELECTORS) {
      const cards = document.querySelectorAll(cardSel);
      for (const card of cards) {
        let parent = card.parentElement;
        while (parent && parent !== document.body) {
          const style = window.getComputedStyle(parent);
          const overflow = style.overflow + style.overflowY;
          if (overflow.includes('auto') || overflow.includes('scroll')) {
            if (parent.scrollHeight > parent.clientHeight + 10) {
              // Ensure we don't return a tiny component or photo slider inside a card
              if (parent.clientHeight > 200) {
                return parent;
              }
            }
          }
          parent = parent.parentElement;
        }
      }
    }

    // 2. Selectors specifically for reviews container
    for (const sel of SCROLL_PANE_SELECTORS) {
      const candidates = document.querySelectorAll(sel);
      for (const el of candidates) {
        if (el.scrollHeight > el.clientHeight + 10) {
          // Avoid the search results sidebar by ensuring height is reasonable
          if (el.clientHeight > 200) {
            return el;
          }
        }
      }
    }

    const feed = document.querySelector('[role="feed"]');
    if (feed) return feed;
    return null;
  }

  // ── Wait for lazy loading ─────────────────────────────────────────────────
  async function waitForMoreContent(pane, initialCardCount, timeoutMs = 4000) {
    const checkInterval = 200;
    let elapsed = 0;
    const initialScrollHeight = pane ? pane.scrollHeight : 0;
    
    while (elapsed < timeoutMs) {
      await sleep(checkInterval);
      elapsed += checkInterval;
      
      let currentCardCount = 0;
      for (const sel of CARD_SELECTORS) {
        const n = document.querySelectorAll(sel).length;
        if (n > currentCardCount) currentCardCount = n;
      }
      if (currentCardCount > initialCardCount) {
        return { success: true, reason: 'new_cards' };
      }
      if (pane && pane.scrollHeight > initialScrollHeight) {
        return { success: true, reason: 'scroll_height' };
      }
    }
    return { success: false };
  }

  // ── Extract reviews from current DOM ──────────────────────────────────────
  function extractNewReviews(seen) {
    const newReviews = [];
    const allCards = new Set();
    for (const cardSel of CARD_SELECTORS) {
      const cards = document.querySelectorAll(cardSel);
      for (const c of cards) allCards.add(c);
    }

    for (const card of allCards) {
      // Extract reviewer name
      let name = null;
      for (const ns of NAME_SELECTORS) {
        const el = card.querySelector(ns);
        if (el && el.innerText.trim()) {
          name = el.innerText.trim();
          break;
        }
      }

      // Extract rating
      let rating = null;
      const ratingEl = card.querySelector(RATING_SELECTOR);
      if (ratingEl) {
        const label = ratingEl.getAttribute('aria-label') || '';
        const m = label.match(/([\d.]+)/);
        if (m) rating = parseFloat(m[1]);
      }

      // Extract timestamp
      let timestamp = null;
      for (const tsel of TIME_SELECTORS) {
        const el = card.querySelector(tsel);
        if (el && el.innerText.trim()) {
          timestamp = el.innerText.trim();
          break;
        }
      }

      // Extract text
      let text = '';
      for (const ts of TEXT_SELECTORS) {
        const el = card.querySelector(ts);
        if (el && el.innerText.trim()) {
          text = el.innerText.trim();
          break;
        }
      }

      if (!text) {
        const raw = card.innerText || '';
        const lines = raw.split('\n')
          .map(l => l.trim())
          .filter(l => l.length > 15 && !isMetadataText(l));
        text = lines.slice(0, 4).join(' ').trim();
      }

      // Handle rating-only / textless reviews
      if (!text) {
        text = "(No written review)";
      }

      // Generate a unique ID for deduplication
      const reviewId = card.getAttribute('data-review-id') || 
                       `${name || 'Anon'}_${rating || 0}_${timestamp || ''}_${text.substring(0, 30)}`;

      if (seen.has(reviewId)) continue;
      seen.add(reviewId);

      newReviews.push({ text, rating, reviewer_name: name, timestamp });
    }

    return newReviews;
  }

  // ── Expand "More" buttons ─────────────────────────────────────────────────
  function expandMoreButtons() {
    const btns = document.querySelectorAll(MORE_BTN);
    for (const btn of btns) {
      try {
        btn.click();
      } catch (e) { /* ignore */ }
    }
  }

  // ── Smooth gradual scrolling to trigger lazy loading reliably ──────────────
  async function scrollPaneSmoothly(pane, distance = 1600, steps = 8, stepDelay = 60) {
    if (!pane) {
      window.scrollBy(0, 400);
      window.dispatchEvent(new Event('scroll', { bubbles: true }));
      return;
    }
    
    // Perform gradual step scrolling to mimic real user scroll interactions
    for (let i = 0; i < steps; i++) {
      pane.scrollBy(0, distance / steps);
      pane.dispatchEvent(new Event('scroll', { bubbles: true }));
      await sleep(stepDelay);
    }
    
    // Ensure we trigger the bottom boundary check
    const prevScrollTop = pane.scrollTop;
    pane.scrollTop = pane.scrollHeight;
    pane.dispatchEvent(new Event('scroll', { bubbles: true }));

    // Small wiggle up and down to trigger lazy loading if stuck
    if (pane.scrollTop === prevScrollTop) {
      pane.scrollTop = pane.scrollHeight - 150;
      pane.dispatchEvent(new Event('scroll', { bubbles: true }));
      await sleep(80);
      pane.scrollTop = pane.scrollHeight;
      pane.dispatchEvent(new Event('scroll', { bubbles: true }));
    }
  }

  // ── Main scroll-and-collect loop ──────────────────────────────────────────
  async function scrollAndCollect(maxReviews, onProgress) {
    const allReviews = [];
    const seen = new Set();
    let noNewStreak = 0;
    let scrollIteration = 0;
    const MAX_NO_NEW_STREAK = 12;
    const MAX_SCROLLS = 300;

    // Ensure the Reviews tab is open!
    const clicked = openReviewsTab();
    if (clicked) {
      await sleep(2000); // Wait for the tab to switch and load content
    }

    let pane = findScrollPane();

    while (allReviews.length < maxReviews && scrollIteration < MAX_SCROLLS) {
      scrollIteration++;

      expandMoreButtons();

      let domCardCount = 0;
      for (const sel of CARD_SELECTORS) {
        const n = document.querySelectorAll(sel).length;
        if (n > domCardCount) domCardCount = n;
      }

      const newBatch = extractNewReviews(seen);
      allReviews.push(...newBatch);

      if (onProgress) {
        onProgress({
          stage: 'extracting',
          count: allReviews.length,
          target: maxReviews,
          scroll: scrollIteration,
          domCards: domCardCount,
        });
      }

      if (allReviews.length >= maxReviews) break;

      // Re-detect pane
      pane = findScrollPane();

      // Smooth scroll the pane to trigger next batch loading
      await scrollPaneSmoothly(pane, 2000, 6, 80);

      // Wait for dynamic content loading with retry/wait logic
      const waitResult = await waitForMoreContent(pane, domCardCount, 4000);

      if (!waitResult.success) {
        noNewStreak++;
        if (noNewStreak >= MAX_NO_NEW_STREAK) {
          break; // reached absolute end
        }
      } else {
        noNewStreak = 0;
      }

      await sleep(waitResult.success ? 400 : 800);
    }

    // Final sweep to collect any lazy-loaded cards
    const finalBatch = extractNewReviews(seen);
    allReviews.push(...finalBatch);

    return allReviews.slice(0, maxReviews);
  }

  // ── Javascript implementation of computeBatchSeverity ─────────────────────
  function computeBatchSeverityJS(results) {
    if (!results || results.length === 0) return { severity: "low", issue: "No reviews to evaluate." };
    
    const total = results.length;
    const negCount = results.filter(r => r.sentiment === 'negative').length;
    const ironyCount = results.filter(r => r.irony_flag).length;
    const negRatio = negCount / total;
    
    const aspectNeg = {};
    for (const r of results) {
      for (const [asp, sent] of Object.entries(r.aspects || {})) {
        if (sent === 'negative') {
          aspectNeg[asp] = (aspectNeg[asp] || 0) + 1;
        }
      }
    }
    
    let dominantAspect = null;
    let dominantCount = 0;
    for (const [asp, cnt] of Object.entries(aspectNeg)) {
      if (cnt > dominantCount) {
        dominantAspect = asp;
        dominantCount = cnt;
      }
    }
    
    const CRITICAL_KEYWORDS = /\b(insects?|cockroaches?|rats?|mice|mouse|rodents?|food.?poison|vomit|sick after|hospitali?z?e?d?|health inspector|health authorit|health department|harassment|assault|threat|illegal|arrested?|moulds?|molds?|sewage)\b/i;
    const hasCriticalKeyword = results.some(r => r.text && CRITICAL_KEYWORDS.test(r.text));
    
    if (hasCriticalKeyword || (negRatio >= 0.60 && ironyCount >= 2)) {
      return {
        severity: "critical",
        issue: `${Math.round(negRatio * 100)}% negative reviews` + 
               (hasCriticalKeyword ? " with critical health/safety keywords detected." : " with sarcasm detected.") +
               (dominantAspect ? ` Most affected: '${dominantAspect}' (${dominantCount} complaints).` : "")
      };
    }
    
    if (negRatio >= 0.60 || dominantCount >= 3) {
      const aspectMsg = dominantCount >= 3 ? ` '${dominantAspect}' repeatedly negative.` : "";
      return {
        severity: "high",
        issue: `${Math.round(negRatio * 100)}% of reviews are negative.${aspectMsg}`
      };
    }
    
    if (negRatio > 0.40) {
      return {
        severity: "medium",
        issue: `${Math.round(negRatio * 100)}% of reviews are negative.`
      };
    }
    
    return {
      severity: "low",
      issue: "Mostly positive feedback."
    };
  }

  // ── Send reviews to backend API using batch POST for large payloads ───────
  async function postBatches(reviews, placeName) {
    const BATCH_SIZE = 200;
    const allResults = [];
    
    for (let i = 0; i < reviews.length; i += BATCH_SIZE) {
      const batch = reviews.slice(i, i + BATCH_SIZE);
      const isFirstBatch = (i === 0);
      
      const resp = await fetch(`${API_BASE}/analyze/extension`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          query: placeName, 
          reviews: batch,
          clear_db: isFirstBatch
        }),
      });
      
      if (!resp.ok) {
        const txt = await resp.text().catch(() => '');
        throw new Error(`Batch API error ${resp.status}: ${txt || resp.statusText}`);
      }
      
      const data = await resp.json();
      if (Array.isArray(data.results)) {
        allResults.push(...data.results);
      }
    }

    const { severity, issue } = computeBatchSeverityJS(allResults);

    return { 
      query: placeName,
      total_scraped: allResults.length,
      overall_severity: severity,
      batch_issue: issue,
      results: allResults 
    };
  }

  // ── Listen for messages from popup ────────────────────────────────────────
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type === 'GET_PLACE_INFO') {
      openReviewsTab();
      const name = getPlaceName();
      const totalCount = getTotalReviewCount();
      let domCount = 0;
      for (const sel of CARD_SELECTORS) {
        const n = document.querySelectorAll(sel).length;
        if (n > domCount) domCount = n;
      }
      sendResponse({
        placeName: name,
        reviewCount: domCount,
        totalReviewCount: totalCount || domCount,
        url: window.location.href,
        isMapPage: window.location.href.includes('/maps/'),
      });
      return true;
    }

    if (msg.type === 'EXTRACT_REVIEWS') {
      const maxReviews = msg.maxReviews || 50;

      (async () => {
        try {
          const reviews = await scrollAndCollect(maxReviews, (progress) => {
            chrome.runtime.sendMessage({
              type: 'EXTRACTION_PROGRESS',
              ...progress,
            }).catch(() => {});
          });

          if (reviews.length === 0) {
            sendResponse({
              error: 'No reviews found. Make sure the Reviews tab is open on Google Maps and reviews are visible.',
            });
            return;
          }

          chrome.runtime.sendMessage({
            type: 'EXTRACTION_PROGRESS',
            stage: 'analyzing',
            count: reviews.length,
            target: maxReviews,
          }).catch(() => {});

          const placeName = getPlaceName();
          const result = await postBatches(reviews, placeName);

          sendResponse({ success: true, result, reviewCount: reviews.length });
        } catch (err) {
          sendResponse({ error: err.message });
        }
      })();

      return true;
    }
  });

})();
