"""
lambda/email_service.py — Monthly Recap Email Notification Service

Formats and sends monthly performance summaries via AWS SES.
Supports multi-recipient dispatch, user notification preferences,
and dark-themed fintech HTML templates with plaintext fallbacks.
"""

from __future__ import annotations

import calendar
import logging
import os
import re
from datetime import datetime, date, timedelta
from decimal import Decimal
from email.message import EmailMessage
from typing import Any
from uuid import uuid4

import boto3
from botocore.exceptions import ClientError
from observability import instrument_table

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_FROM_EMAIL = "notifications@roastfolio.app"


def is_valid_email(email: str | None) -> bool:
    if not email or not isinstance(email, str):
        return False
    return bool(EMAIL_REGEX.match(email.strip()))


def normalize_email(email: str | None) -> str:
    return str(email or "").strip().lower()


def get_recipient_emails(user_profile: dict | None, include_default: bool = True) -> list[str]:
    """
    Compile a deduplicated list of notification emails for a user.
    Includes the user's primary account email (if include_default)
    plus any additional notification emails from settings.
    """
    if not user_profile or not isinstance(user_profile, dict):
        return []

    recipients: list[str] = []
    seen: set[str] = set()

    primary = normalize_email(user_profile.get("email"))
    if is_valid_email(primary):
        if include_default:
            recipients.append(primary)
        seen.add(primary)

    settings = user_profile.get("settings") or {}
    additional = settings.get("notificationEmails") or []
    if isinstance(additional, list):
        for raw in additional:
            addr = normalize_email(raw)
            if is_valid_email(addr) and addr not in seen:
                recipients.append(addr)
                seen.add(addr)

    return recipients


def _fmt_pct(value: Any, show_sign: bool = True) -> str:
    if value in (None, ""):
        return "No data"
    try:
        num = float(value)
        sign = "+" if (show_sign and num > 0) else ""
        return f"{sign}{num:.2f}%"
    except (ValueError, TypeError):
        return "No data"


def _fmt_money(value: Any, currency: str = "PLN", show_sign: bool = True) -> str:
    if value in (None, ""):
        return f"0 {currency}"
    try:
        num = round(float(value))
        sign = "+" if (show_sign and num > 0) else ""
        return f"{sign}{num:,} {currency}".replace(",", "\u00a0")
    except (ValueError, TypeError):
        return f"0 {currency}"


def _period_display(period: str | None) -> str:
    if not period or not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", str(period)):
        return "Monthly Recap"
    try:
        dt = datetime.strptime(f"{period}-01", "%Y-%m-%d")
        return dt.strftime("%B %Y")
    except ValueError:
        return str(period)


def _color_for_value(value: Any, positive: str = "#4ade80", negative: str = "#f87171", neutral: str = "#94a3b8") -> str:
    try:
        val = float(value)
        if val > 0:
            return positive
        elif val < 0:
            return negative
        return neutral
    except (ValueError, TypeError):
        return neutral


def _fmt_compact_money(val: Any) -> str:
    """Format nominal change compactly for calendar cells (e.g. +9.9k, -15k, +374)."""
    try:
        f = float(val or 0.0)
    except (ValueError, TypeError):
        return "\u2014"
    if abs(f) < 0.01:
        return "0"
    sign = "+" if f > 0 else "-"
    abs_f = abs(f)
    if abs_f >= 1_000_000:
        return f"{sign}{abs_f / 1_000_000:.1f}M"
    if abs_f >= 10_000:
        return f"{sign}{abs_f / 1_000:.0f}k"
    if abs_f >= 1_000:
        return f"{sign}{abs_f / 1_000:.1f}k"
    return f"{sign}{abs_f:.0f}"


# ---------------------------------------------------------------------------
# Narrative sentence generators
# ---------------------------------------------------------------------------

def _generate_journey_narrative(
    portfolio_pct: float | None,
    benchmark_pct: float | None,
    benchmark_id: str,
) -> str:
    """Return a one-sentence editorial about the benchmark comparison."""
    if portfolio_pct is None or benchmark_pct is None:
        return "Your portfolio journey through the month."
    try:
        p = float(portfolio_pct)
        b = float(benchmark_pct)
    except (ValueError, TypeError):
        return "Your portfolio journey through the month."
    diff = p - b
    diff_str = f"{abs(diff):.2f}pp"
    if diff > 0:
        if p >= 0 and b < 0:
            return f"You stayed positive while {benchmark_id} turned negative \u2014 beating it by {diff_str}."
        if p < 0:
            return f"A difficult month, but you weathered it better than {benchmark_id} by {diff_str}."
        return f"You beat {benchmark_id} by {diff_str} \u2014 the green line tells the story."
    elif diff < 0:
        if p > 0 and b < 0:
            return f"Both you and {benchmark_id} stayed positive this month. The market edged you by {diff_str}."
        if p < 0 and b >= 0:
            return f"A tough month. {benchmark_id} held positive territory while you dipped \u2014 trailing by {diff_str}."
        return f"The market ran harder this month \u2014 {benchmark_id} outpaced you by {diff_str}."
    return f"You matched {benchmark_id} exactly this month."


_EXCHANGE_SUFFIX_RE = re.compile(r"\.[A-Za-z]+$")
_PAREN_TICKER_RE = re.compile(r"\s*\([A-Za-z0-9_.-]+\)\s*$")
_CORPORATE_SUFFIXES_RE = re.compile(
    r"(?:[\s,]+|\s+)"
    r"(?:spółka\s+z\s*o\.?\s*o\.?|sp\.\s*z\s*o\.?\s*o\.?|z\s*o\.?\s*o\.?|sp\.\s*k\.?|sp\.\s*j\.?|s\.?\s*k\.?\s*a\.?|s\.?\s*a\.?|ltd\.?|limited|inc\.?|incorporated|corp\.?|corporation|co\.?|company|llc|l\.l\.c\.|plc|p\.l\.c\.|ag|a\.g\.|gmbh|se|s\.e\.|n\.v\.|b\.v\.)"
    r"[\s.]*$",
    re.IGNORECASE,
)
# Imported broker labels such as "CDPROJEKT (CDR)" lose the brand spelling, so it is set here.
_BRAND_NAMES = {"CDR.WA": "CD Projekt RED", "CDPROJEKT": "CD Projekt RED"}


def _clean_ticker(ticker: str | None) -> str:
    if not ticker:
        return ""
    t = str(ticker).strip()
    return _EXCHANGE_SUFFIX_RE.sub("", t).strip().upper()


