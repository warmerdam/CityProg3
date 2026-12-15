"""Loaders and schema validators for CityProg3 JSON definition files."""

from __future__ import annotations

import json
import math
import os
import re
import stat
import tempfile
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any, Sequence

from .models import (
    Definitions,
    Firm,
    FirmFormula,
    Formula,
    MarketActionRecord,
    MarketOfferRecord,
    Offer,
    ProductionRule,
    SaveState,
    SupplyMarketRecord,
    SupplyType,
    ValidationError,
)

SYMBOL_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
FORMULA_INPUT_TERM_PATTERN = re.compile(r"^(\d+)([A-Za-z][A-Za-z0-9_]*)$")
FORMULA_OUTPUT_TERM_PATTERN = re.compile(
    r"^(\d+(?:\.\d+)?|\.\d+)([A-Za-z][A-Za-z0-9_]*)$"
)
OFFER_PATTERN = re.compile(
    r"^(\d*)([A-Za-z][A-Za-z0-9_]*)@(\d+(?:\.\d+)?|\.\d+)(?:/(\d+))?$"
)
SAVE_GENERATION_PATTERN = re.compile(r"^(.+)\.(\d+)$")
FORMULA_SEPARATOR = " ==> "

SUPPLY_TYPE_ALLOWED_FIELDS = frozenset({"name", "description", "symbol"})
SUPPLY_TYPE_REQUIRED_FIELDS = frozenset({"name", "symbol"})

PRODUCTION_RULE_ALLOWED_FIELDS = frozenset({"name", "formula", "firm-types"})
PRODUCTION_RULE_REQUIRED_FIELDS = frozenset({"name", "formula", "firm-types"})

SAVE_ALLOWED_FIELDS = frozenset({"firms", "market"})
SAVE_REQUIRED_FIELDS = frozenset({"firms"})

FIRM_ALLOWED_FIELDS = frozenset(
    {"name", "firm-type", "money", "supplies", "formulas", "buy-offers", "sell-offers"}
)
FIRM_REQUIRED_FIELDS = frozenset({"name", "firm-type", "money", "supplies", "formulas"})

FIRM_SUPPLY_ALLOWED_FIELDS = frozenset({"symbol", "count"})
FIRM_SUPPLY_REQUIRED_FIELDS = frozenset({"symbol", "count"})

MARKET_SUPPLY_ALLOWED_FIELDS = frozenset(
    {"market-price", "buy-offers", "sell-offers", "buys", "sells"}
)
MARKET_SUPPLY_REQUIRED_FIELDS = frozenset(
    {"market-price", "buy-offers", "sell-offers", "buys", "sells"}
)

MARKET_OFFER_ALLOWED_FIELDS = frozenset({"firm", "count", "price"})
MARKET_OFFER_REQUIRED_FIELDS = frozenset({"firm", "count", "price"})

MARKET_ACTION_ALLOWED_FIELDS = frozenset({"firm", "count"})
MARKET_ACTION_REQUIRED_FIELDS = frozenset({"firm", "count"})


def _load_json_file(path: Path) -> Any:
    """Read and parse a JSON file, raising ValidationError on JSON syntax errors."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        raise
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            [f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"],
            source=str(path),
        ) from exc


def _parse_formula_side(
    side_text: str,
    side_label: str,
    *,
    allow_decimal: bool = False,
    allow_empty: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Parse one side (inputs or outputs) of a production formula."""
    errors: list[str] = []
    counts: dict[str, Any] = {}

    if not side_text.strip():
        if allow_empty:
            return counts, errors
        errors.append(f"{side_label} side of formula must not be empty")
        return counts, errors

    pattern = (
        FORMULA_OUTPUT_TERM_PATTERN if allow_decimal else FORMULA_INPUT_TERM_PATTERN
    )

    raw_terms = side_text.split("+")
    for raw_term in raw_terms:
        term = raw_term.strip()
        if not term:
            errors.append(f"{side_label} side of formula contains an empty term")
            continue

        match = pattern.match(term)
        if not match:
            example = "'1POP', '1.1POP'" if allow_decimal else "'1POP', '15GRAIN'"
            errors.append(
                f"{side_label} term {term!r} must have the form '<count><symbol>' "
                f"(e.g. {example})"
            )
            continue

        raw_count = match.group(1)
        symbol = match.group(2)
        count: int | Decimal = (
            Decimal(raw_count) if "." in raw_count else int(raw_count)
        )
        if count <= 0:
            kind = "positive number" if allow_decimal else "positive integer"
            errors.append(
                f"{side_label} term {term!r} must have a {kind} count"
            )
            continue

        if symbol in counts:
            errors.append(
                f"{side_label} side of formula specifies duplicate supply symbol {symbol!r}"
            )
            continue

        counts[symbol] = count

    return counts, errors


def parse_formula(formula_text: str) -> Formula:
    """Validate and parse a production formula string into a Formula object.

    Expected format from README.md:
        "<int_count><symbol> [+ ...] ==> [<count><symbol> [+ ...]]"
    Input counts must be positive integers; output side may be empty (e.g.
    "1LAB ==>") or contain positive integer or positive decimal counts.
    """
    if not isinstance(formula_text, str):
        raise ValidationError([f"formula must be a string, got {type(formula_text).__name__}"])

    if not formula_text.strip():
        raise ValidationError(["formula must be a non-empty string"])

    if formula_text.count("==>") != 1:
        raise ValidationError(
            [f"formula must contain '==>' exactly once: {formula_text!r}"]
        )

    left, right = formula_text.split("==>")
    if not left.endswith(" ") or (right.strip() and not right.startswith(" ")):
        raise ValidationError(
            [
                f"formula must use {FORMULA_SEPARATOR!r} (or ' ==>' with empty outputs): "
                f"{formula_text!r}"
            ]
        )

    inputs, input_errors = _parse_formula_side(
        left, "input", allow_decimal=False, allow_empty=False
    )
    outputs, output_errors = _parse_formula_side(
        right, "output", allow_decimal=True, allow_empty=True
    )
    errors = input_errors + output_errors
    if errors:
        raise ValidationError(errors)

    return Formula(
        raw=formula_text,
        inputs=MappingProxyType(inputs),
        outputs=MappingProxyType(outputs),
    )


