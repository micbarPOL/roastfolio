import sys
from decimal import Decimal
from pathlib import Path

import pytest

pytestmark = pytest.mark.full
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lambda"))
import yearly_commentary


def test_story_identifies_q3_drawdown_and_q4_recovery_without_inventing_cause():
    story = yearly_commentary.build_yearly_story(
        2025, Decimal("9"), Decimal("6.8"), Decimal("-14.4"), Decimal("-3.5"),
        ["2025-01-31", "2025-02-28", "2025-03-31", "2025-05-31", "2025-10-31"],
        [{"month": 1, "twr_pct": 3}, {"month": 8, "twr_pct": -6}],
        [{"quarter": 1, "twr_pct": 10}, {"quarter": 2, "twr_pct": -2.7},
         {"quarter": 3, "twr_pct": -5.6}, {"quarter": 4, "twr_pct": 7.9}],
        78,
    )
    assert story["headline"] == "You made a new high in October, after the summer drawdown. The year still ended below it."
    assert story["benchmark_spread_pp"] == Decimal("2.2")
    assert story["ath_count"] == 5
    assert "does not establish its cause" not in story["summary"]
    assert "does not imply zero portfolio return" not in story["activity_story"]
    assert "recovery remains open" in story["ending_story"]


def test_negative_return_story_does_not_call_relative_outperformance_profit():
    story = yearly_commentary.build_yearly_story(
        2025, Decimal("-3"), Decimal("-8"), Decimal("-12"), Decimal("0"), [], [], [], 0
    )
    assert story["headline"].startswith("A down year")
    assert story["benchmark_spread_pp"] == Decimal("5")
    assert "cannot turn a loss into a gain" in story["summary"]
    assert story["ending_story"] == "The year ended at the running unit-price high."


def test_missing_performance_is_unavailable_not_zero():
    story = yearly_commentary.build_yearly_story(2025, None, None, None, None, [], [], [], 0)
    assert story["headline"] == "Not enough history to tell this year's return story."
    assert story["benchmark_spread_pp"] is None
    assert story["quarter_stories"] == []
