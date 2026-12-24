#!/usr/bin/env python3
"""publish.py -- the publish job: fold every tile's record into the state this repository keeps,
open an issue for each town the change gate held, and answer the rebuild requests.

WHY. Plan C8 and C9, buses-data's `BusMapsUK/Every English town, unattended - the plan
2026-11-30.md`. The state is small and committed on EVERY run, because GitHub disables a public
repository's scheduled workflows after sixty days without "activity" and does not say what counts;
a commit is the activity the plan relies on, and C13 (T9) proves it.

THE STATE, in <state folder>:

  fingerprints.json        per town: the fingerprint and routes it was last built from, the date,
                           feed and engine of that build, its centre, its outcome and the gate's
                           decision, the route a census refusal was for when that route ends
                           inside 28 days, the latest changeComing, and checkedAt, the last run
                           that rebuilt the town or found nothing to rebuild it for (never one that
                           owed it a rebuild and did not deliver, because its page reads the date
                           as "nothing needed redrawing"); and
                           `published`, the date the published sheets were drawn and their feed
                           and engine, which only a `publish` decision moves (the town page's
                           dated line, site/build_site.py), and since C18 `services`, the sheet's
                           Services panel as data (tile_record.py services_of), and since C19
                           `places`, the external sheet's places spoke by spoke (places_of),
                           each of which an `unchanged` rebuild also fills in where it is missing;
                           and `buses`, for a town whose last build did not draw or was held, the buses
                           its S1 record lists (tile_record.py buses_of) and `busPlaces`, the
                           places they reach (bus_places_of), dropped once its map is live
  published-outcomes.json  per town, the outcome now published (sample_build.py classify's shape,
                           sheet hashes as tile_record.py rehash makes them): what the next run's
                           gate compares with. A held town keeps its old outcome, because its old
                           sheets stay. It is the "last published build" C9 names, so with
                           --uploaded it moves only for a town whose upload was read back (C12)
  colours.json             per town, its colour register (plan C15 item 2; the engine's
                           colour_register.py says what an entry holds): which colour each route
                           is drawn in, since when, and the colours of withdrawn routes held back
                           before reuse. A town's entry moves only when its new sheets are live
                           (publish or unchanged, drawn), so it always describes the sheets up;
                           a held town keeps its old entry. The next run's drafts read it, and
                           its gate holds a rebuild that recolours a published route unless a
                           person has edited this file to say so: the one way to recolour.
  last-run.json            this run: when, which data and engine, what each trigger selected, the
                           gate's tally, which tiles did not report, and the issues touched

ISSUES, unless --dry-run. A held town gets one open issue labelled `held` (none is opened while
one is open for it); it is closed with a note when a later rebuild passes the gate. A `rebuild`
request is closed with what the rebuild found: new sheets, nothing changed (with where to correct
the data at source), held, or not drawn. A request naming no town in the list is closed saying so.
A request for a town that was in scope but not rebuilt (its tile failed) is left open.

NOT LIVE, with --uploaded (plan C12). A town the gate publishes whose sheets are not in
<uploaded.json> -- the upload failed, or was skipped because no store is configured or the run is
a dry run -- is folded as if its tile had not finished it: its fingerprint, build and outcome are
NOT recorded, so every trigger that chose it fires again at the next run; its published outcome and
dated line stay as they were; and its rebuild request stays open. A failed upload makes the run
red; a skipped one does not, and says why. So does a WITHDRAWAL that failed (`withdrawFailed`): a
map a person took down is still at its public address. Without --uploaded every publish decision is taken as
live, as before C12.

DRAWN BUT NOT PRINTED (near_copies.py unprinted()). A town whose record says it drew and yet has no
sheets is folded as unfinished in the same way, and the run is red, whatever broke: recording it as
built would make every later rebuild "unchanged", and its sheets would never go up.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I publish.py --state <state folder> --records <records folder> --plan <plan.json>
           --held <held issues.json> --run-url <url> [--uploaded <uploaded.json>] [--dry-run]
           [--repo <owner/name>] [--towns <town list>]

  <state folder>      state/ in a checkout of this repository; created if missing
  <records folder>    holds each tile job's artifact, a record.json at any depth
  <plan.json>         plan_run.py's output for this run
  <held issues.json>  `gh issue list --label held --state open --json number,title`
  <url>               this run's page, quoted in issues and in last-run.json
  <uploaded.json>     upload_sheets.py's output; a missing file counts as a failed upload
  --dry-run          write the state and actions.json, touch no issue
  --repo              passed to gh; defaults to GITHUB_REPOSITORY
  <town list>         towns/town-count_2026-11-27.csv, whose `built` column ranks the towns built by
                      hand first as keepers (near_copies.py); without it none is

It also writes actions.json (the issue actions, done or not) and commit-message.txt beside
<state folder>, and, when
GITHUB_STEP_SUMMARY is set, a summary for the run's page.
DEFERRED AND PARTIAL UPLOADS (site readiness review E-01). A town upload_sheets.py did not start
before its deadline is listed as `deferred`: not live, folded as unfinished, and NOT red, since a
first catalogue publication takes several runs. A record whose status is still "partial" means the
upload step was cut short: the towns it lists are live, the rest are not, and the run is red.

RELEASES (review O-01). A town the gate held and a person released (the dispatch input `release`,
plan_run.py) arrives with `released` in its gate decision. Its state records
`released: {on, why, run}`, last-run.json lists it, and its held issue is closed quoting the reason.

THE MASS HOLD (review O-03). When more towns are held than max(10, 5% of the towns checked), ONE
issue titled "Mass hold: <n> towns held on <date>" lists them all instead of one issue a town, so a
runner or feed fault cannot hit GitHub's limits on created issues, and the run is red. Each town is
held exactly as before.

SUPPRESSED TOWNS (review O-05). Every town named in <state folder>/suppressed.json, which a person
edits, loses its published outcome and its `published` line and carries `suppressed` in its state;
its sheets are moved out of the store by upload_sheets.py and its page says they are withdrawn. A
town whose `suppressed` mark is no longer in the file was LIFTED: fingerprint.py rebuilds it, and
the mark is dropped here once that rebuild is folded.

NEAR-COPIES (plan C10, near_copies.py, which says the rule). Before the fold, the groups are
worked out from the state as committed and every tile's record -- the same inputs, and so the same
answer, as near_copies.py reached before the upload, which left each merged town's sheets out of
it. A merged town is folded as built (its fingerprint and build recorded, so it is not rebuilt
for nothing) but publishes nothing: it loses its own published outcome and `published` line and
carries `nearCopy: {keeper, sharedStops, since}`, and the site shows the keeper's sheets on its
page. A drawn town's state keeps what the rule compares, `drawnRoutes`, `reachStops` and
`ownStops`, moved only with the sheets they describe. A town that leaves its group without being
rebuilt in this run is marked `unmerged`, which fingerprint.py turns into a rebuild, so it gets
its own sheets at the next run; the mark goes when that rebuild is folded. So is a merged town the
rule would now make keeper but whose own sheets are not up (`ownSheetsNeeded`): it stays merged
until its rebuild has put them up. A merge whose keeper's sheets turn out not to be in the store is
undone (keepers_up()): the town keeps the sheets it had, and if it was redrawn in this run it is
marked `unmerged` too, since its own new sheets were left out of the upload. A keeper change the
rule would make is held (near_copies.py): the old keeper stands, and one issue titled "Keeper held:
<town> - ..." with the label `held` says so, closed once no change is held for that town.

THE FEED COUNTS (review O-03). The plan's `feedCounts`, which feed_check.py measured and accepted,
become the baseline in last-run.json that the next run's feed is compared with; a plan without
them keeps the previous baseline.

Exit 0 written, 1 written but a planned tile left no record, a drawn town had no printed sheets, an
upload failed, was cut short or left no record, a withdrawal failed, a mass hold was opened, or an
issue action failed (the run shows red, and the state is still
committed), 2 bad arguments.
"""
import argparse
import datetime as dt
import glob
import json
import os
import subprocess
import sys
import math
from collections import Counter

