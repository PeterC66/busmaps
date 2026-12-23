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

THE WATCH (plan item 14, `--pages`). A link that answers says nothing about what is behind it, so every
build also reads each council's recorded pages and compares their map-like links with the ones they had
when last read. A map-like link is a PDF, or a link with "map" in its address or its words ("site map"
aside), compared by host and path alone. The result is state/council-pages.json, one entry a council:

  surveyed      the directory row's own `checked`, the day a person read it. When that moves, a person has
                read the council again, and its entry starts afresh.
  readOn        the last day every one of its pages was read and had the links it had before. It is the
                date the site calls "last read".
  changedOn     present while the council is changed: the first day its links differed. readOn stops there.
                It goes when the links come back, or when a person reads the council again.
  changedPages  the pages that differ.
  mapGone       true where a map the survey recorded was no longer linked when the watch began; only a
                person's reading clears it.
  unread        the pages that could not be read this time, and why. The council keeps its date: a page
                that refuses a robot is never counted as unchanged.
  pages         each page's map-like links when last read, which is what the next build compares with.

A page read for the first time, or found different, is read again at once, and two readings that disagree
count as could-not-read (one page builds its links afresh each time). So does a page with fewer than
MIN_LINKS links of any kind: a site can turn a robot away with a 200 and a page saying so. What a change
means is not judged: it may be a new map, or the same one at a new address.

Run from any folder; every <...> is a value you choose, and there are no other placeholders. Give --out,
--pages or both:

    python -I check_links.py --data <data folder> [--out <result file>] [--pages <pages file>]
                             [--survey <survey file>] [--today <date>]

  <data folder>  site/data in a checkout of this repository
  <result file>  receives the link test's result as JSON, which build_site.py reads with --links
  <pages file>   the watch's state, state/council-pages.json; read, if it is there, and written again
  <survey file>  BusMapsUK/bus-map-directory/directory.json in the private buses-data repository. Used by
                 hand, once, on 23 December 2026, to find the councils that had already dropped a map the
                 survey recorded (mapGone); the build never has it, and nothing from it is written but that
  <date>         the date to record as the reading's, YYYY-MM-DD; today's if left out

Exit 0 written, whatever it found; 2 bad arguments.
"""
import argparse
import concurrent.futures
import datetime as dt
import html.parser
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

AGENT = "Mozilla/5.0 (compatible; BusMapsLinkCheck/1.0; +https://github.com/PeterC66/busmaps)"
DEAD_CODES = (404, 410)
MIN_LINKS = 5                   # fewer links than this is a refusal, not a council's page
MAX_BYTES = 5_000_000
DOCUMENT = re.compile(r"\.pdf\b|/downloads?/", re.I)


def urls_of(directory):
    """Every address a page could link, from the directory's rows, each once, in file order."""
    out = []
    for r in directory.get("rows", []):
        for u in pages_of(r):
            if u and u not in out:
                out.append(u)
    return out


def pages_of(row):
    """One council's recorded pages, each once, in file order."""
    found = [(row.get("networkMap") or {}).get("url"), (row.get("townMaps") or {}).get("url"), row.get("landingPage")]
    found += [o.get("url") for o in row.get("alsoPublished", [])]
    return list(dict.fromkeys(u for u in found if u))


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


class Links(html.parser.HTMLParser):
    """Every <a href> of a page, with its words."""

    def __init__(self):
        super().__init__()
        self.found, self.open = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            a = dict(attrs)
            self.open = [a.get("href") or "", (a.get("title") or "") + " " + (a.get("aria-label") or "") + " "]
            self.found.append(self.open)
        elif tag == "img" and self.open:
            self.open[1] += (dict(attrs).get("alt") or "") + " "

    def handle_endtag(self, tag):
        if tag == "a":
            self.open = None

    def handle_data(self, data):
        if self.open:
            self.open[1] += data


def key(url):
    """What two links are compared by: host and path, without the scheme, the query or a final slash."""
    p = urllib.parse.urlsplit(url)
    path = re.sub(r";jsessionid=[^/]*", "", urllib.parse.unquote(p.path), flags=re.I)
    return re.sub(r"^www\.", "", (p.hostname or "")) + path.rstrip("/")


def links_of(text, base):
    """(every link's key, the map-like links' keys) of a page, both sorted sets, relative links resolved."""
    parser = Links()
    parser.feed(text)
    parser.close()
    every, maps = set(), set()
    for href, words in parser.found:
        try:
            url = urllib.parse.urljoin(base, href.strip())
            if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
                continue
            k = key(url)
        except ValueError:                  # an address that is not one
            continue
        every.add(k)
        said = re.sub(r"site[\s_-]*map", "", (k + " " + words).lower())
        if ".pdf" in k.lower() or "map" in said:
            maps.add(k)
    return sorted(every), sorted(maps)


