import importlib.util
import json
from pathlib import Path

import pytest

from stocksnet.portfolio import normalize_portfolio, normalized_portfolio_integrity_issues


SPEC = importlib.util.spec_from_file_location("portfolio_script", Path(__file__).resolve().parents[1] / "scripts" / "portfolio.py")
portfolio_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(portfolio_script)


def _mixed_portfolio() -> dict:
    return {
        "accountSeq": "SECRET-ACCOUNT-123",
        "holdings": {
            "marketValue": {
                "amount": {"krw": "1000", "usd": "1"},
                "amountAfterCost": {"krw": "990", "usd": "0.99"},
            },
            "items": [
                {
                    "symbol": "005930",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "10",
                    "lastPrice": "100",
                    "marketValue": {"amount": "1000", "amountAfterCost": "990"},
                },
                {
                    "symbol": "AAPL",
                    "marketCountry": "US",
                    "currency": "USD",
                    "quantity": "0.5",
                    "lastPrice": "2",
                    "marketValue": {"amount": "1", "amountAfterCost": "0.99"},
                },
            ],
        },
        "prices": [
            {
                "symbol": "005930",
                "timestamp": "2026-09-01T15:30:00+09:00",
                "lastPrice": "100",
                "currency": "KRW",
            },
            {
                "symbol": "AAPL",
                "timestamp": "2026-09-01T16:00:00-04:00",
                "lastPrice": "2",
                "currency": "USD",
            },
        ],
    }


