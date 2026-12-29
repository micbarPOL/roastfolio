import pytest

pytestmark = pytest.mark.full

import json
import math
import re
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from email import message_from_bytes, policy
from pathlib import Path
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "lambda"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import handler
import trigger_recalc
import wrap_generator
import yearly_email

PROFILE = {
    "userId": "user-1", "email": "me@example.com", "nickname": "Michał",
    "settings": {"emailNotifications": True, "notificationEmails": ["friend@example.com"]},
}


def daily_journey(index):
    """Daily portfolio points with small waves between month-end values; benchmark on weekdays only."""
    points, highs, best = [], [], 0.0
    levels = [0.0, *index]
    for offset in range(366):
        day = date(2025, 12, 31) + timedelta(days=offset)
        month = 0 if offset == 0 else day.month
        part = 0 if offset == 0 else day.day / ((day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)).day
        value = levels[0] if offset == 0 else levels[month - 1] + (levels[month] - levels[month - 1]) * part + 2.5 * math.sin(math.pi * part) * math.sin(offset / 3)
        market = None if day.weekday() > 4 else 28.4 * offset / 365 + 3 * math.sin(offset / 17)
        if offset and value > best:
            best = value
            highs.append(day.isoformat())
        points.append({"date": day.isoformat(), "portfolio_pct": Decimal(str(round(value, 4))),
                       "benchmark_pct": None if market is None else Decimal(str(round(market, 4)))})
    return points, highs


def letter_document(**overrides):
    values = [10350, 11400, 11550, 11900, 12500, 13100, 13700, 11600, 13400, 15200, 17600, 16000]
    flows = [0, 1000, 0, 0, 0, 1000, 0, -1900, 1000, 0, 0, 0]
    index = [3.5, 4.0, 5.4, 8.6, 14.0, 10.4, 15.5, 13.8, 21.7, 38.0, 59.8, 45.3]
    end = {"XTB": 5280, "CDR": 2880, "IWDA": 2560, "DNP": 1920, "KGH": 1440, "NVDA": 960, "CASH": 960}
    start = {"CDR": 3500, "PKO": 2500, "IWDA": 2000, "XTB": 1000, "CASH": 1000}
    names = {"CDR": "CD Projekt", "IWDA": "ETF World", "DNP": "Dino", "KGH": "KGHM", "NVDA": "NVIDIA", "PKO": "PKO BP", "CASH": "Cash"}

    def allocation(source):
        return [{"ticker": key, "name": names.get(key, key), "value_pln": Decimal(value), "is_cash": key == "CASH",
             **({"sold_date": "2026-09-10"} if key == "PKO" else {})}
                for key, value in source.items()]

    points, highs = daily_journey(index)
    twr = [(100 + now) / (100 + before) * 100 - 100 for before, now in zip([0.0, *index], index)]
    document = {
        "year": 2026, "period": "2026", "is_partial": False, "start_date": "2025-12-31", "end_date": "2026-12-31",
        "overall_twr_pct": Decimal("45.3"), "overall_nominal_change_pln": Decimal("4900"), "max_drawdown_pct": Decimal("-17.1"),
        "end_drawdown_pct": Decimal("-12.3"), "start_value_pln": Decimal("10000"), "end_value_pln": Decimal("16000"),
        "deposits_pln": Decimal("3000"), "withdrawals_pln": Decimal("1900"),
        "monthly_returns": [{"month": i + 1, "period": f"2026-{i + 1:02d}", "end_value_pln": Decimal(values[i]),
                             "twr_pct": Decimal(str(round(twr[i], 4))), "net_cash_flow_pln": Decimal(flows[i])} for i in range(12)],
        "journey": {"benchmark_id": "WIG", "benchmark_name": "WIG", "benchmark_currency": "PLN", "benchmark_return_pct": Decimal("28.4"),
                    "points": points},
        "ath_dates": highs,
        "market_context": [
            {"id": "WIG", "name": "WIG", "currency": "PLN", "return_pct": Decimal("28.4")},
            {"id": "NASDAQ", "name": "NASDAQ", "currency": "USD", "return_pct": Decimal("19.8")},
            {"id": "SP500", "name": "S&P 500", "currency": "USD", "return_pct": Decimal("-4.1")},
            {"id": "MSCI_WORLD", "name": "MSCI World", "currency": "EUR", "return_pct": None},
        ],
        "year_high": {"date": "2026-11-20", "value_pln": Decimal("18250")},
        "deepest_drop": {"date": "2026-12-16", "peak_date": "2026-11-20", "drawdown_pct": Decimal("-17.1"), "change_pln": Decimal("-3120")},
        "wallet_performance": [
            {"name": "IKE", "twr_pct": Decimal("52"), "end_value_pln": Decimal("7200")},
            {"name": "Long-term", "twr_pct": Decimal("58.3"), "end_value_pln": Decimal("5600")},
            {"name": "Trading", "twr_pct": Decimal("-9.4"), "end_value_pln": Decimal("3200")},
        ],
        "trading_activity": {"transaction_count": 142, "asset_count": 23, "buy_count": 80, "sell_count": 62,
                             "monthly": [{"period": f"2026-{i + 1:02d}", "transaction_count": count, "turnover_pln": Decimal(amount)}
                                         for i, (count, amount) in enumerate([(12, 2900), (9, 2100), (21, 7800), (18, 5200), (6, 900), (0, 0),
                                                                              (11, 3100), (24, 6400), (10, 2700), (14, 3600), (8, 1900), (9, 2300)])],
                             "turnover_pln": Decimal("38900"), "buy_total_pln": Decimal("20100"), "sell_total_pln": Decimal("18800")},
        "biggest_position": {"date": "2026-04-04", "ticker": "XTB", "name": "XTB", "value_pln": Decimal("6120"), "weight_pct": Decimal("54")},
        "start_allocation": allocation(start), "end_allocation": allocation(end),
    }
    return {**document, **overrides}


