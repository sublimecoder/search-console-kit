#!/usr/bin/env python3
"""Monthly Search Console watch: what moved, what's newly close, what now competes.

  gsc_watch.py --site sc-domain:example.com --key KEY.json --state STATE.json [--json]
  gsc_watch.py --self-test

Compares the last 28 days with the 28 before (Search Console data lags about
3 days, so the window ends 3 days ago). Reports:
  moves     pages whose impressions moved 50%+ (with 100+ in either window) or by
            1,000+ in absolute terms; pages new this window are listed separately
  striking  query/page pairs at position 8-20 with 20+ impressions that the
            previous run hadn't seen (state file), i.e. newly close to page 1
  breakout  queries absent last window with 50+ impressions now, or up 3x to 75+,
            at any position. Google hides rare queries, so "absent" can mean rare
  cannibal  queries where 2+ pages each draw 20%+ of impressions (keyword_map)
  drops     pages whose average position held (within 1.0) while clicks and CTR
            both fell 30%+ (10+ clicks before): often Google's AI answer at the
            top of the results taking the clicks; lost demand shows in moves
  totals    site impressions and clicks, both windows
The first run records striking pairs as a baseline and reports none of them
as new. The last line is a one-line summary for a notifier.
"""
import argparse, datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gsc_fetch as g
import keyword_map as km


def pull(site, tok, start, end, dims):
    return list(g.rows(site, tok, start.isoformat(), end.isoformat(), dims))


def to_rows(api_rows):
    key = km.make_keyer([r["keys"][1] for r in api_rows])
    return km.merge([{"query": r["keys"][0], "page": key(r["keys"][1]), "clicks": int(r.get("clicks", 0)),
                      "impr": int(r.get("impressions", 0)), "pos": float(r.get("position", 0))} for r in api_rows])


def page_totals(api_rows):
    key = km.make_keyer([r["keys"][0] for r in api_rows])
    t = {}  # page -> [impressions, clicks, position x impressions]
    for r in api_rows:
        p = key(r["keys"][0]); a = t.setdefault(p, [0, 0, 0.0]); i = int(r.get("impressions", 0))
        a[0] += i; a[1] += int(r.get("clicks", 0)); a[2] += i * float(r.get("position", 0))
    return t


def moves(cur, prev, min_impr=100, ratio=0.5, big=1000):
    """(moved, new): moved = existing pages past the ratio or absolute bar;
    new = pages with no impressions last window and min_impr+ now."""
    moved, new = [], []
    for p in set(cur) | set(prev):
        c, b = cur.get(p, [0, 0])[0], prev.get(p, [0, 0])[0]
        if max(c, b) < min_impr: continue
        if b == 0: new.append({"page": p, "prev": 0, "cur": c, "delta": c}); continue
        if abs(c - b) / b >= ratio or abs(c - b) >= big:
            moved.append({"page": p, "prev": b, "cur": c, "delta": c - b})
    return sorted(moved, key=lambda m: m["delta"]), sorted(new, key=lambda m: -m["cur"])


def click_drops(cur, prev, min_clicks=10, fall=0.3, held=1.0):
    """Pages whose position held within `held` while clicks and CTR both fell by
    `fall`+. Requiring the CTR drop keeps out lost demand (fewer impressions)."""
    out = []
    for p, (bi, bc, bw) in prev.items():
        ci, cc, cw = (cur.get(p, []) + [0, 0, 0.0])[:3]
        if bc < min_clicks or not ci: continue  # gone entirely: that is a move
        bpos, cpos = bw / bi, cw / ci
        if abs(cpos - bpos) <= held and cc <= (1 - fall) * bc and cc / ci <= (1 - fall) * bc / bi:
            out.append({"page": p, "prev_clicks": bc, "cur_clicks": cc, "prev_ctr": bc / bi, "cur_ctr": cc / ci,
                        "prev_pos": round(bpos, 1), "cur_pos": round(cpos, 1)})
    return sorted(out, key=lambda d: d["cur_clicks"] - d["prev_clicks"])


def new_striking(rows, state, min_impr=20):
    seen = set(state.get("striking", []))
    first = "striking" not in state
    now = [r for r in rows if 8 <= r["pos"] <= 20 and r["impr"] >= min_impr]
    keys = [f'{r["query"]}\t{r["page"]}' for r in now]
    fresh = [] if first else [r for r, k in zip(now, keys) if k not in seen]
    state["striking"] = sorted(set(keys))  # this run only: "new" means absent last run
    return sorted(fresh, key=lambda r: -r["impr"]), first