def _resolve_holding_display_name(name: str | None, ticker: str | None = None, max_length: int = 15) -> str:
    brand = _BRAND_NAMES.get(str(ticker or "").strip().upper())
    if brand:
        return brand
    c_ticker = _clean_ticker(ticker or "")
    raw = (name or "").strip()
    if not raw:
        return c_ticker

    if not c_ticker and _EXCHANGE_SUFFIX_RE.search(raw):
        c_ticker = _clean_ticker(raw)

    if _clean_ticker(raw) == c_ticker:
        return c_ticker

    s = _PAREN_TICKER_RE.sub("", raw).strip()
    s = _CORPORATE_SUFFIXES_RE.sub("", s).strip()
    s = re.sub(r"[,.\s\-]+$", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip()

    brand = _BRAND_NAMES.get(s.replace(" ", "").upper())
    if brand:
        return brand
    if not s or _clean_ticker(s) == c_ticker:
        return c_ticker or s

    if s.isupper():
        words = s.split(" ")
        s = " ".join(w.capitalize() if len(w) > 3 else w for w in words)

    if len(s) <= max_length:
        return s
    return c_ticker or s


def _clean_holding_name(name: str, ticker: str = "") -> str:
    """Trim corporate suffixes, parenthesized tickers, and enforce length <= 15."""
    return _resolve_holding_display_name(name, ticker)



def _generate_calendar_narrative(best_day: dict | None, worst_day: dict | None) -> str:
    """Return a one-sentence editorial about the best/worst trading day."""
    if not best_day and not worst_day:
        return "Every day in the calendar tells part of the story."
    best_date = ""
    best_pct_str = ""
    if best_day:
        raw_date = str(best_day.get("date") or "")
        try:
            best_date = datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%b %d")
        except ValueError:
            best_date = raw_date[5:] if len(raw_date) >= 7 else raw_date
        try:
            bp = float(best_day.get("change_pct") or 0.0)
            best_pct_str = f"+{bp:.1f}%"
        except (ValueError, TypeError):
            best_pct_str = ""
    worst_date = ""
    if worst_day:
        raw_date = str(worst_day.get("date") or "")
        try:
            worst_date = datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%b %d")
        except ValueError:
            worst_date = raw_date[5:] if len(raw_date) >= 7 else raw_date
    if best_date and worst_date:
        suffix = f" \u2014 a {best_pct_str} gain in one session." if best_pct_str else "."
        return f"Your best day was {best_date}{suffix} Your worst? {worst_date}. But you kept going."
    if best_date:
        suffix = f" \u2014 {best_pct_str} in a single session." if best_pct_str else "."
        return f"Your standout day was {best_date}{suffix}"
    if worst_date:
        return f"A challenging month \u2014 {worst_date} was the hardest day."
    return "Every day in the calendar tells part of the story."


def _generate_mover_narrative(carry: dict | None, anchor: dict | None, hide_cash: bool) -> str:
    """Return a one-sentence editorial about the carry and anchor assets."""
    if not carry and not anchor:
        return "Every holding played a role this month."
    c_ticker = _resolve_holding_display_name(carry.get("name"), carry.get("ticker")) if carry else None
    a_ticker = _resolve_holding_display_name(anchor.get("name"), anchor.get("ticker")) if anchor else None
    if c_ticker and a_ticker:
        if not hide_cash:
            c_pln = carry.get("net_contribution_pln")
            a_pln = anchor.get("net_contribution_pln")
            if c_pln is not None and a_pln is not None:
                try:
                    c_str = _fmt_compact_money(float(c_pln))
                    a_str = _fmt_compact_money(float(a_pln))
                    return f"{c_ticker} carried you ({c_str} PLN). {a_ticker} held you back ({a_str} PLN)."
                except (ValueError, TypeError):
                    pass
        return f"{c_ticker} carried you this month. {a_ticker} was the drag."
    if c_ticker:
        return f"{c_ticker} was the engine that drove your returns this month."
    if a_ticker:
        return f"{a_ticker} was the month\u2019s heaviest drag on your portfolio."
    return "Every holding played a role this month."


def _generate_global_narrative(
    portfolio_pct: float | None,
    msci_pct: float | None,
) -> str:
    """Return a one-sentence editorial about performance vs the global market."""
    if portfolio_pct is None or msci_pct is None:
        return "Here\u2019s how the world\u2019s markets fared this month."
    try:
        p = float(portfolio_pct)
        m = float(msci_pct)
    except (ValueError, TypeError):
        return "Here\u2019s how the world\u2019s markets fared this month."
    diff = p - m
    diff_str = f"{abs(diff):.2f}pp"
    if abs(diff) < 0.05:
        return "You matched the global market \u2014 pacing neck and neck with the MSCI World benchmark."
    if diff > 0:
        if p >= 0 and m < 0:
            return f"You outpaced the entire global market \u2014 staying positive while MSCI World slipped ({diff_str} alpha)."
        if p < 0:
            return f"You held up better than the global market \u2014 weathering the drop {diff_str} above MSCI World."
        return f"You outpaced the global market by {diff_str} \u2014 beating MSCI World this month."
    if p < 0 and m >= 0:
        return f"The global market held positive territory while you dipped \u2014 trailing MSCI World by {diff_str}."
    if p >= 0:
        return f"A positive month, but the global market ran faster \u2014 MSCI World beat you by {diff_str}."
    return f"A tough month. The global pullback weighed on you more than MSCI World by {diff_str}."


# ---------------------------------------------------------------------------
# Chapter header helper
# ---------------------------------------------------------------------------

def _chapter_header(eyebrow: str, title: str, narrative: str) -> str:
    """Render the eyebrow + chapter title + narrative sentence block."""
    return (
        '<div style="font-size: 10px; font-weight: 800; letter-spacing: 1.5px; text-transform: uppercase; color: #64748b; margin-bottom: 10px;">'
        + eyebrow
        + '</div>'
        + '<div style="font-size: 26px; font-weight: 800; color: #ffffff; margin-bottom: 8px; letter-spacing: -0.5px; line-height: 1.2;">'
        + title
        + '</div>'
        + '<div style="font-size: 14px; color: #94a3b8; margin-bottom: 22px; line-height: 1.6;">'
        + narrative
        + '</div>'
    )


def _chapter_separator() -> str:
    """Full-bleed thin horizontal rule between chapters."""
    return "\n    <!-- Chapter separator -->\n    <tr><td bgcolor=\"#07091A\" style=\"padding: 0; background-color: #07091A;\"><div style=\"height: 1px; background-color: #1a2540; margin: 0;\"></div></td></tr>"


# ---------------------------------------------------------------------------
# Journey chart (wrapped style)
# ---------------------------------------------------------------------------

def _render_journey_chart(
    journey: dict,
    benchmark_id: str = "WIG",
    period: str = "",
    benchmark_return_pct: float | None = None,
    portfolio_twr_pct: float | None = None,
) -> tuple[str, str]:
    """Render inline image chart using QuickChart.io comparing daily portfolio return vs benchmark return."""
    import urllib.parse
    import json
    import re

    raw_points = journey.get("points") or []
    if len(raw_points) < 2:
        return "", ""

    parsed_points = []
    for pt in raw_points:
        date_str = str(pt.get("date") or "")
        try:
            p_val = float(pt.get("portfolio_pct") or 0.0)
        except (ValueError, TypeError):
            p_val = 0.0
        try:
            b_val = float(pt.get("benchmark_pct") or 0.0)
        except (ValueError, TypeError):
            b_val = 0.0
        parsed_points.append({"date": date_str, "p": p_val, "b": b_val})

    if re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
        month_pts = [pt for pt in parsed_points if pt["date"].startswith(period)]
        if len(month_pts) >= 2:
            parsed_points = month_pts
    elif parsed_points:
        first_ym = parsed_points[0]["date"][:7]
        if parsed_points[-1]["date"][:7] != first_ym:
            month_pts = [pt for pt in parsed_points if pt["date"][:7] == first_ym]
            if len(month_pts) >= 2:
                parsed_points = month_pts

    n = len(parsed_points)
    if n < 2:
        return "", ""

    labels = []
    p_vals = []
    b_vals = []
    for pt in parsed_points:
        labels.append(pt["date"])
        p_vals.append(pt["p"])
        b_vals.append(pt["b"])

    last_pt = parsed_points[-1]
    p_last = float(portfolio_twr_pct) if portfolio_twr_pct is not None else last_pt["p"]
    b_last = float(benchmark_return_pct) if benchmark_return_pct is not None else last_pt["b"]
    p_sign = "+" if p_last > 0 else ""
    b_sign = "+" if b_last > 0 else ""
    p_last_str = f"{p_sign}{p_last:.2f}%"
    b_last_str = f"{b_sign}{b_last:.2f}%"
    diff = p_last - b_last
    diff_sign = "+" if diff > 0 else ""
    diff_str = f"{diff_sign}{diff:.2f}%"

    p_col = "#4ade80" if p_last >= 0 else "#f87171"
    if p_last >= 0:
        bg_col = "getGradientFillHelper('vertical', ['rgba(74,222,128,0.3)', 'rgba(74,222,128,0.0)'])"
    else:
        bg_col = "getGradientFillHelper('vertical', ['rgba(248,113,113,0.0)', 'rgba(248,113,113,0.3)'])"

    all_vals = p_vals + b_vals
    max_val = max(max(all_vals), 0.0)
    min_val = min(min(all_vals), 0.0)
    ticks_list = []
    if max_val > 0:
        ticks_list.append(round(max_val, 2))
    ticks_list.append(0)
    if min_val < 0:
        ticks_list.append(round(min_val, 2))
    
    n_pts = len(labels)
    labels_display = [""] * n_pts
    if n_pts > 0:
        labels_display[0] = str(int(labels[0][-2:]))
        labels_display[-1] = str(int(labels[-1][-2:]))
        
        idx_8 = -1
        for i, date_str in enumerate(labels):
            if int(date_str[-2:]) >= 8 and i != 0 and i != n_pts - 1:
                idx_8 = i
                break
        if idx_8 != -1:
            labels_display[idx_8] = str(int(labels[idx_8][-2:]))
            
        idx_15 = -1
        for i, date_str in enumerate(labels):
            if int(date_str[-2:]) >= 15 and i != 0 and i != n_pts - 1 and i != idx_8:
                idx_15 = i
                break
        if idx_15 != -1:
            labels_display[idx_15] = str(int(labels[idx_15][-2:]))

    try:
        month_name = datetime.strptime(labels[0][:10], "%Y-%m-%d").strftime("%B")
    except Exception:
        month_name = ""

    chart_config = {
        "type": "line",
        "data": {
            "labels": labels_display,
            "datasets": [
                {
                    "data": p_vals,
                    "borderColor": p_col,
                    "backgroundColor": bg_col,
                    "fill": True,
                    "borderWidth": 2,
                    "pointRadius": 0,
                    "lineTension": 0.1
                },
                {
                    "data": b_vals,
                    "borderColor": "#a78bfa",
                    "borderWidth": 1.5,
                    "borderDash": [4, 4],
                    "fill": False,
                    "pointRadius": 0,
                    "lineTension": 0.1
                }
            ]
        },
        "options": {
            "legend": {"display": False},
            "defaultFontFamily": "'Inter', 'Helvetica Neue', Helvetica, Arial, sans-serif",
            "scales": {
                "xAxes": [{
                    "display": True,
                    "gridLines": {"display": False, "drawBorder": False},
                    "ticks": {
                        "fontColor": "#64748b",
                        "fontSize": 10,
                        "autoSkip": False,
                        "maxRotation": 0
                    },
                    "scaleLabel": {
                        "display": True if month_name else False,
                        "labelString": month_name,
                        "fontColor": "#64748b",
                        "fontSize": 11,
                        "fontStyle": "bold",
                        "padding": {"top": 4}
                    }
                }],
                "yAxes": [{
                    "display": True,
                    "gridLines": {"display": False, "drawBorder": False},
                    "ticks": {
                        "fontColor": "#64748b",
                        "fontSize": 10,
                        "callback": "function(value) { return value + '%'; }"
                    },
                    "afterBuildTicks": f"function(scale) {{ scale.ticks = {json.dumps(ticks_list)}; return scale.ticks; }}"
                }]
            },
            "layout": {
                "padding": {"left": 0, "right": 10, "top": 10, "bottom": 0}
            },
            "annotation": {
                "annotations": [{
                    "type": "line",
                    "mode": "horizontal",
                    "scaleID": "y-axis-0",
                    "value": 0,
                    "borderColor": "#1e293b",
                    "borderWidth": 1,
                    "borderDash": [4, 4]
                }]
            }
        }
    }

    raw_json = json.dumps(chart_config)
    js_config = re.sub(r'"(function\([^)]*\)\s*\{.*?\})"', r'\1', raw_json)
    js_config = re.sub(r'"(getGradientFillHelper\([^)]*\))"', r'\1', js_config)

    encoded_config = urllib.parse.quote(js_config)
    img_src = f"https://quickchart.io/chart?w=516&h=180&format=png&bkg=transparent&c={encoded_config}"

    if diff > 0:
        badge_bg = "#143828"
        badge_border = "#1f6b45"
        badge_color = "#4ade80"
        badge_text = f"BEAT BY {diff_str}"
    elif diff < 0:
        badge_bg = "#38191e"
        badge_border = "#75242d"
        badge_color = "#f87171"
        badge_text = f"BEHIND BY {abs(diff):.2f}%"
    else:
        badge_bg = "#1e293b"
        badge_border = "#334155"
        badge_color = "#94a3b8"
        badge_text = "MATCHED"

    legend_html = (
        '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" style="margin-bottom: 20px;">'
        '<tr><td>'
        f'<span style="display:inline-block;width:10px;height:10px;border-radius:2px;background-color:{p_col};vertical-align:middle;margin-right:6px;"></span>'
        f'<span style="font-size:12px;color:#94a3b8;vertical-align:middle;">Portfolio</span>'
        f'<strong style="font-size:13px;color:{p_col};margin-left:4px;vertical-align:middle;">{p_last_str}</strong>'
        '&nbsp;&nbsp;'
        f'<span style="font-size:12px;color:#94a3b8;vertical-align:middle;">vs {benchmark_id}</span>'
        f'<strong style="font-size:13px;color:#a78bfa;margin-left:4px;vertical-align:middle;">{b_last_str}</strong>'
        '</td>'
        f'<td align="right" valign="middle" style="padding-left:8px;"><span style="display:inline-block;white-space:nowrap;background-color:{badge_bg};border:1px solid {badge_border};color:{badge_color};padding:4px 10px;border-radius:20px;font-size:11px;font-weight:800;letter-spacing:0.5px;">{badge_text}</span></td>'
        '</tr></table>'
    )

    narrative = _generate_journey_narrative(p_last, b_last, benchmark_id)
    chapter_hdr = _chapter_header("RETURNS, SIDE BY SIDE", "The journey.", narrative)

    html_block = (
        "\n    <!-- Chapter 2: Journey Chart (QuickChart Image) -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 40px 32px 36px; background-color: #07091A;\">"
        + chapter_hdr
        + legend_html
        + f'<img src="{img_src}" alt="Journey Chart" width="100%" style="display:block; max-width: 516px; margin: 0 auto; border: 0;" />'
        + "\n      </td>\n    </tr>"
    )

    text_block = f"\u2022 Cumulative Journey: Portfolio {p_last_str} vs {benchmark_id} {b_last_str} ({diff_str})"
    return html_block, text_block



# ---------------------------------------------------------------------------
# Resolve daily moves fallback
# ---------------------------------------------------------------------------

def _resolve_daily_moves(wrap_document: dict) -> list[dict]:
    """Fallback to resolve or compute daily moves from snapshots table or journey points."""
    user_id = wrap_document.get("userId") or wrap_document.get("user_id") or ""
    if not user_id and "PK" in wrap_document:
        pk = str(wrap_document["PK"])
        if pk.startswith("USER#"):
            user_id = pk[5:]
    period = str(wrap_document.get("period") or "")
    if user_id and re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
        try:
            year, month = int(period[:4]), int(period[5:7])
            start_date = date(year, month, 1)
            next_m = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
            prev_day = (start_date - timedelta(days=1)).isoformat()
            last_day = (next_m - timedelta(days=1)).isoformat()

            import boto3 as _boto3
            from boto3.dynamodb.conditions import Key
            tbl_name = os.environ.get("SNAPSHOTS_TABLE", "roastfolio-snapshots")
            table = instrument_table(_boto3.resource("dynamodb").Table(tbl_name))
            resp = table.query(
                KeyConditionExpression=Key("userId").eq(user_id)
                & Key("sk").between(f"PORTFOLIO#summary#SNAPSHOT#{prev_day}", f"PORTFOLIO#summary#SNAPSHOT#{last_day}")
            )
            items = sorted(resp.get("Items", []), key=lambda x: x.get("sk", ""))
            if len(items) >= 2:
                moves = []
                for i in range(1, len(items)):
                    dt = items[i]["sk"].split("#")[-1]
                    if not dt.startswith(period):
                        continue
                    p_curr = float(items[i].get("portfolioValue") or 0)
                    p_prev = float(items[i - 1].get("portfolioValue") or 0)
                    diff = p_curr - p_prev
                    pct = (diff / p_prev * 100.0) if p_prev > 0 else 0.0
                    moves.append({"date": dt, "change_pln": diff, "change_pct": pct, "is_ath": False})
                if moves:
                    return moves
        except Exception as exc:
            print(f"_resolve_daily_moves snapshot query fallback error: {type(exc).__name__}")

    journey = wrap_document.get("journey") or {}
    points = journey.get("points") or []
    if len(points) >= 2:
        # Derive the period from first point if not directly available
        _period_filter = period if re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period) else (
            str(points[0].get("date") or "")[:7]
        )
        moves = []
        for i in range(1, len(points)):
            dt = str(points[i].get("date") or "")
            # Skip points that fall outside the audit month
            if _period_filter and not dt.startswith(_period_filter):
                continue
            pct_curr = float(points[i].get("portfolio_pct") or 0.0)
            pct_prev = float(points[i - 1].get("portfolio_pct") or 0.0)
            day_pct = pct_curr - pct_prev
            moves.append({"date": dt, "change_pln": 0.0, "change_pct": day_pct, "is_ath": False})
        return moves

    return []


