"""Fail-closed normalization for read-only portfolio analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import re
from typing import Any


SUPPORTED_CURRENCIES = {"KRW", "USD"}
SUPPORTED_MARKET_COUNTRIES = {"KR", "US"}
MAX_PORTFOLIO_RETRIEVAL_LAG_SECONDS = 300
MAX_VALUATION_SYNC_SKEW_SECONDS = 120
MAX_REFERENCE_PRICE_AGE_SECONDS = 4 * 24 * 60 * 60
MAX_DECISION_LAG_SECONDS = 15 * 60


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _market_value(market_value: Any) -> tuple[Decimal | None, str | None]:
    if not isinstance(market_value, dict):
        return None, None
    if market_value.get("amount") is None:
        return None, None
    return _decimal(market_value["amount"]), "amount"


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


def normalized_portfolio_integrity_issues(payload: dict[str, Any]) -> list[str]:
    """Recompute normalized-output invariants without treating them as authenticated provenance."""
    if not isinstance(payload, dict):
        return ["PORTFOLIO_ROOT_INVALID"]
    issues: list[str] = []
    metadata = payload.get("analysisMetadata") if isinstance(payload.get("analysisMetadata"), dict) else {}
    scope_policy = metadata.get("scopePolicy") if isinstance(metadata.get("scopePolicy"), dict) else {}
    normalizer = metadata.get("normalizer") if isinstance(metadata.get("normalizer"), dict) else {}
    validation = metadata.get("validation") if isinstance(metadata.get("validation"), dict) else {}
    if payload.get("schemaVersion") != "1.3":
        issues.append("SCHEMA_VERSION_MISMATCH")
    if metadata.get("baseCurrency") != "KRW" or metadata.get("valueCurrency") != "KRW":
        issues.append("VALUE_CURRENCY_MISMATCH")
    if metadata.get("valuationScope") != "listed_securities_sleeve_only" or metadata.get("cashIncluded") is not False:
        issues.append("VALUATION_SCOPE_MISMATCH")
    if metadata.get("decisionUse") != "research_only_listed_securities_sleeve_arithmetic":
        issues.append("DECISION_USE_MISMATCH")
    if metadata.get("pointInTimeCertified") is not False:
        issues.append("POINT_IN_TIME_CERTIFICATION_UNSUPPORTED")
    if scope_policy != {
        "basis": "operator_defined_current_mandate",
        "cash": "out_of_scope",
        "externalAssetsAndLiabilities": "out_of_scope",
        "tax": "out_of_scope",
        "transactionCosts": "out_of_scope",
    }:
        issues.append("SCOPE_POLICY_MISMATCH")
    if normalizer != {"name": "stocksnet.portfolio.normalize_portfolio", "version": "1.3"}:
        issues.append("NORMALIZER_IDENTITY_MISMATCH")
    if validation.get("status") != "PASS" or validation.get("issues") != []:
        issues.append("NORMALIZER_VALIDATION_NOT_PASS")

    portfolio_dt = _aware_datetime(metadata.get("portfolioAsOf"))
    retrieved_dt = _aware_datetime(metadata.get("retrievedAt"))
    decision_dt = _aware_datetime(metadata.get("decisionAsOf"))
    if portfolio_dt is None or retrieved_dt is None or decision_dt is None:
        issues.append("NORMALIZED_TIMESTAMPS_INVALID")
    else:
        retrieval_lag = (retrieved_dt - portfolio_dt).total_seconds()
        decision_lag = (decision_dt - retrieved_dt).total_seconds()
        snapshot_decision_lag = (decision_dt - portfolio_dt).total_seconds()
        if not 0 <= retrieval_lag <= MAX_PORTFOLIO_RETRIEVAL_LAG_SECONDS:
            issues.append("PORTFOLIO_RETRIEVAL_LAG_INVALID")
        if not 0 <= decision_lag <= MAX_DECISION_LAG_SECONDS or not 0 <= snapshot_decision_lag <= MAX_DECISION_LAG_SECONDS:
            issues.append("PORTFOLIO_DECISION_LAG_INVALID")

    holdings = payload.get("normalizedHoldings")
    if not isinstance(holdings, list) or not holdings:
        issues.append("NORMALIZED_HOLDINGS_INVALID")
        holdings = []
    total_payload = (
        payload.get("totals", {}).get("normalizedInvestedSleeve")
        if isinstance(payload.get("totals"), dict)
        else None
    )
    total_currency = total_payload.get("currency") if isinstance(total_payload, dict) else None
    total = _decimal(total_payload.get("amount")) if isinstance(total_payload, dict) else None
    if total_currency != "KRW" or total is None or total <= 0:
        issues.append("NORMALIZED_TOTAL_INVALID")

    normalized_sum = Decimal(0)
    weight_sum = Decimal(0)
    source_totals: dict[str, Decimal] = {}
    seen_tickers: set[str] = set()
    fx = metadata.get("fx") if isinstance(metadata.get("fx"), dict) else {}
    fx_rate = _decimal(fx.get("rate"))
    for index, holding in enumerate(holdings):
        if not isinstance(holding, dict):
            issues.append(f"NORMALIZED_HOLDING_INVALID:{index}")
            continue
        symbol = str(holding.get("symbol") or "").strip().upper()
        market_country = str(holding.get("marketCountry") or "").strip().upper()
        normalized_ticker = str(holding.get("normalizedTicker") or "").strip().upper()
        expected_ticker = f"{symbol}.US" if market_country == "US" else f"{symbol}.KO" if market_country == "KR" else ""
        if not symbol or "." in symbol or not expected_ticker or normalized_ticker != expected_ticker:
            issues.append(f"NORMALIZED_TICKER_INVALID:{index}")
        elif market_country == "KR" and not re.fullmatch(r"\d{6}", symbol):
            issues.append(f"NORMALIZED_TICKER_INVALID:{index}")
        elif market_country == "US" and not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", symbol):
            issues.append(f"NORMALIZED_TICKER_INVALID:{index}")
        elif normalized_ticker in seen_tickers:
            issues.append(f"NORMALIZED_TICKER_DUPLICATE:{index}")
        seen_tickers.add(normalized_ticker)

        source_value = holding.get("sourceValue") if isinstance(holding.get("sourceValue"), dict) else {}
        normalized_value = holding.get("normalizedValue") if isinstance(holding.get("normalizedValue"), dict) else {}
        source_currency = str(source_value.get("currency") or "").strip().upper()
        source_amount = _decimal(source_value.get("amount"))
        normalized_amount = _decimal(normalized_value.get("amount"))
        quantity = _decimal(holding.get("quantity"))
        weight = _decimal(holding.get("investedSleeveWeight"))
        expected_currency = "USD" if market_country == "US" else "KRW" if market_country == "KR" else ""
        if source_value.get("sourceField") != "amount" or source_currency != expected_currency:
            issues.append(f"SOURCE_VALUE_POLICY_INVALID:{index}")
        if source_amount is None or source_amount < 0 or normalized_amount is None or normalized_amount < 0:
            issues.append(f"HOLDING_AMOUNT_INVALID:{index}")
            continue
        if normalized_value.get("currency") != "KRW":
            issues.append(f"NORMALIZED_HOLDING_CURRENCY_INVALID:{index}")
        if holding.get("quantity") is not None and (quantity is None or quantity < 0):
            issues.append(f"NORMALIZED_QUANTITY_INVALID:{index}")
        reference_price = holding.get("referencePrice")
        if reference_price is not None:
            if not isinstance(reference_price, dict):
                issues.append(f"NORMALIZED_REFERENCE_PRICE_INVALID:{index}")
            else:
                reference_amount = _decimal(reference_price.get("amount"))
                reference_as_of = reference_price.get("asOf")
                if reference_amount is None or reference_amount <= 0:
                    issues.append(f"NORMALIZED_REFERENCE_PRICE_INVALID:{index}")
                if reference_price.get("currency") != expected_currency:
                    issues.append(f"NORMALIZED_REFERENCE_PRICE_CURRENCY_INVALID:{index}")
                if not str(reference_price.get("source") or "").strip():
                    issues.append(f"NORMALIZED_REFERENCE_PRICE_SOURCE_INVALID:{index}")
                reference_dt = _aware_datetime(reference_as_of)
                if reference_dt is None or reference_as_of != holding.get("referencePriceAsOf"):
                    issues.append(f"NORMALIZED_REFERENCE_PRICE_TIMESTAMP_INVALID:{index}")
                elif decision_dt is not None and reference_dt > decision_dt:
                    issues.append(f"NORMALIZED_REFERENCE_PRICE_FUTURE:{index}")
                elif portfolio_dt is not None:
                    relative_age = (portfolio_dt - reference_dt).total_seconds()
                    if relative_age < -MAX_VALUATION_SYNC_SKEW_SECONDS:
                        issues.append(f"NORMALIZED_REFERENCE_PRICE_AFTER_PORTFOLIO:{index}")
                    elif relative_age > MAX_REFERENCE_PRICE_AGE_SECONDS:
                        issues.append(f"NORMALIZED_REFERENCE_PRICE_STALE:{index}")
        expected_amount = source_amount if source_currency == "KRW" else source_amount * fx_rate if fx_rate else None
        if expected_amount is None or normalized_amount != expected_amount:
            issues.append(f"NORMALIZED_HOLDING_AMOUNT_MISMATCH:{index}")
        if weight is None or weight < 0:
            issues.append(f"NORMALIZED_WEIGHT_INVALID:{index}")
        else:
            weight_sum += weight
            if total is not None and total > 0:
                expected_weight = (normalized_amount / total).quantize(
                    Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN
                )
                if weight != expected_weight:
                    issues.append(f"NORMALIZED_WEIGHT_MISMATCH:{index}")
        normalized_sum += normalized_amount
        source_totals[source_currency] = source_totals.get(source_currency, Decimal(0)) + source_amount

    if total is not None and normalized_sum != total:
        issues.append("NORMALIZED_TOTAL_MISMATCH")
    weight_tolerance = Decimal("0.000000000001") * max(1, len(holdings))
    if holdings and abs(weight_sum - Decimal(1)) > weight_tolerance:
        issues.append("NORMALIZED_WEIGHT_SUM_MISMATCH")

    calculated_payload = payload.get("totals", {}).get("calculatedByCurrency", []) if isinstance(payload.get("totals"), dict) else []
    reported_payload = payload.get("totals", {}).get("reportedByCurrency", []) if isinstance(payload.get("totals"), dict) else []
    calculated_totals: dict[str, Decimal] = {}
    reported_totals: dict[str, Decimal] = {}
    if not isinstance(calculated_payload, list) or not isinstance(reported_payload, list):
        issues.append("SOURCE_TOTALS_INVALID")
    else:
        for item in calculated_payload:
            if not isinstance(item, dict) or _decimal(item.get("amount")) is None:
                issues.append("CALCULATED_SOURCE_TOTAL_INVALID")
                continue
            currency = str(item.get("currency") or "").strip().upper()
            if currency in calculated_totals:
                issues.append("CALCULATED_SOURCE_TOTAL_DUPLICATE")
            calculated_totals[currency] = _decimal(item.get("amount"))
        for item in reported_payload:
            if not isinstance(item, dict) or _decimal(item.get("amount")) is None or item.get("sourceField") != "amount":
                issues.append("REPORTED_SOURCE_TOTAL_INVALID")
                continue
            currency = str(item.get("currency") or "").strip().upper()
            if currency in reported_totals:
                issues.append("REPORTED_SOURCE_TOTAL_DUPLICATE")
            reported_totals[currency] = _decimal(item.get("amount"))
    if calculated_totals != source_totals or reported_totals != source_totals:
        issues.append("SOURCE_TOTALS_MISMATCH")
    if metadata.get("sourceCurrencies") != sorted(source_totals):
        issues.append("SOURCE_CURRENCIES_MISMATCH")

    if "USD" in source_totals:
        fx_dt = _aware_datetime(fx.get("asOf"))
        if fx.get("pair") != "USD/KRW" or fx_rate is None or fx_rate <= 0 or not str(fx.get("source") or "").strip():
            issues.append("FX_METADATA_INVALID")
        elif fx_dt is None or portfolio_dt is None or decision_dt is None:
            issues.append("FX_TIMESTAMP_INVALID")
        elif fx_dt > decision_dt or abs((fx_dt - portfolio_dt).total_seconds()) > MAX_VALUATION_SYNC_SKEW_SECONDS:
            issues.append("FX_TIMESTAMP_OUT_OF_POLICY")

    return list(dict.fromkeys(issues))


def normalize_portfolio(
    payload: dict[str, Any],
    *,
    usdkrw: str | int | float | Decimal | None = None,
    fx_as_of: str | None = None,
    fx_source: str | None = None,
    portfolio_as_of: str | None = None,
    retrieved_at: str | None = None,
    decision_as_of: str | None = None,
    base_currency: str = "KRW",
) -> dict[str, Any]:
    """Normalize a Toss holdings payload without deriving trades or target weights."""
    issues: list[dict[str, Any]] = []
    base_currency = base_currency.strip().upper()
    if base_currency != "KRW":
        issues.append({
            "code": "UNSUPPORTED_BASE_CURRENCY",
            "path": "analysisMetadata.baseCurrency",
            "message": f"Only KRW is currently supported as the valuation currency; received {base_currency or 'empty' }.",
        })

    decision_dt = _aware_datetime(decision_as_of)
    if decision_dt is None:
        issues.append({
            "code": "DECISION_AS_OF_REQUIRED",
            "path": "analysisMetadata.decisionAsOf",
            "message": "A timezone-aware ISO-8601 decision timestamp is required.",
        })
    portfolio_dt = _aware_datetime(portfolio_as_of)
    if portfolio_dt is None:
        issues.append({
            "code": "PORTFOLIO_AS_OF_REQUIRED",
            "path": "analysisMetadata.portfolioAsOf",
            "message": "A timezone-aware ISO-8601 portfolio snapshot timestamp is required.",
        })
    elif decision_dt is not None and portfolio_dt > decision_dt:
        issues.append({
            "code": "FUTURE_PORTFOLIO_SNAPSHOT",
            "path": "analysisMetadata.portfolioAsOf",
            "message": "Portfolio snapshot time cannot be after the decision time.",
        })
    retrieved_dt = _aware_datetime(retrieved_at)
    if retrieved_dt is None:
        issues.append({
            "code": "RETRIEVED_AT_REQUIRED",
            "path": "analysisMetadata.retrievedAt",
            "message": "A timezone-aware timestamp for local payload retrieval is required.",
        })
    else:
        if decision_dt is not None and retrieved_dt > decision_dt:
            issues.append({
                "code": "FUTURE_RETRIEVAL",
                "path": "analysisMetadata.retrievedAt",
                "message": "Payload retrieval time cannot be after the decision time.",
            })
        if portfolio_dt is not None:
            retrieval_lag = (retrieved_dt - portfolio_dt).total_seconds()
            if retrieval_lag < 0:
                issues.append({
                    "code": "RETRIEVAL_BEFORE_PORTFOLIO_SNAPSHOT",
                    "path": "analysisMetadata.retrievedAt",
                    "message": "Payload retrieval time cannot precede the portfolio snapshot time.",
                })
            elif retrieval_lag > MAX_PORTFOLIO_RETRIEVAL_LAG_SECONDS:
                issues.append({
                    "code": "PORTFOLIO_RETRIEVAL_LAG_EXCEEDED",
                    "path": "analysisMetadata.retrievedAt",
                    "message": (
                        "Portfolio payload retrieval lag exceeds the fixed "
                        f"{MAX_PORTFOLIO_RETRIEVAL_LAG_SECONDS}-second limit."
                    ),
                })
        if decision_dt is not None:
            decision_lag = (decision_dt - retrieved_dt).total_seconds()
            if decision_lag > MAX_DECISION_LAG_SECONDS:
                issues.append({
                    "code": "PORTFOLIO_DECISION_LAG_EXCEEDED",
                    "path": "analysisMetadata.decisionAsOf",
                    "message": (
                        "Decision time is more than the fixed "
                        f"{MAX_DECISION_LAG_SECONDS} seconds after portfolio retrieval."
                    ),
                })
    if portfolio_dt is not None and decision_dt is not None:
        snapshot_decision_lag = (decision_dt - portfolio_dt).total_seconds()
        if snapshot_decision_lag > MAX_DECISION_LAG_SECONDS:
            issues.append({
                "code": "PORTFOLIO_SNAPSHOT_DECISION_LAG_EXCEEDED",
                "path": "analysisMetadata.decisionAsOf",
                "message": (
                    "Decision time is more than the fixed "
                    f"{MAX_DECISION_LAG_SECONDS} seconds after the portfolio snapshot."
                ),
            })

    fx_rate = _decimal(usdkrw)
    if usdkrw is not None and (fx_rate is None or fx_rate <= 0):
        issues.append({
            "code": "INVALID_FX_RATE",
            "path": "analysisMetadata.fx.rate",
            "message": "USD/KRW must be a finite positive number.",
        })
        fx_rate = None
    fx_dt = _aware_datetime(fx_as_of)
    if fx_as_of and fx_dt is None:
        issues.append({
            "code": "INVALID_FX_AS_OF",
            "path": "analysisMetadata.fx.asOf",
            "message": "FX as-of must be a timezone-aware ISO-8601 timestamp.",
        })
    elif fx_dt is not None and decision_dt is not None and fx_dt > decision_dt:
        issues.append({
            "code": "FUTURE_FX_RATE",
            "path": "analysisMetadata.fx.asOf",
            "message": "FX as-of cannot be after the decision time.",
        })
    if fx_dt is not None and portfolio_dt is not None:
        fx_skew = abs((fx_dt - portfolio_dt).total_seconds())
        if fx_skew > MAX_VALUATION_SYNC_SKEW_SECONDS:
            issues.append({
                "code": "FX_PORTFOLIO_SKEW_EXCEEDED",
                "path": "analysisMetadata.fx.asOf",
                "message": (
                    "FX and portfolio snapshot timestamps differ by more than the fixed "
                    f"{MAX_VALUATION_SYNC_SKEW_SECONDS}-second limit."
                ),
            })
    if fx_rate is not None and not fx_as_of:
        issues.append({
            "code": "FX_AS_OF_REQUIRED",
            "path": "analysisMetadata.fx.asOf",
            "message": "An explicit FX as-of is required whenever USD/KRW is supplied.",
        })
    if fx_rate is not None and not str(fx_source or "").strip():
        issues.append({
            "code": "FX_SOURCE_REQUIRED",
            "path": "analysisMetadata.fx.source",
            "message": "An explicit FX provider or source label is required whenever USD/KRW is supplied.",
        })

    holdings_data: Any = payload.get("holdings")
    if not isinstance(holdings_data, dict):
        holdings_data = payload.get("result")
    if not isinstance(holdings_data, dict) and isinstance(payload.get("items"), list):
        holdings_data = payload
    if not isinstance(holdings_data, dict):
        holdings_data = {}
        issues.append({
            "code": "HOLDINGS_MISSING",
            "path": "holdings",
            "message": "A Toss holdings object was not found.",
        })

    items = holdings_data.get("items")
    if not isinstance(items, list):
        items = []
        issues.append({
            "code": "HOLDING_ITEMS_MISSING",
            "path": "holdings.items",
            "message": "holdings.items must be an array.",
        })

    price_by_symbol: dict[str, dict[str, Any]] = {}
    prices = payload.get("prices")
    if isinstance(prices, dict):
        prices = prices.get("items", prices.get("result"))
    if isinstance(prices, list):
        for price in prices:
            if not isinstance(price, dict):
                continue
            symbol = price.get("symbol")
            if isinstance(symbol, str):
                price_by_symbol[symbol.strip().upper()] = price

    normalized_holdings: list[dict[str, Any]] = []
    calculated_by_currency: dict[str, Decimal] = {}
    seen_instruments: set[tuple[str, str]] = set()
    usd_present = False
    for index, item in enumerate(items):
        path = f"holdings.items[{index}]"
        if not isinstance(item, dict):
            issues.append({
                "code": "INVALID_HOLDING",
                "path": path,
                "message": "Each holding must be an object.",
            })
            continue

        symbol = item.get("symbol").strip().upper() if isinstance(item.get("symbol"), str) else None
        if not symbol:
            issues.append({
                "code": "HOLDING_SYMBOL_MISSING",
                "path": f"{path}.symbol",
                "message": "A holding symbol is required for traceable normalization.",
            })
        market_country = item.get("marketCountry")
        market_country = market_country.strip().upper() if isinstance(market_country, str) else ""
        if market_country not in SUPPORTED_MARKET_COUNTRIES:
            issues.append({
                "code": "HOLDING_MARKET_COUNTRY_MISSING_OR_UNSUPPORTED",
                "path": f"{path}.marketCountry",
                "message": f"Holding marketCountry must be KR or US; received {market_country or 'missing'}.",
            })
        if symbol and "." in symbol:
            issues.append({
                "code": "HOLDING_SYMBOL_ALREADY_SUFFIXED",
                "path": f"{path}.symbol",
                "message": "Holding symbol must be an unsuffixed market-native identifier.",
            })
        if symbol and market_country == "KR" and not re.fullmatch(r"\d{6}", symbol):
            issues.append({
                "code": "INVALID_KR_SYMBOL",
                "path": f"{path}.symbol",
                "message": "KR holding symbols must contain exactly six digits.",
            })
        if symbol and market_country == "US" and not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", symbol.upper()):
            issues.append({
                "code": "INVALID_US_SYMBOL",
                "path": f"{path}.symbol",
                "message": "US holding symbols must be unsuffixed exchange symbols.",
            })
        instrument_key = (market_country, symbol or "")
        if symbol and market_country in SUPPORTED_MARKET_COUNTRIES:
            if instrument_key in seen_instruments:
                issues.append({
                    "code": "DUPLICATE_HOLDING_INSTRUMENT",
                    "path": path,
                    "message": f"Duplicate holding identity {market_country}:{symbol} must be aggregated upstream.",
                })
            seen_instruments.add(instrument_key)
        price_record = price_by_symbol.get(symbol or "", {})
        price_as_of = (
            price_record.get("timestamp") or price_record.get("asOf") or price_record.get("as_of")
            if isinstance(price_record, dict)
            else None
        )
        price_dt = _aware_datetime(price_as_of)
        if price_dt is None:
            issues.append({
                "code": "PRICE_AS_OF_REQUIRED",
                "path": f"{path}.referencePriceAsOf",
                "message": "Every holding requires a matching timezone-aware source price timestamp.",
            })
        elif decision_dt is not None and price_dt > decision_dt:
            issues.append({
                "code": "FUTURE_PRICE",
                "path": f"{path}.referencePriceAsOf",
                "message": "A source price timestamp cannot be after the decision time.",
            })
        elif portfolio_dt is not None:
            relative_age = (portfolio_dt - price_dt).total_seconds()
            if relative_age < -MAX_VALUATION_SYNC_SKEW_SECONDS:
                issues.append({
                    "code": "REFERENCE_PRICE_AFTER_PORTFOLIO_SKEW",
                    "path": f"{path}.referencePriceAsOf",
                    "message": (
                        "A reference price cannot be more than the fixed "
                        f"{MAX_VALUATION_SYNC_SKEW_SECONDS} seconds after the portfolio snapshot."
                    ),
                })
            elif relative_age > MAX_REFERENCE_PRICE_AGE_SECONDS:
                issues.append({
                    "code": "STALE_REFERENCE_PRICE",
                    "path": f"{path}.referencePriceAsOf",
                    "message": (
                        "A reference price cannot be more than the fixed "
                        f"{MAX_REFERENCE_PRICE_AGE_SECONDS} seconds older than the portfolio snapshot."
                    ),
                })
        currency = item.get("currency")
        currency = currency.strip().upper() if isinstance(currency, str) else ""
        if currency not in SUPPORTED_CURRENCIES:
            issues.append({
                "code": "UNSUPPORTED_CURRENCY",
                "path": f"{path}.currency",
                "message": f"Only KRW and USD are supported; received {currency or 'missing'}.",
            })
        elif market_country == "KR" and currency != "KRW":
            issues.append({
                "code": "MARKET_CURRENCY_MISMATCH",
                "path": f"{path}.currency",
                "message": "KR holdings must be denominated in KRW.",
            })
        elif market_country == "US" and currency != "USD":
            issues.append({
                "code": "MARKET_CURRENCY_MISMATCH",
                "path": f"{path}.currency",
                "message": "US holdings must be denominated in USD.",
            })
        if currency == "USD":
            usd_present = True

        quantity = _decimal(item.get("quantity"))
        if item.get("quantity") is not None and (quantity is None or quantity < 0):
            issues.append({
                "code": "HOLDING_QUANTITY_INVALID",
                "path": f"{path}.quantity",
                "message": "Holding quantity must be a finite non-negative number when supplied.",
            })
            quantity = None

        raw_reference_price = price_record.get("lastPrice") if isinstance(price_record, dict) else None
        raw_reference_currency = price_record.get("currency") if isinstance(price_record, dict) else None
        reference_price = _decimal(raw_reference_price)
        reference_currency = (
            raw_reference_currency.strip().upper()
            if isinstance(raw_reference_currency, str)
            else ""
        )
        if raw_reference_price is None:
            issues.append({
                "code": "REFERENCE_PRICE_REQUIRED",
                "path": f"{path}.referencePrice.amount",
                "message": "A matching /prices record with lastPrice is required for planning provenance.",
            })
        elif reference_price is None or reference_price <= 0:
            issues.append({
                "code": "REFERENCE_PRICE_INVALID",
                "path": f"{path}.referencePrice.amount",
                "message": "A supplied reference price must be a finite positive number.",
            })
            reference_price = None
        if not reference_currency:
            issues.append({
                "code": "REFERENCE_PRICE_CURRENCY_REQUIRED",
                "path": f"{path}.referencePrice.currency",
                "message": "A matching /prices record with an explicit currency is required.",
            })
            reference_price = None
        elif reference_price is not None and reference_currency != currency:
            issues.append({
                "code": "REFERENCE_PRICE_CURRENCY_MISMATCH",
                "path": f"{path}.referencePrice.currency",
                "message": "Reference-price currency must match the holding currency.",
            })
            reference_price = None

        amount, source_field = _market_value(item.get("marketValue"))
        if amount is None:
            issues.append({
                "code": "HOLDING_VALUE_MISSING_OR_INVALID",
                "path": f"{path}.marketValue",
                "message": "A finite pre-cost marketValue.amount is required by the current scope policy.",
            })
        elif amount < 0:
            issues.append({
                "code": "NEGATIVE_HOLDING_VALUE",
                "path": f"{path}.marketValue.{source_field}",
                "message": "Holding market value cannot be negative.",
            })

        normalized_amount: Decimal | None = None
        if amount is not None and amount >= 0 and currency == "KRW" and base_currency == "KRW":
            normalized_amount = amount
        elif amount is not None and amount >= 0 and currency == "USD" and base_currency == "KRW" and fx_rate is not None:
            normalized_amount = amount * fx_rate

        holding_output: dict[str, Any] = {
            "symbol": symbol,
            "marketCountry": market_country or None,
            "normalizedTicker": (
                f"{symbol}.US" if symbol and market_country == "US" else f"{symbol}.KO" if symbol and market_country == "KR" else None
            ),
            "sourceValue": {
                "currency": currency or None,
                "amount": _decimal_text(amount) if amount is not None else None,
                "sourceField": source_field,
            },
            "normalizedValue": {
                "currency": base_currency,
                "amount": _decimal_text(normalized_amount) if normalized_amount is not None else None,
            },
            "quantity": _decimal_text(quantity) if quantity is not None else None,
            "investedSleeveWeight": None,
        }
        if price_as_of:
            holding_output["referencePriceAsOf"] = price_as_of
        if reference_price is not None and price_as_of:
            holding_output["referencePrice"] = {
                "currency": reference_currency,
                "amount": _decimal_text(reference_price),
                "asOf": price_as_of,
                "source": "toss_prices",
            }
        normalized_holdings.append(holding_output)
        if amount is not None and amount >= 0 and currency in SUPPORTED_CURRENCIES:
            calculated_by_currency[currency] = calculated_by_currency.get(currency, Decimal(0)) + amount

    reported_by_currency: dict[str, Decimal] = {}
    reported_market_value = holdings_data.get("marketValue")
    reported_field: str | None = None
    if isinstance(reported_market_value, dict):
        reported_field = "amount"
        reported_values = reported_market_value.get(reported_field)
    else:
        reported_values = None
    if not isinstance(reported_values, dict):
        issues.append({
            "code": "REPORTED_TOTALS_MISSING",
            "path": "holdings.marketValue",
            "message": "Reported per-currency market value totals are required.",
        })
    else:
        for raw_currency, raw_amount in reported_values.items():
            currency = str(raw_currency).strip().upper()
            amount = _decimal(raw_amount)
            if currency not in SUPPORTED_CURRENCIES:
                issues.append({
                    "code": "UNSUPPORTED_TOTAL_CURRENCY",
                    "path": f"holdings.marketValue.{reported_field}.{raw_currency}",
                    "message": f"Only KRW and USD reported totals are supported; received {currency or 'missing'}.",
                })
                continue
            if currency == "USD" and amount is not None and amount != 0:
                usd_present = True
            if amount is None:
                issues.append({
                    "code": "REPORTED_TOTAL_INVALID",
                    "path": f"holdings.marketValue.{reported_field}.{raw_currency}",
                    "message": "Reported currency total must be a finite number.",
                })
                continue
            if amount < 0:
                issues.append({
                    "code": "NEGATIVE_REPORTED_TOTAL",
                    "path": f"holdings.marketValue.{reported_field}.{raw_currency}",
                    "message": "Reported currency total cannot be negative.",
                })
                continue
            if currency in reported_by_currency:
                issues.append({
                    "code": "DUPLICATE_REPORTED_CURRENCY",
                    "path": f"holdings.marketValue.{reported_field}.{raw_currency}",
                    "message": f"Reported totals contain duplicate {currency} currency keys.",
                })
            reported_by_currency[currency] = amount

    for currency in sorted(set(calculated_by_currency) | set(reported_by_currency)):
        calculated = calculated_by_currency.get(currency)
        reported = reported_by_currency.get(currency)
        if calculated is None or reported is None or calculated != reported:
            issues.append({
                "code": "CURRENCY_TOTAL_MISMATCH",
                "path": f"holdings.marketValue.{reported_field or 'amount'}.{currency.lower()}",
                "message": f"{currency} reported total does not equal the sum of holding values.",
                "reported": _decimal_text(reported) if reported is not None else None,
                "calculated": _decimal_text(calculated) if calculated is not None else None,
            })

    if usd_present and fx_rate is None:
        issues.append({
            "code": "FX_RATE_REQUIRED",
            "path": "analysisMetadata.fx.rate",
            "message": "An explicit USD/KRW rate is required to normalize a USD holding or non-zero USD total.",
        })
    if usd_present and not fx_as_of:
        issues.append({
            "code": "FX_AS_OF_REQUIRED",
            "path": "analysisMetadata.fx.asOf",
            "message": "An explicit FX as-of is required to normalize USD values.",
        })
    if usd_present and not str(fx_source or "").strip():
        issues.append({
            "code": "FX_SOURCE_REQUIRED",
            "path": "analysisMetadata.fx.source",
            "message": "An explicit FX provider or source label is required to normalize USD values.",
        })

    unique_issues: list[dict[str, Any]] = []
    seen_issues: set[tuple[str, str]] = set()
    for issue in issues:
        key = (issue["code"], issue["path"])
        if key not in seen_issues:
            unique_issues.append(issue)
            seen_issues.add(key)
    issues = unique_issues

    validation_status = "FAIL" if issues else "PASS"
    normalized_total: Decimal | None = None
    if validation_status == "PASS":
        normalized_total = sum(
            (Decimal(holding["normalizedValue"]["amount"]) for holding in normalized_holdings),
            Decimal(0),
        )
        if normalized_total <= 0:
            issues.append({
                "code": "ZERO_INVESTED_TOTAL",
                "path": "totals.normalizedInvestedSleeve",
                "message": "Invested-sleeve total must be positive before weights can be calculated.",
            })
            validation_status = "FAIL"
            normalized_total = None
        else:
            for holding in normalized_holdings:
                amount = Decimal(holding["normalizedValue"]["amount"])
                weight = (amount / normalized_total).quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN)
                holding["investedSleeveWeight"] = _decimal_text(weight)

    metadata: dict[str, Any] = {
        "baseCurrency": base_currency,
        "valueCurrency": base_currency,
        "sourceCurrencies": sorted(set(calculated_by_currency) | set(reported_by_currency)),
        "valuationScope": "listed_securities_sleeve_only",
        "cashIncluded": False,
        "scopePolicy": {
            "basis": "operator_defined_current_mandate",
            "cash": "out_of_scope",
            "externalAssetsAndLiabilities": "out_of_scope",
            "tax": "out_of_scope",
            "transactionCosts": "out_of_scope",
        },
        "portfolioAsOf": portfolio_as_of,
        "retrievedAt": retrieved_at,
        "decisionAsOf": decision_as_of,
        "pointInTimeCertified": False,
        "decisionUse": "research_only_listed_securities_sleeve_arithmetic",
        "normalizer": {
            "name": "stocksnet.portfolio.normalize_portfolio",
            "version": "1.3",
        },
        "marketValueTimestampBasis": "operator_supplied_portfolio_as_of",
        "referencePricesUsedForValuation": False,
        "temporalPolicy": {
            "maxPortfolioRetrievalLagSeconds": MAX_PORTFOLIO_RETRIEVAL_LAG_SECONDS,
            "maxValuationSyncSkewSeconds": MAX_VALUATION_SYNC_SKEW_SECONDS,
            "maxReferencePriceAgeSeconds": MAX_REFERENCE_PRICE_AGE_SECONDS,
            "maxDecisionLagSeconds": MAX_DECISION_LAG_SECONDS,
        },
        "fx": {
            "pair": "USD/KRW",
            "rate": _decimal_text(fx_rate) if fx_rate is not None else None,
            "asOf": fx_as_of,
            "source": str(fx_source).strip() if fx_source else None,
            "inputPolicy": "explicit_input_only",
        },
        "validation": {"status": validation_status, "issues": issues},
    }
    price_as_of_by_symbol = {
        symbol: timestamp
        for symbol, price in price_by_symbol.items()
        if isinstance(price, dict)
        for timestamp in [price.get("timestamp") or price.get("asOf") or price.get("as_of")]
        if isinstance(timestamp, str)
    }
    if price_as_of_by_symbol:
        metadata["referencePriceAsOf"] = dict(sorted(price_as_of_by_symbol.items()))

    return {
        "schemaVersion": "1.3",
        "analysisMetadata": metadata,
        "normalizedHoldings": normalized_holdings,
        "totals": {
            "reportedByCurrency": [
                {"currency": currency, "amount": _decimal_text(amount), "sourceField": reported_field}
                for currency, amount in sorted(reported_by_currency.items())
            ],
            "calculatedByCurrency": [
                {"currency": currency, "amount": _decimal_text(amount)}
                for currency, amount in sorted(calculated_by_currency.items())
            ],
            "normalizedInvestedSleeve": {
                "currency": base_currency,
                "amount": _decimal_text(normalized_total) if normalized_total is not None else None,
            },
        },
    }
