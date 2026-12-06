"""Loaders and schema validators for CityProg3 JSON definition files."""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from types import MappingProxyType
from typing import Any, Sequence

from .models import (
    Definitions,
    Firm,
    Formula,
    ProductionRule,
    SaveState,
    SupplyType,
    ValidationError,
)

SYMBOL_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
FORMULA_TERM_PATTERN = re.compile(r"^(\d+)([A-Za-z][A-Za-z0-9_]*)$")
FORMULA_SEPARATOR = " ==> "

SUPPLY_TYPE_ALLOWED_FIELDS = frozenset({"name", "description", "symbol"})
SUPPLY_TYPE_REQUIRED_FIELDS = frozenset({"name", "symbol"})

PRODUCTION_RULE_ALLOWED_FIELDS = frozenset({"name", "formula", "firm-types"})
PRODUCTION_RULE_REQUIRED_FIELDS = frozenset({"name", "formula", "firm-types"})

SAVE_ALLOWED_FIELDS = frozenset({"firms"})
SAVE_REQUIRED_FIELDS = frozenset({"firms"})

FIRM_ALLOWED_FIELDS = frozenset({"name", "firm-type", "money", "supplies", "formulas"})
FIRM_REQUIRED_FIELDS = frozenset({"name", "firm-type", "money", "supplies", "formulas"})

FIRM_SUPPLY_ALLOWED_FIELDS = frozenset({"symbol", "count"})
FIRM_SUPPLY_REQUIRED_FIELDS = frozenset({"symbol", "count"})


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


def _parse_formula_side(side_text: str, side_label: str) -> tuple[dict[str, int], list[str]]:
    """Parse one side (inputs or outputs) of a production formula."""
    errors: list[str] = []
    counts: dict[str, int] = {}

    if not side_text.strip():
        errors.append(f"{side_label} side of formula must not be empty")
        return counts, errors

    raw_terms = side_text.split("+")
    for raw_term in raw_terms:
        term = raw_term.strip()
        if not term:
            errors.append(f"{side_label} side of formula contains an empty term")
            continue

        match = FORMULA_TERM_PATTERN.match(term)
        if not match:
            errors.append(
                f"{side_label} term {term!r} must have the form '<count><symbol>' "
                f"(e.g. '1POP', '15GRAIN')"
            )
            continue

        count = int(match.group(1))
        symbol = match.group(2)
        if count <= 0:
            errors.append(
                f"{side_label} term {term!r} must have a positive integer count"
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
        "<count><symbol> [+ ...] ==> <count><symbol> [+ ...]"
    """
    if not isinstance(formula_text, str):
        raise ValidationError([f"formula must be a string, got {type(formula_text).__name__}"])

    if not formula_text.strip():
        raise ValidationError(["formula must be a non-empty string"])

    parts = formula_text.split(FORMULA_SEPARATOR)
    if len(parts) != 2:
        raise ValidationError(
            [f"formula must contain {FORMULA_SEPARATOR!r} exactly once: {formula_text!r}"]
        )

    inputs, input_errors = _parse_formula_side(parts[0], "input")
    outputs, output_errors = _parse_formula_side(parts[1], "output")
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
        if not isinstance(entry, str) or not entry.strip():
            errors.append(
                f"{prefix}.formulas[{f_index}]: must be a non-empty string"
            )
            continue
        formulas.append(entry)

    if errors:
        return None, errors

    return tuple(formulas), []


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

        if (
            item_valid
            and money_float is not None
            and supplies is not None
            and formulas is not None
        ):
            firms.append(
                Firm(
                    name=name,
                    firm_type=firm_type,
                    money=money_float,
                    supplies=supplies,
                    formulas=formulas,
                )
            )

    if errors:
        raise ValidationError(errors, source=source)

    return SaveState(firms=tuple(firms))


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

        for formula_name in firm.formulas:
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


def save_state_to_dict(save_state: SaveState) -> dict[str, Any]:
    """Serialize a SaveState into a JSON-compatible dictionary matching README.md."""
    return {
        "firms": [
            {
                "name": firm.name,
                "firm-type": firm.firm_type,
                "money": firm.money,
                "supplies": [
                    {"symbol": symbol, "count": count}
                    for symbol, count in firm.supplies.items()
                ],
                "formulas": list(firm.formulas),
            }
            for firm in save_state.firms
        ]
    }


def write_save(save_state: SaveState, path: str | Path) -> None:
    """Atomically write a SaveState as formatted JSON to disk."""
    target = Path(path)
    payload = json.dumps(save_state_to_dict(save_state), indent=4) + "\n"

    existing_mode: int | None = None
    if target.exists():
        existing_mode = target.stat().st_mode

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
