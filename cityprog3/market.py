"""Market phase evaluation engine for CityProg3."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Literal, Mapping, Sequence

from .loader import validate_save_references
from .models import (
    Definitions,
    Firm,
    MarketActionRecord,
    MarketOfferRecord,
    SaveState,
    SupplyMarketRecord,
)


@dataclass(frozen=True)
class FirmOrder:
    """A concrete buy or sell order established by a firm for one supply type."""

    firm_index: int
    firm_name: str
    symbol: str
    count: int
    price: Decimal


@dataclass(frozen=True)
class MarketTrade:
    """A completed buy or sell transaction during the market phase."""

    side: Literal["sell", "buy"]
    firm_name: str
    symbol: str
    count: int
    price: Decimal
    offer_price: Decimal

    @property
    def total_money(self) -> Decimal:
        """Total money exchanged in this transaction (count * market price)."""
        return Decimal(self.count) * self.price


@dataclass(frozen=True)
class SupplyMarketResult:
    """Market clearing summary and completed trades for a single supply type."""

    symbol: str
    supply_name: str
    market_price: Decimal | None
    units_transferred: int
    trades: tuple[MarketTrade, ...]
    sell_orders: tuple[FirmOrder, ...]
    buy_orders: tuple[FirmOrder, ...]


@dataclass(frozen=True)
class MarketPhaseResult:
    """Result of evaluating a complete market phase across all supply types."""

    save_state: SaveState
    supply_results: tuple[SupplyMarketResult, ...]


def build_firm_sell_orders(
    firms: Sequence[Firm],
    current_supplies: Sequence[dict[str, int]],
    symbol: str,
) -> list[FirmOrder]:
    """Establish firm sell orders for ``symbol`` limited by each firm's stock."""
    orders: list[FirmOrder] = []

    for firm_index, firm in enumerate(firms):
        remaining_supply = current_supplies[firm_index].get(symbol, 0)
        if remaining_supply <= 0:
            continue

        for offer in firm.sell_offers:
            if offer.symbol != symbol:
                continue
            if remaining_supply <= 0:
                break

            sellable = remaining_supply
            if offer.stock_limit is not None:
                sellable = max(0, remaining_supply - offer.stock_limit)

            order_count = (
                sellable
                if offer.count is None
                else min(offer.count, sellable)
            )
            if order_count > 0:
                orders.append(
                    FirmOrder(
                        firm_index=firm_index,
                        firm_name=firm.name,
                        symbol=symbol,
                        count=order_count,
                        price=offer.price,
                    )
                )
                remaining_supply -= order_count

    return orders


