#!/usr/bin/env python3
"""Keyword map: which page owns which search, from query x page rows.

  keyword_map.py ROWS.csv [--pages PAGES.jsonl] [--min-impr 10] [--top 15] [--json]
  keyword_map.py --self-test

ROWS.csv has columns query,page,clicks,impressions,ctr,position (gsc_fetch.py
output). PAGES.jsonl has one JSON object per line: url, title, and optional
published_at. It is optional and adds titles, retitle hints and pages
with no search presence.

Sections:
  owners    each page's primary query (most impressions) and its top queries
  cannibal  queries where 2+ pages each draw >= 20% of the impressions, unless
            one page at position <= 2.5 already takes >= 85% of the clicks
  striking  query/page pairs at position 8-20, by impressions (page 2 to page 1)
  long      queries of 6+ words (how people phrase things to AI search), any position
  retitle   pages whose title shares no content word with their primary query
  absent    live pages with no impressions at all in the window
"""
import argparse, collections, csv, json, re, sys
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import urlsplit

STOP = set("a an and are as at be by for from how i in is it of on or the to vs what when "
           "why with your you do does can my we our this that".split())


def path_of(url):
    p = urlsplit(url).path if "://" in url else url
    return p.rstrip("/") or "/"


def make_keyer(urls):
    """Page key: the path for the property's main host, host+path for any other
    host, so an sc-domain property's docs.example.com/ and example.com/ stay apart."""
    hosts = collections.Counter(urlsplit(u).netloc.lower().removeprefix("www.") for u in urls if "://" in u)
    main = hosts.most_common(1)[0][0] if hosts else ""
    def key(u):
        host = urlsplit(u).netloc.lower().removeprefix("www.") if "://" in u else main
        return path_of(u) if host == main else host + path_of(u)
    return key


def words(s):
    return {w for w in re.findall(r"\w+", s.lower()) if w not in STOP and (len(w) > 1 or not w.isascii())}


def merge(rows):
    """Sum rows sharing (query, page); position is impression-weighted.
    GSC reports #fragment URLs (TOC anchors) as separate pages, and path_of folds them."""
    acc = {}
    for r in rows:
        k = (r["query"], r["page"])
        a = acc.setdefault(k, {"query": r["query"], "page": r["page"], "clicks": 0, "impr": 0, "_w": 0.0})
        a["clicks"] += r["clicks"]; a["impr"] += r["impr"]; a["_w"] += r["pos"] * r["impr"]
    return [dict(a, pos=a["_w"] / a["impr"] if a["impr"] else 0.0) for a in acc.values()]


def load_rows(path):
    raw = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    key = make_keyer([r["page"] for r in raw])
    out = []
    for r in raw:
        out.append({"query": r["query"], "page": key(r["page"]),
                    "clicks": int(float(r["clicks"])), "impr": int(float(r["impressions"])),
                    "pos": float(r["position"])})
    return merge(out)


def load_page_totals(path):
    """dims=page export: impressions per page, including anonymized queries."""
    raw = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    key = make_keyer([r["page"] for r in raw])
    tot = defaultdict(int)
    for r in raw:
        tot[key(r["page"])] += int(float(r["impressions"]))
    return tot


