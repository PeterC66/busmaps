#!/usr/bin/env python3
"""fingerprint.py -- each town's bus services as one hash, and which towns this run rebuilds.

WHY. Nobody reviews an unattended rebuild, but rebuilding every town on every run would republish
thousands of unchanged maps with a new date. So each run fingerprints every town's services from
the fresh feed and rebuilds only the towns a trigger names (plan part 5, "How maps are refreshed",
in buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`).

THE FINGERPRINT of a town is a SHA-256 over every route that calls at a stop within --radius-km of
the town's centre (the centre its last build chose, or its ONS point before it has one): for each
route, keyed by operator name and route number, over a 28-day window from --today, and for each
day type (weekdays, Saturdays, Sundays): whether it runs on a typical day of that type, its trips
on a typical day as a doubling band (1, 2-3, 4-7, ...), and the set of stops served by the stop
sequences that run on a typical day; plus whether every service of the route ends inside the
window. "Typical" is the upper median over the window's dates of that type, so a sequence or a
route counts when it runs on at least half of them. So it moves when a route appears or goes,
changes its days, its stops or its termini, or moves a frequency band -- what the sheets draw --
and when a route's end comes within 28 days, which is the census's own horizon.

  * The radius is wider than the census's 1.0 km and S1's 1.6 km, so a change at the edge is a
    rebuild rather than a miss. A spare rebuild costs about 13 seconds; a missed one leaves a
    wrong map up.
  * Why a typical day, a band and the stops served, measured on feed 20261127_042338, tile 6's
    164 towns. The feed carries holidays as separate dated calendars, and overlapping old and
    new timetables double the trips on the dates they share. Fingerprinted by the most trips
    per stop sequence, 101 of 164 towns moved one week on; most of it was single-date counts
    and short workings coming and going. As built, from 11 January 2027, 9 of 164 move one week
    on (21 at two weeks, 29 at four, as the feed's later weeks thin out). Across Christmas most
    towns still move, because the typical day really changes: from 9 December half of a 28-day
    window's weekdays are school holidays.
  * Days come from `calendar` (weekday flags and date range). `calendar_dates` is read only to
    ADD days to a service with no `calendar` row; its removals (bank holidays) are ignored.
  * The later windows start 7, 14, 21 and 28 days after --today. The first whose hash differs
    from today's is the town's `changeComing` date: "a change is coming" (trigger 2). Engine
    1.0.1 cannot yet build a map as it will be on a date (`draft_town.py` takes no --asof), so
    the date is recorded, and the town rebuilds through trigger 1 when the change reaches
    today's window.

THE TRIGGERS, read for every town in the tile that is in the run's scope:

  new        no fingerprint recorded: never built by this job
  services   the fingerprint moved since the town's last build                    (trigger 1)
  asked      an open `rebuild` issue names the town                               (trigger 3)
  age        the last build is --age-days old or older (90)                       (trigger 4)
  datedEnd   the census refused the town for a route ending inside 28 days, and
             the feed version has changed since                                   (trigger 5)
  endingSoon the town was drawn with a route left off and named because the bus data lists it only
             until a date inside 28 days (engine 1.2.12), and the feed version has changed since,
             or that date has passed since the build, so the note comes off
  engine     the engine commit differs from the one that drew the town: a new engine owes
             every map a rebuild, or the old one would stand until it is ninety days old
  unfinished the last build stopped before it finished (kind `other`), so its page says it is tried
             again at the next run, and it is
  force      the run was started with force
  released   a person released the town the gate held (the plan's `releases`, review O-01)
  lifted     the town was suppressed and no longer is (review O-05), so it is drawn again
  unmerged   the town showed a near-copy's sheet and has left its group without a rebuild (plan C10,
             publish.py marks it), so it is drawn again for sheets of its own

A town the plan lists as `suppressed` (state/suppressed.json) has no reasons at all, whatever else
holds: it is never rebuilt while a person has it suppressed.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I fingerprint.py --db <slice bus.sqlite> --tile-csv <tile.csv> --tile <tile name>
           --plan <plan.json> --state <fingerprints.json> --engine <engine commit> --out <folder>
           [--radius-km 2.0] [--age-days 90]

  <slice bus.sqlite>  the tile's slice (region_feed_build.py), with its feed_info.json beside it
  <tile.csv>          the tile's towns, tiles.py's output
  <tile name>         e.g. tile-06, the key of this tile in the plan
  <plan.json>         plan_run.py's output: today's date, the scope, force and the matched requests
  <fingerprints.json> state/fingerprints.json from this repository; a missing file is an empty one
  <engine commit>     the full SHA of the engine commit this run builds with
  <folder>            receives select.json (every town in scope: its fingerprint, the later
                      weeks' hashes, changeComing, its routes and its reasons) and rebuild.csv
                      (the tile CSV's rows for the towns with a reason, for sample_build.py)

Exit 0 written, 1 failed, 2 bad arguments.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import sqlite3
import sys
from collections import Counter, defaultdict

AHEAD = (7, 14, 21, 28)
WINDOW = 28
CHUNK = 500


def load_json(p, default=None):
    if p and os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def dump_json(obj, p):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, p)


def km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def ymd(d):
    return d.strftime("%Y%m%d")


DAY_TYPE = ("weekday",) * 5 + ("saturday", "sunday")


def median(xs):
    """The upper median: a pattern or a route counts only when it runs on at least half the dates."""
    s = sorted(xs)
    return s[len(s) // 2] if s else 0


def band(n):
    """Trips a day as a doubling band (1, 2-3, 4-7, ...): a frequency tier moves it, a trip or two does not."""
    return max(0, int(n)).bit_length()


def chunks(seq, n=CHUNK):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def service_days(con, dates):
    """service_id -> set of the dates (YYYYMMDD) in `dates` it runs on, and service_id -> its last date."""
    wanted = [(ymd(d), d.weekday()) for d in dates]
    out, last = defaultdict(set), {}
    has_cal = set()
    for row in con.execute("SELECT service_id, monday, tuesday, wednesday, thursday, friday, saturday, sunday, "
                           "start_date, end_date FROM calendar"):
        sid, flags, s, e = row[0], row[1:8], row[8] or "", row[9] or ""
        has_cal.add(sid)
        last[sid] = max(last.get(sid, ""), e)
        for day, wd in wanted:
            if flags[wd] == "1" and s <= day <= e:
                out[sid].add(day)
    days = {d for d, _ in wanted}
    for sid, day, kind in con.execute("SELECT service_id, date, exception_type FROM calendar_dates"):
        if sid not in has_cal and kind == "1":
            last[sid] = max(last.get(sid, ""), day or "")
            if day in days:
                out[sid].add(day)
    return out, last


def reasons_of(prev, now, engine, today, age_days, feed_version):
    """The triggers a town's own recorded state sets off (the town has been built before)."""
    why = []
    if prev.get("fingerprint") != now:
        why.append("services")
    if prev.get("builtEngine") != engine:
        why.append("engine")
    built = prev.get("builtAt")
    if not built or (today - dt.date.fromisoformat(built)).days >= age_days:
        why.append("age")
    if prev.get("datedEnd") and prev.get("builtFeed") != feed_version:
        why.append("datedEnd")
    if prev.get("unmerged"):
        why.append("unmerged")
    if ending_due(prev, today, feed_version):
        why.append("endingSoon")
    if prev.get("kind") == "other":
        why.append("unfinished")
    return why


