// src/components/AssistantGuide.jsx
//
// «البستاني في مساعدك الذكي» (/ai): what the MCP server (/mcp,
// backend/mcp_server.py) is for, and its address. Deliberately no steps for
// each assistant: their menus change, and they document them.
import { useState } from 'react';
import { Copy, Check } from 'lucide-react';
import SiteHeader from './SiteHeader';
import SiteFooter from './SiteFooter';
import { MCP_URL } from '../siteLinks';

const AssistantGuide = () => {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(MCP_URL);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error('Failed to copy:', err);
    }
  };

  return (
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
          <div className="flex items-center gap-2 rounded-lg border border-gray-200 bg-gray-50 p-2 dark:border-gray-700 dark:bg-gray-900">
            <code dir="ltr" className="flex-1 min-w-0 break-all text-left text-sm">{MCP_URL}</code>
            <button
              type="button"
              onClick={copy}
              aria-label="نسخ عنوان الخدمة"
              className={`inline-flex flex-shrink-0 items-center gap-1 rounded px-2 py-1 text-sm transition-colors ${
                copied
                  ? 'text-green-600'
                  : 'text-gray-600 hover:text-blue-600 dark:text-gray-300 dark:hover:text-blue-400'
              }`}
            >
              {copied ? <Check size={16} /> : <Copy size={16} />}
              <span aria-live="polite">{copied ? 'نُسخت' : 'نسخ'}</span>
            </button>
          </div>
          <p className="mt-3 text-sm text-gray-600 dark:text-gray-400">
            هذا العنوان تضيفه في إعدادات مساعدك، ولا يُفتح في المتصفح.
          </p>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
};

export default AssistantGuide;
