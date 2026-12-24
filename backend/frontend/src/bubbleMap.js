// src/bubbleMap.js
//
// The layout of «خريطة المعاجم» on /dictionaries (BubbleMap.jsx): every
// dictionary is a circle whose area is its number of terms, the dictionaries
// of a domain are packed in a circle of their own under the domain's name,
// and the domains are packed in turn, into a shape as wide as the page allows.
// A dictionary of two domains is in both. No React and no DOM here: the
// caller measures the names (`measure`).
//
// The packing is greedy, largest circle first: each one goes to the best free
// spot among those that touch two circles already placed. It is not the
// tightest packing there is, but it needs no library, it is the same at every
// load, and what "best" means gives the map its shape: nearest the centre,
// sideways rather than up, for the wide map of a desktop; highest, within the
// width of the screen, for the column of a phone.

// The surface left between two dictionaries, and around a domain's.
const GAP = 2;
const DOMAIN_PADDING = 6;
const DOMAIN_GAP = 6;
// The smallest dictionaries (a hundred terms) would be a pixel wide.
const MIN_RADIUS = 4;
// The largest dictionary, and the pixels of a one-term dictionary's radius,
// however few dictionaries are on the map: a domain alone on it is enlarged,
// not blown up to the width of the page.
const MAX_RADIUS = 130;
const MAX_SCALE = 1.4;
// The map's height where it is wider than a phone: about one screen.
const MAX_HEIGHT = 620;
const LABEL_HEIGHT = 18;
const LABEL_PADDING = 12;
const EPSILON = 1e-6;

// Sets x and y on `circles` ([{ r }]), `gap` apart, largest first.
//
// - Without `strip`, each circle goes to the free spot nearest the first one;
//   `stretch` > 1 counts a step sideways for less than a step up or down, and
//   so widens the shape.
// - With `strip` (a width), the circles stay within that width and each goes
//   to the highest free spot: a column, the largest circle at its top, for a
//   map that is read by scrolling down.
const pack = (circles, gap, { stretch = 1, strip = 0 } = {}) => {
  const placed = [];
  const reach = (circle) => circle.r + gap / 2;
  const cost = strip
    ? (x, y) => y + Math.abs(x) * 0.05
    : (x, y) => (x / stretch) ** 2 + y ** 2;
  [...circles]
    .sort((a, b) => b.r - a.r)
    .forEach((circle) => {
      const r = reach(circle);
      const wall = strip / 2 - r;
      let spot = null;
      let best = Infinity;
      const consider = (x, y) => {
        if (strip && (y < 0 || Math.abs(x) > wall + EPSILON)) return;
        const price = cost(x, y);
        if (
          price < best &&
          placed.every((p) => Math.hypot(p.x - x, p.y - y) >= reach(p) + r - EPSILON)
        ) {
          best = price;
          spot = { x, y };
        }
      };
      if (placed.length === 0) consider(0, 0);
      placed.forEach((a, i) => {
        const ra = reach(a) + r;
        // Beside or under the only circle there is.
        if (placed.length === 1) {
          consider(a.x + ra, a.y);
          consider(a.x, a.y + ra);
        }
        // Against a side of the strip.
        if (strip && wall > 0) {
          [-wall, wall].forEach((x) => {
            const dy = Math.sqrt(Math.max(0, ra * ra - (x - a.x) ** 2));
            if (Math.abs(x - a.x) <= ra) {
              consider(x, a.y + dy);
              consider(x, a.y - dy);
            }
          });
        }
        // Against two circles: the two points at `ra` from a and `rb` from b.
        for (let j = i + 1; j < placed.length; j += 1) {
          const b = placed[j];
          const rb = reach(b) + r;
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const d = Math.hypot(dx, dy);
          if (d > ra + rb || d < Math.abs(ra - rb)) continue;
          const along = (ra * ra - rb * rb + d * d) / (2 * d);
          const aside = Math.sqrt(Math.max(0, ra * ra - along * along));
          consider(a.x + (along * dx - aside * dy) / d, a.y + (along * dy + aside * dx) / d);
          consider(a.x + (along * dx + aside * dy) / d, a.y + (along * dy - aside * dx) / d);
        }
      });
      // A circle wider than the strip: under everything.
      if (!spot) {
        spot = { x: 0, y: Math.max(0, ...placed.map((p) => p.y + reach(p))) + r };
      }
      circle.x = spot.x;
      circle.y = spot.y;
      placed.push(circle);
    });
};

