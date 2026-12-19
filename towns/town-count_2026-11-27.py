#!/usr/bin/env python3
"""How many English towns could carry a BusMaps.uk sheet? Count, then sample.

Written 2026-11-27. The result and the reasoning are in `BusMapsUK/Every English
town, unattended - the plan 2026-11-30.md` (the original note is at commit 172f65ab). Reads two open datasets and writes one CSV row per
English 2022 built-up area, plus a seeded random sample of the qualifying ones.

  * the ONS Index of Place Names in Great Britain (2024 edition, OGL) -- the BUA
    rows give each built-up area a name, district and centre point;
  * the national BODS GTFS feed (OGL) -- every registered local bus service in
    England.

A route COUNTS at a place when it calls at a stop within R km of the place's
centre and is REGULAR there in the reference week: active on at least 5 of the 7
days and at least 20 distinct journeys over the week (both directions summed).
That threshold shuts out school runs (about 10 a week) and weekly shopper buses.
A journey filed more than once under different service ids is counted once:
journeys are de-duplicated on (route, direction, first departure time inside
the radius, days of the week it runs).

A place QUALIFIES at R when it has at least 2 regular routes.

A built-up area in more than one district has one ONS row, and one point, per
district, in alphabetical order. Its routes must be counted round the part that
is the town: St Neots was measured in a Bedford corner of it, and Telford 8 km
out, in Shropshire, with no regular route near (found 16 December 2026). --main names
each such town's main district, which main_district.py works out: the point is
that district's, and the `district` column is in its order, main one first, which
the site relies on to name the right council. Without --main both follow the
alphabet. A town in more than one district that --main lacks, or gives other
districts, stops the run: the evidence is then for another edition of the index.

The ONS point is not where the town's sheet is drawn: the engine moves about one in seventeen.
--centres names the centre the engine uses for each town, which engine_centres.py works out, and
the routes are counted round that; `lat` and `lon` stay the ONS point, which the build gives the
engine to check, and `centre_lat`, `centre_lon` and `centre_source` say where the count was made.
A town the engine refuses a centre is counted at its ONS point, `centre_source` refused. A
--centres file made from other points, or lacking a town, stops the run.

Run from anywhere (the paths are arguments; there are no defaults):
  python -I town-count_2026-11-27.py --ipn <IPN csv> --gtfs <all_gtfs.zip>
      --week 2026-11-30 --out <dir> [--main <main-district.csv>] [--centres <centres.csv>]
<IPN csv> is IPN_GB_2024.csv from the zip at the URL in
community-bus-maps/src/search/data/places-source.json; <all_gtfs.zip> is
https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/all/ ;
--week is the Monday of the reference week; <dir> receives town-count.csv and
sample.csv; <main-district.csv> is main_district.py's evidence file,
main-district_2026-12-16.csv beside this script, its `district` column read;
<centres.csv> is engine_centres.py's output, centres_2026-12-16.csv beside this script.
"""
import argparse, csv, io, math, os, random, sys, zipfile, datetime
from collections import defaultdict

RADII = (0.6, 1.0, 1.6)        # km; 1.0 is the headline, the others show sensitivity
MIN_DAYS, MIN_JOURNEYS, MIN_ROUTES = 5, 20, 2
SEED, SAMPLE_N = 20261127, 30

# The twelve towns already built, as (BUA name, district) -- excluded from the
# sample because Phase 1 asks about towns never built. The Shelfords is three
# parishes; its BUAs are matched by name.
# Names are the IPN's own, disambiguators included; a BUA split across districts
# lists them all, so the district is matched as a substring.
BUILT = {("St Ives (Huntingdonshire)", "Huntingdonshire"), ("March", "Fenland"),
         ("Huntingdon", "Huntingdonshire"), ("Wisbech", "Fenland"), ("St Neots", "Huntingdonshire"),
         ("Ramsey", "Huntingdonshire"), ("Chatteris", "Fenland"), ("Soham", "East Cambridgeshire"),
         ("Whittlesey", "Fenland"), ("High Wycombe", "Buckinghamshire"),
         ("Beaconsfield", "Buckinghamshire"), ("Great Shelford and Stapleford", "South Cambridgeshire"),
         ("Little Shelford", "South Cambridgeshire")}