# ---------------------------------------------------------------------------
# Calendar heatmap
# ---------------------------------------------------------------------------

def _render_calendar_heatmap(wrap_document: dict, hide_cash: bool = False) -> tuple[str, str]:
    """Render 7-column calendar heatmap with narrative header, no card box wrapper."""
    period = str(wrap_document.get("period") or "")
    if re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
        year, month = int(period[:4]), int(period[5:7])
    else:
        now = datetime.now()
        year, month = now.year, now.month

    daily_moves = wrap_document.get("daily_moves") or []
    if not daily_moves:
        daily_moves = _resolve_daily_moves(wrap_document)

    moves_by_day: dict[int, dict] = {}
    best_day = None
    worst_day = None

    for m in daily_moves:
        d_str = str(m.get("date") or "")
        try:
            day_num = int(d_str[8:10])
            moves_by_day[day_num] = m
            chg = float(m.get("change_pct") or 0.0)
            if best_day is None or chg > float(best_day.get("change_pct") or 0.0):
                best_day = m
            if worst_day is None or chg < float(worst_day.get("change_pct") or 0.0):
                worst_day = m
        except (ValueError, TypeError, IndexError):
            continue

    first_weekday, num_days = calendar.monthrange(year, month)

    weeks = []
    current_week: list = [None] * first_weekday
    for d in range(1, num_days + 1):
        current_week.append(d)
        if len(current_week) == 7:
            weeks.append(current_week)
            current_week = []
    if current_week:
        while len(current_week) < 7:
            current_week.append(None)
        weeks.append(current_week)

    headers = ["M", "T", "W", "T", "F", "S", "S"]
    header_cells = "".join(
        f'<th width="14.28%" style="padding: 4px 2px; font-size: 10px; font-weight: 700; color: #475569; text-align: center;">{h}</th>'
        for h in headers
    )

    rows_html = []
    for week in weeks:
        cells_html = []
        for d in week:
            if d is None:
                cells_html.append('<td width="14.28%" style="padding: 2px;"></td>')
            else:
                move = moves_by_day.get(d)
                if move and (move.get("change_pct") is not None or move.get("change_pln") is not None):
                    chg_val = float(move.get("change_pct") or 0.0)
                    chg_pln = float(move.get("change_pln") or 0.0)
                    sign = "+" if chg_val > 0 else ""
                    pct_str = f"{sign}{chg_val:.1f}%"
                    nom_str = _fmt_compact_money(chg_pln)

                    if chg_val > 0.05 or chg_pln > 1.0:
                        bg = "#132d1f"
                        border = "#1f6b45"
                        color = "#4ade80"
                        pct_color = "#86efac"
                        num_color = "#f0fdf4"
                    elif chg_val < -0.05 or chg_pln < -1.0:
                        bg = "#2e1115"
                        border = "#75242d"
                        color = "#f87171"
                        pct_color = "#fca5a5"
                        num_color = "#fff1f2"
                    else:
                        bg = "#141c30"
                        border = "#1e293b"
                        color = "#94a3b8"
                        pct_color = "#64748b"
                        num_color = "#f8fafc"

                    if hide_cash:
                        val_content = f'<div style="font-size:9px;font-weight:700;color:{color};margin-top:2px;line-height:1.1;">{pct_str}</div>'
                    else:
                        val_content = (
                            f'<div style="font-size:9px;font-weight:800;color:{color};margin-top:2px;line-height:1.1;">{nom_str}</div>'
                            f'<div style="font-size:7px;font-weight:500;color:{pct_color};margin-top:1px;line-height:1.1;">{pct_str}</div>'
                        )
                else:
                    bg = "#0f1624"
                    border = "#1a2540"
                    num_color = "#374151"
                    val_content = '<div style="font-size:9px;color:#374151;margin-top:2px;line-height:1.1;">&nbsp;</div>'

                ath_border = "border: 1px solid #f59e0b;" if (move and move.get("is_ath")) else f"border: 1px solid {border};"
                cell = (
                    f'<td width="14.28%" style="padding: 2px; text-align: center; vertical-align: top;">'
                    f'<div style="background-color:{bg};{ath_border}border-radius:5px;padding:4px 1px;min-height:40px;">'
                    f'<div style="font-size:10px;font-weight:700;color:{num_color};line-height:1.1;">{d}</div>'
                    + val_content
                    + "</div></td>"
                )
                cells_html.append(cell)
        rows_html.append(f"<tr>{''.join(cells_html)}</tr>")

    best_str = "\u2014"
    worst_str = "\u2014"

    if best_day and (best_day.get("change_pct") is not None or best_day.get("change_pln") is not None):
        b_dt = str(best_day.get("date") or "")[5:]
        b_val = float(best_day.get("change_pct") or 0.0)
        b_pln = float(best_day.get("change_pln") or 0.0)
        b_sign = "+" if b_val > 0 else ""
        if hide_cash or b_pln == 0:
            best_str = f"{b_dt} ({b_sign}{b_val:.2f}%)"
        else:
            best_str = f"{b_dt} (+{_fmt_money(b_pln, show_sign=False)} / {b_sign}{b_val:.2f}%)"

    if worst_day and (worst_day.get("change_pct") is not None or worst_day.get("change_pln") is not None):
        w_dt = str(worst_day.get("date") or "")[5:]
        w_val = float(worst_day.get("change_pct") or 0.0)
        w_pln = float(worst_day.get("change_pln") or 0.0)
        w_sign = "+" if w_val > 0 else ""
        if hide_cash or w_pln == 0:
            worst_str = f"{w_dt} ({w_sign}{w_val:.2f}%)"
        else:
            worst_str = f"{w_dt} ({_fmt_money(w_pln, show_sign=True)} / {w_sign}{w_val:.2f}%)"

    chips_html = ""
    if best_day or worst_day:
        chips_html = (
            '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" style="margin-top:18px;">'
            '<tr>'
            '<td style="padding-right:16px;">'
            '<div style="font-size:10px;font-weight:700;color:#4ade80;letter-spacing:0.5px;margin-bottom:2px;">&#9733; BEST DAY</div>'
            f'<div style="font-size:13px;font-weight:600;color:#f0fdf4;">{best_str}</div>'
            '</td>'
            '<td>'
            '<div style="font-size:10px;font-weight:700;color:#f87171;letter-spacing:0.5px;margin-bottom:2px;">&#9660; WORST DAY</div>'
            f'<div style="font-size:13px;font-weight:600;color:#fff1f2;">{worst_str}</div>'
            '</td>'
            '</tr></table>'
        )

    narrative = _generate_calendar_narrative(best_day, worst_day)
    chapter_hdr = _chapter_header("MOMENTS THAT MATTERED", "The milestones.", narrative)

    html_block = (
        "\n    <!-- Chapter 3: Calendar Heatmap -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 40px 32px 36px; background-color: #07091A;\">"
        + chapter_hdr
        + '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" style="table-layout: fixed;">'
        + f'<thead><tr>{header_cells}</tr></thead>'
        + f'<tbody>{"".join(rows_html)}</tbody>'
        + '</table>'
        + chips_html
        + "\n      </td>\n    </tr>"
    )

    text_block = f"\u2022 Calendar Highlights: Best day {best_str} | Worst day {worst_str}"
    return html_block, text_block


