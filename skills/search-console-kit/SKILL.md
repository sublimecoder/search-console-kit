---
name: search-console-kit
description: SEO analysis of the user's own website from their Google Search Console data, run locally on their own free API key. Builds a keyword map (which page owns which search, pages competing for one query, queries at positions 8-20, titles that miss their main query), checks index coverage for every sitemap URL, compares the last 28 days with the 28 before, and watches for rising searches in their niche. Use when the user asks what their site ranks for, why traffic dropped, which pages to fix, which posts Google isn't indexing, or what to write next.
license: MIT
metadata:
  author: Jared Smith
  version: "1.0"
---

# Search Console kit

You run five small Python scripts against the user's own Search Console property and turn their output into a short, evidence-backed list of fixes. The scripts are standard library only (Python 3.9+) and live in `scripts/` next to this file. `gsc_fetch.py` signs its Google login with the `openssl` command (macOS and Linux have it; on Windows it ships with Git for Windows).

## Rules that override everything else

- **Never print, paste, summarize or upload the key file.** Refer to it only by path. If a command's output would show it, don't run that command.
- **Read-only.** The key needs only the `webmasters.readonly` scope. Never edit, deploy or request indexing on the user's behalf. "Request indexing" is a button the user clicks in Search Console.
- **Never invent a number.** Every figure you report comes from a script's output in this session. No industry CTR curves, no traffic estimates, no ranking promises.
- **Check before you blame a page.** Before proposing a retitle or calling something a ranking drop, pull the page's daily chart (`--dims date --contains page=/path`). Also check whether every query on the topic fell, not just this page. A launch spike or a drop in demand looks like a ranking change in a 90-day total.

## One-time setup (the user does steps 1-4; you verify step 5)

1. In Google Cloud Console, create a project and enable the **Google Search Console API**.
2. Under IAM, go to **Service Accounts** and create one with no roles. Under **Keys**, add a JSON key.
3. Save it outside every repository with owner-only permissions, e.g. `~/.config/gsc/service-account.json` with mode 600.
4. In Search Console, open the property, go to **Settings → Users and permissions**, and add the key's `client_email` as **Restricted**. You may print the email; it isn't secret:
   `python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.config/gsc/service-account.json')))['client_email'])"`
5. Verify with a 7-day pull. A domain property is `sc-domain:example.com`; a URL-prefix property is `https://example.com/`. Try both if unsure.
   `python3 scripts/gsc_fetch.py --site sc-domain:example.com --key ~/.config/gsc/service-account.json --days 7 | head`
   - A **403 "does not have sufficient permission"** means step 4 isn't done yet, or the property format is wrong. Access can take a few minutes to start working.
   - Run `python3 scripts/<name>.py --self-test` on each script to confirm the install.

## The analyses

Use a scratch folder outside the user's repo for CSVs (e.g. `~/.cache/search-console-kit/`). The data is theirs and doesn't belong in git.

**Keyword map** (which page owns which search):
```
python3 scripts/gsc_fetch.py --site SITE --key KEY --days 90 > rows.csv
python3 scripts/gsc_fetch.py --site SITE --key KEY --days 90 --dims page > pages.csv
python3 scripts/keyword_map.py rows.csv --page-totals pages.csv [--pages pages.jsonl]
```
It reports owners, competing pages, striking distance (positions 8-20), long queries (6+ words), retitle candidates and pages with no impressions. `pages.jsonl` (one JSON object per page: `url`, `title`, and optional `published_at`) adds titles; build it from the site's sitemap, content files or CMS export if you can.

**Index coverage** (resumable; about 7 seconds per URL; quota is about 2,000 per day):
```
python3 scripts/gsc_inspect.py --site SITE --key KEY --sitemap https://example.com/sitemap.xml --out inspect.jsonl
```
"Crawled - currently not indexed" on a real post is the finding that matters: Google read it and passed. Check how many internal links point to it and which sibling post it overlaps, then propose improve, merge or link. Unindexed paginated and tag pages are normal.

**Monthly movers** (last 28 days vs the 28 before; the first run records a baseline):
```
python3 scripts/gsc_watch.py --site SITE --key KEY --state gscwatch-state.json --name example.com
```

**Rising searches** (no key needed: Google autocomplete plus Hacker News; weekly is enough):
```
python3 scripts/trend_watch.py seeds.json --state trend-state.json
```
`seeds.json` is `{"seeds": ["topic one", "topic two"], "modifiers": ["", " vs", " how to", " for", " not"]}`. Choose seeds with the user, from the niche their impressions come from.

## What to hand back

A short report with the fixes ranked by evidence: the page, the query, the numbers from the output, and the smallest change. Typical fixes:
- a retitle or meta rewrite for striking-distance pages whose title misses the main query
- internal links into "crawled, not indexed" pages
- merging two pages that compete for one query
- a post for a rising search the site already has standing on
- for a page that held its position but lost clicks: search its top queries and see what Google now shows above it before changing the page

Say what you didn't check. Change nothing on the site without the user's go-ahead.
