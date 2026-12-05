CityProg3
=========

CityProg3 is a simple economic simulation engine.

Definition Files
----------------

definitions/ProductionRules.json
 - list of production formula definitions.
 - formula fields:
   - name: formula name used as an identifier in other locations
   - formula: a text representation of a formula defining a set of input supplies, and counts
     required to run a formulate followed by " ==> " followed by the output supplies and counts
     of the formula.
   - firm-types: a list of firm types allowed to use this formula or "*" for all firm types.

definitions/SupplyTypes.json
 - list of supply type definitions.
 - supply fields:
   - name: supply type name, use for users
   - description: longer optional descriptive text explaining a supply.
   - symbol: the identifier for the supply type used in production formulas.

definitions/firm-types.json
 - list of legal firm type identifiers

Save Files
----------

Save files normally live in the "saves" directory, and they are json files holding the current
state for a single simulation instance.  They have the following schema:

 - firms: list
   - name: firm name
   - firm-type: firm type, must be listed in definitions/firm-types.json
   - money: floating point money of the firm.
   - supplies: (list)
     - symbol: supply identifier
     - count: integer count of this supply
   - formulas: list of formula names (must be in ProductionRules.json) to be run


Validating Definitions and Save Files
-------------------------------------

Use the `scripts/cp3-validate.py` CLI script from the repository root to validate
`SupplyTypes.json`, `firm-types.json`, and `ProductionRules.json` against the schemas
above and verify that all supply symbols and firm types (other than `"*"`) referenced
in production rules are defined:

```bash
./scripts/cp3-validate.py
```

Or via `make`:

```bash
make validate
```

To also validate one or more save files against the save schema and the definitions
(confirming all firm types, supplies, and formulas exist and are allowed):

```bash
./scripts/cp3-validate.py --save saves/example_save.json
./scripts/cp3-validate.py saves/example_save.json
```

You can also specify a different definitions directory or skip cross-file reference checks:

```bash
./scripts/cp3-validate.py path/to/definitions_dir
./scripts/cp3-validate.py -d path/to/definitions_dir --save path/to/save.json
./scripts/cp3-validate.py --no-check-references
```