def is_built(name, districts):
    return any(name == n and d in districts for n, d in BUILT)


def fix(s):
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def read_main(path):
    """BUA code -> its districts, the main one first (main_district.py's evidence file)."""
    with open(path, encoding="utf-8", newline="") as f:
        return {r["code"]: r["district"].split(" / ") for r in csv.DictReader(f)}


def load_buas(path, main=None):
    """Every English BUA with its point: its main district's part by `main`, else its first part."""
    with open(path, encoding="latin-1", newline="") as f:
        rd = csv.reader(f)
        hdr = [h.strip().lower() for h in next(rd)]
        col = {h: i for i, h in enumerate(hdr)}
        need = ["place23nm", "descnm", "ctry23nm", "lad23nm", "lat", "long"]
        miss = [n for n in need if n not in col]
        if miss:
            sys.exit(f"IPN CSV lacks columns {miss}; header was {hdr[:40]}")
        code = col.get("bua22cd")
        seen, out = {}, []
        for r in rd:
            if r[col["descnm"]] != "BUA" or r[col["ctry23nm"]] != "England":
                continue
            name, lad = fix(r[col["place23nm"]]), fix(r[col["lad23nm"]])
            lat, lon = float(r[col["lat"]]), float(r[col["long"]])
            # one row per 2022 built-up area: a BUA split across districts has
            # one IPN row per part, all sharing its bua22cd
            key = r[code] if code is not None and r[code] else (name, round(lat, 3), round(lon, 3))
            if key in seen:
                b = seen[key]   # another part of a split BUA: add the district and its point
                if lad not in b["lad"].split(" / "):
                    b["lad"] += " / " + lad
                b["parts"].setdefault(lad, (lat, lon))
                continue
            seen[key] = {"name": name, "lad": lad, "lat": lat, "lon": lon,
                         "code": r[code] if code is not None else "", "parts": {lad: (lat, lon)}}
            out.append(seen[key])
    for b in out if main is not None else ():
        if len(b["parts"]) > 1:
            order = main.get(b["code"], [])
            if sorted(order) != sorted(b["parts"]):
                sys.exit(f"--main has {' / '.join(order) or 'no row'} for {b['name']} ({b['code']}), and the ONS "
                         f"index has {b['lad']}: run main_district.py again")
            b["lad"], (b["lat"], b["lon"]) = " / ".join(order), b["parts"][order[0]]
    return out


def place_centres(buas, path):
    """Give each BUA the point its routes are counted round, from engine_centres.py's file."""
    with open(path, encoding="utf-8", newline="") as f:
        rows = {r["code"]: r for r in csv.DictReader(f)}
    for b in buas:
        r = rows.get(b["code"])
        if r is None or (r["ons_lat"], r["ons_lon"]) != (f'{b["lat"]:.5f}', f'{b["lon"]:.5f}'):
            sys.exit(f"--centres has {'no row' if r is None else 'another ONS point'} for {b['name']} "
                     f"({b['code']}): run engine_centres.py again")
        b["source"] = r["source"]
        if r["source"] not in ("ons", "refused"):     # those two are counted at the ONS point itself
            b["at"] = (float(r["lat"]), float(r["lon"]))


def shown(sigs):
    """The spelling most of a place's journeys on a route are filed under; on a tie, the first in
    code-point order, which puts X81 before x81."""
    days = defaultdict(int)
    for (_dir, _dep, m), spelling in sigs.items():
        days[spelling] += bin(m).count("1")
    return min(days, key=lambda sp: (-days[sp], sp))


def km(lat1, lon1, lat2, lon2):
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return 6371.0 * math.hypot(x, y)


