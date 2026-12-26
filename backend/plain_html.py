"""The pages as text, for who does not run JavaScript.

The site is a React application: its HTML is an empty <div id="root">, which is
all that the page fetcher of an AI assistant, most crawlers and a browser
without JavaScript would see. app.py puts the text built here inside that
<div>. React replaces it when it starts, and a style of index.html hides it
until then, so visitors never see it.

It is a summary and not a second site: what the page is for, the results of the
search or the list of dictionaries, and links. The search results are those of
the MCP server (mcp_server.find_term), shortened in the same way.

Whatever comes from the URL or from the database goes through text() or link().
"""

from collections.abc import Mapping
from html import escape
from urllib.parse import urlencode

try:
    from .mcp_server import SITE_URL, SearchResult, Term
except ImportError:
    from mcp_server import SITE_URL, SearchResult, Term

ROOT = '<div id="root"></div>'

# The whole database, for who would otherwise send thousands of searches.
DATASET_URL = "https://huggingface.co/datasets/forzagreen/arabterm"
DATABASE_URL = "https://github.com/forzagreen/arabterm"

HOME = "/"
RAW_SEARCH = "/ui/search/raw"
DICTIONARIES = "/dictionaries"
TOOLS = "/tools"
ASSISTANTS = "/ai"

RESULTS = 20  # Terms listed for a search.

TITLES = {
    HOME: "البستاني: مدونة المصطلح العربي",
    RAW_SEARCH: "البستاني: مدونة المصطلح العربي",
    DICTIONARIES: "قائمة المعاجم",
    TOOLS: "أدوات التحليل اللغوي",
    ASSISTANTS: "البستاني في مساعدك الذكي",
}

HOME_TEXT = (
    "بحث موحّد في المعاجم المصطلحية بالعربية والإنجليزية والفرنسية: المقابل العربي"
    " للمصطلح، والمعاجم التي أوردته، ورقم الصفحة ورابطها إن وُجدا."
)
INTRODUCTIONS = {
    HOME: HOME_TEXT,
    RAW_SEARCH: HOME_TEXT,
    DICTIONARIES: "المعاجم التي يبحث فيها البستاني، أحدثها إضافةً أولًا.",
    TOOLS: (
        "البستاني جزء من «أدوات التحليل اللغوي»، منظومة مفتوحة المصدر لحوسبة اللغة"
        " العربية تعمل على ثلاثة مستويات: صرفي ودلالي ومعجمي، وتصبّ في مشاريع"
        " ويكيميديا: ويكي بيانات وويكاموس وويكيبيديا."
    ),
    ASSISTANTS: (
        "صِل مساعدك بالبستاني ليبحث بنفسه في المعاجم المصطلحية، فيذكر لك مع المصطلح"
        " المعاجم التي أوردته، ورقم الصفحة ورابطها إن وُجدا. الخدمة مجانية، ولا تحتاج"
        " إلى حساب في هذا الموقع."
    ),
}


def wants_data(headers: Mapping[str, str], params: Mapping[str, str]) -> bool:
    """Whether to put the search results or the dictionaries in the page.

    A browser says that it opens a page (`Sec-Fetch-Mode: navigate`) and asks
    the API for the data by itself: with them in the page too, every visit
    would wait for the same queries twice. `plain=1` is for a browser without
    JavaScript, which the page gives a link to.
    """
    return params.get("plain") == "1" or headers.get("sec-fetch-mode") != "navigate"


def text(value: object) -> str:
    """A value isolated from the direction of the text around it."""
    return f"<bdi>{escape(str(value))}</bdi>"


def link(url: str | None, label: object) -> str:
    """A link, or only its label when the URL is not one to follow."""
    if not url or not url.startswith(("https://", "http://", "/")):
        return text(label)
    return f'<a href="{escape(url)}">{text(label)}</a>'


def items(lines: list[str], tag: str = "ul") -> str:
    return f"<{tag}>{''.join(f'<li>{line}</li>' for line in lines)}</{tag}>"


def search_url(term: str, domains: list[str], **others: object) -> str:
    params = [("q", term), *(("domain", domain) for domain in domains)]
    return f"{SITE_URL}?{urlencode([*params, *others.items()])}"


