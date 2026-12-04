#!/usr/bin/env python3
"""release_args.py -- the change gate's --release arguments for one tile: the towns a person
released (the plan's `releases`, plan_run.py) that are in this tile's rebuild.

WHY. Site readiness review O-01 (buses-data `Development Docs/site-readiness-review_2026-12-04.md`).
The engine's gate (`sample_build.py gate`, engine-1.1) publishes a held town only when it is named
with `--release "<town>=<why>"`, and it refuses (exit 2) a release that names a town not in the
rebuild it is gating. Every tile gates only its own towns, so each tile passes only its own share.
The reason is a person's text: it is printed one argument a line, for `mapfile`, and never reaches
a shell as code.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I release_args.py --plan <plan.json> --rebuild <rebuild.csv>

  <plan.json>    plan_run.py's output for this run
  <rebuild.csv>  fingerprint.py's list of this tile's towns to rebuild (a `name` column)

Prints nothing when this tile has no released town. Exit 0, 2 bad arguments.
"""
import argparse
import csv
import json
import os
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", required=True)
    ap.add_argument("--rebuild", required=True)
    a = ap.parse_args(argv)
    if not os.path.isfile(a.plan):
        print(f"--plan {a.plan!r} is not a file", file=sys.stderr)
        return 2
    with open(a.plan, encoding="utf-8") as fh:
        releases = (json.load(fh) or {}).get("releases") or {}
    here = set()
    if os.path.isfile(a.rebuild):
        with open(a.rebuild, encoding="utf-8", newline="") as fh:
            here = {r["name"] for r in csv.DictReader(fh)}
    for town in sorted(set(releases) & here):
        why = " ".join(str(releases[town]).split())   # one line each, whatever was typed
        sys.stdout.write(f"--release\n{town}={why}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
