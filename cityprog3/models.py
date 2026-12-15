"""Data models and exceptions for CityProg3 definitions."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Mapping


class ValidationError(ValueError):
    """Raised when a definition file fails schema or reference validation."""

    def __init__(self, errors: list[str], source: str | None = None) -> None:
        self.errors = list(errors)
        self.source = source
        header = f"Validation failed for {source}" if source else "Validation failed"
        details = "\n".join(f"  - {err}" for err in self.errors)
        super().__init__(f"{header} ({len(self.errors)} error(s)):\n{details}")


@dataclass(frozen=True)
class SupplyType:
    """A supply type entry from SupplyTypes.json."""

    name: str
    symbol: str
    description: str = ""


@dataclass(frozen=True)
class Formula:
    """Parsed representation of a production rule formula."""

    raw: str
    inputs: Mapping[str, int]
    outputs: Mapping[str, int | Decimal]

    @property
    def symbols(self) -> frozenset[str]:
        """All supply symbols referenced in inputs or outputs."""
        return frozenset(self.inputs.keys()) | frozenset(self.outputs.keys())


@dataclass(frozen=True)
class ProductionRule:
    """A production rule entry from ProductionRules.json."""

    name: str
    formula: Formula
    firm_types: tuple[str, ...]

    @property
    def allows_all_firm_types(self) -> bool:
        """True if this rule can be used by any firm type ('*')."""
        return "*" in self.firm_types

    def allows_firm_type(self, firm_type: str) -> bool:
        """Return True if the given firm type is allowed to use this rule."""
        return self.allows_all_firm_types or firm_type in self.firm_types


@dataclass(frozen=True)
class Definitions:
    """Combined validated simulation definitions."""

    supply_types: tuple[SupplyType, ...]
    production_rules: tuple[ProductionRule, ...]
    firm_types: tuple[str, ...] = ()

    @property
    def supply_types_by_symbol(self) -> dict[str, SupplyType]:
        return {st.symbol: st for st in self.supply_types}

    @property
    def production_rules_by_name(self) -> dict[str, ProductionRule]:
        return {rule.name: rule for rule in self.production_rules}


@dataclass(frozen=True)
class Offer:
    """A parsed buy or sell offer for a firm in a save file.

    When ``count`` is ``None``, the offer has no predefined quantity limit.
    When ``stock_limit`` is set:
      - on a buy-offer, purchases are capped so the firm's stock of ``symbol``
        will not exceed ``stock_limit`` (maximum stock);
      - on a sell-offer, sales are capped so the firm's remaining stock of
        ``symbol`` will not drop below ``stock_limit`` (minimum stock).
    """

    raw: str
    count: int | None
    symbol: str
    price: Decimal
    stock_limit: int | None = None

    @property
    def is_unlimited(self) -> bool:
        """True if the offer has no predefined count limit."""
        return self.count is None


@dataclass(frozen=True)
class FirmFormula:
    """A parsed formula entry from a firm's formulas list in a save file.

    When ``max_iterations`` is ``None``, the formula may run as many times as
    available supplies allow.
    """

    raw: str
    name: str
    max_iterations: int | None = None


@dataclass(frozen=True)
class Firm:
    """A firm entry from a save file."""

    name: str
    firm_type: str
    money: float
    supplies: Mapping[str, int]
    formulas: tuple[str, ...]
    buy_offers: tuple[Offer, ...] = ()
    sell_offers: tuple[Offer, ...] = ()


@dataclass(frozen=True)
class MarketOfferRecord:
    """A concrete firm buy or sell offer recorded in a save file's market section."""

    firm: str
    count: int
    price: Decimal


@dataclass(frozen=True)
class MarketActionRecord:
    """A completed buy or sell transfer recorded in a save file's market section."""

    firm: str
    count: int


@dataclass(frozen=True)
class SupplyMarketRecord:
    """Recorded market phase summary for a single supply type in a save file."""

    symbol: str
    market_price: Decimal | None
    buy_offers: tuple[MarketOfferRecord, ...]
    sell_offers: tuple[MarketOfferRecord, ...]
    buys: tuple[MarketActionRecord, ...]
    sells: tuple[MarketActionRecord, ...]


@dataclass(frozen=True)
class SaveState:
    """Validated state loaded from a CityProg3 save file."""

    firms: tuple[Firm, ...]
    market: Mapping[str, SupplyMarketRecord] | None = None

    @property
    def firms_by_name(self) -> dict[str, Firm]:
        return {firm.name: firm for firm in self.firms}
