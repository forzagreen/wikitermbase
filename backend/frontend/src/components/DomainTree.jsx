// src/components/DomainTree.jsx
//
// «شجرة المجالات» on /dictionaries: the tree of domains drawn as a graph,
// roots on the right, with the dictionaries hanging from its branches.
//
// - Every branch shows how many dictionaries it holds, itself and everything
//   under it. A branch without any is dashed: the tree is wider than what the
//   dictionaries cover, and the gaps are worth seeing.
// - A click on a branch selects it: its dictionaries, and those of the
//   branches under it, appear as leaves, and the page lists them as cards.
// - Typing in the search box, or narrowing with the filters above the tree
//   (`matches`), keeps the branches that hold a matching dictionary, with
//   those dictionaries as leaves. The top of the tree (TOP_DEPTH) stays too,
//   dimmed where nothing matches: what was found is seen in its place.
// - A branch written under two parents is drawn under the first; a dashed
//   line joins it to the other.
//
// The shape of the tree is edited on a wiki page (`source.url`), of which the
// site serves a copy; where a dictionary goes is its main subject on
// Wikidata. Nothing of either is decided here. Layout and search are in
// domainTree.js.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ExternalLink, Search, X } from 'lucide-react';
import { DICTIONARY_FORMS, TERM_FORMS, formatCount } from '../arabicCount';
import { DICT_TYPES } from '../dictTypes';
import { TOP_DEPTH, layoutTree, relatives } from '../domainTree';

// Dictionaries shown on one branch before «+N».
const LEAVES = 6;

const BUTTON =
  'rounded-md border border-gray-200 bg-white px-2.5 py-1 text-sm text-gray-700 hover:border-blue-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-200 dark:hover:border-blue-500';
const PILL =
  'absolute flex h-[26px] items-center justify-between gap-1.5 rounded-full border px-2.5 text-[13px] leading-none transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500';
const PILL_OFF =
  'border-gray-300 bg-white text-gray-800 hover:border-blue-400 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-100 dark:hover:border-blue-500';
const PILL_EMPTY =
  'border-dashed border-gray-300 bg-white text-gray-400 hover:border-blue-400 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-500';
const PILL_ON = 'border-blue-600 bg-blue-600 text-white';
const STROKE = {
  child: 'stroke-gray-300 dark:stroke-gray-600',
  leaf: 'stroke-gray-200 dark:stroke-gray-700',
  link: 'stroke-gray-400 dark:stroke-gray-500',
};

// Every branch folded from the third column on: the top of the tree on one
// screen.
const folded = (index) =>
  new Set(
    [...index.nodes.values()]
      .filter((node) => node.depth >= TOP_DEPTH && node.children.length > 0)
      .map((node) => node.id),
  );

