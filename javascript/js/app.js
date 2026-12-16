(function (root) {
  'use strict';

  const cp3 = root.CityProg3;
  if (!cp3 || typeof document === 'undefined') {
    return;
  }

  const store = cp3.createStore();

  const els = {
    brandHome: document.getElementById('brand-home'),
    saveBadge: document.getElementById('loaded-save-badge'),
    btnOpenSave: document.getElementById('btn-open-save'),
    btnOpenDefs: document.getElementById('btn-open-defs'),
    btnValidation: document.getElementById('btn-validation'),
    inputSaveFile: document.getElementById('input-save-file'),
    inputDefsFiles: document.getElementById('input-defs-files'),
    mainNav: document.getElementById('main-nav'),
    validationPanel: document.getElementById('validation-panel'),
    toastRegion: document.getElementById('toast-region'),
    mainContent: document.getElementById('main-content'),
    dropOverlay: document.getElementById('drop-overlay'),
    serverQuickLoad: document.getElementById('server-quick-load'),
    quickSaveSelect: document.getElementById('quick-save-select'),
  };

  let toastTimer = null;

  function showToast(message, level) {
    if (toastTimer) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    store.setState({ toast: { message, level: level || 'info' } });
    toastTimer = setTimeout(() => {
      store.setState({ toast: null });
    }, 5500);
  }

  function buildRouteSnapshot(s) {
    let hash = '#firms';
    if (s.activeView === 'firm' && s.selectedFirmName) {
      hash = `#firm/${encodeURIComponent(s.selectedFirmName)}`;
    } else if (s.activeView === 'market') {
      hash = '#market';
    } else if (s.activeView === 'definitions') {
      hash = `#definitions/${encodeURIComponent(s.activeDefinitionsTab)}`;
      if (s.activeDefinitionsTab === 'supplies' && s.highlightedSupplySymbol) {
        hash += `/${encodeURIComponent(s.highlightedSupplySymbol)}`;
      }
    }
    return {
      hash,
      historyState: {
        cp3Route: true,
        activeView: s.activeView,
        selectedFirmName: s.selectedFirmName,
        activeDefinitionsTab: s.activeDefinitionsTab,
        firmTypeFilter: s.firmTypeFilter,
        highlightedSupplySymbol: s.highlightedSupplySymbol,
      },
    };
  }

  function scrollToHighlightedSupply(symbol, smooth) {
    if (!symbol) return;
    const rows = els.mainContent.querySelectorAll('tr[data-supply-def]');
    for (const row of rows) {
      if (row.dataset.supplyDef === symbol) {
        row.scrollIntoView({
          behavior: smooth ? 'smooth' : 'auto',
          block: 'center',
        });
        return;
      }
    }
  }

  function updateHashFromState(options) {
    const replace = Boolean(options && options.replace);
    const { hash, historyState } = buildRouteSnapshot(store.state);
    const currentState = history.state;
    const sameRoute =
      window.location.hash === hash &&
      currentState &&
      currentState.cp3Route &&
      currentState.activeView === historyState.activeView &&
      currentState.selectedFirmName === historyState.selectedFirmName &&
      currentState.activeDefinitionsTab === historyState.activeDefinitionsTab &&
      currentState.firmTypeFilter === historyState.firmTypeFilter &&
      currentState.highlightedSupplySymbol === historyState.highlightedSupplySymbol;

    if (sameRoute) {
      return;
    }

    if (replace) {
      try {
        history.replaceState(historyState, '', hash);
      } catch (_err) {
        if (window.location.hash !== hash) {
          window.location.hash = hash;
        }
      }
      return;
    }

    try {
      history.pushState(historyState, '', hash);
    } catch (_err) {
      if (window.location.hash !== hash) {
        window.location.hash = hash;
      }
    }
  }

  function applyHashRoute(eventState, options) {
    const shouldScrollTop = Boolean(options && options.scrollTop);
    const s = store.state;
    let nextPatch = null;

    if (eventState && eventState.cp3Route) {
      nextPatch = {
        activeView: eventState.activeView || 'firms',
        selectedFirmName: eventState.selectedFirmName ?? s.selectedFirmName,
        activeDefinitionsTab: eventState.activeDefinitionsTab || s.activeDefinitionsTab,
        firmTypeFilter: eventState.firmTypeFilter || 'all',
        highlightedSupplySymbol: eventState.highlightedSupplySymbol || null,
      };
    } else {
      const hash = window.location.hash || '';
      if (hash.startsWith('#firm/')) {
        const name = decodeURIComponent(hash.slice(6));
        if (name) {
          nextPatch = {
            activeView: 'firm',
            selectedFirmName: name,
            highlightedSupplySymbol: null,
          };
        }
      } else if (hash === '#market') {
        nextPatch = { activeView: 'market', highlightedSupplySymbol: null };
      } else if (hash.startsWith('#definitions')) {
        const parts = hash.split('/');
        const tab = parts[1] || 'supplies';
        const validTab = ['supplies', 'rules', 'firm-types'].includes(tab)
          ? tab
          : 'supplies';
        const sym =
          validTab === 'supplies' && parts[2]
            ? decodeURIComponent(parts[2])
            : null;
        nextPatch = {
          activeView: 'definitions',
          activeDefinitionsTab: validTab,
          highlightedSupplySymbol: sym,
        };
      } else {
        nextPatch = { activeView: 'firms', highlightedSupplySymbol: null };
      }
    }

    if (!nextPatch) return;

    const changed = Object.keys(nextPatch).some((k) => s[k] !== nextPatch[k]);
    if (changed) {
      store.setState(nextPatch);
      if (
        nextPatch.activeView === 'definitions' &&
        nextPatch.activeDefinitionsTab === 'supplies' &&
        nextPatch.highlightedSupplySymbol
      ) {
        scrollToHighlightedSupply(nextPatch.highlightedSupplySymbol, false);
      } else if (shouldScrollTop) {
        window.scrollTo({ top: 0 });
      }
    }
  }

  function renderAll(state) {
    // Capture focus inside mainContent to preserve typing in search inputs
    const activeEl = document.activeElement;
    const focusInfo =
      activeEl &&
      activeEl.id &&
      els.mainContent.contains(activeEl) &&
      (activeEl.tagName === 'INPUT' || activeEl.tagName === 'SELECT')
        ? {
            id: activeEl.id,
            selectionStart:
              typeof activeEl.selectionStart === 'number'
                ? activeEl.selectionStart
                : null,
            selectionEnd:
              typeof activeEl.selectionEnd === 'number'
                ? activeEl.selectionEnd
                : null,
          }
        : null;

    const top = cp3.renderTopBar(state, store);
    els.saveBadge.className = top.saveBadgeClass;
    els.saveBadge.innerHTML = top.saveBadge;
    els.btnValidation.textContent = top.statusLabel;
    els.btnValidation.className = top.statusClass;
    els.btnValidation.setAttribute(
      'aria-expanded',
      state.validationOpen ? 'true' : 'false'
    );
    els.mainNav.innerHTML = top.navHtml;

    if (state.validationOpen) {
      els.validationPanel.classList.remove('hidden');
      els.validationPanel.innerHTML = cp3.renderValidationDrawer(state, store);
    } else {
      els.validationPanel.classList.add('hidden');
      els.validationPanel.innerHTML = '';
    }

    if (state.toast) {
      els.toastRegion.innerHTML = `
        <div class="toast toast--${cp3.escapeHtml(state.toast.level)}">
          <span>${cp3.escapeHtml(state.toast.message)}</span>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-dismiss-toast" aria-label="Dismiss">&times;</button>
        </div>
      `;
    } else {
      els.toastRegion.innerHTML = '';
    }

    if (
      state.availableServerFiles &&
      Array.isArray(state.availableServerFiles.saves) &&
      state.availableServerFiles.saves.length > 0
    ) {
      els.serverQuickLoad.classList.remove('hidden');
      const currentVal = els.quickSaveSelect.value;
      const optionsHtml = [
        '<option value="">Quick load save…</option>',
        ...state.availableServerFiles.saves.map(
          (f) =>
            `<option value="${cp3.escapeHtml(f.path)}">${cp3.escapeHtml(f.name)}</option>`
        ),
      ].join('');
      if (els.quickSaveSelect.dataset.renderedCount !== String(state.availableServerFiles.saves.length)) {
        els.quickSaveSelect.innerHTML = optionsHtml;
        els.quickSaveSelect.dataset.renderedCount = String(
          state.availableServerFiles.saves.length
        );
        if (currentVal) els.quickSaveSelect.value = currentVal;
      }
    }

    els.mainContent.innerHTML = cp3.renderMainContent(state);

    if (focusInfo) {
      const restored = document.getElementById(focusInfo.id);
      if (restored) {
        restored.focus();
        if (
          focusInfo.selectionStart !== null &&
          typeof restored.setSelectionRange === 'function'
        ) {
          try {
            restored.setSelectionRange(
              focusInfo.selectionStart,
              focusInfo.selectionEnd
            );
          } catch (_err) {
            // Ignore selection errors on unsupported input types
          }
        }
      }
    }

    // Update page title
    if (state.activeView === 'firm' && state.selectedFirmName) {
      document.title = `${state.selectedFirmName} — CityProg3 Inspector`;
    } else if (state.saveMeta) {
      document.title = `${state.saveMeta.filename} — CityProg3 Inspector`;
    } else {
      document.title = 'CityProg3 — Save & Definitions Inspector';
    }
  }

  function readFiles(fileList, forcedKind) {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;

    const promises = files.map(
      (file) =>
        new Promise((resolve) => {
          const reader = new FileReader();
          reader.onload = () =>
            resolve({ ok: true, name: file.name, text: String(reader.result || '') });
          reader.onerror = () =>
            resolve({ ok: false, name: file.name, error: 'Failed to read file' });
          reader.readAsText(file);
        })
    );

    Promise.all(promises).then((results) => {
      const messages = [];
      let anyError = false;
      let loadedSave = false;

      for (const item of results) {
        if (!item.ok) {
          anyError = true;
          messages.push(`${item.name}: ${item.error}`);
          continue;
        }
        const res = store.loadJsonContent(item.text, item.name, forcedKind);
        messages.push(res.message);
        if (!res.ok) {
          anyError = true;
        } else if (res.kind === 'save') {
          loadedSave = true;
        }
      }

      if (loadedSave && store.state.activeView === 'definitions') {
        store.setState({ activeView: 'firms' });
        updateHashFromState();
      } else if (loadedSave) {
        updateHashFromState({ replace: true });
      }

      showToast(messages.join(' | '), anyError ? 'err' : 'ok');
    });
  }

  async function fetchJsonFile(url, filename, forcedKind) {
    const resp = await fetch(url);
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} loading ${url}`);
    }
    const text = await resp.text();
    return store.loadJsonContent(text, filename || url.split('/').pop(), forcedKind);
  }

  async function tryHttpAutoLoad() {
    if (window.location.protocol !== 'http:' && window.location.protocol !== 'https:') {
      return;
    }

    // 1. Auto-load standard definitions from ../definitions/ if available
    const defCandidates = [
      { url: '../definitions/SupplyTypes.json', name: 'SupplyTypes.json', kind: 'supplyTypes' },
      { url: '../definitions/ProductionRules.json', name: 'ProductionRules.json', kind: 'productionRules' },
      { url: '../definitions/firm-types.json', name: 'firm-types.json', kind: 'firmTypes' },
    ];

    await Promise.all(
      defCandidates.map(async (c) => {
        try {
          await fetchJsonFile(c.url, c.name, c.kind);
        } catch (_err) {
          // Silently ignore if not served from repo root
        }
      })
    );

    // 2. Check optional local server file listing endpoint (/api/files)
    try {
      const resp = await fetch('/api/files');
      if (resp.ok) {
        const listing = await resp.json();
        if (listing && Array.isArray(listing.saves)) {
          store.setState({ availableServerFiles: listing });
        }
      }
    } catch (_err) {
      // Optional endpoint; not required for generic HTTP servers
    }

    // 3. Support ?save=<url> query parameter for direct link loading
    const params = new URLSearchParams(window.location.search);
    const saveUrl = params.get('save');
    if (saveUrl) {
      try {
        const res = await fetchJsonFile(saveUrl, saveUrl.split('/').pop(), 'save');
        showToast(res.message, res.ok ? 'ok' : 'err');
        applyHashRoute();
      } catch (err) {
        showToast(`Could not load "${saveUrl}": ${err.message}`, 'err');
      }
    }
  }

  // Event bindings
  store.subscribe(renderAll);

  els.brandHome.addEventListener('click', () => {
    store.setState({ activeView: 'firms' });
    updateHashFromState();
    window.scrollTo({ top: 0 });
  });

  els.btnOpenSave.addEventListener('click', () => {
    els.inputSaveFile.value = '';
    els.inputSaveFile.click();
  });

  els.btnOpenDefs.addEventListener('click', () => {
    els.inputDefsFiles.value = '';
    els.inputDefsFiles.click();
  });

  els.btnValidation.addEventListener('click', () => {
    store.setState({ validationOpen: !store.state.validationOpen });
  });

  els.inputSaveFile.addEventListener('change', (e) => {
    readFiles(e.target.files, 'save');
  });

  els.inputDefsFiles.addEventListener('change', (e) => {
    readFiles(e.target.files, null);
  });

  els.quickSaveSelect.addEventListener('change', async (e) => {
    const path = e.target.value;
    if (!path) return;
    try {
      const res = await fetchJsonFile(path, path.split('/').pop(), 'save');
      if (res.ok && store.state.activeView === 'definitions') {
        store.setState({ activeView: 'firms' });
        updateHashFromState();
      } else if (res.ok) {
        updateHashFromState({ replace: true });
      }
      showToast(res.message, res.ok ? 'ok' : 'err');
    } catch (err) {
      showToast(`Failed to load "${path}": ${err.message}`, 'err');
    }
  });

  els.mainNav.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-nav]');
    if (!btn) return;
    store.setState({ activeView: btn.dataset.nav, highlightedSupplySymbol: null });
    updateHashFromState();
    window.scrollTo({ top: 0 });
  });

  els.toastRegion.addEventListener('click', (e) => {
    if (e.target.closest('#btn-dismiss-toast')) {
      store.setState({ toast: null });
    }
  });

  // Delegated click handling inside mainContent
  els.mainContent.addEventListener('click', async (e) => {
    const trigger = e.target.closest('[data-trigger]');
    if (trigger) {
      if (trigger.dataset.trigger === 'open-save') {
        els.inputSaveFile.value = '';
        els.inputSaveFile.click();
      } else if (trigger.dataset.trigger === 'open-defs') {
        els.inputDefsFiles.value = '';
        els.inputDefsFiles.click();
      }
      return;
    }

    const quickSave = e.target.closest('[data-quick-save]');
    if (quickSave) {
      const path = quickSave.dataset.quickSave;
      try {
        const res = await fetchJsonFile(path, path.split('/').pop(), 'save');
        if (res.ok) {
          store.setState({ activeView: 'firms' });
          if (els.quickSaveSelect) els.quickSaveSelect.value = path;
          updateHashFromState({ replace: true });
        }
        showToast(res.message, res.ok ? 'ok' : 'err');
      } catch (err) {
        showToast(`Failed to load "${path}": ${err.message}`, 'err');
      }
      return;
    }

    const navBtn = e.target.closest('[data-nav]');
    if (navBtn) {
      store.setState({ activeView: navBtn.dataset.nav });
      updateHashFromState();
      window.scrollTo({ top: 0 });
      return;
    }

    const firmSelect = e.target.closest('[data-select-firm]');
    if (firmSelect) {
      const firmName = firmSelect.dataset.selectFirm;
      store.setState({ activeView: 'firm', selectedFirmName: firmName });
      updateHashFromState();
      window.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }

    const ftFilter = e.target.closest('[data-firm-type-filter]');
    if (ftFilter) {
      store.setState({ firmTypeFilter: ftFilter.dataset.firmTypeFilter });
      return;
    }

    const jumpFt = e.target.closest('[data-jump-firm-type]');
    if (jumpFt) {
      store.setState({
        activeView: 'firms',
        firmTypeFilter: jumpFt.dataset.jumpFirmType,
      });
      updateHashFromState();
      return;
    }

    const jumpSupply = e.target.closest('[data-jump-supply]');
    if (jumpSupply) {
      const symbol = jumpSupply.dataset.jumpSupply;
      store.setState({
        activeView: 'definitions',
        activeDefinitionsTab: 'supplies',
        defSearch: '',
        highlightedSupplySymbol: symbol,
      });
      updateHashFromState();
      scrollToHighlightedSupply(symbol, true);
      return;
    }

    const defTab = e.target.closest('[data-def-tab]');
    if (defTab) {
      store.setState({
        activeDefinitionsTab: defTab.dataset.defTab,
        defSearch: '',
        highlightedSupplySymbol: null,
      });
      updateHashFromState();
      return;
    }

    if (e.target.closest('#firm-sort-dir-btn')) {
      store.setState({
        firmSortDir: store.state.firmSortDir === 'asc' ? 'desc' : 'asc',
      });
    }
  });

  // Keyboard activation on firm rows
  els.mainContent.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      const row = e.target.closest('tr[data-select-firm]');
      if (row && e.target === row) {
        e.preventDefault();
        store.setState({
          activeView: 'firm',
          selectedFirmName: row.dataset.selectFirm,
        });
        updateHashFromState();
      }
    }
  });

  // Delegated input & change handling inside mainContent
  // Update only the results region while typing so search inputs are never detached
  els.mainContent.addEventListener('input', (e) => {
    if (e.target.id === 'firm-search-input') {
      store.state.firmSearch = e.target.value;
      const region = document.getElementById('firm-results-region');
      if (region && store.state.save) {
        region.innerHTML = cp3.renderFirmListTableSection(store.state);
      } else {
        renderAll(store.state);
      }
    } else if (e.target.id === 'def-search-input') {
      store.state.defSearch = e.target.value;
      const region = document.getElementById('def-results-region');
      if (region) {
        region.innerHTML = cp3.renderDefinitionsResultsSection(store.state);
      } else {
        renderAll(store.state);
      }
    }
  });

  els.mainContent.addEventListener('change', (e) => {
    if (e.target.id === 'firm-sort-select') {
      const nextSort = e.target.value;
      const defaultDir =
        nextSort === 'money' ||
        nextSort === 'sales' ||
        nextSort === 'purchases' ||
        nextSort === 'formulas'
          ? 'desc'
          : 'asc';
      store.setState({ firmSortBy: nextSort, firmSortDir: defaultDir });
    } else if (e.target.id === 'supply-sort-select') {
      store.setState({ supplySortBy: e.target.value });
    } else if (e.target.id === 'firm-switcher-select') {
      store.setState({ activeView: 'firm', selectedFirmName: e.target.value });
      updateHashFromState();
    } else if (e.target.id === 'def-rule-ft-filter') {
      store.setState({ defRuleFirmTypeFilter: e.target.value });
    }
  });

  // Global keyboard shortcuts
  window.addEventListener('keydown', (e) => {
    const tag = document.activeElement && document.activeElement.tagName;
    const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';

    if (e.key === '/' && !isTyping) {
      const searchEl =
        document.getElementById('firm-search-input') ||
        document.getElementById('def-search-input');
      if (searchEl) {
        e.preventDefault();
        searchEl.focus();
      }
    } else if (e.key === 'Escape') {
      if (store.state.validationOpen) {
        store.setState({ validationOpen: false });
      } else if (store.state.activeView === 'firm' && !isTyping) {
        store.setState({ activeView: 'firms' });
        updateHashFromState();
      }
    }
  });

  // Global drag-and-drop file loading
  let dragDepth = 0;

  window.addEventListener('dragenter', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
      e.preventDefault();
      dragDepth += 1;
      els.dropOverlay.classList.remove('hidden');
    }
  });

  window.addEventListener('dragover', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
      e.preventDefault();
    }
  });

  window.addEventListener('dragleave', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) {
        els.dropOverlay.classList.add('hidden');
      }
    }
  });

  window.addEventListener('drop', (e) => {
    e.preventDefault();
    dragDepth = 0;
    els.dropOverlay.classList.add('hidden');
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      readFiles(e.dataTransfer.files, null);
    }
  });

  window.addEventListener('popstate', (e) => {
    applyHashRoute(e.state, { scrollTop: true });
  });

  window.addEventListener('hashchange', () => {
    applyHashRoute(history.state, { scrollTop: true });
  });

  // Initial render and optional HTTP auto-load
  applyHashRoute(history.state);
  updateHashFromState({ replace: true });
  renderAll(store.state);
  tryHttpAutoLoad();
})(typeof globalThis !== 'undefined' ? globalThis : window);
