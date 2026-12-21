#!/usr/bin/env python3
"""tile_record.py -- a tile job's record: sheet hashes the gate can compare across days, then one
record per town for the publish job, and the sheets of the towns the gate publishes.

WHY. Two sub-commands around the engine's `sample_build.py classify` and `gate` (plan C8 and C9,
buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`):

  rehash  `classify` hashes each drawn sheet with its build-date stamps masked, so that a sheet
          rebuilt on another day from the same data hashes the same and `gate` can call it
          "unchanged". Engine 1.0.1's footer added a stamp that mask does not know, "Generated
          automatically on 2 December 2026", so without this every rebuild on a later day is
          "redrawn" and a rebuild request could never be answered "nothing changed". This
          re-hashes the same files with that stamp masked as well, and rewrites `sheets` in
          outcomes.json. Run it after classify and before gate, on every run, so the published
          hashes and the new ones are always made the same way.
  pack    After gate and print_sheets.py: one record per town in the run's scope -- its
          fingerprint and reasons from fingerprint.py, and for a rebuilt town its outcome, the gate's decision, the centre the
          build chose, the feed and engine it was built on, and the route a census refusal was
          for when that route ends inside 28 days (trigger 5), `endingSoon`, the minor routes a
          drawn town's sheet leaves off and names because they end inside 28 days (engine
          1.2.12; ending_of says how), and `drawnOn`, the date in the name
          of the S4 folder that drew the sheets, which is the date the sheet's own footer prints
          and the date the town page states (C11) -- into <out>/record.json, and each
          published town's sheets into <sheets>/<town>/: the two vector PDFs and the two
          2400-pixel previews (internal.jpg, external.jpg) that print_sheets.py wrote and checked
          in <build root>/print/<town>/, and landmarks.json (plan C12). Never a 300 dpi JPG.
          A drawn town's record also carries `services`, its sheet's Services panel as data,
          read from the routes.json its S4 folder drew from (plan C18; services_of says how),
          and `places`, the places its external sheet names, spoke by spoke (plan C19;
          places_of says how).
          A rebuilt town that did not draw, or whose map was held, carries `buses`, the buses its S1 record lists, for
          the page of a town without a map, and `busPlaces`, the places they reach (Peter, 16 December
          2026; buses_of and bus_places_of say how).
          It also carries what the near-copy rule compares (plan C10, near_copies.py):
          `reachStops`, the ids of the feed's stops within 1.2 km of the centre the build drew
          round, read from the tile's slice of the feed (--db), and `ownStops`, the active NaPTAN
          stops in the place's own locality, which the centre check already counted
          (runs.json's centre, `nameCentre.stops`); for a name "X and Y" or "X with Y" that no
          locality carries whole, its parts' localities are counted with the engine's
          centre_check.py and added together, when --engine, --naptan and --ipn are given.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I tile_record.py rehash --root <build root> --outcomes <outcomes.json>
    python -I tile_record.py pack --select <select.json> --root <build root> --tile <tile name>
           --out <folder> --sheets <folder> [--db <slice bus.sqlite>]
           [--engine <engine assets> --naptan <naptan.sqlite> --ipn <IPN csv>]

  <build root>    sample_build.py run's --root (Areas/, logs/, runs.json); for pack it may not
                  exist, when the tile had nothing to rebuild
  <outcomes.json> classify's output for that root
  <select.json>   fingerprint.py's output for the tile
  <tile name>     e.g. tile-06
  --out           receives record.json; --sheets receives one folder per published town
  <slice bus.sqlite>  the tile's slice of the feed (region_feed_build.py); without it no town
                  records reachStops, so none takes part in the near-copy rule
  <engine assets>, <naptan.sqlite>, <IPN csv>  the engine folder and the register and index the
                  build used, for the parts of an "X and Y" name only

Exit 0 written, 1 failed, 2 bad arguments.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import math
import shutil
import sqlite3
import sys

# The engine's own masks (sample_build.py DATE_STAMPS at engine f1721c6), and engine 1.0.1's line.
DATE_STAMPS = [
    (re.compile(r"build (\d+\.\d+) · \d{1,2} [A-Z][a-z]{2} \d{4}"), r"build \1 · <date>"),
    (re.compile(r"\(from [A-Z][a-z]+ \d{4}\)"), "(from <month>)"),
    (re.compile(r"Valid from [A-Z][a-z]+ \d{4}"), "Valid from <month>"),
    (re.compile(r"Generated automatically on \d{1,2} [A-Z][a-z]+ \d{4}"), "Generated automatically on <date>"),
]
# The files a published town hands on (plan C12): the vector PDFs and the 2400-pixel previews that
# print_sheets.py made and checked. landmarks.json comes from the S4 folder beside them.
PUBLISHED = ("internal.pdf", "external.pdf", "internal.jpg", "external.jpg")
PHONE = ("internal-1200.jpg", "external-1200.jpg")   # the 1200-pixel previews a phone loads (C18)
REACH_KM = 1.2      # the engine's serve reach, 3/4 of the 1.6 km drafting radius (near_copies.py)
FEW_A_WEEK = 10     # a service with this many journeys a week or fewer is "a few journeys a week"
# A route the services census refused the town for (services_census.py run() at engine 1.2.2), and the
# date its registration ends when that is inside 28 days. An operator's name may hold a bracket.
LOST = re.compile(r"^\s*LOST (.+?) \(((?:[^()]|\([^()]*\))*)\): calls at (.*)$", re.M)
LOST_ENDS = re.compile(r"; ends (\d{4})(\d{2})(\d{2}), inside 28 days")
LOST_DATED = re.compile(r"^\s*LOST (\S+) \(([^)]*)\): .*?; ends (\d{8}), inside 28 days", re.M)
# A minor route the census left off a drawn town because the bus data lists it only until a date inside
# 28 days (services_census.py run() at engine 1.2.12, buses-data plan item 15); the sheet names it.
ENDING = re.compile(r"^\s*ENDING (.+?) \(((?:[^()]|\([^()]*\))*)\): ends (\d{8}), not drawn", re.M)


def load_json(p, default=None):
    if p and os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def landmarks_licensed(lm):
    """landmarks.json as published: OpenStreetMap names, categories and object links, a derivative
    database, so it carries the ODbL and its attribution itself (site readiness review L-01,
    4 December 2026), never the site's CC BY."""
    if not isinstance(lm, dict):
        return lm
    return dict(lm, licence="Open Database Licence 1.0 (ODbL), https://opendatacommons.org/licenses/odbl/1-0/",
                attribution="© OpenStreetMap contributors, https://www.openstreetmap.org/copyright")