def read_page(url, timeout):
    """({"links": every key, "maps": map-like keys}, None), or (None, why it could not be read)."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if "html" not in (resp.headers.get("Content-Type") or "html").lower():
                return None, "not a web page"
            body = resp.read(MAX_BYTES).decode(resp.headers.get_content_charset() or "utf-8", "replace")
            every, maps = links_of(body, resp.url)
    except Exception as e:                  # whatever a council's site does, the others are still read
        return None, why(e)
    if len(every) < MIN_LINKS:
        return None, "answered, but with a page of almost no links"
    return {"links": every, "maps": maps}, None


def read_steady(url, before, timeout, read=read_page):
    """read_page, asked twice unless the first reading matches `before`; two that disagree are no reading."""
    got, err = read(url, timeout)
    if got is None or got["maps"] == before:
        return got, err
    again, err = read(url, timeout)
    if again is None:
        return None, err
    return (again, None) if again["maps"] == got["maps"] else (None, "its links differ from one reading to the next")


def council_entry(row, before, readings, today):
    """A council's entry in the pages file, from its directory row, its entry before (or None) and this
    run's {page: (reading or None, why)}. The docstring at the top says what each field means."""
    surveyed = row.get("checked")
    if not before or before.get("surveyed") != surveyed:
        before = {"readOn": surveyed}
    urls = pages_of(row)
    pages = {u: l for u, l in (before.get("pages") or {}).items() if u in urls}
    changed = [u for u in before.get("changedPages") or [] if u in pages]
    unread = {}
    for u in urls:
        got, err = readings[u]
        if got is None:
            unread[u] = err                 # and if it had changed, it still has
            continue
        differs = pages.setdefault(u, got["maps"]) != got["maps"]
        if differs and u not in changed:
            changed.append(u)
        elif not differs and u in changed:
            changed.remove(u)
    out = {"surveyed": surveyed, "readOn": before.get("readOn")}
    if changed or before.get("mapGone"):
        out["changedOn"] = before.get("changedOn") or today
        if before.get("mapGone"):
            out["mapGone"] = True
        if changed:
            out["changedPages"] = sorted(changed)
    elif urls and not unread:
        out["readOn"] = today
    if unread:
        out["unread"] = dict(sorted(unread.items()))
    out["pages"] = dict(sorted(pages.items()))
    return out


def map_gone(row, survey_row, readings):
    """Whether every map document the survey recorded for a council has gone from its pages: True, or
    False when one is still linked, none was recorded, or a page could not be read, which proves nothing."""
    docs = {key(u) for u in survey_row.get("sources") or [] if DOCUMENT.search(u) and u not in pages_of(row)}
    got = [readings[u][0] for u in pages_of(row)]
    return bool(docs and got and all(got)) and not any(docs & set(g["links"]) for g in got)


def watch(directory, before, today, timeout=20, workers=8, read=read_page, survey=None):
    """The whole pages file: every council's pages read and compared with `before`."""
    rows, old = directory.get("rows", []), before.get("councils") or {}
    was = {}
    for r in rows:
        e = old.get(r["lta"]) or {}
        if e.get("surveyed") == r.get("checked"):
            was.update(e.get("pages") or {})
    urls = urls_of(directory)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        readings = dict(zip(urls, pool.map(lambda u: read_steady(u, was.get(u), timeout, read), urls)))
    recorded = {r["lta"]: r for r in (survey or {}).get("rows", [])}
    councils = {}
    for r in sorted(rows, key=lambda r: r["lta"]):
        entry = old.get(r["lta"])
        if r["lta"] in recorded and map_gone(r, recorded[r["lta"]], readings):
            entry = {**(entry or {"surveyed": r.get("checked")}), "readOn": r.get("checked"), "mapGone": True}
        councils[r["lta"]] = council_entry(r, entry, readings, today)
    return {"_comment": "Written by site/check_links.py --pages in every build run; its docstring says what each field means.",
            "looked": today, "councils": councils}


def write_json(path, value):
    """Written whole or not at all, so a step stopped part way leaves the file as it was."""
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(path + ".part", path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--pages", default=None)
    ap.add_argument("--survey", default=None)
    ap.add_argument("--today", default=None)
    ap.add_argument("--timeout", type=float, default=20)
    a = ap.parse_args(argv)
    if not a.out and not a.pages:
        print("give --out, --pages or both", file=sys.stderr)
        return 2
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
        directory = json.load(fh)
    if a.out:
        urls = urls_of(directory)
        result = {"checked": today, **check(urls, timeout=a.timeout)}
        write_json(a.out, result)
        print(f"{len(urls)} links tested: {result['ok']} answered, {len(result['dead'])} dead, "
              f"{len(result['kept'])} kept though they did not answer cleanly")
        for u, w in result["dead"].items():
            print(f"  dead ({w}): {u}")
    if a.pages:
        before, survey = {}, None
        if os.path.exists(a.pages):         # an unreadable file stops here: starting afresh would call every change unchanged
            with open(a.pages, encoding="utf-8") as fh:
                before = json.load(fh)
        if a.survey:
            with open(a.survey, encoding="utf-8") as fh:
                survey = json.load(fh)
        result = watch(directory, before, today, timeout=a.timeout, survey=survey)
        write_json(a.pages, result)
        councils = result["councils"]
        changed = [n for n, c in councils.items() if c.get("changedOn")]
        unread = [n for n, c in councils.items() if c.get("unread")]
        print(f"{len(councils)} councils' pages read: {len(changed)} changed since last read, "
              f"{len(unread)} with a page that could not be read")
        for n in changed:
            print(f"  changed (last read {councils[n]['readOn']}, seen {councils[n]['changedOn']}): {n}")
        for n in unread:
            for u, w in councils[n]["unread"].items():
                print(f"  could not read ({w}): {n}: {u}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
