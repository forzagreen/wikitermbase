# OpenSearch instead of MariaDB for the search?

Status: **evaluated on 2027-01-01, not adopted.** The one real gain would be matching the
forms of a word, and MariaDB can do that too. It was tried the same day
([#277](https://github.com/forzagreen/wikitermbase/pull/277)) and not merged: about 3 % of
all searches, and 2 % of the English ones, went from nothing to something, too few for a
second index, a list of plurals and a longer import.

The question: Toolforge offers a shared search cluster, and we have access to it. Is it
worth moving the search there, and changing how the database is released?

## What Toolforge offers

Checked on 2027-01-01, on the cluster itself and on
[Help:Toolforge/OpenSearch](https://wikitech.wikimedia.org/wiki/Help:Toolforge/OpenSearch).

- OpenSearch 2.19.5, which replaced Elasticsearch 7 in August 2026
  ([T401818](https://phabricator.wikimedia.org/T401818)). Three nodes of 16 GB of memory
  and 98 GB of disk, 13 % full. Answers in 2 to 4 ms from the bastion.
- **We already have access**: [T368376](https://phabricator.wikimedia.org/T368376) was
  resolved in July 2024. The credentials are the tool's envvars
  `TOOL_ELASTICSEARCH_USER` and `TOOL_ELASTICSEARCH_PASSWORD` (newer tools get
  `TOOL_OPENSEARCH_*`). Writing with them on the new cluster was not tried.
- Anyone inside Toolforge can read every index without credentials.
- **Any tool with credentials can write to any index**, ours included
  ([T348943](https://phabricator.wikimedia.org/T348943), open). No backup is documented.
- No plugin is installed, so no `analysis-icu`. The built-in `arabic` analyser is there,
  and does what we were missing: «مكتبة», «المكتبة», «مكتبات» and «مكتبه» give one stem,
  «أنظمة», «انظمة» and «الأنظمة» another. It does not join irregular plurals («كتب» and
  «كتاب», «شروط» and «شرط»).

To look again, read-only, from the bastion:

```sh
H=http://opensearch.svc.tools.eqiad1.wikimedia.cloud:80
curl "$H/_cluster/health?pretty"
curl -X GET "$H/_analyze" -H 'Content-Type: application/json' \
  -d '{"analyzer": "arabic", "text": "المكتبات"}'
```

## What the search needs

30 days of real searches in Sentry, up to 2027-01-01: 8,502.

**Not speed.** The server answers in 45 ms (median), 316 ms (95 %), 0.9 s (99 %).

**Better matching, for a few.** 1,947 searches (23 %) found nothing. 307 of them, picked at
random, were replayed on the dump with OpenSearch-style matching (the same stems, any word
order, typo tolerance), and the results judged by eye:

| Searches that had found nothing | Share |
|---|---|
| Find something on the current dump; some had failed because of the domain filter | 9 % |
| Rescued by word forms or word order | about 10 % |
| Rescued by typo tolerance | about 4 % |
| No entry has all the words: missing terms, names of people, other things | 53 % |
| Only wrong or doubtful matches | the rest |

So no engine helps more than about 3 % of all searches. Adding dictionaries helps more.
Typo tolerance is also a risk here: it turns Clotiazepam into Clonazepam and valerenic acid
into valeric acid.

## What moving would cost

- **The grouping needs every matching row.** Groups, suggested translation and counts per
  domain are computed in Python on all of them: 9,807 for «نظام» alone, when OpenSearch
  returns at most 10,000 per query by default. It would have to be rewritten as
  aggregations, or read page by page.
- **A second store.** The dump stays the source and MariaDB keeps the dictionaries and
  domains, so a release gets one more step that can fail or lag behind.
- **Nothing to run locally or in CI** without an OpenSearch container.
- **The isolation above**: another tool's mistake can empty the index.

## The release process

OpenSearch would not fix either of its two weak points, which were measured on the way:

- **The repository grows by the whole dump at every refresh**, about 35 MB each time: a
  gzipped file has no useful diff. 83 versions make up nearly all of its 2.6 GB. A way
  out: commit the arabterm revision to import, and download the dump at the deploy.
- **Searches wait during an import**, because the dump locks `term` while it fills it. All
  ten searches that took over 15 s in those 30 days fell within an import. A way out: fill
  other tables, then swap them with `RENAME TABLE`.

## When to look at it again

- The data grows several times over, or searches become slow.
- We want something MariaDB cannot do: ranking by context, suggestions while typing on
  descriptions, search by meaning.
- Each tool can write only to its own indexes (T348943).
