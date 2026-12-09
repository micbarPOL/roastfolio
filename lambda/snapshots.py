"""
snapshots.py — daily portfolio snapshots and ATH tracking.

Snapshots table (roastfolio-snapshots):
  PK = userId
  SK = PORTFOLIO#<portfolioId>#SNAPSHOT#<YYYY-MM-DD> | PORTFOLIO#<portfolioId>#ATH

Rules:
  - one daily snapshot per user + portfolio + snapshotDate
  - ATH is derived from snapshot history unless manually overridden
  - virtual "summary" portfolio is supported for aggregate dashboard ATH
"""

from __future__ import annotations

import csv
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import boto3
import yfinance as yf
from boto3.dynamodb.conditions import Key

import db
import portfolios
import portfolio_avco
from observability import instrument_table, instrument_yahoo_module

yf = instrument_yahoo_module(yf, "portfolio_snapshots")


_SNAPSHOTS_TABLE_NAME = os.environ.get("SNAPSHOTS_TABLE", "roastfolio-snapshots")
_snapshots_table_ref = None

_WARSAW_TZ = ZoneInfo("Europe/Warsaw")
_TWOPLACES = Decimal("0.01")
_FOURPLACES = Decimal("0.0001")
_SIXPLACES = Decimal("0.000001")
_EIGHTPLACES = Decimal("0.00000001")
_VIRTUAL_UNIT_BASE_PRICE = Decimal("100.00")
_XIRR_CALCULATION_VERSION = "investment-history-v1"
_BENCHMARK_RETURNS_REFRESHED = False


def _table():
    global _snapshots_table_ref
    if _snapshots_table_ref is None:
        _snapshots_table_ref = instrument_table(boto3.resource("dynamodb").Table(_SNAPSHOTS_TABLE_NAME))
    return _snapshots_table_ref


def _to_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value in (None, ""):
        return Decimal("0")
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(str(value))


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_snapshot_date(raw) -> str:
    if raw in (None, ""):
        return warsaw_snapshot_date()
    raw = str(raw).strip()
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw[:10]
    raise ValueError("snapshotDate must be YYYY-MM-DD")


