import argparse
import importlib.util
from pathlib import Path


SPEC = importlib.util.spec_from_file_location("fed_script", Path(__file__).resolve().parents[1] / "scripts" / "fed.py")
fed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fed)


CALENDAR_HTML = """
<html><body>
<a href="/monetarypolicy/fomcpresconf20260429.htm">April 28-29, 2026 FOMC Meeting</a>
</body></html>
"""

MEETING_HTML = """
<html><body>
<p>FOMC Meeting Statement: <a href="/newsevents/pressreleases/monetary20260429a.htm">HTML</a> (Released April 29, 2026 at 2:00 p.m.)</p>
<p>Implementation Note <a href="/newsevents/pressreleases/monetary20260429a1.htm">HTML</a> (Released April 29, 2026 at 2:00 p.m.)</p>
<p>Minutes: <a href="/monetarypolicy/fomcminutes20260429.htm">HTML</a> (Released May 20, 2026 at 2:00 p.m.)</p>
</body></html>
"""

DOC_HTML = """
<html><head><style>.x{}</style></head><body>
<nav>Global navigation</nav>
<main>Federal Reserve issues FOMC statement The Committee decided to maintain the target range.</main>
</body></html>
"""

RSS_XML = """
<rss><channel>
<item><title>Federal Reserve issues FOMC statement</title><link>https://example.test/a</link><pubDate>Wed, 29 Apr 2026 18:00:00 GMT</pubDate><description>Policy decision</description></item>
</channel></rss>
"""


def test_parse_calendar_links(monkeypatch):
    monkeypatch.setattr(fed, "api_get_text", lambda url, params=None: CALENDAR_HTML)
    meetings = fed.parse_calendar_links(2026)
    assert meetings == [
        {
            "text": "April 28-29, 2026 FOMC Meeting",
            "url": "https://www.federalreserve.gov/monetarypolicy/fomcpresconf20260429.htm",
            "year": 2026,
        }
    ]


def test_fetch_fomc_docs(monkeypatch):
    def fake_text(url, params=None):
        if url.endswith("fomccalendars.htm"):
            return CALENDAR_HTML
        if url.endswith("fomcpresconf20260429.htm"):
            return MEETING_HTML
        return DOC_HTML

    monkeypatch.setattr(fed, "api_get_text", fake_text)
    docs = fed.fetch_fomc_docs(2026, include_text=True)
    assert {doc["document_type"] for doc in docs} >= {"statement", "minutes", "implementation_note"}
    statement = next(doc for doc in docs if doc["document_type"] == "statement")
    assert statement["text_hash"]
    assert "target range" in statement["text"]


def test_fed_rss(monkeypatch):
    monkeypatch.setattr(fed, "api_get_text", lambda url, params=None: RSS_XML)
    items = fed.fed_rss("monetary", 1)
    assert items[0]["title"] == "Federal Reserve issues FOMC statement"


def test_fed_rss_parse_failure_degrades(monkeypatch):
    monkeypatch.setattr(fed, "api_get_text", lambda url, params=None: "<html>not rss")
    items = fed.fed_rss("monetary", 1)
    assert items[0]["title"] == "Federal Reserve RSS unavailable"
    assert "RSS parse failed" in items[0]["description"]


def test_build_dossier_uses_fred_and_fomc(monkeypatch):
    monkeypatch.setattr(fed, "fred_series_observations", lambda series_id, *args: {"series_id": series_id, "observations": [{"date": "2026-01-01", "value": "4.5"}]})
    monkeypatch.setattr(fed, "fetch_fomc_docs", lambda *args, **kwargs: [{"document_type": "statement", "url": "https://example.test"}])
    monkeypatch.setattr(fed, "fed_rss", lambda *args, **kwargs: [{"title": "x"}])
    args = argparse.Namespace(
        as_of="2026-06-13",
        from_date="2026-01-01",
        days=365,
        series=["DGS2", "DGS10"],
        year=2026,
        include_text=False,
        doc_limit=None,
        rss_limit=1,
        realtime_start=None,
        realtime_end=None,
    )
    dossier = fed.build_fed_dossier(args)
    assert dossier["metadata"]["source"] == "Federal Reserve Board / FRED"
    assert set(dossier["fred"]) == {"DGS2", "DGS10"}
    assert dossier["fomc"]["documents"][0]["document_type"] == "statement"