# ---------------------------------------------------------------------------
# Leader / Anchor - typographic left-border rows
# ---------------------------------------------------------------------------

def _render_leader_anchor(carry: dict | None, anchor: dict | None, hide_cash: bool) -> tuple[str, str]:
    """Render Who Moved Your Month as typographic left-border rows."""
    if not carry and not anchor:
        return "", ""

    leader_html = ""
    anchor_html = ""
    leader_text = "None"
    anchor_text = "None"

    if carry:
        raw_ticker = carry.get("ticker") or carry.get("name") or "\u2014"
        raw_name = carry.get("name") or raw_ticker
        display_name = _clean_holding_name(raw_name, raw_ticker)
        subtitle = raw_ticker if raw_ticker and raw_ticker != display_name else ""
        val_str = "---" if hide_cash else _fmt_money(carry.get("net_contribution_pln"), show_sign=True)
        note = carry.get("context_note") or ""
        leader_text = f"{display_name} ({val_str}) - {note}"
        note_html = f'<div style="font-size:12px;color:#64748b;font-style:italic;margin-top:4px;">{note}</div>' if note else ""
        subtitle_html = f'<div style="font-size:13px;color:#a7f3d0;margin:3px 0 6px;">{subtitle}</div>' if subtitle else '<div style="margin-top:6px;"></div>'
        leader_html = (
            '<div style="border-left:3px solid #4ade80;padding-left:16px;margin-bottom:24px;">'
            '<div style="font-size:10px;font-weight:800;letter-spacing:1px;color:#4ade80;margin-bottom:6px;">&#9650; MONTH LEADER</div>'
            f'<div style="font-size:22px;font-weight:800;color:#f0fdf4;line-height:1.1;">{display_name}</div>'
            + subtitle_html
            + f'<div style="font-size:18px;font-weight:700;color:#4ade80;">{val_str}</div>'
            + note_html
            + "</div>"
        )

    if anchor:
        raw_ticker = anchor.get("ticker") or anchor.get("name") or "\u2014"
        raw_name = anchor.get("name") or raw_ticker
        display_name = _clean_holding_name(raw_name, raw_ticker)
        subtitle = raw_ticker if raw_ticker and raw_ticker != display_name else ""
        val_str = "---" if hide_cash else _fmt_money(anchor.get("net_contribution_pln"), show_sign=True)
        note = anchor.get("context_note") or ""
        anchor_text = f"{display_name} ({val_str}) - {note}"
        note_html = f'<div style="font-size:12px;color:#64748b;font-style:italic;margin-top:4px;">{note}</div>' if note else ""
        subtitle_html = f'<div style="font-size:13px;color:#fecaca;margin:3px 0 6px;">{subtitle}</div>' if subtitle else '<div style="margin-top:6px;"></div>'
        anchor_html = (
            '<div style="border-left:3px solid #f87171;padding-left:16px;margin-bottom:8px;">'
            '<div style="font-size:10px;font-weight:800;letter-spacing:1px;color:#f87171;margin-bottom:6px;">&#9660; MONTH ANCHOR</div>'
            f'<div style="font-size:22px;font-weight:800;color:#fff1f2;line-height:1.1;">{display_name}</div>'
            + subtitle_html
            + f'<div style="font-size:18px;font-weight:700;color:#f87171;">{val_str}</div>'
            + note_html
            + "</div>"
        )

    narrative = _generate_mover_narrative(carry, anchor, hide_cash)
    chapter_hdr = _chapter_header("WHO MOVED YOUR MONTH", "The movers.", narrative)

    html_block = (
        "\n    <!-- Chapter 4: Who Moved Your Month -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 40px 32px 36px; background-color: #07091A;\">"
        + chapter_hdr
        + leader_html
        + anchor_html
        + "\n      </td>\n    </tr>"
    )

    text_block = f"\u2022 Month Leader: {leader_text}\n\u2022 Month Anchor: {anchor_text}"
    return html_block, text_block


# ---------------------------------------------------------------------------
# Market context & seasonality
# ---------------------------------------------------------------------------