def dump_json(obj, p):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, p)


def ending_of(log):
    """The routes a drawn town's sheet leaves off and names because the bus data lists them only
    until a date inside 28 days, from the census's ENDING lines: [{route, operators, ends}], each
    once and in the census's order, or None. `ends` is the last date listed, YYYY-MM-DD."""
    out, seen = [], set()
    for m in ENDING.finditer(log or ""):
        d = m.group(3)
        e = {"route": m.group(1), "operators": m.group(2), "ends": f"{d[:4]}-{d[4:6]}-{d[6:]}"}
        if (e["route"], e["operators"]) not in seen:
            seen.add((e["route"], e["operators"]))
            out.append(e)
    return out or None


def town_name(n):
    return re.sub(r"\s*\(.*\)", "", n).strip()


def mask(text):
    for rx, sub in DATE_STAMPS:
        text = rx.sub(sub, text)
    return text


def newest_s4(root, town):
    runs = sorted(glob.glob(os.path.join(root, "Areas", town, "S4-generate", "*", "")))
    return runs[-1] if runs else None


# A Services-panel subtitle's first part when it says which days ("Mon–Sat", "Daily", "Sat & Sun").
DAYS = re.compile(r"^(?:daily|every day|weekdays|schooldays|school days|(?:mon|tue|wed|thu|fri|sat|sun)\w*)"
                  r"(?:\s*[-–&,/ ]\s*(?:mon|tue|wed|thu|fri|sat|sun)\w*)*\b", re.I)


