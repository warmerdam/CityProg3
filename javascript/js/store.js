(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./parsers.js'));
  } else {
    root.CityProg3 = root.CityProg3 || {};
    Object.assign(root.CityProg3, factory(root.CityProg3));
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (parsers) {
  'use strict';

  function createStore() {
    const state = {
      save: null,
      saveMeta: null, // { filename, baseName, generation, explicitGeneration, sourceLabel }
      saveErrors: [],

      supplyTypes: null,
      supplyTypesMeta: null,
      supplyTypesErrors: [],

      productionRules: null,
      productionRulesMeta: null,
      productionRulesErrors: [],

      firmTypes: null,
      firmTypesMeta: null,
      firmTypesErrors: [],

      crossErrors: [],
      crossWarnings: [],

      // UI state
      activeView: 'firms', // 'firms' | 'firm' | 'market' | 'definitions'
      selectedFirmName: null,
      activeDefinitionsTab: 'supplies', // 'supplies' | 'rules' | 'firm-types'
      firmSearch: '',
      firmTypeFilter: 'all',
      firmSortBy: 'order', // 'order' | 'name' | 'type' | 'money' | 'supplies' | 'offers' | 'formulas'
      firmSortDir: 'asc',
      supplySortBy: 'save-order', // 'save-order' | 'def-order' | 'symbol' | 'count'
      defSearch: '',
      defRuleFirmTypeFilter: 'all',
      highlightedSupplySymbol: null,
      validationOpen: false,

      // Notifications / recent load feedback
      toast: null,
      availableServerFiles: null, // populated if served via serve.mjs
    };

    const listeners = new Set();

    function notify() {
      for (const fn of listeners) {
        fn(state);
      }
    }

    function recomputeCrossValidation() {
      const res = parsers.validateCrossReferences({
        save: state.save,
        supplyTypes: state.supplyTypes,
        productionRules: state.productionRules,
        firmTypes: state.firmTypes,
      });
      state.crossErrors = res.errors;
      state.crossWarnings = res.warnings;
    }

    function loadJsonContent(text, filename, forcedKind) {
      let data;
      try {
        data = JSON.parse(text);
      } catch (err) {
        return {
          ok: false,
          kind: forcedKind || 'unknown',
          filename,
          message: `Invalid JSON in "${filename}": ${err.message}`,
        };
      }

      const kind = forcedKind || parsers.classifyJsonFile(data, filename);
      if (kind === 'save') {
        const res = parsers.validateSaveData(data);
        if (!res.save) {
          state.saveErrors = res.errors;
          notify();
          return {
            ok: false,
            kind: 'save',
            filename,
            message: `Could not load save "${filename}": ${res.errors[0] || 'Invalid structure'}`,
          };
        }
        state.save = res.save;
        state.saveMeta = parsers.parseSaveFilename(filename);
        state.saveErrors = res.errors;
        if (
          state.selectedFirmName &&
          !res.save.firms.some((f) => f.name === state.selectedFirmName)
        ) {
          state.selectedFirmName = null;
          if (state.activeView === 'firm') {
            state.activeView = 'firms';
          }
        }
        recomputeCrossValidation();
        notify();
        return {
          ok: true,
          kind: 'save',
          filename,
          errorCount: res.errors.length,
          message: `Loaded save "${filename}" (${res.save.firms.length} firms, gen ${state.saveMeta.generation})`,
        };
      }

      if (kind === 'supplyTypes') {
        const res = parsers.validateSupplyTypes(data);
        state.supplyTypes = res.supplyTypes;
        state.supplyTypesMeta = { filename };
        state.supplyTypesErrors = res.errors;
        recomputeCrossValidation();
        notify();
        return {
          ok: res.supplyTypes.length > 0 || res.ok,
          kind: 'supplyTypes',
          filename,
          errorCount: res.errors.length,
          message: `Loaded ${res.supplyTypes.length} supply types from "${filename}"`,
        };
      }

      if (kind === 'productionRules') {
        const res = parsers.validateProductionRules(data);
        state.productionRules = res.productionRules;
        state.productionRulesMeta = { filename };
        state.productionRulesErrors = res.errors;
        recomputeCrossValidation();
        notify();
        return {
          ok: res.productionRules.length > 0 || res.ok,
          kind: 'productionRules',
          filename,
          errorCount: res.errors.length,
          message: `Loaded ${res.productionRules.length} production rules from "${filename}"`,
        };
      }

      if (kind === 'firmTypes') {
        const res = parsers.validateFirmTypes(data);
        state.firmTypes = res.firmTypes;
        state.firmTypesMeta = { filename };
        state.firmTypesErrors = res.errors;
        recomputeCrossValidation();
        notify();
        return {
          ok: res.firmTypes.length > 0 || res.ok,
          kind: 'firmTypes',
          filename,
          errorCount: res.errors.length,
          message: `Loaded ${res.firmTypes.length} firm types from "${filename}"`,
        };
      }

      return {
        ok: false,
        kind: 'unknown',
        filename,
        message: `Unrecognized CityProg3 JSON format in "${filename}". Expected a save file, SupplyTypes.json, ProductionRules.json, or firm-types.json.`,
      };
    }

    function setState(patch) {
      Object.assign(state, patch);
      notify();
    }

    function getAllValidationIssues() {
      const groups = [];
      if (state.saveErrors.length > 0) {
        groups.push({
          source: state.saveMeta ? state.saveMeta.filename : 'Save file',
          level: 'error',
          items: state.saveErrors,
        });
      }
      if (state.supplyTypesErrors.length > 0) {
        groups.push({
          source: state.supplyTypesMeta
            ? state.supplyTypesMeta.filename
            : 'SupplyTypes.json',
          level: 'error',
          items: state.supplyTypesErrors,
        });
      }
      if (state.productionRulesErrors.length > 0) {
        groups.push({
          source: state.productionRulesMeta
            ? state.productionRulesMeta.filename
            : 'ProductionRules.json',
          level: 'error',
          items: state.productionRulesErrors,
        });
      }
      if (state.firmTypesErrors.length > 0) {
        groups.push({
          source: state.firmTypesMeta
            ? state.firmTypesMeta.filename
            : 'firm-types.json',
          level: 'error',
          items: state.firmTypesErrors,
        });
      }
      if (state.crossErrors.length > 0) {
        groups.push({
          source: 'Cross-file references',
          level: 'error',
          items: state.crossErrors,
        });
      }
      if (state.crossWarnings.length > 0) {
        groups.push({
          source: 'Definitions coverage',
          level: 'warning',
          items: state.crossWarnings,
        });
      }
      return groups;
    }

    function getErrorCount() {
      return (
        state.saveErrors.length +
        state.supplyTypesErrors.length +
        state.productionRulesErrors.length +
        state.firmTypesErrors.length +
        state.crossErrors.length
      );
    }

    return {
      state,
      subscribe(fn) {
        listeners.add(fn);
        return () => listeners.delete(fn);
      },
      loadJsonContent,
      setState,
      getAllValidationIssues,
      getErrorCount,
    };
  }

  return { createStore };
});
