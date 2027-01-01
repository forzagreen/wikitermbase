// src/components/Dictionaries.jsx
import { useState, useEffect, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import { ExternalLink, BookOpen } from 'lucide-react';
import SiteHeader from './SiteHeader';
import SiteFooter from './SiteFooter';
import DictionaryFilters from './DictionaryFilters';
import { appendFilters, filtersFromParams, hasFilters } from '../filters';
import DomainTags from './DomainTags';
import DomainTree from './DomainTree';
import BubbleMap from './BubbleMap';
import { fetchDicts, fetchDomainTree, fetchStats } from '../api';
import { DICTIONARY_FORMS, formatCount } from '../arabicCount';
import { DICT_TYPES } from '../dictTypes';
import { indexTree, matchDictionaries } from '../domainTree';

// The filters a view has: the tree leaves the types to the list.
const filtersOfView = (view, filters) =>
  view === 'tree' ? { ...filters, dict_type: [] } : filters;

// Each label is the shape on the screen. The ids are in shared links: keep them.
const VIEWS = [
  { id: 'list', label: 'بطاقات' },
  { id: 'tree', label: 'شجرة' },
  { id: 'map', label: 'دوائر' },
];
// The order of the cards, in every view (`?sort=`): as the API sends them, the
// last added first, or by year of publication. Dictionaries of the same year
// stay in the API's order; those without one come last both ways.
const SORTS = [
  { id: 'added', label: 'الأحدث إضافة' },
  { id: 'newest', label: 'الأحدث نشرًا' },
  { id: 'oldest', label: 'حسب تاريخ النشر' },
];
const sortOf = (params) => SORTS.find(({ id }) => id === params.get('sort'))?.id ?? 'added';
const sortDictionaries = (dictionaries, sort) => {
  if (sort === 'added') return dictionaries;
  const direction = sort === 'oldest' ? 1 : -1;
  return [...dictionaries].sort((a, b) => {
    if (!a.publication_year || !b.publication_year) {
      return Boolean(b.publication_year) - Boolean(a.publication_year);
    }
    return direction * (a.publication_year - b.publication_year);
  });
};

const viewOf = (params) => VIEWS.find(({ id }) => id === params.get('view'))?.id ?? 'list';

const Dictionaries = () => {
  const [dictionaries, setDictionaries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [stats, setStats] = useState(null);
  // The domains and types the dictionaries are narrowed to are the page's
  // `?domain=` and `?dict_type=`, so that a list of one domain's dictionaries
  // can be shared.
  const [searchParams, setSearchParams] = useSearchParams();

  // «شجرة» (`?view=tree`) shows the dictionaries on the tree of
  // domains instead of in one list; `&node=` is the branch selected in it.
  // The domains are a filter of both views: switching keeps them, and drops
  // the branch. The types are the list's alone: the tree has no row for them,
  // so it ignores `?dict_type=`, and going to the tree takes it off.
  //
  // «دوائر» (`?view=map`) draws the dictionaries the two filters keep
  // as circles, by number of terms, in the tree of domains drawn as rectangles
  // in rectangles: it needs the tree as well. Without the tree (the request
  // failed) it draws a rectangle per domain, none in another.
  const view = viewOf(searchParams);
  const filters = useMemo(
    () => filtersOfView(view, filtersFromParams(searchParams)),
    [searchParams, view],
  );
  const sort = sortOf(searchParams);
  const selectedNode = searchParams.get('node');
  const [tree, setTree] = useState(null);
  const [treeError, setTreeError] = useState(false);
  const [treeQuery, setTreeQuery] = useState('');
  const setPage = (next, options) => {
    const page = { view, node: selectedNode, filters, sort, ...next };
    const params = new URLSearchParams();
    if (page.view !== 'list') params.set('view', page.view);
    if (page.view === 'tree' && page.node) params.set('node', page.node);
    appendFilters(params, filtersOfView(page.view, page.filters));
    if (page.sort !== 'added') params.set('sort', page.sort);
    setSearchParams(params, options);
  };
  const selectFilters = (next) => setPage({ filters: next }, { replace: true });
  const selectSort = (next) => setPage({ sort: next }, { replace: true });
  const selectView = (next) => setPage({ view: next, node: null });
  const selectNode = (id) => setPage({ node: id }, { replace: true });
  useEffect(() => {
    if (view === 'list' || tree) return;
    setTreeError(false);
    fetchDomainTree()
      .then(setTree)
      .catch(() => setTreeError(true));
  }, [view, tree]);
  const treeIndex = useMemo(
    () => (tree && dictionaries.length > 0 ? indexTree(tree, dictionaries) : null),
    [tree, dictionaries],
  );

  // A dictionary of any of the selected domains, and of any of the selected
  // types, qualifies.
  const inDomains = (dict) =>
    filters.domain.length === 0 ||
    (dict.domains ?? []).some((domain) => filters.domain.includes(domain.name_tech));
  const inTypes = (dict) =>
    filters.dict_type.length === 0 || filters.dict_type.includes(dict.dict_type);

  // What the tree is narrowed to: the dictionaries that its search box finds
  // and that pass the filters. null when neither is in use.
  const treeMatches = useMemo(
    () => {
      if (!treeIndex) return null;
      const found = matchDictionaries(treeIndex, treeQuery);
      if (!hasFilters(filters)) return found;
      return new Set(
        dictionaries
          .filter((dict) => inDomains(dict) && inTypes(dict) && (!found || found.has(dict.id)))
          .map((dict) => dict.id),
      );
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [treeIndex, treeQuery, dictionaries, filters],
  );
  const treeNode = treeIndex?.nodes.get(selectedNode) ?? null;
  // The cards under the tree: the dictionaries of the selected branch, of the
  // search and the filters, or of both. None while the tree has nothing chosen
  // in it: all the dictionaries are in the other view.
  const treeNarrowed = Boolean(treeNode) || treeMatches !== null;

  // Every domain and type with its number of dictionaries, each counted
  // within the other row's selection (as the search counts them).
  const facets = useMemo(() => {
    const domains = new Map();
    const types = new Map();
    dictionaries.forEach((dict) => {
      if (inTypes(dict)) {
        (dict.domains ?? []).forEach((domain) => {
          const facet = domains.get(domain.name_tech) ?? { ...domain, count: 0 };
          facet.count += 1;
          domains.set(domain.name_tech, facet);
        });
      }
      if (inDomains(dict) && DICT_TYPES[dict.dict_type]) {
        const facet = types.get(dict.dict_type) ?? { name_tech: dict.dict_type, count: 0 };
        facet.count += 1;
        types.set(dict.dict_type, facet);
      }
    });
    return {
      domains: [...domains.values()].sort((a, b) => b.count - a.count),
      dictTypes: [...types.values()],
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dictionaries, filters]);

  // The dictionaries the filters keep: the list's cards, the map's circles.
  const kept = useMemo(
    () => dictionaries.filter((dict) => inDomains(dict) && inTypes(dict)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dictionaries, filters],
  );
  // The cards under the map are those of the filters: none while nothing
  // narrows it, as under the tree.
  const mapNarrowed = hasFilters(filters);
  const shown = useMemo(
    () => {
      if (view === 'list') return kept;
      if (view === 'map') return mapNarrowed ? kept : [];
      if (!treeNarrowed) return [];
      const within = treeNode ? treeIndex.dictionariesBelow(treeNode.id) : null;
      return dictionaries.filter(
        (dict) => (!within || within.has(dict.id)) && (!treeMatches || treeMatches.has(dict.id)),
      );
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dictionaries, kept, mapNarrowed, view, treeIndex, treeNode, treeMatches]
  );
  const cards = useMemo(() => sortDictionaries(shown, sort), [shown, sort]);
  const filtered =
    view === 'tree' ? treeNarrowed : view === 'map' ? mapNarrowed : shown.length !== dictionaries.length;
  // A click on a card's tag narrows the list to it, a second one widens it.
  const toggleOne = (key, slug) =>
    selectFilters({
      ...filters,
      [key]: filters[key].length === 1 && filters[key][0] === slug ? [] : [slug],
    });
  // A click on a domain's name in the map adds it to the selection, or takes
  // it off, as its pill above the map does. A click on a branch's name does
  // so with all the branch's domains: off when they are all on.
  const toggleDomains = (slugs) =>
    selectFilters({
      ...filters,
      domain: slugs.every((slug) => filters.domain.includes(slug))
        ? filters.domain.filter((slug) => !slugs.includes(slug))
        : [...new Set([...filters.domain, ...slugs])],
    });

  // Total term count comes from /api/v1/stats (same source as the home
  // page), so the two numbers always agree; failure just shows '-'.
  useEffect(() => {
    fetchStats()
      .then(setStats)
      .catch(() => setStats(null));
  }, []);

  // Fetch dictionaries on mount
  useEffect(() => {
    fetchDicts()
      .then(setDictionaries)
      .catch(() => setError('حدث خطأ في تحميل المعاجم'))
      .finally(() => setLoading(false));
  }, []);

  const themeClasses = 'bg-gray-50 text-gray-900 dark:bg-gray-900 dark:text-white';

  const cardClasses = 'bg-white shadow-md dark:bg-gray-800';

  const formatNumber = (num) => {
    if (num === null || num === undefined) return '-';
    return num.toLocaleString('en-US');
  };

  // A button above the card's stretched link: narrows the list to the type.
  // Only a label under the tree, which is not narrowed by type.
  const DictTypeLabel = ({ dictType }) => {
    const type = DICT_TYPES[dictType];
    if (!type) return null;
    if (view === 'tree') {
      return (
        <span className={`text-xs font-semibold px-2 py-0.5 rounded ${type.badge}`}>
          {type.label}
        </span>
      );
    }
    const active = filters.dict_type.includes(dictType);
    return (
      <button
        type="button"
        onClick={() => toggleOne('dict_type', dictType)}
        aria-pressed={active}
        title={active ? `إلغاء الحصر في «${type.plural}»` : `عرض ${type.plural} وحدها`}
        className={`relative z-10 text-xs font-semibold px-2 py-0.5 rounded hover:ring-1 hover:ring-current focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${type.badge} ${active ? 'ring-1 ring-current' : ''}`}
      >
        {type.label}
      </button>
    );
  };

  return (
    <div className={`min-h-screen flex flex-col ${themeClasses}`} dir="rtl">
      <SiteHeader title="قائمة المعاجم" />

      {/* Content */}
      <div className="max-w-6xl mx-auto mt-8 px-4 w-full">
        {/* Stats */}
        {!loading && !error && (
          <div className="mb-6 text-center">
            <p className="text-lg text-gray-600 dark:text-gray-300">
              <span>
                عدد المعاجم:{' '}
                <span className="font-bold">
                  {filtered
                    ? `${formatNumber(shown.length)} من ${formatNumber(dictionaries.length)}`
                    : formatNumber(dictionaries.length)}
                </span>
              </span>
              <span className="mx-3 text-gray-400" aria-hidden="true">·</span>
              <span>
                عدد المصطلحات: <span className="font-bold">{formatNumber(stats?.number_terms)}</span>
              </span>
            </p>
            <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
              اضغط على أي معجم لتصفّح محتواه كاملًا.
            </p>
          </div>
        )}

        {/* Error */}
        {error && (
          <div className="bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded relative" role="alert">
            <span className="block sm:inline">{error}</span>
          </div>
        )}

        {/* Loading */}
        {loading && (
          <div className="text-center py-12">
            <p className="text-lg">جارٍ التحميل...</p>
          </div>
        )}

        {/* Cards, tree or circles */}
        {!loading && !error && (
          <div className="mb-5 flex flex-wrap items-center justify-center gap-x-3 gap-y-2">
            <span id="view-label" className="text-sm text-gray-600 dark:text-gray-300">
              منهج العرض:
            </span>
            <div
              role="group"
              aria-labelledby="view-label"
              className="inline-flex overflow-hidden rounded-lg border border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-800"
            >
              {VIEWS.map(({ id, label }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => selectView(id)}
                  aria-pressed={view === id}
                  className={`px-4 py-1.5 text-sm transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500 ${
                    view === id
                      ? 'bg-blue-600 text-white'
                      : 'text-gray-700 hover:bg-gray-100 dark:text-gray-200 dark:hover:bg-gray-700'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* The filters, at the same place in every view: they narrow the
            list, the map, or (the domains only) the tree, and the cards. */}
        {!loading && !error && (
          <DictionaryFilters
            className="mb-6"
            domains={facets.domains}
            dictTypes={facets.dictTypes}
            filters={filters}
            onChange={selectFilters}
            types={view !== 'tree'}
          />
        )}
      </div>

      {/* The tree of domains, wider than the cards: it has up to eight
          columns. */}
      {!loading && !error && view === 'tree' && (
        <div className="mx-auto mb-8 w-full max-w-[1500px] px-4">
          {treeError && (
            <div className="rounded border border-red-400 bg-red-100 px-4 py-3 text-red-700" role="alert">
              حدث خطأ في تحميل شجرة المجالات
            </div>
          )}
          {!treeError && !treeIndex && <p className="py-12 text-center text-lg">جارٍ التحميل...</p>}
          {treeIndex && (
            <DomainTree
              index={treeIndex}
              source={tree.source}
              selected={treeNode?.id ?? null}
              onSelect={selectNode}
              query={treeQuery}
              onQuery={setTreeQuery}
              matches={treeMatches}
            />
          )}
        </div>
      )}

      {/* The map of dictionaries, as wide as the tree: it has the tree's
          branches one inside the other. */}
      {!loading && !error && view === 'map' && (
        <div className="mx-auto mb-6 w-full max-w-[1500px] px-4">
          {!treeIndex && !treeError && <p className="py-12 text-center text-lg">جارٍ التحميل...</p>}
          {(treeIndex || treeError) && (
            <BubbleMap
              dictionaries={kept}
              selected={filters.domain}
              index={treeIndex}
              onToggleDomains={toggleDomains}
            />
          )}
        </div>
      )}

      <div className="max-w-6xl mx-auto px-4 pb-12 w-full">
        {!loading && !error && view === 'map' && (treeIndex || treeError) && (
          <p className="mb-4 text-sm text-gray-600 dark:text-gray-300">
            {!mapNarrowed
              ? 'اختر مجالًا من الرسم أعلاه، أو خصّص البحث، لعرض بطاقات المعاجم هنا.'
              : shown.length === 0
                ? 'لا معجم هنا بعد.'
                : `بطاقات المعاجم المرسومة أعلاه: ${formatCount(shown.length, DICTIONARY_FORMS)}`}
          </p>
        )}

        {!loading && !error && view === 'tree' && treeIndex && (
          <p className="mb-4 text-sm text-gray-600 dark:text-gray-300">
            {!treeNarrowed
              ? 'اختر فرعًا من الشجرة، أو ابحث فيها، أو خصّص البحث، لعرض بطاقات المعاجم هنا.'
              : shown.length === 0
                ? 'لا معجم هنا بعد.'
                : `${treeNode ? `فرع «${treeNode.name_arabic}»: ` : ''}${formatCount(shown.length, DICTIONARY_FORMS)}`}
          </p>
        )}

        {!loading && !error && shown.length > 1 && (
          <div className="mb-4 flex items-center gap-2 text-sm">
            <label htmlFor="dictionaries-sort" className="text-gray-600 dark:text-gray-300">
              ترتيب المعاجم:
            </label>
            <select
              id="dictionaries-sort"
              value={sort}
              onChange={(e) => selectSort(e.target.value)}
              className="rounded-lg border border-gray-200 bg-white px-2 py-1.5 text-gray-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-200"
            >
              {SORTS.map(({ id, label }) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Dictionaries Grid */}
        {!loading && !error && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {cards.map((dict) => (
              <div
                key={dict.id}
                className={`${cardClasses} rounded-lg p-4 hover:shadow-lg transition-shadow relative ${dict.arabterm_url ? 'hover:ring-2 hover:ring-blue-400' : ''}`}
              >
                <div className="flex items-start gap-3">
                  <BookOpen
                    size={24}
                    className="text-blue-500 flex-shrink-0 mt-1"
                  />
                  <div className="flex-1 min-w-0">
                    {/* Dictionary type and domains. The domains are buttons
                        above the card's stretched link: a click narrows the
                        list to that domain, a second one widens it again. */}
                    {(DICT_TYPES[dict.dict_type] || dict.domains?.length > 0) && (
                      <div className="mb-2 flex flex-wrap items-center gap-1.5">
                        <DictTypeLabel dictType={dict.dict_type} />
                        <DomainTags
                          className="relative z-10"
                          domains={dict.domains}
                          selected={filters.domain}
                          onSelect={(slug) => toggleOne('domain', slug)}
                        />
                      </div>
                    )}

                    {/* Arabic Name — the whole card links to the arabterm
                        page via the stretched ::after pseudo-element. */}
                    <h3 className="font-bold text-lg leading-tight mb-2">
                      {dict.arabterm_url ? (
                        <a
                          href={dict.arabterm_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="after:absolute after:inset-0 hover:text-blue-600 dark:hover:text-blue-400"
                          title="تصفّح المعجم في موقع arabterm"
                        >
                          {dict.name_arabic}
                        </a>
                      ) : (
                        dict.name_arabic
                      )}
                    </h3>

                    {/* English Name */}
                    {dict.name_english && (
                      <p className="text-sm text-gray-600 dark:text-gray-300 mb-1" dir="ltr">
                        {dict.name_english}
                      </p>
                    )}

                    {/* French Name */}
                    {dict.name_french && (
                      <p className="text-sm text-gray-500 dark:text-gray-400 italic mb-2" dir="ltr">
                        {dict.name_french}
                      </p>
                    )}

                    {/* Stats Row */}
                    <div className="flex items-center justify-between mt-3 pt-3 border-t border-gray-200 dark:border-gray-700">
                      <span className="text-sm text-gray-500 dark:text-gray-400">
                        عدد المصطلحات: <span className="font-semibold">{formatNumber(dict.nbr_entries)}</span>
                      </span>

                      {/* Wikidata Link */}
                      {dict.wikidata_id && (
                        <a
                          href={`https://www.wikidata.org/wiki/${dict.wikidata_id}?uselang=ar`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="relative z-10 inline-flex items-center gap-1 text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 text-sm"
                          title="عنصر ويكي بيانات"
                        >
                          <ExternalLink size={14} />
                          <span>{dict.wikidata_id}</span>
                        </a>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <SiteFooter />
    </div>
  );
};

export default Dictionaries;
