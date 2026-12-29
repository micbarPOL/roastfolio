import json
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "lambda"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import handler  # noqa: E402


class _WrapTable:
    def __init__(self, item=None):
        self.item = item
        self.keys = []

    def get_item(self, Key):
        self.keys.append(Key)
        return {"Item": self.item} if self.item else {}


class _DynamoResource:
    def __init__(self, table):
        self.table = table

    def Table(self, _name):
        return self.table


def test_monthly_wrap_api_reads_only_authenticated_users_partition():
    table = _WrapTable({
        "PK": "USER#user-1",
        "SK": "WRAP#MONTH#2026-09",
        "period": "2026-09",
        "overall_twr_pct": Decimal("4.25"),
    })
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"period": "2026-09"},
    }

    with patch.object(
        handler.boto3, "resource", return_value=_DynamoResource(table)
    ):
        response = handler.monthly_wraps_handler(event)

    assert response["statusCode"] == 200
    assert table.keys == [{"PK": "USER#user-1", "SK": "WRAP#MONTH#2026-09"}]
    assert json.loads(response["body"])["item"]["overall_twr_pct"] == 4.25


def test_monthly_wrap_api_rejects_invalid_period():
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"period": "September"},
    }
    response = handler.monthly_wraps_handler(event)
    assert response["statusCode"] == 400


def test_yearly_wrap_api_generates_and_returns_authenticated_year():
    table = _WrapTable()
    generated = {"PK": "USER#user-1", "SK": "WRAP#YEAR#2025", "report_type": "YEARLY_AUDIT", "year": 2025}
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"year": "2025"},
    }
    with patch.object(handler.boto3, "resource", return_value=_DynamoResource(table)), \
         patch("wrap_generator.generate_yearly_wrap", return_value=generated) as generate:
        response = handler.monthly_wraps_handler(event)
    assert response["statusCode"] == 200
    assert json.loads(response["body"])["item"]["report_type"] == "YEARLY_AUDIT"
    assert table.keys == [{"PK": "USER#user-1", "SK": "WRAP#YEAR#2025"}]
    generate.assert_called_once_with("user-1", 2025)


def test_yearly_wrap_api_returns_cached_historical_report():
    cached = {"PK": "USER#user-1", "SK": "WRAP#YEAR#2024", "report_type": "YEARLY_AUDIT", "schema_version": 3, "year": 2024}
    table = _WrapTable(cached)
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"year": "2024"},
    }
    with patch.object(handler.boto3, "resource", return_value=_DynamoResource(table)), \
         patch("wrap_generator.generate_yearly_wrap", side_effect=AssertionError("cached year should not regenerate")):
        response = handler.monthly_wraps_handler(event)
    assert response["statusCode"] == 200
    assert json.loads(response["body"])["item"]["year"] == 2024


def test_yearly_wrap_api_refreshes_cached_current_year_when_requested():
    now = handler.datetime.now(handler.timezone.utc)
    year = now.year
    cached = {
        "PK": "USER#user-1", "SK": f"WRAP#YEAR#{year}", "report_type": "YEARLY_AUDIT",
        "year": year, "generated_at": now.strftime("%Y-%m-%dT00:00:00Z"),
    }
    generated = {**cached, "overall_twr_pct": Decimal("4.2"), "generated_at": "fresh"}
    table = _WrapTable(cached)
    event = {
        "httpMethod": "GET", "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"year": str(year), "refresh": "1"},
    }
    with patch.object(handler.boto3, "resource", return_value=_DynamoResource(table)), \
         patch("wrap_generator.generate_yearly_wrap", return_value=generated) as generate:
        response = handler.monthly_wraps_handler(event)
    assert response["statusCode"] == 200
    assert json.loads(response["body"])["item"]["generated_at"] == "fresh"
    generate.assert_called_once_with("user-1", year)


def test_yearly_wrap_api_regenerates_legacy_cache():
    cached = {"PK": "USER#user-1", "SK": "WRAP#YEAR#2024", "schema_version": 2, "year": 2024}
    updated = {**cached, "schema_version": 3}
    table = _WrapTable(cached)
    event = {"httpMethod": "GET", "path": "/monthly-wraps",
             "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
             "queryStringParameters": {"year": "2024"}}
    with patch.object(handler.boto3, "resource", return_value=_DynamoResource(table)), \
         patch("wrap_generator.generate_yearly_wrap", return_value=updated) as generate:
        response = handler.monthly_wraps_handler(event)
    assert json.loads(response["body"])["item"]["schema_version"] == 3
    generate.assert_called_once_with("user-1", 2024)


