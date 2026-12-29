"""Pre-compile Roastfolio monthly audit documents for DynamoDB."""

from __future__ import annotations

import calendar
import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import boto3
from observability import instrument_table

import db
import diary_handler
import portfolio_avco
import portfolios
import retirement_plans
import snapshots
import monthly_commentary
import yearly_commentary


ZERO = Decimal("0")
MONEY = Decimal("0.01")
PCT = Decimal("0.0001")
MARKET_CONTEXT_IDS = ("WIG", "DAX", "FTSE100", "SP500", "NASDAQ", "MSCI_WORLD")
YEARLY_SCHEMA_VERSION = 4


def _decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value in (None, ""):
        return ZERO
    return Decimal(str(value))


def _money(value: Any) -> Decimal:
    return _decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP)


def _pct(value: Any) -> Decimal:
    return _decimal(value).quantize(PCT, rounding=ROUND_HALF_UP)


def _month_bounds(year: int, month: int) -> tuple[date, date, date]:
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12")
    start = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, next_month, next_month.fromordinal(next_month.toordinal() - 1)


def _snapshot_date(item: dict) -> str:
    return str(item.get("snapshotDate") or item.get("date") or "")[:10]


def _ordered_snapshots(items: list[dict]) -> list[dict]:
    return sorted((item for item in items if _snapshot_date(item)), key=_snapshot_date)


def _with_unit_prices(items: list[dict]) -> list[dict]:
    ordered = _ordered_snapshots(items)
    if all(item.get("unitPrice") not in (None, "") for item in ordered):
        return ordered
    calculated = snapshots.calculate_virtual_unit_series(ordered)
    by_date = {str(row.get("date")): row.get("unit_price") for row in calculated}
    return [{**item, "unitPrice": item.get("unitPrice") or by_date.get(_snapshot_date(item))} for item in ordered]


def _period_boundaries(items: list[dict], start: date, next_month: date) -> tuple[dict | None, dict | None]:
    ordered = _ordered_snapshots(items)
    start_key = start.isoformat()
    end_key = next_month.isoformat()
    month_snaps = [item for item in ordered if start_key <= _snapshot_date(item) < end_key]
    if not month_snaps:
        return None, None
    # Baseline: last snapshot in the immediately preceding month (e.g. Aug 31 close for September)
    prev_month_end = start - timedelta(days=1)
    prev_month_start = date(prev_month_end.year, prev_month_end.month, 1).isoformat()
    prev_snaps = [item for item in ordered if prev_month_start <= _snapshot_date(item) < start_key]
    start_snapshot = prev_snaps[-1] if prev_snaps else month_snaps[0]
    # End: last snapshot within the target month (e.g. Sep 30 close for September), never next month's day 1
    end_snapshot = month_snaps[-1]
    return start_snapshot, end_snapshot


def _monthly_performance(items: list[dict], start: date, next_month: date, cash_flow: Decimal) -> dict:
    ordered = _with_unit_prices(items)
    start_snapshot, end_snapshot = _period_boundaries(ordered, start, next_month)
    if not start_snapshot or not end_snapshot:
        return {
            "start_value_pln": ZERO,
            "end_value_pln": ZERO,
            "twr_pct": ZERO,
            "nominal_change_pln": ZERO,
        }

    start_value = _decimal(start_snapshot.get("portfolioValue"))
    end_value = _decimal(end_snapshot.get("portfolioValue"))
    start_unit = _decimal(start_snapshot.get("unitPrice"))
    end_unit = _decimal(end_snapshot.get("unitPrice"))
    twr_pct = ((end_unit / start_unit) - Decimal("1")) * Decimal("100") if start_unit else ZERO
    return {
        "start_value_pln": _money(start_value),
        "end_value_pln": _money(end_value),
        "twr_pct": _pct(twr_pct),
        "nominal_change_pln": _money(end_value - start_value - cash_flow),
    }


def _transaction_value(transaction: dict) -> Decimal:
    return abs(_decimal(transaction.get("value")))


def selected_benchmark(user_id: str) -> str:
    profile = db.get_user(user_id) or {}
    benchmark_id = (profile.get("settings") or {}).get("benchmark", db.DEFAULT_BENCHMARK)
    return benchmark_id if benchmark_id in db.BENCHMARKS else db.DEFAULT_BENCHMARK


def _benchmark_daily(benchmark_id: str, start: date, end: date) -> dict[str, Decimal]:
    # Runtime import avoids coupling the API module's imports to the generator.
    from handler import load_benchmark_cache, fetch_benchmark_history, save_benchmark_cache

    cache = load_benchmark_cache(benchmark_id)
    start_key, end_key = start.isoformat(), end.isoformat()
    covered = any(
        row.get("start", "9999") <= start_key and row.get("end", "") >= end_key
        for row in cache.get("daily_ranges", [])
    )
    dates = {row.get("t") for row in cache.get("daily", [])}
    required_weekdays = {
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
        if (start + timedelta(days=offset)).weekday() < 5
    }
    if not covered and not required_weekdays.issubset(dates):
        updated = fetch_benchmark_history(
            benchmark_id, db.BENCHMARKS[benchmark_id]["ticker"], cache,
            start_date=start_key, end_date=end_key,
        )
        if updated != cache:
            save_benchmark_cache(benchmark_id, updated)
        cache = updated
    prices = {}
    for row in cache.get("daily", []):
        try:
            price = _decimal(row.get("c"))
            day = date.fromisoformat(str(row.get("t"))).isoformat()
            if price.is_finite() and price > ZERO:
                prices[day] = price
        except (ValueError, ArithmeticError):
            continue
    return prices


def _asof_close(prices: dict[str, Decimal], day: str) -> tuple[str | None, Decimal | None]:
    # A boundary may be a weekend/holiday. Disclose the actual quote date and
    # never use a future quote or an indefinitely stale price.
    earliest = (date.fromisoformat(day) - timedelta(days=7)).isoformat()
    quote_day = max((key for key in prices if earliest <= key <= day), default=None)
    return quote_day, prices.get(quote_day) if quote_day else None


def _price_return(start_price: Decimal | None, end_price: Decimal | None) -> Decimal | None:
    if start_price is None or end_price is None or start_price <= ZERO:
        return None
    return _pct((end_price / start_price - 1) * 100)


