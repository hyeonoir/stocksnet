"""Structured, read-only investment advisory primitives.

This module intentionally keeps the first advisory layer deterministic. It
does not place orders and does not call LLMs. Agent/subagent workers can feed
or review the same evidence packets later, but final decisions should continue
to pass through this structured risk gate.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, time
from math import sqrt
from statistics import stdev
from typing import Any


STANCE_SCORES = {"bullish": 1.0, "neutral": 0.0, "bearish": -1.0}


@dataclass
class EvidencePacket:
    agent: str
    stance: str
    confidence: float
    key_evidence: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    missing_data: list[str] = field(default_factory=list)
    do_not_use_claims: list[str] = field(default_factory=list)
    recommended_weight_impact: float = 0.0
    constraints: dict[str, Any] = field(default_factory=dict)


@dataclass
class PortfolioDecision:
    ticker: str
    rating: str
    action: str
    decision_status: str
    position_delta_pct: float | None
    max_position_pct: float | None
    time_horizon: str
    entry_plan: str
    risk_controls: dict[str, Any]
    confidence: str
    research_signal_score: float
    actionability_reasons: list[str]
    requires_human_approval: bool
    rationale: str
    generated_at: str
    packets: list[EvidencePacket]
    source_status: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _items(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("result", "items", "data", "articles", "candles", "observations", "documents"):
            nested = value.get(key)
            if isinstance(nested, list):
                return nested
    return []


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, dict):
        for key in ("amount", "amountAfterCost", "value"):
            parsed = _number(value.get(key))
            if parsed is not None:
                return parsed
        return None
    try:
        return float(str(value).replace(",", "").replace("%", ""))
    except ValueError:
        return None


def _nested(data: Any, *path: str) -> Any:
    current = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _row_is_at_or_before(row: dict[str, Any], as_of: Any) -> bool:
    if not as_of:
        return True
    row_timestamp = str(row.get("date") or row.get("datetime") or row.get("timestamp") or row.get("period") or "")
    as_of_timestamp = str(as_of)
    if not row_timestamp or not as_of_timestamp:
        return False
    try:
        if len(row_timestamp) == 10:
            row_dt = datetime.combine(datetime.fromisoformat(row_timestamp).date(), time.max, tzinfo=UTC)
        else:
            row_dt = datetime.fromisoformat(row_timestamp.replace("Z", "+00:00"))
        if len(as_of_timestamp) == 10:
            as_of_dt = datetime.combine(datetime.fromisoformat(as_of_timestamp).date(), time.max, tzinfo=UTC)
        else:
            as_of_dt = datetime.fromisoformat(as_of_timestamp.replace("Z", "+00:00"))
    except ValueError:
        return False
    if row_dt.tzinfo is None or row_dt.utcoffset() is None or as_of_dt.tzinfo is None or as_of_dt.utcoffset() is None:
        return False
    return row_dt.astimezone(UTC) <= as_of_dt.astimezone(UTC)


def _latest_dated_row(payload: Any, as_of: Any = None) -> dict[str, Any] | None:
    rows = [row for row in _items(payload) if isinstance(row, dict)]
    rows = [row for row in rows if _row_is_at_or_before(row, as_of)]
    dated_rows = [
        (str(row.get("date") or row.get("datetime") or row.get("timestamp") or row.get("period") or ""), row)
        for row in rows
    ]
    dated_rows = [item for item in dated_rows if item[0]]
    if dated_rows:
        return max(dated_rows, key=lambda item: item[0])[1]
    return rows[-1] if len(rows) == 1 else None


def _eod_rows(dossier: dict[str, Any]) -> list[dict[str, Any]]:
    rows = _items(_nested(dossier, "price", "eod"))
    as_of = _nested(dossier, "metadata", "to")
    clean_rows = [
        row
        for row in rows
        if isinstance(row, dict)
        and _row_is_at_or_before(row, as_of)
        and _number(row.get("adjusted_close") or row.get("close")) is not None
    ]
    return sorted(clean_rows, key=lambda row: str(row.get("date") or row.get("datetime") or ""))


def _holding_for(ticker: str, portfolio: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(portfolio, dict) or not portfolio:
        return None
    ticker_root = ticker.split(".")[0].upper()
    holdings_payload = _nested(portfolio, "holdings", "items") or _nested(portfolio, "holdings")
    if not holdings_payload:
        holdings_payload = portfolio.get("normalizedHoldings")
    holdings = _items(holdings_payload or portfolio)
    for item in holdings:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").upper()
        if symbol in {ticker.upper(), ticker_root}:
            return item
    return None


def _issuer_aliases(dossier: dict[str, Any]) -> list[str]:
    general = _nested(dossier, "fundamentals", "General")
    candidates = [
        _nested(dossier, "metadata", "name"),
        _nested(dossier, "metadata", "company_name"),
        general.get("Name") if isinstance(general, dict) else None,
    ]
    return list(dict.fromkeys(str(value).strip() for value in candidates if value and len(str(value).strip()) >= 3))


def data_quality_packet(ticker: str, dossier: dict[str, Any], portfolio: dict[str, Any] | None = None) -> EvidencePacket:
    evidence: list[str] = []
    missing: list[str] = []
    blocked: list[str] = []
    do_not_use: list[str] = []

    metadata_ticker = str(_nested(dossier, "metadata", "ticker") or "").upper()
    if metadata_ticker and metadata_ticker != ticker.upper():
        blocked.append(f"Dossier ticker mismatch: expected {ticker}, got {metadata_ticker}.")

    rows = _eod_rows(dossier)
    if rows:
        latest = rows[-1]
        evidence.append(f"EOD history available: {len(rows)} rows, latest date {latest.get('date') or latest.get('datetime')}.")
    else:
        missing.append("EOD OHLCV history is missing or empty.")

    quote = _nested(dossier, "price", "quote")
    close = _number(_nested(quote, "close") if isinstance(quote, dict) else None)
    if close is not None:
        evidence.append(f"Quote close available: {close:.2f}.")
    else:
        missing.append("Quote close is missing.")

    if not isinstance(dossier.get("fundamentals"), dict) or not dossier["fundamentals"]:
        missing.append("Fundamentals payload is missing or empty.")
    else:
        evidence.append("Fundamentals payload is present.")

    retrieved_at = _nested(dossier, "metadata", "retrieved_at")
    decision_date = _nested(dossier, "metadata", "to")
    point_in_time_certified = _nested(dossier, "metadata", "point_in_time_certified") is True
    if (
        retrieved_at
        and decision_date
        and not _row_is_at_or_before({"timestamp": retrieved_at}, decision_date)
        and not point_in_time_certified
    ):
        blocked.append("Historical dossier is not point-in-time certified for the requested decision date.")
        do_not_use.append("Do not use current quotes, revised macro data, or current fundamentals in historical replay.")
    elif not retrieved_at:
        missing.append("Dossier retrieval timestamp is missing; historical point-in-time claims are unsupported.")

    if portfolio:
        if not isinstance(portfolio, dict):
            blocked.append("Portfolio payload root must be a JSON object.")
            do_not_use.append("Do not use malformed portfolio input for exposure or sizing claims.")
        else:
            holding = _holding_for(ticker, portfolio)
            if holding:
                evidence.append(
                    f"Portfolio holding found: quantity={holding.get('quantity')}, "
                    f"avg={holding.get('averagePurchasePrice')}."
                )
            else:
                evidence.append("No current portfolio holding found for ticker.")
            portfolio_metadata = (
                portfolio.get("analysisMetadata") if isinstance(portfolio.get("analysisMetadata"), dict) else {}
            )
            portfolio_decision_as_of = portfolio_metadata.get("decisionAsOf")
            if (
                decision_date
                and portfolio_decision_as_of
                and not _row_is_at_or_before({"timestamp": portfolio_decision_as_of}, decision_date)
            ):
                blocked.append("Portfolio snapshot is from after the dossier decision date.")
                do_not_use.append("Do not combine future portfolio observations with earlier market evidence.")

    news = dossier.get("news") if isinstance(dossier.get("news"), dict) else {}
    source_status = news.get("supplemental_source_status") if isinstance(news.get("supplemental_source_status"), dict) else {}
    if source_status:
        ok_sources = []
        failed_sources = []
        for source, status in source_status.items():
            if not isinstance(status, dict):
                continue
            if status.get("ok"):
                count = _number(status.get("count"))
                ok_sources.append(f"{source}({int(count) if count is not None else 'ok'})")
            elif status.get("ok") is False:
                reason = status.get("reason") or status.get("exception_type") or "failed"
                failed_sources.append(f"{source}: {reason}")
        if ok_sources:
            evidence.append("Supplemental source checks passed: " + ", ".join(ok_sources[:8]) + ".")
        if failed_sources:
            missing.append("Supplemental source failures: " + "; ".join(failed_sources[:6]) + ".")
            do_not_use.append("Do not treat failed supplemental sources as evidence that no relevant news or risk exists.")

    stance = "neutral"
    confidence = 0.85
    if blocked:
        confidence = 0.95
    elif len(missing) >= 2:
        confidence = 0.45
    elif missing:
        confidence = 0.65

    return EvidencePacket(
        agent="data_quality",
        stance=stance,
        confidence=confidence,
        key_evidence=evidence,
        risks=blocked,
        missing_data=missing,
        do_not_use_claims=missing + blocked + do_not_use,
        recommended_weight_impact=0.0,
        constraints={"trade_blocked": bool(blocked)},
    )


def _latest_observation_value(series_payload: Any, as_of: Any = None) -> float | None:
    row = _latest_dated_row(series_payload, as_of)
    return _number(row.get("value")) if row else None


def macro_packet(dossier: dict[str, Any], fed_dossier: dict[str, Any] | None = None) -> EvidencePacket:
    macro = dossier.get("macro") if isinstance(dossier.get("macro"), dict) else {}
    indicators = macro.get("indicators") if isinstance(macro.get("indicators"), dict) else {}
    evidence: list[str] = []
    risks: list[str] = []
    missing: list[str] = []
    score = 0.0
    decision_as_of = _nested(dossier, "metadata", "to")

    if not indicators:
        missing.append("Macro indicators are missing.")
    for name, payload in indicators.items():
        latest = _latest_dated_row(payload, decision_as_of) or (
            payload if isinstance(payload, dict) and _row_is_at_or_before(payload, decision_as_of) else None
        )
        value = _number((latest or {}).get("value") or (latest or {}).get("actual") or (latest or {}).get("rate"))
        evidence.append(f"{name}: {'available' if value is not None else 'present, value not normalized'}.")
        lname = name.lower()
        if value is None:
            continue
        if "inflation" in lname and value > 3.5:
            score -= 0.4
            risks.append(f"Inflation remains elevated: {name}={value}.")
        if "real_interest_rate" in lname and value > 1.5:
            score -= 0.3
            risks.append(f"Real rates are restrictive: {value}.")
        if "unemployment" in lname and value > 5.0:
            score -= 0.2
            risks.append(f"Labor market deterioration risk: {value}.")
        if "gdp_growth" in lname and value > 2.0:
            score += 0.2

    fred = fed_dossier.get("fred") if isinstance(fed_dossier, dict) and isinstance(fed_dossier.get("fred"), dict) else {}
    if fred:
        fed_as_of = decision_as_of or _nested(fed_dossier, "metadata", "to")
        dgs2 = _latest_observation_value(fred.get("DGS2"), fed_as_of)
        dgs10 = _latest_observation_value(fred.get("DGS10"), fed_as_of)
        t10y2y = _latest_observation_value(fred.get("T10Y2Y"), fed_as_of)
        breakeven = _latest_observation_value(fred.get("T10YIE"), fed_as_of)
        fed_upper = _latest_observation_value(fred.get("DFEDTARU"), fed_as_of)
        fed_lower = _latest_observation_value(fred.get("DFEDTARL"), fed_as_of)
        unrate = _latest_observation_value(fred.get("UNRATE"), fed_as_of)

        if fed_upper is not None and fed_lower is not None:
            evidence.append(f"Fed target range: {fed_lower:.2f}% to {fed_upper:.2f}%.")
            if fed_upper >= 4.5:
                score -= 0.25
                risks.append("Fed target range is restrictive.")
        if dgs2 is not None:
            evidence.append(f"2Y Treasury yield: {dgs2:.2f}%.")
            if dgs2 >= 4.5:
                score -= 0.2
        if dgs10 is not None:
            evidence.append(f"10Y Treasury yield: {dgs10:.2f}%.")
        if t10y2y is not None:
            evidence.append(f"10Y-2Y Treasury spread: {t10y2y:.2f}%.")
            if t10y2y < -0.25:
                score -= 0.2
                risks.append("Yield curve inversion indicates recession-policy risk.")
        if breakeven is not None:
            evidence.append(f"10Y breakeven inflation: {breakeven:.2f}%.")
            if breakeven > 2.75:
                score -= 0.15
                risks.append("Market inflation compensation is elevated.")
        if unrate is not None:
            evidence.append(f"Unemployment rate: {unrate:.2f}%.")
            if unrate > 5.0:
                score -= 0.2

        fomc_docs = _items(_nested(fed_dossier, "fomc", "documents"))
        if fomc_docs:
            evidence.append(f"Official FOMC documents supplied: {len(fomc_docs)}.")

    commodities = dossier.get("commodities") if isinstance(dossier.get("commodities"), dict) else {}
    for code, payload in commodities.items():
        rows = [
            row
            for row in _items(payload)
            if isinstance(row, dict)
            and _row_is_at_or_before(row, decision_as_of)
            and _number(row.get("adjusted_close") or row.get("close")) is not None
        ]
        rows.sort(key=lambda row: str(row.get("date") or row.get("datetime") or ""))
        if not rows:
            continue
        latest = _number(rows[-1].get("adjusted_close") or rows[-1].get("close"))
        first = _number(rows[0].get("adjusted_close") or rows[0].get("close"))
        if latest is None:
            continue
        if first and len(rows) > 1:
            change = latest / first - 1
            evidence.append(f"{code} commodity: latest {latest:.2f}, period change {change:+.1%}.")
            if str(code).upper() in {"WTI", "BRENT"}:
                if change >= 0.20:
                    score -= 0.08
                    risks.append(f"{code} oil price rose sharply; check inflation and margin pressure for energy-sensitive holdings.")
                elif change <= -0.25:
                    score -= 0.03
                    risks.append(f"{code} oil price fell sharply; verify whether this reflects demand weakness rather than benign disinflation.")
        else:
            evidence.append(f"{code} commodity latest close: {latest:.2f}.")

    if not indicators and not fred:
        missing.append("Fed/FRED macro dossier is missing.")

    stance = "bullish" if score > 0.25 else "bearish" if score < -0.25 else "neutral"
    confidence = 0.35 if missing else min(0.8, 0.5 + 0.05 * len(indicators))
    if fred and confidence < 0.65:
        confidence = 0.65
    return EvidencePacket(
        agent="macro_fed",
        stance=stance,
        confidence=confidence,
        key_evidence=evidence or ["No macro data was supplied."],
        risks=risks,
        missing_data=missing,
        recommended_weight_impact=round(score * confidence * 0.05, 4),
    )


def price_packet(dossier: dict[str, Any]) -> EvidencePacket:
    rows = _eod_rows(dossier)
    if len(rows) < 20:
        return EvidencePacket(
            agent="price_technical_liquidity",
            stance="neutral",
            confidence=0.25,
            key_evidence=[f"Only {len(rows)} usable EOD rows supplied."],
            missing_data=["At least 20 EOD rows are required for a basic price regime read."],
            do_not_use_claims=["Do not infer trend, volatility, drawdown, or support/resistance from insufficient history."],
        )

    closes = [_number(row.get("adjusted_close") or row.get("close")) for row in rows]
    closes = [close for close in closes if close is not None]
    latest = closes[-1]
    ret_20 = latest / closes[-20] - 1
    ret_60 = latest / closes[-60] - 1 if len(closes) >= 60 else None
    peak = max(closes[-120:] if len(closes) >= 120 else closes)
    drawdown = latest / peak - 1
    daily_returns = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes)) if closes[i - 1]]
    realized_vol = stdev(daily_returns[-60:]) * sqrt(252) if len(daily_returns) >= 20 else None

    score = 0.0
    if ret_20 > 0.05:
        score += 0.5
    elif ret_20 < -0.05:
        score -= 0.5
    if ret_60 is not None:
        if ret_60 > 0.10:
            score += 0.3
        elif ret_60 < -0.10:
            score -= 0.3
    if drawdown < -0.20:
        score -= 0.3
    if realized_vol is not None and realized_vol > 0.55:
        score -= 0.2

    stance = "bullish" if score > 0.25 else "bearish" if score < -0.25 else "neutral"
    evidence = [
        f"Latest close: {latest:.2f}.",
        f"20-row return: {ret_20:+.1%}.",
        f"Drawdown from recent peak: {drawdown:+.1%}.",
    ]
    if ret_60 is not None:
        evidence.append(f"60-row return: {ret_60:+.1%}.")
    if realized_vol is not None:
        evidence.append(f"Realized volatility estimate: {realized_vol:.1%}.")

    risks = []
    if drawdown < -0.20:
        risks.append("Large drawdown indicates trend or balance-sheet stress may be present.")
    if realized_vol is not None and realized_vol > 0.55:
        risks.append("High realized volatility requires smaller sizing and wider invalidation bands.")

    technicals = dossier.get("technical") if isinstance(dossier.get("technical"), dict) else {}
    decision_as_of = _nested(dossier, "metadata", "to")
    for name, label, fields in (
        ("rsi", "RSI", ("rsi", "value")),
        ("macd", "MACD", ("macd", "value")),
        ("sma", "SMA", ("sma", "value")),
        ("ema", "EMA", ("ema", "value")),
        ("volatility", "technical volatility", ("volatility", "value")),
    ):
        latest_row = _latest_dated_row(technicals.get(name), decision_as_of)
        if latest_row is None:
            continue
        value = None
        for field_name in fields:
            value = _number(latest_row.get(field_name))
            if value is not None:
                break
        if value is None:
            continue
        indicator_as_of = latest_row.get("date") or latest_row.get("datetime") or latest_row.get("timestamp")
        as_of_suffix = f" (as of {indicator_as_of})" if indicator_as_of else ""
        if name == "macd":
            signal = _number(latest_row.get("signal"))
            if signal is not None:
                evidence.append(f"{label}: {value:.2f} vs signal {signal:.2f}{as_of_suffix}.")
                continue
        evidence.append(f"{label}: {value:.2f}{as_of_suffix}.")
        if name == "rsi":
            if value >= 70:
                risks.append("RSI is extended; avoid treating momentum as a fresh entry signal without pullback confirmation.")
            elif value <= 30:
                evidence.append("RSI is oversold; check whether this reflects capitulation or deteriorating fundamentals.")

    return EvidencePacket(
        agent="price_technical_liquidity",
        stance=stance,
        confidence=0.75 if len(closes) >= 60 else 0.55,
        key_evidence=evidence,
        risks=risks,
        recommended_weight_impact=round(score * 0.04, 4),
    )


def fundamental_packet(dossier: dict[str, Any]) -> EvidencePacket:
    fundamentals = dossier.get("fundamentals") if isinstance(dossier.get("fundamentals"), dict) else {}
    if not fundamentals:
        return EvidencePacket(
            agent="fundamental_valuation",
            stance="neutral",
            confidence=0.2,
            missing_data=["Fundamentals are missing."],
            do_not_use_claims=["Do not make valuation, balance-sheet, margin, or quality claims without fundamentals."],
        )

    highlights = fundamentals.get("Highlights") if isinstance(fundamentals.get("Highlights"), dict) else {}
    valuation = fundamentals.get("Valuation") if isinstance(fundamentals.get("Valuation"), dict) else {}
    technicals = fundamentals.get("Technicals") if isinstance(fundamentals.get("Technicals"), dict) else {}

    pe = _number(highlights.get("PERatio") or valuation.get("TrailingPE"))
    profit_margin = _number(highlights.get("ProfitMargin"))
    roe = _number(highlights.get("ReturnOnEquityTTM"))
    beta = _number(technicals.get("Beta"))

    score = 0.0
    evidence: list[str] = []
    risks: list[str] = []
    missing: list[str] = []

    if pe is None:
        missing.append("PE ratio is missing.")
    else:
        evidence.append(f"PE ratio: {pe:.2f}.")
        if pe < 15:
            score += 0.25
        elif pe > 45:
            score -= 0.25
            risks.append("Valuation multiple is elevated.")

    if profit_margin is None:
        missing.append("Profit margin is missing.")
    else:
        evidence.append(f"Profit margin: {profit_margin:.1%}.")
        if profit_margin > 0.15:
            score += 0.25
        elif profit_margin < 0.03:
            score -= 0.25
            risks.append("Low margin leaves little room for adverse surprises.")

    if roe is not None:
        evidence.append(f"ROE TTM: {roe:.1%}.")
        if roe > 0.15:
            score += 0.2
        elif roe < 0.05:
            score -= 0.2

    if beta is not None:
        evidence.append(f"Beta: {beta:.2f}.")
        if beta > 1.6:
            risks.append("High beta increases portfolio-level drawdown risk.")

    stance = "bullish" if score > 0.2 else "bearish" if score < -0.2 else "neutral"
    return EvidencePacket(
        agent="fundamental_valuation",
        stance=stance,
        confidence=max(0.3, 0.75 - 0.1 * len(missing)),
        key_evidence=evidence or ["Fundamentals payload exists but expected fields were not normalized."],
        risks=risks,
        missing_data=missing,
        recommended_weight_impact=round(score * 0.05, 4),
    )


def news_event_packet(dossier: dict[str, Any]) -> EvidencePacket:
    news = dossier.get("news") if isinstance(dossier.get("news"), dict) else {}
    from stocksnet.news import analyze_news

    analysis = analyze_news(
        str(_nested(dossier, "metadata", "ticker") or ""),
        news.get("articles"),
        news.get("sentiment"),
        news.get("word_weights"),
        _nested(dossier, "metadata", "to"),
        entity_aliases=_issuer_aliases(dossier),
    ).to_dict()

    raw_count = int(_number(analysis.get("article_count_raw")) or 0)
    deduped_count = int(_number(analysis.get("article_count_deduped")) or 0)
    aggregate_score = _number(analysis.get("aggregate_score")) or 0.0
    weighted_sentiment = _number(analysis.get("weighted_sentiment"))
    confidence = max(0.15, min(0.9, _number(analysis.get("confidence")) or 0.25))
    stance = str(analysis.get("stance") or "neutral")
    if stance not in STANCE_SCORES:
        stance = "neutral"

    evidence = [
        f"News articles normalized: {deduped_count}/{raw_count} deduped, coverage={analysis.get('coverage', 'unknown')}.",
        f"Aggregate news score: {aggregate_score:+.3f}.",
    ]
    if weighted_sentiment is not None:
        evidence.append(f"Weighted article sentiment: {weighted_sentiment:+.3f}.")
    risks: list[str] = []
    missing: list[str] = []
    blocked: list[str] = []

    event_counts = analysis.get("event_counts") if isinstance(analysis.get("event_counts"), dict) else {}
    top_events = sorted(event_counts.items(), key=lambda item: item[1], reverse=True)[:4]
    if top_events:
        evidence.append("Top news event categories: " + ", ".join(f"{category}={count}" for category, count in top_events) + ".")
    source_counts = analysis.get("source_counts") if isinstance(analysis.get("source_counts"), dict) else {}
    top_sources = sorted(source_counts.items(), key=lambda item: item[1], reverse=True)[:4]
    if top_sources:
        evidence.append("Top news sources: " + ", ".join(f"{source}={count}" for source, count in top_sources) + ".")
    monitoring_summary = analysis.get("monitoring_summary") if isinstance(analysis.get("monitoring_summary"), dict) else {}
    monitor_count = int(_number(monitoring_summary.get("article_count")) or 0)
    if monitor_count:
        evidence.append(f"Monitor-only non-directional articles: {monitor_count}.")
        monitor_events = monitoring_summary.get("event_counts") if isinstance(monitoring_summary.get("event_counts"), dict) else {}
        if monitor_events:
            evidence.append(
                "Monitor-only event tags: "
                + ", ".join(f"{category}={count}" for category, count in sorted(monitor_events.items())[:5])
                + "."
            )
        negative_monitor_titles = (
            monitoring_summary.get("negative_event_titles")
            if isinstance(monitoring_summary.get("negative_event_titles"), list)
            else []
        )
        if negative_monitor_titles:
            risks.append(
                "Unverified monitor-only chatter contains adverse event language; verify against an independent official source: "
                + "; ".join(str(title) for title in negative_monitor_titles[:3])
                + "."
            )
    unknown_count = int(_number(source_counts.get("unknown")) or 0)
    social_count = sum(
        int(_number(count) or 0)
        for source, count in source_counts.items()
        if str(source).lower().startswith(("stocktwits", "reddit"))
    )
    if unknown_count:
        missing.append(f"{unknown_count} news articles have unknown source attribution.")
        confidence = min(confidence, 0.65)
    if deduped_count and social_count / deduped_count > 0.5:
        risks.append("News signal is dominated by social sources; use as catalyst color, not valuation evidence.")
        confidence = min(confidence, 0.65)

    trend = analysis.get("sentiment_trend") if isinstance(analysis.get("sentiment_trend"), dict) else {}
    if trend.get("available"):
        latest = _number(trend.get("latest"))
        average_5 = _number(trend.get("average_5"))
        slope_5 = _number(trend.get("slope_5"))
        count_5 = int(_number(trend.get("article_count_5")) or 0)
        latest_text = f"{latest:+.3f}" if latest is not None else "n/a"
        average_text = f"{average_5:+.3f}" if average_5 is not None else "n/a"
        slope_text = f"{slope_5:+.3f}" if slope_5 is not None else "n/a"
        evidence.append(f"News sentiment trend: latest={latest_text}, avg5={average_text}, slope5={slope_text}, count5={count_5}.")
    else:
        missing.append("News sentiment trend is missing or not numeric.")
        blocked.append("Do not rely on aggregate sentiment trend without /sentiments data.")

    word_weights = analysis.get("word_weights") if isinstance(analysis.get("word_weights"), dict) else {}
    top_words = word_weights.get("top_words") if isinstance(word_weights.get("top_words"), list) else []
    if top_words:
        terms = []
        for item in top_words[:5]:
            if not isinstance(item, dict):
                continue
            weight = _number(item.get("weight"))
            if weight is not None:
                terms.append(f"{item.get('word')}={weight:.4f}")
        if terms:
            evidence.append("Top weighted news terms: " + ", ".join(terms) + ".")

    if deduped_count == 0:
        missing.append("No news articles supplied.")
        blocked.append("Do not infer catalyst tone from an empty news sample.")
    elif deduped_count < 5:
        missing.append("Low news coverage; single-article catalyst reads are fragile.")

    for flag in analysis.get("quality_flags", []) if isinstance(analysis.get("quality_flags"), list) else []:
        text = str(flag)
        if text.startswith("DEDUPED_"):
            evidence.append(f"News quality flag: {text}.")
        elif text == "WORD_WEIGHTS_UNAVAILABLE":
            missing.append("News word weights are unavailable.")
        elif text.startswith("UNVERIFIED_PROVENANCE_"):
            missing.append("Some news items lack verified source provenance and were kept monitor-only.")

    for item in (analysis.get("top_risks") if isinstance(analysis.get("top_risks"), list) else [])[:3]:
        if not isinstance(item, dict):
            continue
        categories = item.get("event_categories") if isinstance(item.get("event_categories"), list) else []
        label = "/".join(str(category) for category in categories[:2]) or "news"
        impact = _number(item.get("impact_score")) or 0.0
        title = str(item.get("title") or "Untitled article")
        risks.append(f"Negative {label} article: {title} (impact {impact:+.3f}).")

    if stance == "bearish" and not risks:
        risks.append("Aggregate news and sentiment signal is negative; inspect articles before increasing exposure.")

    impact = 0.0 if deduped_count == 0 else max(-0.035, min(0.035, aggregate_score * confidence * 0.06))
    return EvidencePacket(
        agent="news_event",
        stance=stance,
        confidence=confidence,
        key_evidence=evidence,
        risks=risks,
        missing_data=missing,
        do_not_use_claims=blocked,
        recommended_weight_impact=round(impact, 4),
    )


def portfolio_risk_packet(ticker: str, portfolio: dict[str, Any] | None) -> EvidencePacket:
    if portfolio is None:
        return EvidencePacket(
            agent="portfolio_risk",
            stance="neutral",
            confidence=0.25,
            missing_data=["Portfolio payload is missing; final sizing must require human approval."],
            do_not_use_claims=["Do not infer current position size or concentration without portfolio data."],
        )
    if not isinstance(portfolio, dict):
        return EvidencePacket(
            agent="portfolio_risk",
            stance="neutral",
            confidence=0.95,
            missing_data=["Portfolio payload root must be a JSON object; exposure arithmetic is blocked."],
            do_not_use_claims=["Do not infer exposure or sizing from malformed portfolio input."],
            constraints={"sizing_blocked": True, "portfolio_payload_validation": "FAIL"},
        )
    if not portfolio:
        return EvidencePacket(
            agent="portfolio_risk",
            stance="neutral",
            confidence=0.25,
            missing_data=["Portfolio payload is empty; final sizing must require human approval."],
            do_not_use_claims=["Do not infer current position size or concentration without holdings data."],
            constraints={"sizing_blocked": True, "portfolio_payload_validation": "EMPTY"},
        )

    evidence: list[str] = []
    risks: list[str] = []
    missing: list[str] = []
    stance = "neutral"
    constraints: dict[str, Any] = {"sizing_blocked": True}

    analysis_metadata = portfolio.get("analysisMetadata") if isinstance(portfolio.get("analysisMetadata"), dict) else {}
    holding = _holding_for(ticker, portfolio)
    normalized_portfolio = isinstance(portfolio.get("normalizedHoldings"), list)
    if normalized_portfolio:
        from stocksnet.portfolio import normalized_portfolio_integrity_issues

        validation = analysis_metadata.get("validation") if isinstance(analysis_metadata.get("validation"), dict) else {}
        validation_status = validation.get("status")
        constraints["normalizer_validation"] = validation_status or "MISSING"
        integrity_issues = normalized_portfolio_integrity_issues(portfolio)
        contract_valid = not integrity_issues
        constraints["normalizer_contract_validation"] = "PASS" if contract_valid else "FAIL"
        constraints["normalizer_contract_issues"] = integrity_issues
        constraints["point_in_time_certified"] = False
        total_value_payload = _nested(portfolio, "totals", "normalizedInvestedSleeve", "amount")
        holding_value = _number(_nested(holding, "normalizedValue", "amount")) if holding else None
        if validation_status != "PASS" or not contract_valid:
            missing.append(
                "Normalized portfolio schema, scope, or normalizer contract did not pass; totals and weights must not be used."
            )
            total_value_payload = None
            holding_value = None
        if analysis_metadata.get("pointInTimeCertified") is not True:
            missing.append(
                "Authenticated point-in-time portfolio provenance is unavailable; treat weights as research-only arithmetic."
            )
    else:
        total_value_payload = _nested(portfolio, "holdings", "marketValue", "amount")
        holding_value = _number(_nested(holding, "marketValue", "amount")) if holding else None
    total_value = _number(total_value_payload)
    value_currency = analysis_metadata.get("valueCurrency")
    valuation_scope = analysis_metadata.get("valuationScope")
    listed_securities_scope = valuation_scope == "listed_securities_sleeve_only"
    constraints["weight_basis"] = (
        "listed_securities_sleeve_only" if listed_securities_scope else "reported_listed_securities_holdings"
    )
    constraints["policy_input_required"] = True
    if isinstance(total_value_payload, dict):
        currencies = sorted(str(key).upper() for key, value in total_value_payload.items() if _number(value) is not None)
        missing.append(
            "Portfolio total contains multiple currencies without a validated common-currency NAV"
            + (f" ({', '.join(currencies)})." if currencies else ".")
        )
    elif total_value is not None and not value_currency:
        missing.append("Portfolio value currency and FX as-of metadata are missing.")
    if listed_securities_scope:
        evidence.append(
            "Cash, external assets or liabilities, tax, and transaction costs are outside the operator-defined "
            "listed-securities mandate."
        )
    missing.append("User-approved listed-securities target weights, drift bands, or concentration limits are not supplied.")

    if holding and normalized_portfolio:
        evidence.append(
            "Reported normalized holding exists for research-only arithmetic: "
            f"source currency={_nested(holding, 'sourceValue', 'currency')}, "
            f"value currency={_nested(holding, 'normalizedValue', 'currency')}."
        )
    elif holding:
        evidence.append(f"Reported holding exists: quantity={holding.get('quantity')}, currency={holding.get('currency')}.")
    else:
        evidence.append("No existing position found; any buy decision is a new position.")

    if total_value and holding_value is not None:
        position_pct = holding_value / total_value
        evidence.append(f"Observed listed-securities sleeve arithmetic weight (not PIT certified): {position_pct:.1%}.")
        constraints.update({
            "observed_position_weight_pct": round(position_pct, 6),
            "value_currency": value_currency,
        })
    else:
        missing.append("Could not normalize total listed-securities sleeve value or holding market value.")

    return EvidencePacket(
        agent="portfolio_risk",
        stance=stance,
        confidence=0.7 if not missing else 0.45,
        key_evidence=evidence,
        risks=risks,
        missing_data=missing,
        recommended_weight_impact=0.0,
        constraints=constraints,
    )


def red_team_packet(packets: list[EvidencePacket]) -> EvidencePacket:
    missing_count = sum(len(packet.missing_data) for packet in packets)
    hard_blocks = [claim for packet in packets for claim in packet.do_not_use_claims]
    bullish = [packet.agent for packet in packets if packet.stance == "bullish" and packet.confidence >= 0.5]
    bearish = [packet.agent for packet in packets if packet.stance == "bearish" and packet.confidence >= 0.5]

    risks: list[str] = []
    if missing_count >= 4:
        risks.append("Several required datasets are missing; recommendation confidence should be capped.")
    if bullish and bearish:
        risks.append(f"Cross-agent conflict: bullish={bullish}, bearish={bearish}.")
    if hard_blocks:
        risks.append("Some claims must be excluded because source data is missing or inconsistent.")

    stance = "neutral"
    return EvidencePacket(
        agent="red_team",
        stance=stance,
        confidence=0.8 if risks else 0.55,
        key_evidence=["Red team reviewed cross-agent conflicts, missing data, and blocked claims."],
        risks=risks,
        missing_data=[],
        do_not_use_claims=hard_blocks,
        recommended_weight_impact=0.0,
        constraints={"confidence_haircut_required": bool(risks)},
    )


def build_decision(
    ticker: str,
    dossier: dict[str, Any],
    portfolio: dict[str, Any] | None = None,
    fed_dossier: dict[str, Any] | None = None,
) -> PortfolioDecision:
    if not isinstance(dossier, dict):
        dossier = {}
    packets = [
        data_quality_packet(ticker, dossier, portfolio),
        macro_packet(dossier, fed_dossier),
        price_packet(dossier),
        fundamental_packet(dossier),
        news_event_packet(dossier),
        portfolio_risk_packet(ticker, portfolio),
    ]
    packets.append(red_team_packet(packets))

    directional_agents = {"macro_fed", "price_technical_liquidity", "fundamental_valuation", "news_event"}
    score = sum(packet.recommended_weight_impact for packet in packets if packet.agent in directional_agents)
    confidence_values = [packet.confidence for packet in packets if packet.agent in directional_agents]
    avg_confidence = sum(confidence_values) / len(confidence_values)
    red_team = next(packet for packet in packets if packet.agent == "red_team")
    if red_team.constraints.get("confidence_haircut_required"):
        avg_confidence *= 0.75
    hard_data_block = any(packet.agent == "data_quality" and packet.risks for packet in packets)
    missing_count = sum(len(packet.missing_data) for packet in packets)

    if hard_data_block:
        rating = "Research Unusable"
        confidence = "low"
    else:
        if score >= 0.045:
            rating = "Research Strong Positive"
        elif score >= 0.015:
            rating = "Research Positive"
        elif score <= -0.045:
            rating = "Research Strong Negative"
        elif score <= -0.015:
            rating = "Research Negative"
        else:
            rating = "Research Neutral"

        confidence = "high" if avg_confidence >= 0.7 and missing_count <= 1 else "medium" if avg_confidence >= 0.5 else "low"

    latest_rows = _eod_rows(dossier)
    latest_close = _number(latest_rows[-1].get("adjusted_close") or latest_rows[-1].get("close")) if latest_rows else None
    actionability_reasons = [
        "The deterministic scorer has not passed point-in-time walk-forward validation or confidence calibration.",
        "No typed listed-securities allocation policy or independently validated deterministic feasibility engine was supplied.",
    ]
    if hard_data_block:
        actionability_reasons.append("A hard ticker or evidence-integrity mismatch is present.")
    if missing_count:
        actionability_reasons.append(f"Evidence packets report {missing_count} missing-data items.")
    portfolio_packet = next(packet for packet in packets if packet.agent == "portfolio_risk")
    if portfolio_packet.constraints.get("sizing_blocked"):
        actionability_reasons.append(
            "Listed-securities target/band and feasibility inputs are incomplete or unvalidated."
        )
    risk_controls = {
        "trade_gate": "NO_TRADE",
        "stop_loss": None,
        "reference_close": latest_close,
        "invalidation": [risk for packet in packets for risk in packet.risks][:8],
        "event_risks": [risk for packet in packets if packet.agent == "news_event" for risk in packet.risks],
    }
    rationale = "; ".join(
        f"{packet.agent}={packet.stance}/{packet.confidence:.2f}"
        for packet in packets
    )
    news = dossier.get("news") if isinstance(dossier.get("news"), dict) else {}
    source_status = news.get("supplemental_source_status") if isinstance(news.get("supplemental_source_status"), dict) else {}
    return PortfolioDecision(
        ticker=ticker,
        rating=rating,
        action="no_trade",
        decision_status="research_only",
        position_delta_pct=None,
        max_position_pct=None,
        time_horizon="weeks",
        entry_plan="No deterministic trade proposal. Resolve actionability gates, rerun specialist review, and require human approval.",
        risk_controls=risk_controls,
        confidence=confidence,
        research_signal_score=round(score, 4),
        actionability_reasons=actionability_reasons,
        requires_human_approval=True,
        rationale=rationale,
        generated_at=datetime.now(UTC).isoformat(),
        packets=packets,
        source_status=source_status,
    )


def render_markdown(decision: PortfolioDecision) -> str:
    delta_text = f"{decision.position_delta_pct:+.1%}" if decision.position_delta_pct is not None else "not proposed"
    max_position_text = f"{decision.max_position_pct:.1%}" if decision.max_position_pct is not None else "not proposed"
    lines = [
        f"# Advisory Decision: {decision.ticker}",
        "",
        f"- Rating: **{decision.rating}**",
        f"- Action: **{decision.action}**",
        f"- Decision status: **{decision.decision_status}**",
        f"- Position delta: {delta_text}",
        f"- Max position: {max_position_text}",
        f"- Research signal score: {decision.research_signal_score:+.4f}",
        f"- Confidence: {decision.confidence}",
        f"- Human approval required: {decision.requires_human_approval}",
        "",
        "## Actionability Gate",
        "",
    ]
    for item in decision.actionability_reasons:
        lines.append(f"- {item}")
    lines += [
        "",
        "## Risk Controls",
        "",
        f"- Trade gate: {decision.risk_controls.get('trade_gate')}",
        f"- Stop loss: {decision.risk_controls.get('stop_loss')}",
    ]
    for item in decision.risk_controls.get("invalidation", []):
        lines.append(f"- Invalidation: {item}")
    if decision.source_status:
        lines += ["", "## Supplemental Source Status", ""]
        for source, status in decision.source_status.items():
            if isinstance(status, dict):
                ok = status.get("ok")
                count = status.get("count")
                reason = status.get("reason") or status.get("exception_type")
                suffix = f", count={count}" if count is not None else ""
                if reason:
                    suffix += f", reason={reason}"
                lines.append(f"- {source}: ok={ok}{suffix}")
        lines.append("")
    lines += ["## Evidence Packets", ""]
    for packet in decision.packets:
        lines += [
            f"### {packet.agent}",
            f"- Stance: {packet.stance}",
            f"- Confidence: {packet.confidence:.2f}",
            f"- Weight impact: {packet.recommended_weight_impact:+.2%}",
        ]
        for item in packet.key_evidence:
            lines.append(f"- Evidence: {item}")
        for item in packet.risks:
            lines.append(f"- Risk: {item}")
        for item in packet.missing_data:
            lines.append(f"- Missing: {item}")
        for item in packet.do_not_use_claims:
            lines.append(f"- Do not use: {item}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