def reader(zf, name):
    return csv.DictReader(io.TextIOWrapper(zf.open(name), encoding="utf-8-sig", newline=""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ipn", required=True); ap.add_argument("--gtfs", required=True)
    ap.add_argument("--week", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--main"); ap.add_argument("--centres")
    a = ap.parse_args()
    monday = datetime.date.fromisoformat(a.week)
    if monday.weekday() != 0:
        sys.exit("--week must be a Monday")
    days = [monday + datetime.timedelta(d) for d in range(7)]
    ymd = [d.strftime("%Y%m%d") for d in days]

    buas = load_buas(a.ipn, read_main(a.main) if a.main else None)
    print(f"English BUAs: {len(buas)}", file=sys.stderr)
    if a.centres:
        place_centres(buas, a.centres)
    at = [b.get("at") or (b["lat"], b["lon"]) for b in buas]

    zf = zipfile.ZipFile(a.gtfs)
    rmax = max(RADII)
    # grid of BUAs, 0.05 deg cells
    grid = defaultdict(list)
    for i, (la, lo) in enumerate(at):
        grid[(int(la / 0.05), int(lo / 0.05))].append(i)
    stop_hits = {}   # stop_id -> [(bua, dist)]
    nstops = 0
    for s in reader(zf, "stops.txt"):
        nstops += 1
        try:
            la, lo = float(s["stop_lat"]), float(s["stop_lon"])
        except (ValueError, KeyError):
            continue
        gy, gx = int(la / 0.05), int(lo / 0.05)
        hits = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for i in grid.get((gy + dy, gx + dx), ()):
                    d = km(la, lo, *at[i])
                    if d <= rmax:
                        hits.append((i, d))
        if hits:
            stop_hits[s["stop_id"]] = hits
    print(f"stops: {nstops}, within {rmax} km of a BUA centre: {len(stop_hits)}", file=sys.stderr)

    # service -> 7-bit mask of days active in the reference week
    mask = defaultdict(int)
    if "calendar.txt" in zf.namelist():
        wd = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        for c in reader(zf, "calendar.txt"):
            m = 0
            for k in range(7):
                if c[wd[k]] == "1" and c["start_date"] <= ymd[k] <= c["end_date"]:
                    m |= 1 << k
            mask[c["service_id"]] = m
    if "calendar_dates.txt" in zf.namelist():
        idx = {d: k for k, d in enumerate(ymd)}
        for c in reader(zf, "calendar_dates.txt"):
            k = idx.get(c["date"])
            if k is None:
                continue
            if c["exception_type"] == "1":
                mask[c["service_id"]] |= 1 << k
            elif c["exception_type"] == "2":
                mask[c["service_id"]] &= ~(1 << k)

    agency = {g["agency_id"]: g.get("agency_name", g["agency_id"]) for g in reader(zf, "agency.txt")}
    # Buses only: the national feed also carries TfL's Underground and DLR (seen
    # on the first run, 2026-11-27, as 55 "routes" in the City of London). GTFS
    # route_type 3 is bus; 700-799 are the extended bus types.
    # A route is identified by its NUMBER, not number + operator: the West
    # Midlands files the same 16 under two operator names, which counted twice.
    # And regardless of case (site-readiness review C-07, 19 December 2026): the
    # Welsh border's x81 and X81, and x76 and X76, are one route each, and five
    # places qualified only by counting them as two. The list shows, for each
    # place, the spelling most of its journeys there are filed under.
    route, agencies, skipped, spelt = {}, defaultdict(set), 0, {}
    for r in reader(zf, "routes.txt"):
        try:
            rtype = int(r.get("route_type", "3") or 3)
        except ValueError:
            rtype = 3
        if not (rtype == 3 or 700 <= rtype <= 799):
            skipped += 1
            continue
        spelling = r.get("route_short_name") or r.get("route_long_name") or r["route_id"]
        num = spelling.upper()
        spelt[r["route_id"]] = spelling
        route[r["route_id"]] = num
        agencies[num].add(agency.get(r.get("agency_id", ""), r.get("agency_id", "")))
    print(f"bus routes: {len(route)}, non-bus routes skipped: {skipped}", file=sys.stderr)
    trip = {}
    for t in reader(zf, "trips.txt"):
        m = mask.get(t["service_id"], 0)
        if m and t["route_id"] in route:
            trip[t["trip_id"]] = (route[t["route_id"]], t.get("direction_id", ""), m, spelt[t["route_id"]])
    print(f"trips running in the week of {a.week}: {len(trip)}", file=sys.stderr)

    # (radius index, bua, route) -> set of journey signatures
    sig = defaultdict(dict)   # ... -> {journey signature: the spelling it was filed under}

    def flush(tid, first):
        if tid is None or not first:
            return
        rt, direction, m, spelling = trip[tid]
        for (ri, b), dep in first.items():
            sig[(ri, b, rt)].setdefault((direction, dep, m), spelling)

    # stop_times.txt is the bulk of the feed (6.4 GB on 2026-11-27): plain
    # csv.reader with column indexes, not DictReader
    rd = csv.reader(io.TextIOWrapper(zf.open("stop_times.txt"), encoding="utf-8-sig", newline=""))
    h = next(rd); c = {k: i for i, k in enumerate(h)}
    i_trip, i_stop, i_dep, i_arr = c["trip_id"], c["stop_id"], c.get("departure_time"), c.get("arrival_time")
    cur, first, n, live = None, {}, 0, False
    for st in rd:
        n += 1
        if n % 10_000_000 == 0:
            print(f"  stop_times rows: {n:,}", file=sys.stderr)
        tid = st[i_trip]
        if tid != cur:
            if live:
                flush(cur, first)
            cur, first, live = tid, {}, tid in trip
        if not live:
            continue
        hits = stop_hits.get(st[i_stop])
        if not hits:
            continue
        dep = (st[i_dep] if i_dep is not None else "") or (st[i_arr] if i_arr is not None else "")
        for b, d in hits:
            for ri, r in enumerate(RADII):
                if d <= r:
                    k = (ri, b)
                    if k not in first or dep < first[k]:
                        first[k] = dep
    if live:
        flush(cur, first)
    print(f"stop_times rows: {n:,}", file=sys.stderr)

    # regular routes per (radius, bua)
    regular = defaultdict(list)
    for (ri, b, rt), sigs in sig.items():
        m_all, journeys = 0, 0
        for (_dir, _dep, m) in sigs:
            m_all |= m
            journeys += bin(m).count("1")
        if bin(m_all).count("1") >= MIN_DAYS and journeys >= MIN_JOURNEYS:
            regular[(ri, b)].append((rt, journeys))

    os.makedirs(a.out, exist_ok=True)
    rows = []
    for i, b in enumerate(buas):
        row = {"code": b["code"], "name": b["name"], "district": b["lad"],
               "lat": f'{b["lat"]:.5f}', "lon": f'{b["lon"]:.5f}',
               **({"centre_lat": f"{at[i][0]:.5f}", "centre_lon": f"{at[i][1]:.5f}",
                   "centre_source": b["source"]} if a.centres else {}),
               "built": "yes" if is_built(b["name"], b["lad"]) else ""}
        for ri, r in enumerate(RADII):
            row[f"routes_{r}km"] = len(regular.get((ri, i), []))
        top = sorted(regular.get((RADII.index(1.0), i), []), key=lambda x: -x[1])
        row["routes_1.0km_list"] = "; ".join(f"{shown(sig[(RADII.index(1.0), i, rt)])} ({j}/wk)" for rt, j in top)
        rows.append(row)
    rows.sort(key=lambda r: (r["name"], r["district"]))
    with open(os.path.join(a.out, "town-count.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader(); w.writerows(rows)

    for r in RADII:
        q = sum(1 for x in rows if x[f"routes_{r}km"] >= MIN_ROUTES)
        print(f"qualifying at {r} km: {q}", file=sys.stderr)

    pool = [x for x in rows if x["routes_1.0km"] >= MIN_ROUTES and not x["built"]]
    sample = random.Random(SEED).sample(pool, SAMPLE_N)
    with open(os.path.join(a.out, "sample.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader(); w.writerows(sample)
    print(f"sample: {SAMPLE_N} of {len(pool)} qualifying unbuilt places, seed {SEED}", file=sys.stderr)


if __name__ == "__main__":
    main()
