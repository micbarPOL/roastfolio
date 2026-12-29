import pytest

pytestmark = pytest.mark.full

import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "lambda"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

os.environ.setdefault("AWS_REGION", "us-west-2")
os.environ.setdefault("DATA_TABLE", "roastfolio-data")
os.environ.setdefault("TRANSACTIONS_TABLE", "roastfolio-transactions")
os.environ.setdefault("SNAPSHOTS_TABLE", "roastfolio-snapshots")
os.environ.setdefault("USERS_TABLE", "roastfolio-users")

import wrap_generator  # noqa: E402
import trigger_recalc  # noqa: E402


def _snapshot(day, value, unit_price):
    return {
        "snapshotDate": day,
        "portfolioValue": Decimal(str(value)),
        "unitPrice": Decimal(str(unit_price)),
    }


def test_monthly_performance_isolates_cash_flow_and_uses_month_boundaries():
    rows = [
        _snapshot("2026-08-31", 950, 95),
        _snapshot("2026-09-01", 1000, 100),
        _snapshot("2026-09-30", 1290, 119),
        _snapshot("2026-10-01", 1300, 120),
    ]

    result = wrap_generator._monthly_performance(
        rows, date(2026, 9, 1), date(2026, 10, 1), Decimal("100")
    )

    # Uses Aug 31 close -> Sep 30 close, never leaking into Oct 1
    assert result == {
        "start_value_pln": Decimal("950.00"),
        "end_value_pln": Decimal("1290.00"),
        "twr_pct": Decimal("25.2632"),
        "nominal_change_pln": Decimal("240.00"),
    }


def test_monthly_performance_falls_back_when_no_prior_month_snapshot():
    rows = [
        _snapshot("2026-09-01", 1000, 100),
        _snapshot("2026-09-30", 1300, 120),
        _snapshot("2026-10-01", 1400, 130),
    ]

    result = wrap_generator._monthly_performance(
        rows, date(2026, 9, 1), date(2026, 10, 1), Decimal("100")
    )

    assert result == {
        "start_value_pln": Decimal("1000.00"),
        "end_value_pln": Decimal("1300.00"),
        "twr_pct": Decimal("20.0000"),
        "nominal_change_pln": Decimal("200.00"),
    }


def test_calculate_streaks_does_not_leak_next_month_day_one_into_prior_month():
    # September is green (Aug 31 u=218.69 -> Sep 30 u=221.42), even though Oct 1 drops to 218.54.
    # October and November are red, so November's red_streak must be 2 (not 3).
    rows = [
        _snapshot("2026-08-31", 1268779.67, "218.686791"),
        _snapshot("2026-09-30", 1279494.14, "221.415332"),
        _snapshot("2026-10-01", 1262879.51, "218.540185"),
        _snapshot("2026-10-31", 1248032.45, "218.067281"),
        _snapshot("2026-11-01", 1246737.61, "217.871522"),
        _snapshot("2026-11-30", 1140552.20, "199.366169"),
    ]

    nov_perf = wrap_generator._monthly_performance(
        rows, date(2026, 11, 1), date(2026, 12, 1), Decimal("0")
    )
    streaks = wrap_generator._calculate_streaks(
        rows, 2026, 11, nov_perf["twr_pct"], Decimal("0")
    )

    assert streaks["is_red"] is True
    assert streaks["prev_red_streak"] == 1
    assert streaks["red_streak"] == 2
    assert streaks["green_streak"] == 0


def test_cash_flow_sums_deposits_minus_withdrawals():
    transactions = [
        {"type": "DEPOSIT", "value": Decimal("500")},
        {"type": "WITHDRAWAL", "value": Decimal("125")},
        {"type": "BUY", "value": Decimal("300")},
    ]
    assert wrap_generator._cash_flow(transactions) == Decimal("375.00")
    assert wrap_generator._cash_flow_breakdown(transactions) == {
        "deposits_pln": Decimal("500.00"),
        "withdrawals_pln": Decimal("125.00"),
        "net_cash_flow_pln": Decimal("375.00"),
    }


