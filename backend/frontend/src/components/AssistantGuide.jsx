// src/components/AssistantGuide.jsx
//
// «مدونة البستاني في مساعدك الذكي» (/ai): what the MCP server (/mcp,
// backend/mcp_server.py) is for, its address, and questions to ask with it.
// Deliberately no steps for each assistant: their menus change, and they
// document them.
import { useState } from 'react';
import { Copy, Check } from 'lucide-react';
import SiteHeader from './SiteHeader';
import SiteFooter from './SiteFooter';
import { MCP_URL } from '../siteLinks';

// Questions to copy, one per use of the service. Every one names it, by its
// name or its address: an assistant may otherwise answer from memory. They were
// tried with a real assistant (2026-12-26); try a new one before adding it.
const EXAMPLES = [
  {
    use: 'مقابل مصطلح، مع مصادره',
    before: 'باستخدام ',
    url: MCP_URL,
    question:
      ' ابحث عن المقابل العربي لمصطلح machine learning، واذكر المعاجم التي أوردته وأرقام الصفحات.',
  },
  {
    use: 'كلمة تختلف معانيها باختلاف المجال',
    question: 'ما مقابلات stress بالعربية؟ ابحث في البستاني، وبيّن المقابل في كل مجال.',
  },
  {
    use: 'المفاضلة بين مقابلات متنافسة',
    question:
      'قارن في البستاني بين «تمثيل ضوئي» و«تركيب ضوئي» و«تخليق ضوئي»: أيها أكثر ورودًا في المعاجم؟',
  },
  {
    use: 'مراجعة مصطلحات نص (ألصق نصك بعد السؤال)',
    question:
      'راجع مصطلحات النص الآتي بالاستعانة بالبستاني، واقترح تصحيح ما يخالف المعاجم:',
  },
];

const CopyButton = ({ text, label }) => {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error('Failed to copy:', err);
    }
  };

  return (
    <button
      type="button"
      onClick={copy}
      aria-label={label}
      className={`inline-flex flex-shrink-0 items-center gap-1 rounded px-2 py-1 text-sm transition-colors ${
        copied
          ? 'text-green-600'
          : 'text-gray-600 hover:text-blue-600 dark:text-gray-300 dark:hover:text-blue-400'
      }`}
    >
      {copied ? <Check size={16} /> : <Copy size={16} />}
      <span aria-live="polite">{copied ? 'نُسخ' : 'نسخ'}</span>
    </button>
  );
};

const boxClasses =
  'rounded-lg border border-gray-200 bg-gray-50 dark:border-gray-700 dark:bg-gray-900';

const AssistantGuide = () => (
  <div className="min-h-screen flex flex-col bg-gray-50 text-gray-900 dark:bg-gray-900 dark:text-white" dir="rtl">
    <SiteHeader title="البستاني في مساعدك الذكي" />

    <main className="mx-auto mt-8 w-full max-w-4xl px-4 pb-16">
      <div className="rounded-lg bg-white p-6 shadow-md dark:bg-gray-800">
        <p className="text-lg leading-relaxed text-gray-700 dark:text-gray-200">
          تجيبك مساعدات الذكاء الاصطناعي عن المصطلح العربي من ذاكرتها، دون مصدر في الغالب. صِل مساعدك
          بالبستاني ليبحث بنفسه في المعاجم المصطلحية، فيذكر لك مع المصطلح المعاجم التي أوردته، ورقم
          الصفحة ورابطها إن وُجدا. الخدمة مجانية، ولا تحتاج إلى حساب في هذا الموقع.
        </p>
        <h2 className="mb-2 mt-6 font-bold">
          عنوان الخدمة (خادم <bdi>MCP</bdi>)
        </h2>
        <div className={`flex items-center gap-2 p-2 ${boxClasses}`}>
          <code dir="ltr" className="flex-1 min-w-0 break-all text-left text-sm">{MCP_URL}</code>
          <CopyButton text={MCP_URL} label="نسخ عنوان الخدمة" />
        </div>
        <p className="mt-3 text-sm text-gray-600 dark:text-gray-400">
          هذا العنوان تضيفه في إعدادات مساعدك، ولا يُفتح في المتصفح.
        </p>

        <h2 className="mb-1 mt-8 font-bold">أمثلة لما تسأله</h2>
        <p className="mb-3 text-sm text-gray-600 dark:text-gray-400">
          بعد إضافة العنوان، اذكر البستاني أو عنوانه في سؤالك، ليبحث المساعد فيه ولا يجيب من ذاكرته.
        </p>
        <ul className="space-y-3">
          {EXAMPLES.map(({ use, before = '', url = '', question }) => (
            <li key={use} className={`p-3 ${boxClasses}`}>
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm text-gray-600 dark:text-gray-400">{use}</h3>
                <CopyButton text={`${before}${url}${question}`} label={`نسخ السؤال: ${use}`} />
              </div>
              <p className="mt-1 leading-relaxed">
                {before}
                {url && <bdi dir="ltr" className="break-all">{url}</bdi>}
                {question}
              </p>
            </li>
          ))}
        </ul>

        <h2 className="mb-2 mt-8 font-bold">مثال لجواب السؤال الأول</h2>
        <blockquote className="border-r-4 border-blue-500 pr-4 leading-relaxed text-gray-700 dark:text-gray-200">
          <p>
            المقابل الأكثر ورودًا هو <strong>تعلُّم الآلة</strong> (
            <bdi lang="fr">apprentissage automatique</bdi> بالفرنسية)، في 9 معاجم، منها:
          </p>
          <ul className="my-1 list-inside list-disc">
            <li>دليل المصطلحات الحاسوبية العربية (المجمع الأردني، 2026)، ص. 56</li>
            <li>المعجم الموسوعي لمصطلحات الكمبيوتر (1996)، ص. 162</li>
          </ul>
          <p>
            وورد أيضًا <strong>تعلُّم آلي</strong> في المعجم الموحد لمصطلحات تقانة (تكنولوجيا) المعلومات
            (2011)، ص. 73.
          </p>
        </blockquote>
        <p className="mt-3 text-sm text-gray-600 dark:text-gray-400">
          تختلف صياغة الجواب من مساعد إلى آخر.
        </p>
      </div>
    </main>

    <SiteFooter />
  </div>
);

export default AssistantGuide;