def warsaw_snapshot_date(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    local_now = current.astimezone(_WARSAW_TZ)
    return (local_now.date() - timedelta(days=1)).isoformat()


def _snapshot_sk(portfolio_id: str, snapshot_date: str) -> str:
    return f"PORTFOLIO#{portfolio_id}#SNAPSHOT#{snapshot_date}"


def _ath_sk(portfolio_id: str) -> str:
    return f"PORTFOLIO#{portfolio_id}#ATH"


def _public_item(item: dict | None) -> dict | None:
    if not item:
        return None
    item = dict(item)
    item.pop("userId", None)
    item.pop("sk", None)
    return item


def _quantize_money(value) -> Decimal:
    return _to_decimal(value).quantize(_TWOPLACES, rounding=ROUND_HALF_UP)


def _quantize_pct(value) -> Decimal:
    return _to_decimal(value).quantize(_FOURPLACES, rounding=ROUND_HALF_UP)


def _quantize_unit_price(value) -> Decimal:
    return _to_decimal(value).quantize(_SIXPLACES, rounding=ROUND_HALF_UP)


def _quantize_unit_count(value) -> Decimal:
    return _to_decimal(value).quantize(_EIGHTPLACES, rounding=ROUND_HALF_UP)


def _build_net_cash_flow_by_date(all_transactions: list[dict]) -> dict[str, Decimal]:
    """
    Daily net external cash flow used by TWR.

    Primary model:
      - DEPOSIT: positive external inflow
      - WITHDRAWAL: negative external outflow

    Legacy import compatibility:
      - BUY with affectCash=false behaves like synthetic inflow
      - SELL/DIVIDEND with affectCash=false behaves like synthetic outflow
    """
    flows: dict[str, Decimal] = {}
    for tx in all_transactions:
        tx_date = str(tx.get("transactionDate") or "").strip()[:10]
        if not tx_date:
            continue
        tx_type = str(tx.get("type") or "").upper()
        value = _to_decimal(tx.get("value") or 0)
        affect_cash = tx.get("affectCash")
        if affect_cash is None:
            affect_cash = True
        else:
            affect_cash = bool(affect_cash)

        if tx_type == "DEPOSIT":
            flows[tx_date] = flows.get(tx_date, Decimal("0")) + value
        elif tx_type == "WITHDRAWAL":
            flows[tx_date] = flows.get(tx_date, Decimal("0")) - value
        elif tx_type == "BUY" and not affect_cash:
            flows[tx_date] = flows.get(tx_date, Decimal("0")) + value
        elif tx_type in ("SELL", "DIVIDEND") and not affect_cash:
            flows[tx_date] = flows.get(tx_date, Decimal("0")) - value
    return flows


def _virtual_unit_step(
    ending_value: Decimal,
    net_cash_flow: Decimal,
    prev_value: Decimal | None,
    prev_unit_price: Decimal | None,
) -> dict:
    """Compute one-day TWR virtual unit state."""
    ending_value = _to_decimal(ending_value)
    net_cash_flow = _to_decimal(net_cash_flow)

    if prev_value is None or prev_value == 0:
        unit_price = _VIRTUAL_UNIT_BASE_PRICE
        unit_count = (ending_value / _VIRTUAL_UNIT_BASE_PRICE) if _VIRTUAL_UNIT_BASE_PRICE > 0 else Decimal("0")
        daily_return = Decimal("0")
    else:
        base_price = prev_unit_price if prev_unit_price not in (None, Decimal("0")) else _VIRTUAL_UNIT_BASE_PRICE
        daily_return = (ending_value - net_cash_flow - prev_value) / prev_value
        unit_price = base_price * (Decimal("1") + daily_return)
        unit_count = (ending_value / unit_price) if unit_price != 0 else Decimal("0")

    cumulative_return_pct = ((unit_price / _VIRTUAL_UNIT_BASE_PRICE) - Decimal("1")) * Decimal("100")
    return {
        "daily_return": _quantize_pct(daily_return),
        "unit_price": _quantize_unit_price(unit_price),
        "unit_count": _quantize_unit_count(unit_count),
        "cumulative_return_pct": _quantize_pct(cumulative_return_pct),
    }


def calculate_virtual_unit_series(daily_rows: list[dict]) -> list[dict]:
    """
    Build a chronological TWR virtual unit series.

    Input row keys accepted:
      - date or snapshotDate
      - ending_value or portfolioValue
      - net_cash_flow or netCashFlow
    """
    ordered = sorted(
        [row for row in (daily_rows or []) if row],
        key=lambda row: str(row.get("date") or row.get("snapshotDate") or ""),
    )

    out: list[dict] = []
    prev_value: Decimal | None = None
    prev_unit_price: Decimal | None = None

    for row in ordered:
        date_str = str(row.get("date") or row.get("snapshotDate") or "")[:10]
        ending_value = _to_decimal(row.get("ending_value", row.get("portfolioValue", 0)))
        net_cash_flow = _to_decimal(row.get("net_cash_flow", row.get("netCashFlow", 0)))
        step = _virtual_unit_step(ending_value, net_cash_flow, prev_value, prev_unit_price)

        out.append({
            "date": date_str,
            "ending_value": _quantize_money(ending_value),
            "net_cash_flow": _quantize_money(net_cash_flow),
            **step,
        })

        prev_value = ending_value
        prev_unit_price = step["unit_price"]

    return out


def _missing_xirr(value) -> bool:
    if value in (None, ""):
        return True
    try:
        decimal_value = _to_decimal(value)
    except Exception:
        return True
    return not decimal_value.is_finite()


def _needs_xirr_backfill(snapshot: dict) -> bool:
    if _missing_xirr(snapshot.get("xirr")):
        return True
    return str(snapshot.get("xirrVersion") or "") != _XIRR_CALCULATION_VERSION


def _xirr_from_investment_history(snapshots: list[dict], as_of_date: str) -> Decimal:
    cashflows: list[tuple[str, float]] = []
    terminal_value = Decimal("0")
    previous_investment: Decimal | None = None

    for snapshot in sorted(snapshots, key=lambda item: str(item.get("snapshotDate", ""))):
        snapshot_date = str(snapshot.get("snapshotDate", ""))[:10]
        if not snapshot_date:
            continue
        if snapshot_date > as_of_date:
            break

        investment_value = _to_decimal(snapshot.get("investmentValue") or 0)
        delta = investment_value if previous_investment is None else investment_value - previous_investment
        if abs(delta) >= _TWOPLACES:
            cashflows.append((snapshot_date, float(-delta)))
        previous_investment = investment_value

        if snapshot_date == as_of_date:
            terminal_value = _to_decimal(snapshot.get("portfolioValue") or 0)

    cashflows.append((as_of_date, float(terminal_value)))
    cashflows.sort(key=lambda item: item[0])
    return Decimal(str(round(portfolios.calculate_xirr(cashflows), 4)))


def _clean_csv_cell(value) -> str:
    if value is None:
        return ""
    return str(value).strip().replace("\xa0", "").replace("\u00a0", "").replace(" ", "")


def _decimal_csv_cell(value, default: Decimal | None = Decimal("0")) -> Decimal | None:
    raw = _clean_csv_cell(value)
    if raw in {"", "-"}:
        return default
    return Decimal(raw.replace(",", "."))


def list_snapshots(user_id: str, portfolio_id: str, limit: int | None = None) -> list[dict]:
    prefix = f"PORTFOLIO#{portfolio_id}#SNAPSHOT#"
    query_kwargs = {
        "KeyConditionExpression": Key("userId").eq(user_id) & Key("sk").begins_with(prefix),
        "ScanIndexForward": False,
    }
    if limit is not None:
        query_kwargs["Limit"] = limit

    items = []
    resp = _table().query(**query_kwargs)
    items.extend(resp.get("Items", []))
    while "LastEvaluatedKey" in resp and (limit is None or len(items) < limit):
        page_kwargs = dict(query_kwargs)
        if limit is not None:
            page_kwargs["Limit"] = max(limit - len(items), 1)
        resp = _table().query(
            **page_kwargs,
            ExclusiveStartKey=resp["LastEvaluatedKey"],
        )
        items.extend(resp.get("Items", []))

    if limit is not None:
        items = items[:limit]
    items = [_public_item(item) for item in items]
    return [item for item in items if item]


def get_portfolio_ath(user_id: str, portfolio_id: str) -> dict | None:
    resp = _table().get_item(Key={"userId": user_id, "sk": _ath_sk(portfolio_id)})
    item = _public_item(resp.get("Item"))

    rec_val = _to_decimal(item.get("athValue", 0)) if item else Decimal("0")
    rec_date = str(item.get("athDate", "")) if item else ""
    ath_source = str(item.get("athSource", "AUTO")) if item else "AUTO"

    snapshots_list = list_snapshots(user_id, portfolio_id, limit=5000)
    if snapshots_list:
        best_snap = max(snapshots_list, key=lambda s: (_to_decimal(s.get("portfolioValue", 0)), str(s.get("snapshotDate", ""))))
        best_snap_val = _quantize_money(best_snap["portfolioValue"])
        if best_snap_val > rec_val:
            rec_val = best_snap_val
            rec_date = str(best_snap["snapshotDate"])

    if float(rec_val) > 0:
        now = _now_iso()
        if not item or rec_val > _to_decimal(item.get("athValue", 0)):
            item = {
                "userId": user_id,
                "sk": _ath_sk(portfolio_id),
                "portfolioId": portfolio_id,
                "athValue": rec_val,
                "athDate": rec_date or warsaw_snapshot_date(),
                "athSource": ath_source,
                "createdAt": item.get("createdAt") if item else now,
                "updatedAt": now,
            }
            try:
                _table().put_item(Item=item)
            except Exception as err:
                print(f"Failed to save ATH item: {err}")
        return item

    return None


def set_manual_ath(user_id: str, portfolio_id: str, ath_value, ath_date) -> dict:
    value = _quantize_money(ath_value)
    if value <= 0:
        raise ValueError("athValue must be greater than 0")

    snapshot_date = _normalize_snapshot_date(ath_date)
    now = _now_iso()
    item = {
        "userId": user_id,
        "sk": _ath_sk(portfolio_id),
        "portfolioId": portfolio_id,
        "athValue": value,
        "athDate": snapshot_date,
        "athSource": "MANUAL",
        "updatedAt": now,
    }
    existing = get_portfolio_ath(user_id, portfolio_id)
    item["createdAt"] = (existing or {}).get("createdAt", now)
    _table().put_item(Item=item)
    return _public_item(item)


def recalculate_ath(user_id: str, portfolio_id: str) -> dict | None:
    snapshots = list_snapshots(user_id, portfolio_id, limit=5000)
    if not snapshots:
        _table().delete_item(Key={"userId": user_id, "sk": _ath_sk(portfolio_id)})
        return None

    best = max(snapshots, key=lambda item: (_to_decimal(item["portfolioValue"]), str(item["snapshotDate"])))
    now = _now_iso()
    item = {
        "userId": user_id,
        "sk": _ath_sk(portfolio_id),
        "portfolioId": portfolio_id,
        "athValue": _quantize_money(best["portfolioValue"]),
        "athDate": best["snapshotDate"],
        "athSource": "AUTO",
        "updatedAt": now,
    }
    existing = get_portfolio_ath(user_id, portfolio_id)
    item["createdAt"] = (existing or {}).get("createdAt", now)
    _table().put_item(Item=item)
    return _public_item(item)


def store_daily_snapshot(user_id: str, portfolio_id: str, snapshot: dict, overwrite: bool = False) -> dict:
    snapshot_date = _normalize_snapshot_date(snapshot.get("snapshotDate"))
    existing = _table().get_item(Key={"userId": user_id, "sk": _snapshot_sk(portfolio_id, snapshot_date)}).get("Item")
    if existing and not overwrite:
        raise ValueError(f"Snapshot already exists for {portfolio_id} on {snapshot_date}")

    portfolio_value = _quantize_money(snapshot.get("portfolioValue", 0))
    if portfolio_value < 0:
        raise ValueError("portfolioValue cannot be negative")

    benchmark_value = snapshot.get("benchmarkValue")
    if benchmark_value not in (None, ""):
        benchmark_value = _quantize_money(benchmark_value)
        if benchmark_value < 0:
            raise ValueError("benchmarkValue cannot be negative")

    daily_return = snapshot.get("dailyReturn")
    if daily_return not in (None, ""):
        daily_return = _quantize_pct(daily_return)
    elif existing and existing.get("dailyReturn") not in (None, ""):
        daily_return = _quantize_pct(existing.get("dailyReturn"))

    investment_value = snapshot.get("investmentValue")
    if investment_value not in (None, ""):
        investment_value = _quantize_money(investment_value)
        if investment_value < 0:
            raise ValueError("investmentValue cannot be negative")
    elif existing and existing.get("investmentValue") not in (None, ""):
        investment_value = _quantize_money(existing.get("investmentValue"))

    net_cash_flow = snapshot.get("netCashFlow", snapshot.get("net_cash_flow"))
    if net_cash_flow not in (None, ""):
        net_cash_flow = _quantize_money(net_cash_flow)
    elif existing and existing.get("netCashFlow") not in (None, ""):
        net_cash_flow = _quantize_money(existing.get("netCashFlow"))

    unit_price = snapshot.get("unitPrice", snapshot.get("unit_price"))
    if unit_price not in (None, ""):
        unit_price = _quantize_unit_price(unit_price)
    elif existing and existing.get("unitPrice") not in (None, ""):
        unit_price = _quantize_unit_price(existing.get("unitPrice"))

    unit_count = snapshot.get("unitCount", snapshot.get("unit_count"))
    if unit_count not in (None, ""):
        unit_count = _quantize_unit_count(unit_count)
    elif existing and existing.get("unitCount") not in (None, ""):
        unit_count = _quantize_unit_count(existing.get("unitCount"))

    cumulative_return_pct = snapshot.get("cumulativeReturnPct", snapshot.get("cumulative_return_pct"))
    if cumulative_return_pct not in (None, ""):
        cumulative_return_pct = _quantize_pct(cumulative_return_pct)
    elif existing and existing.get("cumulativeReturnPct") not in (None, ""):
        cumulative_return_pct = _quantize_pct(existing.get("cumulativeReturnPct"))

    benchmark_id = snapshot.get("benchmarkId", existing.get("benchmarkId") if existing else None)

    xirr_value = snapshot.get("xirr")
    xirr_version = snapshot.get("xirrVersion")
    if xirr_value not in (None, ""):
        xirr_value = _to_decimal(xirr_value)
        if not _missing_xirr(xirr_value) and not xirr_version:
            xirr_version = _XIRR_CALCULATION_VERSION
    elif existing and existing.get("xirr") not in (None, ""):
        xirr_value = _to_decimal(existing.get("xirr"))
        xirr_version = existing.get("xirrVersion")

    now = _now_iso()
    item = {
        "userId": user_id,
        "sk": _snapshot_sk(portfolio_id, snapshot_date),
        "portfolioId": portfolio_id,
        "snapshotDate": snapshot_date,
        "portfolioValue": portfolio_value,
        "investmentValue": investment_value,
        "benchmarkId": benchmark_id,
        "benchmarkValue": benchmark_value,
        "dailyReturn": daily_return,
        "netCashFlow": net_cash_flow,
        "unitPrice": unit_price,
        "unitCount": unit_count,
        "cumulativeReturnPct": cumulative_return_pct,
        "xirr": xirr_value,
        "updatedAt": now,
    }
    if xirr_version:
        item["xirrVersion"] = str(xirr_version)
    item["createdAt"] = (existing or {}).get("createdAt", now)
    _table().put_item(Item=item)

    ath = get_portfolio_ath(user_id, portfolio_id)
    if not ath:
        recalculate_ath(user_id, portfolio_id)
    else:
        ath_value = _to_decimal(ath.get("athValue", 0))
        if portfolio_value >= ath_value:
            _table().put_item(Item={
                "userId": user_id,
                "sk": _ath_sk(portfolio_id),
                "portfolioId": portfolio_id,
                "athValue": portfolio_value,
                "athDate": snapshot_date,
                "athSource": "AUTO",
                "createdAt": ath.get("createdAt", now),
                "updatedAt": now,
            })
        elif existing and str(existing.get("snapshotDate")) == str(ath.get("athDate")) and portfolio_value < ath_value:
            recalculate_ath(user_id, portfolio_id)

    return _public_item(item)


def delete_portfolio_history(user_id: str, portfolio_id: str) -> None:
    snapshots = list_snapshots(user_id, portfolio_id, limit=5000)
    with _table().batch_writer() as batch:
        for snapshot in snapshots:
            batch.delete_item(Key={"userId": user_id, "sk": _snapshot_sk(portfolio_id, snapshot["snapshotDate"])})
        batch.delete_item(Key={"userId": user_id, "sk": _ath_sk(portfolio_id)})


def parse_wallet_value_history_csv(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="cp1250", newline="") as handle:
        reader = csv.reader(handle, delimiter=";")
        next(reader, None)
        for raw in reader:
            cleaned = [_clean_csv_cell(cell) for cell in raw]
            if not any(cleaned):
                continue
            snapshot_date = str(raw[0] or "").strip()
            if not snapshot_date:
                continue
            values = [cell for cell in cleaned[1:] if cell not in {"", "-"}]
            portfolio_value = _decimal_csv_cell(values[0], None) if values else None
            investment_value = _decimal_csv_cell(values[-1], None) if values else None
            if portfolio_value is None or investment_value is None:
                continue
            rows.append({
                "snapshotDate": snapshot_date,
                "portfolioValue": _quantize_money(portfolio_value),
                "investmentValue": _quantize_money(investment_value),
            })
    return rows


def import_wallet_value_history(user_id: str, portfolio_id: str, csv_path: str) -> dict:
    rows = parse_wallet_value_history_csv(csv_path)
    delete_portfolio_history(user_id, portfolio_id)
    imported = 0
    for row in rows:
        store_daily_snapshot(user_id, portfolio_id, row, overwrite=True)
        imported += 1
    ath = recalculate_ath(user_id, portfolio_id)
    return {
        "portfolioId": portfolio_id,
        "imported": imported,
        "ath": ath,
    }


def _get_close_pair(symbol: str, cache: dict[str, tuple[Decimal, Decimal]], as_of_date: str | None = None) -> tuple[Decimal, Decimal]:
    cache_key = f"{symbol}@{as_of_date}" if as_of_date else symbol
    if cache_key in cache:
        return cache[cache_key]

    last_close = None
    prev_close = None
    try:
        history = yf.Ticker(symbol).history(period="14d", interval="1d", auto_adjust=False)
        rows_dict = {idx.strftime("%Y-%m-%d"): row["Close"] for idx, row in history.iterrows() if row["Close"] == row["Close"]}

        if as_of_date and as_of_date not in rows_dict:
            try:
                hist_1h = yf.Ticker(symbol).history(period="7d", interval="1h", auto_adjust=False)
                for idx, row in hist_1h.iterrows():
                    if row["Close"] == row["Close"]:
                        dt_str = idx.strftime("%Y-%m-%d")
                        rows_dict[dt_str] = row["Close"]
            except Exception:
                pass

        rows = [(dt, rows_dict[dt]) for dt in sorted(rows_dict.keys())]
        if as_of_date:
            rows = [(dt, c) for dt, c in rows if dt <= as_of_date]
        closes = [c for _, c in rows]
        if closes:
            last_close = _to_decimal(float(closes[-1]))
            prev_close = _to_decimal(float(closes[-2] if len(closes) >= 2 else closes[-1]))
    except Exception:
        pass

    if last_close is None:
        info = yf.Ticker(symbol).fast_info
        if not info.last_price:
            raise ValueError(f"No close data for {symbol}")
        last_close = _to_decimal(info.last_price)
        prev_close = _to_decimal(info.previous_close or info.last_price)

    cache[cache_key] = (last_close, prev_close)
    return cache[cache_key]


def _get_fx_close_pair(currency: str, cache: dict[str, tuple[Decimal, Decimal]], as_of_date: str | None = None) -> tuple[Decimal, Decimal]:
    if currency == "PLN":
        return Decimal("1"), Decimal("1")
    return _get_close_pair(f"{currency}PLN=X", cache, as_of_date=as_of_date)


def _market_currency_for_asset(ticker: str | None, currency: str | None = "PLN") -> str:
    if not ticker:
        return currency or "PLN"
    explicit_currency = str(currency or "").strip().upper()
    t = str(ticker).upper().strip()
    import portfolios
    if t in portfolios._MARKET_CURRENCY_BY_TICKER:
        return portfolios._MARKET_CURRENCY_BY_TICKER[t]
    if t.endswith(".WA"):
        return "PLN"
    # Unambiguous single-currency European exchanges: never let a PLN wallet
    # settlement currency suppress FX conversion for EUR/CHF-quoted listings.
    if any(t.endswith(sfx) for sfx in (".DE", ".PA", ".AS", ".MI", ".MC", ".SG")):
        return "EUR"
    if t.endswith(".SW"):
        return "CHF"

    # For multi-currency exchanges (e.g. .L ETFs quoted in USD or GBP) or
    # unsuffixed tickers, prefer the explicit ledger currency when provided.
    if explicit_currency:
        return explicit_currency

    if t.endswith(".L"):
        return "GBP"
    return "PLN"


def _resolve_snapshot_ticker(ticker: str | None) -> tuple[str | None, str | None]:
    """Map illiquid/dead ISIN-prefixed Yahoo stubs to (liquid_history_symbol, market_currency)."""
    if not ticker:
        return ticker, None
    import ticker_resolver
    resolved_sym, resolved_curr = ticker_resolver.resolve_history_symbol(ticker)
    if resolved_sym and resolved_sym != ticker:
        return resolved_sym, resolved_curr
    return ticker, None


def calculate_portfolio_snapshot(holdings: list[dict], snapshot_date: str | None = None) -> dict:
    price_cache: dict[str, tuple[Decimal, Decimal]] = {}
    fx_cache: dict[str, tuple[Decimal, Decimal]] = {}

    total_value = Decimal("0")
    total_prev = Decimal("0")

    for holding in holdings:
        units = _to_decimal(holding.get("units", 0))
        purchase_value = _to_decimal(holding.get("purchaseValue", 0))
        ticker = holding.get("ticker")
        holding_currency = holding.get("currency", "PLN")
        price_ticker, override_currency = _resolve_snapshot_ticker(ticker)
        market_currency = override_currency or _market_currency_for_asset(ticker, holding_currency)

        if not ticker:
            close_fx, prev_fx = (Decimal("1"), Decimal("1")) if holding_currency == "PLN" else _get_fx_close_pair(holding_currency, fx_cache, as_of_date=snapshot_date)
            total_value += purchase_value * close_fx
            total_prev += purchase_value * prev_fx
            continue

        close_price, prev_close = _get_close_pair(price_ticker, price_cache, as_of_date=snapshot_date)
        close_fx, prev_fx = (Decimal("1"), Decimal("1")) if market_currency == "PLN" else _get_fx_close_pair(market_currency, fx_cache, as_of_date=snapshot_date)

        current_value = units * close_price * close_fx
        previous_value = units * prev_close * prev_fx

        total_value += current_value
        total_prev += previous_value

    total_value = _quantize_money(total_value)
    total_prev = _quantize_money(total_prev)
    daily_return = Decimal("0")
    if total_prev > 0:
        daily_return = _quantize_pct(((total_value - total_prev) / total_prev) * 100)

    return {
        "portfolioValue": total_value,
        "dailyReturn": daily_return,
    }



def calculate_benchmark_close(benchmark_id: str, snapshot_date: str | None = None) -> Decimal:
    meta = db.BENCHMARKS.get(benchmark_id) or db.BENCHMARKS[db.DEFAULT_BENCHMARK]
    close_price, _ = _get_close_pair(meta["ticker"], {}, as_of_date=snapshot_date)
    return _quantize_money(close_price)


def generate_user_snapshots(user_id: str, snapshot_date: str | None = None, overwrite: bool = False, live_value: Decimal | None = None) -> dict:
    snapshot_date = _normalize_snapshot_date(snapshot_date)
    profile = db.get_user(user_id) or {}
    benchmark_id = profile.get("settings", {}).get("benchmark", db.DEFAULT_BENCHMARK)
    if benchmark_id not in db.BENCHMARKS:
        benchmark_id = db.DEFAULT_BENCHMARK

    benchmark_value = calculate_benchmark_close(benchmark_id, snapshot_date=snapshot_date)
    created = 0
    skipped = 0
    portfolios_out = []
    summary_holdings = []
    summary_investment = Decimal("0")
    
    user_portfolios = [p for p in portfolios.list_portfolios(user_id) if p.get("portfolioId") != "summary"]

    for portfolio in user_portfolios:
        portfolio_id = portfolio["portfolioId"]
        holdings = portfolios.list_holdings(user_id, portfolio_id)
        summary_holdings.extend(holdings)
        snapshot = calculate_portfolio_snapshot(holdings, snapshot_date=snapshot_date)
        investment_value = _quantize_money(portfolios.calculate_investment_total(user_id, portfolio_id))
        summary_investment += investment_value

        all_transactions = portfolios.list_all_transactions(user_id, portfolio_id, scan_forward=True)
        net_cash_flow_by_date = _build_net_cash_flow_by_date(all_transactions)
        net_cash_flow = _quantize_money(net_cash_flow_by_date.get(snapshot_date, Decimal("0")))
        
        portfolio_history_all = list_snapshots(user_id, portfolio_id)
        xirr_history = [s for s in portfolio_history_all if str(s.get("snapshotDate", "")) < snapshot_date]
        seed_rows = [
            {
                "date": s["snapshotDate"],
                "ending_value": _to_decimal(s.get("portfolioValue", 0)),
                "net_cash_flow": _to_decimal(net_cash_flow_by_date.get(s["snapshotDate"], Decimal("0"))),
            }
            for s in sorted(xirr_history, key=lambda item: str(item.get("snapshotDate", "")))
        ]
        seed_series = calculate_virtual_unit_series(seed_rows)
        twr_prev_value = _to_decimal(seed_series[-1]["ending_value"]) if seed_series else None
        twr_prev_unit_price = _to_decimal(seed_series[-1]["unit_price"]) if seed_series else None
        twr_step = _virtual_unit_step(
            ending_value=_to_decimal(snapshot["portfolioValue"]),
            net_cash_flow=net_cash_flow,
            prev_value=twr_prev_value,
            prev_unit_price=twr_prev_unit_price,
        )

        xirr_history.append({
            "snapshotDate": snapshot_date,
            "portfolioValue": snapshot["portfolioValue"],
            "investmentValue": investment_value,
        })
        snap_xirr = _xirr_from_investment_history(xirr_history, snapshot_date)
        
        payload = {
            "snapshotDate": snapshot_date,
            "portfolioValue": snapshot["portfolioValue"],
            "investmentValue": investment_value,
            "benchmarkId": benchmark_id,
            "benchmarkValue": benchmark_value,
            "dailyReturn": snapshot["dailyReturn"],
            "netCashFlow": net_cash_flow,
            "unitPrice": twr_step["unit_price"],
            "unitCount": twr_step["unit_count"],
            "cumulativeReturnPct": twr_step["cumulative_return_pct"],
            "xirr": snap_xirr,
            "xirrVersion": _XIRR_CALCULATION_VERSION,
        }
        try:
            store_daily_snapshot(user_id, portfolio_id, payload, overwrite=overwrite)
            created += 1
        except ValueError as exc:
            if "already exists" in str(exc):
                skipped += 1
            else:
                raise
        portfolios_out.append({
            "portfolioId": portfolio_id,
            "name": portfolio.get("name", portfolio_id),
            "portfolioValue": snapshot["portfolioValue"],
            "investmentValue": investment_value,
            "dailyReturn": snapshot["dailyReturn"],
            "netCashFlow": net_cash_flow,
            "unitPrice": twr_step["unit_price"],
            "unitCount": twr_step["unit_count"],
            "cumulativeReturnPct": twr_step["cumulative_return_pct"],
        })

    if portfolios_out:
        summary_snapshot = calculate_portfolio_snapshot(summary_holdings, snapshot_date=snapshot_date)
        if live_value is not None and live_value > Decimal("0"):
            summary_snapshot["portfolioValue"] = _quantize_money(live_value)
        summary_net_cash_flow = _quantize_money(sum((_to_decimal(p.get("netCashFlow", 0)) for p in portfolios_out), Decimal("0")))
        summary_history_all = list_snapshots(user_id, "summary")
        xirr_history = [s for s in summary_history_all if str(s.get("snapshotDate", "")) < snapshot_date]

        seed_rows = []
        prev_seed_investment: Decimal | None = None
        for s in sorted(xirr_history, key=lambda item: str(item.get("snapshotDate", ""))):
            current_investment = _to_decimal(s.get("investmentValue", 0))
            inferred_flow = current_investment if prev_seed_investment is None else (current_investment - prev_seed_investment)
            seed_rows.append({
                "date": s["snapshotDate"],
                "ending_value": _to_decimal(s.get("portfolioValue", 0)),
                "net_cash_flow": _to_decimal(s.get("netCashFlow", inferred_flow)),
            })
            prev_seed_investment = current_investment

        seed_series = calculate_virtual_unit_series(seed_rows)
        twr_prev_value = _to_decimal(seed_series[-1]["ending_value"]) if seed_series else None
        twr_prev_unit_price = _to_decimal(seed_series[-1]["unit_price"]) if seed_series else None
        summary_twr_step = _virtual_unit_step(
            ending_value=_to_decimal(summary_snapshot["portfolioValue"]),
            net_cash_flow=summary_net_cash_flow,
            prev_value=twr_prev_value,
            prev_unit_price=twr_prev_unit_price,
        )

        xirr_history.append({
            "snapshotDate": snapshot_date,
            "portfolioValue": summary_snapshot["portfolioValue"],
            "investmentValue": _quantize_money(summary_investment),
        })
        summary_xirr = _xirr_from_investment_history(xirr_history, snapshot_date)
        try:
            store_daily_snapshot(user_id, "summary", {
                "snapshotDate": snapshot_date,
                "portfolioValue": summary_snapshot["portfolioValue"],
                "investmentValue": _quantize_money(summary_investment),
                "benchmarkId": benchmark_id,
                "benchmarkValue": benchmark_value,
                "dailyReturn": summary_snapshot["dailyReturn"],
                "netCashFlow": summary_net_cash_flow,
                "unitPrice": summary_twr_step["unit_price"],
                "unitCount": summary_twr_step["unit_count"],
                "cumulativeReturnPct": summary_twr_step["cumulative_return_pct"],
                "xirr": summary_xirr,
                "xirrVersion": _XIRR_CALCULATION_VERSION,
            }, overwrite=overwrite)
            created += 1
        except ValueError as exc:
            if "already exists" in str(exc):
                skipped += 1
            else:
                raise

    return {
        "userId": user_id,
        "snapshotDate": snapshot_date,
        "benchmarkId": benchmark_id,
        "benchmarkValue": benchmark_value,
        "created": created,
        "skipped": skipped,
        "portfolios": portfolios_out,
    }


def _refresh_benchmark_monthly_returns(snapshot_date: str) -> dict:
    """
    Persist current-month benchmark returns in DynamoDB once per process run.

    This keeps the Statistics Benchmark Comparison table stable without any
    browser-side persistent caching.
    """
    global _BENCHMARK_RETURNS_REFRESHED
    if _BENCHMARK_RETURNS_REFRESHED:
        return {"skipped": True, "reason": "already refreshed"}

    try:
        import benchmark_returns as br
    except Exception as exc:
        return {"skipped": True, "error": f"benchmark_returns import failed: {exc}"}

    month = str(snapshot_date or date.today().isoformat())[:7]
    results: dict = {}

    for bid, meta in db.BENCHMARKS.items():
        ticker = meta.get("ticker")
        if not ticker:
            results[bid] = {"saved": 0, "skipped": "missing ticker"}
            continue
        try:
            saved = br.compute_and_save_monthly_returns(
                benchmark_id=bid,
                ticker=ticker,
                from_ym=month,
                to_ym=month,
                overwrite=True,
            )
            results[bid] = {"saved": int(saved)}
        except Exception as exc:
            results[bid] = {"error": str(exc)}

    _BENCHMARK_RETURNS_REFRESHED = True
    return {"month": month, "results": results}


def _refresh_mtd_monthly_wrap(user_id: str, snapshot_date: str) -> bool:
    """Refresh the month-to-date wrap document after a daily snapshot (never sends email)."""
    try:
        snap_dt = date.fromisoformat(snapshot_date[:10])
        import wrap_generator
        wrap_generator.generate_monthly_wrap(user_id, snap_dt.year, snap_dt.month, is_email=False)
        return True
    except Exception as exc:
        print(f"[snapshots] MTD wrap refresh failed for {user_id} ({snapshot_date}): {exc}")
        return False


def handler(event, _context):
    event = event or {}
    snapshot_date = _normalize_snapshot_date(event.get("snapshotDate"))
    overwrite = bool(event.get("overwrite"))
    results = []
    failures = []

    benchmark_refresh = _refresh_benchmark_monthly_returns(snapshot_date)

    for user in db.list_users():
        user_id = user.get("userId")
        if not user_id:
            continue
        try:
            backfill_missing_xirr(user_id)
            snap_res = generate_user_snapshots(user_id, snapshot_date=snapshot_date, overwrite=overwrite)
            snap_res["mtdWrapRefreshed"] = _refresh_mtd_monthly_wrap(user_id, snapshot_date)
            results.append(snap_res)
        except Exception as exc:
            failures.append({"userId": user_id, "error": str(exc)})

    return {
        "ok": len(failures) == 0,
        "snapshotDate": snapshot_date,
        "benchmarkReturnsRefresh": benchmark_refresh,
        "processedUsers": len(results),
        "failedUsers": failures,
        "results": results,
    }


# ── Historical snapshot recalculation ────────────────────────────────────────

def _fetch_price_history_range(
    tickers: set,
    fx_currencies: set,
    from_date: str,
    to_date: str,
) -> dict:
    """
    Fetches daily close prices for yfinance-compatible symbols over a date range.
    Includes a 14-day lookback buffer before `from_date` so non-trading days
    (weekends/holidays) resolve to the closest preceding close price.
    Returns: {symbol: {date_str: Decimal}}  Missing dates (non-trading days) are absent.
    """
    price_history: dict = {}
    fetch_start = (datetime.strptime(from_date, "%Y-%m-%d") - timedelta(days=14)).strftime("%Y-%m-%d")
    end_str = (datetime.strptime(to_date, "%Y-%m-%d") + timedelta(days=3)).strftime("%Y-%m-%d")

    all_symbols = list(tickers)
    for currency in fx_currencies:
        if currency and currency != "PLN":
            all_symbols.append(f"{currency}PLN=X")

    def capture_symbol_history(symbol: str, hist) -> None:
        sym_prices: dict = {}
        if hist is None or hist.empty:
            price_history[symbol] = sym_prices
            return
        for idx, row in hist.iterrows():
            date_str = idx.strftime("%Y-%m-%d")
            close = row.get("Close")
            if close is not None and close == close:  # filter NaN
                sym_prices[date_str] = _to_decimal(float(close))
        price_history[symbol] = sym_prices

    if all_symbols:
        try:
            batch_history = yf.download(
                all_symbols,
                start=fetch_start,
                end=end_str,
                interval="1d",
                auto_adjust=False,
                progress=False,
                threads=True,
                timeout=15,
                group_by="ticker",
            )
        except Exception:
            batch_history = None

        if batch_history is not None and not batch_history.empty:
            columns = getattr(batch_history, "columns", None)
            is_multi = bool(getattr(columns, "nlevels", 1) > 1)
            for symbol in all_symbols:
                try:
                    if is_multi:
                        if symbol in columns.get_level_values(0):
                            capture_symbol_history(symbol, batch_history[symbol])
                        elif symbol in columns.get_level_values(-1) and "Close" in columns.get_level_values(0):
                            capture_symbol_history(symbol, batch_history.xs(symbol, axis=1, level=-1))
                        else:
                            price_history[symbol] = {}
                    else:
                        capture_symbol_history(symbol, batch_history if len(all_symbols) == 1 else None)
                except Exception:
                    price_history[symbol] = {}

        if batch_history is not None:
            for symbol in all_symbols:
                if symbol not in price_history:
                    price_history[symbol] = {}

    for symbol in all_symbols:
        if symbol in price_history:
            continue
        try:
            hist = yf.download(
                symbol,
                start=fetch_start,
                end=end_str,
                interval="1d",
                auto_adjust=False,
                progress=False,
                threads=False,
                timeout=5,
                multi_level_index=False,
            )
            capture_symbol_history(symbol, hist)
        except Exception:
            price_history[symbol] = {}

    return price_history


def _price_at_or_before(
    price_history: dict,
    symbol: str,
    date: str,
) -> "Decimal | None":
    """Return the closest available closing price on or before `date`."""
    hist = price_history.get(symbol)
    if not hist:
        return None
    candidates = [d for d in hist if d <= date]
    if not candidates:
        return None
    return hist[max(candidates)]


def _holdings_at_date(all_transactions: list, as_of_date: str, portfolio_currency: str = "PLN") -> list:
    """
    Replay `all_transactions` (sorted ascending by transactionDate) up to and
    including `as_of_date` to derive the holdings composition at that point.
    Returns a list of dicts: {holdingId, ticker, currency, units, purchaseValue}
    plus a synthetic CASH holding when the cash balance is non-zero.
    """
    _EPS = Decimal("0.00000001")
    holdings: dict = {}
    cash = Decimal("0")

    for tx in all_transactions:
        tx_date = str(tx.get("transactionDate") or "").strip()[:10]
        if tx_date > as_of_date:
            break

        tx_type = str(tx.get("type", "")).upper()
        qty = _to_decimal(tx.get("quantity") or 0)
        value = _to_decimal(tx.get("value") or 0)
        h_id = str(tx.get("holdingId") or "")
        ticker = tx.get("ticker")
        currency = tx.get("currency") or portfolio_currency
        affect_cash = tx.get("affectCash")
        if affect_cash is None:
            affect_cash = True
        else:
            affect_cash = bool(affect_cash)

        if ticker:
            currency = portfolios._infer_market_currency(ticker, currency)

        if tx_type in ("BUY", "SPINOFF"):
            cur = holdings.get(h_id) or {
                "holdingId": h_id,
                "ticker": ticker,
                "currency": currency,
                "units": Decimal("0"),
                "purchaseValue": Decimal("0"),
            }
            if ticker:
                cur["ticker"] = ticker
            if currency:
                cur["currency"] = currency
            cur["units"] += qty
            cur["purchaseValue"] += value
            holdings[h_id] = cur
            if tx_type == "BUY" and affect_cash:
                cash -= value
        elif tx_type == "SELL":
            cur = holdings.get(h_id)
            if cur and cur["units"] > _EPS:
                sell_units = min(qty, cur["units"])
                frac = sell_units / cur["units"]
                cur["purchaseValue"] = cur["purchaseValue"] * (1 - frac)
                cur["units"] -= sell_units
                if cur["units"] <= _EPS:
                    holdings.pop(h_id, None)
                else:
                    holdings[h_id] = cur
            if affect_cash:
                cash += value
        elif tx_type == "DEPOSIT":
            cash += value
        elif tx_type == "WITHDRAWAL":
            cash -= value
        elif tx_type == "DIVIDEND":
            if affect_cash:
                cash += value
        elif tx_type == "CASH_ADJUSTMENT":
            cash += value
        elif tx_type == "EXTRA_COST":
            cash -= value

    result = [h for h in holdings.values() if _to_decimal(h.get("units", 0)) > _EPS]
    if abs(cash) >= Decimal("0.01"):
        result.append({
            "holdingId": "CASH",
            "ticker": None,
            "currency": portfolio_currency,
            "units": cash,
            "purchaseValue": cash,
        })
    return result


def _investment_total_at_date(all_transactions: list, as_of_date: str) -> Decimal:
    """Cumulative DEPOSIT minus WITHDRAWAL up to and including `as_of_date`."""
    total = Decimal("0")
    for tx in all_transactions:
        tx_date = str(tx.get("transactionDate") or "").strip()[:10]
        if tx_date > as_of_date:
            break
        tx_type = str(tx.get("type", "")).upper()
        value = _to_decimal(tx.get("value") or 0)
        
        affect_cash = tx.get("affectCash")
        if affect_cash is None:
            affect_cash = True
        else:
            affect_cash = bool(affect_cash)
            
        if tx_type == "DEPOSIT":
            total += value
        elif tx_type in ("WITHDRAWAL", "EXTRA_COST"):
            total -= value
        elif tx_type == "BUY" and not affect_cash:
            total += value
        elif tx_type in ("SELL", "DIVIDEND") and not affect_cash:
            total -= value
    return total


def recalculate_portfolio_snapshots_from_date(
    user_id: str,
    portfolio_id: str,
    from_date: str,
    is_cash_only: bool = False,
    old_transaction: dict | None = None,
    new_transaction: dict | None = None,
) -> dict:
    """
    Recalculates `portfolioValue`, `investmentValue`, and `dailyReturn` for all
    existing snapshots of `portfolio_id` on or after `from_date`.

    Algorithm per snapshot date:
      1. If is_cash_only: reuse existing snapshot asset valuations, adjusting only
         for cash/investment deltas without querying Yahoo Finance.
      2. Otherwise, replay all transactions up to that date → holdings composition,
         look up historical closing prices (bulk-fetched from yfinance).
      3. Sum: portfolioValue = Σ(units × close × fx).
      4. investmentValue = cumulative DEPOSIT − WITHDRAWAL up to that date.

    Returns: {"updated": int, "fromDate": str, "portfolioId": str}
    """
    all_transactions = sorted(
        portfolios.list_all_transactions(user_id, portfolio_id, scan_forward=True),
        key=portfolios._tx_sort_key,
    )
    all_snapshots = list_snapshots(user_id, portfolio_id)
    existing_snapshots_by_date = {
        str(s["snapshotDate"])[:10]: s
        for s in all_snapshots
        if s.get("snapshotDate")
    }

    start_date = str(from_date).strip()[:10]
    candidate_end_dates = list(existing_snapshots_by_date.keys())
    candidate_end_dates.extend([str(t["transactionDate"])[:10] for t in all_transactions if t.get("transactionDate")])
    if not candidate_end_dates:
        portfolio_avco.persist_portfolio_avco(user_id, portfolio_id, all_transactions)
        return {"updated": 0, "fromDate": from_date, "portfolioId": portfolio_id}

    end_date = max(candidate_end_dates)
    if start_date > end_date:
        end_date = start_date

    cur_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
    end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
    target_dates = []
    while cur_dt <= end_dt:
        target_dates.append(cur_dt.isoformat())
        cur_dt += timedelta(days=1)

    if not target_dates:
        portfolio_avco.persist_portfolio_avco(user_id, portfolio_id, all_transactions)
        return {"updated": 0, "fromDate": from_date, "portfolioId": portfolio_id}

    max_date = target_dates[-1]

    old_val = _to_decimal(old_transaction.get("value", 0)) if old_transaction else Decimal("0")
    old_date = str(old_transaction.get("transactionDate") or "")[:10] if old_transaction else ""
    old_type = str(old_transaction.get("type", "")).upper() if old_transaction else ""
    old_is_inflow = old_type in {"DEPOSIT", "CASH_ADJUSTMENT", "DIVIDEND"}

    new_val = _to_decimal(new_transaction.get("value", 0)) if new_transaction else Decimal("0")
    new_date = str(new_transaction.get("transactionDate") or "")[:10] if new_transaction else ""
    new_type = str(new_transaction.get("type", "")).upper() if new_transaction else ""
    new_is_inflow = new_type in {"DEPOSIT", "CASH_ADJUSTMENT", "DIVIDEND"}

    def _calc_cash_delta(d: str) -> Decimal:
        old_eff = Decimal("0")
        if old_date and d >= old_date:
            old_eff = old_val if old_is_inflow else -old_val
        new_eff = Decimal("0")
        if new_date and d >= new_date:
            new_eff = new_val if new_is_inflow else -new_val
        return new_eff - old_eff

    def _calc_inv_delta(d: str) -> Decimal:
        old_eff = Decimal("0")
        if old_date and d >= old_date and old_type in {"DEPOSIT", "WITHDRAWAL"}:
            old_eff = old_val if old_type == "DEPOSIT" else -old_val
        new_eff = Decimal("0")
        if new_date and d >= new_date and new_type in {"DEPOSIT", "WITHDRAWAL"}:
            new_eff = new_val if new_type == "DEPOSIT" else -new_val
        return new_eff - old_eff

    yf_tickers: set = set()
    yf_currencies: set = set()
    for tx in all_transactions:
        ticker = tx.get("ticker")
        price_ticker, override_currency = _resolve_snapshot_ticker(ticker)
        if price_ticker and not str(price_ticker).upper().startswith("TFI:"):
            yf_tickers.add(str(price_ticker))
        currency = override_currency or (
            portfolios._infer_market_currency(ticker, tx.get("currency") or "PLN")
            if ticker else (tx.get("currency") or "PLN")
        )
        if currency and currency != "PLN":
            yf_currencies.add(str(currency))

    profile = db.get_user(user_id) or {}
    benchmark_id = profile.get("settings", {}).get("benchmark", db.DEFAULT_BENCHMARK)
    if benchmark_id not in db.BENCHMARKS:
        benchmark_id = db.DEFAULT_BENCHMARK
    benchmark_ticker = db.BENCHMARKS.get(benchmark_id, {}).get("ticker")

    missing_dates = [d for d in target_dates if d not in existing_snapshots_by_date]
    needs_price_history = (not is_cash_only) or (len(missing_dates) > 0 and len(yf_tickers) > 0)

    if benchmark_ticker and needs_price_history:
        yf_tickers.add(str(benchmark_ticker))

    if needs_price_history and yf_tickers:
        price_history = _fetch_price_history_range(yf_tickers, yf_currencies, start_date, max_date)
    else:
        price_history = {}

    now = _now_iso()
    updated = 0
    net_cash_flow_by_date = _build_net_cash_flow_by_date(all_transactions)

    historical_before_from = sorted(
        [s for s in all_snapshots if str(s.get("snapshotDate", "")) < start_date],
        key=lambda s: s["snapshotDate"],
    )
    twr_prev_value: Decimal | None = None
    twr_prev_unit_price: Decimal | None = None
    prev_value: Decimal | None = None
    cashflows_so_far: list[tuple[str, float]] = []
    prev_inv: Decimal | None = None

    if historical_before_from:
        prev_value = _to_decimal(historical_before_from[-1].get("portfolioValue", 0))
        for s in historical_before_from:
            s_date = str(s.get("snapshotDate", ""))[:10]
            inv = _to_decimal(s.get("investmentValue") or 0)
            delta = inv if prev_inv is None else inv - prev_inv
            if abs(delta) >= _TWOPLACES:
                cashflows_so_far.append((s_date, float(-delta)))
            prev_inv = inv
        seed_rows = [
            {
                "date": s["snapshotDate"],
                "ending_value": _to_decimal(s.get("portfolioValue", 0)),
                "net_cash_flow": _to_decimal(net_cash_flow_by_date.get(s["snapshotDate"], Decimal("0"))),
            }
            for s in historical_before_from
        ]
        seed_series = calculate_virtual_unit_series(seed_rows)
        if seed_series:
            seed_last = seed_series[-1]
            twr_prev_value = _to_decimal(seed_last["ending_value"])
            twr_prev_unit_price = _to_decimal(seed_last["unit_price"])
    else:
        earlier_txs = [t for t in all_transactions if str(t.get("transactionDate") or "")[:10] < start_date]
        if earlier_txs:
            by_date_inv = {}
            for t in earlier_txs:
                d = str(t.get("transactionDate") or "")[:10]
                if d not in by_date_inv:
                    by_date_inv[d] = _investment_total_at_date(all_transactions, d)
            for d in sorted(by_date_inv.keys()):
                inv = by_date_inv[d]
                delta = inv if prev_inv is None else inv - prev_inv
                if abs(delta) >= _TWOPLACES:
                    cashflows_so_far.append((d, float(-delta)))
                prev_inv = inv

    portfolio_item = portfolios.get_portfolio(user_id, portfolio_id) or {}
    portfolio_currency = str(portfolio_item.get("currency") or "PLN")

    with _table().batch_writer() as batch:
        for snap_date in target_dates:
            existing_snap = existing_snapshots_by_date.get(snap_date)

            if is_cash_only and existing_snap is not None:
                portfolio_value = _quantize_money(_to_decimal(existing_snap.get("portfolioValue", 0)) + _calc_cash_delta(snap_date))
                investment_value = _quantize_money(_to_decimal(existing_snap.get("investmentValue", 0)) + _calc_inv_delta(snap_date))
            else:
                holdings = _holdings_at_date(all_transactions, snap_date, portfolio_currency=portfolio_currency)

                portfolio_value = Decimal("0")
                for h in holdings:
                    ticker = h.get("ticker")
                    holding_currency = h.get("currency") or portfolio_currency
                    units = _to_decimal(h.get("units", 0))
                    purchase_value = _to_decimal(h.get("purchaseValue", 0))
                    price_ticker, override_currency = _resolve_snapshot_ticker(ticker)
                    market_currency = override_currency or _market_currency_for_asset(ticker, holding_currency)

                    if not ticker or str(ticker).upper().startswith("TFI:"):
                        fx_rate = (
                            _price_at_or_before(price_history, f"{holding_currency}PLN=X", snap_date)
                            if holding_currency != "PLN"
                            else Decimal("1")
                        )
                        fx_rate = fx_rate if fx_rate is not None else Decimal("1")
                        portfolio_value += purchase_value * fx_rate
                        continue

                    close_price = _price_at_or_before(price_history, price_ticker, snap_date)
                    fx_rate = (
                        _price_at_or_before(price_history, f"{market_currency}PLN=X", snap_date)
                        if market_currency != "PLN"
                        else Decimal("1")
                    )

                    if close_price is not None and fx_rate is not None:
                        portfolio_value += units * close_price * fx_rate
                    else:
                        hist = price_history.get(price_ticker)
                        fallback_price = hist[max(hist.keys())] if hist else None
                        if fallback_price is not None:
                            fx_rate = fx_rate or Decimal("1")
                            portfolio_value += units * fallback_price * fx_rate
                        else:
                            portfolio_value += purchase_value

                portfolio_value = _quantize_money(portfolio_value)
                investment_value = _quantize_money(_investment_total_at_date(all_transactions, snap_date))

            net_cash_flow = _quantize_money(net_cash_flow_by_date.get(snap_date, Decimal("0")))

            daily_return = Decimal("0")
            if prev_value is not None and prev_value > 0:
                daily_return = _quantize_pct(((portfolio_value - prev_value) / prev_value) * 100)
            elif existing_snap and existing_snap.get("dailyReturn") not in (None, ""):
                daily_return = _to_decimal(existing_snap["dailyReturn"])
            prev_value = portfolio_value

            twr_step = _virtual_unit_step(
                ending_value=portfolio_value,
                net_cash_flow=net_cash_flow,
                prev_value=twr_prev_value,
                prev_unit_price=twr_prev_unit_price,
            )
            twr_prev_value = portfolio_value
            twr_prev_unit_price = _to_decimal(twr_step["unit_price"])

            delta = investment_value if prev_inv is None else investment_value - prev_inv
            if abs(delta) >= _TWOPLACES:
                cashflows_so_far.append((snap_date, float(-delta)))
            prev_inv = investment_value

            day_flows = list(cashflows_so_far)
            day_flows.append((snap_date, float(portfolio_value)))
            snap_xirr = Decimal(str(round(portfolios.calculate_xirr(day_flows), 4)))

            snap_bench_id = existing_snap.get("benchmarkId") if existing_snap else benchmark_id
            snap_bench_val = existing_snap.get("benchmarkValue") if existing_snap else None
            if snap_bench_val is None and benchmark_ticker:
                bench_price = _price_at_or_before(price_history, benchmark_ticker, snap_date)
                if bench_price is not None:
                    snap_bench_val = bench_price

            item: dict = {
                "userId": user_id,
                "sk": _snapshot_sk(portfolio_id, snap_date),
                "portfolioId": portfolio_id,
                "snapshotDate": snap_date,
                "portfolioValue": portfolio_value,
                "investmentValue": investment_value,
                "dailyReturn": daily_return,
                "netCashFlow": net_cash_flow,
                "unitPrice": twr_step["unit_price"],
                "unitCount": twr_step["unit_count"],
                "cumulativeReturnPct": twr_step["cumulative_return_pct"],
                "xirr": snap_xirr,
                "xirrVersion": _XIRR_CALCULATION_VERSION,
                "updatedAt": now,
                "createdAt": existing_snap.get("createdAt", now) if existing_snap else now,
            }
            if snap_bench_id:
                item["benchmarkId"] = snap_bench_id
            if snap_bench_val not in (None, ""):
                item["benchmarkValue"] = _quantize_money(snap_bench_val)

            batch.put_item(Item=item)
            updated += 1

    if not is_cash_only:
        current_prices = {
            str(ticker).upper(): price
            for ticker in yf_tickers
            if (price := _price_at_or_before(price_history, ticker, max_date)) is not None
        }
        try:
            portfolio_avco.persist_portfolio_avco(
                user_id,
                portfolio_id,
                all_transactions,
                current_prices=current_prices,
            )
        except Exception:
            pass
    recalculate_ath(user_id, portfolio_id)
    return {"updated": updated, "fromDate": from_date, "portfolioId": portfolio_id}


def recalculate_summary_snapshots_from_date(user_id: str, from_date: str) -> int:
    """
    Rebuilds summary portfolio snapshots for all dates >= `from_date` by
    aggregating portfolioValue and investmentValue across all real portfolios.
    Should be called after recalculate_portfolio_snapshots_from_date.
    Returns the number of summary snapshots updated.
    """
    user_portfolios = [
        p for p in portfolios.list_portfolios(user_id)
        if p.get("portfolioId") != "summary"
    ]
    all_summary_snapshots = list_snapshots(user_id, "summary")
    existing_summary_by_date = {
        str(s["snapshotDate"])[:10]: s
        for s in all_summary_snapshots
        if s.get("snapshotDate")
    }

    # Build a lookup: portfolioId -> {date_str -> snapshot}
    portfolio_snap_map: dict = {}
    for p in user_portfolios:
        pid = p["portfolioId"]
        snaps = list_snapshots(user_id, pid)
        portfolio_snap_map[pid] = {str(s["snapshotDate"])[:10]: s for s in snaps if s.get("snapshotDate")}

    start_date = str(from_date).strip()[:10]
    candidate_dates = set(existing_summary_by_date.keys())
    for snaps_by_date in portfolio_snap_map.values():
        candidate_dates.update(snaps_by_date.keys())

    if not candidate_dates:
        return 0

    end_date = max(candidate_dates)
    if start_date > end_date:
        end_date = start_date

    cur_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
    end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
    summary_dates = []
    while cur_dt <= end_dt:
        summary_dates.append(cur_dt.isoformat())
        cur_dt += timedelta(days=1)

    if not summary_dates:
        return 0

    profile = db.get_user(user_id) or {}
    benchmark_id = profile.get("settings", {}).get("benchmark", db.DEFAULT_BENCHMARK)
    if benchmark_id not in db.BENCHMARKS:
        benchmark_id = db.DEFAULT_BENCHMARK

    now = _now_iso()
    updated = 0

    historical_before_from = sorted(
        [s for s in all_summary_snapshots if str(s.get("snapshotDate", "")) < start_date],
        key=lambda s: s["snapshotDate"],
    )
    twr_prev_value: Decimal | None = None
    twr_prev_unit_price: Decimal | None = None
    prev_total_investment: Decimal | None = None
    prev_summary_value: Decimal | None = None
    cashflows_so_far: list[tuple[str, float]] = []

    if historical_before_from:
        prev_summary_value = _to_decimal(historical_before_from[-1].get("portfolioValue", 0))
        seed_rows = []
        for s in historical_before_from:
            s_date = str(s.get("snapshotDate", ""))[:10]
            current_investment = _to_decimal(s.get("investmentValue", 0))
            delta = current_investment if prev_total_investment is None else (current_investment - prev_total_investment)
            if abs(delta) >= _TWOPLACES:
                cashflows_so_far.append((s_date, float(-delta)))
            seed_rows.append({
                "date": s["snapshotDate"],
                "ending_value": _to_decimal(s.get("portfolioValue", 0)),
                "net_cash_flow": _to_decimal(s.get("netCashFlow", delta)),
            })
            prev_total_investment = current_investment
        seed_series = calculate_virtual_unit_series(seed_rows)
        if seed_series:
            seed_last = seed_series[-1]
            twr_prev_value = _to_decimal(seed_last["ending_value"])
            twr_prev_unit_price = _to_decimal(seed_last["unit_price"])

    # Seed each wallet's last known snapshot before the rebuild window. A wallet
    # that lacks a snapshot on a given day (e.g. only one wallet was edited
    # today) must still contribute its latest value, otherwise the summary
    # drops that wallet's whole balance and books it as a fake withdrawal.
    last_seen: dict = {}
    for pid, snaps_by_date in portfolio_snap_map.items():
        earlier = [d for d in snaps_by_date if d < start_date]
        if earlier:
            last_seen[pid] = snaps_by_date[max(earlier)]

    with _table().batch_writer() as batch:
        for snap_date in summary_dates:
            total_portfolio_value = Decimal("0")
            total_investment_value = Decimal("0")
            total_net_cash_flow = Decimal("0")
            has_portfolio_data = False
            for pid, snaps_by_date in portfolio_snap_map.items():
                day_snap = snaps_by_date.get(snap_date)
                if day_snap:
                    has_portfolio_data = True
                    last_seen[pid] = day_snap
                    total_portfolio_value += _to_decimal(day_snap.get("portfolioValue", 0))
                    total_investment_value += _to_decimal(day_snap.get("investmentValue", 0))
                    total_net_cash_flow += _to_decimal(day_snap.get("netCashFlow", 0))
                elif pid in last_seen:
                    # Carry forward: same value/investment, no cash flow today.
                    carried = last_seen[pid]
                    total_portfolio_value += _to_decimal(carried.get("portfolioValue", 0))
                    total_investment_value += _to_decimal(carried.get("investmentValue", 0))

            if not has_portfolio_data and snap_date in existing_summary_by_date:
                prev_s = existing_summary_by_date[snap_date]
                total_portfolio_value = _to_decimal(prev_s.get("portfolioValue", 0))
                total_investment_value = _to_decimal(prev_s.get("investmentValue", 0))
                total_net_cash_flow = _to_decimal(prev_s.get("netCashFlow", 0))

            total_portfolio_value = _quantize_money(total_portfolio_value)
            total_investment_value = _quantize_money(total_investment_value)

            delta = total_investment_value if prev_total_investment is None else (total_investment_value - prev_total_investment)
            if total_net_cash_flow == 0:
                total_net_cash_flow = delta
            total_net_cash_flow = _quantize_money(total_net_cash_flow)
            prev_total_investment = total_investment_value

            if abs(delta) >= _TWOPLACES:
                cashflows_so_far.append((snap_date, float(-delta)))

            day_flows = list(cashflows_so_far)
            day_flows.append((snap_date, float(total_portfolio_value)))
            snap_xirr = Decimal(str(round(portfolios.calculate_xirr(day_flows), 4)))

            daily_return = Decimal("0")
            if prev_summary_value is not None and prev_summary_value > 0:
                daily_return = _quantize_pct(((total_portfolio_value - prev_summary_value) / prev_summary_value) * 100)
            elif existing_summary_by_date.get(snap_date, {}).get("dailyReturn") not in (None, ""):
                daily_return = _to_decimal(existing_summary_by_date[snap_date]["dailyReturn"])
            prev_summary_value = total_portfolio_value

            twr_step = _virtual_unit_step(
                ending_value=total_portfolio_value,
                net_cash_flow=total_net_cash_flow,
                prev_value=twr_prev_value,
                prev_unit_price=twr_prev_unit_price,
            )
            twr_prev_value = total_portfolio_value
            twr_prev_unit_price = _to_decimal(twr_step["unit_price"])

            existing_s = existing_summary_by_date.get(snap_date)
            snap_bench_id = existing_s.get("benchmarkId") if existing_s else benchmark_id
            snap_bench_val = existing_s.get("benchmarkValue") if existing_s else None

            item: dict = {
                "userId": user_id,
                "sk": _snapshot_sk("summary", snap_date),
                "portfolioId": "summary",
                "snapshotDate": snap_date,
                "portfolioValue": total_portfolio_value,
                "investmentValue": total_investment_value,
                "dailyReturn": daily_return,
                "netCashFlow": total_net_cash_flow,
                "unitPrice": twr_step["unit_price"],
                "unitCount": twr_step["unit_count"],
                "cumulativeReturnPct": twr_step["cumulative_return_pct"],
                "xirr": snap_xirr,
                "xirrVersion": _XIRR_CALCULATION_VERSION,
                "updatedAt": now,
                "createdAt": existing_s.get("createdAt", now) if existing_s else now,
            }
            if snap_bench_id:
                item["benchmarkId"] = snap_bench_id
            if snap_bench_val not in (None, ""):
                item["benchmarkValue"] = _quantize_money(snap_bench_val)

            batch.put_item(Item=item)
            updated += 1

    recalculate_ath(user_id, "summary")
    return updated


def recalculate_snapshot_xirr_from_date(user_id: str, portfolio_id: str, from_date: str) -> int:
    all_snapshots = sorted(list_snapshots(user_id, portfolio_id), key=lambda item: item["snapshotDate"])
    snapshots_to_update = [snapshot for snapshot in all_snapshots if str(snapshot.get("snapshotDate", "")) >= from_date]
    if not snapshots_to_update:
        return 0

    now = _now_iso()
    updated = 0
    for snapshot in snapshots_to_update:
        snap_date = snapshot["snapshotDate"]
        item = dict(snapshot)
        item["userId"] = user_id
        item["sk"] = _snapshot_sk(portfolio_id, snap_date)
        item["portfolioId"] = portfolio_id
        item["snapshotDate"] = snap_date
        item["xirr"] = _xirr_from_investment_history(all_snapshots, snap_date)
        item["xirrVersion"] = _XIRR_CALCULATION_VERSION
        item["updatedAt"] = now
        item["createdAt"] = snapshot.get("createdAt", now)
        _table().put_item(Item=item)
        updated += 1

    return updated


def backfill_missing_xirr(user_id: str):
    """
    Scans all snapshots for the user. If any snapshot is missing 'xirr' or has
    an older XIRR calculation version, triggers recalculation starting from the
    earliest affected snapshot.
    """
    user_portfolios = portfolios.list_portfolios(user_id)
    
    # 1. Backfill real portfolios
    for p in user_portfolios:
        pid = p["portfolioId"]
        snaps = list_snapshots(user_id, pid)
        affected = [s for s in snaps if _needs_xirr_backfill(s)]
        if not affected:
            continue
            
        first_affected = min(s["snapshotDate"] for s in affected)
        print(f"Missing or stale XIRR for {user_id} / {pid} starting {first_affected}. Triggering recalculate.")
        recalculate_snapshot_xirr_from_date(user_id, pid, first_affected)

    # 2. Backfill summary portfolio
    summary_snaps = list_snapshots(user_id, "summary")
    summary_affected = [s for s in summary_snaps if _needs_xirr_backfill(s)]
    if summary_affected:
        first_affected = min(s["snapshotDate"] for s in summary_affected)
        print(f"Missing or stale XIRR for {user_id} / summary starting {first_affected}. Triggering recalculate.")
        recalculate_snapshot_xirr_from_date(user_id, "summary", first_affected)
