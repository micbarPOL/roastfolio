import pytest

pytestmark = pytest.mark.full

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "lambda"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import handler  # noqa: E402
import observability  # noqa: E402


class PortfolioHandlerTests(unittest.TestCase):
    def setUp(self):
        self.auth_patch = patch.object(handler, "_require_role", return_value=("user-1", None))
        self.auth_patch.start()
        self.addCleanup(self.auth_patch.stop)

    def _event(self, method, path, path_params=None, body=None, query=None):
        return {
            "httpMethod": method,
            "path": path,
            "pathParameters": path_params or {},
            "body": body,
            "queryStringParameters": query,
        }

    def test_asset_analysis_preserves_quote_and_reporting_currencies(self):
        ticker = MagicMock()
        ticker.info = {"currency": "GBp", "financialCurrency": "USD"}
        ticker.history.return_value.iterrows.return_value = []
        with patch.object(handler.yf, "Ticker", return_value=ticker), patch.object(
            handler.portfolios, "list_portfolios", return_value=[]
        ):
            response = handler.asset_analysis_handler(self._event(
                "GET", "/asset-analysis", query={"ticker": "TEST.L"}
            ))
        self.assertEqual(response["statusCode"], 200)
        payload = json.loads(response["body"])
        self.assertEqual(payload["currency"], "GBp")
        self.assertEqual(payload["financialCurrency"], "USD")

    def test_get_transactions_route(self):
        with patch.object(handler.portfolios, "list_transactions", return_value=[{"transactionId": "1"}]) as mock_list:
            resp = handler.portfolios_handler(self._event(
                "GET",
                "/portfolios/xtb/transactions",
                {"portfolioId": "xtb"},
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["transactions"], [{"transactionId": "1"}])
        mock_list.assert_called_once_with("user-1", "xtb", limit=200)

    def test_get_transactions_route_honors_limit_query(self):
        with patch.object(handler.portfolios, "list_transactions", return_value=[{"transactionId": "1"}]) as mock_list:
            resp = handler.portfolios_handler(self._event(
                "GET",
                "/portfolios/xtb/transactions",
                {"portfolioId": "xtb"},
                query={"limit": "1000"},
            ))
        self.assertEqual(resp["statusCode"], 200)
        mock_list.assert_called_once_with("user-1", "xtb", limit=1000)

    def test_post_transaction_route(self):
        with patch.object(handler.portfolios, "record_transaction", return_value={"transactionId": "tx-1", "type": "BUY", "transactionDate": "2026-09-10"}) as mock_record, \
             patch.object(handler.snapshots, "recalculate_portfolio_snapshots_from_date", return_value={"updated": 2}) as mock_recalc, \
             patch.object(handler.snapshots, "recalculate_summary_snapshots_from_date", return_value=1) as mock_summary:
            resp = handler.portfolios_handler(self._event(
                "POST",
                "/portfolios/xtb/transactions",
                {"portfolioId": "xtb"},
                body=json.dumps({"type": "BUY", "ticker": "AAPL", "quantity": 1}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["transactionId"], "tx-1")
        self.assertEqual(body["recalculated"], {"updated": 2})
        self.assertEqual(body["summaryUpdated"], 1)
        mock_record.assert_called_once()
        self.assertEqual(mock_recalc.call_count, 1)
        self.assertEqual(mock_recalc.call_args[0], ("user-1", "xtb", "2026-09-10"))
        self.assertFalse(mock_recalc.call_args[1].get("is_cash_only"))
        mock_summary.assert_called_once_with("user-1", "2026-09-10")

    def test_post_transaction_route_returns_warning_when_recalc_fails(self):
        with patch.object(handler.portfolios, "record_transaction", return_value={"transactionId": "tx-1", "type": "BUY", "transactionDate": "2026-09-10"}), \
             patch.object(handler.snapshots, "recalculate_portfolio_snapshots_from_date", side_effect=RuntimeError("boom")), \
             patch.object(handler.snapshots, "recalculate_summary_snapshots_from_date") as mock_summary:
            resp = handler.portfolios_handler(self._event(
                "POST",
                "/portfolios/xtb/transactions",
                {"portfolioId": "xtb"},
                body=json.dumps({"type": "BUY", "ticker": "AAPL", "quantity": 1}),
            ))

        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["transactionId"], "tx-1")
        self.assertIn("historyRecalcWarning", body)
        mock_summary.assert_not_called()

    def test_put_transaction_route_updates_and_recalculates_history(self):
        update_result = {
            "transaction": {"transactionId": "tx-1", "transactionDate": "2025-05-04"},
            "recalculateFrom": "2025-05-01",
        }
        with patch.object(handler.portfolios, "update_transaction", return_value=update_result) as mock_update, \
             patch.object(handler.snapshots, "recalculate_portfolio_snapshots_from_date", return_value={"updated": 4}) as mock_recalc, \
             patch.object(handler.snapshots, "recalculate_summary_snapshots_from_date", return_value=2) as mock_summary:
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/transactions/tx-1",
                {"portfolioId": "xtb", "transactionId": "tx-1"},
                body=json.dumps({"quantity": 2, "price": 125, "transactionDate": "2025-05-04"}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["transaction"], {"transactionId": "tx-1", "transactionDate": "2025-05-04"})
        self.assertEqual(body["recalculated"], {"updated": 4})
        self.assertEqual(body["summaryUpdated"], 2)
        mock_update.assert_called_once_with(
            "user-1",
            "xtb",
            "tx-1",
            {"quantity": 2, "price": 125, "transactionDate": "2025-05-04"},
        )
        self.assertEqual(mock_recalc.call_count, 1)
        self.assertEqual(mock_recalc.call_args[0], ("user-1", "xtb", "2025-05-01"))
        self.assertFalse(mock_recalc.call_args[1].get("is_cash_only"))
        mock_summary.assert_called_once_with("user-1", "2025-05-01")

    def test_post_transaction_invalid_json(self):
        resp = handler.portfolios_handler(self._event(
            "POST",
            "/portfolios/xtb/transactions",
            {"portfolioId": "xtb"},
            body="{bad json",
        ))
        self.assertEqual(resp["statusCode"], 400)

    def test_get_portfolio_includes_transactions_and_holdings(self):
        with patch.object(handler.portfolios, "get_portfolio", return_value={"portfolioId": "xtb", "name": "XTB"}), \
             patch.object(handler.portfolios, "list_holdings", return_value=[{"holdingId": "aapl"}]), \
             patch.object(handler.portfolio_avco, "load_portfolio_avco", return_value={
                 "active": [{
                     "holding_id": "aapl",
                     "avco": 100,
                     "realized_return": 12,
                     "unrealized_return": 25,
                     "dividends_received": 3,
                     "total_return": 40,
                     "gamification": {"badges": {}},
                 }],
                 "closed": [{
                     "holding_id": "msft",
                     "ticker": "MSFT",
                     "name": "Microsoft",
                     "status": "CLOSED",
                     "shares": 0,
                     "avco": 0,
                     "realized_return": 20,
                     "unrealized_return": 0,
                     "dividends_received": 5,
                     "total_return": 25,
                     "first_buy_date": "2025-01-01",
                     "last_sell_date": "2026-01-01",
                     "gamification": {"badges": {}},
                 }],
                 "updated_at": "2026-07-03T10:00:00Z",
             }), \
             patch.object(handler.portfolios, "list_transactions", return_value=[{"transactionId": "tx-1"}]):
            resp = handler.portfolios_handler(self._event(
                "GET",
                "/portfolios/xtb",
                {"portfolioId": "xtb"},
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["holdings"][0]["avco"], 100)
        self.assertEqual(body["holdings"][0]["totalReturn"], 40)
        self.assertEqual(body["closedHoldings"][0]["holdingId"], "msft")
        self.assertEqual(body["closedHoldings"][0]["totalReturn"], 25)
        self.assertEqual(body["closedHoldings"][0]["firstBuyDate"], "2025-01-01")
        self.assertEqual(body["transactions"], [{"transactionId": "tx-1"}])

    def test_validation_error_returns_400(self):
        with patch.object(handler.portfolios, "record_transaction", side_effect=ValueError("Insufficient quantity for SELL transaction")):
            resp = handler.portfolios_handler(self._event(
                "POST",
                "/portfolios/xtb/transactions",
                {"portfolioId": "xtb"},
                body=json.dumps({"type": "SELL", "ticker": "AAPL", "quantity": 99}),
            ))
        self.assertEqual(resp["statusCode"], 400)
        body = json.loads(resp["body"])
        self.assertIn("Insufficient quantity", body["error"])

    def test_get_snapshots_route(self):
        with patch.object(handler.snapshots, "list_snapshots", return_value=[{"snapshotDate": "2026-05-11"}]) as mock_list:
            resp = handler.portfolios_handler(self._event(
                "GET",
                "/portfolios/xtb/snapshots",
                {"portfolioId": "xtb"},
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["snapshots"], [{"snapshotDate": "2026-05-11"}])
        mock_list.assert_called_once_with("user-1", "xtb")

    def test_get_ath_route(self):
        with patch.object(handler.snapshots, "get_portfolio_ath", return_value={"athValue": 1234, "athSource": "AUTO"}) as mock_get:
            resp = handler.portfolios_handler(self._event(
                "GET",
                "/portfolios/xtb/ath",
                {"portfolioId": "xtb"},
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["ath"]["athValue"], 1234)
        mock_get.assert_called_once_with("user-1", "xtb")

    def test_put_manual_ath_route(self):
        with patch.object(handler.snapshots, "set_manual_ath", return_value={"athValue": 1500, "athSource": "MANUAL"}) as mock_set:
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/ath",
                {"portfolioId": "xtb"},
                body=json.dumps({"athValue": 1500, "athDate": "2026-05-01"}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["ath"]["athSource"], "MANUAL")
        mock_set.assert_called_once_with("user-1", "xtb", 1500, "2026-05-01")

    def test_put_auto_ath_route_recalculates(self):
        with patch.object(handler.snapshots, "recalculate_ath", return_value={"athValue": 1200, "athSource": "AUTO"}) as mock_recalc:
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/ath",
                {"portfolioId": "xtb"},
                body=json.dumps({"athSource": "AUTO"}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["ath"]["athSource"], "AUTO")
        mock_recalc.assert_called_once_with("user-1", "xtb")

    def test_search_handler_returns_yahoo_autocomplete_shape(self):
        fake_search = type("FakeSearch", (), {
            "quotes": [{
                "symbol": "AAPL",
                "longname": "Apple Inc.",
                "exchDisp": "NASDAQ",
                "typeDisp": "Equity",
            }]
        })()
        with patch.object(handler.yf, "Search", return_value=fake_search) as mock_search:
            resp = handler.search_handler({
                "httpMethod": "GET",
                "queryStringParameters": {"q": "aapl"},
            })
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["results"][0]["symbol"], "AAPL")
        self.assertEqual(body["results"][0]["name"], "Apple Inc.")
        self.assertEqual(body["results"][0]["exchange"], "NASDAQ")
        mock_search.assert_called_once_with("aapl", max_results=10)

    def test_search_handler_resolves_isin_query_and_cleans_xwar_name(self):
        fake_search = type("FakeSearch", (), {
            "quotes": [
                {
                    "symbol": "CDR.WA",
                    "shortname": "CDR C.XWAR PLN",
                    "exchDisp": "WSE",
                    "typeDisp": "Equity",
                },
                {
                    "symbol": "PLOPTTC00011.SG",
                    "longname": "CD Projekt S.A.",
                    "exchDisp": "Stuttgart",
                    "typeDisp": "Equity",
                },
            ]
        })()
        with patch.object(handler.yf, "Search", return_value=fake_search) as mock_search:
            resp = handler.search_handler({
                "httpMethod": "GET",
                "queryStringParameters": {"q": "ISIN: PL OPTTC 00011"},
            })
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertGreaterEqual(len(body["results"]), 1)
        self.assertEqual(body["results"][0]["symbol"], "CDR.WA")
        self.assertEqual(body["results"][0]["name"], "CD Projekt S.A.")
        self.assertEqual(body["results"][0]["isin"], "PLOPTTC00011")
        # Duplicate Stuttgart synthetic ISIN listing should be omitted when .WA is present
        symbols = [r["symbol"] for r in body["results"]]
        self.assertNotIn("PLOPTTC00011.SG", symbols)
        mock_search.assert_called_once_with("PLOPTTC00011", max_results=10)

    def test_migrate_removes_legacy_portfolios(self):
        import migrate  # noqa: E402

        event = {
            "httpMethod": "POST",
            "body": "{}",
            "headers": {"Authorization": "Bearer token"},
        }
        with patch.dict(migrate.os.environ, {"DATA_TABLE": "roastfolio-snapshots"}), \
             patch.object(migrate, "_get_caller_identity", return_value=("user-1", "user@example.com", "nick")), \
             patch.object(migrate.portfolios, "list_portfolios", return_value=[
                 {"portfolioId": "emerytura", "name": "Emerytura"},
                 {"portfolioId": "other", "name": "Other"},
                 {"portfolioId": "ike", "name": "IKE"},
             ]), \
             patch.object(migrate.os.path, "exists", side_effect=lambda path: path.endswith("myfund.pl_Schwab_historiaOperacji.csv") or path.endswith("myfund.pl_Binance_historiaOperacji.csv") or path.endswith("historiaOperacji.csv")), \
             patch.object(migrate.portfolios, "delete_portfolio") as mock_delete, \
             patch.object(migrate, "parse_wallet_csv", return_value=[]) as mock_parse, \
             patch.object(migrate, "import_transaction_history", return_value={"status": "ok", "imported": 0, "skipped": 0}), \
             patch.object(migrate.portfolios, "rebuild_holdings_from_transactions", return_value=[{"holdingId": "btc"}]), \
             patch.object(migrate.portfolios, "get_portfolio", side_effect=lambda _user_id, portfolio_id: {"portfolioId": "ike"} if portfolio_id == "ike" else None), \
             patch.object(migrate.portfolios, "replace_holdings_snapshots", return_value=[]), \
             patch.object(migrate.portfolios, "put_portfolio") as mock_put_portfolio:
            resp = migrate.migrate_handler(event)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["cleanedPortfolios"], ["emerytura", "other"])
        self.assertEqual(mock_delete.call_count, 2)
        self.assertEqual(mock_parse.call_count, 3)
        created_ids = [call.args[1]["portfolioId"] for call in mock_put_portfolio.call_args_list]
        self.assertEqual(created_ids, ["ikze", "xtb", "schwab", "binance"])
        self.assertIn("Schwab", body["wallets"])
        self.assertIn("Binance", body["wallets"])

    def test_search_handler_rejects_overlong_query(self):
        resp = handler.search_handler({
            "httpMethod": "GET",
            "queryStringParameters": {"q": "X" * 51},
        })
        self.assertEqual(resp["statusCode"], 400)
        body = json.loads(resp["body"])
        self.assertEqual(body["error"], "Query too long")

    def test_benchmarks_handler_includes_extended_index_catalog(self):
        resp = handler.benchmarks_handler({
            "httpMethod": "GET",
            "path": "/benchmarks",
        })
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        benchmark_ids = {item["id"] for item in body["benchmarks"]}
        self.assertIn("MWIG40", benchmark_ids)
        self.assertIn("SWIG80", benchmark_ids)
        self.assertIn("DAX", benchmark_ids)
        self.assertIn("NASDAQ", benchmark_ids)

    def test_retirement_plans_get_route(self):
        with patch.object(handler.retirement_plans, "list_plans", return_value=[{"planId": "plan-1"}]) as mock_list:
            resp = handler.retirement_plans_handler(self._event(
                "GET",
                "/retirement-plans",
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["plans"], [{"planId": "plan-1"}])
        mock_list.assert_called_once_with("user-1")

    def test_retirement_plan_put_route(self):
        with patch.object(handler.retirement_plans, "save_plan", return_value={"plan": {"planId": "plan-1"}, "result": {"runId": "run-1"}}) as mock_save:
            resp = handler.retirement_plans_handler(self._event(
                "PUT",
                "/retirement-plans",
                body=json.dumps({
                    "name": "Retirement",
                    "currentAge": 35,
                    "ageStartedInvesting": 25,
                    "retirementAge": 65,
                    "monthlyInvestment": 2000,
                    "expectedYearlyReturnWorking": 7,
                    "expectedYearlyReturnAfterRetirement": 4,
                    "monthlyRetirementSpending": 6000,
                }),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["plan"]["planId"], "plan-1")
        mock_save.assert_called_once()

    def test_retirement_plan_get_route(self):
        with patch.object(handler.retirement_plans, "get_plan", return_value={"plan": {"planId": "plan-1"}, "result": {"summary": {}}}) as mock_get:
            resp = handler.retirement_plans_handler(self._event(
                "GET",
                "/retirement-plans/plan-1",
                {"planId": "plan-1"},
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["plan"]["planId"], "plan-1")
        mock_get.assert_called_once_with("user-1", "plan-1")

    def test_retirement_plan_simulate_route(self):
        with patch.object(handler.retirement_plans, "simulate_saved_plan", return_value={"plan": {"planId": "plan-1"}, "result": {"runId": "run-2"}}) as mock_sim:
            resp = handler.retirement_plans_handler(self._event(
                "POST",
                "/retirement-plans/plan-1/simulate",
                {"planId": "plan-1", "action": "simulate"},
                body=json.dumps({"monthlyInvestment": 2500}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["result"]["runId"], "run-2")
        mock_sim.assert_called_once_with("user-1", "plan-1", {"monthlyInvestment": 2500})

    def test_retirement_plan_put_invalid_json_returns_400(self):
        resp = handler.retirement_plans_handler(self._event(
            "PUT",
            "/retirement-plans",
            body="{bad",
        ))
        self.assertEqual(resp["statusCode"], 400)

    def test_retirement_plan_put_validation_error_returns_400(self):
        with patch.object(handler.retirement_plans, "save_plan", side_effect=ValueError("Plan name is required")):
            resp = handler.retirement_plans_handler(self._event(
                "PUT",
                "/retirement-plans",
                body=json.dumps({}),
            ))
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("Plan name is required", json.loads(resp["body"])["error"])

    def test_retirement_plan_handler_honors_authz_failure(self):
        with patch.object(handler, "_require_role", return_value=(None, handler._resp(403, {"error": "Insufficient permissions"}))):
            resp = handler.retirement_plans_handler(self._event(
                "GET",
                "/retirement-plans",
            ))
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(json.loads(resp["body"])["error"], "Insufficient permissions")


    def test_update_transaction_rederives_holding_id_when_mismatched(self):
        with patch.object(handler.portfolios, "get_portfolio", return_value={"portfolioId": "xtb", "currency": "PLN"}), \
             patch.object(handler.portfolios, "list_all_transactions", return_value=[
                 {"transactionId": "tx-1", "transactionDate": "2026-01-01", "type": "SELL", "holdingId": "hor.wa", "ticker": "HOR.WA", "name": "HOR.WA", "quantity": 10, "price": 10, "value": 100}
             ]), \
             patch.object(handler.portfolios, "_client") as mock_client, \
             patch.object(handler.portfolios, "rebuild_holdings_from_transactions", return_value=[]):
            res = handler.portfolios.update_transaction("user-1", "xtb", "tx-1", {"ticker": "RBW.WA", "name": "RBW.WA"})
            self.assertEqual(res["transaction"]["holdingId"], "rbw-wa")
    def test_benchmark_returns_handler_handles_none_values_safely(self):
        sample_items = [
            {"month": "2026-07", "returnPct": None, "openPrice": None, "closePrice": None},
            {"month": "2026-08", "returnPct": 2.5, "openPrice": 100.0, "closePrice": 102.5},
            {"invalid": "entry"},
        ]
        with patch("benchmark_returns.list_monthly_returns", return_value=sample_items):
            resp = handler.benchmark_returns_handler(self._event(
                "GET",
                "/benchmark-returns",
                query={"benchmarkId": "MSCI_WORLD", "from": "2010-01"}
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["benchmarkId"], "MSCI_WORLD")
        self.assertEqual(len(body["returns"]), 2)
        self.assertEqual(body["returns"][0], {
            "month": "2026-07",
            "returnPct": 0.0,
            "openPrice": 0.0,
            "closePrice": 0.0,
        })
        self.assertEqual(body["returns"][1], {
            "month": "2026-08",
            "returnPct": 2.5,
            "openPrice": 100.0,
            "closePrice": 102.5,
        })

    def test_benchmark_returns_handler_handles_exception_fallback(self):
        with patch("benchmark_returns.list_monthly_returns", side_effect=Exception("DynamoDB error")):
            resp = handler.benchmark_returns_handler(self._event(
                "GET",
                "/benchmark-returns",
                query={"benchmarkId": "MSCI_WORLD", "from": "2010-01"}
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["benchmarkId"], "MSCI_WORLD")
        self.assertEqual(body["returns"], [])

    def test_put_transaction_negative_cash_validation_error(self):
        with patch.object(handler.portfolios, "update_transaction", side_effect=ValueError("Cannot save transaction: cash balance would become negative (-1000.00 PLN) on 2026-08-02")):
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/transactions/tx-dep-1",
                {"portfolioId": "xtb", "transactionId": "tx-dep-1"},
                body=json.dumps({"transactionDate": "2026-08-03"}),
            ))
        self.assertEqual(resp["statusCode"], 400)
        body = json.loads(resp["body"])
        self.assertIn("cash balance would become negative", body["error"])

    def test_post_transaction_negative_cash_validation_error(self):
        with patch.object(handler.portfolios, "record_transaction", side_effect=ValueError("Cannot save transaction: cash balance would become negative (-500.00 PLN) on 2026-08-02")):
            resp = handler.portfolios_handler(self._event(
                "POST",
                "/portfolios/xtb/transactions",
                {"portfolioId": "xtb"},
                body=json.dumps({"type": "WITHDRAWAL", "value": 5000, "transactionDate": "2026-08-01"}),
            ))
        self.assertEqual(resp["statusCode"], 400)
        body = json.loads(resp["body"])
        self.assertIn("cash balance would become negative", body["error"])

    def test_put_transaction_cash_only_flag_passed_to_recalculate(self):
        update_result = {
            "transaction": {"transactionId": "tx-dep-1", "type": "DEPOSIT", "value": 2000, "transactionDate": "2025-01-01"},
            "oldTransaction": {"transactionId": "tx-dep-1", "type": "DEPOSIT", "value": 1000, "transactionDate": "2025-01-01"},
            "isCashOnly": True,
            "recalculateFrom": "2025-01-01",
        }
        with patch.object(handler.portfolios, "update_transaction", return_value=update_result), \
             patch.object(handler.snapshots, "recalculate_portfolio_snapshots_from_date", return_value={"updated": 5}) as mock_recalc, \
             patch.object(handler.snapshots, "recalculate_summary_snapshots_from_date", return_value=5):
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/transactions/tx-dep-1",
                {"portfolioId": "xtb", "transactionId": "tx-dep-1"},
                body=json.dumps({"value": 2000}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(mock_recalc.call_count, 1)
        self.assertTrue(mock_recalc.call_args[1].get("is_cash_only"))
        self.assertEqual(mock_recalc.call_args[1].get("old_transaction"), update_result["oldTransaction"])

    def test_put_transaction_dispatches_background_when_worker_configured(self):
        update_result = {
            "transaction": {"transactionId": "tx-buy-1", "type": "BUY", "value": 5000, "transactionDate": "2024-01-01"},
            "oldTransaction": {"transactionId": "tx-buy-1", "type": "BUY", "value": 4000, "transactionDate": "2024-01-01"},
            "isCashOnly": False,
            "recalculateFrom": "2024-01-01",
        }
        mock_lambda_client = MagicMock()
        with patch.dict(os.environ, {"MONTHLY_WRAP_FUNCTION_NAME": "test-monthly-wrap-worker"}), \
             patch.object(handler.portfolios, "update_transaction", return_value=update_result), \
             patch("boto3.client", return_value=mock_lambda_client):
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/transactions/tx-buy-1",
                {"portfolioId": "xtb", "transactionId": "tx-buy-1"},
                body=json.dumps({"value": 5000}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["recalculated"]["status"], "dispatched_background")
        mock_lambda_client.invoke.assert_called_once()
        call_kwargs = mock_lambda_client.invoke.call_args[1]
        self.assertEqual(call_kwargs["FunctionName"], "test-monthly-wrap-worker")
        self.assertEqual(call_kwargs["InvocationType"], "Event")
        payload = json.loads(call_kwargs["Payload"].decode())
        self.assertEqual(payload["action"], "recalculate_snapshots")
        self.assertEqual(payload["portfolio_id"], "xtb")

    def test_put_transaction_route_dispatches_background_worker_for_cash_only_edits(self):
        update_result = {
            "transaction": {"transactionId": "dep-1", "transactionDate": "2021-10-01", "type": "DEPOSIT", "value": 2000},
            "isCashOnly": True,
            "recalculateFrom": "2021-10-01",
        }
        mock_lambda_client = MagicMock()
        with patch.dict(os.environ, {"MONTHLY_WRAP_FUNCTION_NAME": "test-monthly-wrap-worker"}), \
             patch.object(handler.portfolios, "update_transaction", return_value=update_result), \
             patch("boto3.client", return_value=mock_lambda_client):
            resp = handler.portfolios_handler(self._event(
                "PUT",
                "/portfolios/xtb/transactions/dep-1",
                {"portfolioId": "xtb", "transactionId": "dep-1"},
                body=json.dumps({"value": 2000}),
            ))
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["recalculated"]["status"], "dispatched_background")
        mock_lambda_client.invoke.assert_called_once()
        call_kwargs = mock_lambda_client.invoke.call_args[1]
        self.assertEqual(call_kwargs["FunctionName"], "test-monthly-wrap-worker")
        payload = json.loads(call_kwargs["Payload"].decode())
        self.assertEqual(payload["action"], "recalculate_snapshots")
        self.assertEqual(payload["portfolio_id"], "xtb")
        self.assertTrue(payload["is_cash_only"])


if __name__ == "__main__":
    unittest.main()


def test_fallback_display_is_logged_with_selection_context(monkeypatch):
    recorded = []

    class Tracking:
        @staticmethod
        def record_event(payload):
            recorded.append(payload)

    monkeypatch.setitem(sys.modules, "roast_tracking", Tracking)
    selection_context = {"scenario": {"scenarioKey": "BOTH_NEGATIVE_USER_WORSE"}, "templateCriteria": {"intensity": "sarcastic"}}
    roast_data = {
        "message": handler.roast_engine.FALLBACK_ROAST_MESSAGE,
        "scenarioKey": "BOTH_NEGATIVE_USER_WORSE",
        "selectionContext": selection_context,
        "telemetry": {"source": "deterministic_fallback", "fallbackReason": "all templates too similar"},
    }

    handler._record_roast_display_events("user-1", roast_data, -1.2, 0.3)

    assert [event["eventType"] for event in recorded] == ["roast_displayed", "roast_fallback_displayed"]
    assert all(event["selectionContext"] == selection_context for event in recorded)
    assert recorded[1]["fallbackReason"] == "all templates too similar"


def test_widget_cache_miss_fallback_emits_stage_metric_without_yahoo(monkeypatch, capsys):
    monkeypatch.setattr(observability, "_DETAIL_METRICS", True)
    monkeypatch.setattr(handler, "load_widget_cache", lambda: {})
    monkeypatch.setattr(handler, "load_s3_cache", lambda: {})
    monkeypatch.setattr(handler, "WALLETS", {})
    monkeypatch.setattr(handler, "build_widget_payload", lambda *_args: {})
    monkeypatch.setattr(handler.yf, "Ticker", lambda *_args: pytest.fail("widget fallback must not call Yahoo"))

    response = handler.widget_handler({"httpMethod": "GET", "path": "/widget"})

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"stale": True}
    metrics = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    stage = next(metric for metric in metrics if metric.get("eventType") == "api_stage")
    assert stage["Route"] == "/widget"
    assert stage["Stage"] == "price_cache_load"


def test_infer_market_currency_and_compute_wallet_converts_eur_holding_marked_pln():
    import portfolios

    assert portfolios._infer_market_currency("GB00BLD4ZL17.SG", "PLN") == "EUR"
    assert portfolios._infer_market_currency("BITC.DE", "PLN") == "EUR"
    assert portfolios._infer_market_currency("CSPX.L", "PLN") == "GBP"
    assert portfolios._infer_market_currency("CDR.WA", "PLN") == "PLN"

    handler._QUOTE_CURRENCY_CACHE.clear()
    holdings = [{
        "holdingId": "btc-etn",
        "name": "CoinShares Physical Bitcoin",
        "ticker": "GB00BLD4ZL17.SG",
        "currency": "PLN",  # stale ledger/wallet currency
        "units": 10.0,
        "purchaseValue": 2490.0,
    }]
    price_cache = {
        "GB00BLD4ZL17.SG": (58.0, 1.0, 1.0, 5.0, [], [], 0, 0, "Europe/Berlin"),
    }
    rates_cache = {
        "FX_EURPLN": (4.30, 4.30),
    }
    s3_cache = {}
    rows, total, daily_pln, daily_pct = handler.compute_wallet(
        "user-1", "xtb", holdings, price_cache, rates_cache, s3_cache, include_bars=False
    )
    assert len(rows) == 1
    row = rows[0]
    assert row["priceOriginal"] == 58.0
    assert row["priceOriginalCurrency"] == "EUR"
    assert row["pricePLN"] == pytest.approx(249.40, abs=0.01)
    assert row["currentValue"] == pytest.approx(2494.00, abs=0.01)
    assert row["returnPct"] > 0  # ~+0.16%, NOT -76.7%
    assert total == pytest.approx(2494.00, abs=0.01)


def test_asset_analysis_handles_missing_yf_info_for_isin_etn_ticker():
    from types import SimpleNamespace
    import pandas as pd

    fake_hist = pd.DataFrame(
        {"Close": [57.5, 58.0], "Volume": [100, 120]},
        index=pd.to_datetime(["2026-11-13", "2026-11-16"]),
    )

    class BrokenInfoTicker:
        @property
        def info(self):
            raise RuntimeError("404 quoteSummary not found")

        @property
        def fast_info(self):
            return SimpleNamespace(currency="EUR")

        def history(self, period="1y", interval="1d"):
            return fake_hist

        @property
        def cashflow(self):
            return pd.DataFrame()

        @property
        def quarterly_cashflow(self):
            return pd.DataFrame()

        @property
        def financials(self):
            return pd.DataFrame()

        @property
        def quarterly_financials(self):
            return pd.DataFrame()

        @property
        def earnings_history(self):
            return pd.DataFrame()

    event = {
        "httpMethod": "GET",
        "path": "/asset-analysis",
        "queryStringParameters": {"ticker": "GB00BLD4ZL17.SG", "period": "1y"},
    }
    with patch.object(handler, "_require_role", return_value=("user-1", None)), \
         patch.object(handler.yf, "Ticker", return_value=BrokenInfoTicker()), \
         patch.object(handler.portfolios, "list_portfolios", return_value=[]):
        resp = handler.asset_analysis_handler(event)

    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["ticker"] == "GB00BLD4ZL17.SG"
    assert body["currency"] == "EUR"
    assert len(body["history"]) == 2
    assert body["history"][-1]["c"] == 58.0


def test_asset_analysis_falls_back_to_liquid_isin_ticker_when_stub_has_no_history():
    from types import SimpleNamespace
    import pandas as pd

    empty_hist = pd.DataFrame()
    liquid_hist = pd.DataFrame(
        {"Close": [51.0, 52.0], "Volume": [200, 300]},
        index=pd.to_datetime(["2026-11-13", "2026-11-16"]),
    )

    class StubTicker:
        @property
        def info(self):
            return {}

        @property
        def fast_info(self):
            return SimpleNamespace(currency=None)

        def history(self, period="1y", interval="1d"):
            return empty_hist

        @property
        def cashflow(self):
            return pd.DataFrame()

        @property
        def quarterly_cashflow(self):
            return pd.DataFrame()

        @property
        def financials(self):
            return pd.DataFrame()

        @property
        def quarterly_financials(self):
            return pd.DataFrame()

        @property
        def earnings_history(self):
            return pd.DataFrame()

    class LiquidTicker(StubTicker):
        @property
        def info(self):
            return {"longName": "CoinShares Bitcoin ETP"}

        @property
        def fast_info(self):
            return SimpleNamespace(currency="CHF")

        def history(self, period="1y", interval="1d"):
            return liquid_hist

    def ticker_factory(sym):
        return LiquidTicker() if sym == "BITC.L" else StubTicker()

    event = {
        "httpMethod": "GET",
        "path": "/asset-analysis",
        "queryStringParameters": {"ticker": "GB00BLD4ZL17.SG", "period": "1y"},
    }
    with patch.object(handler, "_require_role", return_value=("user-1", None)), \
         patch.object(handler.yf, "Ticker", side_effect=ticker_factory), \
         patch.object(handler.portfolios, "list_portfolios", return_value=[]):
        resp = handler.asset_analysis_handler(event)

    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["ticker"] == "GB00BLD4ZL17.SG"
    assert body["currency"] == "CHF"
    assert body["fundamentals"]["longName"] == "CoinShares Bitcoin ETP"
    assert len(body["history"]) == 2
    assert body["history"][-1]["c"] == 52.0


def test_fetch_ticker_data_falls_back_to_liquid_isin_ticker():
    from types import SimpleNamespace
    import pandas as pd

    class StubTicker:
        @property
        def fast_info(self):
            return SimpleNamespace(last_price=None, previous_close=None, open=None, currency=None)

        def history(self, period="5d", interval="1d"):
            return pd.DataFrame()

    class LiquidTicker:
        @property
        def fast_info(self):
            return SimpleNamespace(last_price=52.0, previous_close=51.0, open=51.2, currency="EUR")

        @property
        def history_metadata(self):
            return {}

        def history(self, period="5d", interval="1d"):
            if interval == "1m":
                return pd.DataFrame(
                    {"Open": [51.2, 51.8], "Close": [51.5, 52.0]},
                    index=pd.to_datetime(["2026-11-17 09:00:00", "2026-11-17 09:01:00"], utc=True),
                )
            return pd.DataFrame(
                {"Open": [50.8, 51.2], "Close": [51.0, 52.0]},
                index=pd.to_datetime(["2026-11-16", "2026-11-17"]),
            )

    def factory(sym):
        return LiquidTicker() if sym == "BITC.PA" else StubTicker()

    handler._QUOTE_CURRENCY_CACHE.clear()
    bars_cache = {}
    with patch.object(handler.yf, "Ticker", side_effect=factory):
        res = handler.fetch_ticker_data("GB00BLD4ZL17.SG", include_bars=True, bars_cache=bars_cache)

    assert res[0] == 52.0
    assert handler._QUOTE_CURRENCY_CACHE["GB00BLD4ZL17.SG"] == "EUR"
    assert bars_cache["GB00BLD4ZL17.SG"]["intradayBaseline"]["previousClose"] == 51.0
    assert len(bars_cache["GB00BLD4ZL17.SG"]["comparisonBars"]) == 2
