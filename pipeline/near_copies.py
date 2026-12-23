#!/usr/bin/env python3
"""near_copies.py -- plan C10: one sheet for neighbouring places that would print the same one.

WHY. Two places a kilometre apart on one bus corridor draw the same routes over much the same
stops, and the catalogue would print the same sheet twice under two names. The rule, agreed by
Peter on 4 December 2026, is buses-data's `Development Docs/near-copies-rule_2026-12-04.md`:

  NEAR-COPIES  two places whose sheets draw exactly the same routes (the route numbers of the
               Services panel) and where at least half the stops within reach of the place with
               fewer are also within reach of the other ("at least", inclusive: Stow and Sturton
               by Stow share 2 of Stow's 4). "Within reach" is 1.2 km of the centre the build drew
               round, recorded per town by tile_record.py as `reachStops`.
  THE KEEPER   of a group keeps its sheet. In order: a place named in <state>/keepers.json, which
               a person edits; a place built by hand (the town list's `built` column); the place
               with more active NaPTAN stops in its own locality (`ownStops`); more stops within
               reach; the name. Taken in that order, a place with a near-copy already kept joins
               the kept one it shares most stops with, and is otherwise kept itself.
  WHO TAKES PART  every town whose own sheets are drawn after this run: drawn and published or
               unchanged in this run (the record), held (the sheets published before), or drawn in
               an earlier run and not rebuilt now (the state). A town refused, stopped RED or
               suppressed has no sheet to be a copy of, so it never merges, and its neighbour
               publishes as itself. One drawn but left without printed sheets (unprinted()) is an
               unfinished build, so its state stands, as for a town not rebuilt.
  ONLY SHEETS THAT ARE UP CAN BE KEPT. A town whose own sheets are not in the store -- it showed a
               keeper's until now -- cannot keep a group in this run, even when it ranks first (a
               person named it, or its keeper dropped out). It stays on the kept near-copy it shares
               most stops with, flagged `ownSheetsNeeded`, which publish.py turns into a rebuild
               (`unmerged`), and it takes over at the run after, once its sheets are up.
  A KEEPER CHANGE is held for a person, as a recolouring is: when a town that kept a group's sheet
               last run would now be merged, and no keepers.json entry says so, the old keeper
               stands and publish.py opens one `held` issue for it. Naming either town in
               keepers.json settles it.

The same answer is reached twice in a build run, from the same inputs, so the two never differ:
this script, run before the upload, removes each merged town's sheets from the sheets folder so
they are never uploaded; publish.py then calls plan() itself and folds the groups into the state.
Both run on what the gate decided, before anyone knows which uploads will succeed, so publish.py
then calls keepers_up(), which UNDOES a merge whose keeper has no sheets in the store: it was
neither published before nor uploaded in this run. It never makes a new one, because the sheets of
every town left unmerged here have already gone up (codebase review of 22 December 2026, BM-04).

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I near_copies.py --state <state folder> --records <records folder> --towns <town list>
           --sheets <sheets folder>

  <state folder>    state/ in a checkout of this repository, as committed before this run
  <records folder>  every tile job's artifact, a record.json at any depth
  <town list>       the town list, towns/town-count_2026-11-27.csv
  <sheets folder>   the sheets the tiles handed on, one folder per town; a merged town's is removed

Exit 0 done (it prints the groups), 2 bad arguments.
"""
import argparse
import csv
import glob
import json
import math
import os
import shutil
import sys
from collections import defaultdict

REACH_KM = 1.2      # the engine's serve reach: three quarters of the 1.6 km drafting radius
SHARE = 0.5         # at least this share of the smaller place's stops within reach, inclusive


def load_json(p, default=None):
    if p and os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def drawn_routes(services):
    """The route numbers a sheet's Services panel prints, as a sorted list."""
    return sorted({str(s.get("route")) for s in services or [] if s.get("route") not in (None, "")})


def read_records(folder):
    out = {}
    for f in sorted(glob.glob(os.path.join(folder, "**", "record.json"), recursive=True)):
        doc = load_json(f) or {}
        out.update({k: v for k, v in doc.items() if not k.startswith("_")})
    return out


def hand_built(towns_csv):
    if not towns_csv:
        return set()
    with open(towns_csv, encoding="utf-8", newline="") as fh:
        return {r["name"] for r in csv.DictReader(fh) if (r.get("built") or "").strip().lower() == "yes"}


def entries(path):
    """A person's list, keyed by town: suppressed.json, keepers.json."""
    return {k: v for k, v in (load_json(path, {}) or {}).items() if not k.startswith("_")}


def unprinted(rec):
    """Whether the tile drew this town but has no printed sheets for it (tile_record.py pack's `none`
    for a kind of S5). The change gate gives `none` only to a town that did not draw, so this is
    always a build that broke part way, never an answer about the town."""
    return bool(rec.get("built") and (rec.get("gate") or {}).get("decision") == "none"
                and (rec.get("outcome") or {}).get("kind") == "S5")