def test_letter_tells_the_year_with_amounts():
    subject, text, markup = yearly_email.render_yearly_letter(PROFILE, letter_document())
    text = text.replace("\u00a0", " ")
    assert "2026" in subject and "+45.30%" in subject
    assert "You opened 2026 with 10 000 PLN. Then you brought 3 000 PLN more and took 1 900 PLN home." in text
    assert "Then the market added +4 900 PLN. That is 1.6 times what you deposited, and none of it came from your pocket." in text
    assert "You closed 2026 with 16 000 PLN." in text
    assert "Highest value: 18 250 PLN on 20 November." in text
    assert "Deepest drop: -17.10% (-3 120 PLN) on 16 December. Counted from the all-time high on 20 November." in text
    assert "Your biggest month was March, with 7 800 PLN, or 20% of the year's turnover." in text
    assert "142 trades, 23 investments." in text
    assert "On 4 April it reached 6 120 PLN, or 54% of your portfolio." in text
    assert "You start 2027 with 6 holdings and 6% in cash." in text
    assert "XTB: 10.0% -> 33.0%" in text and "PKO BP: 25.0% -> Sold on 10 September" in text
    assert "Your total turnover was 38 900 PLN. That is 3.0 times your average portfolio value." in text
    assert "20 100 PLN bought" not in text and "18 800 PLN sold" not in text
    assert "Your return was higher than 3 of 3 markets." in text and "World (MSCI World): No data" in text


def test_letter_without_amounts_never_contains_money():
    subject, text, markup = yearly_email.render_yearly_letter(PROFILE, letter_document(), hide_cash=True)
    assert not re.search(r"\d[\s\u00a0]*PLN", subject + text + markup)
    assert "GAIN / LOSS" not in markup
    for amount in ("10\u00a0000", "16\u00a0000", "18\u00a0250", "6\u00a0120", "7\u00a0200", ">16.0<"):
        assert amount not in markup and amount not in text
    assert "54%" in text and "IKE: 45.0% of the portfolio" in text
    assert "Your total turnover was 3.0 times your average portfolio value." in text
    assert re.search(r"Highest value: \+\d+\.\d\d% on 20 November\.", text) and "Deepest drop: -17.10% on 16 December." in text
    assert "Your biggest month was March, with 20% of the year's turnover." in text


