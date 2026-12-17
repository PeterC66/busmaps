#!/usr/bin/env python3
"""engine_centres.py -- the centre the engine would draw each town round, for town-count_<date>.py.

WHY. The build does not draw a town round its ONS point. The engine checks that point against the
town's name first (centre_check.py) and moves it when it lies in a neighbour, or when a large town's
buses meet elsewhere. The count used the ONS point, so it measured a place no sheet is of: Bridgwater
had 1 route at its point, in Durleigh, and 7 where its sheet is drawn. Found 16 December 2026, when
414 of the 7,101 towns were found to move.

WHAT IT DOES. It calls the engine's own resolve_town() for every town, with the point, the district
and the hand file the build gives it, so the count and the build cannot disagree:

  ons       the ONS point stands;
  name      the middle of the stops filed under the town's name;
  hub       a large town, where its buses meet;
  meet      any other town, where its buses meet, when OpenStreetMap puts the town there too;
  hand      centres-by-hand.csv, the towns the rule gets wrong, each with its reason;
  refused   the engine would not draw it. It has no centre, and is counted at its ONS point, so a
            town with buses keeps its place on the list and its page, which says why it has no map.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I engine_centres.py --ipn <IPN csv> --main <main-district.csv> --engine <engine assets>
           --naptan <naptan.sqlite> --db <bus.sqlite> --osm <osm.sqlite> --hand <centres-by-hand.csv> --out <centres.csv>

  <IPN csv>              IPN_GB_2024.csv, as for town-count_<date>.py
  <main-district.csv>    main-district_2026-12-16.csv beside this script
  <engine assets>        make-bus-leaflet/assets of the engine commit build.yml pins (1.2.8 or later)
  <naptan.sqlite>        the engine's naptan_build.py --all output
  <bus.sqlite>           the engine's national_feed_build.py output, for the feed the count reads
  <osm.sqlite>           the engine's osm_index.py output, the index the build also reads
  <centres-by-hand.csv>  beside this script, the file the build also reads
  <centres.csv>          receives one row per town, which town-count_<date>.py reads as --centres

Exit 0 written, 2 bad arguments or inputs.
"""
import argparse
import csv
import functools
import glob
import importlib.util
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ["code", "name", "ons_lat", "ons_lon", "source", "lat", "lon", "km_moved", "why"]


def town_count():
    spec = importlib.util.spec_from_file_location("town_count", sorted(glob.glob(os.path.join(HERE, "town-count_*.py")))[-1])
    tc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tc)
    return tc


def row_of(town, answer, km):
    """One town's line. `town` is (code, name, district, lat, lon), the point as the list prints it."""
    code, name, _district, la, lo = town
    c = answer["centre"]
    return {"code": code, "name": name, "ons_lat": la, "ons_lon": lo, "source": answer["source"],
            "lat": f"{c[0]:.5f}" if c else "", "lon": f"{c[1]:.5f}" if c else "",
            "km_moved": f"{km(float(la), float(lo), *c):.2f}" if c else "", "why": answer["why"]}


def ask(engine, naptan, ipn, db, osm, hand, town):
    if engine not in sys.path:
        sys.path.insert(0, engine)
    import centre_check
    _code, name, district, la, lo = town
    return centre_check.resolve_town(naptan, name, float(la), float(lo), district, ipn, db, hand, osm)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for f in ("ipn", "main", "engine", "naptan", "db", "osm", "hand", "out"):
        ap.add_argument("--" + f, required=True)
    a = ap.parse_args(argv)
    for f in ("ipn", "main", "naptan", "db", "osm", "hand"):
        if not os.path.isfile(getattr(a, f)):
            print(f"--{f} {getattr(a, f)!r} is not a file", file=sys.stderr)
            return 2
    engine = os.path.abspath(a.engine)
    sys.path.insert(0, engine)
    try:
        import centre_check
        centre_check.place_node          # rule 8, where the buses meet
        hand = centre_check.read_hand(a.hand)
    except (ImportError, AttributeError) as e:
        print(f"--engine {a.engine!r} does not centre a town where its buses meet (engine 1.2.8 or later): {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    tc = town_count()
    towns = [(b["code"], b["name"], b["lad"], f'{b["lat"]:.5f}', f'{b["lon"]:.5f}')
             for b in tc.load_buas(a.ipn, tc.read_main(a.main))]
    known = {(t[0], t[1]) for t in towns}
    stray = sorted(n for n, r in hand.items() if (r["code"], n) not in known)
    if stray:
        print(f"--hand names towns the list does not have, by code and full name: {'; '.join(stray)}", file=sys.stderr)
        return 2
    one = functools.partial(ask, engine, a.naptan, a.ipn, a.db, a.osm, hand)
    with ProcessPoolExecutor(8) as ex:
        rows = [row_of(t, r, tc.km) for t, r in zip(towns, ex.map(one, towns, chunksize=40))]
    rows.sort(key=lambda r: (r["name"], r["code"]))
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} towns: " + ", ".join(f"{k} {n}" for k, n in sorted(Counter(r["source"] for r in rows).items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
