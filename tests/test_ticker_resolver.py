import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lambda"))

import ticker_resolver


def test_exchange_priority_and_rank_search_results():
    results = [
        {"symbol": "GB00BLD4ZL17.SG", "name": "Stub", "exchange": "STU"},
        {"symbol": "BITC.SW", "name": "SIX", "exchange": "EBS"},
        {"symbol": "BITC.PA", "name": "Paris", "exchange": "PAR"},
        {"symbol": "VWCE.DE", "name": "Xetra", "exchange": "XETRA"},
        {"symbol": "CDR.WA", "name": "Warsaw", "exchange": "WSE"},
        {"symbol": "OWNED.SG", "name": "Owned", "exchange": "In Portfolio", "isOwned": True},
    ]
    ranked = ticker_resolver.rank_search_results(results)
    assert [r["symbol"] for r in ranked] == [
        "OWNED.SG",
        "CDR.WA",
        "VWCE.DE",
        "BITC.PA",
        "BITC.SW",
        "GB00BLD4ZL17.SG",
    ]


def test_lookup_openfigi_by_isin_maps_and_sorts_exchanges():
    fake_payload = [
        {
            "data": [
                {"ticker": "ETF1", "exchCode": "SW", "name": "GLOBAL ETF", "securityType2": "Mutual Fund"},
                {"ticker": "ETF1", "exchCode": "FP", "name": "GLOBAL ETF", "securityType2": "ETF"},
                {"ticker": "ETF1", "exchCode": "GY", "name": "GLOBAL ETF", "securityType2": "ETF"},
                {"ticker": "ETF1CHF", "exchCode": "BW", "name": "IGNORED MTF", "securityType2": "ETF"},
            ]
        }
    ]

    class FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self):
            return json.dumps(fake_payload).encode("utf-8")

    with patch("urllib.request.urlopen", return_value=FakeResp()):
        items = ticker_resolver.lookup_openfigi_by_isin("IE00B0000001")

    assert [i["symbol"] for i in items] == ["ETF1.DE", "ETF1.PA", "ETF1.SW"]
    assert all(i["isin"] == "IE00B0000001" for i in items)


def test_resolve_alias_picks_best_live_and_history_and_caches_in_s3():
    ticker_resolver.reset_memory_cache()
    saved_bodies = []

    mock_s3 = MagicMock()
    mock_s3.get_object.side_effect = Exception("NoSuchKey")
    mock_s3.put_object.side_effect = lambda **kw: saved_bodies.append(json.loads(kw["Body"]))

    def fake_probe(sym, check_intraday=True):
        data = {
            "NEWX.PA": {"symbol": "NEWX.PA", "currency": "EUR", "lastPrice": 50.0, "prevClose": 49.5, "dailyBars": 1, "intradayBars": 180},
            "NEWX.L": {"symbol": "NEWX.L", "currency": "USD", "lastPrice": 55.0, "prevClose": 54.0, "dailyBars": 5, "intradayBars": 30},
        }
        return data.get(sym)

    with patch.dict("os.environ", {"CACHE_BUCKET": "test-bucket"}), \
         patch.object(ticker_resolver, "_get_s3", return_value=mock_s3), \
         patch.object(ticker_resolver, "lookup_openfigi_by_isin", return_value=[
             {"symbol": "NEWX.PA", "name": "New ETP", "exchange": "PAR", "type": "ETF", "isin": "IE00TEST0001"},
             {"symbol": "NEWX.L", "name": "New ETP", "exchange": "LSE", "type": "ETF", "isin": "IE00TEST0001"},
         ]), \
         patch.object(ticker_resolver, "_probe_yahoo_symbol", side_effect=fake_probe):
        live_sym, live_curr = ticker_resolver.resolve_live_symbol("IE00TEST0001.SG")
        hist_sym, hist_curr = ticker_resolver.resolve_history_symbol("IE00TEST0001.SG")

    assert (live_sym, live_curr) == ("NEWX.PA", "EUR")
    assert (hist_sym, hist_curr) == ("NEWX.L", "USD")
    assert len(saved_bodies) == 1
    assert saved_bodies[0]["IE00TEST0001.SG"]["liveSymbol"] == "NEWX.PA"
    assert saved_bodies[0]["IE00TEST0001.SG"]["historySymbol"] == "NEWX.L"

    # Verify reload from S3 cache skips network/probing
    ticker_resolver.reset_memory_cache()
    mock_s3_read = MagicMock()
    mock_s3_read.get_object.return_value = {"Body": io.BytesIO(json.dumps(saved_bodies[0]).encode("utf-8"))}
    with patch.dict("os.environ", {"CACHE_BUCKET": "test-bucket"}), \
         patch.object(ticker_resolver, "_get_s3", return_value=mock_s3_read), \
         patch.object(ticker_resolver, "lookup_openfigi_by_isin", side_effect=AssertionError("Should hit cache")):
        assert ticker_resolver.resolve_live_symbol("IE00TEST0001.SG") == ("NEWX.PA", "EUR")
        assert ticker_resolver.resolve_history_symbol("IE00TEST0001.SG") == ("NEWX.L", "USD")