def test_trade_calendar_shows_every_month_and_marks_the_biggest():
    document = letter_document()
    markup = yearly_email._trade_calendar(document, False)[0]
    assert all(f">{date(2000, month, 1):%b}" in markup for month in range(1, 13))
    assert markup.count("&#9733;") == 1 and markup.index(">Mar") < markup.index("&#9733;") < markup.index(">Apr")
    assert "No trades" in markup and "21 trades" in markup
    trading = document["trading_activity"]
    partial = yearly_email._trade_calendar({**document, "trading_activity": {**trading, "monthly": trading["monthly"][:10]}}, False)[0]
    assert partial.count("&ndash;") == 2
    assert yearly_email._trade_calendar({**document, "trading_activity": {}}, False) == ("", "")


def test_only_three_biggest_wallets_are_listed():
    wallets = [{"name": name, "twr_pct": 1, "end_value_pln": value} for name, value in
               (("Fourth", 40), ("First", 500), ("Tiny", 60), ("Second", 300), ("Third", 100))]
    _, text, markup = yearly_email.render_yearly_letter(PROFILE, letter_document(wallet_performance=wallets))
    assert "Your 3 biggest wallets hold 90% of your total value. The other 2 wallets hold the rest." in text
    assert "First" in markup and "Third" in markup and "Fourth" not in markup and "Tiny" not in markup


def test_then_and_now_uses_allocation_thresholds_and_sale_dates():
    start = [
        {"ticker": "A", "name": "StartBig", "value_pln": 110},
        {"ticker": "SOLD", "name": "Sold", "value_pln": 120, "sold_date": "2026-06-12"},
        {"ticker": "B", "name": "StartFive", "value_pln": 50},
        {"ticker": "TINY", "name": "Tiny", "value_pln": 49},
        *[{"ticker": f"S{i}", "name": f"Small{i}", "value_pln": 33.55} for i in range(20)],
    ]
    end = [
        {"ticker": "A", "name": "StartBig", "value_pln": 40},
        {"ticker": "B", "name": "StartFive", "value_pln": 40},
        {"ticker": "TINY", "name": "Tiny", "value_pln": 49},
        {"ticker": "FIVE", "name": "EndFive", "value_pln": 50},
        {"ticker": "BIG", "name": "EndBig", "value_pln": 821},
    ]
    rows, shown = yearly_email._allocation_rows({"start_allocation": start, "end_allocation": end})
    assert {row["name"] for row in shown} == {"StartBig", "SOLD", "StartFive", "EndFive", "EndBig"}
    assert rows[-1]["name"] == "Other holdings"
    chapter, text = yearly_email._allocation_chapter(
        letter_document(start_allocation=start, end_allocation=end), hide_cash=False
    )
    assert "The table shows holdings that were at least 5% at the start or on 31 December." in chapter
    assert "Sold on 12 June" in chapter and "SOLD: 12.0% -> Sold on 12 June" in text
    assert "StartBig: 11.0% -> under 5%" in text and "Under 5%" in chapter and "4.0%</td>" not in chapter
    assert "StartFive: 5.0% -> under 5%" in text and "Tiny" not in chapter and "Small0" not in chapter
    without_start = yearly_email._allocation_chapter(letter_document(start_allocation=[], end_allocation=end), hide_cash=False)[1]
    assert "that were at least 5% on 31 December." in without_start


def test_small_cash_share_stays_visible():
    end = [{"ticker": "BIG", "name": "EndBig", "value_pln": 970}, {"ticker": "CASH", "name": "Cash", "value_pln": 30, "is_cash": True}]
    text = yearly_email._allocation_chapter(letter_document(start_allocation=[], end_allocation=end), hide_cash=True)[1]
    assert "Cash: 3.0%" in text


def test_yearly_letter_shows_brand_name_for_imported_label():
    row = {"ticker": "CDR.WA", "name": "CDPROJEKT (CDR)", "value_pln": 1000}
    biggest = {"date": "2026-04-04", "ticker": "CDR.WA", "name": "CDPROJEKT (CDR)", "value_pln": 1000, "weight_pct": 40}
    _, text, markup = yearly_email.render_yearly_letter(
        PROFILE, letter_document(start_allocation=[row], end_allocation=[row], biggest_position=biggest)
    )
    assert "Your biggest position was CD Projekt RED." in text and "CD Projekt RED: 100.0%" in text
    assert "cdprojekt" not in (text + markup).lower()