UNTIL = re.compile(r"^until \d{1,2} [A-Z][a-z]+ \d{4}$")


def services_of(s4):
    """The town's services as its sheet's Services panel prints them (plan C18), from the routes.json
    the S4 folder drew from, so the town page's list can never differ from the sheet: per route in
    panel order, its number, colour, operator, where it goes (internalDesc's first line) and the
    second line split into the days and the rest ("via Bedale", "daytime only"). None when the S4
    folder has no routes.json."""
    r = load_json(os.path.join(s4, "routes.json")) if s4 else None
    if not isinstance(r, dict):
        return None
    desc = r.get("internalDesc") or {}
    op = {}
    for o in r.get("operators") or []:
        for x in o.get("routes") or []:
            op.setdefault(str(x), o.get("name"))
    order = [str(x) for x in (r.get("panelOrder") or r.get("routeOrder") or list(desc))]
    out = []
    for x in order:
        d = desc.get(x) or []
        parts = [p.strip() for p in str(d[1] if len(d) > 1 else "").split("·") if p.strip()]
        # "until 18 December 2026" stands where the days would (engine 1.2.15): the data does not tell them.
        days = parts.pop(0) if parts and (DAYS.match(parts[0]) or UNTIL.match(parts[0])) else ""
        # A hand map's panel repeats the number ("31  Beaconsfield – High Wycombe") and names the
        # operator short ("Carousel"); the page has columns for both.
        where = re.sub(r"^" + re.escape(x) + r"\s+", "", str(d[0]) if d else "")
        oper = op.get(x) or ""
        parts = [p for p in parts if not (oper and oper.lower().startswith(p.lower()))]
        out.append({"route": x, "operator": oper, "where": where,
                    "days": days, "notes": parts,
                    "colour": (r.get("palette") or {}).get(x), "textOn": (r.get("textOn") or {}).get(x)})
    return out


def buses_of(root, town, log=""):
    """The buses of a town that did not draw, or was held (Peter, 16 December 2026): its newest S1 record, one row a
    service, {"route", "operator", "days"}, with `few` for FEW_A_WEEK journeys a week or fewer and `where`,
    the sheet's own wording of where it goes, when the engine recorded it (destinations.json, engine 1.2.4
    on; the rule until that day was no destinations, because S1 had only stop names).
    A route the census refused the town for is in the log and not in `services`, so it is added, with
    `until`, the date the feed lists it to, where the log gives one; its days are in the record's
    `notOnLeaflet` and its journeys in gtfs-services.json beside it. A dial-a-ride the engine left off
    the sheet (`onDemand` there, engine 1.2.7 on) is added with `book`. None when the build stopped
    before S1 (a centre refusal) or S1 found nothing."""
    runs = sorted(glob.glob(os.path.join(root, "Areas", town, "S1-services", "*", "verified-services.json")))
    doc = load_json(runs[-1]) if runs else None
    if not isinstance(doc, dict):
        return None
    feed = load_json(os.path.join(os.path.dirname(runs[-1]), "gtfs-services.json"), {}) or {}
    journeys = {str(s.get("route")): s.get("journeysPerWeek") for s in feed.get("services") or []}
    # Engine 1.2.15 (SC-09): a bus filed only as dates, which end within the week, has no days to tell.
    # The feed's one Friday was printed "Fri only"; its last date is the fact, so that is what is kept.
    stops = {str(s.get("route")): "-".join((s["daysUntil"][:4], s["daysUntil"][4:6], s["daysUntil"][6:]))
             for s in feed.get("services") or [] if s.get("daysUntil")}
    left_off = {str(s.get("route")): s for s in doc.get("notOnLeaflet") or []}
    goes = (load_json(os.path.join(os.path.dirname(runs[-1]), "destinations.json"), {}) or {}).get("where") or {}
    out = {}

    def add(route, operator, days, week, until=None):
        if route in stops:
            days, until = "", until or stops[route]
        row = {"route": route, "operator": operator or "", "days": days or ""}
        if isinstance(week, (int, float)) and week <= FEW_A_WEEK:
            row["few"] = True
        if until:
            row["until"] = until
        if goes.get(route):
            row["where"] = goes[route]
        out.setdefault((route, row["operator"]), row)

    for s in doc.get("services") or []:
        add(str(s.get("route")), s.get("operator"), s.get("days"), s.get("journeysPerWeek"))
    listed = {route for route, _ in out}
    for m in LOST.finditer(log):
        route, ends = m.group(1), LOST_ENDS.search(m.group(3))
        if route not in listed:
            add(route, m.group(2), (left_off.get(route) or {}).get("days"), journeys.get(route),
                "-".join(ends.groups()) if ends else None)
    for s in left_off.values():
        if s.get("onDemand"):
            add(str(s.get("route")), s.get("operator"), s.get("days"), None)
            out[(str(s.get("route")), s.get("operator") or "")]["book"] = True
    return [out[k] for k in sorted(out)] or None


