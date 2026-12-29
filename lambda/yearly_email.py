"""Yearly letter email: the annual audit told as a letter, in the monthly recap style."""

from __future__ import annotations

import html
import logging
import os
from datetime import date
from typing import Any

import email_service
from email_service import _chapter_header, _chapter_separator, _fmt_money, _fmt_pct

logger = logging.getLogger(__name__)

BG = "#07091A"
CARD = "#0b1024"
LINE = "#1a2540"
GREEN = "#4ade80"
RED = "#f87171"
BLUE = "#38bdf8"
PURPLE = "#a78bfa"
GOLD = "#fbbf24"
MUTED = "#94a3b8"
TABLE = '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0"'
CHART_HEIGHT = 140
CHART_ID = "journey"
TOP_HOLDINGS = 10
TOP_WALLETS = 3
HOLDING_COLORS = (*email_service._ALLOCATION_COLORS, "#fb7185", "#a3e635")


def _number(value: Any) -> float | None:
    try:
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


def _day(value: Any, with_year: int | None = None) -> str:
    """Format an ISO date as '20 November', adding the year when it differs from the report."""
    parsed = date.fromisoformat(str(value)[:10])
    suffix = f" {parsed.year}" if with_year is not None and parsed.year != with_year else ""
    return f"{parsed.day} {parsed:%B}{suffix}"


def _money(value: Any) -> str:
    return _fmt_money(value, show_sign=False).replace(" ", "\u00a0")


def _tone(value: float | None) -> str:
    return MUTED if not value else GREEN if value > 0 else RED


def _bold(value: str) -> str:
    return f'<strong style="color:#ffffff;">{value}</strong>'


def _paragraph(content: str) -> str:
    return f'<div style="font-size:16px;line-height:1.65;color:#cbd5e1;margin-bottom:16px;">{content}</div>'


def _note(content: str) -> str:
    return f'<div style="font-size:12px;line-height:1.5;color:#64748b;margin-top:14px;">{content}</div>'


def _chapter(content: str) -> str:
    # Gmail drops inherited backgrounds, so every chapter cell sets its own.
    return f'\n    <tr><td bgcolor="{BG}" style="padding:40px 32px 36px;background-color:{BG};">{content}</td></tr>'


def _key(color: str, label: str) -> str:
    return (
        f'<span style="display:inline-block;width:10px;height:10px;border-radius:2px;background-color:{color};'
        f'vertical-align:middle;margin-right:6px;"></span><span style="font-size:12px;color:{MUTED};'
        f'vertical-align:middle;">{label}</span>&nbsp;&nbsp; '
    )


def _bar_cell(color: str, height: int) -> str:
    return (
        f'<tr><td bgcolor="{color}" height="{height}" style="height:{height}px;background-color:{color};'
        'font-size:0;line-height:0;">&nbsp;</td></tr>'
    )


def _columns(points: list[dict]) -> str:
    """Stacked month columns built from table cells, so no chart data leaves the email."""
    scale = CHART_HEIGHT / max([max(p["total"], p["base"]) for p in points if p["total"] is not None] + [1])
    cells, labels = [], []
    for point in points:
        total = point["total"]
        if total is None:
            bars, label = "", "&ndash;"
        else:
            shared = max(0.0, min(total, point["base"]))
            difference = total - point["base"]
            change_height = round((max(total, point["base"]) - shared) * scale)
            bars = (_bar_cell(GREEN if difference > 0 else RED, change_height) if change_height else "") + (
                _bar_cell(BLUE, round(shared * scale)) if round(shared * scale) else ""
            )
            bars = f"{TABLE}>{bars}</table>"
            label = point["label"]
        cells.append(
            f'<td valign="bottom" align="center" bgcolor="{BG}" style="padding:0 2px;background-color:{BG};">'
            f'<div style="font-size:9px;line-height:16px;color:{MUTED};white-space:nowrap;">{label}</div>{bars}</td>'
        )
        labels.append(f'<td align="center" style="padding-top:6px;font-size:9px;color:#64748b;">{point["name"]}</td>')
    return f'{TABLE} style="table-layout:fixed;"><tr>{"".join(cells)}</tr><tr>{"".join(labels)}</tr></table>'