def build_firm_buy_orders(
    firms: Sequence[Firm],
    current_money: Sequence[Decimal],
    symbol: str,
    current_supplies: Sequence[Mapping[str, int]] | None = None,
) -> list[FirmOrder]:
    """Establish firm buy orders for ``symbol`` limited by money and max stock."""
    orders: list[FirmOrder] = []

    for firm_index, firm in enumerate(firms):
        remaining_money = current_money[firm_index]
        if remaining_money <= 0:
            continue

        firm_supplies = (
            current_supplies[firm_index]
            if current_supplies is not None
            else firm.supplies
        )
        projected_stock = firm_supplies.get(symbol, 0)

        for offer in firm.buy_offers:
            if offer.symbol != symbol:
                continue
            if remaining_money <= 0:
                break

            max_affordable = int(remaining_money // offer.price)
            order_count = (
                max_affordable
                if offer.count is None
                else min(offer.count, max_affordable)
            )
            if offer.stock_limit is not None:
                stock_headroom = max(0, offer.stock_limit - projected_stock)
                order_count = min(order_count, stock_headroom)

            if order_count > 0:
                orders.append(
                    FirmOrder(
                        firm_index=firm_index,
                        firm_name=firm.name,
                        symbol=symbol,
                        count=order_count,
                        price=offer.price,
                    )
                )
                remaining_money -= Decimal(order_count) * offer.price
                projected_stock += order_count

    return orders


def find_equilibrium_price(
    sell_orders: Sequence[FirmOrder],
    buy_orders: Sequence[FirmOrder],
) -> tuple[Decimal | None, int]:
    """Determine the Walrasian equilibrium market price and traded volume.

    Finds the candidate order prices that maximize traded volume
    ``min(S(P), D(P))`` while ensuring all sell orders strictly below ``P`` and
    all buy orders strictly above ``P`` can be 100% satisfied:
        ``S_below(P) <= V(P)`` and ``D_above(P) <= V(P)``.

    When multiple candidate prices satisfy equilibrium (e.g. matching supply and
    demand counts across a sell/buy price gap), returns the lowest price (the
    sell price) as specified in README.md.
    """
    if not sell_orders or not buy_orders:
        return None, 0

    candidate_prices = sorted(
        {order.price for order in sell_orders}
        | {order.price for order in buy_orders}
    )

    stats: list[tuple[Decimal, int, int, int]] = []
    max_volume = 0

    for price in candidate_prices:
        supply_at_or_below = sum(
            o.count for o in sell_orders if o.price <= price
        )
        supply_strictly_below = sum(
            o.count for o in sell_orders if o.price < price
        )
        demand_at_or_above = sum(
            o.count for o in buy_orders if o.price >= price
        )
        demand_strictly_above = sum(
            o.count for o in buy_orders if o.price > price
        )
        volume = min(supply_at_or_below, demand_at_or_above)
        if volume > max_volume:
            max_volume = volume
        stats.append((price, volume, supply_strictly_below, demand_strictly_above))

    if max_volume <= 0:
        return None, 0

    for price, volume, supply_below, demand_above in stats:
        if (
            volume == max_volume
            and supply_below <= volume
            and demand_above <= volume
        ):
            return price, volume

    return None, 0


def evaluate_market_phase(
    save_state: SaveState,
    definitions: Definitions,
) -> MarketPhaseResult:
    """Validate references and run a complete market phase across all supply types."""
    validate_save_references(save_state, definitions)

    firms = save_state.firms
    current_supplies: list[dict[str, int]] = [
        dict(firm.supplies) for firm in firms
    ]
    current_money: list[Decimal] = [
        Decimal(str(firm.money)) for firm in firms
    ]
    earned_money: list[Decimal] = [Decimal(0) for _ in firms]

    supply_results: list[SupplyMarketResult] = []

    for supply_type in definitions.supply_types:
        symbol = supply_type.symbol
        sell_orders = build_firm_sell_orders(firms, current_supplies, symbol)
        buy_orders = build_firm_buy_orders(
            firms, current_money, symbol, current_supplies=current_supplies
        )

        market_price, volume = find_equilibrium_price(sell_orders, buy_orders)
        trades: list[MarketTrade] = []

        if market_price is not None and volume > 0:
            # 1. Execute all sell orders strictly under the market price
            remaining_to_sell = volume
            for order in sell_orders:
                if order.price < market_price:
                    current_supplies[order.firm_index][symbol] -= order.count
                    earned_money[order.firm_index] += (
                        Decimal(order.count) * market_price
                    )
                    trades.append(
                        MarketTrade(
                            side="sell",
                            firm_name=order.firm_name,
                            symbol=symbol,
                            count=order.count,
                            price=market_price,
                            offer_price=order.price,
                        )
                    )
                    remaining_to_sell -= order.count

            # 2. Execute sell orders at the market price in save-file firm order
            for order in sell_orders:
                if remaining_to_sell <= 0:
                    break
                if order.price == market_price:
                    filled = min(order.count, remaining_to_sell)
                    if filled > 0:
                        current_supplies[order.firm_index][symbol] -= filled
                        earned_money[order.firm_index] += (
                            Decimal(filled) * market_price
                        )
                        trades.append(
                            MarketTrade(
                                side="sell",
                                firm_name=order.firm_name,
                                symbol=symbol,
                                count=filled,
                                price=market_price,
                                offer_price=order.price,
                            )
                        )
                        remaining_to_sell -= filled

            # 3. Execute all buy orders strictly above the market price
            remaining_to_buy = volume
            for order in buy_orders:
                if order.price > market_price:
                    current_supplies[order.firm_index][symbol] = (
                        current_supplies[order.firm_index].get(symbol, 0)
                        + order.count
                    )
                    current_money[order.firm_index] -= (
                        Decimal(order.count) * market_price
                    )
                    trades.append(
                        MarketTrade(
                            side="buy",
                            firm_name=order.firm_name,
                            symbol=symbol,
                            count=order.count,
                            price=market_price,
                            offer_price=order.price,
                        )
                    )
                    remaining_to_buy -= order.count

            # 4. Execute buy orders at the market price in save-file firm order
            for order in buy_orders:
                if remaining_to_buy <= 0:
                    break
                if order.price == market_price:
                    filled = min(order.count, remaining_to_buy)
                    if filled > 0:
                        current_supplies[order.firm_index][symbol] = (
                            current_supplies[order.firm_index].get(symbol, 0)
                            + filled
                        )
                        current_money[order.firm_index] -= (
                            Decimal(filled) * market_price
                        )
                        trades.append(
                            MarketTrade(
                                side="buy",
                                firm_name=order.firm_name,
                                symbol=symbol,
                                count=filled,
                                price=market_price,
                                offer_price=order.price,
                            )
                        )
                        remaining_to_buy -= filled

        supply_results.append(
            SupplyMarketResult(
                symbol=symbol,
                supply_name=supply_type.name,
                market_price=market_price,
                units_transferred=volume,
                trades=tuple(trades),
                sell_orders=tuple(sell_orders),
                buy_orders=tuple(buy_orders),
            )
        )

    updated_firms = tuple(
        Firm(
            name=firm.name,
            firm_type=firm.firm_type,
            money=float(current_money[idx] + earned_money[idx]),
            supplies=MappingProxyType(
                {
                    sym: cnt
                    for sym, cnt in current_supplies[idx].items()
                    if cnt > 0
                }
            ),
            formulas=firm.formulas,
            buy_offers=firm.buy_offers,
            sell_offers=firm.sell_offers,
        )
        for idx, firm in enumerate(firms)
    )

    market_records: dict[str, SupplyMarketRecord] = {}
    for sr in supply_results:
        if not sr.buy_orders and not sr.sell_orders:
            continue
        market_records[sr.symbol] = SupplyMarketRecord(
            symbol=sr.symbol,
            market_price=sr.market_price,
            buy_offers=tuple(
                MarketOfferRecord(
                    firm=order.firm_name,
                    count=order.count,
                    price=order.price,
                )
                for order in sr.buy_orders
            ),
            sell_offers=tuple(
                MarketOfferRecord(
                    firm=order.firm_name,
                    count=order.count,
                    price=order.price,
                )
                for order in sr.sell_orders
            ),
            buys=tuple(
                MarketActionRecord(firm=trade.firm_name, count=trade.count)
                for trade in sr.trades
                if trade.side == "buy"
            ),
            sells=tuple(
                MarketActionRecord(firm=trade.firm_name, count=trade.count)
                for trade in sr.trades
                if trade.side == "sell"
            ),
        )

    return MarketPhaseResult(
        save_state=SaveState(
            firms=updated_firms,
            market=MappingProxyType(market_records),
        ),
        supply_results=tuple(supply_results),
    )


def run_market_phase(
    save_state: SaveState,
    definitions: Definitions,
) -> SaveState:
    """Run one complete market phase and return the updated SaveState."""
    return evaluate_market_phase(save_state, definitions).save_state
