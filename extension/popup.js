/**
 * popup.js — Extension Popup Controller (v3 — Production Ready)
 *
 * Handles popup events, health checking, message passing,
 * and rendering of the review analysis summary and breakdown.
 */
(() => {
  'use strict';

  const API_BASE = 'http://localhost:8000';

  // ── DOM refs ──────────────────────────────────────────────────────────────
  const $notMaps          = document.getElementById('notMaps');
  const $placeInfo        = document.getElementById('placeInfo');
  const $placeName        = document.getElementById('placeName');
  const $reviewCount      = document.getElementById('reviewCount');
  const $controls         = document.getElementById('controls');
  const $maxSlider        = document.getElementById('maxSlider');
  const $maxVal           = document.getElementById('maxVal');
  const $analyzeBtn       = document.getElementById('analyzeBtn');
  const $progressSection  = document.getElementById('progressSection');
  const $progressFill     = document.getElementById('progressFill');
  const $progressLabel    = document.getElementById('progressLabel');
  const $errorBox         = document.getElementById('errorBox');
  const $resultsSection   = document.getElementById('resultsSection');
  const $summaryCards     = document.getElementById('summaryCards');
  const $severityAlert    = document.getElementById('severityAlert');
  const $aspectsSection   = document.getElementById('aspectsSection');
  const $reviewList       = document.getElementById('reviewList');
  const $dashboardLink    = document.getElementById('dashboardLink');

  let infoPollInterval = null;

  // ── Slider binding ────────────────────────────────────────────────────────
  $maxSlider.addEventListener('input', () => {
    $maxVal.textContent = $maxSlider.value;
  });

  // ── Helpers ───────────────────────────────────────────────────────────────
  function showNotMaps() {
    $notMaps.style.display    = 'block';
    $placeInfo.style.display  = 'none';
    $controls.style.display   = 'none';
  }

  function showError(msg) {
    $errorBox.textContent = '❌ ' + msg;
    $errorBox.classList.add('active');
    $errorBox.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function hideError() {
    $errorBox.classList.remove('active');
  }

  function setProgress(pct, label) {
    $progressFill.style.width = Math.max(0, Math.min(100, pct)) + '%';
    $progressLabel.innerHTML  = label;
  }

  function starStr(rating) {
    if (rating == null || isNaN(rating)) return '—';
    const full = Math.min(5, Math.round(rating));
    return '★'.repeat(full) + '☆'.repeat(5 - full);
  }

  function resetButton() {
    $analyzeBtn.disabled     = false;
    $analyzeBtn.textContent  = '🚀 Analyze Reviews';
    init();
  }

  // ── Initialize ────────────────────────────────────────────────────────────
  async function init() {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.url || !tab.url.includes('/maps/')) {
        showNotMaps();
        return;
      }

      // Query GET_PLACE_INFO repeatedly to update name/count dynamically
      const updatePlaceInfo = () => {
        chrome.tabs.sendMessage(tab.id, { type: 'GET_PLACE_INFO' }, (resp) => {
          if (chrome.runtime.lastError || !resp) {
            return; // silent retry on next poll tick
          }

          // Do not overwrite UI updates if analysis is already running
          if ($analyzeBtn.disabled) return;

          $placeName.textContent = resp.placeName || 'Unknown Place';
          const maxCount = resp.totalReviewCount || resp.reviewCount || 500;

          // Only update slider values if the count is different or wasn't set
          if ($reviewCount.textContent !== String(maxCount)) {
            $reviewCount.textContent = maxCount;
            $maxSlider.max = maxCount;
            $maxSlider.value = maxCount;
            $maxVal.textContent = maxCount;
          }

          $placeInfo.style.display = 'block';
          $controls.style.display  = 'block';
        });
      };

      // Run immediately
      updatePlaceInfo();

      // Poll every 1000ms
      if (infoPollInterval) clearInterval(infoPollInterval);
      infoPollInterval = setInterval(updatePlaceInfo, 1000);

    } catch (e) {
      showNotMaps();
    }
  }

  // ── Listen for progress updates from content script ───────────────────────
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type !== 'EXTRACTION_PROGRESS') return;

    if (msg.stage === 'extracting') {
      const target = msg.target || 1;
      const pct    = Math.min(70, Math.round((msg.count / target) * 70));
      setProgress(
        pct,
        `<span class="emoji">🕷️</span> Extracting… ${msg.count} reviews found` +
        (msg.domCards ? ` (${msg.domCards} in DOM)` : '') +
        ` — scroll #${msg.scroll}`
      );
    } else if (msg.stage === 'analyzing') {
      setProgress(75, `<span class="emoji">🤖</span> Sending ${msg.count} reviews for AI analysis…`);
    }
  });

  // ── Analyze button ────────────────────────────────────────────────────────
  $analyzeBtn.addEventListener('click', async () => {
    if (infoPollInterval) {
      clearInterval(infoPollInterval);
      infoPollInterval = null;
    }
    hideError();
    $analyzeBtn.disabled    = true;
    $analyzeBtn.textContent = '⏳ Analyzing…';
    $progressSection.classList.add('active');
    $resultsSection.classList.remove('active');
    if ($dashboardLink) $dashboardLink.style.display = 'none';

    setProgress(2, '<span class="emoji">🔍</span> Starting review extraction…');

    try {
      // Check backend health
      try {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 6000);
        const health = await fetch(`${API_BASE}/health`, { signal: controller.signal });
        clearTimeout(timeoutId);

        const hData = await health.json();
        if (!hData.models_ready) {
          setProgress(5, '<span class="emoji">⏳</span> AI models loading…');
          for (let i = 0; i < 40; i++) {
            await new Promise(r => setTimeout(r, 3000));
            try {
              const innerController = new AbortController();
              const innerTimeoutId = setTimeout(() => innerController.abort(), 4000);
              const h2  = await fetch(`${API_BASE}/health`, { signal: innerController.signal });
              clearTimeout(innerTimeoutId);
              const h2d = await h2.json();
              if (h2d.models_ready) break;
            } catch (_) {}
            setProgress(5, `<span class="emoji">⏳</span> AI models loading… (${(i + 1) * 3}s)`);
          }
        }
      } catch (e) {
        showError(
          'Backend API not reachable at ' + API_BASE +
          '. Make sure the FastAPI application is running.'
        );
        resetButton();
        $progressSection.classList.remove('active');
        return;
      }

      setProgress(8, '<span class="emoji">🕷️</span> Scrolling page to collect reviews…');

      const [tab]      = await chrome.tabs.query({ active: true, currentWindow: true });
      const maxReviews = parseInt($maxSlider.value, 10);

      // Request extraction from content script
      chrome.tabs.sendMessage(
        tab.id,
        { type: 'EXTRACT_REVIEWS', maxReviews },
        async (resp) => {
          if (chrome.runtime.lastError) {
            showError(
              'Could not communicate with the Google Maps page. ' +
              'Reload the tab and try again, and verify the Reviews panel is open.'
            );
            resetButton();
            return;
          }

          if (!resp) {
            showError('No response from the page. Reload and try again.');
            resetButton();
            return;
          }

          if (resp.error) {
            showError(resp.error);
            resetButton();
            return;
          }

          if (resp.success && resp.result) {
            setProgress(100, '<span class="emoji">✅</span> Analysis complete!');
            displayResults(resp.result, resp.reviewCount);
            resetButton();
          } else {
            showError('Unexpected response from page. Please reload and retry.');
            resetButton();
          }
        }
      );

    } catch (err) {
      showError(err.message);
      resetButton();
    }
  });

  // ── Display analysis results ──────────────────────────────────────────────
  function displayResults(data, reviewCount) {
    $resultsSection.classList.add('active');
    if ($dashboardLink) {
      $dashboardLink.style.display = 'block';
      if (data && data.query) {
        $dashboardLink.href = `http://localhost:8501/?place=${encodeURIComponent(data.query)}`;
      } else {
        $dashboardLink.href = 'http://localhost:8501';
      }
    }

    const results = Array.isArray(data.results) ? data.results : [];
    const total   = results.length || reviewCount || 0;

    // Sentiment counts
    const posCount    = results.filter(r => r.sentiment === 'positive').length;
    const negCount    = results.filter(r => r.sentiment === 'negative').length;
    const neutCount   = results.filter(r => r.sentiment === 'neutral').length;
    const ironyCount  = results.filter(r => r.irony_flag).length;
    const botCount    = results.filter(r => r.bot_flag).length;

    // Average rating
    const rated     = results.filter(r => r.rating != null && !isNaN(r.rating));
    const avgRating = rated.length
      ? (rated.reduce((s, r) => s + r.rating, 0) / rated.length).toFixed(1)
      : null;

    // Summary cards
    $summaryCards.innerHTML = `
      <div class="summary-card">
        <div class="label">Total</div>
        <div class="value" style="color:#7c4dff">${total}</div>
      </div>
      <div class="summary-card">
        <div class="label">Positive</div>
        <div class="value" style="color:#00e676">${posCount}</div>
      </div>
      <div class="summary-card">
        <div class="label">Neutral</div>
        <div class="value" style="color:#ffd600">${neutCount}</div>
      </div>
      <div class="summary-card">
        <div class="label">Negative</div>
        <div class="value" style="color:#ff1744">${negCount}</div>
      </div>
      <div class="summary-card">
        <div class="label">Avg ★</div>
        <div class="value" style="color:#ffab40">${avgRating !== null ? avgRating : '—'}</div>
      </div>
      <div class="summary-card">
        <div class="label">Irony</div>
        <div class="value" style="color:#ffd600">${ironyCount}</div>
      </div>
      <div class="summary-card">
        <div class="label">Bot Flags</div>
        <div class="value" style="color:#ff9100">${botCount}</div>
      </div>
    `;

    // Mini sentiment bar
    if (total > 0) {
      const posPct  = Math.round((posCount  / total) * 100);
      const negPct  = Math.round((negCount  / total) * 100);
      const neutPct = 100 - posPct - negPct;
      const bar = document.getElementById('sentimentBar');
      if (bar) {
        bar.innerHTML = `
          <div class="sent-bar-seg pos"  style="width:${posPct}%" title="Positive ${posPct}%"></div>
          <div class="sent-bar-seg neut" style="width:${neutPct}%" title="Neutral ${neutPct}%"></div>
          <div class="sent-bar-seg neg"  style="width:${negPct}%" title="Negative ${negPct}%"></div>
        `;
        document.getElementById('sentimentBarLabels').innerHTML =
          `<span style="color:#00e676">▪ ${posPct}% pos</span>` +
          `<span style="color:#ffd600">▪ ${neutPct}% neu</span>` +
          `<span style="color:#ff1744">▪ ${negPct}% neg</span>`;
      }
    }

    // Severity alert
    const sev    = (data.overall_severity || 'low').toLowerCase();
    const sevMsg = data.batch_issue || 'No major issues detected.';
    $severityAlert.className = 'severity-alert ' + sev;
    $severityAlert.innerHTML = `<b>Severity: ${sev.toUpperCase()}</b> — ${sevMsg}`;

    // Aspect breakdown
    if ($aspectsSection) {
      const aspectCounts = {};
      for (const rev of results) {
        for (const [asp, aspSent] of Object.entries(rev.aspects || {})) {
          if (!aspectCounts[asp]) aspectCounts[asp] = { positive: 0, neutral: 0, negative: 0 };
          const s = (aspSent || 'neutral').toLowerCase();
          if (aspectCounts[asp][s] !== undefined) aspectCounts[asp][s]++;
        }
      }
      const aspects = Object.entries(aspectCounts);
      if (aspects.length > 0) {
        $aspectsSection.style.display = 'block';
        let html = '<div class="aspects-title">📊 Aspect Breakdown</div>';
        html += '<div class="aspects-grid">';
        for (const [asp, counts] of aspects.sort((a, b) => {
          const ta = a[1].positive + a[1].neutral + a[1].negative;
          const tb = b[1].positive + b[1].neutral + b[1].negative;
          return tb - ta;
        })) {
          const tot    = counts.positive + counts.neutral + counts.negative || 1;
          const posPct = Math.round((counts.positive / tot) * 100);
          const negPct = Math.round((counts.negative / tot) * 100);
          const dominant = counts.positive >= counts.negative ? 'pos' : 'neg';
          html += `
            <div class="aspect-chip ${dominant}">
              <span class="asp-name">${asp}</span>
              <span class="asp-bar">
                <span class="asp-pos" style="width:${posPct}%"></span>
                <span class="asp-neg" style="width:${negPct}%"></span>
              </span>
              <span class="asp-stat">${counts.positive}↑ ${counts.negative}↓</span>
            </div>`;
        }
        html += '</div>';
        $aspectsSection.innerHTML = html;
      } else {
        $aspectsSection.style.display = 'none';
      }
    }

    // Review list (virtual cap at 50 items for memory safety)
    $reviewList.innerHTML = '';
    const displayResults_ = results.slice(0, 50);
    const frag = document.createDocumentFragment();

    for (const rev of displayResults_) {
      const sent = (rev.sentiment || 'neutral').toLowerCase();
      const sev_ = (rev.severity_level || 'low').toLowerCase();

      let tagsHtml = `<span class="tag ${sent}">${sent}</span>`;
      tagsHtml    += `<span class="tag severity">${sev_}</span>`;
      if (rev.irony_flag) tagsHtml += '<span class="tag irony">🎭 irony</span>';
      if (rev.bot_flag)   tagsHtml += '<span class="tag bot">🤖 bot</span>';
      for (const [asp, aspSent] of Object.entries(rev.aspects || {})) {
        const as = (aspSent || 'neutral').toLowerCase();
        tagsHtml += `<span class="tag ${as}">● ${asp}</span>`;
      }

      const ratingNum = parseFloat(rev.rating);
      const ratingDisplay = !isNaN(ratingNum) ? starStr(ratingNum) : '—';

      const item = document.createElement('div');
      item.className = `review-item ${sent}`;
      item.innerHTML = `
        <div class="top">
          <span class="name">${escHtml(rev.reviewer_name || 'Anonymous')}</span>
          <span class="stars">${ratingDisplay}</span>
        </div>
        ${rev.timestamp ? `<div class="rev-time">${escHtml(rev.timestamp)}</div>` : ''}
        <div class="text">${escHtml((rev.text || '').substring(0, 220))}${(rev.text || '').length > 220 ? '…' : ''}</div>
        <div class="tags">${tagsHtml}</div>
      `;
      frag.appendChild(item);
    }

    $reviewList.appendChild(frag);

    if (results.length > 50) {
      const note = document.createElement('div');
      note.className = 'more-note';
      note.textContent = `+ ${results.length - 50} more reviews — open the dashboard for full analysis.`;
      $reviewList.appendChild(note);
    }
  }

  // ── Escape HTML to prevent XSS from review content ───────────────────────
  function escHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // ── Init on popup open ────────────────────────────────────────────────────
  init();
})();
