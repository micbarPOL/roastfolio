import json
import importlib.util
import re
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("observability", ROOT / "lambda" / "observability.py")
observability = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(observability)

pytestmark = pytest.mark.full


@pytest.fixture(autouse=True)
def detailed_metrics(monkeypatch):
    monkeypatch.setattr(observability, "_DETAIL_METRICS", True)


def _metric_event(output):
    return json.loads(output.strip().splitlines()[-1])


def test_standard_mode_logs_api_without_creating_embedded_metrics(capsys, monkeypatch):
    monkeypatch.setattr(observability, "_DETAIL_METRICS", False)

    @observability.observe_api
    def handler(_event, _context):
        return {"statusCode": 200, "body": "ok"}

    assert handler({"resource": "/prices", "httpMethod": "GET"}, None)["statusCode"] == 200
    event = _metric_event(capsys.readouterr().out)
    assert "_aws" not in event
    assert event["eventType"] == "api_request"
    assert event["DurationMs"] >= 0


def test_standard_mode_keeps_errors_but_omits_successful_detail(capsys, monkeypatch):
    monkeypatch.setattr(observability, "_DETAIL_METRICS", False)
    with observability.observe_stage("/prices", "GET", "portfolio_load"):
        pass
    assert capsys.readouterr().out == ""
    with pytest.raises(ValueError):
        with observability.observe_stage("/prices", "GET", "portfolio_load"):
            raise ValueError("private detail")
    output = capsys.readouterr().out
    event = _metric_event(output)
    assert "_aws" not in event
    assert event["Error"] == 1
    assert "private detail" not in output


def test_standard_mode_keeps_storage_and_dependency_errors_without_secrets(capsys, monkeypatch):
    monkeypatch.setattr(observability, "_DETAIL_METRICS", False)

    class FakeTable:
        name = "test-table"

        def get_item(self, **_kwargs):
            raise RuntimeError("private-user")

    with pytest.raises(RuntimeError, match="private-user"):
        observability.instrument_table(FakeTable()).get_item(Key={"userId": "private-user"})
    with pytest.raises(ValueError, match="private-symbol"):
        observability._observe_yahoo("prices", "history", lambda: (_ for _ in ()).throw(ValueError("private-symbol")))
    output = capsys.readouterr().out
    events = [json.loads(line) for line in output.splitlines()]
    assert [event["eventType"] for event in events] == ["dynamodb_operation", "dependency_call"]
    assert all(event["Error"] == 1 and "_aws" not in event for event in events)
    assert "private-user" not in output and "private-symbol" not in output


def test_signup_trigger_does_not_log_account_data(caplog, monkeypatch):
    fake_db = types.ModuleType("db")
    fake_db.create_user = lambda user_id, email, nickname: {"userId": user_id}
    monkeypatch.setitem(sys.modules, "db", fake_db)
    spec = importlib.util.spec_from_file_location("privacy_trigger", ROOT / "lambda" / "trigger.py")
    trigger = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trigger)
    event = {"triggerSource": "PostConfirmation_ConfirmSignUp", "request": {"userAttributes": {"sub": "private-user", "email": "private@example.test"}}}
    assert trigger.handler(event, None) is event
    assert "private-user" not in caplog.text
    assert "private@example.test" not in caplog.text


@pytest.mark.parametrize("environment,days", [("dev", "7"), ("prod", "30")])
def test_log_retention_targets_only_stack_functions(tmp_path, environment, days):
    aws = tmp_path / "aws"
    calls = tmp_path / "calls"
    aws.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> "$CALLS"
case "$1 $2" in
  'cloudformation list-stack-resources') printf 'owned-existing\\towned-new\\n' ;;
  'logs describe-log-groups') case "$*" in *owned-existing*) echo /aws/lambda/owned-existing ;; *) echo None ;; esac ;;