def test_extremes_tracks_ath_drawdown_trajectory_and_daily_moves():
    rows = [
        _snapshot("2026-08-31", 1100, 110),
        _snapshot("2026-09-01", 1000, 100),
        _snapshot("2026-09-02", 1200, 110),
        _snapshot("2026-09-10", 900, 90),
        _snapshot("2026-09-20", 1400, 125),
    ]
    transactions = [{"type": "DEPOSIT", "value": 100, "transactionDate": "2026-09-02"}]

    result = wrap_generator._extremes(
        rows, transactions, date(2026, 9, 1), date(2026, 10, 1), date(2026, 9, 30)
    )

    assert result["is_new_ath"] is True
    assert result["ath_date"] == "2026-09-20"
    assert result["ath_value_pln"] == Decimal("1400.00")
    assert result["days_since_ath"] == 10
    assert result["max_drawdown_date"] == "2026-09-10"
    assert result["max_drawdown_pct"] == Decimal("-18.1818")
    assert result["start_drawdown_pct"] == Decimal("-9.0909")
    assert result["end_drawdown_pct"] == Decimal("0.0000")
    assert result["trajectory_delta_pp"] == Decimal("9.0909")
    assert result["drawdown_trajectory_pct"] == [
        Decimal("-9.0909"),
        Decimal("0.0000"),
        Decimal("-18.1818"),
        Decimal("0.0000"),
    ]
    assert result["best_day"] == {
        "date": "2026-09-20",
        "change_pln": Decimal("500.00"),
        "change_pct": Decimal("55.5556"),
        "is_ath": True,
    }
    assert result["worst_day"] == {
        "date": "2026-09-10",
        "change_pln": Decimal("-300.00"),
        "change_pct": Decimal("-25.0000"),
        "is_ath": False,
    }
    assert result["ath_dates"] == ["2026-09-02", "2026-09-20"]
    assert len(result["daily_moves"]) == 4


def test_seasonality_compares_prior_same_calendar_months():
    rows = [
        _snapshot("2024-09-01", 1000, 100),
        _snapshot("2024-09-30", 900, 90),
        _snapshot("2025-09-01", 1000, 100),
        _snapshot("2025-09-30", 1100, 110),
    ]

    result = wrap_generator._seasonality(rows, 2026, 9, Decimal("5"))

    assert result["historical_years_count"] == 2
    assert result["negative_years_count"] == 1
    assert result["positive_years_count"] == 1
    assert result["avg_negative_pct"] == Decimal("-10.0000")
    assert result["avg_positive_pct"] == Decimal("10.0000")
    assert result["historical_average_pct"] == Decimal("0.0000")
    assert result["outperformed_seasonal_history"] is True


def test_retirement_target_uses_primary_active_plan(monkeypatch):
    monkeypatch.setattr(
        wrap_generator.retirement_plans,
        "list_plans",
        lambda _user_id: [
            {"planId": "secondary", "monthlyInvestment": 500},
            {"planId": "primary", "monthlyInvestment": 1000, "isPrimary": True},
        ],
    )

    result = wrap_generator._retirement_target("user-1", Decimal("750"))

    assert result["plan_id"] == "primary"
    assert result["monthly_target_nominal_pln"] == Decimal("1000.00")
    assert result["actual_nominal_gain_pln"] == Decimal("750.00")
    assert result["pct_achieved"] == Decimal("75.0000")


def test_avco_reports_month_realized_delta_and_active_unrealized(monkeypatch):
    ledger = {
        "wallet": [
            {"type": "BUY", "ticker": "AAA", "holdingId": "aaa", "quantity": 10, "price": 10, "value": 100, "transactionDate": "2026-08-01"},
            {"type": "SELL", "ticker": "AAA", "holdingId": "aaa", "quantity": 5, "price": 15, "value": 75, "transactionDate": "2026-09-10"},
        ]
    }
    monkeypatch.setattr(
        wrap_generator.portfolio_avco,
        "load_portfolio_avco",
        lambda *_args: {"active": [{"unrealized_return": Decimal("30")}], "closed": []},
    )

    result = wrap_generator._avco_gains("user-1", ledger, date(2026, 9, 1), date(2026, 10, 1))

    assert result == {"realized_pln": Decimal("25.00"), "unrealized_pln": Decimal("30.00")}


