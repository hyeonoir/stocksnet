import importlib.util
import json
from pathlib import Path

import pytest

from stocksnet.portfolio import normalize_portfolio
from stocksnet.rebalancing import build_rebalancing_scenario


SPEC = importlib.util.spec_from_file_location(
    "rebalance_script", Path(__file__).resolve().parents[1] / "scripts" / "rebalance.py"
)
rebalance_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rebalance_script)


PORTFOLIO_AS_OF = "2026-09-01T20:01:00+00:00"
RETRIEVED_AT = "2026-09-01T20:02:00+00:00"
NORMALIZED_DECISION_AS_OF = "2026-09-01T20:05:00+00:00"
POLICY_DECISION_AS_OF = "2026-09-01T20:06:00+00:00"
PRICE_AS_OF = "2026-09-01T20:00:00+00:00"


def _normalized_krw_portfolio() -> dict:
    raw = {
        "holdings": {
            "marketValue": {"amount": {"krw": "1000"}},
            "items": [
                {
                    "symbol": "000001",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "6",
                    "lastPrice": "100",
                    "marketValue": {"amount": "600"},
                },
                {
                    "symbol": "000002",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "4",
                    "lastPrice": "100",
                    "marketValue": {"amount": "400"},
                },
            ],
        },
        "prices": [
            {"symbol": "000001", "lastPrice": "100", "currency": "KRW", "timestamp": PRICE_AS_OF},
            {"symbol": "000002", "lastPrice": "100", "currency": "KRW", "timestamp": PRICE_AS_OF},
        ],
    }
    return normalize_portfolio(
        raw,
        portfolio_as_of=PORTFOLIO_AS_OF,
        retrieved_at=RETRIEVED_AT,
        decision_as_of=NORMALIZED_DECISION_AS_OF,
    )


def _normalized_mixed_portfolio() -> dict:
    raw = {
        "holdings": {
            "marketValue": {"amount": {"krw": "600", "usd": "4"}},
            "items": [
                {
                    "symbol": "000001",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "6",
                    "lastPrice": "100",
                    "marketValue": {"amount": "600"},
                },
                {
                    "symbol": "AAPL",
                    "marketCountry": "US",
                    "currency": "USD",
                    "quantity": "4",
                    "lastPrice": "1",
                    "marketValue": {"amount": "4"},
                },
            ],
        },
        "prices": [
            {"symbol": "000001", "lastPrice": "100", "currency": "KRW", "timestamp": PRICE_AS_OF},
            {"symbol": "AAPL", "lastPrice": "1", "currency": "USD", "timestamp": PRICE_AS_OF},
        ],
    }
    return normalize_portfolio(
        raw,
        usdkrw="100",
        fx_as_of=PRICE_AS_OF,
        fx_source="test-fixture",
        portfolio_as_of=PORTFOLIO_AS_OF,
        retrieved_at=RETRIEVED_AT,
        decision_as_of=NORMALIZED_DECISION_AS_OF,
    )


def _identity(ticker: str, **overrides) -> dict:
    record = {
        "canonicalTicker": ticker,
        "nativeSymbol": ticker.rsplit(".", 1)[0],
        "marketCountry": "US" if ticker.endswith(".US") else "KR",
        "exchange": "NASDAQ" if ticker.endswith(".US") else "KOSPI",
        "securityType": "common_stock",
        "sourceKind": "exchange_reference",
        "provider": "test-exchange-reference",
        "evidenceReference": f"fixture:{ticker}",
        "observedAt": PRICE_AS_OF,
        "retrievedAt": RETRIEVED_AT,
    }
    record.update(overrides)
    return record


def _policy(
    *targets: dict,
    source: str = "user_approved",
    constraints: dict | None = None,
) -> dict:
    policy_constraints = {
        "maxResidualWeight": "0.1",
        "maxTargetDeviationWeight": "0.1",
    }
    if constraints is not None:
        policy_constraints.update(constraints)
    return {
        "schemaVersion": "1.0",
        "source": source,
        "decisionAsOf": POLICY_DECISION_AS_OF,
        "baseCurrency": "KRW",
        "selfFinancing": True,
        "targets": list(targets),
        "constraints": policy_constraints,
    }


def _identities(*records: dict) -> dict:
    return {"schemaVersion": "1.0", "instrumentIdentities": list(records)}


def _new_krw_price(ticker: str = "000003.KO", *, currency: str = "KRW") -> dict:
    return {
        "prices": [
            {
                "ticker": ticker,
                "amount": "100",
                "currency": currency,
                "asOf": PRICE_AS_OF,
                "source": "test-fixture",
            }
        ]
    }


def _allocation(result: dict, ticker: str) -> dict:
    return next(row for row in result["allocations"] if row["ticker"] == ticker)