def validate_supply_types(data: Any, *, source: str | None = None) -> list[SupplyType]:
    """Validate parsed JSON data against the SupplyTypes.json schema in README.md."""
    if not isinstance(data, list):
        raise ValidationError(
            [f"Root value must be a JSON array, got {type(data).__name__}"],
            source=source,
        )

    errors: list[str] = []
    supply_types: list[SupplyType] = []
    seen_symbols: dict[str, int] = {}

    for index, item in enumerate(data):
        prefix = f"Item [{index}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix}: expected an object, got {type(item).__name__}")
            continue

        unknown_fields = sorted(set(item.keys()) - SUPPLY_TYPE_ALLOWED_FIELDS)
        if unknown_fields:
            errors.append(f"{prefix}: unexpected field(s): {', '.join(unknown_fields)}")

        missing_fields = sorted(SUPPLY_TYPE_REQUIRED_FIELDS - set(item.keys()))
        if missing_fields:
            errors.append(f"{prefix}: missing required field(s): {', '.join(missing_fields)}")

        item_valid = not unknown_fields and not missing_fields

        name = item.get("name")
        if "name" in item:
            if not isinstance(name, str) or not name.strip():
                errors.append(f"{prefix}.name: must be a non-empty string")
                item_valid = False

        description = item.get("description", "")
        if "description" in item:
            if not isinstance(description, str):
                errors.append(
                    f"{prefix}.description: must be a string, got {type(description).__name__}"
                )
                item_valid = False

        symbol = item.get("symbol")
        if "symbol" in item:
            if not isinstance(symbol, str) or not symbol:
                errors.append(f"{prefix}.symbol: must be a non-empty string")
                item_valid = False
            elif not SYMBOL_PATTERN.match(symbol):
                errors.append(
                    f"{prefix}.symbol: {symbol!r} must start with a letter and contain "
                    f"only ASCII letters, digits, or underscores"
                )
                item_valid = False
            elif symbol in seen_symbols:
                errors.append(
                    f"{prefix}.symbol: duplicate symbol {symbol!r} "
                    f"(first defined at item [{seen_symbols[symbol]}])"
                )
                item_valid = False
            else:
                seen_symbols[symbol] = index

        if item_valid:
            supply_types.append(
                SupplyType(
                    name=name,
                    symbol=symbol,
                    description=description,
                )
            )

    if errors:
        raise ValidationError(errors, source=source)

    return supply_types


def _validate_firm_types(value: Any, prefix: str) -> tuple[tuple[str, ...] | None, list[str]]:
    """Validate the 'firm-types' field of a production rule."""
    if value == "*":
        return ("*",), []

    if not isinstance(value, list):
        return None, [
            f"{prefix}.firm-types: must be a non-empty list of firm type strings or '*'"
        ]

    if not value:
        return None, [f"{prefix}.firm-types: must not be empty"]

    errors: list[str] = []
    firm_types: list[str] = []
    seen: set[str] = set()

    for ft_index, entry in enumerate(value):
        if not isinstance(entry, str) or not entry.strip():
            errors.append(
                f"{prefix}.firm-types[{ft_index}]: must be a non-empty string"
            )
            continue
        if entry in seen:
            errors.append(
                f"{prefix}.firm-types[{ft_index}]: duplicate firm type {entry!r}"
            )
            continue
        seen.add(entry)
        firm_types.append(entry)

    if "*" in seen and len(seen) > 1:
        errors.append(
            f"{prefix}.firm-types: wildcard '*' cannot be combined with specific firm types"
        )

    if errors:
        return None, errors

    return tuple(firm_types), []


def validate_production_rules(
    data: Any, *, source: str | None = None
) -> list[ProductionRule]:
    """Validate parsed JSON data against the ProductionRules.json schema in README.md."""
    if not isinstance(data, list):
        raise ValidationError(
            [f"Root value must be a JSON array, got {type(data).__name__}"],
            source=source,
        )

    errors: list[str] = []
    rules: list[ProductionRule] = []
    seen_names: dict[str, int] = {}

    for index, item in enumerate(data):
        prefix = f"Item [{index}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix}: expected an object, got {type(item).__name__}")
            continue

        unknown_fields = sorted(set(item.keys()) - PRODUCTION_RULE_ALLOWED_FIELDS)
        if unknown_fields:
            errors.append(f"{prefix}: unexpected field(s): {', '.join(unknown_fields)}")

        missing_fields = sorted(PRODUCTION_RULE_REQUIRED_FIELDS - set(item.keys()))
        if missing_fields:
            errors.append(f"{prefix}: missing required field(s): {', '.join(missing_fields)}")

        item_valid = not unknown_fields and not missing_fields

        name = item.get("name")
        if "name" in item:
            if not isinstance(name, str) or not name.strip():
                errors.append(f"{prefix}.name: must be a non-empty string")
                item_valid = False
            elif name in seen_names:
                errors.append(
                    f"{prefix}.name: duplicate rule name {name!r} "
                    f"(first defined at item [{seen_names[name]}])"
                )
                item_valid = False
            else:
                seen_names[name] = index

        parsed_formula: Formula | None = None
        if "formula" in item:
            try:
                parsed_formula = parse_formula(item["formula"])
            except ValidationError as exc:
                for err in exc.errors:
                    errors.append(f"{prefix}.formula: {err}")
                item_valid = False

        firm_types: tuple[str, ...] | None = None
        if "firm-types" in item:
            firm_types, ft_errors = _validate_firm_types(item["firm-types"], prefix)
            if ft_errors:
                errors.extend(ft_errors)
                item_valid = False

        if item_valid and parsed_formula is not None and firm_types is not None:
            rules.append(
                ProductionRule(
                    name=name,
                    formula=parsed_formula,
                    firm_types=firm_types,
                )
            )

    if errors:
        raise ValidationError(errors, source=source)

    return rules