def _journey(items: list[dict], start: date, next_month: date, benchmark_id: str,
             prices: dict[str, Decimal]) -> dict:
    meta = db.BENCHMARKS[benchmark_id]
    result = {
        "benchmark_id": benchmark_id, "benchmark_name": meta["name"],
        "benchmark_currency": meta["currency"], "points": [],
        "benchmark_return_pct": None, "start_date": None, "end_date": None,
        "benchmark_start_price_date": None, "benchmark_end_price_date": None,
    }
    ordered = _with_unit_prices(items)
    first, last = _period_boundaries(ordered, start, next_month)
    if not first or not last:
        return result
    first_day, last_day = _snapshot_date(first), _snapshot_date(last)
    start_quote, base_price = _asof_close(prices, first_day)
    end_quote, end_price = _asof_close(prices, last_day)
    base_unit = _decimal(first.get("unitPrice"))
    units = {_snapshot_date(row): _decimal(row.get("unitPrice")) for row in ordered}
    days = sorted({day for day in set(units) | set(prices) if first_day <= day <= last_day})
    result.update({
        "start_date": first_day, "end_date": last_day,
        "benchmark_start_price_date": start_quote, "benchmark_end_price_date": end_quote,
        "benchmark_return_pct": _price_return(base_price, end_price),
        "points": [{
            "date": day,
            "portfolio_pct": _price_return(base_unit, units.get(day)) if units.get(day, ZERO) > ZERO else None,
            # No interpolation or forward-filled daily points, even on weekends.
            "benchmark_pct": _price_return(base_price, prices.get(day)),
        } for day in days],
    })
    return result


def _stored_benchmark_return(benchmark_id: str, ym: str) -> Decimal | None:
    try:
        import benchmark_returns as br
        tbl = br._table()
        res = tbl.get_item(Key={"userId": br._BENCHMARK_PK, "sk": br._sk(benchmark_id, ym)})
        item = res.get("Item")
        if item and item.get("returnPct") is not None:
            return _pct(item["returnPct"])
    except Exception:
        pass
    return None


def _market_comparison(user_id: str, items: list[dict], start: date, next_month: date,
                       benchmark_id: str | None = None, allow_monthly_fallback: bool = True) -> dict:
    benchmark_id = benchmark_id or selected_benchmark(user_id)
    if benchmark_id not in db.BENCHMARKS:
        raise ValueError("Unknown benchmark")
    _, last = _period_boundaries(items, start, next_month)
    end = max(next_month, date.fromisoformat(_snapshot_date(last))) if last else next_month
    histories = {
        bid: _benchmark_daily(bid, start - timedelta(days=8), end)
        for bid in dict.fromkeys((benchmark_id, *MARKET_CONTEXT_IDS))
    }
    market_context = []
    ym = start.strftime("%Y-%m")
    for bid in MARKET_CONTEXT_IDS:
        meta = db.BENCHMARKS[bid]
        baseline_day, baseline = _asof_close(histories[bid], (start - timedelta(days=1)).isoformat())
        close_day, close = _asof_close(histories[bid], (next_month - timedelta(days=1)).isoformat())
        ret_pct = _price_return(baseline, close)
        if ret_pct is None and allow_monthly_fallback:
            ret_pct = _stored_benchmark_return(bid, ym)
        market_context.append({
            "id": bid, "name": meta["name"], "currency": meta["currency"],
            "return_pct": ret_pct,
            "start_price_date": baseline_day, "end_price_date": close_day,
        })
    return {"journey": _journey(items, start, next_month, benchmark_id, histories[benchmark_id]),
            "market_context": market_context}


def _trading_activity(transactions: list[dict]) -> dict:
    # Ledger value is the settled PLN amount (BUY includes commission; SELL
    # and DIVIDEND are net of stored fees/tax). currency describes the asset.
    totals = {kind: ZERO for kind in ("BUY", "SELL", "DIVIDEND")}
    trades = []
    for tx in transactions:
        kind = str(tx.get("type") or "").upper()
        if kind not in totals:
            continue
        value = _transaction_value(tx)
        totals[kind] += value
        if kind in {"BUY", "SELL"}:
            entry = {"date": str(tx.get("transactionDate") or "")[:10],
                     "type": kind, "ticker": tx.get("ticker") or tx.get("holdingId"),
                     "value_pln": _money(value)}
            if tx.get("name"):
                entry["name"] = tx.get("name")
            trades.append(entry)
    return {
        "buy_total_pln": _money(totals["BUY"]), "sell_total_pln": _money(totals["SELL"]),
        "turnover_pln": _money(totals["BUY"] + totals["SELL"]),
        "dividend_total_pln": _money(totals["DIVIDEND"]), "transaction_count": len(trades),
        "largest_transactions": sorted(trades, key=lambda tx: (-tx["value_pln"], tx["date"], str(tx["ticker"])))[:5],
    }


def _transactions_in_period(transactions: list[dict], start: date, next_month: date) -> list[dict]:
    start_key = start.isoformat()
    end_key = next_month.isoformat()
    return [
        transaction for transaction in transactions
        if start_key <= str(transaction.get("transactionDate") or "")[:10] < end_key
    ]


def _cash_flow(transactions: list[dict]) -> Decimal:
    return _cash_flow_breakdown(transactions)["net_cash_flow_pln"]


def _cash_flow_breakdown(transactions: list[dict]) -> dict:
    deposits = ZERO
    withdrawals = ZERO
    for transaction in transactions:
        transaction_type = str(transaction.get("type") or "").upper()
        if transaction_type == "DEPOSIT":
            deposits += _transaction_value(transaction)
        elif transaction_type == "WITHDRAWAL":
            withdrawals += _transaction_value(transaction)
    return {
        "deposits_pln": _money(deposits),
        "withdrawals_pln": _money(withdrawals),
        "net_cash_flow_pln": _money(deposits - withdrawals),
    }