// The smallest circle around `items` ([{ x, y, r }], r = 0 for a point), near
// enough: the centre walks towards whatever is farthest, by smaller and
// smaller steps (Bădoiu and Clarkson).
const enclose = (items) => {
  let x = items.reduce((sum, item) => sum + item.x, 0) / items.length;
  let y = items.reduce((sum, item) => sum + item.y, 0) / items.length;
  const farthest = () =>
    items.reduce(
      (far, item) => {
        const distance = Math.hypot(item.x - x, item.y - y) + item.r;
        return distance > far.distance ? { item, distance } : far;
      },
      { item: null, distance: -1 },
    );
  for (let step = 1; step <= 300; step += 1) {
    const { item, distance } = farthest();
    const toCentre = distance - item.r;
    if (toCentre > 0) {
      const ratio = distance / toCentre / (step + 1);
      x += (item.x - x) * ratio;
      y += (item.y - y) * ratio;
    }
  }
  return { x, y, r: farthest().distance };
};

// One domain: its dictionaries packed, its name above them, a circle around
// both. Positions are relative to that circle's centre.
const arrangeDomain = (domain, scale, measure) => {
  const bubbles = domain.dictionaries.map((dict) => ({
    dict,
    r: Math.max(MIN_RADIUS, scale * Math.sqrt(dict.nbr_entries ?? 0)),
  }));
  pack(bubbles, GAP);
  const core = enclose(bubbles);

  // The name sits as low as the dictionaries under it allow.
  const width = measure(domain.name_arabic) + LABEL_PADDING;
  let floor = core.y - core.r;
  let touched = false;
  bubbles.forEach((bubble) => {
    const dx = Math.max(0, Math.abs(bubble.x - core.x) - width / 2);
    if (dx >= bubble.r) return;
    const top = bubble.y - Math.sqrt(bubble.r * bubble.r - dx * dx);
    floor = touched ? Math.min(floor, top) : top;
    touched = true;
  });
  const label = { x: core.x, y: floor - GAP - LABEL_HEIGHT / 2 };
  const corners = [-1, 1].flatMap((sx) =>
    [-1, 1].map((sy) => ({
      x: label.x + (sx * width) / 2,
      y: label.y + (sy * LABEL_HEIGHT) / 2,
      r: 0,
    })),
  );
  const around = enclose([...bubbles, ...corners]);
  const shift = (point) => ({ ...point, x: point.x - around.x, y: point.y - around.y });
  return {
    domain,
    r: around.r + DOMAIN_PADDING,
    label: shift(label),
    bubbles: bubbles.map(shift),
  };
};

const arrange = (domains, scale, shape, measure) => {
  const groups = domains.map((domain) => arrangeDomain(domain, scale, measure));
  pack(groups, DOMAIN_GAP, shape);
  const left = Math.min(...groups.map((group) => group.x - group.r));
  const top = Math.min(...groups.map((group) => group.y - group.r));
  groups.forEach((group) => {
    group.x -= left;
    group.y -= top;
  });
  return {
    groups,
    width: Math.max(...groups.map((group) => group.x + group.r)),
    height: Math.max(...groups.map((group) => group.y + group.r)),
  };
};

