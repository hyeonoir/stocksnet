"""Deterministic, non-executable listed-securities rebalancing scenarios.

The engine performs arithmetic only.  It never connects to a broker, creates an
order ticket, or authorizes execution.  A scenario is useful only after a human
reviews the policy assumptions and the proposed quantity-step changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
import re
from typing import Any

from stocksnet.portfolio import (
    MAX_DECISION_LAG_SECONDS,
    MAX_REFERENCE_PRICE_AGE_SECONDS,
    MAX_VALUATION_SYNC_SKEW_SECONDS,
    normalized_portfolio_integrity_issues,
)


POLICY_SOURCES = {"user_approved", "agent_assumption"}
SUPPORTED_BASE_CURRENCY = "KRW"
TARGET_SUM_TOLERANCE = Decimal("0.000001")
VALUE_MATCH_RELATIVE_TOLERANCE = Decimal("0.01")
WEIGHT_EPSILON = Decimal("0.000000001")
MAX_FX_AGE_SECONDS = 15 * 60
MAX_INSTRUMENT_IDENTITY_AGE_SECONDS = 30 * 24 * 60 * 60
QUANTITY_STEP_MAX_TEXT_LENGTH = 64
QUANTITY_STEP_MAX_PRECISION = 18
QUANTITY_STEP_MIN_EXPONENT = -6
QUANTITY_STEP_MAX_EXPONENT = 6
QUANTITY_STEP_MAX_SCALE = 6
QUANTITY_STEP_MIN = Decimal("0.000001")
QUANTITY_STEP_MAX = Decimal("1000000")
IDENTITY_SOURCE_KINDS = {
    "broker_instrument_master",
    "exchange_reference",
    "market_data_provider",
    "operator_observed_broker_instrument",
}
SUPPORTED_SECURITY_TYPES = {
    "adr",
    "closed_end_fund",
    "common_stock",
    "etf",
    "preferred_stock",
    "reit",
}
INSTRUMENT_IDENTITIES_ROOT_FIELDS = {"schemaVersion", "instrumentIdentities"}
INSTRUMENT_IDENTITY_FIELDS = {
    "canonicalTicker",
    "nativeSymbol",
    "marketCountry",
    "exchange",
    "securityType",
    "sourceKind",
    "provider",
    "evidenceReference",
    "observedAt",
    "retrievedAt",
}
ENGINE_SAFETY_LIMITS = {
    "supported_base_currency": SUPPORTED_BASE_CURRENCY,
    "max_decision_lag_seconds": MAX_DECISION_LAG_SECONDS,
    "max_valuation_sync_skew_seconds": MAX_VALUATION_SYNC_SKEW_SECONDS,
    "max_reference_price_age_seconds_upper_bound": MAX_REFERENCE_PRICE_AGE_SECONDS,
    "max_fx_age_seconds": MAX_FX_AGE_SECONDS,
    "max_instrument_identity_age_seconds": MAX_INSTRUMENT_IDENTITY_AGE_SECONDS,
    "target_weight_sum_tolerance": "0.000001",
    "price_value_relative_tolerance": "0.01",
    "weight_epsilon": "0.000000001",
    "default_quantity_step": "1",
    "quantity_step_decimal_string_required": True,
    "quantity_step_max_text_length": QUANTITY_STEP_MAX_TEXT_LENGTH,
    "quantity_step_scientific_notation_allowed": True,
    "quantity_step_max_precision_digits": QUANTITY_STEP_MAX_PRECISION,
    "quantity_step_min_exponent": QUANTITY_STEP_MIN_EXPONENT,
    "quantity_step_max_exponent": QUANTITY_STEP_MAX_EXPONENT,
    "quantity_step_max_scale": QUANTITY_STEP_MAX_SCALE,
    "quantity_step_min": "0.000001",
    "quantity_step_max": "1000000",
    "exact_fractional_exit_allowed": True,
}


@dataclass(frozen=True)
class AllocationTarget:
    """One policy allocation expressed as a fraction of the securities sleeve."""

    ticker: str
    target_weight: Decimal
    min_weight: Decimal | None = None
    max_weight: Decimal | None = None
    quantity_step: Decimal = Decimal(1)


@dataclass(frozen=True)
class RebalancingPolicy:
    """Validated policy inputs used for a single advisory scenario."""

    source: str
    decision_as_of: datetime
    base_currency: str
    targets: tuple[AllocationTarget, ...]
    single_position_max_weight: Decimal | None
    max_residual_weight: Decimal
    max_target_deviation_weight: Decimal
    max_reference_price_age_seconds: int
    max_reference_price_age_source: str
    self_financing: bool = True


@dataclass(frozen=True)
class ReferencePrice:
    """Traceable unit price in the instrument's trading currency."""

    ticker: str
    amount: Decimal
    currency: str
    as_of: datetime
    as_of_text: str
    source: str


@dataclass(frozen=True)
class InstrumentIdentityEvidence:
    """Structurally checked, caller-supplied upstream identity observation."""

    canonical_ticker: str
    native_symbol: str
    market_country: str
    exchange: str | None
    security_type: str
    source_kind: str
    provider: str
    evidence_reference: str
    observed_at: datetime
    observed_at_text: str
    retrieved_at: datetime
    retrieved_at_text: str


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _weight_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return _decimal_text(value.quantize(Decimal("0.000000000001")))


def _aware_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def _valid_ticker(ticker: str) -> bool:
    if ticker.endswith(".US"):
        return re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}\.US", ticker) is not None
    if ticker.endswith(".KO"):
        return re.fullmatch(r"\d{6}\.KO", ticker) is not None
    return False


def _issue(code: str, path: str, message: str) -> dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _parse_quantity_step(value: Any, path: str) -> tuple[Decimal | None, list[dict[str, str]]]:
    if not isinstance(value, str):
        return None, [
            _issue(
                "TARGET_QUANTITY_STEP_TYPE_INVALID",
                path,
                "quantityStep must be a finite positive decimal string, not a JSON number or Boolean.",
            )
        ]
    stripped_value = value.strip()
    if not stripped_value or len(value) > QUANTITY_STEP_MAX_TEXT_LENGTH:
        return None, [
            _issue(
                "TARGET_QUANTITY_STEP_TEXT_LENGTH_INVALID",
                path,
                f"quantityStep must contain 1 to {QUANTITY_STEP_MAX_TEXT_LENGTH} characters.",
            )
        ]
    if re.fullmatch(
        r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?",
        stripped_value,
        flags=re.ASCII,
    ) is None:
        return None, [
            _issue(
                "TARGET_QUANTITY_STEP_FORMAT_INVALID",
                path,
                "quantityStep must use decimal or bounded scientific notation without separators.",
            )
        ]
    quantity_step = _decimal(stripped_value)
    if quantity_step is None or quantity_step <= 0:
        return None, [
            _issue(
                "TARGET_QUANTITY_STEP_INVALID",
                path,
                "quantityStep must be finite and positive.",
            )
        ]

    decimal_tuple = quantity_step.as_tuple()
    issues: list[dict[str, str]] = []
    if len(decimal_tuple.digits) > QUANTITY_STEP_MAX_PRECISION:
        issues.append(
            _issue(
                "TARGET_QUANTITY_STEP_PRECISION_EXCEEDED",
                path,
                f"quantityStep precision cannot exceed {QUANTITY_STEP_MAX_PRECISION} digits.",
            )
        )
    if not isinstance(decimal_tuple.exponent, int) or not (
        QUANTITY_STEP_MIN_EXPONENT <= decimal_tuple.exponent <= QUANTITY_STEP_MAX_EXPONENT
    ):
        issues.append(
            _issue(
                "TARGET_QUANTITY_STEP_EXPONENT_EXCEEDED",
                path,
                "quantityStep exponent is outside the disclosed engine safety range.",
            )
        )
    if isinstance(decimal_tuple.exponent, int) and max(0, -decimal_tuple.exponent) > QUANTITY_STEP_MAX_SCALE:
        issues.append(
            _issue(
                "TARGET_QUANTITY_STEP_SCALE_EXCEEDED",
                path,
                f"quantityStep scale cannot exceed {QUANTITY_STEP_MAX_SCALE} decimal places.",
            )
        )
    if quantity_step < QUANTITY_STEP_MIN or quantity_step > QUANTITY_STEP_MAX:
        issues.append(
            _issue(
                "TARGET_QUANTITY_STEP_BOUNDS_EXCEEDED",
                path,
                f"quantityStep must be between {QUANTITY_STEP_MIN} and {QUANTITY_STEP_MAX} inclusive.",
            )
        )
    return (None, issues) if issues else (quantity_step, [])


