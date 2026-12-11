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

Save files normally live in the "saves" directory, and they are json files
holding the current state for a single simulation instance.  They have the
following schema:

 - firms: list
   - name: firm name
   - firm-type: firm type, must be listed in definitions/firm-types.json
   - money: floating point money of the firm.
   - supplies: (list)
     - symbol: supply identifier
     - count: integer count of this supply
   - formulas: list of formula names (must be in ProductionRules.json) to be run,
     optionally suffixed with `*<max_iterations>` (positive integer) to cap how many
     times the formula may execute in a single production phase. ie. "grow-grain*2"
   - buy-offers: a list of buy offers. Each buy offer string consists of an
     optional count (omitted for no predefined limit), a supply identifier, the @ sign,
     a price being offered, and an optional `/<max_stock>` suffix (positive integer)
     capping the firm's target stock of that supply. ie. "5LAB@10", "LAB@8", or
     "10FOOD@5/50" (buy up to 10 FOOD at <= 5, without exceeding 50 total FOOD)
   - sell-offers: a list of sell offers. Each sell offer string consists of an
     optional count (omitted for no predefined limit), a supply identifier, the @ sign,
     a price being asked, and an optional `/<minimum>` suffix (non-negative integer)
     so the firm will not sell supplies that would drop its remaining stock below
     `<minimum>`. Form: `[count]<supply-type>@<price>[/minimum]`. ie. "1LAB@12",
     "LAB@12", or "10FOOD@4/5" (sell up to 10 FOOD at >= 4, keeping at least 5 FOOD)


Production Phase
----------------

During production phase the list of formulas associated with each firm in the save
file are applied as many times as possible given the supplies available within
the firm (up to `max_iterations` if specified via `formulaname*max_iterations`).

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
 - if the output supplies have a non-integer coefficient, the remainder of production
   should be treated as a ratio of the chance of the output being produced.  So if
   "1POP ==> 1.1POP" was evaluated 8 times, the output would be 8.8POP which should
   be treated as an 80% chance of 9POP and a 20% chance of 8POP.
 - for each production phase, the random number generator is seeded from the MD5
   checksum of the save file so that running on an unchanged save file produces the
   same random choices.
 - any production of the `GOLD` supply type is immediately converted into the firm's
   `money` attribute at a rate of 1 `GOLD` = 1.0 `money` instead of being stored in
   the firm's supplies.

To run a production phase on a save file (overwriting it in place, or writing to an
optional output save file):

```bash
./scripts/cp3-production.py saves/example_save.json
./scripts/cp3-production.py saves/example_save.json saves/next_turn.json
./scripts/cp3-production.py -d path/to/definitions_dir -o path/to/out.json path/to/save.json
```

Market Phase
------------

During the market phase firms buy and sell supplies to each other.  Each firm has
a set of buy-offers and sell-offers.

The buy/sell operations are evaluated in the market phase using this approximate
algorithm.

 - The market is evaluated one supply type at a time.  They are evaluated in the
   order of definition in the SupplyTypes.json file.

 - For a given supply type, each firm is evaluated to make firm sell orders.  A firm
   order is establish by reviewing the sell-offers from first to last.  As each is
   evaluated it is limited based on the remaining amount of the supply available
   (after excluding supplies for previous offers).  Thus a firm with 5LAB and
   sells offers of ["2LAB@15", "20LAB@10"] would end up with firm offers of
   ["2LAB@15", "3LAB@10"] as this would use up all available LAB.  If a sell offer
   includes a `/<minimum>` limit (e.g. "10FOOD@4/5"), the order is further limited so
   the firm's remaining supply (after accounting for earlier sell orders) will not
   drop below `<minimum>` (e.g. a firm with 12 FOOD would offer at most 7 FOOD).

 - For the same supply type, each firm is evaluated to make firm buy orders.
   The buy orders for this supply type are evaluated from first to last, and limited
   by available money available to the firm to cover the buy offer.  Thus a firm
   with 20.0 money and buy offers of ["2LAB@12", "1LAB@10"] would only make one firm
   buy offer of "1LAB@12" as the remaining money (8.0) is insufficient to cover any
   more buys at the price of 12 or 10.  If a buy offer includes a `/<max_stock>`
   limit (e.g. "10FOOD@5/50"), the order is also limited so the firm's existing stock
   plus earlier firm buy orders for that supply will not exceed `max_stock` (e.g. a
   firm with 45 FOOD would bid for at most 5 FOOD).

 - Once all firms have made firm offers, a market price is determined by balancing
   all the buy and sell orders based on market equilibrium.  If there is a situation
   where there is matching count of supply at the market making sell and buy prices
   the market price will be the corresponding (lower) sell price, not the buy price.

 - Once the market price is determined, all sell orders under the market price are
   evaluated -- the supply is removed from the firm and the money earned is held
   aside until the end of the market phase.  For offers at the market price, the
   same process is done, but it is possible not all supplies will be sold depending
   on the buy demand at that price.  Where sell orders will only be partially
   fulfilled they will be done in the order that firms are defined in the save file.
   Note that all sales will happen at the market price even if a lower price was
   offered.

 - Then all the firm buy orders above or at the market price are satisfied with
   the firms supply count being increased by the appropriate amount and money
   reduced by the purchase price.  Once again all purchases are done at the market
   price.  Also, firm buy orders at the market price may not all be satisfied
   depending on the total count of supplies available at that price.  Buy orders
   will be filled in the order of the firms definitions in the save file.

 - Once all supply types have been evaluated, money earned from sales during the
   market phase is added back to each firm (so sales proceeds cannot be used to
   purchase supplies in the same market phase).

To run a market phase on a save file (reporting market prices and units transferred,
with `-v`/`--verbose` to list every buy and sell operation):

```bash
./scripts/cp3-market.py saves/example_save.json saves/after_market.json
./scripts/cp3-market.py -v saves/example_save.json saves/after_market.json
./scripts/cp3-market.py -d path/to/definitions_dir -o path/to/out.json path/to/save.json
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


