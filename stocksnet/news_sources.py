"""Multi-source news ingestion helpers.

All adapters return EODHD-like article dictionaries so the deterministic
`stocksnet.news.analyze_news` layer remains the single scoring path.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
import html
import json
import os
from pathlib import Path
import re
import time
from typing import Any
import xml.etree.ElementTree as ET

import requests

from stocksnet.news import analyze_news, clean_text, number, parse_dt


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT_DIR / "config" / "news_sources.json"
USER_AGENT = os.environ.get("STOCKSNET_USER_AGENT", "stocksnet/0.1 personal-investment-research")
DEFAULT_SOURCES = ("eodhd", "alpha_vantage", "yfinance", "stocktwits", "reddit", "gdelt", "sec", "rss")


def ticker_root(ticker: str) -> str:
    return str(ticker or "").split(".")[0].upper()


def default_from(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def load_registry(path: str | Path | None = None) -> dict[str, Any]:
    registry_path = Path(path) if path else DEFAULT_REGISTRY
    if not registry_path.exists():
        return {"rss_sources": [], "subreddits": [], "global_news_queries": []}
    return json.loads(registry_path.read_text(encoding="utf-8"))


def strip_html(value: Any) -> str:
    text = str(value or "")
    if "<!-- SC_OFF -->" in text and "<!-- SC_ON -->" in text:
        text = text.split("<!-- SC_OFF -->", 1)[1].split("<!-- SC_ON -->", 1)[0]
    text = re.sub(r"<[^>]+>", " ", text)
    return clean_text(html.unescape(text))


def to_iso_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), UTC).isoformat()
    parsed = parse_dt(value)
    if parsed:
        return parsed.isoformat()
    try:
        return parsedate_to_datetime(str(value)).astimezone(UTC).isoformat()
    except (TypeError, ValueError, IndexError, OverflowError):
        return clean_text(value)


def within_date_range(value: Any, from_date: str | None, to_date: str | None) -> bool:
    parsed = parse_dt(value)
    if parsed is None:
        return True
    if from_date and parsed.date() < datetime.fromisoformat(from_date).date():
        return False
    if to_date and parsed.date() > datetime.fromisoformat(to_date).date():
        return False
    return True


def article(
    *,
    ticker: str,
    title: Any,
    content: Any = "",
    link: Any = "",
    published_at: Any = None,
    source: str,
    publisher: str | None = None,
    source_type: str,
    trust_tier: str = "",
    tags: list[str] | None = None,
    sentiment: Any = None,
) -> dict[str, Any]:
    polarity = number(sentiment)
    payload: dict[str, Any] = {
        "date": to_iso_date(published_at),
        "title": clean_text(title),
        "content": strip_html(content),
        "link": clean_text(link),
        "symbols": [ticker],
        "tags": tags or [],
        "source": source,
        "publisher": publisher or source,
        "source_type": source_type,
        "trust_tier": trust_tier,
    }
    if polarity is not None:
        payload["sentiment"] = {"polarity": max(-1.0, min(1.0, polarity))}
    return payload


def fetch_json(url: str, params: dict[str, Any] | None = None, timeout: float = 20.0) -> Any:
    response = requests.get(url, params={k: v for k, v in (params or {}).items() if v is not None}, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=timeout)
    response.raise_for_status()
    return response.json()


def fetch_text(url: str, params: dict[str, Any] | None = None, timeout: float = 20.0) -> str:
    response = requests.get(url, params={k: v for k, v in (params or {}).items() if v is not None}, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    response.raise_for_status()
    return response.text


def fetch_eodhd(ticker: str, from_date: str, to_date: str, limit: int) -> dict[str, Any]:
    token = os.environ.get("EODHD_API_KEY") or os.environ.get("EODHD_API_TOKEN")
    if not token:
        return {"articles": [], "sentiment": None, "status": {"ok": False, "reason": "missing EODHD_API_KEY"}}
    base_url = os.environ.get("EODHD_BASE_URL", "https://eodhd.com/api")
    params = {"api_token": token, "fmt": "json"}
    articles = fetch_json(f"{base_url}/news", {**params, "s": ticker, "from": from_date, "to": to_date, "limit": limit})
    sentiment = fetch_json(f"{base_url}/sentiments", {**params, "s": ticker, "from": from_date, "to": to_date})
    normalized = []
    for item in articles if isinstance(articles, list) else []:
        if isinstance(item, dict):
            item = {**item, "source": item.get("source") or "eodhd", "publisher": item.get("publisher") or "EODHD", "source_type": "news_api"}
            normalized.append(item)
    return {"articles": normalized, "sentiment": sentiment, "status": {"ok": True, "count": len(normalized)}}


def fetch_alpha_vantage(ticker: str, from_date: str, to_date: str, limit: int) -> dict[str, Any]:
    token = os.environ.get("ALPHA_VANTAGE_API_KEY")
    if not token:
        return {"articles": [], "status": {"ok": False, "reason": "missing ALPHA_VANTAGE_API_KEY"}}
    params = {
        "function": "NEWS_SENTIMENT",
        "tickers": ticker_root(ticker),
        "time_from": datetime.fromisoformat(from_date).strftime("%Y%m%dT0000"),
        "time_to": datetime.fromisoformat(to_date).strftime("%Y%m%dT2359"),
        "limit": limit,
        "apikey": token,
    }
    payload = fetch_json("https://www.alphavantage.co/query", params)
    if not isinstance(payload, dict) or not isinstance(payload.get("feed"), list):
        return {"articles": [], "status": {"ok": False, "reason": "unexpected response", "payload": payload}}
    articles = []
    root = ticker_root(ticker)
    for item in payload["feed"][:limit]:
        ticker_sentiment = item.get("ticker_sentiment") if isinstance(item.get("ticker_sentiment"), list) else []
        score = item.get("overall_sentiment_score")
        for row in ticker_sentiment:
            if isinstance(row, dict) and str(row.get("ticker") or "").upper() == root:
                score = row.get("ticker_sentiment_score") or score
                break
        published = None
        if item.get("time_published"):
            try:
                published = datetime.strptime(item["time_published"], "%Y%m%dT%H%M").replace(tzinfo=UTC).isoformat()
            except ValueError:
                published = item.get("time_published")
        articles.append(article(
            ticker=ticker,
            title=item.get("title"),
            content=item.get("summary"),
            link=item.get("url"),
            published_at=published,
            source="alpha_vantage",
            publisher=item.get("source") or "Alpha Vantage",
            source_type="news_api",
            trust_tier="market_data_vendor",
            tags=["alpha_vantage", *(item.get("topics") or [])],
            sentiment=score,
        ))
    return {"articles": articles, "status": {"ok": True, "count": len(articles)}}


def fetch_yfinance(ticker: str, from_date: str, to_date: str, limit: int) -> dict[str, Any]:
    try:
        import yfinance as yf
    except ImportError:
        return {"articles": [], "status": {"ok": False, "reason": "yfinance is not installed"}}
    try:
        items = yf.Ticker(ticker_root(ticker)).get_news(count=limit)
    except Exception as exc:
        return {"articles": [], "status": {"ok": False, "reason": str(exc)}}
    articles = []
    for item in items or []:
        content = item.get("content") if isinstance(item.get("content"), dict) else item
        provider = content.get("provider") if isinstance(content.get("provider"), dict) else {}
        url_obj = content.get("canonicalUrl") or content.get("clickThroughUrl") or {}
        published = content.get("pubDate") or content.get("displayTime")
        if not within_date_range(published, from_date, to_date):
            continue
        articles.append(article(
            ticker=ticker,
            title=content.get("title"),
            content=content.get("summary"),
            link=url_obj.get("url") if isinstance(url_obj, dict) else content.get("link"),
            published_at=published,
            source="yfinance",
            publisher=provider.get("displayName") or content.get("publisher") or "Yahoo Finance",
            source_type="news_api",
            trust_tier="market_data_vendor",
            tags=["yfinance"],
        ))
    return {"articles": articles, "status": {"ok": True, "count": len(articles)}}


def fetch_stocktwits(ticker: str, limit: int) -> dict[str, Any]:
    payload = fetch_json(f"https://api.stocktwits.com/api/2/streams/symbol/{ticker_root(ticker)}.json")
    messages = payload.get("messages", []) if isinstance(payload, dict) else []
    articles = []
    for msg in messages[:limit]:
        entities = msg.get("entities") if isinstance(msg.get("entities"), dict) else {}
        sentiment_obj = entities.get("sentiment") if isinstance(entities.get("sentiment"), dict) else {}
        sentiment = {"Bullish": 0.45, "Bearish": -0.45}.get(sentiment_obj.get("basic"))
        user = msg.get("user") if isinstance(msg.get("user"), dict) else {}
        articles.append(article(
            ticker=ticker,
            title=f"StockTwits @{user.get('username', '?')}: {clean_text(msg.get('body'), 120)}",
            content=msg.get("body"),
            link=f"https://stocktwits.com/message/{msg.get('id')}" if msg.get("id") else "",
            published_at=msg.get("created_at"),
            source="stocktwits",
            publisher="StockTwits",
            source_type="social",
            trust_tier="social_chatter",
            tags=["stocktwits", sentiment_obj.get("basic") or "unlabeled"],
            sentiment=sentiment,
        ))
    return {"articles": articles, "status": {"ok": True, "count": len(articles)}}


def fetch_reddit(ticker: str, subreddits: list[str], limit_per_sub: int) -> dict[str, Any]:
    articles = []
    status: dict[str, Any] = {"ok": True, "subreddits": {}}
    for index, sub in enumerate(subreddits):
        if index:
            time.sleep(0.35)
        params = {"q": ticker_root(ticker), "restrict_sr": "on", "sort": "new", "t": "week", "limit": limit_per_sub}
        try:
            payload = fetch_json(f"https://www.reddit.com/r/{sub}/search.json", params, timeout=12)
            posts = [(child.get("data") or {}) for child in ((payload.get("data") or {}).get("children") or []) if isinstance(child, dict)]
            status["subreddits"][sub] = {"ok": True, "format": "json", "count": len(posts)}
        except (requests.RequestException, ValueError):
            text = fetch_text(f"https://www.reddit.com/r/{sub}/search.rss", params, timeout=12)
            root = ET.fromstring(text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            posts = []
            for entry in root.findall("atom:entry", ns)[:limit_per_sub]:
                link_el = entry.find("atom:link", ns)
                posts.append({
                    "title": (entry.findtext("atom:title", default="", namespaces=ns) or ""),
                    "selftext": strip_html(entry.findtext("atom:content", default="", namespaces=ns)),
                    "created": entry.findtext("atom:published", default="", namespaces=ns),
                    "permalink": link_el.get("href") if link_el is not None else "",
                })
            status["subreddits"][sub] = {"ok": True, "format": "rss", "count": len(posts)}
        for post in posts:
            published = post.get("created_utc") or post.get("created")
            articles.append(article(
                ticker=ticker,
                title=post.get("title"),
                content=post.get("selftext"),
                link=("https://www.reddit.com" + post.get("permalink")) if str(post.get("permalink", "")).startswith("/") else post.get("permalink"),
                published_at=published,
                source=f"reddit_{sub}",
                publisher=f"Reddit r/{sub}",
                source_type="social",
                trust_tier="social_chatter",
                tags=["reddit", sub],
            ))
    status["count"] = len(articles)
    return {"articles": articles, "status": status}


def fetch_gdelt(ticker: str, from_date: str, to_date: str, limit: int, global_queries: list[str] | None = None) -> dict[str, Any]:
    query = ticker_root(ticker)
    if ticker_root(ticker) in {"SPY", "QQQ", "DIA"} and global_queries:
        query = " OR ".join(f"({item})" for item in global_queries[:3])
    params = {
        "query": query,
        "mode": "artlist",
        "format": "json",
        "maxrecords": min(limit, 250),
        "sort": "HybridRel",
        "startdatetime": datetime.fromisoformat(from_date).strftime("%Y%m%d000000"),
        "enddatetime": datetime.fromisoformat(to_date).strftime("%Y%m%d235959"),
    }
    payload = fetch_json("https://api.gdeltproject.org/api/v2/doc/doc", params, timeout=30)
    rows = payload.get("articles", []) if isinstance(payload, dict) else []
    articles = [
        article(
            ticker=ticker,
            title=row.get("title"),
            content=row.get("seendate"),
            link=row.get("url"),
            published_at=row.get("seendate"),
            source="gdelt",
            publisher=row.get("sourceCommonName") or row.get("domain") or "GDELT",
            source_type="news_search",
            trust_tier="open_aggregator",
            tags=["gdelt", row.get("language") or ""],
        )
        for row in rows[:limit]
        if isinstance(row, dict)
    ]
    return {"articles": articles, "status": {"ok": True, "count": len(articles), "query": query}}


def fetch_sec_submissions(ticker: str, limit: int) -> dict[str, Any]:
    companies = fetch_json("https://www.sec.gov/files/company_tickers.json", timeout=30)
    root = ticker_root(ticker)
    match = None
    for row in companies.values() if isinstance(companies, dict) else []:
        if isinstance(row, dict) and str(row.get("ticker") or "").upper() == root:
            match = row
            break
    if not match:
        return {"articles": [], "status": {"ok": False, "reason": "ticker not found in SEC company_tickers.json"}}
    cik = str(match["cik_str"]).zfill(10)
    payload = fetch_json(f"https://data.sec.gov/submissions/CIK{cik}.json", timeout=30)
    recent = (payload.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accessions = recent.get("accessionNumber") or []
    docs = recent.get("primaryDocument") or []
    reports = recent.get("reportDate") or []
    articles = []
    for idx, form in enumerate(forms[:limit]):
        accession = accessions[idx] if idx < len(accessions) else ""
        primary_doc = docs[idx] if idx < len(docs) else ""
        accession_path = str(accession).replace("-", "")
        link = f"https://www.sec.gov/Archives/edgar/data/{int(match['cik_str'])}/{accession_path}/{primary_doc}" if accession and primary_doc else ""
        filing_date = dates[idx] if idx < len(dates) else None
        report_date = reports[idx] if idx < len(reports) else None
        articles.append(article(
            ticker=ticker,
            title=f"SEC {form} filing: {payload.get('name') or match.get('title')}",
            content=f"form={form}; filing_date={filing_date}; report_date={report_date}; accession={accession}",
            link=link,
            published_at=filing_date,
            source="sec_edgar",
            publisher="SEC EDGAR",
            source_type="filing",
            trust_tier="primary_official",
            tags=["sec", str(form)],
        ))
    return {"articles": articles, "status": {"ok": True, "count": len(articles), "cik": cik}}


def parse_rss_feed(text: str, ticker: str, source: dict[str, Any]) -> list[dict[str, Any]]:
    root = ET.fromstring(text)
    articles = []
    for item in root.findall(".//item"):
        encoded = ""
        dc_date = ""
        for child in item:
            if child.tag.endswith("encoded"):
                encoded = child.text or ""
            if child.tag.endswith("date"):
                dc_date = child.text or dc_date
        articles.append(article(
            ticker=ticker,
            title=item.findtext("title"),
            content=encoded or item.findtext("description"),
            link=item.findtext("link") or item.findtext("guid"),
            published_at=item.findtext("pubDate") or dc_date,
            source=source.get("source_id", "rss"),
            publisher=source.get("publisher") or source.get("source_id") or "RSS",
            source_type="rss",
            trust_tier=source.get("trust_tier", ""),
            tags=source.get("tags") or [],
        ))
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", ns):
        link_el = entry.find("atom:link", ns)
        articles.append(article(
            ticker=ticker,
            title=entry.findtext("atom:title", default="", namespaces=ns),
            content=entry.findtext("atom:summary", default="", namespaces=ns) or entry.findtext("atom:content", default="", namespaces=ns),
            link=link_el.get("href") if link_el is not None else "",
            published_at=entry.findtext("atom:published", default="", namespaces=ns) or entry.findtext("atom:updated", default="", namespaces=ns),
            source=source.get("source_id", "rss"),
            publisher=source.get("publisher") or source.get("source_id") or "RSS",
            source_type="rss",
            trust_tier=source.get("trust_tier", ""),
            tags=source.get("tags") or [],
        ))
    return articles


def fetch_registry_rss(ticker: str, registry: dict[str, Any], from_date: str, to_date: str, limit: int, include_global: bool = False) -> dict[str, Any]:
    wanted = {ticker.upper(), ticker_root(ticker), "GLOBAL_MACRO" if include_global else ""}
    articles = []
    status: dict[str, Any] = {"ok": True, "feeds": {}}
    for source in registry.get("rss_sources", []):
        hints = {str(item).upper() for item in source.get("entity_hints", [])}
        if not wanted.intersection(hints):
            continue
        try:
            parsed = parse_rss_feed(fetch_text(source["url"], timeout=20), ticker, source)
            parsed = [item for item in parsed if within_date_range(item.get("date"), from_date, to_date)]
            articles.extend(parsed[:limit])
            status["feeds"][source.get("source_id", source["url"])] = {"ok": True, "count": len(parsed[:limit])}
        except (requests.RequestException, ET.ParseError, KeyError) as exc:
            status["feeds"][source.get("source_id", source.get("url", "unknown"))] = {"ok": False, "reason": str(exc)}
    status["count"] = len(articles)
    return {"articles": articles, "status": status}


def normalize_manual_article(payload: dict[str, Any], ticker: str) -> dict[str, Any]:
    title = payload.get("title") or payload.get("headline")
    if not title:
        raise ValueError("Manual article requires title or headline.")
    symbols = payload.get("symbols") if isinstance(payload.get("symbols"), list) else [ticker]
    sentiment = payload.get("sentiment")
    if isinstance(sentiment, dict):
        sentiment = sentiment.get("polarity")
    normalized = article(
        ticker=ticker,
        title=title,
        content=payload.get("content") or payload.get("summary") or payload.get("notes"),
        link=payload.get("link") or payload.get("url"),
        published_at=payload.get("date") or payload.get("published_at"),
        source=payload.get("source") or payload.get("publisher") or "manual",
        publisher=payload.get("publisher") or payload.get("source") or "Manual",
        source_type=payload.get("source_type") or "manual",
        trust_tier=payload.get("trust_tier") or "user_supplied",
        tags=payload.get("tags") if isinstance(payload.get("tags"), list) else ["manual"],
        sentiment=sentiment,
    )
    normalized["symbols"] = symbols
    return normalized


def load_manual_articles(paths: list[str] | None, ticker: str) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    for raw_path in paths or []:
        path = Path(raw_path)
        text = path.read_text(encoding="utf-8")
        try:
            payload = json.loads(text)
            if isinstance(payload, dict) and isinstance(payload.get("news"), dict):
                payload = payload["news"].get("articles", [])
            elif isinstance(payload, dict) and isinstance(payload.get("articles"), list):
                payload = payload["articles"]
            elif isinstance(payload, dict):
                payload = [payload]
        except json.JSONDecodeError:
            payload = [json.loads(line) for line in text.splitlines() if line.strip()]
        if not isinstance(payload, list):
            raise ValueError(f"Manual input must be a JSON object, JSON array, or JSONL file: {path}")
        articles.extend(normalize_manual_article(item, ticker) for item in payload if isinstance(item, dict))
    return articles


def parse_sources(values: list[str] | None) -> list[str]:
    if not values:
        return list(DEFAULT_SOURCES)
    parsed: list[str] = []
    for value in values:
        parsed.extend(item.strip() for item in value.split(",") if item.strip())
    if "none" in parsed:
        return []
    if "all" in parsed:
        return list(DEFAULT_SOURCES)
    return parsed


def build_news_bundle(
    ticker: str,
    *,
    sources: list[str] | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    days: int = 14,
    limit: int = 20,
    registry_path: str | None = None,
    manual_paths: list[str] | None = None,
    include_global: bool = False,
) -> dict[str, Any]:
    to_date = to_date or date.today().isoformat()
    from_date = from_date or default_from(days)
    registry = load_registry(registry_path)
    selected = parse_sources(sources)
    articles: list[dict[str, Any]] = []
    source_status: dict[str, Any] = {}
    sentiment_payload = None

    for source in selected:
        try:
            if source == "eodhd":
                result = fetch_eodhd(ticker, from_date, to_date, limit)
                sentiment_payload = result.get("sentiment") or sentiment_payload
            elif source == "alpha_vantage":
                result = fetch_alpha_vantage(ticker, from_date, to_date, limit)
            elif source == "yfinance":
                result = fetch_yfinance(ticker, from_date, to_date, limit)
            elif source == "stocktwits":
                result = fetch_stocktwits(ticker, limit)
            elif source == "reddit":
                result = fetch_reddit(ticker, registry.get("subreddits", []), max(1, min(10, limit // 3 or 1)))
            elif source == "gdelt":
                result = fetch_gdelt(ticker, from_date, to_date, limit, registry.get("global_news_queries", []))
            elif source == "sec":
                result = fetch_sec_submissions(ticker, limit)
            elif source == "rss":
                result = fetch_registry_rss(ticker, registry, from_date, to_date, limit, include_global)
            else:
                result = {"articles": [], "status": {"ok": False, "reason": f"unknown source {source!r}"}}
        except Exception as exc:
            result = {"articles": [], "status": {"ok": False, "reason": str(exc)}}
        articles.extend(result.get("articles") or [])
        source_status[source] = result.get("status") or {"ok": True, "count": len(result.get("articles") or [])}

    manual_articles = load_manual_articles(manual_paths, ticker)
    if manual_articles:
        articles.extend(manual_articles)
        source_status["manual"] = {"ok": True, "count": len(manual_articles)}

    analysis = analyze_news(ticker, articles, sentiment_payload, None, to_date).to_dict()
    return {
        "metadata": {
            "ticker": ticker,
            "from": from_date,
            "to": to_date,
            "sources": selected,
            "manual_paths": manual_paths or [],
        },
        "articles": articles,
        "sentiment": sentiment_payload,
        "source_status": source_status,
        "analysis": analysis,
    }


def merge_news_bundle(dossier: dict[str, Any], news_bundle: dict[str, Any], ticker: str, as_of: str | None = None) -> dict[str, Any]:
    news = dossier.setdefault("news", {})
    base_articles = news.get("articles") if isinstance(news.get("articles"), list) else []
    extra_articles = news_bundle.get("articles") if isinstance(news_bundle.get("articles"), list) else []
    news["articles"] = [*base_articles, *extra_articles]
    news["supplemental_source_status"] = news_bundle.get("source_status") or {}
    if news_bundle.get("sentiment") and not news.get("sentiment"):
        news["sentiment"] = news_bundle["sentiment"]
    analysis_date = as_of or (dossier.get("metadata") or {}).get("to") or (news_bundle.get("metadata") or {}).get("to")
    news["analysis"] = analyze_news(ticker, news["articles"], news.get("sentiment"), news.get("word_weights"), analysis_date).to_dict()
    return dossier


def manual_template(ticker: str) -> dict[str, Any]:
    return {
        "title": "Manual note title",
        "content": "Summary, excerpt, or your own observation. Do not paste paywalled full text unless you have rights to store it.",
        "source": "manual",
        "publisher": "WSJ / Economist / company IR / other",
        "url": "",
        "date": datetime.now(UTC).isoformat(),
        "symbols": [ticker],
        "tags": ["manual"],
        "sentiment": 0.0,
        "trust_tier": "user_supplied",
    }
