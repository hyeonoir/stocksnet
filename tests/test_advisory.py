from datetime import date, timedelta

from stocksnet.advisory import build_decision, news_event_packet
from stocksnet.portfolio import normalize_portfolio


def _dossier(closes=None):
    closes = closes or list(range(100, 170))
    start = date(2026, 1, 1)
    return {
        "metadata": {"ticker": "AAPL.US"},
        "price": {
            "quote": {"close": closes[-1]},
            "eod": [
                {"date": (start + timedelta(days=i)).isoformat(), "adjusted_close": close, "close": close}
                for i, close in enumerate(closes)
            ],
        },
        "fundamentals": {
            "Highlights": {
                "PERatio": 20,
                "ProfitMargin": 0.22,
                "ReturnOnEquityTTM": 0.30,
            },
            "Technicals": {"Beta": 1.1},
        },
        "news": {"articles": [{"title": "Company beats estimates and raises guidance"}], "sentiment": {"ok": True}},
        "macro": {
            "indicators": {
                "gdp_growth_annual": [{"value": 2.4}],
                "inflation_consumer_prices_annual": [{"value": 2.7}],
                "real_interest_rate": [{"value": 0.8}],
            }
        },
    }


def test_build_decision_returns_structured_rating():
    decision = build_decision("AAPL.US", _dossier(), None)
    payload = decision.to_dict()
    assert payload["rating"].startswith("Research ")
    assert payload["decision_status"] == "research_only"
    assert payload["action"] == "no_trade"
    assert payload["position_delta_pct"] is None
    assert payload["max_position_pct"] is None
    assert payload["requires_human_approval"] is True
    assert {packet["agent"] for packet in payload["packets"]} >= {
        "data_quality",
        "macro_fed",
        "price_technical_liquidity",
        "fundamental_valuation",
        "news_event",
        "portfolio_risk",
        "red_team",
    }


def test_same_day_post_decision_dossier_retrieval_is_hard_blocked():
    dossier = _dossier()
    dossier["metadata"].update({
        "to": "2026-05-20T09:00:00+00:00",
        "retrieved_at": "2026-05-20T23:00:00+00:00",
        "point_in_time_certified": False,
    })

    decision = build_decision("AAPL.US", dossier, None)
    data_quality = next(packet for packet in decision.packets if packet.agent == "data_quality")

    assert decision.rating == "Research Unusable"
    assert data_quality.constraints["trade_blocked"] is True
    assert any("not point-in-time certified" in claim for claim in data_quality.do_not_use_claims)


def test_news_event_packet_recomputes_and_ignores_forged_analysis_fields():
    dossier = _dossier()
    dossier["news"]["articles"] = []
    dossier["news"]["analysis"] = {
        "methodology_version": "2.1.0",
        "article_count_raw": 3,
        "article_count_deduped": 2,
        "coverage": "low",
        "stance": "bearish",
        "confidence": 0.72,
        "aggregate_score": -0.42,
        "weighted_sentiment": -0.5,
        "event_counts": {"legal_regulatory": 2, "guidance": 1},
        "top_risks": [
            {
                "title": "Company faces DOJ probe",
                "event_categories": ["legal_regulatory"],
                "impact_score": -0.7,
            }
        ],
        "sentiment_trend": {
            "available": True,
            "latest": -0.3,
            "average_5": -0.25,
            "slope_5": -0.1,
            "article_count_5": 12,
        },
        "word_weights": {"top_words": [{"word": "probe", "weight": 0.08}]},
        "quality_flags": ["LOW_NEWS_COVERAGE"],
    }

    packet = news_event_packet(dossier)

    assert packet.stance == "neutral"
    assert packet.recommended_weight_impact == 0.0
    assert any("No news articles" in item for item in packet.missing_data)
    assert not any("DOJ probe" in item for item in packet.risks)


def test_news_event_caps_confidence_for_weak_source_attribution():
    dossier = _dossier()
    dossier["metadata"]["to"] = "2026-06-13"
    dossier["news"]["articles"] = [
        {
            "date": f"2026-06-{day:02d}T12:00:00+00:00",
            "title": f"AAPL rumor item {day}",
            "symbols": ["AAPL.US"],
            "source": "reddit_stocks" if day <= 6 else "",
            "publisher": "Reddit" if day <= 6 else "",
            "source_type": "social" if day <= 6 else "",
            "trust_tier": "social_chatter" if day <= 6 else "",
        }
        for day in range(1, 9)
    ]

    packet = news_event_packet(dossier)

    assert packet.confidence <= 0.2
    assert any("unknown source attribution" in item for item in packet.missing_data)
    assert any("dominated by social sources" in item for item in packet.risks)


