#!/usr/bin/env python3
"""Build a deterministic, non-executable rebalancing scenario from JSON inputs."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _load_json(path: str, label: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Unable to read {label} JSON: {exc}") from exc


def _write_or_print(payload: dict[str, Any], output: str | None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    if not output:
        print(rendered, end="")
        return
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as output_file:
            descriptor = -1
            output_file.write(rendered)
            output_file.flush()
            os.fsync(output_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        temporary_path.unlink(missing_ok=True)


def command_plan(args: argparse.Namespace) -> None:
    from stocksnet.rebalancing import build_rebalancing_scenario

    portfolio = _load_json(args.portfolio_json, "portfolio")
    policy = _load_json(args.policy_json, "policy")
    reference_prices = (
        _load_json(args.reference_prices_json, "reference-prices")
        if args.reference_prices_json
        else None
    )
    instrument_identities = (
        _load_json(args.instrument_identities_json, "instrument-identities")
        if args.instrument_identities_json
        else None
    )
    result = build_rebalancing_scenario(
        portfolio,
        policy,
        reference_prices,
        instrument_identities,
    )
    _write_or_print(result, args.output)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build a read-only, quantity-step rebalancing scenario; no broker or order API is used",
        epilog="Validation blocks are returned as structured JSON with exit status zero so an agent can report them.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    plan = subparsers.add_parser("plan", help="Validate inputs and calculate a non-executable scenario")
    plan.add_argument("--portfolio-json", required=True, help="Normalized portfolio JSON from stocksnet schema 1.3")
    plan.add_argument("--policy-json", required=True, help="Typed rebalancing policy JSON")
    plan.add_argument(
        "--reference-prices-json",
        help="Optional typed price records, normally for target tickers not present in the portfolio",
    )
    plan.add_argument(
        "--instrument-identities-json",
        help="Versioned upstream identity observations for proposed additions; separate from policy approval",
    )
    plan.add_argument("--output", help="Optional owner-only JSON output path; otherwise prints JSON")
    plan.set_defaults(func=command_plan)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