// index: indexTree() of the tree and the dictionaries. matches: the ids the
// search and the filters keep, null when nothing narrows the tree. selected:
// a branch id or null.
const DomainTree = ({ index, source, selected, onSelect, query, onQuery, matches }) => {
  // The whole tree is some 1300 px wide and taller still: a phone starts
  // with the branches folded, except the way down to the branch a link
  // (`&node=`) opens the page on.
  const [collapsed, setCollapsed] = useState(() => {
    if (!window.matchMedia('(max-width: 767px)').matches) return new Set();
    const start = folded(index);
    for (let id = selected; index.nodes.has(id); id = index.nodes.get(id).parents[0]) start.delete(id);
    return start;
  });
  // Branches whose dictionaries are all shown, past LEAVES.
  const [unfolded, setUnfolded] = useState(() => new Set());
  const searching = matches !== null;

  const focus = useMemo(
    () => (selected && index.nodes.has(selected) ? relatives(index, selected) : null),
    [index, selected],
  );
  // The selected branch and what is under it show their dictionaries.
  const open = useMemo(() => {
    if (!focus) return new Set();
    const ancestors = new Set();
    const up = (id) =>
      index.nodes.get(id).parents.forEach((parent) => {
        if (!ancestors.has(parent)) {
          ancestors.add(parent);
          up(parent);
        }
      });
    up(selected);
    return new Set([...focus].filter((id) => !ancestors.has(id)));
  }, [index, focus, selected]);

  const count = (id) => {
    const below = index.dictionariesBelow(id);
    if (!searching) return below.size;
    let found = 0;
    below.forEach((dict) => {
      if (matches.has(dict)) found += 1;
    });
    return found;
  };

  const layout = useMemo(
    () =>
      layoutTree(index, {
        // A search keeps the top of the tree and, further down, the branches
        // where it found something. «غير مصنّف» is no part of the tree: it
        // shows only for what is found in it.
        visible: (id) => {
          if (!searching || count(id) > 0) return true;
          const node = index.nodes.get(id);
          return node.depth <= TOP_DEPTH && !node.unplaced;
        },
        // A search opens every branch it keeps, whatever was folded.
        expanded: (id) => searching || !collapsed.has(id),
        leaves: (id) => {
          const node = index.nodes.get(id);
          let ids = [];
          if (searching) ids = node.dictionaries.filter((dict) => matches.has(dict));
          else if (open.has(id)) ids = node.dictionaries;
          const shown = unfolded.has(id) ? ids : ids.slice(0, LEAVES);
          const leaves = shown.map((dict) => ({ kind: 'dictionary', dict: index.byId.get(dict) }));
          if (shown.length < ids.length) leaves.push({ kind: 'more', count: ids.length - shown.length });
          return leaves;
        },
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [index, matches, collapsed, unfolded, open],
  );

  // The graph is wider than a phone: the selected branch is brought into
  // view sideways, with its own dictionaries on its left as far as they fit
  // beside it. The page itself is not scrolled.
  const scroller = useRef(null);
  useEffect(() => {
    const box = scroller.current;
    const pill = box?.querySelector('button[aria-pressed="true"]');
    const branch = layout.items.find((item) => item.kind === 'branch' && item.id === selected);
    if (!pill || !branch) return;
    const frame = box.getBoundingClientRect();
    const at = pill.getBoundingClientRect();
    const edge = branch.right + branch.width;
    const leaves = layout.items.filter((item) => item.kind !== 'branch' && item.parent === selected);
    const wanted = Math.max(0, ...leaves.map((leaf) => leaf.right + leaf.width + 8 - edge));
    const room = Math.max(0, Math.min(wanted, frame.width - at.width - 16));
    if (at.left < frame.left + room) box.scrollLeft -= frame.left + room - at.left;
    else if (at.right > frame.right) box.scrollLeft += at.right - frame.right;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  const toggle = (set, update, id) => {
    const next = new Set(set);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    update(next);
  };

  const x = (right) => layout.width - right;
  const path = ({ x1, y1, x2, y2 }) => {
    const middle = (x(x1) + x(x2)) / 2;
    return `M${x(x1)},${y1} C${middle},${y1} ${middle},${y2} ${x(x2)},${y2}`;
  };
  const nothingFound = searching && matches.size === 0;

  return (
    <section aria-label="شجرة المجالات">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="relative block w-full sm:w-80">
          <span className="sr-only">ابحث عن معجم في الشجرة</span>
          <Search size={16} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input
            type="search"
            value={query}
            onChange={(e) => onQuery(e.target.value)}
            placeholder="ابحث عن معجم في الشجرة…"
            className="w-full rounded-md border border-gray-200 bg-white py-1.5 pl-3 pr-9 text-sm text-gray-900 placeholder-gray-400 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 dark:border-gray-700 dark:bg-gray-800 dark:text-white"
          />
        </label>
        {!searching && (
          <>
            <button type="button" className={BUTTON} onClick={() => setCollapsed(folded(index))}>
              طيّ الفروع
            </button>
            <button type="button" className={BUTTON} onClick={() => setCollapsed(new Set())}>
              بسط الفروع
            </button>
          </>
        )}
        {selected && index.nodes.has(selected) && (
          <button
            type="button"
            className={`${BUTTON} inline-flex items-center gap-1`}
            onClick={() => onSelect(null)}
          >
            <X size={14} />
            <span>إلغاء اختيار «{index.nodes.get(selected).name_arabic}»</span>
          </button>
        )}
      </div>

      {nothingFound && (
        <p role="status" className="mb-3 text-sm text-gray-600 dark:text-gray-300">
          لا يوجد معجم يطابق البحث.
        </p>
      )}

      <div
        ref={scroller}
        className="overflow-x-auto rounded-lg border border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-800"
      >
        <div className="relative" style={{ width: layout.width, height: layout.height }}>
          <svg
            className="absolute left-0 top-0"
            width={layout.width}
            height={layout.height}
            aria-hidden="true"
          >
            {layout.edges.map((edge) => (
              <path
                key={edge.key}
                d={path(edge)}
                fill="none"
                strokeWidth={edge.kind === 'link' ? 1.25 : 1.5}
                strokeDasharray={edge.kind === 'link' ? '4 4' : undefined}
                className={STROKE[edge.kind]}
              />
            ))}
          </svg>

          {layout.items.map((item) => {
            const top = item.y - 13;
            if (item.kind === 'more') {
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => toggle(unfolded, setUnfolded, item.parent)}
                  style={{ right: item.right, top }}
                  className="absolute h-[26px] rounded-full px-2 text-[13px] text-blue-600 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-400"
                >
                  +{item.count} أخرى
                </button>
              );
            }
            if (item.kind === 'dictionary') {
              const { dict } = item;
              const type = DICT_TYPES[dict.dict_type];
              const Tag = dict.arabterm_url ? 'a' : 'span';
              return (
                <Tag
                  key={item.key}
                  {...(dict.arabterm_url
                    ? { href: dict.arabterm_url, target: '_blank', rel: 'noopener noreferrer' }
                    : {})}
                  title={[dict.name_arabic, type?.label, formatCount(dict.nbr_entries ?? 0, TERM_FORMS)]
                    .filter(Boolean)
                    .join(' · ')}
                  style={{ right: item.right, top, width: item.width }}
                  className="group absolute flex h-[26px] items-center gap-1.5 rounded px-1.5 text-[13px] leading-none text-gray-700 hover:bg-blue-50 hover:text-blue-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-gray-200 dark:hover:bg-gray-700 dark:hover:text-blue-300"
                >
                  <span className={`h-2 w-2 shrink-0 rounded-full ${type?.dot ?? 'bg-gray-400'}`} />
                  <span className="truncate">{dict.name_arabic}</span>
                  {dict.arabterm_url && (
                    <ExternalLink size={12} className="shrink-0 opacity-0 group-hover:opacity-100" />
                  )}
                </Tag>
              );
            }

            const { node } = item;
            const total = count(item.id);
            const on = item.id === selected;
            // Dimmed: outside the selected branch's line or, in a search,
            // kept without a match.
            const dim = searching ? total === 0 : focus && !focus.has(item.id);
            const none = index.dictionariesBelow(item.id).size === 0;
            const folds = !searching && node.children.length > 0;
            return (
              <div key={item.key} className={dim ? 'opacity-40' : ''}>
                <button
                  type="button"
                  onClick={() => {
                    // Selecting a folded branch opens it: its dictionaries
                    // are under its branches.
                    if (!on && collapsed.has(item.id)) toggle(collapsed, setCollapsed, item.id);
                    onSelect(on ? null : item.id);
                  }}
                  aria-pressed={on}
                  title={`${node.name_arabic}: ${
                    none
                      ? 'لا معجم فيه بعد'
                      : total === 0
                        ? 'لا معجم فيه يطابق البحث'
                        : formatCount(total, DICTIONARY_FORMS)
                  }`}
                  style={{ right: item.right, top, width: item.width }}
                  className={`${PILL} ${on ? PILL_ON : none ? PILL_EMPTY : PILL_OFF}`}
                >
                  <span className="truncate">{node.name_arabic}</span>
                  <span
                    className={`shrink-0 text-[11px] tabular-nums ${on ? 'text-blue-100' : 'text-gray-400'}`}
                  >
                    {total}
                  </span>
                </button>
                {folds && (
                  <button
                    type="button"
                    onClick={() => toggle(collapsed, setCollapsed, item.id)}
                    aria-expanded={item.hidden === 0}
                    aria-label={
                      item.hidden === 0
                        ? `طيّ فروع «${node.name_arabic}»`
                        : `بسط فروع «${node.name_arabic}» (${item.hidden})`
                    }
                    style={{ right: item.right + item.width + 3, top: item.y - 8 }}
                    className="absolute flex h-4 min-w-4 items-center justify-center rounded-full border border-gray-300 bg-white px-0.5 text-[10px] leading-none text-gray-500 hover:border-blue-400 hover:text-blue-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-400"
                  >
                    {item.hidden === 0 ? '−' : `+${item.hidden}`}
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </div>

      <p className="mt-2 text-xs text-gray-500 dark:text-gray-400">
        الرقم عدد المعاجم في الفرع وما تحته. الفرع المتقطع الحدود لا معجم فيه بعد، والخط المتقطع يصل
        الفرع بأصل ثانٍ له.{' '}
        {source?.url && (
          <>
            شكل الشجرة يحدده المساهمون في{' '}
            <a
              href={source.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-600 hover:underline dark:text-blue-400"
            >
              صفحتها في ويكيبيديا
            </a>
            {source.timestamp && <>، وهذه نسختها بتاريخ {source.timestamp.slice(0, 10)}</>}. موضع كل
            معجم يحدده «الموضوع الرئيسي» في عنصره على ويكي بيانات.
          </>
        )}
      </p>
    </section>
  );
};

export default DomainTree;