esac
""")
    aws.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(calls)}
    subprocess.run(["bash", str(ROOT / "scripts" / "configure_log_retention.sh"), environment, "fixture-stack", "us-west-2"], env=env, check=True)
    logged = calls.read_text().splitlines()
    assert sum(line.startswith("logs create-log-group") for line in logged) == 1
    policies = [line for line in logged if line.startswith("logs put-retention-policy")]
    assert len(policies) == 2
    assert all(f"--retention-in-days {days}" in line for line in policies)
    assert any("/aws/lambda/owned-existing" in line for line in policies)
    assert any("/aws/lambda/owned-new" in line for line in policies)


def test_log_retention_rejects_unknown_environment_without_aws_calls(tmp_path):
    aws = tmp_path / "aws"
    calls = tmp_path / "calls"
    aws.write_text('#!/bin/sh\necho called >> "$CALLS"\n')
    aws.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(calls)}
    result = subprocess.run(["bash", str(ROOT / "scripts" / "configure_log_retention.sh"), "unknown", "fixture-stack", "us-west-2"], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert not calls.exists()


def test_api_metrics_use_normalized_route_and_do_not_log_request_data(capsys, monkeypatch):
    monkeypatch.setattr(observability, "_ENVIRONMENT", "test")

    @observability.observe_api
    def handler(event, _context):
        return {"statusCode": 200, "body": "ok"}

    handler({"path": "/portfolios/private-id/transactions", "httpMethod": "GET", "headers": {"Authorization": "secret"}}, None)

    output = capsys.readouterr().out
    metric = _metric_event(output)
    assert metric["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "Roastfolio/API"
    assert metric["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Environment", "Route", "Method"]]
    assert metric["Route"] == "/portfolios/{portfolioId}/transactions"
    assert metric["StatusCode"] == 200
    assert metric["RequestCount"] == 1
    assert metric["ErrorCount"] == 0
    assert "secret" not in output


def test_api_metrics_record_failures_and_reraise(capsys):
    @observability.observe_api
    def handler(_event, _context):
        raise RuntimeError("backend failure")

    with pytest.raises(RuntimeError, match="backend failure"):
        handler({"resource": "/prices", "httpMethod": "GET"}, None)

    metric = _metric_event(capsys.readouterr().out)
    assert metric["StatusCode"] == 500
    assert metric["ErrorCount"] == 1
    assert metric["ErrorType"] == "RuntimeError"
    assert "backend failure" not in json.dumps(metric)


def test_prices_exposes_server_duration_and_exact_utf8_payload_bytes(capsys):
    @observability.observe_api
    def handler(_event, _context):
        return {"statusCode": 200, "body": '{"name":"\u0141"}',
                "headers": {"Access-Control-Expose-Headers": "Existing"}}

    response = handler({"resource": "/prices", "httpMethod": "GET",
                        "queryStringParameters": {"view": "lite"}}, None)
    assert response["headers"]["Server-Timing"].startswith("app;dur=")
    assert int(response["headers"]["X-Response-Bytes"]) == len(response["body"].encode("utf-8"))
    assert response["headers"]["Access-Control-Expose-Headers"] == "Existing, Server-Timing, X-Response-Bytes"
    metric = _metric_event(capsys.readouterr().out)
    assert metric["View"] == "lite"
    assert isinstance(metric["ColdStart"], bool)
    assert metric["_aws"]["CloudWatchMetrics"][0]["Dimensions"][-1] == ["Environment", "Route", "Method", "View"]


def test_stage_metrics_include_route_stage_duration_and_failure(capsys):
    with pytest.raises(ValueError):
        with observability.observe_stage("/prices", "GET", "portfolio_load"):
            raise ValueError("private operation detail")

    metric = _metric_event(capsys.readouterr().out)
    assert metric["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "Roastfolio/Performance"
    assert metric["Route"] == "/prices"
    assert metric["Stage"] == "portfolio_load"
    assert metric["StageErrorCount"] == 1
    assert "private operation detail" not in json.dumps(metric)


def test_yahoo_ticker_metrics_measure_fast_info_and_history_without_ticker_dimension(capsys, monkeypatch):
    class FakeFastInfo:
        last_price = 12.5

        def get(self, key, default=None):
            return self.last_price if key == "last_price" else default

    class FakeTicker:
        fast_info = FakeFastInfo()

        def history(self, **_kwargs):
            return [1, 2, 3]

    class FakeYahoo:
        Ticker = lambda *_args: FakeTicker()

    monkeypatch.setattr(observability, "_ENVIRONMENT", "dev")
    ticker = observability.instrument_yahoo_module(FakeYahoo(), "prices").Ticker("PUBLIC.SYMBOL")
    assert ticker.fast_info.last_price == 12.5
    assert ticker.history(period="5d") == [1, 2, 3]

    events = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert len(events) == 3
    assert all(event["Provider"] == "YahooFinance" and event["Feature"] == "prices" for event in events)
    assert {event["Operation"] for event in events} == {"fast_info", "fast_info_last_price", "history_5d"}
    dimensions = events[0]["_aws"]["CloudWatchMetrics"][0]["Dimensions"][0]
    assert dimensions == ["Environment", "Provider", "Feature", "Operation"]
    assert all("Ticker" not in dimension for dimension in dimensions)


def test_instrumented_table_records_duration_capacity_and_item_count(capsys):
    class FakeTable:
        name = "test-portfolios"
        meta = object()

        def query(self, **kwargs):
            assert kwargs["ReturnConsumedCapacity"] == "TOTAL"
            return {"Items": [{"sk": "private-key"}], "ConsumedCapacity": {"CapacityUnits": 2.5}}

    result = observability.instrument_table(FakeTable()).query(KeyConditionExpression="pk = :pk")

    assert len(result["Items"]) == 1
    metric = _metric_event(capsys.readouterr().out)
    assert metric["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "Roastfolio/Storage"
    assert metric["Table"] == "test-portfolios"
    assert metric["Operation"] == "query"
    assert metric["ItemsReturned"] == 1
    assert metric["ConsumedCapacityUnits"] == 2.5
    assert "private-key" not in json.dumps(metric)


def test_instrumented_table_records_storage_errors(capsys):
    class FakeTable:
        name = "test-portfolios"

        def get_item(self, **_kwargs):
            raise RuntimeError("storage unavailable")

    with pytest.raises(RuntimeError):
        observability.instrument_table(FakeTable()).get_item(Key={"userId": "private-user"})

    metric = _metric_event(capsys.readouterr().out)
    assert metric["OperationErrorCount"] == 1
    assert metric["ItemsReturned"] == 0
    assert "private-user" not in json.dumps(metric)


def test_cloudwatch_dashboard_body_is_valid_json_with_performance_and_storage_widgets():
    class CloudFormationLoader(yaml.SafeLoader):
        pass

    def construct_intrinsic(loader, _tag_suffix, node):
        if isinstance(node, yaml.ScalarNode):
            return loader.construct_scalar(node)
        if isinstance(node, yaml.SequenceNode):
            return loader.construct_sequence(node)
        return loader.construct_mapping(node)

    CloudFormationLoader.add_multi_constructor("!", construct_intrinsic)
    template = yaml.load((ROOT / "template.yaml").read_text(), Loader=CloudFormationLoader)
    body, substitutions = template["Resources"]["ObservabilityDashboard"]["Properties"]["DashboardBody"]
    stack_values = {
        "Environment": "dev",
        "AWS::Region": "us-west-2",
        "PricesFunction": "dev-emerytura-live-prices",
        "DataTable": "dev-roastfolio-data",
        "TransactionsTable": "dev-roastfolio-transactions",
        "SnapshotsTable": "dev-roastfolio-snapshots",
        "UsersTable": "dev-roastfolio-users",
        "RetirementPlansTable": "dev-roastfolio-retirement-plans",
        "DiaryTable": "dev-roastfolio-diary",
        "ApiName": "dev-emerytura-prices-api",
    }
    replacements = {**{k: v for k, v in substitutions.items() if isinstance(v, str)}, **stack_values}
    resolved = re.sub(r"\$\{([^}]+)\}", lambda match: replacements[match.group(1)], body)
    dashboard = json.loads(resolved)
    titles = {widget["properties"].get("title", "") for widget in dashboard["widgets"]}

    assert "API duration by route (p95, ms)" in titles
    assert "DynamoDB operation latency (p95, ms)" in titles
    assert "DynamoDB table size (bytes; daily)" in titles
    assert "DynamoDB table items (daily)" in titles
    assert "Lambda concurrency, throttles, errors and duration" in titles
    assert "Yahoo Finance latency by operation (p95, ms)" in titles
    assert "API latency by route and view from logs" in titles
    alarm = template["Resources"]["ProductionApi5xxAlarm"]
    assert alarm["Condition"] == "IsProd"
    assert alarm["Properties"]["Namespace"] == "AWS/ApiGateway"
    assert alarm["Properties"]["MetricName"] == "5XXError"
    assert alarm["Properties"]["TreatMissingData"] == "notBreaching"
    assert "AlarmActions" not in alarm["Properties"]