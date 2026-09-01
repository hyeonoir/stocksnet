#!/usr/bin/env python3
"""Read-only EODHD API CLI for investment research workflows."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from rich.console import Console
from rich.table import Table
from urllib3.util.retry import Retry


BASE_URL = "https://eodhd.com/api"
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
ENV_PATH = ROOT_DIR / ".env"
console = Console()


def redact_sensitive_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(
        r"(?i)((?:api[_-]?token|access[_-]?token|api[_-]?key|client[_-]?secret|token|secret)[\"']?\s*[:=]\s*[\"']?)[^\"'&,\s}]+",
        r"\1<redacted>",
        text,
    )
    return re.sub(r"(?i)bearer\s+[A-Za-z0-9._~+/-]+", "Bearer <redacted>", text)


def load_env() -> None:
    load_dotenv(ENV_PATH, override=False)


def api_token() -> str:
    token = os.environ.get("EODHD_API_KEY") or os.environ.get("EODHD_API_TOKEN")
    if not token:
        raise SystemExit("Missing EODHD_API_KEY or EODHD_API_TOKEN in .env")
    return token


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
    client.mount("https://", adapter)
    client.mount("http://", adapter)
    return client


CLIENT = session()


def print_http_error(response: requests.Response) -> None:
    print(f"HTTP {response.status_code} {response.reason}", file=sys.stderr)
    for header in ("X-RateLimit-Limit", "X-RateLimit-Remaining", "Retry-After"):
        if response.headers.get(header):
            print(f"{header}: {response.headers[header]}", file=sys.stderr)
    body = response.text
    try:
        body = json.dumps(response.json(), ensure_ascii=False, indent=2)
    except requests.JSONDecodeError:
        pass
    if body:
        print(redact_sensitive_text(body)[:5000], file=sys.stderr)


def api_get(path: str, params: dict[str, Any] | None = None) -> Any:
    query = {key: value for key, value in (params or {}).items() if value is not None}
    query.setdefault("api_token", api_token())
    query.setdefault("fmt", "json")
    url = f"{os.environ.get('EODHD_BASE_URL', BASE_URL)}{path if path.startswith('/') else '/' + path}"
    try:
        response = CLIENT.get(url, params=query, timeout=30)
    except requests.RequestException as exc:
        raise SystemExit(f"Network error while calling {path}: {redact_sensitive_text(exc)}") from exc
    if not response.ok:
        print_http_error(response)
        raise SystemExit(1)
    try:
        return response.json()
    except requests.JSONDecodeError:
        return {"raw": response.text}


def api_get_optional(path: str, params: dict[str, Any] | None = None) -> Any:
    query = {key: value for key, value in (params or {}).items() if value is not None}
    query.setdefault("api_token", api_token())
    query.setdefault("fmt", "json")
    url = f"{os.environ.get('EODHD_BASE_URL', BASE_URL)}{path if path.startswith('/') else '/' + path}"
    try:
        response = CLIENT.get(url, params=query, timeout=30)
    except requests.RequestException as exc:
        return {"error": {"path": path, "message": redact_sensitive_text(exc)}}
    if not response.ok:
        return {
            "error": {
                "path": path,
                "status_code": response.status_code,
                "reason": response.reason,
                "body_excerpt": redact_sensitive_text(response.text)[:1000],
            }
        }
    try:
        return response.json()
    except requests.JSONDecodeError:
        return {"raw": response.text}


def print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False))


def print_table(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> None:
    if not rows:
        console.print("(no rows)")
        return
    table = Table(show_header=True, header_style="bold")
    for _, label in columns:
        table.add_column(label, overflow="fold")
    for row in rows:
        table.add_row(*(str(row.get(key, "") if row.get(key) is not None else "") for key, _ in columns))
    console.print(table)


def emit(payload: Any, args: argparse.Namespace, columns: list[tuple[str, str]] | None = None) -> None:
    if args.format == "json" or columns is None or not isinstance(payload, list):
        print_json(payload)
    else:
        print_table(payload, columns)


def symbols(values: list[str]) -> list[str]:
    items: list[str] = []
    for value in values:
        items.extend(part.strip() for part in value.split(",") if part.strip())
    if not items:
        raise SystemExit("At least one symbol is required")
    return items


def default_from(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def news_word_weight_from_date(from_date: str, to_date: str) -> str:
    """Keep the inclusive EODHD word-weight request window within 100 days."""
    requested_from = date.fromisoformat(from_date)
    requested_to = date.fromisoformat(to_date)
    return max(requested_from, requested_to - timedelta(days=99)).isoformat()


def normalize_eodhd_news_articles(payload: Any) -> list[dict[str, Any]]:
    articles = []
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, dict):
            continue
        origin = item.get("publisher") or item.get("source")
        articles.append({
            **item,
            "source": item.get("source") or "eodhd",
            "publisher": origin or "EODHD (origin unavailable)",
            "source_type": item.get("source_type") or "news_api",
            "trust_tier": item.get("trust_tier") or "open_aggregator",
            "symbol_provenance": item.get("symbol_provenance") or "provider_related",
            "provenance_verified": bool(origin),
        })
    return articles


def parse_query(items: list[str] | None) -> dict[str, str]:
    query: dict[str, str] = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"Invalid --query value {item!r}; use key=value")
        key, value = item.split("=", 1)
        query[key] = value
    return query


def command_raw_get(args: argparse.Namespace) -> None:
    print_json(api_get(args.path, parse_query(args.query)))


def command_search(args: argparse.Namespace) -> None:
    payload = api_get(
        f"/search/{args.query}",
        {
            "limit": args.limit,
            "type": args.security_type,
            "exchange": args.exchange,
            "bonds_only": 1 if args.bonds_only else None,
        },
    )
    emit(payload, args, [("Code", "code"), ("Exchange", "exchange"), ("Name", "name"), ("Type", "type"), ("Currency", "ccy")])


def command_exchanges(args: argparse.Namespace) -> None:
    payload = api_get("/exchanges-list")
    emit(payload, args, [("Code", "code"), ("Name", "name"), ("Country", "country"), ("Currency", "ccy")])


def command_symbols(args: argparse.Namespace) -> None:
    payload = api_get(
        f"/exchange-symbol-list/{args.exchange}",
        {"delisted": 1 if args.delisted else None, "type": args.security_type},
    )
    emit(payload, args, [("Code", "code"), ("Name", "name"), ("Type", "type"), ("Exchange", "exchange"), ("Currency", "currency")])


def command_quote(args: argparse.Namespace) -> None:
    ticker_list = symbols(args.tickers)
    if args.us_delayed:
        payload = api_get("/us-quote-delayed", {"s": ",".join(ticker_list), "fields": args.fields})
    else:
        payload = api_get(f"/real-time/{ticker_list[0]}", {"s": ",".join(ticker_list[1:]) if len(ticker_list) > 1 else None, "ex": args.exchange})
    rows = payload if isinstance(payload, list) else [payload]
    emit(rows, args, [("code", "code"), ("close", "close"), ("change_p", "change%"), ("volume", "volume"), ("timestamp", "timestamp")])


def command_eod(args: argparse.Namespace) -> None:
    payload = api_get(
        f"/eod/{args.ticker}",
        {"from": args.from_date, "to": args.to_date, "period": args.period, "filter": args.filter},
    )
    emit(payload, args, [("date", "date"), ("open", "open"), ("high", "high"), ("low", "low"), ("close", "close"), ("adjusted_close", "adj_close"), ("volume", "volume")])


def command_intraday(args: argparse.Namespace) -> None:
    payload = api_get(
        f"/intraday/{args.ticker}",
        {"interval": args.interval, "from": args.from_ts, "to": args.to_ts},
    )
    emit(payload, args, [("datetime", "datetime"), ("open", "open"), ("high", "high"), ("low", "low"), ("close", "close"), ("volume", "volume")])


def command_fundamentals(args: argparse.Namespace) -> None:
    path = f"/v1.1/fundamentals/{args.ticker}" if args.v11 else f"/fundamentals/{args.ticker}"
    print_json(
        api_get(
            path,
            {
                "filter": args.filter,
                "historical": 1 if args.historical else None,
                "from": args.from_date,
                "to": args.to_date,
                "version": args.version,
                "no_cache": 1 if args.no_cache else None,
            },
        )
    )


def command_corporate_actions(args: argparse.Namespace) -> None:
    payload = {
        "dividends": api_get(f"/div/{args.ticker}", {"from": args.from_date, "to": args.to_date}),
        "splits": api_get(f"/splits/{args.ticker}", {"from": args.from_date, "to": args.to_date}),
        "market_cap": api_get(f"/historical-market-cap/{args.ticker}", {"from": args.from_date, "to": args.to_date, "reverse": "true"}),
        "insider_transactions": api_get("/insider-transactions", {"code": args.ticker, "from": args.from_date, "to": args.to_date, "limit": args.limit}),
    }
    print_json(payload)


def command_news(args: argparse.Namespace) -> None:
    payload = api_get("/news", {"s": args.symbol, "t": args.tag, "from": args.from_date, "to": args.to_date, "limit": args.limit, "offset": args.offset})
    emit(payload, args, [("date", "date"), ("title", "title"), ("link", "link")])


def command_sentiment(args: argparse.Namespace) -> None:
    print_json(api_get("/sentiments", {"s": ",".join(symbols(args.tickers)), "from": args.from_date, "to": args.to_date}))


def command_news_weights(args: argparse.Namespace) -> None:
    print_json(
        api_get(
            "/news-word-weights",
            {
                "s": args.ticker,
                "filter[date_from]": args.from_date,
                "filter[date_to]": args.to_date,
                "page[limit]": args.limit,
            },
        )
    )


def command_news_analysis(args: argparse.Namespace) -> None:
    from stocksnet.news import analyze_news

    from_date = args.from_date or default_from(args.days)
    to_date = args.to_date or date.today().isoformat()
    word_weight_from = news_word_weight_from_date(from_date, to_date)
    articles = normalize_eodhd_news_articles(
        api_get("/news", {"s": args.ticker, "from": from_date, "to": to_date, "limit": args.news_limit})
    )
    sentiment = api_get("/sentiments", {"s": args.ticker, "from": from_date, "to": to_date})
    word_weights = api_get_optional(
        "/news-word-weights",
        {
            "s": args.ticker,
            "filter[date_from]": word_weight_from,
            "filter[date_to]": to_date,
            "page[limit]": args.news_word_limit,
        },
    )
    print_json(analyze_news(args.ticker, articles, sentiment, word_weights, to_date).to_dict())


def command_calendar(args: argparse.Namespace) -> None:
    if args.kind == "trends":
        payload = api_get("/calendar/trends", {"symbols": ",".join(symbols(args.symbols or []))})
    else:
        payload = api_get(f"/calendar/{args.kind}", {"from": args.from_date, "to": args.to_date, "symbols": ",".join(args.symbols or []) or None, "limit": args.limit, "offset": args.offset})
    print_json(payload)


def command_macro(args: argparse.Namespace) -> None:
    if args.indicators:
        payload = {indicator: api_get(f"/macro-indicator/{args.country}", {"indicator": indicator}) for indicator in symbols(args.indicators)}
    else:
        payload = api_get(f"/macro-indicator/{args.country}", {"indicator": args.indicator})
    print_json(payload)


def command_economic_events(args: argparse.Namespace) -> None:
    payload = api_get(
        "/economic-events",
        {"from": args.from_date, "to": args.to_date, "country": args.country, "comparison": args.comparison, "limit": args.limit, "offset": args.offset},
    )
    emit(payload, args, [("date", "date"), ("country", "country"), ("event", "event"), ("actual", "actual"), ("estimate", "estimate"), ("previous", "previous")])


def command_treasury(args: argparse.Namespace) -> None:
    path = {
        "yield": "/ust/yield-rates",
        "bill": "/ust/bill-rates",
        "long": "/ust/long-term-rates",
        "real": "/ust/real-yield-rates",
    }[args.kind]
    payload = api_get(path, {"from": args.from_date, "to": args.to_date, "filter[year]": args.year, "page[limit]": args.limit, "page[offset]": args.offset})
    print_json(payload)


def command_commodity(args: argparse.Namespace) -> None:
    payload = api_get(f"/commodities/historical/{args.code}", {"interval": args.interval, "from": args.from_date, "to": args.to_date})
    emit(payload, args, [("date", "date"), ("open", "open"), ("high", "high"), ("low", "low"), ("close", "close"), ("volume", "volume")])


def command_technical(args: argparse.Namespace) -> None:
    payload = api_get(
        f"/technical/{args.ticker}",
        {
            "function": args.function,
            "period": args.period,
            "from": args.from_date,
            "to": args.to_date,
            "order": args.order,
            "splitadjusted_only": 1 if args.splitadjusted_only else None,
            "filter": args.filter,
        },
    )
    print_json(payload)


def command_screener(args: argparse.Namespace) -> None:
    payload = api_get("/screener", {"filters": args.filters, "signals": args.signals, "sort": args.sort, "limit": args.limit, "offset": args.offset})
    print_json(payload)


def command_equity_dossier(args: argparse.Namespace) -> None:
    from stocksnet.news import analyze_news

    from_date = args.from_date or default_from(args.days)
    to_date = args.to_date or date.today().isoformat()
    word_weight_from = news_word_weight_from_date(from_date, to_date)
    ticker = args.ticker
    collection_started_at = datetime.now(UTC).isoformat()
    news_articles = normalize_eodhd_news_articles(
        api_get("/news", {"s": ticker, "from": from_date, "to": to_date, "limit": args.news_limit})
    )
    news_sentiment = api_get("/sentiments", {"s": ticker, "from": from_date, "to": to_date})
    news_word_weights = api_get_optional(
        "/news-word-weights",
        {
            "s": ticker,
            "filter[date_from]": word_weight_from,
            "filter[date_to]": to_date,
            "page[limit]": args.news_word_limit,
        },
    )
    fundamentals = api_get(f"/v1.1/fundamentals/{ticker}" if args.v11 else f"/fundamentals/{ticker}")
    general = fundamentals.get("General") if isinstance(fundamentals, dict) and isinstance(fundamentals.get("General"), dict) else {}
    aliases = [general.get("Name")] if general.get("Name") else []
    news_analysis = analyze_news(
        ticker,
        news_articles,
        news_sentiment,
        news_word_weights,
        to_date,
        entity_aliases=aliases,
    ).to_dict()
    quote = api_get(f"/real-time/{ticker}")
    quote_retrieved_at = datetime.now(UTC).isoformat()
    eod = api_get(f"/eod/{ticker}", {"from": from_date, "to": to_date, "period": args.period})
    payload: dict[str, Any] = {
        "metadata": {
            "ticker": ticker,
            "from": from_date,
            "to": to_date,
            "source": "EODHD",
            "collection_started_at": collection_started_at,
            "retrieved_at": None,
            "point_in_time_certified": False,
            "historical_replay_supported": False,
            "notes": [
                "Read-only research bundle for investment advisory workflows.",
                "Do not treat this data pull as investment advice by itself.",
                "Check API entitlement and field freshness before relying on a dataset.",
            ],
        },
        "price": {
            "quote": quote,
            "quote_metadata": {
                "retrieved_at": quote_retrieved_at,
                "entitlement_verified": False,
                "delay_status": "unknown",
                "provider_observation_time_required_for_action": True,
            },
            "eod": eod,
        },
        "fundamentals": fundamentals,
        "corporate_actions": {
            "dividends": api_get(f"/div/{ticker}", {"from": from_date, "to": to_date}),
            "splits": api_get(f"/splits/{ticker}", {"from": from_date, "to": to_date}),
            "market_cap": api_get(f"/historical-market-cap/{ticker}", {"from": from_date, "to": to_date, "reverse": "true"}),
            "insider_transactions": api_get("/insider-transactions", {"code": ticker, "from": from_date, "to": to_date, "limit": args.insider_limit}),
        },
        "events": {
            "earnings": api_get("/calendar/earnings", {"from": from_date, "to": to_date, "symbols": ticker}),
            "trends": api_get("/calendar/trends", {"symbols": ticker}),
        },
        "news": {
            "articles": news_articles,
            "sentiment": news_sentiment,
            "word_weights": news_word_weights,
            "word_weights_window": {"from": word_weight_from, "to": to_date, "max_inclusive_days": 100},
            "analysis": news_analysis,
        },
        "technical": {
            function_name: api_get(f"/technical/{ticker}", {"function": function_name, "period": args.technical_period, "from": from_date, "to": to_date, "order": "d"})
            for function_name in symbols(args.technical_functions)
        },
    }
    if not args.skip_macro:
        payload["macro"] = {
            "country": args.country,
            "indicators": {indicator: api_get(f"/macro-indicator/{args.country}", {"indicator": indicator}) for indicator in symbols(args.macro_indicators)},
            "economic_events": api_get("/economic-events", {"from": from_date, "to": to_date, "country": args.event_country, "limit": args.event_limit}),
            "us_treasury_yield_curve": api_get("/ust/yield-rates", {"from": from_date, "to": to_date, "page[limit]": args.treasury_limit}),
        }
    commodity_codes = symbols(args.commodities) if args.commodities is not None else ([] if args.skip_macro else ["WTI", "BRENT"])
    if commodity_codes:
        payload["commodities"] = {
            code: api_get(f"/commodities/historical/{code}", {"from": from_date, "to": to_date, "interval": args.commodity_interval})
            for code in commodity_codes
        }
    payload["metadata"]["retrieved_at"] = datetime.now(UTC).isoformat()
    print_json(payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only EODHD API CLI for investment research")
    parser.add_argument("--format", choices=("pretty", "json"), default="json", help="Output format. Agents should use json.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    raw = subparsers.add_parser("raw-get", help="Call any EODHD GET endpoint")
    raw.add_argument("path")
    raw.add_argument("--query", action="append", help="Query item as key=value; repeatable")
    raw.set_defaults(func=command_raw_get)

    search = subparsers.add_parser("search", help="Search symbols, companies, or identifiers")
    search.add_argument("query")
    search.add_argument("--limit", type=int)
    search.add_argument("--security-type", choices=("Common Stock", "ETF", "FUND", "Bond", "Mutual Fund", "Index"))
    search.add_argument("--exchange")
    search.add_argument("--bonds-only", action="store_true")
    search.set_defaults(func=command_search)

    exchanges = subparsers.add_parser("exchanges", help="List supported exchanges")
    exchanges.set_defaults(func=command_exchanges)

    symbol_list = subparsers.add_parser("symbols", help="List symbols for an exchange")
    symbol_list.add_argument("exchange")
    symbol_list.add_argument("--delisted", action="store_true")
    symbol_list.add_argument("--security-type")
    symbol_list.set_defaults(func=command_symbols)

    quote = subparsers.add_parser("quote", help="Get live/delayed quotes")
    quote.add_argument("tickers", nargs="+")
    quote.add_argument("--exchange")
    quote.add_argument("--us-delayed", action="store_true", help="Use /us-quote-delayed for US symbols")
    quote.add_argument("--fields")
    quote.set_defaults(func=command_quote)

    eod = subparsers.add_parser("eod", help="Get historical EOD OHLCV")
    eod.add_argument("ticker")
    eod.add_argument("--from", dest="from_date")
    eod.add_argument("--to", dest="to_date")
    eod.add_argument("--period", choices=("d", "w", "m"), default="d")
    eod.add_argument("--filter", choices=("last_date", "last_open", "last_high", "last_low", "last_close", "last_volume"))
    eod.set_defaults(func=command_eod)

    intraday = subparsers.add_parser("intraday", help="Get intraday OHLCV")
    intraday.add_argument("ticker")
    intraday.add_argument("--interval", choices=("1m", "5m", "15m", "30m", "1h"), required=True)
    intraday.add_argument("--from-ts", type=int)
    intraday.add_argument("--to-ts", type=int)
    intraday.set_defaults(func=command_intraday)

    fundamentals = subparsers.add_parser("fundamentals", help="Get company fundamentals")
    fundamentals.add_argument("ticker")
    fundamentals.add_argument("--filter")
    fundamentals.add_argument("--historical", action="store_true")
    fundamentals.add_argument("--from", dest="from_date")
    fundamentals.add_argument("--to", dest="to_date")
    fundamentals.add_argument("--version", type=int)
    fundamentals.add_argument("--no-cache", action="store_true")
    fundamentals.add_argument("--v11", action="store_true", help="Use /v1.1/fundamentals")
    fundamentals.set_defaults(func=command_fundamentals)

    actions = subparsers.add_parser("corporate-actions", help="Get dividends, splits, market cap, and insider transactions")
    actions.add_argument("ticker")
    actions.add_argument("--from", dest="from_date")
    actions.add_argument("--to", dest="to_date")
    actions.add_argument("--limit", type=int, default=100)
    actions.set_defaults(func=command_corporate_actions)

    news = subparsers.add_parser("news", help="Get financial news")
    news.add_argument("--symbol")
    news.add_argument("--tag")
    news.add_argument("--from", dest="from_date")
    news.add_argument("--to", dest="to_date")
    news.add_argument("--limit", type=int, default=50)
    news.add_argument("--offset", type=int, default=0)
    news.set_defaults(func=command_news)

    sentiment = subparsers.add_parser("sentiment", help="Get news sentiment")
    sentiment.add_argument("tickers", nargs="+")
    sentiment.add_argument("--from", dest="from_date")
    sentiment.add_argument("--to", dest="to_date")
    sentiment.set_defaults(func=command_sentiment)

    news_weights = subparsers.add_parser("news-weights", help="Get top weighted news words for a ticker")
    news_weights.add_argument("ticker")
    news_weights.add_argument("--from", dest="from_date")
    news_weights.add_argument("--to", dest="to_date")
    news_weights.add_argument("--limit", type=int, default=20)
    news_weights.set_defaults(func=command_news_weights)

    news_analysis = subparsers.add_parser("news-analysis", help="Fetch and normalize news, sentiment, and word weights")
    news_analysis.add_argument("ticker")
    news_analysis.add_argument("--from", dest="from_date")
    news_analysis.add_argument("--to", dest="to_date")
    news_analysis.add_argument("--days", type=int, default=90)
    news_analysis.add_argument("--news-limit", type=int, default=50)
    news_analysis.add_argument("--news-word-limit", type=int, default=20)
    news_analysis.set_defaults(func=command_news_analysis)

    calendar = subparsers.add_parser("calendar", help="Get earnings, dividends, IPOs, splits, or trends calendar")
    calendar.add_argument("kind", choices=("earnings", "dividends", "ipos", "splits", "trends"))
    calendar.add_argument("--symbols", nargs="*")
    calendar.add_argument("--from", dest="from_date")
    calendar.add_argument("--to", dest="to_date")
    calendar.add_argument("--limit", type=int)
    calendar.add_argument("--offset", type=int)
    calendar.set_defaults(func=command_calendar)

    macro = subparsers.add_parser("macro", help="Get macro indicators by ISO alpha-3 country")
    macro.add_argument("country", help="ISO alpha-3 country, e.g. USA, KOR")
    macro.add_argument("--indicator", default="gdp_current_usd")
    macro.add_argument("--indicators", nargs="*", help="Comma or space separated indicators")
    macro.set_defaults(func=command_macro)

    events = subparsers.add_parser("economic-events", help="Get economic calendar events")
    events.add_argument("--from", dest="from_date")
    events.add_argument("--to", dest="to_date")
    events.add_argument("--country")
    events.add_argument("--comparison", choices=("mom", "qoq", "yoy"))
    events.add_argument("--limit", type=int, default=50)
    events.add_argument("--offset", type=int, default=0)
    events.set_defaults(func=command_economic_events)

    treasury = subparsers.add_parser("treasury", help="Get US Treasury rate datasets")
    treasury.add_argument("kind", choices=("yield", "bill", "long", "real"))
    treasury.add_argument("--from", dest="from_date")
    treasury.add_argument("--to", dest="to_date")
    treasury.add_argument("--year", type=int)
    treasury.add_argument("--limit", type=int)
    treasury.add_argument("--offset", type=int)
    treasury.set_defaults(func=command_treasury)

    commodity = subparsers.add_parser("commodity", help="Get historical commodity prices")
    commodity.add_argument("code")
    commodity.add_argument("--interval", choices=("daily", "weekly", "monthly"), default="daily")
    commodity.add_argument("--from", dest="from_date")
    commodity.add_argument("--to", dest="to_date")
    commodity.set_defaults(func=command_commodity)

    technical = subparsers.add_parser("technical", help="Get technical indicator series")
    technical.add_argument("ticker")
    technical.add_argument("--function", required=True, choices=("sma", "ema", "wma", "volatility", "stochastic", "rsi", "stddev", "stochrsi", "slope", "dmi", "adx", "macd", "atr", "cci", "sar", "beta", "bbands", "splitadjusted", "avgvol", "avgvolccy"))
    technical.add_argument("--period", type=int, default=50)
    technical.add_argument("--from", dest="from_date")
    technical.add_argument("--to", dest="to_date")
    technical.add_argument("--order", choices=("a", "d"), default="a")
    technical.add_argument("--splitadjusted-only", action="store_true")
    technical.add_argument("--filter")
    technical.set_defaults(func=command_technical)

    screener = subparsers.add_parser("screener", help="Run stock screener")
    screener.add_argument("--filters", help='JSON-like screener filter string, e.g. [["market_capitalization",">",10000000000]]')
    screener.add_argument("--signals")
    screener.add_argument("--sort")
    screener.add_argument("--limit", type=int, default=50)
    screener.add_argument("--offset", type=int, default=0)
    screener.set_defaults(func=command_screener)

    dossier = subparsers.add_parser("equity-dossier", help="Build a multi-source equity research bundle")
    dossier.add_argument("ticker")
    dossier.add_argument("--from", dest="from_date")
    dossier.add_argument("--to", dest="to_date")
    dossier.add_argument("--days", type=int, default=365)
    dossier.add_argument("--period", choices=("d", "w", "m"), default="d")
    dossier.add_argument("--v11", action="store_true")
    dossier.add_argument("--news-limit", type=int, default=20)
    dossier.add_argument("--news-word-limit", type=int, default=20)
    dossier.add_argument("--insider-limit", type=int, default=100)
    dossier.add_argument("--technical-functions", nargs="*", default=["rsi", "macd", "sma", "ema", "volatility"])
    dossier.add_argument("--technical-period", type=int, default=50)
    dossier.add_argument("--skip-macro", action="store_true")
    dossier.add_argument("--country", default="USA")
    dossier.add_argument("--event-country", default="US")
    dossier.add_argument("--macro-indicators", nargs="*", default=["gdp_growth_annual", "inflation_consumer_prices_annual", "unemployment_total_percent", "real_interest_rate"])
    dossier.add_argument("--event-limit", type=int, default=100)
    dossier.add_argument("--treasury-limit", type=int, default=260)
    dossier.add_argument("--commodities", nargs="*", help="Commodity codes to include; defaults to WTI and BRENT unless --skip-macro is used")
    dossier.add_argument("--commodity-interval", choices=("daily", "weekly", "monthly"), default="daily")
    dossier.set_defaults(func=command_equity_dossier)

    return parser


def main() -> None:
    load_env()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
