import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '../..');
const TESTDATA = path.join(REPO_ROOT, 'tests/testdata');

const parsers = require('../js/parsers.js');
const analyzer = require('../js/analyzer.js');
const storeMod = require('../js/store.js');
const render = require('../js/render.js');

function readFixture(...parts) {
  return fs.readFileSync(path.join(TESTDATA, ...parts), 'utf8');
}

function readJsonFixture(...parts) {
  return JSON.parse(readFixture(...parts));
}

test('parseSaveFilename extracts base name and generation', () => {
  assert.deepEqual(parsers.parseSaveFilename('saves/Dec2026.2.json'), {
    filename: 'Dec2026.2.json',
    baseName: 'Dec2026',
    generation: 2,
    explicitGeneration: true,
  });

  assert.deepEqual(parsers.parseSaveFilename('example_save.json'), {
    filename: 'example_save.json',
    baseName: 'example_save',
    generation: 0,
    explicitGeneration: false,
  });
});

test('parseFormula handles integers, decimals, empty outputs, and invalid inputs', () => {
  const f1 = parsers.parseFormula('1POP + 1H + 1FOOD ==> 1.01POP + 1H + 1LAB');
  assert.equal(f1.ok, true);
  assert.equal(f1.inputs.length, 3);
  assert.equal(f1.outputs.length, 3);
  assert.equal(f1.outputs[0].count, 1.01);
  assert.equal(f1.outputs[0].isFractional, true);

  const fEmpty = parsers.parseFormula('1LAB ==> ');
  assert.equal(fEmpty.ok, true);
  assert.equal(fEmpty.inputs.length, 1);
  assert.equal(fEmpty.outputs.length, 0);

  const fEmptyNoTrail = parsers.parseFormula('1LAB ==>');
  assert.equal(fEmptyNoTrail.ok, true);
  assert.equal(fEmptyNoTrail.outputs.length, 0);

  assert.equal(parsers.parseFormula('1.5LAB ==> 1FOOD').ok, false);
  assert.equal(parsers.parseFormula('1LAB + 1LAB ==> 1FOOD').ok, false);
  assert.equal(parsers.parseFormula('1LAB==>1FOOD').ok, false);
  assert.equal(parsers.parseFormula(' ==> 1FOOD').ok, false);
});

test('parseOffer enforces buy vs sell stock limit rules', () => {
  const buy = parsers.parseOffer('30GRAIN@2.1/60', 'buy');
  assert.equal(buy.ok, true);
  assert.equal(buy.count, 30);
  assert.equal(buy.symbol, 'GRAIN');
  assert.equal(buy.price, 2.1);
  assert.equal(buy.stockLimit, 60);

  const buyUnlimited = parsers.parseOffer('FOOD@4/100', 'buy');
  assert.equal(buyUnlimited.ok, true);
  assert.equal(buyUnlimited.count, null);
  assert.equal(buyUnlimited.isUnlimited, true);

  // /0 is invalid for buy-offers, valid for sell-offers
  assert.equal(parsers.parseOffer('FOOD@4/0', 'buy').ok, false);
  const sellZero = parsers.parseOffer('GRAIN@2/0', 'sell');
  assert.equal(sellZero.ok, true);
  assert.equal(sellZero.stockLimit, 0);

  assert.equal(parsers.parseOffer('0LAB@10', 'buy').ok, false);
  assert.equal(parsers.parseOffer('5LAB@0', 'sell').ok, false);
});

test('parseFirmFormula parses optional *max_iterations', () => {
  const a = parsers.parseFirmFormula('grow-grain');
  assert.equal(a.ok, true);
  assert.equal(a.name, 'grow-grain');
  assert.equal(a.maxIterations, null);

  const b = parsers.parseFirmFormula('build-house*3');
  assert.equal(b.ok, true);
  assert.equal(b.name, 'build-house');
  assert.equal(b.maxIterations, 3);

  assert.equal(parsers.parseFirmFormula('build-house*0').ok, false);
  assert.equal(parsers.parseFirmFormula('build-house *2').ok, false);
  assert.equal(parsers.parseFirmFormula('build-house*2*3').ok, false);
});