def validate_firm_types(data: Any, *, source: str | None = None) -> list[str]:
    """Validate parsed JSON data against the firm-types.json schema in README.md."""
    if not isinstance(data, list):
        raise ValidationError(
            [f"Root value must be a JSON array, got {type(data).__name__}"],
            source=source,
        )

    errors: list[str] = []
    firm_types: list[str] = []
    seen: dict[str, int] = {}

    for index, item in enumerate(data):
        prefix = f"Item [{index}]"
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{prefix}: must be a non-empty string")
            continue
        if item != item.strip():
            errors.append(
                f"{prefix}: firm type {item!r} must not have leading or trailing whitespace"
            )
            continue
        if item == "*":
            errors.append(
                f"{prefix}: wildcard '*' is reserved for all firm types and cannot be listed in firm-types.json"
            )
            continue
        if item in seen:
            errors.append(
                f"{prefix}: duplicate firm type {item!r} "
                f"(first defined at item [{seen[item]}])"
            )
            continue

        seen[item] = index
        firm_types.append(item)

    if errors:
        raise ValidationError(errors, source=source)

    return firm_types


def find_undefined_symbols(
    production_rules: Sequence[ProductionRule],
    supply_types: Sequence[SupplyType],
) -> dict[str, list[str]]:
    """Return a mapping of undefined supply symbol -> sorted list of rule names using it."""
    known_symbols = {st.symbol for st in supply_types}
    undefined: dict[str, set[str]] = {}

    for rule in production_rules:
        for symbol in rule.formula.symbols:
            if symbol not in known_symbols:
                undefined.setdefault(symbol, set()).add(rule.name)

    return {symbol: sorted(rule_names) for symbol, rule_names in sorted(undefined.items())}


def validate_rule_symbols(
    production_rules: Sequence[ProductionRule],
    supply_types: Sequence[SupplyType],
    *,
    source: str | None = None,
) -> None:
    """Validate that every supply symbol used in production rules is defined in supply_types."""
    undefined = find_undefined_symbols(production_rules, supply_types)
    if undefined:
        errors = [
            f"Undefined supply symbol {symbol!r} referenced in rule(s): {', '.join(rule_names)}"
            for symbol, rule_names in undefined.items()
        ]
        raise ValidationError(errors, source=source)


def find_undefined_firm_types(
    production_rules: Sequence[ProductionRule],
    firm_types: Sequence[str],
) -> dict[str, list[str]]:
    """Return a mapping of undefined firm type -> sorted list of rule names using it.

    The wildcard '*' (all firm types) is always allowed and never reported as undefined.
    """
    known_firm_types = set(firm_types)
    undefined: dict[str, set[str]] = {}

    for rule in production_rules:
        for firm_type in rule.firm_types:
            if firm_type == "*":
                continue
            if firm_type not in known_firm_types:
                undefined.setdefault(firm_type, set()).add(rule.name)

    return {
        firm_type: sorted(rule_names)
        for firm_type, rule_names in sorted(undefined.items())
    }


def validate_rule_firm_types(
    production_rules: Sequence[ProductionRule],
    firm_types: Sequence[str],
    *,
    source: str | None = None,
) -> None:
    """Validate that every non-wildcard firm type in production rules is in firm_types."""
    undefined = find_undefined_firm_types(production_rules, firm_types)
    if undefined:
        errors = [
            f"Undefined firm type {firm_type!r} referenced in rule(s): {', '.join(rule_names)}"
            for firm_type, rule_names in undefined.items()
        ]
        raise ValidationError(errors, source=source)


def load_supply_types(path: str | Path) -> list[SupplyType]:
    """Load and validate SupplyTypes.json from disk."""
    file_path = Path(path)
    data = _load_json_file(file_path)
    return validate_supply_types(data, source=str(file_path))


def load_production_rules(path: str | Path) -> list[ProductionRule]:
    """Load and validate ProductionRules.json from disk."""
    file_path = Path(path)
    data = _load_json_file(file_path)
    return validate_production_rules(data, source=str(file_path))


def load_firm_types(path: str | Path) -> list[str]:
    """Load and validate firm-types.json from disk."""
    file_path = Path(path)
    data = _load_json_file(file_path)
    return validate_firm_types(data, source=str(file_path))


def load_definitions(
    definitions_dir: str | Path = "definitions",
    *,
    check_references: bool = True,
) -> Definitions:
    """Load and validate SupplyTypes.json, ProductionRules.json, and firm-types.json."""
    base_dir = Path(definitions_dir)
    supply_types_path = base_dir / "SupplyTypes.json"
    production_rules_path = base_dir / "ProductionRules.json"
    firm_types_path = base_dir / "firm-types.json"

    supply_types = load_supply_types(supply_types_path)
    production_rules = load_production_rules(production_rules_path)
    firm_types = load_firm_types(firm_types_path)

    if check_references:
        ref_errors: list[str] = []
        for check in (
            lambda: validate_rule_symbols(
                production_rules, supply_types, source=str(production_rules_path)
            ),
            lambda: validate_rule_firm_types(
                production_rules, firm_types, source=str(production_rules_path)
            ),
        ):
            try:
                check()
            except ValidationError as exc:
                ref_errors.extend(exc.errors)
        if ref_errors:
            raise ValidationError(ref_errors, source=str(production_rules_path))

    return Definitions(
        supply_types=tuple(supply_types),
        production_rules=tuple(production_rules),
        firm_types=tuple(firm_types),
    )