def _chart_unit(highest: float) -> tuple[float, int, str]:
    """Return divisor, decimals and unit name shared by all chart labels."""
    if highest >= 1_000_000:
        return 1_000_000, 2, "million PLN"
    if highest >= 1_000:
        return 1_000, 0 if highest >= 100_000 else 1, "thousand PLN"
    return 1, 0, "PLN"


def _money_points(document: dict) -> tuple[list[dict], str]:
    base = _number(document.get("start_value_pln")) or 0.0
    points = [{"name": "Start", "total": base, "base": base}]
    for row in document.get("monthly_returns") or []:
        base += _number(row.get("net_cash_flow_pln")) or 0.0
        name = date(2000, int(row["month"]), 1).strftime("%b")
        points.append({"name": name, "total": _number(row.get("end_value_pln")), "base": base})
    divisor, decimals, unit = _chart_unit(max(point["total"] or 0 for point in points))
    for point in points:
        point["label"] = "" if point["total"] is None else f"{point['total'] / divisor:.{decimals}f}"
    return points, unit


def _journey_data(document: dict) -> dict | None:
    """Collect dated returns, highs and monthly returns; None when there is no portfolio line."""
    year, journey = int(document["year"]), document.get("journey") or {}
    series: dict[str, list[tuple[date, float]]] = {"portfolio_pct": [], "benchmark_pct": []}
    for point in sorted(journey.get("points") or [], key=lambda row: str(row.get("date"))):
        for key, values in series.items():
            value = _number(point.get(key))
            if value is not None:
                values.append((date.fromisoformat(str(point["date"])[:10]), value))
    portfolio = series["portfolio_pct"]
    in_year = [point for point in portfolio if point[0].year == year]
    monthly = [_number(row.get("twr_pct")) for row in document.get("monthly_returns") or []]
    if len(in_year) < 2 or not monthly:
        return None
    return {
        "year": year, "portfolio": portfolio, "benchmark": series["benchmark_pct"], "monthly": monthly,
        "highs": sorted(date.fromisoformat(str(day)[:10]) for day in document.get("ath_dates") or []),
        "best": max(in_year, key=lambda point: point[1]),
    }


def render_journey_png(document: dict) -> bytes | None:
    data = _journey_data(document)
    if not data:
        return None
    try:
        import yearly_chart
        return yearly_chart.draw_journey(**data)
    except Exception as exc:
        logger.error("Journey chart unavailable, sending the letter without it: %s", type(exc).__name__)
        return None


def _journey_chapter(document: dict, chart_src: str) -> tuple[str, str]:
    data = _journey_data(document)
    if not data:
        return "", ""
    best_day, best_value = data["best"]
    count = len(data["highs"])
    if count:
        narrative = f"Your return set a new all-time high on {count} day{'s' if count != 1 else ''}. The highest was on {_day(best_day)}, at {_fmt_pct(best_value)}."
    else:
        narrative = f"No new all-time high this year. Your best point was {_day(best_day)}, at {_fmt_pct(best_value)}."
    journey = document.get("journey") or {}
    benchmark_name = str(journey.get("benchmark_name") or journey.get("benchmark_id") or "Benchmark")
    benchmark_return = _number(journey.get("benchmark_return_pct"))
    months = ", ".join(f"{date(2000, i, 1):%b} {_fmt_pct(value)}" for i, value in enumerate(data["monthly"], 1))
    lines = [narrative, f"You {_fmt_pct(document.get('overall_twr_pct'))}, {benchmark_name} {_fmt_pct(benchmark_return)}", f"Monthly returns: {months}"]
    header = _chapter_header("THE JOURNEY", "Your year, day by day.", narrative)
    if not chart_src:
        return _chapter(header + _paragraph(f"Monthly returns: {months}.")), "\n".join(lines)
    alt = html.escape(f"Line chart of your return and {benchmark_name}. {narrative}")
    own_color = GREEN if data["portfolio"][-1][1] >= 0 else RED
    currency = f" in {journey['benchmark_currency']}" if journey.get("benchmark_currency") else ""
    legend = _key(own_color, f"You {_fmt_pct(document.get('overall_twr_pct'))}")
    if data["benchmark"]:
        legend += _key(PURPLE, html.escape(f"{benchmark_name} {_fmt_pct(benchmark_return)}{currency}"))
    if count:
        legend += f'<span style="font-size:12px;color:{MUTED};white-space:nowrap;"><span style="color:{GOLD};">&#9733;</span> New all-time high</span>&nbsp;&nbsp; '
    legend += f'<span style="font-size:12px;color:{MUTED};white-space:nowrap;"><span style="font-size:18px;line-height:12px;color:{GOLD};">&#9733;</span> {"Highest of the year" if count else "Best point of the year"}</span>'
    markup = (
        f'\n    <tr><td bgcolor="{BG}" style="padding:40px 32px 0;background-color:{BG};">{header}'
        f'<div style="font-size:11px;color:#64748b;">Above each month: return in that month, in %.</div></td></tr>'
        f'<tr><td bgcolor="{BG}" style="padding:10px 12px;background-color:{BG};">'
        f'<img src="{chart_src}" alt="{alt}" width="572" style="display:block;width:100%;max-width:572px;height:auto;margin:0 auto;border:0;" /></td></tr>'
        f'<tr><td bgcolor="{BG}" style="padding:4px 32px 36px;background-color:{BG};line-height:2;">{legend}'
        + _note("Highs are measured by return, so a deposit never creates one. Highs on consecutive days share one star.")
        + "</td></tr>"
    )
    return markup, "\n".join(lines)


