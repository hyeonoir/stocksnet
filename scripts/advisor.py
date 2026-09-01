#!/usr/bin/env python3
"""Read-only structured advisory CLI."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _load_json(path: str | None) -> dict[str, Any] | None:
    if not path:
        return None
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise SystemExit(f"JSON input must contain an object at the root: {path}")
    return payload


def _fetch_eodhd_dossier(args: argparse.Namespace) -> dict[str, Any]:
    import eodhd
    from stocksnet.news import analyze_news

    eodhd.load_env()
    from_date = args.from_date or (date.today() - timedelta(days=args.days)).isoformat()
    to_date = args.to_date or date.today().isoformat()
    word_weight_from = eodhd.news_word_weight_from_date(from_date, to_date)
    ticker = args.ticker
    news_articles = eodhd.normalize_eodhd_news_articles(
        eodhd.api_get("/news", {"s": ticker, "from": from_date, "to": to_date, "limit": args.news_limit})
    )
    news_sentiment = eodhd.api_get("/sentiments", {"s": ticker, "from": from_date, "to": to_date})
    news_word_weights = eodhd.api_get_optional(
        "/news-word-weights",
        {
            "s": ticker,
            "filter[date_from]": word_weight_from,
            "filter[date_to]": to_date,
            "page[limit]": args.news_word_limit,
        },
    )
    fundamentals = eodhd.api_get(f"/fundamentals/{ticker}")
    general = fundamentals.get("General") if isinstance(fundamentals, dict) and isinstance(fundamentals.get("General"), dict) else {}
    aliases = [general.get("Name")] if general.get("Name") else []
    payload: dict[str, Any] = {
        "metadata": {
            "ticker": ticker,
            "from": from_date,
            "to": to_date,
            "source": "EODHD",
            "retrieved_at": datetime.now(UTC).isoformat(),
            "point_in_time_certified": False,
            "historical_replay_supported": False,
        },
        "price": {
            "quote": eodhd.api_get(f"/real-time/{ticker}"),
            "eod": eodhd.api_get(f"/eod/{ticker}", {"from": from_date, "to": to_date, "period": "d"}),
        },
        "fundamentals": fundamentals,
        "events": {
            "earnings": eodhd.api_get("/calendar/earnings", {"from": from_date, "to": to_date, "symbols": ticker}),
            "trends": eodhd.api_get("/calendar/trends", {"symbols": ticker}),
        },
        "news": {
            "articles": news_articles,
            "sentiment": news_sentiment,
            "word_weights": news_word_weights,
            "word_weights_window": {"from": word_weight_from, "to": to_date, "max_inclusive_days": 100},
            "analysis": analyze_news(
                ticker,
                news_articles,
                news_sentiment,
                news_word_weights,
                to_date,
                entity_aliases=aliases,
            ).to_dict(),
        },
        "technical": {
            name: eodhd.api_get(f"/technical/{ticker}", {"function": name, "period": 50, "from": from_date, "to": to_date, "order": "d"})
            for name in ("rsi", "macd", "sma", "ema", "volatility")
        },
    }
    if not args.skip_macro:
        payload["macro"] = {
            "country": args.country,
            "indicators": {
                name: eodhd.api_get(f"/macro-indicator/{args.country}", {"indicator": name})
                for name in (
                    "gdp_growth_annual",
                    "inflation_consumer_prices_annual",
                    "unemployment_total_percent",
                    "real_interest_rate",
                )
            },
            "economic_events": eodhd.api_get("/economic-events", {"from": from_date, "to": to_date, "country": args.event_country, "limit": 50}),
            "us_treasury_yield_curve": eodhd.api_get("/ust/yield-rates", {"from": from_date, "to": to_date, "page[limit]": 120}),
        }
        payload["commodities"] = {
            code: eodhd.api_get(f"/commodities/historical/{code}", {"from": from_date, "to": to_date, "interval": "daily"})
            for code in ("WTI", "BRENT")
        }
    return payload


def _fetch_toss_portfolio(args: argparse.Namespace) -> dict[str, Any]:
    import toss_invest

    toss_invest.load_env()
    account = args.account or toss_invest.selected_account(args)
    holdings = toss_invest.api_get("/api/v1/holdings", account=account)
    symbols = [item["symbol"] for item in holdings.get("result", {}).get("items", []) if item.get("symbol")]
    payload: dict[str, Any] = {"accountSeq": account, "holdings": holdings.get("result")}
    if symbols:
        joined = ",".join(symbols)
        payload["prices"] = toss_invest.api_get("/api/v1/prices", {"symbols": joined}).get("result")
        payload["stocks"] = toss_invest.api_get("/api/v1/stocks", {"symbols": joined}).get("result")
    return payload


def _fetch_fed_dossier(args: argparse.Namespace) -> dict[str, Any]:
    import fed

    fed.load_env()
    fed_args = argparse.Namespace(
        as_of=args.to_date,
        from_date=args.from_date,
        days=args.days,
        series=args.fed_series,
        year=args.fed_year,
        include_text=args.include_fomc_text,
        doc_limit=args.fomc_doc_limit,
        rss_limit=args.fed_rss_limit,
        realtime_start=args.fed_realtime_start,
        realtime_end=args.fed_realtime_end,
    )
    return fed.build_fed_dossier(fed_args)


def command_analyze(args: argparse.Namespace) -> None:
    from stocksnet.advisory import build_decision, render_markdown
    from stocksnet.news_sources import build_news_bundle, merge_news_bundle

    dossier = _load_json(args.dossier_json)
    portfolio = _load_json(args.portfolio_json)
    fed_dossier = _load_json(args.fed_json)
    if dossier is None:
        if not args.fetch_eodhd:
            raise SystemExit("Pass --dossier-json or --fetch-eodhd.")
        dossier = _fetch_eodhd_dossier(args)
    if portfolio is None and args.fetch_portfolio:
        portfolio = _fetch_toss_portfolio(args)
    if fed_dossier is None and args.fetch_fed:
        fed_dossier = _fetch_fed_dossier(args)
    for path in args.news_json or []:
        dossier = merge_news_bundle(dossier, json.loads(Path(path).read_text(encoding="utf-8")), args.ticker, args.to_date)
    if args.fetch_news_sources is not None:
        bundle = build_news_bundle(
            args.ticker,
            sources=args.fetch_news_sources or ["all"],
            from_date=args.from_date,
            to_date=args.to_date,
            days=args.news_source_days or args.days,
            limit=args.news_source_limit,
            telegram_registry_path=args.telegram_registry_json,
            manual_paths=args.manual_news_json,
            include_global=args.include_global_news_rss,
        )
        dossier = merge_news_bundle(dossier, bundle, args.ticker, args.to_date)
    elif args.manual_news_json:
        bundle = build_news_bundle(
            args.ticker,
            sources=["none"],
            from_date=args.from_date,
            to_date=args.to_date,
            days=args.news_source_days or args.days,
            limit=args.news_source_limit,
            telegram_registry_path=args.telegram_registry_json,
            manual_paths=args.manual_news_json,
            include_global=args.include_global_news_rss,
        )
        dossier = merge_news_bundle(dossier, bundle, args.ticker, args.to_date)

    decision = build_decision(args.ticker, dossier, portfolio, fed_dossier)
    if args.format == "markdown":
        print(render_markdown(decision))
    else:
        print(json.dumps(decision.to_dict(), ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only structured investment advisory CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze = subparsers.add_parser("analyze", help="Build a structured advisory decision")
    analyze.add_argument("ticker", help="EODHD ticker such as AAPL.US or a Toss symbol root such as 005930")
    analyze.add_argument("--dossier-json", help="Path to an EODHD dossier JSON file")
    analyze.add_argument("--portfolio-json", help="Path to a Toss portfolio JSON file")
    analyze.add_argument("--fed-json", help="Path to a Fed/FRED dossier JSON file from scripts/fed.py")
    analyze.add_argument("--fetch-eodhd", action="store_true", help="Fetch the EODHD dossier live from .env credentials")
    analyze.add_argument("--fetch-portfolio", action="store_true", help="Fetch Toss portfolio live from .env credentials")
    analyze.add_argument("--fetch-fed", action="store_true", help="Fetch Fed/FRED dossier live from .env credentials")
    analyze.add_argument("--account", help="Toss accountSeq when --fetch-portfolio is used")
    analyze.add_argument("--from", dest="from_date")
    analyze.add_argument("--to", dest="to_date")
    analyze.add_argument("--days", type=int, default=365)
    analyze.add_argument("--news-limit", type=int, default=20)
    analyze.add_argument("--news-word-limit", type=int, default=20)
    analyze.add_argument("--news-json", action="append", help="Supplemental news bundle JSON from scripts/news_sources.py fetch")
    analyze.add_argument("--fetch-news-sources", nargs="*", help="Fetch supplemental sources: all, eodhd, yfinance, stocktwits, reddit, telegram, gdelt, sec, rss")
    analyze.add_argument("--manual-news-json", action="append", help="Manual article JSON/JSONL file to merge into news analysis")
    analyze.add_argument("--telegram-registry-json", help="Path to Telegram channel registry JSON")
    analyze.add_argument("--news-source-days", type=int, help="Lookback window for supplemental news sources")
    analyze.add_argument("--news-source-limit", type=int, default=20)
    analyze.add_argument(
        "--include-global-news-sources",
        "--include-global-news-rss",
        dest="include_global_news_rss",
        action="store_true",
        help="Include registry sources tagged GLOBAL_MACRO",
    )
    analyze.add_argument("--skip-macro", action="store_true")
    analyze.add_argument("--country", default="USA")
    analyze.add_argument("--event-country", default="US")
    analyze.add_argument("--fed-series", nargs="*", help="FRED series IDs for --fetch-fed")
    analyze.add_argument("--fed-year", type=int, help="Restrict FOMC document scan to a year")
    analyze.add_argument("--include-fomc-text", action="store_true", help="Include FOMC document text in --fetch-fed")
    analyze.add_argument("--fomc-doc-limit", type=int)
    analyze.add_argument("--fed-rss-limit", type=int, default=20)
    analyze.add_argument("--fed-realtime-start")
    analyze.add_argument("--fed-realtime-end")
    analyze.add_argument("--format", choices=("json", "markdown"), default="json")
    analyze.set_defaults(func=command_analyze)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
