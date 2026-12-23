# Search Console Kit

A free skill for your coding agent that reads your own Google Search Console data and tells you what to fix:
- which page owns which search
- which pages compete for the same query
- which queries sit just off page one
- which titles miss the search they rank for
- which posts Google read and decided not to index
- what moved since last month

It runs on your machine, on your own free API key, with five small Python scripts and no dependencies.

It won't make up numbers. Every figure in the report comes from your Search Console data in that run, and anything it couldn't check is said out loud.

## Install

**Claude Code**

```
claude plugin marketplace add sublimecoder/search-console-kit
claude plugin install search-console-kit@search-console-kit
```

**Codex, Cursor, Gemini CLI, GitHub Copilot CLI and other agents** (uses the [skills](https://skills.sh) CLI)

```
npx skills add sublimecoder/search-console-kit
```

**Or by hand:** clone this repo and run the scripts in `skills/search-console-kit/scripts/`. They need Python 3.9+ and the `openssl` command, which macOS and Linux include and Git for Windows ships.

## One-time setup: a read-only key

The Search Console UI export never says which search lands on which page, so the kit uses the API. You need a service account added to your property as a read-only user. It takes about ten minutes, once:

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and enable the **Google Search Console API**.
2. Under **IAM → Service Accounts**, create one with no roles, then **Keys → Add key → JSON**.
3. Save the file outside every repo, readable only by you:
   ```
   mkdir -p ~/.config/gsc && chmod 700 ~/.config/gsc
   mv ~/Downloads/<your-key>.json ~/.config/gsc/service-account.json
   chmod 600 ~/.config/gsc/service-account.json
   ```
4. In [Search Console](https://search.google.com/search-console), open your property, go to **Settings → Users and permissions → Add user**, and enter the key's `client_email` with permission **Restricted**.

Never paste the key into a chat. The skill refers to it only by path, and its scope is read-only.

## Run it

Ask your agent:

> Run search-console-kit on sc-domain:example.com and tell me what to fix.

It verifies the key, builds the keyword map, and checks index coverage for every URL in your sitemap. Then it hands back a short list of fixes tied to the numbers. [`examples/keyword-map-example.md`](examples/keyword-map-example.md) shows the map's shape on a made-up blog.

The pieces, if you'd rather run them yourself:

| Script | What it answers |
|---|---|
| `gsc_fetch.py` | Pulls query × page rows (or a page's daily chart with `--dims date --contains page=/path`). |
| `keyword_map.py` | Who owns each query, competing pages, positions 8-20, long queries, retitle candidates, pages nobody sees. |
| `gsc_inspect.py` | Index coverage for every sitemap URL. Resumable, because Google's inspection API is slow. |
| `gsc_watch.py` | The last 28 days vs the 28 before: pages that moved, new pages, queries newly near page one, breakout queries, and pages that held their position but lost clicks. |
| `trend_watch.py` | New Google autocomplete suggestions and Hacker News spikes for your topics. No key needed. |

Each one has `--self-test`.

## What it won't do

It's read-only. It never edits or deploys your site and never requests indexing for you; that's a button you click in Search Console. It contacts nothing except your own sitemap, Google's APIs, Google autocomplete and the Hacker News search API.

## Where it comes from

I built these scripts with Claude Code for my own site, [sublimecoding.com](https://sublimecoding.com), over two days. The first full run found:
- two posts Google had crawled and declined to index
- a live post that had a security claim backwards (the error strings people searched for led me to it)
- that my biggest page's drop the same month was falling demand, not a lost ranking. Every query on its topic fell together, while the rest of the site held steady.

If you want new posts by email, the signup is at [sublimecoding.com](https://sublimecoding.com/subscribe).

## License

MIT. See [LICENSE](LICENSE).
