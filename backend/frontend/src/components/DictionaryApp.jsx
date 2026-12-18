// src/components/DictionaryApp.jsx
import React, { useState, useEffect, useRef, useSyncExternalStore } from 'react';
import { Link, useSearchParams } from 'react-router';
import { Search, ExternalLink, ChevronDown, Quote, Copy, Check, BookOpen, Wrench, ArrowLeft } from 'lucide-react';
import SiteHeader from './SiteHeader';
import SiteFooter from './SiteFooter';
import GroupedCitation from './GroupedCitation';
import MorphologySection from './MorphologySection';
import SearchOptions from './SearchOptions';
import DomainFilter from './DomainFilter';
import DomainTags from './DomainTags';
import EntryDots from './EntryDots';
import { useSettings } from '../settings';
import { fetchStats } from '../api';
import { citationTemplate, groupCitations } from '../citations';
import { formatCount, DICTIONARY_FORMS, TERM_FORMS } from '../arabicCount';

const formatNumber = (num) =>
  num === null || num === undefined ? '…' : num.toLocaleString('en-US');

// Result groups fetched per request (same step as the on-wiki gadget). Broad
// queries have thousands of groups; downloading them all took several seconds.
const PAGE_SIZE = 30;
// The API rejects longer queries (a pasted paragraph is not a term).
const MAX_QUERY_LENGTH = 200;

// The full hint does not fit a phone's search box. A placeholder is an
// attribute, so CSS cannot swap it. 640px is Tailwind's `sm`.
const SEARCH_HINT = 'ابحث عن مصطلح (بالإنجليزية أو الفرنسية أو العربية)...';
const SEARCH_HINT_PHONE = 'ابحث (إنجليزي، فرنسي، عربي)...';
const wideScreen = window.matchMedia('(min-width: 640px)');
const subscribeToWidth = (onChange) => {
  wideScreen.addEventListener('change', onChange);
  return () => wideScreen.removeEventListener('change', onChange);
};
const isWideScreen = () => wideScreen.matches;

// Shown under the search box while it is empty: points first-time visitors
// to the two other pages and fills what would otherwise be a blank screen.
const LandingCards = ({ stats }) => {
  const cards = [
    {
      to: '/dictionaries',
      icon: BookOpen,
      title: 'تصفّح المعاجم',
      description: 'المعاجم المصدرية بأنواعها، مع رابط لتصفّح كل معجم.',
      facts: [formatCount(stats?.number_dictionaries, DICTIONARY_FORMS), formatCount(stats?.number_terms, TERM_FORMS)],
    },
    {
      to: '/tools',
      icon: Wrench,
      title: 'منظومة الأدوات',
      description: 'أدوات مفتوحة المصدر لحوسبة اللغة العربية.',
      facts: ['صرفي', 'دلالي', 'معجمي'],
    },
  ];

  // Deliberately quiet: no shadow, muted text, well below the search box,
  // so the search bar stays the obvious primary action.
  return (
    <div className="max-w-3xl w-full mx-auto mt-16 px-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
      {cards.map(({ to, icon: Icon, title, description, facts }) => (
        <Link
          key={to}
          to={to}
          className="group rounded-lg border border-gray-200 dark:border-gray-700 px-4 py-3 hover:border-blue-400 hover:bg-white dark:hover:bg-gray-800 transition-colors flex items-start gap-3"
        >
          <Icon size={20} className="text-gray-400 group-hover:text-blue-500 flex-shrink-0 mt-0.5 transition-colors" />
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-200 flex items-center gap-1">
              {title}
              <ArrowLeft
                size={14}
                className="text-gray-400 transition-transform group-hover:-translate-x-1"
              />
            </h2>
            <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">{description}</p>
            <p className="text-xs text-gray-400 dark:text-gray-500 mt-1">{facts.join(' · ')}</p>
          </div>
        </Link>
      ))}
    </div>
  );
};

