// src/bubbleMap.js
//
// The layout of «خريطة المعاجم» on /dictionaries (BubbleMap.jsx): every
// dictionary is a circle whose area is its number of terms, the dictionaries
// of a domain are packed in a circle of their own under the domain's name,
// and the domains of one large branch of the tree of domains («العلوم
// المادية», the tree's third column) are gathered in a band under the branch's
// name: bands side by side where the page is wide, one under the other on a
// phone. A dictionary of two domains is in both. No React and no DOM here: the
// caller measures the names (`measure`) and says which branch a domain is
// under (`groupOf`, topBranches() of domainTree.js).
//
// A branch is a band and not a third circle around its domains' circles on
// purpose: circles packed in circles packed in a rectangle leave half of it
// empty, and the dictionaries came out half as wide (tried, 2026-12-24).
// Bands tile the map, so the circles keep nearly the size they have without
// the branches.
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
const CLUSTER_PADDING = 8;
const CLUSTER_GAP = 10;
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
const CLUSTER_LABEL_HEIGHT = 22;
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

// The two ways to arrange a map return { groups, frames, width, height }: the
// domains (arrangeDomain(), with x and y in the map) and the bands drawn
// behind those of a branch ({ cluster, left, top, width, height, label }).

// The domains alone, as one shape.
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
    frames: [],
    width: Math.max(...groups.map((group) => group.x + group.r)),
    height: Math.max(...groups.map((group) => group.y + group.r)),
  };
};

// The domains by branch, the branch of most terms first; a domain that
// `groupOf` does not know is alone, in a cluster without a name. A dictionary
// of two domains of a branch counts once.
const clustersOf = (domains, groupOf) => {
  const clusters = new Map();
  domains.forEach((domain) => {
    const branch = groupOf?.get(domain.name_tech);
    const key = branch ? `branch:${branch.id}` : `domain:${domain.name_tech}`;
    const cluster = clusters.get(key) ?? {
      id: branch?.id ?? null,
      name: branch?.name_arabic ?? null,
      domains: [],
      sizes: new Map(),
    };
    cluster.domains.push(domain);
    domain.dictionaries.forEach((dict) => cluster.sizes.set(dict.id, dict.nbr_entries ?? 0));
    clusters.set(key, cluster);
  });
  return [...clusters.values()]
    .map(({ sizes, ...cluster }) => ({
      ...cluster,
      dictionaries: sizes.size,
      terms: [...sizes.values()].reduce((sum, terms) => sum + terms, 0),
    }))
    .sort((a, b) => b.terms - a.terms);
};

// A band per cluster, its domains arranged but not placed yet. `narrowest` is
// the width its largest domain and its name need, `widest` the width of its
// domains in one row. The domain of no branch is a band too, without a name
// and without a frame.
const bandsOf = (clusters, scale, measure) =>
  clusters.map((cluster) => {
    const named = Boolean(cluster.name);
    const members = cluster.domains.map((domain) => ({
      ...arrangeDomain(domain, scale, measure),
      framed: named,
    }));
    const padding = named ? CLUSTER_PADDING : 0;
    const across = members.map((group) => 2 * group.r + DOMAIN_GAP);
    return {
      cluster,
      members,
      padding,
      head: named ? CLUSTER_PADDING + CLUSTER_LABEL_HEIGHT : 0,
      narrowest:
        2 * padding +
        Math.max(...across, named ? measure(cluster.name, true) + LABEL_PADDING : 0),
      widest: 2 * padding + across.reduce((sum, size) => sum + size, 0),
    };
  });

// Packs a band's domains as a column, `width` wide with the band's padding,
// under its name: x from the band's middle, y from its top. Sets the band's
// height, which it returns, and `needs`, the width that this took.
const fill = (band, width) => {
  const { members } = band;
  pack(members, DOMAIN_GAP, { strip: width - 2 * band.padding });
  const left = Math.min(...members.map((group) => group.x - group.r));
  const right = Math.max(...members.map((group) => group.x + group.r));
  const top = Math.min(...members.map((group) => group.y - group.r));
  const bottom = Math.max(...members.map((group) => group.y + group.r));
  members.forEach((group) => {
    group.x -= (left + right) / 2;
    group.y += band.head - top;
  });
  band.height = band.head + bottom - top + band.padding;
  band.needs = Math.max(band.narrowest, right - left + 2 * band.padding);
  return band.height;
};