def test_builds_self_financing_quantity_step_scenario_without_order_authority():
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5", "minWeight": "0.45", "maxWeight": "0.55"},
            {"ticker": "000002.KO", "targetWeight": "0.5", "minWeight": "0.45", "maxWeight": "0.55"},
        ),
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert result["execution_authorized"] is False
    assert result["orders_submitted"] is False
    assert result["requires_human_approval"] is True
    assert result["non_executable"] is True
    assert result["policy_constraints"] == {
        "single_position_max_weight": None,
        "max_residual_weight": "0.1",
        "max_target_deviation_weight": "0.1",
        "max_reference_price_age_seconds": 345600,
        "provenance": {
            "single_position_max_weight": "not_set",
            "max_residual_weight": "policy_input",
            "max_target_deviation_weight": "policy_input",
            "max_reference_price_age_seconds": "engine_default",
        },
    }
    assert result["engine_safety_limits"]["max_fx_age_seconds"] == 900
    assert result["engine_safety_limits"]["max_instrument_identity_age_seconds"] == 2592000
    assert _allocation(result, "000001.KO")["quantity_delta"] == "-1"
    assert _allocation(result, "000002.KO")["quantity_delta"] == "1"
    assert result["summary"]["gross_sell_value"] == {"currency": "KRW", "amount": "100"}
    assert result["summary"]["gross_buy_value"] == {"currency": "KRW", "amount": "100"}
    assert result["summary"]["unallocated_proceeds"] == {"currency": "KRW", "amount": "0"}
    assert result["summary"]["residual_weight_limit"] == "0.1"
    assert result["summary"]["target_deviation_weight_limit"] == "0.1"


def test_mixed_currency_scenario_uses_validated_fx_and_common_currency():
    result = build_rebalancing_scenario(
        _normalized_mixed_portfolio(),
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "AAPL.US", "targetWeight": "0.5"},
        ),
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert _allocation(result, "000001.KO")["quantity_delta"] == "-1"
    assert _allocation(result, "AAPL.US")["quantity_delta"] == "1"
    assert _allocation(result, "AAPL.US")["reference_price_in_base_currency"] == {
        "currency": "KRW",
        "amount": "100",
    }
    snapshot = result["planning_snapshot"]
    assert result["decision_as_of"] == snapshot["decision_as_of"] == POLICY_DECISION_AS_OF
    assert snapshot["portfolio_as_of"] == PORTFOLIO_AS_OF
    assert snapshot["retrieved_at"] == RETRIEVED_AT
    assert snapshot["base_currency"] == "KRW"
    assert snapshot["structural_validation_status"] == "PASS"
    assert snapshot["point_in_time_certified"] is False
    assert snapshot["fx"] == {
        "required": True,
        "status": "VALIDATED_FOR_SCENARIO",
        "pair": "USD/KRW",
        "rate": "100",
        "as_of": PRICE_AS_OF,
        "source": "test-fixture",
    }
    assert {row["ticker"] for row in snapshot["reference_prices"]} == {"000001.KO", "AAPL.US"}


def test_agent_assumption_is_clearly_labeled_and_still_non_executable():
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
            source="agent_assumption",
        ),
    )

    assert result["policy_source"] == "agent_assumption"
    assert result["policy_approval_status"] == "ASSUMPTION_NOT_APPROVED"
    assert result["execution_authorized"] is False
    assert result["requires_human_approval"] is True


def test_new_ticker_requires_and_accepts_typed_reference_price():
    portfolio = _normalized_krw_portfolio()
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )
    identities = _identities(_identity("000003.KO"))

    blocked = build_rebalancing_scenario(portfolio, policy, instrument_identities=identities)
    assert blocked["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert blocked["policy_constraints"] == {
        "single_position_max_weight": None,
        "max_residual_weight": "0.1",
        "max_target_deviation_weight": "0.1",
        "max_reference_price_age_seconds": 345600,
        "provenance": {
            "single_position_max_weight": "not_set",
            "max_residual_weight": "policy_input",
            "max_target_deviation_weight": "policy_input",
            "max_reference_price_age_seconds": "engine_default",
        },
    }
    assert "REFERENCE_PRICE_REQUIRED" in {issue["code"] for issue in blocked["validation"]["issues"]}
    assert _allocation(blocked, "000003.KO")["quantity_delta"] is None
    assert blocked["decision_as_of"] == blocked["planning_snapshot"]["decision_as_of"]
    assert blocked["planning_snapshot"]["structural_validation_status"] == "FAIL"
    assert blocked["planning_snapshot"]["point_in_time_certified"] is False
    missing_price_snapshot = next(
        row for row in blocked["planning_snapshot"]["reference_prices"] if row["ticker"] == "000003.KO"
    )
    assert missing_price_snapshot["status"] == "OBSERVED_NOT_CLEARED"
    assert missing_price_snapshot["amount"] is None

    result = build_rebalancing_scenario(
        portfolio,
        policy,
        {
            "prices": [
                {
                    "ticker": "000003.KO",
                    "amount": "100",
                    "currency": "KRW",
                    "asOf": PRICE_AS_OF,
                    "source": "test-fixture",
                }
            ]
        },
        identities,
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert result["reference_prices_supplied"] is True
    assert _allocation(result, "000002.KO")["quantity_delta"] == "-4"
    assert _allocation(result, "000001.KO")["quantity_delta"] == "-1"
    assert _allocation(result, "000003.KO")["quantity_delta"] == "5"


def test_matching_allocation_is_genuine_no_action_with_computed_zero_deltas():
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.6"},
            {"ticker": "000002.KO", "targetWeight": "0.4"},
        ),
    )

    assert result["status"] == "NO_ACTION"
    assert result["recommendation_generated"] is True
    assert [row["quantity_delta"] for row in result["allocations"]] == ["0", "0"]