def test_asset_values_prefer_saved_holding_name_to_transaction_label(monkeypatch):
    ledger = [
        {"type": "BUY", "ticker": "CDR.WA", "holdingId": "cdprojekt", "name": "CDPROJEKT (CDR)", "transactionDate": "2026-01-02"},
        {"type": "BUY", "ticker": "OLD.WA", "holdingId": "old", "name": "Archived Fund", "transactionDate": "2026-01-03"},
    ]
    boundary_holdings = [
        {"ticker": "CDR.WA", "holdingId": "cdprojekt", "currency": "PLN", "units": 1, "purchaseValue": 100},
        {"ticker": "OLD.WA", "holdingId": "old", "currency": "PLN", "units": 1, "purchaseValue": 100},
    ]
    monkeypatch.setattr(wrap_generator.portfolios, "get_portfolio", lambda *_args: {"currency": "PLN"})
    monkeypatch.setattr(wrap_generator.portfolios, "list_holdings", lambda *_args: [
        {"ticker": "CDR.WA", "holdingId": "cdprojekt", "name": "CD Projekt Red"},
    ])
    monkeypatch.setattr(wrap_generator.snapshots, "_holdings_at_date", lambda *_args: boundary_holdings)
    monkeypatch.setattr(wrap_generator.snapshots, "_fetch_price_history_range", lambda *_args: {})

    _, _, names = wrap_generator._asset_values_at_boundaries(
        "user-1", {"wallet": ledger}, "2025-12-31", "2026-12-29"
    )

    assert names["CDR.WA"] == "CD Projekt Red"
    assert names["OLD.WA"] == "Archived Fund"


def test_asset_contribution_selects_carry_anchor_and_trade_context(monkeypatch):
    monkeypatch.setattr(
        wrap_generator,
        "_asset_values_at_boundaries",
        lambda *_args: (
            {"AAA": Decimal("100"), "BBB": Decimal("100")},
            {"AAA": Decimal("150"), "BBB": Decimal("80")},
            {"AAA": "Alpha", "BBB": "Beta"},
        ),
    )
    ledgers = {
        "wallet": [
            {"type": "BUY", "ticker": "AAA", "name": "ALPHA OLD LABEL", "value": 20, "transactionDate": "2026-09-05"}
        ]
    }

    result = wrap_generator._asset_contributions(
        "user-1", ledgers, date(2026, 9, 1), date(2026, 10, 1)
    )

    assert result["carry"]["ticker"] == "AAA"
    assert result["carry"]["name"] == "Alpha"
    assert result["carry"]["net_contribution_pln"] == Decimal("30.00")
    assert result["carry"]["context_note"] == "Price move + bought 20 PLN"
    assert result["anchor"]["ticker"] == "BBB"
    assert result["anchor"]["net_contribution_pln"] == Decimal("-20.00")
    assert result["anchor"]["context_note"] == "Pure price movement, no trades"
    assert result["end_allocation"] == [
        {"ticker": "AAA", "name": "Alpha", "value_pln": Decimal("150.00"), "weight_pct": Decimal("65.2174"), "is_cash": False},
        {"ticker": "BBB", "name": "Beta", "value_pln": Decimal("80.00"), "weight_pct": Decimal("34.7826"), "is_cash": False},
    ]


def test_asset_contribution_includes_cash_in_end_allocation_but_excludes_from_carry_anchor(monkeypatch):
    monkeypatch.setattr(
        wrap_generator,
        "_asset_values_at_boundaries",
        lambda *_args: (
            {"AAA": Decimal("100"), "CASH": Decimal("50")},
            {"AAA": Decimal("120"), "CASH": Decimal("80")},
            {"AAA": "Alpha", "CASH": "Cash"},
        ),
    )

    result = wrap_generator._asset_contributions(
        "user-1", {"wallet": []}, date(2026, 9, 1), date(2026, 10, 1)
    )

    assert result["carry"]["ticker"] == "AAA"
    assert result["anchor"]["ticker"] == "AAA"
    assert result["end_allocation"] == [
        {"ticker": "AAA", "name": "Alpha", "value_pln": Decimal("120.00"), "weight_pct": Decimal("60.0000"), "is_cash": False},
        {"ticker": "CASH", "name": "Cash", "value_pln": Decimal("80.00"), "weight_pct": Decimal("40.0000"), "is_cash": True},
    ]