def test_source_status_is_preserved_without_hard_blocking_opinion():
    dossier = _dossier()
    dossier["news"]["supplemental_source_status"] = {
        "stocktwits": {"ok": True, "count": 3},
        "telegram": {"ok": False, "reason": "telegram session is authenticated as a bot"},
    }

    decision = build_decision("AAPL.US", dossier, None)
    data_quality = next(packet for packet in decision.packets if packet.agent == "data_quality")

    assert decision.source_status["telegram"]["ok"] is False
    assert decision.action != "avoid"
    assert any("Supplemental source checks passed" in item for item in data_quality.key_evidence)
    assert any("Supplemental source failures" in item for item in data_quality.missing_data)
    assert any("Do not treat failed supplemental sources" in item for item in data_quality.do_not_use_claims)


def test_data_quality_mismatch_blocks_buying():
    bad = _dossier()
    bad["metadata"]["ticker"] = "MSFT.US"
    decision = build_decision("AAPL.US", bad, None)
    assert decision.action == "no_trade"
    assert decision.decision_status == "research_only"
    assert decision.rating == "Research Unusable"
    assert decision.max_position_pct is None
    assert decision.confidence == "low"


def test_insufficient_prices_are_flagged():
    decision = build_decision("AAPL.US", _dossier([100, 101, 102]), None)
    price_packet = next(packet for packet in decision.packets if packet.agent == "price_technical_liquidity")
    assert price_packet.missing_data
    assert "Do not infer trend" in price_packet.do_not_use_claims[0]


def test_price_packet_surfaces_supplied_technical_indicators():
    dossier = _dossier()
    dossier["technical"] = {
        "rsi": [{"date": "2026-03-10", "rsi": 74.2}],
        "macd": [{"date": "2026-03-10", "macd": 1.3, "signal": 0.8}],
        "sma": [{"date": "2026-03-10", "sma": 155.0}],
    }

    decision = build_decision("AAPL.US", dossier, None)
    price_packet = next(packet for packet in decision.packets if packet.agent == "price_technical_liquidity")

    assert any("RSI: 74.20" in item for item in price_packet.key_evidence)
    assert any("MACD: 1.30 vs signal 0.80" in item for item in price_packet.key_evidence)
    assert any("RSI is extended" in item for item in price_packet.risks)


def test_price_packet_selects_latest_technical_row_by_date_not_array_order():
    dossier = _dossier()
    dossier["technical"] = {
        "rsi": [
            {"date": "2026-08-31", "rsi": 48.7},
            {"date": "2025-11-11", "rsi": 74.2},
        ],
        "macd": [
            {"date": "2025-11-11", "macd": -2.0, "signal": -1.0},
            {"date": "2026-08-31", "macd": 1.3, "signal": 0.8},
        ],
    }

    decision = build_decision("AAPL.US", dossier, None)
    price_packet = next(packet for packet in decision.packets if packet.agent == "price_technical_liquidity")

    assert any("RSI: 48.70" in item for item in price_packet.key_evidence)
    assert any("MACD: 1.30 vs signal 0.80" in item for item in price_packet.key_evidence)
    assert not any("RSI is extended" in item for item in price_packet.risks)


def test_rows_after_decision_date_are_excluded_from_price_and_technical_evidence():
    dossier = _dossier()
    dossier["metadata"]["to"] = "2026-03-15T09:00:00+00:00"
    dossier["price"]["eod"].append({"date": "2099-01-01", "adjusted_close": 9999, "close": 9999})
    dossier["price"]["eod"].append({
        "datetime": "2026-03-15T23:59:00+00:00",
        "adjusted_close": 8888,
        "close": 8888,
    })
    dossier["technical"] = {
        "rsi": [
            {"date": "2099-01-01", "rsi": 99},
            {"timestamp": "2026-03-15T23:30:00+00:00", "rsi": 98},
            {"date": "2026-03-14", "rsi": 48},
        ]
    }

    decision = build_decision("AAPL.US", dossier, None)
    price_packet = next(packet for packet in decision.packets if packet.agent == "price_technical_liquidity")

    assert decision.risk_controls["reference_close"] != 9999
    assert decision.risk_controls["reference_close"] != 8888
    assert any("RSI: 48.00" in item for item in price_packet.key_evidence)
    assert not any("RSI: 99.00" in item for item in price_packet.key_evidence)
    assert not any("RSI: 98.00" in item for item in price_packet.key_evidence)