// The dictionaries by domain, the domain of most terms first. `only` (slugs)
// keeps those domains alone: a dictionary of two domains is then in the
// selected one only.
export const domainsOf = (dictionaries, only = []) => {
  const domains = new Map();
  dictionaries.forEach((dict) =>
    (dict.domains ?? []).forEach((tag) => {
      if (only.length > 0 && !only.includes(tag.name_tech)) return;
      const domain = domains.get(tag.name_tech) ?? { ...tag, dictionaries: [], terms: 0 };
      domain.dictionaries.push(dict);
      domain.terms += dict.nbr_entries ?? 0;
      domains.set(tag.name_tech, domain);
    }),
  );
  return [...domains.values()].sort((a, b) => b.terms - a.terms);
};

// The widest phone: under this width the map is a column.
const COLUMN = 600;

// The map of `domains` (domainsOf()) in `width` pixels: { width, height,
// scale, domains: [{ slug, name, x, y, r, label: { x, y }, dictionaries, terms }],
// bubbles: [{ key, dict, slug, x, y, r }] }. A bubble's radius is
// scale × √terms. null when there is nothing to draw.
export const layoutBubbles = (domains, { width, measure }) => {
  if (domains.length === 0 || width <= 0) return null;
  const column = width < COLUMN;
  const shape = column ? { strip: width } : { stretch: width >= 900 ? 1.8 : 1.15 };
  const total = domains.reduce((sum, domain) => sum + domain.terms, 0) || 1;
  const largest =
    Math.max(...domains.flatMap((domain) => domain.dictionaries.map((d) => d.nbr_entries ?? 0))) || 1;
  const cap = Math.min(
    MAX_SCALE,
    Math.min(MAX_RADIUS, width * (column ? 0.22 : 0.3)) / Math.sqrt(largest),
  );

  // A column is as tall as it needs: its scale is the cap, less only if a
  // domain is wider than the screen. Elsewhere the map fills the room it has,
  // and since the names do not shrink with the circles, the scale that does
  // it is found by trying: a few rounds settle it.
  const tallest = column ? Infinity : MAX_HEIGHT;
  const room = (map) => Math.min(width / map.width, tallest / map.height);
  let scale = column
    ? cap
    : Math.min(cap, Math.sqrt((0.4 * width * width) / shape.stretch / (Math.PI * total)));
  let map = arrange(domains, scale, shape, measure);
  for (let round = 0; round < 4; round += 1) {
    const next = Math.min(cap, column ? scale * Math.min(1, room(map)) : scale * room(map));
    if (Math.abs(next - scale) < scale * 0.01) break;
    scale = next;
    map = arrange(domains, scale, shape, measure);
  }
  // What is left over is taken by squeezing the whole map a little.
  const fit = Math.min(1, room(map));

  return {
    width: map.width * fit,
    height: map.height * fit,
    scale: scale * fit,
    domains: map.groups.map((group) => ({
      slug: group.domain.name_tech,
      name: group.domain.name_arabic,
      dictionaries: group.domain.dictionaries.length,
      terms: group.domain.terms,
      x: group.x * fit,
      y: group.y * fit,
      r: group.r * fit,
      label: { x: (group.x + group.label.x) * fit, y: (group.y + group.label.y) * fit },
    })),
    bubbles: map.groups.flatMap((group) =>
      group.bubbles.map((bubble) => ({
        key: `${group.domain.name_tech}:${bubble.dict.id}`,
        dict: bubble.dict,
        slug: group.domain.name_tech,
        x: (group.x + bubble.x) * fit,
        y: (group.y + bubble.y) * fit,
        r: bubble.r * fit,
      })),
    ),
  };
};

// A dictionary's name as short as a circle needs it: without the publisher
// and year in brackets, and without the words nearly all of them start with.
export const shortName = (name) =>
  String(name ?? '')
    .replace(/\s*\([^)]*\)\s*$/, '')
    .replace(/^(?:المعجم الموحد ل{1,2}|(?:معجم|قاموس|قائمة|قاعدة|مسرد) (?:ال)?)مصطلحات /, '')
    .replace(/^مسرد /, '');