def _money_chapter(document: dict, hide_cash: bool) -> tuple[str, str]:
    if hide_cash:
        return "", ""
    year, partial = int(document["year"]), bool(document.get("is_partial"))
    twr = _fmt_pct(document.get("overall_twr_pct"))
    end_label = f"On {_day(document['end_date'])}" if partial else "At the end of the year"

    started = str(document["start_date"])
    opening = f"You started {year} with" if started[:4] != str(year) or started[5:] == "01-01" else f"Your {year} starts on {_day(started)}, with"
    deposits, withdrawals = _number(document.get("deposits_pln")) or 0, _number(document.get("withdrawals_pln")) or 0
    if deposits and withdrawals:
        flows = f"You added {_bold(_money(deposits))} in deposits and took {_bold(_money(withdrawals))} out."
    elif deposits:
        flows = f"You added {_bold(_money(deposits))} in deposits and took nothing out."
    elif withdrawals:
        flows = f"You added nothing and took {_bold(_money(withdrawals))} out."
    else:
        flows = "You added nothing and took nothing out."
    gain = _number(document.get("overall_nominal_change_pln"))
    if gain is None:
        market = ""
    elif gain > 0:
        market = f"The market added {_bold(_money(gain))}. That part did not come from your pocket."
    elif gain < 0:
        market = f"The market took {_bold(_money(abs(gain)))} along the way."
    else:
        market = "The market gave nothing and took nothing."
    paragraphs = [
        f"{opening} {_bold(_money(document.get('start_value_pln')))}. {flows}",
        f"{end_label} your portfolio was worth {_bold(_money(document.get('end_value_pln')))}. {market}",
    ]
    content = _chapter_header("THE MONEY", "What you put in, and what it became.", f"As a return, that is {twr}.")
    legend = _key(BLUE, "Your money") + _key(GREEN, "Market gain") + _key(RED, "Market loss")
    points, unit = _money_points(document)
    chart = _columns(points) + f'<div style="margin-top:14px;">{legend}</div>'
    footnote = _note(f"Month-end values, {unit}. Your money is the starting value plus deposits, minus withdrawals.")
    return _chapter(content + "".join(map(_paragraph, paragraphs)) + chart + footnote), "\n".join(_plain(p) for p in paragraphs)


def _plain(content: str) -> str:
    return html.unescape(content.replace('<strong style="color:#ffffff;">', "").replace("</strong>", ""))


def _moment(color: str, label: str, headline: str, detail: str) -> str:
    return (
        f'{TABLE} style="margin-bottom:22px;"><tr><td bgcolor="{BG}" style="border-left:3px solid {color};padding-left:16px;background-color:{BG};">'
        f'<div style="font-size:10px;font-weight:800;letter-spacing:1px;color:{color};margin-bottom:6px;">{label}</div>'
        f'<div style="font-size:22px;font-weight:800;color:#ffffff;line-height:1.2;">{headline}</div>'
        f'<div style="font-size:14px;color:{MUTED};line-height:1.6;margin-top:6px;">{detail}</div></td></tr></table>'
    )