def test_yearly_wrap_marks_fully_sold_start_positions():
    start = [{"ticker": "ABC", "value_pln": Decimal("200"), "weight_pct": Decimal("20")}]
    end = [{"ticker": "XYZ", "value_pln": Decimal("1000")}]
    transactions = [
        {"type": "SELL", "ticker": "ABC", "transactionDate": "2025-03-04"},
        {"type": "SELL", "ticker": "ABC", "transactionDate": "2025-04-08"},
    ]
    marked = wrap_generator._mark_sold_positions(start, end, transactions)
    assert marked[0]["sold_date"] == "2025-04-08"


def test_journey_png_and_highs():
    document = letter_document()
    png = yearly_email.render_journey_png(document)
    assert png.startswith(b"\x89PNG") and len(png) < 300_000
    text = yearly_email.render_yearly_letter(PROFILE, document)[1]
    assert f"You set a new all-time high on {len(document['ath_dates'])} days." in text and "slipped away since" in text
    assert yearly_email._journey_data(document)["best"][0].isoformat() == document["ath_dates"][-1]
    assert "No new all-time high this time." in yearly_email.render_yearly_letter(PROFILE, letter_document(ath_dates=[]))[1]


@pytest.mark.parametrize(("values", "expected"), [
    ([0, 2], [0, 0.5, 1, 1.5, 2]),
    ([0, 15], [0, 5, 10, 15]),
    ([0, 58], [0, 20, 40, 60]),
    ([-17, 58], [-20, 0, 20, 40, 60]),
    ([0, 0], [-1, 0, 1]),
])
def test_journey_y_axis_uses_dynamic_nice_ticks(values, expected):
    import yearly_chart

    assert yearly_chart._nice_y_ticks(values) == expected


def test_every_all_time_high_has_its_own_star():
    import yearly_chart
    document = letter_document()
    with patch.object(yearly_chart._Canvas, "star", autospec=True) as star:
        assert yearly_email.render_journey_png(document)
    gold = [call.args[1:4] for call in star.call_args_list if call.args[4] == yearly_chart.GOLD]
    assert len(gold) == len(document["ath_dates"]) == len({position[0] for position in gold})
    assert [radius for _, _, radius in gold].count(26) == 1


def test_money_and_journey_share_one_section():
    text, markup = yearly_email.render_yearly_letter(PROFILE, letter_document(), chart_src="cid:journey")[1:]
    assert "THE MONEY" not in markup and markup.count("THE JOURNEY") == 1
    assert "You left WIG behind.\n+45.30% for you. +28.40% for WIG. That puts you 16.90 percentage points ahead." in text
    without_history = yearly_email.render_yearly_letter(PROFILE, letter_document(journey={}))[1]
    assert "You opened 2026 with" in without_history and "You set a new" not in without_history


@pytest.mark.parametrize("own,market,title,ending", [
    (164.1, 38.54, "You left WIG behind.", "That is 4.3 times the WIG return."),
    (5, 9, "You went up. WIG went up more.", "4.00 percentage points behind."),
    (5, -9, "You left WIG behind.", "14.00 percentage points ahead."),
    (-5, -9, "A rough year. Rougher for WIG.", "4.00 percentage points ahead. It is still a loss."),
    (-5, 9, "This one left a mark.", "14.00 percentage points behind."),
    (-5, None, "This one left a mark.", "-5.00% for you."),
    (7, 7, "You and WIG, side by side.", "A dead heat."),
])
def test_journey_opening_matches_the_result(own, market, title, ending):
    opening = yearly_email._journey_opening(own, market, "WIG")
    assert opening[0] == title and opening[1].endswith(ending)


def test_markets_are_explained_and_listed_from_poland_to_the_world():
    ids = ["MSCI_WORLD", "SP500", "NASDAQ", "FTSE100", "DAX", "WIG"]
    context = [{"id": key, "name": key, "currency": "X", "return_pct": 1} for key in ids]
    journey = {"benchmark_id": "CUSTOM", "benchmark_name": "Custom", "benchmark_return_pct": 2}
    names = [row["name"] for row in yearly_email._market_rows({"market_context": context, "journey": journey})]
    assert names == ["Poland (WIG)", "Germany (DAX)", "Great Britain (FTSE 100)", "US tech (NASDAQ)",
                     "US (S&P 500)", "Custom", "World (MSCI World)"]


