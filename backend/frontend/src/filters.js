// src/filters.js
//
// The filters of /dictionaries (DictionaryFilters.jsx) as page URL
// parameters: { domain: [slugs], dict_type: [types] }.

export const FILTER_KEYS = ['domain', 'dict_type'];

export const filtersFromParams = (params) =>
  Object.fromEntries(
    FILTER_KEYS.map((key) => [key, [...new Set(params.getAll(key).filter(Boolean))]])
  );

export const appendFilters = (params, filters) =>
  FILTER_KEYS.forEach((key) => filters[key].forEach((slug) => params.append(key, slug)));

export const hasFilters = (filters) => FILTER_KEYS.some((key) => filters[key].length > 0);