const ExpandableText = ({ text, charLimit = 200 }) => {
  const [expanded, setExpanded] = useState(false);
  const toggleExpanded = () => setExpanded((prev) => !prev);

  // Check if text exceeds the character limit
  const shouldTruncate = text.length > charLimit;
  const displayText = expanded || !shouldTruncate ? text : `${text.substring(0, charLimit)}...`;

  return (
    <div className="mt-2">
      <p className="text-sm text-gray-600 dark:text-gray-300">{displayText}</p>
      {shouldTruncate && (
        <button 
          onClick={toggleExpanded} 
          className="mt-1 text-blue-600 hover:underline focus:outline-none dark:text-blue-400 dark:hover:text-blue-300"
        >
          {expanded ? 'قَلِّل' : 'وسِّع'}
        </button>
      )}
    </div>
  );
};

// The term of a search is also the page's `?q=`, so a result can be shared or
// reloaded; a URL longer than the input allows is cut to what the API accepts.
const termFromParams = (params) => (params.get('q') ?? '').slice(0, MAX_QUERY_LENGTH);
// Likewise the domains the results are narrowed to: `&domain=<slug>`, repeated.
const domainsFromParams = (params) => [...new Set(params.getAll('domain').filter(Boolean))];
const sameList = (a, b) => a.length === b.length && a.every((value, i) => value === b[i]);
// A result group's header shows this many of its domains, then «+N».
const GROUP_DOMAINS_SHOWN = 4;

