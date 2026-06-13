import json

from stocksnet.news_sources import build_news_bundle, load_manual_articles, merge_news_bundle, parse_rss_feed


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
        "tags": ["company_official"],
    }

    articles = parse_rss_feed(rss, "NVDA.US", source)

    assert len(articles) == 1
    assert articles[0]["source"] == "nvidia_test"
    assert articles[0]["trust_tier"] == "primary_official"
    assert articles[0]["content"] == "Company official update."


def test_build_news_bundle_manual_only_and_merge(tmp_path):
    path = tmp_path / "manual.json"
    path.write_text(json.dumps({"title": "Company raises guidance", "content": "Management raises outlook.", "sentiment": 0.6}), encoding="utf-8")

    bundle = build_news_bundle("AAPL.US", sources=["none"], manual_paths=[str(path)], to_date="2026-06-14")

    assert bundle["source_status"]["manual"]["count"] == 1
    assert bundle["analysis"]["stance"] == "bullish"

    dossier = {"metadata": {"ticker": "AAPL.US", "to": "2026-06-14"}, "news": {"articles": []}}
    merged = merge_news_bundle(dossier, bundle, "AAPL.US")

    assert merged["news"]["articles"][0]["title"] == "Company raises guidance"
    assert merged["news"]["analysis"]["article_count_deduped"] == 1