def _extremes(items: list[dict], transactions: list[dict], start: date, next_month: date, month_end: date) -> dict:
    ordered = _with_unit_prices(items)
    start_key = start.isoformat()
    end_key = next_month.isoformat()
    through_month = [item for item in ordered if _snapshot_date(item) < end_key]
    month_items = [item for item in through_month if _snapshot_date(item) >= start_key]
    before_month = [item for item in through_month if _snapshot_date(item) < start_key]
    if not month_items:
        return {
            "is_new_ath": False,
            "ath_date": None,
            "ath_value_pln": None,
            "days_since_ath": None,
            "max_drawdown_pct": ZERO,
            "max_drawdown_date": None,
            "start_drawdown_pct": ZERO,
            "end_drawdown_pct": ZERO,
            "trajectory_delta_pp": ZERO,
            "drawdown_trajectory_pct": [],
            "best_day": None,
            "worst_day": None,
        }

    previous_ath = max((_decimal(item.get("portfolioValue")) for item in before_month), default=Decimal("-Infinity"))
    monthly_ath_item = max(month_items, key=lambda item: _decimal(item.get("portfolioValue")))
    monthly_ath_value = _decimal(monthly_ath_item.get("portfolioValue"))
    is_new_ath = monthly_ath_value > previous_ath

    running_ath = previous_ath
    ath_dates = []
    for item in month_items:
        val = _decimal(item.get("portfolioValue"))
        if val > running_ath:
            running_ath = val
            ath_dates.append(_snapshot_date(item))

    running_value_ath = Decimal("-Infinity")
    last_ath_date = None
    running_unit_ath = ZERO
    drawdowns: dict[str, Decimal] = {}
    for item in through_month:
        item_date = _snapshot_date(item)
        value = _decimal(item.get("portfolioValue"))
        if value >= running_value_ath:
            running_value_ath = value
            last_ath_date = item_date
        unit_price = _decimal(item.get("unitPrice"))
        running_unit_ath = max(running_unit_ath, unit_price)
        drawdowns[item_date] = ((unit_price / running_unit_ath) - Decimal("1")) * Decimal("100") if running_unit_ath else ZERO

    month_drawdowns = [(item, drawdowns[_snapshot_date(item)]) for item in month_items]
    max_drawdown_item, max_drawdown = min(month_drawdowns, key=lambda pair: pair[1])
    start_drawdown = month_drawdowns[0][1]
    end_drawdown = month_drawdowns[-1][1]

    cash_flow_by_date: dict[str, Decimal] = defaultdict(Decimal)
    for transaction in transactions:
        transaction_date = str(transaction.get("transactionDate") or "")[:10]
        transaction_type = str(transaction.get("type") or "").upper()
        if transaction_type == "DEPOSIT":
            cash_flow_by_date[transaction_date] += _transaction_value(transaction)
        elif transaction_type == "WITHDRAWAL":
            cash_flow_by_date[transaction_date] -= _transaction_value(transaction)

    daily_moves = []
    for index, item in enumerate(through_month):
        item_date = _snapshot_date(item)
        if item_date < start_key or index == 0:
            continue
        previous = through_month[index - 1]
        prev_val = _decimal(previous.get("portfolioValue"))
        move = (
            _decimal(item.get("portfolioValue"))
            - prev_val
            - cash_flow_by_date.get(item_date, ZERO)
        )
        pct = (move / prev_val * Decimal("100")) if prev_val > 0 else ZERO
        daily_moves.append({
            "date": item_date,
            "change_pln": _money(move),
            "change_pct": _pct(pct),
            "is_ath": item_date in ath_dates,
        })

    best_day = max(daily_moves, key=lambda item: item["change_pln"]) if daily_moves else None
    worst_day = min(daily_moves, key=lambda item: item["change_pln"]) if daily_moves else None
    return {
        "is_new_ath": is_new_ath,
        "ath_date": _snapshot_date(monthly_ath_item) if is_new_ath else None,
        "ath_value_pln": _money(monthly_ath_value) if is_new_ath else None,
        "days_since_ath": (month_end - date.fromisoformat(last_ath_date)).days if last_ath_date else None,
        "max_drawdown_pct": _pct(max_drawdown),
        "max_drawdown_date": _snapshot_date(max_drawdown_item),
        "start_drawdown_pct": _pct(start_drawdown),
        "end_drawdown_pct": _pct(end_drawdown),
        "trajectory_delta_pp": _pct(end_drawdown - start_drawdown),
        "drawdown_trajectory_pct": [_pct(drawdown) for _, drawdown in month_drawdowns],
        "best_day": best_day,
        "worst_day": worst_day,
        "daily_moves": daily_moves,
        "ath_dates": ath_dates,
    }


def _calculate_streaks(items: list[dict], year: int, month: int, current_twr_pct: Decimal, benchmark_return_pct: Decimal) -> dict:
    from monthly_commentary import MonthStats
    
    returns = []
    # Loop backward month by month
    y, m = year, month
    for _ in range(60): # 5 years max history
        m -= 1
        if m == 0:
            y -= 1
            m = 12
        start, next_month, _ = _month_bounds(y, m)
        perf = _monthly_performance(items, start, next_month, ZERO)
        start_snapshot, end_snapshot = _period_boundaries(items, start, next_month)
        if not start_snapshot or not end_snapshot:
            break
        returns.append(perf["twr_pct"])

    is_green = current_twr_pct > ZERO
    is_red = current_twr_pct < ZERO
    beat_benchmark = current_twr_pct > (benchmark_return_pct or ZERO)

    prev_green_streak = 0
    prev_red_streak = 0
    
    if returns:
        if returns[0] > ZERO:
            for r in returns:
                if r > ZERO:
                    prev_green_streak += 1
                else:
                    break
        elif returns[0] < ZERO:
            for r in returns:
                if r < ZERO:
                    prev_red_streak += 1
                else:
                    break

    green_streak = prev_green_streak + 1 if is_green else 0
    red_streak = prev_red_streak + 1 if is_red else 0

    return {
        "is_green": is_green,
        "is_red": is_red,
        "green_streak": green_streak,
        "red_streak": red_streak,
        "prev_green_streak": prev_green_streak,
        "prev_red_streak": prev_red_streak,
        "beat_benchmark": beat_benchmark,
    }


def _seasonality(items: list[dict], year: int, month: int, current_twr_pct: Decimal) -> dict:
    returns = []
    for historical_year in sorted({_snapshot_date(item)[:4] for item in items if _snapshot_date(item)}):
        candidate_year = int(historical_year)
        if candidate_year >= year:
            continue
        start, next_month, _ = _month_bounds(candidate_year, month)
        performance = _monthly_performance(items, start, next_month, ZERO)
        start_snapshot, end_snapshot = _period_boundaries(items, start, next_month)
        if start_snapshot and end_snapshot:
            returns.append(performance["twr_pct"])

    positives = [value for value in returns if value > ZERO]
    negatives = [value for value in returns if value < ZERO]
    historical_average = sum(returns, ZERO) / len(returns) if returns else ZERO
    return {
        "historical_years_count": len(returns),
        "negative_years_count": len(negatives),
        "positive_years_count": len(positives),
        "avg_negative_pct": _pct(sum(negatives, ZERO) / len(negatives)) if negatives else ZERO,
        "avg_positive_pct": _pct(sum(positives, ZERO) / len(positives)) if positives else ZERO,
        "historical_average_pct": _pct(historical_average),
        "outperformed_seasonal_history": bool(returns and current_twr_pct > historical_average),
    }


def _select_primary_plan(plans: list[dict]) -> dict | None:
    active = [plan for plan in plans if plan.get("active", plan.get("isActive", True)) is not False]
    if not active:
        return None
    return next(
        (plan for plan in active if plan.get("isPrimary") is True or plan.get("primary") is True),
        active[0],
    )


def _retirement_target(user_id: str, actual_gain: Decimal) -> dict:
    plan = _select_primary_plan(retirement_plans.list_plans(user_id))
    if not plan:
        return {
            "plan_id": None,
            "monthly_target_nominal_pln": ZERO,
            "actual_nominal_gain_pln": _money(actual_gain),
            "pct_achieved": ZERO,
        }
    target = _decimal(plan.get("monthlyTargetNominalPln", plan.get("monthlyInvestment", 0)))
    achieved = (actual_gain / target) * Decimal("100") if target else ZERO
    return {
        "plan_id": plan.get("planId"),
        "monthly_target_nominal_pln": _money(target),
        "actual_nominal_gain_pln": _money(actual_gain),
        "pct_achieved": _pct(achieved),
    }


