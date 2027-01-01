# wikitermbase

## Table of Contents

- [Overview](#overview)
- [Wiki Gadget](#wiki-gadget)
  - [Design Constraints and Architecture](#design-constraints-and-architecture)
  - [Selection Lookup Companion Gadget (`WikiTermSelection`)](#selection-lookup-companion-gadget-wikitermselection)
  - [Recommended Gadget Definitions](#recommended-gadget-definitions)
  - [Testing the Gadget](#testing-the-gadget)
- [Backend](#backend)
  - [API](#api)
  - [MCP server](#mcp-server)
  - [API on Toolforge](#api-on-toolforge)
    - [Initial Setup](#initial-setup)
    - [Updating the Codebase](#updating-the-codebase)
- [Database: MariaDB](#database-mariadb)
  - [Ingesting data](#ingesting-data)
  - [Updating data](#updating-data)
  - [MariaDB on Toolforge](#mariadb-on-toolforge)
    - [Initial Setup](#initial-setup-1)
    - [Updating the Database](#updating-the-database)
    - [Troubleshooting](#troubleshooting)


## Overview

Wiki Term Base is a tool designed to standardise terminology used on Arabic Wikipedia and accelerate vocabulary translation.

The website is named **«البستاني: مدونة المصطلح العربي»** (after Butrus al-Bustani, author of the dictionary محيط المحيط). The Wikipedia gadget keeps the name **«مسرد الويكي»**.

ℹ For functional documentation, please check the dedicated Wikipedia page [مسرد الويكي](https://ar.wikipedia.org/wiki/ويكيبيديا:مسرد_الويكي) (in Arabic).

🌐 The website is available at: [https://wikitermbase.toolforge.org](https://wikitermbase.toolforge.org/)

It is hosted on [Toolforge](https://wikitech.wikimedia.org/wiki/Help:Toolforge), as a [Python ASGI](https://wikitech.wikimedia.org/wiki/Help:Toolforge/My_first_Python_ASGI_tool) application built with the FastAPI framework (served by `gunicorn` with `uvicorn` workers via the Toolforge [Build Service](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Build_Service)), using a [MariaDB](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Database) relational database.

The website's frontend is built with [React](https://react.dev/) framework.

The Wikipedia gadget is built with [OOUI](https://www.mediawiki.org/wiki/OOUI) (loaded on demand) and can be enabled in Arabic Wikipedia's user preferences.


## Wiki Gadget

The Wikipedia [gadget](https://en.wikipedia.org/wiki/Wikipedia:Gadget) can be activated in [user preferences](https://ar.wikipedia.org/wiki/خاص:تفضيلات#mw-prefsection-gadgets) -> "مسرد الويكي".

The deployed version in Arabic Wikipedia:
- **WikiTerm** (primary lookup dialog):
  - Gadget definition: [gadget-WikiTerm](https://ar.wikipedia.org/wiki/خاص:إضافات#gadget-WikiTerm)
  - Gadget Javascript code: [Gadget-WikiTerm.js](https://ar.wikipedia.org/wiki/ميدياويكي:Gadget-WikiTerm.js)
  - Gadget CSS code: [Gadget-WikiTerm.css](https://ar.wikipedia.org/wiki/ميدياويكي:Gadget-WikiTerm.css)
- **WikiTermSelection** (companion shortcut lookup):
  - Gadget definition: [gadget-WikiTermSelection](https://ar.wikipedia.org/wiki/خاص:إضافات#gadget-WikiTermSelection)
  - Gadget Javascript code: [Gadget-WikiTermSelection.js](https://ar.wikipedia.org/wiki/ميدياويكي:Gadget-WikiTermSelection.js)

Files in [gadget/](gadget/):
- [Gadget-WikiTerm.js](gadget/Gadget-WikiTerm.js) and [Gadget-WikiTerm.css](gadget/Gadget-WikiTerm.css) are the main gadget, copied verbatim to the `MediaWiki:` pages above.
- [Gadget-WikiTermSelection.js](gadget/Gadget-WikiTermSelection.js) is the optional companion gadget that triggers term lookup directly from text selected in an editing surface using a keyboard shortcut (`Ctrl+Alt+A`, or `⌥⌘A` on macOS).
- `Gadget-WikiTerm.js` also works as a [user script](https://en.wikipedia.org/wiki/Wikipedia:User_scripts): it waits for `mediawiki.util` itself instead of relying on the gadget definition, so there is no separate user-script copy to keep in sync.

### Design Constraints and Architecture

The primary gadget is meant to be enabled by default (see the [default-gadget criteria](https://ar.wikipedia.org/wiki/ويكيبيديا:إضافات#معايير)):
- **Lazy loading**: The only page-load dependency is `mediawiki.util`. OOUI (about 90 KB gzipped) and the dialog are loaded on the first click via `mw.loader.using()`; no request reaches the WikiTermBase API until the user submits a search.
- **Entry points**: An icon button in the header on Vector 2022 (and its sticky header), on Minerva and in the Content Translation tool (`Special:ContentTranslation` has its own skin); an item in the page-actions menu ("المزيد") on Vector legacy, MonoBook, Timeless and any other skin, via `mw.util.addPortletLink()`. Users of those skins who prefer the top personal toolbar can set `window.wikiTermConfig = { placement: 'personal' };` in their `common.js`.
- **Public API & pre-filling**: `Gadget-WikiTerm.js` exposes `mw.libs.wikiTerm = { openDialog: openDialog }`. Companion gadgets and user scripts can call `mw.libs.wikiTerm.openDialog(prefillText)` with an optional search term to open the dialog, pre-fill the search input, automatically trigger the search query, and select the search input text.
- **Syntax and standards**: Only ES2015 syntax (MediaWiki's Grade A baseline is ES2019, and `requiresES6` cannot be combined with `default`). No `console.*` calls.
- **Batched pagination**: Results are fetched 30 groups at a time (`limit` / `offset` on `/api/v1/search/aggregated`); "show more" requests the next window. Broad terms have thousands of groups and multi-megabyte full responses. A new request aborts the one in flight.
- **Domains**: Every result and every dictionary entry shows what its dictionaries are about («طب», «رياضيات»), and a «تخصيص البحث» row above the results lists the domains in which the term was found, with the number of results in each; picking one searches again within the dictionaries of that domain (`domain=` on the API). All of it comes from the API response (`domains`, `dictionary_domains`), so the gadget needs no request of its own, and shows nothing more than before with an API that does not send domains.

### Selection Lookup Companion Gadget (`WikiTermSelection`)

[Gadget-WikiTermSelection.js](gadget/Gadget-WikiTermSelection.js) enables an editor to highlight a word or phrase with the mouse in an editing surface, then press a keyboard shortcut to open the WikiTerm lookup dialog pre-filled with the selection — without leaving the editor or re-typing the term.

- **Supported editing surfaces**:
  - 2010 wikitext source editor (`#wpTextbox1`)
  - WikiEditor / CodeMirror (`.cm-editor .cm-content`)
  - VisualEditor surface (`.ve-ce-documentNode`)
  - Content Translation segments (`.cx-segment`)
- **Two-phase trigger sequence**:
  1. `mouseup`: The user completes a mouse selection inside an allowed editing surface. This only *arms* the shortcut and checks `!selection.isCollapsed` — it does not read the selected text.
  2. `keydown` (`Ctrl + Alt + A`, or `Option + Command + A` on macOS): Fired while still focused in the surface. Only then is the selection text read and passed to `mw.libs.wikiTerm.openDialog(text)`.
- **Scope & privacy**: Outside allowed editing surfaces, listeners bail out immediately without touching `window.getSelection()`. Starting a new mouse gesture (`mousedown`) disarms the shortcut until a fresh `mouseup` re-arms it, ensuring stale selections are never reused.

### Recommended Gadget Definitions

On `[[MediaWiki:Gadgets-definition]]`:

```
* WikiTerm [default |rights=minoredit |supportsUrlLoad |dependencies=mediawiki.util] |WikiTerm.js |WikiTerm.css
* WikiTermSelection [dependencies=ext.gadget.WikiTerm] |WikiTermSelection.js
```

### Testing the Gadget

Tooling lives in [gadget/package.json](gadget/package.json) (ESLint with the Wikimedia config, Playwright for a browser matrix):

```sh
cd gadget && npm install
npm run lint                              # eslint-config-wikimedia: client/es6 + mediawiki + jquery
npm run check                             # enforce gzipped size budget, check for forbidden calls
npx playwright install firefox webkit     # once; Chrome uses the installed Google Chrome
npm run matrix                            # Chrome/Firefox/WebKit × Vector 2022 (light+night)/Vector 2010/MonoBook/Timeless/Minerva/Content Translation
npm run summary                           # Markdown table from tests/out/matrix_results.json (screenshots in tests/out/shots/)
BROWSERS=chrome SKINS=vector npm run matrix   # subset
API_BASE=http://localhost:5001 npm run matrix # against a local backend (`make run`) instead of Toolforge
```

The matrix opens a real ar.wikipedia article (logged out), injects the working-tree gadget, and drives it end to end: entry point → dialog (lazy OOUI load, bytes and time recorded) → search → expand → citation copy → "show more" → domain filter → close, failing on any uncaught JavaScript error. `npm run check` is network-free: it enforces a gzipped size budget (11 KB JS, 3 KB CSS) and rejects `console.*` calls.

The same checks run in GitHub Actions ([gadget.yml](.github/workflows/gadget.yml)) on every pull request touching `gadget/`, on pushes to `main`, and weekly. The run's job summary shows the results table and the screenshots + JSON are attached as a downloadable artifact, so the numbers can be checked and re-run by anyone from the [Actions tab](https://github.com/forzagreen/wikitermbase/actions/workflows/gadget.yml).

To try the working-tree version on-wiki without deploying anything, disable the WikiTerm gadget in your preferences, open any page and paste in the browser console (replace `main` with your branch):

```js
const base = 'https://raw.githubusercontent.com/forzagreen/wikitermbase/main/gadget/';
fetch(base + 'Gadget-WikiTerm.css').then(r => r.text()).then(css => mw.util.addCSS(css));
fetch(base + 'Gadget-WikiTerm.js').then(r => r.text()).then(js => $.globalEval(js));

// To also test the selection shortcut companion gadget:
fetch(base + 'Gadget-WikiTermSelection.js').then(r => r.text()).then(js => $.globalEval(js));
```

Or install it as a user script, by adding these two lines to your [common.js](https://ar.wikipedia.org/wiki/Special:MyPage/common.js). They load the deployed gadget pages, nothing to copy:

```js
mw.loader.load( '//ar.wikipedia.org/w/index.php?title=MediaWiki:Gadget-WikiTerm.js&action=raw&ctype=text/javascript' );
mw.loader.load( '//ar.wikipedia.org/w/index.php?title=MediaWiki:Gadget-WikiTerm.css&action=raw&ctype=text/css', 'text/css' );
```

For development, copy [gadget/Gadget-WikiTerm.js](gadget/Gadget-WikiTerm.js) and [Gadget-WikiTerm.css](gadget/Gadget-WikiTerm.css) to `User:You/WikiTerm.js` and `User:You/WikiTerm.css` (pages in your user namespace only you can edit) and load those instead, with `title=User:You/WikiTerm.js` and `title=User:You/WikiTerm.css` in the two lines above. If the WikiTerm gadget is also enabled in your preferences, disable it there, otherwise two entry points appear.

Reproducible footprint checks anyone can run in the browser console on ar.wikipedia:
- `mw.loader.getState('oojs-ui-core')` — `registered` means OOUI is not loaded; the old definition makes it `ready` on every page, the new one only after the first click.
- `mw.loader.inspect()` — MediaWiki's own per-module size report; look for `ext.gadget.WikiTerm` and the `oojs-ui-*` rows.
- DevTools → Network, filter `load.php`: with the new gadget nothing is fetched from `wikitermbase.toolforge.org` until a search is submitted.

Once the gadget definition carries `supportsUrlLoad`, external tools can A/B the page-load impact on the same URL with and without `?withgadget=WikiTerm` (e.g. Lighthouse in Chrome DevTools, [PageSpeed Insights](https://pagespeed.web.dev/), [WebPageTest](https://www.webpagetest.org/)). Note `?withgadget=` only works for users the gadget is registered for, so a `rights=` restriction hides it from logged-out tools.


## Local Setup

Please note that the database content is managed in the project [arabterm](https://github.com/forzagreen/arabterm).

Clone the arabterm repository, and start the MariaDB database in a Docker container:

```sh
make init
make init_mariadb  # start or create container
make delete_mariadb  # delete database if exists
make migrate_to_mariadb  # migrate the SQLite content to MariaDB
```

Then from wikitermbase repository, install python dependencies (requires [uv](https://docs.astral.sh/uv/)):

```sh
make init
```

Create a file at `./var/local.cnf` with (adapt values):

```ini
[client]
user = MyUserName
password = MyTestPassword
```

Start the application:

```sh
make run
```

You can then open the web application at `http://127.0.0.1:5001/`


## Backend

Python version: 3.13

### API

Interactive OpenAPI docs (Swagger UI) are available at [/docs](https://wikitermbase.toolforge.org/docs) — and at `/redoc` for the ReDoc rendering. These are auto-generated from the FastAPI route signatures and let you try every endpoint from the browser.

- Aggregated search (results are groupped by the arabic term):

```
GET /api/v1/search/aggregated?q=magnetoscope
GET /api/v1/search/aggregated?q=اشتقاق
```

As a result, we get a JSON. An example can found at [gadget/response.json](gadget/response.json)

- Raw search (without groupping):

```
GET /api/v1/search?q=magnetoscope
GET /api/v1/search?q=اشتقاق
```


#### Morphological analysis

```
GET /api/v1/morphology?q=حاسوب
```

Each Arabic word of the term with its readings (root, pattern, part of speech, clitics) from
[farahidi](https://github.com/forzagreen/farahidi), and the verbs of every proposed root from the
[arabic-morphology](https://github.com/M-Bakni/arabic-morphology) tables (CC BY 4.0). Computed
locally, no database. The site shows it under each result when «التحليل الصرفي» is enabled in the
settings panel (⚙), pairing the verbs with their senses on Wikidata and conjugating them with
[mazini](https://github.com/forzagreen/mazini-js). Rebuild the verbs index with
`uv run python backend/build_verbs_index.py`.

### MCP server

`/mcp` offers the search to AI assistants as tools ([Model Context Protocol](https://modelcontextprotocol.io),
Streamable HTTP, public and read-only like the API):

- `search_term(term, domain?, limit=5)`: the Arabic, English and French equivalents of a term, with at
  most three dictionaries for each (page link and Arabic Wikipedia citation);
- `list_domains()`: the subjects a search can be narrowed to.

It is the aggregated search in a few KB instead of up to 1.5 MB. Programs should keep using the API.
The address to give an assistant is `https://wikitermbase.toolforge.org/mcp`, without authentication.
The site presents it on [/ai](https://wikitermbase.toolforge.org/ai). `make run` serves it at
`http://localhost:5001/mcp`.

### Programs and AI assistants without MCP

- [/robots.txt](https://wikitermbase.toolforge.org/robots.txt) lets the page fetchers of assistants use the
  search, and crawlers read the pages but not the search. Without it Toolforge blocks them all.
- Who wants all the data is sent to the [Hugging Face dataset](https://huggingface.co/datasets/forzagreen/arabterm)
  or the [arabterm](https://github.com/forzagreen/arabterm) repository, instead of sending many searches.
- [/llms.txt](https://wikitermbase.toolforge.org/llms.txt) explains how to search.
- Every page can be read without JavaScript, the results of a search included:
  `curl 'https://wikitermbase.toolforge.org/?q=machine+learning'`.

### API on Toolforge (Build Service)

ASGI applications cannot run on Toolforge's legacy `python3.13` uWSGI webservice — they require the **Build Service** backend, which uses Cloud Native Buildpacks to build a container image directly from the public GitHub repo and runs it according to the [Procfile](Procfile). Frontend assets (`backend/frontend/dist/`) are committed to git so the Python buildpack alone is sufficient — no Node.js step in the build pipeline.

Refs:
- https://wikitech.wikimedia.org/wiki/Help:Toolforge/My_first_Python_ASGI_tool
- https://wikitech.wikimedia.org/wiki/Help:Toolforge/Build_Service

#### Initial Setup

DB credentials don't need to be configured: Toolforge auto-injects `TOOL_REPLICA_USER` and `TOOL_REPLICA_PASSWORD` into Build Service containers (same as for the legacy uWSGI webservice). The app reads them directly from `os.environ`.

```sh
ssh toolforge
become wikitermbase

# Stop the legacy webservice if it was previously running on python3.13
toolforge webservice --backend=kubernetes python3.13 stop || true

# Build the image from the public GitHub repo
toolforge build start https://github.com/forzagreen/wikitermbase
toolforge build show   # wait until status is ok(Succeeded)

# Start the webservice job (a Toolforge jobs webservice job named `webservice`,
# which runs the Procfile's `web` process on port 8000)
toolforge jobs run --webservice --image tool-wikitermbase/tool-wikitermbase:latest --mount none --cpu 1 --mem 2Gi
```

Test: `https://wikitermbase.toolforge.org/api/v1/stats`. Logs: `toolforge jobs logs webservice -f`. Details: `toolforge jobs show webservice`.

The site ran as `toolforge webservice buildservice start --mount=none` until 2026-12-19, when it moved to a webservice job because `toolforge webservice` is being deprecated ([Help:Toolforge/Running jobs](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Running_jobs), [T431421](https://phabricator.wikimedia.org/T431421)). Only one webservice may hold the domain, so `toolforge webservice start` would now fail with a conflict; and never `toolforge jobs flush` or `jobs load` without `--job`, they would delete the webservice job too.

#### Updating the Codebase

Code deploys are automated. On push to `main`, the `deploy-code` job in [.github/workflows/ci.yml](.github/workflows/ci.yml) SSHs into the bastion and runs `toolforge build start` + `toolforge jobs restart webservice`, then waits for the new pod to be Ready. Markdown-only and data-only changes skip the rebuild. Manual re-deploy: Actions tab → "CI" → "Run workflow" on `main`.

Include any frontend rebuild in the commit (`make build_frontend && git add backend/frontend/dist && git commit`). The Python buildpack auto-detects `uv.lock` and installs deps with `uv sync`, so committing changes to `pyproject.toml` + `uv.lock` is all that's needed when adding dependencies.

Verify the gadget on Arabic Wikipedia still works after each deploy.

Manual fallback (if GitHub Actions is down):

```sh
ssh toolforge && become wikitermbase
toolforge build start https://github.com/forzagreen/wikitermbase
toolforge build show   # wait until status is ok(Succeeded)
toolforge jobs restart webservice
```


## Database: MariaDB

Data lives in [forzagreen/arabterm](https://github.com/forzagreen/arabterm) — that's the source of truth and where dictionary edits happen. When a PR touching `db/mariadb/arabterm.sql.gz` is merged to arabterm's `main`, the cross-repo CI flow auto-opens a PR here with the regenerated `db/arabterm.sql.gz`; merging that PR triggers the production DB import (see "Updating the Database" below). For the upstream dump-generation workflow (`make init_mariadb`, `make migrate_to_mariadb`, `make dump`), see arabterm's README.

### MariaDB on Toolforge

#### Initial Setup

Ref: https://wikitech.wikimedia.org/wiki/Help:Toolforge/Database#User_databases

- `ssh toolforge` and `become wikitermbase`
- Find out your user in `$HOME/replica.my.cnf`
- Create the database:
  - Open the SQL console: `sql tools`
  - Create the database: `MariaDB [(none)]> CREATE DATABASE s55953__arabterm;`

#### Updating the Database

DB imports are automated. The flow is:

1. Update data in [forzagreen/arabterm](https://github.com/forzagreen/arabterm) and merge to `main`. When `db/mariadb/arabterm.sql.gz` changes, arabterm's `notify-wikitermbase.yml` dispatches an event to this repo.
2. wikitermbase's `refresh-dump.yml` runs `make download_dump && make fix_dump` and opens a PR titled `chore: refresh DB dump — <arabterm commit subject>`. Its description quotes the arabterm commit message and a summary of the data changes (dictionaries and terms added, removed or modified), both sent by arabterm with the event.
3. Review and merge. The dump is committed gzipped (unpacked, it is over GitHub's limit of 100 MB per file), so the PR shows no diff of it: its description gives the data summary and the number of SQL lines added and removed. For the full diff, check the branch out and run `diff <(git show main:db/arabterm.sql.gz | gunzip -c) <(gunzip -c db/arabterm.sql.gz)`. CI's `deploy-db` job SSHs into the bastion and runs `gunzip -c db/arabterm.sql.gz | python3 backend/stem_dump.py | mariadb ...` automatically. `stem_dump.py` adds the table `term_stem`, the index of word forms that the search uses for Arabic (see `backend/stems.py`).
4. CI's `wikidata-stats` job then copies the new counts from `/api/v1/stats` to the Wikidata item [Q133800945](https://www.wikidata.org/wiki/Q133800945) (P4876 = terms, P2670 dictionary + P1114 = dictionaries), which [the project page](https://ar.wikipedia.org/wiki/ويكيبيديا:مسرد_الويكي) displays. The edit is made by a one-off Toolforge job (`toolforge jobs run wikidata-stats ... --wait`), started over SSH, because Wikimedia globally blocks the IP ranges of GitHub's runners. It needs a [bot password](https://www.wikidata.org/wiki/Special:BotPasswords) with the "Edit existing pages" grant, stored as Toolforge envvars: `toolforge envvars create WIKIDATA_USERNAME` (`User@BotName`) and `toolforge envvars create WIKIDATA_PASSWORD`, as the tool. Preview the edit locally with `uv run python backend/wikidata_stats.py --dry-run`.

Manual triggers:
- **Re-run the dump regeneration:** Actions tab → "Refresh DB dump from arabterm" → "Run workflow".
- **Re-sync Wikidata:** Actions tab → "CI" → "Run workflow" on `main` (also redeploys the code). It edits nothing when the counts already match.
- **Re-import without a code change:**

  ```sh
  ssh toolforge && become wikitermbase
  cd ~/wikitermbase
  gunzip -c db/arabterm.sql.gz | python3 backend/stem_dump.py | mariadb --defaults-file=$HOME/replica.my.cnf -h tools.db.svc.wikimedia.cloud s55953__arabterm
  ```


#### Troubleshooting

All these issues are fixed by running `make fix_dump`
  - https://jira.mariadb.org/browse/MDEV-34183 drop the line `/*!999999\- enable the sandbox mode */` or `/*M!999999\- enable the sandbox mode */`
  - `ERROR 1273 (HY000) at line 25: Unknown collation: 'utf8mb4_uca1400_ai_ci'`, replace it with `utf8mb4_unicode_520_ci`

## References

- Project description at Wikipedia: [مسرد الويكي](https://ar.wikipedia.org/wiki/ويكيبيديا:مسرد_الويكي)
- Database from [forzagreen/arabterm](https://github.com/forzagreen/arabterm)
- [ويكيبيديا:مصادر موثوقة/معاجم وقواميس وأطالس](https://ar.wikipedia.org/wiki/%D9%88%D9%8A%D9%83%D9%8A%D8%A8%D9%8A%D8%AF%D9%8A%D8%A7:%D9%85%D8%B5%D8%A7%D8%AF%D8%B1_%D9%85%D9%88%D8%AB%D9%88%D9%82%D8%A9/%D9%85%D8%B9%D8%A7%D8%AC%D9%85_%D9%88%D9%82%D9%88%D8%A7%D9%85%D9%8A%D8%B3_%D9%88%D8%A3%D8%B7%D8%A7%D9%84%D8%B3)
- Java client for the API: [wiki-connect/WikiTermBaseAPI](https://github.com/wiki-connect/WikiTermBaseAPI)
 
