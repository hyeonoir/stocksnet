import contextlib
from datetime import UTC, datetime, timedelta
import json
import sys
import threading
import types

import requests

import stocksnet.news_sources as news_sources
from stocksnet.news_sources import (
    DEFAULT_SOURCES,
    build_discovery_bundle,
    build_news_bundle,
    common_failure_reason,
    evaluate_theme_fit,
    extract_symbols_from_text,
    fetch_reddit,
    fetch_registry_rss,
    fetch_sec_submissions,
    fetch_telegram,
    gdelt_fetch_json,
    load_manual_articles,
    merge_news_bundle,
    normalize_manual_article,
    parse_rss_feed,
    quote_type_allowed,
    redact_error_text,
    score_discovery_candidates,
    symbols_from_article_payload,
    telegram_channel_selected,
    telegram_channels_from_registry,
    yfinance_symbol_for_ticker,
)


def test_load_manual_articles_from_jsonl(tmp_path):
    path = tmp_path / "manual.jsonl"
    rows = [
        {
            "title": "Manual WSJ note says demand is improving",
            "content": "User summary of a subscriber article.",
            "source": "manual_wsj",
            "publisher": "Wall Street Journal",
            "date": "2026-06-14T10:00:00+00:00",
            "sentiment": 0.3,
            "tags": ["manual", "demand"],
        },
        {
            "title": "Manual Economist note flags tariff risk",
            "content": "User summary of macro risk.",
            "source": "manual_economist",
            "publisher": "The Economist",
            "date": "2026-06-14T11:00:00+00:00",
            "sentiment": {"polarity": -0.4},
            "tags": ["manual", "macro"],
        },
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")

    articles = load_manual_articles([str(path)], "NVDA.US")

    assert len(articles) == 2
    assert articles[0]["publisher"] == "Wall Street Journal"
    assert articles[0]["symbols"] == ["NVDA.US"]
    assert articles[1]["sentiment"]["polarity"] == -0.4


def test_manual_article_cannot_self_promote_to_trusted_directional_source():
    article = normalize_manual_article(
        {
            "title": "AAPL raises guidance",
            "date": "2026-06-14T10:00:00+00:00",
            "source_type": "filing",
            "trust_tier": "primary_official",
        },
        "AAPL.US",
    )

    assert article["source_type"] == "manual"
    assert article["trust_tier"] == "user_supplied"
    assert article["claimed_trust_tier"] == "primary_official"
    assert article["provenance_verified"] is False


def test_parse_rss_feed_normalizes_items():
    rss = """<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>NVIDIA launches new product partnership</title>
        <link>https://example.test/nvidia</link>
        <description><![CDATA[<p>Company official update.</p>]]></description>
        <pubDate>Sun, 14 Jun 2026 02:00:00 GMT</pubDate>
      </item>
    </channel></rss>
    """
    source = {
        "source_id": "nvidia_test",
        "publisher": "NVIDIA Newsroom",
        "trust_tier": "primary_official",
        "entity_hints": ["NVDA", "NVDA.US"],
        "tags": ["company_official"],
    }

    articles = parse_rss_feed(rss, "NVDA.US", source)

    assert len(articles) == 1
    assert articles[0]["source"] == "nvidia_test"
    assert articles[0]["trust_tier"] == "primary_official"
    assert articles[0]["content"] == "Company official update."


def test_build_news_bundle_manual_only_and_merge(tmp_path):
    path = tmp_path / "manual.json"
    path.write_text(
        json.dumps(
            {
                "title": "Company raises guidance",
                "content": "Management raises outlook.",
                "date": "2026-06-14T08:00:00+00:00",
                "sentiment": 0.6,
            }
        ),
        encoding="utf-8",
    )

    bundle = build_news_bundle("AAPL.US", sources=["none"], manual_paths=[str(path)], to_date="2026-06-14")

    assert bundle["source_status"]["manual"]["count"] == 1
    assert bundle["analysis"]["stance"] == "neutral"
    assert bundle["analysis"]["quality_summary"]["directional_article_count"] == 0

    dossier = {"metadata": {"ticker": "AAPL.US", "to": "2026-06-14"}, "news": {"articles": []}}
    merged = merge_news_bundle(dossier, bundle, "AAPL.US")

    assert merged["news"]["articles"][0]["title"] == "Company raises guidance"
    assert merged["news"]["analysis"]["article_count_deduped"] == 1


def test_build_news_bundle_fetches_sources_in_parallel(monkeypatch):
    lock = threading.Lock()
    both_started = threading.Event()
    started: list[str] = []

    def mark_started(source: str) -> None:
        with lock:
            started.append(source)
            if len(started) == 2:
                both_started.set()
        if not both_started.wait(1.0):
            raise AssertionError("source fetches did not overlap")

    def fake_eodhd(ticker, from_date, to_date, limit):
        mark_started("eodhd")
        return {
            "articles": [{"title": "EODHD article", "symbols": [ticker], "source": "eodhd"}],
            "sentiment": {"ok": True},
            "status": {"ok": True, "count": 1},
        }

    def fake_stocktwits(ticker, limit, from_date=None, to_date=None):
        mark_started("stocktwits")
        return {
            "articles": [{"title": "StockTwits article", "symbols": [ticker], "source": "stocktwits"}],
            "status": {"ok": True, "count": 1},
        }

    monkeypatch.setattr("stocksnet.news_sources.fetch_eodhd", fake_eodhd)
    monkeypatch.setattr("stocksnet.news_sources.fetch_stocktwits", fake_stocktwits)

    bundle = build_news_bundle("NVDA.US", sources=["eodhd", "stocktwits"], to_date="2026-06-14")

    assert started == ["eodhd", "stocktwits"] or started == ["stocktwits", "eodhd"]
    assert bundle["source_status"]["eodhd"]["ok"] is True
    assert bundle["source_status"]["stocktwits"]["ok"] is True
    assert "duration_seconds" in bundle["source_status"]["eodhd"]
    assert [article["source"] for article in bundle["articles"]] == ["eodhd", "stocktwits"]


def test_build_news_bundle_isolates_source_exceptions(monkeypatch):
    def fail_eodhd(ticker, from_date, to_date, limit):
        raise RuntimeError("provider exploded")

    def fake_stocktwits(ticker, limit, from_date=None, to_date=None):
        return {
            "articles": [{"title": "StockTwits article", "symbols": [ticker], "source": "stocktwits"}],
            "status": {"ok": True, "count": 1},
        }

    monkeypatch.setattr("stocksnet.news_sources.fetch_eodhd", fail_eodhd)
    monkeypatch.setattr("stocksnet.news_sources.fetch_stocktwits", fake_stocktwits)

    bundle = build_news_bundle("NVDA.US", sources=["eodhd", "stocktwits"], to_date="2026-06-14")

    assert bundle["source_status"]["eodhd"]["ok"] is False
    assert bundle["source_status"]["eodhd"]["exception_type"] == "RuntimeError"
    assert bundle["source_status"]["stocktwits"]["ok"] is True
    assert [article["source"] for article in bundle["articles"]] == ["stocktwits"]


def test_default_sources_remove_alpha_vantage_and_include_telegram():
    assert "alpha_vantage" not in DEFAULT_SOURCES
    assert "telegram" in DEFAULT_SOURCES


def test_fetch_telegram_reports_missing_credentials(monkeypatch):
    monkeypatch.delenv("TELEGRAM_API_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_API_HASH", raising=False)

    result = fetch_telegram("NVDA.US", "2026-06-01", "2026-06-14", 5)

    assert result["articles"] == []
    assert result["status"]["ok"] is False
    assert "TELEGRAM_API_ID" in result["status"]["reason"]


def test_fetch_telegram_uses_session_file_lock(monkeypatch, tmp_path):
    lock_paths = []

    @contextlib.contextmanager
    def fake_lock(path):
        lock_paths.append(path)
        yield

    class FakeTelegramClient:
        def __init__(self, session, api_id, api_hash):
            self.session = session
            self.api_id = api_id
            self.api_hash = api_hash

        async def connect(self):
            return None

        async def is_user_authorized(self):
            return False

        async def disconnect(self):
            return None

    registry = tmp_path / "telegram_channels.json"
    registry.write_text(
        json.dumps({
            "channels": [{
                "entity": "@test",
                "enabled": True,
                "verified_owner": True,
                "reviewed_at": datetime.now(UTC).date().isoformat(),
                "independence_group": "test-owner",
            }]
        }),
        encoding="utf-8",
    )
    session = tmp_path / "telegram.session"
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash")
    monkeypatch.setenv("TELEGRAM_SESSION", str(session))
    monkeypatch.setattr(news_sources, "file_lock", fake_lock)
    monkeypatch.setitem(sys.modules, "telethon", types.SimpleNamespace(TelegramClient=FakeTelegramClient))

    result = fetch_telegram("NVDA.US", "2026-06-01", "2026-06-14", 5, registry_path=registry)

    assert result["status"]["ok"] is False
    assert str(lock_paths[0]).endswith("telegram.session.lock")


def test_gdelt_fetch_json_retries_429(monkeypatch, tmp_path):
    calls = []
    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = "0"

    def fake_fetch_json(url, params, timeout):
        calls.append((url, params, timeout))
        if len(calls) == 1:
            raise requests.HTTPError("rate limited", response=response)
        return {"articles": [{"title": "ok"}]}

    monkeypatch.setattr(news_sources, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(news_sources, "GDELT_MIN_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(news_sources, "fetch_json", fake_fetch_json)
    monkeypatch.setattr(news_sources.time, "sleep", lambda seconds: None)

    assert gdelt_fetch_json({"query": "NVDA"}, attempts=2) == {"articles": [{"title": "ok"}]}
    assert len(calls) == 2


def test_fetch_reddit_marks_subreddit_ok_when_rss_fallback_succeeds(monkeypatch):
    def fail_json(*args, **kwargs):
        raise ValueError("blocked")

    rss = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>INTC foundry discussion</title>
        <content>Reddit discussion text.</content>
        <published>2026-06-14T02:00:00+00:00</published>
        <link href="https://www.reddit.com/r/stocks/comments/test"/>
      </entry>
    </feed>
    """
    monkeypatch.setattr("stocksnet.news_sources.fetch_json", fail_json)
    monkeypatch.setattr("stocksnet.news_sources.fetch_text", lambda *args, **kwargs: rss)

    result = fetch_reddit(
        "INTC.US",
        {"reddit_sources": [{"subreddit": "stocks", "query_templates": ["{root}"]}]},
        5,
    )

    assert result["status"]["ok"] is True
    assert result["status"]["subreddits"]["stocks"]["ok"] is True
    assert result["articles"][0]["publisher"] == "Reddit r/stocks"


def test_telegram_registry_accepts_string_channels():
    channels = telegram_channels_from_registry({"channels": ["@kwusa"]})

    assert channels[0]["entity"] == "@kwusa"
    assert channels[0]["source_id"] == "telegram_kwusa"
    assert channels[0]["enabled"] is False
    assert channels[0]["verified_owner"] is False


def test_telegram_channel_requires_explicit_provenance_review():
    base = {"entity": "@test", "enabled": True, "entity_hints": []}

    assert telegram_channel_selected("NVDA.US", base) is False
    assert telegram_channel_selected(
        "NVDA.US",
        {
            **base,
            "verified_owner": True,
            "reviewed_at": datetime.now(UTC).date().isoformat(),
            "independence_group": "verified-owner",
        },
    ) is True

    assert telegram_channel_selected(
        "NVDA.US",
        {
            **base,
            "verified_owner": True,
            "reviewed_at": (datetime.now(UTC) + timedelta(days=1)).date().isoformat(),
            "independence_group": "verified-owner",
        },
    ) is False
    assert telegram_channel_selected(
        "NVDA.US",
        {
            **base,
            "verified_owner": True,
            "reviewed_at": (datetime.now(UTC) - timedelta(days=366)).date().isoformat(),
            "independence_group": "verified-owner",
        },
    ) is False


def test_telegram_bot_failure_reason_recommends_user_session():
    status = {
        "channels": {
            "telegram_test": {
                "ok": False,
                "reason": "The API access for bot users is restricted. The method you tried to invoke cannot be executed as a bot",
            }
        }
    }

    reason = common_failure_reason(status, "channels")

    assert "authenticated as a bot" in reason
    assert "--reset-session --phone" in reason


def test_discovery_symbol_extraction_filters_common_noise():
    payload = {
        "title": "NIKE (NKE) downgraded at RBC; READ MORE on NYSE",
        "content": "NYSE: LLY and $NVDA mentioned, but READ is not a ticker.",
        "source": "eodhd",
        "source_type": "news_api",
    }

    assert set(symbols_from_article_payload(payload)) == {"NKE.US", "LLY.US", "NVDA.US"}
    assert extract_symbols_from_text("READ MORE NYSE API", include_plain_uppercase=True) == []
    assert extract_symbols_from_text("HBM demand is rising", include_plain_uppercase=True) == []


def test_discovery_dedupes_same_story_across_adapters():
    articles = [
        {
            "date": "2026-06-14T02:00:00+00:00",
            "title": "NVIDIA launches a new AI platform",
            "symbols": ["NVDA.US"],
            "source": "eodhd",
            "trust_tier": "market_data_vendor",
        },
        {
            "date": "2026-06-14T02:05:00+00:00",
            "title": "NVIDIA launches a new AI platform",
            "symbols": ["NVDA.US"],
            "source": "telegram_repost",
            "trust_tier": "messaging_channel",
        },
    ]

    candidate = score_discovery_candidates(
        articles,
        as_of="2026-06-14",
        half_life_days=2.0,
        min_sources=1,
        min_score=0.0,
    )[0]

    assert candidate["mention_count"] == 1
    assert candidate["source_count"] == 1


def test_error_redaction_removes_tokens_and_bearer_credentials():
    message = "GET https://example.test?api_token=abc123&x=1 Authorization: Bearer secret.token"

    redacted = redact_error_text(message)

    assert "abc123" not in redacted
    assert "secret.token" not in redacted
    assert redacted.count("<redacted>") == 2


def test_rss_without_matching_registry_feed_is_not_successful_coverage():
    result = fetch_registry_rss("TSM.US", {"rss_sources": []}, "2026-06-01", "2026-06-14", 10)

    assert result["status"]["ok"] is False
    assert result["status"]["state"] == "not_applicable"


def test_sec_uses_acceptance_timestamp_for_point_in_time_availability(monkeypatch):
    def fake_fetch_json(url, *args, **kwargs):
        if url.endswith("company_tickers.json"):
            return {"0": {"ticker": "AAPL", "cik_str": 123, "title": "Apple Inc."}}
        return {
            "name": "Apple Inc.",
            "filings": {
                "recent": {
                    "form": ["8-K"],
                    "filingDate": ["2026-06-12"],
                    "acceptanceDateTime": ["2026-06-12T17:31:22-04:00"],
                    "accessionNumber": ["0000000123-26-000001"],
                    "primaryDocument": ["aapl-8k.htm"],
                    "reportDate": ["2026-06-12"],
                }
            },
        }

    monkeypatch.setattr(news_sources, "fetch_json", fake_fetch_json)

    result = fetch_sec_submissions("AAPL.US", 1, "2026-06-12", "2026-06-12")
    article = result["articles"][0]

    assert article["date"] == "2026-06-12T21:31:22+00:00"
    assert article["symbols"] == ["AAPL.US"]
    assert article["symbol_provenance"] == "sec_cik"
    assert article["provenance_verified"] is False
    assert article["provenance_claimed"] is True

    invalid_market = fetch_sec_submissions("AAPL.KO", 1, "2026-06-12", "2026-06-12")
    assert invalid_market["articles"] == []
    assert invalid_market["status"]["ok"] is False
    malformed = fetch_sec_submissions("AAPL.KO.US", 1, "2026-06-12", "2026-06-12")
    assert malformed["articles"] == []
    assert malformed["status"]["ok"] is False


def test_news_bundle_discloses_retrieval_and_uncertified_historical_boundary():
    bundle = build_news_bundle("AAPL.US", sources=["none"], to_date="2026-06-14")

    assert bundle["metadata"]["retrieved_at"]
    assert bundle["metadata"]["decision_time"] == "2026-06-14T23:59:59.999999+00:00"
    assert bundle["metadata"]["point_in_time_certified"] is False
    assert bundle["metadata"]["historical_replay_supported"] is False


def test_discovery_trusted_source_gate_filters_social_only_candidates():
    articles = [
        {
            "date": "2026-06-14T02:00:00+00:00",
            "title": "$NVDA trending on StockTwits",
            "content": "$NVDA",
            "symbols": ["NVDA.US"],
            "source": "stocktwits_trending_symbols",
            "source_type": "social",
            "trust_tier": "social_chatter",
        }
    ]

    candidates = score_discovery_candidates(
        articles,
        as_of="2026-06-14",
        half_life_days=2.0,
        min_sources=1,
        min_score=0.0,
    )
    filtered = score_discovery_candidates(
        articles,
        as_of="2026-06-14",
        half_life_days=2.0,
        min_sources=1,
        min_score=0.0,
        min_trusted_sources=1,
    )

    assert candidates[0]["quality_flags"] == ["single_source", "no_trusted_source", "social_only"]
    assert candidates[0]["review_priority"] == "low"
    assert filtered == []


def test_instrument_scope_helpers():
    assert yfinance_symbol_for_ticker("NVDA.US") == "NVDA"
    assert yfinance_symbol_for_ticker("005930.KO") == "005930.KS"
    assert quote_type_allowed("EQUITY", "equity") is True
    assert quote_type_allowed("ETF", "equity") is False
    assert quote_type_allowed("ETF", "equity_or_etf") is True


def test_build_discovery_bundle_scores_candidates(monkeypatch):
    def fake_eodhd(from_date, to_date, limit):
        return {
            "articles": [
                {
                    "date": "2026-06-14T01:00:00+00:00",
                    "title": "NVIDIA and Microsoft lead AI capex",
                    "symbols": ["NVDA.US", "MSFT.US"],
                    "source": "eodhd",
                    "publisher": "EODHD",
                    "source_type": "news_api",
                    "trust_tier": "market_data_vendor",
                }
            ],
            "status": {"ok": True, "count": 1},
        }

    def fake_stocktwits(limit, from_date=None, to_date=None):
        return {
            "articles": [
                {
                    "date": "2026-06-14T02:00:00+00:00",
                    "title": "$NVDA trending on StockTwits",
                    "content": "$NVDA",
                    "symbols": ["NVDA.US"],
                    "source": "stocktwits_trending_symbols",
                    "publisher": "StockTwits",
                    "source_type": "social",
                    "trust_tier": "social_chatter",
                    "sentiment": {"polarity": 0.1},
                }
            ],
            "status": {"ok": True, "count": 1},
        }

    monkeypatch.setattr("stocksnet.news_sources.fetch_eodhd_discovery", fake_eodhd)
    monkeypatch.setattr("stocksnet.news_sources.fetch_stocktwits_discovery", fake_stocktwits)

    bundle = build_discovery_bundle(
        sources=["eodhd", "stocktwits"],
        to_date="2026-06-14",
        min_sources=2,
        validate_instruments=False,
    )

    assert bundle["candidates"][0]["ticker"] == "NVDA.US"
    assert bundle["candidates"][0]["source_count"] == 2
    assert bundle["candidates"][0]["trusted_source_count"] == 1
    assert bundle["candidates"][0]["review_priority"] == "high"
    assert bundle["source_status"]["eodhd"]["ok"] is True


def test_theme_fit_rejects_weak_article_only_match_for_multi_theme_request():
    candidate = {
        "ticker": "SPCX.US",
        "instrument": {
            "ok": True,
            "name": "Space Exploration Technologies",
            "sector": "Industrials",
            "industry": "Aerospace & Defense",
        },
        "evidence": [
            {"title": "SpaceX IPO arrives amid AI-driven stock market"},
            {"title": "Retail-powered debut draws investor attention"},
        ],
    }

    fit = evaluate_theme_fit(candidate, ["ai", "semiconductor", "infrastructure"])

    assert fit["matched"] is False
    assert fit["matched_themes"] == ["ai"]
    assert "retail-powered" not in " ".join(fit["evidence"])
    assert any("weak article-keyword" in reason for reason in fit["rejected_reasons"])


def test_discovery_request_themes_reject_off_topic_candidates(monkeypatch):
    def fake_eodhd(from_date, to_date, limit):
        return {
            "articles": [
                {
                    "date": "2026-06-14T01:00:00+00:00",
                    "title": "NVIDIA AI accelerators drive data center capex",
                    "symbols": ["NVDA.US"],
                    "source": "eodhd",
                    "publisher": "EODHD",
                    "source_type": "news_api",
                    "trust_tier": "market_data_vendor",
                },
                {
                    "date": "2026-06-14T01:05:00+00:00",
                    "title": "CVS pharmacy update draws investor attention",
                    "symbols": ["CVS.US"],
                    "source": "eodhd",
                    "publisher": "EODHD",
                    "source_type": "news_api",
                    "trust_tier": "market_data_vendor",
                },
            ],
            "status": {"ok": True, "count": 2},
        }

    def fake_stocktwits(limit, from_date=None, to_date=None):
        return {
            "articles": [
                {
                    "date": "2026-06-14T02:00:00+00:00",
                    "title": "$NVDA trending on AI infrastructure demand",
                    "content": "$NVDA",
                    "symbols": ["NVDA.US"],
                    "source": "stocktwits_trending_symbols",
                    "publisher": "StockTwits",
                    "source_type": "social",
                    "trust_tier": "social_chatter",
                },
                {
                    "date": "2026-06-14T02:05:00+00:00",
                    "title": "$CVS trending on healthcare chatter",
                    "content": "$CVS",
                    "symbols": ["CVS.US"],
                    "source": "stocktwits_trending_symbols",
                    "publisher": "StockTwits",
                    "source_type": "social",
                    "trust_tier": "social_chatter",
                },
            ],
            "status": {"ok": True, "count": 2},
        }

    def fake_validate(candidates, *, asset_scope, limit):
        instruments = {
            "NVDA.US": {"ok": True, "quote_type": "EQUITY", "name": "NVIDIA Corporation", "sector": "Technology", "industry": "Semiconductors"},
            "CVS.US": {"ok": True, "quote_type": "EQUITY", "name": "CVS Health Corporation", "sector": "Healthcare", "industry": "Healthcare Plans"},
        }
        for candidate in candidates:
            candidate["instrument"] = instruments[candidate["ticker"]]
        return candidates

    monkeypatch.setattr("stocksnet.news_sources.fetch_eodhd_discovery", fake_eodhd)
    monkeypatch.setattr("stocksnet.news_sources.fetch_stocktwits_discovery", fake_stocktwits)
    monkeypatch.setattr("stocksnet.news_sources.validate_discovery_instruments", fake_validate)

    bundle = build_discovery_bundle(
        request="지금 당장 투자할만한 AI / 반도체 / 인프라 종목을 추천해주세요",
        sources=["eodhd", "stocktwits"],
        to_date="2026-06-14",
        min_sources=2,
    )

    assert bundle["metadata"]["request"].startswith("지금 당장")
    assert bundle["metadata"]["scoring"]["themes"] == ["ai", "semiconductor", "infrastructure"]
    assert [candidate["ticker"] for candidate in bundle["candidates"]] == ["NVDA.US"]
    assert bundle["candidates"][0]["theme_fit"]["matched_themes"]
    assert [candidate["ticker"] for candidate in bundle["rejected_candidates"]] == ["CVS.US"]
    assert bundle["source_summary"] == {"ok": ["eodhd", "stocktwits"], "failed": []}


def test_build_discovery_bundle_fetches_sources_in_parallel(monkeypatch):
    lock = threading.Lock()
    both_started = threading.Event()
    started: list[str] = []

    def mark_started(source: str) -> None:
        with lock:
            started.append(source)
            if len(started) == 2:
                both_started.set()
        if not both_started.wait(1.0):
            raise AssertionError("discovery source fetches did not overlap")

    def fake_eodhd(from_date, to_date, limit):
        mark_started("eodhd")
        return {"articles": [], "status": {"ok": True, "count": 0}}

    def fake_stocktwits(limit, from_date=None, to_date=None):
        mark_started("stocktwits")
        return {"articles": [], "status": {"ok": True, "count": 0}}

    monkeypatch.setattr("stocksnet.news_sources.fetch_eodhd_discovery", fake_eodhd)
    monkeypatch.setattr("stocksnet.news_sources.fetch_stocktwits_discovery", fake_stocktwits)

    bundle = build_discovery_bundle(
        sources=["eodhd", "stocktwits"],
        to_date="2026-06-14",
        validate_instruments=False,
    )

    assert started == ["eodhd", "stocktwits"] or started == ["stocktwits", "eodhd"]
    assert bundle["source_status"]["eodhd"]["ok"] is True
    assert bundle["source_status"]["stocktwits"]["ok"] is True
    assert "duration_seconds" in bundle["source_status"]["stocktwits"]


def test_build_discovery_bundle_isolates_source_exceptions(monkeypatch):
    def fail_eodhd(from_date, to_date, limit):
        raise RuntimeError("discovery provider exploded")

    def fake_stocktwits(limit, from_date=None, to_date=None):
        return {
            "articles": [
                {
                    "date": "2026-06-14T02:00:00+00:00",
                    "title": "$NVDA trending on StockTwits",
                    "content": "$NVDA",
                    "symbols": ["NVDA.US"],
                    "source": "stocktwits_trending_symbols",
                    "source_type": "social",
                    "trust_tier": "social_chatter",
                }
            ],
            "status": {"ok": True, "count": 1},
        }

    monkeypatch.setattr("stocksnet.news_sources.fetch_eodhd_discovery", fail_eodhd)
    monkeypatch.setattr("stocksnet.news_sources.fetch_stocktwits_discovery", fake_stocktwits)

    bundle = build_discovery_bundle(
        sources=["eodhd", "stocktwits"],
        to_date="2026-06-14",
        min_sources=1,
        min_trusted_sources=0,
        validate_instruments=False,
    )

    assert bundle["source_status"]["eodhd"]["ok"] is False
    assert bundle["source_status"]["eodhd"]["exception_type"] == "RuntimeError"
    assert bundle["source_status"]["stocktwits"]["ok"] is True
    assert bundle["candidates"][0]["ticker"] == "NVDA.US"


def test_discovery_defaults_are_strict_review_queue():
    bundle = build_discovery_bundle(sources=["none"], to_date="2026-06-14")

    scoring = bundle["metadata"]["scoring"]
    assert bundle["metadata"]["sources"] == []
    assert scoring["half_life_days"] == 2.0
    assert scoring["min_sources"] == 2
    assert scoring["min_trusted_sources"] == 1
    assert scoring["asset_scope"] == "equity"
    assert scoring["instrument_validation_limit"] == 30