def _render_market_context_and_seasonality(
    wrap_document: dict,
    period_title: str,
    portfolio_twr_pct: float | None = None,
) -> tuple[str, str]:
    """Render global benchmarks as typographic list + optional seasonality bar."""
    market_context = wrap_document.get("market_context") or []

    benchmark_labels = {
        "WIG": "WIG \u00b7 Poland",
        "DAX": "DAX \u00b7 Germany",
        "SP500": "S&amp;P 500 \u00b7 US",
        "NASDAQ": "NASDAQ \u00b7 US",
        "FTSE100": "FTSE 100 \u00b7 UK",
        "MSCI_WORLD": "MSCI World \u00b7 Global",
    }

    msci_ret = None
    bench_rows_html = []
    bench_text_lines = []

    for ctx in market_context:
        bid = ctx.get("id") or ""
        label = benchmark_labels.get(bid, ctx.get("name") or bid)
        ret = ctx.get("return_pct")
        ret_str = _fmt_pct(ret, show_sign=True)
        try:
            val = float(ret) if ret is not None else None
        except (ValueError, TypeError):
            val = None

        if bid == "MSCI_WORLD" and val is not None:
            msci_ret = val

        color = "#4ade80" if (val is not None and val > 0) else ("#f87171" if (val is not None and val < 0) else "#94a3b8")

        row = (
            '<tr>'
            f'<td style="padding:11px 0;font-size:13px;color:#94a3b8;border-top:1px solid #1a2540;">{label}</td>'
            f'<td align="right" style="padding:11px 0;font-size:14px;font-weight:700;color:{color};border-top:1px solid #1a2540;">{ret_str}</td>'
            '</tr>'
        )
        bench_rows_html.append(row)
        bench_text_lines.append(f"  - {label}: {ret_str}")

    bench_table_html = ""
    if bench_rows_html:
        bench_table_html = (
            '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" style="margin-bottom:24px;">'
            + "".join(bench_rows_html)
            + "</table>"
        )

    historical_years_count = int(wrap_document.get("historical_years_count") or 0)
    seasonality_html = ""
    seasonality_text = ""

    if historical_years_count > 1:
        month_name = period_title.split()[0] if period_title else "Month"
        neg_count = int(wrap_document.get("negative_years_count") or 0)
        pos_count = int(wrap_document.get("positive_years_count") or 0)
        avg_neg = _fmt_pct(wrap_document.get("avg_negative_pct"), show_sign=True)
        avg_pos = _fmt_pct(wrap_document.get("avg_positive_pct"), show_sign=True)
        outperformed = wrap_document.get("outperformed_seasonal_history")

        total = max(neg_count + pos_count, 1)
        neg_pct = round((neg_count / total) * 100)
        pos_pct = 100 - neg_pct

        if outperformed is True:
            status_color = "#4ade80"
            status_text = "\u2713 You beat seasonal history this month."
        elif outperformed is False:
            status_color = "#f59e0b"
            status_text = "This month trailed your seasonal history."
        else:
            status_color = "#94a3b8"
            status_text = ""

        copy_text = (
            f"{month_name} was negative in {neg_count} of {total} historical observations"
            f" (avg {avg_neg}) and positive in {pos_count} (avg {avg_pos})."
        )

        bar_html = (
            '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0"'
            ' style="height:8px;border-radius:4px;overflow:hidden;margin:12px 0 10px;">'
            '<tr>'
            f'<td width="{neg_pct}%" style="background-color:#f87171;height:8px;"></td>'
            f'<td width="{pos_pct}%" style="background-color:#4ade80;height:8px;"></td>'
            '</tr></table>'
        )

        status_line = f'<div style="font-size:12px;font-weight:600;color:{status_color};">{status_text}</div>' if status_text else ""

        seasonality_html = (
            '<div style="padding-top:20px;border-top:1px solid #1a2540;">'
            f'<div style="font-size:10px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;color:#64748b;margin-bottom:8px;">SEASONALITY \u00b7 {month_name.upper()}</div>'
            + bar_html
            + f'<div style="font-size:13px;color:#94a3b8;line-height:1.55;margin-bottom:8px;">{copy_text}</div>'
            + status_line
            + "</div>"
        )

        seasonality_text = f"\n\u2022 Seasonality ({month_name}): {copy_text}"

    narrative = _generate_global_narrative(portfolio_twr_pct, msci_ret)
    chapter_hdr = _chapter_header("A LITTLE PERSPECTIVE", "The bigger picture.", narrative)

    html_block = (
        "\n    <!-- Chapter 5: The Bigger Picture -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 40px 32px 36px; background-color: #07091A;\">"
        + chapter_hdr
        + bench_table_html
        + seasonality_html
        + "\n      </td>\n    </tr>"
    )

    bench_text_joined = "\n".join(bench_text_lines)
    text_block = f"\u2022 Global Benchmarks:\n{bench_text_joined}{seasonality_text}"
    return html_block, text_block


# ---------------------------------------------------------------------------
# Trading activity
# ---------------------------------------------------------------------------

def _render_trading_activity(trading_activity: dict | None, hide_cash: bool) -> tuple[str, str]:
    """Render turnover, buy/sell totals, and top 5 transactions."""
    if not trading_activity:
        return "", ""

    turnover = trading_activity.get("turnover_pln")
    avg_12m = trading_activity.get("avg_12m_turnover_pln")
    buy_total = trading_activity.get("buy_total_pln")
    sell_total = trading_activity.get("sell_total_pln")
    largest_txs = trading_activity.get("largest_transactions") or []

    turnover_str = "---" if hide_cash else _fmt_money(turnover, show_sign=False)
    buy_str = "---" if hide_cash else _fmt_money(buy_total, show_sign=False)
    sell_str = "---" if hide_cash else _fmt_money(sell_total, show_sign=False)

    comp_html = ""
    comp_text = ""
    if not hide_cash and avg_12m is not None:
        try:
            curr_val = float(turnover or 0.0)
            avg_val = float(avg_12m or 0.0)
            max_v = max(curr_val, avg_val, 1.0)
            curr_pct = max(int((curr_val / max_v) * 100), 4)
            avg_pct = max(int((avg_val / max_v) * 100), 4)
            diff_pct = ((curr_val - avg_val) / avg_val * 100) if avg_val > 0 else 0.0
            sign = "+" if diff_pct > 0 else ""
            diff_chip = f"{sign}{diff_pct:.0f}% vs 12m avg"
            bar_color = "#4ade80" if diff_pct >= 0 else "#94a3b8"

            comp_html = (
                '<div style="margin:12px 0 16px;">'
                '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="4">'
                '<tr>'
                '<td width="100" style="font-size:11px;color:#94a3b8;">This Month</td>'
                '<td><div style="background-color:#1a2540;border-radius:3px;overflow:hidden;height:10px;">'
                f'<div style="background-color:{bar_color};width:{curr_pct}%;height:10px;border-radius:3px;"></div></div></td>'
                f'<td width="100" align="right" style="font-size:11px;font-weight:700;color:#f8fafc;">{turnover_str}</td>'
                '</tr>'
                '<tr>'
                '<td width="100" style="font-size:11px;color:#64748b;">12m Average</td>'
                '<td><div style="background-color:#1a2540;border-radius:3px;overflow:hidden;height:10px;">'
                f'<div style="background-color:#334155;width:{avg_pct}%;height:10px;border-radius:3px;"></div></div></td>'
                f'<td width="100" align="right" style="font-size:11px;color:#64748b;">{_fmt_money(avg_12m, show_sign=False)}</td>'
                '</tr></table>'
                f'<div style="font-size:10px;color:{"#4ade80" if diff_pct >= 0 else "#94a3b8"};text-align:right;margin-top:4px;">{diff_chip}</div>'
                '</div>'
            )
            comp_text = f" ({diff_chip})"
        except (ValueError, TypeError):
            pass

    buy_sell_html = (
        f'<div style="font-size:12px;color:#94a3b8;margin-bottom:14px;">'
        f'Bought: <strong style="color:#4ade80;">{buy_str}</strong>&nbsp;&bull;&nbsp;'
        f'Sold: <strong style="color:#f87171;">{sell_str}</strong>'
        '</div>'
    )

    tx_rows_html = []
    tx_text_lines = []
    for tx in largest_txs[:5]:
        d = str(tx.get("date") or "")
        k = str(tx.get("type") or "").upper()
        raw_ticker = tx.get("ticker") or ""
        raw_name = tx.get("name") or raw_ticker or "\u2014"
        display_name = _clean_holding_name(raw_name, raw_ticker)
        v = tx.get("value_pln")
        v_str = "---" if hide_cash else _fmt_money(v, show_sign=False)
        badge_bg = "#132d1f" if k == "BUY" else "#2e1115"
        badge_color = "#4ade80" if k == "BUY" else "#f87171"
        row = (
            '<tr>'
            f'<td style="padding:8px 0;font-size:12px;color:#64748b;border-top:1px solid #1a2540;width:80px;">{d}</td>'
            f'<td style="padding:8px 6px;border-top:1px solid #1a2540;width:50px;">'
            f'<span style="background-color:{badge_bg};color:{badge_color};padding:2px 8px;border-radius:4px;font-size:10px;font-weight:800;">{k}</span></td>'
            f'<td style="padding:8px 0;font-size:13px;font-weight:600;color:#f8fafc;border-top:1px solid #1a2540;">{display_name}</td>'
            f'<td align="right" style="padding:8px 0;font-size:12px;color:#94a3b8;border-top:1px solid #1a2540;">{v_str}</td>'
            '</tr>'
        )
        tx_rows_html.append(row)
        tx_text_lines.append(f"  - {d} {k} {display_name}: {v_str}")

    if tx_rows_html:
        tx_table_html = (
            '<div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:#64748b;margin:16px 0 6px;">TOP TRANSACTIONS</div>'
            '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0">'
            + "".join(tx_rows_html)
            + "</table>"
        )
    else:
        tx_table_html = '<div style="font-size:12px;color:#475569;font-style:italic;margin-top:8px;">No trades executed this month.</div>'

    chapter_hdr = _chapter_header(
        "TRADING ACTIVITY",
        f"Turnover: {turnover_str}.",
        f"You moved {turnover_str} through the market this month.",
    )

    html_block = (
        "\n    <!-- Chapter 6: Trading Activity -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 40px 32px 36px; background-color: #07091A;\">"
        + chapter_hdr
        + comp_html
        + buy_sell_html
        + tx_table_html
        + "\n      </td>\n    </tr>"
    )

    text_block = (
        f"\u2022 Trading Activity: Turnover {turnover_str}{comp_text} (Buy: {buy_str}, Sell: {sell_str})\n"
        + ("".join([f"\n  - {tl}" for tl in tx_text_lines]) if tx_text_lines else "")
    )
    return html_block, text_block


# ---------------------------------------------------------------------------
# Current allocation (Option 1: stacked bar + compact ranked list)
# ---------------------------------------------------------------------------

_ALLOCATION_COLORS = (
    "#38bdf8",
    "#a78bfa",
    "#4ade80",
    "#fbbf24",
    "#f472b6",
    "#2dd4bf",
    "#fb923c",
    "#818cf8",
)
_ALLOCATION_CASH_COLOR = "#94a3b8"
_ALLOCATION_OTHER_COLOR = "#475569"
_ALLOCATION_TOP_N = 8