def _avco_gains(user_id: str, ledgers: dict[str, list[dict]], start: date, next_month: date) -> dict:
    realized = ZERO
    unrealized = ZERO
    start_key = start.isoformat()
    end_key = next_month.isoformat()
    for portfolio_id, transactions in ledgers.items():
        before = [tx for tx in transactions if str(tx.get("transactionDate") or "")[:10] < start_key]
        through = [tx for tx in transactions if str(tx.get("transactionDate") or "")[:10] < end_key]
        before_result = portfolio_avco.PortfolioAVCOCalculator().calculate(before)
        through_result = portfolio_avco.PortfolioAVCOCalculator().calculate(through)
        realized_before = sum((_decimal(row.get("realized_return")) for row in before_result["positions"]), ZERO)
        realized_through = sum((_decimal(row.get("realized_return")) for row in through_result["positions"]), ZERO)
        realized += realized_through - realized_before
        loaded = portfolio_avco.load_portfolio_avco(user_id, portfolio_id)
        unrealized += sum((_decimal(row.get("unrealized_return")) for row in loaded.get("active", [])), ZERO)
    return {
        "realized_pln": _money(realized),
        "unrealized_pln": _money(unrealized),
    }


def _holding_value(holding: dict, price_history: dict, day: str, currency: str) -> Decimal:
    ticker = str(holding.get("ticker") or "").upper()
    purchase_value = _decimal(holding.get("purchaseValue"))
    if not ticker or ticker.startswith("TFI:"):
        return purchase_value
    market_currency = snapshots._market_currency_for_asset(ticker, str(holding.get("currency") or currency))
    price = snapshots._price_at_or_before(price_history, str(holding.get("ticker")), day)
    fx = snapshots._price_at_or_before(price_history, f"{market_currency}PLN=X", day) if market_currency != "PLN" else Decimal("1")
    if price is None or fx is None:
        return purchase_value
    return _decimal(holding.get("units")) * price * fx


def _asset_values_at_boundaries(
    user_id: str, ledgers: dict[str, list[dict]], start_date: str, end_date: str,
    shared_prices: dict | None = None,
) -> tuple[dict[str, Decimal], dict[str, Decimal], dict[str, str]]:
    start_values: dict[str, Decimal] = defaultdict(Decimal)
    end_values: dict[str, Decimal] = defaultdict(Decimal)
    names: dict[str, str] = {}

    for portfolio_id, transactions in ledgers.items():
        portfolio = portfolios.get_portfolio(user_id, portfolio_id) or {}
        currency = str(portfolio.get("currency") or "PLN")
        saved_names = _saved_holding_names(user_id, portfolio_id)
        boundary_holdings = {
            start_date: snapshots._holdings_at_date(transactions, start_date, currency),
            end_date: snapshots._holdings_at_date(transactions, end_date, currency),
        }
        tickers = {
            str(holding.get("ticker"))
            for holdings in boundary_holdings.values() for holding in holdings
            if holding.get("ticker") and not str(holding.get("ticker")).upper().startswith("TFI:")
        }
        currencies = {
            str(holding.get("currency") or currency)
            for holdings in boundary_holdings.values() for holding in holdings
            if str(holding.get("currency") or currency) != "PLN"
        }
        price_history = shared_prices
        if price_history is None:
            try:
                price_history = snapshots._fetch_price_history_range(tickers, currencies, start_date, end_date)
            except Exception:
                price_history = {}

        for boundary_date, target in ((start_date, start_values), (end_date, end_values)):
            for holding in boundary_holdings[boundary_date]:
                ticker = str(holding.get("ticker") or holding.get("holdingId") or "CASH").upper()
                if ticker == "CASH":
                    cash_val = _decimal(holding.get("purchaseValue"))
                    if cash_val > ZERO:
                        target["CASH"] += cash_val
                        names["CASH"] = "Cash"
                    continue
                names[ticker] = saved_names.get(ticker) or next(
                    (str(tx.get("name")) for tx in reversed(transactions) if str(tx.get("ticker") or tx.get("holdingId") or "").upper() == ticker and tx.get("name")),
                    ticker,
                )
                target[ticker] += _holding_value(holding, price_history, boundary_date, currency)
    return dict(start_values), dict(end_values), names


def _saved_holding_names(user_id: str, portfolio_id: str) -> dict[str, str]:
    names = {}
    for holding in portfolios.list_holdings(user_id, portfolio_id):
        name = str(holding.get("name") or "").strip()
        if not name:
            continue
        for key in (holding.get("ticker"), holding.get("holdingId")):
            if key:
                names[str(key).upper()] = name
    return names


def _build_end_allocation(end_values: dict[str, Decimal], names: dict[str, str]) -> list[dict]:
    positive = [(ticker, _decimal(val)) for ticker, val in end_values.items() if _decimal(val) > ZERO]
    if not positive:
        return []
    total = sum((val for _, val in positive), ZERO)
    if total <= ZERO:
        return []
    rows = [
        {
            "ticker": ticker,
            "name": "Cash" if ticker == "CASH" else str(names.get(ticker) or ticker),
            "value_pln": _money(val),
            "weight_pct": _pct((val / total) * Decimal("100")),
            "is_cash": ticker == "CASH",
        }
        for ticker, val in positive
    ]
    rows.sort(key=lambda item: (item["is_cash"], -item["value_pln"], item["ticker"]))
    return rows


def _mark_sold_positions(start_allocation: list[dict], end_allocation: list[dict], transactions: list[dict]) -> list[dict]:
    end_tickers = {str(row.get("ticker") or "").upper() for row in end_allocation}
    last_sales: dict[str, str] = {}
    for transaction in transactions:
        if str(transaction.get("type") or "").upper() != "SELL":
            continue
        ticker = str(transaction.get("ticker") or transaction.get("holdingId") or "").upper()
        sold_date = str(transaction.get("transactionDate") or "")[:10]
        if ticker and sold_date:
            last_sales[ticker] = max(last_sales.get(ticker, ""), sold_date)
    return [
        {**row, "sold_date": last_sales.get(str(row.get("ticker") or "").upper())}
        if row.get("ticker") and str(row.get("ticker")).upper() not in end_tickers else row
        for row in start_allocation
    ]


