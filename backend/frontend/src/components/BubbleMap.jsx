// src/components/BubbleMap.jsx
//
// «خريطة المعاجم» on /dictionaries: what the dictionaries cover, at a glance.
// Every dictionary is a circle whose area is its number of terms and whose
// colour is its type; the circles of a domain are gathered under its name,
// and the domains of one large branch of the tree of domains («العلوم
// المادية») in a band under the branch's name. The layout is in bubbleMap.js.
//
// - The map shows what the filters above it keep («تخصيص البحث»): with domains
//   selected it has those alone, enlarged. A click on a domain's name selects
//   it (a second one takes it off), which is how the small circles of a
//   crowded map get large enough to read. A click on a branch's name does the
//   same with all its domains.
// - Pointing at a circle, or reaching it with the keyboard, shows the
//   dictionary's card; a click keeps the card open, with its links. The
//   pointer only has to be near a circle: the smallest are 8 px wide.
// - A dictionary of two domains is in both: its other circle is ringed too.
// - Names are written in the circles large enough for them. Everything the
//   map shows is in the list view as well, in words.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ExternalLink, X } from 'lucide-react';
import DomainTags from './DomainTags';
import { DICTIONARY_FORMS, DOMAIN_FORMS, TERM_FORMS, formatCount } from '../arabicCount';
import { DICT_TYPES } from '../dictTypes';
import { domainsOf, layoutBubbles, shortName } from '../bubbleMap';

// How far from a circle the pointer still reaches it.
const REACH = 12;
// The smallest circle with its dictionary's name in it.
const NAMED_RADIUS = 28;
const CARD_WIDTH = 280;
// The circles drawn in the legend of sizes: those of these numbers of terms
// that are neither a dot nor larger than a line of text can take.
const SIZES = [100000, 10000, 1000, 100];

const OTHER_TYPE = 'border-gray-400 bg-gray-400/25 dark:border-gray-400 dark:bg-gray-400/25';
const MOVING = 'transition-[left,top,width,height] duration-500 motion-reduce:transition-none';

// The width of a name as the map writes it: a domain's (text-xs
// font-semibold), or a branch's (`large`: text-sm font-bold).
let ruler = null;
const nameWidth = (text, large = false) => {
  if (!ruler) ruler = document.createElement('canvas').getContext('2d');
  ruler.font = `${large ? '700 14px' : '600 12px'} ${getComputedStyle(document.body).fontFamily}`;
  return ruler.measureText(text).width;
};