// What arrangeColumns() and arrangeRows() return: the domains where their
// bands are, and the frame of each band that has a name.
const drawn = (bands, width, height) => ({
  groups: bands.flatMap((band) => band.members),
  frames: bands
    .filter((band) => band.cluster.name)
    .map((band) => ({
      cluster: band.cluster,
      ...band.frame,
      label: {
        x: band.frame.left + band.frame.width / 2,
        y: band.frame.top + band.padding + CLUSTER_LABEL_HEIGHT / 2,
      },
    })),
  width,
  height,
});

// Puts a band (filled) in its frame: the domains under the middle of its top.
const settle = (band, frame) => {
  band.frame = frame;
  band.members.forEach((group) => {
    group.x += frame.left + frame.width / 2;
    group.y += frame.top;
  });
};

// The bands (bandsOf()) side by side, in columns no taller than `tallest`,
// the first one on the right, where an Arabic page starts. A band goes under
// another one where a column has the room and the width for it; otherwise it
// is a column of its own, the narrowest that keeps it under `tallest`.
const arrangeColumns = (bands, tallest) => {
  const columns = [];
  bands.forEach((band) => {
    const host = [...columns]
      .reverse()
      .find(
        (column) =>
          band.narrowest <= column.width &&
          column.height + CLUSTER_GAP + fill(band, column.width) <= tallest,
      );
    if (host) {
      host.bands.push(band);
      host.height += CLUSTER_GAP + band.height;
      return;
    }
    let width = band.narrowest;
    if (fill(band, width) > tallest) {
      let wide = Math.max(band.widest, width);
      for (let step = 0; step < 10; step += 1) {
        const middle = (width + wide) / 2;
        if (fill(band, middle) > tallest) width = middle;
        else wide = middle;
      }
      width = wide;
    }
    columns.push({ width, height: fill(band, width), bands: [band] });
  });

  const width = columns.reduce((sum, column) => sum + column.width + CLUSTER_GAP, -CLUSTER_GAP);
  const height = Math.max(...columns.map((column) => column.height));
  let right = width;
  columns.forEach((column) => {
    let top = 0;
    column.bands.forEach((band, i) => {
      // Tried at other widths since: at the column's again.
      fill(band, column.width);
      settle(band, {
        left: right - column.width,
        top,
        width: column.width,
        // The last band of a column goes down to the foot of the map.
        height: i === column.bands.length - 1 ? height - top : band.height,
      });
      top += band.height + CLUSTER_GAP;
    });
    right -= column.width + CLUSTER_GAP;
  });
  return drawn(bands, width, height);
};