def _moments_chapter(document: dict, hide_cash: bool) -> tuple[str, str]:
    year, partial = int(document["year"]), bool(document.get("is_partial"))
    high, drop = document.get("year_high"), document.get("deepest_drop")
    blocks, lines = [], []
    if high:
        detail = "The day your portfolio was worth the most."
        headline = _day(high["date"]) if hide_cash else _money(high["value_pln"])
        if not hide_cash:
            detail = f"On {_day(high['date'])}, your portfolio was worth the most."
        blocks.append(_moment(GREEN, "&#9650; HIGHEST VALUE", headline, detail))
        lines.append(f"Highest value: {_day(high['date'])}" + ("" if hide_cash else f", {_money(high['value_pln'])}"))
    if drop:
        detail = f"From the high on {_day(drop['peak_date'], year)} to the low on {_day(drop['date'])}."
        change = _number(drop.get("change_pln"))
        if not hide_cash and change is not None and change < 0:
            detail += f" That was {_money(abs(change))}, not counting deposits and withdrawals."
        ending = _number(document.get("end_drawdown_pct"))
        if ending is not None:
            if ending <= -0.005:
                detail += f" {'You are now' if partial else 'You ended the year'} {_fmt_pct(abs(ending), show_sign=False)} below your high."
            else:
                detail += f" {'You are' if partial else 'You ended the year'} back at your high."
        blocks.append(_moment(RED, "&#9660; DEEPEST DROP", _fmt_pct(drop["drawdown_pct"]), detail))
        lines.append(f"Deepest drop: {_fmt_pct(drop['drawdown_pct'])}. {detail}")
    if not blocks:
        return "", ""
    header = _chapter_header("MOMENTS THAT MATTERED", "The best day and the hard part.", "Every year has both.")
    return _chapter(header + "".join(blocks)), "\n".join(lines)


def _market_rows(document: dict) -> list[dict]:
    rows = [
        {"id": row.get("id"), "name": row.get("name") or row.get("id"), "currency": row.get("currency"), "value": _number(row.get("return_pct"))}
        for row in document.get("market_context") or []
    ]
    journey = document.get("journey") or {}
    if journey.get("benchmark_id") and journey["benchmark_id"] not in {row["id"] for row in rows}:
        rows.insert(0, {"id": journey["benchmark_id"], "name": journey.get("benchmark_name") or journey["benchmark_id"],
                        "currency": journey.get("benchmark_currency"), "value": _number(journey.get("benchmark_return_pct"))})
    return rows


def _markets_chapter(document: dict) -> tuple[str, str]:
    portfolio, markets = _number(document.get("overall_twr_pct")), _market_rows(document)
    if portfolio is None or not markets:
        return "", ""
    known = [row for row in markets if row["value"] is not None]
    ahead = sum(portfolio > row["value"] for row in known)
    narrative = f"Your return was higher than {ahead} of {len(known)} markets." if known else "Market returns are not available."
    if portfolio < 0 and ahead:
        narrative += " Losing less is still losing."
    scale = max([abs(portfolio)] + [abs(row["value"]) for row in known] + [1])
    rows = [{"name": "You", "currency": None, "value": portfolio, "own": True}] + sorted(
        markets, key=lambda row: (row["value"] is None, -(row["value"] or 0))
    )
    body, lines = [], [narrative]
    for row in rows:
        value, own = row["value"], row.get("own")
        name = html.escape(str(row["name"]))
        width = 0 if value is None else max(1, round(abs(value) / scale * 100))
        color = RED if value is not None and value < 0 else GREEN if own else PURPLE
        bar = "" if value is None else (
            f'<table role="presentation" width="{width}%" border="0" cellpadding="0" cellspacing="0" style="width:{width}%;">{_bar_cell(color, 12)}</table>'
        )
        currency = f'<br><span style="font-size:11px;font-weight:400;color:#64748b;">{html.escape(str(row["currency"]))}</span>' if row["currency"] else ""
        body.append(
            f'<tr><td width="34%" style="padding:9px 8px 9px 0;font-size:13px;line-height:1.35;font-weight:{800 if own else 600};color:{"#ffffff" if own else "#cbd5e1"};">{name}{currency}</td>'
            f'<td style="padding:9px 0;">{bar}</td>'
            f'<td width="76" align="right" style="padding:9px 0 9px 8px;font-size:14px;font-weight:700;color:{_tone(value)};white-space:nowrap;">{_fmt_pct(value)}</td></tr>'
        )
        lines.append(f"  - {row['name']}: {_fmt_pct(value)}")
    header = _chapter_header("RETURNS, SIDE BY SIDE", "You against the markets.", narrative)
    footnote = _note("Market returns are in their own currencies, not converted to PLN.")
    return _chapter(header + f"{TABLE}>{''.join(body)}</table>" + footnote), "\n".join(lines)