@pytest.mark.parametrize("months,shift", [(1, 0), (12, -60), (5, -200)])
def test_journey_png_handles_short_and_losing_years(months, shift):
    base = letter_document()
    points = [{**p, "portfolio_pct": None if p["portfolio_pct"] is None else p["portfolio_pct"] + shift}
              for p in base["journey"]["points"] if p["date"] < f"2026-{months + 1:02d}" or months == 12]
    document = letter_document(journey={**base["journey"], "points": points}, monthly_returns=base["monthly_returns"][:months], ath_dates=[])
    assert yearly_email.render_journey_png(document).startswith(b"\x89PNG")


def test_letter_is_still_sent_when_the_chart_fails():
    ses = MagicMock()
    ses.send_email.return_value = {"MessageId": "plain"}
    with patch("yearly_chart.draw_journey", side_effect=RuntimeError):
        assert yearly_email.send_yearly_letter(PROFILE, letter_document(), ses_client=ses)["success"] is True
    assert "cid:" not in ses.send_email.call_args.kwargs["Message"]["Body"]["Html"]["Data"]
    ses.send_raw_email.assert_not_called()


def test_privacy_setting_matches_monthly_switch():
    hidden = {**PROFILE, "settings": {"hideCashInNotifications": True}}
    assert "GAIN / LOSS" not in yearly_email.render_yearly_letter(hidden, letter_document())[2]
    assert "GAIN / LOSS" in yearly_email.render_yearly_letter(hidden, letter_document(), hide_cash=False)[2]


def test_markup_is_gmail_safe_and_keeps_data_inside_the_message():
    markup = yearly_email.render_yearly_letter(PROFILE, letter_document(), chart_src="cid:journey")[2]
    assert len(markup.encode()) < 100_000  # Gmail clips messages above about 102 KB.
    assert "quickchart" not in markup and "<svg" not in markup and "<script" not in markup
    assert markup.count("<img") == 2 and 'src="cid:journey"' in markup
    assert markup.count("<table") == markup.count("</table>")
    padded = re.findall(r'<td[^>]*padding:(?:40|52)px[^>]*>', markup)
    assert padded and all('bgcolor="#07091A"' in cell for cell in padded)


def test_names_are_escaped():
    document = letter_document(wallet_performance=[{"name": "<b>IKE</b>", "twr_pct": 1, "end_value_pln": 10}])
    markup = yearly_email.render_yearly_letter({**PROFILE, "nickname": "<i>M</i>"}, document)[2]
    assert "<b>IKE" not in markup and "<i>M" not in markup and "&lt;b&gt;IKE" in markup


def test_loss_partial_year_and_missing_sections():
    document = letter_document(
        is_partial=True, end_date="2026-12-28", overall_twr_pct=Decimal("-5"), overall_nominal_change_pln=Decimal("-700"),
        start_allocation=[], biggest_position=None, deepest_drop=None, year_high=None, wallet_performance=[],
        trading_activity={"transaction_count": 0}, deposits_pln=0, withdrawals_pln=0,
        market_context=[{"id": "WIG", "name": "WIG", "currency": "PLN", "return_pct": Decimal("-9")}],
    )
    subject, text, _ = yearly_email.render_yearly_letter(PROFILE, document)
    text = text.replace("\u00a0", " ")
    assert "so far" in subject and "A hard year so far." in text
    assert "By 28 December you had" in text and "Then the market took 700 PLN. That is a real loss." in text
    assert "Losing less is still losing." in text
    assert "No trades." in text and "Wallets:" not in text and "Highest value" not in text
    assert "You now hold 6 holdings" in text


