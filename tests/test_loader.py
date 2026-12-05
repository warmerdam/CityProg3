"""Unit and integration tests for CityProg3 definition loaders and validators."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from src import (
    Definitions,
    ProductionRule,
    SupplyType,
    ValidationError,
    find_undefined_symbols,
    load_definitions,
    load_production_rules,
    load_supply_types,
    parse_formula,
    validate_production_rules,
    validate_rule_symbols,
    validate_supply_types,
)
from src.loader import main

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_DIR = REPO_ROOT / "definitions"


class SupplyTypesValidationTests(unittest.TestCase):
    def test_valid_supply_types_with_and_without_description(self) -> None:
        data = [
            {"name": "Population", "description": "Working people.", "symbol": "POP"},
            {"name": "Consumer Product", "description": "", "symbol": "CP"},
            {"name": "Labor", "symbol": "LAB"},
        ]

        result = validate_supply_types(data)

        self.assertEqual(
            result,
            [
                SupplyType(name="Population", symbol="POP", description="Working people."),
                SupplyType(name="Consumer Product", symbol="CP", description=""),
                SupplyType(name="Labor", symbol="LAB", description=""),
            ],
        )

    def test_rejects_non_list_root(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_supply_types({"name": "Pop", "symbol": "POP"})
        self.assertIn("JSON array", str(ctx.exception))

    def test_rejects_non_object_item(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_supply_types(["POP"])
        self.assertIn("expected an object", str(ctx.exception))

    def test_rejects_missing_required_fields_and_unknown_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_supply_types([{"name": "Population", "extra": 1}])
        message = str(ctx.exception)
        self.assertIn("missing required field(s): symbol", message)
        self.assertIn("unexpected field(s): extra", message)

    def test_rejects_invalid_field_types_and_values(self) -> None:
        data = [
            {"name": "   ", "description": 123, "symbol": "1BAD"},
            {"name": 42, "description": None, "symbol": "HAS SPACE"},
        ]
        with self.assertRaises(ValidationError) as ctx:
            validate_supply_types(data)
        self.assertEqual(len(ctx.exception.errors), 6)

    def test_rejects_duplicate_symbols(self) -> None:
        data = [
            {"name": "Iron", "symbol": "I"},
            {"name": "Iodine", "symbol": "I"},
        ]
        with self.assertRaises(ValidationError) as ctx:
            validate_supply_types(data)
        self.assertIn("duplicate symbol 'I'", str(ctx.exception))


class FormulaParsingTests(unittest.TestCase):
    def test_valid_multi_term_formula_with_catalyst(self) -> None:
        formula = parse_formula("1POP + 1FOOD + 1CP ==> 1POP + 1LAB")
        self.assertEqual(dict(formula.inputs), {"POP": 1, "FOOD": 1, "CP": 1})
        self.assertEqual(dict(formula.outputs), {"POP": 1, "LAB": 1})
        self.assertEqual(formula.symbols, frozenset({"POP", "FOOD", "CP", "LAB"}))

    def test_rejects_missing_or_malformed_separator(self) -> None:
        for bad in [
            "",
            "   ",
            "1POP + 1FOOD",
            "1POP==>1LAB",
            "1POP ==> 1LAB ==> 1FOOD",
        ]:
            with self.subTest(formula=bad):
                with self.assertRaises(ValidationError):
                    parse_formula(bad)

    def test_rejects_empty_sides_or_terms(self) -> None:
        for bad in [
            " ==> 1LAB",
            "1POP ==> ",
            "1POP +  ==> 1LAB",
            "+ 1POP ==> 1LAB",
            "1POP ==> 1LAB + ",
        ]:
            with self.subTest(formula=bad):
                with self.assertRaises(ValidationError):
                    parse_formula(bad)

    def test_rejects_invalid_counts_and_terms(self) -> None:
        for bad in [
            "POP ==> 1LAB",
            "0POP ==> 1LAB",
            "-1POP ==> 1LAB",
            "1.5POP ==> 1LAB",
            "1 POP ==> 1LAB",
            "1POP ==> 0LAB",
        ]:
            with self.subTest(formula=bad):
                with self.assertRaises(ValidationError):
                    parse_formula(bad)

    def test_rejects_duplicate_symbol_on_same_side(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            parse_formula("1POP + 2POP ==> 1LAB")
        self.assertIn("duplicate supply symbol 'POP'", str(ctx.exception))


class ProductionRulesValidationTests(unittest.TestCase):
    def test_valid_rules_with_list_and_wildcard_firm_types(self) -> None:
        data = [
            {
                "name": "regular-labor",
                "formula": "1POP + 1FOOD ==> 1POP + 1LAB",
                "firm-types": ["workers"],
            },
            {
                "name": "build-factory",
                "formula": "3LAB + 2S ==> 1FT",
                "firm-types": ["*"],
            },
            {
                "name": "universal-rule",
                "formula": "1LAB ==> 1CP",
                "firm-types": "*",
            },
        ]

        rules = validate_production_rules(data)

        self.assertEqual(len(rules), 3)
        self.assertIsInstance(rules[0], ProductionRule)
        self.assertTrue(rules[0].allows_firm_type("workers"))
        self.assertFalse(rules[0].allows_firm_type("farm"))
        self.assertTrue(rules[1].allows_all_firm_types)
        self.assertTrue(rules[1].allows_firm_type("anything"))
        self.assertTrue(rules[2].allows_all_firm_types)

    def test_rejects_non_list_root_and_non_object_items(self) -> None:
        with self.assertRaises(ValidationError):
            validate_production_rules({})
        with self.assertRaises(ValidationError):
            validate_production_rules([123])

    def test_rejects_missing_and_extra_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_production_rules([{"name": "r1", "extra": True}])
        message = str(ctx.exception)
        self.assertIn("missing required field(s): firm-types, formula", message)
        self.assertIn("unexpected field(s): extra", message)

    def test_rejects_duplicate_rule_names(self) -> None:
        data = [
            {"name": "dup", "formula": "1A ==> 1B", "firm-types": ["farm"]},
            {"name": "dup", "formula": "1B ==> 1C", "firm-types": ["farm"]},
        ]
        with self.assertRaises(ValidationError) as ctx:
            validate_production_rules(data)
        self.assertIn("duplicate rule name 'dup'", str(ctx.exception))

    def test_rejects_invalid_firm_types(self) -> None:
        bad_firm_types = [
            [],
            "farm",
            [123],
            [""],
            ["farm", "farm"],
            ["*", "farm"],
        ]
        for value in bad_firm_types:
            with self.subTest(firm_types=value):
                with self.assertRaises(ValidationError):
                    validate_production_rules(
                        [
                            {
                                "name": "test-rule",
                                "formula": "1A ==> 1B",
                                "firm-types": value,
                            }
                        ]
                    )


class CrossReferenceAndFileLoaderTests(unittest.TestCase):
    def test_load_definitions_succeeds_when_all_symbols_defined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "SupplyTypes.json").write_text(
                json.dumps(
                    [
                        {"name": "Labor", "symbol": "LAB"},
                        {"name": "Steel", "symbol": "S"},
                        {"name": "Factory", "symbol": "FT"},
                    ]
                ),
                encoding="utf-8",
            )
            (tmp_dir / "ProductionRules.json").write_text(
                json.dumps(
                    [
                        {
                            "name": "build-factory",
                            "formula": "3LAB + 2S ==> 1FT",
                            "firm-types": ["*"],
                        }
                    ]
                ),
                encoding="utf-8",
            )

            defs = load_definitions(tmp_dir, check_references=True)

            self.assertIsInstance(defs, Definitions)
            self.assertEqual(set(defs.supply_types_by_symbol.keys()), {"LAB", "S", "FT"})
            self.assertIn("build-factory", defs.production_rules_by_name)

    def test_validate_rule_symbols_reports_undefined_symbols(self) -> None:
        supplies = validate_supply_types([{"name": "Labor", "symbol": "LAB"}])
        rules = validate_production_rules(
            [{"name": "make-steel", "formula": "1LAB + 1I ==> 1S", "firm-types": ["industrial"]}]
        )

        undefined = find_undefined_symbols(rules, supplies)
        self.assertEqual(undefined, {"I": ["make-steel"], "S": ["make-steel"]})

        with self.assertRaises(ValidationError) as ctx:
            validate_rule_symbols(rules, supplies)
        self.assertIn("'I'", str(ctx.exception))
        self.assertIn("'S'", str(ctx.exception))

    def test_invalid_json_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_file = Path(tmp) / "SupplyTypes.json"
            bad_file.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(ValidationError) as ctx:
                load_supply_types(bad_file)
            self.assertIn("Invalid JSON", str(ctx.exception))

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_production_rules(Path("/nonexistent/ProductionRules.json"))


class ExampleDefinitionsIntegrationTests(unittest.TestCase):
    def test_example_supply_types_matches_readme_schema(self) -> None:
        supply_types = load_supply_types(DEFINITIONS_DIR / "SupplyTypes.json")
        self.assertEqual(len(supply_types), 10)
        symbols = {st.symbol for st in supply_types}
        self.assertEqual(
            symbols,
            {"POP", "LAB", "FOOD", "GRAIN", "CP", "DAM", "FT", "FN", "M", "E"},
        )

    def test_example_production_rules_matches_readme_schema(self) -> None:
        rules = load_production_rules(DEFINITIONS_DIR / "ProductionRules.json")
        self.assertEqual(len(rules), 11)
        by_name = {r.name: r for r in rules}
        self.assertEqual(
            dict(by_name["regular-labor"].formula.inputs),
            {"POP": 1, "FOOD": 1, "CP": 1},
        )
        self.assertEqual(
            dict(by_name["regular-labor"].formula.outputs),
            {"POP": 1, "LAB": 1},
        )
        self.assertTrue(by_name["build-factory"].allows_all_firm_types)

    """
    def test_example_definitions_cross_reference_identifies_missing_symbols(self) -> None:
        defs = load_definitions(DEFINITIONS_DIR, check_references=False)
        undefined = find_undefined_symbols(defs.production_rules, defs.supply_types)
        self.assertEqual(
            undefined,
            {
                "I": ["mine-iron", "smelt-steel"],
                "LANDA": ["grow-grain"],
                "MINE": ["mine-iron"],
                "S": [
                    "build-dam",
                    "build-factory",
                    "build-foundary",
                    "make-consumer-products",
                    "make-machine",
                    "smelt-steel",
                ],
            },
        )
    """

    def test_cli_on_example_definitions(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc_schema_only = main([str(DEFINITIONS_DIR), "--no-check-references"])
        self.assertEqual(rc_schema_only, 0)
        self.assertIn("10 supply types", stdout.getvalue())
        self.assertIn("11 production rules", stdout.getvalue())

        stdout2 = io.StringIO()
        stderr2 = io.StringIO()
        with redirect_stdout(stdout2), redirect_stderr(stderr2):
            rc_with_refs = main([str(DEFINITIONS_DIR)])
        self.assertEqual(rc_with_refs, 1)
        self.assertIn("Undefined supply symbol", stderr2.getvalue())


if __name__ == "__main__":
    unittest.main()