def _validate_firm_supplies(
    value: Any, prefix: str
) -> tuple[MappingProxyType[str, int] | None, list[str]]:
    """Validate a firm's 'supplies' list against the save file schema."""
    if not isinstance(value, list):
        return None, [
            f"{prefix}.supplies: must be a list, got {type(value).__name__}"
        ]

    errors: list[str] = []
    supplies: dict[str, int] = {}

    for s_index, item in enumerate(value):
        s_prefix = f"{prefix}.supplies[{s_index}]"
        if not isinstance(item, dict):
            errors.append(f"{s_prefix}: expected an object, got {type(item).__name__}")
            continue

        unknown_fields = sorted(set(item.keys()) - FIRM_SUPPLY_ALLOWED_FIELDS)
        if unknown_fields:
            errors.append(
                f"{s_prefix}: unexpected field(s): {', '.join(unknown_fields)}"
            )

        missing_fields = sorted(FIRM_SUPPLY_REQUIRED_FIELDS - set(item.keys()))
        if missing_fields:
            errors.append(
                f"{s_prefix}: missing required field(s): {', '.join(missing_fields)}"
            )

        item_valid = not unknown_fields and not missing_fields

        symbol = item.get("symbol")
        if "symbol" in item:
            if not isinstance(symbol, str) or not symbol:
                errors.append(f"{s_prefix}.symbol: must be a non-empty string")
                item_valid = False
            elif not SYMBOL_PATTERN.match(symbol):
                errors.append(
                    f"{s_prefix}.symbol: {symbol!r} must start with a letter and contain "
                    f"only ASCII letters, digits, or underscores"
                )
                item_valid = False
            elif symbol in supplies:
                errors.append(
                    f"{s_prefix}.symbol: duplicate supply symbol {symbol!r} for firm"
                )
                item_valid = False

        count = item.get("count")
        if "count" in item:
            if isinstance(count, bool) or not isinstance(count, int):
                errors.append(
                    f"{s_prefix}.count: must be an integer, got {type(count).__name__}"
                )
                item_valid = False
            elif count < 0:
                errors.append(f"{s_prefix}.count: must be a non-negative integer")
                item_valid = False

        if item_valid:
            supplies[symbol] = count

    if errors:
        return None, errors

    return MappingProxyType(supplies), []


def parse_offer(offer_text: str, *, allow_zero_limit: bool = False) -> Offer:
    """Validate and parse a buy-offer or sell-offer string into an Offer object.

    Expected format from README.md:
        "[<count>]<symbol>@<price>[/<stock_limit>]"
        (e.g. "5LAB@10", "LAB@12", "30GRAIN@2.1", "10FOOD@5/50", "10FOOD@4/5")
    where optional count (when provided) is a positive integer (omitted means
    no predefined limit), symbol is a supply identifier, price is a positive
    decimal number, and optional stock_limit is a stock boundary (maximum
    target stock on buy-offers, minimum remaining stock on sell-offers).
    """
    if not isinstance(offer_text, str):
        raise ValidationError(
            [f"offer must be a string, got {type(offer_text).__name__}"]
        )

    if not offer_text.strip():
        raise ValidationError(["offer must be a non-empty string"])

    match = OFFER_PATTERN.match(offer_text)
    if not match:
        raise ValidationError(
            [
                f"offer {offer_text!r} must have the form "
                f"'[<count>]<symbol>@<price>[/<limit>]' "
                f"with an optional positive integer count, supply symbol, positive "
                f"decimal price, and optional integer stock limit "
                f"(e.g. '5LAB@10', 'LAB@12', '10FOOD@5/50')"
            ]
        )

    raw_count = match.group(1)
    count = int(raw_count) if raw_count else None
    symbol = match.group(2)
    price = Decimal(match.group(3))
    raw_limit = match.group(4)
    stock_limit = int(raw_limit) if raw_limit is not None else None

    errors: list[str] = []
    if count is not None and count <= 0:
        errors.append(f"offer {offer_text!r} must have a positive integer count")
    if price <= 0:
        errors.append(
            f"offer {offer_text!r} must have a positive decimal price"
        )
    if stock_limit is not None:
        if allow_zero_limit:
            if stock_limit < 0:
                errors.append(
                    f"offer {offer_text!r} must have a non-negative integer minimum stock"
                )
        elif stock_limit <= 0:
            errors.append(
                f"offer {offer_text!r} must have a positive integer max stock"
            )
    if errors:
        raise ValidationError(errors)

    return Offer(
        raw=offer_text,
        count=count,
        symbol=symbol,
        price=price,
        stock_limit=stock_limit,
    )


def _validate_firm_offers(
    value: Any, prefix: str, field_name: str
) -> tuple[tuple[Offer, ...] | None, list[str]]:
    """Validate a firm's 'buy-offers' or 'sell-offers' list."""
    if not isinstance(value, list):
        return None, [
            f"{prefix}.{field_name}: must be a list, got {type(value).__name__}"
        ]

    allow_zero_limit = field_name == "sell-offers"
    errors: list[str] = []
    offers: list[Offer] = []

    for o_index, entry in enumerate(value):
        try:
            offers.append(parse_offer(entry, allow_zero_limit=allow_zero_limit))
        except ValidationError as exc:
            for err in exc.errors:
                errors.append(f"{prefix}.{field_name}[{o_index}]: {err}")

    if errors:
        return None, errors

    return tuple(offers), []


def parse_firm_formula(formula_spec: str) -> FirmFormula:
    """Validate and parse a firm formula entry of the form 'formulaname[*max_iterations]'.

    Examples:
        'grow-grain'   -> FirmFormula(raw='grow-grain', name='grow-grain', max_iterations=None)
        'grow-grain*2' -> FirmFormula(raw='grow-grain*2', name='grow-grain', max_iterations=2)
    """
    if not isinstance(formula_spec, str):
        raise ValidationError(
            [f"must be a string, got {type(formula_spec).__name__}"]
        )

    if not formula_spec.strip():
        raise ValidationError(["must be a non-empty string"])

    if formula_spec != formula_spec.strip():
        raise ValidationError(
            [f"formula {formula_spec!r} must not have leading or trailing whitespace"]
        )

    if "*" not in formula_spec:
        return FirmFormula(raw=formula_spec, name=formula_spec, max_iterations=None)

    parts = formula_spec.split("*")
    if len(parts) != 2:
        raise ValidationError(
            [
                f"formula {formula_spec!r} must have the form "
                f"'<formulaname>[*<max_iterations>]'"
            ]
        )

    name, raw_limit = parts
    if not name or name != name.strip():
        raise ValidationError(
            [
                f"formula {formula_spec!r} must specify a non-empty formula name "
                f"before '*'"
            ]
        )

    if not (raw_limit.isascii() and raw_limit.isdigit()):
        raise ValidationError(
            [
                f"formula {formula_spec!r} max_iterations {raw_limit!r} must be "
                f"a positive integer"
            ]
        )

    max_iterations = int(raw_limit)
    if max_iterations <= 0:
        raise ValidationError(
            [f"formula {formula_spec!r} max_iterations must be a positive integer"]
        )

    return FirmFormula(
        raw=formula_spec,
        name=name,
        max_iterations=max_iterations,
    )


