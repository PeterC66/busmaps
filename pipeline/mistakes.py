#!/usr/bin/env python3
"""mistakes.py -- look after the mistake reports with nobody there: give each its kind label, close the
ones older than sixty days, and count them by month and kind (buses-data's plan, item 25, agreed by
Peter on 22 December 2026).

WHO DOES WHAT. The report Worker (worker/report.mjs) opens an issue labelled `mistake` and its kind,
`bus`, `place`, `engine` or `other`, and answers it at once. This script never answers. The publish job
runs it on every build run, because that job may already write issues and commits state/.

THE KIND. An issue made through GitHub's own form (.github/ISSUE_TEMPLATE/mistake.yml) has only the
label `mistake`, so its kind is read from the form's "What is the mistake about?" and the label added;
anything without a readable answer is `other`.

CLOSING. An open report sixty days old is labelled `closed-60-days` and closed as not planned, with a
comment saying that this does not mean it was put right. The label `keep-open` exempts one. At most
MAX_CLOSE a run, the oldest first, a second apart, for GitHub's limits on writing.

THE COUNT, state/mistake-reports.json. Reports by the month they were opened (UTC) and their kind, open
or closed. A run counts every month since the last count again, so a report deleted for the personal
details in it drops out of the month it is still in; a month that was over at the last count is never
rewritten.

Run from any folder; every <...> is a value you choose, and there are no other placeholders:

    python -I mistakes.py --issues <issues.json> --state <state folder> --repo <owner/name> [--now <time>] [--dry-run]

  <issues.json>    `gh issue list --label mistake --state all --limit 5000
                   --json number,title,body,labels,state,createdAt`
  <state folder>   the repository's state/
  <owner/name>     the repository the issues are in, e.g. PeterC66/busmaps
  <time>           for tests: the moment to count from, ISO 8601 in UTC; default now

--dry-run prints what it would do, and writes nothing. Exit 0 done, 1 an issue could not be labelled or
closed (the count is still written), 2 bad arguments or an unreadable list (nothing is written).
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

# The words of worker/report.mjs's KINDS and of the issue form; tests/test_mistakes.py holds them together.
KINDS = {
    "bus": "A bus: its number, route, days or stops",
    "place": "A place, landmark or street",
    "engine": "The drawing: something overlaps, is hard to read or is in the wrong position",
    "other": "The web page, or something else",
}
LABELS = (("bus", "1d76db", "A mistake report about a bus: for the bus company or the council"),
          ("place", "0e8a16", "A mistake report about a place, landmark or street: for OpenStreetMap"),
          ("engine", "5319e7", "A mistake report about the drawing: a fault for the next engine release"),
          ("other", "bfd4f2", "A mistake report about the web page, or something else"),
          ("closed-60-days", "cccccc", "Closed because it was sixty days old, not because it was put right"),
          ("keep-open", "fbca04", "Not to be closed at sixty days"))
DAYS = 60
MAX_CLOSE = 100
FILE = "mistake-reports.json"
CLOSING = ("I close every report after 60 days, so that the open ones are recent. This doesn't mean the mistake has "
           "been put right. It is still counted. If it is still wrong on the town's page, please report it again.")


def moment(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def labels(issue):
    return {x["name"] for x in issue.get("labels") or []}


def kind_of(issue):
    """The issue's kind: its label, else the form's answer, which comes before any words of the reader's."""
    for k in KINDS:
        if k in labels(issue):
            return k
    m = re.search(r"^### What is the mistake about\?\s*\n+([^\n]+)", (issue.get("body") or "").replace("\r\n", "\n"), re.M)
    return next((k for k, words in KINDS.items() if m and m.group(1).strip() == words), "other")


def plan(issues, now):
    """[(issue number, label to add or None, whether to close it)], the oldest first."""
    out, closing = [], 0
    for i in sorted(issues, key=lambda i: (i["createdAt"], i["number"])):
        has = labels(i)
        add = None if has & set(KINDS) else kind_of(i)
        old = (i["state"].upper() == "OPEN" and "keep-open" not in has
               and now - moment(i["createdAt"]) >= dt.timedelta(days=DAYS) and closing < MAX_CLOSE)
        closing += old
        if add or old:
            out.append((i["number"], add, old))
    return out


def count(issues, before, now):
    """The new contents of FILE, from the last ones (`before`, {} at first)."""
    this = now.strftime("%Y-%m")
    last = (before.get("countedOn") or this)[:7]
    months = {m: n for m, n in (before.get("months") or {}).items() if m < last}
    y, m = map(int, last.split("-"))
    while f"{y}-{m:02}" <= this:
        months[f"{y}-{m:02}"] = dict.fromkeys(KINDS, 0)
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    for i in issues:
        opened = moment(i["createdAt"]).astimezone(dt.timezone.utc).strftime("%Y-%m")
        if last <= opened <= this:
            months[opened][kind_of(i)] += 1
    return {"_about": "Mistake reports by the month they were opened (UTC) and by kind, open or closed. The month of "
                      "`countedOn` is not over. Written by pipeline/mistakes.py on every run; see pipeline/README.md.",
            "countedOn": now.date().isoformat(), "months": dict(sorted(months.items()))}


def gh(*args):
    """An argument list, never a shell. True if GitHub did it."""
    p = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        print(f"gh {' '.join(args[:3])}: {(p.stderr or p.stdout).strip()[-300:]}", file=sys.stderr)
    return p.returncode == 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--issues", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--now")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    now = moment(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    path = os.path.join(a.state, FILE)
    try:
        with open(a.issues, encoding="utf-8") as fh:
            issues = json.load(fh)
        before = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                before = json.load(fh)
        todo, new = plan(issues, now), count(issues, before, now)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"the list of reports or the last count could not be read ({type(e).__name__}: {e}); nothing is changed",
              file=sys.stderr)
        return 2

    failed = 0
    if not a.dry_run:
        for name, colour, desc in LABELS:
            gh("label", "create", name, "--repo", a.repo, "--color", colour, "--description", desc, "--force")
    for number, add, close in todo:
        print(f"#{number}:" + (f" label {add}" if add else "") + (" close, sixty days old" if close else ""))
        if a.dry_run:
            continue
        names = [x for x in (add, "closed-60-days" if close else None) if x]
        ok = gh("issue", "edit", str(number), "--repo", a.repo, "--add-label", ",".join(names))
        if ok and close:
            ok = gh("issue", "close", str(number), "--repo", a.repo, "--reason", "not planned", "--comment", CLOSING)
        failed += not ok
        time.sleep(1)
    if not a.dry_run:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(new, ensure_ascii=False, indent=1) + "\n")
    month = max(new["months"])
    print(f"mistake reports opened in {month}: " + ", ".join(f"{k} {n}" for k, n in new["months"][month].items()))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