def _stack(parts: list[tuple[float, str]]) -> str:
    total = sum(value for value, _ in parts)
    cells = "".join(
        f'<td width="{value / total * 100:.2f}%" height="14" bgcolor="{color}" style="height:14px;background-color:{color};font-size:0;line-height:0;">&nbsp;</td>'
        for value, color in parts if value > 0
    )
    return f'{TABLE} style="table-layout:fixed;margin-bottom:16px;"><tr>{cells}</tr></table>'


def _cell(content: str, *, first: bool = False, align: str = "right", color: str = "#cbd5e1", bold: bool = False) -> str:
    border = "" if first else "border-top:1px solid #152038;"
    return (
        f'<td align="{align}" bgcolor="{CARD}" style="padding:10px 12px;{border}background-color:{CARD};font-size:13px;'
        f'line-height:1.4;font-weight:{700 if bold else 400};color:{color};">{content}</td>'
    )


def _card(rows: list[str]) -> str:
    return f'{TABLE} bgcolor="{CARD}" style="background-color:{CARD};border:1px solid {LINE};border-radius:10px;">{"".join(rows)}</table>'


def _dot(color: str) -> str:
    return f'<span style="display:inline-block;width:8px;height:8px;border-radius:999px;background-color:{color};margin-right:8px;vertical-align:middle;"></span>'


def _small(value: str) -> str:
    return f'<br><span style="font-size:11px;font-weight:400;color:#64748b;">{value}</span>'


def _wallets_chapter(document: dict, hide_cash: bool) -> tuple[str, str]:
    wallets = sorted(document.get("wallet_performance") or [], key=lambda row: -(_number(row.get("end_value_pln")) or 0))
    total = sum(_number(row.get("end_value_pln")) or 0 for row in wallets)
    if total <= 0:
        return "", ""
    colors = email_service._ALLOCATION_COLORS
    rows, parts, lines = [], [], []
    for index, wallet in enumerate(wallets[:TOP_WALLETS]):
        value, twr = _number(wallet.get("end_value_pln")), _number(wallet.get("twr_pct"))
        color = colors[index % len(colors)]
        parts.append((value or 0, color))
        share = "No data" if value is None else f"{value / total * 100:.1f}%"
        amount = "" if hide_cash or value is None else _small(_money(value))
        rows.append("<tr>" + _cell(_dot(color) + html.escape(str(wallet["name"])), first=not index, align="left", color="#f1f5f9", bold=True)
                    + _cell(share + amount, first=not index) + _cell(_fmt_pct(twr), first=not index, color=_tone(twr), bold=True) + "</tr>")
        lines.append(f"  - {wallet['name']}: {share} of the portfolio, return {_fmt_pct(twr)}")
    narrative = "Share of the whole portfolio, and each wallet's own return."
    rest = len(wallets) - TOP_WALLETS
    if rest > 0:
        top = sum(value for value, _ in parts)
        parts.append((total - top, email_service._ALLOCATION_OTHER_COLOR))
        top_share = f"{top / total * 100:.1f}".removesuffix(".0")
        others = "The other wallet holds" if rest == 1 else f"The other {rest} wallets hold"
        narrative = f"Your {TOP_WALLETS} biggest wallets hold {top_share}% of your total value. {others} the rest."
    header = _chapter_header("YOUR WALLETS", "Where the money works.", narrative)
    return _chapter(header + _stack(parts) + _card(rows)), "\n".join([f"Wallets: {narrative}", *lines])


