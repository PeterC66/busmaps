#!/usr/bin/env python3
"""record_failure.py -- the last job of every build run on main: if the publish job did not commit
this run's state, write the failure into state/last-run.json, so the run still leaves a commit.

WHY. Site readiness review O-04 (buses-data `Development Docs/site-readiness-review_2026-12-04.md`).
GitHub disables a public repository's scheduled workflows after sixty days without "repository
activity", and the commit of state/ is the activity this repository relies on. That commit was
made only when the prepare job succeeded, so a lasting upstream fault (BODS, the ONS item,
Geofabrik, a retired action) meant no commits at all. This job runs however the others ended.

WHAT IT WRITES. If last-run.json already names this run, the publish job committed and nothing is
written. Otherwise last-run.json keeps every field of the run before (its `feedCounts` baseline
among them, so a refused feed never becomes the baseline) and gains
`failed: {at, run, jobs}` -- which job ended how. publish.py drops `failed` at the next run that
folds. It also writes commit-message.txt beside <state folder>.

Run from any folder; every <...> is a path or value you choose, and there are no other
placeholders:

    python -I record_failure.py --state <state folder> --run-url <url> --jobs "<job>=<result> ..."

  <state folder>  state/ in a checkout of main
  <url>           this run's page
  <job>=<result>  each earlier job and how it ended (success, failure, cancelled, skipped)

Exit 0 written or nothing to write (it prints which), 2 bad arguments.
"""
import argparse
import datetime as dt
import json
import os
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", required=True)
    ap.add_argument("--run-url", required=True)
    ap.add_argument("--jobs", default="")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.state):
        print(f"--state {a.state!r} is not a folder", file=sys.stderr)
        return 2
    jobs = dict(x.partition("=")[::2] for x in a.jobs.split() if "=" in x)
    p = os.path.join(a.state, "last-run.json")
    last = {}
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as fh:
            last = json.load(fh) or {}
    if last.get("run") == a.run_url:
        print(f"the publish job committed this run's state ({a.run_url}), so there is nothing to record")
        return 0
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    last["failed"] = {"at": now, "run": a.run_url, "jobs": dict(sorted(jobs.items()))}
    with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(last, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    os.replace(p + ".tmp", p)
    side = os.path.dirname(os.path.abspath(a.state))
    ended = ", ".join(f"{k} {v}" for k, v in sorted(jobs.items())) or "jobs unknown"
    with open(os.path.join(side, "commit-message.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"Build run failed at {now[:10]}: {ended}; the state was not folded\n\n{a.run_url}\n")
    print(f"recorded the failure of {a.run_url} in {p}: {ended}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