def test_each_recipient_gets_a_separate_message_and_failures_are_reported():
    ses = MagicMock()
    ses.send_raw_email.side_effect = [
        {"MessageId": "one"}, ClientError({"Error": {"Code": "MessageRejected", "Message": "Email address is not verified"}}, "SendRawEmail"),
    ]
    result = yearly_email.send_yearly_letter(PROFILE, letter_document(), ses_client=ses)
    calls = [call.kwargs for call in ses.send_raw_email.call_args_list]
    assert [call["Destinations"] for call in calls] == [["me@example.com"], ["friend@example.com"]]
    message = message_from_bytes(calls[0]["RawMessage"]["Data"], policy=policy.default)
    assert message["To"] == "me@example.com" and "friend@example.com" not in str(message)
    second = message_from_bytes(calls[1]["RawMessage"]["Data"], policy=policy.default)
    assert message["X-Entity-Ref-ID"] and message["X-Entity-Ref-ID"] != second["X-Entity-Ref-ID"]
    image = next(part for part in message.walk() if part.get_content_type() == "image/png")
    assert image["Content-ID"] == "<journey>" and image.get_content_disposition() == "inline"
    assert "cid:journey" in message.get_body(("html",)).get_content() and "Dear Michał," in message.get_body(("plain",)).get_content()
    assert result == {"success": True, "message_id": "one", "recipients": ["me@example.com"], "failed_recipients": ["friend@example.com"]}


def test_automatic_letter_follows_the_monthly_notification_switch():
    ses = MagicMock()
    disabled = {**PROFILE, "settings": {"emailNotifications": False}}
    assert yearly_email.send_yearly_letter_if_enabled(disabled, letter_document(), ses_client=ses)["skipped"] is True
    ses.send_email.assert_not_called()
    ses.send_raw_email.assert_not_called()


@pytest.mark.parametrize("event,sent", [
    ({"asOfDate": "2027-01-01"}, 1),
    ({"asOfDate": "2027-01-01", "force": True}, 0),
    ({"asOfDate": "2027-01-01", "skip_email": True}, 0),
    ({"asOfDate": "2027-02-01"}, 0),
])
def test_schedule_sends_only_on_first_january_and_never_after_recalculation(event, sent):
    send = MagicMock(return_value={"success": True})
    with patch.object(trigger_recalc, "_all_user_ids", return_value=["user-1"]), \
         patch.object(trigger_recalc.wrap_generator, "generate_monthly_wrap", return_value={"period": "2026-12"}), \
         patch.object(trigger_recalc.wrap_generator, "generate_yearly_wrap", return_value=letter_document()) as generate, \
         patch.object(trigger_recalc.db, "get_user", return_value=PROFILE), \
         patch("email_service.send_monthly_recap_email_if_enabled"), \
         patch("yearly_email.send_yearly_letter_if_enabled", send):
        trigger_recalc.monthly_wrap_handler({"action": "scheduled", **event}, None)
    assert send.call_count == sent
    if event["asOfDate"].startswith("2027-01"):
        generate.assert_called_once_with("user-1", 2026)
    else:
        generate.assert_not_called()


