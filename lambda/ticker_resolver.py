"""
Generic ISIN and illiquid/dead ticker alias resolver for Roastfolio.

Combines:
  1. OpenFIGI ISIN-to-exchange-ticker mapping (no API key required, graceful fallback).
  2. Exchange liquidity ranking (primary exchanges first, Stuttgart .SG stubs last).
  3. Yahoo Finance probing for separate live/intraday vs. daily-history coverage.
  4. In-memory + S3-persisted alias cache (`data/ticker_alias_cache.json`, 14-day TTL)
     shared across /prices, /search, /asset-analysis, and nightly/recalculated snapshots.
"""

from __future__ import annotations

import json
import os
import re
import time as _time
import urllib.request
from typing import Any

import boto3
import yfinance as yf

CACHE_BUCKET = os.environ.get("CACHE_BUCKET", "")
ALIAS_CACHE_KEY = "data/ticker_alias_cache.json"
ALIAS_TTL_SECONDS = 14 * 24 * 3600  # 14 days

_ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")

# OpenFIGI exchCode → (Yahoo suffix, human exchange label)
_OPENFIGI_EXCH_MAP: dict[str, tuple[str, str]] = {
    "PW": (".WA", "WSE"),
    "WA": (".WA", "WSE"),
    "GY": (".DE", "XETRA"),
    "GR": (".DE", "XETRA"),
    "GF": (".DE", "XETRA"),
    "GE": (".DE", "XETRA"),
    "NA": (".AS", "AMS"),
    "FP": (".PA", "PAR"),
    "LN": (".L", "LSE"),
    "SW": (".SW", "EBS"),
    "SE": (".SW", "EBS"),
    "IM": (".MI", "MIL"),
    "SM": (".MC", "MCE"),
    "BB": (".BR", "BRU"),
    "AV": (".VI", "VIE"),
    "FH": (".HE", "HEL"),
    "US": ("", "US"),
    "UN": ("", "NYSE"),
    "UQ": ("", "NASDAQ"),
    "UW": ("", "NASDAQ"),
    "UA": ("", "AMEX"),
}

# Exchange suffix preference order (lower = preferred)
_SUFFIX_PRIORITY: dict[str, int] = {
    ".WA": 1,
    ".DE": 2,
    ".AS": 3,
    ".PA": 4,
    ".L": 5,
    "": 6,
    ".SW": 7,
    ".MI": 8,
    ".MC": 8,
    ".BR": 8,
    ".VI": 8,
    ".HE": 8,
    ".F": 15,
    ".MU": 16,
    ".DU": 16,
    ".BE": 16,
    ".HM": 16,
    ".HA": 16,
    ".SG": 99,
}

# Built-in seed aliases for known cross-listed ISIN stubs (used immediately even offline)
_SEED_ALIASES: dict[str, dict[str, Any]] = {
    "GB00BLD4ZL17": {
        "liveSymbol": "BITC.PA",
        "liveCurrency": "EUR",
        "historySymbol": "BITC.L",
        "historyCurrency": "USD",
    },
}

_memory_cache: dict[str, dict[str, Any]] | None = None
_s3_client = None


def _get_s3():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3")
    return _s3_client


def _symbol_suffix(symbol: str) -> str:
    sym = str(symbol or "").strip().upper()
    if "." not in sym:
        return ""
    return "." + sym.rsplit(".", 1)[1]


def is_isin_stub_symbol(symbol: str | None) -> bool:
    """Return True if symbol looks like an ISIN or ISIN.<EXCH> (e.g. GB00BLD4ZL17.SG)."""
    raw = str(symbol or "").strip().upper()
    if not raw:
        return False
    base = raw.split(".", 1)[0]
    return bool(_ISIN_RE.match(base))


def extract_isin_base(symbol: str | None) -> str | None:
    raw = str(symbol or "").strip().upper()
    if not raw:
        return None
    base = raw.split(".", 1)[0]
    return base if _ISIN_RE.match(base) else None


def exchange_priority(symbol: str) -> int:
    """Lower rank = higher priority / liquidity."""
    sym = str(symbol or "").strip().upper()
    suffix = _symbol_suffix(sym)
    prio = _SUFFIX_PRIORITY.get(suffix, 20)
    if is_isin_stub_symbol(sym):
        prio += 50
    return prio