def _policy_target_tickers(payload: Any) -> list[str]:
    if not isinstance(payload, dict) or not isinstance(payload.get("targets"), list):
        return []
    return sorted(
        {
            ticker
            for target in payload["targets"]
            if isinstance(target, dict)
            and isinstance(target.get("ticker"), str)
            and _valid_ticker(ticker := target["ticker"].strip().upper())
        }
    )


def _verification_like_field(field: Any) -> bool:
    normalized = re.sub(r"[^a-z]", "", str(field).lower())
    return normalized == "status" or "verif" in normalized or "authenticat" in normalized


def _parse_policy(payload: Any) -> tuple[RebalancingPolicy | None, list[dict[str, str]]]:
    issues: list[dict[str, str]] = []
    if not isinstance(payload, dict):
        return None, [_issue("POLICY_ROOT_INVALID", "policy", "Policy input must be a JSON object.")]
    if payload.get("schemaVersion") != "1.0":
        issues.append(_issue("POLICY_SCHEMA_VERSION_INVALID", "policy.schemaVersion", "Policy schemaVersion must be 1.0."))
    if "instrumentIdentities" in payload:
        issues.append(
            _issue(
                "POLICY_IDENTITY_EVIDENCE_MUST_BE_SEPARATE",
                "policy.instrumentIdentities",
                "Instrument identity observations are evidence inputs, not allocation-policy approval fields.",
            )
        )

    source = str(payload.get("source") or "").strip()
    if source not in POLICY_SOURCES:
        issues.append(
            _issue(
                "POLICY_SOURCE_INVALID",
                "policy.source",
                "Policy source must be user_approved or agent_assumption.",
            )
        )
    base_currency = str(payload.get("baseCurrency") or "").strip().upper()
    if base_currency != SUPPORTED_BASE_CURRENCY:
        issues.append(
            _issue(
                "POLICY_BASE_CURRENCY_INVALID",
                "policy.baseCurrency",
                f"Only {SUPPORTED_BASE_CURRENCY} common-currency scenarios are supported.",
            )
        )
    decision_as_of = _aware_datetime(payload.get("decisionAsOf"))
    if decision_as_of is None:
        issues.append(
            _issue(
                "POLICY_DECISION_AS_OF_INVALID",
                "policy.decisionAsOf",
                "A timezone-aware ISO-8601 decisionAsOf is required.",
            )
        )
    self_financing = payload.get("selfFinancing")
    if self_financing is not True:
        issues.append(
            _issue(
                "SELF_FINANCING_REQUIRED",
                "policy.selfFinancing",
                "selfFinancing must be supplied as the JSON Boolean true; the engine does not infer policy approval.",
            )
        )

    constraints = payload.get("constraints", {})
    if not isinstance(constraints, dict):
        issues.append(_issue("POLICY_CONSTRAINTS_INVALID", "policy.constraints", "constraints must be an object."))
        constraints = {}
    single_cap = _decimal(constraints.get("singlePositionMaxWeight"))
    if constraints.get("singlePositionMaxWeight") is not None and (
        single_cap is None or single_cap <= 0 or single_cap > 1
    ):
        issues.append(
            _issue(
                "SINGLE_POSITION_CAP_INVALID",
                "policy.constraints.singlePositionMaxWeight",
                "singlePositionMaxWeight must be greater than zero and no more than one.",
            )
        )
        single_cap = None
    raw_max_residual = constraints.get("maxResidualWeight")
    max_residual = _decimal(raw_max_residual)
    if raw_max_residual is None:
        issues.append(
            _issue(
                "MAX_RESIDUAL_WEIGHT_REQUIRED",
                "policy.constraints.maxResidualWeight",
                "A typed maxResidualWeight is required; the engine does not invent one.",
            )
        )
    elif not isinstance(raw_max_residual, str):
        issues.append(
            _issue(
                "MAX_RESIDUAL_WEIGHT_TYPE_INVALID",
                "policy.constraints.maxResidualWeight",
                "maxResidualWeight must be a finite decimal string, not a JSON number or boolean.",
            )
        )
        max_residual = None
    elif max_residual is None or max_residual < 0 or max_residual >= 1:
        issues.append(
            _issue(
                "MAX_RESIDUAL_WEIGHT_INVALID",
                "policy.constraints.maxResidualWeight",
                "maxResidualWeight must be at least zero and less than one.",
            )
        )
        max_residual = None
    raw_max_target_deviation = constraints.get("maxTargetDeviationWeight")
    max_target_deviation = _decimal(raw_max_target_deviation)
    if raw_max_target_deviation is None:
        issues.append(
            _issue(
                "MAX_TARGET_DEVIATION_WEIGHT_REQUIRED",
                "policy.constraints.maxTargetDeviationWeight",
                "A typed maxTargetDeviationWeight is required for post-rounding feasibility validation.",
            )
        )
    elif not isinstance(raw_max_target_deviation, str):
        issues.append(
            _issue(
                "MAX_TARGET_DEVIATION_WEIGHT_TYPE_INVALID",
                "policy.constraints.maxTargetDeviationWeight",
                "maxTargetDeviationWeight must be a finite decimal string.",
            )
        )
        max_target_deviation = None
    elif max_target_deviation is None or max_target_deviation < 0 or max_target_deviation >= 1:
        issues.append(
            _issue(
                "MAX_TARGET_DEVIATION_WEIGHT_INVALID",
                "policy.constraints.maxTargetDeviationWeight",
                "maxTargetDeviationWeight must be at least zero and less than one.",
            )
        )
        max_target_deviation = None
    max_price_age_supplied = "maxReferencePriceAgeSeconds" in constraints
    max_price_age_raw = constraints.get("maxReferencePriceAgeSeconds", MAX_REFERENCE_PRICE_AGE_SECONDS)
    max_price_age = _decimal(max_price_age_raw)
    if (
        max_price_age is None
        or max_price_age != max_price_age.to_integral_value()
        or max_price_age <= 0
        or max_price_age > MAX_REFERENCE_PRICE_AGE_SECONDS
    ):
        issues.append(
            _issue(
                "MAX_REFERENCE_PRICE_AGE_INVALID",
                "policy.constraints.maxReferencePriceAgeSeconds",
                f"maxReferencePriceAgeSeconds must be a positive integer no greater than {MAX_REFERENCE_PRICE_AGE_SECONDS}.",
            )
        )
        max_price_age_seconds = MAX_REFERENCE_PRICE_AGE_SECONDS
    else:
        max_price_age_seconds = int(max_price_age)

    raw_targets = payload.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        issues.append(_issue("POLICY_TARGETS_INVALID", "policy.targets", "At least one target allocation is required."))
        raw_targets = []
    targets: list[AllocationTarget] = []
    seen_tickers: set[str] = set()
    for index, raw in enumerate(raw_targets):
        path = f"policy.targets[{index}]"
        if not isinstance(raw, dict):
            issues.append(_issue("POLICY_TARGET_INVALID", path, "Each target must be an object."))
            continue
        ticker = str(raw.get("ticker") or "").strip().upper()
        if not _valid_ticker(ticker):
            issues.append(
                _issue(
                    "TARGET_TICKER_INVALID",
                    f"{path}.ticker",
                    "Ticker must be an EODHD-style listed-security identity ending in .US or .KO.",
                )
            )
        elif ticker in seen_tickers:
            issues.append(_issue("TARGET_TICKER_DUPLICATE", f"{path}.ticker", f"Duplicate target {ticker}."))
        seen_tickers.add(ticker)
        target_weight = _decimal(raw.get("targetWeight"))
        if target_weight is None or target_weight < 0 or target_weight > 1:
            issues.append(
                _issue(
                    "TARGET_WEIGHT_INVALID",
                    f"{path}.targetWeight",
                    "targetWeight must be between zero and one.",
                )
            )
            continue
        min_weight = _decimal(raw.get("minWeight"))
        max_weight = _decimal(raw.get("maxWeight"))
        quantity_step, quantity_step_issues = _parse_quantity_step(
            raw.get("quantityStep", "1"),
            f"{path}.quantityStep",
        )
        issues.extend(quantity_step_issues)
        if raw.get("minWeight") is not None and (min_weight is None or min_weight < 0 or min_weight > 1):
            issues.append(_issue("TARGET_MIN_WEIGHT_INVALID", f"{path}.minWeight", "minWeight must be between zero and one."))
            min_weight = None
        if raw.get("maxWeight") is not None and (max_weight is None or max_weight < 0 or max_weight > 1):
            issues.append(_issue("TARGET_MAX_WEIGHT_INVALID", f"{path}.maxWeight", "maxWeight must be between zero and one."))
            max_weight = None
        if min_weight is not None and max_weight is not None and min_weight > max_weight:
            issues.append(_issue("TARGET_BAND_INVALID", path, "minWeight cannot exceed maxWeight."))
        if min_weight is not None and target_weight < min_weight:
            issues.append(_issue("TARGET_BELOW_MIN_WEIGHT", path, "targetWeight cannot be below minWeight."))
        if max_weight is not None and target_weight > max_weight:
            issues.append(_issue("TARGET_ABOVE_MAX_WEIGHT", path, "targetWeight cannot exceed maxWeight."))
        if quantity_step is None:
            quantity_step = Decimal(1)
        if single_cap is not None and target_weight > single_cap:
            issues.append(
                _issue(
                    "TARGET_EXCEEDS_SINGLE_POSITION_CAP",
                    path,
                    f"Target {ticker} exceeds singlePositionMaxWeight.",
                )
            )
        targets.append(AllocationTarget(ticker, target_weight, min_weight, max_weight, quantity_step))

    if targets and abs(sum((target.target_weight for target in targets), Decimal(0)) - Decimal(1)) > TARGET_SUM_TOLERANCE:
        issues.append(
            _issue(
                "TARGET_WEIGHT_SUM_INVALID",
                "policy.targets",
                f"Target weights must sum to one within {TARGET_SUM_TOLERANCE}.",
            )
        )
    if issues or decision_as_of is None or max_residual is None or max_target_deviation is None:
        return None, issues
    return (
        RebalancingPolicy(
            source=source,
            decision_as_of=decision_as_of,
            base_currency=base_currency,
            targets=tuple(targets),
            single_position_max_weight=single_cap,
            max_residual_weight=max_residual,
            max_target_deviation_weight=max_target_deviation,
            max_reference_price_age_seconds=max_price_age_seconds,
            max_reference_price_age_source=("policy_input" if max_price_age_supplied else "engine_default"),
            self_financing=True,
        ),
        [],
    )