def _validate_firm_formulas(
    value: Any, prefix: str
) -> tuple[tuple[str, ...] | None, list[str]]:
    """Validate a firm's 'formulas' list against the save file schema."""
    if not isinstance(value, list):
        return None, [
            f"{prefix}.formulas: must be a list, got {type(value).__name__}"
        ]

    errors: list[str] = []
    formulas: list[str] = []

    for f_index, entry in enumerate(value):
        try:
            parsed = parse_firm_formula(entry)
        except ValidationError as exc:
            for err in exc.errors:
                errors.append(f"{prefix}.formulas[{f_index}]: {err}")
            continue
        formulas.append(parsed.raw)

    if errors:
        return None, errors

    return tuple(formulas), []


def _validate_market_offer_records(
    value: Any,
    prefix: str,
    known_firm_names: set[str] | None,
) -> tuple[tuple[MarketOfferRecord, ...] | None, list[str]]:
    """Validate a list of market offer records ({firm, count, price})."""
    if not isinstance(value, list):
        return None, [f"{prefix}: must be a list, got {type(value).__name__}"]

    errors: list[str] = []
    records: list[MarketOfferRecord] = []

    for idx, item in enumerate(value):
        item_prefix = f"{prefix}[{idx}]"
        if not isinstance(item, dict):
            errors.append(
                f"{item_prefix}: expected an object, got {type(item).__name__}"
            )
            continue

        unknown = sorted(set(item.keys()) - MARKET_OFFER_ALLOWED_FIELDS)
        if unknown:
            errors.append(f"{item_prefix}: unexpected field(s): {', '.join(unknown)}")

        missing = sorted(MARKET_OFFER_REQUIRED_FIELDS - set(item.keys()))
        if missing:
            errors.append(
                f"{item_prefix}: missing required field(s): {', '.join(missing)}"
            )

        item_valid = not unknown and not missing

        firm_name = item.get("firm")
        if "firm" in item:
            if not isinstance(firm_name, str) or not firm_name.strip():
                errors.append(f"{item_prefix}.firm: must be a non-empty string")
                item_valid = False
            elif known_firm_names is not None and firm_name not in known_firm_names:
                errors.append(
                    f"{item_prefix}.firm: unknown firm {firm_name!r} (not in firms)"
                )
                item_valid = False

        count = item.get("count")
        if "count" in item:
            if isinstance(count, bool) or not isinstance(count, int):
                errors.append(
                    f"{item_prefix}.count: must be an integer, got {type(count).__name__}"
                )
                item_valid = False
            elif count <= 0:
                errors.append(f"{item_prefix}.count: must be a positive integer")
                item_valid = False

        price = item.get("price")
        price_dec: Decimal | None = None
        if "price" in item:
            if isinstance(price, bool) or not isinstance(price, (int, float)):
                errors.append(
                    f"{item_prefix}.price: must be a number, got {type(price).__name__}"
                )
                item_valid = False
            elif not math.isfinite(price) or price <= 0:
                errors.append(f"{item_prefix}.price: must be a finite positive number")
                item_valid = False
            else:
                price_dec = Decimal(str(price))

        if item_valid and price_dec is not None:
            records.append(
                MarketOfferRecord(firm=firm_name, count=count, price=price_dec)
            )

    if errors:
        return None, errors
    return tuple(records), []


def _validate_market_action_records(
    value: Any,
    prefix: str,
    known_firm_names: set[str] | None,
) -> tuple[tuple[MarketActionRecord, ...] | None, list[str]]:
    """Validate a list of market completed action records ({firm, count})."""
    if not isinstance(value, list):
        return None, [f"{prefix}: must be a list, got {type(value).__name__}"]

    errors: list[str] = []
    records: list[MarketActionRecord] = []

    for idx, item in enumerate(value):
        item_prefix = f"{prefix}[{idx}]"
        if not isinstance(item, dict):
            errors.append(
                f"{item_prefix}: expected an object, got {type(item).__name__}"
            )
            continue

        unknown = sorted(set(item.keys()) - MARKET_ACTION_ALLOWED_FIELDS)
        if unknown:
            errors.append(f"{item_prefix}: unexpected field(s): {', '.join(unknown)}")

        missing = sorted(MARKET_ACTION_REQUIRED_FIELDS - set(item.keys()))
        if missing:
            errors.append(
                f"{item_prefix}: missing required field(s): {', '.join(missing)}"
            )

        item_valid = not unknown and not missing

        firm_name = item.get("firm")
        if "firm" in item:
            if not isinstance(firm_name, str) or not firm_name.strip():
                errors.append(f"{item_prefix}.firm: must be a non-empty string")
                item_valid = False
            elif known_firm_names is not None and firm_name not in known_firm_names:
                errors.append(
                    f"{item_prefix}.firm: unknown firm {firm_name!r} (not in firms)"
                )
                item_valid = False

        count = item.get("count")
        if "count" in item:
            if isinstance(count, bool) or not isinstance(count, int):
                errors.append(
                    f"{item_prefix}.count: must be an integer, got {type(count).__name__}"
                )
                item_valid = False
            elif count <= 0:
                errors.append(f"{item_prefix}.count: must be a positive integer")
                item_valid = False

        if item_valid:
            records.append(MarketActionRecord(firm=firm_name, count=count))

    if errors:
        return None, errors
    return tuple(records), []


