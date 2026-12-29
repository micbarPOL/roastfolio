"""Deterministic, data-grounded story beats for annual portfolio reports."""
from __future__ import annotations

from datetime import date
from decimal import Decimal


def _value(value):
    return None if value is None else Decimal(str(value))


def build_yearly_story(year: int, annual_twr_pct, benchmark_return_pct, max_drawdown_pct,
                       end_drawdown_pct, ath_dates: list[str], monthly_returns: list[dict],
                       quarterly_returns: list[dict], transaction_count: int) -> dict:
    annual = _value(annual_twr_pct)
    benchmark = _value(benchmark_return_pct)
    deepest = _value(max_drawdown_pct)
    ending = _value(end_drawdown_pct)
    months = {int(item["month"]): _value(item.get("twr_pct")) for item in monthly_returns}
    quarters = {int(item["quarter"]): _value(item.get("twr_pct")) for item in quarterly_returns}

    if annual is None:
        headline = "Not enough history to tell this year's return story."
        summary = "A return needs two dated observations. Missing history is not a zero return."
    elif annual < 0:
        headline = "A down year. The benchmark is context, not a consolation prize."
        summary = f"The portfolio returned {annual:.2f}%. A relative win cannot turn a loss into a gain."
    elif (quarters.get(3) is not None and quarters[3] < Decimal("-3")
          and quarters.get(4) is not None and quarters[4] > 0
          and ending is not None and ending <= Decimal("-1") and ath_dates
          and str(ath_dates[-1])[5:7] in {"10", "11", "12"}):
        ath_month = date.fromisoformat(str(ath_dates[-1])[:10]).strftime("%B")
        headline = f"You made a new high in {ath_month}, after the summer drawdown. The year still ended below it."
        summary = f"Q3 fell {abs(quarters[3]):.2f}%; Q4 recovered {quarters[4]:.2f}%. Annual return was {annual:.2f}%, ending {abs(ending):.2f}% below the {ath_month} high."
    elif ending is not None and ending <= Decimal("-1") and ath_dates:
        headline = "You made a new high, then ended the year below it."
        summary = f"The portfolio returned {annual:.2f}% for the year and finished {abs(ending):.2f}% below its running performance high."
    elif quarters.get(3) is not None and quarters[3] < Decimal("-3") and quarters.get(4) is not None and quarters[4] > 0:
        headline = "The summer drawdown tested the year. The fourth quarter rebuilt it."
        summary = f"After a {quarters[3]:.2f}% Q3, the portfolio recovered {quarters[4]:.2f}% in Q4 and finished the year up {annual:.2f}%."
    elif quarters.get(1) is not None and quarters[1] >= Decimal("5") and quarters.get(3) is not None and quarters[3] < Decimal("-3"):
        headline = "A strong opening. A difficult third quarter."
        summary = f"Q1 gained {quarters[1]:.2f}%; Q3 gave back {abs(quarters[3]):.2f}%. The full-year result was {annual:.2f}%."
    else:
        headline = "A positive year, with every quarter adding a different chapter."
        summary = f"The portfolio returned {annual:.2f}% across the year. The path matters as much as the closing number."

    if benchmark is None or annual is None:
        benchmark_story = "Benchmark comparison unavailable for this period."
        spread = None
    else:
        spread = annual - benchmark
        verb = "outperformed" if spread > 0 else "underperformed" if spread < 0 else "matched"
        benchmark_story = f"Portfolio {annual:+.2f}% versus benchmark {benchmark:+.2f}%: {verb} by {abs(spread):.2f} percentage points."

    quarter_stories = []
    for item in quarterly_returns:
        quarter = int(item["quarter"])
        value = _value(item.get("twr_pct"))
        if value is None:
            text = "Insufficient dated observations for a quarterly return."
        elif value <= Decimal("-5"):
            text = f"The portfolio fell {abs(value):.2f}% this quarter. This marks a drawdown, not its cause."
        elif value < 0:
            text = f"A {abs(value):.2f}% pullback interrupted the prior trend."
        elif value >= Decimal("5"):
            text = f"A strong quarter: {value:.2f}% time-weighted return."
        elif value > 0:
            text = f"The portfolio advanced {value:.2f}% this quarter."
        else:
            text = "The quarter ended near its starting performance level."
        quarter_stories.append({"quarter": quarter, "twr_pct": value, "commentary": text})

    if ending is not None and ending <= Decimal("-1"):
        ending_story = f"The year closed {abs(ending):.2f}% below the running unit-price high; recovery remains open."
    elif ending is not None and ending == 0:
        ending_story = "The year ended at the running unit-price high."
    elif ending is not None:
        ending_story = "The year ended above the previous unit-price high."
    else:
        ending_story = "Year-end drawdown is unavailable without dated unit-price history."

    return {
        "headline": headline,
        "summary": summary,
        "benchmark_story": benchmark_story,
        "benchmark_spread_pp": spread,
        "deepest_drawdown_pct": deepest,
        "deepest_drawdown_story": (
            f"The deepest observed drawdown was {abs(deepest):.2f}%. It describes the path, not the annual return."
            if deepest is not None else "Deepest drawdown is unavailable for this period."
        ),
        "ath_count": len(ath_dates or []),
        "ath_dates": list(ath_dates or []),
        "quarter_stories": quarter_stories,
        "ending_story": ending_story,
        "activity_story": (
            f"{transaction_count} buys and sells were recorded. Turnover measures trading volume, not investment return."
            if transaction_count else "No buy or sell transactions were recorded; this does not imply zero portfolio return."
        ),
    }
