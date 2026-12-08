// src/dictTypes.js
//
// The types of dictionary (arabterm's `dict_type`), in the order the API ranks
// them within a result group. `label` names one dictionary (its card on
// /dictionaries), `plural` a filter pill («حسب نوع المعجم»), `dot` an entry in
// the dots of a result group's header (EntryDots).
export const DICT_TYPES = {
  terminology: {
    label: 'معجم مصطلحات',
    plural: 'معاجم مصطلحات',
    badge: 'bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200',
    dot: 'bg-blue-500 dark:bg-blue-400',
  },
  language: {
    label: 'معجم لغوي',
    plural: 'معاجم لغوية',
    badge: 'bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200',
    dot: 'bg-green-500 dark:bg-green-400',
  },
  thesaurus: {
    label: 'مسرد وب',
    plural: 'مسارد وب',
    badge: 'bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-200',
    dot: 'bg-purple-500 dark:bg-purple-400',
  },
};

// `facets` ([{ name_tech, count }]) in the fixed order, with the plural label.
export const dictTypeFacets = (facets) =>
  Object.keys(DICT_TYPES).flatMap((slug) => {
    const facet = facets.find((f) => f.name_tech === slug);
    return facet ? [{ ...facet, name_arabic: DICT_TYPES[slug].plural }] : [];
  });