def test_yearly_wrap_api_rejects_invalid_year():
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"year": "next"},
    }
    response = handler.monthly_wraps_handler(event)
    assert response["statusCode"] == 400


def test_monthly_wrap_api_authenticates_via_bearer_header_when_authorizer_absent():
    import base64
    table = _WrapTable({
        "PK": "USER#prod-user-123",
        "SK": "WRAP#MONTH#2026-08",
        "period": "2026-08",
    })
    payload = json.dumps({"sub": "prod-user-123"}).encode()
    header = json.dumps({"alg": "none"}).encode()
    token = f"{base64.urlsafe_b64encode(header).decode().rstrip('=')}.{base64.urlsafe_b64encode(payload).decode().rstrip('=')}.sig"
    
    # Simulate API Gateway request with NO requestContext authorizer claims
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {},
        "headers": {"Authorization": f"Bearer {token}"},
        "queryStringParameters": {"period": "2026-08"},
    }

    with patch.object(
        handler.boto3, "resource", return_value=_DynamoResource(table)
    ):
        response = handler.monthly_wraps_handler(event)

    assert response["statusCode"] == 200
    assert table.keys == [{"PK": "USER#prod-user-123", "SK": "WRAP#MONTH#2026-08"}]


def test_monthly_wrap_api_serves_stored_mtd_without_recomputing_unless_refresh():
    from datetime import datetime, timezone
    current_ym = datetime.now(timezone.utc).strftime("%Y-%m")
    stored = {
        "PK": "USER#user-1",
        "SK": f"WRAP#MONTH#{current_ym}",
        "period": current_ym,
        "overall_twr_pct": Decimal("2.5"),
    }
    table = _WrapTable(stored)
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"period": current_ym},
    }

    with patch.object(handler.boto3, "resource", return_value=_DynamoResource(table)), \
         patch("snapshots.generate_user_snapshots", side_effect=AssertionError("should not recompute")) as snap_mock, \
         patch("wrap_generator.generate_monthly_wrap", side_effect=AssertionError("should not recompute")) as wrap_mock:
        response = handler.monthly_wraps_handler(event)

    assert response["statusCode"] == 200
    body = json.loads(response["body"])["item"]
    assert body["overall_twr_pct"] == 2.5
    assert body["is_live"] is True
    snap_mock.assert_not_called()
    wrap_mock.assert_not_called()


def test_monthly_wrap_api_refresh_flag_recomputes_live_mtd_with_live_value():
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    current_ym = now.strftime("%Y-%m")
    table = _WrapTable({
        "PK": "USER#user-1",
        "SK": f"WRAP#MONTH#{current_ym}",
        "period": current_ym,
        "overall_twr_pct": Decimal("2.5"),
    })
    refreshed_doc = {
        "PK": "USER#user-1",
        "SK": f"WRAP#MONTH#{current_ym}",
        "period": current_ym,
        "overall_twr_pct": Decimal("3.1"),
    }
    event = {
        "httpMethod": "GET",
        "path": "/monthly-wraps",
        "requestContext": {"authorizer": {"claims": {"sub": "user-1"}}},
        "queryStringParameters": {"period": current_ym, "refresh": "1", "live_value": "123456.78"},
    }

    with patch.object(handler.boto3, "resource", return_value=_DynamoResource(table)), \
         patch("snapshots.generate_user_snapshots") as snap_mock, \
         patch("wrap_generator.generate_monthly_wrap", return_value=refreshed_doc) as wrap_mock:
        response = handler.monthly_wraps_handler(event)

    assert response["statusCode"] == 200
    body = json.loads(response["body"])["item"]
    assert body["overall_twr_pct"] == 3.1
    assert body["is_live"] is True
    snap_mock.assert_called_once_with(
        "user-1", now.strftime("%Y-%m-%d"), overwrite=True, live_value=Decimal("123456.78")
    )
    wrap_mock.assert_called_once_with(
        "user-1", now.year, now.month, live_value=Decimal("123456.78"), is_email=False
    )


