# CityProg3 JavaScript Web Inspector

A zero-dependency browser client for inspecting CityProg3 save files (`saves/*.json`) and simulation definition files (`definitions/SupplyTypes.json`, `definitions/ProductionRules.json`, `definitions/firm-types.json`) according to the schemas in `schemas/`.

## Features

- **Direct Browser Loading**: Open `javascript/index.html` directly in a web browser (`file://`) and load save or definition JSON files via file pickers or drag-and-drop.
- **Firm List View**: Economy summary KPIs, search, firm-type filtering, sorting (including Market Phase tie-breaking save order), and brief summary rows for every firm.
- **Single-Firm View**: Detailed inspection of a selected firm's cash balance (`money`), supplies inventory, buy offers, sell offers, ordered production formulas (with sequential dry-run preview when `ProductionRules.json` is loaded), and recent market activity (when the save includes a `market` section).
- **Market Summary View**: Clearing prices, concrete firm offers, and executed buy/sell transactions for every supply type in the save's `market` summary.
- **Definitions Inspector**: Browse `SupplyTypes.json`, `ProductionRules.json`, and `firm-types.json` with cross-references to the currently loaded save.
- **Schema & Cross-Reference Validation**: Validates loaded files against the CityProg3 JSON schemas and reports any schema or cross-file reference errors in the Status drawer.

## Usage

### Option 1: Open Directly in Your Browser (No Server Required)

Open `javascript/index.html` in any modern web browser, then:

- Click **Open Save…** (or drag and drop a save file from `saves/`) to inspect a save file.
- Click **Load Definitions…** (or drag and drop `SupplyTypes.json`, `ProductionRules.json`, and `firm-types.json` from `definitions/`) to enrich names, equations, validation, and production previews.

### Option 2: Run the Optional Local Server

From the repository root:

```bash
node javascript/serve.mjs
```

Then open <http://127.0.0.1:8080/javascript/>. When served over HTTP from the repository root, the client automatically loads `definitions/*.json` and offers a quick-load picker for files in `saves/`. You can also link directly to a save file:

```
http://127.0.0.1:8080/javascript/?save=../saves/Dec2026.2.json
```

## Running Tests

From the repository root:

```bash
node --test javascript/tests/*.test.mjs
```