def build(rows, pages=None, min_impr=10, top=15, now=None, page_totals=None):
    now = now or datetime.now(timezone.utc).isoformat()
    by_page, by_query = defaultdict(list), defaultdict(list)
    for r in rows:
        by_page[r["page"]].append(r)
        by_query[r["query"]].append(r)
    owners = []
    for page, rs in by_page.items():
        rs.sort(key=lambda r: -r["impr"])
        owners.append({"page": page, "impr": sum(r["impr"] for r in rs),
                       "clicks": sum(r["clicks"] for r in rs), "primary": rs[0]["query"],
                       "top": [(r["query"], r["impr"], round(r["pos"], 1)) for r in rs[:5]]})
    owners.sort(key=lambda o: -o["impr"])
    cannibal = []
    for q, rs in by_query.items():
        total = sum(r["impr"] for r in rs)
        big = [r for r in rs if r["impr"] >= max(min_impr, 0.2 * total)]
        clicks = sum(r["clicks"] for r in rs)
        settled = clicks and any(r["pos"] <= 2.5 and r["clicks"] >= 0.85 * clicks for r in rs)
        if len(big) >= 2 and not settled:
            cannibal.append({"query": q, "impr": total,
                             "pages": sorted(((r["page"], r["impr"], round(r["pos"], 1)) for r in big),
                                             key=lambda x: -x[1])})
    cannibal.sort(key=lambda c: -c["impr"])
    striking = sorted(({"query": r["query"], "page": r["page"], "impr": r["impr"],
                        "pos": round(r["pos"], 1)} for r in rows
                       if 8 <= r["pos"] <= 20 and r["impr"] >= min_impr), key=lambda s: -s["impr"])
    long_q = sorted(({"query": r["query"], "page": r["page"], "impr": r["impr"],
                      "pos": round(r["pos"], 1)} for r in rows
                     if len(r["query"].split()) >= 6 and r["impr"] >= min_impr), key=lambda s: -s["impr"])
    retitle, absent = [], []
    if pages:
        live = {path_of(p["url"]): p for p in pages
                if not p.get("published_at") or p["published_at"] <= now}
        for o in owners:
            p = live.get(o["page"])
            qw = words(o["primary"])
            if p and p.get("title") and o["impr"] >= min_impr and qw and not (qw & words(p["title"])):
                retitle.append({"page": o["page"], "title": p["title"], "primary": o["primary"], "impr": o["impr"]})
        seen = page_totals if page_totals is not None else by_page
        absent = sorted(u for u in live if not seen.get(u))
    return {"owners": owners[:top], "cannibal": cannibal[:top], "striking": striking[:top], "long": long_q[:top],
            "retitle": retitle[:top], "absent": absent, "pages_with_impressions": len(by_page),
            "absent_basis": "page totals" if page_totals is not None else "query rows only (anonymized queries hidden)",
            "queries": len(by_query)}


def report(m):
    L = [f"# Keyword map: {m['pages_with_impressions']} pages with impressions, {m['queries']} queries", ""]
    L += ["## Owners (page: primary query; top queries as impressions@position)"]
    for o in m["owners"]:
        tops = "; ".join(f"{q} {i}@{p}" for q, i, p in o["top"])
        L.append(f"- {o['page']} ({o['impr']} impr, {o['clicks']} clicks): **{o['primary']}**. {tops}")
    L += ["", "## Cannibalization (2+ pages share a query)"]
    L += [f"- \"{c['query']}\" ({c['impr']}): " + ", ".join(f"{p} {i}@{pos}" for p, i, pos in c["pages"])
          for c in m["cannibal"]] or ["- none"]
    L += ["", "## Striking distance (position 8-20)"]
    L += [f"- \"{s['query']}\" -> {s['page']}: {s['impr']} impr @ {s['pos']}" for s in m["striking"]] or ["- none"]
    L += ["", "## Long queries (6+ words: answer these in a heading and its first sentence)"]
    L += [f"- \"{s['query']}\" -> {s['page']}: {s['impr']} impr @ {s['pos']}" for s in m["long"]] or ["- none"]
    if m["retitle"] or m["absent"]:
        L += ["", "## Retitle candidates (title shares no word with the primary query)"]
        L += [f"- {r['page']}: \"{r['title']}\" vs \"{r['primary']}\" ({r['impr']})" for r in m["retitle"]] or ["- none"]
        L += ["", f"## No search presence ({len(m['absent'])} live pages; basis: {m['absent_basis']})"]
        L += [f"- {a}" for a in m["absent"][:40]]
    return "\n".join(L)