def _render_allocation(
    allocation: list[dict] | None,
    hide_cash: bool = False,
) -> tuple[str, str]:
    """Render minimalist stacked allocation bar + compact ranked holding list."""
    if not allocation or not isinstance(allocation, list):
        return "", ""

    import html as _html

    parsed: list[dict[str, Any]] = []
    for row in allocation:
        if not isinstance(row, dict):
            continue
        try:
            val = float(row.get("value_pln") or 0)
        except (ValueError, TypeError):
            continue
        if val <= 0:
            continue
        ticker = str(row.get("ticker") or "").upper()
        is_cash = bool(row.get("is_cash")) or ticker == "CASH"
        display_name = "Cash" if is_cash else _resolve_holding_display_name(row.get("name"), ticker, max_length=20)
        parsed.append({
            "name": display_name or ticker or "Holding",
            "value_pln": val,
            "is_cash": is_cash,
        })

    if not parsed:
        return "", ""

    total_val = sum(item["value_pln"] for item in parsed)
    if total_val <= 0:
        return "", ""

    invested = sorted(
        (item for item in parsed if not item["is_cash"]),
        key=lambda x: (-x["value_pln"], x["name"]),
    )
    cash_total = sum(item["value_pln"] for item in parsed if item["is_cash"])

    display_rows: list[dict[str, Any]] = []
    for idx, item in enumerate(invested[:_ALLOCATION_TOP_N]):
        display_rows.append({
            "name": item["name"],
            "value_pln": item["value_pln"],
            "weight_pct": (item["value_pln"] / total_val) * 100.0,
            "color": _ALLOCATION_COLORS[idx % len(_ALLOCATION_COLORS)],
            "is_cash": False,
        })

    if cash_total > 0:
        display_rows.append({
            "name": "Cash",
            "value_pln": cash_total,
            "weight_pct": (cash_total / total_val) * 100.0,
            "color": _ALLOCATION_CASH_COLOR,
            "is_cash": True,
        })

    rest = invested[_ALLOCATION_TOP_N:]
    if rest:
        other_val = sum(item["value_pln"] for item in rest)
        display_rows.append({
            "name": f"Other ({len(rest)})",
            "value_pln": other_val,
            "weight_pct": (other_val / total_val) * 100.0,
            "color": _ALLOCATION_OTHER_COLOR,
            "is_cash": False,
        })

    # Narrative sentence
    top_k = min(3, len(invested))
    total_str = _fmt_money(total_val, show_sign=False)
    if top_k >= 2:
        top_k_pct = sum(item["value_pln"] for item in invested[:top_k]) / total_val * 100.0
        if hide_cash:
            narrative = f"Your top {top_k} holdings account for {top_k_pct:.0f}% of the portfolio."
        else:
            narrative = f"Your top {top_k} holdings account for {top_k_pct:.0f}% of your {total_str} portfolio."
    else:
        if hide_cash:
            narrative = "Here\u2019s how your portfolio is currently allocated."
        else:
            narrative = f"Your {total_str} portfolio allocation at month-end."

    # Email-safe stacked horizontal bar using <table>
    bar_cells = []
    for item in display_rows:
        w = max(item["weight_pct"], 0.5)
        bar_cells.append(
            f'<td width="{w:.2f}%" height="10" bgcolor="{item["color"]}" '
            f'style="width:{w:.2f}%;height:10px;background-color:{item["color"]};font-size:0;line-height:0;">&nbsp;</td>'
        )
    stacked_bar_html = (
        '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" '
        'style="border-collapse:separate;border-spacing:2px 0;margin-bottom:16px;background-color:#0b1024;border-radius:999px;overflow:hidden;">'
        '<tr>' + "".join(bar_cells) + '</tr></table>'
    )

    # Compact ranked list
    table_rows = []
    text_lines = ["ALLOCATION:"]
    for idx, item in enumerate(display_rows):
        border_style = "border-top:1px solid #152038;" if idx > 0 else ""
        name_color = "#94a3b8" if item["is_cash"] else "#f1f5f9"
        safe_name = _html.escape(item["name"], quote=False)
        val_str = "---" if hide_cash else _fmt_money(item["value_pln"], show_sign=False)
        pct_str = f"{item['weight_pct']:.1f}%"
        table_rows.append(
            f'<tr style="{border_style}">'
            f'<td style="padding:10px 14px;font-size:13px;font-weight:600;color:{name_color};white-space:nowrap;">'
            f'<span style="display:inline-block;width:8px;height:8px;border-radius:999px;background-color:{item["color"]};margin-right:8px;vertical-align:middle;"></span>'
            f'{safe_name}</td>'
            f'<td align="right" style="padding:10px 14px;font-size:13px;color:#cbd5e1;white-space:nowrap;">{val_str}</td>'
            f'<td align="right" style="padding:10px 14px;font-size:13px;font-weight:700;color:#94a3b8;width:58px;white-space:nowrap;">{pct_str}</td>'
            '</tr>'
        )
        text_lines.append(f"  - {item['name']}: {val_str} ({pct_str})")

    list_card_html = (
        '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" '
        'bgcolor="#0b1024" style="background-color:#0b1024;border:1px solid #1a2540;border-radius:10px;overflow:hidden;border-collapse:collapse;">'
        + "".join(table_rows)
        + '</table>'
    )

    chapter_hdr = _chapter_header(
        "ALLOCATION",
        "Where your money sits.",
        narrative,
    )

    html_block = (
        "\n    <!-- Chapter 7: Allocation -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 40px 32px 36px; background-color: #07091A;\">"
        + chapter_hdr
        + stacked_bar_html
        + list_card_html
        + "\n      </td>\n    </tr>"
    )

    return html_block, "\n".join(text_lines)


# ---------------------------------------------------------------------------
# Shared document shell
# ---------------------------------------------------------------------------

def render_email_document(subject: str, period_label: str, rows_html: str, app_url: str) -> str:
    """Wrap chapter rows in the dark Gmail-safe shell shared by recap emails."""
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '  <meta name="color-scheme" content="light dark">\n'
        '  <meta name="supported-color-schemes" content="light dark">\n'
        f'  <title>{subject}</title>\n'
        '  <style>\n'
        '    :root { color-scheme: light dark; supported-color-schemes: light dark; }\n'
        '    body, .email-bg { background-color: #050813 !important; }\n'
        '    .email-container { background-color: #07091A !important; }\n'
        '    @media only screen and (max-width: 600px) {\n'
        '      .email-container { width: 100% !important; border-radius: 0 !important; }\n'
        '      .hero-number { font-size: 52px !important; }\n'
        '    }\n'
        '  </style>\n'
        '</head>\n'
        '<body class="email-bg" bgcolor="#050813" style="margin:0;padding:0;background-color:#050813;font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif;color:#f1f5f9;-webkit-font-smoothing:antialiased;">\n'
        '  <table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" bgcolor="#050813" style="background-color:#050813;width:100%;"><tr><td bgcolor="#050813" style="padding:20px 12px;background-color:#050813;" align="center">\n'
        '  <table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" class="email-container" bgcolor="#07091A"'
        ' style="max-width:600px;margin:0 auto;background-color:#07091A;border-radius:16px;border:1px solid #1a2540;overflow:hidden;box-shadow:0 20px 40px rgba(0,0,0,0.6);">\n\n'
        # HEADER
        '    <!-- HEADER -->\n'
        '    <tr>\n      <td bgcolor="#07091A" style="padding:18px 32px;border-bottom:1px solid #1a2540;background-color:#07091A;">\n'
        '        <table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0"><tr>\n'
        '          <td style="vertical-align:middle;">\n'
        '            <table role="presentation" border="0" cellpadding="0" cellspacing="0"><tr>\n'
        '              <td style="vertical-align:middle;padding-right:12px;">\n'
        f'                <img src="{app_url}/data/logos/icon-192.png" width="34" height="34" alt="roastfolio logo" style="display:block;width:34px;height:34px;border-radius:9px;border:1px solid rgba(0,242,254,0.3);box-shadow:0 2px 8px rgba(0,242,254,0.15);" border="0" />\n'
        '              </td>\n'
        '              <td style="vertical-align:middle;">\n'
        '                <span style="font-size:18px;font-weight:800;letter-spacing:-0.5px;color:#ffffff;line-height:34px;">roastfolio</span>\n'
        '              </td>\n'
        '            </tr></table>\n'
        '          </td>\n'
        f'          <td align="right" style="vertical-align:middle;"><span style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:#64748b;">{period_label}</span></td>\n'
        '        </tr></table>\n      </td>\n    </tr>\n\n'
        + rows_html
        # CTA
        + '\n    <!-- CTA -->\n'
        '    <tr><td bgcolor="#07091A" style="padding:0;background-color:#07091A;"><div style="height:1px;background-color:#1a2540;"></div></td></tr>\n'
        '    <tr>\n      <td bgcolor="#07091A" align="center" style="padding:40px 32px 44px;background-color:#07091A;">\n'
        '        <div style="font-size:13px;color:#64748b;margin-bottom:20px;">Ready to go deeper?</div>\n'
        f'        <a href="{app_url}" target="_blank"'
        ' style="display:inline-block;background-color:#3b82f6;color:#ffffff;text-decoration:none;font-size:14px;font-weight:700;padding:14px 36px;border-radius:100px;letter-spacing:0.3px;">'
        'Open Full Audit &rarr;</a>\n'
        '      </td>\n    </tr>\n\n'
        # FOOTER
        '    <!-- FOOTER -->\n'
        '    <tr>\n      <td bgcolor="#050813" style="padding:20px 32px;background-color:#050813;border-top:1px solid #1a2540;text-align:center;">\n'
        '        <p style="margin:0 0 4px;font-size:11px;color:#475569;">You received this because email notifications are enabled for your Roastfolio account.</p>\n'
        '        <p style="margin:0;font-size:10px;color:#334155;">Powered by TOMINEX &bull; Roastfolio Investment History &bull; Not investment advice.</p>\n'
        '      </td>\n    </tr>\n\n'
        '  </table>\n  </td></tr></table>\n</body>\n</html>'
    )


