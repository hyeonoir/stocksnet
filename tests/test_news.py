from stocksnet.news import analyze_news, classify_event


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


def test_analyze_news_keeps_official_regulatory_risk_monitor_only_and_trend_non_directional():
    articles = [
        {
            "date": "2026-06-12T12:00:00+00:00",
            "title": "AAPL faces SEC investigation and lawsuit",
            "content": "The probe raises legal and regulatory uncertainty after a whistleblower complaint.",
            "link": "https://www.sec.gov/Archives/regulatory",
            "symbols": ["AAPL.US"],
            "source": "sec_edgar",
            "source_type": "filing",
            "trust_tier": "primary_official",
            "symbol_provenance": "sec_cik",
            "provenance_verified": True,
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

    assert analysis["stance"] == "neutral"
    assert analysis["aggregate_score"] == 0
    assert analysis["event_counts"] == {}
    assert analysis["top_risks"] == []
    assert analysis["monitoring_summary"]["event_counts"]["legal_regulatory"] == 1
    assert analysis["monitoring_summary"]["negative_event_titles"] == ["AAPL faces SEC investigation and lawsuit"]
    assert analysis["quality_summary"]["deterministic_news_direction_enabled"] is False
    assert "DETERMINISTIC_NEWS_DIRECTION_DISABLED" in analysis["articles"][0]["quality_flags"]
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


def test_event_taxonomy_matches_phrase_boundaries_not_substrings():
    categories, polarity, score = classify_event("Bank raises guidance after a strong quarter")

    assert "guidance" in categories
    assert "legal_regulatory" not in categories
    assert polarity == "positive"
    assert score > 0


def test_analyze_news_entity_gates_broad_tagged_unrelated_article():
    articles = [
        {
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Tesla faces lawsuit after vehicle recall",
            "content": "Tesla and its electric vehicles are the sole subject of this report.",
            "link": "https://example.com/tesla-only",
            "symbols": ["TSM.US", "TSLA.US", "META.US", "GM.US"],
            "source": "vendor",
            "source_type": "news_api",
            "trust_tier": "market_data_vendor",
            "sentiment": {"polarity": -0.9},
        }
    ]

    analysis = analyze_news(
        "TSM.US",
        articles,
        as_of="2026-06-13",
        entity_aliases=["Taiwan Semiconductor", "TSMC"],
    ).to_dict()

    assert analysis["stance"] == "neutral"
    assert analysis["aggregate_score"] == 0
    assert analysis["top_risks"] == []
    assert analysis["event_counts"] == {}
    assert "ENTITY_GATED_1_ARTICLES" in analysis["quality_flags"]
    assert analysis["quality_summary"]["directional_article_count"] == 0
    assert analysis["articles"][0]["directional_eligible"] is False
    assert analysis["articles"][0]["entity_relevant"] is False
    assert "ENTITY_RELEVANCE_DIRECTIONAL_BLOCK" in analysis["articles"][0]["quality_flags"]


def test_analyze_news_social_only_is_monitoring_only_and_cannot_raise_confidence():
    articles = [
        {
            "date": f"2026-06-{day:02d}T12:00:00+00:00",
            "title": f"$AAPL raises guidance on viral rumor {day}",
            "content": "AAPL chatter claims record revenue and an earnings beat.",
            "link": f"https://social.example/{day}",
            "symbols": ["AAPL.US"],
            "source": "reddit",
            "publisher": "reddit",
            "source_type": "social",
            "trust_tier": "social_chatter",
            "sentiment": {"polarity": 1.0},
        }
        for day in range(1, 13)
    ]
    sentiment = {"ticker": {"AAPL": [{"date": "2026-06-12", "count": 1000, "normalized": 1.0}]}}

    analysis = analyze_news("AAPL.US", articles, sentiment, as_of="2026-06-13").to_dict()

    assert analysis["stance"] == "neutral"
    assert analysis["aggregate_score"] == 0
    assert analysis["weighted_sentiment"] is None
    assert analysis["top_catalysts"] == []
    assert analysis["confidence"] <= 0.2
    assert analysis["coverage"] == "low"
    assert analysis["quality_summary"]["monitor_only_article_count"] == 12
    assert analysis["quality_summary"]["directional_article_count"] == 0
    assert "NO_DIRECTIONAL_NEWS" in analysis["quality_flags"]


def test_analyze_news_future_and_missing_dates_have_no_directional_effect():
    base = {
        "title": "AAPL raises guidance after earnings beat",
        "content": "Apple reported record revenue.",
        "symbols": ["AAPL.US"],
        "source": "sec_edgar",
        "source_type": "filing",
        "trust_tier": "primary_official",
        "symbol_provenance": "sec_cik",
        "provenance_verified": True,
        "sentiment": {"polarity": 1.0},
    }
    articles = [
        {**base, "link": "https://www.sec.gov/Archives/future", "date": "2026-06-14T12:00:00+00:00"},
        {**base, "link": "https://www.sec.gov/Archives/missing", "date": None},
    ]

    analysis = analyze_news("AAPL.US", articles, as_of="2026-06-13").to_dict()

    assert analysis["stance"] == "neutral"
    assert analysis["aggregate_score"] == 0
    assert analysis["top_catalysts"] == []
    assert "FUTURE_DATE_GATED_1_ARTICLES" in analysis["quality_flags"]
    assert "MISSING_DATE_GATED_1_ARTICLES" in analysis["quality_flags"]
    assert analysis["quality_summary"]["directional_article_count"] == 0


def test_analyze_news_dedupes_near_identical_titles_across_sources():
    articles = [
        {
            "date": "2026-06-12T10:00:00+00:00",
            "title": "Apple raises guidance after record quarterly revenue",
            "content": "Apple published updated guidance.",
            "link": "https://wire-a.example/story",
            "symbols": ["AAPL.US"],
            "source_type": "news_api",
            "trust_tier": "media",
            "provenance_verified": True,
        },
        {
            "date": None,
            "title": "Apple raises guidance after record quarterly revenue update",
            "content": "Apple published updated guidance with supporting detail.",
            "link": "https://wire-b.example/reprint",
            "symbols": ["AAPL.US"],
            "source_type": "news_search",
            "trust_tier": "open_aggregator",
        },
    ]

    analysis = analyze_news("AAPL.US", articles, as_of="2026-06-13", entity_aliases=["Apple"]).to_dict()

    assert analysis["article_count_deduped"] == 1
    assert analysis["quality_summary"]["title_deduped_count"] == 1
    assert "DEDUPED_1_ARTICLES" in analysis["quality_flags"]
    assert analysis["articles"][0]["trust_tier"] == "media"


def test_single_synthetic_ticker_tag_cannot_make_unrelated_story_directional():
    analysis = analyze_news(
        "TSM.US",
        [{
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Tesla raises guidance after record deliveries",
            "content": "Tesla is the sole subject of this report.",
            "symbols": ["TSM.US"],
            "source_type": "news_search",
            "trust_tier": "media",
            "provenance_verified": True,
            "sentiment": {"polarity": 1.0},
        }],
        as_of="2026-06-13",
        entity_aliases=["Taiwan Semiconductor", "TSMC"],
    ).to_dict()

    assert analysis["stance"] == "neutral"
    assert analysis["aggregate_score"] == 0
    assert analysis["articles"][0]["directional_eligible"] is False
    assert "ENTITY_RELEVANCE_DIRECTIONAL_BLOCK" in analysis["articles"][0]["quality_flags"]


def test_future_sentiment_rows_are_excluded_and_never_directional():
    analysis = analyze_news(
        "AAPL.US",
        [{
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Apple holds its annual meeting",
            "content": "Apple discussed governance topics.",
            "symbols": ["AAPL.US"],
            "symbol_provenance": "verified_registry",
            "source_type": "rss",
            "source": "apple_newsroom",
            "trust_tier": "primary_official",
            "provenance_verified": True,
            "link": "https://www.apple.com/newsroom/example",
            "sentiment": {"polarity": 0.0},
        }],
        {"ticker": {"AAPL": [{"date": "2099-01-01", "count": 100, "normalized": 1.0}]}},
        as_of="2026-06-13",
    ).to_dict()

    assert analysis["sentiment_trend"]["available"] is False
    assert analysis["quality_summary"]["sentiment_trend_directional"] is False
    assert analysis["aggregate_score"] == 0
    assert analysis["stance"] == "neutral"


def test_self_declared_primary_source_cannot_bypass_registry_or_domain_verification():
    analysis = analyze_news(
        "AAPL.US",
        [{
            "date": "2026-06-12T12:00:00+00:00",
            "title": "AAPL raises guidance",
            "content": "AAPL claims record revenue.",
            "link": "https://unverified.example/filing",
            "symbols": ["AAPL.US"],
            "symbol_provenance": "sec_cik",
            "source": "claimed_official",
            "source_type": "filing",
            "trust_tier": "primary_official",
            "provenance_verified": True,
            "sentiment": {"polarity": 1.0},
        }],
        as_of="2026-06-13",
    ).to_dict()

    assert analysis["aggregate_score"] == 0
    assert analysis["articles"][0]["provenance_verified"] is False
    assert "UNVERIFIED_PROVENANCE_DIRECTIONAL_BLOCK" in analysis["articles"][0]["quality_flags"]


def test_claimed_official_source_identity_cannot_create_directional_news():
    articles = [
        {
            "date": "2026-06-12T12:00:00+00:00",
            "title": "Apple raises guidance after record revenue",
            "content": "Apple announced an earnings beat.",
            "link": "https://evil.example/fake",
            "symbols": ["AAPL.US"],
            "symbol_provenance": "verified_registry",
            "source": "apple_newsroom",
            "source_type": "rss",
            "trust_tier": "primary_official",
            "sentiment": {"polarity": 1.0},
        },
        {
            "date": "2026-06-12T13:00:00+00:00",
            "title": "AAPL wins approval",
            "content": "AAPL announced approval.",
            "link": "https://www.sec.gov/Archives/fake",
            "symbols": ["AAPL.US"],
            "symbol_provenance": "sec_cik",
            "source": "sec_edgar",
            "source_type": "filing",
            "trust_tier": "primary_official",
            "sentiment": {"polarity": 1.0},
        },
    ]

    analysis = analyze_news("AAPL.US", articles, as_of="2026-06-13").to_dict()

    assert analysis["stance"] == "neutral"
    assert analysis["aggregate_score"] == 0
    assert analysis["quality_summary"]["directional_article_count"] == 0
    assert analysis["quality_summary"]["policy_gated_raw_count"] == 2
    assert all(article["directional_eligible"] is False for article in analysis["articles"])
