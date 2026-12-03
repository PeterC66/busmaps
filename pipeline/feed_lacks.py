#!/usr/bin/env python3
"""feed_lacks.py -- publish the buses the feed lacks, town by town, for the sheets to name.

WHY. Plan C15 item 4 (buses-data's `BusMapsUK/Every English town, unattended - the plan
2026-11-30.md`). The Bus Open Data Service carries what operators register, so a dial-a-ride or a
bookable minibus is usually missing from it and the engine never draws one; Huntingdon's hand-built
sheet names five such buses and its first unattended sheet named none. What is known about them is
in buses-data's `service-facts.json`, a private repository that nothing public clones, so a build
here cannot read it. This script is how the facts cross: a person runs it on the laptop against the
register and commits the output, `towns/feed-lacks.json`, here; every build reads that file
(`sample_build.py run --feed-lacks`) and prints a town's lines in a note on its sheet. Every public
sheet also carries a standing line in its footer saying that such buses are not shown (the engine's
page.js), because the register knows only the towns that were built by hand.

WHAT CROSSES. Only an entry that is decided, says the bus runs and carries the public, is to be
included, and has a `sheetLine` -- the sentence the register already wrote for printing on a sheet.
Its id, route and operator go with it. Nothing else of the entry crosses: its evidence, reasons and
history stay private.

WHICH TOWN. An entry's `scope` names hand-built maps. A scope name becomes the catalogue town of
that name among the `built` rows of the town list, its bracketed district ignored ("St Ives" is
"St Ives (Huntingdonshire)"), or the towns ALIASES gives it. A scope name that is neither, such as
a place map ("Ely Co-op"), is reported and left out.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I feed_lacks.py --facts <service-facts.json> --towns <town-count.csv> --out <feed-lacks.json>

  <service-facts.json>  the register, at the root of a buses-data checkout
  <town-count.csv>      the town list, towns/town-count_2026-11-27.csv here
  <feed-lacks.json>     the file to write, towns/feed-lacks.json here

Exit 0 written, 2 bad arguments.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys

# A hand map that spans more than one catalogue town.
ALIASES = {"The Shelfords": ["Great Shelford and Stapleford", "Little Shelford"]}


def bare(name):
    return re.sub(r"\s*\(.*\)", "", name).strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--facts", required=True)
    ap.add_argument("--towns", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    for flag, p in (("--facts", a.facts), ("--towns", a.towns)):
        if not os.path.isfile(p):
            print(f"{flag} {p!r} is not a file", file=sys.stderr)
            return 2
    raw = open(a.facts, "rb").read()
    facts = json.loads(raw.decode("utf-8")).get("facts")
    if not isinstance(facts, list):
        print(f"--facts {a.facts!r} has no facts list", file=sys.stderr)
        return 2
    with open(a.towns, encoding="utf-8") as fh:
        built = [r["name"] for r in csv.DictReader(fh) if (r.get("built") or "").strip()]
    by_bare = {}
    for n in built:
        by_bare.setdefault(bare(n), []).append(n)
    towns, unmatched = {}, set()
    for f in facts:
        fact = f.get("fact") or {}
        if not (f.get("status") == "decided" and f.get("outcome") == "include" and f.get("sheetLine")
                and fact.get("runs") and fact.get("public")):
            continue
        for scope in f.get("scope") or []:
            names = ALIASES.get(scope) or by_bare.get(bare(scope)) or []
            if not names:
                unmatched.add(scope)
            for n in names:
                rows = towns.setdefault(n, [])
                if all(r["id"] != f["id"] for r in rows):
                    rows.append({"id": f["id"], "route": f.get("route"), "operator": f.get("operator"),
                                 "line": f["sheetLine"]})
    doc = {"_about": "Buses the bus feed lacks, per catalogue town, as buses-data's service-facts register "
                     "words them for a sheet. Written by pipeline/feed_lacks.py; read by every build.",
           "source": {"file": os.path.basename(a.facts), "sha256": hashlib.sha256(raw).hexdigest(),
                      "exported": dt.date.today().isoformat()},
           "towns": {k: towns[k] for k in sorted(towns)}}
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(f"{sum(len(v) for v in towns.values())} lines for {len(towns)} towns -> {a.out}")
    if unmatched:
        print(f"not a catalogue town, left out: {', '.join(sorted(unmatched))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
