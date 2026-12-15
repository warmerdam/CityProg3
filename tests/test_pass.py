"""Pytest suite for save generation naming convention and cp3-pass.py CLI."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from cityprog3 import (
    load_definitions,
    load_save,
    next_generation_path,
    parse_save_generation,
    resolve_save_path,
    validate_save,
    validate_save_references,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PASS_SCRIPT = REPO_ROOT / "scripts" / "cp3-pass.py"
VALIDATE_SCRIPT = REPO_ROOT / "scripts" / "cp3-validate.py"
TESTDATA_DIR = Path(__file__).resolve().parent / "testdata"
MARKET_TESTDATA_DIR = TESTDATA_DIR / "market"
INVALID_TESTDATA_DIR = TESTDATA_DIR / "invalid"


def _load_pass_cli_main():
    spec = importlib.util.spec_from_file_location("cp3_pass", PASS_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


pass_main = _load_pass_cli_main()


@pytest.mark.parametrize(
    ("input_path", "expected_base", "expected_gen", "expected_next"),
    [
        ("saves/example_save.json", "example_save", 0, "saves/example_save.1.json"),
        ("saves/example_save.0.json", "example_save", 0, "saves/example_save.1.json"),
        ("saves/example_save.1.json", "example_save", 1, "saves/example_save.2.json"),
        ("saves/example_save.9.json", "example_save", 9, "saves/example_save.10.json"),
        (
            "saves/example_save.0009.json",
            "example_save",
            9,
            "saves/example_save.0010.json",
        ),
        ("my.city.save.json", "my.city.save", 0, "my.city.save.1.json"),
        ("my.city.save.3.json", "my.city.save", 3, "my.city.save.4.json"),
        ("city-2026.json", "city-2026", 0, "city-2026.1.json"),
    ],
)
def test_save_generation_parsing_and_incrementing(
    input_path: str,
    expected_base: str,
    expected_gen: int,
    expected_next: str,
) -> None:
    assert parse_save_generation(input_path) == (expected_base, expected_gen)
    assert next_generation_path(input_path) == Path(expected_next)


def test_cp3_pass_runs_production_then_market_and_increments_generation(
    tmp_path: Path,
) -> None:
    assert os.access(PASS_SCRIPT, os.X_OK)

    # Start with a generation-0 save (no generation number in filename).
    # Give workers POP + FOOD so production creates LAB before market sells it!
    gen0_path = tmp_path / "sim.json"
    save_data = json.loads((MARKET_TESTDATA_DIR / "save.json").read_text(encoding="utf-8"))
    # Give workers 2 FOOD and 0 LAB so LAB can ONLY be sold if Production Phase ran first
    save_data["firms"][0]["supplies"] = [
        {"symbol": "POP", "count": 10},
        {"symbol": "FOOD", "count": 2},
    ]
    gen0_path.write_text(json.dumps(save_data, indent=4) + "\n", encoding="utf-8")
    gen0_original = gen0_path.read_text(encoding="utf-8")

    # Pass 1: sim.json (gen 0) -> sim.1.json (gen 1)
    completed1 = subprocess.run(
        [str(PASS_SCRIPT), "-d", str(MARKET_TESTDATA_DIR), str(gen0_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed1.returncode == 0, completed1.stderr
    assert gen0_path.read_text(encoding="utf-8") == gen0_original

    gen1_path = tmp_path / "sim.1.json"
    assert gen1_path.exists()
    assert "workers: regular-labor x2" in completed1.stdout
    assert "LAB (Labor): 2 units @" in completed1.stdout
    assert f"Wrote {gen1_path} (generation 0 -> 1" in completed1.stdout

    defs = load_definitions(MARKET_TESTDATA_DIR)
    gen1_state = load_save(gen1_path, definitions=defs)
    assert gen1_state.market is not None
    # Production created 2 LAB (offered @10); demand is farm1 2@14 + farm2 1@12 -> clears @ 12
    assert gen1_state.market["LAB"].market_price == Decimal("12")
    assert sum(a.count for a in gen1_state.market["LAB"].sells) == 2

    # Validate generated save with cp3-validate.py
    validated = subprocess.run(
        [
            str(VALIDATE_SCRIPT),
            "-d",
            str(MARKET_TESTDATA_DIR),
            "--save",
            str(gen1_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr

    # Pass 2: sim.1.json (gen 1) -> sim.2.json (gen 2)
    gen1_before_p2 = gen1_path.read_text(encoding="utf-8")
    completed2 = subprocess.run(
        [str(PASS_SCRIPT), "-d", str(MARKET_TESTDATA_DIR), str(gen1_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed2.returncode == 0, completed2.stderr
    assert gen1_path.read_text(encoding="utf-8") == gen1_before_p2

    gen2_path = tmp_path / "sim.2.json"
    assert gen2_path.exists()
    assert f"Wrote {gen2_path} (generation 1 -> 2" in completed2.stdout
    gen2_state = load_save(gen2_path, definitions=defs)
    assert gen2_state.market is not None


def test_cp3_pass_verbose_explicit_output_stdout_and_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    input_copy = tmp_path / "city.0.json"
    shutil.copy2(MARKET_TESTDATA_DIR / "save.json", input_copy)

    # Verbose + explicit -o output path
    custom_out = tmp_path / "custom.json"
    rc = pass_main(
        [
            "-v",
            "-d",
            str(MARKET_TESTDATA_DIR),
            "-o",
            str(custom_out),
            str(input_copy),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0
    assert custom_out.exists()
    assert not (tmp_path / "city.1.json").exists()
    assert "Production Phase:" in captured.out
    assert "Market Phase:" in captured.out
    assert "SELL OFFER workers:" in captured.out
    assert "BUY farm1:" in captured.out

    # /dev/stdout produces pure JSON on stdout and logs on stderr
    completed = subprocess.run(
        [
            str(PASS_SCRIPT),
            "-v",
            "-d",
            str(MARKET_TESTDATA_DIR),
            "-o",
            "/dev/stdout",
            str(input_copy),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    defs = load_definitions(MARKET_TESTDATA_DIR)
    parsed = validate_save(json.loads(completed.stdout))
    validate_save_references(parsed, defs)
    assert parsed.market is not None
    assert "Production Phase:" in completed.stderr
    assert "Market Phase:" in completed.stderr

    # Invalid save fails without creating next-generation file
    bad_save = tmp_path / "broken.json"
    shutil.copy2(INVALID_TESTDATA_DIR / "save_bad_references.json", bad_save)
    rc_bad = pass_main(["-d", str(TESTDATA_DIR / "valid"), str(bad_save)])
    captured_bad = capsys.readouterr()
    assert rc_bad == 1
    assert "ERROR:" in captured_bad.err
    assert not (tmp_path / "broken.1.json").exists()


def test_resolve_save_path_selects_highest_generation_and_preserves_explicit_paths(
    tmp_path: Path,
) -> None:
    saves_dir = tmp_path / "saves"
    saves_dir.mkdir()

    # Only generation 0 (no generation number)
    (saves_dir / "sim.json").write_text("{}", encoding="utf-8")
    assert resolve_save_path("sim", saves_dir=saves_dir) == saves_dir / "sim.json"

    # Tie between unsuffixed gen 0 and explicit .0.json prefers explicit .0.json
    (saves_dir / "sim.0.json").write_text("{}", encoding="utf-8")
    assert resolve_save_path("sim", saves_dir=saves_dir) == saves_dir / "sim.0.json"

    # Numeric generation comparison (10 > 2 > 1 > 0) and ignoring unrelated files
    (saves_dir / "sim.1.json").write_text("{}", encoding="utf-8")
    (saves_dir / "sim.2.json").write_text("{}", encoding="utf-8")
    (saves_dir / "sim.10.json").write_text("{}", encoding="utf-8")
    (saves_dir / "sim_other.99.json").write_text("{}", encoding="utf-8")
    (saves_dir / "sim.backup.50.json").write_text("{}", encoding="utf-8")
    (saves_dir / "sim.100.txt").write_text("{}", encoding="utf-8")
    (saves_dir / "sim.99.json").mkdir()
    assert resolve_save_path("sim", saves_dir=saves_dir) == saves_dir / "sim.10.json"

    # Dotted save names match only their own generations
    (saves_dir / "my.city.json").write_text("{}", encoding="utf-8")
    (saves_dir / "my.city.3.json").write_text("{}", encoding="utf-8")
    (saves_dir / "my.city.extra.9.json").write_text("{}", encoding="utf-8")
    assert (
        resolve_save_path("my.city", saves_dir=saves_dir)
        == saves_dir / "my.city.3.json"
    )

    # Explicit complete paths are never redirected to a newer generation
    explicit_gen1 = saves_dir / "sim.1.json"
    assert resolve_save_path(explicit_gen1, saves_dir=saves_dir) == explicit_gen1
    assert resolve_save_path("sim.1.json", saves_dir=saves_dir) == Path("sim.1.json")

    # Missing save name or missing saves directory raises FileNotFoundError
    with pytest.raises(FileNotFoundError, match="nonexistent"):
        resolve_save_path("nonexistent", saves_dir=saves_dir)

    with pytest.raises(FileNotFoundError, match="does not exist"):
        resolve_save_path("sim", saves_dir=tmp_path / "missing_saves")


def test_cp3_pass_short_save_name_uses_default_saves_dir_and_newest_generation(
    tmp_path: Path,
) -> None:
    saves_dir = tmp_path / "saves"
    saves_dir.mkdir()
    shutil.copy2(MARKET_TESTDATA_DIR / "save.json", saves_dir / "sim.json")

    # Pass 1 from cwd=tmp_path using default saves/ directory: sim -> saves/sim.json -> saves/sim.1.json
    run1 = subprocess.run(
        [str(PASS_SCRIPT), "-d", str(MARKET_TESTDATA_DIR), "sim"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run1.returncode == 0, run1.stderr
    assert "Using save file saves/sim.json" in run1.stdout
    assert "Wrote saves/sim.1.json (generation 0 -> 1" in run1.stdout
    assert (saves_dir / "sim.1.json").exists()

    # Pass 2 with the exact same short name picks saves/sim.1.json -> saves/sim.2.json
    run2 = subprocess.run(
        [str(PASS_SCRIPT), "-d", str(MARKET_TESTDATA_DIR), "sim"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run2.returncode == 0, run2.stderr
    assert "Using save file saves/sim.1.json" in run2.stdout
    assert "Wrote saves/sim.2.json (generation 1 -> 2" in run2.stdout
    assert (saves_dir / "sim.2.json").exists()

    # Numeric highest generation with --saves-dir: sim.10.json beats sim.2.json -> writes sim.11.json
    shutil.copy2(saves_dir / "sim.2.json", saves_dir / "sim.10.json")
    run3 = subprocess.run(
        [
            str(PASS_SCRIPT),
            "-d",
            str(MARKET_TESTDATA_DIR),
            "--saves-dir",
            str(saves_dir),
            "sim",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run3.returncode == 0, run3.stderr
    assert f"Using save file {saves_dir / 'sim.10.json'}" in run3.stdout
    assert f"Wrote {saves_dir / 'sim.11.json'} (generation 10 -> 11" in run3.stdout
    assert (saves_dir / "sim.11.json").exists()

    # Unknown short save name fails cleanly with exit code 1
    run_missing = subprocess.run(
        [
            str(PASS_SCRIPT),
            "-d",
            str(MARKET_TESTDATA_DIR),
            "--saves-dir",
            str(saves_dir),
            "no_such_save",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run_missing.returncode == 1
    assert "ERROR:" in run_missing.stderr
    assert "no_such_save" in run_missing.stderr
