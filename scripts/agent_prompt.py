#!/usr/bin/env python3
"""Generate a Codex advisory prompt for a natural-language stock request."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def command_prompt(args: argparse.Namespace) -> None:
    from stocksnet.agent_prompt import build_codex_prompt, infer_ticker

    request = " ".join(args.request)
    ticker = args.ticker or infer_ticker(request)
    if args.print_ticker:
        if not ticker:
            raise SystemExit("Could not infer ticker. Pass --ticker.")
        print(ticker)
        return
    parallel_subagents = True if args.parallel_subagents else None
    print(build_codex_prompt(request, ticker, parallel_subagents=parallel_subagents))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate a ready-to-use Codex advisory prompt")
    parser.add_argument("request", nargs="+", help="Natural-language request, e.g. '인텔 투자 의견 제시'")
    parser.add_argument("--ticker", help="Explicit ticker override, e.g. INTC.US")
    parser.add_argument("--print-ticker", action="store_true", help="Only print inferred ticker")
    parser.add_argument(
        "--parallel-subagents",
        action="store_true",
        help="Generate a prompt that may use Codex subagents; use only after the user explicitly requested parallel agents.",
    )
    parser.set_defaults(func=command_prompt)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
