#!/usr/bin/env python3
"""feed_endings.py -- how much of the national bus feed is about to run out: the share of its routes
that the engine's 28-day rule would drop today. A measurement for a person to read; it stops nothing.

WHY. The first build of every town (buses-data `BusMapsUK/Every English town, unattended - the plan
2026-11-30.md`, item 7) waits for a feed from after the holiday timetables, because the engine drops
a route whose last date is inside 28 days, and losing a busy one refuses the town. "After the
holidays" was a phrase nobody could check. This puts a number on it, on every run, so that its
trend can be read from the history of state/last-run.json.

WHAT IS COUNTED. A route is an operator's name and a route number, whatever its case, over the whole
feed (Scotland and Wales too). Its last date is the latest of any of its trips' calendars, additions
in calendar_dates included. A route already over is not counted. Of the rest, `ending` are those whose
last date is within 28 days, and `dropped` are the ones among them whose date is not their operator's
publication horizon. That rule is the engine's own `horizon_of` (publication_horizon.py), imported
and not copied. `share` is dropped / routes.

WHAT IT CANNOT SAY. It is a share of routes, not of towns refused. And a feed knows only the endings
its operators have filed, so an old feed asked about a later day reads better than that day's feed will.
The feed of 27 November 2026 measured 2.0% on its own day and 2.8% as of 18 December.

Run from any folder; every <...> is a path or value you choose, and there are no other placeholders:

    python -I feed_endings.py --zip <all_gtfs.zip> --engine-dir <make-bus-leaflet folder>
           --plan <plan.json> [--last <last-run.json>] [--today <YYYY-MM-DD>]

  <all_gtfs.zip>             the national GTFS feed as downloaded
  <make-bus-leaflet folder>  make-bus-leaflet in a checkout of claude-skills at the engine commit
  <plan.json>                plan_run.py's output; `feedEndings` is written into it
  <last-run.json>            state/last-run.json, for the run before's figure; may be missing
  <YYYY-MM-DD>               count from this day instead of the plan's `today`

Exit 0 always, measured or not (a failure is a warning on the run, and `feedEndings` is then left
out), except 2 for bad arguments.
"""
import argparse
import csv
import datetime as dt
import importlib.util
import io
import json
import os
import sys
import zipfile

DAYS = 28


def day(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def horizon_rule(engine_dir):
    p = os.path.join(engine_dir, "assets", "publication_horizon.py")
    spec = importlib.util.spec_from_file_location("publication_horizon", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.horizon_of


def table(z, member):
    with z.open(member) as fh:
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig", newline=""))


def last_dates(path):
    """({(operator, number): last date}, {operator: [last date of each route_id]}), dates YYYYMMDD."""
    with zipfile.ZipFile(path) as z:
        names = {r["agency_id"]: r["agency_name"] for r in table(z, "agency.txt")}
        routes = {r["route_id"]: (names.get(r["agency_id"], "?"), r["route_short_name"].upper())
                  for r in table(z, "routes.txt")}
        ends = {r["service_id"]: r["end_date"] for r in table(z, "calendar.txt")}
        for r in table(z, "calendar_dates.txt"):
            if r["exception_type"] == "1" and r["date"] > ends.get(r["service_id"], ""):
                ends[r["service_id"]] = r["date"]
        by_id = {}
        for t in table(z, "trips.txt"):
            e = ends.get(t["service_id"])
            if e and e > by_id.get(t["route_id"], ""):
                by_id[t["route_id"]] = e
    lines, operators = {}, {}
    for rid, e in by_id.items():
        key = routes[rid]
        lines[key] = max(e, lines.get(key, ""))
        operators.setdefault(key[0], []).append(e)
    return lines, operators


def measure(path, horizon_of, today):
    lines, operators = last_dates(path)
    live = {k: e for k, e in lines.items() if day(e) >= today}
    if not live:
        raise ValueError(f"no route in the feed runs on or after {today}")
    ending = {k: e for k, e in live.items() if (day(e) - today).days <= DAYS}
    dropped = [k for k, e in ending.items() if not horizon_of(operators[k[0]], e)[0]]
    return {"asOf": today.isoformat(), "days": DAYS, "routes": len(live), "ending": len(ending),
            "dropped": len(dropped), "share": round(len(dropped) / len(live), 4)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", required=True)
    ap.add_argument("--engine-dir", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--last")
    ap.add_argument("--today", type=dt.date.fromisoformat)
    a = ap.parse_args(argv)
    try:
        with open(a.plan, encoding="utf-8") as fh:
            plan = json.load(fh)
        got = measure(a.zip, horizon_rule(a.engine_dir), a.today or dt.date.fromisoformat(plan["today"]))
        before = {}
        if a.last and os.path.isfile(a.last):
            with open(a.last, encoding="utf-8") as fh:
                before = (json.load(fh) or {}).get("feedEndings") or {}
        got["before"] = {k: before[k] for k in ("asOf", "share") if k in before} or None
        plan["feedEndings"] = got
        with open(a.plan + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(plan, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.replace(a.plan + ".tmp", a.plan)
    except Exception as e:  # a measurement: whatever goes wrong, the build goes on
        print(f"::warning::feed_endings.py could not measure the feed ({type(e).__name__}: {e}); the build goes on")
        return 0
    line = (f"routes about to end: {got['share']:.1%} ({got['dropped']:,} of {got['routes']:,}) would be dropped "
            f"for a last date within {DAYS} days of {got['asOf']}; {got['ending'] - got['dropped']:,} more end then "
            "only because their operator has published no further"
            + (f"; the run before said {got['before']['share']:.1%} ({got['before']['asOf']})"
               if got["before"] else ""))
    print(line)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"**The bus feed**: {line}.\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
