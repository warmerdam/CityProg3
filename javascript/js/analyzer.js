(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.CityProg3 = root.CityProg3 || {};
    Object.assign(root.CityProg3, factory());
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function buildLookupMaps({ supplyTypes, productionRules, firmTypes }) {
    const supplyMap = new Map();
    if (Array.isArray(supplyTypes)) {
      for (const st of supplyTypes) {
        supplyMap.set(st.symbol, st);
      }
    }

    const ruleMap = new Map();
    if (Array.isArray(productionRules)) {
      for (const rule of productionRules) {
        ruleMap.set(rule.name, rule);
      }
    }

    const firmTypeSet = Array.isArray(firmTypes) ? new Set(firmTypes) : null;

    return { supplyMap, ruleMap, firmTypeSet };
  }

  function computeFirmMarketActivity(firmName, market) {
    const entries = [];
    let totalSpent = 0;
    let totalEarned = 0;
    let totalBoughtUnits = 0;
    let totalSoldUnits = 0;

    if (!market) {
      return {
        entries,
        totalSpent,
        totalEarned,
        netCashflow: 0,
        totalBoughtUnits,
        totalSoldUnits,
      };
    }

    for (const [symbol, rec] of Object.entries(market)) {
      const buyOffers = rec.buyOffers.filter((o) => o.firm === firmName);
      const sellOffers = rec.sellOffers.filter((o) => o.firm === firmName);
      const buys = rec.buys.filter((a) => a.firm === firmName);
      const sells = rec.sells.filter((a) => a.firm === firmName);

      if (
        buyOffers.length === 0 &&
        sellOffers.length === 0 &&
        buys.length === 0 &&
        sells.length === 0
      ) {
        continue;
      }

      const boughtCount = buys.reduce((acc, a) => acc + a.count, 0);
      const soldCount = sells.reduce((acc, a) => acc + a.count, 0);
      const price = rec.marketPrice;
      const spent = price !== null ? boughtCount * price : 0;
      const earned = price !== null ? soldCount * price : 0;

      totalSpent += spent;
      totalEarned += earned;
      totalBoughtUnits += boughtCount;
      totalSoldUnits += soldCount;

      entries.push({
        symbol,
        marketPrice: price,
        buyOffers,
        sellOffers,
        boughtCount,
        soldCount,
        spent,
        earned,
      });
    }

    return {
      entries,
      totalSpent,
      totalEarned,
      netCashflow: totalEarned - totalSpent,
      totalBoughtUnits,
      totalSoldUnits,
    };
  }

  function computeEconomySummary(save, supplyTypes) {
    if (!save) {
      return null;
    }

    let totalMoney = 0;
    let totalSupplyUnits = 0;
    const firmsByType = new Map();
    const suppliesAcrossEconomy = new Map();
    const firmsUsingRule = new Map();

    for (const firm of save.firms) {
      totalMoney += firm.money;
      firmsByType.set(firm.firmType, (firmsByType.get(firm.firmType) || 0) + 1);

      for (const sup of firm.supplies) {
        totalSupplyUnits += sup.count;
        if (!suppliesAcrossEconomy.has(sup.symbol)) {
          suppliesAcrossEconomy.set(sup.symbol, {
            symbol: sup.symbol,
            totalCount: 0,
            firmCount: 0,
            holders: [],
          });
        }
        const agg = suppliesAcrossEconomy.get(sup.symbol);
        agg.totalCount += sup.count;
        if (sup.count > 0) {
          agg.firmCount += 1;
          agg.holders.push({ firmName: firm.name, count: sup.count });
        }
      }

      for (const ff of firm.formulas) {
        if (!ff.name) continue;
        if (!firmsUsingRule.has(ff.name)) {
          firmsUsingRule.set(ff.name, []);
        }
        const list = firmsUsingRule.get(ff.name);
        if (!list.includes(firm.name)) {
          list.push(firm.name);
        }
      }
    }

    let marketActiveSupplies = 0;
    let marketClearedSupplies = 0;
    let marketTotalUnits = 0;
    let marketTotalValue = 0;

    if (save.market) {
      for (const rec of Object.values(save.market)) {
        marketActiveSupplies += 1;
        if (rec.marketPrice !== null && rec.totalTraded > 0) {
          marketClearedSupplies += 1;
          marketTotalUnits += rec.totalTraded;
          marketTotalValue += rec.totalTraded * rec.marketPrice;
        }
      }
    }

    return {
      firmCount: save.firms.length,
      totalMoney,
      distinctSuppliesHeld: suppliesAcrossEconomy.size,
      totalSupplyUnits,
      firmsByType,
      suppliesAcrossEconomy,
      firmsUsingRule,
      hasMarket: Boolean(save.market),
      marketActiveSupplies,
      marketClearedSupplies,
      marketTotalUnits,
      marketTotalValue,
      definedSupplyCount: Array.isArray(supplyTypes) ? supplyTypes.length : null,
    };
  }

  function computeSupplyPriceMap(save, productionRules) {
    const priceMap = new Map();
    if (!save) {
      return priceMap;
    }

    // Tier 1: Direct clearing market prices from save.market
    if (save.market) {
      for (const [symbol, rec] of Object.entries(save.market)) {
        if (
          rec.marketPrice !== null &&
          typeof rec.marketPrice === 'number' &&
          Number.isFinite(rec.marketPrice) &&
          rec.marketPrice > 0
        ) {
          priceMap.set(symbol, {
            symbol,
            price: rec.marketPrice,
            source: 'market',
            isEstimated: false,
            detail: 'Last market clearing price',
          });
        }
      }
    }

    // Tier 2: Production formulas with known prices for consumed inputs (ignoring non-consumed inputs)
    if (Array.isArray(productionRules) && productionRules.length > 0) {
      const eligibleRules = [];
      for (const rule of productionRules) {
        if (!rule || !rule.formula || !rule.formula.ok) continue;
        const consumedInputs = [];
        const netOutputs = [];
        for (const sym of rule.formula.symbols) {
          const inp = rule.formula.inputMap.get(sym) || 0;
          const out = rule.formula.outputMap.get(sym) || 0;
          const net = Math.round((out - inp) * 1e9) / 1e9;
          if (net < 0) {
            consumedInputs.push({ symbol: sym, count: -net });
          } else if (net > 0) {
            netOutputs.push({ symbol: sym, count: net });
          }
        }
        // Practical formula valuation: single net output (not GOLD) and at least one consumed input
        if (
          netOutputs.length === 1 &&
          netOutputs[0].symbol !== 'GOLD' &&
          consumedInputs.length > 0
        ) {
          eligibleRules.push({
            rule,
            targetSymbol: netOutputs[0].symbol,
            outputCount: netOutputs[0].count,
            consumedInputs,
          });
        }
      }

      // Fixed-point passes: pass 1 resolves directly from market prices, subsequent passes propagate
      for (let pass = 0; pass < eligibleRules.length; pass += 1) {
        const candidates = new Map();
        for (const item of eligibleRules) {
          if (priceMap.has(item.targetSymbol)) continue;

          let totalCost = 0;
          let allKnown = true;
          for (const ci of item.consumedInputs) {
            if (ci.symbol === 'GOLD') {
              totalCost += ci.count * 1.0;
            } else {
              const entry = priceMap.get(ci.symbol);
              if (!entry || entry.price <= 0) {
                allKnown = false;
                break;
              }
              totalCost += ci.count * entry.price;
            }
          }

          if (!allKnown || totalCost <= 0) continue;

          const unitCost = Math.round((totalCost / item.outputCount) * 1e9) / 1e9;
          const prev = candidates.get(item.targetSymbol);
          if (!prev || unitCost < prev.price) {
            const consumedDesc = item.consumedInputs
              .map((ci) => `${ci.count}${ci.symbol}`)
              .join(' + ');
            candidates.set(item.targetSymbol, {
              symbol: item.targetSymbol,
              price: unitCost,
              source: 'formula',
              isEstimated: true,
              ruleName: item.rule.name,
              detail: `Estimated from formula "${item.rule.name}" (consumed: ${consumedDesc})`,
            });
          }
        }

        if (candidates.size === 0) break;
        for (const [sym, entry] of candidates.entries()) {
          priceMap.set(sym, entry);
        }
      }
    }

    // Tier 3: Lowest market offer made for the supply
    if (save.market) {
      for (const [symbol, rec] of Object.entries(save.market)) {
        if (priceMap.has(symbol)) continue;
        let lowest = Infinity;
        for (const o of rec.buyOffers) {
          if (typeof o.price === 'number' && o.price > 0 && o.price < lowest) {
            lowest = o.price;
          }
        }
        for (const o of rec.sellOffers) {
          if (typeof o.price === 'number' && o.price > 0 && o.price < lowest) {
            lowest = o.price;
          }
        }
        if (Number.isFinite(lowest)) {
          priceMap.set(symbol, {
            symbol,
            price: lowest,
            source: 'offer',
            isEstimated: true,
            detail: 'Estimated from lowest market offer',
          });
        }
      }
    } else if (Array.isArray(save.firms)) {
      const lowestBySymbol = new Map();
      for (const firm of save.firms) {
        for (const list of [firm.buyOffers, firm.sellOffers]) {
          for (const o of list) {
            if (!o.ok || !o.symbol || !(o.price > 0)) continue;
            const prev = lowestBySymbol.get(o.symbol);
            if (prev === undefined || o.price < prev) {
              lowestBySymbol.set(o.symbol, o.price);
            }
          }
        }
      }
      for (const [symbol, lowest] of lowestBySymbol.entries()) {
        if (!priceMap.has(symbol)) {
          priceMap.set(symbol, {
            symbol,
            price: lowest,
            source: 'offer',
            isEstimated: true,
            detail: 'Estimated from lowest firm offer',
          });
        }
      }
    }

    return priceMap;
  }

  function computeFirmSummary(firm, save, productionRules, precomputedPriceMap) {
    const distinctSupplies = firm.supplies.length;
    const totalSupplyUnits = firm.supplies.reduce((acc, s) => acc + s.count, 0);
    const priceMap =
      precomputedPriceMap || computeSupplyPriceMap(save, productionRules);

    let estimatedInventoryValue = 0;
    let pricedSupplyCount = 0;
    let hasEstimatedPrices = false;
    for (const sup of firm.supplies) {
      const entry = priceMap.get(sup.symbol);
      if (entry && entry.price > 0 && sup.count > 0) {
        estimatedInventoryValue += sup.count * entry.price;
        pricedSupplyCount += 1;
        if (entry.isEstimated) {
          hasEstimatedPrices = true;
        }
      }
    }

    const marketActivity = computeFirmMarketActivity(
      firm.name,
      save ? save.market : null
    );

    const topSupplies = [...firm.supplies]
      .filter((s) => s.count > 0)
      .sort((a, b) => b.count - a.count)
      .slice(0, 5);

    return {
      distinctSupplies,
      totalSupplyUnits,
      buyOfferCount: firm.buyOffers.length,
      sellOfferCount: firm.sellOffers.length,
      formulaCount: firm.formulas.length,
      estimatedInventoryValue,
      pricedSupplyCount,
      hasEstimatedPrices,
      marketActivity,
      topSupplies,
    };
  }

  function simulateFirmProductionDryRun(firm, ruleMap) {
    if (!ruleMap || ruleMap.size === 0) {
      return null;
    }

    const workingSupplies = new Map();
    for (const sup of firm.supplies) {
      workingSupplies.set(sup.symbol, sup.count);
    }

    const accumulatedOutputs = new Map();
    let projectedGoldMoney = 0;
    const steps = [];

    for (const ff of firm.formulas) {
      const rule = ff.name ? ruleMap.get(ff.name) : null;
      if (!rule) {
        steps.push({
          order: ff.order,
          raw: ff.raw,
          name: ff.name,
          maxIterations: ff.maxIterations,
          rule: null,
          status: 'missing-rule',
          iterations: 0,
          maxPossibleByInputs: 0,
          cappedByMax: false,
          limitingSymbols: [],
          consumed: [],
          produced: [],
        });
        continue;
      }

      const allowed =
        rule.allowsAllFirmTypes ||
        (firm.firmType && rule.firmTypes.includes(firm.firmType));

      if (!allowed) {
        steps.push({
          order: ff.order,
          raw: ff.raw,
          name: ff.name,
          maxIterations: ff.maxIterations,
          rule,
          status: 'disallowed',
          iterations: 0,
          maxPossibleByInputs: 0,
          cappedByMax: false,
          limitingSymbols: [],
          consumed: [],
          produced: [],
        });
        continue;
      }

      let maxPossible = Infinity;
      const inputDetails = [];
      for (const inp of rule.formula.inputs) {
        const available = workingSupplies.get(inp.symbol) || 0;
        const possible = Math.floor(available / inp.count);
        inputDetails.push({
          symbol: inp.symbol,
          requiredPerRun: inp.count,
          available,
          possible,
        });
        if (possible < maxPossible) {
          maxPossible = possible;
        }
      }
      if (!Number.isFinite(maxPossible)) {
        maxPossible = 0;
      }

      const limitingSymbols = inputDetails
        .filter((d) => d.possible === maxPossible)
        .map((d) => d.symbol);

      const iterations =
        ff.maxIterations !== null
          ? Math.min(maxPossible, ff.maxIterations)
          : maxPossible;
      const cappedByMax =
        ff.maxIterations !== null && maxPossible > ff.maxIterations;

      const consumed = [];
      const produced = [];

      if (iterations > 0) {
        for (const inp of rule.formula.inputs) {
          const used = iterations * inp.count;
          workingSupplies.set(
            inp.symbol,
            (workingSupplies.get(inp.symbol) || 0) - used
          );
          consumed.push({ symbol: inp.symbol, count: used });
        }

        for (const out of rule.formula.outputs) {
          // Use precision rounding to avoid 1.01 * 3 = 3.0300000000000002 artifacts
          const total = Math.round(iterations * out.count * 1e9) / 1e9;
          produced.push({
            symbol: out.symbol,
            count: total,
            isGold: out.symbol === 'GOLD',
          });
          if (out.symbol === 'GOLD') {
            projectedGoldMoney = Math.round((projectedGoldMoney + total) * 1e9) / 1e9;
          } else {
            const prev = accumulatedOutputs.get(out.symbol) || 0;
            accumulatedOutputs.set(
              out.symbol,
              Math.round((prev + total) * 1e9) / 1e9
            );
          }
        }
      }

      steps.push({
        order: ff.order,
        raw: ff.raw,
        name: ff.name,
        maxIterations: ff.maxIterations,
        rule,
        status: iterations > 0 ? 'ready' : 'blocked',
        iterations,
        maxPossibleByInputs: maxPossible,
        cappedByMax,
        limitingSymbols,
        inputDetails,
        consumed,
        produced,
      });
    }

    const totalOutputs = [];
    for (const [symbol, amount] of accumulatedOutputs.entries()) {
      const floorVal = Math.floor(amount);
      const frac = Math.round((amount - floorVal) * 1e6) / 1e6;
      totalOutputs.push({
        symbol,
        amount,
        isFractional: frac > 0,
        floorVal,
        ceilVal: frac > 0 ? floorVal + 1 : floorVal,
        chanceOfCeilPct: frac > 0 ? Math.round(frac * 1000) / 10 : 0,
      });
    }

    return {
      steps,
      totalOutputs,
      projectedGoldMoney,
      remainingInputs: workingSupplies,
    };
  }

  function annotateFirmOffers(firm, kind, market) {
    const offers = kind === 'buy' ? firm.buyOffers : firm.sellOffers;
    // Track cumulative stock/cash reservation per symbol across offers of the same symbol
    const reservedBySymbol = new Map();
    const spentBySymbol = new Map();

    return offers.map((offer) => {
      const currentStock = firm.suppliesBySymbol.get(offer.symbol) || 0;
      const alreadyReserved = reservedBySymbol.get(offer.symbol) || 0;
      const marketRec = market && offer.symbol ? market[offer.symbol] : null;
      const marketPrice = marketRec ? marketRec.marketPrice : null;

      let effectiveMaxCount = offer.count; // null means unlimited
      let constraintNote = '';
      let isZeroEffective = false;

      if (kind === 'sell') {
        const remainingAvailable = Math.max(0, currentStock - alreadyReserved);
        const floor = offer.stockLimit !== null ? offer.stockLimit : 0;
        const sellableAboveFloor = Math.max(0, remainingAvailable - floor);
        const capped =
          offer.count !== null
            ? Math.min(offer.count, sellableAboveFloor)
            : sellableAboveFloor;
        effectiveMaxCount = capped;
        reservedBySymbol.set(offer.symbol, alreadyReserved + capped);
        if (capped === 0) {
          isZeroEffective = true;
          if (currentStock === 0) {
            constraintNote = 'No stock held';
          } else if (offer.stockLimit !== null && remainingAvailable <= offer.stockLimit) {
            constraintNote = `At/below min floor (${offer.stockLimit})`;
          } else {
            constraintNote = 'All stock reserved by earlier offers';
          }
        } else if (offer.count !== null && capped < offer.count) {
          constraintNote = `Stock caps offer to ${capped} of ${offer.count}`;
        }
      } else {
        // Buy offer: check stock_limit (max_stock) and remaining money for this symbol
        let maxByStock = Infinity;
        if (offer.stockLimit !== null) {
          const projectedStock = currentStock + alreadyReserved;
          maxByStock = Math.max(0, offer.stockLimit - projectedStock);
        }
        const alreadySpent = spentBySymbol.get(offer.symbol) || 0;
        const remainingMoney = Math.max(0, firm.money - alreadySpent);
        const maxByMoney =
          offer.price > 0 ? Math.floor(remainingMoney / offer.price) : 0;
        const baseLimit = offer.count !== null ? offer.count : Infinity;
        const capped = Math.min(baseLimit, maxByStock, maxByMoney);
        effectiveMaxCount = Number.isFinite(capped) ? capped : null;
        if (Number.isFinite(capped) && capped > 0) {
          reservedBySymbol.set(offer.symbol, alreadyReserved + capped);
          spentBySymbol.set(offer.symbol, alreadySpent + capped * offer.price);
        }
        if (capped === 0) {
          isZeroEffective = true;
          if (maxByStock === 0) {
            constraintNote = `Stock (${currentStock + alreadyReserved}) already at/above max (${offer.stockLimit})`;
          } else if (maxByMoney === 0) {
            constraintNote = `Insufficient cash ($${remainingMoney.toFixed(2)} < $${offer.price})`;
          }
        } else if (
          offer.stockLimit !== null &&
          maxByStock < baseLimit &&
          maxByStock <= maxByMoney
        ) {
          constraintNote = `Max stock (${offer.stockLimit}) caps bid to ${capped}`;
        }
      }

      return {
        ...offer,
        currentStock,
        marketPrice,
        effectiveMaxCount,
        constraintNote,
        isZeroEffective,
      };
    });
  }

  return {
    buildLookupMaps,
    computeSupplyPriceMap,
    computeFirmMarketActivity,
    computeEconomySummary,
    computeFirmSummary,
    simulateFirmProductionDryRun,
    annotateFirmOffers,
  };
});
