// Arabic count agreement («تمييز العدد»). The counted noun depends on the last
// two digits of the number, not on its size:
//   1 → 'one'   bare singular, the number not written    (معجم واحد)
//   2 → 'two'   dual, the number not written             (معجمان)
//   x03–x10 → 'few'      plural, genitive                (3 معاجم، 103 معاجم)
//   x11–x99 → 'many'     singular, accusative            (15 معجمًا، 735,720 مصطلحًا)
//   x00, x01, x02 (≥ 100) → 'hundred' singular, genitive (100 معجم، 1,000 مصطلح، 102 معجم)
export const countCategory = (count) => {
  if (count === 1) return 'one';
  if (count === 2) return 'two';
  const rest = count % 100;
  if (rest >= 3 && rest <= 10) return 'few';
  if (rest >= 11) return 'many';
  return 'hundred';
};

// `forms`: { one, two, few, many, hundred }. 'one' and 'two' are whole
// phrases, the others follow the number, written by `format` (default:
// Latin digits with thousands separators). A count not yet known (null,
// undefined) is shown as «… <many>», the form of most counts.
export const formatCount = (count, forms, format = (n) => n.toLocaleString('en-US')) => {
  if (count === null || count === undefined) return `… ${forms.many}`;
  const category = countCategory(count);
  if (category === 'one' || category === 'two') return forms[category];
  return `${format(count)} ${forms[category]}`;
};

export const DICTIONARY_FORMS = { one: 'معجم واحد', two: 'معجمان', few: 'معاجم', many: 'معجمًا', hundred: 'معجم' };
export const DOMAIN_FORMS = { one: 'مجال واحد', two: 'مجالان', few: 'مجالات', many: 'مجالًا', hundred: 'مجال' };
export const TERM_FORMS = { one: 'مصطلح واحد', two: 'مصطلحان', few: 'مصطلحات', many: 'مصطلحًا', hundred: 'مصطلح' };
