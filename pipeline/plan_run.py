#!/usr/bin/env python3
"""plan_run.py -- the prepare job's decisions: which towns this run considers, which tiles run,
which rebuild requests it answers, and whether the OpenStreetMap index is refreshed.

WHY. The tile jobs each decide which of their towns to rebuild (fingerprint.py), but three things
must be decided once for the whole run, before any tile starts: the scope, the requests, and the
extract every tile shares. Plan C8, buses-data's `BusMapsUK/Every English town, unattended - the
plan 2026-11-30.md`.

SCOPE. "all" (every qualifying town), "built" (the towns the list marks as built by hand before
this pipeline, the twelve of plan C13), or names exactly as spelt in the list, separated by ";".
A name not in the list is refused (exit 2), so a typo never becomes a silent empty run.

REQUESTS (trigger 3). Every open issue labelled `rebuild` whose title is "Rebuild: <name>", the
name as spelt in the list (case is ignored). An issue's title is written by anyone, so it is
compared here and never passed to a shell. A request naming no town in the list is answered by
the publish job; one naming a town outside the scope is left open for a later run.

THE EXTRACT. The OpenStreetMap index is kept in the Actions cache, keyed by extract and engine,
because Geofabrik served the 1.7 GB extract at 0.6 MB/s to a runner (47 minutes). It is refreshed
when the newest cached index for this engine is --osm-max-age days old or older, or when a matched
request is newer than the extract, since a request usually follows a fix in OpenStreetMap. An
extract is named england-YYMMDD from its own replication timestamp. Only an index saved on a ref
this run can restore from counts (--cache-refs): GitHub scopes a cache to the branch that saved
it, and the first run on main listed the C3 proof's index, saved on its branch, then missed it.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I plan_run.py --towns <town list.csv> --tiles <tiles folder> --scope <scope>
           --issues <issues.json> --osm-caches <caches.json> --engine <engine commit>
           --today <YYYY-MM-DD> --out <plan.json> [--force] [--osm-max-age 28] [--min-routes 2]
           [--cache-refs "<ref> <ref>"]

  <town list.csv>   towns/town-count_<date>.csv in this repository
  <tiles folder>    tiles.py's output for the same list
  <scope>           as SCOPE above
  <issues.json>     `gh issue list --label rebuild --state open --json number,title,createdAt`
  <caches.json>     `gh cache list --key osm-index- --json key,createdAt,ref`
  --cache-refs      the refs whose caches this run can restore, separated by spaces: its own ref
                    and the default branch's (refs/heads/main); without it every ref counts
  <engine commit>   the full SHA of the engine commit this run builds with
  <plan.json>       receives the plan the tile and publish jobs read

When GITHUB_OUTPUT is set it also writes the job outputs `tiles` (a JSON list for the matrix),
`osm_refresh` (true or false) and, when not refreshing, `osm_extract` and `osm_key`.
Exit 0 written, 2 bad arguments.
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os
import re
import sys

TITLE = re.compile(r"^\s*rebuild\s*:\s*(.+?)\s*$", re.I)
OSM_KEY = re.compile(r"^osm-index-(england-(\d{6}))-([0-9a-f]{40})$")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--towns", required=True)
    ap.add_argument("--tiles", required=True)
    ap.add_argument("--scope", default="all")
    ap.add_argument("--issues", required=True)
    ap.add_argument("--osm-caches", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--today", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--osm-max-age", type=int, default=28)
    ap.add_argument("--min-routes", type=int, default=2)
    ap.add_argument("--cache-refs", default="")
    a = ap.parse_args(argv)
    refs = set(a.cache_refs.split())
    today = dt.date.fromisoformat(a.today)
    with open(a.towns, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if int(r["routes_1.0km"] or 0) >= a.min_routes]
    names = {r["name"] for r in rows}
    lower = {n.lower(): n for n in names}
    scope_txt = (a.scope or "all").strip()
    if scope_txt.lower() == "all":
        scope = set(names)
    elif scope_txt.lower() == "built":
        scope = {r["name"] for r in rows if (r.get("built") or "").strip() not in ("", "0", "no", "false")}
    else:
        asked = [x.strip() for x in scope_txt.split(";") if x.strip()]
        unknown = [x for x in asked if x.lower() not in lower]
        if unknown:
            print(f"--scope names places not in the qualifying list: {'; '.join(unknown)}", file=sys.stderr)
            return 2
        scope = {lower[x.lower()] for x in asked}
    if not scope:
        print("--scope selects no town", file=sys.stderr)
        return 2

    tiles = {}
    for p in sorted(glob.glob(os.path.join(a.tiles, "tile-*.csv"))):
        with open(p, encoding="utf-8", newline="") as fh:
            here = sorted(r["name"] for r in csv.DictReader(fh) if r["name"] in scope)
        if here:
            tiles[os.path.basename(p)[:-4]] = here

    with open(a.issues, encoding="utf-8") as fh:
        issues = json.load(fh)
    requests = []
    for it in issues:
        m = TITLE.match(it.get("title") or "")
        town = lower.get(m.group(1).lower()) if m else None
        requests.append({"number": it["number"], "createdAt": it.get("createdAt"), "town": town,
                         "inScope": bool(town and town in scope)})

    with open(a.osm_caches, encoding="utf-8") as fh:
        caches = json.load(fh)
    mine = []
    for c in caches:
        m = OSM_KEY.match(c.get("key") or "")
        if m and m.group(3) == a.engine and (not refs or c.get("ref") in refs):
            mine.append((m.group(2), m.group(1), c["key"]))
    mine.sort(reverse=True)
    refresh, why, extract, key = True, "no cached index for this engine", None, None
    if mine:
        yymmdd, extract, key = mine[0]
        made = dt.date(2000 + int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:]))
        newer = [r["number"] for r in requests if r["inScope"] and (r.get("createdAt") or "")[:10] > str(made)]
        if (today - made).days >= a.osm_max_age:
            why = f"{extract} is {(today - made).days} days old (refresh at {a.osm_max_age})"
        elif newer:
            why = f"rebuild requests {', '.join('#' + str(n) for n in newer)} are newer than {extract}"
        else:
            refresh, why = False, f"{extract} is {(today - made).days} days old"
    plan = {"today": str(today), "scope": "all" if scope == names else sorted(scope), "force": a.force,
            "engine": a.engine, "tiles": tiles, "requests": requests,
            "osm": {"refresh": refresh, "why": why, "extract": None if refresh else extract,
                    "key": None if refresh else key}}
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(plan, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(f"scope {len(scope)} towns in {len(tiles)} tiles; {len(requests)} open rebuild requests "
          f"({sum(r['inScope'] for r in requests)} in scope); OpenStreetMap: "
          f"{'refresh' if refresh else 'reuse'} ({why})")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as fh:
            fh.write(f"tiles={json.dumps(sorted(tiles))}\n")
            fh.write(f"osm_refresh={'true' if refresh else 'false'}\n")
            if not refresh:
                fh.write(f"osm_extract={extract}\nosm_key={key}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
