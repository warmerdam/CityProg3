(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./analyzer.js'));
  } else {
    root.CityProg3 = root.CityProg3 || {};
    Object.assign(root.CityProg3, factory(root.CityProg3));
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (analyzer) {
  'use strict';

  function escapeHtml(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatMoney(amount) {
    if (typeof amount !== 'number' || !Number.isFinite(amount)) return '—';
    const neg = amount < 0;
    const abs = Math.abs(amount);
    const formatted = abs.toLocaleString('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    return `${neg ? '-$' : '$'}${formatted}`;
  }

  function formatPrice(price) {
    if (typeof price !== 'number' || !Number.isFinite(price)) return '—';
    // Show up to 4 decimals without trailing unnecessary zeros, minimum 2 if fractional or integer
    const s = Number.isInteger(price)
      ? price.toFixed(2)
      : price.toLocaleString('en-US', {
          minimumFractionDigits: 2,
          maximumFractionDigits: 4,
        });
    return `$${s}`;
  }

  function formatInt(n) {
    if (typeof n !== 'number' || !Number.isFinite(n)) return '—';
    return n.toLocaleString('en-US');
  }

  function formatNumber(n) {
    if (typeof n !== 'number' || !Number.isFinite(n)) return '—';
    if (Number.isInteger(n)) return n.toLocaleString('en-US');
    return n.toLocaleString('en-US', { maximumFractionDigits: 4 });
  }

  function typeBadgeHtml(firmType) {
    const safe = escapeHtml(firmType || 'unknown');
    const slug = String(firmType || '')
      .toLowerCase()
      .replace(/[^a-z0-9_-]/g, '');
    return `<span class="type-badge type-badge--${slug}">${safe}</span>`;
  }

  function supplyDisplayName(symbol, supplyMap) {
    const def = supplyMap.get(symbol);
    return def ? def.name : '';
  }

  function renderFormulaEquation(formula, supplyMap, missingSymbols) {
    if (!formula) {
      return `<div class="formula-eq"><span class="card-subtitle">Load <code>ProductionRules.json</code> to view formula terms.</span></div>`;
    }
    const inputSyms = new Set(formula.inputs.map((t) => t.symbol));
    const outputSyms = new Set(formula.outputs.map((t) => t.symbol));
    const missingSet = new Set(missingSymbols || []);

    const renderTerms = (terms, side) => {
      if (terms.length === 0) {
        return `<span class="badge badge-neutral">Pure consumption (no outputs)</span>`;
      }
      return terms
        .map((t, idx) => {
          const def = supplyMap.get(t.symbol);
          const isCatalyst = inputSyms.has(t.symbol) && outputSyms.has(t.symbol);
          const isGold = side === 'output' && t.symbol === 'GOLD';
          const isMissing = side === 'input' && missingSet.has(t.symbol);

          const classes = ['formula-term'];
          if (isMissing) classes.push('formula-term--missing');
          else if (isGold) classes.push('formula-term--gold');
          else if (isCatalyst) classes.push('formula-term--catalyst');

          const titleParts = [];
          if (def) titleParts.push(`${def.name}${def.description ? ' — ' + def.description : ''}`);
          if (isCatalyst) titleParts.push('Durable capital / catalyst (appears on both sides)');
          if (isGold) titleParts.push('Converts 1:1 into firm money');
          if (t.isFractional) titleParts.push('Fractional output uses probabilistic rounding');
          if (isMissing) titleParts.push('Limiting input with current firm inventory');

          const prefix = idx > 0 ? `<span class="formula-op">+</span>` : '';
          const goldTag = isGold ? ' &rarr; $' : '';
          return `${prefix}<span class="${classes.join(' ')}" title="${escapeHtml(titleParts.join(' | '))}">${escapeHtml(t.rawCount)}${escapeHtml(t.symbol)}${goldTag}</span>`;
        })
        .join('');
    };

    return `
      <div class="formula-eq">
        ${renderTerms(formula.inputs, 'input')}
        <span class="formula-arrow" aria-label="produces">==&gt;</span>
        ${renderTerms(formula.outputs, 'output')}
      </div>
    `;
  }

  function renderTopBar(state, store) {
    const saveBadge = state.saveMeta
      ? `<span>${escapeHtml(state.saveMeta.filename)}</span>
         <span class="gen-pill" title="Save generation number">Gen ${escapeHtml(state.saveMeta.generation)}</span>`
      : 'No save loaded';

    const saveBadgeClass = state.saveMeta
      ? 'save-badge'
      : 'save-badge save-badge--empty';

    const errCount = store.getErrorCount();
    const warnCount = state.crossWarnings.length;
    let statusLabel = 'Status';
    let statusClass = 'btn btn-status';
    if (!state.save && !state.supplyTypes && !state.productionRules && !state.firmTypes) {
      statusLabel = 'No files loaded';
    } else if (errCount > 0) {
      statusLabel = `${errCount} Error${errCount === 1 ? '' : 's'}`;
      statusClass = 'btn btn-status btn-status--err';
    } else if (warnCount > 0) {
      statusLabel = `Valid (${warnCount} note${warnCount === 1 ? '' : 's'})`;
      statusClass = 'btn btn-status btn-status--warn';
    } else {
      statusLabel = 'Valid ✓';
      statusClass = 'btn btn-status btn-status--ok';
    }

    const defsLoadedCount =
      (state.supplyTypes ? 1 : 0) +
      (state.productionRules ? 1 : 0) +
      (state.firmTypes ? 1 : 0);

    const marketCount =
      state.save && state.save.market
        ? Object.keys(state.save.market).length
        : 0;

    const tabs = [
      {
        id: 'firms',
        label: 'Firm List',
        count: state.save ? String(state.save.firms.length) : null,
      },
    ];

    if (state.selectedFirmName && state.save) {
      tabs.push({
        id: 'firm',
        label: `Firm: ${state.selectedFirmName}`,
        count: null,
      });
    }

    tabs.push({
      id: 'market',
      label: 'Market Summary',
      count: state.save && state.save.market ? String(marketCount) : null,
    });

    tabs.push({
      id: 'definitions',
      label: 'Definitions',
      count: `${defsLoadedCount}/3`,
    });

    const navHtml = tabs
      .map((tab) => {
        const active = state.activeView === tab.id ? 'is-active' : '';
        const countBadge =
          tab.count !== null
            ? `<span class="nav-count">${escapeHtml(tab.count)}</span>`
            : '';
        return `<button type="button" class="nav-tab ${active}" data-nav="${escapeHtml(tab.id)}">${escapeHtml(tab.label)}${countBadge}</button>`;
      })
      .join('');

    return { saveBadge, saveBadgeClass, statusLabel, statusClass, navHtml };
  }

  function renderValidationDrawer(state, store) {
    const cards = [
      {
        label: 'Save File',
        loaded: Boolean(state.save),
        detail: state.saveMeta
          ? `${state.saveMeta.filename} (gen ${state.saveMeta.generation}, ${state.save.firms.length} firms)`
          : 'Not loaded',
        errors: state.saveErrors.length,
      },
      {
        label: 'SupplyTypes.json',
        loaded: Boolean(state.supplyTypes),
        detail: state.supplyTypes
          ? `${state.supplyTypesMeta.filename} (${state.supplyTypes.length} supplies)`
          : 'Not loaded',
        errors: state.supplyTypesErrors.length,
      },
      {
        label: 'ProductionRules.json',
        loaded: Boolean(state.productionRules),
        detail: state.productionRules
          ? `${state.productionRulesMeta.filename} (${state.productionRules.length} rules)`
          : 'Not loaded',
        errors: state.productionRulesErrors.length,
      },
      {
        label: 'firm-types.json',
        loaded: Boolean(state.firmTypes),
        detail: state.firmTypes
          ? `${state.firmTypesMeta.filename} (${state.firmTypes.length} types)`
          : 'Not loaded',
        errors: state.firmTypesErrors.length,
      },
    ];

    const cardsHtml = cards
      .map((c) => {
        let badge = `<span class="badge badge-neutral">Missing</span>`;
        if (c.errors > 0) {
          badge = `<span class="badge badge-err">${c.errors} error${c.errors === 1 ? '' : 's'}</span>`;
        } else if (c.loaded) {
          badge = `<span class="badge badge-ok">Loaded</span>`;
        }
        return `
          <div class="file-status-card">
            <div class="file-status-card__top">
              <span class="file-status-card__label">${escapeHtml(c.label)}</span>
              ${badge}
            </div>
            <div class="file-status-card__detail" title="${escapeHtml(c.detail)}">${escapeHtml(c.detail)}</div>
          </div>
        `;
      })
      .join('');

    const issueGroups = store.getAllValidationIssues();
    let issuesHtml = '';
    if (issueGroups.length === 0) {
      issuesHtml = `<div class="card-subtitle">All loaded files match the CityProg3 schemas and cross-file constraints.</div>`;
    } else {
      issuesHtml = issueGroups
        .map((group) => {
          const cls =
            group.level === 'error'
              ? 'validation-group validation-group--error'
              : 'validation-group validation-group--warning';
          const items = group.items
            .map((msg) => `<li>${escapeHtml(msg)}</li>`)
            .join('');
          return `
            <div class="${cls}">
              <h4>${escapeHtml(group.source)} (${group.items.length})</h4>
              <ul>${items}</ul>
            </div>
          `;
        })
        .join('');
    }

    return `
      <div class="validation-inner">
        <div class="file-status-grid">${cardsHtml}</div>
        ${issuesHtml}
      </div>
    `;
  }

  function renderWelcome(state) {
    const serverSaves =
      state.availableServerFiles && Array.isArray(state.availableServerFiles.saves)
        ? state.availableServerFiles.saves
        : [];

    const quickListHtml =
      serverSaves.length > 0
        ? `
          <div class="welcome-quick-list">
            <h3>Available Save Files in <code>saves/</code></h3>
            <div class="quick-save-grid">
              ${serverSaves
                .map(
                  (f) => `
                <button type="button" class="quick-save-btn" data-quick-save="${escapeHtml(f.path)}">
                  <span>${escapeHtml(f.name)}</span>
                  <span class="badge badge-neutral">Load &rarr;</span>
                </button>`
                )
                .join('')}
            </div>
          </div>
        `
        : '';

    return `
      <section class="welcome-card">
        <h1>Inspect CityProg3 Save &amp; Definition Files</h1>
        <p>
          Open any CityProg3 save JSON file to browse all firms, inspect individual firm balances,
          supplies, buy &amp; sell offers, production formula orders, and market history.
          You can also drag and drop files directly onto this page.
        </p>
        <div class="welcome-actions">
          <button type="button" class="btn btn-primary" data-trigger="open-save">Open Save File…</button>
          <button type="button" class="btn btn-secondary" data-trigger="open-defs">Load Definition Files…</button>
        </div>
        ${quickListHtml}
        <div class="welcome-hints">
          <div class="hint-box">
            <strong>Save Files (<code>saves/*.json</code>)</strong>
            Displays firms in save order, cash balances, inventories, buy/sell offers, formulas, and optional market summaries.
          </div>
          <div class="hint-box">
            <strong>Definitions (<code>definitions/*.json</code>)</strong>
            Load <code>SupplyTypes.json</code>, <code>ProductionRules.json</code>, and <code>firm-types.json</code> to enrich names, equations, validation, and production dry-runs.
          </div>
          <div class="hint-box">
            <strong>Works Directly in Browser</strong>
            Files are parsed and validated entirely client-side — works over <code>file://</code> or local HTTP.
          </div>
        </div>
      </section>
    `;
  }

  function renderFirmListTableSection(state) {
    const lookups = analyzer.buildLookupMaps(state);
    const econ = analyzer.computeEconomySummary(state.save, state.supplyTypes);

    // Build rows with computed summaries
    const rows = state.save.firms.map((firm) => ({
      firm,
      summary: analyzer.computeFirmSummary(firm, state.save),
    }));

    // Filter
    const q = state.firmSearch.trim().toLowerCase();
    const filtered = rows.filter(({ firm }) => {
      if (state.firmTypeFilter !== 'all' && firm.firmType !== state.firmTypeFilter) {
        return false;
      }
      if (!q) return true;
      if (firm.name.toLowerCase().includes(q)) return true;
      if (firm.firmType.toLowerCase().includes(q)) return true;
      for (const s of firm.supplies) {
        if (s.symbol.toLowerCase().includes(q)) return true;
        const def = lookups.supplyMap.get(s.symbol);
        if (def && def.name.toLowerCase().includes(q)) return true;
      }
      for (const f of firm.formulas) {
        if (f.raw.toLowerCase().includes(q)) return true;
      }
      return false;
    });

    // Sort
    const dir = state.firmSortDir === 'desc' ? -1 : 1;
    filtered.sort((a, b) => {
      switch (state.firmSortBy) {
        case 'name':
          return dir * a.firm.name.localeCompare(b.firm.name);
        case 'type':
          return (
            dir * a.firm.firmType.localeCompare(b.firm.firmType) ||
            a.firm.order - b.firm.order
          );
        case 'money':
          return dir * (a.firm.money - b.firm.money);
        case 'sales':
          return (
            dir *
            (a.summary.marketActivity.totalEarned -
              b.summary.marketActivity.totalEarned)
          );
        case 'purchases':
          return (
            dir *
            (a.summary.marketActivity.totalSpent -
              b.summary.marketActivity.totalSpent)
          );
        case 'formulas':
          return dir * (a.summary.formulaCount - b.summary.formulaCount);
        case 'order':
        default:
          return dir * (a.firm.order - b.firm.order);
      }
    });

    const tbodyHtml =
      filtered.length === 0
        ? `<tr><td colspan="7" class="empty-note">No firms match the current search or filter.</td></tr>`
        : filtered
            .map(({ firm, summary }) => {
              const ma = summary.marketActivity;
              const salesHtml = !econ.hasMarket
                ? `<span class="card-subtitle" title="No market phase recorded in this save">&mdash;</span>`
                : ma.totalEarned > 0
                  ? `<span class="money-val" title="${formatInt(ma.totalSoldUnits)} unit${ma.totalSoldUnits === 1 ? '' : 's'} sold in last market phase">${formatMoney(ma.totalEarned)}</span>`
                  : `<span class="card-subtitle num">${formatMoney(0)}</span>`;

              const purchasesHtml = !econ.hasMarket
                ? `<span class="card-subtitle" title="No market phase recorded in this save">&mdash;</span>`
                : ma.totalSpent > 0
                  ? `<span class="money-val money-neg" title="${formatInt(ma.totalBoughtUnits)} unit${ma.totalBoughtUnits === 1 ? '' : 's'} bought in last market phase">${formatMoney(ma.totalSpent)}</span>`
                  : `<span class="card-subtitle num">${formatMoney(0)}</span>`;

              const supplyChips =
                firm.supplies.length === 0
                  ? `<span class="card-subtitle">None</span>`
                  : firm.supplies
                      .map((s) => {
                        const def = lookups.supplyMap.get(s.symbol);
                        const title = def ? `${def.name} (${s.symbol})` : s.symbol;
                        return `<span class="supply-chip" title="${escapeHtml(title)}"><span class="supply-chip__count">${formatInt(s.count)}</span><span class="supply-chip__sym">${escapeHtml(s.symbol)}</span></span>`;
                      })
                      .join('');

              const formulaChips =
                firm.formulas.length === 0
                  ? `<span class="card-subtitle">None</span>`
                  : firm.formulas
                      .map(
                        (ff) =>
                          `<span class="badge badge-neutral mono">${escapeHtml(ff.raw)}</span>`
                      )
                      .join('');

              return `
                <tr class="firm-row" tabindex="0" data-select-firm="${escapeHtml(firm.name)}">
                  <td>
                    <span class="order-badge" title="Save file order #${firm.order} (tie-breaking priority in Market Phase)">#${firm.order}</span>
                  </td>
                  <td>
                    <div class="firm-name-cell">
                      <button type="button" class="firm-link" data-select-firm="${escapeHtml(firm.name)}">${escapeHtml(firm.name)}</button>
                      <div>${typeBadgeHtml(firm.firmType)}</div>
                    </div>
                  </td>
                  <td class="num">
                    <span class="money-val">${formatMoney(firm.money)}</span>
                  </td>
                  <td class="num">${salesHtml}</td>
                  <td class="num">${purchasesHtml}</td>
                  <td>
                    <div class="chip-list">${supplyChips}</div>
                  </td>
                  <td>
                    <div class="chip-list">${formulaChips}</div>
                  </td>
                </tr>
              `;
            })
            .join('');

    return `
      <section class="card">
        <div class="card-header">
          <div class="card-title-group">
            <h2 class="card-title">Firms</h2>
            <span class="card-subtitle">Showing ${filtered.length} of ${econ.firmCount} &middot; Click any firm for full details</span>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th style="width:60px;" title="Save file order breaks partial-fulfillment ties during the Market Phase">Order</th>
                <th>Firm</th>
                <th class="num">Money</th>
                <th class="num" title="Total incoming revenue from unit sales in the last market phase">Sales</th>
                <th class="num" title="Total amount spent buying supplies in the last market phase">Purchases</th>
                <th>Supplies</th>
                <th>Production Formulas</th>
              </tr>
            </thead>
            <tbody>${tbodyHtml}</tbody>
          </table>
        </div>
      </section>
    `;
  }

  function renderFirmListView(state) {
    if (!state.save) {
      return renderWelcome(state);
    }

    const econ = analyzer.computeEconomySummary(state.save, state.supplyTypes);

    // Firm type filter pills
    const typesInSave = Array.from(econ.firmsByType.entries()).sort((a, b) =>
      a[0].localeCompare(b[0])
    );
    const pillsHtml = [
      `<button type="button" class="filter-pill ${state.firmTypeFilter === 'all' ? 'is-active' : ''}" data-firm-type-filter="all">All (${econ.firmCount})</button>`,
      ...typesInSave.map(
        ([ft, count]) =>
          `<button type="button" class="filter-pill ${state.firmTypeFilter === ft ? 'is-active' : ''}" data-firm-type-filter="${escapeHtml(ft)}">${escapeHtml(ft)} (${count})</button>`
      ),
    ].join('');

    const marketKpiVal = econ.hasMarket
      ? `${econ.marketClearedSupplies} / ${econ.marketActiveSupplies} cleared`
      : 'Not run';
    const marketKpiSub = econ.hasMarket
      ? `${formatInt(econ.marketTotalUnits)} units (${formatMoney(econ.marketTotalValue)} vol)`
      : 'No market section in save';

    return `
      <section class="kpi-grid" aria-label="Economy summary">
        <div class="kpi-card">
          <div class="kpi-label">Firms</div>
          <div class="kpi-value">${formatInt(econ.firmCount)}</div>
          <div class="kpi-sub">${typesInSave.length} firm type${typesInSave.length === 1 ? '' : 's'}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Total Economy Cash</div>
          <div class="kpi-value kpi-value--money">${formatMoney(econ.totalMoney)}</div>
          <div class="kpi-sub">Avg ${formatMoney(econ.firmCount ? econ.totalMoney / econ.firmCount : 0)} / firm</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Last Market Phase</div>
          <div class="kpi-value" style="font-size:18px;">${escapeHtml(marketKpiVal)}</div>
          <div class="kpi-sub">${escapeHtml(marketKpiSub)}</div>
        </div>
      </section>

      <section class="toolbar" aria-label="Filter and sort firms">
        <div class="toolbar-left">
          <label for="firm-search-input" class="sr-only">Search firms</label>
          <input
            type="search"
            id="firm-search-input"
            class="input-control search-input"
            placeholder="Filter by firm name, type, supply, or formula… (press /)"
            value="${escapeHtml(state.firmSearch)}"
          >
        </div>
        <div class="toolbar-right">
          <label for="firm-sort-select" class="card-subtitle">Sort:</label>
          <select id="firm-sort-select" class="select-control">
            <option value="order" ${state.firmSortBy === 'order' ? 'selected' : ''}>Save File Order (#)</option>
            <option value="name" ${state.firmSortBy === 'name' ? 'selected' : ''}>Firm Name</option>
            <option value="type" ${state.firmSortBy === 'type' ? 'selected' : ''}>Firm Type</option>
            <option value="money" ${state.firmSortBy === 'money' ? 'selected' : ''}>Money</option>
            <option value="sales" ${state.firmSortBy === 'sales' ? 'selected' : ''}>Sales</option>
            <option value="purchases" ${state.firmSortBy === 'purchases' ? 'selected' : ''}>Purchases</option>
            <option value="formulas" ${state.firmSortBy === 'formulas' ? 'selected' : ''}>Formula Count</option>
          </select>
          <button type="button" id="firm-sort-dir-btn" class="btn btn-sm" title="Toggle ascending / descending">
            ${state.firmSortDir === 'asc' ? 'Asc ↑' : 'Desc ↓'}
          </button>
        </div>
      </section>

      <div class="filter-pills" role="group" aria-label="Filter by firm type">
        ${pillsHtml}
      </div>

      <div id="firm-results-region">
        ${renderFirmListTableSection(state)}
      </div>
    `;
  }

  function renderOfferTable(offers, kind, supplyMap) {
    const isBuy = kind === 'buy';
    const limitHeader = isBuy ? 'Max Stock' : 'Min Keep';
    const priceHeader = isBuy ? 'Max Price' : 'Min Price';

    if (offers.length === 0) {
      return `<div class="empty-note">No ${isBuy ? 'buy' : 'sell'} offers configured for this firm.</div>`;
    }

    const rowsHtml = offers
      .map((offer) => {
        const def = supplyMap.get(offer.symbol);
        const supplyLabel = def
          ? `<div><span class="symbol-tag">${escapeHtml(offer.symbol)}</span></div><div class="offer-note">${escapeHtml(def.name)}</div>`
          : `<span class="symbol-tag">${escapeHtml(offer.symbol || '?')}</span>`;

        const qtyHtml = offer.isUnlimited
          ? `<span class="badge badge-neutral">Unlimited</span>`
          : `<strong>${formatInt(offer.count)}</strong>`;

        const limitHtml =
          offer.stockLimit !== null
            ? `<span class="badge ${isBuy ? 'badge-buy' : 'badge-warn'}">${isBuy ? '&le;' : '&ge;'} ${formatInt(offer.stockLimit)}</span>`
            : `<span class="card-subtitle">&mdash;</span>`;

        let marketCompare = '';
        if (offer.marketPrice !== null) {
          const competitive = isBuy
            ? offer.price >= offer.marketPrice
            : offer.price <= offer.marketPrice;
          marketCompare = `<div class="offer-note">Last mkt: ${formatPrice(offer.marketPrice)} ${competitive ? '(in-range)' : '(out-of-range)'}</div>`;
        }

        const statusNote = offer.constraintNote
          ? `<div class="offer-note offer-note--warn">${escapeHtml(offer.constraintNote)}</div>`
          : '';

        const invalidNote = !offer.ok
          ? `<div class="offer-note" style="color:var(--red);">${escapeHtml(offer.errors.join('; '))}</div>`
          : '';

        const stockInfo = `<div>Hold: <strong>${formatInt(offer.currentStock)}</strong>${
          offer.effectiveMaxCount !== null
            ? ` &middot; Eff: <strong>${formatInt(offer.effectiveMaxCount)}</strong>`
            : ''
        }</div>${statusNote}${marketCompare}${invalidNote}`;

        return `
          <tr class="${offer.isZeroEffective ? 'row-muted' : ''}">
            <td><span class="order-badge">#${offer.order}</span></td>
            <td>${supplyLabel}</td>
            <td class="num">${qtyHtml}</td>
            <td class="num"><strong>${formatPrice(offer.price)}</strong></td>
            <td class="num">${limitHtml}</td>
            <td>${stockInfo}</td>
            <td class="mono">${escapeHtml(offer.raw)}</td>
          </tr>
        `;
      })
      .join('');

    return `
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th style="width:52px;">#</th>
              <th>Supply</th>
              <th class="num">Qty</th>
              <th class="num">${priceHeader}</th>
              <th class="num">${limitHeader}</th>
              <th>Stock &amp; Context</th>
              <th>Raw</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  function renderSingleFirmView(state) {
    if (!state.save) {
      return renderWelcome(state);
    }

    const firmIndex = state.save.firms.findIndex(
      (f) => f.name === state.selectedFirmName
    );
    if (firmIndex === -1) {
      return `
        <section class="welcome-card">
          <h1>Firm Not Found</h1>
          <p>Could not find firm "${escapeHtml(state.selectedFirmName)}" in the currently loaded save file.</p>
          <button type="button" class="btn btn-primary" data-nav="firms">&larr; Back to Firm List</button>
        </section>
      `;
    }

    const firm = state.save.firms[firmIndex];
    const prevFirm = firmIndex > 0 ? state.save.firms[firmIndex - 1] : null;
    const nextFirm =
      firmIndex < state.save.firms.length - 1
        ? state.save.firms[firmIndex + 1]
        : null;

    const lookups = analyzer.buildLookupMaps(state);
    const summary = analyzer.computeFirmSummary(firm, state.save);
    const dryRun = analyzer.simulateFirmProductionDryRun(firm, lookups.ruleMap);
    const buyOffersAnnotated = analyzer.annotateFirmOffers(
      firm,
      'buy',
      state.save.market
    );
    const sellOffersAnnotated = analyzer.annotateFirmOffers(
      firm,
      'sell',
      state.save.market
    );

    // Sort supplies
    const sortedSupplies = [...firm.supplies];
    if (state.supplySortBy === 'def-order') {
      sortedSupplies.sort((a, b) => {
        const ao = lookups.supplyMap.get(a.symbol)?.order ?? 999999;
        const bo = lookups.supplyMap.get(b.symbol)?.order ?? 999999;
        return ao - bo || a.symbol.localeCompare(b.symbol);
      });
    } else if (state.supplySortBy === 'symbol') {
      sortedSupplies.sort((a, b) => a.symbol.localeCompare(b.symbol));
    } else if (state.supplySortBy === 'count') {
      sortedSupplies.sort((a, b) => b.count - a.count || a.symbol.localeCompare(b.symbol));
    } else {
      sortedSupplies.sort((a, b) => a.order - b.order);
    }

    const hasMarket = Boolean(state.save.market);
    const suppliesRowsHtml =
      sortedSupplies.length === 0
        ? `<tr><td colspan="${hasMarket ? 6 : 4}" class="empty-note">This firm currently holds no supplies.</td></tr>`
        : sortedSupplies
            .map((sup) => {
              const def = lookups.supplyMap.get(sup.symbol);
              const marketRec =
                state.save.market && state.save.market[sup.symbol]
                  ? state.save.market[sup.symbol]
                  : null;
              const marketPrice = marketRec ? marketRec.marketPrice : null;
              const estVal =
                marketPrice !== null ? sup.count * marketPrice : null;

              const nameCell = def
                ? `<strong>${escapeHtml(def.name)}</strong>${
                    def.description
                      ? `<div class="offer-note">${escapeHtml(def.description)}</div>`
                      : ''
                  }`
                : `<span class="card-subtitle">${state.supplyTypes ? 'Undefined symbol' : 'Load SupplyTypes.json for name'}</span>`;

              const defOrderCell = def
                ? `<span class="order-badge" title="Market clearing order in SupplyTypes.json">#${def.order}</span>`
                : `<span class="card-subtitle">&mdash;</span>`;

              const marketCols = hasMarket
                ? `<td class="num">${marketPrice !== null ? formatPrice(marketPrice) : '<span class="card-subtitle">&mdash;</span>'}</td>
                   <td class="num">${estVal !== null ? formatMoney(estVal) : '<span class="card-subtitle">&mdash;</span>'}</td>`
                : '';

              return `
                <tr class="${sup.count === 0 ? 'row-muted' : ''}">
                  <td><span class="symbol-tag">${escapeHtml(sup.symbol)}</span></td>
                  <td>${nameCell}</td>
                  <td class="num"><strong>${formatInt(sup.count)}</strong></td>
                  <td class="num">${defOrderCell}</td>
                  ${marketCols}
                </tr>
              `;
            })
            .join('');

    // Formulas section
    let formulasBodyHtml = '';
    if (firm.formulas.length === 0) {
      formulasBodyHtml = `<div class="empty-note">No production formulas configured for this firm.</div>`;
    } else {
      const formulaCards = firm.formulas
        .map((ff, i) => {
          const rule = lookups.ruleMap.get(ff.name);
          const step = dryRun ? dryRun.steps[i] : null;

          let cardClass = 'formula-card';
          let statusBadge = '';
          let dryRunRow = '';

          if (!ff.ok) {
            cardClass += ' formula-card--error';
            statusBadge = `<span class="badge badge-err">Syntax error</span>`;
          } else if (step) {
            if (step.status === 'missing-rule') {
              cardClass += ' formula-card--error';
              statusBadge = `<span class="badge badge-err">Undefined rule</span>`;
            } else if (step.status === 'disallowed') {
              cardClass += ' formula-card--error';
              statusBadge = `<span class="badge badge-err">Disallowed for ${escapeHtml(firm.firmType)}</span>`;
            } else if (step.status === 'ready') {
              cardClass += ' formula-card--ready';
              statusBadge = `<span class="badge badge-ok">Preview: runs ${formatInt(step.iterations)}&times;${step.cappedByMax ? ` (capped at *${ff.maxIterations})` : ''}</span>`;
              const consumedText = step.consumed
                .map((c) => `${formatInt(c.count)}${c.symbol}`)
                .join(' + ');
              const producedText =
                step.produced.length > 0
                  ? step.produced
                      .map(
                        (p) =>
                          `${formatNumber(p.count)}${p.symbol}${p.isGold ? ' (&rarr; money)' : ''}`
                      )
                      .join(' + ')
                  : 'none';
              dryRunRow = `
                <div class="formula-dryrun">
                  <span>Consumes: <strong class="mono">${escapeHtml(consumedText)}</strong></span>
                  <span>Produces: <strong class="mono">${producedText}</strong></span>
                </div>
              `;
            } else {
              cardClass += ' formula-card--blocked';
              statusBadge = `<span class="badge badge-neutral">Preview: 0&times; (blocked by ${escapeHtml(step.limitingSymbols.join(', '))})</span>`;
              dryRunRow = `
                <div class="formula-dryrun">
                  <span>Insufficient remaining input: <strong class="mono">${escapeHtml(step.limitingSymbols.join(', '))}</strong></span>
                </div>
              `;
            }
          }

          const capBadge =
            ff.maxIterations !== null
              ? `<span class="badge badge-purple">Max ${formatInt(ff.maxIterations)}&times;</span>`
              : `<span class="badge badge-neutral">Unlimited iterations</span>`;

          const allowedBadge = rule
            ? `<span class="badge badge-neutral">Allowed: ${escapeHtml(rule.allowsAllFirmTypes ? '* (all)' : rule.firmTypes.join(', '))}</span>`
            : '';

          return `
            <div class="${cardClass}">
              <div class="formula-card-head">
                <div class="formula-card-title">
                  <span class="order-badge" title="Executed in strict list order">#${ff.order}</span>
                  <span class="formula-name">${escapeHtml(ff.name || ff.raw)}</span>
                  ${capBadge}
                  ${allowedBadge}
                </div>
                <div>${statusBadge}</div>
              </div>
              ${renderFormulaEquation(
                rule ? rule.formula : null,
                lookups.supplyMap,
                step && step.status === 'blocked' ? step.limitingSymbols : []
              )}
              ${dryRunRow}
            </div>
          `;
        })
        .join('');

      let dryRunSummaryHtml = '';
      if (dryRun && (dryRun.totalOutputs.length > 0 || dryRun.projectedGoldMoney > 0)) {
        const outChips = dryRun.totalOutputs
          .map((o) => {
            const fracNote = o.isFractional
              ? ` (${o.chanceOfCeilPct}% chance of ${o.ceilVal}, ${Math.round((100 - o.chanceOfCeilPct) * 10) / 10}% chance of ${o.floorVal})`
              : '';
            return `<span class="supply-chip" title="${escapeHtml(supplyDisplayName(o.symbol, lookups.supplyMap) || o.symbol)}${escapeHtml(fracNote)}"><span class="supply-chip__count">${formatNumber(o.amount)}</span><span class="supply-chip__sym">${escapeHtml(o.symbol)}</span>${o.isFractional ? `<span class="card-subtitle">${escapeHtml(fracNote)}</span>` : ''}</span>`;
          })
          .join('');
        const goldChip =
          dryRun.projectedGoldMoney > 0
            ? `<span class="badge badge-ok">+${formatMoney(dryRun.projectedGoldMoney)} from GOLD</span>`
            : '';
        dryRunSummaryHtml = `
          <div class="dryrun-summary">
            <h4>Next Production Phase Preview (from current inventory, in formula order)</h4>
            <div class="chip-list">${outChips}${goldChip}</div>
          </div>
        `;
      }

      formulasBodyHtml = `<div class="formula-list">${formulaCards}</div>${dryRunSummaryHtml}`;
    }

    // Firm Market Activity section (optional)
    let firmMarketHtml = '';
    if (hasMarket) {
      const ma = summary.marketActivity;
      const netClass = ma.netCashflow < 0 ? 'money-val money-neg' : 'money-val';
      const marketRows =
        ma.entries.length === 0
          ? `<tr><td colspan="6" class="empty-note">This firm had no active offers or trades in the recorded Market Phase.</td></tr>`
          : ma.entries
              .map((entry) => {
                const def = lookups.supplyMap.get(entry.symbol);
                const buyOffText =
                  entry.buyOffers.length > 0
                    ? entry.buyOffers
                        .map((o) => `${formatInt(o.count)}@${formatPrice(o.price)}`)
                        .join(', ')
                    : '—';
                const sellOffText =
                  entry.sellOffers.length > 0
                    ? entry.sellOffers
                        .map((o) => `${formatInt(o.count)}@${formatPrice(o.price)}`)
                        .join(', ')
                    : '—';
                const net = entry.earned - entry.spent;
                return `
                  <tr>
                    <td>
                      <span class="symbol-tag">${escapeHtml(entry.symbol)}</span>
                      ${def ? `<div class="offer-note">${escapeHtml(def.name)}</div>` : ''}
                    </td>
                    <td class="num">${entry.marketPrice !== null ? formatPrice(entry.marketPrice) : '<span class="card-subtitle">No clear</span>'}</td>
                    <td class="mono">${escapeHtml(buyOffText)}</td>
                    <td class="mono">${escapeHtml(sellOffText)}</td>
                    <td class="num">
                      ${entry.boughtCount > 0 ? `<span class="badge badge-buy">Bought ${formatInt(entry.boughtCount)}</span>` : ''}
                      ${entry.soldCount > 0 ? `<span class="badge badge-sell">Sold ${formatInt(entry.soldCount)}</span>` : ''}
                      ${entry.boughtCount === 0 && entry.soldCount === 0 ? '<span class="card-subtitle">None</span>' : ''}
                    </td>
                    <td class="num">
                      <span class="${net < 0 ? 'money-val money-neg' : net > 0 ? 'money-val' : 'card-subtitle'}">
                        ${net > 0 ? '+' : ''}${net !== 0 ? formatMoney(net) : '—'}
                      </span>
                    </td>
                  </tr>
                `;
              })
              .join('');

      firmMarketHtml = `
        <section class="card">
          <div class="card-header">
            <div class="card-title-group">
              <h2 class="card-title">Recent Market Phase Activity</h2>
              <span class="badge badge-sell">Earned ${formatMoney(ma.totalEarned)} (${formatInt(ma.totalSoldUnits)} sold)</span>
              <span class="badge badge-buy">Spent ${formatMoney(ma.totalSpent)} (${formatInt(ma.totalBoughtUnits)} bought)</span>
              <span class="badge badge-neutral">Net: <strong class="${netClass}">${ma.netCashflow >= 0 ? '+' : ''}${formatMoney(ma.netCashflow)}</strong></span>
            </div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Supply</th>
                  <th class="num">Clearing Price</th>
                  <th>Concrete Buy Orders</th>
                  <th>Concrete Sell Orders</th>
                  <th class="num">Executed Trades</th>
                  <th class="num">Cash Impact</th>
                </tr>
              </thead>
              <tbody>${marketRows}</tbody>
            </table>
          </div>
        </section>
      `;
    }

    const firmOptionsHtml = state.save.firms
      .map(
        (f) =>
          `<option value="${escapeHtml(f.name)}" ${f.name === firm.name ? 'selected' : ''}>#${f.order} ${escapeHtml(f.name)} (${escapeHtml(f.firmType)})</option>`
      )
      .join('');

    return `
      <div class="firm-nav-bar">
        <button type="button" class="btn btn-secondary" data-nav="firms">&larr; Back to Firm List</button>
        <div class="firm-nav-pager">
          <label for="firm-switcher-select" class="sr-only">Switch firm</label>
          <select id="firm-switcher-select" class="select-control">
            ${firmOptionsHtml}
          </select>
          <button type="button" class="btn btn-sm" ${prevFirm ? `data-select-firm="${escapeHtml(prevFirm.name)}"` : 'disabled'}>&larr; Prev</button>
          <button type="button" class="btn btn-sm" ${nextFirm ? `data-select-firm="${escapeHtml(nextFirm.name)}"` : 'disabled'}>Next &rarr;</button>
        </div>
      </div>

      <section class="firm-hero">
        <div class="firm-hero-top">
          <div>
            <h1 class="firm-hero-title">
              <span>${escapeHtml(firm.name)}</span>
              ${typeBadgeHtml(firm.firmType)}
            </h1>
            <div class="firm-hero-meta">
              <span>Save Priority <strong>#${firm.order}</strong> of ${state.save.firms.length}</span>
              <span>&middot;</span>
              <span>${summary.distinctSupplies} supply type${summary.distinctSupplies === 1 ? '' : 's'} (${formatInt(summary.totalSupplyUnits)} units)</span>
            </div>
          </div>
          <div class="firm-hero-money">
            <div class="firm-hero-money__label">Cash Balance</div>
            <div class="firm-hero-money__val">${formatMoney(firm.money)}</div>
          </div>
        </div>

        <div class="firm-stats-strip">
          <div class="firm-stat">
            <span class="firm-stat__label">Supplies Held</span>
            <span class="firm-stat__val">${summary.distinctSupplies} types / ${formatInt(summary.totalSupplyUnits)} units</span>
          </div>
          <div class="firm-stat">
            <span class="firm-stat__label">Buy Offers</span>
            <span class="firm-stat__val">${summary.buyOfferCount}</span>
          </div>
          <div class="firm-stat">
            <span class="firm-stat__label">Sell Offers</span>
            <span class="firm-stat__val">${summary.sellOfferCount}</span>
          </div>
          <div class="firm-stat">
            <span class="firm-stat__label">Production Formulas</span>
            <span class="firm-stat__val">${summary.formulaCount}</span>
          </div>
          ${
            hasMarket && summary.pricedSupplyCount > 0
              ? `<div class="firm-stat">
                   <span class="firm-stat__label">Est. Priced Inventory Value</span>
                   <span class="firm-stat__val">${formatMoney(summary.estimatedInventoryValue)}</span>
                 </div>`
              : ''
          }
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <div class="card-title-group">
            <h2 class="card-title">Supplies Inventory</h2>
            <span class="badge badge-neutral">${summary.distinctSupplies} types &middot; ${formatInt(summary.totalSupplyUnits)} total units</span>
          </div>
          <div>
            <label for="supply-sort-select" class="card-subtitle">Sort:</label>
            <select id="supply-sort-select" class="select-control">
              <option value="save-order" ${state.supplySortBy === 'save-order' ? 'selected' : ''}>Save Order</option>
              <option value="def-order" ${state.supplySortBy === 'def-order' ? 'selected' : ''}>SupplyTypes Order</option>
              <option value="count" ${state.supplySortBy === 'count' ? 'selected' : ''}>Count (High &rarr; Low)</option>
              <option value="symbol" ${state.supplySortBy === 'symbol' ? 'selected' : ''}>Symbol (A &rarr; Z)</option>
            </select>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Name &amp; Description</th>
                <th class="num">Count</th>
                <th class="num">Market Order</th>
                ${hasMarket ? '<th class="num">Last Market Price</th><th class="num">Est. Value</th>' : ''}
              </tr>
            </thead>
            <tbody>${suppliesRowsHtml}</tbody>
          </table>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <div class="card-title-group">
            <h2 class="card-title">Buy Offers</h2>
            <span class="badge badge-buy">${firm.buyOffers.length}</span>
          </div>
          <span class="card-subtitle">Evaluated first-to-last per supply</span>
        </div>
        ${renderOfferTable(buyOffersAnnotated, 'buy', lookups.supplyMap)}
      </section>

      <section class="card">
        <div class="card-header">
          <div class="card-title-group">
            <h2 class="card-title">Sell Offers</h2>
            <span class="badge badge-sell">${firm.sellOffers.length}</span>
          </div>
          <span class="card-subtitle">Evaluated first-to-last per supply</span>
        </div>
        ${renderOfferTable(sellOffersAnnotated, 'sell', lookups.supplyMap)}
      </section>

      <section class="card">
        <div class="card-header">
          <div class="card-title-group">
            <h2 class="card-title">Production Formula Orders</h2>
            <span class="badge badge-neutral">${firm.formulas.length} rule${firm.formulas.length === 1 ? '' : 's'}</span>
          </div>
          <span class="card-subtitle">Executed strictly in list order; outputs held until phase end</span>
        </div>
        <div class="card-body">
          ${formulasBodyHtml}
        </div>
      </section>

      ${firmMarketHtml}
    `;
  }

  function renderMarketView(state) {
    if (!state.save) {
      return renderWelcome(state);
    }

    if (!state.save.market) {
      return `
        <section class="welcome-card">
          <h1>No Market Summary Recorded</h1>
          <p>
            This save file (<code>${escapeHtml(state.saveMeta.filename)}</code>) does not contain a
            <code>market</code> section yet. Run a Market Phase or Full Pass (e.g. <code>cp3-pass.py</code>)
            to generate market clearing prices and trade records.
          </p>
          <button type="button" class="btn btn-primary" data-nav="firms">&larr; View Firm List</button>
        </section>
      `;
    }

    const lookups = analyzer.buildLookupMaps(state);
    const records = Object.values(state.save.market);

    if (records.length === 0) {
      return `<section class="card"><div class="empty-note">The market section in this save file is empty.</div></section>`;
    }

    const cardsHtml = records
      .map((rec, idx) => {
        const def = lookups.supplyMap.get(rec.symbol);
        const priceHtml =
          rec.marketPrice !== null
            ? `<span class="market-price-pill">Clearing: ${formatPrice(rec.marketPrice)}</span>
               <span class="badge badge-ok">${formatInt(rec.totalTraded)} unit${rec.totalTraded === 1 ? '' : 's'} traded (${formatMoney(rec.totalTraded * rec.marketPrice)})</span>`
            : `<span class="badge badge-neutral">No trades cleared</span>`;

        const renderOfferList = (list) => {
          if (list.length === 0) return `<div class="card-subtitle">None</div>`;
          return `<ul class="market-mini-list">${list
            .map(
              (o) =>
                `<li>
                   <button type="button" class="inline-firm-link" data-select-firm="${escapeHtml(o.firm)}">${escapeHtml(o.firm)}</button>
                   <span class="mono">${formatInt(o.count)} @ ${formatPrice(o.price)}</span>
                 </li>`
            )
            .join('')}</ul>`;
        };

        const renderActionList = (list) => {
          if (list.length === 0) return `<div class="card-subtitle">None</div>`;
          return `<ul class="market-mini-list">${list
            .map(
              (a) =>
                `<li>
                   <button type="button" class="inline-firm-link" data-select-firm="${escapeHtml(a.firm)}">${escapeHtml(a.firm)}</button>
                   <span class="mono">${formatInt(a.count)} unit${a.count === 1 ? '' : 's'}</span>
                 </li>`
            )
            .join('')}</ul>`;
        };

        return `
          <section class="card">
            <div class="card-header market-card-head">
              <div class="card-title-group">
                <span class="order-badge">#${idx + 1}</span>
                <span class="symbol-tag">${escapeHtml(rec.symbol)}</span>
                <h2 class="card-title">${escapeHtml(def ? def.name : rec.symbol)}</h2>
                ${def && def.description ? `<span class="card-subtitle">${escapeHtml(def.description)}</span>` : ''}
              </div>
              <div class="card-title-group">${priceHtml}</div>
            </div>
            <div class="card-body">
              <div class="market-subgrid">
                <div class="market-subbox">
                  <h4>Buy Offers (${rec.buyOffers.length})</h4>
                  ${renderOfferList(rec.buyOffers)}
                </div>
                <div class="market-subbox">
                  <h4>Sell Offers (${rec.sellOffers.length})</h4>
                  ${renderOfferList(rec.sellOffers)}
                </div>
                <div class="market-subbox">
                  <h4>Completed Buys (${rec.buys.length})</h4>
                  ${renderActionList(rec.buys)}
                </div>
                <div class="market-subbox">
                  <h4>Completed Sells (${rec.sells.length})</h4>
                  ${renderActionList(rec.sells)}
                </div>
              </div>
            </div>
          </section>
        `;
      })
      .join('');

    return `<div class="market-grid">${cardsHtml}</div>`;
  }

  function renderDefinitionsResultsSection(state) {
    const lookups = analyzer.buildLookupMaps(state);
    const econ = state.save
      ? analyzer.computeEconomySummary(state.save, state.supplyTypes)
      : null;

    if (state.activeDefinitionsTab === 'supplies' && state.supplyTypes) {
      const q = state.defSearch.trim().toLowerCase();
      const filtered = state.supplyTypes.filter((st) => {
        if (!q) return true;
        return (
          st.symbol.toLowerCase().includes(q) ||
          st.name.toLowerCase().includes(q) ||
          st.description.toLowerCase().includes(q)
        );
      });

      const rowsHtml = filtered
        .map((st) => {
          const agg = econ ? econ.suppliesAcrossEconomy.get(st.symbol) : null;
          const goldNote =
            st.symbol === 'GOLD'
              ? ` <span class="badge badge-warn">1 GOLD &rarr; $1.00 money</span>`
              : '';
          const saveCols = econ
            ? `<td class="num">${agg ? formatInt(agg.firmCount) : '0'}</td>
               <td class="num"><strong>${agg ? formatInt(agg.totalCount) : '0'}</strong></td>`
            : '';
          return `
            <tr>
              <td><span class="order-badge" title="Market Phase clearing order">#${st.order}</span></td>
              <td><span class="symbol-tag">${escapeHtml(st.symbol)}</span></td>
              <td><strong>${escapeHtml(st.name)}</strong>${goldNote}</td>
              <td>${st.description ? escapeHtml(st.description) : '<span class="card-subtitle">&mdash;</span>'}</td>
              ${saveCols}
            </tr>
          `;
        })
        .join('');

      return `
        <section class="card">
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th style="width:60px;">Order</th>
                  <th>Symbol</th>
                  <th>Name</th>
                  <th>Description</th>
                  ${econ ? '<th class="num">Firms Holding</th><th class="num">Economy Total</th>' : ''}
                </tr>
              </thead>
              <tbody>${rowsHtml || '<tr><td colspan="6" class="empty-note">No matching supply types.</td></tr>'}</tbody>
            </table>
          </div>
        </section>
      `;
    }

    if (state.activeDefinitionsTab === 'rules' && state.productionRules) {
      const q = state.defSearch.trim().toLowerCase();
      const ftFilter = state.defRuleFirmTypeFilter;

      const filtered = state.productionRules.filter((rule) => {
        if (ftFilter !== 'all') {
          if (ftFilter === '*') {
            if (!rule.allowsAllFirmTypes) return false;
          } else if (!rule.allowsAllFirmTypes && !rule.firmTypes.includes(ftFilter)) {
            return false;
          }
        }
        if (!q) return true;
        return (
          rule.name.toLowerCase().includes(q) ||
          rule.formulaRaw.toLowerCase().includes(q) ||
          rule.firmTypes.some((ft) => ft.toLowerCase().includes(q))
        );
      });

      const cardsHtml = filtered
        .map((rule) => {
          const ftBadges = rule.allowsAllFirmTypes
            ? `<span class="badge badge-purple">* (all firm types)</span>`
            : rule.firmTypes.map((ft) => typeBadgeHtml(ft)).join(' ');
          const usedBy = econ ? econ.firmsUsingRule.get(rule.name) || [] : [];
          const usedByHtml = econ
            ? usedBy.length > 0
              ? `<div class="chip-list" style="margin-top:6px;"><span class="card-subtitle">Used in save by:</span> ${usedBy
                  .map(
                    (fn) =>
                      `<button type="button" class="inline-firm-link" data-select-firm="${escapeHtml(fn)}">${escapeHtml(fn)}</button>`
                  )
                  .join(', ')}</div>`
              : `<div class="card-subtitle" style="margin-top:6px;">Not used by any firm in current save</div>`
            : '';

          return `
            <div class="formula-card">
              <div class="formula-card-head">
                <div class="formula-card-title">
                  <span class="order-badge">#${rule.order}</span>
                  <span class="formula-name">${escapeHtml(rule.name)}</span>
                </div>
                <div class="chip-list">${ftBadges}</div>
              </div>
              ${renderFormulaEquation(rule.formula, lookups.supplyMap)}
              ${usedByHtml}
            </div>
          `;
        })
        .join('');

      return `
        <div class="formula-list">
          ${cardsHtml || '<div class="card"><div class="empty-note">No matching production rules.</div></div>'}
        </div>
      `;
    }

    return '';
  }

  function renderDefinitionsView(state) {
    const econ = state.save
      ? analyzer.computeEconomySummary(state.save, state.supplyTypes)
      : null;

    const subtabsHtml = `
      <div class="subtabs" role="tablist">
        <button type="button" class="subtab ${state.activeDefinitionsTab === 'supplies' ? 'is-active' : ''}" data-def-tab="supplies">
          Supply Types (${state.supplyTypes ? state.supplyTypes.length : 'Not loaded'})
        </button>
        <button type="button" class="subtab ${state.activeDefinitionsTab === 'rules' ? 'is-active' : ''}" data-def-tab="rules">
          Production Rules (${state.productionRules ? state.productionRules.length : 'Not loaded'})
        </button>
        <button type="button" class="subtab ${state.activeDefinitionsTab === 'firm-types' ? 'is-active' : ''}" data-def-tab="firm-types">
          Firm Types (${state.firmTypes ? state.firmTypes.length : 'Not loaded'})
        </button>
      </div>
    `;

    let bodyHtml = '';

    if (state.activeDefinitionsTab === 'supplies') {
      if (!state.supplyTypes) {
        bodyHtml = `
          <section class="welcome-card">
            <h1>SupplyTypes.json Not Loaded</h1>
            <p>Load <code>definitions/SupplyTypes.json</code> to inspect the ordered supply catalog and enrich firm inventories.</p>
            <button type="button" class="btn btn-primary" data-trigger="open-defs">Load Definition Files…</button>
          </section>
        `;
      } else {
        bodyHtml = `
          <div class="toolbar">
            <input
              type="search"
              id="def-search-input"
              class="input-control search-input"
              placeholder="Search supply symbol, name, or description…"
              value="${escapeHtml(state.defSearch)}"
            >
            <span class="card-subtitle">Ordered by Market Phase clearing sequence</span>
          </div>
          <div id="def-results-region">
            ${renderDefinitionsResultsSection(state)}
          </div>
        `;
      }
    } else if (state.activeDefinitionsTab === 'rules') {
      if (!state.productionRules) {
        bodyHtml = `
          <section class="welcome-card">
            <h1>ProductionRules.json Not Loaded</h1>
            <p>Load <code>definitions/ProductionRules.json</code> to inspect all production formulas and enable per-firm production dry-runs.</p>
            <button type="button" class="btn btn-primary" data-trigger="open-defs">Load Definition Files…</button>
          </section>
        `;
      } else {
        const ftFilter = state.defRuleFirmTypeFilter;
        const knownFtSet = new Set(state.firmTypes || []);
        for (const r of state.productionRules) {
          for (const ft of r.firmTypes) {
            if (ft !== '*') knownFtSet.add(ft);
          }
        }
        const ftOptions = Array.from(knownFtSet).sort();

        bodyHtml = `
          <div class="toolbar">
            <div class="toolbar-left">
              <input
                type="search"
                id="def-search-input"
                class="input-control search-input"
                placeholder="Search rule name or supply symbol…"
                value="${escapeHtml(state.defSearch)}"
              >
            </div>
            <div class="toolbar-right">
              <label for="def-rule-ft-filter" class="card-subtitle">Permitted for:</label>
              <select id="def-rule-ft-filter" class="select-control">
                <option value="all" ${ftFilter === 'all' ? 'selected' : ''}>Any firm type</option>
                <option value="*" ${ftFilter === '*' ? 'selected' : ''}>Wildcard (*) only</option>
                ${ftOptions
                  .map(
                    (ft) =>
                      `<option value="${escapeHtml(ft)}" ${ftFilter === ft ? 'selected' : ''}>${escapeHtml(ft)}</option>`
                  )
                  .join('')}
              </select>
            </div>
          </div>
          <div id="def-results-region">
            ${renderDefinitionsResultsSection(state)}
          </div>
        `;
      }
    } else {
      // firm-types
      if (!state.firmTypes) {
        bodyHtml = `
          <section class="welcome-card">
            <h1>firm-types.json Not Loaded</h1>
            <p>Load <code>definitions/firm-types.json</code> to inspect legal firm type identifiers.</p>
            <button type="button" class="btn btn-primary" data-trigger="open-defs">Load Definition Files…</button>
          </section>
        `;
      } else {
        const rowsHtml = state.firmTypes
          .map((ft, idx) => {
            const firmCount = econ ? econ.firmsByType.get(ft) || 0 : null;
            const specificRules = state.productionRules
              ? state.productionRules.filter((r) => !r.allowsAllFirmTypes && r.firmTypes.includes(ft)).length
              : null;
            const wildcardRules = state.productionRules
              ? state.productionRules.filter((r) => r.allowsAllFirmTypes).length
              : null;

            return `
              <tr>
                <td><span class="order-badge">#${idx + 1}</span></td>
                <td>${typeBadgeHtml(ft)}</td>
                <td class="num">
                  ${
                    firmCount !== null
                      ? firmCount > 0
                        ? `<button type="button" class="inline-firm-link" data-jump-firm-type="${escapeHtml(ft)}">${firmCount} firm${firmCount === 1 ? '' : 's'} &rarr;</button>`
                        : '0'
                      : '<span class="card-subtitle">No save loaded</span>'
                  }
                </td>
                <td class="num">
                  ${
                    specificRules !== null
                      ? `${specificRules} specific + ${wildcardRules} wildcard (*)`
                      : '<span class="card-subtitle">Load ProductionRules.json</span>'
                  }
                </td>
              </tr>
            `;
          })
          .join('');

        bodyHtml = `
          <section class="card">
            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th style="width:60px;">#</th>
                    <th>Firm Type Identifier</th>
                    <th class="num">Firms in Save</th>
                    <th class="num">Permitted Rules</th>
                  </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
          </section>
        `;
      }
    }

    return `${subtabsHtml}${bodyHtml}`;
  }

  function renderMainContent(state) {
    if (state.activeView === 'firm') {
      return renderSingleFirmView(state);
    }
    if (state.activeView === 'market') {
      return renderMarketView(state);
    }
    if (state.activeView === 'definitions') {
      return renderDefinitionsView(state);
    }
    return renderFirmListView(state);
  }

  return {
    escapeHtml,
    formatMoney,
    formatPrice,
    formatInt,
    formatNumber,
    renderTopBar,
    renderValidationDrawer,
    renderFirmListTableSection,
    renderDefinitionsResultsSection,
    renderMainContent,
  };
});