def _parse_instrument_identities(
    payload: Any,
    decision_as_of: datetime | None,
) -> tuple[tuple[InstrumentIdentityEvidence, ...], list[dict[str, str]]]:
    """Structurally validate separately sourced identity observations.

    These records are caller-supplied evidence metadata, not an authentication or
    a caller-declared verification status.  Provider credibility remains a
    specialist data-quality judgment outside this arithmetic engine.
    """
    if payload is None:
        return (), []
    if not isinstance(payload, dict):
        return (), [
            _issue(
                "INSTRUMENT_IDENTITIES_ROOT_INVALID",
                "instrumentIdentities",
                "Instrument identity evidence must be a versioned JSON object.",
            )
        ]

    issues: list[dict[str, str]] = []
    for field in payload:
        if field in INSTRUMENT_IDENTITIES_ROOT_FIELDS:
            continue
        field_name = str(field)
        if _verification_like_field(field):
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED",
                    f"instrumentIdentities.{field_name}",
                    "Caller-declared verification or authentication fields are not accepted as proof.",
                )
            )
        else:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITIES_FIELD_UNKNOWN",
                    f"instrumentIdentities.{field_name}",
                    "Unknown top-level instrument identity evidence field.",
                )
            )
    if payload.get("schemaVersion") != "1.0":
        issues.append(
            _issue(
                "INSTRUMENT_IDENTITIES_SCHEMA_VERSION_INVALID",
                "instrumentIdentities.schemaVersion",
                "Instrument identity evidence schemaVersion must be 1.0.",
            )
        )
    raw_identities = payload.get("instrumentIdentities")
    if not isinstance(raw_identities, list):
        issues.append(
            _issue(
                "INSTRUMENT_IDENTITIES_INVALID",
                "instrumentIdentities.instrumentIdentities",
                "instrumentIdentities must be an array.",
            )
        )
        raw_identities = []

    identities: list[InstrumentIdentityEvidence] = []
    seen_tickers: set[str] = set()
    for index, raw_identity in enumerate(raw_identities):
        path = f"instrumentIdentities.instrumentIdentities[{index}]"
        if not isinstance(raw_identity, dict):
            issues.append(_issue("INSTRUMENT_IDENTITY_INVALID", path, "Each identity record must be an object."))
            continue
        issue_count = len(issues)

        for field in raw_identity:
            if field in INSTRUMENT_IDENTITY_FIELDS:
                continue
            field_name = str(field)
            if _verification_like_field(field):
                issues.append(
                    _issue(
                        "INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED",
                        f"{path}.{field_name}",
                        "Caller-declared verification or authentication fields are not accepted as proof.",
                    )
                )
            else:
                issues.append(
                    _issue(
                        "INSTRUMENT_IDENTITY_FIELD_UNKNOWN",
                        f"{path}.{field_name}",
                        "Unknown instrument identity observation field.",
                    )
                )

        canonical_raw = raw_identity.get("canonicalTicker")
        canonical_ticker = canonical_raw.strip().upper() if isinstance(canonical_raw, str) else ""
        if not _valid_ticker(canonical_ticker):
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_TICKER_INVALID",
                    f"{path}.canonicalTicker",
                    "canonicalTicker must be a supported .US or .KO listed-security identifier.",
                )
            )
        elif canonical_ticker in seen_tickers:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_DUPLICATE",
                    f"{path}.canonicalTicker",
                    f"Duplicate identity evidence for {canonical_ticker}.",
                )
            )
        seen_tickers.add(canonical_ticker)

        native_raw = raw_identity.get("nativeSymbol")
        native_symbol = native_raw.strip().upper() if isinstance(native_raw, str) else ""
        expected_symbol = canonical_ticker.rsplit(".", 1)[0] if _valid_ticker(canonical_ticker) else ""
        if not native_symbol or native_symbol != expected_symbol:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_NATIVE_SYMBOL_MISMATCH",
                    f"{path}.nativeSymbol",
                    "nativeSymbol must match the market-native component of canonicalTicker.",
                )
            )

        market_raw = raw_identity.get("marketCountry")
        market_country = market_raw.strip().upper() if isinstance(market_raw, str) else ""
        expected_market_country = "US" if canonical_ticker.endswith(".US") else "KR" if canonical_ticker.endswith(".KO") else ""
        if not market_country or market_country != expected_market_country:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_MARKET_MISMATCH",
                    f"{path}.marketCountry",
                    "marketCountry must match the canonical ticker suffix.",
                )
            )

        exchange_raw = raw_identity.get("exchange")
        exchange = exchange_raw.strip().upper() if isinstance(exchange_raw, str) and exchange_raw.strip() else None
        if exchange_raw is not None and exchange is None:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_EXCHANGE_INVALID",
                    f"{path}.exchange",
                    "exchange must be a non-empty string when supplied.",
                )
            )

        security_type_raw = raw_identity.get("securityType")
        security_type = security_type_raw.strip().lower() if isinstance(security_type_raw, str) else ""
        if security_type not in SUPPORTED_SECURITY_TYPES:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_SECURITY_TYPE_INVALID",
                    f"{path}.securityType",
                    "securityType must identify a supported listed-security type.",
                )
            )

        source_kind_raw = raw_identity.get("sourceKind")
        source_kind = source_kind_raw.strip().lower() if isinstance(source_kind_raw, str) else ""
        if source_kind not in IDENTITY_SOURCE_KINDS:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_SOURCE_KIND_INVALID",
                    f"{path}.sourceKind",
                    f"sourceKind must be one of {', '.join(sorted(IDENTITY_SOURCE_KINDS))}.",
                )
            )
        provider_raw = raw_identity.get("provider")
        provider = provider_raw.strip() if isinstance(provider_raw, str) else ""
        if not provider:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_PROVIDER_REQUIRED",
                    f"{path}.provider",
                    "A non-empty upstream provider name is required; it is recorded, not authenticated.",
                )
            )
        evidence_reference_raw = raw_identity.get("evidenceReference")
        evidence_reference = evidence_reference_raw.strip() if isinstance(evidence_reference_raw, str) else ""
        if not evidence_reference:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_EVIDENCE_REFERENCE_REQUIRED",
                    f"{path}.evidenceReference",
                    "A non-empty provider record or evidence reference is required.",
                )
            )

        observed_at_text = raw_identity.get("observedAt")
        observed_at = _aware_datetime(observed_at_text)
        if observed_at is None:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_OBSERVED_AT_INVALID",
                    f"{path}.observedAt",
                    "observedAt must be a timezone-aware ISO-8601 timestamp.",
                )
            )
        elif decision_as_of is not None:
            identity_age = (decision_as_of - observed_at).total_seconds()
            if identity_age < 0:
                issues.append(
                    _issue(
                        "INSTRUMENT_IDENTITY_FROM_FUTURE",
                        f"{path}.observedAt",
                        "Identity observation cannot be after decisionAsOf.",
                    )
                )
            elif identity_age > MAX_INSTRUMENT_IDENTITY_AGE_SECONDS:
                issues.append(
                    _issue(
                        "INSTRUMENT_IDENTITY_STALE",
                        f"{path}.observedAt",
                        f"Identity observation is older than {MAX_INSTRUMENT_IDENTITY_AGE_SECONDS} seconds.",
                    )
                )

        retrieved_at_text = raw_identity.get("retrievedAt")
        retrieved_at = _aware_datetime(retrieved_at_text)
        if retrieved_at is None:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_RETRIEVED_AT_INVALID",
                    f"{path}.retrievedAt",
                    "retrievedAt must be a timezone-aware ISO-8601 timestamp.",
                )
            )
        elif observed_at is not None and retrieved_at < observed_at:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_RETRIEVAL_BEFORE_OBSERVATION",
                    f"{path}.retrievedAt",
                    "Identity retrieval cannot precede the upstream observation.",
                )
            )
        elif decision_as_of is not None and retrieved_at > decision_as_of:
            issues.append(
                _issue(
                    "INSTRUMENT_IDENTITY_RETRIEVAL_FROM_FUTURE",
                    f"{path}.retrievedAt",
                    "Identity retrieval cannot be after decisionAsOf.",
                )
            )

        if len(issues) == issue_count and observed_at is not None and retrieved_at is not None:
            identities.append(
                InstrumentIdentityEvidence(
                    canonical_ticker=canonical_ticker,
                    native_symbol=native_symbol,
                    market_country=market_country,
                    exchange=exchange,
                    security_type=security_type,
                    source_kind=source_kind,
                    provider=provider,
                    evidence_reference=evidence_reference,
                    observed_at=observed_at,
                    observed_at_text=str(observed_at_text),
                    retrieved_at=retrieved_at,
                    retrieved_at_text=str(retrieved_at_text),
                )
            )
    return tuple(identities), issues


