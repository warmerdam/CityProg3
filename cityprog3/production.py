"""Production phase evaluation engine for CityProg3."""

from __future__ import annotations

import hashlib
import json
import random
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from .loader import parse_firm_formula, save_state_to_dict, validate_save_references
from .models import Definitions, Firm, SaveState

GOLD_SYMBOL = "GOLD"


def seed_from_bytes(data: bytes) -> int:
    """Derive a deterministic integer RNG seed from the MD5 digest of data."""
    return int(hashlib.md5(data).hexdigest(), 16)


def seed_from_file(path: str | Path) -> int:
    """Derive a deterministic integer RNG seed from the MD5 checksum of a file."""
    return seed_from_bytes(Path(path).read_bytes())


def seed_from_save_state(save_state: SaveState) -> int:
    """Derive a deterministic integer RNG seed from the MD5 of a serialized SaveState."""
    canonical = json.dumps(save_state_to_dict(save_state), sort_keys=True).encode(
        "utf-8"
    )
    return seed_from_bytes(canonical)


def round_output_count(amount: int | Decimal, rng: random.Random) -> int:
    """Round a non-negative output quantity to an integer using weighted randomness.

    For an exact integer value, returns that integer without consuming RNG state.
    For a non-integer value ``whole + remainder`` with ``0 < remainder < 1``,
    returns ``whole + 1`` with probability ``remainder`` and ``whole`` with
    probability ``1 - remainder``.
    """
    dec = Decimal(amount)
    whole = int(dec)
    remainder = dec - whole
    if remainder > 0 and rng.random() < float(remainder):
        return whole + 1
    return whole


def evaluate_firm_production(
    firm: Firm,
    definitions: Definitions,
    *,
    rng: random.Random | None = None,
) -> tuple[Firm, list[tuple[str, int]]]:
    """Apply a firm's production formulas for a single production phase.

    Each formula in ``firm.formulas`` is applied as many whole times as possible
    using the firm's remaining input supplies. Consumed inputs are deducted from
    the input store and produced outputs accumulate in a temporary output store
    that is merged back only after all formulas for the firm have been evaluated.
    Non-integer accumulated outputs are rounded to integers in a weighted random
    fashion using ``rng``.

    Returns ``(updated_firm, executions)`` where ``executions`` is a list of
    ``(formula_name, iterations)`` pairs in evaluation order.
    """
    rules_by_name = definitions.production_rules_by_name
    input_supplies = dict(firm.supplies)
    output_supplies: dict[str, Decimal] = {}
    executions: list[tuple[str, int]] = []
    phase_rng = (
        rng
        if rng is not None
        else random.Random(seed_from_save_state(SaveState(firms=(firm,))))
    )

    for formula_entry in firm.formulas:
        parsed_formula = parse_firm_formula(formula_entry)
        rule = rules_by_name[parsed_formula.name]
        available_iterations = min(
            input_supplies.get(symbol, 0) // required
            for symbol, required in rule.formula.inputs.items()
        )
        iterations = (
            min(available_iterations, parsed_formula.max_iterations)
            if parsed_formula.max_iterations is not None
            else available_iterations
        )
        executions.append((parsed_formula.name, iterations))

        if iterations <= 0:
            continue

        for symbol, required in rule.formula.inputs.items():
            input_supplies[symbol] -= required * iterations

        for symbol, produced in rule.formula.outputs.items():
            output_supplies[symbol] = (
                output_supplies.get(symbol, Decimal(0))
                + Decimal(produced) * iterations
            )

    merged_supplies = dict(input_supplies)
    money = Decimal(str(firm.money))
    for symbol, amount in output_supplies.items():
        produced_int = round_output_count(amount, phase_rng)
        if symbol == GOLD_SYMBOL:
            money += Decimal(produced_int)
        else:
            merged_supplies[symbol] = merged_supplies.get(symbol, 0) + produced_int

    final_supplies = {
        symbol: count for symbol, count in merged_supplies.items() if count > 0
    }

    updated_firm = Firm(
        name=firm.name,
        firm_type=firm.firm_type,
        money=float(money),
        supplies=MappingProxyType(final_supplies),
        formulas=firm.formulas,
        buy_offers=firm.buy_offers,
        sell_offers=firm.sell_offers,
    )
    return updated_firm, executions


def apply_firm_production(
    firm: Firm,
    definitions: Definitions,
    *,
    rng: random.Random | None = None,
) -> Firm:
    """Apply a firm's production formulas for one phase and return the updated Firm."""
    updated_firm, _ = evaluate_firm_production(firm, definitions, rng=rng)
    return updated_firm


def run_production_phase(
    save_state: SaveState,
    definitions: Definitions,
    *,
    rng: random.Random | None = None,
) -> SaveState:
    """Validate references and run one production phase for every firm in save_state."""
    validate_save_references(save_state, definitions)
    phase_rng = (
        rng if rng is not None else random.Random(seed_from_save_state(save_state))
    )
    updated_firms = tuple(
        apply_firm_production(firm, definitions, rng=phase_rng)
        for firm in save_state.firms
    )
    return SaveState(firms=updated_firms, market=save_state.market)
