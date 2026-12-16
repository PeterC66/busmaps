#!/usr/bin/env python3
"""main_district.py -- put each town's MAIN district first in the town list's `district` column.

WHY. A built-up area that crosses a boundary has one row per district in the ONS Index of Place
Names, in alphabetical order, and town-count_<date>.py joined them in that order: St Neots was
"Bedford / Huntingdonshire", so its page named Bedford Borough Council, whose corner of the town is
a few streets. The site names the authority of the FIRST district (build_site.py, council_line), so
the order has to mean something. Found 16 December 2026.

THE RULE, for a town in more than one district. The first of these that gives an answer:

  hand      BY_HAND below, the few towns the evidence gets wrong, each with its reason;
  stops     the district with most of the bus stops NaPTAN files under the town's own name (its
            locality, parent locality or town), within 10 km, each stop placed in a district by
            OpenStreetMap's boundaries -- when that is at least 60% of them;
  bracket   the district ONS puts in the name to tell two towns apart, "Normanton (South Kesteven)";
  locality  the district the ONS index gives the locality of that name (its LOC row);
  most      the same stops, whatever the share;
  area      the district of the parish, ward or district of that name (London's boroughs, mostly);
  near      the district with most stops within 1 km of the town's ONS points;
  listed    none of these: most stops by either count, then the alphabet.

A tie is no answer. A name in two parts ("Ash and Ash Vale") is looked up whole, then by its parts.
The other districts follow, most stops first. Only the order inside the column changes: no row
moves, no district is added or dropped. The evidence for every such town goes to its own CSV.

A district whose boundary is missing from the extract (Shropshire, whose outline Geofabrik's England
extract cuts at the Welsh border) is given the stops inside no other of the town's districts whose
nearest place in the ONS index is in it.

Run from the `towns` folder of a checkout of this repository, in two steps. `-E -P` in the first and
not `-I`, because osmium may be installed for the user only; the second needs nothing installed.

    python -E -P main_district.py boundaries --pbf <extract.osm.pbf> --out <boundaries.json>
    python -I main_district.py order --towns <town list.csv> --ipn <IPN csv> --naptan <naptan.sqlite>
        --boundaries <boundaries.json> --evidence <evidence.csv> [--apply]

  <extract.osm.pbf>   Geofabrik's England extract, https://download.geofabrik.de/europe/united-kingdom/
  <boundaries.json>   written by the first step, read by the second; 4 minutes, not kept in git
  <town list.csv>     towns/town-count_<date>.csv, rewritten in place, with --apply only
  <IPN csv>           IPN_GB_2024.csv, as for town-count_<date>.py
  <naptan.sqlite>     the engine's naptan_build.py --all output, the build's own stop register
  <evidence.csv>      receives one row per town in more than one district

Exit 0 done, 2 bad arguments or inputs.
"""
import argparse
import csv
import io
import json
import math
import re
import sqlite3
import sys
from collections import Counter, defaultdict

# The towns the evidence gets wrong: code -> (main district, why). Checked 16 December 2026.
BY_HAND = {
    "E63006273": ("Test Valley", "Plaitford is in Hampshire; 6 of the 10 stops filed under it are over the Wiltshire border"),
    "E63000274": ("Stockton-on-Tees", "Wynyard is in Stockton and Hartlepool; the 2 stops filed under it are in County Durham"),
}
NAMED_KM, NEAR_KM, SHARE = 10.0, 1.0, 0.6
BUS_STOPS = ("BCT", "BCS", "BCQ", "BST")       # NaPTAN's on-street, bay and bus-station types
AREAS = ("PAR", "WD", "NMD", "UA", "MD", "LONB")
BAND = 0.002                                   # degrees of latitude, the edge index's bucket
CELL = 0.05                                    # degrees, the place and stop grids


def norm(s):
    return re.sub(r"[^a-z]", "", (s or "").lower().replace("&", "and").replace("saint ", "st "))


def names_of(name):
    """The names to look a town up by, best first: the bare name, then its parts."""
    bare = re.sub(r"\s*\(.*\)", "", name).strip()
    parts = [norm(p) for p in re.split(r" and |/|, ", bare)]
    return [[norm(bare)]] + ([parts] if len(parts) > 1 else [])