def term_line(term: Term) -> str:
    names = [name for name in (term.arabic, term.english, term.french) if name]
    line = " — ".join(text(name) for name in names)
    if term.suggested:
        line += " <strong>(الترجمة المقترحة)</strong>"
    sources = []
    for source in term.sources:
        page = f"، ص. {source.page}" if source.page else ""
        sources.append(link(source.url, source.dictionary) + page)
    return (
        f"{line}<br>عدد المعاجم: {term.number_dictionaries}، منها: {'؛ '.join(sources)}"
    )


def search_results(
    term: str,
    domains: list[str],
    found: SearchResult,
    domain_names: Mapping[str, str],
) -> str:
    """The results of a search. `domains` are those it was narrowed to."""
    html = [f"<h2>نتائج البحث عن {text(term)}</h2>"]
    if domains:
        names = "، ".join(text(domain_names.get(slug, slug)) for slug in domains)
        html.append(f"<p>في مجال: {names}</p>")
    if not found.results:
        html.append("<p>عذرًا، لم نعثر على أي نتائج.</p>")
    else:
        html.append(
            f"<p>عدد النتائج: {found.number_results}، المعروض منها:"
            f" {len(found.results)}</p>"
        )
        html.append(items([term_line(result) for result in found.results], "ol"))
    others = [slug for slug in found.domains if slug not in domains]
    if others:
        html.append("<h2>البحث نفسه في مجال واحد</h2>")
        html.append(
            items(
                [
                    link(search_url(term, [slug]), domain_names.get(slug, slug))
                    + f" ({found.domains[slug]})"
                    for slug in others
                ]
            )
        )
    return "".join(html)


def dictionary_list(dictionaries: list[dict]) -> str:
    lines = []
    for dictionary in dictionaries:
        line = link(dictionary.get("arabterm_url"), dictionary["name_arabic"])
        if dictionary.get("name_english"):
            line += f" — {text(dictionary['name_english'])}"
        domains = [tag["name_arabic"] for tag in dictionary.get("domains") or ()]
        if domains:
            line += f" — {'، '.join(text(name) for name in domains)}"
        if dictionary.get("nbr_entries"):
            line += f" — عدد المداخل: {dictionary['nbr_entries']}"
        lines.append(line)
    return f"<p>عدد المعاجم: {len(dictionaries)}</p>{items(lines)}"


def without_data(path: str, term: str, domains: list[str]) -> str:
    """Stands for the data that a browser gets by itself, or that failed."""
    if term:
        url, label = search_url(term, domains, plain=1), f"نتائج البحث عن {term}"
    elif path == DICTIONARIES:
        url, label = f"{DICTIONARIES}?plain=1", "قائمة المعاجم دون جافاسكربت"
    else:
        return ""
    return f"<p>{link(url, label)}</p>"


def page(path: str, term: str = "", data: str = "") -> str:
    """The text of a page: `data` between its introduction and the links."""
    # A form of a browser without JavaScript: `plain` brings the results.
    form = (
        '<form action="/" method="get"><label>المصطلح: '
        f'<input name="q" maxlength="200" value="{escape(term)}"></label>'
        '<input type="hidden" name="plain" value="1"> <button>بحث</button></form>'
    )
    links = [
        link(HOME, "البحث")
        + f"، ورابط البحث عن مصطلح: {link(f'{SITE_URL}?q=machine+learning', f'{SITE_URL}?q=machine+learning')}",
        link(DICTIONARIES, "قائمة المعاجم"),
        link(ASSISTANTS, "البستاني في المساعدات الذكية")
        + f"، وعنوان خادم MCP: <code>{SITE_URL}mcp</code>",
        link("/llms.txt", "llms.txt")
        + "، دليل البحث للمساعدات الذكية والبرامج (بالإنجليزية)",
        link("/docs", "الواجهة البرمجية (API)"),
        "قاعدة البيانات كاملةً للتنزيل، بدل كثرة طلبات البحث: "
        + link(DATASET_URL, "Hugging Face")
        + " أو "
        + link(DATABASE_URL, "GitHub"),
        link("https://github.com/forzagreen/wikitermbase", "الشيفرة المصدرية"),
    ]
    return (
        '<div id="plain" dir="rtl">'
        f"<h1>{TITLES[path]}</h1><p>{INTRODUCTIONS[path]}</p>"
        f"{form if path in (HOME, RAW_SEARCH) else ''}{data}"
        f"<h2>روابط</h2>{items(links)}</div>"
    )


def fill(shell: str, content: str) -> str:
    """The built index.html with `content` where React will render."""
    return shell.replace(ROOT, f'<div id="root">{content}</div>', 1)