def breakouts(cur, prev, rows, new_min=50, spike_min=75, times=3):
    """Queries new this window or up `times`x, with the page drawing most of each."""
    top = {}
    for r in rows:
        if r["query"] not in top or r["impr"] > top[r["query"]]["impr"]: top[r["query"]] = r
    out = []
    for q, (c, _, w) in cur.items():
        b = prev.get(q, [0])[0]
        if (b == 0 and c >= new_min) or (b and c >= spike_min and c >= times * b):
            out.append({"query": q, "prev": b, "cur": c, "pos": round(w / c, 1), "page": top.get(q, {}).get("page", "")})
    return sorted(out, key=lambda x: x["prev"] - x["cur"])


def query_totals(api_rows):
    return {r["keys"][0]: [int(r.get("impressions", 0)), int(r.get("clicks", 0)),
                           int(r.get("impressions", 0)) * float(r.get("position", 0))] for r in api_rows}


def run(site, tok, state, end=None):
    end = end or dt.date.today() - dt.timedelta(days=3)
    c0, c1 = end - dt.timedelta(days=27), end
    p0, p1 = end - dt.timedelta(days=55), end - dt.timedelta(days=28)
    cur_pages, prev_pages = page_totals(pull(site, tok, c0, c1, ["page"])), page_totals(pull(site, tok, p0, p1, ["page"]))
    rows = to_rows(pull(site, tok, c0, c1, ["query", "page"]))
    fresh, baseline = new_striking(rows, state)
    brk = breakouts(query_totals(pull(site, tok, c0, c1, ["query"])), query_totals(pull(site, tok, p0, p1, ["query"])), rows)
    cannibal = km.build(rows, min_impr=20, top=10)["cannibal"]
    tot = lambda t: (sum(v[0] for v in t.values()), sum(v[1] for v in t.values()))
    state["last_run"] = end.isoformat()
    return {"window": f"{c0}..{c1} vs {p0}..{p1}", "totals": {"cur": tot(cur_pages), "prev": tot(prev_pages)},
            "moves": moves(cur_pages, prev_pages)[0], "new_pages": moves(cur_pages, prev_pages)[1], "striking_new": fresh[:15], "baseline": baseline, "cannibal": cannibal, "breakouts": brk,
            "click_drops": click_drops(cur_pages, prev_pages)}


def report(r, name):
    (ci, cc), (pi, pc) = r["totals"]["cur"], r["totals"]["prev"]
    L = [f"# GSC watch: {name} ({r['window']})", f"Impressions {pi} -> {ci}, clicks {pc} -> {cc}", "", "## Pages moved 50%+ (100+ impressions)"]
    L += [f"- {m['page']}: {m['prev']} -> {m['cur']} ({m['delta']:+d})" for m in r["moves"]] or ["- none"]
    L += ["", f"## New pages with 100+ impressions ({len(r.get('new_pages', []))})"]
    L += [f"- {m['page']}: {m['cur']}" for m in r.get("new_pages", [])[:10]] or ["- none"]
    L += ["", "## Newly at positions 8-20 (20+ impressions)" + (" (baseline run, none reported)" if r["baseline"] else "")]
    L += [f"- \"{s['query']}\" -> {s['page']}: {s['impr']} @ {s['pos']:.1f}" for s in r["striking_new"]] or ["- none"]
    brk = r.get("breakouts", [])
    L += ["", f"## Breakout queries ({len(brk)}): new with 50+ impressions, or up 3x to 75+"]
    L += [f"- \"{b['query']}\" -> {b['page'] or 'page unknown'}: {b['prev']} -> {b['cur']} @ {b['pos']}" for b in brk[:15]] or ["- none"]
    L += ["", "## Competing pages"]
    L += [f"- \"{c['query']}\": " + ", ".join(f"{p} {i}@{pos}" for p, i, pos in c["pages"]) for c in r["cannibal"]] or ["- none"]
    drops = r.get("click_drops", [])
    L += ["", "## Position held, clicks and CTR fell 30%+ (10+ clicks before; check for an AI answer on its queries)"]
    L += [f"- {d['page']}: clicks {d['prev_clicks']} -> {d['cur_clicks']}, CTR {100 * d['prev_ctr']:.1f}% -> {100 * d['cur_ctr']:.1f}%, "
          f"position {d['prev_pos']} -> {d['cur_pos']}" for d in drops] or ["- none"]
    big = [m for m in r["moves"] if abs(m["delta"]) >= 300]
    L += ["", f"gsc watch: {len(r['moves'])} page move(s) ({len(big)} of 300+), {len(r.get('new_pages', []))} new page(s), {len(r['striking_new'])} new near-page-1, {len(brk)} breakout, {len(r['cannibal'])} competing, {len(drops)} click drop(s) at held position; clicks {pc} -> {cc}"]
    return "\n".join(L)


