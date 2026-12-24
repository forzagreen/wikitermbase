// src/domainTree.js
//
// The tree of domains (/api/v1/domains/tree) joined with the dictionaries
// (/api/v1/dicts), and its layout as a graph: what DomainTree.jsx draws and
// what /dictionaries filters its cards with. No React here.
//
// The tree is a directed acyclic graph: a branch can have two parents. It is
// laid out as a tree along each branch's first parent (`children`); the other
// parents only get a line to it (`links`).

// The branch that gathers what the tree's editors have not placed yet.
export const UNPLACED = '_unplaced';

// The depth of the third column, the one of «العلوم المادية»: the top of
// the tree, which fits on one screen. Folding stops there, and a search keeps
// the tree down to it whatever it finds, so that what it found stays in place.
export const TOP_DEPTH = 2;

// Text as the search compares it: no diacritics, one spelling per letter.
export const foldText = (text) =>
  String(text ?? '')
    .toLowerCase()
    .replace(/[\u064B-\u0652\u0640]/g, '')
    .replace(/[أإآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه');

export const indexTree = (tree, dictionaries) => {
  const byId = new Map(dictionaries.map((dict) => [dict.id, dict]));
  const nodes = new Map();
  const add = (node) => nodes.set(node.id, { ...node, children: [], links: [], depth: 0 });
  tree.nodes.forEach(add);

  // Dictionaries on no branch, under one more root, by domain: the domains
  // that the page does not mention yet show there.
  const unplaced = tree.unplaced_dictionaries.map((id) => byId.get(id)).filter(Boolean);
  if (unplaced.length > 0) {
    const names = new Map();
    unplaced.forEach((dict) =>
      (dict.domains ?? []).forEach((tag) => names.set(tag.name_tech, tag.name_arabic)),
    );
    add({
      id: UNPLACED,
      name_arabic: 'غير مصنّف',
      parents: [],
      domains: [],
      dictionaries: unplaced.filter((dict) => !dict.domains?.length).map((dict) => dict.id),
      unplaced: true,
    });
    names.forEach((name, slug) =>
      add({
        id: `${UNPLACED}:${slug}`,
        name_arabic: name,
        parents: [UNPLACED],
        domains: [slug],
        dictionaries: unplaced
          .filter((dict) => dict.domains.some((tag) => tag.name_tech === slug))
          .map((dict) => dict.id),
        unplaced: true,
      }),
    );
  }

  nodes.forEach((node) => {
    node.parents = node.parents.filter((id) => nodes.has(id));
    node.parents.forEach((id, i) => (i === 0 ? nodes.get(id).children : nodes.get(id).links).push(node.id));
    // The largest dictionary first. The two endpoints are fetched apart, so
    // the tree may know a dictionary that the list does not have yet.
    node.dictionaries = node.dictionaries
      .filter((id) => byId.has(id))
      .sort((a, b) => (byId.get(b).nbr_entries ?? 0) - (byId.get(a).nbr_entries ?? 0));
  });
  const roots = [...nodes.values()].filter((node) => node.parents.length === 0).map((node) => node.id);
  const setDepth = (id, depth) => {
    nodes.get(id).depth = depth;
    nodes.get(id).children.forEach((child) => setDepth(child, depth + 1));
  };
  roots.forEach((id) => setDepth(id, 0));

  // The dictionaries on a branch and on everything under it, through every
  // parent: the same count as the API's `number_dictionaries`.
  const below = new Map();
  const dictionariesBelow = (id) => {
    if (!below.has(id)) {
      const node = nodes.get(id);
      const all = new Set(node.dictionaries);
      [...node.children, ...node.links].forEach((child) =>
        dictionariesBelow(child).forEach((dict) => all.add(dict)),
      );
      below.set(id, all);
    }
    return below.get(id);
  };

  // What the search reads of a dictionary: its names and identifiers, its
  // domains, and the branches it sits on.
  const branches = new Map();
  nodes.forEach((node) =>
    node.dictionaries.forEach((id) => branches.set(id, [...(branches.get(id) ?? []), node.name_arabic])),
  );
  const haystack = new Map(
    dictionaries.map((dict) => [
      dict.id,
      foldText(
        [
          dict.name_arabic,
          dict.name_english,
          dict.name_french,
          dict.name_tech,
          dict.wikidata_id,
          ...(dict.domains ?? []).map((tag) => tag.name_arabic),
          ...(branches.get(dict.id) ?? []),
        ].join(' '),
      ),
    ]),
  );

  return { nodes, roots, byId, dictionariesBelow, haystack };
};

// The ids of the dictionaries that have every word of `query`; null when
// there is nothing to search for.
export const matchDictionaries = (index, query) => {
  const words = foldText(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return null;
  const found = new Set();
  index.haystack.forEach((text, id) => {
    if (words.every((word) => text.includes(word))) found.add(id);
  });
  return found;
};

// The branch of the third column that each domain is under (or is): slug →
// { id, name_arabic }. What the map of dictionaries gathers the domains by
// (bubbleMap.js). A domain higher in the tree, or on no branch, has none; a
// domain on two branches goes by the first in the tree's order.
export const topBranches = (index) => {
  const found = new Map();
  index.nodes.forEach((node) => {
    if (node.unplaced || node.depth < TOP_DEPTH) return;
    let top = node;
    while (top.depth > TOP_DEPTH) top = index.nodes.get(top.parents[0]);
    node.domains.forEach((slug) => {
      if (!found.has(slug)) found.set(slug, { id: top.id, name_arabic: top.name_arabic });
    });
  });
  return found;
};

// A branch, the branches above it and the branches under it, through every
// parent: what stays bright when the branch is selected.
export const relatives = (index, id) => {
  const found = new Set();
  const walk = (start, next) => {
    const stack = [start];
    while (stack.length > 0) {
      const current = stack.pop();
      next(index.nodes.get(current)).forEach((other) => {
        if (!found.has(other)) {
          found.add(other);
          stack.push(other);
        }
      });
    }
  };
  if (!index.nodes.has(id)) return found;
  found.add(id);
  walk(id, (node) => node.parents);
  walk(id, (node) => [...node.children, ...node.links]);
  return found;
};

// --- Layout ------------------------------------------------------------------
//
// Right to left: the roots on the right, one column per depth, one row per
// leaf of what is shown; a branch sits halfway between its first and its last
// child. Positions are in pixels: `right` from the graph's right edge, `y` of
// the vertical centre.

const ROW = 32;
const GAP = 34; // between two columns, where the lines run
const PAD = 16;
const LEAF_WIDTH = 250;
const MIN_WIDTH = 84;
const MAX_WIDTH = 176;

// A branch's pill: its name at 13px plus the count and the padding.
const pillWidth = (name) => Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(name.length * 7.2) + 50));

// options.visible(id): whether the branch shows at all.
// options.expanded(id): whether its child branches show.
// options.leaves(id): the dictionaries to hang on the branch, as
//   [{ kind: 'dictionary', dict } | { kind: 'more', count }].
export const layoutTree = (index, { visible, expanded, leaves }) => {
  const items = [];
  let rows = 0;
  const place = (id, depth) => {
    const node = index.nodes.get(id);
    const below = [];
    leaves(id).forEach((leaf) => {
      const item = { ...leaf, key: `${id}/${leaf.kind}/${leaf.dict?.id ?? ''}`, depth: depth + 1, row: rows++, parent: id };
      items.push(item);
      below.push(item.row);
    });
    const children = node.children.filter(visible);
    if (expanded(id)) children.forEach((child) => below.push(place(child, depth + 1)));
    const row = below.length > 0 ? (below[0] + below[below.length - 1]) / 2 : rows++;
    items.push({
      kind: 'branch',
      key: id,
      id,
      node,
      depth,
      row,
      parent: node.parents[0] ?? null,
      hidden: expanded(id) ? 0 : children.length,
    });
    return row;
  };
  index.roots.filter(visible).forEach((id) => place(id, 0));

  // A column is as wide as its widest branch.
  const widths = [];
  items.forEach((item) => {
    if (item.kind !== 'branch') return;
    item.width = pillWidth(item.node.name_arabic);
    widths[item.depth] = Math.max(widths[item.depth] ?? 0, item.width);
  });
  const rights = [PAD];
  for (let depth = 1; depth <= widths.length; depth += 1) {
    rights[depth] = rights[depth - 1] + (widths[depth - 1] ?? MIN_WIDTH) + GAP;
  }
  let width = 0;
  const byKey = new Map();
  items.forEach((item) => {
    if (item.kind !== 'branch') item.width = LEAF_WIDTH;
    item.right = rights[item.depth];
    item.y = PAD + item.row * ROW + ROW / 2;
    width = Math.max(width, item.right + item.width + PAD);
    if (item.kind === 'branch') byKey.set(item.id, item);
  });

  // A line leaves its parent's left edge and reaches the child's right edge.
  const line = (from, to, kind) => ({ key: `${from.key}>${to.key}`, kind, x1: from.right + from.width, y1: from.y, x2: to.right, y2: to.y });
  const edges = [];
  items.forEach((item) => {
    const parent = byKey.get(item.parent);
    if (parent) edges.push(line(parent, item, item.kind === 'branch' ? 'child' : 'leaf'));
    if (item.kind === 'branch') {
      item.node.parents.slice(1).forEach((other) => {
        if (byKey.has(other)) edges.push(line(byKey.get(other), item, 'child'));
      });
    }
  });

  return { items, edges, width, height: rows * ROW + 2 * PAD };
};
