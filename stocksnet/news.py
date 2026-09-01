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


NEWS_ANALYSIS_METHODOLOGY_VERSION = "2.2.0"
DETERMINISTIC_NEWS_DIRECTION_ENABLED = False
# News and filings can contribute to issuer-level direction, but social and
# unattributed material remains useful only as a monitoring sensor.  Keep these
# weights deliberately bounded: provenance is not evidence that a claim is true.
DIRECTIONAL_TRUST_WEIGHTS = {
    "primary_official": 1.0,
    "filing": 1.0,
    "market_data_vendor": 0.7,
    "media": 0.65,
    "broker_research": 0.6,
    "analyst": 0.55,
}
NON_DIRECTIONAL_TRUST_TIERS = {
    "",
    "unknown",
    "social_chatter",
    "speculative",
    "speculative_social_chatter",
    "messaging",
    "messaging_channel",
    "community_research",
    "open_aggregator",
    "user_supplied",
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
    symbol_provenance: str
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
    trust_weight: float = 0.0
    provenance_verified: bool = False
    entity_relevant: bool = False
    directional_eligible: bool = False
    quality_flags: list[str] = field(default_factory=list)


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
    methodology_version: str
    quality_summary: dict[str, Any]
    monitoring_summary: dict[str, Any]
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


def normalized_title_tokens(title: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", title.casefold(), flags=re.UNICODE))


def titles_are_near_duplicates(left: str, right: str) -> bool:
    left_tokens = normalized_title_tokens(left)
    right_tokens = normalized_title_tokens(right)
    if not left_tokens or not right_tokens:
        return False
    if left_tokens == right_tokens:
        return True
    left_set = set(left_tokens)
    right_set = set(right_tokens)
    if min(len(left_set), len(right_set)) < 4:
        return False
    shared = len(left_set & right_set)
    return shared >= 4 and shared / min(len(left_set), len(right_set)) >= 0.9 and shared / max(len(left_set), len(right_set)) >= 0.75


def phrase_matches(text: str, phrase: str) -> bool:
    escaped = re.escape(phrase.strip()).replace(r"\ ", r"\s+")
    return bool(escaped and re.search(rf"(?<!\w){escaped}(?!\w)", text, flags=re.IGNORECASE))


def directional_trust_weight(trust_tier: str, source_type: str) -> float:
    tier = trust_tier.strip().lower()
    source_kind = source_type.strip().lower()
    if source_kind == "filing":
        return 1.0
    if source_kind in {"social", "messaging"} or tier in NON_DIRECTIONAL_TRUST_TIERS:
        return 0.0
    return DIRECTIONAL_TRUST_WEIGHTS.get(tier, 0.0)


def verified_article_provenance(article: dict[str, Any], source: str, source_type: str, trust_tier: str) -> bool:
    # Registry labels, URL hostnames, and caller-supplied booleans are claims,
    # not authenticated source identity.  Keep them visible for monitoring but
    # fail closed until ingestion emits a signed/hashed provenance envelope.
    del article, source, source_type, trust_tier
    return False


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
    categories: list[str] = []
    score = 0.0
    for category, buckets in EVENT_TAXONOMY.items():
        positive = any(phrase_matches(text, term) for term in buckets["positive"])
        negative = any(phrase_matches(text, term) for term in buckets["negative"])
        neutral = any(phrase_matches(text, term) for term in buckets["neutral"])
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


def sentiment_trend(ticker: str, sentiment_payload: Any, as_of: str | None = None) -> dict[str, Any]:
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
    as_of_dt = parse_dt(as_of) or datetime.now(UTC)
    if as_of and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(as_of).strip()):
        as_of_dt = as_of_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    rows = [
        row
        for row in series
        if isinstance(row, dict)
        and (row_dt := parse_dt(row.get("date"))) is not None
        and row_dt <= as_of_dt
    ]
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
    entity_aliases: list[str] | tuple[str, ...] | None = None,
) -> NewsAnalysis:
    ticker_upper = normalize_symbol(ticker)
    ticker_root = ticker_upper.split(".", 1)[0]
    entity_terms = [ticker_upper]
    if len(ticker_root) >= 2:
        entity_terms.append(ticker_root)
    entity_terms.extend(clean_text(alias) for alias in (entity_aliases or []) if clean_text(alias))
    raw_articles = [article for article in (articles_payload if isinstance(articles_payload, list) else []) if isinstance(article, dict)]
    as_of_dt = parse_dt(as_of) or datetime.now(UTC)
    if as_of and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(as_of).strip()):
        as_of_dt = as_of_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    deduped: list[NormalizedArticle] = []
    gate_counts = {"entity": 0, "trust": 0, "provenance": 0, "missing_date": 0, "future_date": 0, "policy": 0}
    dedupe_counts = {"identity": 0, "title": 0}

    for article in raw_articles:
        title = clean_text(article.get("title"))
        content = clean_text(article.get("content"))
        combined_text = f"{title} {content}"
        categories, event_polarity, event_score = classify_event(combined_text)
        polarity, pos, neg = sentiment_value(article)
        article_dt = parse_dt(article.get("date"))
        age_days = (as_of_dt - article_dt).total_seconds() / 86400 if article_dt else None
        future_dated = article_dt is not None and article_dt > as_of_dt
        freshness = exp(-max(age_days or 0.0, 0.0) / 14.0) if age_days is not None and not future_dated else 0.0
        raw_symbols = article.get("symbols") if isinstance(article.get("symbols"), list) else []
        symbols = list(dict.fromkeys(normalize_symbol(symbol) for symbol in raw_symbols if symbol))
        symbol_roots = {symbol.split(".", 1)[0] for symbol in symbols}
        tags = [clean_text(tag) for tag in article.get("tags", []) if tag]
        source = clean_text(article.get("source") or article.get("source_id"))
        publisher = clean_text(article.get("publisher") or article.get("source"))
        source_type = clean_text(article.get("source_type") or article.get("access_method")).lower()
        trust_tier = clean_text(article.get("trust_tier")).lower()
        if not trust_tier and source_type == "filing":
            trust_tier = "primary_official"
        elif not trust_tier and source.lower() in {"eodhd", "yfinance"}:
            trust_tier = "market_data_vendor"
        target_symbol_present = ticker_upper in symbols or ticker_root in symbol_roots
        direct_entity_mention = any(phrase_matches(combined_text, term) for term in entity_terms)
        symbol_provenance = clean_text(article.get("symbol_provenance")).lower()
        provenance_verified = verified_article_provenance(article, source, source_type, trust_tier)
        verified_symbol_scope = symbol_provenance in {"sec_cik", "verified_registry", "issuer_official"}
        entity_relevant = direct_entity_mention or (target_symbol_present and verified_symbol_scope and provenance_verified)
        relevance = 1.0 if target_symbol_present else 0.85 if direct_entity_mention else 0.0
        trust_weight = directional_trust_weight(trust_tier, source_type)
        article_quality_flags: list[str] = []
        if not entity_relevant:
            article_quality_flags.append("ENTITY_RELEVANCE_DIRECTIONAL_BLOCK")
            gate_counts["entity"] += 1
        if trust_weight <= 0:
            article_quality_flags.append("UNTRUSTED_SOURCE_DIRECTIONAL_BLOCK")
            gate_counts["trust"] += 1
        if not provenance_verified:
            article_quality_flags.append("UNVERIFIED_PROVENANCE_DIRECTIONAL_BLOCK")
            gate_counts["provenance"] += 1
        if article_dt is None:
            article_quality_flags.append("MISSING_DATE_DIRECTIONAL_BLOCK")
            gate_counts["missing_date"] += 1
        elif future_dated:
            article_quality_flags.append("FUTURE_DATE_DIRECTIONAL_BLOCK")
            gate_counts["future_date"] += 1
        if not DETERMINISTIC_NEWS_DIRECTION_ENABLED:
            article_quality_flags.append("DETERMINISTIC_NEWS_DIRECTION_DISABLED")
            gate_counts["policy"] += 1
        directional_eligible = not article_quality_flags
        content_quality = min(1.0, (len(title) / 80) * 0.4 + (len(content) / 800) * 0.6)
        sentiment_component = polarity if polarity is not None else 0.0
        impact = (0.65 * sentiment_component + 0.35 * event_score) * freshness * relevance * trust_weight if directional_eligible else 0.0
        normalized = NormalizedArticle(
            article_id=article_identity(article),
            date=article_dt.isoformat() if article_dt else None,
            age_days=round(age_days, 2) if age_days is not None else None,
            title=title,
            content_excerpt=clean_text(content, 420),
            link=clean_text(article.get("link")),
            symbols=symbols,
            symbol_provenance=symbol_provenance,
            tags=tags,
            source=source,
            publisher=publisher,
            source_type=source_type,
            trust_tier=trust_tier or "unknown",
            sentiment_polarity=polarity,
            sentiment_pos=pos,
            sentiment_neg=neg,
            event_categories=categories or ["unclassified"],
            event_polarity=event_polarity,
            impact_score=round(impact, 4),
            freshness_score=round(freshness, 4),
            relevance_score=round(relevance, 4),
            quality_score=round(content_quality, 4),
            trust_weight=round(trust_weight, 4),
            provenance_verified=provenance_verified,
            entity_relevant=entity_relevant,
            directional_eligible=directional_eligible,
            quality_flags=article_quality_flags,
        )
        duplicate_index = next((index for index, existing in enumerate(deduped) if existing.article_id == normalized.article_id), None)
        duplicate_kind = "identity"
        if duplicate_index is None:
            normalized_day = normalized.date[:10] if normalized.date else None
            duplicate_index = next(
                (
                    index
                    for index, existing in enumerate(deduped)
                    if (not normalized_day or not existing.date or existing.date[:10] == normalized_day)
                    and titles_are_near_duplicates(existing.title, normalized.title)
                ),
                None,
            )
            duplicate_kind = "title"
        if duplicate_index is None:
            deduped.append(normalized)
        else:
            dedupe_counts[duplicate_kind] += 1
            existing = deduped[duplicate_index]
            existing_rank = (existing.directional_eligible, existing.trust_weight, existing.quality_score)
            normalized_rank = (normalized.directional_eligible, normalized.trust_weight, normalized.quality_score)
            if normalized_rank > existing_rank:
                deduped[duplicate_index] = normalized

    articles = sorted(deduped, key=lambda item: (abs(item.impact_score), item.freshness_score), reverse=True)
    directional_articles = [article for article in articles if article.directional_eligible]
    event_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    for article in articles:
        if article.directional_eligible:
            for category in article.event_categories:
                event_counts[category] = event_counts.get(category, 0) + 1
        source_label = article.publisher or article.source or "unknown"
        source_counts[source_label] = source_counts.get(source_label, 0) + 1

    scored = [article for article in directional_articles if article.sentiment_polarity is not None]
    weighted_sentiment = None
    if scored:
        denom = sum(article.freshness_score * article.relevance_score * article.trust_weight for article in scored)
        if denom > 0:
            weighted_sentiment = sum(
                (article.sentiment_polarity or 0.0) * article.freshness_score * article.relevance_score * article.trust_weight for article in scored
            ) / denom

    trend = sentiment_trend(ticker_upper, sentiment_payload, as_of)
    scored_articles = directional_articles[:10]
    article_score = sum(article.impact_score for article in scored_articles) / max(1, len(scored_articles))
    aggregate = article_score
    stance = "bullish" if aggregate > 0.08 else "bearish" if aggregate < -0.08 else "neutral"

    quality_flags: list[str] = []
    if not articles:
        quality_flags.append("NO_NEWS_ARTICLES")
    if len(directional_articles) < 5:
        quality_flags.append("LOW_NEWS_COVERAGE")
    if len(articles) < len(raw_articles):
        quality_flags.append(f"DEDUPED_{len(raw_articles) - len(articles)}_ARTICLES")
    if gate_counts["entity"]:
        quality_flags.append(f"ENTITY_GATED_{gate_counts['entity']}_ARTICLES")
    if gate_counts["trust"]:
        quality_flags.append(f"NON_DIRECTIONAL_TRUST_{gate_counts['trust']}_ARTICLES")
    if gate_counts["provenance"]:
        quality_flags.append(f"UNVERIFIED_PROVENANCE_{gate_counts['provenance']}_ARTICLES")
    if gate_counts["missing_date"]:
        quality_flags.append(f"MISSING_DATE_GATED_{gate_counts['missing_date']}_ARTICLES")
    if gate_counts["future_date"]:
        quality_flags.append(f"FUTURE_DATE_GATED_{gate_counts['future_date']}_ARTICLES")
    if gate_counts["policy"]:
        quality_flags.append("DETERMINISTIC_NEWS_DIRECTION_DISABLED")
    if articles and not directional_articles:
        quality_flags.append("NO_DIRECTIONAL_NEWS")
    if not trend.get("available"):
        quality_flags.append("NO_SENTIMENT_TREND")
    weights = normalize_word_weights(word_weights_payload)
    if isinstance(weights.get("error"), dict):
        quality_flags.append("WORD_WEIGHTS_UNAVAILABLE")

    coverage = "high" if len(directional_articles) >= 25 else "medium" if len(directional_articles) >= 8 else "low"
    effective_count = sum(article.trust_weight for article in directional_articles)
    directional_sources = {article.publisher or article.source for article in directional_articles if article.publisher or article.source}
    confidence = 0.15
    confidence += min(0.25, 0.02 * effective_count)
    confidence += min(0.15, 0.05 * len(directional_sources))
    confidence = min(0.85, confidence)
    catalysts = [article for article in directional_articles if article.impact_score > 0]
    risks = [article for article in directional_articles if article.impact_score < 0]
    monitor_articles = [article for article in articles if not article.directional_eligible and article.entity_relevant]
    monitor_event_counts: dict[str, int] = {}
    for article in monitor_articles:
        for category in article.event_categories:
            if category != "unclassified":
                monitor_event_counts[category] = monitor_event_counts.get(category, 0) + 1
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
        methodology_version=NEWS_ANALYSIS_METHODOLOGY_VERSION,
        quality_summary={
            "entity_gating_applied": True,
            "entity_aliases_supplied": bool(entity_aliases),
            "directional_article_count": len(directional_articles),
            "monitor_only_article_count": len(articles) - len(directional_articles),
            "effective_directional_article_count": round(effective_count, 4),
            "entity_gated_raw_count": gate_counts["entity"],
            "non_directional_trust_raw_count": gate_counts["trust"],
            "unverified_provenance_raw_count": gate_counts["provenance"],
            "missing_date_gated_raw_count": gate_counts["missing_date"],
            "future_date_gated_raw_count": gate_counts["future_date"],
            "policy_gated_raw_count": gate_counts["policy"],
            "identity_deduped_count": dedupe_counts["identity"],
            "title_deduped_count": dedupe_counts["title"],
            "sentiment_trend_directional": False,
            "deterministic_news_direction_enabled": DETERMINISTIC_NEWS_DIRECTION_ENABLED,
        },
        monitoring_summary={
            "article_count": len(monitor_articles),
            "irrelevant_article_count": sum(not article.entity_relevant for article in articles),
            "event_counts": monitor_event_counts,
            "negative_event_titles": [article.title for article in monitor_articles if article.event_polarity == "negative"][:5],
            "positive_event_titles": [article.title for article in monitor_articles if article.event_polarity == "positive"][:5],
            "policy": "all_deterministic_news_monitor_only_pending_authenticated_provenance",
        },
        articles=articles[:50],
    )
