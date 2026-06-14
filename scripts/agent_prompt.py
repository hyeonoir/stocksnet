#!/usr/bin/env python3
"""Generate a Codex advisory prompt for a natural-language stock request."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def command_prompt(args: argparse.Namespace) -> None:
    from stocksnet.agent_prompt import build_codex_prompt, resolve_ticker

    request = " ".join(args.request)
    resolution = None if args.ticker else resolve_ticker(request, online=not args.offline_symbol_resolution)
    ticker = args.ticker or resolution.ticker
    if args.print_resolution:
        payload = {"ticker": ticker, "override": bool(args.ticker)}
        if resolution:
            payload["resolution"] = asdict(resolution)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if args.print_ticker:
        if not ticker:
            raise SystemExit("Could not resolve ticker. Run with --print-resolution or pass --ticker.")
        print(ticker)
        return
    parallel_subagents = False if args.serial_roles else True if args.parallel_subagents else None
    print(build_codex_prompt(request, ticker, parallel_subagents=parallel_subagents, resolution=resolution))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate a ready-to-use Codex advisory prompt")
    parser.add_argument("request", nargs="+", help="Natural-language request, e.g. '인텔 투자 의견 제시'")
    parser.add_argument("--ticker", help="Explicit ticker override, e.g. INTC.US")
    parser.add_argument("--print-ticker", action="store_true", help="Only print inferred ticker")
    parser.add_argument("--print-resolution", action="store_true", help="Print ticker resolution details as JSON")
    parser.add_argument(
        "--offline-symbol-resolution",
        action="store_true",
        help="Do not use public Yahoo Finance search for company-name-to-ticker resolution.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--parallel-subagents",
        action="store_true",
        help="Generate a parallel subagent prompt. This is the default; kept for explicitness.",
    )
    mode.add_argument(
        "--serial-roles",
        action="store_true",
        help="Force a serial role-review prompt when subagent tools should not be used.",
    )
    parser.set_defaults(func=command_prompt)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
