from stocksnet.news import analyze_news


def test_analyze_news_dedupes_and_keeps_quality_flags():
    articles = [
        {
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Company beats estimates",
            "content": "Short.",
            "link": "https://example.com/a",
            "symbols": ["AAPL.US"],
            "sentiment": {"polarity": 0.5},
        },
        {
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Company beats estimates and raises guidance",
            "content": "Management raised guidance after strong demand and record revenue across core products.",
            "link": "https://example.com/a",
            "symbols": ["AAPL.US"],
            "sentiment": {"polarity": 0.8},
        },
    ]

    analysis = analyze_news("AAPL.US", articles, as_of="2026-06-13").to_dict()

    assert analysis["article_count_raw"] == 2
    assert analysis["article_count_deduped"] == 1
    assert "DEDUPED_1_ARTICLES" in analysis["quality_flags"]
    assert analysis["articles"][0]["title"] == "Company beats estimates and raises guidance"


def test_analyze_news_classifies_negative_regulatory_risk_and_trend():
    articles = [
        {
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Company faces SEC investigation and lawsuit",
            "content": "The probe raises legal and regulatory uncertainty after a whistleblower complaint.",
            "link": "https://example.com/regulatory",
            "symbols": ["AAPL.US"],
            "sentiment": {"polarity": -0.9, "neg": 0.7, "pos": 0.1},
        }
    ]
    sentiment = {
        "ticker": {
            "aapl": [
                {"date": "2026-06-10", "count": 4, "normalized": -0.2},
                {"date": "2026-06-11", "count": 6, "normalized": -0.4},
                {"date": "2026-06-12", "count": 8, "normalized": -0.6},
            ]
        }
    }
    word_weights = {"data": {"probe": 0.07, "lawsuit": 0.09, "demand": 0.01}, "meta": {"news_processed": 20}}

    analysis = analyze_news("AAPL.US", articles, sentiment, word_weights, "2026-06-13").to_dict()

    assert analysis["stance"] == "bearish"
    assert analysis["event_counts"]["legal_regulatory"] == 1
    assert analysis["top_risks"][0]["event_categories"] == ["legal_regulatory", "management_governance"]
    assert analysis["sentiment_trend"]["available"] is True
    assert analysis["sentiment_trend"]["slope_5"] < 0
    assert analysis["word_weights"]["top_words"][0]["word"] == "lawsuit"


def test_analyze_news_preserves_optional_word_weight_errors():
    analysis = analyze_news(
        "AAPL.US",
        [],
        {},
        {"error": {"status_code": 404, "reason": "Not Found"}},
        "2026-06-13",
    ).to_dict()

    assert "NO_NEWS_ARTICLES" in analysis["quality_flags"]
    assert "WORD_WEIGHTS_UNAVAILABLE" in analysis["quality_flags"]
    assert analysis["word_weights"]["error"]["status_code"] == 404