def ending_due(prev, today, feed_version):
    """Whether a town drawn with a route left off and named as ending (`endingSoon`, engine 1.2.12) is
    owed a rebuild: on a new feed, which may extend the route, and on any day after a named end
    date when the build is older than that day, so the note comes off once the route has gone."""
    ending = prev.get("endingSoon") or []
    if not ending:
        return False
    if prev.get("builtFeed") != feed_version:
        return True
    built = prev.get("builtAt") or ""
    return any(e.get("ends") and today.isoformat() > e["ends"] and built <= e["ends"] for e in ending)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--tile-csv", required=True)
    ap.add_argument("--tile", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--radius-km", type=float, default=2.0)
    ap.add_argument("--age-days", type=int, default=90)
    a = ap.parse_args(argv)
    for flag, p in (("--db", a.db), ("--tile-csv", a.tile_csv), ("--plan", a.plan)):
        if not os.path.isfile(p):
            print(f"{flag} {p!r} is not a file", file=sys.stderr)
            return 2
    plan = load_json(a.plan)
    if a.tile not in plan["tiles"]:
        print(f"--tile {a.tile} is not in the plan", file=sys.stderr)
        return 2
    in_scope = set(plan["tiles"][a.tile])
    # a request plan_run.py deferred past --max-requests waits for a later run
    asked = {r["town"] for r in plan.get("requests", []) if r.get("town") and not r.get("deferred")}
    released = set(plan.get("releases") or {})       # review O-01: a person released it
    suppressed = set(plan.get("suppressed") or [])   # review O-05: never rebuilt while suppressed
    today = dt.date.fromisoformat(plan["today"])
    state = (load_json(a.state, {}) or {}).get("towns", {})
    feed = (load_json(os.path.join(os.path.dirname(os.path.abspath(a.db)), "feed_info.json"), {}) or {})
    feed_version = (feed.get("feed_info") or {}).get("feed_version")
    if not feed_version:
        print("the slice's feed_info.json names no feed version", file=sys.stderr)
        return 1

    with open(a.tile_csv, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        cols = rd.fieldnames
        rows = [r for r in rd if r["name"] in in_scope]

    con = sqlite3.connect(f"file:{os.path.abspath(a.db)}?mode=ro", uri=True)
    stops = [(sid, float(la), float(lo)) for sid, la, lo in
             con.execute("SELECT stop_id, stop_lat, stop_lon FROM stops WHERE stop_lat <> '' AND stop_lon <> ''")]
    route_key = {}
    agency = dict(con.execute("SELECT agency_id, agency_name FROM agency"))
    for rid, aid, short in con.execute("SELECT route_id, agency_id, route_short_name FROM routes"):
        route_key[rid] = f"{agency.get(aid, aid)}|{short}"
    windows = {w: [today + dt.timedelta(days=w + i) for i in range(WINDOW)] for w in (0,) + AHEAD}
    all_dates = sorted({d for ds in windows.values() for d in ds})
    svc, svc_last = service_days(con, all_dates)

    # Each town's routes: every route_id with a trip calling within the radius. The stops of every
    # town are read in one pass on the stop index, and trips map to routes in memory: a JOIN per
    # town took about a second a town (profiled on tile 6, 2 December 2026).
    town_near, centres = {}, {}
    for r in rows:
        prev = state.get(r["name"]) or {}
        c = prev.get("centre") or [float(r["lat"]), float(r["lon"])]
        centres[r["name"]] = c
        dlat = a.radius_km / 111.0
        dlon = a.radius_km / (111.0 * max(0.1, math.cos(math.radians(c[0]))))
        town_near[r["name"]] = [s for s, la, lo in stops if abs(la - c[0]) <= dlat and abs(lo - c[1]) <= dlon
                                and km(c[0], c[1], la, lo) <= a.radius_km]
    trip_route = dict(con.execute("SELECT trip_id, route_id FROM trips"))
    stop_routes = defaultdict(set)
    for part in chunks({s for v in town_near.values() for s in v}):
        for stop, tid in con.execute(f"SELECT stop_id, trip_id FROM stop_times "
                                     f"WHERE stop_id IN ({','.join('?' * len(part))})", part):
            stop_routes[stop].add(trip_route.get(tid))
    town_routes = {n: {rid for s in near for rid in stop_routes.get(s, ()) if rid} for n, near in town_near.items()}
    # every route_id sharing a key with a near one: one route number, however many registrations
    by_key = defaultdict(set)
    for rid, k in route_key.items():
        by_key[k].add(rid)
    needed = set()
    for rids in town_routes.values():
        for rid in rids:
            needed |= by_key[route_key.get(rid, rid)]
    trips = defaultdict(list)          # route_id -> [(trip_id, service_id)]
    for part in chunks(needed):
        for rid, sid, tid in con.execute(f"SELECT route_id, service_id, trip_id FROM trips "
                                         f"WHERE route_id IN ({','.join('?' * len(part))})", part):
            trips[rid].append((tid, sid))
    # each trip's stop sequence, read once for the whole tile
    seqs = defaultdict(list)
    tids = [t for v in trips.values() for t, _ in v]
    for part in chunks(tids):
        for tid, stop, n in con.execute(f"SELECT trip_id, stop_id, stop_sequence FROM stop_times "
                                        f"WHERE trip_id IN ({','.join('?' * len(part))})", part):
            seqs[tid].append((int(n or 0), stop))
    pattern, stops_of = {}, {}
    for t, v in seqs.items():
        seq = tuple(s for _, s in sorted(v))
        p = hashlib.sha1("|".join(seq).encode()).hexdigest()[:16]
        pattern[t] = p
        stops_of[p] = seq
    con.close()

    # Each route's trips per date and pattern, once for the tile: neighbouring towns share routes.
    route_days = {}

    def per_route(k):
        if k not in route_days:
            per_date, last = defaultdict(Counter), ""
            for rid in by_key[k]:
                for tid, sid in trips.get(rid, ()):
                    p = pattern.get(tid)
                    if not p:
                        continue                      # a skeleton trip: no stops in this slice
                    last = max(last, svc_last.get(sid, ""))
                    for day in svc.get(sid, ()):
                        per_date[day][p] += 1
            route_days[k] = (per_date, last)
        return route_days[k]

    def fp(name, w):
        types = defaultdict(list)                     # day type -> the window's dates of that type
        for d in windows[w]:
            types[DAY_TYPE[d.weekday()]].append(ymd(d))
        end = ymd(windows[w][-1])
        prof = {}
        for k in sorted({route_key.get(rid, rid) for rid in town_routes[name]}):
            per_date, last = per_route(k)
            entry = {}
            for t, dates in sorted(types.items()):
                total = [sum(per_date[d].values()) if d in per_date else 0 for d in dates]
                n = median(total)
                if not n:
                    continue                          # does not run on a typical day of this type
                pats = {p for d in dates if d in per_date for p in per_date[d]}
                typical = [p for p in pats if median([per_date[d][p] if d in per_date else 0 for d in dates])]
                served = sorted({stop for p in typical for stop in stops_of[p]})
                entry[t] = [band(n), hashlib.sha1("|".join(served).encode()).hexdigest()[:16]]
            if entry:
                prof[k] = {"days": entry, "endsInside": last < end}
        canon = json.dumps(prof, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canon.encode()).hexdigest(), sorted(prof)

    out, rebuild = {}, []
    for r in rows:
        name = r["name"]
        now, routes = fp(name, 0)
        ahead = {str(w): fp(name, w)[0] for w in AHEAD}
        coming = next((str(today + dt.timedelta(days=w)) for w in AHEAD if ahead[str(w)] != now), None)
        prev = state.get(name)
        why = []
        if plan.get("force"):
            why.append("force")
        if prev is None:
            why.append("new")
        else:
            why += reasons_of(prev, now, a.engine, today, a.age_days, feed_version)
        if name in asked:
            why.append("asked")
        if name in released:
            why.append("released")
        if prev is not None and prev.get("suppressed") and name not in suppressed:
            why.append("lifted")
        if name in suppressed:
            why = []
        out[name] = {"fingerprint": now, "ahead": ahead, "changeComing": coming, "routes": routes,
                     "centre": centres[name], "reasons": why}
        if why:
            rebuild.append(r)
    os.makedirs(a.out, exist_ok=True)
    dump_json({"_select": {"tile": a.tile, "today": plan["today"], "feedVersion": feed_version,
                           "engine": a.engine, "radiusKm": a.radius_km, "inScope": len(rows),
                           "rebuild": len(rebuild)}, **out}, os.path.join(a.out, "select.json"))
    with open(os.path.join(a.out, "rebuild.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rebuild)
    tally = Counter(x for v in out.values() for x in v["reasons"])
    print(f"{a.tile}: {len(rows)} towns in scope, {len(rebuild)} to rebuild"
          + (" (" + ", ".join(f"{k} {n}" for k, n in sorted(tally.items())) + ")" if tally else ""))
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as fh:
            fh.write(f"rebuild={len(rebuild)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
