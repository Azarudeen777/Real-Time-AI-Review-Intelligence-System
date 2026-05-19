"""
alerts.py — SMTP Email Alert System
Sends an HTML email when severity_level == 'critical'.
Reads credentials from .env (SMTP_EMAIL, SMTP_PASSWORD, ALERT_RECIPIENT).
"""
import os
import ssl
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from typing import List, Dict

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

SMTP_EMAIL       = os.getenv("SMTP_EMAIL", "")
SMTP_PASSWORD    = os.getenv("SMTP_PASSWORD", "")
ALERT_RECIPIENT  = os.getenv("ALERT_RECIPIENT", SMTP_EMAIL)
SMTP_HOST        = "smtp.gmail.com"
SMTP_PORT        = 465   # SSL


def _build_html(
    place: str,
    issue: str,
    sample_reviews: List[Dict],
    timestamp: str,
) -> str:
    """Build a styled HTML email body."""
    rows = ""
    for rev in sample_reviews[:5]:   # include up to 5 sample reviews
        text = rev.get("text", "")[:300].replace("<", "&lt;").replace(">", "&gt;")
        rating  = rev.get("rating", "N/A")
        sentiment = rev.get("sentiment", "N/A")
        rows += f"""
        <tr>
          <td style="padding:8px;border:1px solid #e0e0e0">{text}</td>
          <td style="padding:8px;border:1px solid #e0e0e0;text-align:center">{rating}</td>
          <td style="padding:8px;border:1px solid #e0e0e0;text-align:center;
                     color:{'#e53935' if sentiment=='negative' else '#43a047'}">{sentiment}</td>
        </tr>"""

    return f"""
    <html><body style="font-family:Arial,sans-serif;color:#333;margin:0;padding:0">
      <div style="background:#c62828;padding:20px;text-align:center">
        <h1 style="color:#fff;margin:0">🚨 CRITICAL ALERT — Review Analysis System</h1>
      </div>
      <div style="padding:24px">
        <h2 style="color:#c62828">Issue Detected for: <em>{place}</em></h2>
        <p style="background:#fce4ec;border-left:4px solid #c62828;padding:12px;border-radius:4px">
          {issue}
        </p>
        <p><strong>Detected at:</strong> {timestamp}</p>

        <h3>Sample Reviews</h3>
        <table style="width:100%;border-collapse:collapse;font-size:14px">
          <thead>
            <tr style="background:#c62828;color:#fff">
              <th style="padding:8px;text-align:left">Review</th>
              <th style="padding:8px">Rating</th>
              <th style="padding:8px">Sentiment</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>

        <hr style="margin-top:32px;border:none;border-top:1px solid #eee">
        <p style="font-size:12px;color:#999">
          Sent by the Real-Time AI Review Analysis System &mdash; Do not reply.
        </p>
      </div>
    </body></html>"""


def send_critical_alert(
    place: str,
    issue: str,
    sample_reviews: List[Dict],
) -> bool:
    """
    Send a critical alert email via Gmail SMTP over SSL.
    Returns True on success, False on failure.
    """
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        logger.warning("⚠️  Email credentials not configured — alert skipped.")
        return False

    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"🚨 CRITICAL: Review Alert for '{place}'"
    msg["From"]    = SMTP_EMAIL
    msg["To"]      = ALERT_RECIPIENT

    html = _build_html(place, issue, sample_reviews, timestamp)
    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx) as server:
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, ALERT_RECIPIENT, msg.as_string())
        logger.info(f"✅ Critical alert email sent to {ALERT_RECIPIENT} for '{place}'.")
        return True
    except smtplib.SMTPAuthenticationError:
        logger.error("❌ Email auth failed — check SMTP_EMAIL / SMTP_PASSWORD in .env")
    except Exception as exc:
        logger.error(f"❌ Email send failed: {exc}")
    return False