def self_test():
    mv, nw = moves({"/a": [300, 1], "/b": [90, 0], "/c": [0, 0], "/m1": [10979, 0], "/n": [400, 2]},
                   {"/a": [100, 0], "/b": [40, 0], "/c": [500, 9], "/m1": [17853, 0]})
    assert [m["page"] for m in mv] == ["/m1", "/c", "/a"], mv  # -38% but -6,874 absolute is flagged
    assert nw == [{"page": "/n", "prev": 0, "cur": 400, "delta": 400}]
    st = {}
    r1 = [{"query": "q1", "page": "/a", "pos": 9.0, "impr": 50, "clicks": 0}]
    fresh, base = new_striking(r1, st); assert fresh == [] and base and st["striking"] == ["q1\t/a"]
    r2 = r1 + [{"query": "q2", "page": "/b", "pos": 12.0, "impr": 30, "clicks": 0},
               {"query": "q3", "page": "/b", "pos": 4.0, "impr": 99, "clicks": 0}]
    fresh, base = new_striking(r2, st); assert [f["query"] for f in fresh] == ["q2"] and not base
    fresh, _ = new_striking([], st); assert fresh == [] and st["striking"] == []   # q1, q2 dropped out
    fresh, _ = new_striking(r2, st); assert sorted(f["query"] for f in fresh) == ["q1", "q2"]  # back: new again
    prev = {"/held": [1000, 40, 4200.0], "/demand": [1000, 40, 4000.0], "/moved": [1000, 40, 4000.0],
            "/few": [1000, 9, 4000.0], "/gone": [1000, 40, 4000.0]}
    cur = {"/held": [1000, 20, 4500.0],    # 4.2 -> 4.5, CTR 4% -> 2%: flagged
           "/demand": [500, 20, 2000.0],   # impressions halved, CTR flat: lost demand, not flagged
           "/moved": [1000, 20, 6500.0],   # 4.0 -> 6.5: rank fell, not flagged
           "/few": [1000, 2, 4000.0]}      # under 10 clicks before; /gone has no impressions now
    d = click_drops(cur, prev)
    assert [x["page"] for x in d] == ["/held"] and (d[0]["prev_pos"], d[0]["cur_pos"]) == (4.2, 4.5), d
    assert click_drops({"/a": [100, 7, 300.0]}, {"/a": [100, 10, 300.0]})[0]["cur_clicks"] == 7  # exactly -30%
    b = breakouts({"new": [50, 0, 1500.0], "rare": [49, 0, 98.0], "x3": [75, 1, 300.0], "x2": [90, 0, 90.0], "low": [74, 0, 74.0]},
                  {"x3": [25, 0, 0.0], "x2": [31, 0, 0.0], "low": [2, 0, 0.0], "gone": [500, 9, 0.0]},
                  [{"query": "x3", "page": "/a", "impr": 5}, {"query": "x3", "page": "/b", "impr": 70}])
    assert [(x["query"], x["page"], x["pos"]) for x in b] == [("new", "", 30.0), ("x3", "/b", 4.0)], b
    pt = page_totals([{"keys": ["https://x.com/a"], "impressions": 30, "clicks": 1, "position": 2.0},
                      {"keys": ["https://x.com/a#h"], "impressions": 10, "clicks": 0, "position": 6.0}])
    v = next(iter(pt.values())); assert v[:2] == [40, 1] and v[2] / v[0] == 3.0, pt  # impression-weighted
    rep = report({"window": "w", "totals": {"cur": (10, 1), "prev": (5, 0)}, "moves": [], "new_pages": [], "striking_new": fresh, "baseline": False, "cannibal": []}, "x")
    assert rep.splitlines()[-1].startswith("gsc watch: 0 page move(s)")
    print("gsc_watch --self-test: ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site"); ap.add_argument("--key"); ap.add_argument("--state"); ap.add_argument("--name", default="")
    ap.add_argument("--json", action="store_true"); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test: return self_test()
    if not (a.site and a.key and a.state): ap.error("--site, --key and --state are required")
    state = json.load(open(a.state)) if os.path.exists(a.state) else {}
    r = run(a.site, g.token(json.load(open(os.path.expanduser(a.key)))), state)
    tmp = a.state + ".tmp"; json.dump(state, open(tmp, "w")); os.replace(tmp, a.state)
    print(json.dumps(r, indent=2, default=str) if a.json else report(r, a.name or a.site))


if __name__ == "__main__":
    main()