def km(a, b):
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371.0 * math.hypot(x, math.radians(b[0] - a[0]))


def winner(counts):
    """The key counted most, or None when there is none or a tie."""
    m = counts.most_common(2)
    return None if not m or (len(m) == 2 and m[0][1] == m[1][1]) else m[0][0]


def decide(districts, named, bracket, locality, area, near, hand=None):
    """(districts with the main one first, which rule chose it). `bracket` is the bracket in the
    town's name, or ""; `named`, `locality`, `area` and `near` are Counters by district. See THE RULE."""
    by_stops = sorted(districts, key=lambda d: (-named[d], -near[d], d))
    top = winner(named)
    share = named[top] / sum(named.values()) if top else 0
    for why, d in (("hand", hand), ("stops", top if share >= SHARE else None),
                   ("bracket", bracket), ("locality", winner(locality)),
                   ("most", top), ("area", winner(area)), ("near", winner(near))):
        if d in districts:
            return [d] + [x for x in by_stops if x != d], why
    return by_stops, "listed"


class Area:
    """A district's boundary: its rings' edges in bands of latitude, so a point meets only a few."""

    def __init__(self, rings):
        self.bands = defaultdict(list)
        for ring in rings:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                if y1 != y2:
                    for b in range(math.floor(min(y1, y2) / BAND), math.floor(max(y1, y2) / BAND) + 1):
                        self.bands[b].append((x1, y1, x2, y2))

    def __contains__(self, point):
        lat, lon = point
        odd = False
        for x1, y1, x2, y2 in self.bands.get(math.floor(lat / BAND), ()):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                odd = not odd
        return odd


class Grid:
    """Points by cell. `items` are (lat, lon, value)."""

    def __init__(self, items):
        self.cells = defaultdict(list)
        for it in items:
            self.cells[self.cell(it)].append(it)

    @staticmethod
    def cell(p):
        return math.floor(p[0] / CELL), math.floor(p[1] / CELL)

    def around(self, p):
        y, x = self.cell(p)
        return [it for dy in (-1, 0, 1) for dx in (-1, 0, 1) for it in self.cells.get((y + dy, x + dx), ())]

    def nearest(self, p):
        found = self.around(p)
        return min(found, key=lambda it: km(p, it))[2] if found else None


def read_ipn(path):
    """(towns' points by code, localities by name, areas by name, every place, district codes)."""
    points, locs, areas, places, codes = defaultdict(list), defaultdict(list), defaultdict(list), [], {}
    with open(path, encoding="cp1252", newline="") as f:
        for r in csv.DictReader(f):
            if r["ctry23nm"] != "England" or not r["lad23nm"]:
                continue
            at, d, kind = (float(r["lat"]), float(r["long"])), r["lad23nm"], r["descnm"]
            codes[d] = r["lad23cd"]
            if kind == "BUA":
                points[r["bua22cd"]].append(at)
            elif kind == "LOC":
                locs[norm(r["place23nm"])].append((*at, d))
            elif kind in AREAS:
                areas[norm(r["place23nm"])].append((*at, d))
            if kind in ("LOC", "PAR"):
                places.append((*at, d))
    return points, locs, areas, Grid(places), codes


def read_stops(path):
    """(every bus stop's point, those points by each name NaPTAN files the stop under)."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    q = ("select lat, lon, LocalityName, ParentLocalityName, Town from naptan where lat is not null "
         f"and StopType in ({','.join('?' * len(BUS_STOPS))}) order by ATCOCode")
    pts, named = [], defaultdict(list)
    for la, lo, *names in db.execute(q, BUS_STOPS):
        pts.append((la, lo, None))
        for n in {norm(x) for x in names} - {""}:
            named[n].append((la, lo))
    db.close()
    return Grid(pts), named


def district_at(p, districts, areas, places):
    """Which of the town's districts a stop is in, or None."""
    for d in districts:
        if d in areas and p in areas[d]:
            return d
    d = places.nearest(p) if any(x not in areas for x in districts) else None
    return d if d in districts and d not in areas else None


