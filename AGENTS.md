# AGENTS.md

## Project Overview

A lightweight CLI tool for evaluating economic simulation production rules, written in Python.

## Project layout

 - definitions: json files defining the different objects and production rules in the simulation.
 - schemas: JSON Schema definitions (`*.schema.json`), which are the definitive specification for all JSON file formats, constraints, and field semantics.
 - saves: json save files holding simulation state.
 - cityprog3: contains all Python library code for the project.
 - scripts: CLI commands python files.   
 - tests: all unit and integration tests
 - tests/testdata: testing data

## Development conventions

 - Use pip for package management.
 - Use json files for all data persistence.
 - Treat the JSON Schema files in `schemas/` (`save.schema.json`, `firm-types.schema.json`, `supply-types.schema.json`, `production-rules.schema.json`) as the authoritative definition of all JSON file formats and field semantics; consult and update them whenever file formats or validation rules change.
 - use pytest for unit tests.

## Running tests

Run unit tests from the repository root using Python's pytest module (or `make test`):

```bash
python3 -m pytest -v
```

Unit tests should use fixtures in `tests/testdata` rather than reading from `definitions/`.

## Validating definitions

Run the definition validation CLI script from the repository root (or `make validate`):

```bash
./scripts/cp3-validate.py definitions
```

