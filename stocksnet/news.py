"""Deterministic news normalization and event scoring."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from math import exp
import re
from typing import Any


EVENT_TAXONOMY: dict[str, dict[str, tuple[str, ...]]] = {
    "earnings": {
        "positive": ("beats", "beat estimates", "tops estimates", "record revenue", "earnings beat"),
        "negative": ("misses", "missed estimates", "earnings miss", "profit warning", "margin pressure"),
        "neutral": ("earnings", "quarterly results", "reports results"),
    },
    "guidance": {
        "positive": ("raises guidance", "raises forecast", "lifts outlook", "raises outlook"),
        "negative": ("cuts guidance", "lowers forecast", "lowers outlook", "withdraws guidance"),
        "neutral": ("guidance", "outlook", "forecast"),
    },
    "analyst_rating": {
        "positive": ("upgrade", "upgraded", "raises price target", "initiates buy", "outperform"),
        "negative": ("downgrade", "downgraded", "cuts price target", "underperform", "sell rating"),
        "neutral": ("price target", "analyst", "rating"),
    },
    "legal_regulatory": {
        "positive": ("wins approval", "settles probe", "case dismissed", "cleared by regulator"),
        "negative": ("lawsuit", "probe", "investigation", "antitrust", "sec charges", "doj", "fine", "ban", "recall"),
        "neutral": ("regulator", "regulatory", "court", "legal"),
    },
    "capital_return": {
        "positive": ("buyback", "repurchase", "dividend increase", "raises dividend", "special dividend"),
        "negative": ("dividend cut", "suspends dividend", "share dilution", "secondary offering"),
        "neutral": ("dividend", "capital return"),
    },
    "mna": {
        "positive": ("acquires", "to buy", "merger agreement", "takeover offer"),
        "negative": ("deal collapses", "terminates merger", "blocked merger"),
        "neutral": ("merger", "acquisition", "m&a", "takeover"),
    },
    "product_supply": {
        "positive": ("launches", "partnership", "supply deal", "contract win", "approval for product"),
        "negative": ("supply disruption", "shortage", "production halt", "product delay", "recall"),
        "neutral": ("product", "supply", "launch", "partnership"),
    },
    "management_governance": {
        "positive": ("appoints ceo", "new cfo", "board refresh"),
        "negative": ("ceo resigns", "cfo resigns", "accounting issue", "restatement", "whistleblower"),
        "neutral": ("management", "board", "governance", "ceo", "cfo"),
    },
    "macro_geopolitical": {
        "positive": ("tariff relief", "stimulus", "rate cut hopes", "trade deal"),
        "negative": ("tariff", "sanctions", "trade war", "geopolitical", "rate hike", "inflation shock"),
        "neutral": ("fed", "inflation", "rates", "china", "oil", "macro"),
    },
}


EVENT_WEIGHTS = {
    "earnings": 0.8,
    "guidance": 1.0,
    "analyst_rating": 0.35,
    "legal_regulatory": 0.9,
    "capital_return": 0.45,
    "mna": 0.5,
    "product_supply": 0.45,
    "management_governance": 0.55,
    "macro_geopolitical": 0.35,
}


@dataclass
class NormalizedArticle:
    article_id: str
    date: str | None
    age_days: float | None
    title: str
    content_excerpt: str
    link: str
    symbols: list[str]
    tags: list[str]
    source: str = ""
    publisher: str = ""
    source_type: str = ""
    trust_tier: str = ""
    sentiment_polarity: float | None = None
    sentiment_pos: float | None = None
    sentiment_neg: float | None = None
    event_categories: list[str] = field(default_factory=list)
    event_polarity: str = "neutral"
    impact_score: float = 0.0
    freshness_score: float = 0.0
    relevance_score: float = 0.0
    quality_score: float = 0.0


@dataclass
class NewsAnalysis:
    ticker: str
    as_of: str
    article_count_raw: int
    article_count_deduped: int
    coverage: str
    stance: str
    confidence: float
    aggregate_score: float
    weighted_sentiment: float | None
    event_counts: dict[str, int]
    source_counts: dict[str, int]
    top_catalysts: list[dict[str, Any]]
    top_risks: list[dict[str, Any]]
    sentiment_trend: dict[str, Any]
    word_weights: dict[str, Any]
    quality_flags: list[str]
    articles: list[NormalizedArticle]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(text[:10])
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def clean_text(value: Any, limit: int | None = None) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if limit and len(text) > limit:
        return text[:limit].rstrip() + "..."
    return text


def normalize_symbol(symbol: str) -> str:
    return str(symbol or "").strip().upper()


def article_identity(article: dict[str, Any]) -> str:
    link = clean_text(article.get("link"))
    if link:
        return sha256(link.encode("utf-8")).hexdigest()[:16]
    title = clean_text(article.get("title")).lower()
    day = str(article.get("date") or "")[:10]
    return sha256(f"{day}:{title}".encode("utf-8")).hexdigest()[:16]


def sentiment_value(article: dict[str, Any]) -> tuple[float | None, float | None, float | None]:
    sentiment = article.get("sentiment") if isinstance(article.get("sentiment"), dict) else {}
    return (
        number(sentiment.get("polarity")),
        number(sentiment.get("pos")),
        number(sentiment.get("neg")),
    )


def number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def classify_event(text: str) -> tuple[list[str], str, float]:
    lowered = text.lower()
    categories: list[str] = []
    score = 0.0
    for category, buckets in EVENT_TAXONOMY.items():
        positive = any(term in lowered for term in buckets["positive"])
        negative = any(term in lowered for term in buckets["negative"])
        neutral = any(term in lowered for term in buckets["neutral"])
        if not (positive or negative or neutral):
            continue
        categories.append(category)
        weight = EVENT_WEIGHTS.get(category, 0.25)
        if positive:
            score += weight
        if negative:
            score -= weight
    if score > 0.15:
        polarity = "positive"
    elif score < -0.15:
        polarity = "negative"
    else:
        polarity = "neutral"
    return categories, polarity, score


def sentiment_trend(ticker: str, sentiment_payload: Any) -> dict[str, Any]:
    series = []
    candidates = {
        ticker,
        ticker.upper(),
        ticker.lower(),
        ticker.split(".")[0],
        ticker.split(".")[0].upper(),
        ticker.split(".")[0].lower(),
    }
    if isinstance(sentiment_payload, dict):
        if isinstance(sentiment_payload.get("ticker"), dict):
            normalized_map = {normalize_symbol(key): value for key, value in sentiment_payload["ticker"].items()}
            series = next((sentiment_payload["ticker"].get(key) for key in candidates if key in sentiment_payload["ticker"]), None)
            series = series or next((normalized_map.get(normalize_symbol(key)) for key in candidates if normalize_symbol(key) in normalized_map), [])
        else:
            normalized_map = {normalize_symbol(key): value for key, value in sentiment_payload.items()}
            series = next((sentiment_payload.get(key) for key in candidates if key in sentiment_payload), None)
            series = series or next((normalized_map.get(normalize_symbol(key)) for key in candidates if normalize_symbol(key) in normalized_map), [])
    rows = [row for row in series if isinstance(row, dict)]
    rows.sort(key=lambda row: str(row.get("date") or ""))
    if not rows:
        return {"available": False, "reason": "No sentiment time series supplied."}
    recent = rows[-5:]
    values = [number(row.get("normalized")) for row in recent]
    values = [value for value in values if value is not None]
    counts = [int(number(row.get("count")) or 0) for row in recent]
    if not values:
        return {"available": False, "reason": "Sentiment series has no numeric normalized values."}
    return {
        "available": True,
        "latest_date": recent[-1].get("date"),
        "latest": values[-1],
        "average_5": sum(values) / len(values),
        "article_count_5": sum(counts),
        "slope_5": values[-1] - values[0] if len(values) > 1 else 0.0,
    }


def normalize_word_weights(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {"available": False, "top_words": [], "meta": {}}
    if isinstance(payload.get("error"), dict):
        return {"available": False, "top_words": [], "meta": {}, "error": payload["error"]}
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    top_words = sorted(
        [{"word": str(word), "weight": parsed} for word, weight in data.items() if (parsed := number(weight)) is not None],
        key=lambda item: item["weight"],
        reverse=True,
    )
    return {"available": bool(top_words), "top_words": top_words[:20], "meta": payload.get("meta") or {}}


def analyze_news(
    ticker: str,
    articles_payload: Any,
    sentiment_payload: Any = None,
    word_weights_payload: Any = None,
    as_of: str | None = None,
) -> NewsAnalysis:
    ticker_upper = normalize_symbol(ticker)
    raw_articles = [article for article in (articles_payload if isinstance(articles_payload, list) else []) if isinstance(article, dict)]
    as_of_dt = parse_dt(as_of) or datetime.now(UTC)
    deduped: dict[str, NormalizedArticle] = {}

    for article in raw_articles:
        title = clean_text(article.get("title"))
        content = clean_text(article.get("content"))
        combined_text = f"{title} {content}"
        categories, event_polarity, event_score = classify_event(combined_text)
        polarity, pos, neg = sentiment_value(article)
        article_dt = parse_dt(article.get("date"))
        age_days = (as_of_dt - article_dt).total_seconds() / 86400 if article_dt else None
        freshness = exp(-max(age_days or 0.0, 0.0) / 14.0) if age_days is not None else 0.25
        symbols = [normalize_symbol(symbol) for symbol in article.get("symbols", []) if symbol]
        tags = [clean_text(tag) for tag in article.get("tags", []) if tag]
        relevance = 1.0 if ticker_upper in symbols else 0.55 if not symbols else 0.35
        content_quality = min(1.0, (len(title) / 80) * 0.4 + (len(content) / 800) * 0.6)
        sentiment_component = polarity if polarity is not None else 0.0
        impact = (0.65 * sentiment_component + 0.35 * event_score) * freshness * relevance
        normalized = NormalizedArticle(
            article_id=article_identity(article),
            date=article_dt.isoformat() if article_dt else None,
            age_days=round(age_days, 2) if age_days is not None else None,
            title=title,
            content_excerpt=clean_text(content, 420),
            link=clean_text(article.get("link")),
            symbols=symbols,
            tags=tags,
            source=clean_text(article.get("source") or article.get("source_id")),
            publisher=clean_text(article.get("publisher") or article.get("source")),
            source_type=clean_text(article.get("source_type") or article.get("access_method")),
            trust_tier=clean_text(article.get("trust_tier")),
            sentiment_polarity=polarity,
            sentiment_pos=pos,
            sentiment_neg=neg,
            event_categories=categories or ["unclassified"],
            event_polarity=event_polarity,
            impact_score=round(impact, 4),
            freshness_score=round(freshness, 4),
            relevance_score=round(relevance, 4),
            quality_score=round(content_quality, 4),
        )
        existing = deduped.get(normalized.article_id)
        if existing is None or normalized.quality_score > existing.quality_score:
            deduped[normalized.article_id] = normalized

    articles = sorted(deduped.values(), key=lambda item: (abs(item.impact_score), item.freshness_score), reverse=True)
    event_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    for article in articles:
        for category in article.event_categories:
            event_counts[category] = event_counts.get(category, 0) + 1
        source_label = article.publisher or article.source or "unknown"
        source_counts[source_label] = source_counts.get(source_label, 0) + 1

    scored = [article for article in articles if article.sentiment_polarity is not None]
    weighted_sentiment = None
    if scored:
        denom = sum(max(article.freshness_score * article.relevance_score, 0.01) for article in scored)
        weighted_sentiment = sum((article.sentiment_polarity or 0.0) * article.freshness_score * article.relevance_score for article in scored) / denom

    trend = sentiment_trend(ticker_upper, sentiment_payload)
    trend_score = trend.get("average_5") if trend.get("available") else 0.0
    article_score = sum(article.impact_score for article in articles[:10]) / max(1, min(len(articles), 10))
    aggregate = 0.65 * article_score + 0.35 * float(trend_score or 0.0)
    stance = "bullish" if aggregate > 0.08 else "bearish" if aggregate < -0.08 else "neutral"

    quality_flags: list[str] = []
    if not articles:
        quality_flags.append("NO_NEWS_ARTICLES")
    if len(articles) < 5:
        quality_flags.append("LOW_NEWS_COVERAGE")
    if len(articles) < len(raw_articles):
        quality_flags.append(f"DEDUPED_{len(raw_articles) - len(articles)}_ARTICLES")
    if not trend.get("available"):
        quality_flags.append("NO_SENTIMENT_TREND")
    weights = normalize_word_weights(word_weights_payload)
    if isinstance(weights.get("error"), dict):
        quality_flags.append("WORD_WEIGHTS_UNAVAILABLE")

    coverage = "high" if len(articles) >= 25 else "medium" if len(articles) >= 8 else "low"
    confidence = min(0.85, 0.25 + 0.015 * len(articles) + (0.15 if trend.get("available") else 0.0))
    catalysts = [article for article in articles if article.impact_score > 0]
    risks = [article for article in articles if article.impact_score < 0]
    return NewsAnalysis(
        ticker=ticker_upper,
        as_of=as_of_dt.date().isoformat(),
        article_count_raw=len(raw_articles),
        article_count_deduped=len(articles),
        coverage=coverage,
        stance=stance,
        confidence=round(confidence, 4),
        aggregate_score=round(aggregate, 4),
        weighted_sentiment=round(weighted_sentiment, 4) if weighted_sentiment is not None else None,
        event_counts=event_counts,
        source_counts=source_counts,
        top_catalysts=[asdict(article) for article in catalysts[:5]],
        top_risks=[asdict(article) for article in risks[:5]],
        sentiment_trend=trend,
        word_weights=weights,
        quality_flags=quality_flags,
        articles=articles[:50],
    )
