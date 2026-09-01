"""Multi-source news ingestion helpers.

All adapters return EODHD-like article dictionaries so the deterministic
`stocksnet.news.analyze_news` layer remains the single scoring path.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import contextlib
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
import getpass
import html
import io
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
import xml.etree.ElementTree as ET

import requests

from stocksnet.news import analyze_news, clean_text, number, parse_dt


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT_DIR / "config" / "news_sources.json"
DEFAULT_TELEGRAM_REGISTRY = ROOT_DIR / "config" / "telegram_channels.json"
USER_AGENT = os.environ.get("STOCKSNET_USER_AGENT", "stocksnet/0.1 personal-investment-research")
DEFAULT_SOURCES = ("eodhd", "yfinance", "stocktwits", "reddit", "telegram", "gdelt", "sec", "rss")
DISCOVERY_SOURCES = ("eodhd", "yfinance", "stocktwits", "reddit", "telegram", "gdelt", "rss")
DISCOVERY_STOPWORDS = {
    "A",
    "AI",
    "AMEX",
    "API",
    "ADR",
    "ADS",
    "CEO",
    "CFO",
    "CME",
    "CPU",
    "DJIA",
    "DOW",
    "ETF",
    "EPS",
    "EU",
    "FOMC",
    "GDP",
    "GPU",
    "HBM",
    "IPO",
    "LLC",
    "LSE",
    "MORE",
    "NASDAQ",
    "NYSE",
    "OTC",
    "PLC",
    "PR",
    "READ",
    "REIT",
    "SLL",
    "SPAC",
    "TSX",
    "USD",
    "IR",
    "SEC",
    "US",
    "USA",
}
DISCOVERY_BLOCKED_SUFFIXES = {"CC", "COMM", "FOREX", "INDX", "MONEY"}
DISCOVERY_TRUSTED_TIERS = {
    "primary_official",
    "broker_research",
    "analyst",
    "market_data_vendor",
    "media",
}
TELEGRAM_SOURCE_REVIEW_MAX_AGE_DAYS = 365
TRUST_TIER_WEIGHTS = {
    "primary_official": 1.35,
    "broker_research": 1.2,
    "analyst": 1.1,
    "market_data_vendor": 1.05,
    "media": 1.0,
    "open_aggregator": 0.85,
    "community_research": 0.75,
    "messaging_channel": 0.7,
    "social_chatter": 0.5,
    "speculative_social_chatter": 0.35,
}
SOURCE_WEIGHTS = {
    "eodhd": 1.2,
    "yfinance": 1.05,
    "stocktwits": 0.6,
    "reddit": 0.45,
    "telegram": 0.85,
    "gdelt": 0.75,
    "rss": 1.0,
}
EQUITY_QUOTE_TYPES = {"EQUITY"}
ETF_QUOTE_TYPES = {"ETF", "MUTUALFUND"}
GDELT_MIN_INTERVAL_SECONDS = float(os.environ.get("STOCKSNET_GDELT_MIN_INTERVAL_SECONDS", "2.5"))
THEME_RULES = {
    "ai": {
        "request_terms": ("ai", "artificial intelligence", "인공지능", "에이아이"),
        "keywords": (
            "ai",
            "artificial intelligence",
            "accelerator",
            "agentic",
            "aws",
            "cloud",
            "copilot",
            "data center",
            "gpu",
            "inference",
            "machine learning",
            "neural",
        ),
        "industries": (
            "semiconductor",
            "software",
            "information technology services",
            "internet content",
            "internet retail",
        ),
    },
    "semiconductor": {
        "request_terms": ("semiconductor", "chip", "반도체", "칩"),
        "keywords": (
            "asic",
            "chip",
            "foundry",
            "gpu",
            "hbm",
            "memory",
            "semiconductor",
            "wafer",
        ),
        "industries": ("semiconductor", "semiconductor equipment"),
    },
    "infrastructure": {
        "request_terms": ("infrastructure", "infra", "인프라", "데이터센터"),
        "keywords": (
            "cloud infrastructure",
            "cooling",
            "data center",
            "grid",
            "infrastructure",
            "networking",
            "optical",
            "power",
            "server",
        ),
        "industries": (
            "communication equipment",
            "electrical equipment",
            "engineering",
            "information technology services",
            "semiconductor",
            "utilities",
        ),
    },
}
SOURCE_FETCH_WORKERS = len(DEFAULT_SOURCES)
TELEGRAM_FETCH_TIMEOUT_SECONDS = float(os.environ.get("STOCKSNET_TELEGRAM_FETCH_TIMEOUT_SECONDS", "45"))


def ticker_root(ticker: str) -> str:
    return str(ticker or "").split(".")[0].upper()


def yfinance_symbol_for_ticker(ticker: str) -> str:
    value = str(ticker or "").upper()
    if value.endswith(".US"):
        return ticker_root(value)
    if value.endswith(".KO"):
        return value.removesuffix(".KO") + ".KS"
    return value


def quote_type_allowed(quote_type: Any, asset_scope: str) -> bool:
    normalized = clean_text(quote_type).upper()
    if asset_scope == "all":
        return True
    if asset_scope == "equity_or_etf":
        return normalized in EQUITY_QUOTE_TYPES | ETF_QUOTE_TYPES
    return normalized in EQUITY_QUOTE_TYPES


def infer_themes_from_request(request: str | None, explicit_themes: list[str] | None = None) -> list[str]:
    themes: list[str] = []
    for value in explicit_themes or []:
        for item in value.split(","):
            theme = clean_text(item).lower().replace(" ", "_")
            if theme and theme not in themes:
                themes.append(theme)
    lowered = clean_text(request).lower()
    if lowered:
        for theme, rule in THEME_RULES.items():
            if any(term in lowered for term in rule["request_terms"]) and theme not in themes:
                themes.append(theme)
    return themes


def evaluate_theme_fit(candidate: dict[str, Any], themes: list[str]) -> dict[str, Any]:
    if not themes:
        return {"required": [], "matched": True, "matched_themes": [], "evidence": [], "rejected_reasons": []}

    instrument = candidate.get("instrument") if isinstance(candidate.get("instrument"), dict) else {}
    sector = clean_text(instrument.get("sector")).lower()
    industry = clean_text(instrument.get("industry")).lower()
    name = clean_text(instrument.get("name")).lower()
    evidence_text = " ".join(
        clean_text(item.get("title"))
        for item in candidate.get("evidence", [])
        if isinstance(item, dict)
    ).lower()
    haystack = " ".join([sector, industry, name, evidence_text])
    matched_themes: list[str] = []
    evidence: list[str] = []

    for theme in themes:
        rule = THEME_RULES.get(theme)
        if not rule:
            continue
        industry_match = any(term in industry for term in rule["industries"])
        keyword = ""
        for term in rule["keywords"]:
            if term.isascii() and re.fullmatch(r"[a-z0-9]+", term):
                if re.search(rf"\b{re.escape(term)}\b", haystack):
                    keyword = term
                    break
            elif term in haystack:
                keyword = term
                break
        if industry_match or keyword:
            matched_themes.append(theme)
            if industry_match:
                evidence.append(f"{theme}: industry={instrument.get('industry')}")
            elif keyword:
                evidence.append(f"{theme}: keyword={keyword}")

    has_industry_evidence = any("industry=" in item for item in evidence)
    weak_article_only_match = bool(matched_themes) and not has_industry_evidence and len(matched_themes) < 2 and len(themes) > 1
    rejected_reasons = []
    if not matched_themes:
        rejected_reasons.append(f"No evidence for requested themes: {', '.join(themes)}")
    elif weak_article_only_match:
        rejected_reasons.append(
            "Only one weak article-keyword theme match and no matching instrument industry; keep in rejected review unless the user widens scope."
        )
    return {
        "required": themes,
        "matched": bool(matched_themes) and not weak_article_only_match,
        "matched_themes": matched_themes,
        "evidence": evidence,
        "rejected_reasons": rejected_reasons,
    }


def common_failure_reason(status: dict[str, Any], child_key: str) -> str | None:
    children = status.get(child_key)
    if not isinstance(children, dict) or not children:
        return None
    reasons = [
        clean_text(item.get("reason"))
        for item in children.values()
        if isinstance(item, dict) and item.get("ok") is False and item.get("reason")
    ]
    if not reasons:
        return None
    if all(reason == reasons[0] for reason in reasons):
        if "bot users is restricted" in reasons[0].lower():
            return (
                "telegram session is authenticated as a bot; channel history collection requires a user session. "
                "Rerun `uv run python scripts/news_sources.py telegram-auth --reset-session --phone +8210...` "
                "or set TELEGRAM_PHONE and rerun with --reset-session."
            )
        return reasons[0]
    return f"{len(reasons)} {child_key} failed; inspect nested status for details"


def redact_error_text(value: Any) -> str:
    text = clean_text(value)
    text = re.sub(
        r"(?i)(api[_-]?token|access[_-]?token|api[_-]?key|client[_-]?secret|token|secret)=([^&\s]+)",
        r"\1=<redacted>",
        text,
    )
    return re.sub(r"(?i)bearer\s+[A-Za-z0-9._~+/-]+", "Bearer <redacted>", text)


def default_from(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def load_registry(path: str | Path | None = None) -> dict[str, Any]:
    registry_path = Path(path) if path else DEFAULT_REGISTRY
    if not registry_path.exists():
        return {"rss_sources": [], "reddit_sources": [], "subreddits": [], "global_news_queries": []}
    return json.loads(registry_path.read_text(encoding="utf-8"))


def load_telegram_registry(path: str | Path | None = None) -> dict[str, Any]:
    registry_path = Path(path) if path else DEFAULT_TELEGRAM_REGISTRY
    if not registry_path.exists():
        return {"channels": []}
    return json.loads(registry_path.read_text(encoding="utf-8"))


def normalize_telegram_channel(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, str) and raw.strip():
        entity = raw.strip()
        source_id = "telegram_" + re.sub(r"[^A-Za-z0-9_]+", "_", entity.strip("@").replace("https://t.me/", "")).strip("_").lower()
        return {
            "source_id": source_id,
            "publisher": entity,
            "entity": entity,
            "enabled": False,
            "trust_tier": "messaging_channel",
            "entity_hints": [],
            "tags": ["telegram", "unverified"],
            "verified_owner": False,
        }
    if isinstance(raw, dict) and raw.get("entity"):
        return raw
    return None


def telegram_channels_from_registry(registry: dict[str, Any]) -> list[dict[str, Any]]:
    channels = []
    for raw in registry.get("channels", []):
        channel = normalize_telegram_channel(raw)
        if channel:
            channels.append(channel)
    return channels


def telegram_channel_verified(channel: dict[str, Any]) -> bool:
    reviewed_at = channel.get("reviewed_at")
    reviewed_dt = parse_dt(reviewed_at)
    now = datetime.now(UTC)
    independence_group = clean_text(channel.get("independence_group")).lower()
    return (
        channel.get("enabled") is True
        and channel.get("verified_owner") is True
        and reviewed_dt is not None
        and reviewed_dt <= now
        and now - reviewed_dt <= timedelta(days=TELEGRAM_SOURCE_REVIEW_MAX_AGE_DAYS)
        and independence_group not in {"", "unverified", "unknown"}
    )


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
        return False
    if from_date and parsed.date() < datetime.fromisoformat(from_date).date():
        return False
    if to_date and parsed.date() > datetime.fromisoformat(to_date).date():
        return False
    return True


def decay_weight(value: Any, as_of: str, half_life_days: float) -> float:
    parsed = parse_dt(value)
    if parsed is None:
        return 0.0
    anchor = datetime.fromisoformat(as_of).replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=UTC)
    if parsed.astimezone(UTC) > anchor:
        return 0.0
    age_days = (anchor - parsed.astimezone(UTC)).total_seconds() / 86400
    return 0.5 ** (age_days / max(0.1, half_life_days))


def normalize_discovered_symbol(symbol: Any) -> str | None:
    value = clean_text(symbol).upper().strip("$")
    value = re.sub(r"^(NASDAQ|NYSE|AMEX|OTC|TSX|LSE|HKEX|KRX)\s*:\s*", "", value)
    if not value or value in DISCOVERY_STOPWORDS:
        return None
    if re.fullmatch(r"\d{6}", value):
        return f"{value}.KO"
    if "." in value:
        root, suffix = value.rsplit(".", 1)
        if suffix in DISCOVERY_BLOCKED_SUFFIXES or root in DISCOVERY_STOPWORDS:
            return None
        if re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", root) and re.fullmatch(r"[A-Z]{1,5}", suffix):
            return f"{root}.{suffix}"
        return None
    if re.fullmatch(r"[A-Z][A-Z0-9-]{0,5}", value):
        return f"{value}.US"
    return None


def extract_symbols_from_text(text: Any, *, include_plain_uppercase: bool = False) -> list[str]:
    raw = str(text or "")
    candidates = []
    candidates.extend(match.group(1) for match in re.finditer(r"\$([A-Za-z][A-Za-z0-9]{0,5})(?:\b|[._-])", raw))
    candidates.extend(match.group(1) for match in re.finditer(r"\b(?:NASDAQ|NYSE|AMEX|OTC|TSX|LSE|HKEX|KRX)\s*:\s*([A-Z][A-Z0-9-]{0,5})\b", raw))
    candidates.extend(match.group(1) for match in re.finditer(r"\(([A-Z][A-Z0-9]{1,4})\)", raw))
    if include_plain_uppercase:
        candidates.extend(match.group(1) for match in re.finditer(r"\b([A-Z]{2,5})\b", raw))
    candidates.extend(match.group(1) for match in re.finditer(r"\b(\d{6})\b", raw))
    normalized = []
    for candidate in candidates:
        ticker = normalize_discovered_symbol(candidate)
        if ticker and ticker not in normalized:
            normalized.append(ticker)
    return normalized


def symbols_from_article_payload(payload: dict[str, Any]) -> list[str]:
    raw_symbols = payload.get("symbols") if isinstance(payload.get("symbols"), list) else []
    related = payload.get("relatedTickers") if isinstance(payload.get("relatedTickers"), list) else []
    symbols = []
    for value in [*raw_symbols, *related]:
        ticker = normalize_discovered_symbol(value)
        if ticker and ticker not in symbols:
            symbols.append(ticker)
    include_plain_uppercase = bool(payload.get("allow_plain_symbol_extraction"))
    text_symbols = extract_symbols_from_text(
        " ".join(str(payload.get(key) or "") for key in ("title", "content", "summary")),
        include_plain_uppercase=include_plain_uppercase,
    )
    for ticker in text_symbols:
        if ticker not in symbols:
            symbols.append(ticker)
    return symbols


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
    symbols: list[str] | None = None,
    symbol_provenance: str = "",
    provenance_verified: bool = False,
    provenance_claimed: bool = False,
) -> dict[str, Any]:
    polarity = number(sentiment)
    payload: dict[str, Any] = {
        "date": to_iso_date(published_at),
        "title": clean_text(title),
        "content": strip_html(content),
        "link": clean_text(link),
        "symbols": symbols or [],
        "query_ticker": ticker,
        "symbol_provenance": symbol_provenance,
        "tags": tags or [],
        "source": source,
        "publisher": publisher or source,
        "source_type": source_type,
        "trust_tier": trust_tier,
        "provenance_verified": provenance_verified,
        "provenance_claimed": provenance_claimed,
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


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = 30.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        try:
            import fcntl
        except ImportError:
            yield
            return

        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"timed out waiting for source lock: {path.name}")
                    time.sleep(0.1)
            yield
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def gdelt_fetch_json(params: dict[str, Any], timeout: float = 30.0, attempts: int = 3) -> Any:
    lock_path = ROOT_DIR / ".cache" / "gdelt.lock"
    stamp_path = ROOT_DIR / ".cache" / "gdelt.last_request"
    last_exc: Exception | None = None
    for attempt in range(attempts):
        with file_lock(lock_path):
            last_request = 0.0
            with contextlib.suppress(ValueError, OSError):
                last_request = float(stamp_path.read_text(encoding="utf-8").strip() or "0")
            now = time.monotonic()
            if last_request > now:
                last_request = 0.0
            wait = max(0.0, GDELT_MIN_INTERVAL_SECONDS - (now - last_request))
            if wait:
                time.sleep(wait)
            try:
                payload = fetch_json("https://api.gdeltproject.org/api/v2/doc/doc", params, timeout=timeout)
                stamp_path.write_text(str(time.monotonic()), encoding="utf-8")
                return payload
            except requests.HTTPError as exc:
                stamp_path.write_text(str(time.monotonic()), encoding="utf-8")
                last_exc = exc
                response = getattr(exc, "response", None)
                if response is None or response.status_code != 429 or attempt == attempts - 1:
                    raise
                retry_after = response.headers.get("Retry-After")
                retry_wait = 0.0
                with contextlib.suppress(TypeError, ValueError):
                    retry_wait = float(retry_after)
                time.sleep(max(GDELT_MIN_INTERVAL_SECONDS * (attempt + 1), retry_wait))
    if last_exc:
        raise last_exc
    raise RuntimeError("GDELT request failed without an exception")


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
            origin = item.get("publisher") or item.get("source")
            item = {
                **item,
                "source": item.get("source") or "eodhd",
                "publisher": origin or "EODHD (origin unavailable)",
                "source_type": "news_api",
                "trust_tier": "open_aggregator",
                "symbol_provenance": "provider_related",
                "provenance_verified": bool(origin),
            }
            normalized.append(item)
    return {"articles": normalized, "sentiment": sentiment, "status": {"ok": True, "count": len(normalized)}}


def fetch_eodhd_discovery(from_date: str, to_date: str, limit: int) -> dict[str, Any]:
    token = os.environ.get("EODHD_API_KEY") or os.environ.get("EODHD_API_TOKEN")
    if not token:
        return {"articles": [], "status": {"ok": False, "reason": "missing EODHD_API_KEY"}}
    base_url = os.environ.get("EODHD_BASE_URL", "https://eodhd.com/api")
    rows = fetch_json(f"{base_url}/news", {"api_token": token, "fmt": "json", "from": from_date, "to": to_date, "limit": limit})
    articles = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict):
            articles.append({
                **row,
                "source": row.get("source") or "eodhd",
                "publisher": row.get("publisher") or "EODHD",
                "source_type": "news_api",
                "trust_tier": "open_aggregator",
            })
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
            trust_tier="open_aggregator",
            tags=["yfinance"],
        ))
    return {"articles": articles, "status": {"ok": True, "count": len(articles)}}


def fetch_yfinance_discovery(registry: dict[str, Any], from_date: str, to_date: str, limit: int) -> dict[str, Any]:
    try:
        import yfinance as yf
    except ImportError:
        return {"articles": [], "status": {"ok": False, "reason": "yfinance is not installed"}}
    articles = []
    queries = registry.get("discovery_queries") or [
        "market movers stocks",
        "semiconductor stocks",
        "AI stocks",
        "earnings stocks",
    ]
    status: dict[str, Any] = {"ok": True, "queries": {}}
    for query in queries[:6]:
        try:
            search = yf.Search(str(query), max_results=5, news_count=max(1, min(10, limit)))
            rows = search.news or []
            status["queries"][query] = {"ok": True, "count": len(rows)}
        except Exception as exc:
            status["queries"][query] = {"ok": False, "reason": str(exc)}
            continue
        for row in rows:
            published = row.get("providerPublishTime") or row.get("pubDate")
            if not within_date_range(published, from_date, to_date):
                continue
            articles.append({
                "date": to_iso_date(published),
                "title": clean_text(row.get("title")),
                "content": clean_text(row.get("summary") or ""),
                "link": clean_text(row.get("link")),
                "symbols": [normalize_discovered_symbol(item) for item in row.get("relatedTickers", []) if normalize_discovered_symbol(item)],
                "source": "yfinance_discovery",
                "publisher": row.get("publisher") or "Yahoo Finance",
                "source_type": "news_api",
                "trust_tier": "open_aggregator",
                "tags": ["yfinance", "discovery", str(query)],
            })
    status["count"] = len(articles)
    status["ok"] = any(item.get("ok") for item in status["queries"].values())
    return {"articles": articles[:limit], "status": status}


def fetch_stocktwits(
    ticker: str,
    limit: int,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    payload = fetch_json(f"https://api.stocktwits.com/api/2/streams/symbol/{ticker_root(ticker)}.json")
    messages = payload.get("messages", []) if isinstance(payload, dict) else []
    articles = []
    for msg in messages[:limit]:
        if (from_date or to_date) and not within_date_range(msg.get("created_at"), from_date, to_date):
            continue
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
            symbols=[ticker],
            symbol_provenance="query_context",
        ))
    return {"articles": articles, "status": {"ok": True, "count": len(articles)}}


def fetch_stocktwits_discovery(
    limit: int,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    articles = []
    status: dict[str, Any] = {"ok": True, "endpoints": {}}
    snapshot_at = datetime.now(UTC).isoformat()
    if (from_date or to_date) and not within_date_range(snapshot_at, from_date, to_date):
        return {
            "articles": [],
            "status": {
                "ok": False,
                "state": "not_applicable",
                "reason": "StockTwits trending is a live snapshot and falls outside the requested historical period.",
            },
        }
    try:
        payload = fetch_json("https://api.stocktwits.com/api/2/trending/symbols.json", timeout=12)
        symbols = payload.get("symbols", []) if isinstance(payload, dict) else []
        status["endpoints"]["trending_symbols"] = {"ok": True, "count": len(symbols)}
        for row in symbols[:limit]:
            symbol = normalize_discovered_symbol(row.get("symbol")) if isinstance(row, dict) else None
            if not symbol:
                continue
            articles.append({
                "date": snapshot_at,
                "title": f"StockTwits trending: {row.get('symbol')} {row.get('title') or ''}",
                "content": json.dumps({k: row.get(k) for k in ("trending_score", "watchlist_count", "sector", "industry")}, ensure_ascii=False),
                "link": f"https://stocktwits.com/symbol/{row.get('symbol')}",
                "symbols": [symbol],
                "source": "stocktwits_trending_symbols",
                "publisher": "StockTwits",
                "source_type": "social",
                "trust_tier": "social_chatter",
                "tags": ["stocktwits", "trending_symbols"],
                "sentiment": {"polarity": 0.15},
            })
    except (requests.RequestException, ValueError) as exc:
        status["endpoints"]["trending_symbols"] = {"ok": False, "reason": str(exc)}
    try:
        payload = fetch_json("https://api.stocktwits.com/api/2/streams/trending.json", timeout=12)
        messages = payload.get("messages", []) if isinstance(payload, dict) else []
        status["endpoints"]["trending_stream"] = {"ok": True, "count": len(messages)}
        for msg in messages[:limit]:
            body = msg.get("body") if isinstance(msg, dict) else ""
            articles.append(article(
                ticker="DISCOVERY",
                title=f"StockTwits trending stream: {clean_text(body, 120)}",
                content=body,
                link=f"https://stocktwits.com/message/{msg.get('id')}" if isinstance(msg, dict) and msg.get("id") else "",
                published_at=msg.get("created_at") if isinstance(msg, dict) else None,
                source="stocktwits_trending_stream",
                publisher="StockTwits",
                source_type="social",
                trust_tier="social_chatter",
                tags=["stocktwits", "trending_stream"],
            ))
    except (requests.RequestException, ValueError) as exc:
        status["endpoints"]["trending_stream"] = {"ok": False, "reason": str(exc)}
    status["count"] = len(articles)
    status["ok"] = any(item.get("ok") for item in status["endpoints"].values())
    return {"articles": articles, "status": status}


def reddit_sources_from_registry(registry: dict[str, Any]) -> list[dict[str, Any]]:
    configured = registry.get("reddit_sources")
    if isinstance(configured, list) and configured:
        return [item for item in configured if isinstance(item, dict) and item.get("subreddit")]
    return [
        {"subreddit": item, "trust_tier": "social_chatter", "tags": ["reddit", item]}
        for item in registry.get("subreddits", [])
        if item
    ]


def reddit_queries_for_source(ticker: str, source: dict[str, Any]) -> list[str]:
    templates = source.get("query_templates")
    if not isinstance(templates, list) or not templates:
        templates = ["{root}"]
    root = ticker_root(ticker)
    queries = []
    for template in templates:
        query = str(template).format(ticker=ticker, root=root)
        if query and query not in queries:
            queries.append(query)
    return queries


def fetch_reddit(
    ticker: str,
    registry: dict[str, Any],
    limit_per_sub: int,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    articles = []
    status: dict[str, Any] = {"ok": True, "subreddits": {}}
    sources = reddit_sources_from_registry(registry)
    if not sources:
        return {"articles": [], "status": {"ok": False, "reason": "no reddit sources configured"}}
    for index, source in enumerate(sources):
        sub = str(source.get("subreddit"))
        queries = reddit_queries_for_source(ticker, source)
        status["subreddits"][sub] = {"ok": False, "queries": {}}
        if index:
            time.sleep(0.35)
        for query in queries:
            params = {"q": query, "restrict_sr": "on", "sort": "new", "t": source.get("time_filter") or "week", "limit": limit_per_sub}
            try:
                payload = fetch_json(f"https://www.reddit.com/r/{sub}/search.json", params, timeout=12)
                posts = [(child.get("data") or {}) for child in ((payload.get("data") or {}).get("children") or []) if isinstance(child, dict)]
                status["subreddits"][sub]["queries"][query] = {"ok": True, "format": "json", "count": len(posts)}
                status["subreddits"][sub]["ok"] = True
            except (requests.RequestException, ValueError) as json_exc:
                try:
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
                    status["subreddits"][sub]["queries"][query] = {"ok": True, "format": "rss", "count": len(posts)}
                    status["subreddits"][sub]["ok"] = True
                except (requests.RequestException, ET.ParseError, ValueError) as rss_exc:
                    status["subreddits"][sub]["queries"][query] = {
                        "ok": False,
                        "json_reason": str(json_exc),
                        "rss_reason": str(rss_exc),
                    }
                    continue
            for post in posts:
                published = post.get("created_utc") or post.get("created")
                if (from_date or to_date) and not within_date_range(published, from_date, to_date):
                    continue
                articles.append(article(
                    ticker=ticker,
                    title=post.get("title"),
                    content=post.get("selftext"),
                    link=("https://www.reddit.com" + post.get("permalink")) if str(post.get("permalink", "")).startswith("/") else post.get("permalink"),
                    published_at=published,
                    source=f"reddit_{sub}",
                    publisher=f"Reddit r/{sub}",
                    source_type="social",
                    trust_tier=source.get("trust_tier") or "social_chatter",
                    tags=source.get("tags") if isinstance(source.get("tags"), list) else ["reddit", sub],
                    symbols=[ticker],
                    symbol_provenance="query_context",
                ))
    status["count"] = len(articles)
    status["ok"] = any(item.get("ok") for item in status["subreddits"].values())
    return {"articles": articles, "status": status}


def fetch_reddit_discovery(registry: dict[str, Any], from_date: str, to_date: str, limit_per_sub: int) -> dict[str, Any]:
    articles = []
    status: dict[str, Any] = {"ok": True, "subreddits": {}}
    sources = reddit_sources_from_registry(registry)
    if not sources:
        return {"articles": [], "status": {"ok": False, "reason": "no reddit sources configured"}}
    for index, source in enumerate(sources):
        sub = str(source.get("subreddit"))
        if index:
            time.sleep(0.35)
        try:
            payload = fetch_json(f"https://www.reddit.com/r/{sub}/new.json", {"limit": limit_per_sub}, timeout=12)
            posts = [(child.get("data") or {}) for child in ((payload.get("data") or {}).get("children") or []) if isinstance(child, dict)]
            status["subreddits"][sub] = {"ok": True, "format": "json", "count": len(posts)}
        except (requests.RequestException, ValueError) as json_exc:
            try:
                text = fetch_text(f"https://www.reddit.com/r/{sub}/new.rss", {"limit": limit_per_sub}, timeout=12)
                root = ET.fromstring(text)
                ns = {"atom": "http://www.w3.org/2005/Atom"}
                posts = []
                for entry in root.findall("atom:entry", ns)[:limit_per_sub]:
                    link_el = entry.find("atom:link", ns)
                    posts.append({
                        "title": entry.findtext("atom:title", default="", namespaces=ns),
                        "selftext": strip_html(entry.findtext("atom:content", default="", namespaces=ns)),
                        "created": entry.findtext("atom:published", default="", namespaces=ns),
                        "permalink": link_el.get("href") if link_el is not None else "",
                    })
                status["subreddits"][sub] = {"ok": True, "format": "rss", "count": len(posts)}
            except (requests.RequestException, ET.ParseError, ValueError) as rss_exc:
                status["subreddits"][sub] = {"ok": False, "json_reason": str(json_exc), "rss_reason": str(rss_exc)}
                continue
        for post in posts:
            published = post.get("created_utc") or post.get("created")
            if not within_date_range(published, from_date, to_date):
                continue
            articles.append(article(
                ticker="DISCOVERY",
                title=post.get("title"),
                content=post.get("selftext"),
                link=("https://www.reddit.com" + post.get("permalink")) if str(post.get("permalink", "")).startswith("/") else post.get("permalink"),
                published_at=published,
                source=f"reddit_{sub}",
                publisher=f"Reddit r/{sub}",
                source_type="social",
                trust_tier=source.get("trust_tier") or "social_chatter",
                tags=source.get("tags") if isinstance(source.get("tags"), list) else ["reddit", sub],
            ))
    status["count"] = len(articles)
    status["ok"] = any(item.get("ok") for item in status["subreddits"].values())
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
    payload = gdelt_fetch_json(params, timeout=30)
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


def fetch_gdelt_discovery(registry: dict[str, Any], from_date: str, to_date: str, limit: int) -> dict[str, Any]:
    articles = []
    status: dict[str, Any] = {"ok": True, "queries": {}}
    queries = registry.get("global_news_queries", []) or ["stock market earnings"]
    for query in queries[:5]:
        params = {
            "query": query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": min(limit, 250),
            "sort": "HybridRel",
            "startdatetime": datetime.fromisoformat(from_date).strftime("%Y%m%d000000"),
            "enddatetime": datetime.fromisoformat(to_date).strftime("%Y%m%d235959"),
        }
        try:
            payload = gdelt_fetch_json(params, timeout=30)
            rows = payload.get("articles", []) if isinstance(payload, dict) else []
            status["queries"][query] = {"ok": True, "count": len(rows)}
        except (requests.RequestException, ValueError) as exc:
            status["queries"][query] = {"ok": False, "reason": str(exc)}
            continue
        for row in rows[:limit]:
            if not isinstance(row, dict):
                continue
            articles.append(article(
                ticker="DISCOVERY",
                title=row.get("title"),
                content=row.get("seendate"),
                link=row.get("url"),
                published_at=row.get("seendate"),
                source="gdelt",
                publisher=row.get("sourceCommonName") or row.get("domain") or "GDELT",
                source_type="news_search",
                trust_tier="open_aggregator",
                tags=["gdelt", row.get("language") or "", str(query)],
            ))
    status["count"] = len(articles)
    status["ok"] = any(item.get("ok") for item in status["queries"].values())
    return {"articles": articles[:limit], "status": status}


def fetch_sec_submissions(
    ticker: str,
    limit: int,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}\.US", ticker.upper()):
        return {
            "articles": [],
            "status": {"ok": False, "reason": "SEC submissions require a canonical .US ticker"},
        }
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
    acceptances = recent.get("acceptanceDateTime") or []
    articles = []
    for idx, form in enumerate(forms):
        accession = accessions[idx] if idx < len(accessions) else ""
        primary_doc = docs[idx] if idx < len(docs) else ""
        accession_path = str(accession).replace("-", "")
        link = f"https://www.sec.gov/Archives/edgar/data/{int(match['cik_str'])}/{accession_path}/{primary_doc}" if accession and primary_doc else ""
        filing_date = dates[idx] if idx < len(dates) else None
        report_date = reports[idx] if idx < len(reports) else None
        acceptance_time = acceptances[idx] if idx < len(acceptances) else None
        if (from_date or to_date) and not within_date_range(acceptance_time or filing_date, from_date, to_date):
            continue
        articles.append(article(
            ticker=ticker,
            title=f"SEC {form} filing: {payload.get('name') or match.get('title')}",
            content=(
                f"form={form}; filing_date={filing_date}; acceptance_time={acceptance_time}; "
                f"report_date={report_date}; accession={accession}"
            ),
            link=link,
            published_at=acceptance_time,
            source="sec_edgar",
            publisher="SEC EDGAR",
            source_type="filing",
            trust_tier="primary_official",
            tags=["sec", str(form)],
            symbols=[ticker],
            symbol_provenance="sec_cik",
            provenance_verified=False,
            provenance_claimed=True,
        ))
        if len(articles) >= limit:
            break
    return {"articles": articles, "status": {"ok": True, "count": len(articles), "cik": cik}}


def parse_rss_feed(text: str, ticker: str, source: dict[str, Any]) -> list[dict[str, Any]]:
    root = ET.fromstring(text)
    articles = []
    hints = {str(item).upper() for item in source.get("entity_hints", [])}
    issuer_scoped = bool({ticker.upper(), ticker_root(ticker)} & hints)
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
            symbols=[ticker] if issuer_scoped else [],
            symbol_provenance="registry_claim" if issuer_scoped else "global_macro_registry_claim",
            provenance_verified=False,
            provenance_claimed=True,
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
            symbols=[ticker] if issuer_scoped else [],
            symbol_provenance="registry_claim" if issuer_scoped else "global_macro_registry_claim",
            provenance_verified=False,
            provenance_claimed=True,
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
    if not status["feeds"]:
        status.update({"ok": False, "state": "not_applicable", "reason": "no registry RSS feed matches this ticker"})
    else:
        status["ok"] = any(item.get("ok") for item in status["feeds"].values())
    return {"articles": articles, "status": status}


def fetch_registry_rss_discovery(registry: dict[str, Any], from_date: str, to_date: str, limit: int, include_global: bool = True) -> dict[str, Any]:
    articles = []
    status: dict[str, Any] = {"ok": True, "feeds": {}}
    for source in registry.get("rss_sources", []):
        hints = {str(item).upper() for item in source.get("entity_hints", [])}
        if not include_global and "GLOBAL_MACRO" in hints:
            continue
        try:
            parsed = parse_rss_feed(fetch_text(source["url"], timeout=20), "DISCOVERY", source)
            parsed = [item for item in parsed if within_date_range(item.get("date"), from_date, to_date)]
            for item in parsed[:limit]:
                symbols = []
                for hint in hints:
                    ticker = normalize_discovered_symbol(hint)
                    if ticker:
                        symbols.append(ticker)
                item["symbols"] = symbols or item.get("symbols") or []
                articles.append(item)
            status["feeds"][source.get("source_id", source["url"])] = {"ok": True, "count": len(parsed[:limit])}
        except (requests.RequestException, ET.ParseError, KeyError) as exc:
            status["feeds"][source.get("source_id", source.get("url", "unknown"))] = {"ok": False, "reason": str(exc)}
    status["count"] = len(articles)
    status["ok"] = any(item.get("ok") for item in status["feeds"].values()) if status["feeds"] else False
    return {"articles": articles, "status": status}


def telegram_session_path() -> str:
    return os.environ.get("TELEGRAM_SESSION") or str(ROOT_DIR / ".cache" / "telegram.session")


def telegram_api_credentials() -> tuple[int | None, str | None]:
    api_id = os.environ.get("TELEGRAM_API_ID")
    api_hash = os.environ.get("TELEGRAM_API_HASH")
    if not api_id or not api_hash:
        return None, None
    try:
        return int(api_id), api_hash
    except ValueError:
        return None, api_hash


def telegram_channel_selected(ticker: str, channel: dict[str, Any], include_global: bool = False) -> bool:
    if not telegram_channel_verified(channel):
        return False
    hints = {str(item).upper() for item in channel.get("entity_hints", [])}
    if not hints:
        return True
    wanted = {ticker.upper(), ticker_root(ticker)}
    if include_global:
        wanted.add("GLOBAL_MACRO")
    return bool(wanted.intersection(hints))


def secure_telegram_session_files(session: Path) -> None:
    for path in (session, Path(str(session) + "-journal"), Path(str(session) + "-shm"), Path(str(session) + "-wal")):
        if path.exists():
            path.chmod(0o600)


def telegram_message_link(entity: str, message_id: int | None) -> str:
    if not message_id:
        return ""
    username = entity.strip()
    if username.startswith("@"):
        return f"https://t.me/{username[1:]}/{message_id}"
    if username.startswith("https://t.me/"):
        return f"{username.rstrip('/')}/{message_id}"
    return ""


async def _fetch_telegram_async(
    ticker: str,
    registry: dict[str, Any],
    from_date: str,
    to_date: str,
    limit: int,
    include_global: bool,
) -> dict[str, Any]:
    try:
        from telethon import TelegramClient
    except ImportError:
        return {"articles": [], "status": {"ok": False, "reason": "telethon is not installed"}}
    api_id, api_hash = telegram_api_credentials()
    if not api_id or not api_hash:
        return {"articles": [], "status": {"ok": False, "reason": "missing TELEGRAM_API_ID or TELEGRAM_API_HASH"}}

    channels = telegram_channels_from_registry(registry)
    selected = [item for item in channels if telegram_channel_selected(ticker, item, include_global)]
    if not selected:
        return {"articles": [], "status": {"ok": False, "reason": "no telegram channels selected"}}

    session_path = Path(telegram_session_path())
    session_path.parent.mkdir(parents=True, exist_ok=True)
    session_path.touch(mode=0o600, exist_ok=True)
    secure_telegram_session_files(session_path)
    with file_lock(Path(str(session_path) + ".lock")):
        client = TelegramClient(str(session_path), api_id, api_hash)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                return {"articles": [], "status": {"ok": False, "reason": "telegram session is not authorized; run `uv run python scripts/news_sources.py telegram-auth`"}}
            articles = []
            status: dict[str, Any] = {"ok": True, "channels": {}}
            for channel in selected:
                entity = str(channel["entity"])
                search_query = channel.get("query") or ticker_root(ticker)
                if include_global and "GLOBAL_MACRO" in {str(item).upper() for item in channel.get("entity_hints", [])}:
                    search_query = channel.get("query")
                try:
                    rows = []
                    async for message in client.iter_messages(entity, limit=limit, search=search_query):
                        if not within_date_range(message.date, from_date, to_date):
                            continue
                        text = message.message or ""
                        if not text:
                            continue
                        rows.append(message)
                        articles.append(article(
                            ticker=ticker,
                            title=f"{channel.get('publisher') or entity}: {clean_text(text, 120)}",
                            content=text,
                            link=telegram_message_link(entity, message.id),
                            published_at=message.date,
                            source=channel.get("source_id") or f"telegram_{entity.strip('@')}",
                            publisher=channel.get("publisher") or entity,
                            source_type="messaging",
                            trust_tier=channel.get("trust_tier") or "messaging_channel",
                            tags=channel.get("tags") if isinstance(channel.get("tags"), list) else ["telegram"],
                            symbols=[ticker],
                            symbol_provenance="query_context",
                        ))
                    status["channels"][channel.get("source_id") or entity] = {
                        "ok": True,
                        "count": len(rows),
                        "query": search_query,
                    }
                except Exception as exc:
                    status["channels"][channel.get("source_id") or entity] = {"ok": False, "reason": str(exc)}
            status["count"] = len(articles)
            status["ok"] = any(item.get("ok") for item in status["channels"].values())
            if not status["ok"]:
                status["reason"] = common_failure_reason(status, "channels")
            return {"articles": articles, "status": status}
        finally:
            with contextlib.suppress(Exception):
                await client.disconnect()
            secure_telegram_session_files(session_path)


async def _fetch_telegram_discovery_async(
    registry: dict[str, Any],
    from_date: str,
    to_date: str,
    limit: int,
    include_global: bool,
) -> dict[str, Any]:
    try:
        from telethon import TelegramClient
    except ImportError:
        return {"articles": [], "status": {"ok": False, "reason": "telethon is not installed"}}
    api_id, api_hash = telegram_api_credentials()
    if not api_id or not api_hash:
        return {"articles": [], "status": {"ok": False, "reason": "missing TELEGRAM_API_ID or TELEGRAM_API_HASH"}}

    channels = [
        channel
        for channel in telegram_channels_from_registry(registry)
        if telegram_channel_verified(channel)
        and (include_global or "GLOBAL_MACRO" not in {str(item).upper() for item in channel.get("entity_hints", [])})
    ]
    if not channels:
        return {"articles": [], "status": {"ok": False, "reason": "no telegram channels configured"}}

    session_path = Path(telegram_session_path())
    session_path.parent.mkdir(parents=True, exist_ok=True)
    session_path.touch(mode=0o600, exist_ok=True)
    secure_telegram_session_files(session_path)
    with file_lock(Path(str(session_path) + ".lock")):
        client = TelegramClient(str(session_path), api_id, api_hash)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                return {"articles": [], "status": {"ok": False, "reason": "telegram session is not authorized; run `uv run python scripts/news_sources.py telegram-auth`"}}
            articles = []
            status: dict[str, Any] = {"ok": True, "channels": {}}
            for channel in channels:
                entity = str(channel["entity"])
                source_id = channel.get("source_id") or f"telegram_{entity.strip('@')}"
                try:
                    rows = []
                    async for message in client.iter_messages(entity, limit=limit):
                        if not within_date_range(message.date, from_date, to_date):
                            continue
                        text = message.message or ""
                        if not text:
                            continue
                        rows.append(message)
                        articles.append(article(
                            ticker="DISCOVERY",
                            title=f"{channel.get('publisher') or entity}: {clean_text(text, 120)}",
                            content=text,
                            link=telegram_message_link(entity, message.id),
                            published_at=message.date,
                            source=source_id,
                            publisher=channel.get("publisher") or entity,
                            source_type="messaging",
                            trust_tier=channel.get("trust_tier") or "messaging_channel",
                            tags=channel.get("tags") if isinstance(channel.get("tags"), list) else ["telegram"],
                        ))
                    status["channels"][source_id] = {"ok": True, "count": len(rows)}
                except Exception as exc:
                    status["channels"][source_id] = {"ok": False, "reason": str(exc)}
            status["count"] = len(articles)
            status["ok"] = any(item.get("ok") for item in status["channels"].values())
            if not status["ok"]:
                status["reason"] = common_failure_reason(status, "channels")
            return {"articles": articles, "status": status}
        finally:
            with contextlib.suppress(Exception):
                await client.disconnect()
            secure_telegram_session_files(session_path)


def fetch_telegram(
    ticker: str,
    from_date: str,
    to_date: str,
    limit: int,
    *,
    registry_path: str | Path | None = None,
    include_global: bool = False,
) -> dict[str, Any]:
    registry = load_telegram_registry(registry_path)
    try:
        return asyncio.run(
            asyncio.wait_for(
                _fetch_telegram_async(ticker, registry, from_date, to_date, limit, include_global),
                timeout=TELEGRAM_FETCH_TIMEOUT_SECONDS,
            )
        )
    except (TimeoutError, RuntimeError) as exc:
        return {"articles": [], "status": {"ok": False, "reason": str(exc)}}


def fetch_telegram_discovery(
    from_date: str,
    to_date: str,
    limit: int,
    *,
    registry_path: str | Path | None = None,
    include_global: bool = False,
) -> dict[str, Any]:
    registry = load_telegram_registry(registry_path)
    try:
        return asyncio.run(
            asyncio.wait_for(
                _fetch_telegram_discovery_async(registry, from_date, to_date, limit, include_global),
                timeout=TELEGRAM_FETCH_TIMEOUT_SECONDS,
            )
        )
    except (TimeoutError, RuntimeError) as exc:
        return {"articles": [], "status": {"ok": False, "reason": str(exc)}}


async def _authorize_telegram_session_async(
    *,
    phone: str | None = None,
    reset_session: bool = False,
) -> dict[str, Any]:
    try:
        from telethon import TelegramClient
    except ImportError:
        return {"ok": False, "reason": "telethon is not installed"}
    api_id, api_hash = telegram_api_credentials()
    if not api_id or not api_hash:
        return {"ok": False, "reason": "missing TELEGRAM_API_ID or TELEGRAM_API_HASH"}

    session = Path(telegram_session_path())
    session.parent.mkdir(parents=True, exist_ok=True)
    if reset_session:
        for path in [session, Path(str(session) + "-journal"), Path(str(session) + "-shm"), Path(str(session) + "-wal")]:
            path.unlink(missing_ok=True)

    session.touch(mode=0o600, exist_ok=True)
    secure_telegram_session_files(session)

    with file_lock(Path(str(session) + ".lock")):
        client = TelegramClient(str(session), api_id, api_hash)
        try:
            await client.connect()
            if await client.is_user_authorized():
                me = await client.get_me()
                is_bot = bool(getattr(me, "bot", False))
                if is_bot:
                    return {
                        "ok": False,
                        "session": str(session),
                        "session_type": "bot",
                        "reason": (
                            "current Telegram session is authenticated as a bot; channel history collection requires a user session. "
                            "Rerun `uv run python scripts/news_sources.py telegram-auth --reset-session --phone +8210...` "
                            "or set TELEGRAM_PHONE and rerun with --reset-session."
                        ),
                        "channel_history_supported": False,
                    }
                return {
                    "ok": True,
                    "session": str(session),
                    "session_type": "user",
                    "user_id": getattr(me, "id", None),
                    "username": getattr(me, "username", None),
                    "channel_history_supported": True,
                }

            phone_number = phone or os.environ.get("TELEGRAM_PHONE")
            if not phone_number and sys.stdin.isatty():
                phone_number = input("Telegram phone number, international format (e.g. +8210...): ").strip()
            if not phone_number:
                return {
                    "ok": False,
                    "reason": "missing TELEGRAM_PHONE or --phone for user auth. Channel history collection requires a user session.",
                }
            await client.start(
                phone=phone_number,
                password=lambda: getpass.getpass("Telegram two-step password, if enabled: "),
            )
            me = await client.get_me()
            is_bot = bool(getattr(me, "bot", False))
            if is_bot:
                return {
                    "ok": False,
                    "session": str(session),
                    "session_type": "bot",
                    "reason": (
                        "Telegram authenticated as a bot, but this workflow requires a user session. "
                        "Rerun with --reset-session --phone +8210..."
                    ),
                    "channel_history_supported": False,
                }
            return {
                "ok": True,
                "session": str(session),
                "session_type": "user",
                "user_id": getattr(me, "id", None),
                "username": getattr(me, "username", None),
                "channel_history_supported": True,
            }
        except ValueError as exc:
            return {
                "ok": False,
                "session": str(session),
                "reason": (
                    f"telegram authorization failed: {exc}. "
                    "For channel history, authenticate with a phone-number user session. "
                    "Use `uv run python scripts/news_sources.py telegram-auth --reset-session --phone +8210...`."
                ),
            }
        finally:
            with contextlib.suppress(Exception):
                await client.disconnect()
            secure_telegram_session_files(session)


def authorize_telegram_session(
    *,
    phone: str | None = None,
    reset_session: bool = False,
) -> dict[str, Any]:
    return asyncio.run(_authorize_telegram_session_async(
        phone=phone,
        reset_session=reset_session,
    ))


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
        source_type="manual",
        trust_tier="user_supplied",
        tags=payload.get("tags") if isinstance(payload.get("tags"), list) else ["manual"],
        sentiment=sentiment,
        symbols=symbols,
        symbol_provenance="user_asserted",
        provenance_verified=False,
    )
    claimed_trust_tier = payload.get("claimed_trust_tier") or payload.get("trust_tier")
    if claimed_trust_tier:
        normalized["claimed_trust_tier"] = clean_text(claimed_trust_tier)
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


def _parse_source_selection(values: list[str] | None, defaults: tuple[str, ...]) -> list[str]:
    if not values:
        return list(defaults)
    parsed: list[str] = []
    for value in values:
        parsed.extend(item.strip() for item in value.split(",") if item.strip())
    if "none" in parsed:
        return []
    if "all" in parsed:
        return list(defaults)
    return parsed


def _parallel_ordered(items: list[Any], worker: Any, max_workers: int) -> list[Any]:
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(items)))) as executor:
        futures = [executor.submit(worker, item) for item in items]
        return [future.result() for future in futures]


def _parallel_source_results(selected: list[str], fetch_source: Any) -> dict[str, dict[str, Any]]:
    def run(source: str) -> dict[str, Any]:
        started = time.monotonic()
        try:
            result = fetch_source(source)
        except Exception as exc:
            result = {
                "articles": [],
                "status": {
                    "ok": False,
                    "reason": redact_error_text(exc),
                    "exception_type": type(exc).__name__,
                },
            }
        if not isinstance(result, dict):
            result = {
                "articles": [],
                "status": {
                    "ok": False,
                    "reason": f"source {source!r} returned non-dict result",
                },
            }
        status = result.get("status")
        if not isinstance(status, dict):
            status = {"ok": True, "count": len(result.get("articles") or [])}
        status["duration_seconds"] = round(time.monotonic() - started, 3)
        result["status"] = status
        return result

    return dict(zip(selected, _parallel_ordered(selected, run, SOURCE_FETCH_WORKERS), strict=True))


def score_discovery_candidates(
    articles: list[dict[str, Any]],
    *,
    as_of: str,
    half_life_days: float,
    min_sources: int,
    min_score: float,
    min_trusted_sources: int = 0,
) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = {}
    seen_stories: set[tuple[str, str]] = set()
    for item in articles:
        symbols = symbols_from_article_payload(item)
        if not symbols:
            continue
        source = clean_text(item.get("source") or "unknown")
        source_root = source.split("_", 1)[0]
        trust_tier = clean_text(item.get("trust_tier") or "")
        recency = decay_weight(item.get("date"), as_of, half_life_days)
        if recency <= 0:
            continue
        source_weight = SOURCE_WEIGHTS.get(source_root, SOURCE_WEIGHTS.get(source, 0.7))
        trust_weight = TRUST_TIER_WEIGHTS.get(trust_tier, 0.65)
        sentiment = item.get("sentiment")
        if isinstance(sentiment, dict):
            sentiment = number(sentiment.get("polarity"))
        sentiment_boost = 1.0 + max(-0.25, min(0.35, number(sentiment) or 0.0))
        contribution = source_weight * trust_weight * recency * sentiment_boost
        normalized_title = re.sub(r"[^a-z0-9가-힣]+", " ", clean_text(item.get("title")).lower()).strip()
        story_key = normalized_title or clean_text(item.get("link")).lower()
        for ticker in symbols:
            if story_key and (ticker, story_key) in seen_stories:
                continue
            if story_key:
                seen_stories.add((ticker, story_key))
            bucket = buckets.setdefault(
                ticker,
                {
                    "ticker": ticker,
                    "score": 0.0,
                    "mention_count": 0,
                    "sources": {},
                    "trust_tiers": {},
                    "_source_trust_tiers": {},
                    "latest": None,
                    "evidence": [],
                },
            )
            bucket["score"] += contribution
            bucket["mention_count"] += 1
            bucket["sources"][source] = bucket["sources"].get(source, 0) + 1
            if trust_tier:
                bucket["trust_tiers"][trust_tier] = bucket["trust_tiers"].get(trust_tier, 0) + 1
                bucket["_source_trust_tiers"][source] = trust_tier
            item_date = item.get("date")
            if item_date and (not bucket["latest"] or str(item_date) > str(bucket["latest"])):
                bucket["latest"] = item_date
            if len(bucket["evidence"]) < 5:
                bucket["evidence"].append({
                    "date": item.get("date"),
                    "title": item.get("title"),
                    "publisher": item.get("publisher"),
                    "source": source,
                    "trust_tier": trust_tier,
                    "link": item.get("link"),
                    "contribution": round(contribution, 4),
                })

    candidates = []
    for bucket in buckets.values():
        source_count = len(bucket["sources"])
        if source_count < min_sources:
            continue
        bucket["source_count"] = source_count
        source_trust_tiers = bucket.pop("_source_trust_tiers", {})
        trusted_source_count = len({
            source
            for source, trust_tier in source_trust_tiers.items()
            if trust_tier in DISCOVERY_TRUSTED_TIERS
        })
        if trusted_source_count < min_trusted_sources:
            continue
        bucket["trusted_source_count"] = trusted_source_count
        bucket["score"] = round(bucket["score"] * (1.0 + 0.15 * max(0, source_count - 1)), 4)
        if bucket["score"] < min_score:
            continue
        bucket["sources"] = dict(sorted(bucket["sources"].items(), key=lambda item: item[1], reverse=True))
        bucket["trust_tiers"] = dict(sorted(bucket["trust_tiers"].items(), key=lambda item: item[1], reverse=True))
        source_roots = {source.split("_", 1)[0] for source in bucket["sources"]}
        quality_flags = []
        if source_count == 1:
            quality_flags.append("single_source")
        if trusted_source_count == 0:
            quality_flags.append("no_trusted_source")
        if source_roots and source_roots <= {"stocktwits", "reddit"}:
            quality_flags.append("social_only")
        bucket["quality_flags"] = quality_flags
        if source_count >= 2 and trusted_source_count >= 1:
            bucket["review_priority"] = "high"
        elif trusted_source_count >= 1:
            bucket["review_priority"] = "medium"
        else:
            bucket["review_priority"] = "low"
        candidates.append(bucket)
    ranked = sorted(candidates, key=lambda item: (item["score"], item["source_count"], item["mention_count"]), reverse=True)
    for index, candidate in enumerate(ranked, start=1):
        candidate["rank"] = index
    return ranked


def validate_discovery_instruments(
    candidates: list[dict[str, Any]],
    *,
    asset_scope: str = "equity",
    limit: int = 25,
) -> list[dict[str, Any]]:
    if asset_scope == "all" or limit <= 0:
        return candidates
    try:
        import yfinance as yf
    except ImportError:
        for candidate in candidates[:limit]:
            candidate["instrument"] = {"ok": False, "reason": "yfinance is not installed"}
            candidate.setdefault("quality_flags", []).append("instrument_unverified")
        return candidates

    filtered: list[dict[str, Any]] = []
    for index, candidate in enumerate(candidates):
        if index >= limit:
            filtered.append(candidate)
            continue
        yf_symbol = yfinance_symbol_for_ticker(candidate.get("ticker", ""))
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                info = yf.Ticker(yf_symbol).get_info()
            quote_type = info.get("quoteType")
            instrument = {
                "ok": True,
                "symbol": yf_symbol,
                "quote_type": quote_type,
                "type": info.get("typeDisp"),
                "name": info.get("shortName") or info.get("longName"),
                "exchange": info.get("exchange"),
                "market": info.get("market"),
                "sector": info.get("sector"),
                "industry": info.get("industry"),
            }
            candidate["instrument"] = instrument
            if not quote_type_allowed(quote_type, asset_scope):
                candidate.setdefault("quality_flags", []).append("excluded_by_asset_scope")
                continue
        except Exception as exc:
            candidate["instrument"] = {"ok": False, "symbol": yf_symbol, "reason": str(exc)}
            candidate.setdefault("quality_flags", []).append("instrument_unverified")
        filtered.append(candidate)

    for index, candidate in enumerate(filtered, start=1):
        candidate["rank"] = index
    return filtered


def build_discovery_bundle(
    *,
    request: str | None = None,
    themes: list[str] | None = None,
    sources: list[str] | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    days: int = 3,
    limit: int = 20,
    top: int = 30,
    registry_path: str | None = None,
    telegram_registry_path: str | None = None,
    include_global: bool = True,
    half_life_days: float = 2.0,
    min_sources: int = 2,
    min_score: float = 0.0,
    min_trusted_sources: int = 1,
    asset_scope: str = "equity",
    validate_instruments: bool = True,
    instrument_validation_limit: int | None = None,
) -> dict[str, Any]:
    to_date = to_date or date.today().isoformat()
    from_date = from_date or default_from(days)
    registry = load_registry(registry_path)
    selected = _parse_source_selection(sources, DISCOVERY_SOURCES)
    articles: list[dict[str, Any]] = []
    source_status: dict[str, Any] = {}

    def fetch_discovery_source(source: str) -> dict[str, Any]:
        if source == "eodhd":
            return fetch_eodhd_discovery(from_date, to_date, limit)
        if source == "yfinance":
            return fetch_yfinance_discovery(registry, from_date, to_date, limit)
        if source == "stocktwits":
            return fetch_stocktwits_discovery(limit, from_date, to_date)
        if source == "reddit":
            return fetch_reddit_discovery(registry, from_date, to_date, max(1, min(25, limit // 3 or 1)))
        if source == "telegram":
            return fetch_telegram_discovery(from_date, to_date, limit, registry_path=telegram_registry_path, include_global=include_global)
        if source == "gdelt":
            return fetch_gdelt_discovery(registry, from_date, to_date, limit)
        if source == "rss":
            return fetch_registry_rss_discovery(registry, from_date, to_date, limit, include_global)
        return {"articles": [], "status": {"ok": False, "reason": f"source {source!r} is not supported for discovery"}}

    source_results = _parallel_source_results(selected, fetch_discovery_source)
    for source in selected:
        result = source_results[source]
        articles.extend(result.get("articles") or [])
        source_status[source] = result.get("status") or {"ok": True, "count": len(result.get("articles") or [])}

    candidates = score_discovery_candidates(
        articles,
        as_of=to_date,
        half_life_days=half_life_days,
        min_sources=min_sources,
        min_score=min_score,
        min_trusted_sources=min_trusted_sources,
    )
    actual_instrument_validation_limit = top if instrument_validation_limit is None else instrument_validation_limit
    if validate_instruments:
        candidates = validate_discovery_instruments(
            candidates,
            asset_scope=asset_scope,
            limit=actual_instrument_validation_limit,
        )
    requested_themes = infer_themes_from_request(request, themes)
    rejected_candidates: list[dict[str, Any]] = []
    if requested_themes:
        matched_candidates = []
        for candidate in candidates:
            theme_fit = evaluate_theme_fit(candidate, requested_themes)
            candidate["theme_fit"] = theme_fit
            if theme_fit["matched"]:
                matched_candidates.append(candidate)
            else:
                candidate.setdefault("quality_flags", []).append("theme_mismatch")
                rejected_candidates.append({
                    "ticker": candidate.get("ticker"),
                    "rank": candidate.get("rank"),
                    "score": candidate.get("score"),
                    "instrument": candidate.get("instrument"),
                    "theme_fit": theme_fit,
                    "evidence": candidate.get("evidence", [])[:3],
                })
        candidates = matched_candidates

    source_summary = {
        "ok": sorted(source for source, status in source_status.items() if isinstance(status, dict) and status.get("ok")),
        "failed": sorted(source for source, status in source_status.items() if isinstance(status, dict) and status.get("ok") is False),
    }
    return {
        "metadata": {
            "request": request,
            "from": from_date,
            "to": to_date,
            "sources": selected,
            "article_count": len(articles),
            "candidate_count": len(candidates),
            "scoring": {
                "half_life_days": half_life_days,
                "min_sources": min_sources,
                "min_score": min_score,
                "min_trusted_sources": min_trusted_sources,
                "asset_scope": asset_scope,
                "validate_instruments": validate_instruments,
                "instrument_validation_limit": actual_instrument_validation_limit,
                "themes": requested_themes,
            },
            "telegram_registry_path": telegram_registry_path,
        },
        "source_summary": source_summary,
        "source_status": source_status,
        "candidates": candidates[:top],
        "rejected_candidates": rejected_candidates,
    }


def build_news_bundle(
    ticker: str,
    *,
    sources: list[str] | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    days: int = 14,
    limit: int = 20,
    registry_path: str | None = None,
    telegram_registry_path: str | None = None,
    manual_paths: list[str] | None = None,
    include_global: bool = False,
) -> dict[str, Any]:
    to_date = to_date or date.today().isoformat()
    from_date = from_date or default_from(days)
    registry = load_registry(registry_path)
    selected = _parse_source_selection(sources, DEFAULT_SOURCES)
    articles: list[dict[str, Any]] = []
    source_status: dict[str, Any] = {}
    sentiment_payload = None

    def fetch_news_source(source: str) -> dict[str, Any]:
        if source == "eodhd":
            return fetch_eodhd(ticker, from_date, to_date, limit)
        if source == "yfinance":
            return fetch_yfinance(ticker, from_date, to_date, limit)
        if source == "stocktwits":
            return fetch_stocktwits(ticker, limit, from_date, to_date)
        if source == "reddit":
            return fetch_reddit(ticker, registry, max(1, min(10, limit // 3 or 1)), from_date, to_date)
        if source == "telegram":
            return fetch_telegram(
                ticker,
                from_date,
                to_date,
                limit,
                registry_path=telegram_registry_path,
                include_global=include_global,
            )
        if source == "gdelt":
            return fetch_gdelt(ticker, from_date, to_date, limit, registry.get("global_news_queries", []))
        if source == "sec":
            return fetch_sec_submissions(ticker, limit, from_date, to_date)
        if source == "rss":
            return fetch_registry_rss(ticker, registry, from_date, to_date, limit, include_global)
        return {"articles": [], "status": {"ok": False, "reason": f"unknown source {source!r}"}}

    source_results = _parallel_source_results(selected, fetch_news_source)
    for source in selected:
        result = source_results[source]
        if source == "eodhd":
            sentiment_payload = result.get("sentiment") or sentiment_payload
        articles.extend(result.get("articles") or [])
        source_status[source] = result.get("status") or {"ok": True, "count": len(result.get("articles") or [])}

    manual_articles = load_manual_articles(manual_paths, ticker)
    if manual_articles:
        articles.extend(manual_articles)
        source_status["manual"] = {"ok": True, "count": len(manual_articles)}

    analysis = analyze_news(ticker, articles, sentiment_payload, None, to_date).to_dict()
    retrieved_at = datetime.now(UTC).isoformat()
    return {
        "metadata": {
            "ticker": ticker,
            "from": from_date,
            "to": to_date,
            "sources": selected,
            "manual_paths": manual_paths or [],
            "telegram_registry_path": telegram_registry_path,
            "decision_time": f"{to_date}T23:59:59.999999+00:00",
            "retrieved_at": retrieved_at,
            "point_in_time_certified": False,
            "historical_replay_supported": False,
            "availability_policy": "publication_or_acceptance_timestamp_only",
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
    news["supplemental_metadata"] = news_bundle.get("metadata") or {}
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