# ---------------------------------------------------------------------------
# Main render function
# ---------------------------------------------------------------------------

def render_monthly_recap_email(
    user_profile: dict,
    wrap_document: dict,
    hide_cash: bool | None = None,
) -> tuple[str, str, str]:
    """
    Render subject, plaintext body, and HTML body for a monthly recap email.
    If hide_cash is True (or enabled in user_profile settings), monetary PLN
    amounts are masked with '---' for privacy.
    """
    period = wrap_document.get("period", "")
    period_title = _period_display(period)
    nickname = user_profile.get("nickname") or "Investor"

    if hide_cash is None:
        settings = (user_profile.get("settings") or {}) if isinstance(user_profile, dict) else {}
        hide_cash = bool(settings.get("hideCashInNotifications") or settings.get("hideAmountsInNotifications"))

    overall_twr = wrap_document.get("overall_twr_pct")
    twr_str = _fmt_pct(overall_twr, show_sign=True)

    nominal_change = wrap_document.get("overall_nominal_change_pln")
    nominal_str = "---" if hide_cash else _fmt_money(nominal_change, show_sign=True)

    cash_flow = wrap_document.get("cash_flow_pln")
    cash_flow_str = "---" if hide_cash else _fmt_money(cash_flow, show_sign=True)

    deposits = wrap_document.get("deposits_pln")
    deposits_str = "---" if hide_cash else _fmt_money(deposits, show_sign=False)

    withdrawals = wrap_document.get("withdrawals_pln")
    withdrawals_str = "---" if hide_cash else _fmt_money(withdrawals, show_sign=False)

    max_dd = wrap_document.get("max_drawdown_pct")
    max_dd_str = _fmt_pct(max_dd, show_sign=False)

    journey = wrap_document.get("journey") or {}
    benchmark_id = (
        wrap_document.get("benchmark_id")
        or journey.get("benchmark_id")
        or (user_profile.get("settings") or {}).get("benchmark")
        or "WIG"
    )
    benchmark_name = journey.get("benchmark_name") or benchmark_id

    # Benchmark resolution: prioritize canonical market_context close-to-close monthly return
    benchmark_ret = None
    if isinstance(wrap_document.get("market_context"), list):
        for ctx in wrap_document["market_context"]:
            if ctx.get("id") == benchmark_id and ctx.get("return_pct") is not None:
                benchmark_ret = ctx.get("return_pct")
                if not benchmark_name or benchmark_name == benchmark_id:
                    benchmark_name = ctx.get("name") or benchmark_id
                break

    if benchmark_ret is None:
        benchmark_ret = wrap_document.get("benchmark_return_pct")
    if benchmark_ret is None:
        benchmark_ret = journey.get("benchmark_return_pct")
    benchmark_str = _fmt_pct(benchmark_ret, show_sign=True)

    world_ret = None
    if isinstance(wrap_document.get("market_context"), list):
        for ctx in wrap_document["market_context"]:
            if ctx.get("id") == "MSCI_WORLD" and ctx.get("return_pct") is not None:
                world_ret = ctx.get("return_pct")
                break
    world_str = _fmt_pct(world_ret, show_sign=True)

    best_wallet = wrap_document.get("best_efficiency_wallet") or {}
    best_wallet_name = best_wallet.get("name") or "\u2014"
    best_wallet_twr = _fmt_pct(best_wallet.get("twr_pct"), show_sign=True)
    best_wallet_twr_val = best_wallet.get("twr_pct")

    commentary = wrap_document.get("commentary")
    commentary_html = ""
    if commentary:
        import html
        safe_commentary = html.escape(commentary, quote=False)
        commentary_html = (
            '\n    <!-- COMMENTARY BLOCK -->\n'
            '    <tr>\n'
            '      <td bgcolor="#07091A" style="padding:0 32px 32px; background-color:#07091A;">\n'
            '        <div style="text-align:center; font-style:italic; font-size:14px; line-height:1.6; color:#94a3b8; max-width:500px; margin:0 auto; opacity:0.9;">\n'
            f'          "{safe_commentary}"\n'
            '        </div>\n'
            '      </td>\n'
            '    </tr>\n'
        )

    wallets_list = wrap_document.get("wallet_performance") or []
    if wallets_list:
        profit_wallet = max(
            wallets_list,
            key=lambda w: w.get("nominal_change_pln") if w.get("nominal_change_pln") is not None else float('-inf'),
            default=wrap_document.get("primary_profit_engine_wallet") or {}
        )
    else:
        profit_wallet = wrap_document.get("primary_profit_engine_wallet") or {}
    profit_wallet_name = profit_wallet.get("name") or "\u2014"
    profit_wallet_nominal = "---" if hide_cash else _fmt_money(profit_wallet.get("nominal_change_pln"), show_sign=True)

    app_url = os.environ.get("APP_URL", "https://roastfolio.app")

    try:
        twr_val = float(overall_twr or 0)
    except (ValueError, TypeError):
        twr_val = 0.0

    if twr_val > 0:
        accent_color = "#4ade80"
        hero_headline = "A strong month."
        hero_subline = f"Your portfolio returned {twr_str} in {period_title}."
    elif twr_val < 0:
        accent_color = "#f87171"
        hero_headline = "The market tested you."
        hero_subline = f"Your portfolio returned {twr_str} in {period_title}."
    else:
        accent_color = "#94a3b8"
        hero_headline = "Holding your ground."
        hero_subline = f"Your portfolio returned {twr_str} in {period_title}."

    try:
        bench_diff = twr_val - float(benchmark_ret or 0)
        bench_diff_label = f"{'+' if bench_diff > 0 else ''}{bench_diff:.2f}pp vs {benchmark_id}"
        bench_diff_color = "#4ade80" if bench_diff > 0 else "#f87171"
    except (ValueError, TypeError):
        bench_diff_label = benchmark_str
        bench_diff_color = "#94a3b8"

    subject = f"Roastfolio Monthly Recap \u2014 {period_title} ({twr_str})"

    period_key = str(wrap_document.get("period") or "")
    journey_html, journey_text = _render_journey_chart(
        journey,
        benchmark_id=benchmark_id,
        period=period_key,
        benchmark_return_pct=benchmark_ret,
        portfolio_twr_pct=twr_val if overall_twr is not None else None,
    )
    calendar_html, calendar_text = _render_calendar_heatmap(wrap_document, hide_cash=hide_cash)
    leader_anchor_html, leader_anchor_text = _render_leader_anchor(
        wrap_document.get("carry"), wrap_document.get("anchor"), hide_cash
    )
    market_context_html, market_context_text = _render_market_context_and_seasonality(
        wrap_document, period_title, portfolio_twr_pct=twr_val if overall_twr is not None else None
    )
    trading_html, trading_text = _render_trading_activity(wrap_document.get("trading_activity"), hide_cash)
    allocation_html, allocation_text = _render_allocation(wrap_document.get("end_allocation"), hide_cash)

    # Plain text
    if hide_cash:
        cash_flow_line = "\u2022 Net Cash Flow:               --- (amounts hidden)"
        nominal_line = "\u2022 Nominal Change:              --- (amounts hidden)"
        profit_wallet_line = f"\u2022 Primary Profit Engine:       {profit_wallet_name} (---)"
    else:
        cash_flow_line = f"\u2022 Net Cash Flow:               {cash_flow_str} (Deposits: {deposits_str}, Withdrawals: {withdrawals_str})"
        nominal_line = f"\u2022 Nominal Change:              {nominal_str}"
        profit_wallet_line = f"\u2022 Primary Profit Engine:       {profit_wallet_name} ({profit_wallet_nominal})"

    text_lines = [
        f"ROASTFOLIO MONTHLY RECAP: {period_title.upper()}",
        "=" * 44,
        f"Hello {nickname},",
        "",
        hero_headline,
        "",
        f"\u2022 Time-Weighted Return (TWR): {twr_str}",
        nominal_line,
        cash_flow_line,
        f"\u2022 Benchmark ({benchmark_id}):           {benchmark_str}",
        f"\u2022 World (MSCI World):          {world_str}",
        f"\u2022 Maximum Drawdown:            {max_dd_str}",
        "",
        "PORTFOLIO HIGHLIGHTS:",
        f"\u2022 Best Return Wallet:          {best_wallet_name} ({best_wallet_twr})",
        profit_wallet_line,
        "",
    ]
    if journey_text:
        text_lines.extend([journey_text, ""])
    if calendar_text:
        text_lines.extend([calendar_text, ""])
    if leader_anchor_text:
        text_lines.extend([leader_anchor_text, ""])
    if market_context_text:
        text_lines.extend([market_context_text, ""])
    if trading_text:
        text_lines.extend([trading_text, ""])
    if allocation_text:
        text_lines.extend([allocation_text, ""])
    text_lines.extend([
        f"View your interactive audit & shareable card: {app_url}",
        "",
        "-" * 44,
        "You received this email because email notifications are enabled in Roastfolio.",
        "You can manage your email notification settings and recipients anytime in User Settings.",
    ])
    text_body = "\n".join(text_lines)

    # Hero stat pills
    hero_pills = (
        '<table role="presentation" border="0" cellpadding="0" cellspacing="0" style="margin: 0 auto; margin-top: 24px;">'
        '<tr>'
        '<td style="padding: 0 5px;">'
        '<div style="background-color:#0d1525;border:1px solid #1a2540;border-radius:20px;padding:8px 16px;text-align:center;">'
        '<div style="font-size:9px;color:#64748b;font-weight:700;letter-spacing:0.5px;margin-bottom:2px;">GAIN / LOSS</div>'
        f'<div style="font-size:14px;font-weight:700;color:#f0fdf4;">{nominal_str}</div>'
        '</div></td>'
        '<td style="padding: 0 5px;">'
        '<div style="background-color:#0d1525;border:1px solid #1a2540;border-radius:20px;padding:8px 16px;text-align:center;">'
        '<div style="font-size:9px;color:#64748b;font-weight:700;letter-spacing:0.5px;margin-bottom:2px;">MAX DRAWDOWN</div>'
        f'<div style="font-size:14px;font-weight:700;color:#94a3b8;">{max_dd_str}</div>'
        '</div></td>'
        '<td style="padding: 0 5px;">'
        '<div style="background-color:#0d1525;border:1px solid #1a2540;border-radius:20px;padding:8px 16px;text-align:center;">'
        f'<div style="font-size:9px;color:#64748b;font-weight:700;letter-spacing:0.5px;margin-bottom:2px;">{benchmark_id.upper()}</div>'
        f'<div style="font-size:14px;font-weight:700;color:{bench_diff_color};">{bench_diff_label}</div>'
        '</div></td>'
        '</tr></table>'
    )

    # Wallet mini-strip
    bw_twr_color = _color_for_value(best_wallet_twr_val)
    wallet_html = ""
    if best_wallet_name != "\u2014" or profit_wallet_name != "\u2014":
        wallet_html = (
            "\n    <!-- Wallet mini-strip -->\n    <tr>\n      <td bgcolor=\"#07091A\" style=\"padding: 0 32px 36px; background-color: #07091A;\">"
            '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0">'
            '<tr><td style="font-size:12px;color:#64748b;padding-bottom:6px;border-top:1px solid #1a2540;padding-top:14px;">'
            f'Best Return Wallet &mdash; <strong style="color:#94a3b8;">{best_wallet_name}</strong>'
            f'<span style="color:{bw_twr_color};">&nbsp;{best_wallet_twr}</span>'
            '</td></tr>'
            '<tr><td style="font-size:12px;color:#64748b;padding-bottom:4px;">'
            f'Primary Profit Engine &mdash; <strong style="color:#94a3b8;">{profit_wallet_name}</strong>'
            f'<span style="color:#94a3b8;">&nbsp;{profit_wallet_nominal}</span>'
            '</td></tr></table>'
            "\n      </td>\n    </tr>"
        )

    sep = _chapter_separator()

    rows_html = (
        '    <!-- CHAPTER 1: HERO -->\n'
        '    <tr>\n'
        '      <td bgcolor="#07091A" style="padding:52px 32px 44px;text-align:center;background-color:#07091A;background:radial-gradient(ellipse at 50% 0%,#0d1d35 0%,#07091A 70%);">\n'
        f'        <div style="font-size:10px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;color:#64748b;margin-bottom:14px;">YOUR MONTHLY RECAP &bull; {period_title.upper()}</div>\n'
        f'        <div style="font-size:15px;color:#94a3b8;margin-bottom:10px;">Hello, {nickname}.</div>\n'
        f'        <div class="hero-number" style="font-size:72px;font-weight:800;letter-spacing:-3px;color:{accent_color};line-height:1;margin-bottom:12px;">{twr_str}</div>\n'
        f'        <div style="font-size:18px;font-weight:600;color:#f8fafc;margin-bottom:6px;">{hero_headline}</div>\n'
        f'        <div style="font-size:14px;color:#64748b;margin-bottom:24px;">{hero_subline}</div>\n'
        f'        {hero_pills}\n'
        '      </td>\n    </tr>\n\n'
        + commentary_html
        + wallet_html
        + sep + journey_html
        + sep + calendar_html
        + (sep + leader_anchor_html if leader_anchor_html else "")
        + sep + market_context_html
        + (sep + trading_html if trading_html else "")
        + (sep + allocation_html if allocation_html else "")
    )

    return subject, text_body, render_email_document(subject, period_title.upper(), rows_html, app_url)