def _validate_market_section(
    value: Any,
    known_firm_names: set[str] | None,
) -> tuple[MappingProxyType[str, SupplyMarketRecord] | None, list[str]]:
    """Validate the optional top-level 'market' section of a save file."""
    if not isinstance(value, dict):
        return None, [f"market: must be an object, got {type(value).__name__}"]

    errors: list[str] = []
    records: dict[str, SupplyMarketRecord] = {}

    for symbol, entry in value.items():
        prefix = f"market.{symbol}"
        if not isinstance(symbol, str) or not SYMBOL_PATTERN.match(symbol):
            errors.append(
                f"{prefix}: supply key {symbol!r} must start with a letter and contain "
                f"only ASCII letters, digits, or underscores"
            )
            continue

        if not isinstance(entry, dict):
            errors.append(
                f"{prefix}: expected an object, got {type(entry).__name__}"
            )
            continue

        unknown = sorted(set(entry.keys()) - MARKET_SUPPLY_ALLOWED_FIELDS)
        if unknown:
            errors.append(f"{prefix}: unexpected field(s): {', '.join(unknown)}")

        missing = sorted(MARKET_SUPPLY_REQUIRED_FIELDS - set(entry.keys()))
        if missing:
            errors.append(
                f"{prefix}: missing required field(s): {', '.join(missing)}"
            )

        entry_valid = not unknown and not missing

        market_price_dec: Decimal | None = None
        if "market-price" in entry:
            raw_price = entry["market-price"]
            if raw_price is None:
                market_price_dec = None
            elif isinstance(raw_price, bool) or not isinstance(
                raw_price, (int, float)
            ):
                errors.append(
                    f"{prefix}.market-price: must be a positive number or null, "
                    f"got {type(raw_price).__name__}"
                )
                entry_valid = False
            elif not math.isfinite(raw_price) or raw_price <= 0:
                errors.append(
                    f"{prefix}.market-price: must be a finite positive number or null"
                )
                entry_valid = False
            else:
                market_price_dec = Decimal(str(raw_price))

        buy_offers: tuple[MarketOfferRecord, ...] | None = None
        if "buy-offers" in entry:
            buy_offers, bo_errors = _validate_market_offer_records(
                entry["buy-offers"], f"{prefix}.buy-offers", known_firm_names
            )
            if bo_errors:
                errors.extend(bo_errors)
                entry_valid = False

        sell_offers: tuple[MarketOfferRecord, ...] | None = None
        if "sell-offers" in entry:
            sell_offers, so_errors = _validate_market_offer_records(
                entry["sell-offers"], f"{prefix}.sell-offers", known_firm_names
            )
            if so_errors:
                errors.extend(so_errors)
                entry_valid = False

        buys: tuple[MarketActionRecord, ...] | None = None
        if "buys" in entry:
            buys, b_errors = _validate_market_action_records(
                entry["buys"], f"{prefix}.buys", known_firm_names
            )
            if b_errors:
                errors.extend(b_errors)
                entry_valid = False

        sells: tuple[MarketActionRecord, ...] | None = None
        if "sells" in entry:
            sells, s_errors = _validate_market_action_records(
                entry["sells"], f"{prefix}.sells", known_firm_names
            )
            if s_errors:
                errors.extend(s_errors)
                entry_valid = False

        if (
            entry_valid
            and buy_offers is not None
            and sell_offers is not None
            and buys is not None
            and sells is not None
        ):
            total_bought = sum(action.count for action in buys)
            total_sold = sum(action.count for action in sells)
            if market_price_dec is None and (buys or sells):
                errors.append(
                    f"{prefix}: buys and sells must be empty when market-price is null"
                )
                entry_valid = False
            if total_bought != total_sold:
                errors.append(
                    f"{prefix}: total bought units ({total_bought}) does not equal "
                    f"total sold units ({total_sold})"
                )
                entry_valid = False

        if (
            entry_valid
            and buy_offers is not None
            and sell_offers is not None
            and buys is not None
            and sells is not None
        ):
            records[symbol] = SupplyMarketRecord(
                symbol=symbol,
                market_price=market_price_dec,
                buy_offers=buy_offers,
                sell_offers=sell_offers,
                buys=buys,
                sells=sells,
            )

    if errors:
        return None, errors

    return MappingProxyType(records), []


def validate_save(data: Any, *, source: str | None = None) -> SaveState:
    """Validate parsed JSON data against the save file schema in README.md."""
    if not isinstance(data, dict):
        raise ValidationError(
            [f"Root value must be a JSON object, got {type(data).__name__}"],
            source=source,
        )

    errors: list[str] = []

    unknown_root = sorted(set(data.keys()) - SAVE_ALLOWED_FIELDS)
    if unknown_root:
        errors.append(f"Root: unexpected field(s): {', '.join(unknown_root)}")

    missing_root = sorted(SAVE_REQUIRED_FIELDS - set(data.keys()))
    if missing_root:
        errors.append(f"Root: missing required field(s): {', '.join(missing_root)}")

    if "firms" not in data:
        raise ValidationError(errors, source=source)

    raw_firms = data["firms"]
    if not isinstance(raw_firms, list):
        errors.append(f"firms: must be a list, got {type(raw_firms).__name__}")
        raise ValidationError(errors, source=source)

    firms: list[Firm] = []
    seen_names: dict[str, int] = {}

    for index, item in enumerate(raw_firms):
        prefix = f"firms[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix}: expected an object, got {type(item).__name__}")
            continue

        unknown_fields = sorted(set(item.keys()) - FIRM_ALLOWED_FIELDS)
        if unknown_fields:
            errors.append(f"{prefix}: unexpected field(s): {', '.join(unknown_fields)}")

        missing_fields = sorted(FIRM_REQUIRED_FIELDS - set(item.keys()))
        if missing_fields:
            errors.append(
                f"{prefix}: missing required field(s): {', '.join(missing_fields)}"
            )

        item_valid = not unknown_fields and not missing_fields

        name = item.get("name")
        if "name" in item:
            if not isinstance(name, str) or not name.strip():
                errors.append(f"{prefix}.name: must be a non-empty string")
                item_valid = False
            elif name in seen_names:
                errors.append(
                    f"{prefix}.name: duplicate firm name {name!r} "
                    f"(first defined at firms[{seen_names[name]}])"
                )
                item_valid = False
            else:
                seen_names[name] = index

        firm_type = item.get("firm-type")
        if "firm-type" in item:
            if not isinstance(firm_type, str) or not firm_type.strip():
                errors.append(f"{prefix}.firm-type: must be a non-empty string")
                item_valid = False
            elif firm_type != firm_type.strip():
                errors.append(
                    f"{prefix}.firm-type: {firm_type!r} must not have leading or trailing whitespace"
                )
                item_valid = False
            elif firm_type == "*":
                errors.append(
                    f"{prefix}.firm-type: wildcard '*' is not a valid firm type for a firm"
                )
                item_valid = False

        money = item.get("money")
        money_float: float | None = None
        if "money" in item:
            if isinstance(money, bool) or not isinstance(money, (int, float)):
                errors.append(
                    f"{prefix}.money: must be a floating point number, got {type(money).__name__}"
                )
                item_valid = False
            elif not math.isfinite(money):
                errors.append(f"{prefix}.money: must be a finite number")
                item_valid = False
            else:
                money_float = float(money)

        supplies: MappingProxyType[str, int] | None = None
        if "supplies" in item:
            supplies, supply_errors = _validate_firm_supplies(item["supplies"], prefix)
            if supply_errors:
                errors.extend(supply_errors)
                item_valid = False

        formulas: tuple[str, ...] | None = None
        if "formulas" in item:
            formulas, formula_errors = _validate_firm_formulas(item["formulas"], prefix)
            if formula_errors:
                errors.extend(formula_errors)
                item_valid = False

        buy_offers: tuple[Offer, ...] | None = ()
        if "buy-offers" in item:
            buy_offers, buy_errors = _validate_firm_offers(
                item["buy-offers"], prefix, "buy-offers"
            )
            if buy_errors:
                errors.extend(buy_errors)
                item_valid = False

        sell_offers: tuple[Offer, ...] | None = ()
        if "sell-offers" in item:
            sell_offers, sell_errors = _validate_firm_offers(
                item["sell-offers"], prefix, "sell-offers"
            )
            if sell_errors:
                errors.extend(sell_errors)
                item_valid = False

        if (
            item_valid
            and money_float is not None
            and supplies is not None
            and formulas is not None
            and buy_offers is not None
            and sell_offers is not None
        ):
            firms.append(
                Firm(
                    name=name,
                    firm_type=firm_type,
                    money=money_float,
                    supplies=supplies,
                    formulas=formulas,
                    buy_offers=buy_offers,
                    sell_offers=sell_offers,
                )
            )

    market_records: MappingProxyType[str, SupplyMarketRecord] | None = None
    if "market" in data:
        known_firm_names = set(seen_names.keys()) if not errors else None
        market_records, market_errors = _validate_market_section(
            data["market"], known_firm_names
        )
        if market_errors:
            errors.extend(market_errors)

    if errors:
        raise ValidationError(errors, source=source)

    return SaveState(firms=tuple(firms), market=market_records)


