#!/usr/bin/env python3
"""faults.py -- which towns have no map, and why, grouped by fault, from the committed state.

WHY. Peter asked on 13 December 2026 for an easy way to list every town with a fault, to see what is
wrong with one town or which towns suffer from one fault. The answer was already in
state/fingerprints.json, one `kind` per town, but nothing printed it: `S5` means the map drew, and
every other kind is the reason a town has no map. This prints it, in the words the town pages use
(site/build_site.py's NOT_DRAWN, imported, never copied), so the list and the site cannot disagree.

WHAT COUNTS AS A FAULT. A town whose last build did not draw (any kind but S5); a town a person has
withdrawn in state/suppressed.json, shown as `withdrawn` whatever its build did, as the site shows
it; and a town that drew but that the gate held (decision `hold`), shown as `held`, since its page
still shows the sheets published before. A town that drew and published is not listed unless --all.

Run from any folder; every <...> is a value you choose, and there are no other placeholders:

    python -I faults.py                      every town with a fault, grouped by fault
    python -I faults.py --kind <kind>        only that fault, e.g. --kind T6 (case ignored)
    python -I faults.py --town "<town>"      one town's whole record, spelt as in the town list
    python -I faults.py --all                every town, the ones that drew included
    python -I faults.py --json               the same list as JSON on stdout, for another program

--state <folder> reads another state/ folder (default: this repository's). Exit 0 whether or not
any town has a fault, since a fault is a town's state and not this script's failure; exit 2 when
--town names no town in the state, or a file cannot be read.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "site"))
from build_site import NOT_DRAWN  # noqa: E402  the town pages' own words for each fault

# Two labels the site has no sentence for, because it shows such a town's earlier sheets.
EXTRA = {
    "held": "it drew, but the change gate held the new map for a person to look at; the page still shows the earlier one.",
    "drew": "it drew and is published.",
}


def fault_of(st, suppressed):
    """The town's fault label, or "drew" for a town with none."""
    if suppressed:
        return "withdrawn"
    kind = st.get("kind") or "other"
    if kind == "S5":
        return "held" if st.get("decision") == "hold" else "drew"
    return kind


def describe(label):
    return NOT_DRAWN.get(label) or EXTRA.get(label) or "a fault this script has no words for."


def rows(towns, suppressed):
    out = []
    for name in sorted(towns, key=str.lower):
        st = towns[name]
        label = fault_of(st, name in suppressed)
        out.append({"town": name, "fault": label, "why": st.get("why"), "checkedAt": st.get("checkedAt"),
                    "datedEnd": st.get("datedEnd") or [],
                    "suppressed": suppressed.get(name) if name in suppressed else None})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="List the towns with no map, and why, grouped by fault.")
    ap.add_argument("--state", default=os.path.join(ROOT, "state"), help="the state/ folder to read")
    ap.add_argument("--kind", help="only this fault, e.g. T6, RED, census, withdrawn, held")
    ap.add_argument("--town", help="one town's whole record, spelt as in the town list")
    ap.add_argument("--all", action="store_true", help="list the towns that drew as well")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    a = ap.parse_args(argv)
    try:
        with open(os.path.join(a.state, "fingerprints.json"), encoding="utf-8") as fh:
            towns = json.load(fh).get("towns", {})
        sup_path = os.path.join(a.state, "suppressed.json")
        suppressed = {}
        if os.path.exists(sup_path):
            with open(sup_path, encoding="utf-8") as fh:
                suppressed = {k: v for k, v in json.load(fh).items() if not k.startswith("_")}
    except (OSError, ValueError) as e:
        print(f"faults.py: cannot read the state: {e}", file=sys.stderr)
        return 2

    if a.town:
        hit = next((n for n in towns if n.lower() == a.town.lower()), None)
        if not hit:
            print(f"faults.py: no town called {a.town!r} in the state ({len(towns)} towns).", file=sys.stderr)
            return 2
        label = fault_of(towns[hit], hit in suppressed)
        rec = {"town": hit, "fault": label, "meaning": describe(label), "state": towns[hit]}
        if hit in suppressed:
            rec["suppressed"] = suppressed[hit]
        print(json.dumps(rec, indent=1, ensure_ascii=False))
        return 0

    rs = rows(towns, suppressed)
    if not a.all:
        rs = [r for r in rs if r["fault"] != "drew"]
    if a.kind:
        rs = [r for r in rs if r["fault"].lower() == a.kind.lower()]
    if a.json:
        print(json.dumps(rs, indent=1, ensure_ascii=False))
        return 0

    groups = {}
    for r in rs:
        groups.setdefault(r["fault"], []).append(r)
    faulty = sum(len(v) for k, v in groups.items() if k != "drew")
    print(f"{faulty} of {len(towns)} towns have a fault" + (f" of kind {a.kind}" if a.kind else "") + ".")
    for label in sorted(groups, key=lambda k: (k == "drew", -len(groups[k]), k)):
        print(f"\n{label} ({len(groups[label])}): {describe(label)}")
        for r in groups[label]:
            extra = []
            if r["datedEnd"]:
                extra.append("ending: " + "; ".join(r["datedEnd"]))
            if r["suppressed"]:
                extra.append(f"withdrawn since {r['suppressed'].get('since')}: {r['suppressed'].get('why')}")
            print(f"  {r['town']}  (checked {r['checkedAt']})" + ("  " + " | ".join(extra) if extra else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