test('valid fixtures in tests/testdata pass schema and cross-reference checks', () => {
  for (const dir of ['valid', 'market', 'production', 'production_fractional']) {
    const store = storeMod.createStore();
    const res1 = store.loadJsonContent(readFixture(dir, 'SupplyTypes.json'), 'SupplyTypes.json');
    const res2 = store.loadJsonContent(readFixture(dir, 'ProductionRules.json'), 'ProductionRules.json');
    const res3 = store.loadJsonContent(readFixture(dir, 'firm-types.json'), 'firm-types.json');
    const res4 = store.loadJsonContent(readFixture(dir, 'save.json'), 'save.json');

    assert.equal(res1.kind, 'supplyTypes', `${dir} SupplyTypes classification`);
    assert.equal(res2.kind, 'productionRules', `${dir} ProductionRules classification`);
    assert.equal(res3.kind, 'firmTypes', `${dir} firm-types classification`);
    assert.equal(res4.kind, 'save', `${dir} save classification`);
    assert.equal(
      store.getErrorCount(),
      0,
      `${dir} should have 0 errors, got: ${JSON.stringify(store.getAllValidationIssues())}`
    );
  }
});

test('invalid fixtures in tests/testdata are rejected with errors', () => {
  assert.equal(
    parsers.validateSupplyTypes(readJsonFixture('invalid', 'supply_types_duplicate_symbol.json')).ok,
    false
  );
  assert.equal(
    parsers.validateSupplyTypes(readJsonFixture('invalid', 'supply_types_bad_field_values.json')).ok,
    false
  );
  assert.equal(
    parsers.validateFirmTypes(readJsonFixture('invalid', 'firm_types_wildcard.json')).ok,
    false
  );
  assert.equal(
    parsers.validateFirmTypes(readJsonFixture('invalid', 'firm_types_duplicate.json')).ok,
    false
  );
  assert.equal(
    parsers.validateProductionRules(readJsonFixture('invalid', 'production_rules_bad_formulas.json')).ok,
    false
  );
  assert.equal(
    parsers.validateProductionRules(readJsonFixture('invalid', 'production_rules_bad_firm_types.json')).ok,
    false
  );
  assert.equal(
    parsers.validateSaveData(readJsonFixture('invalid', 'save_bad_buy_offer_max_stock.json')).ok,
    false
  );
  assert.equal(
    parsers.validateSaveData(readJsonFixture('invalid', 'save_bad_formula_limits.json')).ok,
    false
  );
  assert.equal(
    parsers.validateSaveData(readJsonFixture('invalid', 'save_bad_market_section.json')).ok,
    false
  );
  assert.equal(
    parsers.validateSaveData(readJsonFixture('invalid', 'save_bad_offers.json')).ok,
    false
  );

  // Undefined symbol cross-reference check
  const storeSym = storeMod.createStore();
  storeSym.loadJsonContent(readFixture('undefined_symbols', 'SupplyTypes.json'), 'SupplyTypes.json');
  storeSym.loadJsonContent(readFixture('undefined_symbols', 'ProductionRules.json'), 'ProductionRules.json');
  storeSym.loadJsonContent(readFixture('undefined_symbols', 'firm-types.json'), 'firm-types.json');
  assert.ok(storeSym.state.crossErrors.length > 0, 'Expected undefined symbol cross-reference error');

  // Undefined firm-type cross-reference check
  const storeFt = storeMod.createStore();
  storeFt.loadJsonContent(readFixture('undefined_firm_types', 'SupplyTypes.json'), 'SupplyTypes.json');
  storeFt.loadJsonContent(readFixture('undefined_firm_types', 'ProductionRules.json'), 'ProductionRules.json');
  storeFt.loadJsonContent(readFixture('undefined_firm_types', 'firm-types.json'), 'firm-types.json');
  assert.ok(storeFt.state.crossErrors.length > 0, 'Expected undefined firm-type cross-reference error');
});