def test_missing_target_quantity_or_price_blocks_without_false_zero_delta():
    portfolio = _normalized_krw_portfolio()
    missing_target = build_rebalancing_scenario(
        portfolio,
        _policy({"ticker": "000001.KO", "targetWeight": "1"}),
    )
    assert missing_target["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "CURRENT_HOLDING_TARGET_REQUIRED" in {
        issue["code"] for issue in missing_target["validation"]["issues"]
    }
    assert all(row["quantity_delta"] is None for row in missing_target["allocations"])

    portfolio = _normalized_krw_portfolio()
    portfolio["normalizedHoldings"][0]["quantity"] = None
    missing_quantity = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )
    assert "HOLDING_QUANTITY_REQUIRED" in {
        issue["code"] for issue in missing_quantity["validation"]["issues"]
    }
    assert all(row["quantity_delta"] is None for row in missing_quantity["allocations"])
    missing_quantity_row = _allocation(missing_quantity, "000001.KO")
    assert missing_quantity_row["current_quantity"] is None
    assert missing_quantity_row["current_value"]["amount"] is None

    portfolio = _normalized_krw_portfolio()
    portfolio["normalizedHoldings"][0]["normalizedValue"]["amount"] = None
    missing_value = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )
    missing_value_row = _allocation(missing_value, "000001.KO")
    assert missing_value["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert missing_value_row["observed_normalized_value"]["amount"] is None
    assert missing_value_row["current_value"]["amount"] is None
    assert missing_value_row["quantity_delta"] is None

    portfolio = _normalized_krw_portfolio()
    portfolio["normalizedHoldings"][0].pop("referencePrice")
    missing_price = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )
    assert "REFERENCE_PRICE_REQUIRED" in {issue["code"] for issue in missing_price["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in missing_price["allocations"])


def test_stale_or_future_prices_and_invalid_fx_fail_closed():
    portfolio = _normalized_krw_portfolio()
    portfolio["normalizedHoldings"][0]["referencePrice"]["asOf"] = "2026-08-01T00:00:00+00:00"
    portfolio["normalizedHoldings"][0]["referencePriceAsOf"] = "2026-08-01T00:00:00+00:00"
    stale = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )
    assert stale["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "STALE_REFERENCE_PRICE" in {issue["code"] for issue in stale["validation"]["issues"]}

    mixed = _normalized_mixed_portfolio()
    mixed["analysisMetadata"]["fx"]["rate"] = "0"
    invalid_fx = build_rebalancing_scenario(
        mixed,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "AAPL.US", "targetWeight": "0.5"},
        ),
    )
    assert invalid_fx["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "FX_METADATA_INVALID" in {issue["code"] for issue in invalid_fx["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in invalid_fx["allocations"])