def _turnover_story(document: dict, hide_cash: bool) -> str:
    trading = document.get("trading_activity") or {}
    turnover = _number(trading.get("turnover_pln"))
    if not turnover:
        return ""
    values = [_number(document.get("start_value_pln"))] + [_number(row.get("end_value_pln")) for row in document.get("monthly_returns") or []]
    known = [value for value in values if value]
    ratio = f"{turnover / (sum(known) / len(known)):.1f} times your average portfolio value" if known else ""
    if hide_cash:
        return f"Your total turnover was {_bold(ratio)}." if ratio else ""
    bought, sold = _money(trading.get("buy_total_pln")), _money(trading.get("sell_total_pln"))
    story = f"Your total turnover was {_bold(_money(turnover))}: {bought} bought and {sold} sold."
    return story + (f" That is {ratio}." if ratio else "")


def _activity_chapter(document: dict, hide_cash: bool) -> tuple[str, str]:
    trading, biggest = document.get("trading_activity") or {}, document.get("biggest_position")
    trades, assets = int(trading.get("transaction_count") or 0), int(trading.get("asset_count") or 0)
    if trades:
        title = f"{trades} trade{'s' if trades != 1 else ''}, {assets} investment{'s' if assets != 1 else ''}."
        narrative = f"{int(trading.get('buy_count') or 0)} times you bought, {int(trading.get('sell_count') or 0)} times you sold."
    else:
        title, narrative = "No trades.", "You bought nothing and sold nothing. That takes patience too."
    content, lines = _chapter_header("WHAT YOU DID", title, narrative), [f"{title} {narrative}"]
    turnover = _turnover_story(document, hide_cash)
    if turnover:
        content += _paragraph(turnover)
        lines.append(_plain(turnover))
    if biggest:
        name = email_service._resolve_holding_display_name(biggest.get("name"), biggest.get("ticker"), max_length=24)
        weight = _number(biggest["weight_pct"]) or 0
        amount = "" if hide_cash else f"{_bold(_money(biggest['value_pln']))}, or "
        story = f"Your biggest position was {_bold(html.escape(name))}. On {_day(biggest['date'])} it reached {amount}{_bold(f'{weight:.0f}%')} of your portfolio."
        if weight >= 50:
            story += " More than half of everything, in one place. Bold."
        content += _paragraph(story)
        lines.append(_plain(story))
    return _chapter(content), "\n".join(lines)


def _allocation_rows(document: dict) -> tuple[list[dict], list[dict]]:
    """Return the year-end top holdings with cash, and former top holdings that dropped out."""
    sides = {}
    for side in ("start", "end"):
        values = [row for row in document.get(f"{side}_allocation") or [] if (_number(row.get("value_pln")) or 0) > 0]
        total = sum(float(row["value_pln"]) for row in values)
        sides[side] = {str(row["ticker"]): (float(row["value_pln"]), float(row["value_pln"]) / total * 100, row) for row in values}
    empty = (0.0, 0.0, {})
    rows = []
    for ticker in set(sides["start"]) | set(sides["end"]):
        start, end = sides["start"].get(ticker, empty), sides["end"].get(ticker, empty)
        source = end[2] or start[2]
        rows.append({"name": "Cash" if source.get("is_cash") else email_service._resolve_holding_display_name(source.get("name"), ticker, max_length=20),
                     "is_cash": bool(source.get("is_cash")), "start": start[:2], "end": end[:2]})
    holdings = [row for row in rows if not row["is_cash"]]
    by_end = sorted(holdings, key=lambda row: (-row["end"][1], row["name"]))
    shown = [row for row in by_end if row["end"][1]][:TOP_HOLDINGS]
    by_start = sorted((row for row in holdings if row["start"][1]), key=lambda row: (-row["start"][1], row["name"]))
    dropped = [row for row in by_start[:TOP_HOLDINGS] if row not in shown]
    rest = [row for row in holdings if row not in shown]
    for row, color in zip(shown, HOLDING_COLORS):
        row["color"] = color
    if rest:
        combined = {side: (sum(row[side][0] for row in rest), sum(row[side][1] for row in rest)) for side in ("start", "end")}
        shown = shown + [{"name": "Everything else", "color": email_service._ALLOCATION_OTHER_COLOR, **combined}]
    return shown + [{**row, "color": email_service._ALLOCATION_CASH_COLOR} for row in rows if row["is_cash"]], dropped