test('production dry-run simulates sequential consumption, max_iterations, fractional outputs, and GOLD', () => {
  const rulesRes = parsers.validateProductionRules([
    { name: 'lux-labor', formula: '1POP + 1FOOD ==> 1.1POP + 1LAB', 'firm-types': ['workers'] },
    { name: 'sub-labor', formula: '1POP ==> 0.9POP + 0.2LAB', 'firm-types': ['workers'] },
    { name: 'mine-gold', formula: '1LAB ==> 15GOLD', 'firm-types': ['*'] },
  ]);
  assert.equal(rulesRes.ok, true);
  const lookups = analyzer.buildLookupMaps({ productionRules: rulesRes.productionRules });

  const saveRes = parsers.validateSaveData({
    firms: [
      {
        name: 'workers',
        'firm-type': 'workers',
        money: 50,
        supplies: [
          { symbol: 'POP', count: 5 },
          { symbol: 'FOOD', count: 3 },
          { symbol: 'LAB', count: 1 },
        ],
        formulas: ['lux-labor*2', 'sub-labor', 'mine-gold'],
      },
    ],
  });
  assert.equal(saveRes.ok, true);

  const dryRun = analyzer.simulateFirmProductionDryRun(saveRes.save.firms[0], lookups.ruleMap);
  assert.equal(dryRun.steps[0].iterations, 2); // capped by *2 even though 3 FOOD available
  assert.equal(dryRun.steps[0].cappedByMax, true);
  assert.equal(dryRun.steps[1].iterations, 3); // 5 - 2 = 3 POP remaining
  assert.equal(dryRun.steps[2].iterations, 1); // uses existing 1 LAB (not newly produced LAB!)
  assert.equal(dryRun.projectedGoldMoney, 15);

  const popOut = dryRun.totalOutputs.find((o) => o.symbol === 'POP');
  assert.equal(popOut.amount, 4.9); // 2*1.1 + 3*0.9 = 2.2 + 2.7 = 4.9
  assert.equal(popOut.isFractional, true);
  assert.equal(popOut.floorVal, 4);
  assert.equal(popOut.ceilVal, 5);
  assert.equal(popOut.chanceOfCeilPct, 90);
});