def _parse_reference_price(raw: Any, path: str, fallback_ticker: str | None = None) -> tuple[ReferencePrice | None, list[dict[str, str]]]:
    if not isinstance(raw, dict):
        return None, [_issue("REFERENCE_PRICE_INVALID", path, "Each reference price must be an object.")]
    issues: list[dict[str, str]] = []
    supplied_ticker = str(raw.get("ticker") or "").strip().upper()
    authoritative_ticker = str(fallback_ticker or "").strip().upper()
    if authoritative_ticker and supplied_ticker and supplied_ticker != authoritative_ticker:
        issues.append(
            _issue(
                "REFERENCE_PRICE_KEY_TICKER_MISMATCH",
                f"{path}.ticker",
                "Reference-price record identity conflicts with its authoritative map key.",
            )
        )
    ticker = authoritative_ticker or supplied_ticker
    if not _valid_ticker(ticker):
        issues.append(
            _issue(
                "REFERENCE_PRICE_TICKER_INVALID",
                f"{path}.ticker",
                "Reference-price ticker must end in .US or .KO.",
            )
        )
    amount = _decimal(raw.get("amount", raw.get("price", raw.get("lastPrice"))))
    if amount is None or amount <= 0:
        issues.append(_issue("REFERENCE_PRICE_AMOUNT_INVALID", f"{path}.amount", "Reference price must be finite and positive."))
    currency = str(raw.get("currency") or "").strip().upper()
    expected_currency = "USD" if ticker.endswith(".US") else "KRW" if ticker.endswith(".KO") else None
    if currency != expected_currency:
        issues.append(
            _issue(
                "REFERENCE_PRICE_CURRENCY_MISMATCH",
                f"{path}.currency",
                f"{ticker or 'The ticker'} requires {expected_currency or 'a supported market'} pricing.",
            )
        )
    as_of_text = raw.get("asOf", raw.get("timestamp"))
    as_of = _aware_datetime(as_of_text)
    if as_of is None:
        issues.append(
            _issue(
                "REFERENCE_PRICE_AS_OF_INVALID",
                f"{path}.asOf",
                "Reference price requires a timezone-aware ISO-8601 timestamp.",
            )
        )
    source = str(raw.get("source") or "").strip()
    if not source:
        issues.append(_issue("REFERENCE_PRICE_SOURCE_REQUIRED", f"{path}.source", "Reference price source is required."))
    if issues or amount is None or as_of is None:
        return None, issues
    return ReferencePrice(ticker, amount, currency, as_of, str(as_of_text), source), []


def _reference_price_records(payload: Any) -> tuple[list[tuple[str | None, Any, str]], list[dict[str, str]]]:
    if payload is None:
        return [], []
    if isinstance(payload, list):
        return [(None, item, f"referencePrices[{index}]") for index, item in enumerate(payload)], []
    if not isinstance(payload, dict):
        return [], [_issue("REFERENCE_PRICES_ROOT_INVALID", "referencePrices", "Reference prices must be an object or array.")]
    raw_prices = payload.get("prices", payload.get("referencePrices"))
    if isinstance(raw_prices, list):
        return [(None, item, f"referencePrices.prices[{index}]") for index, item in enumerate(raw_prices)], []
    if isinstance(raw_prices, dict):
        return [(str(ticker), item, f"referencePrices.prices.{ticker}") for ticker, item in raw_prices.items()], []
    if all(isinstance(value, dict) for value in payload.values()):
        return [(str(ticker), item, f"referencePrices.{ticker}") for ticker, item in payload.items()], []
    return [], [_issue("REFERENCE_PRICES_INVALID", "referencePrices", "No reference-price records were found.")]


def _policy_constraints_output(policy: RebalancingPolicy | None) -> dict[str, Any] | None:
    if policy is None:
        return None
    return {
        "single_position_max_weight": _weight_text(policy.single_position_max_weight),
        "max_residual_weight": _weight_text(policy.max_residual_weight),
        "max_target_deviation_weight": _weight_text(policy.max_target_deviation_weight),
        "max_reference_price_age_seconds": policy.max_reference_price_age_seconds,
        "provenance": {
            "single_position_max_weight": (
                "policy_input" if policy.single_position_max_weight is not None else "not_set"
            ),
            "max_residual_weight": "policy_input",
            "max_target_deviation_weight": "policy_input",
            "max_reference_price_age_seconds": policy.max_reference_price_age_source,
        },
    }


def _planning_snapshot_output(
    portfolio: Any,
    policy_payload: Any,
    *,
    tickers: list[str] | None = None,
    prices: dict[str, ReferencePrice] | None = None,
    fx_required: bool | None = None,
    validation_status: str = "FAIL",
) -> dict[str, Any]:
    metadata = portfolio.get("analysisMetadata") if isinstance(portfolio, dict) and isinstance(portfolio.get("analysisMetadata"), dict) else {}
    decision_as_of = policy_payload.get("decisionAsOf") if isinstance(policy_payload, dict) else None
    decision_as_of = decision_as_of if isinstance(decision_as_of, str) else None
    portfolio_as_of = metadata.get("portfolioAsOf") if isinstance(metadata.get("portfolioAsOf"), str) else None
    retrieved_at = metadata.get("retrievedAt") if isinstance(metadata.get("retrievedAt"), str) else None
    base_currency = metadata.get("valueCurrency") if isinstance(metadata.get("valueCurrency"), str) else None
    snapshot_tickers = _policy_target_tickers(policy_payload) if tickers is None else tickers
    if fx_required is None:
        fx_required = any(ticker.endswith(".US") for ticker in snapshot_tickers)
    fx = metadata.get("fx") if isinstance(metadata.get("fx"), dict) else {}
    if fx_required:
        fx_rate = _decimal(fx.get("rate"))
        fx_output: dict[str, Any] = {
            "required": True,
            "status": "VALIDATED_FOR_SCENARIO" if validation_status == "PASS" else "OBSERVED_NOT_CLEARED",
            "pair": fx.get("pair") if isinstance(fx.get("pair"), str) else None,
            "rate": _decimal_text(fx_rate),
            "as_of": fx.get("asOf") if isinstance(fx.get("asOf"), str) else None,
            "source": fx.get("source") if isinstance(fx.get("source"), str) else None,
        }
    else:
        fx_output = {"required": False, "status": "NOT_REQUIRED"}
    price_rows = []
    for ticker in snapshot_tickers:
        price = (prices or {}).get(ticker)
        price_rows.append(
            {
                "ticker": ticker,
                "status": "VALIDATED_FOR_SCENARIO" if validation_status == "PASS" and price else "OBSERVED_NOT_CLEARED",
                "currency": price.currency if price else None,
                "amount": _decimal_text(price.amount) if price else None,
                "as_of": price.as_of_text if price else None,
                "source": price.source if price else None,
            }
        )
    return {
        "portfolio_as_of": portfolio_as_of,
        "retrieved_at": retrieved_at,
        "decision_as_of": decision_as_of,
        "base_currency": base_currency,
        "fx": fx_output,
        "reference_prices": price_rows,
        "structural_validation_status": validation_status,
        "point_in_time_certified": False,
    }