def rank_search_results(results: list[dict]) -> list[dict]:
    """Sort non-owned search results by exchange liquidity (demoting .SG / ISIN stubs)."""
    return sorted(
        results,
        key=lambda item: (
            0 if item.get("isOwned") else 1,
            exchange_priority(item.get("symbol", "")),
        ),
    )


def load_alias_cache() -> dict[str, dict[str, Any]]:
    global _memory_cache
    if _memory_cache is not None:
        return _memory_cache
    cache: dict[str, dict[str, Any]] = {}
    bucket = os.environ.get("CACHE_BUCKET", "") or CACHE_BUCKET
    if bucket:
        try:
            obj = _get_s3().get_object(Bucket=bucket, Key=ALIAS_CACHE_KEY)
            raw = json.loads(obj["Body"].read())
            if isinstance(raw, dict):
                cache = raw
        except Exception:
            pass
    _memory_cache = cache
    return _memory_cache


def save_alias_cache(cache: dict[str, dict[str, Any]]) -> None:
    global _memory_cache
    _memory_cache = cache
    bucket = os.environ.get("CACHE_BUCKET", "") or CACHE_BUCKET
    if not bucket:
        return
    try:
        _get_s3().put_object(
            Bucket=bucket,
            Key=ALIAS_CACHE_KEY,
            Body=json.dumps(cache),
            ContentType="application/json",
        )
    except Exception as err:
        print(f"[ticker_resolver] S3 alias cache save failed (non-fatal): {err}")


def reset_memory_cache() -> None:
    """Clear in-memory alias cache (primarily for unit tests)."""
    global _memory_cache
    _memory_cache = None


