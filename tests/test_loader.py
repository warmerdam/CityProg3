"""Unit and validation tests for CityProg3 definition loaders using tests/testdata."""

from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path

from cityprog3 import (
    Definitions,
    Firm,
    FirmFormula,
    MarketActionRecord,
    MarketOfferRecord,
    Offer,
    ProductionRule,
    SaveState,
    SupplyMarketRecord,
    SupplyType,
    ValidationError,
    find_undefined_firm_types,
    find_undefined_symbols,
    load_definitions,
    load_firm_types,
    load_production_rules,
    load_save,
    load_supply_types,
    parse_firm_formula,
    parse_formula,
    parse_offer,
    validate_rule_firm_types,
    validate_rule_symbols,
    validate_save,
    validate_save_references,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATE_SCRIPT = REPO_ROOT / "scripts" / "cp3-validate.py"


def _load_validate_cli_main():
    spec = importlib.util.spec_from_file_location("cp3_validate", VALIDATE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


main = _load_validate_cli_main()

TESTDATA_DIR = Path(__file__).resolve().parent / "testdata"
VALID_DIR = TESTDATA_DIR / "valid"
UNDEFINED_SYMBOLS_DIR = TESTDATA_DIR / "undefined_symbols"
UNDEFINED_FIRM_TYPES_DIR = TESTDATA_DIR / "undefined_firm_types"
INVALID_DIR = TESTDATA_DIR / "invalid"


class SupplyTypesValidationTests(unittest.TestCase):
    def test_loads_valid_supply_types_fixture(self) -> None:
        result = load_supply_types(VALID_DIR / "SupplyTypes.json")

        self.assertEqual(len(result), 7)
        by_symbol = {st.symbol: st for st in result}
        self.assertEqual(
            by_symbol["POP"],
            SupplyType(
                name="Population",
                symbol="POP",
                description="Ordinary working population.",
            ),
        )
        # Optional description omitted defaults to ""
        self.assertEqual(
            by_symbol["LAB"],
            SupplyType(name="Labor", symbol="LAB", description=""),
        )
        # Empty string description is valid
        self.assertEqual(
            by_symbol["CP"],
            SupplyType(name="Consumer Product", symbol="CP", description=""),
        )

    def test_rejects_malformed_json(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_supply_types(INVALID_DIR / "malformed_json.json")
        self.assertIn("Invalid JSON", str(ctx.exception))

    def test_rejects_non_list_root(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_supply_types(INVALID_DIR / "supply_types_not_list.json")
        self.assertIn("JSON array", str(ctx.exception))

    def test_rejects_non_object_item(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_supply_types(INVALID_DIR / "supply_types_non_object_item.json")
        self.assertIn("expected an object", str(ctx.exception))

    def test_rejects_missing_required_fields_and_unknown_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_supply_types(INVALID_DIR / "supply_types_missing_and_extra_fields.json")
        message = str(ctx.exception)
        self.assertIn("missing required field(s): symbol", message)
        self.assertIn("unexpected field(s): extra", message)

    def test_rejects_invalid_field_types_and_values(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_supply_types(INVALID_DIR / "supply_types_bad_field_values.json")
        self.assertEqual(len(ctx.exception.errors), 6)

    def test_rejects_duplicate_symbols(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_supply_types(INVALID_DIR / "supply_types_duplicate_symbol.json")
        self.assertIn("duplicate symbol 'I'", str(ctx.exception))

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_supply_types(TESTDATA_DIR / "does_not_exist.json")


class FormulaParsingTests(unittest.TestCase):
    def test_valid_multi_term_formula_with_catalyst(self) -> None:
        formula = parse_formula("1POP + 1FOOD + 1CP ==> 1POP + 1LAB")
        self.assertEqual(dict(formula.inputs), {"POP": 1, "FOOD": 1, "CP": 1})
        self.assertEqual(dict(formula.outputs), {"POP": 1, "LAB": 1})
        self.assertEqual(formula.symbols, frozenset({"POP", "FOOD", "CP", "LAB"}))

    def test_valid_non_integral_output_coefficients(self) -> None:
        formula = parse_formula("1POP + 1FOOD ==> 1.1POP + 0.5LAB + .25CP")
        self.assertEqual(dict(formula.inputs), {"POP": 1, "FOOD": 1})
        self.assertEqual(
            dict(formula.outputs),
            {
                "POP": Decimal("1.1"),
                "LAB": Decimal("0.5"),
                "CP": Decimal("0.25"),
            },
        )

    def test_valid_empty_output_formula(self) -> None:
        for text in ["1LAB ==>", "1LAB ==> "]:
            with self.subTest(formula=text):
                formula = parse_formula(text)
                self.assertEqual(dict(formula.inputs), {"LAB": 1})
                self.assertEqual(dict(formula.outputs), {})
                self.assertEqual(formula.symbols, frozenset({"LAB"}))

        multi = parse_formula("1POP + 2FOOD ==>")
        self.assertEqual(dict(multi.inputs), {"POP": 1, "FOOD": 2})
        self.assertEqual(dict(multi.outputs), {})

        for bad in ["1LAB==>", " ==>", "1LAB ==> +"]:
            with self.subTest(bad_formula=bad):
                with self.assertRaises(ValidationError):
                    parse_formula(bad)

    def test_rejects_invalid_decimal_formulas(self) -> None:
        for bad in [
            "1.5POP ==> 1LAB",
            "1POP ==> 0.0LAB",
            "1POP ==> -0.5LAB",
            "1POP ==> 1.LAB",
            "1POP ==> 1.2.3LAB",
        ]:
            with self.subTest(formula=bad):
                with self.assertRaises(ValidationError):
                    parse_formula(bad)

    def test_rejects_non_string_and_empty_formula(self) -> None:
        for bad in [123, None, "", "   "]:
            with self.subTest(formula=bad):
                with self.assertRaises(ValidationError):
                    parse_formula(bad)  # type: ignore[arg-type]


class ProductionRulesValidationTests(unittest.TestCase):
    def test_loads_valid_production_rules_fixture(self) -> None:
        rules = load_production_rules(VALID_DIR / "ProductionRules.json")

        self.assertEqual(len(rules), 4)
        by_name = {rule.name: rule for rule in rules}
        self.assertIsInstance(by_name["regular-labor"], ProductionRule)
        self.assertEqual(
            dict(by_name["regular-labor"].formula.inputs),
            {"POP": 1, "FOOD": 1, "CP": 1},
        )
        self.assertEqual(
            dict(by_name["regular-labor"].formula.outputs),
            {"POP": 1, "LAB": 1},
        )
        self.assertTrue(by_name["regular-labor"].allows_firm_type("workers"))
        self.assertFalse(by_name["regular-labor"].allows_firm_type("farm"))

        self.assertTrue(by_name["mill-grain"].allows_firm_type("industrial"))
        self.assertTrue(by_name["mill-grain"].allows_firm_type("agricultural"))
        self.assertFalse(by_name["mill-grain"].allows_firm_type("workers"))

        # Both ["*"] and "*" allow all firm types
        self.assertTrue(by_name["build-factory"].allows_all_firm_types)
        self.assertTrue(by_name["build-factory"].allows_firm_type("anything"))
        self.assertTrue(by_name["universal-craft"].allows_all_firm_types)
        self.assertTrue(by_name["universal-craft"].allows_firm_type("anything"))

    def test_rejects_malformed_json(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(INVALID_DIR / "malformed_json.json")
        self.assertIn("Invalid JSON", str(ctx.exception))

    def test_rejects_non_list_root(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(INVALID_DIR / "production_rules_not_list.json")
        self.assertIn("JSON array", str(ctx.exception))

    def test_rejects_non_object_item(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(INVALID_DIR / "production_rules_non_object_item.json")
        self.assertIn("expected an object", str(ctx.exception))

    def test_rejects_missing_and_extra_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(
                INVALID_DIR / "production_rules_missing_and_extra_fields.json"
            )
        message = str(ctx.exception)
        self.assertIn("missing required field(s): firm-types, formula", message)
        self.assertIn("unexpected field(s): extra", message)

    def test_rejects_duplicate_rule_names(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(INVALID_DIR / "production_rules_duplicate_name.json")
        self.assertIn("duplicate rule name 'dup-rule'", str(ctx.exception))

    def test_rejects_bad_formulas_fixture(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(INVALID_DIR / "production_rules_bad_formulas.json")
        self.assertEqual(len(ctx.exception.errors), 12)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("Item [0].formula", joined)
        self.assertIn("Item [11].formula", joined)
        self.assertIn("duplicate supply symbol 'POP'", joined)

    def test_rejects_bad_firm_types_fixture(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_production_rules(INVALID_DIR / "production_rules_bad_firm_types.json")
        self.assertEqual(len(ctx.exception.errors), 6)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("must not be empty", joined)
        self.assertIn("duplicate firm type 'farm'", joined)
        self.assertIn("wildcard '*'", joined)

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_production_rules(TESTDATA_DIR / "does_not_exist.json")


class FirmTypesValidationTests(unittest.TestCase):
    def test_loads_valid_firm_types_fixture(self) -> None:
        result = load_firm_types(VALID_DIR / "firm-types.json")
        self.assertEqual(result, ["workers", "industrial", "agricultural", "farm"])

    def test_rejects_malformed_json(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_firm_types(INVALID_DIR / "malformed_json.json")
        self.assertIn("Invalid JSON", str(ctx.exception))

    def test_rejects_non_list_root(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_firm_types(INVALID_DIR / "firm_types_not_list.json")
        self.assertIn("JSON array", str(ctx.exception))

    def test_rejects_bad_items(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_firm_types(INVALID_DIR / "firm_types_bad_items.json")
        self.assertEqual(len(ctx.exception.errors), 5)
        self.assertIn("leading or trailing whitespace", str(ctx.exception))

    def test_rejects_wildcard_entry(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_firm_types(INVALID_DIR / "firm_types_wildcard.json")
        self.assertIn("wildcard '*'", str(ctx.exception))

    def test_rejects_duplicate_firm_types(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_firm_types(INVALID_DIR / "firm_types_duplicate.json")
        self.assertIn("duplicate firm type 'workers'", str(ctx.exception))

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_firm_types(TESTDATA_DIR / "does_not_exist.json")


class SaveFileValidationTests(unittest.TestCase):
    def test_loads_valid_save_fixture_and_validates_references(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)
        save_state = load_save(VALID_DIR / "save.json", definitions=defs)

        self.assertIsInstance(save_state, SaveState)
        self.assertEqual(len(save_state.firms), 3)

        workers = save_state.firms_by_name["workers"]
        self.assertIsInstance(workers, Firm)
        self.assertEqual(workers.firm_type, "workers")
        self.assertEqual(workers.money, 100.0)
        self.assertEqual(dict(workers.supplies), {"POP": 25, "CP": 100, "FOOD": 100})
        self.assertEqual(workers.formulas, ("regular-labor", "universal-craft"))
        self.assertEqual(
            workers.sell_offers,
            (
                Offer(raw="15LAB@10", count=15, symbol="LAB", price=Decimal("10")),
                Offer(raw="LAB@12.5", count=None, symbol="LAB", price=Decimal("12.5")),
            ),
        )
        self.assertFalse(workers.sell_offers[0].is_unlimited)
        self.assertTrue(workers.sell_offers[1].is_unlimited)
        self.assertEqual(
            workers.buy_offers,
            (
                Offer(raw="15FOOD@4", count=15, symbol="FOOD", price=Decimal("4")),
                Offer(raw="CP@.5", count=None, symbol="CP", price=Decimal("0.5")),
            ),
        )
        self.assertTrue(workers.buy_offers[1].is_unlimited)

        mill_co = save_state.firms_by_name["mill-co"]
        self.assertEqual(
            mill_co.sell_offers,
            (Offer(raw="30FOOD@3.25", count=30, symbol="FOOD", price=Decimal("3.25")),),
        )
        self.assertEqual(mill_co.buy_offers, ())

        empty_farm = save_state.firms_by_name["empty-farm"]
        self.assertEqual(empty_farm.money, 0.0)
        self.assertEqual(dict(empty_farm.supplies), {})
        self.assertEqual(empty_farm.formulas, ())
        self.assertEqual(empty_farm.buy_offers, ())
        self.assertEqual(empty_farm.sell_offers, ())

    def test_rejects_malformed_json(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "malformed_json.json")
        self.assertIn("Invalid JSON", str(ctx.exception))

    def test_rejects_non_object_root(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_not_object.json")
        self.assertIn("JSON object", str(ctx.exception))

    def test_rejects_missing_and_extra_root_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_missing_and_extra_root_fields.json")
        message = str(ctx.exception)
        self.assertIn("missing required field(s): firms", message)
        self.assertIn("unexpected field(s): name", message)

    def test_rejects_firms_not_list(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_firms_not_list.json")
        self.assertIn("firms: must be a list", str(ctx.exception))

    def test_rejects_bad_firm_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_bad_firm_fields.json")
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("firms[0]: expected an object", joined)
        self.assertIn("missing required field(s): firm-type, formulas, money, supplies", joined)
        self.assertIn("unexpected field(s): extra", joined)
        self.assertIn("wildcard '*'", joined)
        self.assertIn("firms[2].money: must be a floating point number", joined)
        self.assertIn("duplicate firm name 'bad-values'", joined)
        self.assertIn("leading or trailing whitespace", joined)

    def test_rejects_bad_supplies_and_formulas(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_bad_supplies_and_formulas.json")
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("supplies[0]: expected an object", joined)
        self.assertIn("missing required field(s): count", joined)
        self.assertIn("unexpected field(s): extra", joined)
        self.assertIn("'1BAD'", joined)
        self.assertIn("must be an integer, got float", joined)
        self.assertIn("must be an integer, got bool", joined)
        self.assertIn("must be a non-negative integer", joined)
        self.assertIn("duplicate supply symbol 'GRAIN'", joined)
        self.assertIn("formulas[0]: must be a string", joined)
        self.assertIn("formulas[1]: must be a non-empty string", joined)

    def test_parse_firm_formula_valid_and_invalid(self) -> None:
        self.assertEqual(
            parse_firm_formula("grow-grain"),
            FirmFormula(raw="grow-grain", name="grow-grain", max_iterations=None),
        )
        self.assertEqual(
            parse_firm_formula("grow-grain*2"),
            FirmFormula(raw="grow-grain*2", name="grow-grain", max_iterations=2),
        )
        for bad in [
            "",
            "   ",
            " grow-grain",
            "grow-grain*",
            "grow-grain*0",
            "grow-grain*-2",
            "grow-grain*1.5",
            "grow-grain*abc",
            "*2",
            "grow-grain*2*3",
            "grow-grain *2",
            "grow-grain* 2",
        ]:
            with self.subTest(formula=bad):
                with self.assertRaises(ValidationError):
                    parse_firm_formula(bad)

    def test_rejects_bad_formula_limits_fixture(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_bad_formula_limits.json")
        self.assertEqual(len(ctx.exception.errors), 8)

    def test_validates_formula_with_max_iterations_against_definitions(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)
        valid_save = validate_save(
            {
                "firms": [
                    {
                        "name": "workers",
                        "firm-type": "workers",
                        "money": 10.0,
                        "supplies": [],
                        "formulas": ["regular-labor*2", "universal-craft*5"],
                    }
                ]
            }
        )
        validate_save_references(valid_save, defs)

        bad_save = validate_save(
            {
                "firms": [
                    {
                        "name": "farm1",
                        "firm-type": "farm",
                        "money": 10.0,
                        "supplies": [],
                        "formulas": ["unknown-rule*2", "mill-grain*1"],
                    }
                ]
            }
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_save_references(bad_save, defs)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("undefined formula 'unknown-rule'", joined)
        self.assertIn("formula 'mill-grain' is not allowed for this firm type", joined)

    def test_rejects_undefined_references_and_disallowed_formula(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)
        # Schema alone is valid
        save_state = load_save(INVALID_DIR / "save_bad_references.json")
        self.assertEqual(len(save_state.firms), 2)

        # Cross-reference validation catches all 4 issues
        with self.assertRaises(ValidationError) as ctx:
            validate_save_references(save_state, defs)
        joined = "\n".join(ctx.exception.errors)
        self.assertEqual(len(ctx.exception.errors), 4)
        self.assertIn("undefined firm-type 'spaceport'", joined)
        self.assertIn("undefined supply symbol 'IRON'", joined)
        self.assertIn("undefined formula 'teleport-goods'", joined)
        self.assertIn("formula 'mill-grain' is not allowed for this firm type", joined)

        with self.assertRaises(ValidationError):
            load_save(INVALID_DIR / "save_bad_references.json", definitions=defs)

    def test_parse_offer_valid_and_invalid(self) -> None:
        self.assertEqual(
            parse_offer("5LAB@10"),
            Offer(raw="5LAB@10", count=5, symbol="LAB", price=Decimal("10")),
        )
        self.assertEqual(
            parse_offer("30GRAIN@2.1"),
            Offer(raw="30GRAIN@2.1", count=30, symbol="GRAIN", price=Decimal("2.1")),
        )
        unlimited = parse_offer("LAB@12")
        self.assertEqual(
            unlimited,
            Offer(raw="LAB@12", count=None, symbol="LAB", price=Decimal("12")),
        )
        self.assertTrue(unlimited.is_unlimited)
        self.assertEqual(
            parse_offer("GRAIN@3.5"),
            Offer(raw="GRAIN@3.5", count=None, symbol="GRAIN", price=Decimal("3.5")),
        )
        self.assertEqual(
            parse_offer("10FOOD@5/50"),
            Offer(
                raw="10FOOD@5/50",
                count=10,
                symbol="FOOD",
                price=Decimal("5"),
                stock_limit=50,
            ),
        )
        self.assertEqual(
            parse_offer("FOOD@2.5/50"),
            Offer(
                raw="FOOD@2.5/50",
                count=None,
                symbol="FOOD",
                price=Decimal("2.5"),
                stock_limit=50,
            ),
        )
        self.assertEqual(
            parse_offer("10FOOD@5/0", allow_zero_limit=True),
            Offer(
                raw="10FOOD@5/0",
                count=10,
                symbol="FOOD",
                price=Decimal("5"),
                stock_limit=0,
            ),
        )
        for bad in [
            "",
            "   ",
            "@12",
            "5@12",
            "0LAB@10",
            "-1LAB@10",
            "1.5LAB@10",
            "5LAB@0",
            "LAB@0",
            "5LAB@0.0",
            "5LAB@-2.5",
            "5LAB@10.",
            "5LAB@abc",
            "5LAB10",
            "5 LAB@10",
            "10FOOD@5/",
            "10FOOD@5/0",
            "10FOOD@5/-5",
            "10FOOD@5/50.5",
            "10FOOD@5/abc",
            "10FOOD@5/50/60",
        ]:
            with self.subTest(offer=bad):
                with self.assertRaises(ValidationError):
                    parse_offer(bad)

    def test_rejects_bad_offer_stock_limits_fixture(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_bad_buy_offer_max_stock.json")
        self.assertEqual(len(ctx.exception.errors), 10)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("must have a positive integer max stock", joined)
        self.assertIn("sell-offers[0]:", joined)
        self.assertIn("sell-offers[3]:", joined)

    def test_validates_buy_and_sell_offer_stock_limit_references(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)
        valid_save = validate_save(
            {
                "firms": [
                    {
                        "name": "workers",
                        "firm-type": "workers",
                        "money": 100.0,
                        "supplies": [{"symbol": "FOOD", "count": 45}],
                        "buy-offers": ["10FOOD@5/50", "CP@2/100"],
                        "sell-offers": ["10FOOD@6/20", "LAB@12/0", "FOOD@7/5"],
                        "formulas": [],
                    }
                ]
            }
        )
        validate_save_references(valid_save, defs)
        workers = valid_save.firms_by_name["workers"]
        self.assertEqual(workers.sell_offers[0].stock_limit, 20)
        self.assertEqual(workers.sell_offers[1].stock_limit, 0)
        self.assertEqual(workers.sell_offers[2].count, None)
        self.assertEqual(workers.sell_offers[2].stock_limit, 5)

        bad_save = validate_save(
            {
                "firms": [
                    {
                        "name": "workers",
                        "firm-type": "workers",
                        "money": 100.0,
                        "supplies": [],
                        "buy-offers": ["10IRON@5/50"],
                        "sell-offers": ["5GOLD@10/2"],
                        "formulas": [],
                    }
                ]
            }
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_save_references(bad_save, defs)
        joined = str(ctx.exception)
        self.assertIn("undefined supply symbol 'IRON'", joined)
        self.assertIn("undefined supply symbol 'GOLD'", joined)

    def test_rejects_bad_offers_fixture(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_bad_offers.json")
        self.assertEqual(len(ctx.exception.errors), 14)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("firms[0].buy-offers: must be a list", joined)
        self.assertIn("firms[0].sell-offers: must be a list", joined)
        self.assertIn("buy-offers[1]: offer '@12'", joined)
        self.assertIn("buy-offers[3]: offer '0LAB@10' must have a positive integer count", joined)
        self.assertIn("sell-offers[0]: offer '5LAB@0' must have a positive decimal price", joined)
        self.assertIn("sell-offers[1]: offer '5LAB@0.0' must have a positive decimal price", joined)

    def test_rejects_undefined_offer_supply_symbols(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)
        save_state = load_save(INVALID_DIR / "save_bad_offer_references.json")
        self.assertEqual(len(save_state.firms), 1)

        with self.assertRaises(ValidationError) as ctx:
            validate_save_references(save_state, defs)
        self.assertEqual(len(ctx.exception.errors), 2)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("undefined supply symbol 'IRON' in buy-offer '5IRON@10'", joined)
        self.assertIn("undefined supply symbol 'GOLD' in sell-offer '3GOLD@25.5'", joined)

        with self.assertRaises(ValidationError):
            load_save(INVALID_DIR / "save_bad_offer_references.json", definitions=defs)

    def test_rejects_bad_market_section_fixture(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            load_save(INVALID_DIR / "save_bad_market_section.json")
        joined = "\n".join(ctx.exception.errors)
        self.assertIn("market.1BAD: supply key '1BAD'", joined)
        self.assertIn("market.LAB: unexpected field(s): extra", joined)
        self.assertIn("market.LAB.market-price: must be a finite positive number or null", joined)
        self.assertIn("unknown firm 'ghost'", joined)
        self.assertIn("market.LAB.buy-offers[0].count: must be a positive integer", joined)
        self.assertIn("market.LAB.buy-offers[0].price: must be a finite positive number", joined)
        self.assertIn("market.LAB.sell-offers: must be a list", joined)
        self.assertIn("market.LAB.buys[0].count: must be an integer", joined)
        self.assertIn("market.FOOD: buys and sells must be empty when market-price is null", joined)
        self.assertIn("market.FOOD: total bought units (2) does not equal total sold units (1)", joined)

    def test_validates_market_section_references(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)
        valid_save = validate_save(
            {
                "firms": [
                    {
                        "name": "workers",
                        "firm-type": "workers",
                        "money": 100.0,
                        "supplies": [],
                        "formulas": [],
                    }
                ],
                "market": {
                    "LAB": {
                        "market-price": 10.0,
                        "buy-offers": [{"firm": "workers", "count": 2, "price": 10.0}],
                        "sell-offers": [{"firm": "workers", "count": 2, "price": 10.0}],
                        "buys": [{"firm": "workers", "count": 2}],
                        "sells": [{"firm": "workers", "count": 2}],
                    },
                    "FOOD": {
                        "market-price": None,
                        "buy-offers": [{"firm": "workers", "count": 5, "price": 3.0}],
                        "sell-offers": [],
                        "buys": [],
                        "sells": [],
                    },
                },
            }
        )
        validate_save_references(valid_save, defs)
        assert valid_save.market is not None
        self.assertEqual(
            valid_save.market["LAB"],
            SupplyMarketRecord(
                symbol="LAB",
                market_price=Decimal("10.0"),
                buy_offers=(MarketOfferRecord("workers", 2, Decimal("10.0")),),
                sell_offers=(MarketOfferRecord("workers", 2, Decimal("10.0")),),
                buys=(MarketActionRecord("workers", 2),),
                sells=(MarketActionRecord("workers", 2),),
            ),
        )
        self.assertIsNone(valid_save.market["FOOD"].market_price)

        bad_supply_save = validate_save(
            {
                "firms": [
                    {
                        "name": "workers",
                        "firm-type": "workers",
                        "money": 100.0,
                        "supplies": [],
                        "formulas": [],
                    }
                ],
                "market": {
                    "UNOBTAINIUM": {
                        "market-price": None,
                        "buy-offers": [],
                        "sell-offers": [],
                        "buys": [],
                        "sells": [],
                    }
                },
            }
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_save_references(bad_supply_save, defs)
        self.assertIn("undefined supply symbol 'UNOBTAINIUM'", str(ctx.exception))

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_save(TESTDATA_DIR / "does_not_exist.json")


class CrossReferenceAndCLITests(unittest.TestCase):
    def test_load_definitions_valid_fixture_directory(self) -> None:
        defs = load_definitions(VALID_DIR, check_references=True)

        self.assertIsInstance(defs, Definitions)
        self.assertEqual(len(defs.supply_types), 7)
        self.assertEqual(len(defs.production_rules), 4)
        self.assertEqual(defs.firm_types, ("workers", "industrial", "agricultural", "farm"))
        self.assertIn("POP", defs.supply_types_by_symbol)
        self.assertIn("regular-labor", defs.production_rules_by_name)

    def test_load_definitions_catches_undefined_symbols_fixture(self) -> None:
        defs = load_definitions(UNDEFINED_SYMBOLS_DIR, check_references=False)
        undefined = find_undefined_symbols(defs.production_rules, defs.supply_types)
        self.assertEqual(
            undefined,
            {
                "I": ["mine-iron"],
                "MINE": ["mine-iron"],
                "S": ["build-factory"],
            },
        )

        with self.assertRaises(ValidationError) as ctx:
            validate_rule_symbols(defs.production_rules, defs.supply_types)
        self.assertIn("'I'", str(ctx.exception))
        self.assertIn("'MINE'", str(ctx.exception))
        self.assertIn("'S'", str(ctx.exception))

        with self.assertRaises(ValidationError):
            load_definitions(UNDEFINED_SYMBOLS_DIR, check_references=True)

    def test_load_definitions_catches_undefined_firm_types_and_allows_wildcard(self) -> None:
        defs = load_definitions(UNDEFINED_FIRM_TYPES_DIR, check_references=False)
        undefined = find_undefined_firm_types(defs.production_rules, defs.firm_types)
        self.assertEqual(
            undefined,
            {
                "farm": ["farm-rule"],
                "industrial": ["mixed-unknown-rule"],
                "spaceport": ["mixed-unknown-rule"],
            },
        )
        # '*' rules ("wildcard-list-rule" and "wildcard-str-rule") must not be flagged
        self.assertNotIn("*", undefined)

        with self.assertRaises(ValidationError) as ctx:
            validate_rule_firm_types(defs.production_rules, defs.firm_types)
        self.assertIn("'farm'", str(ctx.exception))
        self.assertIn("'industrial'", str(ctx.exception))
        self.assertIn("'spaceport'", str(ctx.exception))

        with self.assertRaises(ValidationError) as ctx2:
            load_definitions(UNDEFINED_FIRM_TYPES_DIR, check_references=True)
        self.assertIn("Undefined firm type 'farm'", str(ctx2.exception))

    def test_cli_succeeds_on_valid_testdata(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc = main([str(VALID_DIR)])
        self.assertEqual(rc, 0)
        out = stdout.getvalue()
        self.assertIn("7 supply types", out)
        self.assertIn("4 firm types", out)
        self.assertIn("4 production rules", out)
        self.assertIn("all production rule supply symbols are defined", out)
        self.assertIn("all production rule firm types are defined", out)
        self.assertEqual(stderr.getvalue(), "")

    def test_cli_on_undefined_symbols_testdata(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc_schema_only = main([str(UNDEFINED_SYMBOLS_DIR), "--no-check-references"])
        self.assertEqual(rc_schema_only, 0)
        self.assertEqual(stderr.getvalue(), "")

        stdout2 = io.StringIO()
        stderr2 = io.StringIO()
        with redirect_stdout(stdout2), redirect_stderr(stderr2):
            rc_with_refs = main([str(UNDEFINED_SYMBOLS_DIR)])
        self.assertEqual(rc_with_refs, 1)
        self.assertIn("Undefined supply symbol", stderr2.getvalue())

    def test_cli_on_undefined_firm_types_testdata(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc_schema_only = main([str(UNDEFINED_FIRM_TYPES_DIR), "--no-check-references"])
        self.assertEqual(rc_schema_only, 0)
        self.assertEqual(stderr.getvalue(), "")

        stdout2 = io.StringIO()
        stderr2 = io.StringIO()
        with redirect_stdout(stdout2), redirect_stderr(stderr2):
            rc_with_refs = main([str(UNDEFINED_FIRM_TYPES_DIR)])
        self.assertEqual(rc_with_refs, 1)
        self.assertIn("Undefined firm type", stderr2.getvalue())

    def test_cli_fails_on_invalid_schema_testdata(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc = main([str(INVALID_DIR / "bad_dir")])
        self.assertEqual(rc, 1)
        err = stderr.getvalue()
        self.assertIn("SupplyTypes.json", err)
        self.assertIn("firm-types.json", err)
        self.assertIn("ProductionRules.json", err)

    def test_validate_script_is_executable_and_runs_directly(self) -> None:
        self.assertTrue(os.access(VALIDATE_SCRIPT, os.X_OK))
        completed = subprocess.run(
            [str(VALIDATE_SCRIPT), str(VALID_DIR), "--save", str(VALID_DIR / "save.json")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, msg=completed.stderr)
        self.assertIn("7 supply types", completed.stdout)
        self.assertIn("4 firm types", completed.stdout)
        self.assertIn("4 production rules", completed.stdout)
        self.assertIn("3 firms", completed.stdout)
        self.assertIn("references match definitions", completed.stdout)

    def test_cli_save_validation_flags_and_errors(self) -> None:
        # Valid save via -d and -s
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc = main(["-d", str(VALID_DIR), "-s", str(VALID_DIR / "save.json")])
        self.assertEqual(rc, 0)
        self.assertIn("3 firms", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

        # Valid save passed as positional .json target with -d
        stdout_pos = io.StringIO()
        stderr_pos = io.StringIO()
        with redirect_stdout(stdout_pos), redirect_stderr(stderr_pos):
            rc_pos = main(["-d", str(VALID_DIR), str(VALID_DIR / "save.json")])
        self.assertEqual(rc_pos, 0)
        self.assertIn("references match definitions", stdout_pos.getvalue())
        self.assertEqual(stderr_pos.getvalue(), "")

        # Bad references: fails normally, passes with --no-check-references
        stdout_ref = io.StringIO()
        stderr_ref = io.StringIO()
        with redirect_stdout(stdout_ref), redirect_stderr(stderr_ref):
            rc_ref = main(
                [str(VALID_DIR), "--save", str(INVALID_DIR / "save_bad_references.json")]
            )
        self.assertEqual(rc_ref, 1)
        err = stderr_ref.getvalue()
        self.assertIn("undefined firm-type 'spaceport'", err)
        self.assertIn("undefined supply symbol 'IRON'", err)
        self.assertIn("undefined formula 'teleport-goods'", err)
        self.assertIn("not allowed for this firm type", err)

        stdout_noref = io.StringIO()
        stderr_noref = io.StringIO()
        with redirect_stdout(stdout_noref), redirect_stderr(stderr_noref):
            rc_noref = main(
                [
                    str(VALID_DIR),
                    "--save",
                    str(INVALID_DIR / "save_bad_references.json"),
                    "--no-check-references",
                ]
            )
        self.assertEqual(rc_noref, 0)
        self.assertEqual(stderr_noref.getvalue(), "")

        # Invalid save schema fails even with --no-check-references
        stdout_bad = io.StringIO()
        stderr_bad = io.StringIO()
        with redirect_stdout(stdout_bad), redirect_stderr(stderr_bad):
            rc_bad = main(
                [
                    str(VALID_DIR),
                    "--save",
                    str(INVALID_DIR / "save_bad_firm_fields.json"),
                    "--no-check-references",
                ]
            )
        self.assertEqual(rc_bad, 1)
        self.assertIn("save_bad_firm_fields.json", stderr_bad.getvalue())


if __name__ == "__main__":
    unittest.main()