def test_missing_data_and_red_team_objections_never_become_sell_or_exit():
    dossier = _dossier([100.0] * 70)
    dossier.pop("fundamentals")
    dossier.pop("macro")
    dossier["news"] = {"articles": []}

    decision = build_decision("AAPL.US", dossier, None)
    quality = next(packet for packet in decision.packets if packet.agent == "data_quality")
    red_team = next(packet for packet in decision.packets if packet.agent == "red_team")

    assert quality.recommended_weight_impact == 0.0
    assert red_team.recommended_weight_impact == 0.0
    assert decision.action == "no_trade"
    assert decision.position_delta_pct is None
    assert decision.rating not in {"Sell", "Underweight"}


def test_mixed_currency_portfolio_blocks_position_sizing():
    portfolio = {
        "holdings": {
            "marketValue": {"amount": {"krw": "1000000", "usd": "2000"}},
            "items": [
                {
                    "symbol": "AAPL",
                    "currency": "USD",
                    "quantity": "2",
                    "marketValue": {"amount": "500"},
                }
            ],
        }
    }

    decision = build_decision("AAPL.US", _dossier(), portfolio)
    portfolio_packet = next(packet for packet in decision.packets if packet.agent == "portfolio_risk")

    assert portfolio_packet.constraints["sizing_blocked"] is True
    assert any("multiple currencies" in item for item in portfolio_packet.missing_data)
    assert decision.action == "no_trade"
    assert decision.max_position_pct is None


def test_after_cost_only_raw_portfolio_does_not_publish_observed_weight():
    portfolio = {
        "analysisMetadata": {"valueCurrency": "KRW"},
        "holdings": {
            "marketValue": {"amountAfterCost": "90"},
            "items": [
                {
                    "symbol": "AAPL",
                    "currency": "KRW",
                    "marketValue": {"amountAfterCost": "90"},
                }
            ],
        },
    }

    decision = build_decision("AAPL.US", _dossier(), portfolio)
    portfolio_packet = next(packet for packet in decision.packets if packet.agent == "portfolio_risk")

    assert "observed_position_weight_pct" not in portfolio_packet.constraints
    assert any("listed-securities sleeve value" in item for item in portfolio_packet.missing_data)
    assert decision.action == "no_trade"


def test_malformed_portfolio_root_fails_closed_without_crashing():
    decision = build_decision("AAPL.US", _dossier(), ["not", "an", "object"])  # type: ignore[arg-type]
    portfolio_packet = next(packet for packet in decision.packets if packet.agent == "portfolio_risk")

    assert portfolio_packet.constraints["portfolio_payload_validation"] == "FAIL"
    assert portfolio_packet.constraints["sizing_blocked"] is True
    assert any("JSON object" in item for item in portfolio_packet.missing_data)
    assert decision.action == "no_trade"