def test_price_age_is_measured_at_policy_decision_not_only_portfolio_snapshot():
    portfolio = _normalized_krw_portfolio()
    almost_four_days_before_snapshot = "2026-08-28T20:01:01+00:00"
    portfolio["normalizedHoldings"][0]["referencePrice"]["asOf"] = almost_four_days_before_snapshot
    portfolio["normalizedHoldings"][0]["referencePriceAsOf"] = almost_four_days_before_snapshot

    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "STALE_REFERENCE_PRICE" in {issue["code"] for issue in result["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in result["allocations"])


def test_reference_price_snapshot_skew_is_separate_from_decision_age():
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        {
            "prices": [
                {
                    "ticker": "000003.KO",
                    "amount": "100",
                    "currency": "KRW",
                    "asOf": "2026-09-01T20:04:00+00:00",
                    "source": "test-fixture",
                }
            ]
        },
        _identities(_identity("000003.KO")),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "REFERENCE_PRICE_AFTER_PORTFOLIO_SKEW" in {
        issue["code"] for issue in result["validation"]["issues"]
    }

    older_price = _new_krw_price()
    older_price["prices"][0]["asOf"] = "2026-09-01T19:58:00+00:00"
    older = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        older_price,
        _identities(_identity("000003.KO")),
    )
    assert "REFERENCE_PRICE_BEFORE_PORTFOLIO_SKEW" in {
        issue["code"] for issue in older["validation"]["issues"]
    }


def test_fx_freshness_is_measured_at_policy_decision():
    portfolio = _normalized_mixed_portfolio()
    fx_as_of = "2026-09-01T19:59:01+00:00"
    portfolio["analysisMetadata"]["fx"]["asOf"] = fx_as_of
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "AAPL.US", "targetWeight": "0.5"},
    )
    policy["decisionAsOf"] = "2026-09-01T20:16:00+00:00"

    result = build_rebalancing_scenario(portfolio, policy)

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "STALE_FX_RATE" in {issue["code"] for issue in result["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in result["allocations"])


def test_planning_nav_and_weights_use_quantity_times_current_reference_price():
    portfolio = _normalized_krw_portfolio()
    portfolio["normalizedHoldings"][0]["referencePrice"]["amount"] = "101"

    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )

    first = _allocation(result, "000001.KO")
    assert result["status"] == "ADVISORY_SCENARIO"
    assert result["scope"]["planning_value_basis"] == "quantity_times_base_currency_reference_price"
    assert result["summary"]["observed_normalized_sleeve_value"]["amount"] == "1000"
    assert result["summary"]["current_sleeve_value"]["amount"] == "1006"
    assert first["observed_normalized_value"]["amount"] == "600"
    assert first["current_value"]["amount"] == "606"
    assert first["projected_value"]["amount"] == "505"
    assert result["summary"]["gross_sell_value"]["amount"] == "101"
    assert result["summary"]["gross_buy_value"]["amount"] == "100"
    assert result["summary"]["unallocated_proceeds"]["amount"] == "1"
    assert "REFERENCE_PRICE_VALUE_DRIFT_WITHIN_TOLERANCE" in {
        warning["code"] for warning in result["validation"]["warnings"]
    }


def test_zero_quantity_has_zero_planning_and_projected_value():
    portfolio = _normalized_krw_portfolio()
    second = portfolio["normalizedHoldings"][1]
    second["quantity"] = "0"
    second["sourceValue"]["amount"] = "0"
    second["normalizedValue"]["amount"] = "0"
    second["investedSleeveWeight"] = "0"
    first = portfolio["normalizedHoldings"][0]
    first["investedSleeveWeight"] = "1"
    portfolio["totals"]["reportedByCurrency"][0]["amount"] = "600"
    portfolio["totals"]["calculatedByCurrency"][0]["amount"] = "600"
    portfolio["totals"]["normalizedInvestedSleeve"]["amount"] = "600"

    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "1"},
            {"ticker": "000002.KO", "targetWeight": "0"},
        ),
    )

    zero_holding = _allocation(result, "000002.KO")
    assert result["status"] == "NO_ACTION"
    assert zero_holding["current_value"]["amount"] == "0"
    assert zero_holding["projected_value"]["amount"] == "0"
    assert zero_holding["quantity_delta"] == "0"


def test_embedded_price_cannot_override_normalized_ticker_identity():
    portfolio = _normalized_krw_portfolio()
    portfolio["normalizedHoldings"][0]["referencePrice"]["ticker"] = "AAPL.US"

    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "EMBEDDED_REFERENCE_PRICE_TICKER_MISMATCH" in {
        issue["code"] for issue in result["validation"]["issues"]
    }
    assert all(row["quantity_delta"] is None for row in result["allocations"])


def test_target_sum_caps_bands_and_residual_are_validated():
    portfolio = _normalized_krw_portfolio()
    bad_sum = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.4"},
            {"ticker": "000002.KO", "targetWeight": "0.4"},
        ),
    )
    assert "TARGET_WEIGHT_SUM_INVALID" in {issue["code"] for issue in bad_sum["validation"]["issues"]}

    bad_cap = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.7"},
            {"ticker": "000002.KO", "targetWeight": "0.3"},
            constraints={"singlePositionMaxWeight": "0.6"},
        ),
    )
    assert "TARGET_EXCEEDS_SINGLE_POSITION_CAP" in {
        issue["code"] for issue in bad_cap["validation"]["issues"]
    }
    assert bad_cap["policy_constraints"] is None

    disclosed_cap = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
            constraints={
                "singlePositionMaxWeight": "0.7",
                "maxResidualWeight": "0.02",
                "maxReferencePriceAgeSeconds": "3600",
            },
        ),
    )
    assert disclosed_cap["policy_constraints"] == {
        "single_position_max_weight": "0.7",
        "max_residual_weight": "0.02",
        "max_target_deviation_weight": "0.1",
        "max_reference_price_age_seconds": 3600,
        "provenance": {
            "single_position_max_weight": "policy_input",
            "max_residual_weight": "policy_input",
            "max_target_deviation_weight": "policy_input",
            "max_reference_price_age_seconds": "policy_input",
        },
    }

    impossible_band = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.55", "minWeight": "0.54", "maxWeight": "0.56"},
            {"ticker": "000002.KO", "targetWeight": "0.45", "minWeight": "0.44", "maxWeight": "0.46"},
        ),
    )
    assert impossible_band["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert {
        issue["code"] for issue in impossible_band["validation"]["issues"]
    } & {"PROJECTED_WEIGHT_BELOW_BAND", "PROJECTED_WEIGHT_ABOVE_BAND"}
    assert all(row["quantity_delta"] is None for row in impossible_band["allocations"])


