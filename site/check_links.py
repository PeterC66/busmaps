#!/usr/bin/env python3
"""check_links.py -- test every link in the council directory, so a page never sends a reader to a
council page that has gone.

WHY. Plan item 14, change 2, from the site design review of 6 December 2026 (buses-data
`Development Docs/site-design-review/site-design-review_2026-12-06.md`, R10 and R11):
Buckinghamshire's bus page answered 404 on 7 December, and it was the whole of what the Beaconsfield
and High Wycombe pages offered. data/bus-map-directory.json is a projection of a private file and
is never edited here, so a dead link is put right when the pages are built: this script records
which links are dead, and build_site.py --links shows the council's home page in place of each.

WHAT COUNTS AS DEAD. A 404 or 410 answer, or a host that no longer resolves. Every other failure
(403, 429, a 5xx, a timeout, a refused connection) is a site turning robots away or having a bad
minute, so the link is kept: a working page replaced by a home page is worse than a slow one kept.
A HEAD request comes first; a site that refuses HEAD is asked again with GET.

Run from any folder; every <...> is a value you choose, and there are no other placeholders:

    python -I check_links.py --data <data folder> --out <result file> [--today <date>]

  <data folder>  site/data in a checkout of this repository
  <result file>  receives the result as JSON, which build_site.py reads with --links
  <date>         the date to record as the test's, YYYY-MM-DD; today's if left out

Exit 0 written, whatever it found; 2 bad arguments.
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import socket
import sys
import urllib.error
import urllib.request

AGENT = "Mozilla/5.0 (compatible; BusMapsLinkCheck/1.0; +https://github.com/PeterC66/busmaps)"
DEAD_CODES = (404, 410)


def urls_of(directory):
    """Every address a page could link, from the directory's rows, each once, in file order."""
    out = []
    for r in directory.get("rows", []):
        found = [(r.get("networkMap") or {}).get("url"), (r.get("townMaps") or {}).get("url"), r.get("landingPage")]
        found += [o.get("url") for o in r.get("alsoPublished", [])]
        for u in found:
            if u and u not in out:
                out.append(u)
    return out


def verdict(err):
    """"dead", or None to keep the link, from what a request raised (None when it succeeded)."""
    if err is None:
        return None
    if isinstance(err, urllib.error.HTTPError):
        return "dead" if err.code in DEAD_CODES else None
    if isinstance(err, urllib.error.URLError) and isinstance(err.reason, socket.gaierror):
        return "dead"                       # the host no longer resolves
    return None


def why(err):
    if isinstance(err, urllib.error.HTTPError):
        return str(err.code)
    if isinstance(err, urllib.error.URLError):
        return f"no such host ({err.reason})" if isinstance(err.reason, socket.gaierror) else str(err.reason)
    return type(err).__name__


def ask(url, timeout):
    """Request url, HEAD and then, if HEAD is refused, GET; return the exception or None."""
    last = None
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": AGENT, "Accept": "text/html,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if method == "GET":
                    resp.read(1)
            return None
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (403, 405, 501) or method == "GET":
                return e
        except (urllib.error.URLError, OSError, ValueError) as e:
            return e
    return last


def check(urls, timeout=20, workers=8):
    """{"dead": {url: why}, "kept": {url: why}, "ok": count} for urls."""
    dead, kept, ok = {}, {}, 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for url, err in zip(urls, pool.map(lambda u: ask(u, timeout), urls)):
            if err is None:
                ok += 1
            elif verdict(err) == "dead":
                dead[url] = why(err)
            else:
                kept[url] = why(err)
    return {"dead": dict(sorted(dead.items())), "kept": dict(sorted(kept.items())), "ok": ok}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--today", default=None)
    ap.add_argument("--timeout", type=float, default=20)
    a = ap.parse_args(argv)
    path = os.path.join(a.data, "bus-map-directory.json")
    if not os.path.exists(path):
        print(f"--data {a.data!r} has no bus-map-directory.json", file=sys.stderr)
        return 2
    try:
        today = dt.date.fromisoformat(a.today).isoformat() if a.today else dt.date.today().isoformat()
    except ValueError:
        print(f"--today {a.today!r} is not a date in the form YYYY-MM-DD", file=sys.stderr)
        return 2
    with open(path, encoding="utf-8") as fh:
        urls = urls_of(json.load(fh))
    result = {"checked": today, **check(urls, timeout=a.timeout)}
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"{len(urls)} links tested: {result['ok']} answered, {len(result['dead'])} dead, "
          f"{len(result['kept'])} kept though they did not answer cleanly")
    for u, w in result["dead"].items():
        print(f"  dead ({w}): {u}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