def self_test():
    rows = [
        {"query": "vciso cost", "page": "/tools/vciso-cost", "clicks": 3, "impr": 300, "pos": 12.0},
        {"query": "vciso cost", "page": "/blog/vciso-math", "clicks": 1, "impr": 150, "pos": 18.0},
        {"query": "vciso cost", "page": "/blog/other", "clicks": 0, "impr": 5, "pos": 50.0},
        {"query": "omarchy m1", "page": "/blog/omarchy-m1", "clicks": 20, "impr": 900, "pos": 4.0},
        {"query": "asahi omarchy", "page": "/blog/omarchy-m1", "clicks": 2, "impr": 100, "pos": 9.0},
    ]
    pages = [{"url": "/blog/omarchy-m1", "title": "Omarchy on an M1 MacBook", "published_at": "2026-01-01"},
             {"url": "/blog/vciso-math", "title": "Fractional security math", "published_at": "2026-01-01"},
             {"url": "/blog/quiet", "title": "Quiet post", "published_at": "2026-01-01"},
             {"url": "/blog/future", "title": "Later", "published_at": "2099-01-01"}]
    m = build(rows, pages, min_impr=10, now="2026-11-27")
    assert m["owners"][0]["page"] == "/blog/omarchy-m1" and m["owners"][0]["primary"] == "omarchy m1"
    assert len(m["cannibal"]) == 1 and [p for p, _, _ in m["cannibal"][0]["pages"]] == ["/tools/vciso-cost", "/blog/vciso-math"]
    assert {s["query"] for s in m["striking"]} == {"vciso cost", "asahi omarchy"}
    assert [r["page"] for r in m["retitle"]] == ["/blog/vciso-math"], m["retitle"]
    assert m["absent"] == ["/blog/quiet"], m["absent"]  # scheduled /blog/future excluded
    assert path_of("https://x.com/blog/a/") == "/blog/a" and path_of("https://x.com/") == "/"
    mg = merge([{"query": "q", "page": "/a", "clicks": 1, "impr": 100, "pos": 10.0},
                {"query": "q", "page": "/a", "clicks": 0, "impr": 300, "pos": 6.0}])
    assert len(mg) == 1 and mg[0]["impr"] == 400 and abs(mg[0]["pos"] - 7.0) < 1e-9
    m2 = build(rows, pages, min_impr=10, now="2026-11-27", page_totals={"/blog/quiet": 40})
    assert m2["absent"] == ["/blog/omarchy-m1", "/blog/vciso-math"], m2["absent"]  # totals decide, not query rows
    k = make_keyer(["https://ex.com/a", "https://ex.com/b", "https://docs.ex.com/"])
    assert k("https://ex.com/a") == "/a" and k("https://www.ex.com/") == "/" and k("https://docs.ex.com/") == "docs.ex.com/"
    assert words("東京 ラーメン") and not (words("postgres max_connections") & words("Your Connection Limit"))
    m3 = build([{"query": "東京 ラーメン", "page": "/r", "clicks": 0, "impr": 50, "pos": 5.0}],
               [{"url": "/r", "title": "東京 ラーメン ガイド", "published_at": "2026-01-01"}], now="2026-11-27")
    assert m3["retitle"] == [], m3["retitle"]
    pair = lambda c, pos: [{"query": "how much does a vciso cost per month", "page": "/a", "clicks": c, "impr": 100, "pos": pos},
                           {"query": "how much does a vciso cost per month", "page": "/b", "clicks": 1, "impr": 90, "pos": 7.0}]
    assert build(pair(19, 1.5))["cannibal"] == []            # one page already won the query
    assert len(build(pair(19, 3.0))["cannibal"]) == 1 and len(build(pair(2, 1.5))["cannibal"]) == 1
    assert len(build(pair(2, 1.5))["long"]) == 2 and m["long"] == []
    assert "Long queries" in report(m)
    print("keyword_map --self-test: ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?")
    ap.add_argument("--pages")
    ap.add_argument("--page-totals", help="CSV from gsc_fetch.py --dims page")
    ap.add_argument("--min-impr", type=int, default=10)
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.rows:
        ap.error("ROWS.csv required")
    pages = [json.loads(l) for l in open(a.pages, encoding="utf-8") if l.strip()] if a.pages else None
    totals = load_page_totals(a.page_totals) if a.page_totals else None
    m = build(load_rows(a.rows), pages, a.min_impr, a.top, page_totals=totals)
    print(json.dumps(m, indent=2) if a.json else report(m))


if __name__ == "__main__":
    main()
