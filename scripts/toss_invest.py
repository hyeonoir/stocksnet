#!/usr/bin/env python3
"""Read-only Toss Securities Open API CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv
from filelock import FileLock
from rich.console import Console
from rich.table import Table


BASE_URL = "https://openapi.tossinvest.com"
ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
CACHE_PATH = ROOT_DIR / ".cache" / "toss_invest_token.json"
TOKEN_LOCK_PATH = ROOT_DIR / ".cache" / "toss_invest_token.lock"
console = Console()


def load_env() -> None:
    load_dotenv(ENV_PATH, override=False)


def read_cached_token() -> str | None:
    if not CACHE_PATH.exists():
        return None
    try:
        cached = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if cached.get("access_token") and cached.get("expires_at", 0) > time.time() + 60:
        return str(cached["access_token"])
    return None


def print_http_error(response: requests.Response) -> None:
    try:
        payload = response.json()
    except (requests.JSONDecodeError, ValueError):
        payload = {}
    print(f"HTTP {response.status_code} {response.reason}", file=sys.stderr)
    for header in ("X-Request-Id", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After"):
        if response.headers.get(header):
            print(f"{header}: {response.headers[header]}", file=sys.stderr)
    error = payload.get("error") if isinstance(payload, dict) and isinstance(payload.get("error"), dict) else {}
    if error.get("code"):
        print(f"API error code: {error['code']}", file=sys.stderr)


def issue_token(no_cache: bool = False) -> str:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(TOKEN_LOCK_PATH, timeout=30):
        if not no_cache:
            cached = read_cached_token()
            if cached:
                return cached

        client_id = os.environ.get("TOSS_API_KEY")
        client_secret = os.environ.get("TOSS_SECRET_TOKEN")
        if not client_id or not client_secret:
            raise SystemExit("Missing TOSS_API_KEY or TOSS_SECRET_TOKEN in .env")

        try:
            response = requests.post(
                f"{os.environ.get('TOSS_BASE_URL', BASE_URL)}/oauth2/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=20,
            )
        except requests.RequestException as exc:
            raise SystemExit(f"Network error while issuing token: {exc}") from exc
        if not response.ok:
            print_http_error(response)
            raise SystemExit(1)
        payload = response.json()

        token = payload.get("access_token")
        if not token:
            raise SystemExit("Token response did not include access_token; response payload suppressed")

        cache_payload = json.dumps(
            {
                "access_token": token,
                "token_type": payload.get("token_type", "Bearer"),
                "expires_at": time.time() + int(payload.get("expires_in", 0)),
            },
            ensure_ascii=False,
            indent=2,
        )
        temporary_path = CACHE_PATH.with_suffix(".tmp")
        descriptor = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(cache_payload)
            temporary_path.replace(CACHE_PATH)
            CACHE_PATH.chmod(0o600)
        finally:
            temporary_path.unlink(missing_ok=True)
        return str(token)


def clear_cached_token() -> None:
    with FileLock(TOKEN_LOCK_PATH, timeout=30):
        CACHE_PATH.unlink(missing_ok=True)


def is_invalid_token_response(response: requests.Response) -> bool:
    if response.status_code != 401:
        return False
    try:
        return response.json().get("error", {}).get("code") == "invalid-token"
    except requests.JSONDecodeError:
        return False


def api_get(path: str, query: dict[str, object | None] | None = None, account: str | None = None) -> dict:
    clean_query = {k: v for k, v in (query or {}).items() if v is not None}
    for attempt in range(2):
        token = issue_token(no_cache=attempt > 0)
        headers = {"Authorization": f"Bearer {token}"}
        if account is not None:
            headers["X-Tossinvest-Account"] = str(account)

        try:
            response = requests.get(
                f"{os.environ.get('TOSS_BASE_URL', BASE_URL)}{path}",
                params=clean_query,
                headers=headers,
                timeout=20,
            )
        except requests.RequestException as exc:
            raise SystemExit(f"Network error while calling {path}: {exc}") from exc

        if response.ok:
            return response.json()
        if attempt == 0 and is_invalid_token_response(response):
            clear_cached_token()
            continue
        print_http_error(response)
        raise SystemExit(1)

    raise SystemExit(f"Failed to call {path}")


def symbols_arg(values: list[str]) -> str:
    symbols: list[str] = []
    for value in values:
        symbols.extend(part.strip() for part in value.split(",") if part.strip())
    if not symbols:
        raise SystemExit("At least one symbol is required")
    return ",".join(symbols)


def selected_account(args: argparse.Namespace) -> str:
    if args.account:
        return str(args.account)
    if os.environ.get("TOSS_ACCOUNT_SEQ"):
        return str(os.environ["TOSS_ACCOUNT_SEQ"])
    accounts = api_get("/api/v1/accounts").get("result", [])
    if len(accounts) == 1:
        return str(accounts[0]["accountSeq"])
    if not accounts:
        raise SystemExit("No Toss Securities account was returned by /api/v1/accounts")
    raise SystemExit(
        f"Multiple accounts found ({len(accounts)}). Pass --account or set TOSS_ACCOUNT_SEQ; identifiers suppressed."
    )


def print_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def print_table(rows: list[dict], columns: list[tuple[str, str]]) -> None:
    if not rows:
        console.print("(no rows)")
        return
    table = Table(show_header=True, header_style="bold")
    for _, label in columns:
        table.add_column(label, overflow="fold")
    for row in rows:
        table.add_row(*(str(row.get(key, "") if row.get(key) is not None else "") for key, _ in columns))
    console.print(table)


def emit(payload: object, args: argparse.Namespace, pretty_rows: list[dict] | None = None, columns: list[tuple[str, str]] | None = None) -> None:
    if args.format == "json" or pretty_rows is None or columns is None:
        print_json(payload)
    else:
        print_table(pretty_rows, columns)


def command_accounts(args: argparse.Namespace) -> None:
    payload = api_get("/api/v1/accounts")
    emit(
        payload,
        args,
        payload.get("result", []),
        [("accountSeq", "accountSeq"), ("accountNo", "accountNo"), ("accountType", "accountType")],
    )


def command_holdings(args: argparse.Namespace) -> None:
    account = selected_account(args)
    payload = api_get("/api/v1/holdings", {"symbol": args.symbol}, account=account)
    if args.format == "json":
        print_json(payload)
        return
    result = payload.get("result", {})
    print_json(
        {
            "accountSeq": account,
            "totalPurchaseAmount": result.get("totalPurchaseAmount"),
            "marketValue": result.get("marketValue"),
            "profitLoss": result.get("profitLoss"),
            "dailyProfitLoss": result.get("dailyProfitLoss"),
        }
    )
    print()
    print_table(
        result.get("items", []),
        [
            ("symbol", "symbol"),
            ("name", "name"),
            ("marketCountry", "country"),
            ("currency", "ccy"),
            ("quantity", "qty"),
            ("lastPrice", "last"),
            ("averagePurchasePrice", "avg"),
        ],
    )


def command_portfolio(args: argparse.Namespace) -> None:
    account = selected_account(args)
    holdings = api_get("/api/v1/holdings", account=account)
    symbols = [item["symbol"] for item in holdings.get("result", {}).get("items", []) if item.get("symbol")]
    payload: dict[str, object] = {"accountSeq": account, "holdings": holdings.get("result")}

    if args.with_market_data and symbols:
        joined = ",".join(symbols)
        payload["prices"] = api_get("/api/v1/prices", {"symbols": joined}).get("result")
        payload["stocks"] = api_get("/api/v1/stocks", {"symbols": joined}).get("result")
    if args.include_warnings and symbols:
        payload["warnings"] = {symbol: api_get(f"/api/v1/stocks/{symbol}/warnings").get("result") for symbol in symbols}

    if args.format == "json":
        print_json(payload)
        return
    result = payload["holdings"] or {}
    print_json(
        {
            "accountSeq": account,
            "totalPurchaseAmount": result.get("totalPurchaseAmount"),
            "marketValue": result.get("marketValue"),
            "profitLoss": result.get("profitLoss"),
            "dailyProfitLoss": result.get("dailyProfitLoss"),
            "symbols": symbols,
        }
    )
    print()
    print_table(
        result.get("items", []),
        [
            ("symbol", "symbol"),
            ("name", "name"),
            ("marketCountry", "country"),
            ("currency", "ccy"),
            ("quantity", "qty"),
            ("lastPrice", "last"),
            ("averagePurchasePrice", "avg"),
        ],
    )


def command_stocks(args: argparse.Namespace) -> None:
    payload = api_get("/api/v1/stocks", {"symbols": symbols_arg(args.symbols)})
    emit(
        payload,
        args,
        payload.get("result", []),
        [
            ("symbol", "symbol"),
            ("name", "name"),
            ("englishName", "englishName"),
            ("market", "market"),
            ("securityType", "type"),
            ("status", "status"),
            ("currency", "ccy"),
        ],
    )


def command_prices(args: argparse.Namespace) -> None:
    payload = api_get("/api/v1/prices", {"symbols": symbols_arg(args.symbols)})
    emit(
        payload,
        args,
        payload.get("result", []),
        [("symbol", "symbol"), ("lastPrice", "lastPrice"), ("currency", "ccy"), ("timestamp", "timestamp")],
    )


def command_quote(args: argparse.Namespace) -> None:
    symbols = symbols_arg(args.symbols)
    payload = {
        "stocks": api_get("/api/v1/stocks", {"symbols": symbols}).get("result"),
        "prices": api_get("/api/v1/prices", {"symbols": symbols}).get("result"),
    }
    print_json(payload)


def command_warnings(args: argparse.Namespace) -> None:
    payload = api_get(f"/api/v1/stocks/{args.symbol}/warnings")
    emit(
        payload,
        args,
        payload.get("result", []),
        [("warningType", "warningType"), ("exchange", "exchange"), ("startDate", "startDate"), ("endDate", "endDate")],
    )


def command_orderbook(args: argparse.Namespace) -> None:
    payload = api_get("/api/v1/orderbook", {"symbol": args.symbol})
    print_json(payload)


def command_trades(args: argparse.Namespace) -> None:
    payload = api_get("/api/v1/trades", {"symbol": args.symbol, "count": args.count})
    emit(
        payload,
        args,
        payload.get("result", []),
        [("timestamp", "timestamp"), ("price", "price"), ("volume", "volume"), ("currency", "ccy")],
    )


def command_candles(args: argparse.Namespace) -> None:
    payload = api_get(
        "/api/v1/candles",
        {
            "symbol": args.symbol,
            "interval": args.interval,
            "count": args.count,
            "before": args.before,
            "adjusted": str(args.adjusted).lower(),
        },
    )
    if args.format == "json":
        print_json(payload)
        return
    result = payload.get("result", {})
    print(f"nextBefore: {result.get('nextBefore')}")
    print_table(
        result.get("candles", []),
        [
            ("timestamp", "timestamp"),
            ("openPrice", "open"),
            ("highPrice", "high"),
            ("lowPrice", "low"),
            ("closePrice", "close"),
            ("volume", "volume"),
            ("currency", "ccy"),
        ],
    )


def command_raw_get(args: argparse.Namespace) -> None:
    query = {}
    for item in args.query or []:
        if "=" not in item:
            raise SystemExit(f"Invalid --query value {item!r}; use key=value")
        key, value = item.split("=", 1)
        query[key] = value
    print_json(api_get(args.path, query, account=args.account))


def command_auth_check(args: argparse.Namespace) -> None:
    issue_token(no_cache=args.no_cache)
    print_json({"ok": True, "token_cached": True})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only Toss Securities Open API CLI",
        epilog="Credentials are read from .env: TOSS_API_KEY and TOSS_SECRET_TOKEN.",
    )
    parser.add_argument("--format", choices=("pretty", "json"), default="pretty", help="Output format")
    subparsers = parser.add_subparsers(dest="command", required=True)

    auth = subparsers.add_parser(
        "auth-token",
        aliases=["auth-check"],
        help="Validate OAuth2 authentication without printing the access token",
    )
    auth.add_argument("--no-cache", action="store_true", help="Force token reissue")
    auth.set_defaults(func=command_auth_check)

    accounts = subparsers.add_parser("accounts", help="List accountSeq values")
    accounts.set_defaults(func=command_accounts)

    holdings = subparsers.add_parser("holdings", help="Show holdings for an account")
    holdings.add_argument("--account", help="X-Tossinvest-Account value; defaults to TOSS_ACCOUNT_SEQ or the only returned account")
    holdings.add_argument("--symbol", help="Optional symbol filter, e.g. 005930 or AAPL")
    holdings.set_defaults(func=command_holdings)

    portfolio = subparsers.add_parser("portfolio", help="Fetch holdings, optionally enriched with stock and price data")
    portfolio.add_argument("--account", help="X-Tossinvest-Account value; defaults to TOSS_ACCOUNT_SEQ or the only returned account")
    portfolio.add_argument("--with-market-data", action="store_true", help="Also call /stocks and /prices for held symbols")
    portfolio.add_argument("--include-warnings", action="store_true", help="Also call /stocks/{symbol}/warnings for held symbols")
    portfolio.set_defaults(func=command_portfolio)

    stocks = subparsers.add_parser("stocks", help="Fetch stock master data for one or more symbols")
    stocks.add_argument("symbols", nargs="+", help="Symbols separated by spaces or commas")
    stocks.set_defaults(func=command_stocks)

    prices = subparsers.add_parser("prices", help="Fetch current prices for one or more symbols")
    prices.add_argument("symbols", nargs="+", help="Symbols separated by spaces or commas")
    prices.set_defaults(func=command_prices)

    quote = subparsers.add_parser("quote", help="Fetch both stock master data and current prices")
    quote.add_argument("symbols", nargs="+", help="Symbols separated by spaces or commas")
    quote.set_defaults(func=command_quote)

    warnings = subparsers.add_parser("warnings", help="Fetch buy warnings for a symbol")
    warnings.add_argument("symbol")
    warnings.set_defaults(func=command_warnings)

    orderbook = subparsers.add_parser("orderbook", help="Fetch orderbook for a symbol")
    orderbook.add_argument("symbol")
    orderbook.set_defaults(func=command_orderbook)

    trades = subparsers.add_parser("trades", help="Fetch recent trades for a symbol")
    trades.add_argument("symbol")
    trades.add_argument("--count", type=int, default=50)
    trades.set_defaults(func=command_trades)

    candles = subparsers.add_parser("candles", help="Fetch candles for a symbol")
    candles.add_argument("symbol")
    candles.add_argument("--interval", choices=("1m", "1d"), required=True)
    candles.add_argument("--count", type=int, default=100)
    candles.add_argument("--before")
    candles.add_argument("--adjusted", dest="adjusted", action="store_true", default=True)
    candles.add_argument("--unadjusted", dest="adjusted", action="store_false")
    candles.set_defaults(func=command_candles)

    raw = subparsers.add_parser("raw-get", help="Call any read-only GET endpoint")
    raw.add_argument("path", help="Path such as /api/v1/exchange-rate")
    raw.add_argument("--query", action="append", help="Query string item as key=value; repeatable")
    raw.add_argument("--account", help="Optional X-Tossinvest-Account header")
    raw.set_defaults(func=command_raw_get)

    return parser


def main() -> None:
    load_env()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
