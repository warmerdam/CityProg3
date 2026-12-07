#!/usr/bin/env python3
"""CLI tool to run the CityProg3 Market Phase on a save file."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cityprog3 import (  # noqa: E402
    ValidationError,
    evaluate_market_phase,
    load_definitions,
    load_save,
    write_save,
)


def _is_stdout_path(path: Path) -> bool:
    """Return True if path refers to standard output (e.g. /dev/stdout)."""
    if str(path) in {"/dev/stdout", "/dev/fd/1", "/proc/self/fd/1"}:
        return True
    try:
        stdout_stat = os.fstat(sys.stdout.fileno())
        path_stat = os.stat(path)
        return os.path.samestat(stdout_stat, path_stat)
    except (OSError, ValueError, AttributeError):
        return False


def main(argv: Sequence[str] | None = None) -> int:
    """Load definitions and a save file, run the market phase, and write the output."""
    parser = argparse.ArgumentParser(
        description=(
            "Apply the CityProg3 Market Phase to a save file, report market "
            "prices and units transferred, and write the updated save file."
        )
    )
    parser.add_argument(
        "save_file",
        help="Path to the input save JSON file to process",
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=None,
        help="Optional path to write the updated save JSON file (defaults to overwriting save_file)",
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output_option",
        default=None,
        metavar="OUTPUT_FILE",
        help="Optional path to write the updated save JSON file (alternative to positional output_file)",
    )
    parser.add_argument(
        "-d",
        "--definitions-dir",
        default="definitions",
        help=(
            "Directory containing SupplyTypes.json, firm-types.json, and "
            "ProductionRules.json (default: definitions)"
        ),
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help=(
            "Report all firm buy and sell offers, every completed buy and sell "
            "operation, and untraded supply types"
        ),
    )
    args = parser.parse_args(argv)

    if args.output_file is not None and args.output_option is not None:
        parser.error("Cannot specify both a positional output_file and --output")

    save_path = Path(args.save_file)
    output_path = Path(args.output_file or args.output_option or args.save_file)
    definitions_dir = Path(args.definitions_dir)

    try:
        definitions = load_definitions(definitions_dir, check_references=True)
        save_state = load_save(save_path, definitions=definitions)
    except (OSError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    result = evaluate_market_phase(save_state, definitions)
    status_stream = sys.stderr if _is_stdout_path(output_path) else sys.stdout

    any_traded = False
    for sr in result.supply_results:
        if sr.units_transferred <= 0 or sr.market_price is None:
            if args.verbose:
                print(
                    f"{sr.symbol} ({sr.supply_name}): 0 units transferred, market price N/A",
                    file=status_stream,
                )
                for order in sr.sell_orders:
                    print(
                        f"  SELL OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                        file=status_stream,
                    )
                for order in sr.buy_orders:
                    print(
                        f"  BUY OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                        file=status_stream,
                    )
            continue

        any_traded = True
        print(
            f"{sr.symbol} ({sr.supply_name}): {sr.units_transferred} units @ {sr.market_price}",
            file=status_stream,
        )
        if args.verbose:
            for order in sr.sell_orders:
                print(
                    f"  SELL OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                    file=status_stream,
                )
            for order in sr.buy_orders:
                print(
                    f"  BUY OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                    file=status_stream,
                )
            for trade in sr.trades:
                action_label = "SELL" if trade.side == "sell" else "BUY"
                print(
                    f"  {action_label} {trade.firm_name}: {trade.count} {trade.symbol} "
                    f"@ {trade.price} (total {trade.total_money}, offered @ {trade.offer_price})",
                    file=status_stream,
                )

    if not any_traded and not args.verbose:
        print("No market trades occurred.", file=status_stream)

    try:
        write_save(result.save_state, output_path)
    except OSError as exc:
        print(f"ERROR: Failed to write {output_path}: {exc}", file=sys.stderr)
        return 1

    action = "Updated" if output_path == save_path else "Wrote"
    print(
        f"{action} {output_path} ({len(result.save_state.firms)} firms)",
        file=status_stream,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
