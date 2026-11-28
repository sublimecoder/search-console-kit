#!/usr/bin/env python3
"""Search Console query x page rows via the API, as CSV.

The UI export lists queries and pages separately and never pairs them, so a
keyword map needs the API. Read-only: a service account added to the property
as a Restricted user, scope webmasters.readonly. Standard library only. The
RS256 JWT is signed with the `openssl` binary, so no crypto package is needed.

  gsc_fetch.py --site sc-domain:example.com --key KEY.json [--days 90]
               [--end YYYY-MM-DD] [--dims query,page] [--contains DIM=TEXT ...] > rows.csv
  gsc_fetch.py --self-test

KEY.json is the service account's JSON key. Keep it outside every repo,
mode 0600 (e.g. ~/.config/gsc/service-account.json). It is never printed.
Output columns: the dims, then clicks, impressions, ctr, position.
--end defaults to 3 days ago (Search Console data lags about 2 days).
--contains filters rows, e.g. `--dims date --contains page=/blog/my-post` gives a
page's daily chart (check it before retitling: a launch spike or a demand drop
looks like a ranking change in a 90-day total). Repeat it to AND filters.
"""
import argparse, base64, csv, datetime as dt, json, os, subprocess, sys
import tempfile, time, urllib.error, urllib.parse, urllib.request

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
API = "https://www.googleapis.com/webmasters/v3/sites/{}/searchAnalytics/query"
PAGE = 25000


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt_unsigned(email, token_uri, now):
    head = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = {"iss": email, "scope": SCOPE, "aud": token_uri, "iat": now, "exp": now + 3600}
    return head + "." + b64url(json.dumps(claims).encode())


def openssl_sign(pem, data):
    # The key touches disk only inside a 0700 temp dir, as a 0600 file, for one call.
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "k.pem")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(pem)
        out = subprocess.run(["openssl", "dgst", "-sha256", "-sign", path],
                             input=data.encode(), capture_output=True, check=True)
    return out.stdout


def token(key, sign=openssl_sign, now=None):
    now = int(now or time.time())
    unsigned = jwt_unsigned(key["client_email"], key["token_uri"], now)
    assertion = unsigned + "." + b64url(sign(key["private_key"], unsigned))
    body = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": assertion}).encode()
    with urllib.request.urlopen(urllib.request.Request(key["token_uri"], data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def rows(site, tok, start, end, dims, contains=()):
    url = API.format(urllib.parse.quote(site, safe=""))
    start_row = 0
    while True:
        q = {"startDate": start, "endDate": end, "dimensions": dims,
             "rowLimit": PAGE, "startRow": start_row}
        if contains:
            q["dimensionFilterGroups"] = [{"filters": [
                {"dimension": d, "operator": "contains", "expression": t} for d, t in contains]}]
        req = urllib.request.Request(url, data=json.dumps(q).encode(), headers={
            "Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            got = json.load(r).get("rows", [])
        yield from got
        if len(got) < PAGE:
            return
        start_row += PAGE


def write_csv(out, dims, data):
    w = csv.writer(out)
    w.writerow(dims + ["clicks", "impressions", "ctr", "position"])
    for r in data:
        w.writerow(list(r["keys"]) + [r.get("clicks", 0), r.get("impressions", 0),
                                      round(r.get("ctr", 0), 4), round(r.get("position", 0), 2)])


def self_test():
    import io
    u = jwt_unsigned("sa@p.iam.gserviceaccount.com", "https://oauth2.googleapis.com/token", 1000)
    head, claims = u.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)
    c = json.loads(base64.urlsafe_b64decode(pad(claims)))
    assert json.loads(base64.urlsafe_b64decode(pad(head)))["alg"] == "RS256"
    assert c["scope"] == SCOPE and c["exp"] - c["iat"] == 3600 and "=" not in u
    buf = io.StringIO()
    write_csv(buf, ["query", "page"], [{"keys": ["a, b", "/x"], "clicks": 1,
                                         "impressions": 10, "ctr": 0.1, "position": 7.123}])
    back = list(csv.reader(io.StringIO(buf.getvalue())))
    assert back[1] == ["a, b", "/x", "1", "10", "0.1", "7.12"], back
    # Real signing round-trip, only if openssl can make a throwaway key here.
    try:
        pem = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                              "rsa_keygen_bits:2048"], capture_output=True, check=True).stdout.decode()
        assert len(openssl_sign(pem, "x.y")) == 256
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("  (openssl missing or can't generate a test key: signing not exercised)")
    print("gsc_fetch --self-test: ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--site")
    ap.add_argument("--key")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--end")
    ap.add_argument("--dims", default="query,page")
    ap.add_argument("--contains", action="append", default=[], metavar="DIM=TEXT")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not (a.site and a.key):
        ap.error("--site and --key are required")
    key = json.load(open(os.path.expanduser(a.key)))
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.today() - dt.timedelta(days=3)
    start = end - dt.timedelta(days=a.days - 1)
    dims = a.dims.split(",")
    contains = [tuple(c.split("=", 1)) for c in a.contains]
    if any(len(c) != 2 or not c[1] for c in contains): ap.error("--contains takes DIM=TEXT, e.g. page=/blog/x")
    try:  # collect first: a failure on a later page must not leave a truncated CSV
        data = list(rows(a.site, token(key), start.isoformat(), end.isoformat(), dims, contains))
    except urllib.error.HTTPError as e:
        sys.exit(f"Google API error {e.code}: {e.read().decode('utf-8', 'replace')[:400]}")
    write_csv(sys.stdout, dims, data)


if __name__ == "__main__":
    main()
