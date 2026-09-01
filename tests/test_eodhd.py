from pathlib import Path
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import eodhd  # noqa: E402


def test_news_word_weight_window_is_capped_to_100_inclusive_days():
    assert eodhd.news_word_weight_from_date("2025-09-03", "2026-09-02") == "2026-05-26"


def test_news_word_weight_window_preserves_shorter_request():
    assert eodhd.news_word_weight_from_date("2026-08-20", "2026-09-02") == "2026-08-20"


def test_eodhd_news_without_origin_is_explicitly_low_trust():
    articles = eodhd.normalize_eodhd_news_articles([{"title": "AAPL update", "symbols": ["AAPL.US"]}])

    assert articles[0]["source"] == "eodhd"
    assert articles[0]["publisher"] == "EODHD (origin unavailable)"
    assert articles[0]["source_type"] == "news_api"
    assert articles[0]["trust_tier"] == "open_aggregator"
    assert articles[0]["provenance_verified"] is False


def test_eodhd_error_redaction_removes_query_and_json_secrets():
    message = 'GET https://example.test?api_token=abc123&x=1 {"api_key":"secret456"} Bearer token789'

    redacted = eodhd.redact_sensitive_text(message)

    assert "abc123" not in redacted
    assert "secret456" not in redacted
    assert "token789" not in redacted