const DictionaryApp = () => {
  const wide = useSyncExternalStore(subscribeToWidth, isWideScreen, isWideScreen);
  const [searchParams, setSearchParams] = useSearchParams();
  // `searchTerm` is the draft in the input; `submittedTerm` is the term last
  // searched, the one the messages about the results must follow.
  const [searchTerm, setSearchTerm] = useState(() => termFromParams(searchParams));
  const [submittedTerm, setSubmittedTerm] = useState(() => termFromParams(searchParams).trim());
  const [expandedGroups, setExpandedGroups] = useState({});
  const [results, setResults] = useState([]);
  // Total groups for the current query; `results` holds the pages loaded so far.
  const [totalGroups, setTotalGroups] = useState(0);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreFailed, setLoadMoreFailed] = useState(false);
  const [openPopupId, setOpenPopupId] = useState(null);
  const [copiedId, setCopiedId] = useState(null);
  const [stats, setStats] = useState(null);
  // Slugs of the domains the search is narrowed to (none: every dictionary),
  // and the domains that have results for the displayed query, with their
  // counts.
  const [domains, setDomains] = useState(() => domainsFromParams(searchParams));
  const [facets, setFacets] = useState([]);
  // Settings panel: the optional «تحليل صرفي» section under every group, and
  // whether a group's dictionary entries start open or folded.
  const [settings] = useSettings();
  const groupsExpanded = settings.groupsExpanded;
  const searchInputRef = useRef(null);
  // Only one request in flight: a new search cancels the previous one, so a
  // slow response for a broad term can't overwrite the results of a newer one.
  const abortRef = useRef(null);
  // Term the displayed results belong to. "Show more" must page that one, not
  // a draft in the input that has not been searched.
  const resultsTermRef = useRef('');
  const resultsDomainsRef = useRef([]);
  // Term and domains last written to (or read from) the URL, so that a search
  // this component started does not come back through the URL as a second
  // search.
  const urlTermRef = useRef(termFromParams(searchParams));
  const urlDomainsRef = useRef(domainsFromParams(searchParams));

  // Focus search input on mount
  useEffect(() => {
    searchInputRef.current?.focus();
  }, []);

  // Counts for the landing cards; failure just leaves the placeholders.
  useEffect(() => {
    fetchStats()
      .then(setStats)
      .catch(() => setStats(null));
  }, []);

  // Handle click outside citation popup
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (openPopupId && !event.target.closest('.citation-popup')) {
        setOpenPopupId(null);
      }
    };

    document.addEventListener('click', handleClickOutside);
    return () => document.removeEventListener('click', handleClickOutside);
  }, [openPopupId]);

  // Flipping the setting applies to the groups already on screen.
  useEffect(() => {
    setExpandedGroups((prev) =>
      Object.fromEntries(Object.keys(prev).map((index) => [index, groupsExpanded]))
    );
  }, [groupsExpanded]);

  // Cancel the in-flight request on unmount
  useEffect(() => () => abortRef.current?.abort(), []);

  const toggleGroup = (index) => {
    setExpandedGroups(prev => ({
      ...prev,
      [index]: !prev[index]
    }));
  };

  // Arabic count agreement (see arabicCount.js) for each dictionary-type
  // bucket, after «ورد في» (hence the genitive duals).
  const TERMINOLOGY_FORMS = { one: 'معجم مصطلحات واحد', two: 'معجمي مصطلحات', few: 'معاجم مصطلحات', many: 'معجم مصطلحات', hundred: 'معجم مصطلحات' };
  const LANGUAGE_FORMS = { one: 'معجم لغوي واحد', two: 'معجمين لغويين', few: 'معاجم لغوية', many: 'معجمًا لغويًا', hundred: 'معجم لغوي' };
  const THESAURUS_FORMS = { one: 'مسرد وب واحد', two: 'مسردي وب', few: 'مسارد وب', many: 'مسرد وب', hundred: 'مسرد وب' };
  // Fallback for dictionaries not yet classified with a dict_type.
  const GENERIC_FORMS = { one: 'معجم واحد', two: 'معجمين', few: 'معاجم', many: 'معجمًا', hundred: 'معجم' };

  const formatCountClause = formatCount;

  const formatDictionaryCount = (occurences) => {
    if (occurences.length === 0) return 'لم يرد في أي معجم';

    const countByType = { terminology: 0, language: 0, thesaurus: 0, other: 0 };
    occurences.forEach((o) => {
      const type = o.dictionary_dict_type;
      countByType[type in countByType ? type : 'other'] += 1;
    });

    const clauses = [];
    if (countByType.terminology > 0) clauses.push(formatCountClause(countByType.terminology, TERMINOLOGY_FORMS));
    if (countByType.language > 0) clauses.push(formatCountClause(countByType.language, LANGUAGE_FORMS));
    if (countByType.thesaurus > 0) clauses.push(formatCountClause(countByType.thesaurus, THESAURUS_FORMS));
    if (countByType.other > 0) clauses.push(formatCountClause(countByType.other, GENERIC_FORMS));

    return `ورد في ${clauses.join(' و ')}`;
  };

  const formatDictionaryInfo = (occurrence) => {
    const parts = [];
    // Dictionary name links to its browsable page on arabterm (GitHub Pages),
    // keyed by the dictionary's `name_tech` slug.
    parts.push(
      occurrence.dictionary_name_tech ? (
        <a
          href={`https://forzagreen.github.io/arabterm/${occurrence.dictionary_name_tech}/`}
          target="_blank"
          rel="noopener noreferrer"
          className="hover:text-blue-600 hover:underline dark:hover:text-blue-400"
          title="تصفّح المعجم في موقع arabterm"
        >
          {occurrence.dictionary_name_arabic}
        </a>
      ) : (
        occurrence.dictionary_name_arabic
      )
    );

    // What the dictionary is about. A click narrows the results to that
    // domain, a second one widens them again.
    if (occurrence.dictionary_domains?.length) {
      parts.push(
        <DomainTags
          domains={occurrence.dictionary_domains}
          selected={domains}
          onSelect={(slug) => changeDomains(sameList(domains, [slug]) ? [] : [slug])}
        />
      );
    }

    // The page links to that page of the dictionary's scan on archive.org,
    // when the API has one (`page_url`).
    if (occurrence.page) {
      parts.push(
        occurrence.page_url ? (
          <a
            href={occurrence.page_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300"
            title="افتح الصفحة في النسخة المصوّرة (archive.org)"
          >
            ص. {occurrence.page}
          </a>
        ) : (
          `ص. ${occurrence.page}`
        )
      );
    }
    
    if (occurrence.dictionary_wikidata_id) {
      parts.push(
        <span title="عنصر ويكي بيانات">
          QID: <a 
            href={`https://www.wikidata.org/wiki/${occurrence.dictionary_wikidata_id}?uselang=ar`}
            target="_blank"
            rel="noopener noreferrer"
            className="text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300"
          >{occurrence.dictionary_wikidata_id}</a>
        </span>
      )

      parts.push(
        <div key="wikidata" className="inline-flex items-center">
          <span className="relative mr-2">
            <button
              className="inline-flex items-center text-gray-600 hover:text-blue-600 dark:text-gray-300 dark:hover:text-blue-400 transition-colors citation-popup"
              onClick={(e) => {
                e.stopPropagation();
                setOpenPopupId(openPopupId === occurrence.id ? null : occurrence.id);
              }}
            >
              <Quote size={16} />
              <span className="mr-1">استشهاد</span>
            </button>
            
            {openPopupId === occurrence.id && (
              <div 
                className="fixed sm:absolute left-4 right-4 sm:left-auto sm:right-0 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg shadow-lg p-4 z-10 citation-popup w-auto sm:w-96 bottom-4 sm:bottom-full sm:mb-2"
              >
                <div className="flex justify-between items-center mb-2">
                  <span className="font-semibold text-gray-900 dark:text-gray-100">رمز الاستشهاد</span>
                  <button
                    className="text-gray-600 dark:text-gray-300 hover:text-blue-600 dark:hover:text-blue-400 flex items-center gap-1 transition-colors"
                    onClick={async (e) => {
                      e.stopPropagation();
                      try {
                        await navigator.clipboard.writeText(citationTemplate(occurrence));
                        setCopiedId(occurrence.id);
                        setTimeout(() => setCopiedId(null), 2000);
                      } catch (err) {
                        console.error('Failed to copy:', err);
                      }
                    }}
                  >
                    {copiedId === occurrence.id ? (
                      <>
                        <Check size={16} className="text-green-600" />
                        <span className="text-green-600">تم النسخ</span>
                      </>
                    ) : (
                      <>
                        <Copy size={16} />
                        <span>نسخ</span>
                      </>
                    )}
                  </button>
                </div>
                <div className="bg-gray-50 dark:bg-gray-900 p-2 rounded text-sm font-mono text-gray-800 dark:text-gray-200 overflow-x-auto border border-gray-100 dark:border-gray-700 break-all">
                  {citationTemplate(occurrence)}
                </div>
              </div>
            )}
          </span>
        </div>
      );
    }
    
    return parts.map((part, index) => (
      <React.Fragment key={index}>
        {index > 0 && <span className="mx-2">•</span>}
        {part}
      </React.Fragment>
    ));
  };

  // One page of grouped results, within `selected` domains if any.
  // `number_groups` is the total for the query.
  const fetchPage = async (term, offset, signal, selected) => {
    const filter = selected.map((slug) => `&domain=${encodeURIComponent(slug)}`).join('');
    const response = await fetch(
      `/api/v1/search/aggregated?q="${encodeURIComponent(term)}"&limit=${PAGE_SIZE}&offset=${offset}${filter}`,
      { signal }
    );
    if (!response.ok) {
      const error = new Error('حدث خطأ في البحث. الرجاء المحاولة مرة أخرى.');
      error.status = response.status;
      throw error;
    }
    return response.json();
  };

  // Cancels whatever is in flight and returns the controller for a new request.
  const startRequest = () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    return controller;
  };

  // Keeps `?q=` and `&domain=` equal to the search, in the same history entry.
  // Without a term the URL carries no domain either.
  const syncUrl = (term, selected) => {
    const urlDomains = term ? selected : [];
    if (term === urlTermRef.current && sameList(urlDomains, urlDomainsRef.current)) return;
    urlTermRef.current = term;
    urlDomainsRef.current = urlDomains;
    const params = new URLSearchParams();
    if (term) params.set('q', term);
    urlDomains.forEach((slug) => params.append('domain', slug));
    setSearchParams(params, { replace: true });
  };

  // Runs a search. `selected`: the domains to search in.
  const handleSearch = async (input, selected = domains) => {
    const term = input.trim();
    setSubmittedTerm(term);
    if (term.length < 3) {
      syncUrl('', selected);
      abortRef.current?.abort();
      abortRef.current = null;
      setLoading(false);
      setLoadingMore(false);
      setError(null);
      setResults([]);
      setTotalGroups(0);
      setFacets([]);
      return;
    }

    syncUrl(term, selected);
    const controller = startRequest();
    setLoading(true);
    setLoadingMore(false);
    setLoadMoreFailed(false);
    setError(null);

    try {
      const data = await fetchPage(term, 0, controller.signal, selected);

      if (data && Array.isArray(data.groups)) {
        resultsTermRef.current = term;
        resultsDomainsRef.current = selected;
        setFacets(Array.isArray(data.domains) ? data.domains : []);
        setResults(data.groups);
        setTotalGroups(data.number_groups ?? data.groups.length);
        const initialExpanded = data.groups.reduce((acc, _, index) => {
          acc[index] = groupsExpanded;
          return acc;
        }, {});
        setExpandedGroups(initialExpanded);
      } else {
        setResults([]);
        setTotalGroups(0);
        setError('لم يتم العثور على نتائج');
      }
    } catch (err) {
      if (err.name === 'AbortError') return; // superseded by a newer search
      // A domain the database does not have (an old link): search without it.
      if (err.status === 422 && selected.length > 0) {
        changeDomains([], term);
        return;
      }
      setError(err.message);
      setResults([]);
      setTotalGroups(0);
      setFacets([]);
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoading(false);
      }
    }
  };

  // Narrows the search to `next` domains (none: every dictionary) and runs it
  // again at once, on the term last searched: a draft in the input waits for
  // the search button.
  const changeDomains = (next, term = submittedTerm) => {
    setDomains(next);
    handleSearch(term, next);
  };

  // Appends the next page of the displayed query.
  const loadMore = async () => {
    const offset = results.length;
    const controller = startRequest();
    setLoadingMore(true);
    setLoadMoreFailed(false);

    try {
      const data = await fetchPage(
        resultsTermRef.current,
        offset,
        controller.signal,
        resultsDomainsRef.current
      );
      const groups = Array.isArray(data?.groups) ? data.groups : [];
      setResults((prev) => [...prev, ...groups]);
      setTotalGroups(data?.number_groups ?? offset + groups.length);
      setExpandedGroups((prev) => {
        const next = { ...prev };
        groups.forEach((_, index) => {
          next[offset + index] = groupsExpanded;
        });
        return next;
      });
    } catch (err) {
      if (err.name === 'AbortError') return;
      setLoadMoreFailed(true);
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoadingMore(false);
      }
    }
  };

  // A search arriving through the URL (page load, back/forward) is run at once.
  const urlTerm = termFromParams(searchParams);
  const urlDomains = domainsFromParams(searchParams);
  const urlDomainsKey = urlDomains.join(' ');
  useEffect(() => {
    if (urlTerm === urlTermRef.current && sameList(urlDomains, urlDomainsRef.current)) return;
    urlTermRef.current = urlTerm;
    urlDomainsRef.current = urlDomains;
    setSearchTerm(urlTerm);
    setDomains(urlDomains);
    handleSearch(urlTerm, urlDomains);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlTerm, urlDomainsKey]);

  // The initial `?q=` is searched on mount.
  useEffect(() => {
    if (urlTermRef.current) handleSearch(urlTermRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The search button or Enter. On a phone the keyboard would stay open over
  // the results.
  const handleSubmit = (e) => {
    e.preventDefault();
    if (!wide) searchInputRef.current?.blur();
    handleSearch(searchTerm);
  };

  const themeClasses = 'bg-gray-50 text-gray-900 dark:bg-gray-900 dark:text-white';

  const cardClasses = 'bg-white shadow-md dark:bg-gray-800';

  const inputClasses =
    'bg-white border-gray-300 text-gray-900 placeholder-gray-500 ' +
    'dark:bg-gray-800 dark:border-gray-600 dark:text-white dark:placeholder-gray-400';

  const occurrenceClasses = 'bg-gray-50 dark:bg-gray-700';

  const LanguageLabel = ({ lang }) => (
    <span className="text-xs px-1.5 py-0.5 rounded bg-gray-200 text-gray-600 dark:bg-gray-700 dark:text-gray-300">
      {lang}
    </span>
  );

  return (
    <div className={`min-h-screen flex flex-col ${themeClasses}`} dir="rtl">
      <SiteHeader title="البستاني" subtitle="مدونة المصطلح العربي" />

      {/* Search Bar */}
      <div className="max-w-4xl w-full mx-auto mt-8 px-4">
        <form role="search" onSubmit={handleSubmit} className="relative">
          <input
            ref={searchInputRef}
            type="text"
            enterKeyHint="search"
            aria-label="مصطلح البحث"
            className={`w-full pr-5 pl-16 sm:pl-28 py-4 text-lg text-ellipsis placeholder:text-sm sm:placeholder:text-lg rounded-xl border shadow-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent ${inputClasses}`}
            placeholder={wide ? SEARCH_HINT : SEARCH_HINT_PHONE}
            maxLength={MAX_QUERY_LENGTH}
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
          {/* Icon alone on a phone, where the hint needs the room. */}
          <button
            type="submit"
            aria-label="بحث"
            className="absolute left-2 inset-y-2 flex items-center gap-2 px-3 sm:px-4 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-gray-800"
          >
            <Search size={20} aria-hidden="true" />
            <span className="hidden sm:inline">بحث</span>
          </button>
        </form>
        {/* Only with results: the options change how results are rendered.
            `results` survives a refetch, so the row does not blink during a
            new search. */}
        {results.length > 0 && <SearchOptions />}
        {/* The domains in which the term has results. Shown with the results
            and, when the search is narrowed to a domain that has none, on its
            own: it is then the way out. */}
        {facets.length > 0 && (
          <DomainFilter
            className="mt-3"
            facets={facets.map((f) => ({ ...f, count: f.number_groups }))}
            selected={domains}
            onChange={changeDomains}
          />
        )}
      </div>

      {/* Error Message */}
      {error && (
        <div className="max-w-4xl w-full mx-auto mt-4 px-4">
          <div className="bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded relative" role="alert">
            <span className="block sm:inline">{error}</span>
          </div>
        </div>
      )}

      {/* Loading State */}
      {loading && (
        <div className="max-w-4xl w-full mx-auto mt-8 text-center">
          <p className="text-lg">جارٍ البحث...</p>
        </div>
      )}

      {/* Landing cards (until a search is made) */}
      {submittedTerm.length === 0 && <LandingCards stats={stats} />}

      {/* Results Section */}
      <div className="max-w-4xl mx-auto mt-8 px-4 pb-12 w-full">
        {!loading && !error && results.length === 0 && submittedTerm.length >= 3 && (
          <div className={`${cardClasses} rounded-lg p-6 text-center`}>
            {domains.length > 0 && facets.length > 0 ? (
              <>
                <p className="text-lg">
                  {domains.length === 1
                    ? 'لا نتائج في المجال المحدّد.'
                    : 'لا نتائج في المجالات المحدّدة.'}
                </p>
                <button
                  type="button"
                  onClick={() => changeDomains([])}
                  className="mt-3 text-blue-600 hover:underline dark:text-blue-400"
                >
                  ابحث في كل المجالات
                </button>
              </>
            ) : (
              <p className="text-lg">عذرًا، لم نعثر على أي نتائج.</p>
            )}
          </div>
        )}
        {!loading && !error && results.length === 0 && submittedTerm.length > 0 && submittedTerm.length < 3 && (
          <div className={`${cardClasses} rounded-lg p-6 text-center`}>
            <p className="text-lg">يرجى إدخال 3 أحرف على الأقل للبحث.</p>
          </div>
        )}
        {results.map((group, index) => {
          // Elected by the API over all the groups of the query (at most one);
          // shown as the card's blue border alone, a badge took too much room.
          const isTopResult = group.suggested === true;
          const citations = groupCitations(group.occurences);
          const groupPopupId = `group-${index}`;
          const entriesId = `group-${index}-entries`;

          const expanded = !!expandedGroups[index];
          // The whole header is the toggle (a chevron alone was too small a
          // target), but a click that selected text (copying a term) is not
          // a toggle. Links and buttons live in the entries below, never in
          // the header.
          const onHeaderClick = () => {
            if (window.getSelection?.()?.toString()) return;
            toggleGroup(index);
          };

          return (
          <div key={index} title={isTopResult ? 'الترجمة المقترحة' : undefined} className={`${cardClasses} rounded-lg mb-6 ${isTopResult ? 'border-2 border-blue-500' : ''}`}>
            {/* Card Header: number, terms, dots and sentence of the entries,
                then the toggle with the entry count. */}
            <div
              onClick={onHeaderClick}
              className={`flex items-center gap-4 px-6 py-5 cursor-pointer select-text transition-colors hover:bg-gray-50 dark:hover:bg-gray-700/40 ${expanded || settings.morphology ? 'rounded-t-lg' : 'rounded-lg'} ${expanded ? 'border-b border-gray-200 dark:border-gray-700' : ''}`}
            >
              <span className="text-lg font-semibold text-blue-600 self-start">{index + 1}</span>
              <div className="flex-1 min-w-0">
                <div className="flex flex-col sm:flex-row sm:items-start gap-4">
                  <div className="text-right">
                    <span className="text-xl font-bold">{group.arabic_normalised}</span>
                  </div>
                  <div dir="ltr" className="text-left overflow-hidden">
                    <div className="flex flex-col gap-2">
                      <div className="flex items-center gap-2">
                        <LanguageLabel lang="en" />
                        <span className="text-xl font-bold break-words">{group.english_normalised}</span>
                      </div>
                      {group.french_normalised && (
                        <div className="flex items-center gap-2">
                          <LanguageLabel lang="fr" />
                          <span className="text-lg text-gray-600 dark:text-gray-300 italic break-words">
                            {group.french_normalised}
                          </span>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
                {/* Plain labels: nothing in the header is clickable. */}
                <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5">
                  <EntryDots occurences={group.occurences} />
                  <p className="text-sm text-gray-500 dark:text-gray-400">
                    {formatDictionaryCount(group.occurences)}
                  </p>
                  <DomainTags domains={group.domains} max={GROUP_DOMAINS_SHOWN} />
                </div>
              </div>
              {/* A real button, so the keyboard reaches the toggle too. The
                  count says how many entries it opens. */}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  toggleGroup(index);
                }}
                aria-expanded={expanded}
                aria-controls={entriesId}
                aria-label={expanded ? 'طيّ مداخل المعاجم' : 'عرض مداخل المعاجم'}
                className="flex-shrink-0 inline-flex items-center gap-1 rounded-full py-1.5 ps-2.5 pe-1.5 text-gray-400 hover:bg-gray-200 hover:text-gray-700 dark:hover:bg-gray-600 dark:hover:text-gray-200 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
              >
                <span className="text-base font-semibold tabular-nums text-gray-500 dark:text-gray-400">
                  {group.occurences.length}
                </span>
                <ChevronDown
                  size={22}
                  className={`transition-transform ${expanded ? 'rotate-180' : ''}`}
                  aria-hidden="true"
                />
              </button>
            </div>

            {/* Dictionary entries, only when expanded; the grouped citation
                action shows with the entries it cites. */}
            {expanded && (
            <div className="px-6 pb-6 pt-3">
              {citations.length > 1 && (
                <div className="flex justify-end mb-3">
                  <GroupedCitation
                    citations={citations}
                    open={openPopupId === groupPopupId}
                    onToggle={() => setOpenPopupId(openPopupId === groupPopupId ? null : groupPopupId)}
                  />
                </div>
              )}

              <div id={entriesId}>
              {group.occurences.map((occurrence, occIndex) => (
                <div key={occIndex} className={`mb-2 last:mb-0 ${occurrenceClasses} p-3 rounded`}>
                  <div className="flex justify-between items-center gap-2">
                    <div className="flex-1">
                      <p className="text-sm text-gray-500 mb-1">
                        {formatDictionaryInfo(occurrence)}
                      </p>
                      <div className="mt-2 flex flex-col sm:flex-row sm:items-start gap-4">
                        <div className="text-right">
                          <span>{occurrence.arabic}</span>
                        </div>
                        <div dir="ltr" className="text-left overflow-hidden">
                          <div className="flex flex-col gap-2">
                            <div className="flex items-center gap-2">
                              <LanguageLabel lang="en" />
                              <span className="text-gray-700 dark:text-gray-300 break-words">
                                {occurrence.english}
                              </span>
                            </div>
                            {occurrence.french && (
                              <div className="flex items-center gap-2">
                                <LanguageLabel lang="fr" />
                                <span className="text-gray-600 dark:text-gray-400 italic break-words">
                                  {occurrence.french}
                                </span>
                              </div>
                            )}
                          </div>
                        </div>
                      </div>
                      {/* Arabic description section */}
                      {occurrence.description && (
                        <ExpandableText text={occurrence.description} />
                      )}
                    </div>
                    {occurrence.uri && (
                      <a 
                        href={occurrence.uri}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-gray-400 hover:text-blue-600 mr-2"
                      >
                        <ExternalLink size={16} />
                      </a>
                    )}
                  </div>
                </div>
              ))}
              </div>
            </div>
            )}

            {/* Brings its own top divider. */}
            {settings.morphology && (
              <div className="px-6 pb-6 -mt-2">
                <MorphologySection group={group} />
              </div>
            )}
          </div>
        )})}

        {/* Next page */}
        {!loading && results.length > 0 && results.length < totalGroups && (
          <div className="text-center">
            <button
              onClick={loadMore}
              disabled={loadingMore}
              className="px-5 py-2.5 rounded-lg border border-blue-500 text-blue-600 hover:bg-blue-50 disabled:opacity-60 disabled:cursor-wait dark:text-blue-400 dark:border-blue-400 dark:hover:bg-gray-800"
            >
              {loadingMore
                ? 'جارٍ التحميل...'
                : `عرض المزيد من النتائج (${formatNumber(totalGroups - results.length)})`}
            </button>
            {loadMoreFailed && (
              <p className="mt-3 text-sm text-red-600 dark:text-red-400" role="alert">
                تعذّر تحميل المزيد من النتائج. الرجاء المحاولة مرة أخرى.
              </p>
            )}
          </div>
        )}
      </div>

      <SiteFooter />
    </div>
  );
};

export default DictionaryApp;