test('render produces firm list, single-firm view, market view, and escapes HTML', () => {
  const store = storeMod.createStore();
  store.loadJsonContent(readFixture('valid', 'SupplyTypes.json'), 'SupplyTypes.json');
  store.loadJsonContent(readFixture('valid', 'ProductionRules.json'), 'ProductionRules.json');
  store.loadJsonContent(readFixture('valid', 'firm-types.json'), 'firm-types.json');

  // Load a save with market data and an XSS-like firm name
  const saveJson = JSON.stringify({
    firms: [
      {
        name: 'Acme <Corp> & Co',
        'firm-type': 'industrial',
        money: 123.45,
        supplies: [{ symbol: 'FT', count: 2 }, { symbol: 'LAB', count: 4 }],
        'buy-offers': ['10GRAIN@2.5/50'],
        'sell-offers': ['5CP@4/1'],
        formulas: ['make-consumer-products*1'],
      },
    ],
    market: {
      CP: {
        'market-price': 4.0,
        'buy-offers': [],
        'sell-offers': [{ firm: 'Acme <Corp> & Co', count: 5, price: 4.0 }],
        buys: [],
        sells: [{ firm: 'Acme <Corp> & Co', count: 5 }],
      },
      GRAIN: {
        'market-price': 2.5,
        'buy-offers': [{ firm: 'Acme <Corp> & Co', count: 10, price: 2.5 }],
        'sell-offers': [],
        buys: [{ firm: 'Acme <Corp> & Co', count: 4 }],
        sells: [],
      },
    },
  });
  const loadRes = store.loadJsonContent(saveJson, 'demo.3.json');
  assert.equal(loadRes.ok, true);
  assert.equal(store.state.saveMeta.generation, 3);

  // Firm List view
  const listHtml = render.renderMainContent(store.state);
  assert.ok(listHtml.includes('Acme &lt;Corp&gt; &amp; Co'));
  assert.ok(!listHtml.includes('<Corp>'));
  assert.ok(listHtml.includes('$123.45'));
  assert.ok(!listHtml.includes('Supplies in Stock'));
  assert.ok(!listHtml.includes('<th>Offers</th>'));
  assert.ok(!listHtml.includes('types &middot;'));
  assert.ok(listHtml.includes('>Sales</th>'));
  assert.ok(listHtml.includes('>Purchases</th>'));
  assert.ok(listHtml.includes('$20.00')); // 5 CP * 4.0 sales
  assert.ok(listHtml.includes('$10.00')); // 4 GRAIN * 2.5 purchases
  assert.ok(listHtml.includes('FT'));
  assert.ok(listHtml.includes('LAB'));

  // Single-Firm view
  store.setState({ activeView: 'firm', selectedFirmName: 'Acme <Corp> & Co' });
  const firmHtml = render.renderMainContent(store.state);
  assert.ok(!firmHtml.includes('Save Priority'));
  assert.ok(!firmHtml.includes('Supplies Held'));
  assert.ok(firmHtml.includes('Cash Balance'));
  assert.ok(firmHtml.includes('Supplies Inventory'));
  assert.ok(firmHtml.includes('data-table--compact'));
  assert.ok(firmHtml.includes('<th>Name</th>'));
  assert.ok(firmHtml.includes('<th class="num">Price</th>'));
  assert.ok(!firmHtml.includes('Last Market Price'));
  assert.ok(!firmHtml.includes('Name &amp; Description'));
  assert.ok(!firmHtml.includes('Market Order'));
  assert.ok(firmHtml.includes('data-jump-supply="FT"'));
  assert.ok(firmHtml.includes('Buy Offers'));
  assert.ok(firmHtml.includes('Sell Offers'));
  assert.ok(firmHtml.includes('<th>Raw</th>'));
  assert.ok(firmHtml.includes('<th>Effective</th>'));
  assert.ok(firmHtml.includes('<th class="num">Stock</th>'));
  assert.ok(firmHtml.includes('<th class="num">Last Mkt</th>'));
  assert.ok(!firmHtml.includes('Max Stock'));
  assert.ok(!firmHtml.includes('Min Keep'));
  assert.ok(
    firmHtml.includes(
      '<span class="offer-code"><span class="offer-part-count">10</span><span class="offer-part-symbol">GRAIN</span><span class="offer-part-sep">@</span><span class="offer-part-price">2.5</span><span class="offer-part-sep">/</span><span class="offer-part-limit">50</span></span>'
    )
  );
  assert.ok(
    firmHtml.includes(
      '<span class="offer-code"><span class="offer-part-count">10</span><span class="offer-part-symbol">GRAIN</span><span class="offer-part-sep">@</span><span class="offer-part-price">2.5</span></span>'
    )
  );
  assert.ok(
    firmHtml.includes(
      '<span class="offer-code"><span class="offer-part-count">5</span><span class="offer-part-symbol">CP</span><span class="offer-part-sep">@</span><span class="offer-part-price">4</span><span class="offer-part-sep">/</span><span class="offer-part-limit">1</span></span>'
    )
  );
  assert.ok(firmHtml.includes('Production Formula Orders'));
  assert.ok(firmHtml.includes('make-consumer-products'));
  assert.ok(!firmHtml.includes('Consumes:'));
  assert.ok(!firmHtml.includes('Produces:'));
  assert.ok(!firmHtml.includes('Next Production Phase Preview'));
  assert.ok(firmHtml.includes('Recent Market Phase Activity'));
  const marketActivitySection = firmHtml.slice(
    firmHtml.indexOf('Recent Market Phase Activity')
  );
  assert.ok(marketActivitySection.includes('data-table--compact'));
  assert.ok(!marketActivitySection.includes('<div class="offer-note">'));

  // Market view
  store.setState({ activeView: 'market' });
  const marketHtml = render.renderMainContent(store.state);
  assert.ok(marketHtml.includes('CP'));
  assert.ok(marketHtml.includes('Acme &lt;Corp&gt; &amp; Co'));

  // Definitions view with highlighted supply
  store.setState({
    activeView: 'definitions',
    activeDefinitionsTab: 'supplies',
    highlightedSupplySymbol: 'FT',
  });
  const defHtml = render.renderMainContent(store.state);
  assert.ok(defHtml.includes('Supply Types'));
  assert.ok(defHtml.includes('data-supply-def="FT" class="row-highlighted"'));
});

