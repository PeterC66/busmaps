"""Draw England's outline for the home page's town map, from the OpenStreetMap England extract.

The home page's map is drawn at build time as SVG, so it needs England's shape as data. That shape
is two things in OpenStreetMap: the coastline (ways tagged natural=coastline, land on the left) and
the land borders with Wales and Scotland (the member ways of England's admin_level 4 boundary
relation that are not tagged maritime=yes; the sea edge of that relation is twelve nautical miles
out and is not wanted). This script reads both from the extract in three filtered passes, so it
holds only the nodes it needs: the relations, then those ways, then their nodes. It joins the ways
end to end at shared nodes, simplifies each chain with Douglas-Peucker in metres, drops islands
too small to see at the size the map is drawn, and writes the result as latitude/longitude.

A chain that closes is a ring and is filled as land; one that does not (where the extract's own
clipping broke the coast) is only stroked. Nothing reads the clock, so the same extract and the
same arguments always give the same bytes.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

  python -E -P make_outline.py --pbf <england .osm.pbf> --out <outline json>

  <england .osm.pbf>  Geofabrik's England extract, e.g. C:/Buses/osm/england-261128/england-261128.osm.pbf
  <outline json>      normally site/data/england-outline.json in this repository

-E -P rather than -I, because pyosmium is installed in the user site. Optional: --tolerance-m
(default 400) is the simplification tolerance; --min-km (default 6) drops a closed ring whose
perimeter is shorter; --gap-km (default 10) is the widest gap stitch() closes between two pieces
of coast or border. Exit 0 written, 1 nothing found, 2 bad arguments.
"""
import argparse
import json
import math
import os
import sys

import osmium
import osmium.filter

LAT0 = 53.5   # where metres are measured for the simplification; England spans 50 to 56 N


def england_relation(pbf):
    keep = None
    fp = osmium.FileProcessor(pbf, osmium.osm.RELATION).with_filter(
        osmium.filter.TagFilter(("admin_level", "4")))
    for r in fp:
        t = r.tags
        if t.get("boundary") == "administrative" and t.get("name") == "England":
            keep = sorted(m.ref for m in r.members if m.type == "w")
    return keep


def wanted_ways(pbf, member_ids):
    """way id -> node refs: every coastline way, and England's member ways not at sea."""
    out = {}
    for w in osmium.FileProcessor(pbf, osmium.osm.WAY).with_filter(
            osmium.filter.TagFilter(("natural", "coastline"))):
        out[w.id] = [n.ref for n in w.nodes]
    for w in osmium.FileProcessor(pbf, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(member_ids)):
        if w.tags.get("maritime") != "yes":
            out[w.id] = [n.ref for n in w.nodes]
    return out


def node_locations(pbf, ids):
    loc = {}
    for n in osmium.FileProcessor(pbf, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(ids)):
        loc[n.id] = (n.location.lat, n.location.lon)
    return loc


def join(ways):
    """Join ways that share an end node into chains of node refs, in a fixed order."""
    chains = [list(ways[k]) for k in sorted(ways)]
    ends = {}
    for i, c in enumerate(chains):
        ends.setdefault(c[0], set()).add(i)
        ends.setdefault(c[-1], set()).add(i)
    alive = set(range(len(chains)))
    out = []
    for i in range(len(chains)):
        if i not in alive:
            continue
        alive.discard(i)
        cur = chains[i]
        for e in (cur[0], cur[-1]):
            ends[e].discard(i)
        grew = True
        while grew and cur[0] != cur[-1]:
            grew = False
            for at_end in (True, False):
                node = cur[-1] if at_end else cur[0]
                cands = sorted(j for j in ends.get(node, ()) if j in alive)
                if not cands:
                    continue
                j = cands[0]
                alive.discard(j)
                nxt = chains[j]
                for e in (nxt[0], nxt[-1]):
                    ends[e].discard(j)
                if at_end:
                    cur = cur + (nxt[1:] if nxt[0] == node else nxt[::-1][1:])
                else:
                    cur = (nxt[:-1] if nxt[-1] == node else nxt[::-1][:-1]) + cur
                grew = True
                break
        out.append(cur)
    return out


def km(p, q):
    (ax, ay), (bx, by) = xy(p), xy(q)
    return math.hypot(ax - bx, ay - by) / 1000