def candidates(fps, records, suppressed):
    """Every town whose own sheets are drawn after this run: name -> routes, stops, own, centre."""
    out = {}
    for name in sorted(set(fps) | set(records)):
        if name in suppressed:
            continue
        rec, st = records.get(name) or {}, fps.get(name) or {}
        src = None
        if rec.get("built") and not unprinted(rec):
            decision, kind = rec["gate"]["decision"], (rec.get("outcome") or {}).get("kind")
            if decision in ("publish", "unchanged") and kind == "S5":
                # a publish uploads new sheets; an unchanged rebuild keeps the ones already up, if any
                src = {"routes": drawn_routes(rec.get("services")), "stops": rec.get("reachStops"),
                       "own": rec.get("ownStops"), "centre": rec.get("centre"),
                       "live": decision == "publish" or bool(st.get("published"))}
            elif decision == "hold":
                src = "state"       # the sheets published before the hold are the ones up
        else:
            src = "state"
        if src == "state":
            if st.get("kind") != "S5" or not st.get("drawnRoutes"):
                continue
            src = {"routes": st.get("drawnRoutes"), "stops": st.get("reachStops"), "own": st.get("ownStops"),
                   "centre": st.get("centre"), "live": bool(st.get("published"))}
        if src and src["routes"] and src["stops"]:
            out[name] = {"routes": tuple(src["routes"]), "stops": set(src["stops"]), "own": src["own"] or 0,
                         "centre": src["centre"], "live": src["live"]}
    return out


def edges_of(cands):
    """name -> [(shared stops, other)] for every pair of near-copies."""
    by_routes = defaultdict(list)
    for name, c in cands.items():
        by_routes[c["routes"]].append(name)
    edges = defaultdict(list)
    for names in by_routes.values():
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                sa, sb = cands[a]["stops"], cands[b]["stops"]
                fewer, shared = min(len(sa), len(sb)), len(sa & sb)
                if fewer and shared >= SHARE * fewer:
                    edges[a].append((shared, b))
                    edges[b].append((shared, a))
    return edges


def group(cands, edges, first):
    """Greedy, in keeper order: `first` is a list of name sets ranked ahead of the counts."""
    def rank(n):
        tiers = tuple(0 if n in s else 1 for s in first)
        return tiers + (-cands[n]["own"], -len(cands[n]["stops"]), n)
    def join(p):
        near = [(s, q) for s, q in edges[p] if q in kept]
        if not near:
            return False
        # most shared stops; then the nearer; then the name
        s, q = min(near, key=lambda sq: (-sq[0], km(cands[p]["centre"], cands[sq[1]]["centre"])
                                         if cands[p]["centre"] and cands[sq[1]]["centre"] else 0, sq[1]))
        into[p] = {"keeper": q, "sharedStops": s, "stops": len(cands[p]["stops"]),
                   "keeperStops": len(cands[q]["stops"])}
        return True

    kept, into, waiting = set(), {}, []
    for p in sorted(edges, key=rank):
        if join(p):
            continue
        if cands[p]["live"]:
            kept.add(p)
        else:
            waiting.append(p)       # would keep the sheet, but none of its own is up yet
    for p in waiting:
        if join(p):
            into[p]["ownSheetsNeeded"] = True
    return into


def plan(fps, records, suppressed, built, named):
    """The groups after this run: ({merged town: {keeper, sharedStops, ...}}, [held keeper changes]).
    A held change is {"keeper": the keeper that stands, "wouldKeep": the one the rule now picks}."""
    cands = candidates(fps, records, suppressed)
    edges = edges_of(cands)
    fresh = group(cands, edges, [set(named), built])
    before = {(st.get("nearCopy") or {}).get("keeper") for st in fps.values()} - {None}
    swapped = [k for k in sorted(before) if k in fresh and k not in named and fresh[k]["keeper"] not in named]
    if not swapped:
        return fresh, []
    # last run's keepers rank next after a person's choice, so each keeps its sheet until a person says
    into = group(cands, edges, [set(named), before, built])
    return into, [{"keeper": k, "wouldKeep": fresh[k]["keeper"]} for k in swapped if k not in into]


def keepers_up(into, fps, records, suppressed, uploaded):
    """plan()'s merges once the upload is known: ({merges that stand}, {town: the keeper it lost}).
    A merge stands when its keeper's own sheets are in the store. Failing that, a town that already
    showed another near-copy's sheets, still up, goes on showing them; and any other is unmerged."""
    cands = candidates(fps, records, suppressed)
    edges = edges_of(cands)

    def up(k):
        return k in uploaded or (k in cands and bool((fps.get(k) or {}).get("published")))

    stand = {n: v for n, v in into.items() if up(v["keeper"])}
    merged, undone = set(stand), {}
    for name, v in into.items():
        if name in merged:
            continue
        old = ((fps.get(name) or {}).get("nearCopy") or {}).get("keeper")
        shared = {q: s for s, q in edges.get(name, ())}
        if old in shared and old not in merged and up(old):
            stand[name] = {"keeper": old, "sharedStops": shared[old]}
        else:
            undone[name] = v["keeper"]
    return stand, undone


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--towns", required=True)
    ap.add_argument("--sheets", required=True)
    a = ap.parse_args(argv)
    if not os.path.isfile(a.towns):
        print(f"--towns {a.towns!r} is not a file", file=sys.stderr)
        return 2
    fps = (load_json(os.path.join(a.state, "fingerprints.json"), {}) or {}).get("towns", {})
    into, held = plan(fps, read_records(a.records), entries(os.path.join(a.state, "suppressed.json")),
                      hand_built(a.towns), entries(os.path.join(a.state, "keepers.json")))
    dropped = []
    for name in sorted(into):
        d = os.path.join(a.sheets, name)
        if os.path.isdir(d):
            shutil.rmtree(d)
            dropped.append(name)
    print(f"near-copies: {len(into)} towns shown on a neighbour's sheet, {len(set(v['keeper'] for v in into.values()))} "
          f"keepers; {len(dropped)} merged towns' new sheets left out of the upload"
          + (f"; keeper changes held: {', '.join(h['keeper'] for h in held)}" if held else ""))
    for name, v in sorted(into.items()):
        print(f"  {name} -> {v['keeper']} ({v['sharedStops']} of {min(v['stops'], v['keeperStops'])} stops shared)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
