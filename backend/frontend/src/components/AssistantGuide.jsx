// src/components/AssistantGuide.jsx
//
// «البستاني في مساعدك الذكي» (/ai): what the MCP server (/mcp,
// backend/mcp_server.py) is for, and how to connect an assistant to it. For
// readers who do not program: MCP is only named where a menu calls it that.
// The menus are those of the assistants, in English as they show them; check
// their documentation (`help`) when they change.
import { useState } from 'react';
import { Copy, Check, ExternalLink, MessageCircle } from 'lucide-react';
import SiteHeader from './SiteHeader';
import SiteFooter from './SiteFooter';
import { MCP_URL } from '../siteLinks';

const CLAUDE_CODE_COMMAND = `claude mcp add --transport http bustani ${MCP_URL}`;

const EXAMPLES = [
  'ما المصطلح العربي المعتمد لـ«machine learning»؟ وأيّ المعاجم أوردته؟',
  'كيف تترجم المعاجم كلمة «cell» في علم الأحياء وفي الهندسة الكهربائية؟',
  'راجع مصطلحات هذه الفقرة، وقارنها بما في معاجم البستاني.',
];

const cardClasses = 'bg-white shadow-md dark:bg-gray-800 rounded-lg p-6';
const linkClasses = 'text-blue-600 dark:text-blue-400 hover:underline';

const Out = ({ href, children }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className={linkClasses}>
    {children}
  </a>
);

// The name of a button or a menu, as the assistant shows it.
const Ui = ({ children }) => (
  <bdi dir="ltr" className="font-semibold whitespace-nowrap">{children}</bdi>
);

const CopyBox = ({ text, label }) => {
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
    <div className="flex items-center gap-2 rounded-lg border border-gray-200 bg-gray-50 p-2 dark:border-gray-700 dark:bg-gray-900">
      <code dir="ltr" className="flex-1 min-w-0 break-all text-left text-sm">{text}</code>
      <button
        type="button"
        onClick={copy}
        aria-label={label}
        className={`inline-flex flex-shrink-0 items-center gap-1 rounded px-2 py-1 text-sm transition-colors ${
          copied ? 'text-green-600' : 'text-gray-600 hover:text-blue-600 dark:text-gray-300 dark:hover:text-blue-400'
        }`}
      >
        {copied ? <Check size={16} /> : <Copy size={16} />}
        <span aria-live="polite">{copied ? 'تم النسخ' : 'نسخ'}</span>
      </button>
    </div>
  );
};

const Assistant = ({ name, help, children }) => (
  <section className={cardClasses}>
    <div className="mb-3 flex items-center justify-between gap-3">
      <h3 className="text-lg font-bold"><bdi>{name}</bdi></h3>
      <a
        href={help}
        target="_blank"
        rel="noopener noreferrer"
        className={`${linkClasses} inline-flex items-center gap-1 text-sm`}
      >
        <ExternalLink size={14} />
        الشرح الرسمي
      </a>
    </div>
    {children}
  </section>
);

const stepsClasses = 'list-decimal space-y-2 pr-5 leading-relaxed text-gray-700 dark:text-gray-200';
const noteClasses = 'mt-3 text-sm text-gray-600 dark:text-gray-400';