def _post(payload, cached):
    table = MagicMock()
    table.get_item.return_value = {"Item": cached} if cached else {}
    send = MagicMock(side_effect=lambda _profile, _item, recipients, hide_cash: {"success": True, "recipients": recipients})
    event = {"httpMethod": "POST", "path": "/monthly-wraps/email", "body": json.dumps(payload),
             "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}}}
    with patch.object(handler.boto3, "resource", return_value=MagicMock(Table=lambda _name: table)), \
         patch.object(handler, "instrument_table", side_effect=lambda value: value), \
         patch.object(handler.db, "get_user", return_value=PROFILE), \
         patch("yearly_email.send_yearly_letter", send):
        return handler.monthly_wrap_send_email_handler(event), send


@pytest.mark.parametrize("scope,expected", [
    (None, ["me@example.com"]), ("me", ["me@example.com"]), ("all", ["me@example.com", "friend@example.com"]),
])
def test_manual_letter_reaches_subscribers_only_when_chosen(scope, expected):
    cached = letter_document(year=2025, schema_version=wrap_generator.YEARLY_SCHEMA_VERSION)
    payload = {"year": "2025", "hideCash": True, **({"recipientScope": scope} if scope else {})}
    response, send = _post(payload, cached)
    assert response["statusCode"] == 200
    assert send.call_args.kwargs == {"recipients": expected, "hide_cash": True}


@pytest.mark.parametrize("payload", [{"year": "26"}, {"year": "2025", "period": "2025-01"}, {"year": "1999"}])
def test_manual_letter_rejects_bad_year(payload):
    response, send = _post(payload, None)
    assert response["statusCode"] == 400
    send.assert_not_called()


def test_yearly_positions_use_eve_holdings_and_find_biggest_position(monkeypatch):
    transactions = [
        {"type": "DEPOSIT", "value": 2000, "transactionDate": "2025-12-01"},
        {"type": "BUY", "ticker": "XTB.WA", "holdingId": "x", "name": "XTB", "quantity": 10, "value": 1000, "currency": "PLN", "transactionDate": "2025-12-02"},
        {"type": "BUY", "ticker": "XTB.WA", "holdingId": "x", "name": "XTB", "quantity": 5, "value": 500, "currency": "PLN", "transactionDate": "2026-01-02"},
        {"type": "SELL", "ticker": "XTB.WA", "holdingId": "x", "name": "XTB", "quantity": 15, "value": 1500, "currency": "PLN", "transactionDate": "2026-01-06"},
    ]
    fetches = []

    def prices(symbols, currencies, start, end):
        fetches.append((symbols, currencies, start, end))
        return {"XTB.WA": {"2025-12-31": Decimal("100"), "2026-01-05": Decimal("200"), "2026-01-07": Decimal("900")}}

    monkeypatch.setattr(wrap_generator.snapshots, "_fetch_price_history_range", prices)
    monkeypatch.setattr(wrap_generator.portfolios, "list_holdings", lambda *_args: [
        {"ticker": "XTB.WA", "holdingId": "x", "name": "XTB Holdings"},
    ])
    result = wrap_generator._yearly_positions("user-1", [{"portfolioId": "w", "currency": "PLN"}], {"w": transactions}, date(2026, 1, 1), date(2026, 1, 8))
    assert fetches == [({"XTB.WA"}, set(), "2025-12-31", "2026-01-08")]
    assert [(row["ticker"], row["value_pln"]) for row in result["start_allocation"]] == [("XTB.WA", Decimal("1000.00")), ("CASH", Decimal("1000.00"))]
    assert result["biggest_position"] == {"date": "2026-01-05", "ticker": "XTB.WA", "name": "XTB Holdings",
                                          "value_pln": Decimal("3000.00"), "weight_pct": Decimal("85.7143")}


def test_deepest_drop_excludes_deposits():
    def row(day, value, unit):
        return {"snapshotDate": day, "portfolioValue": Decimal(value), "unitPrice": Decimal(unit)}

    items = [row("2025-12-31", 1000, 100), row("2026-02-01", 1200, 120), row("2026-02-10", 1400, 90), row("2026-02-20", 1500, 96)]
    transactions = [{"type": "DEPOSIT", "value": 500, "transactionDate": "2026-02-05"}]
    start, end = date(2026, 1, 1), date(2026, 3, 1)
    series = wrap_generator._yearly_drawdown_series(items, start, end)
    result = wrap_generator._yearly_high_and_drop(items, transactions, series, start, end)
    assert result["year_high"] == {"date": "2026-02-20", "value_pln": Decimal("1500.00")}
    assert result["deepest_drop"] == {"date": "2026-02-10", "peak_date": "2026-02-01",
                                      "drawdown_pct": Decimal("-25.0000"), "change_pln": Decimal("-300.00")}


def test_opening_deposit_is_not_counted_twice():
    items = [
        {"snapshotDate": "2026-03-03", "portfolioValue": Decimal("10000"), "unitPrice": Decimal("100")},
        {"snapshotDate": "2026-12-31", "portfolioValue": Decimal("12000"), "unitPrice": Decimal("110")},
    ]
    transactions = [
        {"type": "DEPOSIT", "value": 10000, "transactionDate": "2026-03-03"},
        {"type": "DEPOSIT", "value": 1000, "transactionDate": "2026-06-01"},
    ]
    result = wrap_generator._period_performance(items, transactions, date(2026, 1, 1), date(2027, 1, 1))
    assert result["nominal_change_pln"] == Decimal("1000.00")
