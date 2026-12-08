// src/components/EntryDots.jsx
//
// How many entries a result group holds, and of which type of dictionary, at
// a glance: one dot per entry, colored by type (DICT_TYPES), in the order the
// entries are listed. The sentence next to it («ورد في …») says the same in
// words, so the dots are hidden from screen readers.
//
// Groups go up to 40 entries and more ("network"), past what anyone counts by
// eye: above MAX_DOTS the dots are shared out between the types in proportion
// (each type present keeps at least one) and «+N» tells the rest.
import { DICT_TYPES } from '../dictTypes';

const MAX_DOTS = 10;
const OTHER = 'bg-gray-400 dark:bg-gray-500';
const TYPES = [...Object.keys(DICT_TYPES), 'other'];

// Number of dots per type, at most `max` in all (largest remainder).
const shareDots = (counts, max = MAX_DOTS) => {
  const total = counts.reduce((a, b) => a + b, 0);
  if (total <= max) return counts;
  const quotas = counts.map((count) => (count * max) / total);
  const dots = quotas.map((quota, i) => (counts[i] ? Math.max(1, Math.floor(quota)) : 0));
  let left = max - dots.reduce((a, b) => a + b, 0);
  const byRemainder = counts
    .map((_, i) => i)
    .filter((i) => counts[i] > dots[i])
    .sort((a, b) => quotas[b] - dots[b] - (quotas[a] - dots[a]));
  for (const i of byRemainder) {
    if (left <= 0) break;
    dots[i] += 1;
    left -= 1;
  }
  return dots;
};

const EntryDots = ({ occurences }) => {
  if (!occurences?.length) return null;
  const counts = TYPES.map(
    (type) =>
      occurences.filter((o) =>
        type === 'other' ? !DICT_TYPES[o.dictionary_dict_type] : o.dictionary_dict_type === type
      ).length
  );
  const dots = shareDots(counts);
  const hidden = occurences.length - dots.reduce((a, b) => a + b, 0);

  return (
    <span className="inline-flex items-center gap-1" aria-hidden="true">
      {TYPES.flatMap((type, i) =>
        Array.from({ length: dots[i] }, (_, j) => (
          <span
            key={`${type}-${j}`}
            className={`h-2 w-2 rounded-full ${DICT_TYPES[type]?.dot ?? OTHER}`}
          />
        ))
      )}
      {hidden > 0 && (
        <span className="ms-0.5 text-xs text-gray-400 dark:text-gray-500 tabular-nums" dir="ltr">
          +{hidden}
        </span>
      )}
    </span>
  );
};

export default EntryDots;
