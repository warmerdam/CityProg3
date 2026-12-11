"""Pytest suite for CityProg3 production phase evaluation and cp3-production.py CLI."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import random
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

import pytest

from cityprog3 import (
    Firm,
    SaveState,
    ValidationError,
    evaluate_firm_production,
    load_definitions,
    load_save,
    round_output_count,
    run_production_phase,
    seed_from_file,
    validate_save,
    validate_save_references,
    write_save,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_SCRIPT = REPO_ROOT / "scripts" / "cp3-production.py"
VALIDATE_SCRIPT = REPO_ROOT / "scripts" / "cp3-validate.py"
TESTDATA_DIR = Path(__file__).resolve().parent / "testdata"
PRODUCTION_TESTDATA_DIR = TESTDATA_DIR / "production"
FRACTIONAL_TESTDATA_DIR = TESTDATA_DIR / "production_fractional"
INVALID_TESTDATA_DIR = TESTDATA_DIR / "invalid"


def _load_production_cli_main():
    spec = importlib.util.spec_from_file_location("cp3_production", PRODUCTION_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


production_main = _load_production_cli_main()


def test_readme_example_production_phase() -> None:
    """Verify the exact example from README.md: 1FT, 6LAB, 4S -> 1FT, 3LAB, 3S, 30CP."""
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    save = load_save(PRODUCTION_TESTDATA_DIR / "save.json", definitions=defs)

    updated_firm, executions = evaluate_firm_production(
        save.firms_by_name["readme-example"], defs
    )

    assert executions == [("make-consumer-products", 1)]
    assert dict(updated_firm.supplies) == {
        "FT": 1,
        "LAB": 3,
        "S": 3,
        "CP": 30,
    }
    assert updated_firm.money == 10.0
    assert updated_firm.formulas == ("make-consumer-products",)


def test_run_production_phase_all_firms_scenarios() -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    save = load_save(PRODUCTION_TESTDATA_DIR / "save.json", definitions=defs)

    updated = run_production_phase(save, defs)
    firms = updated.firms_by_name

    # Limited to 2 iterations by M (2M, 5LAB, 3LANDA -> 2M, 3LAB, 3LANDA, 30GRAIN)
    assert dict(firms["multi-iteration-farm"].supplies) == {
        "M": 2,
        "LAB": 3,
        "LANDA": 3,
        "GRAIN": 30,
    }

    # LAB is completely consumed to 0 and omitted from supplies
    assert dict(firms["consumed-to-zero-farm"].supplies) == {
        "LANDA": 3,
        "M": 1,
        "GRAIN": 15,
    }

    # build-factory produces 1FT into output store; make-consumer-products cannot reuse it in same phase
    assert dict(firms["no-reuse-within-phase"].supplies) == {
        "LAB": 3,
        "S": 1,
        "FT": 1,
    }

    # make-consumer-products consumes 1FT, 1S, 3LAB (leaving 1FT, 1LAB, 60GRAIN),
    # then mill-grain runs once consuming 1FT, 1LAB, 30GRAIN -> outputs merged at end
    assert dict(firms["shared-inputs-ordered"].supplies) == {
        "GRAIN": 30,
        "FT": 2,
        "CP": 30,
        "FOOD": 30,
    }

    # Missing CP means regular-labor runs 0 times; supplies unchanged
    assert dict(firms["insufficient-supplies-workers"].supplies) == {
        "POP": 10,
        "FOOD": 5,
    }

    # Empty formulas list leaves supplies unchanged
    assert dict(firms["idle-firm"].supplies) == {"LANDA": 2}


def test_outputs_available_in_subsequent_production_phase() -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    save = load_save(PRODUCTION_TESTDATA_DIR / "save.json", definitions=defs)

    after_phase_1 = run_production_phase(save, defs)
    assert dict(after_phase_1.firms_by_name["no-reuse-within-phase"].supplies) == {
        "LAB": 3,
        "S": 1,
        "FT": 1,
    }

    # Phase 2: build-factory needs 2S (only 1S available -> 0 runs),
    # make-consumer-products uses 1FT + 1S + 3LAB from phase 1 -> 1FT + 30CP
    after_phase_2 = run_production_phase(after_phase_1, defs)
    assert dict(after_phase_2.firms_by_name["no-reuse-within-phase"].supplies) == {
        "FT": 1,
        "CP": 30,
    }


def test_run_production_phase_rejects_invalid_save_references() -> None:
    defs = load_definitions(TESTDATA_DIR / "valid")
    bad_save = load_save(INVALID_TESTDATA_DIR / "save_bad_references.json")

    with pytest.raises(ValidationError):
        run_production_phase(bad_save, defs)


def test_write_save_round_trips_cleanly(tmp_path: Path) -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    save = load_save(PRODUCTION_TESTDATA_DIR / "save.json", definitions=defs)
    updated = run_production_phase(save, defs)

    out_path = tmp_path / "roundtrip.json"
    write_save(updated, out_path)

    reloaded = load_save(out_path, definitions=defs)
    assert reloaded == updated


def test_production_phase_preserves_buy_and_sell_offers(tmp_path: Path) -> None:
    defs = load_definitions(TESTDATA_DIR / "valid")
    save = load_save(TESTDATA_DIR / "valid" / "save.json", definitions=defs)

    updated = run_production_phase(save, defs)
    assert (
        updated.firms_by_name["workers"].sell_offers
        == save.firms_by_name["workers"].sell_offers
    )
    assert (
        updated.firms_by_name["workers"].buy_offers
        == save.firms_by_name["workers"].buy_offers
    )

    out_path = tmp_path / "with_offers.json"
    write_save(updated, out_path)
    reloaded = load_save(out_path, definitions=defs)
    assert reloaded == updated


def test_production_script_is_executable_and_overwrites_save_in_place(
    tmp_path: Path,
) -> None:
    assert os.access(PRODUCTION_SCRIPT, os.X_OK)

    save_copy = tmp_path / "save.json"
    shutil.copy2(PRODUCTION_TESTDATA_DIR / "save.json", save_copy)

    completed = subprocess.run(
        [
            str(PRODUCTION_SCRIPT),
            "-d",
            str(PRODUCTION_TESTDATA_DIR),
            str(save_copy),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "readme-example: make-consumer-products x1" in completed.stdout
    assert f"Updated {save_copy}" in completed.stdout

    # Overwritten save file must pass cp3-validate.py
    validated = subprocess.run(
        [
            str(VALIDATE_SCRIPT),
            "-d",
            str(PRODUCTION_TESTDATA_DIR),
            "--save",
            str(save_copy),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr

    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    reloaded = load_save(save_copy, definitions=defs)
    assert dict(reloaded.firms_by_name["readme-example"].supplies) == {
        "FT": 1,
        "LAB": 3,
        "S": 3,
        "CP": 30,
    }
    assert dict(reloaded.firms_by_name["no-reuse-within-phase"].supplies) == {
        "LAB": 3,
        "S": 1,
        "FT": 1,
    }


def test_production_cli_writes_to_optional_output_file_preserving_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    input_copy = tmp_path / "input.json"
    shutil.copy2(PRODUCTION_TESTDATA_DIR / "save.json", input_copy)
    original_content = input_copy.read_text(encoding="utf-8")

    # Positional optional output file
    pos_output = tmp_path / "output_pos.json"
    rc = production_main(
        ["-d", str(PRODUCTION_TESTDATA_DIR), str(input_copy), str(pos_output)]
    )
    captured = capsys.readouterr()

    assert rc == 0
    assert f"Wrote {pos_output}" in captured.out
    assert input_copy.read_text(encoding="utf-8") == original_content

    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    reloaded = load_save(pos_output, definitions=defs)
    assert dict(reloaded.firms_by_name["readme-example"].supplies) == {
        "FT": 1,
        "LAB": 3,
        "S": 3,
        "CP": 30,
    }

    # -o / --output option
    opt_output = tmp_path / "output_opt.json"
    rc_opt = production_main(
        [
            "-d",
            str(PRODUCTION_TESTDATA_DIR),
            "-o",
            str(opt_output),
            str(input_copy),
        ]
    )
    assert rc_opt == 0
    assert input_copy.read_text(encoding="utf-8") == original_content
    assert load_save(opt_output, definitions=defs) == reloaded


def test_production_cli_does_not_overwrite_on_validation_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_copy = tmp_path / "bad_save.json"
    shutil.copy2(INVALID_TESTDATA_DIR / "save_bad_references.json", bad_copy)
    original_content = bad_copy.read_text(encoding="utf-8")

    rc = production_main(["-d", str(TESTDATA_DIR / "valid"), str(bad_copy)])
    captured = capsys.readouterr()

    assert rc == 1
    assert "ERROR:" in captured.err
    assert bad_copy.read_text(encoding="utf-8") == original_content


class _FixedRandom(random.Random):
    """Deterministic stub RNG returning pre-configured values from random()."""

    def __new__(cls, values: list[float]) -> _FixedRandom:
        return super().__new__(cls)

    def __init__(self, values: list[float]) -> None:
        super().__init__(0)
        self._values = iter(values)
        self.calls = 0

    def random(self) -> float:
        self.calls += 1
        return next(self._values)


def test_round_output_count_exact_and_weighted_boundaries() -> None:
    # Exact integer (including Decimal with .00) does not invoke RNG
    unused_rng = _FixedRandom([])
    assert round_output_count(8, unused_rng) == 8
    assert round_output_count(Decimal("8.0"), unused_rng) == 8
    assert round_output_count(Decimal("0.29") * 100, unused_rng) == 29
    assert unused_rng.calls == 0

    # 8.8 -> 80% chance of 9 (roll < 0.8), 20% chance of 8 (roll >= 0.8)
    assert round_output_count(Decimal("8.8"), _FixedRandom([0.0])) == 9
    assert round_output_count(Decimal("8.8"), _FixedRandom([0.7999])) == 9
    assert round_output_count(Decimal("8.8"), _FixedRandom([0.8])) == 8
    assert round_output_count(Decimal("8.8"), _FixedRandom([0.9999])) == 8


def test_round_output_count_statistical_weighting() -> None:
    rng = random.Random(12345)
    trials = 10_000
    results = [round_output_count(Decimal("8.8"), rng) for _ in range(trials)]

    assert set(results) == {8, 9}
    ratio_nine = results.count(9) / trials
    assert 0.78 <= ratio_nine <= 0.82


def test_fractional_readme_pop_growth_example() -> None:
    """Verify '1POP ==> 1.1POP' evaluated 8 times produces 8.8POP -> 9 or 8."""
    defs = load_definitions(FRACTIONAL_TESTDATA_DIR)
    save = load_save(FRACTIONAL_TESTDATA_DIR / "save.json", definitions=defs)
    firm = save.firms_by_name["readme-pop-growth"]

    rounded_up, execs_up = evaluate_firm_production(
        firm, defs, rng=_FixedRandom([0.5])
    )
    assert execs_up == [("grow-pop", 8)]
    assert dict(rounded_up.supplies) == {"POP": 9}

    rounded_down, execs_down = evaluate_firm_production(
        firm, defs, rng=_FixedRandom([0.85])
    )
    assert execs_down == [("grow-pop", 8)]
    assert dict(rounded_down.supplies) == {"POP": 8}

    # Exact integer product (10 * 1.1 = 11.0) never invokes RNG
    exact_firm = save.firms_by_name["exact-ten-pop"]
    unused_rng = _FixedRandom([])
    exact_out, _ = evaluate_firm_production(exact_firm, defs, rng=unused_rng)
    assert dict(exact_out.supplies) == {"POP": 11}
    assert unused_rng.calls == 0

    # Fractional output < 1 (3 * 0.25 = 0.75LAB): 75% chance of 1LAB, 25% of 0 (omitted)
    lab_firm = save.firms_by_name["fractional-labor"]
    lab_hit, _ = evaluate_firm_production(lab_firm, defs, rng=_FixedRandom([0.74]))
    assert dict(lab_hit.supplies) == {"POP": 3, "LAB": 1}

    lab_miss, _ = evaluate_firm_production(lab_firm, defs, rng=_FixedRandom([0.75]))
    assert dict(lab_miss.supplies) == {"POP": 3}


def test_md5_seeding_is_reproducible_for_unchanged_save_file(tmp_path: Path) -> None:
    save_a = tmp_path / "save_a.json"
    save_b = tmp_path / "save_b.json"
    shutil.copy2(FRACTIONAL_TESTDATA_DIR / "save.json", save_a)
    shutil.copy2(FRACTIONAL_TESTDATA_DIR / "save.json", save_b)

    # Verify seed_from_file derives directly from the file's md5sum
    expected_seed = int(hashlib.md5(save_a.read_bytes()).hexdigest(), 16)
    assert seed_from_file(save_a) == expected_seed
    assert seed_from_file(save_b) == expected_seed

    out_a = tmp_path / "out_a.json"
    out_b = tmp_path / "out_b.json"

    assert (
        production_main(["-d", str(FRACTIONAL_TESTDATA_DIR), str(save_a), str(out_a)])
        == 0
    )
    assert (
        production_main(["-d", str(FRACTIONAL_TESTDATA_DIR), str(save_b), str(out_b)])
        == 0
    )

    # Identical input files must yield byte-for-byte identical results
    assert out_a.read_text(encoding="utf-8") == out_b.read_text(encoding="utf-8")

    # Output must match direct run_production_phase seeded with the same MD5 seed
    defs = load_definitions(FRACTIONAL_TESTDATA_DIR)
    expected_state = run_production_phase(
        load_save(save_a, definitions=defs),
        defs,
        rng=random.Random(expected_seed),
    )
    assert load_save(out_a, definitions=defs) == expected_state

    # Changing the save file changes the MD5 seed
    save_modified = tmp_path / "save_modified.json"
    save_modified.write_text(
        save_a.read_text(encoding="utf-8").replace("100.0", "101.0"),
        encoding="utf-8",
    )
    assert seed_from_file(save_modified) != expected_seed


def test_write_save_supports_device_files_and_symlinks(tmp_path: Path) -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    save = load_save(PRODUCTION_TESTDATA_DIR / "save.json", definitions=defs)
    updated = run_production_phase(save, defs)

    # Writing to /dev/null succeeds without trying to create temp files in /dev
    write_save(updated, "/dev/null")

    # Writing through a symlink updates the target file without replacing the symlink
    target_file = tmp_path / "target.json"
    target_file.write_text("{}", encoding="utf-8")
    link_file = tmp_path / "link.json"
    link_file.symlink_to(target_file)

    write_save(updated, link_file)
    assert link_file.is_symlink()
    assert load_save(target_file, definitions=defs) == updated


def test_production_cli_outputs_clean_json_to_dev_stdout(tmp_path: Path) -> None:
    input_copy = tmp_path / "save.json"
    shutil.copy2(PRODUCTION_TESTDATA_DIR / "save.json", input_copy)
    original_content = input_copy.read_text(encoding="utf-8")

    # Case 1: /dev/stdout connected to a pipe (capture_output=True)
    completed = subprocess.run(
        [
            str(PRODUCTION_SCRIPT),
            "-d",
            str(PRODUCTION_TESTDATA_DIR),
            str(input_copy),
            "/dev/stdout",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert input_copy.read_text(encoding="utf-8") == original_content
    assert "Wrote /dev/stdout" in completed.stderr

    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    parsed = validate_save(json.loads(completed.stdout))
    validate_save_references(parsed, defs)
    assert dict(parsed.firms_by_name["readme-example"].supplies) == {
        "FT": 1,
        "LAB": 3,
        "S": 3,
        "CP": 30,
    }

    # Case 2: /dev/stdout redirected to a regular file
    redirected_out = tmp_path / "redirected.json"
    with redirected_out.open("w", encoding="utf-8") as out_fh:
        completed_file = subprocess.run(
            [
                str(PRODUCTION_SCRIPT),
                "-d",
                str(PRODUCTION_TESTDATA_DIR),
                str(input_copy),
                "/dev/stdout",
            ],
            stdout=out_fh,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
    assert completed_file.returncode == 0, completed_file.stderr
    assert load_save(redirected_out, definitions=defs) == parsed


def test_gold_production_converts_directly_into_firm_money() -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)

    # Integral GOLD: mine-gold runs twice -> 30 GOLD converted into +30.0 money (not in supplies)
    gold_mine = Firm(
        name="klondike",
        firm_type="mine",
        money=12.5,
        supplies=MappingProxyType({"M": 2, "LAB": 3, "GMINE": 2}),
        formulas=("mine-gold",),
    )
    updated, execs = evaluate_firm_production(gold_mine, defs)
    assert execs == [("mine-gold", 2)]
    assert updated.money == pytest.approx(42.5)
    assert "GOLD" not in updated.supplies
    assert dict(updated.supplies) == {"M": 2, "LAB": 1, "GMINE": 2}

    # Zero iterations leaves money unchanged
    idle_mine = Firm(
        name="dry-mine",
        firm_type="mine",
        money=12.5,
        supplies=MappingProxyType({"M": 1, "GMINE": 1}),
        formulas=("mine-gold",),
    )
    updated_idle, execs_idle = evaluate_firm_production(idle_mine, defs)
    assert execs_idle == [("mine-gold", 0)]
    assert updated_idle.money == pytest.approx(12.5)
    assert "GOLD" not in updated_idle.supplies

    # Fractional GOLD: 1LAB ==> 1.5GOLD rounds via RNG and converts 1:1 to money
    panning_firm = Firm(
        name="panner",
        firm_type="mine",
        money=10.0,
        supplies=MappingProxyType({"LAB": 1}),
        formulas=("pan-gold",),
    )
    up_firm, _ = evaluate_firm_production(panning_firm, defs, rng=_FixedRandom([0.2]))
    assert up_firm.money == pytest.approx(12.0)
    assert dict(up_firm.supplies) == {}

    down_firm, _ = evaluate_firm_production(panning_firm, defs, rng=_FixedRandom([0.8]))
    assert down_firm.money == pytest.approx(11.0)
    assert dict(down_firm.supplies) == {}

    # Also works through run_production_phase on a full SaveState
    updated_state = run_production_phase(SaveState(firms=(gold_mine, idle_mine)), defs)
    assert updated_state.firms_by_name["klondike"].money == pytest.approx(42.5)
    assert "GOLD" not in updated_state.firms_by_name["klondike"].supplies
    assert updated_state.firms_by_name["dry-mine"].money == pytest.approx(12.5)


def test_formula_max_iterations_cap_in_production_phase(tmp_path: Path) -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)

    # Supplies allow 5 runs of grow-grain, but '*2' caps execution at 2 runs
    capped_farm = Firm(
        name="capped-farm",
        firm_type="farm",
        money=10.0,
        supplies=MappingProxyType({"M": 5, "LAB": 5, "LANDA": 5}),
        formulas=("grow-grain*2",),
    )
    updated_farm, execs = evaluate_firm_production(capped_farm, defs)
    assert execs == [("grow-grain", 2)]
    assert updated_farm.formulas == ("grow-grain*2",)
    assert dict(updated_farm.supplies) == {
        "M": 5,
        "LAB": 3,
        "LANDA": 5,
        "GRAIN": 30,
    }

    # Supplies allow only 1 run, which is below the '*5' cap
    limited_farm = Firm(
        name="limited-farm",
        firm_type="farm",
        money=10.0,
        supplies=MappingProxyType({"M": 1, "LAB": 1, "LANDA": 5}),
        formulas=("grow-grain*5",),
    )
    updated_limited, execs_limited = evaluate_firm_production(limited_farm, defs)
    assert execs_limited == [("grow-grain", 1)]
    assert dict(updated_limited.supplies) == {
        "M": 1,
        "LANDA": 5,
        "GRAIN": 15,
    }

    # Capping the first formula leaves shared inputs (FT, LAB) for the second formula
    shared_factory = Firm(
        name="shared-factory",
        firm_type="industrial",
        money=50.0,
        supplies=MappingProxyType({"FT": 3, "LAB": 6, "S": 2, "GRAIN": 60}),
        formulas=("make-consumer-products*1", "mill-grain"),
    )
    updated_factory, execs_factory = evaluate_firm_production(shared_factory, defs)
    assert execs_factory == [("make-consumer-products", 1), ("mill-grain", 2)]
    assert dict(updated_factory.supplies) == {
        "FT": 3,
        "LAB": 1,
        "S": 1,
        "CP": 30,
        "FOOD": 60,
    }

    # Save round-trip and cp3-validate.py accept '*max_iterations'
    state = SaveState(firms=(capped_farm, shared_factory))
    updated_state = run_production_phase(state, defs)
    out_file = tmp_path / "capped_save.json"
    write_save(updated_state, out_file)

    reloaded = load_save(out_file, definitions=defs)
    assert reloaded == updated_state
    validated = subprocess.run(
        [
            str(VALIDATE_SCRIPT),
            "-d",
            str(PRODUCTION_TESTDATA_DIR),
            "--save",
            str(out_file),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr


def test_empty_output_formula_consumes_inputs_cleanly() -> None:
    defs = load_definitions(PRODUCTION_TESTDATA_DIR)
    firm = Firm(
        name="consumer",
        firm_type="farm",
        money=10.0,
        supplies=MappingProxyType({"LAB": 4, "LANDA": 2}),
        formulas=("consume-labor*3",),
    )
    updated, execs = evaluate_firm_production(firm, defs)
    assert execs == [("consume-labor", 3)]
    assert dict(updated.supplies) == {"LAB": 1, "LANDA": 2}