def bus_places_of(root, town, buses):
    """The places the buses of a town without a map reach (Peter, 16 December 2026), in places_of's own
    shape: [{"routes": [...], "places": [...]}], each list in order outward from the town, from the
    destinations.json beside the S1 record buses_of read. Only the routes that list carries, so the
    page's two tables name the same buses. None when the engine recorded none."""
    runs = sorted(glob.glob(os.path.join(root, "Areas", town, "S1-services", "*", "verified-services.json")))
    doc = load_json(os.path.join(os.path.dirname(runs[-1]), "destinations.json")) if runs else None
    listed = {b["route"] for b in buses or []}
    out = []
    for sp in (doc or {}).get("spokes") or []:
        routes = [str(r) for r in sp.get("routes") or [] if str(r) in listed]
        if routes and sp.get("places"):
            out.append({"routes": routes, "places": [str(p) for p in sp["places"]]})
    return out or None


def read_stops(db):
    """[(stop id, lat, lon)] from a slice's stops table; None without a database."""
    if not db or not os.path.exists(db):
        return None
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = []
        for sid, la, lo in con.execute("SELECT stop_id, stop_lat, stop_lon FROM stops"):
            try:
                out.append((sid, float(la), float(lo)))
            except (TypeError, ValueError):
                pass                    # a stop with no position is within reach of nothing
        return out
    finally:
        con.close()


def reach_stops(stops, centre):
    """The ids of the stops within REACH_KM of the centre, sorted."""
    la, lo = centre
    dla, dlo = REACH_KM / 111.0 * 1.01, REACH_KM / (111.32 * math.cos(math.radians(la))) * 1.01
    out = []
    for sid, sla, slo in stops:
        if abs(sla - la) <= dla and abs(slo - lo) <= dlo:
            p1, p2 = math.radians(la), math.radians(sla)
            h = (math.sin((p2 - p1) / 2) ** 2
                 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(slo - lo) / 2) ** 2)
            if 2 * 6371.0 * math.asin(math.sqrt(h)) <= REACH_KM:
                out.append(sid)
    return sorted(set(out))


def own_stops(name, centre_rec, centre, a):
    """Active NaPTAN stops in the place's own locality, as the near-copy rule ranks keepers."""
    n = ((centre_rec or {}).get("nameCentre") or {}).get("stops") or 0
    parts = re.split(r" and | with ", name)
    if n or len(parts) < 2 or not (getattr(a, "engine", None) and getattr(a, "naptan", None)):
        return n
    sys.path.insert(0, os.path.abspath(a.engine))
    try:
        import centre_check
    finally:
        sys.path.pop(0)
    return sum((centre_check.resolve(a.naptan, part, centre[0], centre[1], ipn_path=getattr(a, "ipn", None))
                .get("nameCentre") or {}).get("stops", 0) for part in parts)