def test_diary_audit_counts_activity_average_and_maturing_checkpoints(monkeypatch):
    notes = [
        {"updatedAt": "2026-09-05", "hypothesis_checkpoints": [
            {"due_date": "2026-09-10", "status": "TRUE"},
            {"due_date": "2026-09-20", "status": "FALSE"},
            {"due_date": "2026-09-25", "status": "PENDING"},
        ]},
        {"createdAt": "2026-09-12", "updatedAt": "2026-10-02"},
        {"updatedAt": "2026-08-05"},
        {"updatedAt": "2026-08-15"},
        {"updatedAt": "2026-07-05"},
        {"updatedAt": "2026-07-15"},
        {"updatedAt": "2026-06-05"},
        {"updatedAt": "2026-06-15"},
    ]
    monkeypatch.setattr(wrap_generator.diary_handler, "list_notes", lambda *_args, **_kwargs: notes)

    result = wrap_generator._diary_audit(
        "user-1", date(2026, 9, 1), date(2026, 10, 1), date(2026, 9, 30)
    )

    assert result["current_month_entries"] == 2
    assert result["three_month_avg_entries"] == Decimal("2.0000")
    assert result["activity_dropped_warning"] is False
    assert result["checkpoints_true"] == 1
    assert result["checkpoints_false"] == 1
    assert result["checkpoints_overdue"] == 1


def test_generate_monthly_wrap_persists_exact_single_table_keys_and_wallet_split(monkeypatch):
    summary = [_snapshot("2026-09-01", 1000, 100), _snapshot("2026-09-30", 1200, 120)]
    wallet_a = [_snapshot("2026-09-01", 600, 100), _snapshot("2026-09-30", 650, 130)]
    wallet_b = [_snapshot("2026-09-01", 400, 100), _snapshot("2026-09-30", 550, 110)]
    monkeypatch.setattr(
        wrap_generator.portfolios,
        "list_portfolios",
        lambda _user_id: [{"portfolioId": "a", "name": "A"}, {"portfolioId": "b", "name": "B"}],
    )
    ledgers = {
        "a": [{"type": "DEPOSIT", "value": 20, "transactionDate": "2026-09-10"}],
        "b": [{"type": "DEPOSIT", "value": 30, "transactionDate": "2026-09-10"}],
    }
    monkeypatch.setattr(
        wrap_generator.portfolios,
        "list_all_transactions",
        lambda _user_id, portfolio_id, **_kwargs: ledgers[portfolio_id],
    )
    monkeypatch.setattr(
        wrap_generator.snapshots,
        "list_snapshots",
        lambda _user_id, portfolio_id, **_kwargs: {"summary": summary, "a": wallet_a, "b": wallet_b}[portfolio_id],
    )
    monkeypatch.setattr(wrap_generator, "_extremes", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_seasonality", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_retirement_target", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_avco_gains", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_asset_contributions", lambda *_args: {"carry": None, "anchor": None})
    monkeypatch.setattr(wrap_generator, "_diary_audit", lambda *_args: {})
    monkeypatch.setattr(wrap_generator.db, "get_user", lambda _user: {"settings": {"benchmark": "SP500"}})
    monkeypatch.setattr(wrap_generator, "_benchmark_daily", lambda *_args: {
        "2026-08-31": Decimal("90"), "2026-09-01": Decimal("100"),
        "2026-09-30": Decimal("105"), "2026-10-01": Decimal("110"),
    })

    writes = []
    monkeypatch.setattr(wrap_generator, "_wrap_table", lambda: type("Table", (), {"put_item": lambda _self, **kwargs: writes.append(kwargs["Item"])})())

    result = wrap_generator.generate_monthly_wrap("user-42", 2026, 9)

    assert result["PK"] == "USER#user-42"
    assert result["SK"] == "WRAP#MONTH#2026-09"
    assert result["cash_flow_pln"] == Decimal("50.00")
    assert result["deposits_pln"] == Decimal("50.00")
    assert result["withdrawals_pln"] == Decimal("0.00")
    assert result["overall_twr_pct"] == Decimal("20.0000")
    assert result["journey"]["points"][-1]["portfolio_pct"] == result["overall_twr_pct"]
    assert result["journey"]["benchmark_id"] == "SP500"
    assert result["journey"]["benchmark_return_pct"] == Decimal("5.0000")
    assert [row["id"] for row in result["market_context"]] == list(wrap_generator.MARKET_CONTEXT_IDS)
    assert result["trading_activity"]["turnover_pln"] == 0
    assert result["overall_nominal_change_pln"] == Decimal("150.00")
    assert result["best_efficiency_wallet"]["portfolio_id"] == "a"
    assert result["primary_profit_engine_wallet"]["portfolio_id"] == "b"
    assert writes == [result]


