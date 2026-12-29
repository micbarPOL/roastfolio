"""
Lambda handler — fetches live prices from Yahoo Finance and returns portfolio JSON.
CSV portfolio files are bundled as fallback under ./data/
Price cache is stored in S3 so stale-but-valid prices are used when market is closed.
User profiles are stored in DynamoDB (see db.py).
Portfolios + holdings are stored in DynamoDB (see portfolios.py).
"""

import base64
import json
import os
import re
import time as _time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date, timedelta, timezone
from time import perf_counter

import boto3
import yfinance as yf

import db          # DynamoDB user-profile helpers
import diary_handler
import portfolio_avco
import portfolios  # DynamoDB portfolios + holdings helpers
import retirement_plans
import snapshots   # Daily snapshot + ATH helpers
import roast_engine
import ticker_resolver
from observability import instrument_table, instrument_yahoo_module, observe_api, observe_stage

yf = instrument_yahoo_module(yf, "prices_and_widgets")

CLOUDFRONT_ORIGIN = "https://d750c9gknegtj.cloudfront.net"

TICKER_MAP = {
    "XTB":                          ("XTB.WA",  "PLN"),
    "RAINBOW (RBW)":                ("RBW.WA",  "PLN"),
    "MOBRUK (MBR)":                 ("MBR.WA",  "PLN"),
    "Mobruk":                       ("MBR.WA",  "PLN"),
    "MOBRUK":                       ("MBR.WA",  "PLN"),
    "ARTIFEX":                      ("ART.WA",  "PLN"),
    "Artifex":                      ("ART.WA",  "PLN"),
    "Artifex Mundi":                ("ART.WA",  "PLN"),
    "ARTIFEX MUNDI":                ("ART.WA",  "PLN"),
    "CREOTECH (CRI)":               ("CRI.WA",  "PLN"),
    "CDPROJEKT (CDR)":              ("CDR.WA",  "PLN"),
    "Meta Platforms, Inc. (META)":  ("META",     "USD"),
    "Bitcoin (BTC)":                ("BTC-USD",  "USD"),
}

DATA_DIR     = os.path.join(os.path.dirname(__file__), "data")
CACHE_KEY     = "price-cache.json"
WIG_CACHE_KEY = "wig-history.json"      # legacy key kept for migration compat
BARS_CACHE_KEY = "bars-cache-{}.json"   # formatted with ISO date; one file per day
CACHE_BUCKET  = os.environ.get("CACHE_BUCKET", "")

def _benchmark_cache_key(benchmark_id: str) -> str:
    """Return S3 key for a given benchmark's history cache."""
    return f"benchmark-{benchmark_id}.json"

WALLETS = {
    "Emerytura": os.path.join(DATA_DIR, "myfund.pl_Emerytura_portfelSklad.csv"),
    "IKE":       os.path.join(DATA_DIR, "myfund.pl_IKE_portfelSklad.csv"),
    "IKZE":      os.path.join(DATA_DIR, "myfund.pl_IKZE_portfelSklad.csv"),
    "XTB":       os.path.join(DATA_DIR, "myfund.pl_XTB_portfelSklad.csv"),
}
MARKET_CAROUSEL_IDS = ["WIG", "WIG20", "MWIG40", "SWIG80", "SP500", "NASDAQ", "DAX", "MSCI_WORLD"]


def _query_value(event: dict, key: str, default=None):
    params = event.get("queryStringParameters") or {}
    return params.get(key, default)


def _prices_view(event: dict) -> str:
    view = str(_query_value(event, "view", "full") or "full").strip().lower()
    if view == "lite":
        return "lite"
    if view == "history":
        return "history"
    return "full"

# ── S3 price cache ────────────────────────────────────────────

def load_s3_cache():
    """Load last-known {ticker: [price, daily_pct, ytd_pct]} from S3."""
    if not CACHE_BUCKET:
        return {}
    try:
        s3 = boto3.client("s3")
        obj = s3.get_object(Bucket=CACHE_BUCKET, Key=CACHE_KEY)
        return json.loads(obj["Body"].read())
    except Exception as e:
        print(f"Cache load skipped: {e}")
        return {}

def save_s3_cache(cache):
    """Persist updated prices to S3 for future fallback."""
    if not CACHE_BUCKET:
        return
    try:
        s3 = boto3.client("s3")
        s3.put_object(
            Bucket=CACHE_BUCKET,
            Key=CACHE_KEY,
            Body=json.dumps(cache),
            ContentType="application/json",
        )
        print(f"Price cache saved ({len(cache)} tickers)")
    except Exception as e:
        print(f"Cache save failed: {type(e).__name__}")

# ── WIG index cache ───────────────────────────────────────────

def load_wig_cache():
    """Load cached WIG history from S3. Returns dict with daily/weekly/intraday lists."""
    return load_benchmark_cache("WIG")

def save_wig_cache(data):
    save_benchmark_cache("WIG", data)

# ── Per-ticker bars cache ─────────────────────────────────────
# Stores {ticker: {todayBars, yearBars, ytdPct, ts, date}} for one calendar day.
# todayBars are considered fresh for 3 minutes; yearBars for the full calendar day.
# This avoids re-fetching heavy history() calls on every full Lambda invocation.

def load_bars_cache() -> dict:
    """Load today's bars cache from S3. Returns {} on miss or error."""
    if not CACHE_BUCKET:
        return {}
    key = BARS_CACHE_KEY.format(date.today().isoformat())
    try:
        s3  = boto3.client("s3")
        obj = s3.get_object(Bucket=CACHE_BUCKET, Key=key)
        return json.loads(obj["Body"].read())
    except Exception:
        return {}

def save_bars_cache(bars_data: dict):
    """Persist bars data to S3 keyed by today's date (stale files are auto-ignored)."""
    if not CACHE_BUCKET or not bars_data:
        return
    key = BARS_CACHE_KEY.format(date.today().isoformat())
    try:
        s3 = boto3.client("s3")
        s3.put_object(
            Bucket=CACHE_BUCKET, Key=key,
            Body=json.dumps(bars_data),
            ContentType="application/json",
        )
        print(f"Bars cache saved ({len(bars_data)} tickers)")
    except Exception as e:
        print(f"Bars cache save failed: {e}")

def load_benchmark_cache(benchmark_id: str) -> dict:
    """Load cached benchmark history from S3."""
    if not CACHE_BUCKET:
        return {}
    s3_key = _benchmark_cache_key(benchmark_id)
    try:
        s3  = boto3.client("s3")
        obj = s3.get_object(Bucket=CACHE_BUCKET, Key=s3_key)
        return json.loads(obj["Body"].read())
    except Exception as e:
        print(f"{benchmark_id} cache load skipped ({s3_key}): {type(e).__name__}")
        return {}

def save_benchmark_cache(benchmark_id: str, data: dict):
    if not CACHE_BUCKET:
        return
    s3_key = _benchmark_cache_key(benchmark_id)
    try:
        s3 = boto3.client("s3")
        s3.put_object(
            Bucket=CACHE_BUCKET,
            Key=s3_key,
            Body=json.dumps(data),
            ContentType="application/json",
        )
        print(f"{benchmark_id} cache saved (daily={len(data.get('daily',[]))}, intraday={len(data.get('intraday',[]))})")
    except Exception as e:
        print(f"{benchmark_id} cache save failed: {e}")