def test_excess_rounding_residual_blocks_all_adjustment_quantities():
    raw = {
        "holdings": {
            "marketValue": {"amount": {"krw": "1000"}},
            "items": [
                {
                    "symbol": "000001",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "6",
                    "lastPrice": "100",
                    "marketValue": {"amount": "600"},
                },
                {
                    "symbol": "000002",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "1.333333",
                    "lastPrice": "300",
                    "marketValue": {"amount": "400"},
                },
            ],
        },
        "prices": [
            {"symbol": "000001", "lastPrice": "100", "currency": "KRW", "timestamp": PRICE_AS_OF},
            {"symbol": "000002", "lastPrice": "300", "currency": "KRW", "timestamp": PRICE_AS_OF},
        ],
    }
    portfolio = normalize_portfolio(
        raw,
        portfolio_as_of=PORTFOLIO_AS_OF,
        retrieved_at=RETRIEVED_AT,
        decision_as_of=NORMALIZED_DECISION_AS_OF,
    )
    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
            constraints={"maxResidualWeight": "0.05"},
        ),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "ROUNDING_RESIDUAL_LIMIT_EXCEEDED" in {
        issue["code"] for issue in result["validation"]["issues"]
    }
    assert all(row["quantity_delta"] is None for row in result["allocations"])


def test_fractional_zero_target_uses_exact_exit_instead_of_false_hold():
    portfolio = _normalized_krw_portfolio()
    holding = portfolio["normalizedHoldings"][1]
    holding["quantity"] = "0.5"
    holding["sourceValue"]["amount"] = "50"
    holding["normalizedValue"]["amount"] = "50"
    portfolio["normalizedHoldings"][0]["sourceValue"]["amount"] = "600"
    portfolio["normalizedHoldings"][0]["normalizedValue"]["amount"] = "600"
    portfolio["totals"]["reportedByCurrency"][0]["amount"] = "650"
    portfolio["totals"]["calculatedByCurrency"][0]["amount"] = "650"
    portfolio["totals"]["normalizedInvestedSleeve"]["amount"] = "650"
    portfolio["normalizedHoldings"][0]["investedSleeveWeight"] = "0.923076923077"
    portfolio["normalizedHoldings"][1]["investedSleeveWeight"] = "0.076923076923"

    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "1"},
            {"ticker": "000002.KO", "targetWeight": "0"},
        ),
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert _allocation(result, "000002.KO")["quantity_delta"] == "-0.5"
    assert _allocation(result, "000002.KO")["proposed_quantity"] == "0"
    assert result["execution_authorized"] is False


def test_fractional_quantity_steps_support_small_portfolio_rebalancing():
    raw = {
        "holdings": {
            "marketValue": {"amount": {"usd": "100"}},
            "items": [
                {
                    "symbol": "AAPL",
                    "marketCountry": "US",
                    "currency": "USD",
                    "quantity": "0.6",
                    "lastPrice": "100",
                    "marketValue": {"amount": "60"},
                },
                {
                    "symbol": "MSFT",
                    "marketCountry": "US",
                    "currency": "USD",
                    "quantity": "0.4",
                    "lastPrice": "100",
                    "marketValue": {"amount": "40"},
                },
            ],
        },
        "prices": [
            {"symbol": "AAPL", "lastPrice": "100", "currency": "USD", "timestamp": PRICE_AS_OF},
            {"symbol": "MSFT", "lastPrice": "100", "currency": "USD", "timestamp": PRICE_AS_OF},
        ],
    }
    portfolio = normalize_portfolio(
        raw,
        usdkrw="100",
        fx_as_of=PRICE_AS_OF,
        fx_source="test-fixture",
        portfolio_as_of=PORTFOLIO_AS_OF,
        retrieved_at=RETRIEVED_AT,
        decision_as_of=NORMALIZED_DECISION_AS_OF,
    )
    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "AAPL.US", "targetWeight": "0.5", "quantityStep": "0.1"},
            {"ticker": "MSFT.US", "targetWeight": "0.5", "quantityStep": "0.1"},
        ),
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert _allocation(result, "AAPL.US")["quantity_step"] == "0.1"
    assert _allocation(result, "AAPL.US")["quantity_delta"] == "-0.1"
    assert _allocation(result, "MSFT.US")["quantity_delta"] == "0.1"