def places_of(s4):
    """The places the town's external sheet names, spoke by spoke (plan C19), from the routes.json
    and the labeller's record of the S4 folder that drew it, so the town page can never name a place
    the sheet does not: a list, in the sheet's spoke order, of {"routes": the badges on the spoke,
    "places": the names along it outward, the terminus last}. It follows gen_external_radial.js at
    engine 1.2.1: a spoke's ticks are `stops` but the last, its lozenge is `label`, its badges are
    `routes` or else `route`; a spoke whose `route` belongs to an operator in overrides.json's
    `hiddenOperators` is not drawn; and a tick name the labeller could not place
    (unplaced-external.json, id "stop:<name>@<spoke key>#<i>") is not printed, so it is left off
    that spoke. A name printed once for two spokes (the engine's dedupe) is credited to both, as the
    sheet's two ticks say. Bus stop names are never read. None when the S4 folder has no routes.json
    or no external spokes."""
    r = load_json(os.path.join(s4, "routes.json")) if s4 else None
    if not isinstance(r, dict) or not isinstance(r.get("external"), list):
        return None
    hidden_ops = set((load_json(os.path.join(s4, "overrides.json"), {}) or {}).get("hiddenOperators") or [])
    hidden = {str(x) for o in r.get("operators") or [] if o.get("name") in hidden_ops for x in o.get("routes") or []}
    ext = [b for b in r["external"] if str(b.get("route")) not in hidden]
    unplaced = {u.get("id") for u in (load_json(os.path.join(s4, "unplaced-external.json"), []) or [])
                if isinstance(u, dict)}
    count, seen, out = {}, {}, []
    for b in ext:
        count[str(b.get("route"))] = count.get(str(b.get("route")), 0) + 1
    for b in ext:
        route = str(b.get("route"))
        seen[route] = seen.get(route, 0) + 1
        key = f"{route}#{seen[route]}" if count[route] > 1 else route   # the engine's _keyOf
        stops = [str(s) for s in b.get("stops") or []]
        ticks = [s for i, s in enumerate(stops[:-1]) if f"stop:{s}@{key}#{i}" not in unplaced]
        names = []
        for p in ticks + [str(b.get("label") or (stops[-1] if stops else ""))]:
            if p.strip() and p not in names:
                names.append(p)
        out.append({"routes": [str(x) for x in (b.get("routes") or [route])], "places": names})
    return out or None


def sheet_hashes(root, town):
    d = newest_s4(root, town)
    out = {}
    for name in ("internal.svg", "external.svg"):
        f = d and os.path.join(d, name)
        if f and os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                out[name] = hashlib.sha256(mask(fh.read()).encode("utf-8")).hexdigest()
    return out


def cmd_rehash(a):
    o = load_json(a.outcomes)
    if not isinstance(o, dict):
        print(f"--outcomes {a.outcomes!r} is not an outcomes file", file=sys.stderr)
        return 2
    n = 0
    for name, cur in o.items():
        if name.startswith("_") or not cur.get("sheets"):
            continue
        cur["sheets"] = sheet_hashes(a.root, town_name(name))
        n += 1
    dump_json(o, a.outcomes)
    print(f"re-hashed the sheets of {n} places with engine 1.0.1's date line masked")
    return 0