def stitch(chains, gap_km, still_open):
    """Join open chains end to end across gaps of up to gap_km, and return those that then close.

    The coastline runs up each estuary to its tidal limit and the land border meets it part way, at
    no shared end node (the Severn, the Dee, the Solway), so the mainland comes out of join() in
    pieces a few kilometres apart. Joining the nearest pair of ends, nearest first, puts it back
    together; a chain whose two ends are then within gap_km is closed. The rest go to still_open."""
    chains = [list(c) for c in chains]
    while True:
        best = None
        for i in range(len(chains)):
            for j in range(i + 1, len(chains)):
                a, b = chains[i], chains[j]
                for d, fa, fb in ((km(a[-1], b[0]), False, False), (km(a[-1], b[-1]), False, True),
                                  (km(a[0], b[0]), True, False), (km(a[0], b[-1]), True, True)):
                    if d <= gap_km and (best is None or d < best[0]):
                        best = (d, i, j, fa, fb)
        if best is None:
            break
        _, i, j, fa, fb = best
        a, b = chains[i], chains[j]
        if fa:
            a = a[::-1]
        if fb:
            b = b[::-1]
        chains[i] = a + b
        del chains[j]
    closed = []
    for c in chains:
        if km(c[0], c[-1]) <= gap_km and len(c) > 3:
            closed.append(c + [c[0]])
        else:
            still_open.append(c)
    return closed


def xy(p):
    k = 111320.0
    return (p[1] * k * math.cos(math.radians(LAT0)), p[0] * k)


def simplify(pts, tol):
    """Douglas-Peucker in metres, iterative, keeping both ends."""
    if len(pts) < 3:
        return pts
    m = [xy(p) for p in pts]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = m[a], m[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = m[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / L if L else math.hypot(px - ax, py - ay)
            if d > best:
                best, bi = d, i
        if best > tol:
            keep[bi] = True
            stack.append((a, bi))
            stack.append((bi, b))
    return [p for p, k in zip(pts, keep) if k]


def length_km(pts):
    m = [xy(p) for p in pts]
    return sum(math.hypot(m[i + 1][0] - m[i][0], m[i + 1][1] - m[i][1]) for i in range(len(m) - 1)) / 1000


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pbf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tolerance-m", type=float, default=400.0)
    ap.add_argument("--min-km", type=float, default=6.0)
    ap.add_argument("--gap-km", type=float, default=10.0)
    try:
        a = ap.parse_args()
    except SystemExit:
        return 2
    if not os.path.isfile(a.pbf):
        print(f"no such file: {a.pbf}", file=sys.stderr)
        return 2

    members = england_relation(a.pbf)
    if not members:
        print("England's boundary relation is not in this extract", file=sys.stderr)
        return 1
    ways = wanted_ways(a.pbf, members)
    print(f"{len(ways)} ways ({len(members)} members of England's boundary)", file=sys.stderr)
    need = sorted({n for refs in ways.values() for n in refs})
    loc = node_locations(a.pbf, need)
    # A way with a node the extract lost is cut there rather than drawn across the gap.
    parts = {}
    for wid in sorted(ways):
        run, k = [], 0
        for n in ways[wid]:
            if n in loc:
                run.append(n)
            else:
                if len(run) > 1:
                    parts[(wid, k)] = run
                    k += 1
                run = []
        if len(run) > 1:
            parts[(wid, k)] = run

    chains = [([loc[n] for n in c], c[0] == c[-1]) for c in join(parts)]
    closed_pts = [p for p, c in chains if c]
    open_pts = [p for p, c in chains if not c and length_km(p) >= a.min_km / 2]
    out_open = []
    closed_pts += stitch(open_pts, a.gap_km, out_open)

    rings, lines = [], []
    for pts, closed in [(p, True) for p in closed_pts] + [(p, False) for p in out_open]:
        if length_km(pts) < (a.min_km if closed else a.min_km / 2):
            continue
        s = simplify(pts, a.tolerance_m)
        s = [[round(p[0], 4), round(p[1], 4)] for p in s]
        if closed and len(s) >= 4:
            rings.append(s)
        elif not closed and len(s) >= 2:
            lines.append(s)
    rings.sort(key=lambda r: (-len(r), r[0]))
    lines.sort(key=lambda r: (-len(r), r[0]))
    doc = {
        "source": os.path.basename(a.pbf),
        "made": "make_outline.py: natural=coastline, and England's admin_level 4 boundary ways not tagged maritime=yes",
        "licence": "© OpenStreetMap contributors, ODbL",
        "toleranceM": a.tolerance_m,
        "minKm": a.min_km,
        "gapKm": a.gap_km,
        "rings": rings,
        "lines": lines,
    }
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, separators=(",", ":"))
        f.write("\n")
    pts = sum(len(r) for r in rings) + sum(len(r) for r in lines)
    print(f"{len(rings)} rings, {len(lines)} open lines, {pts} points, {os.path.getsize(a.out):,} bytes -> {a.out}",
          file=sys.stderr)
    return 0 if pts else 1


if __name__ == "__main__":
    sys.exit(main())