test('computeSupplyPriceMap values supplies via market price, formula cost, and lowest offer', () => {
  const rulesRes = parsers.validateProductionRules([
    { name: 'smelt-steel', formula: '1FN + 1I + 1E + 1LAB ==> 1FN + 1S', 'firm-types': ['industrial'] },
    { name: 'build-factory', formula: '3LAB + 2L + 1S ==> 1FT', 'firm-types': ['*'] },
    { name: 'regular-labor', formula: '1POP + 1H + 1FOOD + 1CP ==> 1.01POP + 1H + 1LAB', 'firm-types': ['workers'] },
    { name: 'build-house', formula: '1LAB + 1L ==> 1H', 'firm-types': ['*'] },
  ]);
  assert.equal(rulesRes.ok, true);

  const saveRes = parsers.validateSaveData({
    firms: [
      {
        name: 'Stelco',
        'firm-type': 'industrial',
        money: 100,
        supplies: [
          { symbol: 'LAB', count: 2 },
          { symbol: 'S', count: 3 },
          { symbol: 'FT', count: 1 },
          { symbol: 'LANDA', count: 1 },
          { symbol: 'POP', count: 5 },
        ],
        formulas: ['smelt-steel'],
      },
    ],
    market: {
      LAB: { 'market-price': 8.0, 'buy-offers': [], 'sell-offers': [], buys: [], sells: [] },
      I: { 'market-price': 10.5, 'buy-offers': [], 'sell-offers': [], buys: [], sells: [] },
      E: { 'market-price': 1.0, 'buy-offers': [], 'sell-offers': [], buys: [], sells: [] },
      L: { 'market-price': 5.0, 'buy-offers': [], 'sell-offers': [], buys: [], sells: [] },
      FOOD: { 'market-price': 2.7, 'buy-offers': [], 'sell-offers': [], buys: [], sells: [] },
      CP: { 'market-price': 2.6, 'buy-offers': [], 'sell-offers': [], buys: [], sells: [] },
      S: {
        'market-price': null,
        'buy-offers': [],
        'sell-offers': [{ firm: 'Stelco', count: 2, price: 34.0 }],
        buys: [],
        sells: [],
      },
      LANDA: {
        'market-price': null,
        'buy-offers': [{ firm: 'Stelco', count: 1, price: 420.0 }],
        'sell-offers': [{ firm: 'Stelco', count: 1, price: 500.0 }],
        buys: [],
        sells: [],
      },
    },
  });
  assert.equal(saveRes.ok, true);

  const priceMap = analyzer.computeSupplyPriceMap(saveRes.save, rulesRes.productionRules);

  // Tier 1: Direct market clearing price
  assert.equal(priceMap.get('LAB').price, 8.0);
  assert.equal(priceMap.get('LAB').source, 'market');
  assert.equal(priceMap.get('LAB').isEstimated, false);

  // Tier 2 (pass 1): Formula cost ignoring non-consumed catalyst 1FN (10.5 + 1 + 8 = 19.5)
  assert.equal(priceMap.get('S').price, 19.5);
  assert.equal(priceMap.get('S').source, 'formula');
  assert.equal(priceMap.get('S').isEstimated, true);

  // Tier 2 (pass 2): Chained formula cost (3*8 + 2*5 + 1*19.5 = 53.5)
  assert.equal(priceMap.get('FT').price, 53.5);
  assert.equal(priceMap.get('FT').source, 'formula');
  assert.equal(priceMap.get('FT').isEstimated, true);

  // Tier 3: Lowest market offer across buy and sell offers
  assert.equal(priceMap.get('LANDA').price, 420.0);
  assert.equal(priceMap.get('LANDA').source, 'offer');
  assert.equal(priceMap.get('LANDA').isEstimated, true);

  // Multi-output rule (regular-labor) should not assign a bogus price to POP
  assert.equal(priceMap.has('POP'), false);

  // Firm estimated inventory value uses all three tiers: 2*8 + 3*19.5 + 1*53.5 + 1*420 = 548.0
  const summary = analyzer.computeFirmSummary(
    saveRes.save.firms[0],
    saveRes.save,
    rulesRes.productionRules,
    priceMap
  );
  assert.equal(summary.estimatedInventoryValue, 548.0);
  assert.equal(summary.pricedSupplyCount, 4);
  assert.equal(summary.hasEstimatedPrices, true);

  // Rendered single-firm view italicizes estimated prices and not direct market prices
  const html = render.renderMainContent({
    save: saveRes.save,
    supplyTypes: null,
    productionRules: rulesRes.productionRules,
    firmTypes: null,
    activeView: 'firm',
    selectedFirmName: 'Stelco',
    supplySortBy: 'save-order',
  });
  assert.ok(html.includes('<em class="price-estimated" title="Estimated from formula &quot;smelt-steel&quot; (consumed: 1I + 1E + 1LAB)">$19.50</em>'));
  assert.ok(html.includes('<em class="price-estimated" title="Estimated from lowest market offer">$420.00</em>'));
  assert.ok(html.includes('<span title="Last market clearing price">$8.00</span>'));
  assert.ok(html.includes('$548.00'));
});