# ---------------------------------------------------------------------------
# Send helpers
# ---------------------------------------------------------------------------

def notifications_enabled(user_profile: dict) -> bool:
    settings = (user_profile.get("settings") or {}) if isinstance(user_profile, dict) else {}
    return bool(settings.get("emailNotifications") or settings.get("notifications"))


def send_monthly_recap_email(
    user_profile: dict,
    wrap_document: dict,
    recipients: list[str] | None = None,
    ses_client: Any = None,
    hide_cash: bool | None = None,
) -> dict:
    """
    Deliver the monthly recap email to the specified recipients,
    or resolve recipient emails from user_profile.
    """
    if recipients is None:
        recipients = get_recipient_emails(user_profile)
    return deliver_email(
        render_monthly_recap_email(user_profile, wrap_document, hide_cash=hide_cash), recipients, ses_client
    )


def deliver_email(content: tuple[str, str, str], recipients: list[str], ses_client: Any = None,
                  images: dict[str, bytes] | None = None) -> dict:
    """Send one message per recipient, so nobody sees another subscriber's address."""
    if not recipients:
        logger.warning("No recipient emails available")
        return {"success": False, "error": "No recipient emails found"}

    client = ses_client or boto3.client("ses", region_name=os.environ.get("AWS_REGION", "eu-central-1"))
    results = [_send_to_recipient(client, content, recipient, images) for recipient in recipients]
    delivered = [result for result in results if result["success"]]
    if not delivered:
        return {**results[0], "recipients": recipients}
    return {
        "success": True,
        "message_id": delivered[0]["message_id"],
        "recipients": [address for result in delivered for address in result["recipients"]],
        "failed_recipients": [address for result in results if not result["success"] for address in result["recipients"]],
    }


def _message_with_images(content: tuple[str, str, str], sender: str, recipient: str, images: dict[str, bytes]) -> bytes:
    subject, text_body, html_body = content
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, sender, recipient
    # Gmail threads same-subject letters and collapses repeated parts; a unique reference keeps them apart.
    message["X-Entity-Ref-ID"] = uuid4().hex
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    html_part = message.get_payload()[1]
    for content_id, png in images.items():
        html_part.add_related(png, "image", "png", cid=f"<{content_id}>", filename=f"{content_id}.png", disposition="inline")
    return message.as_bytes()


def _send_to_recipient(client: Any, content: tuple[str, str, str], recipient: str,
                       images: dict[str, bytes] | None = None) -> dict:
    subject, text_body, html_body = content
    recipients = [recipient]
    from_email = os.environ.get("NOTIFICATION_FROM_EMAIL", DEFAULT_FROM_EMAIL)
    if "<" not in from_email:
        from_email = f"Roastfolio <{from_email}>"

    try:
        response = client.send_raw_email(
            Source=from_email, Destinations=recipients,
            RawMessage={"Data": _message_with_images(content, from_email, recipient, images)},
        ) if images else client.send_email(
            Source=from_email,
            Destination={"ToAddresses": recipients},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Text": {"Data": text_body, "Charset": "UTF-8"},
                    "Html": {"Data": html_body, "Charset": "UTF-8"},
                },
            },
        )
        message_id = response.get("MessageId")
        logger.info("Recap email sent (MessageId: %s)", message_id)
        return {"success": True, "message_id": message_id, "recipients": recipients}
    except ClientError as err:
        logger.error("SES ClientError sending recap email: %s", err.response.get("Error", {}).get("Code", "unknown"))
        raw_msg = str(err)
        error_code = err.response.get("Error", {}).get("Code", "")
        error_text = err.response.get("Error", {}).get("Message", raw_msg)
        is_unverified = (
            error_code == "MessageRejected"
            or "Email address is not verified" in raw_msg
            or "Email address is not verified" in error_text
        )
        if is_unverified:
            user_msg = (
                f"Email delivery failed: Email address is not verified in AWS SES (Sandbox mode). "
                f"Both sender ({from_email}) and recipient addresses must be verified identities."
            )
            return {
                "success": False,
                "error": user_msg,
                "raw_error": raw_msg,
                "unverified": True,
                "recipients": recipients,
            }
        return {"success": False, "error": raw_msg, "recipients": recipients}
    except Exception as exc:
        logger.error("Unexpected error sending recap email: %s", type(exc).__name__)
        return {"success": False, "error": str(exc), "recipients": recipients}


def send_monthly_recap_email_if_enabled(
    user_profile: dict,
    wrap_document: dict,
    ses_client: Any = None,
    hide_cash: bool | None = None,
) -> dict:
    """
    Check if the user has email notifications turned on in settings.
    If enabled, send the monthly recap; otherwise return early.
    """
    if not notifications_enabled(user_profile):
        logger.info("Skipping automated recap email (notifications disabled)")
        return {"success": False, "skipped": True, "reason": "Notifications disabled"}

    return send_monthly_recap_email(
        user_profile, wrap_document, ses_client=ses_client, hide_cash=hide_cash
    )
