"""Export deterministic examples from the actual yearly commentary generator."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lambda"))

from yearly_commentary import build_yearly_story  # noqa: E402


def build_review_rows():
    base = {
        "year": 2025,
        "annual_twr_pct": 9,
        "benchmark_return_pct": 6.8,
        "max_drawdown_pct": -14.4,
        "end_drawdown_pct": 0,
        "ath_dates": [],
        "monthly_returns": [],
        "quarterly_returns": [],
        "transaction_count": 12,
    }
    headline_cases = [
        ("COMPLETED_LOSS", "Annual return below zero", {"annual_twr_pct": -3}),
        ("COMPLETED_Q3_Q4_HIGH", "Q3 below -3%; Q4 positive; Q4 high; ending at least 1% below high", {
            "quarterly_returns": [{"quarter": 3, "twr_pct": -5.6}, {"quarter": 4, "twr_pct": 7.9}],
            "ath_dates": ["2025-10-31"], "end_drawdown_pct": -3.5,
        }),
        ("COMPLETED_HIGH_BELOW", "New high; year ended at least 1% below it", {
            "ath_dates": ["2025-05-31"], "end_drawdown_pct": -2,
        }),
        ("COMPLETED_Q3_Q4_RECOVERY", "Q3 below -3%; Q4 positive", {
            "quarterly_returns": [{"quarter": 3, "twr_pct": -5.6}, {"quarter": 4, "twr_pct": 7.9}],
        }),
        ("COMPLETED_STRONG_Q1_WEAK_Q3", "Q1 at least +5%; Q3 below -3%", {
            "quarterly_returns": [{"quarter": 1, "twr_pct": 6}, {"quarter": 3, "twr_pct": -5}],
        }),
        ("COMPLETED_POSITIVE_FALLBACK", "Positive return; no higher-priority scenario", {}),
        ("COMPLETED_ZERO_FALLBACK", "Exactly 0%; currently uses the positive-year fallback", {"annual_twr_pct": 0}),
        ("GENERATOR_MISSING_RETURN", "Missing return; generator branch only (report endpoint returns 404)", {"annual_twr_pct": None}),
    ]
    records = []

    def add(key, title, condition, message):
        records.append({"templateId": key, "scenarioKey": title, "intensity": "standard",
                        "tone": "factual", "titleTemplate": condition, "messageTemplate": message})

    for key, condition, overrides in headline_cases:
        story = build_yearly_story(**{**base, **overrides})
        add(key, "Completed year", condition, f'{story["headline"]}\n\n{story["summary"]}')

    quarter_cases = [
        ("MISSING", None, "Missing quarterly return"),
        ("DEEP_LOSS", -6, "Quarterly return at or below -5%"),
        ("LOSS", -2, "Quarterly return below 0% and above -5%"),
        ("STRONG_GAIN", 6, "Quarterly return at or above +5%"),
        ("GAIN", 2, "Quarterly return above 0% and below +5%"),
        ("FLAT", 0, "Quarterly return exactly 0%"),
    ]
    for key, value, condition in quarter_cases:
        story = build_yearly_story(**{**base, "quarterly_returns": [{"quarter": 1, "twr_pct": value}]})
        add(f"QUARTER_{key}", "Quarter", condition, story["quarter_stories"][0]["commentary"])

    for key, benchmark, condition in [
        ("AHEAD", 6.8, "Portfolio ahead of benchmark"),
        ("BEHIND", 12, "Portfolio behind benchmark"),
        ("MATCHED", 9, "Portfolio matches benchmark"),
        ("MISSING", None, "Benchmark unavailable"),
    ]:
        story = build_yearly_story(**{**base, "benchmark_return_pct": benchmark})
        add(f"BENCHMARK_{key}", "Benchmark (generated only)", condition, story["benchmark_story"])

    for key, ending, condition in [
        ("OPEN", -3.5, "At least 1% below running high"),
        ("HIGH", 0, "At the running high"),
        ("SMALL_NEGATIVE", -0.5, "Below high by less than 1% (current generator wording)"),
        ("MISSING", None, "End drawdown unavailable"),
    ]:
        story = build_yearly_story(**{**base, "end_drawdown_pct": ending})
        add(f"DRAWDOWN_{key}", "Drawdown ending (generated only)", condition, story["ending_story"])

    for key, depth, condition in [
        ("OBSERVED", -14.4, "Maximum drawdown available"),
        ("MISSING", None, "Maximum drawdown unavailable"),
    ]:
        story = build_yearly_story(**{**base, "max_drawdown_pct": depth})
        add(f"DEEPEST_{key}", "Drawdown depth (generated only)", condition, story["deepest_drawdown_story"])

    for count in (12, 0):
        story = build_yearly_story(**{**base, "transaction_count": count})
        add(f"ACTIVITY_{count}", "Activity (generated only)", f"{count} BUY / SELL transactions", story["activity_story"])

    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    content = json.dumps(build_review_rows(), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content, end="")


if __name__ == "__main__":
    main()