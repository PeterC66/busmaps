#!/usr/bin/env python3
"""feed_check.py -- the prepare job's look at the national bus feed before anything is built: is
it a zip, does it hold the GTFS tables, and has it lost a large share of its operators, routes or
trips since the last feed a run built on?

WHY. Site readiness review O-03 (buses-data `Development Docs/site-readiness-review_2026-12-04.md`).
The change gate holds a town that loses more than half its routes, one town at a time, so a partial
national feed held hundreds of towns (one issue each, past GitHub's limits) and thinned hundreds
more by less than half, silently. Comparing the whole feed with the last one catches both before a
single town is built. Opening the zip here also stops a non-zip answer from BODS, which
`unzip -p | tee` in a shell without pipefail lets through (review O-09).

THE BASELINE is `feedCounts` in state/last-run.json: the counts of the last feed a run built on,
which publish.py writes from this script's measurement. With none (the first run), the feed
passes and becomes the baseline.

THE LIMIT. A fall of more than --max-fall (0.2, a fifth) in any count stops the run. It is a
judgement, not a measurement: on 4 December 2026 only one feed's counts existed. Every run records
its counts in last-run.json, so the real spread from week to week can be read off its history in
git and the limit set from it. A real fall (a large operator leaving the open data) is accepted
by a person with the dispatch input `accept_feed`, and its feed becomes the next baseline.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I feed_check.py --zip <all_gtfs.zip> --last <last-run.json> --plan <plan.json>
           [--max-fall 0.2] [--accept]

  <all_gtfs.zip>   the national GTFS feed as downloaded
  <last-run.json>  state/last-run.json; a missing file or one without feedCounts is no baseline
  <plan.json>      plan_run.py's output; `feedCounts` and `feedCheck` are written into it

Exit 0 the feed passes (or a fall was accepted), 1 not a zip, a table missing, or a fall over the
limit (the run stops before building), 2 bad arguments.
"""
import argparse
import csv
import io
import json
import os
import sys
import zipfile

TABLES = (("operators", "agency.txt"), ("routes", "routes.txt"), ("trips", "trips.txt"))


def rows(z, member):
    """Data rows of one table (its lines less the header); trips.txt has no quoted newlines."""
    if member == "trips.txt":
        n = 0
        with z.open(member) as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                n += chunk.count(b"\n")
            return max(0, n - 1)
    with z.open(member) as fh:
        return max(0, sum(1 for _ in csv.reader(io.TextIOWrapper(fh, encoding="utf-8-sig"))) - 1)


def count(path):
    """({name: rows}, '') or ({}, why the feed is unusable)."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        return {}, f"{path} is not a zip ({e}); BODS may have answered with an error page"
    with z:
        have = set(z.namelist())
        lack = [m for _, m in TABLES if m not in have]
        if lack:
            return {}, f"the feed has no {', '.join(lack)}"
        return {k: rows(z, m) for k, m in TABLES}, ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", required=True)
    ap.add_argument("--last", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--max-fall", type=float, default=0.2)
    ap.add_argument("--accept", action="store_true")
    a = ap.parse_args(argv)
    if not 0 < a.max_fall < 1:
        print("--max-fall is a share between 0 and 1", file=sys.stderr)
        return 2
    if not os.path.isfile(a.plan):
        print(f"--plan {a.plan!r} is not a file", file=sys.stderr)
        return 2
    counts, err = count(a.zip)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if err:
        print(f"::error::the bus feed is unusable: {err}", file=sys.stderr)
        if summ:
            with open(summ, "a", encoding="utf-8") as fh:
                fh.write(f"**The bus feed is unusable**: {err}. Nothing was built.\n\n")
        return 1
    base = {}
    if os.path.isfile(a.last):
        with open(a.last, encoding="utf-8") as fh:
            base = (json.load(fh) or {}).get("feedCounts") or {}
    falls = {k: round(1 - counts[k] / base[k], 4) for k in counts if base.get(k)}
    over = {k: f for k, f in falls.items() if f > a.max_fall}
    verdict = ("no baseline" if not base else "fell, accepted by a person" if over and a.accept
               else "fell too far" if over else "passed")
    with open(a.plan, encoding="utf-8") as fh:
        plan = json.load(fh)
    plan["feedCounts"] = counts
    plan["feedCheck"] = {"baseline": base or None, "falls": falls, "maxFall": a.max_fall,
                         "accepted": bool(over and a.accept), "verdict": verdict}
    with open(a.plan, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(plan, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    line = (f"feed: {', '.join(f'{k} {v:,}' for k, v in counts.items())}; "
            + (f"against the last: {', '.join(f'{k} {-f:+.1%}' for k, f in falls.items())}; " if falls else "")
            + verdict)
    print(line)
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"**The bus feed**: {line}.\n\n")
    if over and not a.accept:
        print(f"::error::the bus feed lost more than {a.max_fall:.0%} of its "
              f"{', '.join(f'{k} ({f:.1%})' for k, f in over.items())} since the last feed built on, so nothing "
              "is built. If the fall is real, run again with accept_feed (RUNBOOK.md, \"The job is red\").",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