def evidence(name, districts, points, ipn, stops, areas):
    """decide()'s four counts for one town."""
    _pts, locs, admin, places, _codes = ipn
    grid, named = stops
    within = lambda p, r: any(km(p, q) <= r for q in points)

    def by_name(index, place):
        for names in names_of(name):
            c = Counter(place(p) for n in names for p in index.get(n, ()) if within(p, NAMED_KM))
            c = Counter({d: k for d, k in c.items() if d in districts})
            if c:
                return c
        return Counter()

    at = lambda p: district_at(p, districts, areas, places)
    close = {p[:2] for q in points for p in grid.around(q) if km(p, q) <= NEAR_KM}
    near = Counter(d for d in map(at, sorted(close)) if d)
    return by_name(named, at), by_name(locs, lambda p: p[2]), by_name(admin, lambda p: p[2]), near


def order(a):
    with open(a.towns, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        cols, rows = rd.fieldnames, list(rd)
    ipn = read_ipn(a.ipn)
    codes = ipn[4]
    with open(a.boundaries, encoding="utf-8") as f:
        shapes = json.load(f)
    stops = read_stops(a.naptan)
    areas, lacking, out, moved = {}, set(), [], 0
    for r in rows:
        ds = r["district"].split(" / ")
        if len(ds) < 2:
            continue
        for d in ds:
            key = codes.get(d) if codes.get(d) in shapes else norm(d)
            if key not in shapes:
                lacking.add(d)
            elif d not in areas:
                areas[d] = Area(shapes[key])
        named, loc, area, near = evidence(r["name"], ds, ipn[0][r["code"]], ipn, stops, areas)
        bracket = (re.search(r"\(([^)]*)\)", r["name"]) or ["", ""])[1]
        new, why = decide(ds, named, bracket, loc, area, near, BY_HAND.get(r["code"], [None])[0])
        moved += new != ds
        r["district"] = " / ".join(new)
        said = lambda c: "; ".join(f"{d} {n}" for d, n in sorted(c.items(), key=lambda x: (-x[1], x[0])))
        out.append({"code": r["code"], "name": r["name"], "district": r["district"], "rule": why,
                    "stops_named": said(named), "ons_locality": said(loc), "ons_area": said(area),
                    "stops_1km": said(near)})
    print(f"{len(out)} towns in more than one district, {moved} re-ordered; by rule: "
          + ", ".join(f"{k} {n}" for k, n in Counter(x['rule'] for x in out).most_common()), file=sys.stderr)
    if lacking:
        print(f"no boundary for: {', '.join(sorted(lacking))}", file=sys.stderr)
    write(a.evidence, list(out[0]) if out else ["code"], out)
    if a.apply:
        write(a.towns, cols, rows)
    else:
        print("the town list is unchanged: add --apply to write it", file=sys.stderr)
    return 0


def write(path, cols, rows):
    s = io.StringIO()
    w = csv.DictWriter(s, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(s.getvalue())


def boundaries(a):
    """Every English district's rings, by its ONS code (OpenStreetMap's ref:gss), or by its name where
    OpenStreetMap has no code for it: eleven did not on 28 November 2026, Stafford and Warwick among
    them. Levels 6 and 8 are the counties and districts; parishes, which share names, are level 10."""
    import osmium
    fab, out = osmium.geom.GeoJSONFactory(), {}
    admin = osmium.filter.TagFilter(("boundary", "administrative"))
    for o in osmium.FileProcessor(a.pbf).with_areas(admin).with_filter(admin):
        if o.is_area() and not o.from_way() and o.tags.get("admin_level") in ("6", "8"):
            out[o.tags.get("ref:gss") or norm(o.tags.get("name"))] = [ring for poly in json.loads(fab.create_multipolygon(o))["coordinates"] for ring in poly]
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f)
    print(f"{len(out)} district boundaries", file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Put each town's main district first in the town list.")
    sub = ap.add_subparsers(dest="what", required=True)
    b = sub.add_parser("boundaries")
    b.add_argument("--pbf", required=True)
    b.add_argument("--out", required=True)
    b.set_defaults(run=boundaries)
    o = sub.add_parser("order")
    for x in ("towns", "ipn", "naptan", "boundaries", "evidence"):
        o.add_argument("--" + x, required=True)
    o.add_argument("--apply", action="store_true")
    o.set_defaults(run=order)
    a = ap.parse_args(argv)
    return a.run(a)


if __name__ == "__main__":
    sys.exit(main())