def _allocation_chapter(document: dict, hide_cash: bool) -> tuple[str, str]:
    rows, dropped = _allocation_rows(document)
    if not any(row["end"][1] for row in rows):
        return "", ""
    has_start = any(row["start"][1] for row in rows)
    end_label = _day(document["end_date"])
    held = sum(not row.get("is_cash") for row in document.get("end_allocation") or [])
    cash = sum(row["end"][1] for row in rows if row.get("is_cash"))
    next_step = "You now hold" if document.get("is_partial") else f"You start {int(document['year']) + 1} with"
    narrative = f"{next_step} {held} holding{'s' if held != 1 else ''} and {cash:.0f}% in cash."
    if held > TOP_HOLDINGS:
        narrative += f" Here are the {TOP_HOLDINGS} biggest."
    label = '<div style="font-size:12px;color:#94a3b8;margin-bottom:6px;">{}</div>'
    bars = label.format("Start of the year") + _stack([(row["start"][1], row["color"]) for row in rows]) if has_start else ""
    bars += label.format(end_label) + _stack([(row["end"][1], row["color"]) for row in rows])

    def side(row: dict, key: str) -> str:
        value, weight = row[key]
        if not weight:
            return "&ndash;"
        return f"{weight:.1f}%" + ("" if hide_cash else _small(_money(value)))

    table = ["<tr>" + _cell("Holding", first=True, align="left", color="#64748b")
             + (_cell("Start", first=True, color="#64748b") if has_start else "") + _cell(end_label, first=True, color="#64748b") + "</tr>"]
    lines = [narrative]
    for row in rows:
        table.append("<tr>" + _cell(_dot(row["color"]) + html.escape(row["name"]), align="left", color="#f1f5f9", bold=True)
                     + (_cell(side(row, "start")) if has_start else "") + _cell(side(row, "end"), bold=True) + "</tr>")
        before = f"{row['start'][1]:.1f}% -> " if has_start else ""
        lines.append(f"  - {row['name']}: {before}{row['end'][1]:.1f}%")
    farewell = ""
    if dropped:
        gone = [f"{row['name']} ({row['start'][1]:.1f}%, {'now ' + format(row['end'][1], '.1f') + '%' if row['end'][1] else 'sold'})" for row in dropped]
        lines.append(f"Big at the start, not in the list above: {', '.join(gone)}")
        farewell = (
            f'<div style="font-size:10px;font-weight:800;letter-spacing:1px;color:#64748b;margin:22px 0 8px;">BIG AT THE START, NOT IN THE LIST ABOVE</div>'
            f'<div style="font-size:14px;line-height:1.7;color:#cbd5e1;">{html.escape(", ".join(gone))}</div>'
        )
    header = _chapter_header("THEN AND NOW", "How you started, how you stand." if has_start else "Where your money sits.", narrative)
    return _chapter(header + bars + _card(table) + farewell), "\n".join(lines)


