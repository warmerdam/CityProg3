# AGENTS.md

## Project Overview

A lightweight CLI tool for evaluating economic simulation production rules, written in Python.

## Project layout

 - definitions: json files defining the different objects and production rules in the simulation.
 - cityprog3: contains all core Python code for the project.
 - tests: all unit and integration tests
 - tests/testdata: testing data

## Development conventions

 - Use pip for package management.
 - Use json files for all data persistence.

## Running tests

Run unit tests from the repository root using Python's built-in `unittest` module:

```bash
python3 -m unittest discover -s tests -v
```

Or with `pytest`:

```bash
python3 -m pytest -v
```

Unit tests should use fixtures in `tests/testdata` rather than reading from `definitions/`.