@pytest.mark.parametrize(
    ("quantity_step", "expected_code"),
    [
        (0.1, "TARGET_QUANTITY_STEP_TYPE_INVALID"),
        (True, "TARGET_QUANTITY_STEP_TYPE_INVALID"),
        ("1e-999999", "TARGET_QUANTITY_STEP_EXPONENT_EXCEEDED"),
        ("0.1234567890123456789", "TARGET_QUANTITY_STEP_PRECISION_EXCEEDED"),
        ("0.0000001", "TARGET_QUANTITY_STEP_SCALE_EXCEEDED"),
        ("1e7", "TARGET_QUANTITY_STEP_EXPONENT_EXCEEDED"),
        ("0.1_0", "TARGET_QUANTITY_STEP_FORMAT_INVALID"),
        ("1" * 65, "TARGET_QUANTITY_STEP_TEXT_LENGTH_INVALID"),
    ],
)
def test_quantity_step_rejects_unsafe_or_non_string_values(quantity_step, expected_code):
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5", "quantityStep": quantity_step},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert expected_code in {issue["code"] for issue in result["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in result["allocations"])


def test_minimum_supported_decimal_quantity_step_and_safety_limits_are_disclosed():
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5", "quantityStep": "0.000001"},
            {"ticker": "000002.KO", "targetWeight": "0.5", "quantityStep": "0.000001"},
        ),
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert _allocation(result, "000001.KO")["quantity_step"] == "0.000001"
    limits = result["engine_safety_limits"]
    assert limits["quantity_step_decimal_string_required"] is True
    assert limits["quantity_step_max_text_length"] == 64
    assert limits["quantity_step_scientific_notation_allowed"] is True
    assert limits["quantity_step_max_precision_digits"] == 18
    assert limits["quantity_step_min_exponent"] == -6
    assert limits["quantity_step_max_exponent"] == 6
    assert limits["quantity_step_max_scale"] == 6
    assert limits["quantity_step_min"] == "0.000001"
    assert limits["quantity_step_max"] == "1000000"


def test_large_post_rounding_target_deviation_never_becomes_false_no_action():
    raw = {
        "holdings": {
            "marketValue": {"amount": {"krw": "1001"}},
            "items": [
                {
                    "symbol": "000001",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "1",
                    "lastPrice": "1000",
                    "marketValue": {"amount": "1000"},
                },
                {
                    "symbol": "000002",
                    "marketCountry": "KR",
                    "currency": "KRW",
                    "quantity": "1",
                    "lastPrice": "1",
                    "marketValue": {"amount": "1"},
                },
            ],
        },
        "prices": [
            {"symbol": "000001", "lastPrice": "1000", "currency": "KRW", "timestamp": PRICE_AS_OF},
            {"symbol": "000002", "lastPrice": "1", "currency": "KRW", "timestamp": PRICE_AS_OF},
        ],
    }
    portfolio = normalize_portfolio(
        raw,
        portfolio_as_of=PORTFOLIO_AS_OF,
        retrieved_at=RETRIEVED_AT,
        decision_as_of=NORMALIZED_DECISION_AS_OF,
    )

    result = build_rebalancing_scenario(
        portfolio,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "000002.KO", "targetWeight": "0.5"},
        ),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert result["recommendation_generated"] is False
    assert "TARGET_DEVIATION_LIMIT_EXCEEDED" in {
        issue["code"] for issue in result["validation"]["issues"]
    }
    assert all(row["quantity_delta"] is None for row in result["allocations"])
    assert all(row["action"] == "NOT_PROPOSED" for row in result["allocations"])


@pytest.mark.parametrize(
    ("value", "expected_code"),
    [
        (None, "MAX_RESIDUAL_WEIGHT_REQUIRED"),
        (0.1, "MAX_RESIDUAL_WEIGHT_TYPE_INVALID"),
        (True, "MAX_RESIDUAL_WEIGHT_TYPE_INVALID"),
        ("-0.000001", "MAX_RESIDUAL_WEIGHT_INVALID"),
        ("1", "MAX_RESIDUAL_WEIGHT_INVALID"),
        ("NaN", "MAX_RESIDUAL_WEIGHT_INVALID"),
        ("Infinity", "MAX_RESIDUAL_WEIGHT_INVALID"),
    ],
)
def test_max_residual_weight_must_be_a_bounded_finite_decimal_string(value, expected_code):
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0.5"},
    )
    if value is None:
        policy["constraints"].pop("maxResidualWeight")
    else:
        policy["constraints"]["maxResidualWeight"] = value

    result = build_rebalancing_scenario(_normalized_krw_portfolio(), policy)

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert expected_code in {issue["code"] for issue in result["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in result["allocations"])


@pytest.mark.parametrize("value", ["0", "0.999999"])
def test_max_residual_weight_valid_boundaries_are_disclosed_exactly(value):
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0.5"},
        constraints={"maxResidualWeight": value},
    )

    result = build_rebalancing_scenario(_normalized_krw_portfolio(), policy)

    assert result["status"] == "ADVISORY_SCENARIO"
    assert result["policy_constraints"]["max_residual_weight"] == value
    assert result["policy_constraints"]["provenance"]["max_residual_weight"] == "policy_input"
    assert result["summary"]["residual_weight_limit"] == value


@pytest.mark.parametrize("self_financing", [None, False, 1, "true"])
def test_self_financing_requires_explicit_json_boolean_true(self_financing):
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0.5"},
    )
    if self_financing is None:
        policy.pop("selfFinancing")
    else:
        policy["selfFinancing"] = self_financing

    result = build_rebalancing_scenario(_normalized_krw_portfolio(), policy)

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "SELF_FINANCING_REQUIRED" in {issue["code"] for issue in result["validation"]["issues"]}