def _provenance_output(
    portfolio: Any,
    identities: tuple[InstrumentIdentityEvidence, ...] = (),
    tickers: list[str] | None = None,
    *,
    validation_status: str = "FAIL",
) -> dict[str, Any]:
    metadata = portfolio.get("analysisMetadata") if isinstance(portfolio, dict) and isinstance(portfolio.get("analysisMetadata"), dict) else {}
    holdings = portfolio.get("normalizedHoldings") if isinstance(portfolio, dict) and isinstance(portfolio.get("normalizedHoldings"), list) else []
    holding_by_ticker = {
        str(holding.get("normalizedTicker") or "").strip().upper(): holding
        for holding in holdings
        if isinstance(holding, dict)
    }
    identity_by_ticker = {identity.canonical_ticker: identity for identity in identities}
    identity_rows = []
    for ticker in tickers or sorted(holding_by_ticker):
        holding = holding_by_ticker.get(ticker)
        if holding is not None:
            identity_rows.append(
                {
                    "canonical_ticker": ticker,
                    "native_symbol": holding.get("symbol"),
                    "market_country": holding.get("marketCountry"),
                    "exchange": None,
                    "security_type": None,
                    "structural_status": (
                        "PASS" if validation_status == "PASS" else "OBSERVED_NOT_CLEARED"
                    ),
                    "evidence_basis": "normalized_portfolio_holding",
                    "source_kind": "broker_portfolio_snapshot",
                    "provider": "stocksnet_normalizer",
                    "evidence_reference": "normalized_portfolio_schema_1.3",
                    "observed_at": metadata.get("portfolioAsOf"),
                    "retrieved_at": metadata.get("retrievedAt"),
                }
            )
            continue
        identity = identity_by_ticker.get(ticker)
        identity_rows.append(
            {
                "canonical_ticker": ticker,
                "native_symbol": identity.native_symbol if identity else None,
                "market_country": identity.market_country if identity else None,
                "exchange": identity.exchange if identity else None,
                "security_type": identity.security_type if identity else None,
                "structural_status": (
                    "PASS" if identity and validation_status == "PASS" else "OBSERVED_NOT_CLEARED"
                ),
                "evidence_basis": "caller_supplied_upstream_identity_observation",
                "source_kind": identity.source_kind if identity else None,
                "provider": identity.provider if identity else None,
                "evidence_reference": identity.evidence_reference if identity else None,
                "observed_at": identity.observed_at_text if identity else None,
                "retrieved_at": identity.retrieved_at_text if identity else None,
            }
        )
    return {
        "assurance": "structural_consistency_only_not_provider_authenticated",
        "policy_approval_scope_excludes_identity_evidence": True,
        "instrument_identities": identity_rows,
    }


def _blocked_output(
    policy_payload: Any,
    portfolio: Any,
    issues: list[dict[str, str]],
    allocations: list[dict[str, Any]] | None = None,
    reference_prices_supplied: bool = False,
    parsed_policy: RebalancingPolicy | None = None,
    planning_snapshot: dict[str, Any] | None = None,
    provenance: dict[str, Any] | None = None,
    instrument_identities_supplied: bool = False,
) -> dict[str, Any]:
    source = policy_payload.get("source") if isinstance(policy_payload, dict) else None
    planning_snapshot = planning_snapshot or _planning_snapshot_output(portfolio, policy_payload)
    decision_as_of = planning_snapshot["decision_as_of"]
    snapshot_tickers = [
        row["ticker"]
        for row in planning_snapshot.get("reference_prices", [])
        if isinstance(row, dict) and isinstance(row.get("ticker"), str)
    ]
    base_currency = None
    if isinstance(portfolio, dict) and isinstance(portfolio.get("analysisMetadata"), dict):
        base_currency = portfolio["analysisMetadata"].get("valueCurrency")
    unique_issues: list[dict[str, str]] = []
    seen_issues: set[tuple[str, str, str]] = set()
    for issue in issues:
        key = (issue["code"], issue["path"], issue["message"])
        if key not in seen_issues:
            unique_issues.append(issue)
            seen_issues.add(key)
    return {
        "schema_version": "1.0",
        "status": "RECOMMENDATION_NOT_GENERATED",
        "recommendation_generated": False,
        "decision_as_of": decision_as_of,
        "policy_source": source,
        "policy_approval_status": (
            "USER_APPROVED_INPUT" if source == "user_approved" else "ASSUMPTION_NOT_APPROVED" if source == "agent_assumption" else None
        ),
        "policy_constraints": _policy_constraints_output(parsed_policy),
        "engine_safety_limits": dict(ENGINE_SAFETY_LIMITS),
        "planning_snapshot": planning_snapshot,
        "provenance": provenance or _provenance_output(portfolio, tickers=snapshot_tickers),
        "reference_prices_supplied": reference_prices_supplied,
        "instrument_identities_supplied": instrument_identities_supplied,
        "execution_authorized": False,
        "orders_submitted": False,
        "requires_human_approval": True,
        "non_executable": True,
        "scope": {
            "valuation_scope": "listed_securities_sleeve_only",
            "base_currency": base_currency,
            "cash": "out_of_scope_except_unallocated_scenario_proceeds",
            "tax": "ignored",
            "transaction_costs": "ignored",
            "self_financing": True,
            "default_quantity_step": "1",
            "fractional_quantity_steps_allowed": True,
            "exact_fractional_exit_allowed": True,
            "planning_value_basis": "quantity_times_base_currency_reference_price",
            "observed_value_basis": "normalized_snapshot_values_disclosed_separately",
            "max_fx_age_seconds": MAX_FX_AGE_SECONDS,
        },
        "validation": {"status": "FAIL", "issues": unique_issues, "warnings": []},
        "allocations": allocations or [],
        "summary": None,
    }


