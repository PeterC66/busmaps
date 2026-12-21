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
the publish job; one naming a town outside the scope is left open for a later run. At most
--max-requests towns are rebuilt because somebody asked, the oldest requests first; a town counts
once however many requests name it. The rest are marked `deferred`, so this run neither rebuilds
them nor answers them, and they wait, open, for the next. Anyone can ask without a GitHub account
(worker/), and an unchanged town rebuilds to the same bytes, so the cap bounds what asking costs.

THE EXTRACT. The OpenStreetMap index is kept in the Actions cache, keyed by extract and builder,
because Geofabrik served the 1.7 GB extract at 0.6 MB/s to a runner (47 minutes). It is refreshed
when the newest cached index by this builder is --osm-max-age days old or older, or when a matched
request is newer than the extract, since a request usually follows a fix in OpenStreetMap, and the
extract is at least --osm-min-age days old. Anyone can ask, and a refresh costs an hour, so a request
newer than a younger extract waits (`waitsForOsm`, deferred): rebuilding it on streets from before the
fix would close it saying nothing had changed. Runs are on Tuesdays and Fridays, so at seven days it
waits one run at most (review S-11). An
extract is named england-YYMMDD from its own replication timestamp. Only an index saved on a ref
this run can restore from counts (--cache-refs): GitHub scopes a cache to the branch that saved
it, and the first run on main listed the C3 proof's index, saved on its branch, then missed it.
The BUILDER is what the index is made by and nothing else: a hash of the engine's osm_index.py and
the osmium version its requirements.txt pins (osm_builder). Until 16 December 2026 the key held the
whole engine commit, so every engine release rebuilt the index, about an hour, on the branch and
again on main, though osm_index.py had not changed since engine 1.0.

