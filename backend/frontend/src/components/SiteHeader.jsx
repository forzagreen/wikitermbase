// src/components/SiteHeader.jsx
//
// Shared page header: logo, page title, the site navigation and the colour
// scheme toggle (the optional features of the results page are switches
// under the search box, SearchOptions.jsx). Nav links
// carry a text label on sm+ screens (icon-only on phones) and highlight the
// current page so the navigation reads as navigation, not as a row of
// look-alike icons. «أدوات التحليل اللغوي» is the ecosystem menu, the same
// <ecosystem-switcher> element every sister site carries
// (src/ecosystem-switcher.js); it is lit as the current item on /tools.
import { Link, NavLink, useLocation } from 'react-router';
import { BookOpen, HelpCircle } from 'lucide-react';
import Logo from './Logo';
import ThemeToggle from './ThemeToggle';
import WhatsNew from './WhatsNew';
import { WIKI_GADGET_URL } from '../siteLinks';

const NAV_ITEMS = [
  { to: '/dictionaries', icon: BookOpen, label: 'المعاجم', title: 'قائمة المعاجم' },
];

const navLinkClasses = ({ isActive }) =>
  `flex items-center gap-1.5 rounded-full px-2 sm:px-3 py-2 text-sm font-medium transition-colors ${
    isActive
      ? 'bg-blue-100 text-blue-700 dark:bg-blue-900/50 dark:text-blue-200'
      : 'text-gray-700 hover:bg-gray-200 dark:text-gray-200 dark:hover:bg-gray-700'
  }`;

// `subtitle` (the home page's «مدونة المصطلح العربي») is a smaller line
// under the title, inside the same <h1>.
const SiteHeader = ({ title, subtitle }) => {
  const onToolsPage = useLocation().pathname === '/tools';
  return (
  <header className="bg-white shadow-md dark:bg-gray-800">
    <div className="max-w-7xl mx-auto py-4 sm:py-6 px-4">
      {/* On phones the title drops to its own centered row under the
          logo + controls; on sm+ it sits between them. */}
      <div className="flex flex-wrap justify-between items-center gap-x-3 gap-y-3">
        <Link to="/" title="الصفحة الرئيسية" className="flex-shrink-0">
          <Logo className="h-10" />
        </Link>
        <h1 className="order-last w-full sm:order-none sm:w-auto text-2xl sm:text-3xl font-bold text-center">
          {title}
          {subtitle && (
            <span className="block mt-1 text-sm sm:text-base font-medium text-gray-600 dark:text-gray-300">
              {subtitle}
            </span>
          )}
        </h1>
        <nav aria-label="التنقل في الموقع" className="flex items-center gap-1 sm:gap-2 flex-shrink-0">
          {NAV_ITEMS.map(({ to, icon: Icon, label, title: linkTitle }) => (
            <NavLink key={to} to={to} className={navLinkClasses} title={linkTitle} aria-label={label}>
              <Icon size={22} />
              <span className="hidden sm:inline">{label}</span>
            </NavLink>
          ))}
          <ecosystem-switcher current="wikitermbase" active={onToolsPage ? '' : undefined} />
          <WhatsNew />
          <a
            href={WIKI_GADGET_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="p-2 rounded-full text-gray-700 hover:bg-gray-200 dark:text-gray-200 dark:hover:bg-gray-700 flex items-center"
            title="للمزيد، ندعوك للاطلاع على صفحة الأداة في ويكيبيديا"
            aria-label="صفحة الأداة في ويكيبيديا"
          >
            <HelpCircle size={22} />
          </a>
          <ThemeToggle />
        </nav>
      </div>
    </div>
  </header>
  );
};

export default SiteHeader;