def build_rebalancing_scenario(
    portfolio: Any,
    policy: Any,
    reference_prices: Any = None,
    instrument_identities: Any = None,
) -> dict[str, Any]:
    """Build a quantity-step, self-financing advisory scenario without placing orders."""
    parsed_policy, issues = _parse_policy(policy)
    identity_decision_as_of = (
        parsed_policy.decision_as_of
        if parsed_policy is not None
        else _aware_datetime(policy.get("decisionAsOf")) if isinstance(policy, dict) else None
    )
    parsed_identities, identity_issues = _parse_instrument_identities(
        instrument_identities,
        identity_decision_as_of,
    )
    issues.extend(identity_issues)
    if not isinstance(portfolio, dict):
        issues.append(_issue("PORTFOLIO_ROOT_INVALID", "portfolio", "Normalized portfolio must be a JSON object."))
        return _blocked_output(
            policy,
            portfolio,
            issues,
            reference_prices_supplied=reference_prices is not None,
            parsed_policy=parsed_policy,
            provenance=_provenance_output(
                portfolio,
                parsed_identities,
                sorted(
                    set(_policy_target_tickers(policy))
                    | {identity.canonical_ticker for identity in parsed_identities}
                ),
            ),
            instrument_identities_supplied=instrument_identities is not None,
        )

    for code in normalized_portfolio_integrity_issues(portfolio):
        issues.append(_issue(code, "portfolio", "Normalized portfolio integrity validation failed."))
    metadata = portfolio.get("analysisMetadata") if isinstance(portfolio.get("analysisMetadata"), dict) else {}
    portfolio_as_of = _aware_datetime(metadata.get("portfolioAsOf"))
    retrieved_at = _aware_datetime(metadata.get("retrievedAt"))
    if parsed_policy is not None:
        if metadata.get("valueCurrency") != parsed_policy.base_currency or metadata.get("baseCurrency") != parsed_policy.base_currency:
            issues.append(
                _issue(
                    "PORTFOLIO_POLICY_CURRENCY_MISMATCH",
                    "portfolio.analysisMetadata.valueCurrency",
                    "Portfolio and policy must use the same common valuation currency.",
                )
            )
        if portfolio_as_of is not None:
            lag = (parsed_policy.decision_as_of - portfolio_as_of).total_seconds()
            if lag < 0 or lag > MAX_DECISION_LAG_SECONDS:
                issues.append(
                    _issue(
                        "PORTFOLIO_STALE_FOR_POLICY_DECISION",
                        "policy.decisionAsOf",
                        f"Policy decision must be within {MAX_DECISION_LAG_SECONDS} seconds after the portfolio snapshot.",
                    )
                )
        if retrieved_at is not None:
            lag = (parsed_policy.decision_as_of - retrieved_at).total_seconds()
            if lag < 0 or lag > MAX_DECISION_LAG_SECONDS:
                issues.append(
                    _issue(
                        "PORTFOLIO_RETRIEVAL_STALE_FOR_POLICY_DECISION",
                        "policy.decisionAsOf",
                        f"Policy decision must be within {MAX_DECISION_LAG_SECONDS} seconds after retrieval.",
                    )
                )

    holdings = portfolio.get("normalizedHoldings")
    if not isinstance(holdings, list):
        holdings = []
    holdings_by_ticker: dict[str, dict[str, Any]] = {}
    for index, holding in enumerate(holdings):
        if not isinstance(holding, dict):
            continue
        ticker = str(holding.get("normalizedTicker") or "").strip().upper()
        if ticker in holdings_by_ticker:
            issues.append(_issue("HOLDING_TICKER_DUPLICATE", f"portfolio.normalizedHoldings[{index}]", f"Duplicate {ticker}."))
        holdings_by_ticker[ticker] = holding

    prices: dict[str, ReferencePrice] = {}
    for index, holding in enumerate(holdings):
        if not isinstance(holding, dict) or not isinstance(holding.get("referencePrice"), dict):
            continue
        ticker = str(holding.get("normalizedTicker") or "").strip().upper()
        embedded_price = holding["referencePrice"]
        embedded_ticker = embedded_price.get("ticker")
        if embedded_ticker is not None and str(embedded_ticker).strip().upper() != ticker:
            issues.append(
                _issue(
                    "EMBEDDED_REFERENCE_PRICE_TICKER_MISMATCH",
                    f"portfolio.normalizedHoldings[{index}].referencePrice.ticker",
                    "Embedded reference-price identity conflicts with the authoritative normalizedTicker.",
                )
            )
        parsed_price, price_issues = _parse_reference_price(
            {**embedded_price, "ticker": ticker},
            f"portfolio.normalizedHoldings[{index}].referencePrice",
        )
        issues.extend(price_issues)
        if parsed_price is not None:
            prices[ticker] = parsed_price

    records, root_price_issues = _reference_price_records(reference_prices)
    issues.extend(root_price_issues)
    for fallback_ticker, raw, path in records:
        parsed_price, price_issues = _parse_reference_price(raw, path, fallback_ticker)
        issues.extend(price_issues)
        if parsed_price is None:
            continue
        existing = prices.get(parsed_price.ticker)
        if existing is not None and existing != parsed_price:
            issues.append(
                _issue(
                    "REFERENCE_PRICE_CONFLICT",
                    path,
                    f"A conflicting portfolio reference price already exists for {parsed_price.ticker}.",
                )
            )
        else:
            prices[parsed_price.ticker] = parsed_price

    target_by_ticker = {target.ticker: target for target in parsed_policy.targets} if parsed_policy else {}
    if parsed_policy is not None:
        for ticker in sorted(set(holdings_by_ticker) - set(target_by_ticker)):
            issues.append(
                _issue(
                    "CURRENT_HOLDING_TARGET_REQUIRED",
                    f"policy.targets.{ticker}",
                    "Every current holding requires an explicit target, including an explicit zero-weight exit target.",
                )
            )
        identity_by_ticker = {identity.canonical_ticker: identity for identity in parsed_identities}
        proposed_additions = {
            ticker
            for ticker, target in target_by_ticker.items()
            if ticker not in holdings_by_ticker and target.target_weight > 0
        }
        for ticker in sorted(proposed_additions - set(identity_by_ticker)):
            issues.append(
                _issue(
                    "PROPOSED_ADDITION_IDENTITY_REQUIRED",
                    f"instrumentIdentities.{ticker}",
                    "A proposed addition requires separately supplied upstream instrument identity observation metadata.",
                )
            )
        for ticker in sorted(set(identity_by_ticker) - set(target_by_ticker)):
            issues.append(
                _issue(
                    "UNUSED_INSTRUMENT_IDENTITY",
                    f"instrumentIdentities.{ticker}",
                    "Identity observation must correspond to a target in this scenario.",
                )
            )
    all_tickers = sorted(
        set(holdings_by_ticker) | set(target_by_ticker) | set(_policy_target_tickers(policy))
    )
    fx = metadata.get("fx") if isinstance(metadata.get("fx"), dict) else {}
    fx_rate = _decimal(fx.get("rate"))
    fx_as_of = _aware_datetime(fx.get("asOf"))
    fx_source = str(fx.get("source") or "").strip()
    fx_required = any(ticker.endswith(".US") for ticker in all_tickers)
    if parsed_policy is not None and fx_required:
        if fx.get("pair") != "USD/KRW" or fx_rate is None or fx_rate <= 0 or fx_as_of is None or not fx_source:
            issues.append(
                _issue(
                    "FX_METADATA_INVALID",
                    "portfolio.analysisMetadata.fx",
                    "A positive, sourced, timezone-aware USD/KRW observation is required for US securities.",
                )
            )
        else:
            fx_age = (parsed_policy.decision_as_of - fx_as_of).total_seconds()
            if fx_age < 0:
                issues.append(
                    _issue(
                        "FUTURE_FX_RATE",
                        "portfolio.analysisMetadata.fx.asOf",
                        "FX observation is after the policy decision time.",
                    )
                )
            elif fx_age > MAX_FX_AGE_SECONDS:
                issues.append(
                    _issue(
                        "STALE_FX_RATE",
                        "portfolio.analysisMetadata.fx.asOf",
                        f"FX observation is more than {MAX_FX_AGE_SECONDS} seconds old at decisionAsOf.",
                    )
                )
            if portfolio_as_of is not None and (
                abs((fx_as_of - portfolio_as_of).total_seconds()) > MAX_VALUATION_SYNC_SKEW_SECONDS
            ):
                issues.append(
                    _issue(
                        "FX_PORTFOLIO_SKEW_EXCEEDED",
                        "portfolio.analysisMetadata.fx.asOf",
                        "FX observation is outside the portfolio valuation synchronization limit.",
                    )
                )

    planning_snapshot = _planning_snapshot_output(
        portfolio,
        policy,
        tickers=all_tickers,
        prices=prices,
        fx_required=fx_required,
    )
    provenance = _provenance_output(portfolio, parsed_identities, all_tickers)

    provisional: dict[str, dict[str, Any]] = {}
    warnings: list[dict[str, str]] = []
    total_payload = portfolio.get("totals", {}).get("normalizedInvestedSleeve") if isinstance(portfolio.get("totals"), dict) else None
    observed_total_value = _decimal(total_payload.get("amount")) if isinstance(total_payload, dict) else None
    if observed_total_value is None or observed_total_value <= 0:
        issues.append(_issue("PORTFOLIO_TOTAL_INVALID", "portfolio.totals.normalizedInvestedSleeve", "Positive sleeve total is required."))

    for ticker in all_tickers:
        holding = holdings_by_ticker.get(ticker)
        target = target_by_ticker.get(ticker, AllocationTarget(ticker, Decimal(0)))
        observed_value: Decimal | None = None
        observed_weight: Decimal | None = None
        quantity: Decimal | None = Decimal(0) if holding is None else None
        if holding is not None:
            normalized_value = holding.get("normalizedValue") if isinstance(holding.get("normalizedValue"), dict) else {}
            current_value_value = _decimal(normalized_value.get("amount"))
            current_weight_value = _decimal(holding.get("investedSleeveWeight"))
            quantity_value = _decimal(holding.get("quantity"))
            if current_value_value is None or current_value_value < 0:
                issues.append(_issue("HOLDING_VALUE_INVALID", f"portfolio.{ticker}.normalizedValue", "Holding value is invalid."))
            else:
                observed_value = current_value_value
            if current_weight_value is None or current_weight_value < 0:
                issues.append(_issue("HOLDING_WEIGHT_INVALID", f"portfolio.{ticker}.investedSleeveWeight", "Holding weight is invalid."))
            else:
                observed_weight = current_weight_value
            if quantity_value is None or quantity_value < 0:
                issues.append(
                    _issue(
                        "HOLDING_QUANTITY_REQUIRED",
                        f"portfolio.{ticker}.quantity",
                        "A finite non-negative current quantity is required for quantity-step arithmetic.",
                    )
                )
            else:
                quantity = quantity_value
        price = prices.get(ticker)
        if price is None:
            issues.append(
                _issue(
                    "REFERENCE_PRICE_REQUIRED",
                    f"referencePrices.{ticker}",
                    "A typed reference price is required for every current or target security.",
                )
            )
        elif parsed_policy is not None:
            price_age = (parsed_policy.decision_as_of - price.as_of).total_seconds()
            if price_age < 0:
                issues.append(_issue("FUTURE_REFERENCE_PRICE", f"referencePrices.{ticker}.asOf", "Price is after decisionAsOf."))
            elif price_age > parsed_policy.max_reference_price_age_seconds:
                issues.append(
                    _issue(
                        "STALE_REFERENCE_PRICE",
                        f"referencePrices.{ticker}.asOf",
                        "Price is too old at the policy decision time.",
                    )
                )
            if portfolio_as_of is not None:
                price_snapshot_skew = (price.as_of - portfolio_as_of).total_seconds()
                if price_snapshot_skew > MAX_VALUATION_SYNC_SKEW_SECONDS:
                    issues.append(
                        _issue(
                            "REFERENCE_PRICE_AFTER_PORTFOLIO_SKEW",
                            f"referencePrices.{ticker}.asOf",
                            "Price is too far after the portfolio snapshot.",
                        )
                    )
                elif price_snapshot_skew < -MAX_VALUATION_SYNC_SKEW_SECONDS:
                    issues.append(
                        _issue(
                            "REFERENCE_PRICE_BEFORE_PORTFOLIO_SKEW",
                            f"referencePrices.{ticker}.asOf",
                            "Price is too far before the portfolio snapshot.",
                        )
                    )
        price_base = None
        if price is not None:
            expected_base_currency = parsed_policy.base_currency if parsed_policy else SUPPORTED_BASE_CURRENCY
            if price.currency == expected_base_currency:
                price_base = price.amount
            elif price.currency == "USD" and fx_rate is not None and fx_rate > 0:
                price_base = price.amount * fx_rate
        planning_value: Decimal | None = Decimal(0) if holding is None else None
        if holding is not None and quantity is not None and price_base is not None and observed_value is not None:
            planning_value = quantity * price_base
            value_difference = abs(planning_value - observed_value)
            tolerance = max(Decimal("1"), observed_value * VALUE_MATCH_RELATIVE_TOLERANCE)
            if quantity == 0 and observed_value != 0:
                issues.append(
                    _issue(
                        "ZERO_QUANTITY_NONZERO_VALUE",
                        f"portfolio.{ticker}",
                        "A zero-quantity holding cannot have a non-zero normalized market value.",
                    )
                )
            if value_difference > tolerance:
                issues.append(
                    _issue(
                        "HOLDING_PRICE_VALUE_MISMATCH",
                        f"portfolio.{ticker}",
                        "Current quantity multiplied by reference price does not reconcile to normalized market value.",
                    )
                )
            elif value_difference > 0:
                warnings.append(
                    _issue(
                        "REFERENCE_PRICE_VALUE_DRIFT_WITHIN_TOLERANCE",
                        f"portfolio.{ticker}",
                        "Planning quote and normalized snapshot value differ within the disclosed one-percent tolerance.",
                    )
                )
        provisional[ticker] = {
            "ticker": ticker,
            "current_quantity": _decimal_text(quantity),
            "current_value": {
                "currency": parsed_policy.base_currency if parsed_policy else SUPPORTED_BASE_CURRENCY,
                "amount": _decimal_text(planning_value),
            },
            "current_weight": None,
            "observed_normalized_value": {
                "currency": parsed_policy.base_currency if parsed_policy else SUPPORTED_BASE_CURRENCY,
                "amount": _decimal_text(observed_value),
            },
            "observed_normalized_weight": _weight_text(observed_weight),
            "target_weight": _weight_text(target.target_weight),
            "target_band": {
                "min_weight": _weight_text(target.min_weight),
                "max_weight": _weight_text(target.max_weight),
            },
            "quantity_step": _decimal_text(target.quantity_step),
            "reference_price": (
                {
                    "currency": price.currency,
                    "amount": _decimal_text(price.amount),
                    "as_of": price.as_of_text,
                    "source": price.source,
                }
                if price is not None
                else None
            ),
            "reference_price_in_base_currency": (
                {"currency": parsed_policy.base_currency, "amount": _decimal_text(price_base)}
                if parsed_policy is not None and price_base is not None
                else None
            ),
            "action": "NOT_PROPOSED",
            "quantity_delta": None,
            "proposed_quantity": None,
            "trade_value": None,
            "projected_value": None,
            "projected_weight": None,
            "target_deviation_weight": None,
        }

    planning_values = [_decimal(provisional[ticker]["current_value"]["amount"]) for ticker in all_tickers]
    planning_total_value = (
        sum((value for value in planning_values if value is not None), Decimal(0))
        if all(value is not None for value in planning_values)
        else None
    )
    if planning_total_value is None or planning_total_value <= 0:
        issues.append(
            _issue(
                "PLANNING_SLEEVE_VALUE_INVALID",
                "portfolio.normalizedHoldings",
                "A positive planning sleeve value requires quantity and a validated base-currency reference price for every holding.",
            )
        )
    else:
        for ticker in all_tickers:
            planning_value = _decimal(provisional[ticker]["current_value"]["amount"])
            provisional[ticker]["current_weight"] = _weight_text(planning_value / planning_total_value)

    if issues or parsed_policy is None or planning_total_value is None:
        return _blocked_output(
            policy,
            portfolio,
            issues,
            [provisional[ticker] for ticker in all_tickers],
            reference_prices_supplied=reference_prices is not None,
            parsed_policy=parsed_policy,
            planning_snapshot=planning_snapshot,
            provenance=provenance,
            instrument_identities_supplied=instrument_identities is not None,
        )

    total_value = planning_total_value

    calculations: dict[str, dict[str, Any]] = {}
    gross_sell = Decimal(0)
    for ticker in all_tickers:
        row = provisional[ticker]
        current_value = _decimal(row["current_value"]["amount"]) or Decimal(0)
        current_quantity = _decimal(row["current_quantity"]) or Decimal(0)
        target = target_by_ticker.get(ticker, AllocationTarget(ticker, Decimal(0)))
        target_value = total_value * target.target_weight
        price_base = _decimal(row["reference_price_in_base_currency"]["amount"])
        ideal_delta = (target_value - current_value) / price_base
        sell_quantity = Decimal(0)
        exact_exit = target.target_weight == 0 and current_quantity > 0
        if exact_exit:
            sell_quantity = current_quantity
        elif ideal_delta < 0:
            ideal_sell_units = (-ideal_delta) / target.quantity_step
            max_sell_units = (current_quantity / target.quantity_step).to_integral_value(rounding=ROUND_FLOOR)
            sell_quantity = min(
                ideal_sell_units.to_integral_value(rounding=ROUND_HALF_UP),
                max_sell_units,
            ) * target.quantity_step
        quantity_delta = -sell_quantity
        projected_value = current_value + quantity_delta * price_base
        calculations[ticker] = {
            "current_value": current_value,
            "current_quantity": current_quantity,
            "target_value": target_value,
            "price_base": price_base,
            "ideal_delta": ideal_delta,
            "quantity_delta": quantity_delta,
            "projected_value": projected_value,
            "quantity_step": target.quantity_step,
            "exact_exit": exact_exit,
        }
        gross_sell += sell_quantity * price_base

    available = gross_sell
    buy_candidates: list[tuple[Decimal, str, Decimal]] = []
    for ticker, calculation in calculations.items():
        if calculation["ideal_delta"] <= 0:
            continue
        target = target_by_ticker[ticker]
        desired_units = (calculation["ideal_delta"] / target.quantity_step).to_integral_value(
            rounding=ROUND_HALF_UP
        )
        if desired_units <= 0:
            continue
        unit_value = target.quantity_step * calculation["price_base"]
        effective_cap = target.max_weight
        if parsed_policy.single_position_max_weight is not None:
            effective_cap = (
                min(effective_cap, parsed_policy.single_position_max_weight)
                if effective_cap is not None
                else parsed_policy.single_position_max_weight
            )
        if effective_cap is not None:
            cap_room = max(Decimal(0), effective_cap * total_value - calculation["projected_value"])
            cap_units = (cap_room / unit_value).to_integral_value(rounding=ROUND_FLOOR)
            desired_units = min(desired_units, cap_units)
        if desired_units > 0:
            shortfall_weight = (calculation["target_value"] - calculation["projected_value"]) / total_value
            buy_candidates.append((shortfall_weight, ticker, desired_units))

    for _, ticker, desired_units in sorted(buy_candidates, key=lambda item: (-item[0], item[1])):
        calculation = calculations[ticker]
        unit_value = calculation["quantity_step"] * calculation["price_base"]
        affordable_units = (available / unit_value).to_integral_value(rounding=ROUND_FLOOR)
        buy_units = min(desired_units, affordable_units)
        buy_quantity = buy_units * calculation["quantity_step"]
        calculation["quantity_delta"] += buy_quantity
        calculation["projected_value"] += buy_quantity * calculation["price_base"]
        available -= buy_quantity * calculation["price_base"]

    gross_buy = gross_sell - available
    residual_weight = available / total_value
    residual_limit = parsed_policy.max_residual_weight

    post_issues: list[dict[str, str]] = []
    allocations: list[dict[str, Any]] = []
    for ticker in all_tickers:
        calculation = calculations[ticker]
        target = target_by_ticker.get(ticker, AllocationTarget(ticker, Decimal(0)))
        quantity_delta = calculation["quantity_delta"]
        projected_quantity = calculation["current_quantity"] + quantity_delta
        projected_value = calculation["projected_value"]
        projected_weight = projected_value / total_value
        target_deviation_weight = abs(projected_weight - target.target_weight)
        step_units = abs(quantity_delta) / target.quantity_step
        if not calculation["exact_exit"] and step_units != step_units.to_integral_value():
            post_issues.append(
                _issue(
                    "QUANTITY_STEP_VIOLATION",
                    f"allocations.{ticker}",
                    "Proposed adjustment is not an exact multiple of quantityStep.",
                )
            )
        if projected_quantity < 0 or -quantity_delta > calculation["current_quantity"]:
            post_issues.append(_issue("OVERSELL", f"allocations.{ticker}", "Proposed sale exceeds current quantity."))
        if projected_value < 0:
            post_issues.append(_issue("NEGATIVE_PROJECTED_VALUE", f"allocations.{ticker}", "Projected value is negative."))
        if target.min_weight is not None and projected_weight + WEIGHT_EPSILON < target.min_weight:
            post_issues.append(
                _issue("PROJECTED_WEIGHT_BELOW_BAND", f"allocations.{ticker}", "Step-rounded result falls below minWeight.")
            )
        if target.max_weight is not None and projected_weight > target.max_weight + WEIGHT_EPSILON:
            post_issues.append(
                _issue("PROJECTED_WEIGHT_ABOVE_BAND", f"allocations.{ticker}", "Step-rounded result exceeds maxWeight.")
            )
        if parsed_policy.single_position_max_weight is not None and projected_weight > parsed_policy.single_position_max_weight + WEIGHT_EPSILON:
            post_issues.append(
                _issue("PROJECTED_POSITION_CAP_EXCEEDED", f"allocations.{ticker}", "Step-rounded result exceeds the position cap.")
            )
        if target_deviation_weight > parsed_policy.max_target_deviation_weight + WEIGHT_EPSILON:
            post_issues.append(
                _issue(
                    "TARGET_DEVIATION_LIMIT_EXCEEDED",
                    f"allocations.{ticker}",
                    "Step-rounded allocation remains farther from target than maxTargetDeviationWeight permits.",
                )
            )
        row = dict(provisional[ticker])
        row.update(
            {
                "action": "BUY" if quantity_delta > 0 else "SELL" if quantity_delta < 0 else "HOLD",
                "quantity_delta": _decimal_text(quantity_delta),
                "proposed_quantity": _decimal_text(projected_quantity),
                "trade_value": {
                    "currency": parsed_policy.base_currency,
                    "amount": _decimal_text(abs(quantity_delta) * calculation["price_base"]),
                },
                "projected_value": {
                    "currency": parsed_policy.base_currency,
                    "amount": _decimal_text(projected_value),
                },
                "projected_weight": _weight_text(projected_weight),
                "target_deviation_weight": _weight_text(target_deviation_weight),
            }
        )
        allocations.append(row)

    if gross_buy > gross_sell:
        post_issues.append(_issue("SELF_FINANCING_VIOLATION", "summary", "Gross buys exceed gross sells."))
    if residual_weight > residual_limit + WEIGHT_EPSILON:
        post_issues.append(
            _issue(
                "ROUNDING_RESIDUAL_LIMIT_EXCEEDED",
                "summary.residualWeight",
                "Unallocated sale proceeds exceed the typed policy rounding residual limit.",
            )
        )
    if post_issues:
        blocked_rows = []
        for row in allocations:
            blocked = dict(row)
            blocked.update(
                {
                    "action": "NOT_PROPOSED",
                    "quantity_delta": None,
                    "proposed_quantity": None,
                    "trade_value": None,
                    "projected_value": None,
                    "projected_weight": None,
                    "target_deviation_weight": None,
                }
            )
            blocked_rows.append(blocked)
        return _blocked_output(
            policy,
            portfolio,
            post_issues,
            blocked_rows,
            reference_prices_supplied=reference_prices is not None,
            parsed_policy=parsed_policy,
            planning_snapshot=planning_snapshot,
            provenance=provenance,
            instrument_identities_supplied=instrument_identities is not None,
        )

    status = "NO_ACTION" if all(calculation["quantity_delta"] == 0 for calculation in calculations.values()) else "ADVISORY_SCENARIO"
    return {
        "schema_version": "1.0",
        "status": status,
        "recommendation_generated": True,
        "decision_as_of": policy["decisionAsOf"],
        "policy_source": parsed_policy.source,
        "policy_approval_status": (
            "USER_APPROVED_INPUT" if parsed_policy.source == "user_approved" else "ASSUMPTION_NOT_APPROVED"
        ),
        "policy_constraints": _policy_constraints_output(parsed_policy),
        "engine_safety_limits": dict(ENGINE_SAFETY_LIMITS),
        "planning_snapshot": _planning_snapshot_output(
            portfolio,
            policy,
            tickers=all_tickers,
            prices=prices,
            fx_required=fx_required,
            validation_status="PASS",
        ),
        "provenance": _provenance_output(
            portfolio,
            parsed_identities,
            all_tickers,
            validation_status="PASS",
        ),
        "reference_prices_supplied": reference_prices is not None,
        "instrument_identities_supplied": instrument_identities is not None,
        "execution_authorized": False,
        "orders_submitted": False,
        "requires_human_approval": True,
        "non_executable": True,
        "scope": {
            "valuation_scope": "listed_securities_sleeve_only",
            "base_currency": parsed_policy.base_currency,
            "cash": "out_of_scope_except_unallocated_scenario_proceeds",
            "tax": "ignored",
            "transaction_costs": "ignored",
            "self_financing": True,
            "default_quantity_step": "1",
            "fractional_quantity_steps_allowed": True,
            "exact_fractional_exit_allowed": True,
            "planning_value_basis": "quantity_times_base_currency_reference_price",
            "observed_value_basis": "normalized_snapshot_values_disclosed_separately",
            "max_fx_age_seconds": MAX_FX_AGE_SECONDS,
        },
        "validation": {"status": "PASS", "issues": [], "warnings": warnings},
        "allocations": allocations,
        "summary": {
            "observed_normalized_sleeve_value": {
                "currency": parsed_policy.base_currency,
                "amount": _decimal_text(observed_total_value),
            },
            "current_sleeve_value": {"currency": parsed_policy.base_currency, "amount": _decimal_text(total_value)},
            "gross_sell_value": {"currency": parsed_policy.base_currency, "amount": _decimal_text(gross_sell)},
            "gross_buy_value": {"currency": parsed_policy.base_currency, "amount": _decimal_text(gross_buy)},
            "unallocated_proceeds": {"currency": parsed_policy.base_currency, "amount": _decimal_text(available)},
            "residual_weight": _weight_text(residual_weight),
            "residual_weight_limit": _weight_text(residual_limit),
            "max_projected_target_deviation_weight": _weight_text(
                max(_decimal(row["target_deviation_weight"]) or Decimal(0) for row in allocations)
            ),
            "target_deviation_weight_limit": _weight_text(
                parsed_policy.max_target_deviation_weight
            ),
            "rounding_policy": "per_target_quantity_step_nearest_target_then_self_financing_priority",
        },
    }
