from datetime import date, timedelta

from stocksnet.advisory import build_decision, news_event_packet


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
    assert payload["rating"] in {"Buy", "Overweight", "Hold", "Underweight", "Sell"}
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


def test_news_event_packet_prefers_normalized_analysis():
    dossier = _dossier()
    dossier["news"]["analysis"] = {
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

    assert packet.stance == "bearish"
    assert packet.confidence == 0.72
    assert packet.recommended_weight_impact < 0
    assert any("Top news event categories" in item for item in packet.key_evidence)
    assert any("Negative legal_regulatory article" in item for item in packet.risks)


def test_data_quality_mismatch_blocks_buying():
    bad = _dossier()
    bad["metadata"]["ticker"] = "MSFT.US"
    decision = build_decision("AAPL.US", bad, None)
    assert decision.action == "avoid"
    assert decision.max_position_pct == 0.0
    assert decision.confidence == "low"


def test_insufficient_prices_are_flagged():
    decision = build_decision("AAPL.US", _dossier([100, 101, 102]), None)
    price_packet = next(packet for packet in decision.packets if packet.agent == "price_technical_liquidity")
    assert price_packet.missing_data
    assert "Do not infer trend" in price_packet.do_not_use_claims[0]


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
