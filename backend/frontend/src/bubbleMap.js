// src/bubbleMap.js
//
// The layout of the view «دوائر» of /dictionaries (BubbleMap.jsx): the tree of
// domains drawn as rectangles in rectangles, with every dictionary a circle
// whose area is its number of terms, inside the rectangle of its branch.
// «الطب» is in «العلوم الصحية», which is in «الفيزياء»... as in the tree view,
// but with the sizes in sight. A dictionary of two branches is in both. No
// React and no DOM here: the caller measures the names (`measure`).
//
// Rectangles and not circles around the circles, on purpose: circles packed in
// circles leave half of each level empty, and the tree has seven levels.
// Rectangles tile: what a level costs is its name and a margin.
//
// - A branch without dictionaries (on it or under it) is not drawn, and a
//   branch that only leads to one other («الحيوان» to «الطب البيطري») shares
//   that branch's rectangle: its name is written before it.
// - A branch of two parents that are themselves siblings («علوم الأرض», under
//   «الفيزياء» and under «الكيمياء») is drawn once, where the rectangles of its
//   two parents overlap: the first parent's starts above what they share, with
//   its name and what is its own at the top, the second's ends under it, with
//   its name at the bottom. Any other branch of several parents is drawn in
//   its first parent only.
//
// How the rectangles are arranged: what is in a branch (its own dictionaries,
// then its child branches, the largest first) is cut in two groups, side by
// side or one above the other, and each group again, whichever way makes the
// branch shortest in the width it has. Side by side, the widths are those
// that give the two groups the same height (found by trying). The circles of
// a branch are packed greedily, largest first, each one as high as it can go.
// It is the same at every load, and needs no library.

// The surface left between two dictionaries, around what is in a branch, and
// between two branches.
const GAP = 2;
// The second parent's rectangle is shifted sideways from the first's, so that
// their borders do not run on each other.
const OFFSET = 6;
// The smallest dictionaries (a hundred terms) would be a pixel wide.
const MIN_RADIUS = 4;
// The largest dictionary, and the pixels of a one-term dictionary's radius,
// however few dictionaries are on the map: a domain alone on it is enlarged,
// not blown up to the width of the page.
const MAX_RADIUS = 130;
const MAX_SCALE = 1.4;
const LABEL_HEIGHT = 18;
const LARGE_LABEL_HEIGHT = 22;
// Around a name (the button's padding), between two names of a chain, and the
// cross of a selected one.
const NAME_PADDING = 8;
const SEPARATOR = 14;
const CROSS = 14;
// The widest phone: under this width the map is as tall as it needs.
const COLUMN = 600;
const EPSILON = 1e-6;

// --- What to draw --------------------------------------------------------------

const sumOf = (...parts) => {
  const sum = { dicts: new Map(), slugs: new Set() };
  parts.forEach((part) => {
    part.dicts.forEach((terms, id) => sum.dicts.set(id, terms));
    part.slugs.forEach((slug) => sum.slugs.add(slug));
  });
  return sum;
};
const termsOf = (part) => [...part.dicts.values()].reduce((sum, terms) => sum + terms, 0);
const bySize = (blocks) => blocks.sort((a, b) => termsOf(b) - termsOf(a));

