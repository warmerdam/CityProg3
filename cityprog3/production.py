"""Production phase evaluation engine for CityProg3."""

from __future__ import annotations

from types import MappingProxyType

from .loader import validate_save_references
from .models import Definitions, Firm, SaveState


def evaluate_firm_production(
    firm: Firm, definitions: Definitions
) -> tuple[Firm, list[tuple[str, int]]]:
    """Apply a firm's production formulas for a single production phase.

    Each formula in ``firm.formulas`` is applied as many whole times as possible
    using the firm's remaining input supplies. Consumed inputs are deducted from
    the input store and produced outputs accumulate in a temporary output store
    that is merged back only after all formulas for the firm have been evaluated.

    Returns ``(updated_firm, executions)`` where ``executions`` is a list of
    ``(formula_name, iterations)`` pairs in evaluation order.
    """
    rules_by_name = definitions.production_rules_by_name
    input_supplies = dict(firm.supplies)
    output_supplies: dict[str, int] = {}
    executions: list[tuple[str, int]] = []

    for formula_name in firm.formulas:
        rule = rules_by_name[formula_name]
        iterations = min(
            input_supplies.get(symbol, 0) // required
            for symbol, required in rule.formula.inputs.items()
        )
        executions.append((formula_name, iterations))

        if iterations <= 0:
            continue

        for symbol, required in rule.formula.inputs.items():
            input_supplies[symbol] -= required * iterations

        for symbol, produced in rule.formula.outputs.items():
            output_supplies[symbol] = (
                output_supplies.get(symbol, 0) + produced * iterations
            )

    merged_supplies = dict(input_supplies)
    for symbol, count in output_supplies.items():
        merged_supplies[symbol] = merged_supplies.get(symbol, 0) + count

    final_supplies = {
        symbol: count for symbol, count in merged_supplies.items() if count > 0
    }

    updated_firm = Firm(
        name=firm.name,
        firm_type=firm.firm_type,
        money=firm.money,
        supplies=MappingProxyType(final_supplies),
        formulas=firm.formulas,
    )
    return updated_firm, executions


def apply_firm_production(firm: Firm, definitions: Definitions) -> Firm:
    """Apply a firm's production formulas for one phase and return the updated Firm."""
    updated_firm, _ = evaluate_firm_production(firm, definitions)
    return updated_firm


def run_production_phase(
    save_state: SaveState, definitions: Definitions
) -> SaveState:
    """Validate references and run one production phase for every firm in save_state."""
    validate_save_references(save_state, definitions)
    updated_firms = tuple(
        apply_firm_production(firm, definitions) for firm in save_state.firms
    )
    return SaveState(firms=updated_firms)