def test_normalizes_krw_and_usd_listed_securities_sleeve():
    result = normalize_portfolio(
        _mixed_portfolio(),
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    assert result["analysisMetadata"]["validation"] == {"status": "PASS", "issues": []}
    assert result["schemaVersion"] == "1.3"
    assert result["analysisMetadata"]["valuationScope"] == "listed_securities_sleeve_only"
    assert result["analysisMetadata"]["cashIncluded"] is False
    assert result["analysisMetadata"]["scopePolicy"] == {
        "basis": "operator_defined_current_mandate",
        "cash": "out_of_scope",
        "externalAssetsAndLiabilities": "out_of_scope",
        "tax": "out_of_scope",
        "transactionCosts": "out_of_scope",
    }
    assert result["analysisMetadata"]["normalizer"] == {
        "name": "stocksnet.portfolio.normalize_portfolio",
        "version": "1.3",
    }
    assert result["analysisMetadata"]["referencePriceAsOf"]["AAPL"] == "2026-09-01T16:00:00-04:00"
    assert result["analysisMetadata"]["pointInTimeCertified"] is False
    assert result["totals"]["normalizedInvestedSleeve"] == {"currency": "KRW", "amount": "2000"}
    assert [holding["investedSleeveWeight"] for holding in result["normalizedHoldings"]] == ["0.5", "0.5"]
    assert [holding["quantity"] for holding in result["normalizedHoldings"]] == ["10", "0.5"]
    assert result["normalizedHoldings"][1]["referencePrice"] == {
        "currency": "USD",
        "amount": "2",
        "asOf": "2026-09-01T16:00:00-04:00",
        "source": "toss_prices",
    }
    assert result["normalizedHoldings"][1]["sourceValue"]["sourceField"] == "amount"


def test_pre_cost_amount_is_preferred_when_transaction_costs_are_out_of_scope():
    payload = _mixed_portfolio()
    payload["holdings"]["marketValue"]["amount"] = {"krw": "1100", "usd": "1.1"}
    payload["holdings"]["items"][0]["marketValue"]["amount"] = "1100"
    payload["holdings"]["items"][0]["marketValue"]["amountAfterCost"] = "1000"
    payload["holdings"]["items"][1]["marketValue"]["amount"] = "1.1"
    payload["holdings"]["items"][1]["marketValue"]["amountAfterCost"] = "1"

    result = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    assert result["analysisMetadata"]["validation"] == {"status": "PASS", "issues": []}
    assert result["totals"]["normalizedInvestedSleeve"] == {"currency": "KRW", "amount": "2200"}
    assert [holding["sourceValue"]["sourceField"] for holding in result["normalizedHoldings"]] == [
        "amount",
        "amount",
    ]
    assert normalized_portfolio_integrity_issues(result) == []


def test_normalized_integrity_check_recomputes_totals_and_weights():
    result = normalize_portfolio(
        _mixed_portfolio(),
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    result["totals"]["normalizedInvestedSleeve"]["amount"] = "1000"

    issues = normalized_portfolio_integrity_issues(result)

    assert "NORMALIZED_TOTAL_MISMATCH" in issues
    assert any(issue.startswith("NORMALIZED_WEIGHT_MISMATCH") for issue in issues)


def test_normalized_integrity_check_revalidates_planning_fields():
    result = normalize_portfolio(
        _mixed_portfolio(),
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    result["normalizedHoldings"][1]["quantity"] = "not-a-number"
    result["normalizedHoldings"][0]["referencePrice"]["asOf"] = "2099-01-01T00:00:00+00:00"
    result["normalizedHoldings"][0]["referencePriceAsOf"] = "2099-01-01T00:00:00+00:00"

    issues = normalized_portfolio_integrity_issues(result)

    assert "NORMALIZED_QUANTITY_INVALID:1" in issues
    assert "NORMALIZED_REFERENCE_PRICE_FUTURE:0" in issues


@pytest.mark.parametrize(
    ("missing_field", "expected_code"),
    [
        ("lastPrice", "REFERENCE_PRICE_REQUIRED"),
        ("currency", "REFERENCE_PRICE_CURRENCY_REQUIRED"),
    ],
)
def test_incomplete_price_record_does_not_manufacture_reference_price_provenance(
    missing_field,
    expected_code,
):
    payload = _mixed_portfolio()
    payload["prices"][1].pop(missing_field)

    result = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    issue_codes = {
        issue["code"] for issue in result["analysisMetadata"]["validation"]["issues"]
    }
    assert result["analysisMetadata"]["validation"]["status"] == "FAIL"
    assert expected_code in issue_codes
    assert "referencePrice" not in result["normalizedHoldings"][1]


def test_missing_fx_fails_closed_without_weights_or_total():
    result = normalize_portfolio(
        _mixed_portfolio(),
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    assert result["analysisMetadata"]["validation"]["status"] == "FAIL"
    assert {issue["code"] for issue in result["analysisMetadata"]["validation"]["issues"]} >= {
        "FX_RATE_REQUIRED",
        "FX_AS_OF_REQUIRED",
    }
    assert result["totals"]["normalizedInvestedSleeve"]["amount"] is None
    assert all(holding["investedSleeveWeight"] is None for holding in result["normalizedHoldings"])


def test_reported_total_mismatch_fails_closed():
    payload = _mixed_portfolio()
    payload["holdings"]["marketValue"]["amount"]["usd"] = "2"

    result = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    assert result["analysisMetadata"]["validation"]["status"] == "FAIL"
    mismatch = next(
        issue for issue in result["analysisMetadata"]["validation"]["issues"]
        if issue["code"] == "CURRENCY_TOTAL_MISMATCH" and issue.get("reported") == "2"
    )
    assert mismatch["calculated"] == "1"
    assert result["totals"]["normalizedInvestedSleeve"]["amount"] is None


def test_after_cost_only_values_fail_when_transaction_costs_are_out_of_scope():
    payload = _mixed_portfolio()
    payload["holdings"]["marketValue"].pop("amount")
    for holding in payload["holdings"]["items"]:
        holding["marketValue"].pop("amount")

    result = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    codes = {issue["code"] for issue in result["analysisMetadata"]["validation"]["issues"]}
    assert result["analysisMetadata"]["validation"]["status"] == "FAIL"
    assert "HOLDING_VALUE_MISSING_OR_INVALID" in codes
    assert "REPORTED_TOTALS_MISSING" in codes
    assert result["totals"]["normalizedInvestedSleeve"]["amount"] is None


def test_output_does_not_copy_account_identifiers():
    result = normalize_portfolio(
        _mixed_portfolio(),
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    rendered = json.dumps(result)

    assert "accountSeq" not in rendered
    assert "SECRET-ACCOUNT-123" not in rendered


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (lambda payload: payload["holdings"]["items"][1].update(currency="EUR"), "UNSUPPORTED_CURRENCY"),
        (lambda payload: payload["holdings"]["items"][1].update(currency="KRW"), "MARKET_CURRENCY_MISMATCH"),
        (lambda payload: payload["holdings"]["items"][1].update(symbol="AAPL.US"), "HOLDING_SYMBOL_ALREADY_SUFFIXED"),
        (lambda payload: payload["holdings"]["items"][1].update(quantity="not-a-number"), "HOLDING_QUANTITY_INVALID"),
        (lambda payload: payload["holdings"]["items"][1].update(marketValue={}), "HOLDING_VALUE_MISSING_OR_INVALID"),
        (lambda payload: payload["holdings"]["items"][1]["marketValue"].update(amount="-1"), "NEGATIVE_HOLDING_VALUE"),
        (
            lambda payload: payload["holdings"]["items"][1].update(
                symbol="005930", marketCountry="KR", currency="KRW"
            ),
            "DUPLICATE_HOLDING_INSTRUMENT",
        ),
    ],
)
def test_invalid_holding_values_fail_closed(mutate, expected_code):
    payload = _mixed_portfolio()
    mutate(payload)

    result = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    assert result["analysisMetadata"]["validation"]["status"] == "FAIL"
    assert expected_code in {issue["code"] for issue in result["analysisMetadata"]["validation"]["issues"]}
    assert all(holding["investedSleeveWeight"] is None for holding in result["normalizedHoldings"])


def test_cli_prints_json_to_stdout(tmp_path, capsys):
    source = tmp_path / "portfolio.json"
    source.write_text(json.dumps(_mixed_portfolio()), encoding="utf-8")

    portfolio_script.main([
        "normalize",
        "--portfolio-json",
        str(source),
        "--usdkrw",
        "1000",
        "--fx-as-of",
        "2026-09-01T20:00:00+00:00",
        "--fx-source",
        "test-fixture",
        "--portfolio-as-of",
        "2026-09-01T20:01:00+00:00",
        "--retrieved-at",
        "2026-09-01T20:02:00+00:00",
        "--decision-as-of",
        "2026-09-01T20:05:00+00:00",
    ])

    result = json.loads(capsys.readouterr().out)
    assert result["analysisMetadata"]["validation"]["status"] == "PASS"


def test_future_or_missing_observation_times_fail_closed():
    payload = _mixed_portfolio()
    payload["prices"][1].pop("timestamp")

    result = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2099-01-01T00:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    codes = {issue["code"] for issue in result["analysisMetadata"]["validation"]["issues"]}
    assert {"PRICE_AS_OF_REQUIRED", "FUTURE_FX_RATE"} <= codes
    assert result["totals"]["normalizedInvestedSleeve"]["amount"] is None


def test_missing_retrieval_time_and_asynchronous_future_observations_fail_closed():
    missing_retrieval = normalize_portfolio(
        _mixed_portfolio(),
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    assert "RETRIEVED_AT_REQUIRED" in {
        issue["code"] for issue in missing_retrieval["analysisMetadata"]["validation"]["issues"]
    }

    payload = _mixed_portfolio()
    payload["prices"][1]["timestamp"] = "2026-09-01T20:04:00+00:00"
    asynchronous = normalize_portfolio(
        payload,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:04:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:04:30+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    codes = {issue["code"] for issue in asynchronous["analysisMetadata"]["validation"]["issues"]}
    assert {
        "FX_PORTFOLIO_SKEW_EXCEEDED",
        "REFERENCE_PRICE_AFTER_PORTFOLIO_SKEW",
    } <= codes
    assert asynchronous["totals"]["normalizedInvestedSleeve"]["amount"] is None


def test_stale_portfolio_cannot_be_reused_for_a_distant_decision():
    result = normalize_portfolio(
        _mixed_portfolio(),
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2099-09-01T20:05:00+00:00",
    )

    codes = {issue["code"] for issue in result["analysisMetadata"]["validation"]["issues"]}
    assert {
        "PORTFOLIO_DECISION_LAG_EXCEEDED",
        "PORTFOLIO_SNAPSHOT_DECISION_LAG_EXCEEDED",
    } <= codes
    assert result["totals"]["normalizedInvestedSleeve"]["amount"] is None
    assert all(holding["investedSleeveWeight"] is None for holding in result["normalizedHoldings"])


def test_cli_output_file_is_owner_only(tmp_path):
    source = tmp_path / "portfolio.json"
    output = tmp_path / "normalized.json"
    source.write_text(json.dumps(_mixed_portfolio()), encoding="utf-8")

    portfolio_script.main([
        "normalize",
        "--portfolio-json",
        str(source),
        "--usdkrw",
        "1000",
        "--fx-as-of",
        "2026-09-01T20:00:00+00:00",
        "--fx-source",
        "test-fixture",
        "--portfolio-as-of",
        "2026-09-01T20:01:00+00:00",
        "--retrieved-at",
        "2026-09-01T20:02:00+00:00",
        "--decision-as-of",
        "2026-09-01T20:05:00+00:00",
        "--output",
        str(output),
    ])

    assert output.stat().st_mode & 0o777 == 0o600