def test_normalized_listed_securities_scope_is_read_but_policy_sizing_stays_blocked():
    raw_portfolio = {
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
        }
    }
    raw_portfolio["prices"] = [
        {
            "symbol": "005930",
            "lastPrice": "100",
            "currency": "KRW",
            "timestamp": "2026-09-01T15:30:00+09:00",
        },
        {
            "symbol": "AAPL",
            "lastPrice": "2",
            "currency": "USD",
            "timestamp": "2026-09-01T16:00:00-04:00",
        },
    ]
    normalized = normalize_portfolio(
        raw_portfolio,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )

    decision = build_decision("AAPL.US", _dossier(), normalized)
    portfolio_packet = next(packet for packet in decision.packets if packet.agent == "portfolio_risk")

    assert portfolio_packet.constraints["normalizer_validation"] == "PASS"
    assert portfolio_packet.constraints["normalizer_contract_validation"] == "PASS"
    assert portfolio_packet.constraints["observed_position_weight_pct"] == 0.5
    assert portfolio_packet.constraints["weight_basis"] == "listed_securities_sleeve_only"
    assert portfolio_packet.constraints["sizing_blocked"] is True
    assert portfolio_packet.constraints["policy_input_required"] is True
    assert "block_increase" not in portfolio_packet.constraints
    assert not any("whole-account NAV" in item for item in portfolio_packet.missing_data)
    assert any("target weights" in item for item in portfolio_packet.missing_data)
    assert not any("transaction-cost" in item or "tax model" in item for item in decision.actionability_reasons)
    assert decision.action == "no_trade"
    assert decision.max_position_pct is None

    historical_dossier = _dossier()
    historical_dossier["metadata"]["to"] = "2026-08-31"
    historical_decision = build_decision("AAPL.US", historical_dossier, normalized)
    assert historical_decision.rating == "Research Unusable"
    assert any(
        "Portfolio snapshot is from after" in risk
        for risk in next(packet for packet in historical_decision.packets if packet.agent == "data_quality").risks
    )

    tampered = normalize_portfolio(
        raw_portfolio,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    tampered["analysisMetadata"]["pointInTimeCertified"] = True
    tampered_decision = build_decision("AAPL.US", _dossier(), tampered)
    tampered_packet = next(packet for packet in tampered_decision.packets if packet.agent == "portfolio_risk")
    assert tampered_packet.constraints["normalizer_contract_validation"] == "FAIL"
    assert "observed_position_weight_pct" not in tampered_packet.constraints
    assert any("schema, scope, or normalizer contract" in item for item in tampered_packet.missing_data)
    assert tampered_decision.action == "no_trade"

    tampered_totals = normalize_portfolio(
        raw_portfolio,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    tampered_totals["totals"]["normalizedInvestedSleeve"]["amount"] = "1000"
    tampered_totals_decision = build_decision("AAPL.US", _dossier(), tampered_totals)
    tampered_totals_packet = next(
        packet for packet in tampered_totals_decision.packets if packet.agent == "portfolio_risk"
    )
    assert tampered_totals_packet.constraints["normalizer_contract_validation"] == "FAIL"
    assert "NORMALIZED_TOTAL_MISMATCH" in tampered_totals_packet.constraints["normalizer_contract_issues"]
    assert "observed_position_weight_pct" not in tampered_totals_packet.constraints

    malformed_timestamp = normalize_portfolio(
        raw_portfolio,
        usdkrw="1000",
        fx_as_of="2026-09-01T20:00:00+00:00",
        fx_source="test-fixture",
        portfolio_as_of="2026-09-01T20:01:00+00:00",
        retrieved_at="2026-09-01T20:02:00+00:00",
        decision_as_of="2026-09-01T20:05:00+00:00",
    )
    malformed_timestamp["analysisMetadata"]["portfolioAsOf"] = 123
    malformed_timestamp_decision = build_decision("AAPL.US", _dossier(), malformed_timestamp)
    malformed_timestamp_packet = next(
        packet for packet in malformed_timestamp_decision.packets if packet.agent == "portfolio_risk"
    )
    assert malformed_timestamp_packet.constraints["normalizer_contract_validation"] == "FAIL"
    assert "NORMALIZED_TIMESTAMPS_INVALID" in malformed_timestamp_packet.constraints["normalizer_contract_issues"]
    assert "observed_position_weight_pct" not in malformed_timestamp_packet.constraints


def test_fed_dossier_informs_macro_packet():
    fed_dossier = {
        "fred": {
            "DFEDTARU": {"observations": [{"value": "5.00"}]},
            "DFEDTARL": {"observations": [{"value": "4.75"}]},
            "DGS2": {"observations": [{"value": "4.90"}]},
            "T10Y2Y": {"observations": [{"value": "-0.40"}]},
        },
        "fomc": {"documents": [{"document_type": "statement"}]},
    }
    decision = build_decision("AAPL.US", _dossier(), None, fed_dossier)
    macro = next(packet for packet in decision.packets if packet.agent == "macro_fed")
    assert macro.stance == "bearish"
    assert any("Fed target range" in item for item in macro.key_evidence)


def test_macro_packet_summarizes_commodity_context():
    dossier = _dossier()
    dossier["commodities"] = {
        "WTI": [
            {"date": "2026-01-01", "close": 70.0},
            {"date": "2026-06-14", "close": 88.0},
        ]
    }

    decision = build_decision("AAPL.US", dossier, None)
    macro = next(packet for packet in decision.packets if packet.agent == "macro_fed")

    assert any("WTI commodity: latest 88.00, period change +25.7%" in item for item in macro.key_evidence)
    assert any("oil price rose sharply" in item for item in macro.risks)