# build.yml runs this as `python -I`, which leaves this folder off sys.path (run 48908598142).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import near_copies  # noqa: E402

SOURCES = ("bus routes and times are corrected by the operator in the Bus Open Data Service, and places "
           "by anyone in OpenStreetMap (https://www.openstreetmap.org)")


def load_json(p, default=None):
    if p and os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def dump_json(obj, p):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, p)


def answer(name, rec, feed, extract):
    g = rec["gate"]
    data = f"the bus data of feed {feed} and OpenStreetMap as of {extract}"
    if g["decision"] == "publish":
        return f"Rebuilt {name} from {data}. New sheets were drawn: {g['why']}."
    if g["decision"] == "unchanged":
        return (f"Rebuilt {name} from {data}. Nothing changed: the map drawn now is the same as the one "
                f"already made. If something on it is still wrong, it needs correcting at source: {SOURCES}.")
    if g["decision"] == "hold":
        return (f"Rebuilt {name} from {data}, but the change gate held the new sheets ({g['why']}), so the "
                f"published ones stay. The held issue for {name} says more.")
    return (f"Rebuilt {name} from {data}. The engine does not draw this town "
            f"({rec['outcome'].get('kind')}), as before, so it has no sheets.")


def mass_hold_limit(checked):
    """More holds than this in one run open one mass-hold issue instead of one issue a town."""
    return max(10, math.ceil(0.05 * checked))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--held", required=True)
    ap.add_argument("--run-url", required=True)
    ap.add_argument("--uploaded")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--towns")
    a = ap.parse_args(argv)
    uploaded = None
    if a.uploaded:
        uploaded = load_json(a.uploaded) or {"_upload": {"status": "failed", "why": f"{a.uploaded} was not written"}}
    upload = (uploaded or {}).get("_upload") or {}
    withdraw_failed = upload.get("withdrawFailed") or {}
    plan = load_json(a.plan)
    if not isinstance(plan, dict):
        print(f"--plan {a.plan!r} is not plan_run.py's output", file=sys.stderr)
        return 2
    fp_path = os.path.join(a.state, "fingerprints.json")
    pub_path = os.path.join(a.state, "published-outcomes.json")
    fps = (load_json(fp_path, {}) or {}).get("towns", {})
    published = load_json(pub_path, {}) or {}
    col_path = os.path.join(a.state, "colours.json")
    colours = load_json(col_path, {}) or {}
    held_open = load_json(a.held, []) or []
    suppressed = {k: v for k, v in (load_json(os.path.join(a.state, "suppressed.json"), {}) or {}).items()
                  if not k.startswith("_")}
    old_last = load_json(os.path.join(a.state, "last-run.json"), {}) or {}
    deferred = set(upload.get("deferred") or [])

    records, reported = {}, []
    inputs, feed = None, None
    # At any depth: download-artifact puts a lone matching artifact straight into the folder and
    # several into one folder each (run 46836787852, one tile, folded nothing until this read both).
    for f in sorted(glob.glob(os.path.join(a.records, "**", "record.json"), recursive=True)):
        doc = load_json(f)
        meta = doc.pop("_tile", {})
        reported.append(meta.get("tile"))
        feed = feed or meta.get("feedVersion")
        inputs = inputs or meta.get("inputs")
        records.update(doc)
    missing = sorted(set(plan["tiles"]) - set(reported))
    # Near-copies (C10): from the state as committed and the records, as near_copies.py before the upload.
    into, keepers_held = near_copies.plan(fps, records, suppressed, near_copies.hand_built(a.towns),
                                          near_copies.entries(os.path.join(a.state, "keepers.json")))
    # A keeper is only a keeper with its sheets in the store, which only the upload settles (BM-04).
    undone = {}
    if uploaded is not None:
        into, undone = near_copies.keepers_up(into, fps, records, suppressed, uploaded)
    extract = plan["osm"].get("extract") or ((inputs or {}).get("osm") or {}).get("osmBase") or "unknown"

    reasons, tally, results, not_live, unprinted = Counter(), Counter(), {}, [], []
    # Not live, and not a fault: past the upload's deadline, or left out for a keeper that was.
    waits = deferred | {n for n, keeper in undone.items() if keeper in deferred}
    for name, rec in records.items():
        reasons.update(rec["reasons"])
        st = fps.get(name)
        if name in suppressed:
            # never rebuilt while suppressed (fingerprint.py); a record from before is not folded
            rec = dict(rec, built=False)
        if near_copies.unprinted(rec):
            unprinted.append(name)
            rec = dict(rec, built=False)
        if (uploaded is not None and rec.get("built") and rec["gate"]["decision"] == "publish"
                and name not in uploaded and name not in into):
            # New sheets drawn but not live: folded as unfinished, so the next run tries again.
            not_live.append(name)
            rec = dict(rec, built=False)
        if not rec.get("built"):
            if st is not None:
                st["changeComing"] = rec["changeComing"]
                if not rec["reasons"]:
                    st["checkedAt"] = rec["checkedAt"]      # looked at, and nothing was due (BM-02)
            if rec["reasons"]:
                tally[("deferred" if name in waits else "notLive") if name in not_live else "notFinished"] += 1
            continue
        g, o = rec["gate"], rec["outcome"]
        st = fps.setdefault(name, {})
        st.update({k: rec[k] for k in ("fingerprint", "routes", "changeComing", "checkedAt", "centre",
                                       "builtAt", "builtFeed", "builtEngine", "datedEnd")})
        st.update(kind=o.get("kind"), decision=g["decision"], why=g.get("why"), reasons=rec["reasons"])
        # The routes the build left off and named as ending (engine 1.2.12), for fingerprint.py's
        # endingSoon trigger; a record made before 1.2.12 has none.
        if rec.get("endingSoon"):
            st["endingSoon"] = rec["endingSoon"]
        else:
            st.pop("endingSoon", None)
        # The buses of a town without a map (16 December 2026): those of the build just folded, or none.
        # `busPlaces`, the places they reach, moves with them.
        for k in ("buses", "busPlaces"):
            if rec.get(k):
                st[k] = rec[k]
            else:
                st.pop(k, None)
        st.pop("suppressed", None)   # a lifted town's rebuild is folded, so the lift is done
        st.pop("unmerged", None)     # so is the rebuild of a town that left its near-copy group
        if g["decision"] in ("publish", "unchanged") and o.get("kind") == "S5" and rec.get("reachStops"):
            # what the near-copy rule compares, moved only with the sheets it describes (C10)
            st.update(drawnRoutes=near_copies.drawn_routes(rec.get("services")), reachStops=rec["reachStops"],
                      ownStops=rec.get("ownStops") or 0)
        elif g["decision"] != "hold" and o.get("kind") != "S5":
            for k in ("drawnRoutes", "reachStops", "ownStops"):
                st.pop(k, None)
        if g.get("released") and g["decision"] != "hold":
            st["released"] = {"on": plan["today"], "why": g["released"], "run": a.run_url}
        tally[g["decision"]] += 1
        if g["decision"] != "hold":
            # the register lives in colours.json, not twice; the gate compares only `colours`
            published[name] = {k: v for k, v in o.items() if k != "register"}
            if o.get("kind") == "S5" and o.get("register"):
                colours[name] = o["register"]
        # What the town page dates (C11): the sheets now published, which an "unchanged" or held
        # rebuild does not replace, so builtAt above is the wrong date for them.
        if g["decision"] == "publish":
            st["published"] = {"drawnOn": rec.get("drawnOn") or rec["builtAt"], "feed": rec["builtFeed"],
                               "engine": rec["builtEngine"]}
            # The sheets' Services panel as data (C18), moved only with the sheets it describes.
            if rec.get("services") is not None:
                st["published"]["services"] = rec["services"]
            # The external sheet's places (C19), likewise moved only with their sheets.
            if rec.get("places") is not None:
                st["published"]["places"] = rec["places"]
            # The routes those sheets leave off and name as ending (engine 1.2.12), for the town page.
            if rec.get("endingSoon"):
                st["published"]["endingSoon"] = rec["endingSoon"]
            # Which files are in the store, with their bytes (C18), so the page offers the phone's
            # 1200-pixel image only where it was uploaded and states each PDF's size; without
            # --uploaded nothing is known, and none is offered.
            if uploaded is not None and name in uploaded:
                st["published"]["files"] = dict(sorted((uploaded[name].get("files") or {}).items()))
                # The hash of those files, which every link to them carries (build_site.py sheet_version).
                if uploaded[name].get("version"):
                    st["published"]["version"] = uploaded[name]["version"]
        elif (g["decision"] == "unchanged" and st.get("published")
              and any(rec.get(k) is not None and k not in st["published"] for k in ("services", "places"))):
            # sheets published before C18 carry no services, and before C19 no places; an unchanged
            # rebuild drew the same sheets, so the same panel and the same spokes
            for k in ("services", "places"):
                if rec.get(k) is not None and k not in st["published"]:
                    st["published"][k] = rec[k]
        elif g["decision"] != "hold" and o.get("kind") != "S5":
            st.pop("published", None)
        results[name] = rec

    # Near-copies (C10): a merged town shows its keeper's sheets and publishes none of its own.
    for name, st in sorted(fps.items()):
        was = st.get("nearCopy")
        if name in into:
            v = into[name]
            since = was["since"] if was and was.get("keeper") == v["keeper"] else plan["today"]
            st["nearCopy"] = {"keeper": v["keeper"], "sharedStops": v["sharedStops"], "since": since}
            st.pop("published", None)
            st.pop("unmerged", None)
            published.pop(name, None)
            if v.get("ownSheetsNeeded"):
                st["unmerged"] = plan["today"]      # it should keep the sheet: rebuilt for its own first
        elif was:
            del st["nearCopy"]
            if name not in suppressed and (results.get(name) or {}).get("gate", {}).get("decision") != "publish":
                st["unmerged"] = plan["today"]      # fingerprint.py rebuilds it for its own sheets
        elif name in undone and name in not_live:
            st["unmerged"] = plan["today"]          # redrawn, but its sheets were left out for the keeper's

    # Suppressed by a person (O-05): no sheets, whatever any rebuild said.
    for name, entry in sorted(suppressed.items()):
        published.pop(name, None)
        if name in fps:
            fps[name].pop("published", None)
            fps[name]["suppressed"] = entry

    actions = []
    for name, rec in sorted(results.items()):
        g = rec["gate"]
        mine = [i for i in held_open if (i.get("title") or "").startswith(f"Rebuild held: {name} - ")]
        if g["decision"] == "hold" and not mine:
            iss = g.get("issue") or {"title": f"Rebuild held: {name} - {g['why']}", "body": g["why"]}
            actions.append({"do": "open", "label": "held", "title": iss["title"],
                            "body": iss["body"] + f"\n\nRun: {a.run_url}"})
        elif g.get("released") and g["decision"] != "hold":
            for i in mine:
                actions.append({"do": "close", "number": i["number"],
                                "body": f"Released by a person, so the new sheets of {name} are published "
                                        f"although the change gate held them ({g['why']}). The reason given: "
                                        f"{g['released']}\n\nRun: {a.run_url}"})
        elif g["decision"] in ("publish", "unchanged"):
            for i in mine:
                actions.append({"do": "close", "number": i["number"],
                                "body": f"A later rebuild of {name} passed the change gate ({g['why']}), so its "
                                        f"sheets are current again.\n\nRun: {a.run_url}"})
    opens = [x for x in actions if x["do"] == "open"]
    mass = len(opens) > mass_hold_limit(len(records))
    if mass:
        # One issue, not hundreds (O-03): a runner or feed fault holds every town it touches.
        held_now = sorted((n, r["gate"]["why"]) for n, r in results.items() if r["gate"]["decision"] == "hold")
        actions = [x for x in actions if x["do"] != "open"]
        actions.insert(0, {"do": "open", "label": "held",
                           "title": f"Mass hold: {len(held_now)} towns held on {plan['today']}",
                           "body": f"The change gate or the PDF check held {len(held_now)} of the {len(records)} "
                                   f"towns checked in this run, more than the {mass_hold_limit(len(records))} that "
                                   "get an issue each. So many holds at once usually means a broken or partial bus "
                                   "feed or a change to the build machine, not real changes; every held town keeps "
                                   "its published sheets. RUNBOOK.md, \"A mass hold\", says what to do.\n\n"
                                   + "\n".join(f"- {n}: {w}" for n, w in held_now)})
    # A keeper change held for a person (C10): one issue per town that keeps its sheet meanwhile.
    for h in keepers_held:
        k = h["keeper"]
        if not any((i.get("title") or "").startswith(f"Keeper held: {k} - ") for i in held_open):
            actions.append({"do": "open", "label": "held",
                            "title": f"Keeper held: {k} - the near-copy rule would now keep {h['wouldKeep']}",
                            "body": f"{k} and {h['wouldKeep']} draw the same buses over much the same stops, so they "
                                    f"share one sheet (plan C10). {k} has kept it so far, and the rule would now keep "
                                    f"{h['wouldKeep']}'s instead, which would swap the sheet both pages show. So {k} "
                                    "keeps it until a person decides: name the town to keep in state/keepers.json "
                                    "(RUNBOOK.md, \"Choose which near-copy keeps its sheet\").\n\n"
                                    f"Run: {a.run_url}"})
    for i in held_open:
        t = i.get("title") or ""
        if t.startswith("Keeper held: ") and t.split(" - ", 1)[0][len("Keeper held: "):] not in {
                h["keeper"] for h in keepers_held}:
            actions.append({"do": "close", "number": i["number"],
                            "body": f"No keeper change is held for this town any more.\n\nRun: {a.run_url}"})
    for r in plan.get("requests", []):
        if r["town"] is None:
            actions.append({"do": "close", "number": r["number"],
                            "body": "This request does not name a town in the list, so nothing was rebuilt. "
                                    "The title should read `Rebuild: <town>`, with the town spelt as on its "
                                    "page; the list is in towns/ in this repository."})
        elif r["inScope"] and r["town"] in results:
            actions.append({"do": "close", "number": r["number"],
                            "body": answer(r["town"], results[r["town"]], feed, extract) + f"\n\nRun: {a.run_url}"})

    failed = 0
    if not a.dry_run:
        for label, colour, desc in (("held", "d93f0b", "A rebuild the change gate held"),
                                    ("rebuild", "0e8a16", "A request to rebuild a town's map"),
                                    # the issue forms' labels apply only if the label exists already
                                    ("mistake", "fbca04", "A mistake reported on a town's map")):
            subprocess.run(["gh", "label", "create", label, "--repo", a.repo, "--color", colour,
                            "--description", desc, "--force"], capture_output=True, text=True)
        for act in actions:
            if act["do"] == "open":
                cmd = ["gh", "issue", "create", "--repo", a.repo, "--title", act["title"], "--body-file", "-",
                       "--label", act["label"]]
            else:
                # an argument list, never a shell: the issue's text is anyone's
                cmd = ["gh", "issue", "close", str(act["number"]), "--repo", a.repo, "--comment", act["body"]]
            p = subprocess.run(cmd, input=act["body"] if act["do"] == "open" else None,
                               capture_output=True, text=True)
            act["done"] = p.returncode == 0
            if p.returncode:
                act["error"] = (p.stderr or p.stdout).strip()[-500:]
                failed += 1

    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    dump_json({"_about": "Per town: what its map was last built from, and the fingerprint that decides the next "
                         "rebuild. Written by pipeline/publish.py on every run; see pipeline/README.md.",
               "towns": fps}, fp_path)
    dump_json(published, pub_path)
    dump_json(dict(sorted(colours.items())), col_path)
    last = {"at": now, "run": a.run_url, "dryRun": a.dry_run, "today": plan["today"], "feedVersion": feed,
            "osm": plan["osm"], "engine": plan["engine"],
            "scope": plan["scope"] if plan["scope"] == "all" else f"{len(plan['scope'])} towns",
            "force": plan["force"], "tilesPlanned": len(plan["tiles"]), "tilesNotReported": missing,
            "townsChecked": len(records), "selected": dict(sorted(reasons.items())),
            "gate": dict(sorted(tally.items())),
            "upload": None if uploaded is None else {
                "status": upload.get("status"), "why": upload.get("why"), "bucket": upload.get("bucket"),
                "uploaded": sorted(n for n in uploaded if not n.startswith("_")), "notLive": sorted(not_live),
                "withdrawFailed": withdraw_failed},
            "unprinted": sorted(unprinted),
            "issues": Counter(f"{x['do']}{'' if x.get('done', a.dry_run) else ' FAILED'}" for x in actions),
            "massHold": mass,
            "released": {n: r["gate"]["released"] for n, r in sorted(results.items())
                         if r["gate"].get("released") and r["gate"]["decision"] != "hold"},
            "suppressed": sorted(suppressed),
            "nearCopies": {n: v["keeper"] for n, v in sorted(into.items())},
            "keepersHeld": keepers_held,
            "feedCounts": plan.get("feedCounts") or old_last.get("feedCounts"),
            "feedCheck": plan.get("feedCheck"),
            "feedEndings": plan.get("feedEndings")}
    dump_json(last, os.path.join(a.state, "last-run.json"))
    side = os.path.dirname(os.path.abspath(a.state))
    dump_json(actions, os.path.join(side, "actions.json"))
    with open(os.path.join(side, "commit-message.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"Build run {plan['today']}: {len(records)} towns checked on feed {feed}; "
                 + (", ".join(f"{k} {n}" for k, n in sorted(tally.items())) or "nothing rebuilt")
                 + (f"; no record from {len(missing)} tiles" if missing else "") + f"\n\n{a.run_url}\n")

    lines = [f"**{len(records)} towns checked** in {len(reported)} of {len(plan['tiles'])} tiles"
             + (f" (no record from {', '.join(missing)})" if missing else ""),
             f"- feed {feed}, OpenStreetMap {extract}, engine {plan['engine'][:7]}",
             "- selected: " + (", ".join(f"{k} {n}" for k, n in sorted(reasons.items())) or "nothing"),
             "- gate: " + (", ".join(f"{k} {n}" for k, n in sorted(tally.items())) or "nothing built"),
             f"- issues: {len(actions)} actions" + (" (dry run, none taken)" if a.dry_run else
                                                    f", {failed} failed")]
    # A failed upload is red; a skipped one (no store yet, or a dry run) is said, not red.
    cut_short = upload.get("status") == "partial"
    no_record = upload.get("status") == "failed"        # the step died, so no withdrawal was read back either
    upload_failed = cut_short or no_record or (any(n not in waits for n in not_live) and upload.get("status") != "skipped")
    if uploaded is not None:
        lines.append(f"- sheets: {len(uploaded) - 1} towns uploaded and read back"
                     + (f"; NOT LIVE, so folded as unfinished: {', '.join(sorted(not_live))}" if not_live else "")
                     + (f" (upload skipped: {upload.get('why')})" if upload.get("status") == "skipped" else "")
                     + (f"; {len(deferred)} deferred to the next run by the upload's deadline" if deferred else ""))
    if unprinted:
        lines.append(f"- DRAWN BUT NOT PRINTED, so folded as unfinished: {', '.join(sorted(unprinted))}")
    if withdraw_failed:
        lines.append(f"- WITHDRAWAL FAILED, so still at their public address: {', '.join(sorted(withdraw_failed))}")
    if mass:
        lines.append(f"- MASS HOLD: {tally['hold']} towns held, one issue opened for them all")
    if into:
        lines.append(f"- near-copies: {len(into)} towns shown on a neighbour's sheet"
                     + (f"; keeper changes held: {', '.join(h['keeper'] for h in keepers_held)}" if keepers_held else ""))
    if suppressed:
        lines.append(f"- suppressed by a person, so not published: {', '.join(sorted(suppressed))}")
    print("\n".join(lines))
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    if missing:
        print(f"::error::no record from {', '.join(missing)}: those towns were not folded in", file=sys.stderr)
    if mass:
        print(f"::error::a mass hold: {tally['hold']} towns held, more than {mass_hold_limit(len(records))}; "
              "one issue lists them (RUNBOOK.md, \"A mass hold\")", file=sys.stderr)
    if cut_short:
        print("::error::the upload was cut short (uploaded.json is still \"partial\"): the towns it lists are live, "
              "the rest are folded as unfinished and tried again next run", file=sys.stderr)
    elif no_record and not not_live:
        print(f"::error::the upload step left no record ({upload.get('why')}), so nothing it should have done, a "
              "withdrawal included, is known to have happened", file=sys.stderr)
    elif upload_failed:
        print(f"::error::new sheets of {', '.join(sorted(n for n in not_live if n not in waits))} are not live ({upload.get('why') or 'upload failed'}"
              f"{': ' + '; '.join(f'{k}: {v}' for k, v in (upload.get('failed') or {}).items()) if upload.get('failed') else ''}"
              "): their old sheets and outcomes stay, and the next run tries again", file=sys.stderr)
    if unprinted:
        print(f"::error::{', '.join(sorted(unprinted))} drew but left no printed sheets: a fault in the print step, not "
              "in the towns. Their old sheets stay, and the next run builds them again", file=sys.stderr)
    if withdraw_failed:
        print("::error::a suppressed town's sheets are still at their public address, because the withdrawal failed ("
              + "; ".join(f"{k}: {v}" for k, v in sorted(withdraw_failed.items()))
              + "); the next run tries again (RUNBOOK.md, \"The job is red\")", file=sys.stderr)
    return 1 if failed or missing or upload_failed or unprinted or withdraw_failed or mass else 0


if __name__ == "__main__":
    sys.exit(main())
