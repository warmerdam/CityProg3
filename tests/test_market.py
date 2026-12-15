"""Pytest suite for CityProg3 Market Phase evaluation and cp3-market.py CLI."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

import pytest

from cityprog3 import (
    Firm,
    FirmOrder,
    MarketActionRecord,
    MarketOfferRecord,
    SaveState,
    SupplyMarketRecord,
    ValidationError,
    build_firm_buy_orders,
    build_firm_sell_orders,
    evaluate_market_phase,
    find_equilibrium_price,
    load_definitions,
    load_save,
    parse_offer,
    run_market_phase,
    run_production_phase,
    validate_save,
    validate_save_references,
    write_save,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKET_SCRIPT = REPO_ROOT / "scripts" / "cp3-market.py"
VALIDATE_SCRIPT = REPO_ROOT / "scripts" / "cp3-validate.py"
TESTDATA_DIR = Path(__file__).resolve().parent / "testdata"
MARKET_TESTDATA_DIR = TESTDATA_DIR / "market"
INVALID_TESTDATA_DIR = TESTDATA_DIR / "invalid"


def _load_market_cli_main():
    spec = importlib.util.spec_from_file_location("cp3_market", MARKET_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


market_main = _load_market_cli_main()


def test_readme_firm_sell_order_limiting_and_unlimited_offers() -> None:
    """README example: 5LAB with ['2LAB@15', '20LAB@10'] -> ['2LAB@15', '3LAB@10']."""
    firm = Firm(
        name="seller",
        firm_type="workers",
        money=0.0,
        supplies=MappingProxyType({"LAB": 5}),
        formulas=(),
        sell_offers=(parse_offer("2LAB@15"), parse_offer("20LAB@10")),
    )
    orders = build_firm_sell_orders([firm], [{"LAB": 5}], "LAB")
    assert orders == [
        FirmOrder(0, "seller", "LAB", 2, Decimal("15")),
        FirmOrder(0, "seller", "LAB", 3, Decimal("10")),
    ]

    # Unlimited sell offer consumes remaining stock
    unlimited_firm = Firm(
        name="seller2",
        firm_type="workers",
        money=0.0,
        supplies=MappingProxyType({"LAB": 5}),
        formulas=(),
        sell_offers=(parse_offer("2LAB@10"), parse_offer("LAB@12")),
    )
    orders_unlim = build_firm_sell_orders([unlimited_firm], [{"LAB": 5}], "LAB")
    assert orders_unlim == [
        FirmOrder(0, "seller2", "LAB", 2, Decimal("10")),
        FirmOrder(0, "seller2", "LAB", 3, Decimal("12")),
    ]


def test_readme_firm_buy_order_limiting_and_unlimited_offers() -> None:
    """README example: 20.0 money with ['2LAB@12', '1LAB@10'] -> ['1LAB@12']."""
    firm = Firm(
        name="buyer",
        firm_type="farm",
        money=20.0,
        supplies=MappingProxyType({}),
        formulas=(),
        buy_offers=(parse_offer("2LAB@12"), parse_offer("1LAB@10")),
    )
    orders = build_firm_buy_orders([firm], [Decimal("20.0")], "LAB")
    assert orders == [
        FirmOrder(0, "buyer", "LAB", 1, Decimal("12")),
    ]

    # Unlimited buy offer uses all affordable units
    unlimited_buyer = Firm(
        name="buyer2",
        firm_type="farm",
        money=25.0,
        supplies=MappingProxyType({}),
        formulas=(),
        buy_offers=(parse_offer("LAB@8"),),
    )
    orders_unlim = build_firm_buy_orders(
        [unlimited_buyer], [Decimal("25.0")], "LAB"
    )
    assert orders_unlim == [
        FirmOrder(0, "buyer2", "LAB", 3, Decimal("8")),
    ]


def test_find_equilibrium_price_all_cases() -> None:
    # 1. Exact matching count across price gap -> picks lower sell price
    sells = [FirmOrder(0, "s1", "I", 2, Decimal("15"))]
    buys = [FirmOrder(1, "b1", "I", 2, Decimal("18"))]
    assert find_equilibrium_price(sells, buys) == (Decimal("15"), 2)

    # 2. Excess demand across price gap -> picks buyer price so no >P buyer is rationed
    sells_grain = [FirmOrder(0, "f1", "GRAIN", 20, Decimal("2"))]
    buys_grain = [FirmOrder(1, "m1", "GRAIN", 30, Decimal("2.1"))]
    assert find_equilibrium_price(sells_grain, buys_grain) == (Decimal("2.1"), 20)

    # 3. Excess supply across price gap -> picks seller price so no <P seller is rationed
    sells_cp = [
        FirmOrder(0, "g1", "CP", 20, Decimal("3")),
        FirmOrder(0, "g1", "CP", 10, Decimal("4")),
    ]
    buys_cp = [FirmOrder(1, "w1", "CP", 15, Decimal("4"))]
    assert find_equilibrium_price(sells_cp, buys_cp) == (Decimal("3"), 15)

    # 4. No price overlap -> (None, 0)
    assert find_equilibrium_price(
        [FirmOrder(0, "s1", "I", 5, Decimal("20"))],
        [FirmOrder(1, "b1", "I", 5, Decimal("15"))],
    ) == (None, 0)


def test_partial_sell_and_buy_fulfillment_respects_save_file_firm_order() -> None:
    defs = load_definitions(MARKET_TESTDATA_DIR)
    # Test partial sell order fulfillment at market price 10:
    # cheap_seller (@8, strictly below 10) sells all 1 first,
    # then seller_a (@10) sells all 3, then seller_b (@10) sells remaining 1 of 3.
    state = SaveState(
        firms=(
            Firm(
                name="seller_a",
                firm_type="workers",
                money=0.0,
                supplies=MappingProxyType({"LAB": 3}),
                formulas=(),
                sell_offers=(parse_offer("3LAB@10"),),
            ),
            Firm(
                name="seller_b",
                firm_type="workers",
                money=0.0,
                supplies=MappingProxyType({"LAB": 3}),
                formulas=(),
                sell_offers=(parse_offer("3LAB@10"),),
            ),
            Firm(
                name="cheap_seller",
                firm_type="workers",
                money=0.0,
                supplies=MappingProxyType({"LAB": 1}),
                formulas=(),
                sell_offers=(parse_offer("1LAB@8"),),
            ),
            Firm(
                name="buyer",
                firm_type="industrial",
                money=100.0,
                supplies=MappingProxyType({}),
                formulas=(),
                buy_offers=(parse_offer("5LAB@12"),),
            ),
        )
    )

    updated = run_market_phase(state, defs)
    by_name = updated.firms_by_name

    # Price is 10: cheap_seller sells 1@10, seller_a sells 3@10, seller_b sells 1@10 (2 left)
    assert dict(by_name["cheap_seller"].supplies) == {}
    assert by_name["cheap_seller"].money == 10.0
    assert dict(by_name["seller_a"].supplies) == {}
    assert by_name["seller_a"].money == 30.0
    assert dict(by_name["seller_b"].supplies) == {"LAB": 2}
    assert by_name["seller_b"].money == 10.0
    assert dict(by_name["buyer"].supplies) == {"LAB": 5}
    assert by_name["buyer"].money == 50.0


def test_full_market_phase_supply_order_and_deferred_sales_money() -> None:
    """Verify SupplyTypes order and that sales proceeds cannot be spent in the same phase."""
    defs = load_definitions(MARKET_TESTDATA_DIR)
    save = load_save(MARKET_TESTDATA_DIR / "save.json", definitions=defs)

    initial_total_money = sum(Decimal(str(f.money)) for f in save.firms)
    result = evaluate_market_phase(save, defs)
    by_symbol = {sr.symbol: sr for sr in result.supply_results}

    # Supply evaluation order matches SupplyTypes.json
    assert [sr.symbol for sr in result.supply_results] == [
        "POP",
        "LAB",
        "GRAIN",
        "FOOD",
        "I",
    ]

    # 1. POP: no offers -> 0 units, price None
    assert by_symbol["POP"].units_transferred == 0
    assert by_symbol["POP"].market_price is None

    # 2. LAB:
    # Sell: workers 3@10, 2@12 -> S(10)=3, S(12)=5
    # Buy: farm1 2@14 (rem 2.0 -> 0@10), farm2 1@12 (rem 8.0 -> 0@10), miller 2@10
    # -> D(14)=2, D(12)=3, D(10)=5. Exact match S(10)=3 == D(12)=3 -> lower sell price 10!
    assert by_symbol["LAB"].market_price == Decimal("10")
    assert by_symbol["LAB"].units_transferred == 3
    # workers earns 3 * 10 = 30.0, held until end of phase (only initial 5.0 is spendable!)

    # 3. GRAIN: farm1 10@2 + farm2 10@2 vs miller 30@2.1 -> 20 units @ 2.1
    assert by_symbol["GRAIN"].market_price == Decimal("2.1")
    assert by_symbol["GRAIN"].units_transferred == 20

    # 4. FOOD: workers still only has 5.0 spendable money (30.0 from LAB is held until end),
    # so "10FOOD@4" reserves only 1FOOD@4 (4.0 <= 5.0); miller sells 15FOOD@3 -> 1 unit @ 3!
    assert by_symbol["FOOD"].market_price == Decimal("3")
    assert by_symbol["FOOD"].units_transferred == 1

    # 5. I: mine1 2I@15 vs smelter 2I@18 -> exact count match -> 2 units @ 15
    assert by_symbol["I"].market_price == Decimal("15")
    assert by_symbol["I"].units_transferred == 2

    firms = result.save_state.firms_by_name
    # workers: 5.0 - 3.0 (1 FOOD @ 3) + 30.0 (deferred LAB proceeds) = 32.0
    assert firms["workers"].money == pytest.approx(32.0)
    assert dict(firms["workers"].supplies) == {"POP": 10, "LAB": 2, "FOOD": 1}

    # farm1: 30.0 - 20.0 (2 LAB @ 10) + 21.0 (10 GRAIN @ 2.1) = 31.0
    assert firms["farm1"].money == pytest.approx(31.0)
    assert dict(firms["farm1"].supplies) == {"LAB": 2}

    # farm2: 20.0 - 10.0 (1 LAB @ 10) + 21.0 (10 GRAIN @ 2.1) = 31.0
    assert firms["farm2"].money == pytest.approx(31.0)
    assert dict(firms["farm2"].supplies) == {"LAB": 1}

    # miller: 100.0 - 42.0 (20 GRAIN @ 2.1) + 3.0 (1 FOOD @ 3) = 61.0
    assert firms["miller"].money == pytest.approx(61.0)
    assert dict(firms["miller"].supplies) == {"FOOD": 14, "GRAIN": 20}

    # Conservation of money across all firms
    final_total_money = sum(
        Decimal(str(f.money)) for f in result.save_state.firms
    )
    assert final_total_money == initial_total_money

    # In a subsequent market phase, workers CAN spend the 32.0 earned previously (8 FOOD @ 4)
    phase2 = evaluate_market_phase(result.save_state, defs)
    food_p2 = {sr.symbol: sr for sr in phase2.supply_results}["FOOD"]
    assert food_p2.market_price == Decimal("3")
    assert food_p2.units_transferred == 8


def test_self_trading_firm_pools_normally() -> None:
    defs = load_definitions(MARKET_TESTDATA_DIR)
    state = SaveState(
        firms=(
            Firm(
                name="self-trader",
                firm_type="farm",
                money=50.0,
                supplies=MappingProxyType({"GRAIN": 5}),
                formulas=(),
                sell_offers=(parse_offer("2GRAIN@2"),),
                buy_offers=(parse_offer("2GRAIN@3"),),
            ),
        )
    )
    result = evaluate_market_phase(state, defs)
    grain_res = {sr.symbol: sr for sr in result.supply_results}["GRAIN"]
    assert grain_res.market_price == Decimal("2")
    assert grain_res.units_transferred == 2
    firm = result.save_state.firms_by_name["self-trader"]
    assert firm.money == 50.0
    assert dict(firm.supplies) == {"GRAIN": 5}


def test_market_phase_rejects_invalid_save_references() -> None:
    defs = load_definitions(TESTDATA_DIR / "valid")
    bad_save = load_save(INVALID_TESTDATA_DIR / "save_bad_references.json")
    with pytest.raises(ValidationError):
        evaluate_market_phase(bad_save, defs)


def test_cp3_market_cli_summary_verbose_and_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert os.access(MARKET_SCRIPT, os.X_OK)

    input_copy = tmp_path / "save.json"
    shutil.copy2(MARKET_TESTDATA_DIR / "save.json", input_copy)
    original_content = input_copy.read_text(encoding="utf-8")

    # 1. Default summary mode writing to new save file
    out_file = tmp_path / "out.json"
    rc = market_main(
        ["-d", str(MARKET_TESTDATA_DIR), str(input_copy), str(out_file)]
    )
    captured = capsys.readouterr()
    assert rc == 0
    assert input_copy.read_text(encoding="utf-8") == original_content
    assert "POP" not in captured.out
    assert "LAB (Labor): 3 units @ 10" in captured.out
    assert "GRAIN (Grain): 20 units @ 2.1" in captured.out
    assert "FOOD (Food): 1 units @ 3" in captured.out
    assert "I (Iron Ore): 2 units @ 15" in captured.out
    assert "SELL " not in captured.out
    assert "OFFER " not in captured.out
    assert f"Wrote {out_file}" in captured.out

    # Output save file validates cleanly with cp3-validate.py
    validated = subprocess.run(
        [
            str(VALIDATE_SCRIPT),
            "-d",
            str(MARKET_TESTDATA_DIR),
            "--save",
            str(out_file),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr

    # 2. Verbose mode reports untraded supplies, all firm offers, and every BUY/SELL transaction
    verbose_out = tmp_path / "out_verbose.json"
    rc_v = market_main(
        [
            "-v",
            "-d",
            str(MARKET_TESTDATA_DIR),
            "-o",
            str(verbose_out),
            str(input_copy),
        ]
    )
    captured_v = capsys.readouterr()
    assert rc_v == 0
    assert "POP (Population): 0 units transferred, market price N/A" in captured_v.out
    assert "SELL OFFER workers: 3 LAB @ 10" in captured_v.out
    assert "SELL OFFER workers: 2 LAB @ 12" in captured_v.out
    assert "BUY OFFER farm1: 2 LAB @ 14" in captured_v.out
    assert "BUY OFFER farm2: 1 LAB @ 12" in captured_v.out
    assert "BUY OFFER miller: 2 LAB @ 10" in captured_v.out
    assert "BUY OFFER workers: 1 FOOD @ 4" in captured_v.out
    assert "SELL workers: 3 LAB @ 10" in captured_v.out
    assert "BUY farm1: 2 LAB @ 10" in captured_v.out
    assert "BUY farm2: 1 LAB @ 10" in captured_v.out
    assert "SELL farm1: 10 GRAIN @ 2.1" in captured_v.out
    assert "BUY miller: 20 GRAIN @ 2.1" in captured_v.out

    # 3. Direct subprocess execution to /dev/stdout keeps stdout pure JSON
    completed = subprocess.run(
        [
            str(MARKET_SCRIPT),
            "-v",
            "-d",
            str(MARKET_TESTDATA_DIR),
            str(input_copy),
            "/dev/stdout",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    parsed = validate_save(json.loads(completed.stdout))
    defs = load_definitions(MARKET_TESTDATA_DIR)
    validate_save_references(parsed, defs)
    assert "SELL workers: 3 LAB @ 10" in completed.stderr


def test_buy_offer_max_stock_limits_firm_orders_and_market_trades(
    tmp_path: Path,
) -> None:
    # Prompt example: 45 FOOD with "10FOOD@5/50" -> bid capped at 5 FOOD
    buyer_45 = Firm(
        name="buyer45",
        firm_type="workers",
        money=100.0,
        supplies=MappingProxyType({"FOOD": 45}),
        formulas=(),
        buy_offers=(parse_offer("10FOOD@5/50"),),
    )
    assert build_firm_buy_orders([buyer_45], [Decimal("100.0")], "FOOD") == [
        FirmOrder(0, "buyer45", "FOOD", 5, Decimal("5")),
    ]

    # Already at or above max stock -> no buy order emitted
    buyer_50 = Firm(
        name="buyer50",
        firm_type="workers",
        money=100.0,
        supplies=MappingProxyType({"FOOD": 50}),
        formulas=(),
        buy_offers=(parse_offer("10FOOD@5/50"),),
    )
    assert build_firm_buy_orders([buyer_50], [Decimal("100.0")], "FOOD") == []

    # Unlimited count with max stock ("FOOD@5/50") -> caps at headroom (5)
    buyer_unlim = Firm(
        name="buyer_unlim",
        firm_type="workers",
        money=100.0,
        supplies=MappingProxyType({"FOOD": 45}),
        formulas=(),
        buy_offers=(parse_offer("FOOD@5/50"),),
    )
    assert build_firm_buy_orders([buyer_unlim], [Decimal("100.0")], "FOOD") == [
        FirmOrder(0, "buyer_unlim", "FOOD", 5, Decimal("5")),
    ]

    # Money cap tighter than max_stock headroom: 12 money // 5 = 2 < 5 headroom
    assert build_firm_buy_orders([buyer_45], [Decimal("12.0")], "FOOD") == [
        FirmOrder(0, "buyer45", "FOOD", 2, Decimal("5")),
    ]

    # Multiple buy offers track projected stock across offers:
    # 40 FOOD + ["10FOOD@5/50", "10FOOD@4/50", "20FOOD@3/60"]
    # -> 10@5 (projected 50), 0@4 (at 50 cap), 10@3 (projected 60)
    tiered_buyer = Firm(
        name="tiered",
        firm_type="workers",
        money=1000.0,
        supplies=MappingProxyType({"FOOD": 40}),
        formulas=(),
        buy_offers=(
            parse_offer("10FOOD@5/50"),
            parse_offer("10FOOD@4/50"),
            parse_offer("20FOOD@3/60"),
        ),
    )
    assert build_firm_buy_orders([tiered_buyer], [Decimal("1000.0")], "FOOD") == [
        FirmOrder(0, "tiered", "FOOD", 10, Decimal("5")),
        FirmOrder(0, "tiered", "FOOD", 10, Decimal("3")),
    ]

    # End-to-end market phase + save round-trip + cp3-validate.py
    defs = load_definitions(MARKET_TESTDATA_DIR)
    seller = Firm(
        name="miller",
        firm_type="industrial",
        money=0.0,
        supplies=MappingProxyType({"FOOD": 20}),
        formulas=(),
        sell_offers=(parse_offer("20FOOD@4"),),
    )
    result = evaluate_market_phase(SaveState(firms=(buyer_45, seller)), defs)
    food_res = {sr.symbol: sr for sr in result.supply_results}["FOOD"]
    assert food_res.market_price == Decimal("4")
    assert food_res.units_transferred == 5
    assert dict(result.save_state.firms_by_name["buyer45"].supplies) == {"FOOD": 50}
    assert result.save_state.firms_by_name["buyer45"].money == pytest.approx(80.0)
    assert dict(result.save_state.firms_by_name["miller"].supplies) == {"FOOD": 15}
    assert result.save_state.firms_by_name["miller"].money == pytest.approx(20.0)

    out_path = tmp_path / "max_stock_save.json"
    from cityprog3 import write_save

    write_save(result.save_state, out_path)
    assert load_save(out_path, definitions=defs) == result.save_state
    validated = subprocess.run(
        [
            str(VALIDATE_SCRIPT),
            "-d",
            str(MARKET_TESTDATA_DIR),
            "--save",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr


def test_sell_offer_minimum_stock_limits_firm_orders_and_market_trades(
    tmp_path: Path,
) -> None:
    # 12 FOOD with "10FOOD@4/5" -> can sell at most 7 (keeps at least 5)
    seller_12 = Firm(
        name="seller12",
        firm_type="industrial",
        money=0.0,
        supplies=MappingProxyType({"FOOD": 12}),
        formulas=(),
        sell_offers=(parse_offer("10FOOD@4/5"),),
    )
    assert build_firm_sell_orders([seller_12], [{"FOOD": 12}], "FOOD") == [
        FirmOrder(0, "seller12", "FOOD", 7, Decimal("4")),
    ]

    # Stock already at or below minimum -> no sell order emitted
    seller_5 = Firm(
        name="seller5",
        firm_type="industrial",
        money=0.0,
        supplies=MappingProxyType({"FOOD": 5}),
        formulas=(),
        sell_offers=(parse_offer("10FOOD@4/5"),),
    )
    assert build_firm_sell_orders([seller_5], [{"FOOD": 5}], "FOOD") == []
    assert build_firm_sell_orders([seller_5], [{"FOOD": 3}], "FOOD") == []

    # Unlimited count with minimum ("FOOD@4/5") -> sells all excess above 5
    seller_unlim = Firm(
        name="seller_unlim",
        firm_type="industrial",
        money=0.0,
        supplies=MappingProxyType({"FOOD": 12}),
        formulas=(),
        sell_offers=(parse_offer("FOOD@4/5"),),
    )
    assert build_firm_sell_orders([seller_unlim], [{"FOOD": 12}], "FOOD") == [
        FirmOrder(0, "seller_unlim", "FOOD", 7, Decimal("4")),
    ]

    # Tiered sell offers with decreasing minimums:
    # 30 FOOD + ["10FOOD@3/20", "15FOOD@4/10", "FOOD@6/5"]
    # -> 10@3 (rem 20), 10@4 (rem 10), 5@6 (rem 5, never drops below 5)
    tiered_seller = Firm(
        name="tiered",
        firm_type="industrial",
        money=0.0,
        supplies=MappingProxyType({"FOOD": 30}),
        formulas=(),
        sell_offers=(
            parse_offer("10FOOD@3/20"),
            parse_offer("15FOOD@4/10"),
            parse_offer("FOOD@6/5"),
        ),
    )
    assert build_firm_sell_orders([tiered_seller], [{"FOOD": 30}], "FOOD") == [
        FirmOrder(0, "tiered", "FOOD", 10, Decimal("3")),
        FirmOrder(0, "tiered", "FOOD", 10, Decimal("4")),
        FirmOrder(0, "tiered", "FOOD", 5, Decimal("6")),
    ]
    # If stock starts at 15, first offer (/20) is skipped but later lower minimums still fire
    assert build_firm_sell_orders([tiered_seller], [{"FOOD": 15}], "FOOD") == [
        FirmOrder(0, "tiered", "FOOD", 5, Decimal("4")),
        FirmOrder(0, "tiered", "FOOD", 5, Decimal("6")),
    ]

    # End-to-end market phase + save round-trip + cp3-validate.py
    defs = load_definitions(MARKET_TESTDATA_DIR)
    buyer = Firm(
        name="workers",
        firm_type="workers",
        money=100.0,
        supplies=MappingProxyType({}),
        formulas=(),
        buy_offers=(parse_offer("20FOOD@5"),),
    )
    result = evaluate_market_phase(SaveState(firms=(seller_12, buyer)), defs)
    food_res = {sr.symbol: sr for sr in result.supply_results}["FOOD"]
    # Excess demand (20@5 vs 7@4) clears at buyer price 5 for 7 units
    assert food_res.market_price == Decimal("5")
    assert food_res.units_transferred == 7
    assert dict(result.save_state.firms_by_name["seller12"].supplies) == {"FOOD": 5}
    assert result.save_state.firms_by_name["seller12"].money == pytest.approx(35.0)
    assert dict(result.save_state.firms_by_name["workers"].supplies) == {"FOOD": 7}
    assert result.save_state.firms_by_name["workers"].money == pytest.approx(65.0)

    out_path = tmp_path / "min_stock_save.json"
    from cityprog3 import write_save

    write_save(result.save_state, out_path)
    assert load_save(out_path, definitions=defs) == result.save_state
    validated = subprocess.run(
        [
            str(VALIDATE_SCRIPT),
            "-d",
            str(MARKET_TESTDATA_DIR),
            "--save",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr


def test_market_phase_records_market_section_in_save_file(tmp_path: Path) -> None:
    defs = load_definitions(MARKET_TESTDATA_DIR)
    save = load_save(MARKET_TESTDATA_DIR / "save.json", definitions=defs)
    assert save.market is None

    result = evaluate_market_phase(save, defs)
    market = result.save_state.market
    assert market is not None

    # Active supply types appear in SupplyTypes.json order; inactive POP is omitted
    assert list(market.keys()) == ["LAB", "GRAIN", "FOOD", "I"]

    assert market["GRAIN"] == SupplyMarketRecord(
        symbol="GRAIN",
        market_price=Decimal("2.1"),
        buy_offers=(MarketOfferRecord("miller", 30, Decimal("2.1")),),
        sell_offers=(
            MarketOfferRecord("farm1", 10, Decimal("2")),
            MarketOfferRecord("farm2", 10, Decimal("2")),
        ),
        buys=(MarketActionRecord("miller", 20),),
        sells=(
            MarketActionRecord("farm1", 10),
            MarketActionRecord("farm2", 10),
        ),
    )
    assert market["LAB"].market_price == Decimal("10")
    assert market["LAB"].sells == (MarketActionRecord("workers", 3),)
    assert market["LAB"].buys == (
        MarketActionRecord("farm1", 2),
        MarketActionRecord("farm2", 1),
    )

    # Round-trip through JSON save file preserves top-level 'market' parallel to 'firms'
    out_path = tmp_path / "after_market.json"
    write_save(result.save_state, out_path)
    raw = json.loads(out_path.read_text(encoding="utf-8"))
    assert set(raw.keys()) == {"firms", "market"}
    assert raw["market"]["GRAIN"]["market-price"] == 2.1
    assert raw["market"]["GRAIN"]["buys"] == [{"firm": "miller", "count": 20}]
    assert raw["market"]["GRAIN"]["sells"] == [
        {"firm": "farm1", "count": 10},
        {"firm": "farm2", "count": 10},
    ]

    reloaded = load_save(out_path, definitions=defs)
    assert reloaded == result.save_state

    # Untraded supply with non-overlapping offers is still recorded with market-price null
    no_trade_state = SaveState(
        firms=(
            Firm(
                name="seller",
                firm_type="farm",
                money=0.0,
                supplies=MappingProxyType({"GRAIN": 5}),
                formulas=(),
                sell_offers=(parse_offer("5GRAIN@10"),),
            ),
            Firm(
                name="buyer",
                firm_type="industrial",
                money=50.0,
                supplies=MappingProxyType({}),
                formulas=(),
                buy_offers=(parse_offer("5GRAIN@2"),),
            ),
        )
    )
    no_trade_out = run_market_phase(no_trade_state, defs)
    assert no_trade_out.market is not None
    assert list(no_trade_out.market.keys()) == ["GRAIN"]
    assert no_trade_out.market["GRAIN"].market_price is None
    assert no_trade_out.market["GRAIN"].buy_offers == (
        MarketOfferRecord("buyer", 5, Decimal("2")),
    )
    assert no_trade_out.market["GRAIN"].sell_offers == (
        MarketOfferRecord("seller", 5, Decimal("10")),
    )
    assert no_trade_out.market["GRAIN"].buys == ()
    assert no_trade_out.market["GRAIN"].sells == ()

    # Subsequent production phase preserves the most recent market section
    after_prod = run_production_phase(result.save_state, defs)
    assert after_prod.market == result.save_state.market