def lookup_openfigi_by_isin(isin: str, timeout: float = 4.0) -> list[dict[str, str]]:
    """Query OpenFIGI public API to map an ISIN to liquid Yahoo-format candidate listings."""
    code = str(isin or "").strip().upper()
    if not _ISIN_RE.match(code):
        return []
    try:
        req = urllib.request.Request(
            "https://api.openfigi.com/v3/mapping",
            data=json.dumps([{"idType": "ID_ISIN", "idValue": code}]).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "roastfolio/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read())
    except Exception as err:
        print(f"[ticker_resolver] OpenFIGI lookup failed: {type(err).__name__}")
        return []

    if not isinstance(payload, list) or not payload:
        return []
    rows = payload[0].get("data") or []
    seen: set[str] = set()
    candidates: list[dict[str, str]] = []
    for row in rows:
        ticker_raw = str(row.get("ticker") or "").strip().upper()
        exch = str(row.get("exchCode") or "").strip().upper()
        if not ticker_raw or exch not in _OPENFIGI_EXCH_MAP:
            continue
        # Skip currency-suffixed duplicate tickers like BITCCHF / BITCEUR when base ticker exists
        if " " in ticker_raw or "/" in ticker_raw or len(ticker_raw) > 10:
            continue
        suffix, exch_label = _OPENFIGI_EXCH_MAP[exch]
        yf_symbol = f"{ticker_raw}{suffix}"
        if yf_symbol in seen:
            continue
        seen.add(yf_symbol)
        sec_type = str(row.get("securityType2") or row.get("securityType") or "Equity").strip()
        if "FUND" in sec_type.upper() or "ETP" in sec_type.upper() or "ETF" in sec_type.upper():
            sec_type = "ETF"
        candidates.append({
            "symbol": yf_symbol,
            "name": str(row.get("name") or yf_symbol).strip().title(),
            "exchange": exch_label,
            "type": sec_type,
            "isin": code,
        })

    candidates.sort(key=lambda item: exchange_priority(item["symbol"]))
    return candidates


def _probe_yahoo_symbol(symbol: str, check_intraday: bool = True) -> dict[str, Any] | None:
    """Probe a Yahoo Finance symbol for live price, currency, 5d daily bars, and 2d/1m intraday bars."""
    try:
        t = yf.Ticker(symbol)
        fi = t.fast_info
        lp = getattr(fi, "last_price", None)
        pc = getattr(fi, "previous_close", None)
        curr = getattr(fi, "currency", None)
        h5 = t.history(period="5d", interval="1d")
        daily_bars = len(h5) if h5 is not None and not h5.empty else 0
        if (lp is None or lp <= 0) and daily_bars > 0:
            closes = h5["Close"].dropna().tolist()
            if closes:
                lp = float(closes[-1])
                pc = float(closes[-2]) if len(closes) >= 2 else lp
        if not lp or lp <= 0:
            return None
        intraday_bars = 0
        if check_intraday:
            try:
                h1m = t.history(period="2d", interval="1m")
                intraday_bars = len(h1m) if h1m is not None and not h1m.empty else 0
            except Exception:
                intraday_bars = 0
        return {
            "symbol": symbol,
            "currency": str(curr).upper() if curr else None,
            "lastPrice": float(lp),
            "prevClose": float(pc) if pc else float(lp),
            "dailyBars": daily_bars,
            "intradayBars": intraday_bars,
        }
    except Exception:
        return None


def _discover_candidates_for_symbol(ticker_sym: str) -> list[str]:
    """Gather candidate Yahoo symbols for a dead/illiquid ticker via OpenFIGI + Yahoo search."""
    candidates: list[str] = []
    seen = {str(ticker_sym or "").strip().upper()}

    isin = extract_isin_base(ticker_sym)
    if isin:
        for item in lookup_openfigi_by_isin(isin):
            sym = item["symbol"].upper()
            if sym not in seen:
                seen.add(sym)
                candidates.append(sym)
        # Also try common European exchange suffixes for the first discovered base ticker
        if candidates:
            base_ticker = candidates[0].split(".", 1)[0]
            for sfx in (".PA", ".L", ".DE", ".AS", ".SW", ".WA"):
                cand = f"{base_ticker}{sfx}"
                if cand not in seen:
                    seen.add(cand)
                    candidates.append(cand)
    return candidates


def resolve_alias(ticker_sym: str | None, allow_network: bool = True) -> dict[str, Any] | None:
    """
    Resolve a dead/ISIN-stub ticker to cached `{liveSymbol, liveCurrency, historySymbol, historyCurrency}`.
    Returns None if no alias is needed or none could be found.
    """
    raw = str(ticker_sym or "").strip().upper()
    if not raw:
        return None

    now = _time.time()
    cache = load_alias_cache()
    cached = cache.get(raw)
    if cached and (now - float(cached.get("resolvedAt", 0))) < ALIAS_TTL_SECONDS:
        return cached

    # Check built-in seed aliases by ISIN base
    isin = extract_isin_base(raw)
    if isin and isin in _SEED_ALIASES:
        entry = {**_SEED_ALIASES[isin], "resolvedAt": now}
        cache[raw] = entry
        return entry

    if not allow_network:
        return None

    candidates = _discover_candidates_for_symbol(raw)
    if not candidates:
        return None

    probed: list[dict[str, Any]] = []
    for sym in candidates[:8]:
        info = _probe_yahoo_symbol(sym, check_intraday=True)
        if info:
            probed.append(info)

    if not probed:
        return None

    # Best live/intraday listing: most intraday bars, then highest exchange priority
    best_live = max(
        probed,
        key=lambda p: (p["intradayBars"], p["dailyBars"], -exchange_priority(p["symbol"])),
    )
    # Best daily-history listing: most daily bars (>=3 preferred), then exchange priority
    best_history = max(
        probed,
        key=lambda p: (p["dailyBars"], p["intradayBars"], -exchange_priority(p["symbol"])),
    )

    entry = {
        "liveSymbol": best_live["symbol"],
        "liveCurrency": best_live["currency"],
        "historySymbol": best_history["symbol"],
        "historyCurrency": best_history["currency"],
        "resolvedAt": now,
    }
    cache[raw] = entry
    save_alias_cache(cache)
    return entry


def resolve_live_symbol(ticker_sym: str | None, allow_network: bool = True) -> tuple[str | None, str | None]:
    """Return (symbol, currency_override) for live price & intraday bar fetching."""
    alias = resolve_alias(ticker_sym, allow_network=allow_network)
    if alias and alias.get("liveSymbol"):
        return alias["liveSymbol"], alias.get("liveCurrency")
    return ticker_sym, None


def resolve_history_symbol(ticker_sym: str | None, allow_network: bool = True) -> tuple[str | None, str | None]:
    """Return (symbol, currency_override) for daily historical charts & snapshots."""
    alias = resolve_alias(ticker_sym, allow_network=allow_network)
    if alias and alias.get("historySymbol"):
        return alias["historySymbol"], alias.get("historyCurrency")
    return ticker_sym, None


def discover_isin_search_candidates(isin: str) -> list[dict[str, str]]:
    """
    Return ranked liquid exchange listings for an ISIN search query using OpenFIGI.
    Safe to call in `/search?q=<ISIN>` for any country's ISIN.
    """
    return lookup_openfigi_by_isin(isin)
