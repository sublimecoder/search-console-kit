#!/usr/bin/env python3
"""Index coverage for every URL in a sitemap, via the URL Inspection API.

  gsc_inspect.py --site sc-domain:example.com --key KEY.json --sitemap URL --out results.jsonl [--limit N]
  gsc_inspect.py --summary results.jsonl
  gsc_inspect.py --self-test

Search Console's coverage report isn't in the API, so this inspects each sitemap
URL and records Google's verdict: "Submitted and indexed", "Crawled - currently
not indexed", "Discovered - currently not indexed", and so on. One JSON line per
URL is written as it goes, so a stopped run resumes where it left off: URLs
already in --out are skipped. Google allows about 2,000 inspections per property
per day, and each takes a few seconds, so a 300-URL site needs about 30 minutes.
"""
import argparse, collections, gzip, html, json, os, re, sys, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gsc_fetch as g

ENDPOINT = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"


def parse_locs(xml):
    """<loc> values, CDATA-unwrapped and XML-unescaped."""
    out = []
    for raw in re.findall(r"<loc>(.*?)</loc>", xml, re.S):
        raw = raw.strip()
        if raw.startswith("<![CDATA[") and raw.endswith("]]>"): raw = raw[9:-3].strip()
        out.append(html.unescape(raw))
    return out


def sitemap_urls(url, depth=0):
    body = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "search-console-kit"}), timeout=30).read()
    if body[:2] == b"\x1f\x8b": body = gzip.decompress(body)
    xml = body.decode("utf-8", "replace")
    locs = parse_locs(xml)
    if "<sitemapindex" in xml:
        if depth >= 1:  # follow an index one level down only; deeper nesting is skipped, not inspected
            print(f"skipping nested sitemap index {url}", file=sys.stderr); return []
        return [u for child in locs for u in sitemap_urls(child, depth + 1)]
    return locs


def inspect(site, tok, url):
    body = json.dumps({"inspectionUrl": url, "siteUrl": site}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=60))
    ir = r.get("inspectionResult", {}).get("indexStatusResult", {})
    return {"verdict": ir.get("verdict"), "coverage": ir.get("coverageState"), "lastCrawl": (ir.get("lastCrawlTime") or "")[:10],
            "googleCanonical": ir.get("googleCanonical"), "userCanonical": ir.get("userCanonical")}


def summarize(records):
    records = list({r["url"]: r for r in records}.values())  # a resumed run's later record wins
    by = collections.Counter(r.get("coverage") or f"error {r.get('error')}" for r in records)
    lines = [f"Inspected {len(records)} URLs"] + [f"  {n:5}  {k}" for k, n in by.most_common()]
    for k in [k for k in by if k != "Submitted and indexed"]:
        lines.append(f"-- {k}:")
        lines += [f"     {r['url']}  {r.get('lastCrawl', '')}" for r in records if (r.get("coverage") or f"error {r.get('error')}") == k][:40]
    diff = [r for r in records if r.get("googleCanonical") and r.get("userCanonical") and r["googleCanonical"].rstrip("/") != r["userCanonical"].rstrip("/")]
    if diff:
        lines.append("-- Google picked a different canonical:")
        lines += [f"     {r['url']} -> {r['googleCanonical']}" for r in diff[:20]]
    return "\n".join(lines)


def run(site, key_path, sitemap, out, limit=None):
    done = set()
    if os.path.exists(out):
        done = {r["url"] for r in (json.loads(l) for l in open(out) if l.strip()) if "error" not in r}  # errors retry
    key = json.load(open(os.path.expanduser(key_path)))
    tok, tok_at = g.token(key), time.time()
    urls = sitemap_urls(sitemap)
    if not urls: sys.exit(f"No URLs found in {sitemap}. Check the sitemap URL.")
    todo = [u for u in urls if u not in done][:limit]
    with open(out, "a") as f:
        for u in todo:
            if time.time() - tok_at > 3000:
                tok, tok_at = g.token(key), time.time()
            rec = {"url": u}
            for attempt in range(3):
                try:
                    rec.update(inspect(site, tok, u)); break
                except urllib.error.HTTPError as e:
                    if e.code == 429 and attempt < 2:
                        time.sleep(15); continue
                    if e.code == 429:  # quota spent for today: stop instead of burning the rest of the list
                        print("Daily inspection quota reached. Rerun tomorrow to continue.", file=sys.stderr)
                        return len(done) + todo.index(u)
                    rec.update(error=e.code, message=e.read().decode()[:160]); break
                except Exception as e:  # network hiccup: record it, keep going
                    rec.update(error=type(e).__name__); break
            f.write(json.dumps(rec) + "\n"); f.flush()
            time.sleep(0.3)
    return len(done) + len(todo)


def self_test():
    recs = [{"url": "https://x.com/a", "coverage": "Submitted and indexed", "googleCanonical": "https://x.com/a", "userCanonical": "https://x.com/a/"},
            {"url": "https://x.com/b", "coverage": "Crawled - currently not indexed", "lastCrawl": "2026-11-12"},
            {"url": "https://x.com/c", "error": 403},
            {"url": "https://x.com/d", "coverage": "Submitted and indexed", "googleCanonical": "https://x.com/e", "userCanonical": "https://x.com/d"}]
    s = summarize(recs)
    assert "Inspected 4 URLs" in s and "Crawled - currently not indexed" in s and "https://x.com/b  2026-11-12" in s
    assert "error 403" in s and "https://x.com/d -> https://x.com/e" in s and "https://x.com/a ->" not in s, s
    assert summarize([{"url": "u", "error": 429}, {"url": "u", "coverage": "Submitted and indexed"}]).startswith("Inspected 1 URLs")
    locs = parse_locs("<urlset><url><loc> https://ex.com/p?a=1&amp;b=2 </loc></url><url><loc><![CDATA[https://ex.com/q]]></loc></url></urlset>")
    assert locs == ["https://ex.com/p?a=1&b=2", "https://ex.com/q"], locs
    print("gsc_inspect --self-test: ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site"); ap.add_argument("--key"); ap.add_argument("--sitemap"); ap.add_argument("--out", default="inspect.jsonl")
    ap.add_argument("--limit", type=int); ap.add_argument("--summary"); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test: return self_test()
    if a.summary:
        return print(summarize([json.loads(l) for l in open(a.summary) if l.strip()]))
    if not (a.site and a.key and a.sitemap): ap.error("--site, --key and --sitemap are required")
    n = run(a.site, a.key, a.sitemap, a.out, a.limit)
    print(summarize([json.loads(l) for l in open(a.out) if l.strip()]))
    print(f"\n{n} URLs in {a.out}. Rerun the same command to continue a stopped run.")


if __name__ == "__main__":
    main()
