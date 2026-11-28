'use strict';
// Browser-only channel organization. Never repurpose a real radio memory field.
// These functions are pure and also exercised by the Node regression suite.
(function (root) {
  function clean(value) {
    return typeof value === 'string' ? value.trim().slice(0, 32).replace(/[\x00-\x1f\x7f]/g, '') : '';
  }
  function identity(row) {
    if (!row || typeof row !== 'object') return '';
    const hz = Number(row.Frequency);
    if (!Number.isFinite(hz) || hz <= 0) return '';
    const location = String(row.Location ?? '').trim();
    const name = String(row.Name ?? '').trim().toUpperCase();
    if (!location && !name) return '';
    return JSON.stringify([location, Math.round(hz * 1e6), name]);
  }
  function preserve(previous, incoming) {
    const byIdentity = new Map();
    // Ambiguous identity collisions do not inherit a category.
    const ambiguous = new Set();
    for (const row of previous) {
      const id = identity(row), label = clean(row.Category);
      if (!id || !label) continue;
      if (byIdentity.has(id)) ambiguous.add(id);
      byIdentity.set(id, label);
    }
    return incoming.map(row => {
      const id = identity(row);
      const label = clean(row.Category) || (id && !ambiguous.has(id) ? byIdentity.get(id) : '') || '';
      return {...row, ...(label ? {Category:label} : {})};
    });
  }
  function names(rows) {
    const distinct = new Map();
    rows.forEach(row => {
      const name = clean(row.Category);
      if (name && !distinct.has(name.toLocaleLowerCase())) distinct.set(name.toLocaleLowerCase(), name);
    });
    return [...distinct.values()].sort((a,b) => a.localeCompare(b));
  }
  function matches(row, selected) {
    const label = clean(row.Category);
    if (!selected || selected === 'all') return true;
    if (selected === 'uncategorized') return !label;
    return selected.startsWith('category:') && label.toLocaleLowerCase() === selected.slice(9).toLocaleLowerCase();
  }
  function forRadio(rows) {
    return rows.map(({Category, ...channel}) => channel);
  }
  const api = Object.freeze({clean, identity, preserve, names, matches, forRadio});
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.FluxMemoryCategories = api;
})(typeof window !== 'undefined' ? window : globalThis);