def _asset_contributions(user_id: str, ledgers: dict[str, list[dict]], start: date, next_month: date,
                         shared_prices: dict | None = None) -> dict:
    start_values, end_values, names = _asset_values_at_boundaries(
        user_id, ledgers, start.isoformat(), (next_month.fromordinal(next_month.toordinal() - 1)).isoformat(),
        shared_prices,
    )
    end_allocation = _build_end_allocation(end_values, names)
    activity: dict[str, dict[str, Decimal]] = defaultdict(lambda: {"buys": ZERO, "sells": ZERO, "dividends": ZERO})
    for transactions in ledgers.values():
        for transaction in _transactions_in_period(transactions, start, next_month):
            ticker = str(transaction.get("ticker") or transaction.get("holdingId") or "").upper()
            if not ticker or ticker == "CASH":
                continue
            names.setdefault(ticker, str(transaction.get("name") or ticker))
            transaction_type = str(transaction.get("type") or "").upper()
            if transaction_type == "BUY":
                activity[ticker]["buys"] += _transaction_value(transaction)
            elif transaction_type == "SELL":
                activity[ticker]["sells"] += _transaction_value(transaction)
            elif transaction_type == "DIVIDEND":
                activity[ticker]["dividends"] += _transaction_value(transaction)

    contributions = []
    for ticker in sorted((set(start_values) | set(end_values) | set(activity)) - {"CASH"}):
        stats = activity[ticker]
        contribution = (
            end_values.get(ticker, ZERO) - start_values.get(ticker, ZERO)
            + stats["sells"] - stats["buys"] + stats["dividends"]
        )
        context_parts = []
        if stats["buys"]:
            context_parts.append(f"bought {stats['buys']:,.0f} PLN")
        if stats["sells"]:
            context_parts.append(f"sold {stats['sells']:,.0f} PLN")
        context_note = "Price move + " + " and ".join(context_parts) if context_parts else "Pure price movement, no trades"
        contributions.append({
            "ticker": ticker,
            "name": names.get(ticker, ticker),
            "net_contribution_pln": _money(contribution),
            "context_note": context_note,
        })

    if not contributions:
        return {"carry": None, "anchor": None, "end_allocation": end_allocation, "contributions": []}
    return {
        "carry": max(contributions, key=lambda item: item["net_contribution_pln"]),
        "anchor": min(contributions, key=lambda item: item["net_contribution_pln"]),
        "end_allocation": end_allocation,
        "contributions": contributions,
    }


def _diary_audit(user_id: str, start: date, next_month: date, month_end: date) -> dict:
    notes = diary_handler.list_notes(user_id, include_closed=True)
    start_key = start.isoformat()
    end_key = next_month.isoformat()

    def note_in_period(note: dict, period_start: str, period_end: str) -> bool:
        timestamps = {
            str(note.get(field) or "")[:10]
            for field in ("createdAt", "updatedAt", "timestamp")
            if note.get(field)
        }
        return any(period_start <= timestamp < period_end for timestamp in timestamps)

    current_count = sum(note_in_period(note, start_key, end_key) for note in notes)
    previous_counts = []
    cursor_year, cursor_month = start.year, start.month
    for _ in range(3):
        cursor_month -= 1
        if cursor_month == 0:
            cursor_year -= 1
            cursor_month = 12
        previous_start, previous_end, _ = _month_bounds(cursor_year, cursor_month)
        previous_counts.append(sum(
            note_in_period(note, previous_start.isoformat(), previous_end.isoformat()) for note in notes
        ))
    three_month_average = Decimal(sum(previous_counts)) / Decimal("3")

    checkpoint_counts = {"TRUE": 0, "FALSE": 0, "OVERDUE": 0}
    for note in notes:
        for checkpoint in note.get("hypothesis_checkpoints") or []:
            due_date = str(checkpoint.get("due_date") or "")[:10]
            if not (start_key <= due_date < end_key):
                continue
            status = str(checkpoint.get("status") or "PENDING").upper()
            if status in {"TRUE", "FALSE", "OVERDUE"}:
                checkpoint_counts[status] += 1
            elif status == "PENDING" and due_date <= month_end.isoformat():
                checkpoint_counts["OVERDUE"] += 1

    return {
        "current_month_entries": current_count,
        "three_month_avg_entries": _pct(three_month_average),
        "activity_dropped_warning": current_count < three_month_average * Decimal("0.7"),
        "checkpoints_true": checkpoint_counts["TRUE"],
        "checkpoints_false": checkpoint_counts["FALSE"],
        "checkpoints_overdue": checkpoint_counts["OVERDUE"],
    }


def _wrap_table():
    table_name = os.environ.get("WRAPS_TABLE", os.environ.get("DIARY_TABLE", "roastfolio-diary"))
    return instrument_table(boto3.resource("dynamodb").Table(table_name))


def _dynamodb_value(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _dynamodb_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_dynamodb_value(item) for item in value]
    return value


def _trailing_turnover_average(user_id: str, year: int, month: int) -> Decimal | None:
    """Calculate the trailing 12-month average turnover from stored wrap documents."""
    periods = []
    y, m = int(year), int(month)
    for _ in range(12):
        m -= 1
        if m == 0:
            y -= 1
            m = 12
        periods.append(f"{y:04d}-{m:02d}")

    try:
        table = _wrap_table()
        if not hasattr(table, "get_item"):
            return None
    except Exception:
        return None

    turnovers: list[Decimal] = []
    for period in periods:
        try:
            res = table.get_item(Key={"PK": f"USER#{user_id}", "SK": f"WRAP#MONTH#{period}"})
            item = res.get("Item")
            if item:
                ta = item.get("trading_activity") or {}
                turnover = ta.get("turnover_pln")
                if turnover is not None:
                    turnovers.append(Decimal(str(turnover)))
        except Exception:
            pass

    if not turnovers:
        return None
    return _money(sum(turnovers) / Decimal(len(turnovers)))