def cmd_pack(a):
    sel = load_json(a.select)
    if not isinstance(sel, dict):
        print(f"--select {a.select!r} is not fingerprint.py's output", file=sys.stderr)
        return 2
    meta = sel.get("_select", {})
    runs = load_json(os.path.join(a.root, "runs.json"), {}) or {}
    outcomes = load_json(os.path.join(a.root, "outcomes.json"), {}) or {}
    gate = load_json(os.path.join(a.root, "gate.json"), {}) or {}
    run = runs.get("_run") or {}
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.sheets, exist_ok=True)
    towns, published = {}, 0
    stops = read_stops(getattr(a, "db", None))
    for name, s in sel.items():
        if name.startswith("_"):
            continue
        rec = {"fingerprint": s["fingerprint"], "changeComing": s["changeComing"], "routes": s["routes"],
               "reasons": s["reasons"], "checkedAt": meta.get("today"), "feedVersion": meta.get("feedVersion")}
        if s["reasons"]:
            o, g, r = outcomes.get(name), gate.get(name), runs.get(name)
            if o is None or g is None:
                rec["built"] = False            # selected, but this tile did not finish it
            else:
                log = os.path.join(a.root, "logs", town_name(name) + ".log")
                text = ""
                if os.path.exists(log):
                    with open(log, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                dated = [f"{m.group(1)} ({m.group(2)}) ends {m.group(3)}" for m in LOST_DATED.finditer(text)]
                s4 = newest_s4(a.root, town_name(name))
                drawn = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(os.path.dirname(s4))) if s4 else None
                rec.update(built=True, outcome=o, gate=g,
                           centre=((r or {}).get("centre") or {}).get("centre") or s["centre"],
                           builtAt=meta.get("today"), drawnOn=drawn.group(1) if drawn else meta.get("today"),
                           builtFeed=run.get("feedVersion"),
                           builtEngine=run.get("engineCommit"),
                           datedEnd=dated if o.get("kind") == "census" and dated else None,
                           endingSoon=ending_of(text) if o.get("kind") == "S5" else None)
                # The Services panel as data (C18), for any drawn town: publish.py keeps it with the
                # dated line on a publish, and fills it in on "unchanged" (the same sheets, so the
                # same panel), so the site job, which reads only state/, can list the buses.
                svc = services_of(s4) if o.get("kind") == "S5" else None
                if svc is not None:
                    rec["services"] = svc
                # The buses of a town without a map, for its page; publish.py keeps them in state/. A
                # held map counts: if it is the town's first, its page has no sheet to show.
                no_map = o.get("kind") != "S5" or g.get("decision") == "hold"
                buses = buses_of(a.root, town_name(name), text) if no_map else None
                if buses is not None:
                    rec["buses"] = buses
                    bus_places = bus_places_of(a.root, town_name(name), buses)
                    if bus_places is not None:
                        rec["busPlaces"] = bus_places
                # What the near-copy rule compares (C10), for a drawn town on a known centre.
                if o.get("kind") == "S5" and stops is not None and rec["centre"]:
                    rec["reachStops"] = reach_stops(stops, rec["centre"])
                    rec["ownStops"] = own_stops(town_name(name), (r or {}).get("centre"), rec["centre"], a)
                # The external sheet's places (C19), carried the same way as the services.
                plc = places_of(s4) if o.get("kind") == "S5" else None
                if plc is not None:
                    rec["places"] = plc
                if g.get("decision") == "publish":
                    # What is published (C12): print_sheets.py's checked PDFs and 2400-pixel
                    # previews, never the 300 dpi JPGs, which stay in the build.
                    src = os.path.join(a.root, "print", name)
                    dst = os.path.join(a.sheets, name)
                    if all(os.path.isfile(os.path.join(src, f)) for f in PUBLISHED):
                        os.makedirs(dst, exist_ok=True)
                        for f in PUBLISHED:
                            shutil.copy2(os.path.join(src, f), dst)
                        for f in PHONE:         # optional: a print made before C18 has none
                            if os.path.isfile(os.path.join(src, f)):
                                shutil.copy2(os.path.join(src, f), dst)
                        f = s4 and os.path.join(s4, "landmarks.json")
                        if f and os.path.exists(f):
                            dump_json(landmarks_licensed(load_json(f)), os.path.join(dst, "landmarks.json"))
                        published += 1
                    else:
                        rec["gate"] = dict(g, decision="none",
                                           why=g.get("why", "") + "; no printed sheets to publish (print_sheets.py)")
        towns[name] = rec
    dump_json({"_tile": {"tile": a.tile, **meta, "run": {k: run.get(k) for k in ("feedVersion", "engineCommit")},
                         "inputs": run.get("inputs")}, **towns}, os.path.join(a.out, "record.json"))
    built = sum(1 for t in towns.values() if t.get("built"))
    print(f"{a.tile}: {len(towns)} towns recorded, {built} built, {published} with sheets to publish")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rehash")
    r.add_argument("--root", required=True)
    r.add_argument("--outcomes", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--select", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--tile", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--sheets", required=True)
    p.add_argument("--db")
    p.add_argument("--engine")
    p.add_argument("--naptan")
    p.add_argument("--ipn")
    a = ap.parse_args(argv)
    return {"rehash": cmd_rehash, "pack": cmd_pack}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
