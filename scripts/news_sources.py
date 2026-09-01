#!/usr/bin/env python3
"""Read-only multi-source news ingestion CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
ENV_PATH = ROOT_DIR / ".env"


def print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False))


def write_or_print(payload: Any, output: str | None) -> None:
    if not output:
        print_json(payload)
        return
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def command_list_sources(args: argparse.Namespace) -> None:
    from stocksnet.news_sources import (
        DEFAULT_SOURCES,
        load_registry,
        load_telegram_registry,
        telegram_channel_verified,
        telegram_channels_from_registry,
    )

    registry = load_registry(args.registry_json)
    telegram_registry = load_telegram_registry(args.telegram_registry_json)
    telegram_channels = telegram_channels_from_registry(telegram_registry)
    payload = {
        "adapters": [
            {"source": source, "enabled_by_default": True}
            for source in DEFAULT_SOURCES
        ],
        "credentials": {
            "EODHD_API_KEY": bool(os.environ.get("EODHD_API_KEY") or os.environ.get("EODHD_API_TOKEN")),
            "TELEGRAM_API_ID": bool(os.environ.get("TELEGRAM_API_ID")),
            "TELEGRAM_API_HASH": bool(os.environ.get("TELEGRAM_API_HASH")),
            "TELEGRAM_SESSION": bool(os.environ.get("TELEGRAM_SESSION")),
            "yfinance_installed": _module_available("yfinance"),
            "telethon_installed": _module_available("telethon"),
        },
        "rss_sources": registry.get("rss_sources", []),
        "reddit_sources": registry.get("reddit_sources", registry.get("subreddits", [])),
        "telegram_registry_status": {
            "configured_count": len(telegram_channels),
            "active_verified_count": sum(telegram_channel_verified(channel) for channel in telegram_channels),
            "policy": "enabled + verified_owner + non-future review within 365 days + independence_group required",
        },
        "telegram_channels": telegram_channels,
        "global_news_queries": registry.get("global_news_queries", []),
    }
    print_json(payload)


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def command_fetch(args: argparse.Namespace) -> None:
    from stocksnet.news_sources import build_news_bundle

    payload = build_news_bundle(
        args.ticker,
        sources=args.sources,
        from_date=args.from_date,
        to_date=args.to_date,
        days=args.days,
        limit=args.limit,
        registry_path=args.registry_json,
        telegram_registry_path=args.telegram_registry_json,
        manual_paths=args.manual_json,
        include_global=args.include_global_rss,
    )
    write_or_print(payload, args.output)


def command_discover(args: argparse.Namespace) -> None:
    from stocksnet.news_sources import build_discovery_bundle

    payload = build_discovery_bundle(
        request=args.request,
        themes=args.theme,
        sources=args.sources,
        from_date=args.from_date,
        to_date=args.to_date,
        days=args.days,
        limit=args.limit,
        top=args.top,
        registry_path=args.registry_json,
        telegram_registry_path=args.telegram_registry_json,
        include_global=args.include_global_sources,
        half_life_days=args.half_life_days,
        min_sources=args.min_sources,
        min_score=args.min_score,
        min_trusted_sources=args.min_trusted_sources,
        asset_scope=args.asset_scope,
        validate_instruments=args.validate_instruments,
        instrument_validation_limit=args.instrument_validation_limit,
    )
    write_or_print(payload, args.output)


def command_telegram_auth(args: argparse.Namespace) -> None:
    from stocksnet.news_sources import authorize_telegram_session

    print_json(authorize_telegram_session(
        phone=args.phone,
        reset_session=args.reset_session,
    ))


def command_manual_template(args: argparse.Namespace) -> None:
    from stocksnet.news_sources import manual_template

    print_json(manual_template(args.ticker))


def command_manual_article(args: argparse.Namespace) -> None:
    from stocksnet.news_sources import normalize_manual_article

    content = args.content
    if args.content_file:
        content = Path(args.content_file).read_text(encoding="utf-8")
    payload = {
        "title": args.title,
        "content": content,
        "source": args.source,
        "publisher": args.publisher or args.source,
        "url": args.url,
        "date": args.date,
        "symbols": args.symbols or [args.ticker],
        "tags": args.tags or ["manual"],
        "sentiment": args.sentiment,
        "claimed_trust_tier": args.trust_tier,
    }
    normalized = normalize_manual_article(payload, args.ticker)
    if args.output_jsonl:
        path = Path(args.output_jsonl)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(normalized, ensure_ascii=False, sort_keys=False) + "\n")
    print_json(normalized)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only multi-source news ingestion CLI")
    parser.add_argument("--registry-json", help="Path to news source registry JSON")
    parser.add_argument("--telegram-registry-json", help="Path to Telegram channel registry JSON")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_sources = subparsers.add_parser("list-sources", help="List configured news adapters and registry sources")
    list_sources.set_defaults(func=command_list_sources)

    fetch = subparsers.add_parser("fetch", help="Fetch and normalize a multi-source news bundle")
    fetch.add_argument("ticker")
    fetch.add_argument(
        "--sources",
        nargs="*",
        help="Sources or comma-separated sources. Use all, eodhd, yfinance, stocktwits, reddit, telegram, gdelt, sec, rss",
    )
    fetch.add_argument("--from", dest="from_date")
    fetch.add_argument("--to", dest="to_date")
    fetch.add_argument("--days", type=int, default=14)
    fetch.add_argument("--limit", type=int, default=20)
    fetch.add_argument("--manual-json", action="append", help="Manual article JSON/JSONL file; repeatable")
    fetch.add_argument(
        "--include-global-sources",
        "--include-global-rss",
        dest="include_global_rss",
        action="store_true",
        help="Also include registry sources tagged GLOBAL_MACRO",
    )
    fetch.add_argument("--output", help="Write bundle JSON to this path")
    fetch.set_defaults(func=command_fetch)

    discover = subparsers.add_parser("discover", help="Discover candidate tickers from source-driven news flow")
    discover.add_argument(
        "--sources",
        nargs="*",
        help="Discovery sources or comma-separated sources. Use all, eodhd, yfinance, stocktwits, reddit, telegram, gdelt, rss",
    )
    discover.add_argument("--from", dest="from_date")
    discover.add_argument("--to", dest="to_date")
    discover.add_argument("--request", help="Original natural-language discovery request; used to infer requested themes")
    discover.add_argument("--theme", action="append", help="Required theme filter; repeatable or comma-separated, e.g. ai,semiconductor")
    discover.add_argument("--days", type=int, default=3)
    discover.add_argument("--limit", type=int, default=20, help="Per-source item limit")
    discover.add_argument("--top", type=int, default=30, help="Maximum candidates to return")
    discover.add_argument("--half-life-days", type=float, default=2.0, help="Time-decay half-life for source mentions")
    discover.add_argument("--min-sources", type=int, default=2, help="Minimum unique sources per candidate")
    discover.add_argument("--min-trusted-sources", type=int, default=1, help="Minimum unique trusted sources per candidate")
    discover.add_argument("--min-score", type=float, default=0.0, help="Minimum candidate score")
    discover.add_argument(
        "--asset-scope",
        choices=["equity", "equity_or_etf", "all"],
        default="equity",
        help="Instrument scope after quote metadata validation",
    )
    discover.add_argument(
        "--validate-instruments",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Validate top candidates with quote metadata before returning results",
    )
    discover.add_argument("--instrument-validation-limit", type=int, help="Maximum ranked candidates to instrument-validate; defaults to --top")
    discover.add_argument(
        "--include-global-sources",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Include sources tagged GLOBAL_MACRO where applicable",
    )
    discover.add_argument("--output", help="Write discovery JSON to this path")
    discover.set_defaults(func=command_discover)

    template = subparsers.add_parser("manual-template", help="Print a manual article JSON template")
    template.add_argument("ticker")
    template.set_defaults(func=command_manual_template)

    manual = subparsers.add_parser("manual-article", help="Create one normalized manual article entry")
    manual.add_argument("ticker")
    manual.add_argument("--title", required=True)
    manual.add_argument("--content")
    manual.add_argument("--content-file")
    manual.add_argument("--source", default="manual")
    manual.add_argument("--publisher")
    manual.add_argument("--url", default="")
    manual.add_argument("--date")
    manual.add_argument("--symbols", nargs="*")
    manual.add_argument("--tags", nargs="*")
    manual.add_argument("--sentiment", type=float)
    manual.add_argument(
        "--trust-tier",
        default="user_supplied",
        help="Claimed label retained for audit only; manual input always remains user_supplied and monitor-only",
    )
    manual.add_argument("--output-jsonl", help="Append normalized article JSON to this JSONL file")
    manual.set_defaults(func=command_manual_article)

    telegram_auth = subparsers.add_parser("telegram-auth", help="Authorize or refresh the local Telethon session")
    telegram_auth.add_argument("--phone", help="Phone number for user-session auth, e.g. +8210...")
    telegram_auth.add_argument("--reset-session", action="store_true", help="Remove the existing Telethon session before auth")
    telegram_auth.set_defaults(func=command_telegram_auth)

    return parser


def main() -> None:
    load_dotenv(ENV_PATH, override=False)
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