def generate_monthly_wrap(user_id: str, year: int, month: int, *, benchmark_id: str | None = None, is_email: bool = False, live_value: Decimal | None = None) -> dict:
    """Compile and persist one complete monthly audit document."""
    if not str(user_id or "").strip():
        raise ValueError("user_id is required")
    start, next_month, month_end = _month_bounds(int(year), int(month))
    period_key = start.strftime("%Y-%m")

    portfolio_rows = [
        row for row in portfolios.list_portfolios(user_id)
        if row.get("portfolioId") and row.get("portfolioId") != "summary"
    ]
    ledgers = {
        str(row["portfolioId"]): portfolios.list_all_transactions(user_id, str(row["portfolioId"]), scan_forward=True)
        for row in portfolio_rows
    }
    monthly_transactions = {
        portfolio_id: _transactions_in_period(transactions, start, next_month)
        for portfolio_id, transactions in ledgers.items()
    }
    cash_flow_breakdown = _cash_flow_breakdown([
        transaction for rows in monthly_transactions.values() for transaction in rows
    ])
    total_cash_flow = cash_flow_breakdown["net_cash_flow_pln"]

    summary_snapshots = snapshots.list_snapshots(user_id, "summary", limit=5000)
    if live_value is not None and live_value > ZERO:
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        existing_today = next((s for s in summary_snapshots if _snapshot_date(s) == today_str), None)
        if existing_today:
            existing_today["portfolioValue"] = live_value
            existing_today.pop("unitPrice", None)
        else:
            latest_inv = summary_snapshots[-1].get("investmentValue", ZERO) if summary_snapshots else ZERO
            summary_snapshots.append({
                "snapshotDate": today_str,
                "portfolioValue": live_value,
                "investmentValue": latest_inv,
            })
        summary_snapshots = _with_unit_prices(summary_snapshots)
    overall = _monthly_performance(summary_snapshots, start, next_month, total_cash_flow)
    wallet_performance = []
    for portfolio in portfolio_rows:
        portfolio_id = str(portfolio["portfolioId"])
        wallet_cash_flow = _cash_flow(monthly_transactions[portfolio_id])
        performance = _monthly_performance(
            snapshots.list_snapshots(user_id, portfolio_id, limit=5000), start, next_month, wallet_cash_flow
        )
        wallet_performance.append({
            "portfolio_id": portfolio_id,
            "name": portfolio.get("name") or portfolio_id,
            "cash_flow_pln": wallet_cash_flow,
            **performance,
        })

    best_wallet = max(wallet_performance, key=lambda item: item["twr_pct"], default=None)
    profit_engine = max(wallet_performance, key=lambda item: item["nominal_change_pln"], default=None)
    trading_act = _trading_activity([
        transaction for rows in monthly_transactions.values() for transaction in rows
    ])
    trading_act["avg_12m_turnover_pln"] = _trailing_turnover_average(user_id, int(year), int(month))

    market_comparison = _market_comparison(user_id, summary_snapshots, start, next_month, benchmark_id)
    benchmark_return = market_comparison["journey"].get("benchmark_return_pct")
    streaks = _calculate_streaks(summary_snapshots, int(year), int(month), overall["twr_pct"], benchmark_return)
    commentary = monthly_commentary.get_monthly_wrap_commentary(
        user_id, monthly_commentary.MonthStats(**streaks), is_email=is_email
    )

    is_current_month = period_key == datetime.now(timezone.utc).strftime("%Y-%m")
    document = {
        "PK": f"USER#{user_id}",
        "SK": f"WRAP#MONTH#{period_key}",
        "report_type": "MONTHLY_AUDIT",
        "period": period_key,
        "year": int(year),
        "month": int(month),
        "is_live": is_current_month,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commentary": commentary,
        "cash_flow_pln": total_cash_flow,
        "deposits_pln": cash_flow_breakdown["deposits_pln"],
        "withdrawals_pln": cash_flow_breakdown["withdrawals_pln"],
        "overall_twr_pct": overall["twr_pct"],
        "overall_nominal_change_pln": overall["nominal_change_pln"],
        "start_value_pln": overall["start_value_pln"],
        "end_value_pln": overall["end_value_pln"],
        **market_comparison,
        "trading_activity": trading_act,
        "wallet_performance": wallet_performance,
        "best_efficiency_wallet": best_wallet,
        "primary_profit_engine_wallet": profit_engine,
        **_extremes(
            summary_snapshots,
            [transaction for rows in ledgers.values() for transaction in rows],
            start,
            next_month,
            month_end,
        ),
        **_seasonality(summary_snapshots, int(year), int(month), overall["twr_pct"]),

        "retirement_target": _retirement_target(user_id, overall["nominal_change_pln"]),
        "avco_gains": _avco_gains(user_id, ledgers, start, next_month),
        **_asset_contributions(user_id, ledgers, start, next_month),
        "coping_diary_audit": _diary_audit(user_id, start, next_month, month_end),
    }
    document = _dynamodb_value(document)
    _wrap_table().put_item(Item=document)
    return document


def _after_baseline(transactions: list[dict], baseline_date: str) -> list[dict]:
    # The baseline value already contains flows dated on or before it.
    return [tx for tx in transactions if str(tx.get("transactionDate") or "")[:10] > baseline_date]


def _period_performance(items: list[dict], transactions: list[dict], start: date, end_exclusive: date) -> dict:
    start_snapshot, end_snapshot = _period_boundaries(items, start, end_exclusive)
    if not start_snapshot or not end_snapshot or _snapshot_date(start_snapshot) == _snapshot_date(end_snapshot):
        return {"twr_pct": None, "nominal_change_pln": None, "start_value_pln": None,
                "end_value_pln": None, "start_date": None, "end_date": None}
    unit_items = _with_unit_prices(items)
    units_by_date = {_snapshot_date(row): _decimal(row.get("unitPrice")) for row in unit_items}
    start_unit = units_by_date.get(_snapshot_date(start_snapshot), ZERO)
    end_unit = units_by_date.get(_snapshot_date(end_snapshot), ZERO)
    if start_unit <= ZERO or end_unit <= ZERO:
        return {"twr_pct": None, "nominal_change_pln": None, "start_value_pln": None,
                "end_value_pln": None, "start_date": _snapshot_date(start_snapshot),
                "end_date": _snapshot_date(end_snapshot)}
    result = _monthly_performance(items, start, end_exclusive, _cash_flow(_after_baseline(transactions, _snapshot_date(start_snapshot))))
    return {
        "twr_pct": result["twr_pct"],
        "nominal_change_pln": result["nominal_change_pln"],
        "start_value_pln": result["start_value_pln"],
        "end_value_pln": result["end_value_pln"],
        "start_date": _snapshot_date(start_snapshot),
        "end_date": _snapshot_date(end_snapshot),
    }


def _yearly_drawdown_series(items: list[dict], start: date, end_exclusive: date) -> list[dict]:
    ordered = _with_unit_prices(items)
    running_high = ZERO
    peak_date = None
    result = []
    lake_rows = []
    lake_depth = None
    lake_incomplete = False
    previous_date = None

    def finish_lake():
        for row in lake_rows:
            row["lake_depth_pct"] = _pct(lake_depth) if lake_depth is not None else None
            row["lake_incomplete"] = lake_incomplete

    for item in ordered:
        item_date = _snapshot_date(item)
        if item_date >= end_exclusive.isoformat():
            break
        raw_unit_price = item.get("unitPrice")
        unit_price = _decimal(raw_unit_price) if raw_unit_price not in (None, "") else None
        if previous_date and (date.fromisoformat(item_date) - date.fromisoformat(previous_date)).days > 1:
            lake_incomplete = True
        if unit_price is None or unit_price <= ZERO:
            lake_incomplete = True
        if unit_price is not None and unit_price > ZERO and unit_price >= running_high:
            finish_lake()
            lake_rows = []
            lake_depth = None
            lake_incomplete = False
            running_high = max(running_high, unit_price)
            peak_date = item_date
        drawdown = ((unit_price / running_high) - 1) * 100 if unit_price and unit_price > ZERO and running_high else None
        if drawdown is not None and drawdown < ZERO:
            lake_depth = min(lake_depth, drawdown) if lake_depth is not None else drawdown
        if start.isoformat() <= item_date < end_exclusive.isoformat():
            row = {"date": item_date, "drawdown_pct": _pct(drawdown) if drawdown is not None else None,
                   "peak_date": peak_date if drawdown is not None else None}
            result.append(row)
            if drawdown is not None and drawdown < ZERO:
                lake_rows.append(row)
        previous_date = item_date
    finish_lake()
    return result


def _yearly_performance_highs(items: list[dict], start: date, end_exclusive: date) -> list[str]:
    running_high = ZERO
    highs = []
    for item in _with_unit_prices(items):
        item_date = _snapshot_date(item)
        if item_date >= end_exclusive.isoformat():
            break
        unit_price = _decimal(item.get("unitPrice"))
        if unit_price > running_high and unit_price > ZERO:
            running_high = unit_price
            if item_date >= start.isoformat():
                highs.append(item_date)
    return highs


