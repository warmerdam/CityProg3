(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.CityProg3 = root.CityProg3 || {};
    Object.assign(root.CityProg3, factory());
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const SYMBOL_RE = /^[A-Za-z][A-Za-z0-9_]*$/;
  const NON_WHITESPACE_RE = /^.*\S.*$/;
  const FIRM_TYPE_RE = /^(?!\*$)(?:\S|\S.*\S)$/;
  const RULE_NAME_RE = /^[^*\s](?:[^*]*[^*\s])?$/;
  const FORMULA_INPUT_TERM_RE = /^(\d+)([A-Za-z][A-Za-z0-9_]*)$/;
  const FORMULA_OUTPUT_TERM_RE = /^(\d+(?:\.\d+)?|\.\d+)([A-Za-z][A-Za-z0-9_]*)$/;
  const OFFER_RE = /^(\d*)([A-Za-z][A-Za-z0-9_]*)@(\d+(?:\.\d+)?|\.\d+)(?:\/(\d+))?$/;
  const SAVE_GEN_RE = /^(.+)\.(\d+)$/;

  const SUPPLY_TYPE_ALLOWED = new Set(['name', 'description', 'symbol']);
  const PRODUCTION_RULE_ALLOWED = new Set(['name', 'formula', 'firm-types']);
  const SAVE_ALLOWED = new Set(['firms', 'market']);
  const FIRM_ALLOWED = new Set([
    'name',
    'firm-type',
    'money',
    'supplies',
    'formulas',
    'buy-offers',
    'sell-offers',
  ]);
  const FIRM_SUPPLY_ALLOWED = new Set(['symbol', 'count']);
  const MARKET_RECORD_ALLOWED = new Set([
    'market-price',
    'buy-offers',
    'sell-offers',
    'buys',
    'sells',
  ]);
  const MARKET_OFFER_ALLOWED = new Set(['firm', 'count', 'price']);
  const MARKET_ACTION_ALLOWED = new Set(['firm', 'count']);

  function isPlainObject(val) {
    return val !== null && typeof val === 'object' && !Array.isArray(val);
  }

  function isNonNegativeInt(val) {
    return typeof val === 'number' && Number.isInteger(val) && val >= 0;
  }

  function isPositiveInt(val) {
    return typeof val === 'number' && Number.isInteger(val) && val >= 1;
  }

  function parseSaveFilename(filename) {
    const clean = String(filename || '').split(/[\\/]/).pop() || 'save.json';
    const stem = clean.toLowerCase().endsWith('.json')
      ? clean.slice(0, -5)
      : clean;
    const match = SAVE_GEN_RE.exec(stem);
    if (match) {
      return {
        filename: clean,
        baseName: match[1],
        generation: Number.parseInt(match[2], 10),
        explicitGeneration: true,
      };
    }
    return {
      filename: clean,
      baseName: stem || 'save',
      generation: 0,
      explicitGeneration: false,
    };
  }

  function parseFormulaSide(sideText, sideLabel, allowDecimal, allowEmpty) {
    const errors = [];
    const terms = [];
    const seen = new Set();

    if (!sideText.trim()) {
      if (allowEmpty) {
        return { terms, errors };
      }
      errors.push(`${sideLabel} side of formula must not be empty`);
      return { terms, errors };
    }

    const pattern = allowDecimal ? FORMULA_OUTPUT_TERM_RE : FORMULA_INPUT_TERM_RE;
    const rawTerms = sideText.split('+');
    for (const rawTerm of rawTerms) {
      const term = rawTerm.trim();
      if (!term) {
        errors.push(`${sideLabel} side of formula contains an empty term`);
        continue;
      }
      const match = pattern.exec(term);
      if (!match) {
        const example = allowDecimal ? "'1POP', '1.1POP'" : "'1POP', '15GRAIN'";
        errors.push(
          `${sideLabel} term "${term}" must have the form '<count><symbol>' (e.g. ${example})`
        );
        continue;
      }
      const rawCount = match[1];
      const symbol = match[2];
      const count = allowDecimal ? Number.parseFloat(rawCount) : Number.parseInt(rawCount, 10);
      if (!Number.isFinite(count) || count <= 0) {
        const kind = allowDecimal ? 'positive number' : 'positive integer';
        errors.push(`${sideLabel} term "${term}" must have a ${kind} count`);
        continue;
      }
      if (seen.has(symbol)) {
        errors.push(
          `${sideLabel} side of formula specifies duplicate supply symbol "${symbol}"`
        );
        continue;
      }
      seen.add(symbol);
      terms.push({
        symbol,
        count,
        rawCount,
        isFractional: !Number.isInteger(count),
      });
    }

    return { terms, errors };
  }

  function parseFormula(formulaText) {
    if (typeof formulaText !== 'string') {
      return {
        ok: false,
        raw: String(formulaText),
        inputs: [],
        outputs: [],
        symbols: [],
        errors: ['formula must be a string'],
      };
    }

    if (!formulaText.trim()) {
      return {
        ok: false,
        raw: formulaText,
        inputs: [],
        outputs: [],
        symbols: [],
        errors: ['formula must be a non-empty string'],
      };
    }

    const parts = formulaText.split('==>');
    if (parts.length !== 2) {
      return {
        ok: false,
        raw: formulaText,
        inputs: [],
        outputs: [],
        symbols: [],
        errors: [`formula must contain '==>' exactly once: "${formulaText}"`],
      };
    }

    const [left, right] = parts;
    if (!left.endsWith(' ') || (right.trim() && !right.startsWith(' '))) {
      return {
        ok: false,
        raw: formulaText,
        inputs: [],
        outputs: [],
        symbols: [],
        errors: [
          `formula must use ' ==> ' (or ' ==>' with empty outputs): "${formulaText}"`,
        ],
      };
    }

    const inputRes = parseFormulaSide(left, 'input', false, false);
    const outputRes = parseFormulaSide(right, 'output', true, true);
    const errors = [...inputRes.errors, ...outputRes.errors];
    const symbolSet = new Set();
    for (const t of inputRes.terms) symbolSet.add(t.symbol);
    for (const t of outputRes.terms) symbolSet.add(t.symbol);

    const inputMap = new Map(inputRes.terms.map((t) => [t.symbol, t.count]));
    const outputMap = new Map(outputRes.terms.map((t) => [t.symbol, t.count]));

    return {
      ok: errors.length === 0,
      raw: formulaText,
      inputs: inputRes.terms,
      outputs: outputRes.terms,
      inputMap,
      outputMap,
      symbols: Array.from(symbolSet),
      errors,
    };
  }

  function parseOffer(offerText, kind) {
    const isSell = kind === 'sell';
    if (typeof offerText !== 'string') {
      return {
        ok: false,
        kind,
        raw: String(offerText),
        count: null,
        isUnlimited: true,
        symbol: '',
        price: 0,
        rawPrice: '',
        stockLimit: null,
        errors: ['offer must be a string'],
      };
    }
    if (!offerText.trim()) {
      return {
        ok: false,
        kind,
        raw: offerText,
        count: null,
        isUnlimited: true,
        symbol: '',
        price: 0,
        rawPrice: '',
        stockLimit: null,
        errors: ['offer must be a non-empty string'],
      };
    }

    const match = OFFER_RE.exec(offerText);
    if (!match) {
      return {
        ok: false,
        kind,
        raw: offerText,
        count: null,
        isUnlimited: true,
        symbol: '',
        price: 0,
        rawPrice: '',
        stockLimit: null,
        errors: [
          `offer "${offerText}" must match '[<count>]<symbol>@<price>[/<limit>]'`,
        ],
      };
    }

    const rawCount = match[1];
    const count = rawCount ? Number.parseInt(rawCount, 10) : null;
    const symbol = match[2];
    const rawPrice = match[3];
    const price = Number.parseFloat(rawPrice);
    const rawLimit = match[4];
    const stockLimit = rawLimit !== undefined ? Number.parseInt(rawLimit, 10) : null;

    const errors = [];
    if (count !== null && count <= 0) {
      errors.push(`offer "${offerText}" must have a positive integer count`);
    }
    if (!Number.isFinite(price) || price <= 0) {
      errors.push(`offer "${offerText}" must have a positive decimal price`);
    }
    if (stockLimit !== null) {
      if (isSell) {
        if (stockLimit < 0) {
          errors.push(`offer "${offerText}" must have a non-negative integer minimum stock`);
        }
      } else if (stockLimit <= 0) {
        errors.push(`offer "${offerText}" must have a positive integer max stock`);
      }
    }

    return {
      ok: errors.length === 0,
      kind,
      raw: offerText,
      count,
      isUnlimited: count === null,
      symbol,
      price,
      rawPrice,
      stockLimit,
      errors,
    };
  }

  function parseFirmFormula(spec) {
    if (typeof spec !== 'string') {
      return {
        ok: false,
        raw: String(spec),
        name: '',
        maxIterations: null,
        errors: ['formula entry must be a string'],
      };
    }
    if (!spec.trim()) {
      return {
        ok: false,
        raw: spec,
        name: '',
        maxIterations: null,
        errors: ['formula entry must be a non-empty string'],
      };
    }
    if (spec !== spec.trim()) {
      return {
        ok: false,
        raw: spec,
        name: spec.trim(),
        maxIterations: null,
        errors: [`formula "${spec}" must not have leading or trailing whitespace`],
      };
    }

    if (!spec.includes('*')) {
      return {
        ok: true,
        raw: spec,
        name: spec,
        maxIterations: null,
        errors: [],
      };
    }

    const parts = spec.split('*');
    if (parts.length !== 2) {
      return {
        ok: false,
        raw: spec,
        name: parts[0] || '',
        maxIterations: null,
        errors: [`formula "${spec}" must have the form '<formulaname>[*<max_iterations>]'`],
      };
    }

    const [name, rawLimit] = parts;
    const errors = [];
    if (!name || name !== name.trim()) {
      errors.push(`formula "${spec}" must specify a non-empty formula name before '*'`);
    }
    if (!/^\d+$/.test(rawLimit)) {
      errors.push(`formula "${spec}" max_iterations "${rawLimit}" must be a positive integer`);
    }
    const maxIterations = /^\d+$/.test(rawLimit) ? Number.parseInt(rawLimit, 10) : null;
    if (maxIterations !== null && maxIterations <= 0) {
      errors.push(`formula "${spec}" max_iterations must be a positive integer`);
    }

    return {
      ok: errors.length === 0,
      raw: spec,
      name,
      maxIterations,
      errors,
    };
  }

  function checkKeys(obj, allowed, required, prefix, errors) {
    const keys = Object.keys(obj);
    const unknown = keys.filter((k) => !allowed.has(k)).sort();
    if (unknown.length > 0) {
      errors.push(`${prefix}: unexpected field(s): ${unknown.join(', ')}`);
    }
    const missing = required.filter((k) => !(k in obj)).sort();
    if (missing.length > 0) {
      errors.push(`${prefix}: missing required field(s): ${missing.join(', ')}`);
    }
    return unknown.length === 0 && missing.length === 0;
  }

  function validateSupplyTypes(data) {
    const errors = [];
    if (!Array.isArray(data)) {
      return {
        ok: false,
        supplyTypes: [],
        errors: ['Root value must be a JSON array'],
      };
    }

    const supplyTypes = [];
    const seenSymbols = new Map();

    data.forEach((item, index) => {
      const prefix = `Item [${index}]`;
      if (!isPlainObject(item)) {
        errors.push(`${prefix}: expected an object`);
        return;
      }

      checkKeys(item, SUPPLY_TYPE_ALLOWED, ['name', 'symbol'], prefix, errors);

      let valid = true;
      if ('name' in item) {
        if (typeof item.name !== 'string' || !NON_WHITESPACE_RE.test(item.name)) {
          errors.push(`${prefix}.name: must be a non-empty string`);
          valid = false;
        }
      } else {
        valid = false;
      }

      const description = 'description' in item ? item.description : '';
      if ('description' in item && typeof item.description !== 'string') {
        errors.push(`${prefix}.description: must be a string`);
        valid = false;
      }

      if ('symbol' in item) {
        if (typeof item.symbol !== 'string' || !item.symbol) {
          errors.push(`${prefix}.symbol: must be a non-empty string`);
          valid = false;
        } else if (!SYMBOL_RE.test(item.symbol)) {
          errors.push(`${prefix}.symbol: "${item.symbol}" is not a valid supply symbol`);
          valid = false;
        } else if (seenSymbols.has(item.symbol)) {
          errors.push(
            `${prefix}.symbol: duplicate symbol "${item.symbol}" (first defined at item [${seenSymbols.get(item.symbol)}])`
          );
          valid = false;
        } else {
          seenSymbols.set(item.symbol, index);
        }
      } else {
        valid = false;
      }

      if (valid) {
        supplyTypes.push({
          order: index + 1,
          name: item.name,
          symbol: item.symbol,
          description: typeof description === 'string' ? description : '',
        });
      }
    });

    return {
      ok: errors.length === 0,
      supplyTypes,
      errors,
    };
  }

  function validateFirmTypes(data) {
    const errors = [];
    if (!Array.isArray(data)) {
      return {
        ok: false,
        firmTypes: [],
        errors: ['Root value must be a JSON array'],
      };
    }

    const firmTypes = [];
    const seen = new Map();

    data.forEach((item, index) => {
      const prefix = `Item [${index}]`;
      if (typeof item !== 'string' || !item.trim()) {
        errors.push(`${prefix}: must be a non-empty string`);
        return;
      }
      if (item !== item.trim()) {
        errors.push(`${prefix}: firm type "${item}" must not have leading or trailing whitespace`);
        return;
      }
      if (item === '*') {
        errors.push(`${prefix}: wildcard '*' is reserved and cannot appear in firm-types.json`);
        return;
      }
      if (seen.has(item)) {
        errors.push(
          `${prefix}: duplicate firm type "${item}" (first defined at item [${seen.get(item)}])`
        );
        return;
      }
      seen.set(item, index);
      firmTypes.push(item);
    });

    return {
      ok: errors.length === 0,
      firmTypes,
      errors,
    };
  }

  function validateProductionRules(data) {
    const errors = [];
    if (!Array.isArray(data)) {
      return {
        ok: false,
        productionRules: [],
        errors: ['Root value must be a JSON array'],
      };
    }

    const productionRules = [];
    const seenNames = new Map();

    data.forEach((item, index) => {
      const prefix = `Item [${index}]`;
      if (!isPlainObject(item)) {
        errors.push(`${prefix}: expected an object`);
        return;
      }

      checkKeys(item, PRODUCTION_RULE_ALLOWED, ['name', 'formula', 'firm-types'], prefix, errors);

      let valid = true;
      if ('name' in item) {
        if (typeof item.name !== 'string' || !RULE_NAME_RE.test(item.name)) {
          errors.push(`${prefix}.name: must be a non-empty string without '*' or edge whitespace`);
          valid = false;
        } else if (seenNames.has(item.name)) {
          errors.push(
            `${prefix}.name: duplicate rule name "${item.name}" (first defined at item [${seenNames.get(item.name)}])`
          );
          valid = false;
        } else {
          seenNames.set(item.name, index);
        }
      } else {
        valid = false;
      }

      let parsedFormula = null;
      if ('formula' in item) {
        parsedFormula = parseFormula(item.formula);
        if (!parsedFormula.ok) {
          for (const err of parsedFormula.errors) {
            errors.push(`${prefix}.formula: ${err}`);
          }
          valid = false;
        }
      } else {
        valid = false;
      }

      let firmTypes = [];
      if ('firm-types' in item) {
        const rawFt = item['firm-types'];
        if (rawFt === '*') {
          firmTypes = ['*'];
        } else if (!Array.isArray(rawFt) || rawFt.length === 0) {
          errors.push(`${prefix}.firm-types: must be a non-empty array of firm types or '*'`);
          valid = false;
        } else {
          const seenFt = new Set();
          rawFt.forEach((entry, ftIdx) => {
            if (typeof entry !== 'string' || !entry.trim() || entry !== entry.trim()) {
              errors.push(`${prefix}.firm-types[${ftIdx}]: must be a non-empty trimmed string`);
              valid = false;
              return;
            }
            if (seenFt.has(entry)) {
              errors.push(`${prefix}.firm-types[${ftIdx}]: duplicate firm type "${entry}"`);
              valid = false;
              return;
            }
            seenFt.add(entry);
            firmTypes.push(entry);
          });
          if (seenFt.has('*') && seenFt.size > 1) {
            errors.push(`${prefix}.firm-types: wildcard '*' cannot be combined with specific firm types`);
            valid = false;
          }
        }
      } else {
        valid = false;
      }

      if (valid && parsedFormula) {
        productionRules.push({
          order: index + 1,
          name: item.name,
          formulaRaw: item.formula,
          formula: parsedFormula,
          firmTypes,
          allowsAllFirmTypes: firmTypes.includes('*'),
        });
      }
    });

    return {
      ok: errors.length === 0,
      productionRules,
      errors,
    };
  }

  function validateMarketSection(marketData, knownFirmNames, errors) {
    if (!isPlainObject(marketData)) {
      errors.push('market: must be a JSON object');
      return null;
    }

    const market = {};
    for (const [symbol, record] of Object.entries(marketData)) {
      const prefix = `market.${symbol}`;
      if (!SYMBOL_RE.test(symbol)) {
        errors.push(`${prefix}: invalid supply symbol "${symbol}"`);
      }
      if (!isPlainObject(record)) {
        errors.push(`${prefix}: expected an object`);
        continue;
      }
      checkKeys(
        record,
        MARKET_RECORD_ALLOWED,
        ['market-price', 'buy-offers', 'sell-offers', 'buys', 'sells'],
        prefix,
        errors
      );

      const marketPrice = record['market-price'];
      if (marketPrice !== null && (typeof marketPrice !== 'number' || !Number.isFinite(marketPrice) || marketPrice <= 0)) {
        errors.push(`${prefix}.market-price: must be a positive number or null`);
      }

      const parseOfferRecords = (list, fieldName) => {
        if (!Array.isArray(list)) {
          errors.push(`${prefix}.${fieldName}: must be an array`);
          return [];
        }
        const out = [];
        list.forEach((entry, idx) => {
          const ep = `${prefix}.${fieldName}[${idx}]`;
          if (!isPlainObject(entry)) {
            errors.push(`${ep}: expected an object`);
            return;
          }
          checkKeys(entry, MARKET_OFFER_ALLOWED, ['firm', 'count', 'price'], ep, errors);
          if (typeof entry.firm !== 'string' || !NON_WHITESPACE_RE.test(entry.firm)) {
            errors.push(`${ep}.firm: must be a non-empty string`);
          } else if (knownFirmNames.size > 0 && !knownFirmNames.has(entry.firm)) {
            errors.push(`${ep}.firm: unknown firm "${entry.firm}"`);
          }
          if (!isPositiveInt(entry.count)) {
            errors.push(`${ep}.count: must be a positive integer`);
          }
          if (typeof entry.price !== 'number' || !Number.isFinite(entry.price) || entry.price <= 0) {
            errors.push(`${ep}.price: must be a positive number`);
          }
          out.push({
            firm: String(entry.firm ?? ''),
            count: typeof entry.count === 'number' ? entry.count : 0,
            price: typeof entry.price === 'number' ? entry.price : 0,
          });
        });
        return out;
      };

      const parseActionRecords = (list, fieldName) => {
        if (!Array.isArray(list)) {
          errors.push(`${prefix}.${fieldName}: must be an array`);
          return [];
        }
        const out = [];
        list.forEach((entry, idx) => {
          const ep = `${prefix}.${fieldName}[${idx}]`;
          if (!isPlainObject(entry)) {
            errors.push(`${ep}: expected an object`);
            return;
          }
          checkKeys(entry, MARKET_ACTION_ALLOWED, ['firm', 'count'], ep, errors);
          if (typeof entry.firm !== 'string' || !NON_WHITESPACE_RE.test(entry.firm)) {
            errors.push(`${ep}.firm: must be a non-empty string`);
          } else if (knownFirmNames.size > 0 && !knownFirmNames.has(entry.firm)) {
            errors.push(`${ep}.firm: unknown firm "${entry.firm}"`);
          }
          if (!isPositiveInt(entry.count)) {
            errors.push(`${ep}.count: must be a positive integer`);
          }
          out.push({
            firm: String(entry.firm ?? ''),
            count: typeof entry.count === 'number' ? entry.count : 0,
          });
        });
        return out;
      };

      const buyOffers = parseOfferRecords(record['buy-offers'], 'buy-offers');
      const sellOffers = parseOfferRecords(record['sell-offers'], 'sell-offers');
      const buys = parseActionRecords(record.buys, 'buys');
      const sells = parseActionRecords(record.sells, 'sells');

      const totalBought = buys.reduce((acc, a) => acc + a.count, 0);
      const totalSold = sells.reduce((acc, a) => acc + a.count, 0);

      if (marketPrice === null) {
        if (buys.length > 0 || sells.length > 0) {
          errors.push(`${prefix}: buys and sells must be empty when market-price is null`);
        }
      } else if (totalBought !== totalSold) {
        errors.push(
          `${prefix}: total bought (${totalBought}) does not equal total sold (${totalSold})`
        );
      }

      market[symbol] = {
        symbol,
        marketPrice: typeof marketPrice === 'number' ? marketPrice : null,
        buyOffers,
        sellOffers,
        buys,
        sells,
        totalTraded: totalBought,
      };
    }

    return market;
  }

  function validateSaveData(data) {
    const errors = [];
    if (!isPlainObject(data)) {
      return {
        ok: false,
        save: null,
        errors: ['Root value must be a JSON object'],
      };
    }

    checkKeys(data, SAVE_ALLOWED, ['firms'], 'save', errors);

    if (!Array.isArray(data.firms)) {
      errors.push('firms: must be an array');
      return { ok: false, save: null, errors };
    }

    const firms = [];
    const seenFirmNames = new Map();

    data.firms.forEach((rawFirm, idx) => {
      const prefix = `firms[${idx}]`;
      if (!isPlainObject(rawFirm)) {
        errors.push(`${prefix}: expected an object`);
        return;
      }

      checkKeys(
        rawFirm,
        FIRM_ALLOWED,
        ['name', 'firm-type', 'money', 'supplies', 'formulas'],
        prefix,
        errors
      );

      let name = '';
      if ('name' in rawFirm) {
        if (typeof rawFirm.name !== 'string' || !NON_WHITESPACE_RE.test(rawFirm.name)) {
          errors.push(`${prefix}.name: must be a non-empty string`);
        } else {
          name = rawFirm.name;
          if (seenFirmNames.has(name)) {
            errors.push(
              `${prefix}.name: duplicate firm name "${name}" (first defined at firms[${seenFirmNames.get(name)}])`
            );
          } else {
            seenFirmNames.set(name, idx);
          }
        }
      }

      let firmType = '';
      if ('firm-type' in rawFirm) {
        if (typeof rawFirm['firm-type'] !== 'string' || !FIRM_TYPE_RE.test(rawFirm['firm-type'])) {
          errors.push(
            `${prefix}.firm-type: must be a non-empty trimmed string and not '*'`
          );
        } else {
          firmType = rawFirm['firm-type'];
        }
      }

      let money = 0;
      if ('money' in rawFirm) {
        if (typeof rawFirm.money !== 'number' || !Number.isFinite(rawFirm.money)) {
          errors.push(`${prefix}.money: must be a finite number`);
        } else {
          money = rawFirm.money;
        }
      }

      // Supplies
      const supplies = [];
      const suppliesBySymbol = new Map();
      if (Array.isArray(rawFirm.supplies)) {
        rawFirm.supplies.forEach((entry, sIdx) => {
          const sp = `${prefix}.supplies[${sIdx}]`;
          if (!isPlainObject(entry)) {
            errors.push(`${sp}: expected an object`);
            return;
          }
          checkKeys(entry, FIRM_SUPPLY_ALLOWED, ['symbol', 'count'], sp, errors);
          let sym = '';
          if (typeof entry.symbol !== 'string' || !SYMBOL_RE.test(entry.symbol)) {
            errors.push(`${sp}.symbol: invalid supply symbol`);
          } else {
            sym = entry.symbol;
            if (suppliesBySymbol.has(sym)) {
              errors.push(`${sp}.symbol: duplicate supply symbol "${sym}"`);
            }
          }
          if (!isNonNegativeInt(entry.count)) {
            errors.push(`${sp}.count: must be a non-negative integer`);
          }
          if (sym) {
            const count = typeof entry.count === 'number' ? entry.count : 0;
            supplies.push({ symbol: sym, count, order: sIdx + 1 });
            if (!suppliesBySymbol.has(sym)) {
              suppliesBySymbol.set(sym, count);
            }
          }
        });
      } else if ('supplies' in rawFirm) {
        errors.push(`${prefix}.supplies: must be an array`);
      }

      // Formulas
      const formulas = [];
      if (Array.isArray(rawFirm.formulas)) {
        rawFirm.formulas.forEach((entry, fIdx) => {
          const parsed = parseFirmFormula(entry);
          if (!parsed.ok) {
            for (const err of parsed.errors) {
              errors.push(`${prefix}.formulas[${fIdx}]: ${err}`);
            }
          }
          formulas.push({ ...parsed, order: fIdx + 1 });
        });
      } else if ('formulas' in rawFirm) {
        errors.push(`${prefix}.formulas: must be an array`);
      }

      // Buy offers
      const buyOffers = [];
      if ('buy-offers' in rawFirm) {
        if (!Array.isArray(rawFirm['buy-offers'])) {
          errors.push(`${prefix}.buy-offers: must be an array`);
        } else {
          rawFirm['buy-offers'].forEach((entry, oIdx) => {
            const parsed = parseOffer(entry, 'buy');
            if (!parsed.ok) {
              for (const err of parsed.errors) {
                errors.push(`${prefix}.buy-offers[${oIdx}]: ${err}`);
              }
            }
            buyOffers.push({ ...parsed, order: oIdx + 1 });
          });
        }
      }

      // Sell offers
      const sellOffers = [];
      if ('sell-offers' in rawFirm) {
        if (!Array.isArray(rawFirm['sell-offers'])) {
          errors.push(`${prefix}.sell-offers: must be an array`);
        } else {
          rawFirm['sell-offers'].forEach((entry, oIdx) => {
            const parsed = parseOffer(entry, 'sell');
            if (!parsed.ok) {
              for (const err of parsed.errors) {
                errors.push(`${prefix}.sell-offers[${oIdx}]: ${err}`);
              }
            }
            sellOffers.push({ ...parsed, order: oIdx + 1 });
          });
        }
      }

      firms.push({
        order: idx + 1,
        name: name || `(Unnamed #${idx + 1})`,
        firmType,
        money,
        supplies,
        suppliesBySymbol,
        formulas,
        buyOffers,
        sellOffers,
      });
    });

    const knownFirmNames = new Set(seenFirmNames.keys());
    let market = null;
    if ('market' in data && data.market !== undefined) {
      market = validateMarketSection(data.market, knownFirmNames, errors);
    }

    return {
      ok: errors.length === 0,
      save: {
        firms,
        market,
      },
      errors,
    };
  }

  function validateCrossReferences({ save, supplyTypes, productionRules, firmTypes }) {
    const errors = [];
    const warnings = [];

    const supplySet = supplyTypes ? new Set(supplyTypes.map((s) => s.symbol)) : null;
    const firmTypeSet = firmTypes ? new Set(firmTypes) : null;
    const ruleMap = productionRules
      ? new Map(productionRules.map((r) => [r.name, r]))
      : null;

    if (productionRules && supplySet) {
      for (const rule of productionRules) {
        for (const sym of rule.formula.symbols) {
          if (!supplySet.has(sym)) {
            errors.push(
              `ProductionRules: rule "${rule.name}" references undefined supply symbol "${sym}"`
            );
          }
        }
      }
    }

    if (productionRules && firmTypeSet) {
      for (const rule of productionRules) {
        for (const ft of rule.firmTypes) {
          if (ft !== '*' && !firmTypeSet.has(ft)) {
            errors.push(
              `ProductionRules: rule "${rule.name}" references undefined firm type "${ft}"`
            );
          }
        }
      }
    }

    if (save) {
      if (!supplySet) {
        warnings.push('SupplyTypes.json is not loaded — supply names and symbol checks are unavailable.');
      }
      if (!ruleMap) {
        warnings.push('ProductionRules.json is not loaded — formula expressions and dry-run previews are unavailable.');
      }
      if (!firmTypeSet) {
        warnings.push('firm-types.json is not loaded — firm type validation is unavailable.');
      }

      for (const firm of save.firms) {
        if (firmTypeSet && firm.firmType && !firmTypeSet.has(firm.firmType)) {
          errors.push(
            `Firm "${firm.name}": undefined firm-type "${firm.firmType}"`
          );
        }

        if (supplySet) {
          for (const sup of firm.supplies) {
            if (!supplySet.has(sup.symbol)) {
              errors.push(
                `Firm "${firm.name}": inventory references undefined supply "${sup.symbol}"`
              );
            }
          }
          for (const offer of firm.buyOffers) {
            if (offer.symbol && !supplySet.has(offer.symbol)) {
              errors.push(
                `Firm "${firm.name}": buy-offer "${offer.raw}" references undefined supply "${offer.symbol}"`
              );
            }
          }
          for (const offer of firm.sellOffers) {
            if (offer.symbol && !supplySet.has(offer.symbol)) {
              errors.push(
                `Firm "${firm.name}": sell-offer "${offer.raw}" references undefined supply "${offer.symbol}"`
              );
            }
          }
        }

        if (ruleMap) {
          for (const ff of firm.formulas) {
            if (!ff.name) continue;
            const rule = ruleMap.get(ff.name);
            if (!rule) {
              errors.push(
                `Firm "${firm.name}": formula "${ff.raw}" references undefined production rule "${ff.name}"`
              );
            } else if (
              firm.firmType &&
              !rule.allowsAllFirmTypes &&
              !rule.firmTypes.includes(firm.firmType)
            ) {
              errors.push(
                `Firm "${firm.name}" (${firm.firmType}): rule "${ff.name}" is only permitted for [${rule.firmTypes.join(', ')}]`
              );
            }
          }
        }
      }

      if (save.market && supplySet) {
        for (const sym of Object.keys(save.market)) {
          if (!supplySet.has(sym)) {
            errors.push(`Market summary: undefined supply symbol "${sym}"`);
          }
        }
      }
    }

    return { errors, warnings };
  }

  function classifyJsonFile(data, filename) {
    const lowerName = String(filename || '').toLowerCase();

    if (isPlainObject(data) && Array.isArray(data.firms)) {
      return 'save';
    }

    if (Array.isArray(data)) {
      if (data.length > 0) {
        const first = data[0];
        if (typeof first === 'string') {
          return 'firmTypes';
        }
        if (isPlainObject(first)) {
          if ('formula' in first || 'firm-types' in first) {
            return 'productionRules';
          }
          if ('symbol' in first) {
            return 'supplyTypes';
          }
        }
      }
      // Fallback to filename hints (e.g., empty valid arrays)
      if (lowerName.includes('supply')) return 'supplyTypes';
      if (lowerName.includes('production') || lowerName.includes('rule')) {
        return 'productionRules';
      }
      if (lowerName.includes('firm-type') || lowerName.includes('firmtype')) {
        return 'firmTypes';
      }
    }

    if (lowerName.includes('save')) {
      return 'save';
    }
    return 'unknown';
  }

  return {
    parseSaveFilename,
    parseFormula,
    parseOffer,
    parseFirmFormula,
    validateSupplyTypes,
    validateFirmTypes,
    validateProductionRules,
    validateSaveData,
    validateCrossReferences,
    classifyJsonFile,
  };
});