// The bands one under the other, each across `width` and as tall as it needs:
// the map of a phone. Bands that leave room beside them share a row, from the
// right, and the row's width between them.
const arrangeRows = (bands, width) => {
  const rows = [];
  bands.forEach((band) => {
    fill(band, Math.max(width, band.narrowest));
    const row = rows[rows.length - 1];
    if (row && row.needs + CLUSTER_GAP + band.needs <= width) {
      row.bands.push(band);
      row.needs += CLUSTER_GAP + band.needs;
    } else {
      rows.push({ bands: [band], needs: band.needs });
    }
  });
  const across = Math.max(width, ...rows.map((row) => row.needs));
  let top = 0;
  rows.forEach((row) => {
    const height = Math.max(...row.bands.map((band) => band.height));
    const spare = (across - row.needs) / row.bands.length;
    let right = across;
    row.bands.forEach((band) => {
      const span = band.needs + spare;
      settle(band, { left: right - span, top, width: span, height });
      right -= span + CLUSTER_GAP;
    });
    top += height + CLUSTER_GAP;
  });
  return drawn(bands, across, top - CLUSTER_GAP);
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
// The narrowest desktop: from this width the map is wide rather than round,
// and the bands of the branches are side by side.
const ROW = 900;

// The map of `domains` (domainsOf()) in `width` pixels: { width, height,
// scale, domains: [{ slug, name, x, y, r, label: { x, y }, dictionaries, terms,
// framed }],
// bubbles: [{ key, dict, slug, x, y, r }], clusters: [{ id, name, slugs,
// dictionaries, terms, left, top, width, height, label: { x, y } }] }.
// A bubble's radius is scale × √terms. null when there is nothing to draw.
//
// measure(name, large): the width of a domain's name, or of a branch's
// (large). groupOf: the branch of each domain (a Map, slug → { id,
// name_arabic }); without it there are no bands, `clusters` is empty. Nor is
// there a band around a domain that is alone on the map: the map is that
// domain, as large as it can be. A domain in a band is `framed`.
export const layoutBubbles = (domains, { width, measure, groupOf = null }) => {
  if (domains.length === 0 || width <= 0) return null;
  const clusters = clustersOf(domains, groupOf);
  const gathered = domains.length > 1 && clusters.some((cluster) => cluster.name);
  const column = width < COLUMN;
  // Bands side by side need the width of a desktop: four columns in less are
  // one circle wide each. Under it they are one under the other, as on a phone.
  const stacked = gathered && width < ROW;
  const shape = column ? { strip: width } : { stretch: width >= ROW ? 1.8 : 1.15 };
  const total = domains.reduce((sum, domain) => sum + domain.terms, 0) || 1;
  const largest =
    Math.max(...domains.flatMap((domain) => domain.dictionaries.map((d) => d.nbr_entries ?? 0))) || 1;
  const cap = Math.min(
    MAX_SCALE,
    Math.min(MAX_RADIUS, width * (column ? 0.22 : 0.3)) / Math.sqrt(largest),
  );
  let tallest = column ? Infinity : MAX_HEIGHT;
  const room = (tried) => Math.min(width / tried.width, tallest / tried.height);
  let scale = column
    ? cap
    : Math.min(cap, Math.sqrt((0.4 * width * width) / shape.stretch / (Math.PI * total)));
  let map = null;

  // Without bands. A column is as tall as it needs: its scale is the cap,
  // less only if a domain is wider than the screen. Elsewhere the map fills
  // the room it has, and since the names do not shrink with the circles, the
  // scale that does it is found by trying: a few rounds settle it.
  if (!gathered || stacked) {
    map = arrange(domains, scale, shape, measure);
    for (let round = 0; round < 4; round += 1) {
      const next = Math.min(cap, column ? scale * Math.min(1, room(map)) : scale * room(map));
      if (Math.abs(next - scale) < scale * 0.01) break;
      scale = next;
      map = arrange(domains, scale, shape, measure);
    }
  }

  if (stacked) {
    // One under the other: the circles are as large as without the bands,
    // and the map as tall as that takes.
    tallest = Infinity;
    const draw = () => arrangeRows(bandsOf(clusters, scale, measure), width);
    map = draw();
    for (let round = 0; round < 4 && map.width > width + 0.5; round += 1) {
      scale *= width / map.width;
      map = draw();
    }
  } else if (gathered) {
    // Side by side, under the height of the map. Such bands get wider with
    // the surface of their circles, not with their width: hence the square
    // root.
    const draw = (bands, limit = tallest) => arrangeColumns(bands, limit);
    map = draw(bandsOf(clusters, scale, measure));
    for (let round = 0; round < 8; round += 1) {
      const next = Math.min(cap, scale * Math.sqrt(room(map)));
      if (Math.abs(next - scale) < scale * 0.01) break;
      scale = next;
      map = draw(bandsOf(clusters, scale, measure));
    }
    // Bands that do not fill the width (few domains, at the largest scale)
    // would be columns as tall as the limit: they are lowered until the map
    // is as wide as the frame, or as the shape of the map without bands.
    const bands = bandsOf(clusters, scale, measure);
    const wide = (tried) => tried.width > Math.min(width, shape.stretch * tried.height);
    if (!wide(draw(bands))) {
      let low = 0;
      let high = tallest;
      for (let step = 0; step < 8; step += 1) {
        const middle = (low + high) / 2;
        if (wide(draw(bands, middle))) low = middle;
        else high = middle;
      }
      map = draw(bands, high);
    }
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
      framed: Boolean(group.framed),
      x: group.x * fit,
      y: group.y * fit,
      r: group.r * fit,
      label: { x: (group.x + group.label.x) * fit, y: (group.y + group.label.y) * fit },
    })),
    clusters: map.frames.map((frame) => ({
      id: frame.cluster.id,
      name: frame.cluster.name,
      slugs: frame.cluster.domains.map((domain) => domain.name_tech),
      dictionaries: frame.cluster.dictionaries,
      terms: frame.cluster.terms,
      left: frame.left * fit,
      top: frame.top * fit,
      width: frame.width * fit,
      height: frame.height * fit,
      label: { x: frame.label.x * fit, y: frame.label.y * fit },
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