const AssistantGuide = () => (
  <div className="min-h-screen flex flex-col bg-gray-50 text-gray-900 dark:bg-gray-900 dark:text-white" dir="rtl">
    <SiteHeader title="البستاني في مساعدك الذكي" />

    <main className="mx-auto mt-8 w-full max-w-4xl space-y-8 px-4 pb-16">
      <section className={cardClasses}>
        <p className="text-lg leading-relaxed text-gray-700 dark:text-gray-200">
          كثيرًا ما تقترح مساعدات الذكاء الاصطناعي مصطلحات عربية لا أصل لها في المعاجم. صِل مساعدك
          بالبستاني ليبحث بنفسه في المعاجم المصطلحية، فيجيبك بالمصطلح ومن أورده من المعاجم، مع رابط
          الصفحة إن وُجد. الخدمة مجانية، ولا تحتاج إلى حساب في هذا الموقع.
        </p>
        <h2 className="mb-2 mt-6 font-bold">عنوان الخدمة</h2>
        <CopyBox text={MCP_URL} label="نسخ عنوان الخدمة" />
        <p className={noteClasses}>
          هذا العنوان تضيفه إلى مساعدك، ولا يُفتح في المتصفح.
        </p>
      </section>

      <section>
        <h2 className="mb-3 text-xl font-bold">طريقة الربط</h2>
        <div className="space-y-4">
          <Assistant name="Claude" help="https://claude.com/docs/connectors/custom/add-unlisted">
            <ol className={stepsClasses}>
              <li>افتح <Out href="https://claude.ai/customize/connectors">صفحة الموصِلات في Claude</Out>.</li>
              <li>اختر <Ui>Add</Ui> ثم <Ui>Add custom connector</Ui>.</li>
              <li>الصق عنوان الخدمة، وسمِّها «البستاني»، ثم أكمل الإضافة.</li>
            </ol>
            <p className={noteClasses}>
              متاح في الاشتراك المجاني أيضًا، بموصِل واحد. وفي اشتراكات المؤسسات يضيفه المسؤول عن الحساب.
            </p>
          </Assistant>

          <Assistant name="ChatGPT" help="https://developers.openai.com/api/docs/guides/developer-mode">
            <ol className={stepsClasses}>
              <li>
                افتح <Out href="https://chatgpt.com/plugins">صفحة الإضافات في ChatGPT</Out> من المتصفح.
              </li>
              <li>اضغط زر الزائد (+) ثم <Ui>Add custom MCP server</Ui>.</li>
              <li>
                سمِّ الخدمة «البستاني»، والصق عنوانها في <Ui>Server URL</Ui>، واختر{' '}
                <Ui>No authentication</Ui>.
              </li>
              <li>وافق على التنبيه، ثم اختر <Ui>Create as a plugin</Ui>.</li>
            </ol>
            <p className={noteClasses}>قد لا يتاح ذلك في كل الاشتراكات.</p>
          </Assistant>

          <Assistant name="Claude Code" help="https://code.claude.com/docs/en/mcp">
            <CopyBox text={CLAUDE_CODE_COMMAND} label="نسخ الأمر" />
          </Assistant>

          <p className="text-sm text-gray-600 dark:text-gray-400">
            ويصلح العنوان نفسه لأي مساعد يقبل إضافة خادم <bdi>MCP</bdi> عن بعد (Streamable HTTP).
          </p>
        </div>
      </section>

      <section className={cardClasses}>
        <h2 className="mb-3 text-xl font-bold">أمثلة لما تسأله</h2>
        <ul className="space-y-2">
          {EXAMPLES.map((example) => (
            <li key={example} className="flex items-start gap-2 text-gray-700 dark:text-gray-200">
              <MessageCircle size={18} className="mt-1 flex-shrink-0 text-sky-600 dark:text-sky-400" />
              <span>{example}</span>
            </li>
          ))}
        </ul>
      </section>

      <section className={cardClasses}>
        <h2 className="mb-3 text-xl font-bold">قبل أن تعتمد على الجواب</h2>
        <ul className="list-disc space-y-2 pr-5 leading-relaxed text-gray-700 dark:text-gray-200">
          <li>قد يخطئ المساعد في فهم النتائج أو نقلها، فافتح رابط المعجم وتحقّق.</li>
          <li>
            لا يعثر البحث على كلمة من حرف أو حرفين، فاكتب المختصرات كاملة:{' '}
            <bdi>artificial intelligence</bdi> بدل <bdi>AI</bdi>.
          </li>
          <li>المصطلحات التي يبحث عنها مساعدك تصل إلى خادم البستاني، كما في البحث من الموقع.</li>
        </ul>
      </section>
    </main>

    <SiteFooter />
  </div>
);

export default AssistantGuide;
