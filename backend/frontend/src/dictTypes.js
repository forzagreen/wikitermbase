// src/dictTypes.js
//
// The types of dictionary (arabterm's `dict_type`), in the order the API ranks
// them within a result group. `label` names one dictionary (its card on
// /dictionaries), `plural` a filter pill («حسب نوع المعجم»), `dot` an entry in
// the dots of a result group's header (EntryDots), `bubble` a circle of the
// map of dictionaries (BubbleMap). The three colours of `bubble` were chosen
// to stay apart for colour-blind readers, where any two circles can be
// neighbours: blue and purple of the same lightness are one colour to them,
// hence the dark purple on white and the sky blue on the dark surface.
export const DICT_TYPES = {
  terminology: {
    label: 'معجم مصطلحات',
    plural: 'معاجم مصطلحات',
    badge: 'bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200',
    dot: 'bg-blue-500 dark:bg-blue-400',
    bubble: 'border-blue-500 bg-blue-500/25 dark:border-sky-500 dark:bg-sky-500/25',
  },
  language: {
    label: 'معجم لغوي',
    plural: 'معاجم لغوية',
    badge: 'bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200',
    dot: 'bg-green-500 dark:bg-green-400',
    bubble: 'border-green-600 bg-green-600/25 dark:border-green-600 dark:bg-green-600/30',
  },
  thesaurus: {
    label: 'مسرد وب',
    plural: 'مسارد وب',
    badge: 'bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-200',
    dot: 'bg-purple-500 dark:bg-purple-400',
    bubble: 'border-purple-800 bg-purple-800/25 dark:border-purple-500 dark:bg-purple-500/30',
  },
};

// `facets` ([{ name_tech, count }]) in the fixed order, with the plural label.
export const dictTypeFacets = (facets) =>
  Object.keys(DICT_TYPES).flatMap((slug) => {
    const facet = facets.find((f) => f.name_tech === slug);
    return facet ? [{ ...facet, name_arabic: DICT_TYPES[slug].plural }] : [];
  });