def validate_save_references(
    save_state: SaveState,
    definitions: Definitions,
    *,
    source: str | None = None,
) -> None:
    """Validate that a save file's firm-types, supplies, and formulas exist in definitions."""
    known_firm_types = set(definitions.firm_types)
    known_supplies = set(definitions.supply_types_by_symbol.keys())
    rules_by_name = definitions.production_rules_by_name

    errors: list[str] = []

    for firm in save_state.firms:
        firm_type_valid = firm.firm_type in known_firm_types
        if not firm_type_valid:
            errors.append(
                f"Firm {firm.name!r}: undefined firm-type {firm.firm_type!r} "
                f"(not in firm-types.json)"
            )

        for symbol in firm.supplies:
            if symbol not in known_supplies:
                errors.append(
                    f"Firm {firm.name!r}: undefined supply symbol {symbol!r} "
                    f"(not in SupplyTypes.json)"
                )

        for formula_entry in firm.formulas:
            try:
                parsed_formula = parse_firm_formula(formula_entry)
            except ValidationError as exc:
                for err in exc.errors:
                    errors.append(f"Firm {firm.name!r}: {err}")
                continue

            formula_name = parsed_formula.name
            rule = rules_by_name.get(formula_name)
            if rule is None:
                errors.append(
                    f"Firm {firm.name!r}: undefined formula {formula_name!r} "
                    f"(not in ProductionRules.json)"
                )
            elif firm_type_valid and not rule.allows_firm_type(firm.firm_type):
                errors.append(
                    f"Firm {firm.name!r} (firm-type {firm.firm_type!r}): "
                    f"formula {formula_name!r} is not allowed for this firm type"
                )

        for offer in firm.buy_offers:
            if offer.symbol not in known_supplies:
                errors.append(
                    f"Firm {firm.name!r}: undefined supply symbol {offer.symbol!r} "
                    f"in buy-offer {offer.raw!r} (not in SupplyTypes.json)"
                )

        for offer in firm.sell_offers:
            if offer.symbol not in known_supplies:
                errors.append(
                    f"Firm {firm.name!r}: undefined supply symbol {offer.symbol!r} "
                    f"in sell-offer {offer.raw!r} (not in SupplyTypes.json)"
                )

    if save_state.market is not None:
        known_firm_names = {firm.name for firm in save_state.firms}
        for symbol, record in save_state.market.items():
            if symbol not in known_supplies:
                errors.append(
                    f"Market {symbol!r}: undefined supply symbol {symbol!r} "
                    f"(not in SupplyTypes.json)"
                )
            for offer_rec in record.buy_offers:
                if offer_rec.firm not in known_firm_names:
                    errors.append(
                        f"Market {symbol!r}: unknown firm {offer_rec.firm!r} in buy-offers"
                    )
            for offer_rec in record.sell_offers:
                if offer_rec.firm not in known_firm_names:
                    errors.append(
                        f"Market {symbol!r}: unknown firm {offer_rec.firm!r} in sell-offers"
                    )
            for action_rec in record.buys:
                if action_rec.firm not in known_firm_names:
                    errors.append(
                        f"Market {symbol!r}: unknown firm {action_rec.firm!r} in buys"
                    )
            for action_rec in record.sells:
                if action_rec.firm not in known_firm_names:
                    errors.append(
                        f"Market {symbol!r}: unknown firm {action_rec.firm!r} in sells"
                    )

    if errors:
        raise ValidationError(errors, source=source)


def load_save(
    path: str | Path,
    definitions: Definitions | None = None,
) -> SaveState:
    """Load and validate a save file from disk, optionally validating against definitions."""
    file_path = Path(path)
    data = _load_json_file(file_path)
    save_state = validate_save(data, source=str(file_path))

    if definitions is not None:
        validate_save_references(save_state, definitions, source=str(file_path))

    return save_state


