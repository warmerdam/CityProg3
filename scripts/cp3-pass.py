#!/usr/bin/env python3
"""CLI tool to run a full CityProg3 pass (Production Phase + Market Phase)."""

from __future__ import annotations

import argparse
import os
import random
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cityprog3 import (  # noqa: E402
    SaveState,
    ValidationError,
    evaluate_firm_production,
    evaluate_market_phase,
    load_definitions,
    load_save,
    next_generation_path,
    parse_save_generation,
    resolve_save_path,
    seed_from_file,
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
    """Run Production Phase then Market Phase and save to the next generation file."""
    parser = argparse.ArgumentParser(
        description=(
            "Load a CityProg3 save file, run the Production Phase and Market Phase, "
            "and write the result to the next generation save file "
            "(<name>.<generation+1>.json)."
        )
    )
    parser.add_argument(
        "save_file",
        help=(
            "Path to the input save JSON file, or a short save name omitting "
            "the directory, generation number, and .json extension (e.g. "
            "'example_save' to use the newest generation in --saves-dir)"
        ),
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=None,
        help=(
            "Optional explicit output save path (defaults to incrementing the "
            "generation number in save_file, assuming generation 0 if none is present)"
        ),
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output_option",
        default=None,
        metavar="OUTPUT_FILE",
        help="Optional explicit output save path (alternative to positional output_file)",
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
        "-s",
        "--saves-dir",
        default="saves",
        help=(
            "Directory to search when save_file is a short save name "
            "(default: saves)"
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

    explicit_output = args.output_file or args.output_option
    definitions_dir = Path(args.definitions_dir)

    try:
        save_path = resolve_save_path(args.save_file, saves_dir=args.saves_dir)
        output_path = (
            Path(explicit_output)
            if explicit_output is not None
            else next_generation_path(save_path)
        )
        definitions = load_definitions(definitions_dir, check_references=True)
        save_state = load_save(save_path, definitions=definitions)
        phase_rng = random.Random(seed_from_file(save_path))
    except (OSError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    status_stream = sys.stderr if _is_stdout_path(output_path) else sys.stdout
    if save_path != Path(args.save_file):
        print(f"Using save file {save_path}", file=status_stream)

    # 1. Production Phase
    print("Production Phase:", file=status_stream)
    produced_firms = []
    for firm in save_state.firms:
        updated_firm, executions = evaluate_firm_production(
            firm, definitions, rng=phase_rng
        )
        produced_firms.append(updated_firm)
        if executions:
            summary = ", ".join(f"{name} x{count}" for name, count in executions)
        else:
            summary = "no formulas"
        print(f"  {firm.name}: {summary}", file=status_stream)

    post_production_state = SaveState(
        firms=tuple(produced_firms),
        market=save_state.market,
    )

    # 2. Market Phase
    print("Market Phase:", file=status_stream)
    market_result = evaluate_market_phase(post_production_state, definitions)

    any_traded = False
    for sr in market_result.supply_results:
        if sr.units_transferred <= 0 or sr.market_price is None:
            if args.verbose:
                print(
                    f"  {sr.symbol} ({sr.supply_name}): 0 units transferred, market price N/A",
                    file=status_stream,
                )
                for order in sr.sell_orders:
                    print(
                        f"    SELL OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                        file=status_stream,
                    )
                for order in sr.buy_orders:
                    print(
                        f"    BUY OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                        file=status_stream,
                    )
            continue

        any_traded = True
        print(
            f"  {sr.symbol} ({sr.supply_name}): {sr.units_transferred} units @ {sr.market_price}",
            file=status_stream,
        )
        if args.verbose:
            for order in sr.sell_orders:
                print(
                    f"    SELL OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                    file=status_stream,
                )
            for order in sr.buy_orders:
                print(
                    f"    BUY OFFER {order.firm_name}: {order.count} {order.symbol} @ {order.price}",
                    file=status_stream,
                )
            for trade in sr.trades:
                action_label = "SELL" if trade.side == "sell" else "BUY"
                print(
                    f"    {action_label} {trade.firm_name}: {trade.count} {trade.symbol} "
                    f"@ {trade.price} (total {trade.total_money}, offered @ {trade.offer_price})",
                    file=status_stream,
                )

    if not any_traded and not args.verbose:
        print("  No market trades occurred.", file=status_stream)

    # 3. Write next-generation save file
    try:
        write_save(market_result.save_state, output_path)
    except OSError as exc:
        print(f"ERROR: Failed to write {output_path}: {exc}", file=sys.stderr)
        return 1

    _, input_gen = parse_save_generation(save_path)
    _, output_gen = parse_save_generation(output_path)
    print(
        f"Wrote {output_path} (generation {input_gen} -> {output_gen}, "
        f"{len(market_result.save_state.firms)} firms)",
        file=status_stream,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
