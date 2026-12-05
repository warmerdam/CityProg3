#!/usr/bin/env python3
"""CLI tool to load and validate CityProg3 JSON definition files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cityprog3 import (  # noqa: E402
    ProductionRule,
    SupplyType,
    ValidationError,
    load_firm_types,
    load_production_rules,
    load_supply_types,
    validate_rule_firm_types,
    validate_rule_symbols,
)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to validate SupplyTypes.json, firm-types.json, and ProductionRules.json."""
    parser = argparse.ArgumentParser(
        description=(
            "Load and validate CityProg3 SupplyTypes.json, firm-types.json, "
            "and ProductionRules.json."
        )
    )
    parser.add_argument(
        "definitions_dir",
        nargs="?",
        default="definitions",
        help=(
            "Directory containing SupplyTypes.json, firm-types.json, and "
            "ProductionRules.json (default: definitions)"
        ),
    )
    parser.add_argument(
        "--no-check-references",
        action="store_true",
        help=(
            "Skip cross-file checks verifying formula symbols exist in SupplyTypes.json "
            "and firm types exist in firm-types.json"
        ),
    )
    args = parser.parse_args(argv)

    base_dir = Path(args.definitions_dir)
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

    return 1 if had_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
