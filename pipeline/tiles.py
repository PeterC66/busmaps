#!/usr/bin/env python3
"""tiles.py -- split the town list into K tiles of near-equal size, one CSV per tile.

WHY. A runner's 14 GB disk cannot hold the national bus database, so the build runs as a
matrix of jobs, one per tile, each cutting its own slice of the feed (region_feed_build.py).
A tile's CSV is both the slicer's --towns and the build driver's --sample, so the two cannot
disagree about which towns a job owns. Plan C3, `BusMapsUK/Every English town, unattended -
the plan 2026-11-30.md` in buses-data.

HOW. A k-d split of the qualifying towns' ONS points: halve the set across its longer side,
by count, until there are K tiles. Equal counts keep the jobs' times near-equal; compact
tiles keep each slice small, since a slice holds every trip within reach of its towns. The
split depends only on the town list and K, so the same list gives the same tiles every run;
ties are broken by the town's code.

A town QUALIFIES with at least --min-routes regular routes within 1 km (the list's
`routes_1.0km` column), which is the catalogue's rule (decision 5: two).

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I tiles.py --towns <town list.csv> --k <K> --out <folder> [--min-routes 2]

  <town list.csv>  towns/town-count_<date>.csv in this repository
  <K>              the number of tiles, at most 256 (one matrix)
  <folder>         receives tile-01.csv ... tile-K.csv and tiles.json (each tile's count and box)

Exit 0 written, 2 bad arguments.
"""
import argparse
import csv
import json
import math
import os
import sys


def kd(rows, k):
    if k == 1:
        return [rows]
    la = [float(r["lat"]) for r in rows]
    lo = [float(r["lon"]) for r in rows]
    dy = (max(la) - min(la)) * 111
    dx = (max(lo) - min(lo)) * 111 * math.cos(math.radians(sum(la) / len(la)))
    key = "lat" if dy >= dx else "lon"
    s = sorted(rows, key=lambda r: (float(r[key]), r["code"]))
    k1 = k // 2
    cut = round(len(s) * k1 / k)
    return kd(s[:cut], k1) + kd(s[cut:], k - k1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--towns", required=True)
    ap.add_argument("--k", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-routes", type=int, default=2)
    a = ap.parse_args(argv)
    if not os.path.isfile(a.towns) or not 1 <= a.k <= 256:
        print("--towns must be a file and --k between 1 and 256", file=sys.stderr)
        return 2
    with open(a.towns, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        cols = rd.fieldnames
        rows = [r for r in rd if int(r["routes_1.0km"] or 0) >= a.min_routes]
    os.makedirs(a.out, exist_ok=True)
    summary = {"towns": os.path.basename(a.towns), "minRoutes": a.min_routes, "k": a.k,
               "qualifying": len(rows), "tiles": []}
    width = max(2, len(str(a.k)))
    for i, tile in enumerate(kd(rows, a.k), 1):
        name = f"tile-{i:0{width}d}"
        tile = sorted(tile, key=lambda r: r["name"])
        with open(os.path.join(a.out, name + ".csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(tile)
        la = [float(r["lat"]) for r in tile]
        lo = [float(r["lon"]) for r in tile]
        summary["tiles"].append({"tile": name, "towns": len(tile),
                                 "box": [round(min(la), 3), round(min(lo), 3), round(max(la), 3), round(max(lo), 3)]})
    with open(os.path.join(a.out, "tiles.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(summary, fh, indent=1)
        fh.write("\n")
    print(f"{len(rows)} towns in {a.k} tiles of {min(t['towns'] for t in summary['tiles'])} to "
          f"{max(t['towns'] for t in summary['tiles'])}, written to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