def test_monthly_sweep_generates_preceding_month_only_on_day_one(monkeypatch):
    calls = []
    monkeypatch.setattr(
        trigger_recalc.wrap_generator,
        "generate_monthly_wrap",
        lambda user_id, year, month: calls.append((user_id, year, month)) or {"period": f"{year:04d}-{month:02d}"},
    )

    skipped = trigger_recalc.generate_previous_month_wraps(
        datetime(2026, 10, 2, tzinfo=timezone.utc), user_ids=["user-1"]
    )
    generated = trigger_recalc.generate_previous_month_wraps(
        datetime(2026, 10, 1, tzinfo=timezone.utc), user_ids=["user-1", "user-2"]
    )

    assert skipped == []
    assert calls == [("user-1", 2026, 9), ("user-2", 2026, 9)]
    assert generated == [
        {"userId": "user-1", "period": "2026-09", "status": "ok"},
        {"userId": "user-2", "period": "2026-09", "status": "ok"},
    ]


def test_primary_profit_engine_wallet_uses_algebraic_max_not_absolute(monkeypatch):
    summary = [_snapshot("2026-09-01", 20000, 100), _snapshot("2026-09-30", 7070, 35.35)]
    # Wallet A: start 15000, end 2068 -> nominal loss = -12932 PLN
    wallet_a = [_snapshot("2026-09-01", 15000, 100), _snapshot("2026-09-30", 2068, 13.78)]
    # Wallet B: start 5000, end 5002 -> nominal gain = +2 PLN
    wallet_b = [_snapshot("2026-09-01", 5000, 100), _snapshot("2026-09-30", 5002, 100.04)]

    monkeypatch.setattr(
        wrap_generator.portfolios,
        "list_portfolios",
        lambda _user_id: [{"portfolioId": "loss_wallet", "name": "Loss Wallet"}, {"portfolioId": "profit_wallet", "name": "Profit Wallet"}],
    )
    monkeypatch.setattr(
        wrap_generator.portfolios,
        "list_all_transactions",
        lambda _user_id, _pid, **_kwargs: [],
    )
    monkeypatch.setattr(
        wrap_generator.snapshots,
        "list_snapshots",
        lambda _user_id, portfolio_id, **_kwargs: {
            "summary": summary,
            "loss_wallet": wallet_a,
            "profit_wallet": wallet_b,
        }[portfolio_id],
    )
    monkeypatch.setattr(wrap_generator, "_extremes", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_seasonality", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_retirement_target", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_avco_gains", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_asset_contributions", lambda *_args: {"carry": None, "anchor": None})
    monkeypatch.setattr(wrap_generator, "_diary_audit", lambda *_args: {})
    monkeypatch.setattr(wrap_generator.db, "get_user", lambda _user: {"settings": {"benchmark": "SP500"}})
    monkeypatch.setattr(wrap_generator, "_benchmark_daily", lambda *_args: {
        "2026-08-31": Decimal("100"), "2026-09-01": Decimal("100"),
        "2026-09-30": Decimal("100"), "2026-10-01": Decimal("100"),
    })
    monkeypatch.setattr(wrap_generator, "_wrap_table", lambda: type("Table", (), {"put_item": lambda _self, **kwargs: None})())

    result = wrap_generator.generate_monthly_wrap("user-99", 2026, 9)
    assert result["primary_profit_engine_wallet"]["portfolio_id"] == "profit_wallet"
    assert result["primary_profit_engine_wallet"]["nominal_change_pln"] == Decimal("2.00")