def test_proposed_addition_requires_identity_observation_separate_from_policy():
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )

    missing = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(),
    )
    assert "PROPOSED_ADDITION_IDENTITY_REQUIRED" in {
        issue["code"] for issue in missing["validation"]["issues"]
    }
    assert all(row["quantity_delta"] is None for row in missing["allocations"])

    policy["instrumentIdentities"] = [_identity("000003.KO")]
    embedded = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(),
    )
    assert "POLICY_IDENTITY_EVIDENCE_MUST_BE_SEPARATE" in {
        issue["code"] for issue in embedded["validation"]["issues"]
    }


def test_valid_identity_observation_is_structural_evidence_not_verification():
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(),
        _identities(_identity("000003.KO")),
    )

    assert result["status"] == "ADVISORY_SCENARIO"
    assert result["instrument_identities_supplied"] is True
    assert result["provenance"]["assurance"] == "structural_consistency_only_not_provider_authenticated"
    assert result["provenance"]["policy_approval_scope_excludes_identity_evidence"] is True
    identity = next(
        row for row in result["provenance"]["instrument_identities"] if row["canonical_ticker"] == "000003.KO"
    )
    assert identity["structural_status"] == "PASS"
    assert identity["evidence_basis"] == "caller_supplied_upstream_identity_observation"
    assert identity["source_kind"] == "exchange_reference"
    assert identity["provider"] == "test-exchange-reference"
    assert identity["observed_at"] == PRICE_AS_OF
    assert "verified" not in json.dumps(identity).lower()


def test_synthetic_ticker_with_arbitrary_source_label_cannot_pass_identity_gate():
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "999999.KO", "targetWeight": "0.5"},
    )
    caller_claim = {
        "canonicalTicker": "999999.KO",
        "nativeSymbol": "999999",
        "marketCountry": "KR",
        "exchange": "KOSPI",
        "securityType": "common_stock",
        "source": "anything",
        "observedAt": PRICE_AS_OF,
        "retrievedAt": RETRIEVED_AT,
    }

    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price("999999.KO"),
        _identities(caller_claim),
    )

    codes = {issue["code"] for issue in result["validation"]["issues"]}
    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "INSTRUMENT_IDENTITY_SOURCE_KIND_INVALID" in codes
    assert "INSTRUMENT_IDENTITY_PROVIDER_REQUIRED" in codes
    assert "INSTRUMENT_IDENTITY_EVIDENCE_REFERENCE_REQUIRED" in codes
    assert all(row["quantity_delta"] is None for row in result["allocations"])


@pytest.mark.parametrize(
    ("overrides", "expected_code"),
    [
        ({"nativeSymbol": "NOT-THE-SYMBOL"}, "INSTRUMENT_IDENTITY_NATIVE_SYMBOL_MISMATCH"),
        ({"marketCountry": "US"}, "INSTRUMENT_IDENTITY_MARKET_MISMATCH"),
        ({"securityType": "crypto"}, "INSTRUMENT_IDENTITY_SECURITY_TYPE_INVALID"),
        ({"sourceKind": "self_asserted"}, "INSTRUMENT_IDENTITY_SOURCE_KIND_INVALID"),
        ({"provider": ""}, "INSTRUMENT_IDENTITY_PROVIDER_REQUIRED"),
        ({"observedAt": "2026-07-01T00:00:00+00:00"}, "INSTRUMENT_IDENTITY_STALE"),
        ({"status": "verified"}, "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED"),
        ({"isVerified": True}, "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED"),
        ({"verificationStatus": "passed"}, "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED"),
        ({"unexpected": "field"}, "INSTRUMENT_IDENTITY_FIELD_UNKNOWN"),
    ],
)
def test_identity_observation_cross_field_and_freshness_failures_block(overrides, expected_code):
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )
    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(),
        _identities(_identity("000003.KO", **overrides)),
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert expected_code in {issue["code"] for issue in result["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in result["allocations"])


@pytest.mark.parametrize(
    ("field", "expected_code"),
    [
        ("verified", "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED"),
        ("authenticated", "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED"),
        ("unexpected", "INSTRUMENT_IDENTITIES_FIELD_UNKNOWN"),
    ],
)
def test_identity_evidence_rejects_unknown_or_self_attesting_top_level_fields(field, expected_code):
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )
    identities = _identities(_identity("000003.KO"))
    identities[field] = True

    result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(),
        identities,
    )

    assert result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert expected_code in {issue["code"] for issue in result["validation"]["issues"]}
    assert all(row["quantity_delta"] is None for row in result["allocations"])


