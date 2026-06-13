#!/usr/bin/env python3
"""Read-only Federal Reserve and FRED data CLI."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


FED_BASE_URL = "https://www.federalreserve.gov"
FRED_BASE_URL = "https://api.stlouisfed.org/fred"
ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
USER_AGENT = "stocksnet/0.1 (+read-only macro research; contact: local)"

DEFAULT_FRED_SERIES = [
    "FEDFUNDS",
    "DFF",
    "DFEDTARU",
    "DFEDTARL",
    "SOFR",
    "DGS2",
    "DGS10",
    "T10Y2Y",
    "T10YIE",
    "WALCL",
    "RRPONTSYD",
    "CPIAUCSL",
    "PCEPI",
    "PCEPILFE",
    "UNRATE",
    "PAYEMS",
    "GDPC1",
]

FOMC_DOC_TYPES = {
    "statement": ("FOMC Meeting Statement", "Federal Reserve issues FOMC statement"),
    "minutes": ("Minutes",),
    "implementation_note": ("Implementation Note",),
    "press_conference": ("Press Conference Transcript",),
    "sep": ("Projection Materials", "Summary of Economic Projections"),
    "longer_run_goals": ("Statement on Longer-Run Goals",),
}


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[dict[str, str]] = []
        self._current_href: str | None = None
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        attrs_dict = {key.lower(): value for key, value in attrs}
        self._current_href = attrs_dict.get("href")
        self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or self._current_href is None:
            return
        text = " ".join(" ".join(self._chunks).split())
        if self._current_href and text:
            self.links.append({"href": self._current_href, "text": html.unescape(text)})
        self._current_href = None
        self._chunks = []


class TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        cleaned = " ".join(data.split())
        if cleaned:
            self.chunks.append(cleaned)


def load_env() -> None:
    load_dotenv(ENV_PATH, override=False)


def session() -> requests.Session:
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        status=3,
        backoff_factor=0.75,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry)
    client = requests.Session()
    client.headers.update({"User-Agent": USER_AGENT})
    client.mount("https://", adapter)
    client.mount("http://", adapter)
    return client


CLIENT = session()


def print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False))


def api_get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    try:
        response = CLIENT.get(url, params={k: v for k, v in (params or {}).items() if v is not None}, timeout=30)
    except requests.RequestException as exc:
        raise SystemExit(f"Network error while calling {url}: {exc}") from exc
    if not response.ok:
        raise SystemExit(f"HTTP {response.status_code} {response.reason} while calling {response.url}: {response.text[:1000]}")
    try:
        return response.json()
    except requests.JSONDecodeError as exc:
        raise SystemExit(f"Expected JSON from {response.url}: {response.text[:1000]}") from exc


def api_get_text(url: str, params: dict[str, Any] | None = None) -> str:
    try:
        response = CLIENT.get(url, params={k: v for k, v in (params or {}).items() if v is not None}, timeout=30)
    except requests.RequestException as exc:
        raise SystemExit(f"Network error while calling {url}: {exc}") from exc
    if not response.ok:
        raise SystemExit(f"HTTP {response.status_code} {response.reason} while calling {response.url}: {response.text[:1000]}")
    return response.text


def fred_api_key(required: bool = True) -> str | None:
    key = os.environ.get("FRED_API_KEY")
    if required and not key:
        raise SystemExit("Missing FRED_API_KEY in .env. Get one from https://fred.stlouisfed.org/docs/api/api_key.html")
    return key


def default_from(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def parse_symbols(values: list[str] | None) -> list[str]:
    symbols: list[str] = []
    for value in values or []:
        symbols.extend(part.strip() for part in value.split(",") if part.strip())
    return symbols


def fred_series_observations(series_id: str, start_date: str | None, end_date: str | None, realtime_start: str | None = None, realtime_end: str | None = None) -> dict[str, Any]:
    payload = api_get_json(
        f"{FRED_BASE_URL}/series/observations",
        {
            "series_id": series_id,
            "api_key": fred_api_key(),
            "file_type": "json",
            "observation_start": start_date,
            "observation_end": end_date,
            "realtime_start": realtime_start,
            "realtime_end": realtime_end,
        },
    )
    observations = payload.get("observations", []) if isinstance(payload, dict) else []
    return {
        "series_id": series_id,
        "observation_start": start_date,
        "observation_end": end_date,
        "realtime_start": realtime_start,
        "realtime_end": realtime_end,
        "observations": observations,
    }


def fed_links(url: str) -> list[dict[str, str]]:
    parser = LinkParser()
    parser.feed(api_get_text(url))
    return [{"text": link["text"], "url": urljoin(url, link["href"])} for link in parser.links]


def classify_fomc_doc(link_text: str, url: str) -> str | None:
    text = " ".join(link_text.split()).lower()
    lower_url = url.lower()
    for doc_type, markers in FOMC_DOC_TYPES.items():
        if any(marker.lower() in text for marker in markers):
            return doc_type
    if "monetary" in lower_url and lower_url.endswith("a.htm"):
        return "statement"
    if "monetary" in lower_url and re.search(r"a\d+\.htm$", lower_url):
        return "implementation_note"
    if "fomcminutes" in lower_url:
        return "minutes"
    if "fomcprojtabl" in lower_url or "fomcprojmaterials" in lower_url:
        return "sep"
    return None


def extract_release_time(context: str) -> str | None:
    match = re.search(r"Released\s+([^)]+)", context, flags=re.IGNORECASE)
    if match:
        return " ".join(match.group(1).split())
    return None


def parse_calendar_links(year: int | None = None) -> list[dict[str, Any]]:
    calendar_url = f"{FED_BASE_URL}/monetarypolicy/fomccalendars.htm"
    links = fed_links(calendar_url)
    meetings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for link in links:
        url = link["url"]
        text = link["text"]
        if "/monetarypolicy/fomc" not in url or not url.endswith(".htm"):
            continue
        year_match = re.search(r"(20\d{2})", url)
        if year and (not year_match or int(year_match.group(1)) != year):
            continue
        if url in seen:
            continue
        seen.add(url)
        meetings.append({"text": text, "url": url, "year": int(year_match.group(1)) if year_match else None})
    return meetings


def fetch_fomc_docs(year: int | None = None, include_text: bool = False, limit: int | None = None) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    meetings = parse_calendar_links(year)
    for meeting in meetings:
        page_text = api_get_text(meeting["url"])
        parser = LinkParser()
        parser.feed(page_text)
        page_links = [{"text": link["text"], "url": urljoin(meeting["url"], link["href"])} for link in parser.links]
        for link in page_links:
            doc_type = classify_fomc_doc(link["text"], link["url"])
            if doc_type is None:
                continue
            if not (link["url"].endswith(".htm") or link["url"].endswith(".html")):
                continue
            context_start = max(0, page_text.find(link["text"]) - 160)
            context_end = page_text.find(link["text"]) + 260 if link["text"] in page_text else context_start + 420
            doc = {
                "document_type": doc_type,
                "label": link["text"],
                "meeting_page": meeting["url"],
                "meeting_year": meeting["year"],
                "url": link["url"],
                "released": extract_release_time(page_text[context_start:context_end]),
            }
            if include_text:
                text = fetch_document_text(link["url"])
                doc["text"] = text
                doc["text_hash"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            docs.append(doc)
            if limit and len(docs) >= limit:
                return docs
    return docs


def fetch_document_text(url: str) -> str:
    parser = TextParser()
    parser.feed(api_get_text(url))
    text = "\n".join(parser.chunks)
    # Keep the output useful but avoid embedding the whole global nav repeatedly.
    markers = [
        "For release at",
        "Federal Reserve issues FOMC statement",
        "Minutes of the Federal Open Market Committee",
        "Implementation Note issued",
        "Summary of Economic Projections",
    ]
    starts = [text.find(marker) for marker in markers if text.find(marker) >= 0]
    if starts:
        text = text[min(starts):]
    return text[:50000]


def fed_rss(feed: str = "monetary", limit: int = 20) -> list[dict[str, str | None]]:
    feed_map = {
        "monetary": f"{FED_BASE_URL}/feeds/press_monetary.xml",
        "all_press": f"{FED_BASE_URL}/feeds/press_all.xml",
    }
    url = feed_map.get(feed, feed)
    text = api_get_text(url)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return [{
            "title": "Federal Reserve RSS unavailable",
            "link": url,
            "published": None,
            "description": f"RSS parse failed: {exc}",
        }]
    items = []
    for item in root.findall(".//item")[:limit]:
        items.append({
            "title": item.findtext("title"),
            "link": item.findtext("link"),
            "published": item.findtext("pubDate"),
            "description": item.findtext("description"),
        })
    return items


def build_fed_dossier(args: argparse.Namespace) -> dict[str, Any]:
    as_of = args.as_of or date.today().isoformat()
    from_date = args.from_date or default_from(args.days)
    series_ids = parse_symbols(args.series) or DEFAULT_FRED_SERIES
    return {
        "metadata": {
            "source": "Federal Reserve Board / FRED",
            "as_of": as_of,
            "from": from_date,
            "to": as_of,
            "fetched_at": datetime.now(UTC).isoformat(),
            "vintage_policy": "latest" if not args.realtime_start else "realtime",
            "notes": [
                "FRED observations require FRED_API_KEY.",
                "FOMC documents are fetched from federalreserve.gov public pages.",
                "For historical backtests, use realtime_start/realtime_end or ALFRED vintage workflows where available.",
            ],
        },
        "fred": {
            series_id: fred_series_observations(series_id, from_date, as_of, args.realtime_start, args.realtime_end)
            for series_id in series_ids
        },
        "fomc": {
            "documents": fetch_fomc_docs(args.year, include_text=args.include_text, limit=args.doc_limit),
            "monetary_policy_rss": fed_rss("monetary", limit=args.rss_limit),
        },
    }


def command_fred_series(args: argparse.Namespace) -> None:
    series_ids = parse_symbols(args.series)
    if not series_ids:
        raise SystemExit("At least one FRED series ID is required.")
    payload = {
        series_id: fred_series_observations(series_id, args.from_date, args.to_date, args.realtime_start, args.realtime_end)
        for series_id in series_ids
    }
    print_json(payload)


def command_fomc_calendar(args: argparse.Namespace) -> None:
    print_json(parse_calendar_links(args.year))


def command_fomc_docs(args: argparse.Namespace) -> None:
    print_json(fetch_fomc_docs(args.year, include_text=args.include_text, limit=args.limit))


def command_rss(args: argparse.Namespace) -> None:
    print_json(fed_rss(args.feed, args.limit))


def command_fed_dossier(args: argparse.Namespace) -> None:
    print_json(build_fed_dossier(args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only Federal Reserve and FRED data CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    fred = subparsers.add_parser("fred-series", help="Fetch FRED series observations")
    fred.add_argument("series", nargs="+", help="FRED series IDs separated by spaces or commas")
    fred.add_argument("--from", dest="from_date")
    fred.add_argument("--to", dest="to_date")
    fred.add_argument("--realtime-start")
    fred.add_argument("--realtime-end")
    fred.set_defaults(func=command_fred_series)

    calendar = subparsers.add_parser("fomc-calendar", help="List FOMC meeting/document pages from federalreserve.gov")
    calendar.add_argument("--year", type=int)
    calendar.set_defaults(func=command_fomc_calendar)

    docs = subparsers.add_parser("fomc-docs", help="List or fetch FOMC official documents")
    docs.add_argument("--year", type=int)
    docs.add_argument("--include-text", action="store_true")
    docs.add_argument("--limit", type=int)
    docs.set_defaults(func=command_fomc_docs)

    rss = subparsers.add_parser("rss", help="Fetch Federal Reserve RSS feed items")
    rss.add_argument("--feed", default="monetary", help="monetary, all_press, or a full RSS URL")
    rss.add_argument("--limit", type=int, default=20)
    rss.set_defaults(func=command_rss)

    dossier = subparsers.add_parser("fed-dossier", help="Build a Fed/FRED macro research bundle")
    dossier.add_argument("--as-of")
    dossier.add_argument("--from", dest="from_date")
    dossier.add_argument("--days", type=int, default=365)
    dossier.add_argument("--series", nargs="*", help="FRED series IDs; defaults to core Fed/macro set")
    dossier.add_argument("--year", type=int, help="Restrict FOMC document page scan to a year")
    dossier.add_argument("--include-text", action="store_true", help="Include FOMC document text and hashes")
    dossier.add_argument("--doc-limit", type=int)
    dossier.add_argument("--rss-limit", type=int, default=20)
    dossier.add_argument("--realtime-start")
    dossier.add_argument("--realtime-end")
    dossier.set_defaults(func=command_fed_dossier)

    return parser


def main() -> None:
    load_env()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
