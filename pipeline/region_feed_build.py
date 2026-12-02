#!/usr/bin/env python3
"""region_feed_build.py -- the bus database for one tile of towns, cut from the national BODS feed.

WHY. A GitHub-hosted runner has a 14 GB disk, and the engine's national database
(`national_feed_build.py`) is 23 GB. A tile's database holds only what a build of that tile's
towns can ask for, so it fits, and every question a build asks gets the answer the national
database would give. Plan C3, `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`
in buses-data.

WHAT IT KEEPS, and the engine question each clause answers:

  1. TILE STOPS: every stop within --radius-km of a tile town's ONS point (the centre check
     moves a centre at most 5 km, and S1's circle is 1.6 km past it), and every stop in the
     same 9-character ATCO block as one of those, because the chain query matches a town's
     blocks with `stop_id LIKE '<block>%'`.
  2. Every trip calling at a tile stop, with its whole chain (S1, the census, chains, times).
  3. Every trip of a route_id that has one (`hasGtfsShape` and the pattern counts read every
     trip of the route).
  4. Every other route of an operator (agency_name) that has one, as SKELETON trips: the trip
     rows and their calendars, with no stop_times and no shape points. The publication horizon
     counts an operator's routes over the whole feed and reads only agency, routes, trips and
     calendars; every other question joins stop_times, so a skeleton trip answers nothing
     else. Kept whole instead, these routes doubled a slice (measured 2 December 2026: one tile
     went from 1.1 to 8.3 million stop_times rows).
  and, from the national build, nothing that calls only at national (9xx) ATCO areas.

HOW. The same streaming passes as the engine's `national_feed_build.py`, whose tables, column
order, row order and indexes this copies exactly: the engine reads some answers with `LIMIT`
and no `ORDER BY`, so a slice must keep the feed's row order to give the same rows. Two extra
passes come first: stops (to find the tile stops) and stop_times (to find the trips).

WHERE IT WRITES. `<out>/bus.sqlite` and `<out>/feed_info.json`, the latter in the national
build's shape (so `sample_build.py run` reads the feed version from it) plus a `slice` record
naming the towns file, its SHA-256, the radius and the rule.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I region_feed_build.py --zip <all_gtfs.zip> --towns <tile.csv> --engine <engine assets>
           --out <folder> [--radius-km 10]

  <all_gtfs.zip>    BODS's national GTFS download, one feed version
  <tile.csv>        the tile's towns: the town list's columns, at least name, lat and lon
  <engine assets>   make-bus-leaflet/assets of the engine commit the builds run, whose
                    national_feed_build.py and gtfs_build.py this reads its layout from
  <folder>          receives bus.sqlite and feed_info.json; created if missing

Exit 0 built (the last line printed is the database's path), 1 failed, 2 bad arguments.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
import zipfile

DB_NAME = "bus.sqlite"
INFO_NAME = "feed_info.json"
GRID = 0.1           # degrees, for the stop-to-town search
BLOCK = 9            # characters of an ATCO code the chain query matches on


def km(a, b, c, d):
    x = math.radians(d - b) * math.cos(math.radians((a + c) / 2))
    return 6371 * math.hypot(x, math.radians(c - a))


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_towns(path):
    pts = []
    with open(path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            pts.append((float(r["lat"]), float(r["lon"])))
    if not pts:
        raise ValueError(f"{path}: no towns")
    return pts


def tile_stops(rows, pts, radius_km):
    """stops.txt rows -> the set of tile stop ids (clause 1)."""
    grid = {}
    for la, lo in pts:
        grid.setdefault((int(la // GRID), int(lo // GRID)), []).append((la, lo))
    ry = int(math.ceil(radius_km / 111 / GRID)) + 1
    rx = int(math.ceil(radius_km / 60 / GRID)) + 1     # a degree of longitude is over 60 km in England
    hdr = next(rows)
    si, la_i, lo_i = hdr.index("stop_id"), hdr.index("stop_lat"), hdr.index("stop_lon")
    all_ids, near = [], set()
    for r in rows:
        sid = r[si]
        all_ids.append(sid)
        try:
            la, lo = float(r[la_i]), float(r[lo_i])
        except (ValueError, IndexError):
            continue
        gy, gx = int(la // GRID), int(lo // GRID)
        hit = False
        for yy in range(gy - ry, gy + ry + 1):
            for xx in range(gx - rx, gx + rx + 1):
                for tla, tlo in grid.get((yy, xx), ()):
                    if km(la, lo, tla, tlo) <= radius_km:
                        hit = True
                        break
                if hit:
                    break
            if hit:
                break
        if hit:
            near.add(sid)
    blocks = {s[:BLOCK] for s in near}
    return near | {s for s in all_ids if s[:BLOCK] in blocks}, len(near)


def build(zip_path, towns_path, engine, out_dir, radius_km, log=print):
    sys.path.insert(0, os.path.abspath(engine))
    import national_feed_build as nfb      # the engine's own layout: TABLES, INDEXES, readers
    TABLES = nfb.TABLES
    t0 = time.time()

    def say(m):
        log(f"{m} ({round(time.time() - t0)}s)")

    pts = load_towns(towns_path)
    zf = zipfile.ZipFile(zip_path)
    info = nfb.feed_info(zf)
    version = (info.get("feed_version") or "").strip()
    if not version:
        raise ValueError(f"{zip_path}: feed_info.txt has no feed_version")

    stops, n_near = tile_stops(nfb._rows(zf, "stops.txt"), pts, radius_km)
    say(f"towns: {len(pts)}; tile stops: {len(stops)} ({n_near} within {radius_km:g} km, the rest by ATCO block)")

    # stop_times: trips the national build keeps, and of those the ones calling at a tile stop
    it = nfb._rows(zf, "stop_times.txt")
    hdr = next(it)
    ti, si = hdr.index("trip_id"), hdr.index("stop_id")
    national, seed = set(), set()
    for r in it:
        t, s = r[ti], r[si]
        if not s.startswith(nfb.NATIONAL_AREA):
            national.add(t)
        if s in stops:
            seed.add(t)
    seed &= national
    say(f"trips: {len(national)} kept nationally, {len(seed)} call at a tile stop")

    # route and operator closure
    it = nfb._rows(zf, "trips.txt")
    hdr = next(it)
    ti, ri = hdr.index("trip_id"), hdr.index("route_id")
    trip_route = {}
    for r in it:
        if r[ti] in national:
            trip_route[r[ti]] = r[ri]
    seed_routes = {trip_route[t] for t in seed if t in trip_route}
    it = nfb._rows(zf, "routes.txt")
    hdr = next(it)
    ri, ai = hdr.index("route_id"), (hdr.index("agency_id") if "agency_id" in hdr else None)
    route_agency = {r[ri]: (r[ai] if ai is not None and ai < len(r) else "") for r in it}
    it = nfb._rows(zf, "agency.txt")
    hdr = next(it)
    ai, ni = hdr.index("agency_id"), hdr.index("agency_name")
    agency_name = {r[ai]: r[ni] for r in it}
    names = {agency_name.get(route_agency.get(rt), "") for rt in seed_routes}
    op_routes = {rt for rt, ag in route_agency.items() if agency_name.get(ag, "") in names} | seed_routes
    full = {t for t, rt in trip_route.items() if rt in seed_routes}
    keep = {t for t, rt in trip_route.items() if rt in op_routes}
    del national, trip_route
    say(f"routes: {len(seed_routes)} call at a tile stop, {len(full)} trips kept whole; "
        f"{len(op_routes) - len(seed_routes)} more of their {len(names)} operators' routes kept as "
        f"{len(keep) - len(full)} skeleton trips (no stop_times, no shape points)")

    os.makedirs(out_dir, exist_ok=True)
    final = os.path.join(out_dir, DB_NAME)
    part = final + ".partial"
    if os.path.exists(part):
        os.remove(part)
    con = sqlite3.connect(part)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    for tbl, cols in TABLES.items():
        con.execute(f"CREATE TABLE {tbl} ({','.join(c + ' TEXT' for c in cols)})")

    def load(tbl, pred):
        cols = TABLES[tbl]
        try:
            it = nfb._rows(zf, tbl + ".txt")
        except KeyError:
            say(f"{tbl}: not in the feed")
            return
        hdr = next(it)
        idx = [hdr.index(c) if c in hdr else None for c in cols]
        ins = f"INSERT INTO {tbl} VALUES ({','.join('?' * len(cols))})"
        batch, n = [], 0
        for r in it:
            rec = tuple(r[i] if (i is not None and i < len(r)) else None for i in idx)
            if pred(rec):
                batch.append(rec)
                n += 1
                if len(batch) >= 50000:
                    con.executemany(ins, batch)
                    batch = []
        if batch:
            con.executemany(ins, batch)
        con.commit()
        say(f"{tbl}: {n}")

    # the national build's order of loads and predicates, with `keep` in place of its keep set
    load("trips", lambda r: r[2] in keep)
    trips = con.execute("SELECT route_id, service_id, shape_id, trip_id FROM trips").fetchall()
    route_ids = {t[0] for t in trips}
    svc = {t[1] for t in trips}
    shape_ids = {t[2] for t in trips if t[2] and t[3] in full}
    del trips
    load("stop_times", lambda r: r[0] in full)
    stop_ids = {x[0] for x in con.execute("SELECT DISTINCT stop_id FROM stop_times")}
    load("routes", lambda r: r[0] in route_ids)
    agency_ids = {x[0] for x in con.execute("SELECT DISTINCT agency_id FROM routes")}
    load("agency", lambda r: r[0] in agency_ids)
    load("calendar", lambda r: r[0] in svc)
    load("calendar_dates", lambda r: r[0] in svc)
    load("stops", lambda r: r[0] in stop_ids)
    load("shapes", lambda r: r[0] in shape_ids)
    for stmt in nfb.INDEXES:
        con.execute(stmt)
    con.commit()
    counts = {tb: con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0] for tb in TABLES}
    con.close()
    if os.path.exists(final):
        os.remove(final)
    os.replace(part, final)
    side = {"built": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0),
            "source_zip": os.path.basename(zip_path), "feed_info": info,
            "rule": "a tile's slice of the national build: see slice",
            "slice": {"towns": os.path.basename(towns_path), "townsSha256": sha256(towns_path),
                      "townCount": len(pts), "radiusKm": radius_km, "tileStops": len(stops),
                      "rule": "whole: every trip of a route with a trip calling within radiusKm of a tile "
                              "town or in the same 9-character ATCO block; skeleton (trip rows and "
                              "calendars only): every other route of those routes' operators; less "
                              "trips calling only at national (9xx) areas; feed row order kept"},
            "counts": counts, "size_mb": round(os.path.getsize(final) / 1e6, 1),
            "builder": "busmaps pipeline/region_feed_build.py"}
    with open(os.path.join(out_dir, INFO_NAME), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(side, fh, indent=1)
        fh.write("\n")
    say(f"counts: {counts} size MB: {side['size_mb']}")
    return final


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", required=True)
    ap.add_argument("--towns", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--radius-km", type=float, default=10.0)
    a = ap.parse_args(argv)
    for p, what in ((a.zip, "--zip"), (a.towns, "--towns")):
        if not os.path.isfile(p):
            print(f"{what} {p!r} is not a file", file=sys.stderr)
            return 2
    if not os.path.isfile(os.path.join(a.engine, "national_feed_build.py")):
        print(f"--engine {a.engine!r} has no national_feed_build.py", file=sys.stderr)
        return 2
    try:
        path = build(a.zip, a.towns, a.engine, a.out, a.radius_km, log=lambda m: print(m, flush=True))
    except (ValueError, KeyError) as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
