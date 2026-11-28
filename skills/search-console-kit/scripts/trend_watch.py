#!/usr/bin/env python3
"""Rising-search watch: new autocomplete suggestions and Hacker News spikes.

  trend_watch.py SEEDS.json --state STATE.json [--json] [--no-hn]
  trend_watch.py --self-test

SEEDS.json is per site: {"seeds": ["claude code", ...], "modifiers": ["", " vs", ...]}.
Each run asks Google autocomplete for seed+modifier, 1 request per second, and
records the date each suggestion was first seen. A suggestion that wasn't there
last run is the earliest free sign that a search is rising. The first run only
records a baseline and reports nothing new.

For each seed it also counts Hacker News stories (exact phrase, Algolia
advancedSyntax) in the last 7 days against the 7 before. 2x or more, with at
least 5 stories, is a spike.

Exit 0 always. The last line is a one-line summary for a notifier.
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
from datetime import date

UA = {"User-Agent": "Mozilla/5.0 (trend-watch)"}


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def autocomplete(q):
    data = get_json("https://suggestqueries.google.com/complete/search?client=firefox&q="
                    + urllib.parse.quote(q))
    return [s.lower() for s in data[1]] if isinstance(data, list) and len(data) > 1 else []


def hn_count(seed, start, end):
    q = urllib.parse.urlencode({"query": f'"{seed}"', "tags": "story", "advancedSyntax": "true",
                                "numericFilters": f"created_at_i>{start},created_at_i<{end}",
                                "hitsPerPage": 0})
    return get_json("https://hn.algolia.com/api/v1/search_by_date?" + q).get("nbHits", 0)


def diff(state, seed_suggestions, today):
    """Record first-seen dates. Returns ({seed: [new suggestions]}, baseline?).
    The first run (empty state) is a baseline: it records and reports nothing."""
    seen = state.setdefault("seen", {})
    baseline = not seen
    new = {}
    for seed, sugs in seed_suggestions.items():
        for s in sugs:
            if s not in seen:
                seen[s] = today
                if not baseline:
                    new.setdefault(seed, []).append(s)
    return new, baseline


def spikes(hn):
    return {s: (w, p) for s, (w, p) in hn.items() if w >= 5 and w >= 2 * max(p, 1)}


def run(cfg, state, today, fetch=autocomplete, hn_fetch=hn_count, use_hn=True, now=None):
    mods = cfg.get("modifiers", [""])
    got = {}
    for seed in cfg["seeds"]:
        sugs = set()
        for m in mods:
            try:
                sugs.update(fetch(seed + m))
            except Exception as e:
                state.setdefault("errors", []).append(f"{today} {seed+m}: {type(e).__name__}")
            time.sleep(0 if fetch is not autocomplete else 1)
        got[seed] = sorted(sugs)
    new, baseline = diff(state, got, today)
    hn = {}
    if use_hn:
        t = int(now or time.time()); wk = 7 * 86400
        for seed in cfg["seeds"]:
            try:
                hn[seed] = (hn_fetch(seed, t - wk, t), hn_fetch(seed, t - 2 * wk, t - wk))
            except Exception as e:
                state.setdefault("errors", []).append(f"{today} hn {seed}: {type(e).__name__}")
    state["last_run"] = today
    state["errors"] = state.get("errors", [])[-20:]
    return {"new": new, "hn": hn, "spikes": spikes(hn),
            "baseline": len(state["seen"]) if baseline else None}


def report(r):
    L = []
    if r["new"]:
        L.append("## New autocomplete suggestions since last run")
        for seed, sugs in r["new"].items():
            L.append(f"- {seed}: " + "; ".join(sugs))
    if r["spikes"]:
        L.append("## Hacker News spikes (stories this week vs last)")
        L += [f"- \"{s}\": {w} vs {p}" for s, (w, p) in r["spikes"].items()]
    n = sum(len(v) for v in r["new"].values())
    summary = f"trend watch: {n} new suggestion(s), {len(r['spikes'])} HN spike(s)"
    if r.get("baseline"):
        summary = f"trend watch: baseline recorded ({r['baseline']} suggestions)"
    return "\n".join(L + [summary])


def self_test():
    cfg = {"seeds": ["claude code", "omarchy"], "modifiers": ["", " vs"]}
    week1 = {"claude code": ["claude code hooks"], "claude code vs": ["claude code vs codex"],
             "omarchy": ["omarchy"], "omarchy vs": []}
    week2 = dict(week1, **{"claude code vs": ["claude code vs codex", "claude code vs cursor 3"]})
    st, NOW = {}, 10**9
    r1 = run(cfg, st, "2026-11-27", fetch=lambda q: week1[q], use_hn=False)
    assert r1["new"] == {} and r1["baseline"] == 3, r1
    r2 = run(cfg, st, "2026-12-04", fetch=lambda q: week2[q],
             hn_fetch=lambda s, a, b: 12 if (s, a) == ("omarchy", NOW - 7 * 86400) else 3, now=NOW)
    assert r2["new"] == {"claude code": ["claude code vs cursor 3"]}, r2["new"]
    assert st["seen"]["claude code vs cursor 3"] == "2026-12-04"
    assert r2["spikes"] == {"omarchy": (12, 3)}, r2["spikes"]
    week3 = {"claude code": ["claude code hooks", "omarchy"], "claude code vs": [], "omarchy": ["omarchy"], "omarchy vs": []}
    assert run(cfg, {}, "d", fetch=lambda q: week3[q], use_hn=False)["baseline"] == 2  # shared suggestion counted once
    assert spikes({"a": (10, 4), "b": (4, 1), "c": (6, 3)}) == {"a": (10, 4), "c": (6, 3)}
    assert "1 new suggestion" in report(r2)
    print("trend_watch --self-test: ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("seeds", nargs="?")
    ap.add_argument("--state")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-hn", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not (a.seeds and a.state):
        ap.error("SEEDS.json and --state are required")
    cfg = json.load(open(a.seeds))
    state = json.load(open(a.state)) if os.path.exists(a.state) else {}
    r = run(cfg, state, date.today().isoformat(), use_hn=not a.no_hn)
    tmp = a.state + ".tmp"
    json.dump(state, open(tmp, "w"), indent=1, sort_keys=True)
    os.replace(tmp, a.state)
    print(json.dumps(r, indent=2) if a.json else report(r))


if __name__ == "__main__":
    main()
