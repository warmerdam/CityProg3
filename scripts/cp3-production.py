#!/usr/bin/env python3
"""CLI tool to run the CityProg3 Production Phase on a save file."""

from __future__ import annotations

import argparse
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
    load_definitions,
    load_save,
    write_save,
)


def main(argv: Sequence[str] | None = None) -> int:
    """Load definitions and a save file, run production, and write the updated save file."""
    parser = argparse.ArgumentParser(
        description=(
            "Apply CityProg3 production formulas to all firms in a save file "
            "and write the updated state to the output file (or overwrite the input file)."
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

    updated_firms = []
    for firm in save_state.firms:
        updated_firm, executions = evaluate_firm_production(firm, definitions)
        updated_firms.append(updated_firm)
        if executions:
            summary = ", ".join(f"{name} x{count}" for name, count in executions)
        else:
            summary = "no formulas"
        print(f"{firm.name}: {summary}")

    updated_state = SaveState(firms=tuple(updated_firms))

    try:
        write_save(updated_state, output_path)
    except OSError as exc:
        print(f"ERROR: Failed to write {output_path}: {exc}", file=sys.stderr)
        return 1

    action = "Updated" if output_path == save_path else "Wrote"
    print(f"{action} {output_path} ({len(updated_state.firms)} firms)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
