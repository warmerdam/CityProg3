"""Pytest suite for CityProg3 production phase evaluation and cp3-production.py CLI."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from cityprog3 import (
    ValidationError,
    evaluate_firm_production,
    load_definitions,
    load_save,
    run_production_phase,
    write_save,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_SCRIPT = REPO_ROOT / "scripts" / "cp3-production.py"
VALIDATE_SCRIPT = REPO_ROOT / "scripts" / "cp3-validate.py"
TESTDATA_DIR = Path(__file__).resolve().parent / "testdata"
PRODUCTION_TESTDATA_DIR = TESTDATA_DIR / "production"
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
