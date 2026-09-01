#!/usr/bin/env python3
"""Read-only portfolio normalization CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def write_or_print(payload: Any, output: str | None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    if not output:
        print(rendered, end="")
        return
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    path.chmod(0o600)


def command_normalize(args: argparse.Namespace) -> None:
    from stocksnet.portfolio import normalize_portfolio

    try:
        payload = json.loads(Path(args.portfolio_json).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Unable to read portfolio JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit("Portfolio JSON must contain an object at the root.")
    normalized = normalize_portfolio(
        payload,
        usdkrw=args.usdkrw,
        fx_as_of=args.fx_as_of,
        fx_source=args.fx_source,
        portfolio_as_of=args.portfolio_as_of,
        retrieved_at=args.retrieved_at,
        decision_as_of=args.decision_as_of,
    )
    write_or_print(normalized, args.output)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Normalize a Toss portfolio for read-only listed-securities sleeve analysis"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    normalize = subparsers.add_parser("normalize", help="Normalize KRW and USD holdings into KRW")
    normalize.add_argument("--portfolio-json", required=True, help="Path to a Toss holdings JSON payload")
    normalize.add_argument("--usdkrw", help="Explicit USD/KRW rate; network lookup is never performed")
    normalize.add_argument("--fx-as-of", help="Timezone-aware ISO-8601 timestamp for the explicit FX rate")
    normalize.add_argument("--fx-source", help="Provider or source label for the explicit FX rate")
    normalize.add_argument("--portfolio-as-of", required=True, help="Timezone-aware portfolio snapshot timestamp")
    normalize.add_argument("--retrieved-at", required=True, help="Timezone-aware local payload retrieval timestamp")
    normalize.add_argument("--decision-as-of", required=True, help="Timezone-aware decision timestamp")
    normalize.add_argument("--output", help="Optional output JSON path; otherwise prints JSON to stdout")
    normalize.set_defaults(func=command_normalize)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