// dictionaries: those the filters keep. selected: the domains the page is
// narrowed to (slugs). branches: the branch of the tree each domain is under
// (topBranches() of domainTree.js), null to draw the domains without them.
// onToggleDomains(slugs) selects domains, or takes them off when they are all
// selected.
const BubbleMap = ({ dictionaries, selected, branches = null, onToggleDomains }) => {
  const frame = useRef(null);
  const room = useRef(null);
  const plot = useRef(null);
  const [width, setWidth] = useState(0);
  // The circle whose card is shown: { key, pinned }.
  const [active, setActive] = useState(null);

  // The room for the map: the frame without its padding.
  useLayoutEffect(() => {
    const box = room.current;
    const measure = () => setWidth(box.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, []);

  const layout = useMemo(
    () =>
      layoutBubbles(domainsOf(dictionaries, selected), {
        width,
        measure: nameWidth,
        groupOf: branches,
      }),
    [dictionaries, selected, branches, width],
  );
  const shown = layout?.bubbles.find((bubble) => bubble.key === active?.key) ?? null;
  const pinned = Boolean(shown && active.pinned);

  // A pinned card closes on Escape and on a click outside the map.
  useEffect(() => {
    if (!pinned) return undefined;
    const onKey = (e) => e.key === 'Escape' && setActive(null);
    const onDown = (e) => !frame.current?.contains(e.target) && setActive(null);
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onDown);
    };
  }, [pinned]);

  const nearest = (e) => {
    const box = plot.current.getBoundingClientRect();
    const x = e.clientX - box.left;
    const y = e.clientY - box.top;
    let found = null;
    let gap = REACH;
    layout.bubbles.forEach((bubble) => {
      const distance = Math.hypot(bubble.x - x, bubble.y - y) - bubble.r;
      if (distance < gap) {
        gap = distance;
        found = bubble;
      }
    });
    return found;
  };
  const point = (bubble) => {
    if (!pinned) setActive(bubble ? { key: bubble.key, pinned: false } : null);
  };
  const pin = (bubble) =>
    setActive(!bubble || (pinned && bubble.key === active.key) ? null : { key: bubble.key, pinned: true });

  const types = Object.keys(DICT_TYPES).filter((type) =>
    dictionaries.some((dict) => dict.dict_type === type),
  );
  const sizes = layout
    ? SIZES.map((terms) => ({ terms, r: layout.scale * Math.sqrt(terms) }))
        .filter(({ r }) => r >= 4 && r <= 30)
        .slice(0, 2)
        .reverse()
    : [];

  // The card of the circle pointed at: above it where there is room, and
  // inside the map sideways.
  const card = () => {
    const { dict, x, y, r } = shown;
    const type = DICT_TYPES[dict.dict_type];
    const cardWidth = Math.min(CARD_WIDTH, layout.width);
    const left = Math.max(0, Math.min(x - cardWidth / 2, layout.width - cardWidth));
    const above = y - r >= 190;
    return (
      <div
        dir="rtl"
        role={pinned ? 'dialog' : 'tooltip'}
        aria-label={dict.name_arabic}
        onClick={(e) => e.stopPropagation()}
        style={{
          left,
          width: cardWidth,
          ...(above ? { bottom: layout.height - (y - r) + 8 } : { top: y + r + 8 }),
        }}
        className={`absolute z-20 rounded-lg border border-gray-200 bg-white p-3 text-right shadow-lg dark:border-gray-600 dark:bg-gray-800 ${
          pinned ? '' : 'pointer-events-none'
        }`}
      >
        {pinned && (
          <button
            type="button"
            onClick={() => setActive(null)}
            aria-label="إغلاق"
            className="absolute left-2 top-2 rounded p-0.5 text-gray-400 hover:text-gray-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:hover:text-gray-200"
          >
            <X size={16} />
          </button>
        )}
        <div className={`mb-1.5 flex flex-wrap items-center gap-1.5 ${pinned ? 'pl-6' : ''}`}>
          {type && (
            <span className={`rounded px-2 py-0.5 text-xs font-semibold ${type.badge}`}>
              {type.label}
            </span>
          )}
          <DomainTags domains={dict.domains} />
        </div>
        <p className="text-sm font-bold leading-snug">{dict.name_arabic}</p>
        {dict.name_english && (
          <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400" dir="ltr">
            {dict.name_english}
          </p>
        )}
        <p className="mt-2 text-base font-bold tabular-nums">
          {formatCount(dict.nbr_entries ?? 0, TERM_FORMS)}
        </p>
        {pinned ? (
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-gray-200 pt-2 text-sm dark:border-gray-700">
            {dict.arabterm_url && (
              <a
                href={dict.arabterm_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-semibold text-blue-600 hover:underline dark:text-blue-400"
              >
                <span>تصفّح المعجم</span>
                <ExternalLink size={14} />
              </a>
            )}
            {dict.wikidata_id && (
              <a
                href={`https://www.wikidata.org/wiki/${dict.wikidata_id}?uselang=ar`}
                target="_blank"
                rel="noopener noreferrer"
                title="عنصر ويكي بيانات"
                className="inline-flex items-center gap-1 text-blue-500 hover:underline dark:text-blue-400"
              >
                <span>{dict.wikidata_id}</span>
                <ExternalLink size={14} />
              </a>
            )}
          </div>
        ) : (
          <p className="mt-1.5 text-xs text-gray-400 dark:text-gray-500">
            اضغط على الدائرة لتثبيت البطاقة وفتح المعجم.
          </p>
        )}
      </div>
    );
  };

  return (
    <section aria-label="خريطة المعاجم">
      <div
        ref={frame}
        className="rounded-lg border border-gray-200 bg-white p-2 dark:border-gray-700 dark:bg-gray-800 sm:p-4"
      >
        <div ref={room} />
        {layout && (
          // The circles are placed in pixels from the left, whatever the
          // page's direction.
          <div
            ref={plot}
            dir="ltr"
            className="relative mx-auto"
            style={{ width: layout.width, height: layout.height }}
            onPointerMove={(e) => e.pointerType === 'mouse' && point(nearest(e))}
            onPointerLeave={() => point(null)}
            onClick={(e) => pin(nearest(e))}
          >
            {layout.clusters.map((cluster) => {
              const on = cluster.slugs.every((slug) => selected.includes(slug));
              return (
                <div key={cluster.id}>
                  <div
                    aria-hidden="true"
                    style={{
                      left: cluster.left,
                      top: cluster.top,
                      width: cluster.width,
                      height: cluster.height,
                    }}
                    className={`absolute rounded-xl border border-gray-200 bg-gray-50 dark:border-gray-700 dark:bg-gray-900/40 ${MOVING}`}
                  />
                  <button
                    type="button"
                    dir="rtl"
                    onClick={(e) => {
                      e.stopPropagation();
                      setActive(null);
                      onToggleDomains(cluster.slugs);
                    }}
                    aria-pressed={on}
                    title={`${cluster.name}: ${formatCount(cluster.slugs.length, DOMAIN_FORMS)}، ${formatCount(cluster.dictionaries, DICTIONARY_FORMS)}، ${formatCount(cluster.terms, TERM_FORMS)}. ${
                      on ? 'اضغط لإلغاء الحصر في مجالات هذا الفرع' : 'اضغط لعرض مجالات هذا الفرع وحدها'
                    }`}
                    style={{ left: cluster.label.x, top: cluster.label.y }}
                    className={`absolute z-10 inline-flex h-[22px] -translate-x-1/2 -translate-y-1/2 items-center gap-0.5 whitespace-nowrap rounded px-1 text-sm font-bold leading-none hover:text-blue-700 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:hover:text-blue-300 ${MOVING} ${
                      on ? 'text-blue-700 dark:text-blue-300' : 'text-gray-800 dark:text-gray-100'
                    }`}
                  >
                    <span>{cluster.name}</span>
                    {on && <X size={14} aria-hidden="true" />}
                  </button>
                </div>
              );
            })}

            {layout.domains.map((domain) => {
              const on = selected.includes(domain.slug);
              return (
                <div key={domain.slug}>
                  <div
                    aria-hidden="true"
                    style={{
                      left: domain.x - domain.r,
                      top: domain.y - domain.r,
                      width: domain.r * 2,
                      height: domain.r * 2,
                    }}
                    className={`absolute rounded-full border border-gray-200 dark:border-gray-700 ${MOVING} ${
                      // On a band's grey, a domain is the colour of the page.
                      domain.framed ? 'bg-white dark:bg-gray-800' : 'bg-gray-50 dark:bg-gray-900/40'
                    }`}
                  />
                  <button
                    type="button"
                    dir="rtl"
                    onClick={(e) => {
                      e.stopPropagation();
                      setActive(null);
                      onToggleDomains([domain.slug]);
                    }}
                    aria-pressed={on}
                    title={`${domain.name}: ${formatCount(domain.dictionaries, DICTIONARY_FORMS)}، ${formatCount(domain.terms, TERM_FORMS)}. ${
                      on ? 'اضغط لإلغاء الحصر في هذا المجال' : 'اضغط لعرض هذا المجال وحده'
                    }`}
                    style={{ left: domain.label.x, top: domain.label.y }}
                    className={`absolute z-10 inline-flex h-[18px] -translate-x-1/2 -translate-y-1/2 items-center gap-0.5 whitespace-nowrap rounded px-1 text-xs font-semibold leading-none hover:text-blue-700 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:hover:text-blue-300 ${MOVING} ${
                      on ? 'text-blue-700 dark:text-blue-300' : 'text-gray-600 dark:text-gray-300'
                    }`}
                  >
                    <span>{domain.name}</span>
                    {on && <X size={12} aria-hidden="true" />}
                  </button>
                </div>
              );
            })}

            {layout.bubbles.map((bubble) => {
              const { dict, r } = bubble;
              const type = DICT_TYPES[dict.dict_type];
              const lit = shown && shown.dict.id === dict.id;
              // The name takes the square inside the circle, and a little more
              // sideways: the middle lines have more room than the first.
              const lines = Math.floor((r * 1.4 - 2) / 14);
              return (
                <button
                  key={bubble.key}
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    pin(bubble);
                  }}
                  onFocus={() => point(bubble)}
                  onBlur={() => point(null)}
                  aria-label={`${dict.name_arabic}: ${formatCount(dict.nbr_entries ?? 0, TERM_FORMS)}`}
                  aria-expanded={pinned && active.key === bubble.key}
                  style={{ left: bubble.x - r, top: bubble.y - r, width: r * 2, height: r * 2 }}
                  className={`absolute flex items-center justify-center rounded-full border focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-1 ${MOVING} ${
                    type?.bubble ?? OTHER_TYPE
                  } ${lit ? 'z-10 ring-2 ring-gray-900 ring-offset-1 dark:ring-white dark:ring-offset-gray-800' : ''}`}
                >
                  {r >= NAMED_RADIUS && (
                    <span
                      dir="rtl"
                      aria-hidden="true"
                      style={{
                        maxWidth: r * 1.55,
                        display: '-webkit-box',
                        WebkitBoxOrient: 'vertical',
                        WebkitLineClamp: lines,
                      }}
                      className="overflow-hidden text-center text-[11px] leading-[14px] text-gray-900 dark:text-gray-100"
                    >
                      {shortName(dict.name_arabic)}
                    </span>
                  )}
                </button>
              );
            })}

            {shown && card()}
          </div>
        )}
        {width > 0 && !layout && (
          <p className="py-12 text-center text-sm text-gray-600 dark:text-gray-300">
            لا معجم هنا بعد.
          </p>
        )}
      </div>

      {layout && (
        <div className="mt-2 space-y-1.5 text-xs text-gray-500 dark:text-gray-400">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            {types.length > 1 &&
              types.map((type) => (
                <span key={type} className="inline-flex items-center gap-1.5">
                  <span className={`h-3 w-3 rounded-full border ${DICT_TYPES[type].bubble}`} />
                  <span>{DICT_TYPES[type].plural}</span>
                </span>
              ))}
            {sizes.map(({ terms, r }) => (
              <span key={terms} className="inline-flex items-center gap-1.5">
                <span
                  style={{ width: r * 2, height: r * 2 }}
                  className="rounded-full border border-gray-400 dark:border-gray-500"
                />
                <span>{formatCount(terms, TERM_FORMS)}</span>
              </span>
            ))}
          </div>
          <p>
            كل دائرة معجم: مساحتها بعدد مصطلحاته، ولونها بنوعه. المعاجم مجموعة حسب مجالاتها
            {layout.clusters.length > 0 && '، والمجالات حسب الفروع الكبرى في شجرة المجالات'}، والمعجم ذو
            المجالين يظهر في كليهما. اضغط على اسم مجال{layout.clusters.length > 0 && ' أو فرع'}{' '}
            لتكبيره وحده، وعلى دائرة لبطاقة معجمها.
          </p>
        </div>
      )}
    </section>
  );
};

export default BubbleMap;