def _yearly_positions(user_id: str, portfolio_rows: list[dict], ledgers: dict[str, list[dict]], start: date, cutoff: date) -> dict:
    """Value holdings from the eve of the year through the cutoff, using one price download."""
    eve = (start - timedelta(days=1)).isoformat()
    wallet_currency = {str(row["portfolioId"]): str(row.get("currency") or "PLN") for row in portfolio_rows}
    timelines: dict[str, dict[str, list[dict]]] = {}
    names = {"CASH": "Cash"}
    symbols: set[str] = set()
    currencies: set[str] = set()
    for portfolio_id, transactions in ledgers.items():
        currency = wallet_currency.get(portfolio_id, "PLN")
        names.update(_saved_holding_names(user_id, portfolio_id))
        trade_days = {str(tx.get("transactionDate") or "")[:10] for tx in transactions}
        days = sorted({eve} | {day for day in trade_days if start.isoformat() <= day <= cutoff.isoformat()})
        timelines[portfolio_id] = {day: snapshots._holdings_at_date(transactions, day, currency) for day in days}
        for transaction in transactions:
            key = str(transaction.get("ticker") or transaction.get("holdingId") or "").upper()
            if key and key != "CASH" and transaction.get("name"):
                names.setdefault(key, str(transaction["name"]))
        for holding in (item for holdings in timelines[portfolio_id].values() for item in holdings):
            symbol = str(holding.get("ticker") or "")
            if not symbol or symbol.upper().startswith("TFI:"):
                continue
            symbols.add(symbol)
            holding_currency = str(holding.get("currency") or currency)
            currencies.update({holding_currency, snapshots._market_currency_for_asset(symbol, holding_currency)} - {"PLN"})

    try:
        prices = snapshots._fetch_price_history_range(symbols, currencies, eve, cutoff.isoformat())
    except Exception:
        prices = {}

    def values_on(day: str) -> dict[str, Decimal]:
        values: dict[str, Decimal] = defaultdict(Decimal)
        for portfolio_id, timeline in timelines.items():
            holdings = timeline[max(known for known in timeline if known <= day)]
            for holding in holdings:
                key = str(holding.get("ticker") or holding.get("holdingId") or "CASH").upper()
                value = _holding_value(holding, prices, day, wallet_currency.get(portfolio_id, "PLN"))
                if value > ZERO:
                    values[key] += value
        return values

    biggest = None
    if any(prices.values()):
        for offset in range((cutoff - start).days + 1):
            day = (start + timedelta(days=offset)).isoformat()
            values = values_on(day)
            total = sum(values.values(), ZERO)
            for ticker, value in values.items():
                if ticker != "CASH" and (biggest is None or value > biggest["value_pln"]):
                    biggest = {"date": day, "ticker": ticker, "name": names.get(ticker, ticker),
                               "value_pln": value, "weight_pct": value / total * 100}
    if biggest:
        biggest.update(value_pln=_money(biggest["value_pln"]), weight_pct=_pct(biggest["weight_pct"]))
    return {
        "prices": prices,
        "start_allocation": _build_end_allocation(values_on(eve), names),
        "biggest_position": biggest,
    }


def _yearly_high_and_drop(items: list[dict], transactions: list[dict], drawdown_series: list[dict],
                          start: date, end_exclusive: date) -> dict:
    ordered = _ordered_snapshots(items)
    in_year = [row for row in ordered if start.isoformat() <= _snapshot_date(row) < end_exclusive.isoformat()]
    highest = max(in_year, key=lambda row: _decimal(row.get("portfolioValue")), default=None)
    result = {
        "year_high": {"date": _snapshot_date(highest), "value_pln": _money(highest.get("portfolioValue"))} if highest else None,
        "deepest_drop": None,
    }
    observed = [row for row in drawdown_series if row["drawdown_pct"] is not None]
    lowest = min(observed, key=lambda row: row["drawdown_pct"], default=None)
    if not lowest or lowest["drawdown_pct"] >= ZERO:
        return result
    values = {_snapshot_date(row): _decimal(row.get("portfolioValue")) for row in ordered}
    peak_date, low_date = lowest["peak_date"], lowest["date"]
    flows = _cash_flow([tx for tx in transactions if peak_date < str(tx.get("transactionDate") or "")[:10] <= low_date])
    change = values[low_date] - values[peak_date] - flows
    result["deepest_drop"] = {
        "date": low_date, "peak_date": peak_date, "drawdown_pct": lowest["drawdown_pct"],
        "change_pln": _money(change),
    }
    return result