RELEASES (site readiness review O-01, decided by Peter on 4 December 2026). --release
"<town>=<why the change is real>", several separated by ";", publishes a town the change gate
holds, by name and with a reason. Only a person named in --releasers may release (--actor is who
started the run), the reason must hold an http:// or https:// link to the evidence that the change
is real (an operator's notice, Traveline, a council page), and the town must be in the list, in
this run's scope and not suppressed. Anything else stops the run before it builds (exit 2). The
releases go into the plan; fingerprint.py rebuilds each released town and release_args.py hands
each tile's releases to the gate.

SUPPRESSED (review O-05). The towns named in --suppressed (state/suppressed.json, edited by a
person) are listed in the plan, so fingerprint.py never rebuilds them while they are named there.

Run from any folder; every <...> is a path or value you choose, and there are no other placeholders:

    python -I plan_run.py --towns <town list.csv> --tiles <tiles folder> --scope <scope>
           --issues <issues.json> --osm-caches <caches.json> --engine <engine commit>
           --engine-dir <make-bus-leaflet folder> --today <YYYY-MM-DD> --out <plan.json> [--force] [--osm-max-age 28] [--osm-min-age 7] [--min-routes 2]
           [--cache-refs "<ref> <ref>"] [--suppressed <suppressed.json>] [--max-requests 25]
           [--release "<town>=<why>; ..." --actor <login> --releasers "<login> <login>"]

  <town list.csv>   towns/town-count_<date>.csv in this repository
  <tiles folder>    tiles.py's output for the same list
  <scope>           as SCOPE above
  <issues.json>     `gh issue list --label rebuild --state open --json number,title,createdAt`
  <caches.json>     `gh cache list --key osm-index- --json key,createdAt,ref`
  --cache-refs      the refs whose caches this run can restore, separated by spaces: its own ref
                    and the default branch's (refs/heads/main); without it every ref counts
  <engine commit>   the full SHA of the engine commit this run builds with
  <make-bus-leaflet folder>  that folder of the engine's checkout, for osm_builder()
  <plan.json>       receives the plan the tile and publish jobs read
  <suppressed.json> state/suppressed.json; a missing file suppresses nothing
  <login>           a GitHub login: --actor who started the run, --releasers who may release

When GITHUB_OUTPUT is set it also writes the job outputs `tiles` (a JSON list for the matrix),
`osm_refresh` (true or false), `osm_builder` and, when not refreshing, `osm_extract` and `osm_key`.
Exit 0 written, 2 bad arguments.
"""
import argparse
import csv
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys

TITLE = re.compile(r"^\s*rebuild\s*:\s*(.+?)\s*$", re.I)
OSM_KEY = re.compile(r"^osm-index-(england-(\d{6}))-(b[0-9a-f]{16})$")
OSMIUM = re.compile(r"^osmium==[^\s#]+", re.M)
LINK = re.compile(r"https?://\S+")


def parse_releases(text, lower, scope, suppressed, actor, releasers):
    """({town: why}, []) or ({}, [what is wrong, ...]) for the dispatch input `release`."""
    items = [x.strip() for x in (text or "").split(";") if x.strip()]
    if not items:
        return {}, []
    errors, out = [], {}
    allowed = set((releasers or "").split())
    if actor not in allowed:
        errors.append(f"{actor or 'nobody'} may not release a held town; only {', '.join(sorted(allowed)) or 'nobody'} "
                      "may (RELEASERS in build.yml)")
    for it in items:
        name, sep, why = it.partition("=")
        name, why = name.strip(), why.strip()
        town = lower.get(name.lower())
        if not sep or not name or not why:
            errors.append(f"{it!r}: a release is \"<town>=<why the change is real>\"")
        elif town is None:
            errors.append(f"{name!r} is not in the qualifying town list")
        elif town not in scope:
            errors.append(f"{town} is not in this run's scope, so it would not be rebuilt; add it to the scope")
        elif town in suppressed:
            errors.append(f"{town} is suppressed (state/suppressed.json); lift that first")
        elif not LINK.search(why):
            errors.append(f"{town}: the reason must link the evidence that the change is real (an http:// or "
                          "https:// address)")
        else:
            out[town] = why
    return ({}, errors) if errors else (out, [])


def osm_builder(engine_dir):
    """What makes the index, as the part of its cache key after the extract: "b" and sixteen hex
    digits over osm_index.py and the pinned osmium. The "b" tells it from the engine commit older
    keys held. A missing script or pin stops the run: a key that named no builder would let an index
    outlive the code that can read it."""
    with open(os.path.join(engine_dir, "assets", "osm_index.py"), "rb") as fh:
        script = fh.read().replace(b"\r\n", b"\n")
    with open(os.path.join(engine_dir, "requirements.txt"), encoding="utf-8") as fh:
        pin = OSMIUM.search(fh.read())
    if not pin:
        raise ValueError(f"{engine_dir}/requirements.txt pins no osmium version")
    return "b" + hashlib.sha256(script + b"\0" + pin.group(0).encode()).hexdigest()[:16]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--towns", required=True)
    ap.add_argument("--tiles", required=True)
    ap.add_argument("--scope", default="all")
    ap.add_argument("--issues", required=True)
    ap.add_argument("--osm-caches", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--engine-dir", required=True)
    ap.add_argument("--today", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--osm-max-age", type=int, default=28)
    ap.add_argument("--osm-min-age", type=int, default=7)
    ap.add_argument("--min-routes", type=int, default=2)
    ap.add_argument("--max-requests", type=int, default=25)
    ap.add_argument("--cache-refs", default="")
    ap.add_argument("--suppressed")
    ap.add_argument("--release", default="")
    ap.add_argument("--actor", default="")
    ap.add_argument("--releasers", default="")
    a = ap.parse_args(argv)
    refs = set(a.cache_refs.split())
    try:
        builder = osm_builder(a.engine_dir)
    except (OSError, ValueError) as exc:
        print(f"--engine-dir {a.engine_dir!r}: {exc}", file=sys.stderr)
        return 2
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

    suppressed = {}
    if a.suppressed and os.path.exists(a.suppressed):
        with open(a.suppressed, encoding="utf-8") as fh:
            suppressed = {k: v for k, v in (json.load(fh) or {}).items() if not k.startswith("_")}
    stray = sorted(set(suppressed) - names)
    if stray:
        print(f"--suppressed names places not in the qualifying list: {'; '.join(stray)}", file=sys.stderr)
        return 2
    bad_entry = sorted(n for n, v in suppressed.items() if not (isinstance(v, dict) and (v.get("why") or "").strip()))
    if bad_entry:
        print(f"--suppressed: each entry needs a \"why\": {'; '.join(bad_entry)}", file=sys.stderr)
        return 2
    releases, errors = parse_releases(a.release, lower, scope, suppressed, a.actor, a.releasers)
    if errors:
        print("--release refused, nothing is built:\n  " + "\n  ".join(errors), file=sys.stderr)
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
    taken = []
    for r in sorted((r for r in requests if r["inScope"]), key=lambda r: (r.get("createdAt") or "", r["number"])):
        if r["town"] not in taken and len(taken) < a.max_requests:
            taken.append(r["town"])
    for r in requests:
        if r["inScope"] and r["town"] not in taken:
            r["inScope"], r["deferred"] = False, True

    with open(a.osm_caches, encoding="utf-8") as fh:
        caches = json.load(fh)
    mine = []
    for c in caches:
        m = OSM_KEY.match(c.get("key") or "")
        if m and m.group(3) == builder and (not refs or c.get("ref") in refs):
            mine.append((m.group(2), m.group(1), c["key"]))
    mine.sort(reverse=True)
    refresh, why, extract, key = True, "no cached index by this builder", None, None
    if mine:
        yymmdd, extract, key = mine[0]
        made = dt.date(2000 + int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:]))
        newer = [r for r in requests if r["inScope"] and (r.get("createdAt") or "")[:10] > str(made)]
        asked_by = ", ".join(f"#{r['number']}" for r in newer)
        age = (today - made).days
        if age >= a.osm_max_age:
            why = f"{extract} is {age} days old (refresh at {a.osm_max_age})"
        elif newer and age >= a.osm_min_age:
            why = f"rebuild requests {asked_by} are newer than {extract}"
        else:
            refresh, why = False, f"{extract} is {age} days old"
            if newer:
                why += f"; rebuild requests {asked_by} are newer and wait until it is {a.osm_min_age}"
                for r in newer:
                    r.update(inScope=False, deferred=True, waitsForOsm=True)
    plan = {"today": str(today), "scope": "all" if scope == names else sorted(scope), "force": a.force,
            "engine": a.engine, "tiles": tiles, "requests": requests, "releases": releases,
            "suppressed": sorted(suppressed),
            "osm": {"refresh": refresh, "why": why, "extract": None if refresh else extract,
                    "key": None if refresh else key}}
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(plan, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(f"scope {len(scope)} towns in {len(tiles)} tiles; {len(requests)} open rebuild requests "
          f"({sum(r['inScope'] for r in requests)} in scope, {sum(bool(r.get('deferred')) for r in requests)} deferred: "
          f"past {a.max_requests} towns, or waiting for newer streets); {len(releases)} released, {len(suppressed)} "
          f"suppressed; OpenStreetMap: "
          f"{'refresh' if refresh else 'reuse'} ({why})")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as fh:
            fh.write(f"tiles={json.dumps(sorted(tiles))}\n")
            fh.write(f"osm_refresh={'true' if refresh else 'false'}\nosm_builder={builder}\n")
            if not refresh:
                fh.write(f"osm_extract={extract}\nosm_key={key}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