def fetch_benchmark_history(
    benchmark_id: str, ticker: str, existing: dict, *,
    start_date: str | None = None, end_date: str | None = None,
) -> dict:
    """
    Fetch OHLCV history for any benchmark ticker via yfinance.

    Strategy:
      - Long history (≤ 1 year): hourly chunks aggregated to daily/weekly/monthly
      - Intraday: last trading day at 1-minute intervals (shown on dashboard by default)
      - Incremental: if cache is recent (< 5 days old) only fetch latest chunk
      - S3 key is per-benchmark so each benchmark has its own cache
    """
    import pandas as pd

    # Recaps can predate Yahoo's hourly retention. Fetch real daily bars for
    # the requested inclusive interval, merging into the SAME S3 cache.
    if start_date is not None or end_date is not None:
        if not start_date or not end_date:
            raise ValueError("Both start_date and end_date are required")
        start_day, end_day = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start_day > end_day:
            raise ValueError("start_date must not follow end_date")
        result = dict(existing)
        try:
            ticker_obj = yf.Ticker(ticker)
            if benchmark_id == "WIG":
                # Yahoo's WIG daily endpoint is empty even when hourly quotes
                # exist. Use real Warsaw-session bars, as the dashboard does.
                chunks = []
                cursor = start_day
                stop = end_day + timedelta(days=1)
                while cursor < stop:
                    chunk_end = min(cursor + timedelta(days=59), stop)
                    chunk = ticker_obj.history(start=cursor.isoformat(), end=chunk_end.isoformat(),
                                               interval="60m", auto_adjust=True)
                    if not chunk.empty:
                        chunks.append(chunk)
                    cursor = chunk_end
                history = pd.DataFrame()
                if chunks:
                    hourly = pd.concat(chunks).sort_index()
                    hourly = hourly[~hourly.index.duplicated(keep="last")]
                    if hourly.index.tz is None:
                        hourly.index = hourly.index.tz_localize("Europe/Warsaw")
                    else:
                        hourly.index = hourly.index.tz_convert("Europe/Warsaw")
                    history = hourly.resample("D").agg({
                        "Open": "first", "High": "max", "Low": "min",
                        "Close": "last", "Volume": "sum",
                    }).dropna(subset=["Close"])
            else:
                history = ticker_obj.history(
                    start=start_date, end=(end_day + timedelta(days=1)).isoformat(),
                    interval="1d", auto_adjust=True,
                )
            rows = {}
            for timestamp, row in history.iterrows():
                close = float(row["Close"])
                if not math.isfinite(close) or close <= 0:
                    continue
                rows[timestamp.strftime("%Y-%m-%d")] = {
                    "t": timestamp.strftime("%Y-%m-%d"),
                    "o": float(row["Open"]), "h": float(row["High"]),
                    "l": float(row["Low"]), "c": close,
                    "v": int(row["Volume"]) if pd.notna(row["Volume"]) else 0,
                }
            if rows:
                merged = {row["t"]: row for row in existing.get("daily", [])}
                merged.update(rows)
                result["daily"] = [merged[key] for key in sorted(merged)]
                result["daily_ranges"] = [*existing.get("daily_ranges", []),
                                          {"start": min(rows), "end": max(rows)}]
                result["ticker"] = ticker
        except Exception as exc:
            print(f"{benchmark_id}: daily recap history unavailable: {exc}")
        return result

    CHUNK_DAYS = 59    # Yahoo Finance max per 60m request
    MAX_CHUNKS = 7     # 7 × 59 ≈ 413 days (> 1 year)
    today      = date.today()
    now        = datetime.now(tz=timezone.utc)
    ticker_obj = yf.Ticker(ticker)

    result   = dict(existing)
    daily_ok = (result.get("version", 1) >= 2 and len(result.get("daily", [])) > 100)

    # Incremental vs full rebuild
    if daily_ok:
        last_t   = result["daily"][-1]["t"]
        days_old = (today - datetime.strptime(last_t, "%Y-%m-%d").date()).days
        n_chunks = min(max(1, days_old // CHUNK_DAYS + 2), MAX_CHUNKS)
        print(f"{benchmark_id}: incremental update ({days_old}d old, {n_chunks} chunks)")
    else:
        n_chunks = MAX_CHUNKS
        result   = {**existing, "version": 2}
        print(f"{benchmark_id}: full rebuild ({n_chunks} chunks)")

    # ── Fetch hourly chunks (1-year window) ───────────────────
    chunks = []
    end = now
    for i in range(n_chunks):
        start = end - timedelta(days=CHUNK_DAYS)
        try:
            h = ticker_obj.history(start=start.strftime('%Y-%m-%d'),
                                   end=end.strftime('%Y-%m-%d'),
                                   interval='60m')
            if not h.empty:
                chunks.append(h)
                print(f"  {benchmark_id} chunk {i}: {len(h)} rows")
        except Exception as e:
            print(f"  {benchmark_id} chunk {i} error: {e}")
        end = start - timedelta(days=1)

    if not chunks:
        print(f"{benchmark_id}: no hourly data — using existing cache")
        # Still try to refresh intraday
        try:
            intra_df = ticker_obj.history(period='1d', interval='1m')
            result["intraday"] = _to_ts_rows_plain(intra_df) if not intra_df.empty else []
        except Exception:
            pass
        return result

    recent_df = pd.concat(chunks[::-1])
    recent_df = recent_df[~recent_df.index.duplicated(keep='last')].sort_index()

    # ── Aggregation helpers ───────────────────────────────────
    def _agg_daily(df):
        h = df.copy()
        try:
            h.index = h.index.tz_convert('Europe/Warsaw')
        except Exception:
            h.index = h.index.tz_convert('UTC')
        agg = h.resample('D').agg(
            {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'}
        ).dropna(subset=['Close'])
        return [{'t': idx.strftime('%Y-%m-%d'),
                 'o': round(float(r['Open']),2),  'h': round(float(r['High']),2),
                 'l': round(float(r['Low']),2),   'c': round(float(r['Close']),2),
                 'v': int(r['Volume'] or 0)} for idx, r in agg.iterrows()]

    def _agg_weekly(daily_rows):
        if not daily_rows: return []
        df = pd.DataFrame(daily_rows)
        df['t'] = pd.to_datetime(df['t'])
        agg = df.set_index('t').sort_index().resample('W-MON', closed='left', label='left').agg(
            {'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}
        ).dropna(subset=['c'])
        return [{'t': idx.strftime('%Y-%m-%d'),
                 'o': round(float(r['o']),2), 'h': round(float(r['h']),2),
                 'l': round(float(r['l']),2), 'c': round(float(r['c']),2),
                 'v': int(r['v'] or 0)} for idx, r in agg.iterrows()]

    def _agg_monthly(daily_rows):
        if not daily_rows: return []
        df = pd.DataFrame(daily_rows)
        df['t'] = pd.to_datetime(df['t'])
        agg = df.set_index('t').sort_index().resample('MS').agg(
            {'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}
        ).dropna(subset=['c'])
        return [{'t': idx.strftime('%Y-%m-%d'),
                 'o': round(float(r['o']),2), 'h': round(float(r['h']),2),
                 'l': round(float(r['l']),2), 'c': round(float(r['c']),2),
                 'v': int(r['v'] or 0)} for idx, r in agg.iterrows()]

    # ── Build daily candles ───────────────────────────────────
    new_daily = _agg_daily(recent_df)
    # Keep older daily recap backfills when refreshing hourly dashboard data.
    merged_daily = {row["t"]: row for row in existing.get("daily", [])}
    merged_daily.update({row["t"]: row for row in new_daily})
    result["daily"] = [merged_daily[key] for key in sorted(merged_daily)]

    result["weekly"]  = _agg_weekly(result["daily"])
    result["monthly"] = _agg_monthly(result["daily"])
    print(f"{benchmark_id} daily={len(result['daily'])}, weekly={len(result['weekly'])}, "
          f"monthly={len(result['monthly'])}")

    # ── Hourly (last 60d, unix timestamps) ────────────────────
    cutoff_60d = now - timedelta(days=60)
    result["hourly"] = _to_ts_rows_plain(recent_df[recent_df.index >= cutoff_60d])
    print(f"{benchmark_id} hourly: {len(result['hourly'])} bars")

    # ── Intraday 1m (last trading day — default view) ─────────
    try:
        intra_df = ticker_obj.history(period='1d', interval='1m')
        result["intraday"] = _to_ts_rows_plain(intra_df) if not intra_df.empty else []
    except Exception as e:
        print(f"{benchmark_id} intraday error: {e}")
        result["intraday"] = []
    print(f"{benchmark_id} intraday: {len(result['intraday'])} 1m bars")

    result["version"]  = 2
    result["ticker"]   = ticker
    result["updated"]  = today.isoformat()
    return result


def _serialize_benchmark_history(benchmark_data: dict) -> dict:
    return {
        "daily":    benchmark_data.get("daily", []),
        "weekly":   benchmark_data.get("weekly", []),
        "monthly":  benchmark_data.get("monthly", []),
        "hourly":   benchmark_data.get("hourly", []),
        "intraday": benchmark_data.get("intraday", []),
        "updated":  benchmark_data.get("updated", ""),
    }


def _compute_benchmark_daily_pct(benchmark_data: dict, ticker: str | None = None) -> float | None:
    intraday = benchmark_data.get("intraday", [])
    if len(intraday) >= 2:
        open_price = intraday[0].get("o")
        close_price = intraday[-1].get("c")
        if open_price and close_price:
            return round((close_price - open_price) / open_price * 10000) / 100

    daily = benchmark_data.get("daily", [])
    if len(daily) >= 2:
        prev_close = daily[-2].get("c")
        close_price = daily[-1].get("c")
        if prev_close and close_price:
            return round((close_price - prev_close) / prev_close * 10000) / 100

    if ticker:
        try:
            info = yf.Ticker(ticker).fast_info
            price = info.last_price
            prev = info.previous_close
            if price and prev:
                return round((price - prev) / prev * 10000) / 100
        except Exception as info_err:
            print(f"Daily price lookup failed (non-fatal): {type(info_err).__name__}")
    return None


def _build_market_carousel_entry(benchmark_id: str, benchmark_data: dict, daily_pct: float | None = None) -> dict | None:
    meta = db.BENCHMARKS.get(benchmark_id)
    if not meta:
        return None
    spark_source = benchmark_data.get("intraday") or benchmark_data.get("daily") or []
    sparkline = [
        {"t": point.get("t"), "c": point.get("c")}
        for point in spark_source[-24:]
        if point.get("c") is not None
    ]
    if not sparkline:
        return None
    return {
        "id": benchmark_id,
        "name": meta["name"],
        "exchange": meta["exchange"],
        "dailyPct": daily_pct if daily_pct is not None else _compute_benchmark_daily_pct(benchmark_data),
        "sparkline": sparkline,
    }

def _epoch_seconds(value):
    """Epoch seconds from yfinance metadata (int, or pandas Timestamp in yfinance >= 0.2.x)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value) if value == value else None
    if hasattr(value, "timestamp"):
        try:
            return int(value.timestamp())
        except (TypeError, ValueError, OverflowError):
            return None
    return None


def _regular_session(metadata):
    regular = ((metadata or {}).get("currentTradingPeriod") or {}).get("regular") or {}
    return _epoch_seconds(regular.get("start")), _epoch_seconds(regular.get("end"))


def _to_ts_rows_plain(df):
    """Convert a yfinance DataFrame to [{t, o, h, l, c, v}] with unix timestamps."""
    import pandas as pd
    return [{'t': int(idx.timestamp()),
             'o': round(float(r['Open']),2),  'h': round(float(r['High']),2),
             'l': round(float(r['Low']),2),   'c': round(float(r['Close']),2),
             'v': int(r['Volume'] or 0)}
            for idx, r in df.iterrows() if not pd.isna(r['Close'])]

def fetch_wig_history(existing):
    """Backward-compat wrapper — fetches WIG.WA via the generic benchmark fetcher."""
    return fetch_benchmark_history("WIG", "WIG.WA", existing)

# ── CORS / response helpers ───────────────────────────────────

from decimal import Decimal

import math

class _DecimalEncoder(json.JSONEncoder):
    """DynamoDB returns Decimal for all numeric types — convert to int or float.
    Also converts float NaN/Inf to None so the output is valid JSON."""
    def default(self, o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        return super().default(o)

    @staticmethod
    def _sanitize(obj):
        if isinstance(obj, float):
            return None if (math.isnan(obj) or math.isinf(obj)) else obj
        if isinstance(obj, dict):
            return {k: _DecimalEncoder._sanitize(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [_DecimalEncoder._sanitize(v) for v in obj]
        return obj

def _cors_headers(cache_seconds=0):
    h = {
        "Access-Control-Allow-Origin":  "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization",
        "Access-Control-Allow-Methods": "GET,PUT,POST,DELETE,OPTIONS",
        "Content-Type": "application/json",
    }
    if cache_seconds:
        h["Cache-Control"] = f"public, max-age={cache_seconds}, stale-while-revalidate={cache_seconds * 2}"
    else:
        h["Cache-Control"] = "no-cache, no-store"
    return h

def _resp(status, body, cache_seconds=0):
    try:
        payload = json.dumps(_DecimalEncoder._sanitize(body), cls=_DecimalEncoder)
    except Exception as e:
        print(f"JSON SERIALIZE ERROR: {type(e).__name__}")
        payload = '{"error": "Internal serialization error"}'
        status = 500
    return {"statusCode": status, "headers": _cors_headers(cache_seconds), "body": payload}


# ── RBAC middleware ───────────────────────────────────────────

def _require_role(event: dict, min_role: str = db.ROLE_BASIC) -> tuple[str | None, dict | None]:
    """
    Validate JWT and check the user has at least `min_role`.

    Returns (user_id, None) on success.
    Returns (None, error_response) if auth fails or role is insufficient.

    Usage:
        user_id, err = _require_role(event, db.ROLE_ADVANCED)
        if err: return err
    """
    if event.get("httpMethod") == "OPTIONS":
        return None, _resp(200, {})

    user_id, _, _ = _get_caller_identity(event)
    if not user_id:
        return None, _resp(401, {"error": "Authentication required"})

    if min_role == db.ROLE_BASIC:
        return user_id, None   # any authenticated user is fine

    # For ADVANCED check: look up the role in DynamoDB
    user_role = db.get_user_role(user_id)
    role_rank = {db.ROLE_BASIC: 0, db.ROLE_ADVANCED: 1}
    if role_rank.get(user_role, 0) < role_rank.get(min_role, 99):
        return None, _resp(403, {
            "error":    "Insufficient permissions",
            "required": min_role,
            "current":  user_role,
        })

    return user_id, None

# ── CSV parsing ───────────────────────────────────────────────

def parse_wallet_csv(path):
    holdings = []
    with open(path, encoding="iso-8859-1") as f:
        lines = f.read().strip().split("\n")
    for line in lines[1:]:
        parts = line.split(";")
        name = parts[0].strip()
        if name.startswith("Razem") or not name:
            continue
        def clean(v): return v.strip().replace("\xa0", "").replace("\u00a0", "").replace(" ", "")
        try:
            units = float(clean(parts[6]))
            pv    = float(clean(parts[9]))
            ticker, currency = TICKER_MAP.get(name, (None, "PLN"))
            holdings.append({"name": name, "units": units, "purchaseValue": pv,
                              "ticker": ticker, "currency": currency})
        except (ValueError, IndexError):
            pass
    return holdings

# ── Price fetching ────────────────────────────────────────────

def get_pln_rate(currency, rates_cache, s3_cache):
    if currency == "PLN":
        return 1.0, 1.0
    key = f"FX_{currency}PLN"
    if key in rates_cache:
        return rates_cache[key]
    try:
        info = yf.Ticker(f"{currency}PLN=X").fast_info
        rate = info.last_price
        prev_rate = info.previous_close or rate
        if rate and rate > 0:
            rates_cache[key] = (rate, prev_rate)
            s3_cache[key] = [rate, 0, 0]   # store for fallback
            return rate, prev_rate
    except Exception:
        pass
    # Fallback to cached rate
    if key in s3_cache:
        rate = s3_cache[key][0]
        rates_cache[key] = (rate, rate)
        print(f"  Using cached FX rate {currency}/PLN: {rate}")
        return rate, rate
    return None, None

_QUOTE_CURRENCY_CACHE: dict[str, str] = {}


def _normalize_quote_currency(raw_currency: str | None, ticker_sym: str) -> tuple[str, float]:
    """Return (ISO_CURRENCY, price_divisor) from Yahoo fast_info.currency or ticker suffix."""
    raw = str(raw_currency or "").strip()
    if raw == "GBp" or raw == "GBX":
        return "GBP", 100.0
    if raw == "ZAc":
        return "ZAR", 100.0
    if raw:
        return raw.upper(), 1.0
    return portfolios._infer_market_currency(ticker_sym, "PLN"), 1.0


def _read_yf_quote_fields(yf_ticker, symbol_for_currency):
    info = yf_ticker.fast_info
    price = getattr(info, 'last_price', None)
    prev_close = getattr(info, 'previous_close', None)
    open_price = getattr(info, 'open', None)
    quote_currency, price_divisor = _normalize_quote_currency(getattr(info, 'currency', None), symbol_for_currency)
    if price is not None and price_divisor != 1.0:
        price = price / price_divisor
    if prev_close is not None and price_divisor != 1.0:
        prev_close = prev_close / price_divisor
    if open_price is not None and price_divisor != 1.0:
        open_price = open_price / price_divisor
    return info, price, prev_close, open_price, quote_currency


def fetch_ticker_data(ticker_sym, include_bars=True, bars_cache=None):
    t = yf.Ticker(ticker_sym)
    h5d = None
    info = None
    price = prev_close = open_price = None
    quote_currency = portfolios._infer_market_currency(ticker_sym, "PLN")
    try:
        info, price, prev_close, open_price, quote_currency = _read_yf_quote_fields(t, ticker_sym)
    except Exception as fi_err:
        print(f"Price fast_info error: {type(fi_err).__name__}")

    # Robust fallback to history if fast_info missing price or prev_close
    if price is None or prev_close is None or price <= 0:
        try:
            h5d = t.history(period="5d")
            if not h5d.empty:
                closes = h5d['Close'].dropna().tolist()
                opens = h5d['Open'].dropna().tolist() if 'Open' in h5d else []
                if closes:
                    price = float(closes[-1])
                    if len(closes) >= 2:
                        prev_close = float(closes[-2])
                    else:
                        prev_close = price
                if opens and open_price is None:
                    open_price = float(opens[-1])
        except Exception as h_err:
            print(f"Price history fallback error: {type(h_err).__name__}")

    # If ISIN-prefixed stub or dead ticker has no data, resolve via generic ticker_resolver (OpenFIGI + S3 cache)
    if price is None or prev_close is None or price <= 0:
        fallback_sym, fallback_curr_hint = ticker_resolver.resolve_live_symbol(ticker_sym)
        if not fallback_sym or fallback_sym == ticker_sym:
            fallback_sym = _resolve_isin_fallback_symbol(ticker_sym)
            fallback_curr_hint = None
        if fallback_sym and fallback_sym != ticker_sym:
            try:
                fb_t = yf.Ticker(fallback_sym)
                fb_info, fb_price, fb_prev, fb_open, fb_curr = _read_yf_quote_fields(fb_t, fallback_sym)
                if fallback_curr_hint and (not fb_curr or fb_curr == "PLN"):
                    fb_curr = fallback_curr_hint
                if fb_price is None or fb_prev is None or fb_price <= 0:
                    fb_h5d = fb_t.history(period="5d")
                    if not fb_h5d.empty:
                        closes = fb_h5d['Close'].dropna().tolist()
                        opens = fb_h5d['Open'].dropna().tolist() if 'Open' in fb_h5d else []
                        if closes:
                            fb_price = float(closes[-1])
                            fb_prev = float(closes[-2]) if len(closes) >= 2 else fb_price
                        if opens and fb_open is None:
                            fb_open = float(opens[-1])
                if fb_price and fb_price > 0:
                    t = fb_t
                    info, price, prev_close, open_price, quote_currency = fb_info, fb_price, fb_prev, fb_open, fb_curr
            except Exception as fb_err:
                print(f"Price symbol fallback error: {type(fb_err).__name__}")

    _QUOTE_CURRENCY_CACHE[str(ticker_sym).upper()] = quote_currency

    if not price or price <= 0:
        raise ValueError(f"Unable to resolve valid price for {ticker_sym}")

    daily_pct = round(((price - prev_close) / prev_close) * 100, 2) if (prev_close and prev_close > 0) else 0.0
    intraday_pct = round(((price - open_price) / open_price) * 100, 2) if (open_price and open_price > 0) else daily_pct

    today_bars = []
    year_bars  = []
    ytd_pct = 0.0

    if include_bars:
        now_ts   = _time.time()
        today_str = date.today().isoformat()
        cached   = (bars_cache or {}).get(ticker_sym)

        # todayBars: use S3 cache if < 3 minutes stale, else re-fetch from yfinance
        bars_from_cache = bool(cached and cached.get('intradayBaseline') and
                               cached.get('comparisonBars') and now_ts - cached.get('ts', 0) < 180)
        if bars_from_cache:
            today_bars = list(cached.get('todayBars', []))
            comparison_bars = list(cached.get('comparisonBars', []))
            intraday_baseline = cached.get('intradayBaseline')
            print(f"Intraday bars from cache ({len(today_bars)} points)")
        else:
            intraday_baseline = None
            comparison_bars = []
            try:
                intra = t.history(period='2d', interval='1m')
                latest_date = intra.index[-1].date() if not intra.empty else None
                for ts, row in intra.iterrows():
                    c = row['Close']
                    if c and c == c:
                        point = [int(ts.timestamp() * 1000), round(float(c), 4)]
                        comparison_bars.append(point)
                        if ts.date() == latest_date:
                            today_bars.append(point)
                if today_bars:
                    latest = intra.loc[intra.index.date == latest_date]
                    first = latest.loc[latest['Close'].notna()].iloc[0]
                    session_start, _ = _regular_session(t.history_metadata)
                    intraday_baseline = {
                        "openTime": today_bars[0][0],
                        "openPrice": float(first['Open']),
                        "previousClose": float(prev_close) if prev_close else None,
                        "sessionStart": session_start * 1000 if session_start is not None else None,
                    }
            except Exception as bars_err:
                print(f"Intraday bars unavailable: {type(bars_err).__name__}")

        if bars_cache is not None:
            bars_cache[ticker_sym] = {
                **(cached or {}),
                "intradayBaseline": intraday_baseline,
                "comparisonBars": comparison_bars,
                "ts": cached['ts'] if bars_from_cache else now_ts,
            }

        # yearBars: valid for the entire calendar day — re-fetch only on a new trading day
        if cached and cached.get('date') == today_str:
            year_bars = list(cached.get('yearBars', []))
            ytd_pct   = cached.get('ytdPct', 0.0)
            print(f"Year bars from cache ({len(year_bars)} points)")
        else:
            try:
                hist = t.history(period='1y', interval='1wk')
                for ts, row in hist.iterrows():
                    c = row['Close']
                    if c and c == c:
                        year_bars.append([int(ts.timestamp() * 1000), round(float(c), 4)])
                if year_bars:
                    ytd_pct = round(((price - year_bars[0][1]) / year_bars[0][1]) * 100, 2)
            except Exception:
                ytd_pct = 0.0

        # Intraday bars retain their exchange timestamps; live quotes are not candles.
        now_ms = int(now_ts * 1000)
        if year_bars:
            year_bars[-1] = [now_ms, round(price, 4)]
        else:
            year_bars.append([now_ms, round(price, 4)])

    vol = getattr(info, 'last_volume', None)
    avg_vol = getattr(info, 'ten_day_average_volume', None) or getattr(info, 'three_month_average_volume', None)
    tz = getattr(info, 'timezone', None)

    # Fallback volume from history if fast_info missing volume
    if (vol is None or vol <= 0) and h5d is not None and not h5d.empty and 'Volume' in h5d:
        try:
            vols = h5d['Volume'].dropna().tolist()
            if vols:
                vol = int(vols[-1])
        except Exception:
            pass

    vol_val = int(vol) if (vol is not None and vol == vol and not math.isnan(vol)) else 0
    avg_vol_val = int(avg_vol) if (avg_vol is not None and avg_vol == avg_vol and not math.isnan(avg_vol)) else 0

    return price, daily_pct, intraday_pct, ytd_pct, today_bars, year_bars, vol_val, avg_vol_val, tz


def _prefetch_prices_parallel(
    unique_tickers: set,
    include_bars: bool,
    s3_cache: dict,
    price_cache: dict,
    bars_cache: dict | None = None,
):
    """
    Fetch prices (and optionally bars) for all tickers concurrently.
    Populates price_cache and s3_cache in-place; does not re-fetch tickers
    that are already in price_cache.
    """
    needed = [t for t in unique_tickers if t and t not in price_cache]
    if not needed:
        return

    def _fetch_one(ticker):
        try:
            result = fetch_ticker_data(ticker, include_bars=include_bars, bars_cache=bars_cache)
            if result[0] and result[0] > 0:
                return ticker, result
        except Exception as e:
            print(f"Parallel price fetch failed: {type(e).__name__}")
        # Fall back to S3 price cache
        if ticker in s3_cache:
            c = s3_cache[ticker]
            v = c[5] if len(c) > 5 else 0
            av = c[6] if len(c) > 6 else 0
            tz = c[7] if len(c) > 7 else None
            qc = c[8] if len(c) > 8 and c[8] else portfolios._infer_market_currency(ticker, "PLN")
            _QUOTE_CURRENCY_CACHE[str(ticker).upper()] = qc
            return ticker, (c[0], c[1], c[1], c[2], [], [], v, av, tz)  # (price, daily, intraday=daily, ytd, [], [], vol, avgVol, tz)
        return ticker, None

    workers = min(len(needed), 10)
    print(f"Parallel price fetch: {len(needed)} tickers, {workers} workers")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for ticker, result in pool.map(_fetch_one, needed):
            if result:
                price_cache[ticker] = result
                qc = _QUOTE_CURRENCY_CACHE.get(str(ticker).upper()) or portfolios._infer_market_currency(ticker, "PLN")
                s3_cache[ticker]    = [result[0], result[1], result[3], [], [], result[6], result[7], result[8], qc]


def _compute_benchmark_intraday_pct(ticker: str) -> float | None:
    """Intraday benchmark % change: today's open → current price, via fast_info."""
    try:
        info = yf.Ticker(ticker).fast_info
        price  = getattr(info, 'last_price', None)
        open_p = getattr(info, 'open', None)
        if price and open_p:
            return round((price - open_p) / open_p * 10000) / 100
        prev = getattr(info, 'previous_close', None)
        if price and prev:
            return round((price - prev) / prev * 10000) / 100
    except Exception as e:
        print(f"Intraday price lookup failed (non-fatal): {type(e).__name__}")
    return None

# ── Wallet computation ────────────────────────────────────────

def compute_wallet(user_id, portfolio_id, holdings, price_cache, rates_cache, s3_cache, include_bars=True, use_intraday=False, bars_cache=None):
    results = []
    for h in holdings:
        entry = dict(h)
        if h["ticker"] is None:
            entry.update({"currentValue": h["purchaseValue"], "pricePLN": 1.0,
                          "priceOriginal": 1.0, "priceOriginalCurrency": "PLN",
                          "dailyChangePct": 0.0, "ytdChangePct": 0.0,
                          "profit": 0.0, "returnPct": 0.0, "dailyChangePLN": 0.0, "pct": 0,
                          "volume": 0, "avgVolume": 0, "volumeTz": None})
            results.append(entry)
            continue
        try:
            if h["ticker"] not in price_cache:
                try:
                    price, daily_pct, intraday_pct, ytd_pct, today_bars, year_bars, vol_val, avg_vol_val, tz = fetch_ticker_data(
                        h["ticker"],
                        include_bars=include_bars,
                        bars_cache=bars_cache
                    )
                    if price and price > 0:
                        price_cache[h["ticker"]] = (price, daily_pct, intraday_pct, ytd_pct, today_bars, year_bars, vol_val, avg_vol_val, tz)
                        qc = _QUOTE_CURRENCY_CACHE.get(str(h["ticker"]).upper()) or portfolios._infer_market_currency(h["ticker"], h.get("currency", "PLN"))
                        s3_cache[h["ticker"]] = [price, daily_pct, ytd_pct, [], [], vol_val, avg_vol_val, tz, qc]  # don't cache bar data in S3
                        print("Live price resolved")
                    else:
                        raise ValueError("zero/null price")
                except Exception as fetch_err:
                    if h["ticker"] in s3_cache:
                        cached = s3_cache[h["ticker"]]
                        v = cached[5] if len(cached) > 5 else 0
                        av = cached[6] if len(cached) > 6 else 0
                        tz = cached[7] if len(cached) > 7 else None
                        qc = cached[8] if len(cached) > 8 and cached[8] else portfolios._infer_market_currency(h["ticker"], h.get("currency", "PLN"))
                        _QUOTE_CURRENCY_CACHE[str(h["ticker"]).upper()] = qc
                        # Use daily_pct as intraday fallback when coming from S3 cache
                        price_cache[h["ticker"]] = (cached[0], cached[1], cached[1], cached[2], [], [], v, av, tz)
                        print(f"Using cached price after live fetch failed: {type(fetch_err).__name__}")
                    else:
                        fb_price = 1.0
                        if h.get("purchaseValue") and h.get("units"):
                            try:
                                fb_price = float(h["purchaseValue"]) / float(h["units"])
                            except Exception:
                                fb_price = 1.0
                        _QUOTE_CURRENCY_CACHE[str(h["ticker"]).upper()] = "PLN"
                        price_cache[h["ticker"]] = (fb_price, 0.0, 0.0, 0.0, [], [], 0, 0, None)
                        print(f"Price unavailable; using fallback: {type(fetch_err).__name__}")

            price, daily_pct, intraday_pct, ytd_pct, today_bars, year_bars, vol_val, avg_vol_val, tz = price_cache[h["ticker"]]
            if not include_bars:
                today_bars = []
                year_bars = []
            market_currency = (
                _QUOTE_CURRENCY_CACHE.get(str(h["ticker"]).upper())
                or portfolios._infer_market_currency(h["ticker"], h.get("currency", "PLN"))
            )
            rate, prev_rate = get_pln_rate(market_currency, rates_cache, s3_cache)
            if rate is None:
                print("FX rate unavailable; skipping holding")
                results.append(entry)
                continue

            price_pln = price * rate
            cv = round(h["units"] * price_pln, 2)
            profit = round(cv - h["purchaseValue"], 2)
            ret_pct = round((profit / h["purchaseValue"]) * 100, 2) if h["purchaseValue"] else 0
            # Gauge / commentary use intraday (open→current); P/L cards use daily (prev-close→current)
            gauge_pct = intraday_pct if use_intraday else daily_pct
            # Daily PLN change accounts for both stock price AND FX rate movements.
            # Previous value = units × prev_stock_price × prev_fx_rate
            prev_price = price / (1 + gauge_pct / 100) if gauge_pct != 0 else price
            prev_cv = round(h["units"] * prev_price * prev_rate, 2)
            daily_pln = round(cv - prev_cv, 2)

            entry.update({"currentValue": cv, "profit": profit, "returnPct": ret_pct,
                          "pricePLN": round(price_pln, 2), "priceOriginal": round(price, 2),
                          "priceOriginalCurrency": market_currency,
                          "dailyChangePct": gauge_pct, "ytdChangePct": ytd_pct,
                          "dailyChangePLN": daily_pln, "pct": 0,
                          "todayBars": today_bars, "yearBars": year_bars,
                          "comparisonBars": (bars_cache or {}).get(h["ticker"], {}).get("comparisonBars", []) if include_bars else [],
                          "intradayBaseline": (bars_cache or {}).get(h["ticker"], {}).get("intradayBaseline"),
                          "intradayFxRate": rate,
                          "volume": vol_val, "avgVolume": avg_vol_val, "volumeTz": tz})
            results.append(entry)
        except Exception as e:
            print(f"Holding valuation error: {type(e).__name__}")
            results.append(entry)

    total = sum(r.get("currentValue", 0) for r in results)
    
    # Calculate total daily change by summing up individual holding daily changes.
    # This ensures perfect consistency with the "Today's Movers" table.
    total_daily_pln = sum(r.get("dailyChangePLN", 0) for r in results)

    for r in results:
        r["pct"] = round((r.get("currentValue", 0) / total) * 100, 2) if total else 0

    total_daily_pln = round(total_daily_pln, 2)
    total_prev = total - total_daily_pln
    total_daily_pct = round((total_daily_pln / total_prev) * 100, 2) if total_prev else 0.0

    return results, round(total, 2), total_daily_pln, total_daily_pct

# ── Widget endpoint ───────────────────────────────────────────
# Reads only from the S3 price cache written by /prices — no live yfinance
# calls, no WIG fetch. Responds in ~50 ms. Payload ~200 bytes.
# Cache-Control: 15 min so CloudFront/CDN serve it without hitting Lambda.

WIDGET_CACHE_KEY = "widget-cache.json"
WIDGET_TTL_SECS  = 900   # 15 minutes — matches iOS widget minimum refresh

def load_widget_cache():
    """Return the last widget snapshot stored by save_widget_cache()."""
    if not CACHE_BUCKET:
        return None
    try:
        s3  = boto3.client("s3")
        obj = s3.get_object(Bucket=CACHE_BUCKET, Key=WIDGET_CACHE_KEY)
        return json.loads(obj["Body"].read())
    except Exception:
        return None

def save_widget_cache(payload):
    """Persist the widget snapshot to S3 after a successful /prices run."""
    if not CACHE_BUCKET:
        return
    try:
        s3 = boto3.client("s3")
        s3.put_object(
            Bucket=CACHE_BUCKET,
            Key=WIDGET_CACHE_KEY,
            Body=json.dumps(payload),
            ContentType="application/json",
        )
        print("Widget cache saved.")
    except Exception as e:
        print(f"Widget cache save failed: {e}")

def build_widget_payload(s3_cache, wallets_data, wig_daily_pct):
    """
    Build the minimal widget JSON from a freshly computed wallets_data dict.
    Called after a successful /prices run so the payload is always current.
    """
    emerytura = wallets_data.get("Emerytura", {})
    holdings  = emerytura.get("holdings", [])

    # Find top gainer and top loser among holdings with a live price
    priced = [h for h in holdings if h.get("dailyChangePct") is not None
              and h.get("currentValue", 0) > 0]

    top = max(priced, key=lambda h: h["dailyChangePct"], default=None)
    bot = min(priced, key=lambda h: h["dailyChangePct"], default=None)

    def short_name(full):
        # Strip parenthetical ticker suffix: "XTB" → "XTB", "CDPROJEKT (CDR)" → "CDPROJEKT"
        return full.split("(")[0].strip()

    payload = {
        "ts":    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": emerytura.get("total", 0),
        "daily": {
            "pln": emerytura.get("dailyPLN", 0),
            "pct": emerytura.get("dailyPct", 0),
        },
        "wig":   {"pct": wig_daily_pct},
        "top":   {"name": short_name(top["name"]), "pct": top["dailyChangePct"]} if top else None,
        "bot":   {"name": short_name(bot["name"]), "pct": bot["dailyChangePct"]} if bot else None,
    }
    return payload

def widget_handler(event):
    """Handle GET /widget — returns ultra-lightweight portfolio snapshot."""
    if event.get("httpMethod") == "OPTIONS":
        return _resp(200, {})

    # 1. Try serving from the in-S3 widget cache (written by the last /prices run)
    cached = load_widget_cache()
    if cached:
        # Attach staleness flag so the widget can show "stale" indicator
        ts = cached.get("ts", "")
        try:
            age_s = int((datetime.now(timezone.utc) -
                         datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
                         .replace(tzinfo=timezone.utc)).total_seconds())
        except Exception:
            age_s = 0
        cached["stale"] = age_s > WIDGET_TTL_SECS * 2
        print(f"Widget: serving cached snapshot ({age_s}s old)")
        return _resp(200, cached, cache_seconds=WIDGET_TTL_SECS)

    # 2. No widget cache yet — fall back to computing from the price cache
    #    (lightweight: no yfinance, just CSV + S3 cache math)
    print("Widget: no widget cache, computing from price cache")
    try:
        with observe_stage("/widget", event.get("httpMethod", "GET"), "price_cache_load"):
            s3_cache = load_s3_cache()
        price_cache = {}
        rates_cache = {}
        wallets_data = {}
        for wallet_name, csv_path in WALLETS.items():
            holdings = parse_wallet_csv(csv_path)
            results, total, daily_pln, daily_pct = compute_wallet(
                None, wallet_name,
                holdings, price_cache, rates_cache, s3_cache
            )
            wallets_data[wallet_name] = {
                "holdings": results,
                "total":    total,
                "dailyPLN": daily_pln,
                "dailyPct": daily_pct,
            }
        payload = build_widget_payload(s3_cache, wallets_data, None)
        payload["stale"] = True
        return _resp(200, payload, cache_seconds=WIDGET_TTL_SECS)
    except Exception as e:
        print(f"Widget fallback error: {e}")
        return _resp(503, {"error": "widget data unavailable"})


# ── JWT / Cognito helpers ─────────────────────────────────────

def _decode_jwt_payload(token: str) -> dict:
    """Decode the JWT payload without verifying the signature.
    Signature is already verified by API Gateway's Cognito authorizer
    (or we trust the Authorization header from the frontend).
    For production, add a Cognito authorizer to API Gateway."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return {}
        # Base64url → bytes → JSON
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = base64.urlsafe_b64decode(padded)
        return json.loads(payload)
    except Exception as e:
        print(f"JWT decode error: {e}")
        return {}


def _get_caller_identity(event: dict) -> tuple[str, str, str]:
    """
    Extract (user_id, email, nickname) from the Authorization header.
    user_id  = Cognito 'sub' claim
    email    = 'email' claim
    nickname = 'nickname' claim (or empty string)
    Returns ("", "", "") if the token is missing or malformed.
    """
    auth_header = (event.get("headers") or {}).get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return "", "", ""
    token = auth_header[7:]
    payload = _decode_jwt_payload(token)
    user_id  = payload.get("sub", "")
    email    = payload.get("email", "")
    nickname = payload.get("nickname", payload.get("cognito:username", ""))
    return user_id, email, nickname


# ── Profile route handlers ────────────────────────────────────

ALLOWED_SETTINGS_KEYS = {
    "theme", "currency", "defaultWallet", "notifications",
    "emailNotifications", "notificationEmails", "hideCashInNotifications", "benchmark", "roastIntensity"
}


def benchmark_returns_handler(event: dict) -> dict:
    """GET /benchmark-returns — return stored monthly returns for a benchmark."""
    if event.get("httpMethod") == "OPTIONS":
        return _resp(200, {})

    bid = db.DEFAULT_BENCHMARK
    try:
        raw_bid = str(_query_value(event, "benchmarkId", "") or "").strip().upper()
        if raw_bid and raw_bid in db.BENCHMARKS:
            bid = raw_bid
        from_m = str(_query_value(event, "from", "2020-01") or "2020-01").strip()

        # Public market benchmark data — authenticate if credentials present, but gracefully allow
        user_id, err = _require_role(event, db.ROLE_BASIC)
        if err and not user_id:
            pass

        import benchmark_returns as br

        def _safe_float(val, default=0.0):
            if val is None:
                return default
            try:
                return float(val)
            except (ValueError, TypeError):
                return default

        items = br.list_monthly_returns(bid, from_ym=from_m) or []
        out = [
            {
                "month":      i.get("month"),
                "returnPct":  _safe_float(i.get("returnPct")),
                "openPrice":  _safe_float(i.get("openPrice")),
                "closePrice": _safe_float(i.get("closePrice")),
            }
            for i in items
            if isinstance(i, dict) and i.get("month")
        ]
        return _resp(200, {"benchmarkId": bid, "returns": out}, cache_seconds=60)
    except Exception as exc:
        # Keep dashboard flows alive even if benchmark storage is unavailable.
        print(f"benchmark_returns_handler fallback for {bid}: {exc}")
        return _resp(200, {"benchmarkId": bid, "returns": []})


def benchmarks_handler(event: dict) -> dict:
    """GET /benchmarks — return the full benchmark registry."""
    if event.get("httpMethod") == "OPTIONS":
        return _resp(200, {})
    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err
    return _resp(200, {
        "benchmarks": list(db.BENCHMARKS.values()),
        "default":    db.DEFAULT_BENCHMARK,
    })


def profile_handler(event: dict) -> dict:
    """Handle GET / PUT / DELETE /profile"""
    method = event.get("httpMethod", "GET")

    if method == "OPTIONS":
        return _resp(200, {})

    user_id, email, nickname = _get_caller_identity(event)
    if not user_id:
        return _resp(401, {"error": "Missing or invalid Authorization header"})

    # ── GET /profile ─────────────────────────────────────────
    if method == "GET":
        profile = db.get_or_create_user(user_id, email, nickname)
        return _resp(200, profile)

    # ── PUT /profile ─────────────────────────────────────────
    if method == "PUT":
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _resp(400, {"error": "Invalid JSON body"})

        updates = {}

        if "nickname" in body:
            nick = str(body["nickname"]).strip()[:40]
            if nick:
                updates["nickname"] = nick

        if "settings" in body and isinstance(body["settings"], dict):
            # Merge with existing — only accept known keys
            current = db.get_user(user_id) or {}
            merged  = dict(current.get("settings") or db._default_settings())
            for k, v in body["settings"].items():
                if k in ALLOWED_SETTINGS_KEYS:
                    if k == "roastIntensity" and v not in ("gentle", "sarcastic", "brutal", "degen"):
                        continue
                    if k in ("emailNotifications", "notifications"):
                        val = bool(v)
                        merged["emailNotifications"] = val
                        merged["notifications"] = val
                        continue
                    if k == "hideCashInNotifications":
                        merged[k] = bool(v)
                        continue
                    if k == "notificationEmails":
                        if not isinstance(v, list):
                            continue
                        clean_emails = []
                        for item in v:
                            if isinstance(item, str):
                                s = item.strip().lower()
                                if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", s) and s not in clean_emails:
                                    clean_emails.append(s)
                        merged[k] = clean_emails
                        continue
                    merged[k] = v
            updates["settings"] = merged

        if "portfolioMeta" in body and isinstance(body["portfolioMeta"], dict):
            updates["portfolioMeta"] = body["portfolioMeta"]

        if not updates:
            return _resp(400, {"error": "No valid fields to update"})

        try:
            updated = db.update_user(user_id, updates)
            return _resp(200, updated)
        except ValueError as e:
            return _resp(400, {"error": str(e)})
        except Exception as e:
            print(f"Profile update error: {type(e).__name__}")
            return _resp(500, {"error": "Failed to update profile"})

    # ── DELETE /profile ───────────────────────────────────────
    if method == "DELETE":
        deleted = db.delete_user(user_id)
        if deleted:
            return _resp(200, {"message": "Profile deleted"})
        return _resp(404, {"error": "Profile not found"})

    return _resp(405, {"error": f"Method {method} not allowed"})


# ── TFI fund lookup handler ──────────────────────────────────

def tfi_lookup_handler(event: dict) -> dict:
    """
    GET /tfi/lookup?code=PCS21
    Scrapes bankier.pl for the fund name and last close NAV.
    Returns: { code, name, nav, navDate }
    """
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return _resp(200, {})
    if method != "GET":
        return _resp(405, {"error": "Method not allowed"})

    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err

    code = ((event.get("queryStringParameters") or {}).get("code", "")).strip().upper()
    if not code or len(code) > 20 or not re.match(r'^[A-Z0-9]+$', code):
        return _resp(400, {"error": "Invalid fund code — use the bankier.pl code, e.g. PCS21"})

    url = f"https://www.bankier.pl/fundusze/notowania/{code}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; investment-history-bot/1.0)",
        "Accept-Language": "pl-PL,pl;q=0.9",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read().decode("utf-8", errors="replace")
    except urllib.request.HTTPError as e:
        if e.code == 404:
            return _resp(404, {"error": f"Fund code '{code}' not found on bankier.pl"})
        return _resp(502, {"error": f"bankier.pl error: {e.code}"})
    except Exception as e:
        return _resp(502, {"error": f"Failed to fetch bankier.pl: {e}"})

    # Fund name from <h1>
    name_m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.DOTALL)
    name = re.sub(r'<[^>]+>', '', name_m.group(1)).strip() if name_m else code

    # Last close NAV: <span class="a-quote-item -value">179,16\xa0PLN</span>
    price_m = re.search(
        r'a-quote-item\s+-value">([\d\s]+[,\.]\d{2})\s*(?:\xa0)?PLN', html
    )
    if not price_m:
        return _resp(404, {"error": f"Could not parse NAV for '{code}' — the page structure may have changed"})

    nav = float(
        price_m.group(1).replace("\xa0", "").replace(" ", "").replace(",", ".")
    )

    # Date near the price block
    pos = html.find("a-quote-item")
    date_m = re.search(r'(\d{2}\.\d{2}\.\d{4})', html[max(0, pos - 500):pos + 500])
    nav_date = date_m.group(1) if date_m else None

    return _resp(200, {"code": code, "name": name, "nav": nav, "navDate": nav_date})


# ── Ticker & ISIN search handler ─────────────────────────────

_ISIN_DIRECTORY = {
    "PLOPTTC00011": {"symbol": "CDR.WA",  "name": "CD Projekt S.A.",                          "exchange": "WSE",    "type": "Equity"},
    "PLXTRDM00011": {"symbol": "XTB.WA",  "name": "XTB S.A.",                                 "exchange": "WSE",    "type": "Equity"},
    "PLKGHM000017": {"symbol": "KGH.WA",  "name": "KGHM Polska Miedź S.A.",                   "exchange": "WSE",    "type": "Equity"},
    "PLPKN0000018": {"symbol": "PKN.WA",  "name": "ORLEN S.A.",                               "exchange": "WSE",    "type": "Equity"},
    "PLPKO0000016": {"symbol": "PKO.WA",  "name": "PKO Bank Polski S.A.",                     "exchange": "WSE",    "type": "Equity"},
    "PLPZU0000011": {"symbol": "PZU.WA",  "name": "PZU S.A.",                                 "exchange": "WSE",    "type": "Equity"},
    "PLPEKAO00016": {"symbol": "PEO.WA",  "name": "Bank Pekao S.A.",                          "exchange": "WSE",    "type": "Equity"},
    "PLDINPL00011": {"symbol": "DNP.WA",  "name": "Dino Polska S.A.",                         "exchange": "WSE",    "type": "Equity"},
    "PLLPP0000011": {"symbol": "LPP.WA",  "name": "LPP S.A.",                                 "exchange": "WSE",    "type": "Equity"},
    "LU2237380790": {"symbol": "ALE.WA",  "name": "Allegro.eu S.A.",                          "exchange": "WSE",    "type": "Equity"},
    "NL0015000AU7": {"symbol": "PCO.WA",  "name": "Pepco Group N.V.",                         "exchange": "WSE",    "type": "Equity"},
    "PLALIOR00045": {"symbol": "ALR.WA",  "name": "Alior Bank S.A.",                          "exchange": "WSE",    "type": "Equity"},
    "PLKRK0000010": {"symbol": "KRU.WA",  "name": "KRUK S.A.",                                "exchange": "WSE",    "type": "Equity"},
    "PLBZ00000044": {"symbol": "SPL.WA",  "name": "Santander Bank Polska S.A.",               "exchange": "WSE",    "type": "Equity"},
    "PLMBANK00012": {"symbol": "MBK.WA",  "name": "mBank S.A.",                               "exchange": "WSE",    "type": "Equity"},
    "PLBUDMX00013": {"symbol": "BDX.WA",  "name": "Budimex S.A.",                             "exchange": "WSE",    "type": "Equity"},
    "PLSOFTB00016": {"symbol": "ACP.WA",  "name": "Asseco Poland S.A.",                       "exchange": "WSE",    "type": "Equity"},
    "PLPGER000010": {"symbol": "PGE.WA",  "name": "PGE Polska Grupa Energetyczna S.A.",       "exchange": "WSE",    "type": "Equity"},
    "PLTLKPL00017": {"symbol": "OPL.WA",  "name": "Orange Polska S.A.",                       "exchange": "WSE",    "type": "Equity"},
    "PLCYFR000011": {"symbol": "CPS.WA",  "name": "Cyfrowy Polsat S.A.",                      "exchange": "WSE",    "type": "Equity"},
    "PLJSW0000015": {"symbol": "JSW.WA",  "name": "Jastrzębska Spółka Węglowa S.A.",          "exchange": "WSE",    "type": "Equity"},
    "PLTAURN00011": {"symbol": "TPE.WA",  "name": "TAURON Polska Energia S.A.",               "exchange": "WSE",    "type": "Equity"},
    "PLENEA000013": {"symbol": "ENA.WA",  "name": "Enea S.A.",                                "exchange": "WSE",    "type": "Equity"},
    "PLENERG00022": {"symbol": "ENG.WA",  "name": "Energa S.A.",                              "exchange": "WSE",    "type": "Equity"},
    "PLKETY000011": {"symbol": "KTY.WA",  "name": "Grupa Kęty S.A.",                          "exchange": "WSE",    "type": "Equity"},
    "PLINTCS00010": {"symbol": "CAR.WA",  "name": "Inter Cars S.A.",                          "exchange": "WSE",    "type": "Equity"},
    "PLBENEF00018": {"symbol": "BFT.WA",  "name": "Benefit Systems S.A.",                     "exchange": "WSE",    "type": "Equity"},
    "PLCCC0000016": {"symbol": "CCC.WA",  "name": "CCC S.A.",                                 "exchange": "WSE",    "type": "Equity"},
    "PL11BTS00015": {"symbol": "11B.WA",  "name": "11 bit studios S.A.",                      "exchange": "WSE",    "type": "Equity"},
    "PLMOBRK00013": {"symbol": "MBR.WA",  "name": "Mo-BRUK S.A.",                             "exchange": "WSE",    "type": "Equity"},
    "PLRNBWT00031": {"symbol": "RBW.WA",  "name": "Rainbow Tours S.A.",                       "exchange": "WSE",    "type": "Equity"},
    "PLCRTCH00018": {"symbol": "CRI.WA",  "name": "Creotech Instruments S.A.",                "exchange": "WSE",    "type": "Equity"},
    "PLARTFX00018": {"symbol": "ART.WA",  "name": "Artifex Mundi S.A.",                       "exchange": "WSE",    "type": "Equity"},
    "PLCNTSL00014": {"symbol": "COG.WA",  "name": "Cognor Holding S.A.",                      "exchange": "WSE",    "type": "Equity"},
    "PLMSTSD00019": {"symbol": "PXM.WA",  "name": "Polimex Mostostal S.A.",                   "exchange": "WSE",    "type": "Equity"},
    "PLGPW0000017": {"symbol": "GPW.WA",  "name": "GPW S.A.",                                 "exchange": "WSE",    "type": "Equity"},
    "PLBSK0000017": {"symbol": "ING.WA",  "name": "ING Bank Śląski S.A.",                     "exchange": "WSE",    "type": "Equity"},
    "PLBIG0000016": {"symbol": "MIL.WA",  "name": "Bank Millennium S.A.",                     "exchange": "WSE",    "type": "Equity"},
    "PLBGZ0000010": {"symbol": "BNP.WA",  "name": "BNP Paribas Bank Polska S.A.",             "exchange": "WSE",    "type": "Equity"},
    "PLBH00000012": {"symbol": "BHW.WA",  "name": "Bank Handlowy w Warszawie S.A.",           "exchange": "WSE",    "type": "Equity"},
    "PLDOMDV00010": {"symbol": "DOM.WA",  "name": "Dom Development S.A.",                     "exchange": "WSE",    "type": "Equity"},
    "PLLCCRP00017": {"symbol": "DVL.WA",  "name": "Develia S.A.",                             "exchange": "WSE",    "type": "Equity"},
    "PLATAL000046": {"symbol": "1AT.WA",  "name": "Atal S.A.",                                "exchange": "WSE",    "type": "Equity"},
    "PLLVTSF00010": {"symbol": "TXT.WA",  "name": "Text S.A.",                                "exchange": "WSE",    "type": "Equity"},
    "PLWRTPL00027": {"symbol": "WPL.WA",  "name": "Wirtualna Polska Holding S.A.",            "exchange": "WSE",    "type": "Equity"},
    "PLSNKTK00019": {"symbol": "SNT.WA",  "name": "Synektik S.A.",                            "exchange": "WSE",    "type": "Equity"},
    "PLSLVCR00029": {"symbol": "SLV.WA",  "name": "Selvita S.A.",                             "exchange": "WSE",    "type": "Equity"},
    "PLSELVA00018": {"symbol": "RVU.WA",  "name": "Ryvu Therapeutics S.A.",                   "exchange": "WSE",    "type": "Equity"},
    "PLCLNPH00015": {"symbol": "CLN.WA",  "name": "Celon Pharma S.A.",                        "exchange": "WSE",    "type": "Equity"},
    "PLTSQGM00016": {"symbol": "TEN.WA",  "name": "Ten Square Games S.A.",                    "exchange": "WSE",    "type": "Equity"},
    "PLPLAYW00015": {"symbol": "PLW.WA",  "name": "PlayWay S.A.",                             "exchange": "WSE",    "type": "Equity"},
    "PLCTINT00018": {"symbol": "CIG.WA",  "name": "CI Games S.E.",                            "exchange": "WSE",    "type": "Equity"},
    "US44853H1086": {"symbol": "HUG.WA",  "name": "Huuuge, Inc.",                             "exchange": "WSE",    "type": "Equity"},
    "LU2910446546": {"symbol": "ZAB.WA",  "name": "Żabka Group S.A.",                         "exchange": "WSE",    "type": "Equity"},
    "PLDIAG000014": {"symbol": "DIA.WA",  "name": "Diagnostyka S.A.",                         "exchange": "WSE",    "type": "Equity"},
    "US0378331005": {"symbol": "AAPL",    "name": "Apple Inc.",                               "exchange": "NASDAQ", "type": "Equity"},
    "US5949181045": {"symbol": "MSFT",    "name": "Microsoft Corp.",                          "exchange": "NASDAQ", "type": "Equity"},
    "US67066G1040": {"symbol": "NVDA",    "name": "NVIDIA Corp.",                             "exchange": "NASDAQ", "type": "Equity"},
    "US02079K3059": {"symbol": "GOOGL",   "name": "Alphabet Inc.",                            "exchange": "NASDAQ", "type": "Equity"},
    "US0231351067": {"symbol": "AMZN",    "name": "Amazon.com, Inc.",                         "exchange": "NASDAQ", "type": "Equity"},
    "US30303M1027": {"symbol": "META",    "name": "Meta Platforms, Inc.",                     "exchange": "NASDAQ", "type": "Equity"},
    "US88160R1014": {"symbol": "TSLA",    "name": "Tesla, Inc.",                              "exchange": "NASDAQ", "type": "Equity"},
    "US0846707026": {"symbol": "BRK-B",   "name": "Berkshire Hathaway Inc.",                  "exchange": "NYSE",   "type": "Equity"},
    "IE00B4L5Y983": {"symbol": "IWDA.AS", "name": "iShares Core MSCI World UCITS ETF",        "exchange": "AMS",    "type": "ETF"},
    "IE00BK5BQT80": {"symbol": "VWCE.DE", "name": "Vanguard FTSE All-World UCITS ETF",        "exchange": "XETRA",  "type": "ETF"},
    "IE00B5BMR087": {"symbol": "CSPX.L",  "name": "iShares Core S&P 500 UCITS ETF",           "exchange": "LSE",    "type": "ETF"},
    "GB00BLD4ZL17": {"symbol": "BITC.SW", "name": "CoinShares Physical Bitcoin",              "exchange": "EBS",    "type": "ETF"},
}

_SYMBOL_TO_ISIN = {}
_SYMBOL_TO_NAME = {}
for _isin_code, _entry in _ISIN_DIRECTORY.items():
    _sym_upper = _entry["symbol"].upper()
    _SYMBOL_TO_ISIN[_sym_upper] = _isin_code
    _SYMBOL_TO_NAME[_sym_upper] = _entry["name"]
    if _sym_upper.endswith(".WA"):
        _base_sym = _sym_upper[:-3]
        _SYMBOL_TO_ISIN.setdefault(_base_sym, _isin_code)
        _SYMBOL_TO_NAME.setdefault(_base_sym, _entry["name"])

_ISIN_REGEX = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_SYNTHETIC_XWAR_NAME_RE = re.compile(r"^[A-Z0-9.\-]+\s+C\.XWAR\s+[A-Z]{3}$", re.IGNORECASE)


def _resolve_isin_fallback_symbol(ticker_sym: str | None) -> str | None:
    """Resolve an ISIN-prefixed Yahoo stub (e.g. GB00BLD4ZL17.SG) to a liquid directory ticker."""
    raw = str(ticker_sym or "").strip().upper()
    if not raw:
        return None
    base = raw.split(".", 1)[0]
    if _ISIN_REGEX.match(base) and base in _ISIN_DIRECTORY:
        resolved = _ISIN_DIRECTORY[base]["symbol"]
        if resolved.upper() != raw:
            return resolved
    return None


def _normalize_isin_query(raw_query: str) -> str | None:
    """If raw_query is a 12-character ISIN (with optional 'ISIN:' prefix, spaces, or hyphens),
    return the normalized 12-character uppercase ISIN; otherwise return None."""
    cleaned = re.sub(r"^(?:ISIN[:\s\-]*)", "", str(raw_query or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"[\s\-]+", "", cleaned).upper()
    if _ISIN_REGEX.match(cleaned):
        return cleaned
    return None


def _resolve_isin_for_symbol(symbol: str, explicit_isin: str | None = None) -> str | None:
    if explicit_isin and _ISIN_REGEX.match(str(explicit_isin).upper()):
        return str(explicit_isin).upper()
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    return _SYMBOL_TO_ISIN.get(sym) or (_SYMBOL_TO_ISIN.get(sym[:-3]) if sym.endswith(".WA") else None)


def _is_synthetic_xwar_name(name: str) -> bool:
    return bool(_SYNTHETIC_XWAR_NAME_RE.match(str(name or "").strip()))


def search_handler(event: dict) -> dict:
    """
    GET /search?q=<query>
    Returns up to 10 Yahoo Finance / portfolio results for the query (by company name, ticker, or ISIN).
    Response: { results: [{symbol, name, exchange, type, isin?}] }
    """
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return _resp(200, {})
    if method != "GET":
        return _resp(405, {"error": "Method not allowed"})

    # BASIC role sufficient — all authenticated users can manage their portfolios
    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err

    q = (event.get("queryStringParameters") or {}).get("q", "").strip()
    
    # Fetch historical holdings from user's transactions
    historical_holdings = {}
    try:
        user_ports = portfolios.list_portfolios(user_id)
        current_tickers = set()
        
        for p in user_ports:
            pid = p["portfolioId"]
            current_holdings = portfolios.list_holdings(user_id, pid)
            for h in current_holdings:
                ticker = h.get("ticker")
                if ticker:
                    current_tickers.add(ticker)
                    
        for p in user_ports:
            pid = p["portfolioId"]
            txs = portfolios.list_all_transactions(user_id, pid)
            for tx in txs:
                ticker = tx.get("ticker")
                if ticker and ticker not in historical_holdings:
                    is_current = ticker in current_tickers
                    resolved_isin = _resolve_isin_for_symbol(ticker, tx.get("isin"))
                    item = {
                        "symbol": ticker,
                        "name": tx.get("name") or _SYMBOL_TO_NAME.get(ticker.upper()) or ticker,
                        "exchange": "In Portfolio",
                        "type": "Historical",
                        "isOwned": True,
                        "isCurrent": is_current,
                    }
                    if resolved_isin:
                        item["isin"] = resolved_isin
                    historical_holdings[ticker] = item
    except Exception as e:
        print(f"Error fetching historical holdings for search: {type(e).__name__}")

    if len(q) < 1:
        # When the user has not typed anything yet, prefer the current holdings set only.
        # Former holdings remain available when the user starts searching.
        owned_list = sorted(
            [h for h in historical_holdings.values() if h.get("isCurrent", False)],
            key=lambda x: x["symbol"]
        )
        return _resp(200, {"results": owned_list})

    if len(q) > 50:
        return _resp(400, {"error": "Query too long"})

    isin_query = _normalize_isin_query(q)
    search_query = isin_query or q
    q_lower = search_query.lower()
    q_compact = re.sub(r"[\s\-]+", "", q_lower)

    matched_owned = [
        h for h in historical_holdings.values()
        if q_lower in h["symbol"].lower()
        or q_lower in h["name"].lower()
        or (h.get("isin") and q_compact in h["isin"].lower())
    ]
    matched_owned.sort(key=lambda x: (not x.get("isCurrent", False), x["symbol"]))
    matched_symbols = {h["symbol"] for h in matched_owned}

    # Match curated ISIN directory when searching by full ISIN or >=4-char ISIN prefix
    directory_matches = []
    if isin_query and isin_query in _ISIN_DIRECTORY:
        entry = _ISIN_DIRECTORY[isin_query]
        if entry["symbol"] not in matched_symbols:
            directory_matches.append({**entry, "isin": isin_query})
            matched_symbols.add(entry["symbol"])
    elif len(q_compact) >= 4 and re.match(r"^[a-z]{2}[a-z0-9]{2,10}$", q_compact):
        for code, entry in _ISIN_DIRECTORY.items():
            if q_compact in code.lower() and entry["symbol"] not in matched_symbols:
                directory_matches.append({**entry, "isin": code})
                matched_symbols.add(entry["symbol"])

    try:
        search = yf.Search(search_query, max_results=10)
        raw_quotes = list(search.quotes or [])

        # Extract any non-synthetic company name from companion quotes (e.g. Stuttgart .SG quote on ISIN search)
        companion_name = None
        for quote in raw_quotes:
            cand = (quote.get("longname") or quote.get("shortname") or "").strip()
            if cand and not _is_synthetic_xwar_name(cand) and cand.upper() != (quote.get("symbol") or "").upper():
                companion_name = cand
                break

        has_wa_quote = any(str(qt.get("symbol") or "").upper().endswith(".WA") for qt in raw_quotes) or any(
            s.upper().endswith(".WA") for s in matched_symbols
        )

        # If a Polish ISIN only returned a Stuttgart/Frankfurt quote on Yahoo, look up the .WA ticker by company name
        if isin_query and isin_query.startswith("PL") and not has_wa_quote and companion_name:
            try:
                wa_search = yf.Search(companion_name, max_results=5)
                for wq in (wa_search.quotes or []):
                    if str(wq.get("symbol") or "").upper().endswith(".WA"):
                        raw_quotes.insert(0, wq)
                        has_wa_quote = True
                        break
            except Exception:
                pass

        # For any 12-char ISIN query, also discover liquid primary exchange listings via OpenFIGI
        openfigi_matches = []
        if isin_query:
            try:
                for cand in ticker_resolver.discover_isin_search_candidates(isin_query):
                    sym = cand.get("symbol", "")
                    if sym and sym not in matched_symbols:
                        openfigi_matches.append(cand)
                        matched_symbols.add(sym)
            except Exception:
                pass

        has_primary_listing = has_wa_quote or bool(directory_matches) or bool(openfigi_matches)

        yf_results = []
        for quote in raw_quotes:
            symbol = quote.get("symbol", "")
            if not symbol or symbol in matched_symbols:
                continue
            # When we already have a primary liquid listing for an ISIN, skip duplicate dead {ISIN}.SG stubs
            if isin_query and has_primary_listing and symbol.upper() == f"{isin_query}.SG":
                continue

            raw_name = quote.get("longname") or quote.get("shortname") or symbol
            if _is_synthetic_xwar_name(raw_name):
                clean_name = (
                    _SYMBOL_TO_NAME.get(symbol.upper())
                    or (_ISIN_DIRECTORY.get(isin_query, {}).get("name") if isin_query else None)
                    or companion_name
                )
                if not clean_name:
                    try:
                        sym_search = yf.Search(symbol, max_results=1)
                        sq = (sym_search.quotes or [None])[0] or {}
                        cand = sq.get("longname") or sq.get("shortname")
                        if cand and not _is_synthetic_xwar_name(cand):
                            clean_name = cand
                    except Exception:
                        pass
                raw_name = clean_name or raw_name

            resolved_isin = _resolve_isin_for_symbol(symbol, isin_query)
            item = {
                "symbol":   symbol,
                "name":     raw_name,
                "exchange": quote.get("exchDisp") or quote.get("exchange", ""),
                "type":     quote.get("typeDisp") or quote.get("quoteType", ""),
            }
            if resolved_isin:
                item["isin"] = resolved_isin
            yf_results.append(item)
            matched_symbols.add(symbol)
            
        results = matched_owned + ticker_resolver.rank_search_results(directory_matches + openfigi_matches + yf_results)

        # ── Boost Polish exchange (.WA suffix) to the top ─────────
        # If the same company name appears on both WSE and another exchange,
        # the .WA variant should be ranked first for Polish users.
        def _sort_key(r):
            symbol = r.get("symbol", "")
            exchange = r.get("exchange", "").upper()
            is_polish = symbol.endswith(".WA") or "WARSAW" in exchange or "WSE" in exchange or "GPW" in exchange
            return (0 if is_polish else 1)

        results.sort(key=_sort_key)

        return _resp(200, {"results": results})
    except Exception as e:
        print(f"Search error: {type(e).__name__}")
        if matched_owned or directory_matches:
            return _resp(200, {"results": matched_owned + directory_matches})
        return _resp(500, {"error": "Search failed"})

def _valid_benchmark_daily(rows):
    import math
    from datetime import date as daily_date

    if not isinstance(rows, list) or len(rows) < 2:
        return False
    previous_date = None
    previous_price = None
    try:
        for row in rows:
            day = daily_date.fromisoformat(row["t"])
            price = float(row["c"])
            if not math.isfinite(price) or price <= 0:
                return False
            if previous_date is not None:
                gap = (day - previous_date).days
                if gap <= 0 or gap > 31 or not 0.5 <= price / previous_price <= 2:
                    return False
            previous_date, previous_price = day, price
    except (TypeError, ValueError, KeyError):
        return False
    return True


def benchmark_daily_handler(event: dict) -> dict:
    """
    GET /benchmark-daily?benchmarkId=SP500
    GET /benchmark-daily?ticker=AAPL

    Returns daily close prices for a benchmark index or any yfinance-compatible
    ticker. Invalid index history is rejected; Polish indices can recover daily
    closes from the available two-year hourly history. Used by "Return vs Benchmark"
    chart which computes % returns client-side.

    Response: { id, name, daily: [{t: "YYYY-MM-DD", c: float}] }

    Caching: results are stored in S3 under benchmark-daily-max-{id}.json.
    Cache is refreshed if older than 7 days, missing, or inconsistent.
    """
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return _resp(200, {})
    if method != "GET":
        return _resp(405, {"error": "Method not allowed"})

    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err

    qs = event.get("queryStringParameters") or {}
    benchmark_id = (qs.get("benchmarkId") or "").strip().upper()
    raw_ticker   = (qs.get("ticker") or "").strip().upper()

    # Resolve benchmark id → ticker and display name
    if benchmark_id and benchmark_id in db.BENCHMARKS:
        meta   = db.BENCHMARKS[benchmark_id]
        ticker = meta["ticker"]
        name   = meta["name"]
        cache_id = benchmark_id
    elif raw_ticker:
        # Custom ticker (e.g. AAPL, CDR.WA)
        # Validate: alphanumeric + dot + hyphen, max 20 chars
        import re as _re
        if not _re.match(r'^[A-Z0-9.\-=^]{1,20}$', raw_ticker):
            return _resp(400, {"error": "Invalid ticker symbol"})
        ticker   = raw_ticker
        name     = raw_ticker
        cache_id = "CUSTOM_" + raw_ticker.replace(".", "_").replace("-", "_").replace("=", "_").replace("^", "_")
    else:
        return _resp(400, {"error": "Provide benchmarkId or ticker parameter"})

    s3_key = f"benchmark-daily-max-{cache_id}.json"

    # Try loading from S3 cache
    cached = {}
    if CACHE_BUCKET:
        try:
            s3  = boto3.client("s3")
            obj = s3.get_object(Bucket=CACHE_BUCKET, Key=s3_key)
            cached = json.loads(obj["Body"].read())
        except Exception:
            cached = {}

    # Check freshness (7-day TTL)
    import datetime as _dt
    updated_str = cached.get("updated", "")
    is_fresh = False
    if updated_str:
        try:
            updated_dt = _dt.datetime.strptime(updated_str, "%Y-%m-%d")
            is_fresh = (_dt.date.today() - updated_dt.date()).days < 7
        except Exception:
            pass

    if benchmark_id and not _valid_benchmark_daily(cached.get("daily")):
        cached = {}

    if is_fresh and cached.get("daily"):
        return _resp(200, {
            "id":    cache_id,
            "name":  cached.get("name", name),
            "daily": cached["daily"],
        }, cache_seconds=3600)

    # Fetch full history via yfinance
    try:
        import yfinance as yf
        import pandas as pd
        tk  = yf.Ticker(ticker)
        df  = tk.history(period="max", interval="1d")
        if df is None or df.empty:
            # Fall back to existing cache even if stale
            if cached.get("daily"):
                return _resp(200, {"id": cache_id, "name": name, "daily": cached["daily"]}, cache_seconds=3600)
            return _resp(404, {"error": f"No data found for {ticker}"})

        # Normalise timezone, keep only Close, drop NaN
        try:
            df.index = df.index.tz_convert("UTC")
        except Exception:
            pass
        df = df.dropna(subset=["Close"])

        daily = [
            {"t": idx.strftime("%Y-%m-%d"), "c": round(float(r["Close"]), 4)}
            for idx, r in df.iterrows()
        ]

        if benchmark_id and not _valid_benchmark_daily(daily):
            if ticker.upper().endswith(".WA"):
                retry_df = tk.history(period="2y", interval="60m")
                if retry_df is not None and not retry_df.empty:
                    if retry_df.index.tz is not None:
                        retry_df.index = retry_df.index.tz_convert("Europe/Warsaw")
                    retry_df = retry_df.resample("D").last().dropna(subset=["Close"])
            else:
                retry_df = tk.history(period="10y", interval="1d")
            daily = [] if retry_df is None or retry_df.empty else [
                {"t": idx.strftime("%Y-%m-%d"), "c": round(float(row["Close"]), 4)}
                for idx, row in retry_df.dropna(subset=["Close"]).iterrows()
            ]
            if not _valid_benchmark_daily(daily):
                raise ValueError("Benchmark daily history is incomplete or inconsistent")

        # Persist to S3
        payload = {
            "id":      cache_id,
            "name":    name,
            "ticker":  ticker,
            "daily":   daily,
            "updated": _dt.date.today().isoformat(),
        }
        if CACHE_BUCKET:
            try:
                s3 = boto3.client("s3")
                s3.put_object(
                    Bucket=CACHE_BUCKET,
                    Key=s3_key,
                    Body=json.dumps(payload),
                    ContentType="application/json",
                )
                print(f"benchmark-daily-max: saved {cache_id} ({len(daily)} rows)")
            except Exception as se:
                print(f"benchmark-daily-max cache save failed: {se}")

        return _resp(200, {"id": cache_id, "name": name, "daily": daily}, cache_seconds=3600)

    except Exception as e:
        print(f"Benchmark daily handler error: {type(e).__name__}")
        # Return cached data even if stale rather than fail completely
        if cached.get("daily"):
            return _resp(200, {"id": cache_id, "name": name, "daily": cached["daily"]}, cache_seconds=300)
        return _resp(500, {"error": f"Failed to fetch data for {ticker}"})


def asset_analysis_handler(event: dict) -> dict:

    """
    GET /asset-analysis?ticker=<ticker>
    Returns 1-year history and basic fundamental properties for the given ticker.
    """
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return _resp(200, {})
    if method != "GET":
        return _resp(405, {"error": "Method not allowed"})

    # BASIC role sufficient
    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err

    query_params = event.get("queryStringParameters") or {}
    ticker_symbol = (query_params.get("ticker") or "").strip()
    period_req = (query_params.get("period") or "1y").strip()
    portfolio_filter = (query_params.get("portfolioId") or "").strip()
    
    if not ticker_symbol:
        return _resp(400, {"error": "Missing ticker parameter"})

    yf_period_map = {
        "1d": "1d", "1w": "5d", "1m": "1mo", 
        "ytd": "ytd", "1y": "1y", "5y": "5y", "all": "max"
    }
    yf_interval_map = {
        "1d": "5m", "1w": "1h", "1m": "1d", 
        "ytd": "1d", "1y": "1d", "5y": "1wk", "all": "1mo"
    }
    
    p = yf_period_map.get(period_req, "1y")
    i = yf_interval_map.get(period_req, "1d")

    try:
        ticker = yf.Ticker(ticker_symbol)
        info = {}
        try:
            raw_info = ticker.info
            if isinstance(raw_info, dict):
                info = raw_info
        except Exception as info_err:
            print(f"Asset analysis info fallback: {type(info_err).__name__}")

        fast_currency = None
        try:
            fast_currency = getattr(ticker.fast_info, "currency", None)
        except Exception:
            pass
        resolved_currency = (
            info.get("currency")
            or fast_currency
            or portfolios._infer_market_currency(ticker_symbol, "PLN")
        )

        fundamentals = {
            "longName": info.get("longName") or info.get("shortName") or _SYMBOL_TO_NAME.get(ticker_symbol.upper()) or ticker_symbol,
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "marketCap": info.get("marketCap"),
            "trailingPE": info.get("trailingPE"),
            "forwardPE": info.get("forwardPE"),
            "dividendYield": info.get("dividendYield"),
            "fiftyTwoWeekHigh": info.get("fiftyTwoWeekHigh"),
            "fiftyTwoWeekLow": info.get("fiftyTwoWeekLow"),
        }
        
        hist = ticker.history(period=p, interval=i)
        if (hist is None or hist.empty) and period_req in ("1d", "1w"):
            hist = ticker.history(period="5d", interval="1d")
            i = "1d"
        if hist is None or hist.empty:
            fallback_sym, fallback_curr_hint = ticker_resolver.resolve_history_symbol(ticker_symbol)
            if not fallback_sym or fallback_sym == ticker_symbol:
                fallback_sym = _resolve_isin_fallback_symbol(ticker_symbol)
                fallback_curr_hint = None
            if fallback_sym and fallback_sym != ticker_symbol:
                try:
                    fb_ticker = yf.Ticker(fallback_sym)
                    fb_hist = fb_ticker.history(period=p, interval=i)
                    if (fb_hist is None or fb_hist.empty) and period_req in ("1d", "1w"):
                        fb_hist = fb_ticker.history(period="5d", interval="1d")
                        i = "1d"
                    if fb_hist is not None and not fb_hist.empty:
                        hist = fb_hist
                        try:
                            fb_info = fb_ticker.info
                            if isinstance(fb_info, dict) and fb_info:
                                info = fb_info
                                fundamentals["longName"] = info.get("longName") or info.get("shortName") or fundamentals["longName"]
                        except Exception:
                            pass
                        try:
                            fb_curr = getattr(fb_ticker.fast_info, "currency", None) or fallback_curr_hint
                            if fb_curr:
                                resolved_currency = fb_curr
                        except Exception:
                            if fallback_curr_hint:
                                resolved_currency = fallback_curr_hint
                except Exception as fb_err:
                    print(f"Asset analysis fallback error: {type(fb_err).__name__}")
        history_data = []
        if hist is not None and not hist.empty:
            for date, row in hist.iterrows():
                close = row["Close"]
                if isinstance(close, float) and (math.isnan(close) or math.isinf(close)):
                    continue
                volume = row.get("Volume") if hasattr(row, "get") else row["Volume"] if "Volume" in row.index else None
                vol_val = None
                if volume is not None:
                    try:
                        v = float(volume)
                        vol_val = None if (math.isnan(v) or math.isinf(v)) else int(v)
                    except (TypeError, ValueError):
                        pass
                history_data.append({
                    "t": date.strftime("%Y-%m-%dT%H:%M:%SZ") if i in ["5m", "1h"] else date.strftime("%Y-%m-%d"),
                    "c": float(close),
                    "v": vol_val
                })

        # Fetch cashflow data (annual and quarterly)
        cashflow_data = {}
        try:
            cf_annual = ticker.cashflow
            cf_quarterly = ticker.quarterly_cashflow
            
            # Get last 5 years of annual cashflow
            if not cf_annual.empty:
                cf_annual_list = []
                for col in cf_annual.columns[:5]:  # Last 5 years
                    year_data = {"date": col.strftime("%Y") if hasattr(col, 'strftime') else str(col)}
                    for idx in cf_annual.index:
                        val = cf_annual.loc[idx, col]
                        if not (hasattr(val, '__iter__') and len(val) == 0):  # Skip empty values
                            year_data[idx.replace(" ", "")] = float(val) if val == val else None  # NaN check
                    cf_annual_list.append(year_data)
                cashflow_data["annual"] = cf_annual_list
            
            # Get last 8 quarters of quarterly cashflow
            if not cf_quarterly.empty:
                cf_quarterly_list = []
                for col in cf_quarterly.columns[:8]:  # Last 8 quarters
                    quarter_data = {"date": col.strftime("%Y-%m-%d") if hasattr(col, 'strftime') else str(col)}
                    for idx in cf_quarterly.index:
                        val = cf_quarterly.loc[idx, col]
                        if not (hasattr(val, '__iter__') and len(val) == 0):
                            quarter_data[idx.replace(" ", "")] = float(val) if val == val else None
                    cf_quarterly_list.append(quarter_data)
                cashflow_data["quarterly"] = cf_quarterly_list
        except Exception as cf_err:
            print(f"Cashflow fetch error: {type(cf_err).__name__}")
            cashflow_data = {}

        # Fetch earnings and financials data
        financials_data = {}
        try:
            fin_annual = ticker.financials
            fin_quarterly = ticker.quarterly_financials
            
            # Get last 5 years of annual financials
            if not fin_annual.empty:
                fin_annual_list = []
                for col in fin_annual.columns[:5]:
                    year_data = {"date": col.strftime("%Y") if hasattr(col, 'strftime') else str(col)}
                    for idx in fin_annual.index:
                        val = fin_annual.loc[idx, col]
                        if not (hasattr(val, '__iter__') and len(val) == 0):
                            year_data[idx.replace(" ", "")] = float(val) if val == val else None
                    fin_annual_list.append(year_data)
                financials_data["annual"] = fin_annual_list
            
            # Get last 8 quarters
            if not fin_quarterly.empty:
                fin_quarterly_list = []
                for col in fin_quarterly.columns[:8]:
                    quarter_data = {"date": col.strftime("%Y-%m-%d") if hasattr(col, 'strftime') else str(col)}
                    for idx in fin_quarterly.index:
                        val = fin_quarterly.loc[idx, col]
                        if not (hasattr(val, '__iter__') and len(val) == 0):
                            quarter_data[idx.replace(" ", "")] = float(val) if val == val else None
                    fin_quarterly_list.append(quarter_data)
                financials_data["quarterly"] = fin_quarterly_list
        except Exception as fin_err:
            print(f"Financials fetch error: {type(fin_err).__name__}")
            financials_data = {}

        # Fetch earnings data (simplified)
        earnings_data = {}
        try:
            earnings_hist = ticker.earnings_history
            if earnings_hist is not None and not earnings_hist.empty:
                earnings_list = []
                for idx, row in earnings_hist.iterrows():
                    earnings_list.append({
                        "quarter": row.get("quarter", ""),
                        "date": row.get("epsActual", ""),
                        "epsEstimate": float(row.get("epsEstimate")) if row.get("epsEstimate") == row.get("epsEstimate") else None,
                        "epsActual": float(row.get("epsActual")) if row.get("epsActual") == row.get("epsActual") else None,
                        "surprise": float(row.get("surprise")) if row.get("surprise") == row.get("surprise") else None,
                    })
                earnings_data = earnings_list[:20]  # Last 20 quarters (5 years)
        except Exception as earn_err:
            print(f"Earnings fetch error: {type(earn_err).__name__}")
            earnings_data = []

        # Fetch matching transactions
        user_txs = []
        user_ports = portfolios.list_portfolios(user_id)
        if portfolio_filter:
            user_ports = [p for p in user_ports if p.get("portfolioId") == portfolio_filter]
            if not user_ports:
                return _resp(400, {"error": "Invalid portfolioId"})

        for p_info in user_ports:
            pid = p_info.get("portfolioId")
            txs = portfolios.list_all_transactions(user_id, pid)
            for tx in txs:
                if tx.get("ticker") == ticker_symbol and tx.get("type") in ["BUY", "SELL"]:
                    user_txs.append({
                        "date": tx.get("transactionDate", ""),
                        "type": tx.get("type"),
                        "units": float(tx.get("quantity") or 0),
                        "price": float(tx.get("price") or 0),
                        "portfolioId": pid
                    })

        # Sort transactions chronologically
        user_txs.sort(key=lambda x: x["date"])

        return _resp(200, {
            "ticker": ticker_symbol,
            "currency": resolved_currency,
            "financialCurrency": info.get("financialCurrency"),
            "fundamentals": fundamentals,
            "history": history_data,
            "transactions": user_txs,
            "cashflow": cashflow_data,
            "financials": financials_data,
            "earnings": earnings_data
        })
    except Exception as e:
        print(f"Asset analysis error: {type(e).__name__}")
        return _resp(500, {"error": "Failed to fetch asset analysis data"})


# ── Favorites route handler ──────────────────────────────────────────────────

def favorites_handler(event: dict) -> dict:
    """
    GET  /favorites  → get user's favorite tickers
    PUT  /favorites  → update user's favorite tickers
    
    Request body for PUT:
    {
      "favorites": [
        {"ticker": "AAPL", "name": "Apple Inc.", "addedAt": "2026-06-16T10:00:00Z"},
        {"ticker": "CDR.WA", "name": "CD Projekt", "addedAt": "2026-06-16T11:00:00Z"}
      ]
    }
    """
    method = event.get("httpMethod", "GET")
    
    if method == "OPTIONS":
        return _resp(200, {})
    
    # Require authentication
    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err
    
    if method == "GET":
        try:
            favorites = db.get_favorites(user_id)
            return _resp(200, {"favorites": favorites})
        except Exception as e:
            print(f"Failed to get favorites: {type(e).__name__}")
            return _resp(500, {"error": "Failed to fetch favorites"})
    
    elif method == "PUT":
        try:
            body = json.loads(event.get("body", "{}"))
            favorites = body.get("favorites", [])
            
            # Validate structure
            if not isinstance(favorites, list):
                return _resp(400, {"error": "favorites must be an array"})
            
            for fav in favorites:
                if not isinstance(fav, dict) or "ticker" not in fav or "name" not in fav:
                    return _resp(400, {"error": "Each favorite must have ticker and name"})
            
            db.set_favorites(user_id, favorites)
            return _resp(200, {"favorites": favorites, "message": "Favorites updated"})
        except json.JSONDecodeError:
            return _resp(400, {"error": "Invalid JSON"})
        except Exception as e:
            print(f"Failed to save favorites: {type(e).__name__}")
            return _resp(500, {"error": "Failed to save favorites"})
    
    else:
        return _resp(405, {"error": "Method not allowed"})



# ── Portfolios route handler ──────────────────────────────────

def portfolios_handler(event: dict) -> dict:
    """
    Routes:
      GET    /portfolios                          → list portfolios
      PUT    /portfolios                          → create/update portfolio
      GET    /portfolios/{id}                     → get portfolio + holdings
      DELETE /portfolios/{id}                     → delete portfolio
      GET    /portfolios/{id}/holdings            → list holdings
      PUT    /portfolios/{id}/holdings            → legacy holding upsert (writes ledger tx)
      DELETE /portfolios/{id}/holdings/{hid}      → delete holding
      GET    /portfolios/{id}/transactions        → list transactions
      POST   /portfolios/{id}/transactions        → create BUY/SELL/DEPOSIT/WITHDRAWAL transaction
    PUT    /portfolios/{id}/transactions/{txid} → update transaction and recalculate history
      GET    /portfolios/{id}/snapshots           → list daily snapshots
      GET    /portfolios/{id}/ath                 → get current ATH state
      PUT    /portfolios/{id}/ath                 → manual ATH override / revert to AUTO
    """
    method  = event.get("httpMethod", "GET")
    path    = event.get("path", "")
    params  = event.get("pathParameters") or {}

    if method == "OPTIONS":
        return _resp(200, {})

    # BASIC role sufficient — all authenticated users can manage their portfolios
    user_id, err = _require_role(event, db.ROLE_BASIC)
    if err:
        return err

    portfolio_id = params.get("portfolioId")
    holding_id   = params.get("holdingId")
    transaction_id = params.get("transactionId")
    if not transaction_id and "/transactions/" in path:
        transaction_id = path.rstrip("/").rsplit("/", 1)[-1]

    # ── /portfolios/{id}/holdings/{hid} ──────────────────────
    if portfolio_id and holding_id:
        if method == "DELETE":
            ok = portfolios.delete_holding(user_id, portfolio_id, holding_id)
            return _resp(200, {"deleted": ok}) if ok else _resp(404, {"error": "Holding not found"})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id}/transactions ─────────────────────────
    if portfolio_id and "/transactions" in path:
        if method == "GET":
            raw_limit = (event.get("queryStringParameters") or {}).get("limit")
            try:
                limit = int(raw_limit) if raw_limit is not None else 200
            except (TypeError, ValueError):
                return _resp(400, {"error": "limit must be an integer"})
            if limit <= 0:
                return _resp(400, {"error": "limit must be greater than 0"})
            return _resp(200, {"transactions": portfolios.list_transactions(user_id, portfolio_id, limit=limit)})
        if method == "POST":
            try:
                body = json.loads(event.get("body") or "{}")
            except json.JSONDecodeError:
                return _resp(400, {"error": "Invalid JSON"})
            try:
                tx = portfolios.record_transaction(user_id, portfolio_id, body)
                from_date = tx.get("transactionDate")
                if from_date:
                    tx_type = str(tx.get("type") or "").upper()
                    is_cash_tx = tx_type in {"DEPOSIT", "WITHDRAWAL", "EXTRA_COST", "CASH_ADJUSTMENT"}
                    fn_name = os.environ.get("MONTHLY_WRAP_FUNCTION_NAME")
                    dispatched_async = False
                    if fn_name:
                        try:
                            import boto3
                            payload = {
                                "action": "recalculate_snapshots",
                                "user_id": user_id,
                                "portfolio_id": portfolio_id,
                                "from_date": from_date,
                                "is_cash_only": is_cash_tx,
                                "old_transaction": None,
                                "new_transaction": tx,
                            }
                            boto3.client("lambda").invoke(
                                FunctionName=fn_name,
                                InvocationType="Event",
                                Payload=json.dumps(payload, default=str).encode("utf-8"),
                            )
                            dispatched_async = True
                        except Exception as async_exc:
                            print(f"Async dispatch error: {type(async_exc).__name__}")

                    if dispatched_async:
                        tx["recalculated"] = {"status": "dispatched_background", "fromDate": from_date}
                        tx["summaryUpdated"] = "dispatched_background"
                    else:
                        try:
                            tx["recalculated"] = snapshots.recalculate_portfolio_snapshots_from_date(
                                user_id,
                                portfolio_id,
                                from_date,
                                is_cash_only=is_cash_tx,
                                old_transaction=None,
                                new_transaction=tx,
                            )
                            tx["summaryUpdated"] = snapshots.recalculate_summary_snapshots_from_date(user_id, from_date)
                        except Exception as recalc_exc:
                            # Transaction write succeeded; return warning so clients can surface stale-history risk.
                            tx["historyRecalcWarning"] = str(recalc_exc)
                return _resp(200, tx)
            except ValueError as e:
                return _resp(400, {"error": str(e)})
        if method == "PUT" and transaction_id:
            try:
                body = json.loads(event.get("body") or "{}")
            except json.JSONDecodeError:
                return _resp(400, {"error": "Invalid JSON"})
            try:
                result = portfolios.update_transaction(user_id, portfolio_id, transaction_id, body)
                from_date = result.get("recalculateFrom") or result.get("transaction", {}).get("transactionDate")
                is_cash_only = bool(result.get("isCashOnly", False))
                old_tx = result.get("oldTransaction")
                new_tx = result.get("transaction")

                fn_name = os.environ.get("MONTHLY_WRAP_FUNCTION_NAME")
                dispatched_async = False
                if fn_name:
                    try:
                        import boto3
                        payload = {
                            "action": "recalculate_snapshots",
                            "user_id": user_id,
                            "portfolio_id": portfolio_id,
                            "from_date": from_date,
                            "is_cash_only": is_cash_only,
                            "old_transaction": old_tx,
                            "new_transaction": new_tx,
                        }
                        boto3.client("lambda").invoke(
                            FunctionName=fn_name,
                            InvocationType="Event",
                            Payload=json.dumps(payload, default=str).encode("utf-8"),
                        )
                        dispatched_async = True
                    except Exception as async_exc:
                        print(f"Async dispatch error: {type(async_exc).__name__}")

                if dispatched_async:
                    return _resp(200, {
                        **result,
                        "recalculated": {"status": "dispatched_background", "fromDate": from_date},
                        "summaryUpdated": "dispatched_background",
                    })

                recalc_warning = None
                recalculated = None
                summary_updated = None
                try:
                    recalculated = snapshots.recalculate_portfolio_snapshots_from_date(
                        user_id,
                        portfolio_id,
                        from_date,
                        is_cash_only=is_cash_only,
                        old_transaction=old_tx,
                        new_transaction=new_tx,
                    )
                    summary_updated = snapshots.recalculate_summary_snapshots_from_date(user_id, from_date)
                except Exception as recalc_exc:
                    recalc_warning = str(recalc_exc)

                resp_payload = {**result, "recalculated": recalculated, "summaryUpdated": summary_updated}
                if recalc_warning:
                    resp_payload["historyRecalcWarning"] = recalc_warning
                return _resp(200, resp_payload)
            except ValueError as e:
                return _resp(400, {"error": str(e)})
            except Exception as e:
                return _resp(500, {"error": str(e)})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id}/snapshots/recalculate ────────────────
    if portfolio_id and "/snapshots/recalculate" in path:
        if method == "POST":
            try:
                body = json.loads(event.get("body") or "{}")
            except json.JSONDecodeError:
                return _resp(400, {"error": "Invalid JSON"})
            from_date = str(body.get("fromDate") or "").strip()
            if not from_date or len(from_date) < 10 or from_date[4:5] != "-" or from_date[7:8] != "-":
                return _resp(400, {"error": "fromDate must be YYYY-MM-DD"})
            from_date = from_date[:10]
            fn_name = os.environ.get("MONTHLY_WRAP_FUNCTION_NAME")
            if fn_name:
                try:
                    import boto3
                    payload = {
                        "action": "recalculate_snapshots",
                        "user_id": user_id,
                        "portfolio_id": portfolio_id,
                        "from_date": from_date,
                        "is_cash_only": False,
                    }
                    boto3.client("lambda").invoke(
                        FunctionName=fn_name,
                        InvocationType="Event",
                        Payload=json.dumps(payload, default=str).encode("utf-8"),
                    )
                    return _resp(200, {
                        "updated": "dispatched_background",
                        "fromDate": from_date,
                        "portfolioId": portfolio_id,
                        "summaryUpdated": "dispatched_background",
                    })
                except Exception as async_exc:
                    print(f"Async dispatch error: {type(async_exc).__name__}")
            try:
                result = snapshots.recalculate_portfolio_snapshots_from_date(user_id, portfolio_id, from_date)
                summary_updated = snapshots.recalculate_summary_snapshots_from_date(user_id, from_date)
                return _resp(200, {**result, "summaryUpdated": summary_updated})
            except Exception as e:
                return _resp(500, {"error": str(e)})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id}/snapshots ────────────────────────────
    if portfolio_id and "/snapshots" in path:
        if method == "GET":
            try:
                snaps = snapshots.list_snapshots(user_id, portfolio_id)
                return _resp(200, {"snapshots": snaps})
            except Exception as e:
                import traceback
                err_trace = traceback.format_exc()
                print(f"SNAPSHOTS ERROR: {type(e).__name__}")
                return _resp(500, {"error": str(e), "trace": err_trace})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id}/drawdown-lakes ─────────────────────────
    if portfolio_id and "/drawdown-lakes" in path:
        if method == "GET":
            try:
                import drawdown_lakes
                import pandas as pd
                snaps = snapshots.list_snapshots(user_id, portfolio_id)
                if not snaps:
                    return _resp(200, {"daily": [], "lakes": [], "extremes": {}})
                
                rows = []
                for s in snaps:
                    d = str(s.get("snapshotDate") or s.get("date") or "")[:10]
                    raw_val = s.get("portfolioValue", s.get("value", 0))
                    try:
                        val = float(raw_val)
                    except (TypeError, ValueError):
                        continue
                    if d and val > 0:
                        rows.append({"date": d, "value": val})

                empty_payload = {
                    "daily": [],
                    "lakes": [],
                    "deepestLake": None,
                    "widestLake": None,
                    "extremes": {"deepest": None, "widest": None},
                }

                if not rows:
                    return _resp(200, empty_payload)

                df = pd.DataFrame(rows).drop_duplicates("date").sort_values("date")
                df["date"] = pd.to_datetime(df["date"])
                df = df.set_index("date")

                analyzer = drawdown_lakes.DrawdownLakeAnalyzer(value_col="value")
                result = analyzer.analyze(df)
                result["extremes"] = {
                    "deepest": result.get("deepestLake"),
                    "widest": result.get("widestLake"),
                }
                return _resp(200, result)
            except Exception as e:
                import traceback
                err_trace = traceback.format_exc()
                print(f"DRAWDOWN LAKES ERROR: {type(e).__name__}")
                return _resp(500, {"error": str(e), "trace": err_trace})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id}/ath ──────────────────────────────────
    if portfolio_id and "/ath" in path:
        if method == "GET":
            return _resp(200, {"ath": snapshots.get_portfolio_ath(user_id, portfolio_id)})
        if method == "PUT":
            try:
                body = json.loads(event.get("body") or "{}")
            except json.JSONDecodeError:
                return _resp(400, {"error": "Invalid JSON"})
            try:
                source = str(body.get("athSource") or body.get("source") or "MANUAL").strip().upper()
                if source == "AUTO":
                    ath = snapshots.recalculate_ath(user_id, portfolio_id)
                else:
                    ath = snapshots.set_manual_ath(
                        user_id,
                        portfolio_id,
                        body.get("athValue"),
                        body.get("athDate"),
                    )
                return _resp(200, {"ath": ath})
            except ValueError as e:
                return _resp(400, {"error": str(e)})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id}/holdings ─────────────────────────────
    if portfolio_id and "/holdings" in path:
        if method == "GET":
            return _resp(200, {"holdings": portfolios.list_holdings(user_id, portfolio_id)})
        if method == "PUT":
            try:
                body = json.loads(event.get("body") or "{}")
            except json.JSONDecodeError:
                return _resp(400, {"error": "Invalid JSON"})
            try:
                h = portfolios.put_holding(user_id, portfolio_id, body)
                return _resp(200, h)
            except ValueError as e:
                return _resp(400, {"error": str(e)})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios/{id} ──────────────────────────────────────
    if portfolio_id:
        if method == "GET":
            p = portfolios.get_portfolio(user_id, portfolio_id)
            if not p:
                return _resp(404, {"error": "Portfolio not found"})
            holdings = portfolios.list_holdings(user_id, portfolio_id)
            avco = portfolio_avco.load_portfolio_avco(user_id, portfolio_id)
            active_by_holding = {
                row.get("holding_id"): row
                for row in avco["active"]
                if row.get("holding_id")
            }
            active_by_ticker = {
                str(row.get("ticker") or "").upper(): row
                for row in avco["active"]
                if row.get("ticker")
            }
            for holding in holdings:
                analytics = active_by_holding.get(holding.get("holdingId"))
                if analytics is None:
                    analytics = active_by_ticker.get(str(holding.get("ticker") or "").upper())
                if analytics:
                    holding.update({
                        "avco": analytics["avco"],
                        "realizedReturn": analytics["realized_return"],
                        "unrealizedReturn": analytics["unrealized_return"],
                        "dividendsReceived": analytics["dividends_received"],
                        "totalReturn": analytics["total_return"],
                        "gamification": analytics["gamification"],
                    })
            p["holdings"] = holdings
            p["closedHoldings"] = [{
                "holdingId": row.get("holding_id"),
                "ticker": row.get("ticker"),
                "name": row.get("name"),
                "currency": row.get("currency"),
                "status": row.get("status"),
                "units": row.get("shares", 0),
                "avco": row.get("avco", 0),
                "realizedReturn": row.get("realized_return", 0),
                "unrealizedReturn": row.get("unrealized_return", 0),
                "dividendsReceived": row.get("dividends_received", 0),
                "totalReturn": row.get("total_return", 0),
                "firstBuyDate": row.get("first_buy_date"),
                "lastSellDate": row.get("last_sell_date"),
                "gamification": row.get("gamification"),
            } for row in avco["closed"]]
            p["avcoUpdatedAt"] = avco["updated_at"]
            p["transactions"] = portfolios.list_transactions(user_id, portfolio_id)
            return _resp(200, p)
        if method == "DELETE":
            ok = portfolios.delete_portfolio(user_id, portfolio_id)
            return _resp(200, {"deleted": ok}) if ok else _resp(404, {"error": "Portfolio not found"})
        return _resp(405, {"error": f"Method {method} not allowed"})

    # ── /portfolios ───────────────────────────────────────────
    if method == "GET":
        return _resp(200, {"portfolios": portfolios.list_portfolios(user_id)})
    if method == "PUT":
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _resp(400, {"error": "Invalid JSON"})
        try:
            p = portfolios.put_portfolio(user_id, body)
            return _resp(200, p)
        except ValueError as e:
            return _resp(400, {"error": str(e)})

    return _resp(405, {"error": f"Method {method} not allowed"})


def retirement_plans_handler(event: dict) -> dict:
    """Handle CRUD + simulation for /retirement-plans."""
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return _resp(200, {})

    user_id, err = _require_role(event, db.ROLE_ADVANCED)
    if err:
        return err

    path = event.get("path", "/retirement-plans")
    path_params = event.get("pathParameters") or {}
    plan_id = path_params.get("planId")
    action = path_params.get("action")

    if not plan_id:
        parts = [part for part in path.split("/") if part]
        if len(parts) >= 2:
            plan_id = parts[1]
        if len(parts) >= 3:
            action = parts[2]

    if plan_id and action == "simulate":
        if method != "POST":
            return _resp(405, {"error": f"Method {method} not allowed"})
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _resp(400, {"error": "Invalid JSON"})
        try:
            return _resp(200, retirement_plans.simulate_saved_plan(user_id, plan_id, body))
        except ValueError as e:
            return _resp(404, {"error": str(e)})

    if plan_id:
        if method == "GET":
            plan = retirement_plans.get_plan(user_id, plan_id)
            return _resp(200, plan) if plan else _resp(404, {"error": "Plan not found"})
        if method == "DELETE":
            deleted = retirement_plans.delete_plan(user_id, plan_id)
            return _resp(200, {"deleted": deleted}) if deleted else _resp(404, {"error": "Plan not found"})
        return _resp(405, {"error": f"Method {method} not allowed"})

    if method == "GET":
        return _resp(200, {"plans": retirement_plans.list_plans(user_id)})

    if method == "PUT":
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _resp(400, {"error": "Invalid JSON"})
        try:
            return _resp(200, retirement_plans.save_plan(user_id, body))
        except ValueError as e:
            return _resp(400, {"error": str(e)})

    return _resp(405, {"error": f"Method {method} not allowed"})


# ── Prices: load holdings from DynamoDB or fall back to CSV ──

def _load_wallets_from_dynamo(user_id: str) -> dict[str, list[dict]] | None:
    """
    Returns {walletName: [holding, ...]} from DynamoDB, or None if the user
    has no portfolios yet (first-time user before migration).

    "Emerytura" is excluded — it was the legacy single-portfolio CSV that held
    all stocks. The primary portfolios (XTB, IKE, IKZE) replace it; their
    aggregate becomes the virtual Summary portfolio.
    """
    EXCLUDED_IDS   = {"emerytura"}
    EXCLUDED_NAMES = {"emerytura"}

    try:
        user_portfolios = portfolios.list_portfolios(user_id)
        if not user_portfolios:
            return None

        result = {}
        for p in user_portfolios:
            pid  = p["portfolioId"]
            name = p["name"]
            # Skip the legacy Emerytura portfolio
            if pid.lower() in EXCLUDED_IDS or name.lower() in EXCLUDED_NAMES:
                print("Skipping excluded legacy portfolio")
                continue
            items = portfolios.list_holdings(user_id, pid)
            result[name] = [
                {
                    "name":          h["name"],
                    "units":         float(h.get("units", 0)),
                    "purchaseValue": float(h.get("purchaseValue", 0)),
                    "ticker":        h.get("ticker"),
                    "currency":      h.get("currency", "PLN"),
                }
                for h in items
            ]
        return result if result else None
    except Exception as e:
        print(f"DynamoDB holdings load failed, will use CSV fallback: {type(e).__name__}")
        return None


def _load_wallets_from_csv() -> dict[str, list[dict]]:
    """Always-available CSV fallback (bundled in Lambda package)."""
    result = {}
    for wallet_name, csv_path in WALLETS.items():
        try:
            result[wallet_name] = parse_wallet_csv(csv_path)
        except Exception as e:
            print(f"Wallet CSV parse error: {type(e).__name__}")
            result[wallet_name] = []
    return result


def _canonical_holding_key(h: dict) -> str:
    ticker = str(h.get("ticker") or "").strip().upper()
    name = str(h.get("name") or "").strip().lower()
    currency = str(h.get("currency") or "PLN").strip().upper()

    if ticker:
        base = ticker[:-3] if ticker.endswith(".WA") else ticker
        return f"ticker:{base}:{currency}"
    return f"name:{name}:{currency}"


def _build_summary_wallet(wallets_out: dict) -> dict:
    """
    Compute the virtual Summary wallet by aggregating all real portfolios.

    Holdings with the same canonical ticker/name are consolidated into one row:
      - units, purchaseValue, currentValue, dailyChangePLN  → summed
      - pricePLN, dailyChangePct, ytdChangePct               → taken from the largest-value lot with live price
      - todayBars, yearBars                                  → taken from the largest-value lot with live price
      - name                                                  → first occurrence

    Summary metrics:
      total     = sum of all wallet totals
      dailyPLN  = sum of all wallet dailyPLN
      dailyPct  = totalDailyPLN / (total - totalDailyPLN) * 100
    """
    total_value = sum(w["total"]    for w in wallets_out.values())
    total_daily = sum(w["dailyPLN"] for w in wallets_out.values())
    base        = total_value - total_daily
    daily_pct   = round((total_daily / base) * 100, 4) if base else 0.0

    # Consolidate holdings by canonical key (None-ticker items kept separate by name)
    consolidated: dict[str, dict] = {}
    for w in wallets_out.values():
        for h in w.get("holdings", []):
            key = _canonical_holding_key(h)
            if key not in consolidated:
                consolidated[key] = dict(h)
            else:
                existing = consolidated[key]
                # Maintain canonical ticker (prefer .WA)
                h_ticker = str(h.get("ticker") or "").strip().upper()
                ex_ticker = str(existing.get("ticker") or "").strip().upper()
                if h_ticker.endswith(".WA") and not ex_ticker.endswith(".WA"):
                    existing["ticker"] = h.get("ticker")

                # Use the lot with valid price / larger currentValue as price/bar reference
                h_price = h.get("pricePLN", 0) or 0
                ex_price = existing.get("pricePLN", 0) or 0
                prefer_h = False
                if ex_price <= 0 and h_price > 0:
                    prefer_h = True
                elif h_price > 0 and h.get("currentValue", 0) > existing.get("currentValue", 0):
                    prefer_h = True
                elif ex_price <= 0 and h.get("currentValue", 0) > existing.get("currentValue", 0):
                    prefer_h = True

                if prefer_h:
                    existing["pricePLN"]        = h.get("pricePLN",        existing.get("pricePLN"))
                    existing["priceOriginal"]    = h.get("priceOriginal",   existing.get("priceOriginal"))
                    if "priceOriginalCurrency" in h:
                        existing["priceOriginalCurrency"] = h.get("priceOriginalCurrency")
                    existing["dailyChangePct"]   = h.get("dailyChangePct",  existing.get("dailyChangePct"))
                    existing["ytdChangePct"]     = h.get("ytdChangePct",    existing.get("ytdChangePct"))
                    existing["todayBars"]        = h.get("todayBars",       existing.get("todayBars"))
                    existing["yearBars"]         = h.get("yearBars",        existing.get("yearBars"))
                    existing["intradayBaseline"] = h.get("intradayBaseline")
                    existing["intradayFxRate"]   = h.get("intradayFxRate")
                    existing["comparisonBars"]   = h.get("comparisonBars", [])
                # Always sum the money fields
                existing["units"]         = round(existing.get("units", 0)         + h.get("units", 0), 6)
                existing["purchaseValue"] = round(existing.get("purchaseValue", 0) + h.get("purchaseValue", 0), 2)
                existing["currentValue"]  = round(existing.get("currentValue", 0)  + h.get("currentValue", 0), 2)
                existing["dailyChangePLN"]= round(existing.get("dailyChangePLN",0) + h.get("dailyChangePLN", 0), 2)
                existing["profit"]        = round(existing["currentValue"] - existing["purchaseValue"], 2)
                pv = existing["purchaseValue"]
                existing["returnPct"]     = round((existing["profit"] / pv) * 100, 2) if pv else 0.0
                if h.get("volume") is not None:
                    existing["volume"]    = max(existing.get("volume", 0) or 0, h.get("volume", 0) or 0)
                if h.get("avgVolume") is not None:
                    existing["avgVolume"] = max(existing.get("avgVolume", 0) or 0, h.get("avgVolume", 0) or 0)
                if h.get("volumeTz") is not None and not existing.get("volumeTz"):
                    existing["volumeTz"]  = h.get("volumeTz")

    all_holdings = list(consolidated.values())

    # Recompute pct (portfolio weight) for consolidated list
    cv_total = sum(h.get("currentValue", 0) for h in all_holdings)
    for h in all_holdings:
        h["pct"] = round((h.get("currentValue", 0) / cv_total) * 100, 2) if cv_total else 0

    return {
        "holdings": all_holdings,
        "total":    round(total_value, 2),
        "dailyPLN": round(total_daily, 2),
        "dailyPct": round(daily_pct,   4),
    }

def roast_events_handler(event: dict) -> dict:
    import json
    import roast_tracking
    user_id, _, _ = _get_caller_identity(event)
    try:
        body = json.loads(event.get("body") or "{}")
        if user_id:
            body["userId"] = user_id
        result = roast_tracking.record_event(body)
        return _resp(200, result)
    except ValueError as e:
        return _resp(400, {"error": str(e)})
    except Exception as e:
        print(f"roast_events_handler error: {type(e).__name__}")
        return _resp(500, {"error": "Internal server error"})
def roast_report_handler(event: dict) -> dict:
    import roast_tracking
    user_id, _, _ = _get_caller_identity(event)
    # Could optionally enforce that only the admin or specific users can view this
    if not user_id:
        return _resp(401, {"error": "Unauthorized"})
    
    try:
        # Default to 30 days
        days = int(event.get("queryStringParameters", {}).get("days", 30)) if event.get("queryStringParameters") else 30
        report = roast_tracking.get_template_report(days=days)
        return _resp(200, report)
    except Exception as e:
        print(f"roast_report_handler error: {type(e).__name__}")
        return _resp(500, {"error": "Internal server error"})


def _monthly_wrap_identity(event: dict):
    # Prefer authorizer claims if provided by API Gateway, otherwise fall back
    # to the Authorization Bearer JWT (consistent with all other routes in handler.py).
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("claims") or {}
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id.strip():
        user_id, _, _ = _get_caller_identity(event)
    if not isinstance(user_id, str) or not user_id.strip():
        return None, _resp(401, {"error": "Authentication required"})
    return user_id, None


def monthly_wrap_recalculate_handler(event: dict) -> dict:
    if event.get("httpMethod") == "OPTIONS":
        return _resp(200, {})
    user_id, error = _monthly_wrap_identity(event)
    if error:
        return error
    import monthly_recalculation
    method = event.get("httpMethod")
    try:
        if method == "GET":
            job = monthly_recalculation.get_job(user_id, str(_query_value(event, "job_id", "")))
            return _resp(200, monthly_recalculation.public_job(job)) if job else _resp(404, {"error": "Job not found"})
        if method != "POST":
            return _resp(405, {"error": "Method not allowed"})
        body = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True).decode("utf-8")
        payload = json.loads(body)
        return _resp(202, monthly_recalculation.create_job(user_id, payload))
    except (ValueError, TypeError, UnicodeError) as exc:
        return _resp(400, {"error": str(exc)})
    except Exception as exc:
        print(f"Monthly wrap recalculation unavailable: {type(exc).__name__}")
        return _resp(503, {"error": "Monthly wrap recalculation unavailable"})


def _load_yearly_wrap(table, user_id: str, year: int, refresh: bool = False):
    """Return (item, error response), regenerating stale or outdated reports."""
    import wrap_generator
    now = datetime.now(timezone.utc)
    if year < 2000 or year > now.year:
        return None, _resp(400, {"error": "year is outside the supported range"})
    item = table.get_item(Key={"PK": f"USER#{user_id}", "SK": f"WRAP#YEAR#{year:04d}"}).get("Item")
    generated_today = bool(item and str(item.get("generated_at") or "").startswith(now.date().isoformat()))
    current_schema = bool(item and item.get("schema_version") == wrap_generator.YEARLY_SCHEMA_VERSION)
    if current_schema and not refresh and (year < now.year or generated_today):
        return item, None
    try:
        return wrap_generator.generate_yearly_wrap(user_id, year), None
    except ValueError as exc:
        if "not enough" in str(exc).lower():
            return None, _resp(404, {"error": "Yearly audit not found", "year": year})
        return None, _resp(400, {"error": str(exc)})
    except Exception as exc:
        print(f"Yearly wrap generation failed: {type(exc).__name__}")
        return None, _resp(503, {"error": "Yearly wrap generation unavailable"})


def monthly_wraps_handler(event: dict) -> dict:
    """GET /monthly-wraps — return one or all pre-compiled monthly audits."""
    if event.get("httpMethod") == "OPTIONS":
        return _resp(200, {})
    user_id, error = _monthly_wrap_identity(event)
    if error:
        return error

    from boto3.dynamodb.conditions import Key

    period = str(_query_value(event, "period", "") or "").strip()
    year_value = str(_query_value(event, "year", "") or "").strip()
    if period and year_value:
        return _resp(400, {"error": "specify either period or year"})
    if period and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        return _resp(400, {"error": "period must use YYYY-MM format"})
    if year_value and not re.fullmatch(r"\d{4}", year_value):
        return _resp(400, {"error": "year must use YYYY format"})

    table_name = os.environ.get("WRAPS_TABLE", os.environ.get("DIARY_TABLE", "roastfolio-diary"))
    table = instrument_table(boto3.resource("dynamodb").Table(table_name))
    partition_key = f"USER#{user_id}"

    if year_value:
        refresh = str(_query_value(event, "refresh", "") or "").strip().lower() in ("1", "true", "yes")
        item, error = _load_yearly_wrap(table, user_id, int(year_value), refresh)
        return error or _resp(200, {"item": item})

    if period:
        item = None
        current_date = datetime.now(timezone.utc)
        is_current_month = period == current_date.strftime("%Y-%m")
        refresh_flag = str(_query_value(event, "refresh", "") or "").strip().lower() in ("1", "true", "yes")

        if not (is_current_month and refresh_flag):
            item = table.get_item(Key={"PK": partition_key, "SK": f"WRAP#MONTH#{period}"}).get("Item")
            if item and is_current_month:
                item["is_live"] = True

        if is_current_month and (refresh_flag or not item):
            try:
                live_val_str = str(_query_value(event, "live_value", "") or "").strip()
                live_value = None
                if live_val_str:
                    try:
                        live_value = Decimal(live_val_str)
                    except Exception:
                        pass
                import snapshots
                snapshots.generate_user_snapshots(user_id, current_date.strftime("%Y-%m-%d"), overwrite=True, live_value=live_value)
                import wrap_generator
                refreshed = wrap_generator.generate_monthly_wrap(
                    user_id, current_date.year, current_date.month, live_value=live_value, is_email=False
                )
                if refreshed:
                    refreshed["is_live"] = True
                    item = refreshed
            except Exception as exc:
                print(f"Error generating live wrap: {type(exc).__name__}")

        if not item:
            return _resp(404, {"error": "Monthly audit not found", "period": period})
        return _resp(200, {"item": item})

    response = table.query(
        KeyConditionExpression=Key("PK").eq(partition_key) & Key("SK").begins_with("WRAP#MONTH#"),
        ScanIndexForward=False,
    )
    items = response.get("Items", [])
    while response.get("LastEvaluatedKey"):
        response = table.query(
            KeyConditionExpression=Key("PK").eq(partition_key) & Key("SK").begins_with("WRAP#MONTH#"),
            ScanIndexForward=False,
            ExclusiveStartKey=response["LastEvaluatedKey"],
        )
        items.extend(response.get("Items", []))
    return _resp(200, {"items": items})


def monthly_wrap_send_email_handler(event: dict) -> dict:
    """POST /monthly-wraps/email — send a monthly recap or the yearly letter via email."""
    if event.get("httpMethod") == "OPTIONS":
        return _resp(200, {})
    if event.get("httpMethod") != "POST":
        return _resp(405, {"error": "Method not allowed"})

    user_id, error = _monthly_wrap_identity(event)
    if error:
        return error

    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body, validate=True).decode("utf-8")
        except Exception:
            return _resp(400, {"error": "Invalid payload encoding"})
    try:
        payload = json.loads(body) if isinstance(body, str) else body
    except Exception:
        return _resp(400, {"error": "Invalid JSON body"})

    is_yearly = "year" in payload
    if is_yearly and "period" in payload:
        return _resp(400, {"error": "specify either period or year"})
    period = str(payload.get("year" if is_yearly else "period") or "").strip()
    if is_yearly and not re.fullmatch(r"\d{4}", period):
        return _resp(400, {"error": "year must use YYYY format"})
    if not is_yearly and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        return _resp(400, {"error": "period must use YYYY-MM format"})

    table_name = os.environ.get("WRAPS_TABLE", os.environ.get("DIARY_TABLE", "roastfolio-diary"))
    table = instrument_table(boto3.resource("dynamodb").Table(table_name))
    if is_yearly:
        item, error = _load_yearly_wrap(table, user_id, int(period))
        if error:
            return error
    else:
        item = table.get_item(Key={"PK": f"USER#{user_id}", "SK": f"WRAP#MONTH#{period}"}).get("Item")
        if not item:
            return _resp(404, {"error": "Monthly audit not found", "period": period})

    user_profile = db.get_user(user_id)
    if not user_profile:
        return _resp(404, {"error": "User profile not found"})

    import email_service
    default_scope = "me" if is_yearly else "all"
    recipient_scope = str(payload.get("recipientScope") or payload.get("shareWith") or default_scope).strip().lower()
    if recipient_scope == "me":
        primary = email_service.normalize_email(user_profile.get("email"))
        if not email_service.is_valid_email(primary):
            return _resp(400, {"error": "No primary email configured for logged-in user"})
        recipients = [primary]
    else:
        recipients = email_service.get_recipient_emails(user_profile)

    if not recipients:
        return _resp(400, {"error": "No recipient email configured for user"})

    hide_cash_override = payload.get("hideCash") if isinstance(payload.get("hideCash"), bool) else None
    if is_yearly:
        import yearly_email
        send = yearly_email.send_yearly_letter
    else:
        send = email_service.send_monthly_recap_email
    result = send(user_profile, item, recipients=recipients, hide_cash=hide_cash_override)
    if not result.get("success"):
        status_code = 422 if result.get("unverified") else 500
        return _resp(status_code, {"error": result.get("error", "Failed to send recap email")})

    delivered = result.get("recipients") or recipients
    failed = result.get("failed_recipients") or []
    target_label = "me" if recipient_scope == "me" else f"{len(delivered)} recipient(s)"
    return _resp(200, {
        "status": "ok",
        "message": f"Recap email sent to {target_label}" + (f". Not delivered: {', '.join(failed)}" if failed else ""),
        "recipients": delivered,
        "recipientScope": recipient_scope,
        "period": period,
    })



# ── Lambda entry point ────────────────────────────────────────

def _record_roast_display_events(user_id, roast_data, portfolio_change, benchmark_change):
    import roast_tracking

    telemetry = roast_data.get("telemetry", {})
    selection_context = roast_data.get("selectionContext", {})
    event_payload = {
        "eventType": "roast_displayed",
        "userId": user_id or "anonymous",
        "templateId": telemetry.get("templateId", roast_data.get("templateId", "unknown")),
        "scenarioKey": telemetry.get("scenarioKey", roast_data.get("scenarioKey", "unknown")),
        "intensity": telemetry.get("intensity", "unknown"),
        "messageAngle": telemetry.get("messageAngle", "unknown"),
        "structureFamily": telemetry.get("structureFamily", "unknown"),
        "source": telemetry.get("source", selection_context.get("source", "unknown")),
        "scenarioGroup": selection_context.get("scenario", {}).get("scenarioGroup"),
        "outcomeType": selection_context.get("scenario", {}).get("outcomeType"),
        "severity": selection_context.get("scenario", {}).get("severity"),
        "commentaryMode": selection_context.get("commentaryMode"),
        "fallbackReason": selection_context.get("fallbackReason", telemetry.get("fallbackReason")),
        "selectionContext": selection_context,
        "portfolioChange": portfolio_change,
        "benchmarkChange": benchmark_change,
    }
    roast_tracking.record_event(event_payload)
    if (roast_data.get("message") == roast_engine.FALLBACK_ROAST_MESSAGE
            or telemetry.get("source") == "deterministic_fallback"):
        roast_tracking.record_event({**event_payload, "eventType": "roast_fallback_displayed"})


@observe_api
def handler(event, context):
    path = event.get("path", "/prices")

    try:
        # Route diary subresources through the dedicated diary handler.
        if path == "/diary" or path.startswith("/diary/"):
            return diary_handler.lambda_handler(event, context)

        # Route /profile
        if path.endswith("/profile"):
            return profile_handler(event)

        # Route /benchmark-returns (must come before /benchmarks substring check)
        if path.endswith("/benchmark-returns"):
            return benchmark_returns_handler(event)

        # Route /benchmark-daily (must come before /benchmarks substring check)
        if path.endswith("/benchmark-daily"):
            return benchmark_daily_handler(event)

        # Route /benchmarks
        if path.endswith("/benchmarks"):
            return benchmarks_handler(event)


        # Route /tfi/lookup
        if path.endswith("/tfi/lookup"):
            return tfi_lookup_handler(event)

        # Route /search
        if path.endswith("/search"):
            return search_handler(event)

        # Route /asset-analysis
        if path.endswith("/asset-analysis"):
            return asset_analysis_handler(event)

        # Route /favorites
        if path.endswith("/favorites"):
            return favorites_handler(event)

        # Route /portfolios and sub-paths
        if "/portfolios" in path:
            return portfolios_handler(event)

        # Route /retirement-plans and sub-paths
        if "/retirement-plans" in path:
            return retirement_plans_handler(event)

        # Route /roast-events
        if path.endswith("/roast-events"):
            return roast_events_handler(event)

        # Route /roast-report
        if path.endswith("/roast-report"):
            return roast_report_handler(event)

        # Route /monthly-wraps
        if path.endswith("/monthly-wraps/recalculate"):
            return monthly_wrap_recalculate_handler(event)
        if path.endswith("/monthly-wraps/email") or path.endswith("/monthly-wraps/send-email"):
            return monthly_wrap_send_email_handler(event)
        if path.endswith("/monthly-wraps"):
            return monthly_wraps_handler(event)

        # Route /migrate
        if path.endswith("/migrate"):
            from migrate import migrate_handler
            return migrate_handler(event)

        # Route /widget to the lightweight handler
        if path.endswith("/widget"):
            return widget_handler(event)

        if event.get("httpMethod") == "OPTIONS":
            return _resp(200, {})

        request_started = perf_counter()
        prices_view = _prices_view(event)

        # ── History view: on-demand benchmark history (range filter clicked) ──
        if prices_view == "history":
            user_id, _, _ = _get_caller_identity(event)
            benchmark_id = db.DEFAULT_BENCHMARK
            if user_id:
                try:
                    profile = db.get_user(user_id)
                    if profile:
                        bid = profile.get("settings", {}).get("benchmark", db.DEFAULT_BENCHMARK)
                        if bid in db.BENCHMARKS:
                            benchmark_id = bid
                except Exception:
                    pass
            bm_meta   = db.BENCHMARKS[benchmark_id]
            bm_ticker = bm_meta["ticker"]
            try:
                bm_cache = load_benchmark_cache(benchmark_id)
                bm_data  = fetch_benchmark_history(benchmark_id, bm_ticker, bm_cache)
                save_benchmark_cache(benchmark_id, bm_data)
            except Exception as he:
                print(f"{benchmark_id} history fetch error: {he}")
                bm_data = load_benchmark_cache(benchmark_id) or {}
            return _resp(200, {
                "responseMode":  "history",
                "benchmarkId":   benchmark_id,
                "benchmarkName": bm_meta["name"],
                "benchmarkData": _serialize_benchmark_history(bm_data),
                "updatedAt":     datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })

        include_deferred = prices_view == "full"
        s3_cache    = load_s3_cache()
        price_cache = {}
        rates_cache = {}
        wallets_out = {}
        portfolio_id_by_name = {}

        # ── Determine holdings source ─────────────────────────
        # Authenticated users always get their own DynamoDB portfolios.
        # CSV fallback is only used for unauthenticated requests (widget etc.).
        # An authenticated user with no portfolios gets empty data — never
        # another user's CSV data.
        user_id, _, _ = _get_caller_identity(event)
        with observe_stage(path, event.get("httpMethod", "GET"), "portfolio_load"):
            if user_id:
                source_wallets = _load_wallets_from_dynamo(user_id) or {}
                data_source = "dynamodb"
                print(f"Loaded {len(source_wallets)} portfolios from DynamoDB")
                try:
                    for p in portfolios.list_portfolios(user_id):
                        portfolio_id_by_name[p.get("name", p["portfolioId"])] = p["portfolioId"]
                except Exception as pe:
                    print(f"Portfolio metadata load failed (non-fatal): {type(pe).__name__}")
            else:
                source_wallets = _load_wallets_from_csv()
                data_source = "csv"
                print("Unauthenticated request — using CSV fallback")

        # ── Parallel price + bars prefetch ────────────────────
        # Collect every holding ticker plus (for full) the benchmark ticker so
        # the benchmark intraday bars are fetched in the same parallel batch.
        # bars_cache is keyed by ticker symbol — works for any benchmark.
        bars_cache = load_bars_cache() if include_deferred else {}
        all_tickers: set = {
            h.get("ticker") or ""
            for holdings in source_wallets.values()
            for h in holdings
        } - {""}
        # For lite we still prefetch all holdings in parallel; benchmark price
        # is resolved separately via fast_info (no bars needed for lite).
        prefetch_started = perf_counter()
        with observe_stage(path, event.get("httpMethod", "GET"), "market_data_fetch"):
            _prefetch_prices_parallel(
                all_tickers, include_deferred, s3_cache, price_cache,
                bars_cache=bars_cache if include_deferred else None,
            )
        print(f"Parallel prefetch: {perf_counter() - prefetch_started:.3f}s")

        holdings_started = perf_counter()
        with observe_stage(path, event.get("httpMethod", "GET"), "portfolio_valuation"):
            for wallet_name, holdings in source_wallets.items():
                pid = portfolio_id_by_name.get(wallet_name, wallet_name)
                results, total, daily_pln, daily_pct = compute_wallet(
                    user_id, pid,
                    holdings, price_cache, rates_cache, s3_cache,
                    include_bars=include_deferred,
                    # prev-close → current: market-standard daily change shown by brokers.
                    use_intraday=False,
                    bars_cache=bars_cache,
                )
                wallets_out[wallet_name] = {
                    "holdings": results,
                    "total":    total,
                    "dailyPLN": daily_pln,
                    "dailyPct": daily_pct,
                }
        holdings_duration = perf_counter() - holdings_started

        save_s3_cache(s3_cache)

        # Persist updated bars (todayBars + yearBars) so the next full fetch
        # skips expensive history() calls for any ticker, including the benchmark.
        if include_deferred:
            today_str = date.today().isoformat()
            now_ts    = _time.time()
            for ticker, data in price_cache.items():
                if ticker.startswith("FX_"):
                    continue
                if data[4] or data[5]:  # has todayBars or yearBars
                    bars_cache[ticker] = {
                        **bars_cache.get(ticker, {}),
                        "todayBars": data[4], "yearBars": data[5],
                        "ytdPct":    data[3], "ts": bars_cache.get(ticker, {}).get("ts", now_ts), "date": today_str,
                    }

        # ── Compute virtual Summary portfolio ─────────────────
        summary = _build_summary_wallet(wallets_out)

        # ── Determine benchmark for this user ─────────────────
        benchmark_id = db.DEFAULT_BENCHMARK
        if user_id:
            try:
                profile = db.get_user(user_id)
                if profile:
                    benchmark_id = profile.get("settings", {}).get("benchmark", db.DEFAULT_BENCHMARK)
                    if benchmark_id not in db.BENCHMARKS:
                        benchmark_id = db.DEFAULT_BENCHMARK
            except Exception as be:
                print(f"Benchmark settings fetch failed (non-fatal): {be}")
        bm_meta = db.BENCHMARKS[benchmark_id]

        # ── Fetch benchmark data ──────────────────────────────────
        bm_out = {"daily": [], "weekly": [], "intraday": [], "hourly": [], "updated": ""}
        benchmark_daily_pct = None
        wig_daily_pct       = None
        market_carousel = []
        benchmark_started = perf_counter()
        try:
            bm_ticker = bm_meta["ticker"]
            if prices_view == "lite":
                # Fast path: prev-close → current via fast_info (market-standard daily %).
                # No history fetch needed — fast_info has previous_close and last_price.
                benchmark_daily_pct = _compute_benchmark_daily_pct({}, bm_ticker)
                if benchmark_daily_pct is None:
                    # Fallback: try cached daily bars
                    bm_cache = load_benchmark_cache(benchmark_id)
                    benchmark_daily_pct = _compute_benchmark_daily_pct(bm_cache, bm_ticker)
            elif prices_view == "full":
                # Full: fetch today's intraday bars for the 1D chart.
                # Historical data (daily/weekly/monthly) is loaded on-demand via view=history.
                # benchmarkDailyPct intentionally NOT set — gauge is frozen from lite.
                # bars_cache is keyed by ticker symbol — works for any user-selected benchmark.
                bm_cached = bars_cache.get(bm_ticker, {})
                bm_bars_fresh = _time.time() - bm_cached.get("ts", 0) < 180
                if bm_bars_fresh and bm_cached.get("previousClose") and bm_cached.get("todayBars") and isinstance(bm_cached["todayBars"][0], dict):
                    bm_out["intraday"] = bm_cached["todayBars"]
                    bm_out["session"] = bm_cached.get("session")
                    bm_out["previousClose"] = bm_cached["previousClose"]
                    print(f"  {bm_ticker}: intraday bars from cache ({len(bm_out['intraday'])} pts)")
                else:
                    try:
                        benchmark_ticker = yf.Ticker(bm_ticker)
                        intra_df = benchmark_ticker.history(period='1d', interval='1m')
                        bm_out["intraday"] = _to_ts_rows_plain(intra_df) if not intra_df.empty else []
                        metadata = benchmark_ticker.history_metadata or {}
                        bm_out["previousClose"] = metadata.get("chartPreviousClose") or metadata.get("previousClose")
                        session_start, session_end = _regular_session(metadata)
                        bm_out["session"] = {
                            "start": session_start,
                            "end": session_end,
                            "timeZone": metadata.get("exchangeTimezoneName"),
                        }
                        # Store in bars_cache so it is persisted alongside portfolio tickers
                        bars_cache[bm_ticker] = {
                            "todayBars": bm_out["intraday"], "yearBars": bm_cached.get("yearBars", []),
                            "session": bm_out["session"],
                            "previousClose": bm_out["previousClose"],
                            "ytdPct":    bm_cached.get("ytdPct", 0.0),
                            "ts": _time.time(), "date": date.today().isoformat(),
                        }
                    except Exception as intra_err:
                        print(f"{benchmark_id} intraday bars fetch failed (non-fatal): {intra_err}")
                        # Fall back to benchmark history cache (S3 daily key)
                        bm_cache = load_benchmark_cache(benchmark_id)
                        bm_out["intraday"] = bm_cache.get("intraday", [])
                        bm_out["session"] = bm_cache.get("session")
                        bm_out["previousClose"] = bm_cache.get("previousClose")
                benchmark_daily_pct = None  # gauge is owned by lite — don't override

                # Carousel still needs benchmark data; build from intraday
                bm_data_for_carousel = {"intraday": bm_out["intraday"]}
                carousel_cache = {benchmark_id: (bm_data_for_carousel, None)}
                for carousel_id in MARKET_CAROUSEL_IDS:
                    if carousel_id not in db.BENCHMARKS:
                        continue
                    entry = None
                    if carousel_id in carousel_cache:
                        cached_data, cached_pct = carousel_cache[carousel_id]
                        entry = _build_market_carousel_entry(
                            carousel_id, cached_data,
                            cached_pct or _compute_benchmark_daily_pct(cached_data),
                        )
                    else:
                        try:
                            carousel_meta = db.BENCHMARKS[carousel_id]
                            carousel_data = load_benchmark_cache(carousel_id)
                            carousel_pct  = _compute_benchmark_daily_pct(carousel_data, carousel_meta["ticker"])
                            entry = _build_market_carousel_entry(
                                carousel_id,
                                carousel_data,
                                carousel_pct,
                            )
                        except Exception as carousel_err:
                            print(f"{carousel_id} market carousel fetch failed (non-fatal): {carousel_err}")
                    if entry:
                        market_carousel.append(entry)

            if benchmark_daily_pct is not None:
                print(f"{benchmark_id} intraday %: {benchmark_daily_pct:+.2f}%")
            # WIG backward compat
            if benchmark_id == "WIG":
                wig_daily_pct = benchmark_daily_pct
        except Exception as bm_err:
            print(f"{benchmark_id} benchmark section failed (non-fatal): {bm_err}")
        benchmark_duration = perf_counter() - benchmark_started
        if include_deferred:
            save_bars_cache(bars_cache)

        # Keep wig_out alias so widget builder and cached response work
        wig_out = bm_out

        # ── Save lightweight widget snapshot (lite only — it has the intraday %) ──
        if prices_view == "lite":
            try:
                widget_payload = build_widget_payload(s3_cache, wallets_out, wig_daily_pct or benchmark_daily_pct)
                save_widget_cache(widget_payload)
            except Exception as we:
                print(f"Widget snapshot save failed (non-fatal): {we}")

        # ── Response ──────────────────────────────────────────
        # PORTFOLIO_* globals refer to the Summary (aggregate of all wallets).
        # walletSummaries contains per-wallet breakdowns for the carousel.
        # Summary is also included in walletSummaries so the frontend can
        # render it first without special-casing.
        # Wallets ordered by total value descending so carousel + cards show largest first.
        sorted_wallets = sorted(wallets_out.items(), key=lambda x: x[1]["total"], reverse=True)
        wallet_summaries = {}
        all_cashflows = []
        today_str = date.today().isoformat()
        
        for k, v in sorted_wallets:
            pid = portfolio_id_by_name.get(k)
            annual_return = 0.0
            if user_id and pid:
                try:
                    cfs = portfolios.get_portfolio_cashflows(user_id, pid)
                    all_cashflows.extend(cfs)
                    # We copy to avoid mutating the cfs that we extended into all_cashflows,
                    # although get_portfolio_cashflows returns a fresh list, so we can mutate safely.
                    cfs.append((today_str, float(v["total"])))
                    cfs.sort(key=lambda x: x[0])
                    annual_return = round(portfolios.calculate_xirr(cfs), 4)
                except Exception as e:
                    print(f"Wallet XIRR error: {type(e).__name__}")
            wallet_summaries[k] = {"total": v["total"], "dailyPLN": v["dailyPLN"], "dailyPct": v["dailyPct"], "annualReturn": annual_return}

        summary_annual_return = 0.0
        if user_id:
            try:
                all_cashflows.append((today_str, float(summary["total"])))
                all_cashflows.sort(key=lambda x: x[0])
                summary_annual_return = round(portfolios.calculate_xirr(all_cashflows), 4)
            except Exception as e:
                print(f"Summary XIRR error: {type(e).__name__}")

        wallet_summaries["Summary"] = {
            "total":    summary["total"],
            "dailyPLN": summary["dailyPLN"],
            "dailyPct": summary["dailyPct"],
            "annualReturn": summary_annual_return,
        }
        wallet_holdings = {
            k: v["holdings"]
            for k, v in sorted_wallets
        }
        wallet_holdings["Summary"] = summary["holdings"]

        portfolio_ath = None
        wallet_aths = {}
        ath_started = perf_counter()
        if user_id:
            try:
                today_date = snapshots.warsaw_snapshot_date()
                portfolio_ath = snapshots.get_portfolio_ath(user_id, "summary")
                for wallet_name in wallet_summaries:
                    pid = "summary" if wallet_name == "Summary" else portfolio_id_by_name.get(wallet_name)
                    if not pid:
                        continue

                    if wallet_name != "Summary":
                        wallet_aths[wallet_name] = snapshots.get_portfolio_ath(user_id, pid)
            except Exception as err:
                print(f"Snapshot/ATH load failed (non-fatal): {type(err).__name__}")
        ath_duration = perf_counter() - ath_started

        benchmark_live_prices = {}
        if prices_view == "full":
            for b_id, b_meta in db.BENCHMARKS.items():
                price = None
                if b_id == benchmark_id:
                    if bm_out.get("intraday"):
                        price = bm_out["intraday"][-1]["c"]
                else:
                    for item in market_carousel:
                        if item["id"] == b_id:
                            if item.get("sparkline"):
                                price = item["sparkline"][-1]["c"]
                            break
                if price is None:
                    try:
                        b_cache = load_benchmark_cache(b_id)
                        if b_cache:
                            if b_cache.get("intraday"):
                                price = b_cache["intraday"][-1]["c"]
                            elif b_cache.get("daily"):
                                price = b_cache["daily"][-1]["c"]
                    except Exception:
                        pass
                if price is not None:
                    benchmark_live_prices[b_id] = float(price)

        payload = {
            "updatedAt":               datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "responseMode":            prices_view,
            "walletSummaries":         wallet_summaries,
            "walletHoldings":          wallet_holdings,
            "portfolioData":           summary["holdings"],  # movers table uses Summary
            "portfolioTotalValue":     summary["total"],
            "benchmarkLivePrices":     benchmark_live_prices,
            "portfolioDailyChangePLN": summary["dailyPLN"],
            "portfolioDailyChangePCT": summary["dailyPct"],
            "portfolioAth":            portfolio_ath,
            "walletAths":              wallet_aths,
            "walletPortfolioIds":      portfolio_id_by_name,
            # benchmark fields (user-specific)
            "benchmarkId":             benchmark_id,
            "benchmarkName":           bm_meta["name"],
            "benchmarkDailyPct":       benchmark_daily_pct,
            # Full sends only today's intraday bars (chart 1D view).
            # Historical data (daily/weekly/monthly) is fetched on-demand via view=history.
            "benchmarkData":           bm_out if include_deferred else None,
            "marketCarousel":          market_carousel,
            # legacy WIG fields kept for backward compat
            "wigDailyPct":             wig_daily_pct,
            "wigData":                 wig_out if include_deferred else None,
            "dataSource":              data_source,
        }
        
        roast_data = None
        if prices_view in ("lite", "full") and user_id:
            try:
                roast_bm_pct = benchmark_daily_pct
                if roast_bm_pct is None:
                    roast_bm_pct = _compute_benchmark_daily_pct({}, bm_meta["ticker"])
                    if roast_bm_pct is None:
                        bm_cache = load_benchmark_cache(benchmark_id)
                        roast_bm_pct = _compute_benchmark_daily_pct(bm_cache, bm_meta["ticker"]) or 0.0

                # Compute best/worst assets from summary holdings by PLN daily gain/loss
                holdings_list = summary.get("holdings", []) if summary.get("holdings") else []

                def _get_holding_daily_pln(h):
                    if h.get("dailyChangePLN") is not None:
                        return float(h.get("dailyChangePLN"))
                    cv = float(h.get("currentValue", h.get("value", 0.0)))
                    pct = float(h.get("dailyChangePct", 0.0))
                    return round(cv * pct / 100.0, 2)

                sorted_holdings = sorted(holdings_list, key=_get_holding_daily_pln, reverse=True)

                best_h = sorted_holdings[0] if len(sorted_holdings) > 0 else {}
                second_best_h = sorted_holdings[1] if len(sorted_holdings) > 1 else {}
                worst_h = sorted_holdings[-1] if len(sorted_holdings) > 0 else {}
                second_worst_h = sorted_holdings[-2] if len(sorted_holdings) > 1 else {}

                best_pln = _get_holding_daily_pln(best_h) if best_h else 0.0
                second_best_pln = _get_holding_daily_pln(second_best_h) if second_best_h else None
                worst_pln = _get_holding_daily_pln(worst_h) if worst_h else 0.0
                second_worst_pln = _get_holding_daily_pln(second_worst_h) if second_worst_h else None

                # Compute drawdown from ATH
                ath_val = float(portfolio_ath.get("athValue", 0)) if portfolio_ath else 0.0
                dd_pct = ((summary["total"] - ath_val) / ath_val * 100) if ath_val > 0 and summary["total"] < ath_val else 0.0

                is_new_ath = (summary["total"] >= ath_val - 0.50) and (summary.get("dailyPct", 0.0) >= 0) if ath_val > 0 else False

                curr_snap = {
                    "totalPortfolioValue": summary["total"],
                    "portfolioValue": summary["total"],
                    "dailyChangePct": summary["dailyPct"],
                    "portfolioReturnPercent": summary["dailyPct"],
                    "isAth": is_new_ath,
                    "isNewAth": is_new_ath,
                    "topAssetPct": best_h.get("dailyChangePct", 0.0),
                    "secondTopAssetPct": second_best_h.get("dailyChangePct") if len(sorted_holdings) > 1 else None,
                    "topAssetPLN": best_pln,
                    "secondTopAssetPLN": second_best_pln,
                    "worstAssetPct": worst_h.get("dailyChangePct", 0.0),
                    "secondWorstAssetPct": second_worst_h.get("dailyChangePct") if len(sorted_holdings) > 1 else None,
                    "worstAssetPLN": worst_pln,
                    "secondWorstAssetPLN": second_worst_pln,
                    "dailyBestAsset": best_h.get("ticker", best_h.get("name")),
                    "dailyWorstAsset": worst_h.get("ticker", worst_h.get("name")),
                    "drawdownPct": dd_pct,
                    "currency": "PLN",
                    "holdingsCount": len(sorted_holdings),
                    "holdings": holdings_list,
                }
                bench_snap = {
                    "dailyChangePct": float(roast_bm_pct),
                    "benchmarkReturnPercent": float(roast_bm_pct)
                }
                roast_data = roast_engine.generate_daily_roast(
                    user_id=user_id,
                    current_snapshot=curr_snap,
                    benchmark_snapshot=bench_snap,
                    enable_ai=False,
                    enable_retry=False
                )

                if roast_data and isinstance(roast_data, dict):
                    try:
                        _record_roast_display_events(
                            user_id, roast_data, summary.get("dailyPct"), roast_bm_pct
                        )
                    except Exception as track_err:
                        print(f"Backend roast telemetry error (non-fatal): {type(track_err).__name__}")
            except Exception as e:
                print(f"Roast generation failed (non-fatal): {type(e).__name__}")

        payload["roastData"] = roast_data

        total_duration = perf_counter() - request_started
        print(
            f"/prices view={prices_view} timings "
            f"holdings={holdings_duration:.2f}s "
            f"benchmark={benchmark_duration:.2f}s "
            f"ath={ath_duration:.2f}s "
            f"total={total_duration:.2f}s"
        )
        return _resp(200, payload)

    except Exception as e:
        print(f"FATAL: {type(e).__name__}")
        return _resp(500, {"error": str(e)})
