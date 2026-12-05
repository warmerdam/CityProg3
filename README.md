CityProg3
=========

CityProg3 is a simple economic simulation engine.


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



