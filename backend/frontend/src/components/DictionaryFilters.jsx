// src/components/DictionaryFilters.jsx
//
// «تخصيص البحث» on /dictionaries: narrows the list in two rows of pills,
// «حسب الحقول الدلالية» (the domains, `?domain=`) and «حسب نوع المعجم» (the
// types of dictionary, `?dict_type=`), each with its number of dictionaries,
// counted within the other row's selection but before its own, so that the
// other values of a row stay on offer. Several pills of a row can be on at
// once: a dictionary with any of them qualifies; the two rows combine (a
// dictionary must pass both). «الكل» takes a row's filter off. The tree view
// has the first row only (`types={false}`).
//
// The search page has only the domains, on one line (DomainFilter.jsx, whose
// pills these copy): two rows were too crowded above the results.
//
// Only the largest domains show at first; the rest is behind «مجالات أخرى».
// A selected pill always shows, even when no dictionary is left for it:
// otherwise there would be no way to take it off.
import { useEffect, useState } from 'react';
import { fetchDomains } from '../api';
import { DICT_TYPES, dictTypeFacets } from '../dictTypes';
import { hasFilters } from '../filters';

const VISIBLE = 7;

const PILL =
  'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-sm transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500';
const OFF =
  'border-gray-200 bg-white text-gray-700 hover:border-blue-400 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-200 dark:hover:border-blue-500';
const ON = 'border-blue-600 bg-blue-600 text-white';

// One row. items: [{ name_tech, name_arabic, count }]; `names` labels a
// selected value that `items` lacks.
const FacetRow = ({ label, items, names, selected, onChange, more }) => {
  const [showAll, setShowAll] = useState(false);
  const all = [
    ...items,
    ...selected
      .filter((slug) => !items.some((item) => item.name_tech === slug))
      .map((slug) => ({
        name_tech: slug,
        name_arabic: names[slug] ?? slug,
        count: 0,
      })),
  ];
  if (all.length === 0) return null;

  const visible = showAll
    ? all
    : all.filter((item, i) => i < VISIBLE || selected.includes(item.name_tech));
  const hiddenCount = all.length - visible.length;

  const toggle = (slug) =>
    onChange(selected.includes(slug) ? selected.filter((s) => s !== slug) : [...selected, slug]);

  return (
    <div
      role="group"
      aria-label={label}
      className="flex flex-col gap-1.5 sm:flex-row sm:items-start"
    >
      <span className="text-sm text-gray-600 sm:w-36 sm:shrink-0 sm:pt-1.5 dark:text-gray-300">
        {label}:
      </span>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => onChange([])}
          aria-pressed={selected.length === 0}
          className={`${PILL} ${selected.length === 0 ? ON : OFF}`}
        >
          الكل
        </button>
        {visible.map(({ name_tech: slug, name_arabic: name, count }) => {
          const on = selected.includes(slug);
          return (
            <button
              key={slug}
              type="button"
              onClick={() => toggle(slug)}
              aria-pressed={on}
              className={`${PILL} ${on ? ON : OFF}`}
            >
              <span>{name}</span>
              <span className={`text-xs tabular-nums ${on ? 'text-blue-100' : 'text-gray-400'}`}>
                {count}
              </span>
            </button>
          );
        })}
        {(hiddenCount > 0 || showAll) && all.length > VISIBLE && (
          <button
            type="button"
            onClick={() => setShowAll((value) => !value)}
            aria-expanded={showAll}
            className="rounded-full px-2 py-1 text-sm text-blue-600 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-400"
          >
            {showAll ? 'أقل' : `${more} (${hiddenCount})`}
          </button>
        )}
      </div>
    </div>
  );
};

const TYPE_NAMES = Object.fromEntries(
  Object.entries(DICT_TYPES).map(([slug, type]) => [slug, type.plural]),
);

// domains, dictTypes: [{ name_tech, name_arabic, count }]; filters: { domain: [slugs], dict_type: [slugs] }.
const DictionaryFilters = ({
  domains,
  dictTypes,
  filters,
  onChange,
  types = true,
  className = '',
}) => {
  // Names of the domains the facets do not carry: a selected domain without
  // results. Only fetched in that case.
  const [domainNames, setDomainNames] = useState({});
  const needsNames = filters.domain.some(
    (slug) => !domains.some((f) => f.name_tech === slug) && !domainNames[slug],
  );
  useEffect(() => {
    if (!needsNames) return;
    fetchDomains()
      .then((all) =>
        setDomainNames(Object.fromEntries(all.map((d) => [d.name_tech, d.name_arabic]))),
      )
      .catch(() => {});
  }, [needsNames]);

  if (domains.length + dictTypes.length === 0 && !hasFilters(filters)) return null;

  return (
    <div className={`space-y-2 ${className}`}>
      <p className="text-sm font-semibold text-gray-600 dark:text-gray-300">تخصيص البحث</p>
      <FacetRow
        label="حسب الحقول الدلالية"
        more="مجالات أخرى"
        items={domains}
        names={domainNames}
        selected={filters.domain}
        onChange={(next) => onChange({ ...filters, domain: next })}
      />
      {types && (
        <FacetRow
          label="حسب نوع المعجم"
          more="أنواع أخرى"
          items={dictTypeFacets(dictTypes)}
          names={TYPE_NAMES}
          selected={filters.dict_type}
          onChange={(next) => onChange({ ...filters, dict_type: next })}
        />
      )}
    </div>
  );
};

export default DictionaryFilters;