def test_duplicate_identity_observations_and_price_market_mismatch_block():
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0"},
        {"ticker": "000003.KO", "targetWeight": "0.5"},
    )
    duplicate = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(),
        _identities(_identity("000003.KO"), _identity("000003.KO")),
    )
    assert "INSTRUMENT_IDENTITY_DUPLICATE" in {
        issue["code"] for issue in duplicate["validation"]["issues"]
    }

    wrong_price_currency = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        policy,
        _new_krw_price(currency="USD"),
        _identities(_identity("000003.KO")),
    )
    assert "REFERENCE_PRICE_CURRENCY_MISMATCH" in {
        issue["code"] for issue in wrong_price_currency["validation"]["issues"]
    }


def test_every_status_has_a_standalone_noncertifying_planning_snapshot():
    blocked = build_rebalancing_scenario(
        None,
        _policy(
            {"ticker": "000001.KO", "targetWeight": "0.5"},
            {"ticker": "AAPL.US", "targetWeight": "0.5"},
        ),
    )

    assert blocked["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert blocked["decision_as_of"] == blocked["planning_snapshot"]["decision_as_of"]
    assert blocked["planning_snapshot"]["structural_validation_status"] == "FAIL"
    assert blocked["planning_snapshot"]["point_in_time_certified"] is False
    assert blocked["planning_snapshot"]["fx"] == {
        "required": True,
        "status": "OBSERVED_NOT_CLEARED",
        "pair": None,
        "rate": None,
        "as_of": None,
        "source": None,
    }
    assert {row["ticker"] for row in blocked["planning_snapshot"]["reference_prices"]} == {
        "000001.KO",
        "AAPL.US",
    }
    assert all(
        row["status"] == "OBSERVED_NOT_CLEARED"
        and row["amount"] is None
        and row["source"] is None
        for row in blocked["planning_snapshot"]["reference_prices"]
    )
    assert blocked["engine_safety_limits"]["target_weight_sum_tolerance"] == "0.000001"
    assert blocked["execution_authorized"] is False
    assert blocked["orders_submitted"] is False

    invalid_policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "AAPL.US", "targetWeight": "0.5", "quantityStep": 0.1},
    )
    invalid_policy_result = build_rebalancing_scenario(
        _normalized_krw_portfolio(),
        invalid_policy,
    )
    assert invalid_policy_result["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert invalid_policy_result["planning_snapshot"]["fx"]["required"] is True
    assert {row["ticker"] for row in invalid_policy_result["planning_snapshot"]["reference_prices"]} == {
        "000001.KO",
        "000002.KO",
        "AAPL.US",
    }


def test_legacy_normalized_schema_is_blocked_and_cli_writes_owner_only_json(tmp_path, capsys, monkeypatch):
    portfolio = _normalized_krw_portfolio()
    portfolio["schemaVersion"] = "1.2"
    policy = _policy(
        {"ticker": "000001.KO", "targetWeight": "0.5"},
        {"ticker": "000002.KO", "targetWeight": "0.5"},
    )
    blocked = build_rebalancing_scenario(portfolio, policy)
    assert blocked["status"] == "RECOMMENDATION_NOT_GENERATED"
    assert "SCHEMA_VERSION_MISMATCH" in {issue["code"] for issue in blocked["validation"]["issues"]}

    portfolio_path = tmp_path / "portfolio.json"
    policy_path = tmp_path / "policy.json"
    output_path = tmp_path / "scenario.json"
    portfolio_path.write_text(json.dumps(_normalized_krw_portfolio()), encoding="utf-8")
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    output_path.write_text("old permissive output", encoding="utf-8")
    output_path.chmod(0o644)
    original_replace = rebalance_script.os.replace

    def assert_private_before_publish(source, destination):
        assert Path(source).stat().st_mode & 0o777 == 0o600
        original_replace(source, destination)

    monkeypatch.setattr(rebalance_script.os, "replace", assert_private_before_publish)
    rebalance_script.main(
        [
            "plan",
            "--portfolio-json",
            str(portfolio_path),
            "--policy-json",
            str(policy_path),
            "--output",
            str(output_path),
        ]
    )
    assert capsys.readouterr().out == ""
    assert output_path.stat().st_mode & 0o777 == 0o600
    assert json.loads(output_path.read_text(encoding="utf-8"))["status"] == "ADVISORY_SCENARIO"