def test_generate_yearly_wrap_compounds_returns_and_builds_story_inputs(monkeypatch):
    unit_prices = [103, 106, 110, 108, 111, 107, 100, 95.5, 98, 113, 111, 109]
    summary = [_snapshot("2024-12-31", 1000, 100)]
    for month, unit_price in enumerate(unit_prices, 1):
        next_month = date(2025, month, 28) if month == 2 else date(2025, month, 30)
        if month == 1:
            next_month = date(2025, 1, 31)
        elif month == 3:
            next_month = date(2025, 3, 31)
        elif month in (5, 7, 8, 10, 12):
            next_month = date(2025, month, 31)
        summary.append(_snapshot(next_month.isoformat(), unit_price * 10, unit_price))

    transactions = [
        {"type": "BUY", "value": 100, "quantity": 10, "ticker": "PKO", "holdingId": "pko", "name": "PKO BP", "transactionDate": "2024-12-01"},
        {"type": "DEPOSIT", "value": 50, "transactionDate": "2025-04-10"},
        {"type": "WITHDRAWAL", "value": 10, "transactionDate": "2025-08-10"},
        {"type": "BUY", "value": 1200, "ticker": "XTB", "name": "XTB", "transactionDate": "2025-02-10"},
        {"type": "SELL", "value": 400, "ticker": "CDP", "name": "CD Projekt", "transactionDate": "2025-09-10"},
        {"type": "SELL", "value": 120, "quantity": 10, "ticker": "PKO", "holdingId": "pko", "name": "PKO BP", "transactionDate": "2025-09-20"},
        {"type": "DIVIDEND", "value": 30, "ticker": "XTB", "transactionDate": "2025-06-10"},
    ]
    monkeypatch.setattr(wrap_generator.portfolios, "list_portfolios", lambda _user: [{"portfolioId": "wallet-1", "name": "Main"}])
    monkeypatch.setattr(wrap_generator.portfolios, "list_all_transactions", lambda *_args, **_kwargs: transactions)
    monkeypatch.setattr(wrap_generator.snapshots, "list_snapshots", lambda _user, portfolio_id, **_kwargs: summary if portfolio_id == "summary" else summary)
    monkeypatch.setattr(wrap_generator, "_market_comparison", lambda *_args: {
        "journey": {"benchmark_id": "WIG", "benchmark_return_pct": Decimal("6.8"), "points": []},
        "market_context": [{"id": "WIG", "return_pct": Decimal("6.8")}],
    })
    monkeypatch.setattr(wrap_generator, "_asset_contributions", lambda *_args: {
        "contributions": [
            {"ticker": "XTB", "name": "XTB", "net_contribution_pln": Decimal("70.00"), "context_note": "bought"},
            {"ticker": "CDP", "name": "CD Projekt", "net_contribution_pln": Decimal("-20.00"), "context_note": "sold"},
        ],
        "end_allocation": [],
    })
    monkeypatch.setattr(wrap_generator.snapshots, "_fetch_price_history_range", lambda *_args: {})
    writes = []
    monkeypatch.setattr(wrap_generator, "_wrap_table", lambda: type("Table", (), {"put_item": lambda _self, **kwargs: writes.append(kwargs["Item"])})())

    result = wrap_generator.generate_yearly_wrap("user-year", 2025, benchmark_id="WIG")

    assert result["SK"] == "WRAP#YEAR#2025"
    assert result["report_type"] == "YEARLY_AUDIT"
    assert result["overall_twr_pct"] == Decimal("9.0000")
    assert result["overall_nominal_change_pln"] == Decimal("50.00")
    assert result["cash_flow_pln"] == Decimal("40.00")
    assert result["trading_activity"]["transaction_count"] == 3
    assert result["trading_activity"]["buy_count"] == 1
    assert result["trading_activity"]["sell_count"] == 2
    assert result["trading_activity"]["turnover_pln"] == Decimal("1720.00")
    assert result["schema_version"] == 4
    assert result["trading_activity"]["asset_count"] == 3
    assert result["monthly_returns"][3]["net_cash_flow_pln"] == Decimal("50.00")
    assert result["wallet_performance"][0]["twr_pct"] == Decimal("9.0000")
    assert result["biggest_position"] is None
    pko = next(row for row in result["start_allocation"] if row["ticker"] == "PKO")
    assert pko["sold_date"] == "2025-09-20"
    assert len(result["trading_activity"]["monthly"]) == 12
    assert result["trading_activity"]["monthly"][1] == {
        "period": "2025-02", "transaction_count": 1, "turnover_pln": Decimal("1200.00")
    }
    assert result["trading_activity"]["monthly"][8]["turnover_pln"] == Decimal("520.00")
    assert result["trading_activity"]["monthly"][5]["transaction_count"] == 0
    assert result["drawdown_series"][7]["peak_date"] == "2025-05-31"
    assert len(result["monthly_returns"]) == 12
    assert [quarter["twr_pct"] for quarter in result["quarterly_returns"]] == [
        Decimal("10.0000"), Decimal("-2.7273"), Decimal("-8.4112"), Decimal("11.2245")
    ]
    assert result["story"]["ath_count"] > 0
    assert sum(row["net_contribution_pln"] for row in result["asset_contributions"]) == Decimal("50.00")
    assert writes == [result]