// The tree (indexTree() of domainTree.js) as the blocks of the map, for the
// dictionaries the filters keep. `selected` (slugs) keeps the dictionaries of
// those domains alone, on the branches of those domains: a dictionary of two
// domains is then in the selected one only.
//
// A block is { kind: 'node', id, segments, own, kids } or, for two parents
// that share branches, { kind: 'pair', id, first, second, shared } (first and
// second: { id, segments, own, kids }). `segments` are the names written on
// it: [{ id, name, slugs, dictionaries, terms, on, joint }], several when a
// chain of branches shares the rectangle (`joint`: «و» before it, the two
// parents of what follows).
export const blocksOf = (index, dictionaries, selected = []) => {
  const { nodes, byId } = index;
  const kept = new Set(dictionaries.map((dict) => dict.id));
  const tagged = (dict, slug) => (dict.domains ?? []).some((tag) => tag.name_tech === slug);
  const ownOf = (node) =>
    node.dictionaries
      .map((id) => byId.get(id))
      .filter(
        (dict) =>
          dict &&
          kept.has(dict.id) &&
          (selected.length === 0 ||
            node.domains.some((slug) => selected.includes(slug) && tagged(dict, slug))),
      );
  const ownSum = (node, own) => ({
    dicts: new Map(own.map((dict) => [dict.id, dict.nbr_entries ?? 0])),
    slugs: new Set(
      node.domains.filter(
        (slug) =>
          (selected.length === 0 || selected.includes(slug)) &&
          own.some((dict) => tagged(dict, slug)),
      ),
    ),
  });
  const segment = (node, sum) => {
    const slugs = [...sum.slugs];
    return {
      id: node.id,
      name: node.name_arabic,
      slugs,
      dictionaries: sum.dicts.size,
      terms: termsOf(sum),
      on: slugs.length > 0 && slugs.every((slug) => selected.includes(slug)),
    };
  };

  const assemble = (node, own, kids) => {
    if (own.length === 0 && kids.length === 0) return null;
    const sum = sumOf(ownSum(node, own), ...kids);
    const name = segment(node, sum);
    if (own.length === 0 && kids.length === 1 && kids[0].kind === 'node') {
      return { ...kids[0], segments: [name, ...kids[0].segments] };
    }
    return { kind: 'node', id: node.id, segments: [name], own, kids, ...sum };
  };

  // Two sibling branches and the branches they are both the parents of.
  const pair = (a, b, shared) => {
    const common = bySize(shared.map((id) => build(id)).filter(Boolean));
    const side = (node) => {
      const own = ownOf(node);
      const kids = kidsOf(node, shared);
      return { node, own, kids, sum: sumOf(ownSum(node, own), ...kids) };
    };
    const [first, second] = [side(a), side(b)];
    if (common.length === 0) {
      return [first, second].map((s) => assemble(s.node, s.own, s.kids)).filter(Boolean);
    }
    const all = sumOf(...common);
    const names = [segment(a, sumOf(first.sum, all)), segment(b, sumOf(second.sum, all))];
    const bare = (s) => s.own.length === 0 && s.kids.length === 0;
    // Nothing of their own on the map: one rectangle for the two.
    if (bare(first) && bare(second)) {
      const segments = [names[0], { ...names[1], joint: true }];
      if (common.length === 1 && common[0].kind === 'node') {
        return [{ ...common[0], segments: [...segments, ...common[0].segments] }];
      }
      return [{ kind: 'node', id: `${a.id}+${b.id}`, segments, own: [], kids: common, ...all }];
    }
    const part = (s, name) => ({ id: s.node.id, segments: [name], own: s.own, kids: s.kids });
    return [
      {
        kind: 'pair',
        id: `${a.id}+${b.id}`,
        first: part(first, names[0]),
        second: part(second, names[1]),
        shared: common,
        ...sumOf(first.sum, second.sum, all),
      },
    ];
  };

  // The blocks of a branch's children (those it is the first parent of),
  // without `skip`.
  const kidsOf = (node, skip = []) => {
    const ids = node.children.filter((id) => !skip.includes(id));
    // Who shares children with whom, among these siblings.
    const mates = new Map();
    const shared = new Map();
    ids.forEach((a) =>
      nodes.get(a).children.forEach((x) => {
        const parents = nodes.get(x).parents;
        const b = parents[1];
        if (parents.length !== 2 || !ids.includes(b)) return;
        [
          [a, b],
          [b, a],
        ].forEach(([one, other]) => mates.set(one, (mates.get(one) ?? new Set()).add(other)));
        const key = [a, b].sort().join('|');
        shared.set(key, [...(shared.get(key) ?? []), x]);
      }),
    );
    const mateOf = (id) => {
      const found = mates.get(id);
      if (!found || found.size !== 1) return null;
      const [other] = found;
      return mates.get(other).size === 1 ? other : null;
    };
    const done = new Set();
    const blocks = [];
    ids.forEach((id) => {
      if (done.has(id)) return;
      const other = mateOf(id);
      if (other) {
        done.add(other);
        blocks.push(...pair(nodes.get(id), nodes.get(other), shared.get([id, other].sort().join('|'))));
      } else {
        const block = build(id);
        if (block) blocks.push(block);
      }
    });
    return bySize(blocks);
  };

  function build(id) {
    const node = nodes.get(id);
    return assemble(node, ownOf(node), kidsOf(node));
  }

  return bySize(index.roots.map((id) => build(id)).filter(Boolean));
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

// The blocks of a map without the tree (it failed to load): a rectangle per
// domain, none in another.
export const flatBlocksOf = (dictionaries, selected = []) =>
  domainsOf(dictionaries, selected).map((domain) => ({
    kind: 'node',
    id: domain.name_tech,
    segments: [
      {
        id: domain.name_tech,
        name: domain.name_arabic,
        slugs: [domain.name_tech],
        dictionaries: domain.dictionaries.length,
        terms: domain.terms,
        on: selected.includes(domain.name_tech),
      },
    ],
    own: domain.dictionaries,
    kids: [],
  }));

// --- Circles in a box ----------------------------------------------------------

// Packs `circles` ([{ r }], largest first) in a box `width` wide and as tall
// as it takes, around the name at its top corner (`label`: { width, height },
// at x = 0, y = 0). Each circle goes where its foot is highest, among the
// spots that touch two of: a wall, a side of the name, a circle already
// there. Returns { height, spots: [{ x, y, r }] }.
const packBox = (circles, width, label) => {
  const placed = [];
  circles.forEach(({ r }) => {
    const xs = [r, width - r];
    const ys = [r];
    if (label.width > 0) {
      xs.push(label.width + GAP + r);
      ys.push(label.height + GAP + r);
    }
    let spot = null;
    let best = Infinity;
    const consider = (x, y) => {
      if (x - r < -EPSILON || x + r > width + EPSILON || y - r < -EPSILON) return;
      const price = y + r + x * 1e-3;
      if (price >= best) return;
      if (label.width > 0) {
        const dx = Math.max(0, x - label.width);
        const dy = Math.max(0, y - label.height);
        if (dx * dx + dy * dy < (r + GAP - EPSILON) ** 2) return;
      }
      for (let i = 0; i < placed.length; i += 1) {
        const p = placed[i];
        const apart = p.r + r + GAP - EPSILON;
        if ((p.x - x) ** 2 + (p.y - y) ** 2 < apart * apart) return;
      }
      best = price;
      spot = { x, y };
    };
    xs.forEach((x) => ys.forEach((y) => consider(x, y)));
    placed.forEach((a, i) => {
      const ra = a.r + r + GAP;
      xs.forEach((x) => {
        if (Math.abs(x - a.x) > ra) return;
        const dy = Math.sqrt(ra * ra - (x - a.x) ** 2);
        consider(x, a.y + dy);
        consider(x, a.y - dy);
      });
      ys.forEach((y) => {
        if (Math.abs(y - a.y) > ra) return;
        const dx = Math.sqrt(ra * ra - (y - a.y) ** 2);
        consider(a.x + dx, y);
        consider(a.x - dx, y);
      });
      for (let j = i + 1; j < placed.length; j += 1) {
        const b = placed[j];
        const rb = b.r + r + GAP;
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
    // A circle wider than the box: under everything.
    if (!spot) {
      spot = { x: r, y: Math.max(label.height, ...placed.map((p) => p.y + p.r)) + GAP + r };
    }
    placed.push({ ...spot, r });
  });
  return { height: Math.max(label.height, ...placed.map((p) => p.y + p.r)), spots: placed };
};

// --- Rectangles in a rectangle -------------------------------------------------
//
// Everything below is laid out from the left; layoutBubbles() mirrors the
// result, for a page that starts on the right.
//
// An item of the layout is { minWidth, maxWidth, area, measure(width) →
// height, place(out, x, y, width, height, flip) }: the narrowest it can be,
// the width beyond which it gains nothing, a guess of its surface, its height
// at a width, and where its frames, names and circles go once it has a place.
// `flip` turns a group upside down and back to front: what is first goes last
// and lowest (the second parent of a pair has its name at its foot).

// The items of one rectangle, cut in two again and again.
const tiling = (items, gap) => {
  const count = items.length;
  const memo = new Map();
  // Sums of the items before each one.
  const sums = (of) => items.reduce((before, item) => [...before, before[before.length - 1] + of(item)], [0]);
  const areas = sums((item) => item.area);
  const rows = sums((item) => item.maxWidth + gap);
  const area = (from, to) => areas[to] - areas[from];
  const widest = (from, to) => rows[to] - rows[from] - gap;
  const narrowest = (from, to) => {
    let width = 0;
    for (let i = from; i < to; i += 1) width = Math.max(width, items[i].minWidth);
    return width;
  };
  // Where to cut items[from..to): the cut that halves the surface, the one
  // after it, and the first item alone (a branch's own dictionaries).
  const cuts = (from, to) => {
    let half = from + 1;
    while (half + 1 < to && area(from, half) + area(from, half + 1) < area(from, to)) half += 1;
    return [...new Set([from + 1, half, Math.min(half + 1, to - 1)])];
  };

  // { height, width } of items[from..to) in `room` pixels, and how they are
  // cut: { k, across, widths }.
  const solve = (from, to, room) => {
    // Widths by steps of four pixels: a quarter of the layouts to try.
    const width = Math.floor(Math.min(room, widest(from, to)) / 4) * 4;
    if (to - from === 1) return { width, height: items[from].measure(width) };
    const key = (from * (count + 1) + to) * 8192 + width;
    if (memo.has(key)) return memo.get(key);
    let best = null;
    const consider = (found) => {
      if (!best || found.height < best.height - 0.5) best = found;
    };
    cuts(from, to).forEach((k) => {
      // Side by side: the widths that give both sides the same height.
      let low = Math.max(narrowest(from, k), width - gap - widest(k, to));
      let high = Math.min(widest(from, k), width - gap - narrowest(k, to));
      if (low <= high + EPSILON) {
        const first = area(from, k);
        let share = Math.min(high, Math.max(low, ((width - gap) * first) / (first + area(k, to))));
        for (let step = 0; step < 5; step += 1) {
          const widths = [Math.round(share), width - gap - Math.round(share)];
          const sides = [solve(from, k, widths[0]), solve(k, to, widths[1])];
          consider({
            k,
            across: true,
            widths,
            width,
            height: Math.max(sides[0].height, sides[1].height),
          });
          if (sides[0].height > sides[1].height) low = share;
          else high = share;
          if (high - low < 4) break;
          share = (low + high) / 2;
        }
      }
      // One above the other.
      const sides = [solve(from, k, width), solve(k, to, width)];
      consider({ k, across: false, width, height: sides[0].height + gap + sides[1].height });
    });
    memo.set(key, best);
    return best;
  };

  // Everything fills the room it is given: a rectangle narrower than the one
  // above it is widened to it, so that their sides are in line. Side by side,
  // what is left is left empty at the end.
  const place = (out, from, to, x, y, room, height, flip) => {
    if (to - from === 1) {
      items[from].place(out, x, y, room, height, flip);
      return;
    }
    const found = solve(from, to, room);
    const { k } = found;
    if (found.across) {
      const [first, second] = found.widths;
      place(out, from, k, flip ? x + room - first : x, y, first, height, flip);
      place(out, k, to, flip ? x + room - first - gap - second : x + first + gap, y, second, height, flip);
      return;
    }
    // What is left of the height goes to both, by their own height.
    const sides = [solve(from, k, found.width), solve(k, to, found.width)];
    const spare = height - found.height;
    const upper = sides[0].height + (spare * sides[0].height) / (sides[0].height + sides[1].height);
    const lower = height - gap - upper;
    place(out, from, k, x, flip ? y + lower + gap : y, room, upper, flip);
    place(out, k, to, x, flip ? y : y + upper + gap, room, lower, flip);
  };

  return {
    minWidth: narrowest(0, count),
    maxWidth: widest(0, count),
    area: area(0, count),
    measure: (room) => solve(0, count, room).height,
    place: (out, x, y, room, height, flip = false) => place(out, 0, count, x, y, room, height, flip),
  };
};

// One layout of `blocks`, at a scale: the root item, to measure at a width
// and to place.
const itemsOf = (blocks, { scale, measure, padding, gap }) => {
  const radius = (dict) => Math.max(MIN_RADIUS, scale * Math.sqrt(dict.nbr_entries ?? 0));
  const labelOf = (segments, large) => ({
    segments,
    large,
    height: large ? LARGE_LABEL_HEIGHT : LABEL_HEIGHT,
    width: segments.reduce(
      (sum, name, i) =>
        sum + measure(name.name, large) + NAME_PADDING + (name.on ? CROSS : 0) + (i > 0 ? SEPARATOR : 0),
      0,
    ),
  });
  const cached = (compute) => {
    const memo = new Map();
    return (width) => {
      if (!memo.has(width)) memo.set(width, compute(width));
      return memo.get(width);
    };
  };

  // A name with circles around it: a branch without child branches (`frame`),
  // or the own dictionaries of one that has some (no frame, no margin).
  const box = ({ id, label, dicts, frame = null }) => {
    const margin = frame ? padding : 0;
    const circles = dicts.map((dict) => ({ dict, r: radius(dict) })).sort((a, b) => b.r - a.r);
    const inRow = circles.reduce((sum, circle) => sum + 2 * circle.r + GAP, 0);
    const packed = cached((width) => packBox(circles, width - 2 * margin, label));
    return {
      minWidth: 2 * margin + Math.max(label.width, circles.length > 0 ? 2 * circles[0].r : 0),
      maxWidth: Math.ceil(2 * margin + label.width + inRow) + 2,
      area:
        (label.width + 2 * margin) * (label.height + 2 * margin) +
        circles.reduce((sum, circle) => sum + (2 * circle.r + GAP) ** 2, 0),
      measure: (width) => packed(width).height + 2 * margin,
      place: (out, x, y, width, height, flip) => {
        const { spots } = packed(width);
        if (frame) out.frames.push({ ...frame, x, y, width, height });
        const [left, top] = [x + margin, y + margin];
        const [right, bottom] = [x + width - margin, y + height - margin];
        out.labels.push({
          ...label,
          key: id,
          x: flip ? right - label.width : left,
          y: flip ? bottom - label.height : top,
          flip,
        });
        spots.forEach((spot, i) =>
          out.bubbles.push({
            key: `${id}:${circles[i].dict.id}`,
            dict: circles[i].dict,
            x: flip ? right - spot.x : left + spot.x,
            y: flip ? bottom - spot.y : top + spot.y,
            r: spot.r,
          }),
        );
      },
    };
  };

  // What is in a branch that has child branches: its name with its own
  // dictionaries, then its children.
  const inside = (part, level, large) => [
    box({ id: part.id, label: labelOf(part.segments, large), dicts: part.own }),
    ...part.kids.map((kid) => itemOf(kid, level + 1)),
  ];

  const nodeItem = (block, level) => {
    const ids = block.segments.map((name) => name.id);
    const frame = { key: block.id, ids, kind: 'plain', level };
    if (block.kids.length === 0) {
      return box({ id: block.id, label: labelOf(block.segments, false), dicts: block.own, frame });
    }
    // Without dictionaries of its own, its name is a line above its children.
    const label = labelOf(block.segments, level < 4);
    const titled = block.own.length === 0;
    const head = titled ? label.height + GAP : 0;
    const body = tiling(
      titled ? block.kids.map((kid) => itemOf(kid, level + 1)) : inside(block, level, level < 4),
      gap,
    );
    return {
      minWidth: 2 * padding + Math.max(body.minWidth, titled ? label.width : 0),
      maxWidth: 2 * padding + Math.max(body.maxWidth, titled ? label.width : 0),
      area: body.area * 1.1 + (titled ? label.width * head : 0),
      measure: (width) => 2 * padding + head + body.measure(width - 2 * padding),
      place: (out, x, y, width, height) => {
        out.frames.push({ ...frame, x, y, width, height });
        if (titled) out.labels.push({ ...label, key: block.id, x: x + padding, y: y + padding, flip: false });
        body.place(out, x + padding, y + padding + head, width - 2 * padding, height - 2 * padding - head);
      },
    };
  };

  // Two parents and what they share: three bands one above the other. The
  // first parent's rectangle goes around the first two, the second's around
  // the last two, shifted sideways.
  const pairItem = (block, level) => {
    const bands = [
      tiling(inside(block.first, level, true), gap),
      tiling(
        block.shared.map((kid) => itemOf(kid, level + 1)),
        gap,
      ),
      tiling(inside(block.second, level, true), gap),
    ];
    const sides = 2 * padding + OFFSET;
    const extra = [sides, sides + OFFSET, sides];
    const heights = (width) => bands.map((band, i) => band.measure(width - extra[i]));
    return {
      minWidth: Math.max(...bands.map((band, i) => band.minWidth + extra[i])),
      maxWidth: Math.max(...bands.map((band, i) => band.maxWidth + extra[i])),
      area: bands.reduce((sum, band) => sum + band.area, 0) * 1.1,
      measure: (width) =>
        heights(width).reduce((sum, height) => sum + height, 0) + 4 * padding + 2 * gap,
      place: (out, x, y, width, height) => {
        const [upper, , lower] = heights(width);
        const middle = height - upper - lower - 4 * padding - 2 * gap;
        const top = y + padding + upper + gap;
        out.frames.push(
          {
            key: block.first.id,
            ids: [block.first.id],
            kind: 'first',
            level,
            x,
            y,
            width: width - OFFSET,
            height: top - y + 2 * padding + middle,
          },
          {
            key: block.second.id,
            ids: [block.second.id],
            kind: 'second',
            level,
            x: x + OFFSET,
            y: top,
            width: width - OFFSET,
            height: y + height - top,
          },
        );
        bands[0].place(out, x + padding, y + padding, width - extra[0], upper);
        bands[1].place(out, x + padding + OFFSET, top + padding, width - extra[1], middle);
        bands[2].place(
          out,
          x + padding + OFFSET,
          top + 2 * padding + middle + gap,
          width - extra[2],
          lower,
          true,
        );
      },
    };
  };

  function itemOf(block, level) {
    return block.kind === 'pair' ? pairItem(block, level) : nodeItem(block, level);
  }

  return tiling(
    blocks.map((block) => itemOf(block, 0)),
    gap,
  );
};

// The map of `blocks` (blocksOf()) in `width` pixels: { width, height, scale,
// frames: [{ key, ids, kind, level, x, y, width, height }], labels: [{ key,
// segments, large, flip, x, y, height }], bubbles: [{ key, dict, x, y, r }] }.
// A bubble's radius is scale × √terms. null when there is nothing to draw.
//
// - A frame is the rectangle of a branch (`ids`: of several when a chain
//   shares it); `kind` is 'first' or 'second' for the two parents of shared
//   branches, 'plain' otherwise; `level` counts the rectangles around it.
// - A label is the names written on a frame, from `x` leftwards, or
//   rightwards when it is `flip` (the second parent's, at its foot).
//
// measure(name, large): the width of a name, as the map writes it.
// tallest: the height to stay under where the page is wider than a phone, if
// the dictionaries can stay large enough for that.
export const layoutBubbles = (blocks, { width, measure, tallest = 720 }) => {
  if (blocks.length === 0 || width <= 0) return null;
  const column = width < COLUMN;
  const sizes = [];
  const collect = (block) => {
    if (block.kind === 'pair') {
      [block.first, block.second].forEach((part) => {
        part.own.forEach((dict) => sizes.push(dict.nbr_entries ?? 0));
        part.kids.forEach(collect);
      });
      block.shared.forEach(collect);
    } else {
      block.own.forEach((dict) => sizes.push(dict.nbr_entries ?? 0));
      block.kids.forEach(collect);
    }
  };
  blocks.forEach(collect);
  const cap = Math.min(
    MAX_SCALE,
    Math.min(MAX_RADIUS, width * (column ? 0.22 : 0.3)) / Math.sqrt(Math.max(1, ...sizes)),
  );
  const at = (scale) =>
    itemsOf(blocks, { scale, measure, padding: column ? 4 : 6, gap: column ? 4 : 6 });

  let scale = cap;
  let root = at(scale);
  let room = width;
  if (!column && root.measure(width) > tallest) {
    // Smaller circles until the map is under `tallest`, but not under half
    // their largest size: a taller map is better than dots.
    let low = cap / 2;
    let high = cap;
    for (let step = 0; step < 4; step += 1) {
      const middle = (low + high) / 2;
      if (at(middle).measure(width) > tallest) high = middle;
      else low = middle;
    }
    scale = low;
    root = at(scale);
  } else if (!column) {
    // A map of few dictionaries: no wider than its shape asks for, the
    // shape of the full map.
    let low = Math.min(width, root.minWidth);
    let high = width;
    for (let step = 0; step < 8 && high - low > 4; step += 1) {
      const middle = (low + high) / 2;
      if (root.measure(middle) > (middle * tallest) / width) low = middle;
      else high = middle;
    }
    room = high;
  }

  const out = { frames: [], labels: [], bubbles: [] };
  const height = root.measure(room);
  root.place(out, 0, 0, room, height);
  // A name wider than the screen: the whole map is squeezed.
  const span = Math.max(room, ...out.frames.map((frame) => frame.x + frame.width));
  const fit = Math.min(1, width / span);
  const mirror = (x) => (span - x) * fit;
  return {
    width: span * fit,
    height: height * fit,
    scale: scale * fit,
    frames: out.frames.map((frame) => ({
      ...frame,
      x: mirror(frame.x + frame.width),
      y: frame.y * fit,
      width: frame.width * fit,
      height: frame.height * fit,
    })),
    labels: out.labels.map((label) => ({
      key: label.key,
      segments: label.segments,
      large: label.large,
      flip: label.flip,
      x: mirror(label.flip ? label.x + label.width : label.x),
      y: label.y * fit,
      height: label.height,
    })),
    bubbles: out.bubbles.map((bubble) => ({
      ...bubble,
      x: mirror(bubble.x),
      y: bubble.y * fit,
      r: bubble.r * fit,
    })),
  };
};

// A dictionary's name as short as a circle needs it: without the publisher
// and year in brackets, and without the words nearly all of them start with.
export const shortName = (name) =>
  String(name ?? '')
    .replace(/\s*\([^)]*\)\s*$/, '')
    .replace(/^(?:المعجم الموحد ل{1,2}|(?:معجم|قاموس|قائمة|قاعدة|مسرد) (?:ال)?)مصطلحات /, '')
    .replace(/^مسرد /, '');