def generate_yearly_wrap(user_id: str, year: int, *, benchmark_id: str | None = None) -> dict:
    """Compile and persist one annual audit from dated snapshots and ledgers."""
    if not str(user_id or "").strip():
        raise ValueError("user_id is required")
    year = int(year)
    start = date(year, 1, 1)
    next_year = date(year + 1, 1, 1)
    today = datetime.now(timezone.utc).date()
    if start > today:
        raise ValueError("year cannot be in the future")

    portfolio_rows = [
        row for row in portfolios.list_portfolios(user_id)
        if row.get("portfolioId") and row.get("portfolioId") != "summary"
    ]
    ledgers = {
        str(row["portfolioId"]): portfolios.list_all_transactions(user_id, str(row["portfolioId"]), scan_forward=True)
        for row in portfolio_rows
    }
    all_transactions = [tx for transactions in ledgers.values() for tx in transactions]
    summary_snapshots = _ordered_snapshots(snapshots.list_snapshots(user_id, "summary", limit=5000))
    year_snapshots = [row for row in summary_snapshots if start.isoformat() <= _snapshot_date(row) < next_year.isoformat()]
    if len(year_snapshots) < 2:
        raise ValueError("not enough dated history for a yearly report")

    # Use the last stored snapshot, not today's date, so report boundaries are factual.
    cutoff = date.fromisoformat(_snapshot_date(year_snapshots[-1]))
    end_exclusive = min(next_year, cutoff + timedelta(days=1))
    year_transactions = _transactions_in_period(all_transactions, start, end_exclusive)
    overall = _period_performance(summary_snapshots, year_transactions, start, end_exclusive)
    if overall["twr_pct"] is None:
        raise ValueError("not enough distinct snapshots for a yearly return")
    flow_transactions = _after_baseline(year_transactions, overall["start_date"])
    cash_flows = _cash_flow_breakdown(flow_transactions)

    monthly_returns = []
    for month in range(1, cutoff.month + 1):
        month_start, next_month, month_end = _month_bounds(year, month)
        month_end_exclusive = min(next_month, end_exclusive)
        month_transactions = _transactions_in_period(all_transactions, month_start, month_end_exclusive)
        result = _period_performance(summary_snapshots, month_transactions, month_start, month_end_exclusive)
        month_flows = _cash_flow(_transactions_in_period(flow_transactions, month_start, month_end_exclusive))
        monthly_returns.append({"month": month, "period": f"{year:04d}-{month:02d}",
                                "net_cash_flow_pln": month_flows, **result})

    wallet_performance = []
    for row in portfolio_rows:
        portfolio_id = str(row["portfolioId"])
        performance = _period_performance(
            snapshots.list_snapshots(user_id, portfolio_id, limit=5000),
            _transactions_in_period(ledgers[portfolio_id], start, end_exclusive), start, end_exclusive,
        )
        wallet_performance.append({
            "portfolio_id": portfolio_id, "name": row.get("name") or portfolio_id,
            **{key: performance[key] for key in ("twr_pct", "end_value_pln", "start_date", "end_date")},
        })

    quarterly_returns = []
    quarter_dates = []
    for quarter in range(1, 5):
        quarter_start = date(year, (quarter - 1) * 3 + 1, 1)
        quarter_end_month = quarter * 3
        _, quarter_end_exclusive, _ = _month_bounds(year, quarter_end_month)
        quarter_end_exclusive = min(quarter_end_exclusive, end_exclusive)
        if quarter_start >= end_exclusive:
            break
        quarter_transactions = _transactions_in_period(all_transactions, quarter_start, quarter_end_exclusive)
        result = _period_performance(summary_snapshots, quarter_transactions, quarter_start, quarter_end_exclusive)
        quarterly_returns.append({"quarter": quarter, **result})
        quarter_dates.append(quarter_end_exclusive - timedelta(days=1))

    benchmark_id = benchmark_id or selected_benchmark(user_id)
    market_comparison = _market_comparison(user_id, summary_snapshots, start, end_exclusive, benchmark_id, False)
    benchmark_return = market_comparison["journey"].get("benchmark_return_pct")
    extremes = _extremes(summary_snapshots, all_transactions, start, end_exclusive, cutoff)
    drawdown_series = _yearly_drawdown_series(summary_snapshots, start, end_exclusive)
    extremes["ath_dates"] = _yearly_performance_highs(summary_snapshots, start, end_exclusive)
    available_drawdowns = [row for row in drawdown_series if row["drawdown_pct"] is not None]
    extremes["max_drawdown_pct"] = min((row["drawdown_pct"] for row in available_drawdowns), default=None)
    extremes["end_drawdown_pct"] = drawdown_series[-1]["drawdown_pct"] if drawdown_series else None
    trading = _trading_activity(year_transactions)
    trading["buy_count"] = sum(str(tx.get("type") or "").upper() == "BUY" for tx in year_transactions)
    trading["sell_count"] = sum(str(tx.get("type") or "").upper() == "SELL" for tx in year_transactions)
    trading["asset_count"] = len({
        str(tx.get("ticker") or tx.get("holdingId") or "").upper()
        for tx in year_transactions if str(tx.get("type") or "").upper() in {"BUY", "SELL"}
    } - {""})
    trading["monthly"] = []
    for month in range(1, cutoff.month + 1):
        period_start, period_end, _ = _month_bounds(year, month)
        monthly_trades = _transactions_in_period(year_transactions, period_start, min(period_end, end_exclusive))
        activity = _trading_activity(monthly_trades)
        trading["monthly"].append({"period": f"{year:04d}-{month:02d}",
                                   "transaction_count": activity["transaction_count"],
                                   "turnover_pln": activity["turnover_pln"]})

    positions = _yearly_positions(user_id, portfolio_rows, ledgers, start, cutoff)
    assets = _asset_contributions(user_id, ledgers, start, end_exclusive, positions["prices"])
    positions["start_allocation"] = _mark_sold_positions(
        positions["start_allocation"], assets.get("end_allocation", []), year_transactions
    )
    contributions = list(assets.get("contributions") or [])
    contribution_total = sum((_decimal(row.get("net_contribution_pln")) for row in contributions), ZERO)
    residual = _money(_decimal(overall["nominal_change_pln"]) - contribution_total)
    if residual:
        contributions.append({
            "ticker": "CASH_OTHER",
            "name": "Cash & other / unattributed",
            "net_contribution_pln": residual,
            "context_note": "Residual needed to reconcile holdings contributions to the portfolio result.",
            "is_residual": True,
        })
    contributions.sort(key=lambda row: (-_decimal(row["net_contribution_pln"]), row["ticker"]))

    comparison_years = []
    for comparison_year in range(year - 1, max(year - 5, 1899), -1):
        try:
            last_day = date(comparison_year, cutoff.month, min(cutoff.day, calendar.monthrange(comparison_year, cutoff.month)[1]))
        except ValueError:
            continue
        comparison_end = last_day + timedelta(days=1)
        comparison_transactions = _transactions_in_period(
            all_transactions, date(comparison_year, 1, 1), comparison_end
        )
        comparison = _period_performance(
            summary_snapshots, comparison_transactions, date(comparison_year, 1, 1), comparison_end
        )
        if comparison["twr_pct"] is None:
            continue
        comparison_rows = _extremes(
            summary_snapshots, all_transactions, date(comparison_year, 1, 1), comparison_end, last_day
        )
        comparison_years.append({
            "year": comparison_year,
            "twr_pct": comparison["twr_pct"],
            "max_drawdown_pct": comparison_rows["max_drawdown_pct"],
            "transaction_count": _trading_activity(comparison_transactions)["transaction_count"],
            "is_partial": last_day.month < 12 or last_day.day < 31,
            "through_date": comparison["end_date"],
        })
        if len(comparison_years) == 3:
            break

    story = yearly_commentary.build_yearly_story(
        year, overall["twr_pct"], benchmark_return, extremes["max_drawdown_pct"],
        extremes["end_drawdown_pct"], extremes.get("ath_dates", []), monthly_returns,
        quarterly_returns, trading["transaction_count"],
    )
    period_key = f"{year:04d}"
    available_years = sorted({
        int(_snapshot_date(row)[:4])
        for row in summary_snapshots
        if _snapshot_date(row) and int(_snapshot_date(row)[:4]) <= today.year
    })
    document = {
        "PK": f"USER#{user_id}", "SK": f"WRAP#YEAR#{period_key}",
        "report_type": "YEARLY_AUDIT", "schema_version": YEARLY_SCHEMA_VERSION, "period": period_key, "year": year,
        "available_years": available_years,
        "is_partial": cutoff < date(year, 12, 31), "as_of_date": cutoff.isoformat(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "overall_twr_pct": overall["twr_pct"],
        "overall_nominal_change_pln": overall["nominal_change_pln"],
        "start_value_pln": overall["start_value_pln"], "end_value_pln": overall["end_value_pln"],
        "start_date": overall["start_date"], "end_date": overall["end_date"],
        "cash_flow_pln": cash_flows["net_cash_flow_pln"],
        **cash_flows, **market_comparison, **extremes,
        "monthly_returns": monthly_returns, "quarterly_returns": quarterly_returns,
        "drawdown_series": drawdown_series, "trading_activity": trading,
        "asset_contributions": contributions, "end_allocation": assets.get("end_allocation", []),
        "start_allocation": positions["start_allocation"], "biggest_position": positions["biggest_position"],
        "wallet_performance": wallet_performance,
        **_yearly_high_and_drop(summary_snapshots, all_transactions, drawdown_series, start, end_exclusive),
        "comparison_years": comparison_years, "story": story,
    }
    document = _dynamodb_value(document)
    _wrap_table().put_item(Item=document)
    return document