def parse_save_generation(path: str | Path) -> tuple[str, int]:
    """Return ``(base_name, generation)`` for a save file path.

    Save filenames follow the convention ``<name>.<generation>.json`` (for
    example ``example_save.1.json``). If no ``.<digits>`` generation segment
    precedes ``.json``, the file is treated as generation ``0``.
    """
    file_path = Path(path)
    if file_path.suffix.lower() == ".json":
        stem = file_path.stem
        match = SAVE_GENERATION_PATTERN.match(stem)
        if match:
            return match.group(1), int(match.group(2))
        return stem, 0
    return file_path.name, 0


def next_generation_path(path: str | Path) -> Path:
    """Return the next-generation save file path in the same directory.

    Examples:
        ``saves/example_save.json``    -> ``saves/example_save.1.json``
        ``saves/example_save.0.json``  -> ``saves/example_save.1.json``
        ``saves/example_save.1.json``  -> ``saves/example_save.2.json``
        ``saves/example_save.0009.json`` -> ``saves/example_save.0010.json``
    """
    file_path = Path(path)
    if file_path.suffix.lower() == ".json":
        stem = file_path.stem
        match = SAVE_GENERATION_PATTERN.match(stem)
        if match:
            base, raw_gen = match.group(1), match.group(2)
            next_gen = int(raw_gen) + 1
            if len(raw_gen) > 1 and raw_gen.startswith("0"):
                gen_str = f"{next_gen:0{len(raw_gen)}d}"
            else:
                gen_str = str(next_gen)
            return file_path.with_name(f"{base}.{gen_str}{file_path.suffix}")
        return file_path.with_name(f"{stem}.1{file_path.suffix}")
    return file_path.with_name(f"{file_path.name}.1.json")


def resolve_save_path(
    save_spec: str | Path,
    saves_dir: str | Path = "saves",
) -> Path:
    """Resolve a save file path or short save name to a concrete save file path.

    If ``save_spec`` is a complete path or filename (contains a directory
    component, ends with ``.json``, or already exists as a file), it is
    returned as ``Path(save_spec)`` unchanged.

    Otherwise, ``save_spec`` is treated as a short save name omitting the
    directory, generation number, and ``.json`` extension (for example
    ``"example_save"``). In that case, ``saves_dir`` is searched for matching
    save files (``<name>.json`` as generation 0, or ``<name>.<gen>.json``)
    and the path with the highest numeric generation is returned.
    """
    raw = str(save_spec)
    path = Path(save_spec)

    has_dir_component = (
        path.parent != Path(".")
        or "/" in raw
        or os.sep in raw
        or (os.altsep is not None and os.altsep in raw)
    )
    if (
        not raw
        or raw in {".", ".."}
        or has_dir_component
        or path.suffix.lower() == ".json"
        or path.is_file()
    ):
        return path

    saves_root = Path(saves_dir)
    if not saves_root.is_dir():
        raise FileNotFoundError(
            f"No save file matching {raw!r} found in {saves_root} "
            "(saves directory does not exist)"
        )

    matches: list[tuple[int, bool, str, Path]] = []
    for candidate in saves_root.iterdir():
        if not candidate.is_file() or candidate.suffix.lower() != ".json":
            continue
        base_name, generation = parse_save_generation(candidate)
        if base_name == raw:
            matches.append((generation, candidate.stem != raw, candidate.name, candidate))

    if not matches:
        raise FileNotFoundError(
            f"No save file matching {raw!r} found in {saves_root}"
        )

    matches.sort()
    return matches[-1][3]


def save_state_to_dict(save_state: SaveState) -> dict[str, Any]:
    """Serialize a SaveState into a JSON-compatible dictionary matching README.md."""
    firms_data: list[dict[str, Any]] = []
    for firm in save_state.firms:
        entry: dict[str, Any] = {
            "name": firm.name,
            "firm-type": firm.firm_type,
            "money": firm.money,
            "supplies": [
                {"symbol": symbol, "count": count}
                for symbol, count in firm.supplies.items()
            ],
        }
        if firm.sell_offers:
            entry["sell-offers"] = [offer.raw for offer in firm.sell_offers]
        if firm.buy_offers:
            entry["buy-offers"] = [offer.raw for offer in firm.buy_offers]
        entry["formulas"] = list(firm.formulas)
        firms_data.append(entry)
    result: dict[str, Any] = {"firms": firms_data}
    if save_state.market is not None:
        market_data: dict[str, Any] = {}
        for symbol, record in save_state.market.items():
            market_data[symbol] = {
                "market-price": (
                    None
                    if record.market_price is None
                    else float(record.market_price)
                ),
                "buy-offers": [
                    {
                        "firm": offer.firm,
                        "count": offer.count,
                        "price": float(offer.price),
                    }
                    for offer in record.buy_offers
                ],
                "sell-offers": [
                    {
                        "firm": offer.firm,
                        "count": offer.count,
                        "price": float(offer.price),
                    }
                    for offer in record.sell_offers
                ],
                "buys": [
                    {"firm": action.firm, "count": action.count}
                    for action in record.buys
                ],
                "sells": [
                    {"firm": action.firm, "count": action.count}
                    for action in record.sells
                ],
            }
        result["market"] = market_data
    return result


def write_save(save_state: SaveState, path: str | Path) -> None:
    """Write a SaveState as formatted JSON to disk or a device/special file.

    Regular files (and new file paths) are written atomically via a temporary
    file in the same directory. Device files (such as /dev/stdout or /dev/null),
    FIFOs, and symlinks are opened and written directly.
    """
    target = Path(path)
    payload = json.dumps(save_state_to_dict(save_state), indent=4) + "\n"

    existing_mode: int | None = None
    use_atomic = True
    try:
        lstat_result = os.lstat(target)
    except FileNotFoundError:
        lstat_result = None

    if lstat_result is not None:
        if stat.S_ISREG(lstat_result.st_mode):
            existing_mode = lstat_result.st_mode
        else:
            use_atomic = False

    if not use_atomic:
        with target.open("w", encoding="utf-8") as out_file:
            out_file.write(payload)
        return

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(payload)

        if existing_mode is not None:
            os.chmod(tmp_path, existing_mode)

        os.replace(tmp_path, target)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