def test_yearly_period_keeps_missing_unit_price_unavailable(monkeypatch):
    dated = [
        {"snapshotDate": "2025-01-01", "portfolioValue": Decimal("1000")},
        {"snapshotDate": "2025-01-31", "portfolioValue": Decimal("1100")},
    ]
    monkeypatch.setattr(wrap_generator.snapshots, "calculate_virtual_unit_series", lambda _items: [])

    result = wrap_generator._period_performance(dated, [], date(2025, 1, 1), date(2025, 2, 1))
    drawdown = wrap_generator._yearly_drawdown_series(dated, date(2025, 1, 1), date(2025, 2, 1))

    assert result["twr_pct"] is None
    assert result["nominal_change_pln"] is None
    assert [row["drawdown_pct"] for row in drawdown] == [None, None]


def test_yearly_drawdown_retains_peak_before_year_and_missing_points():
    rows = [
        _snapshot("2024-12-20", 1200, 120),
        _snapshot("2025-01-02", 1100, 110),
        _snapshot("2025-01-03", 1000, 100),
        _snapshot("2025-01-04", 1200, 120),
    ]
    result = wrap_generator._yearly_drawdown_series(rows, date(2025, 1, 1), date(2025, 2, 1))
    assert [row["peak_date"] for row in result] == ["2024-12-20", "2024-12-20", "2025-01-04"]
    assert result[1]["drawdown_pct"] == Decimal("-16.6667")
    assert result[2]["drawdown_pct"] == 0


def test_yearly_drawdown_includes_observed_depth_before_selected_year():
    rows = [
        _snapshot("2024-12-29", 1200, 120),
        _snapshot("2024-12-30", 900, 90),
        _snapshot("2024-12-31", 1100, 110),
        _snapshot("2025-01-01", 1150, 115),
        _snapshot("2025-01-02", 1200, 120),
    ]
    result = wrap_generator._yearly_drawdown_series(rows, date(2025, 1, 1), date(2025, 2, 1))
    assert result[0]["peak_date"] == "2024-12-29"
    assert result[0]["lake_depth_pct"] == Decimal("-25.0000")
    assert result[0]["lake_incomplete"] is False


def test_yearly_performance_highs_ignore_deposits_and_use_unit_prices():
    rows = [
        _snapshot("2024-12-30", 1000, 100),
        _snapshot("2025-01-02", 2000, 99),
        _snapshot("2025-01-03", 1500, 101),
        _snapshot("2025-01-04", 1900, 101),
        _snapshot("2025-01-05", 2100, 102),
    ]
    assert wrap_generator._yearly_performance_highs(rows, date(2025, 1, 1), date(2026, 1, 1)) == ["2025-01-03", "2025-01-05"]


def test_yearly_market_comparison_does_not_use_monthly_fallback(monkeypatch):
    monkeypatch.setattr(wrap_generator, "_benchmark_daily", lambda *_args: {})
    monkeypatch.setattr(wrap_generator, "_stored_benchmark_return", lambda *_args: Decimal("99"))
    rows = [_snapshot("2024-12-31", 1000, 100), _snapshot("2025-12-31", 1100, 110)]
    result = wrap_generator._market_comparison("user", rows, date(2025, 1, 1), date(2026, 1, 1), "WIG", False)
    assert all(row["return_pct"] is None for row in result["market_context"])