def _hero(document: dict, name: str, hide_cash: bool) -> tuple[str, str]:
    year, partial = int(document["year"]), bool(document.get("is_partial"))
    twr = _number(document.get("overall_twr_pct")) or 0.0
    if twr > 0:
        headline = "A good year so far." if partial else "A good year."
    elif twr < 0:
        headline = "A hard year so far." if partial else "A hard year. You are still here."
    else:
        headline = "Right where you started."
    period = f"{year}, through {_day(document['end_date'])}" if partial else str(year)
    subline = f"Your portfolio returned {_fmt_pct(twr)} in {period}."
    journey = document.get("journey") or {}
    benchmark = _number(journey.get("benchmark_return_pct"))
    pills = [("DRAWDOWN", _fmt_pct(document.get("max_drawdown_pct"), show_sign=False), MUTED)]
    if not hide_cash:
        gain = _number(document.get("overall_nominal_change_pln"))
        pills.insert(0, ("GAIN / LOSS", _fmt_money(gain) if gain is not None else "No data", _tone(gain)))
    if benchmark is not None:
        spread = twr - benchmark
        label = html.escape(str(journey.get("benchmark_id") or "Benchmark").replace("_", " "))
        pills.append((f"VS {label}", f"{'+' if spread > 0 else ''}{spread:.2f}pp", _tone(spread)))
    pill_cells = "".join(
        f'<div style="display:inline-block;margin:4px 3px;background-color:#0d1525;border:1px solid {LINE};border-radius:20px;padding:8px 12px;text-align:center;">'
        f'<div style="font-size:9px;color:#64748b;font-weight:700;letter-spacing:0.5px;margin-bottom:2px;">{label}</div>'
        f'<div style="font-size:13px;font-weight:700;color:{color};white-space:nowrap;">{value}</div></div>'
        for label, value, color in pills
    )
    markup = (
        f'    <tr><td bgcolor="{BG}" style="padding:52px 24px 44px;text-align:center;background-color:{BG};background:radial-gradient(ellipse at 50% 0%,#0d1d35 0%,{BG} 70%);">'
        f'<div style="font-size:10px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;color:#64748b;margin-bottom:14px;">A LETTER ABOUT YOUR YEAR</div>'
        f'<div style="font-size:18px;color:#cbd5e1;margin-bottom:12px;">Dear {html.escape(name)},</div>'
        f'<div class="hero-number" style="font-size:72px;font-weight:800;letter-spacing:-3px;color:{_tone(twr)};line-height:1;margin-bottom:14px;">{_fmt_pct(twr)}</div>'
        f'<div style="font-size:18px;font-weight:600;color:#f8fafc;margin-bottom:6px;">{headline}</div>'
        f'<div style="font-size:14px;color:{MUTED};margin-bottom:24px;">{subline}</div>'
        f'<div>{pill_cells}</div></td></tr>'
    )
    return markup, f"{headline} {subline}"


def render_yearly_letter(user_profile: dict, document: dict, hide_cash: bool | None = None,
                         chart_src: str = "") -> tuple[str, str, str]:
    """Return subject, plain text and HTML. Hidden amounts are left out, not masked."""
    if hide_cash is None:
        settings = user_profile.get("settings") or {}
        hide_cash = bool(settings.get("hideCashInNotifications") or settings.get("hideAmountsInNotifications"))
    year, partial = int(document["year"]), bool(document.get("is_partial"))
    name = str(user_profile.get("nickname") or "Investor")
    app_url = os.environ.get("APP_URL", "https://roastfolio.app")
    subject = f"Your {year}{' so far' if partial else ''}: a letter from your portfolio ({_fmt_pct(document.get('overall_twr_pct'))})"

    hero_html, hero_text = _hero(document, name, hide_cash)
    chapters = [
        _money_chapter(document, hide_cash), _journey_chapter(document, chart_src),
        _moments_chapter(document, hide_cash), _markets_chapter(document),
        _wallets_chapter(document, hide_cash), _activity_chapter(document, hide_cash), _allocation_chapter(document, hide_cash),
    ]
    closing = "The year is not over yet." if partial else "Same time next year?"
    sign_off = _chapter(_paragraph(closing) + _paragraph(f"Yours,<br>{_bold('your portfolio')}"))
    separator = _chapter_separator()
    rows = hero_html + "".join(separator + markup for markup, _ in chapters if markup) + separator + sign_off
    text = "\n\n".join([
        f"Dear {name},", hero_text, *(content for _, content in chapters if content), closing, "Yours,\nyour portfolio",
        f"Open the full audit: {app_url}",
        "You received this email because email notifications are enabled in Roastfolio. You can change this in User Settings.",
    ])
    label = f"{year} SO FAR" if partial else str(year)
    return subject, text, email_service.render_email_document(subject, label, rows, app_url)


def send_yearly_letter(user_profile: dict, document: dict, recipients: list[str] | None = None,
                       ses_client: Any = None, hide_cash: bool | None = None) -> dict:
    if recipients is None:
        recipients = email_service.get_recipient_emails(user_profile)
    chart = render_journey_png(document)
    content = render_yearly_letter(user_profile, document, hide_cash, f"cid:{CHART_ID}" if chart else "")
    return email_service.deliver_email(content, recipients, ses_client, {CHART_ID: chart} if chart else None)


def send_yearly_letter_if_enabled(user_profile: dict, document: dict, ses_client: Any = None) -> dict:
    """Automatic delivery follows the same switch, recipients and privacy setting as the monthly recap."""
    if not email_service.notifications_enabled(user_profile):
        return {"success": False, "skipped": True, "reason": "Notifications disabled"}
    return send_yearly_letter(user_profile, document, ses_client=ses_client)
