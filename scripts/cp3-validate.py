#!/usr/bin/env python3
"""CLI tool to load and validate CityProg3 definition and save JSON files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cityprog3 import (  # noqa: E402
    Definitions,
    ProductionRule,
    SupplyType,
    ValidationError,
    load_firm_types,
    load_production_rules,
    load_save,
    load_supply_types,
    validate_rule_firm_types,
    validate_rule_symbols,
    validate_save_references,
)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to validate CityProg3 definition files and optional save files."""
    parser = argparse.ArgumentParser(
        description=(
            "Load and validate CityProg3 definition files (SupplyTypes.json, "
            "firm-types.json, ProductionRules.json) and optional save files."
        )
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help=(
            "Definitions directory (default: definitions) or a .json save file "
            "to validate against the definitions directory"
        ),
    )
    parser.add_argument(
        "-d",
        "--definitions-dir",
        default=None,
        help=(
            "Directory containing SupplyTypes.json, firm-types.json, and "
            "ProductionRules.json (default: definitions)"
        ),
    )
    parser.add_argument(
        "-s",
        "--save",
        dest="save_files",
        action="extend",
        nargs="+",
        default=[],
        metavar="SAVE_FILE",
        help="One or more save JSON files to validate",
    )
    parser.add_argument(
        "--no-check-references",
        action="store_true",
        help=(
            "Skip cross-file checks verifying supply symbols, firm types, and "
            "formulas against the definition files"
        ),
    )
    args = parser.parse_args(argv)

    save_paths: list[Path] = [Path(p) for p in args.save_files]
    definitions_dir_str = args.definitions_dir

    if args.target is not None:
        target_path = Path(args.target)
        if target_path.is_file() or target_path.suffix.lower() == ".json":
            save_paths.insert(0, target_path)
        else:
            if definitions_dir_str is not None:
                parser.error(
                    "Cannot specify both a positional definitions directory and --definitions-dir"
                )
            definitions_dir_str = args.target

    base_dir = Path(definitions_dir_str or "definitions")
    supply_types_path = base_dir / "SupplyTypes.json"
    firm_types_path = base_dir / "firm-types.json"
    production_rules_path = base_dir / "ProductionRules.json"

    had_error = False
    supply_types: list[SupplyType] | None = None
    firm_types: list[str] | None = None
    production_rules: list[ProductionRule] | None = None

    try:
        supply_types = load_supply_types(supply_types_path)
        print(f"OK: {supply_types_path} ({len(supply_types)} supply types)")
    except (OSError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        had_error = True

    try:
        firm_types = load_firm_types(firm_types_path)
        print(f"OK: {firm_types_path} ({len(firm_types)} firm types)")
    except (OSError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        had_error = True

    try:
        production_rules = load_production_rules(production_rules_path)
        print(f"OK: {production_rules_path} ({len(production_rules)} production rules)")
    except (OSError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        had_error = True

    if not args.no_check_references and production_rules is not None:
        if supply_types is not None:
            try:
                validate_rule_symbols(
                    production_rules,
                    supply_types,
                    source=str(production_rules_path),
                )
                print(
                    "OK: all production rule supply symbols are defined in SupplyTypes.json"
                )
            except ValidationError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                had_error = True

        if firm_types is not None:
            try:
                validate_rule_firm_types(
                    production_rules,
                    firm_types,
                    source=str(production_rules_path),
                )
                print(
                    "OK: all production rule firm types are defined in firm-types.json"
                )
            except ValidationError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                had_error = True

    definitions: Definitions | None = None
    if (
        supply_types is not None
        and firm_types is not None
        and production_rules is not None
    ):
        definitions = Definitions(
            supply_types=tuple(supply_types),
            production_rules=tuple(production_rules),
            firm_types=tuple(firm_types),
        )

    for save_path in save_paths:
        try:
            save_state = load_save(save_path)
            print(f"OK: {save_path} ({len(save_state.firms)} firms)")
        except (OSError, ValidationError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            had_error = True
            continue

        if not args.no_check_references:
            if definitions is None:
                print(
                    f"ERROR: Cannot validate references in {save_path} because "
                    f"definition files in {base_dir} failed to load",
                    file=sys.stderr,
                )
                had_error = True
            else:
                try:
                    validate_save_references(
                        save_state, definitions, source=str(save_path)
                    )
                    print(
                        f"OK: {save_path} references match definitions in {base_dir}"
                    )
                except ValidationError as exc:
                    print(f"ERROR: {exc}", file=sys.stderr)
                    had_error = True

    return 1 if had_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
