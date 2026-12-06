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


Production Phase
----------------

During production phase the list of formulas associated with each firm in the save
file are applied as many times as possible given the supplies available within
the firm.

When a formula is applied, all the input supplies are consumed and all the outputs
are added to a temporary output supplies store.  Once all forumulas have been
run for the firm, the output supplies are added back into the supplies store,
available for future production phases.

For example:

input supplies: 1FT, 6LAB, 4S
formulas: make-consumer-products ("1FT + 1S + 3LAB ==> 1FT + 30CP")

Everything before "==>" are inputs, and everything after it are outputs.

In this case for each iteration of the formula 1 FT, 1 S and 3 LAB supplies would
be consumed from the input supplies.

In each iteration of the formulas 1 FT and 30 CP would be added to the output supplies.

In this example, the formula can only be run once, because it is limited by having
only one FT in the input supplies.  The result would be output supplies containing
1FT and 30CP, and once those are added back into the input supplies at the end of
the phase the firm supplies would be 1FT, 3LAB, 3S, and 30CP.

Some points of note:

 - formulas are only ever applied an integer number of times.
 - output supplies are not available for reuse in the same production phase.

To run a production phase on a save file (overwriting it in place, or writing to an
optional output save file):

```bash
./scripts/cp3-production.py saves/example_save.json
./scripts/cp3-production.py saves/example_save.json saves/next_turn.json
./scripts/cp3-production.py -d path/to/definitions_dir -o path/to/out.json path/to/save.json
```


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


