"""pipeline/publish.py folding one tile's record into state/: what a `publish`, a `hold` and a
`none` decision each do to the published outcome and the town page's dated line, and what happens
to a publish whose sheets did not reach the store (C12). Always --dry-run, so no `gh` is called.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import publish  # noqa: E402

TODAY = "2026-12-04"
OLD_ENGINE, NEW_ENGINE = "o" * 40, "n" * 40
OLD = {"drawnOn": "2026-11-20", "engine": OLD_ENGINE, "feed": "20261113_040000"}
SERVICES = [{"route": "1", "operator": "Test Buses", "where": "A – B", "days": "Mon-Sat", "notes": [],
             "colour": "#4477AA", "textOn": "#fff"}]
PLACES = [{"routes": ["1"], "places": ["Midway", "B"]}]


def town_state(kind):
    return {"fingerprint": "old", "routes": ["Test Buses|1"], "builtAt": "2026-11-20", "builtFeed": OLD["feed"],
            "builtEngine": OLD_ENGINE, "kind": kind, "decision": "publish", "published": dict(OLD)}


def record(decision, kind, why):
    return {"fingerprint": "new", "routes": ["Test Buses|1"], "reasons": ["engine"], "changeComing": None,
            "checkedAt": TODAY, "feedVersion": "20261127_042338", "built": True,
            "outcome": {"kind": kind, "sheets": {"internal.svg": "x-" + kind} if kind == "S5" else {},
                        "register": {"1": "#4477AA"} if kind == "S5" else None},
            "gate": {"decision": decision, "why": why}, "centre": [52.0, 0.0], "builtAt": TODAY,
            "drawnOn": TODAY, "builtFeed": "20261127_042338", "builtEngine": NEW_ENGINE, "datedEnd": None,
            "services": SERVICES if kind == "S5" else None, "places": PLACES if kind == "S5" else None}


class Publish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.state = os.path.join(d, "state")
        os.makedirs(self.state)
        towns = {"Pubton": town_state("S5"), "Holdby": town_state("S5"), "Noneham": town_state("S5")}
        self.old_outcomes = {n: {"kind": "S5", "sheets": {"internal.svg": "old-" + n}} for n in towns}
        self.write(os.path.join(self.state, "fingerprints.json"), {"towns": towns})
        self.write(os.path.join(self.state, "published-outcomes.json"), self.old_outcomes)
        recs = {"_tile": {"tile": "tile-01", "feedVersion": "20261127_042338"},
                "Pubton": record("publish", "S5", "redrawn, 1 route before and 1 now"),
                "Holdby": record("hold", "S5", "lost more than half its routes"),
                "Noneham": record("none", "RED", "sheets before, none now (RED)")}
        self.records = os.path.join(d, "records")
        self.write(os.path.join(self.records, "record-tile-01", "record.json"), recs)
        self.plan = os.path.join(d, "plan.json")
        self.write(self.plan, {"today": TODAY, "tiles": {"tile-01": ["Pubton", "Holdby", "Noneham"]},
                               "osm": {"extract": "england-261203"}, "engine": NEW_ENGINE, "scope": "all",
                               "force": False, "requests": []})
        self.held = os.path.join(d, "held.json")
        self.write(self.held, [])

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def write(p, obj):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False)

    def read(self, name):
        with open(os.path.join(self.state, name), encoding="utf-8") as fh:
            return json.load(fh)

    def run_publish(self, *extra):
        argv = ["--state", self.state, "--records", self.records, "--plan", self.plan, "--held", self.held,
                "--run-url", "https://example.invalid/run/1", "--dry-run", "--repo", "test/test", *extra]
        env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT")}
        with mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return publish.main(argv)

    def test_publish_moves_the_outcome_and_the_dated_line(self):
        self.assertEqual(self.run_publish(), 0)
        fps, pub = self.read("fingerprints.json")["towns"], self.read("published-outcomes.json")
        self.assertEqual(pub["Pubton"], {"kind": "S5", "sheets": {"internal.svg": "x-S5"}})
        self.assertEqual(fps["Pubton"]["decision"], "publish")
        self.assertEqual(fps["Pubton"]["published"]["drawnOn"], TODAY)
        self.assertEqual(fps["Pubton"]["published"]["engine"], NEW_ENGINE)
        self.assertEqual(fps["Pubton"]["published"]["services"], SERVICES)
        self.assertEqual(fps["Pubton"]["published"].get("places"), PLACES)
        self.assertEqual(self.read("colours.json")["Pubton"], {"1": "#4477AA"})

    def test_hold_keeps_the_published_sheets_and_opens_an_issue(self):
        self.assertEqual(self.run_publish(), 0)
        fps, pub = self.read("fingerprints.json")["towns"], self.read("published-outcomes.json")
        self.assertEqual(pub["Holdby"], self.old_outcomes["Holdby"])
        self.assertEqual(fps["Holdby"]["decision"], "hold")
        self.assertEqual(fps["Holdby"]["published"], OLD)
        self.assertEqual(fps["Holdby"]["fingerprint"], "new")       # what it was checked against moves
        self.assertNotIn("Holdby", self.read("colours.json"))
        with open(os.path.join(self.tmp.name, "actions.json"), encoding="utf-8") as fh:
            actions = json.load(fh)
        self.assertEqual([(a["do"], a.get("label"), a.get("title")) for a in actions],
                         [("open", "held", "Rebuild held: Holdby - lost more than half its routes")])

    def test_unchanged_fills_in_missing_places_and_moves_nothing_else(self):
        """Sheets published before C19 carry no places; an unchanged rebuild drew the same sheets, so
        its places are filled in, and the dated line, services and engine stay as they were."""
        with open(os.path.join(self.records, "record-tile-01", "record.json"), encoding="utf-8") as fh:
            recs = json.load(fh)
        recs["Pubton"] = record("unchanged", "S5", "the same sheets")
        recs["Holdby"] = record("unchanged", "S5", "the same sheets")
        recs["Holdby"]["places"] = None          # a record from before C19 fills in nothing
        self.write(os.path.join(self.records, "record-tile-01", "record.json"), recs)
        self.assertEqual(self.run_publish(), 0)
        fps = self.read("fingerprints.json")["towns"]
        self.assertEqual(fps["Pubton"]["published"], dict(OLD, services=SERVICES, places=PLACES))
        self.assertEqual(fps["Holdby"]["published"], dict(OLD, services=SERVICES))

    def test_ending_soon_is_kept_from_the_build_and_moves_on_the_page_only_with_its_sheets(self):
        """engine 1.2.12: the top-level endingSoon is the latest build's, for fingerprint.py's trigger;
        published.endingSoon is the published sheets', for the town page."""
        ending = [{"route": "631", "operators": "Carousel Buses", "ends": "2026-12-18"}]
        fp, rp = os.path.join(self.state, "fingerprints.json"), os.path.join(self.records, "record-tile-01", "record.json")
        with open(fp, encoding="utf-8") as fh:
            old = json.load(fh)
        old["towns"]["Noneham"]["endingSoon"] = ending
        self.write(fp, old)
        with open(rp, encoding="utf-8") as fh:
            recs = json.load(fh)
        recs["Pubton"]["endingSoon"] = recs["Holdby"]["endingSoon"] = ending
        self.write(rp, recs)
        self.assertEqual(self.run_publish(), 0)
        fps = self.read("fingerprints.json")["towns"]
        self.assertEqual(fps["Pubton"]["endingSoon"], ending)
        self.assertEqual(fps["Pubton"]["published"].get("endingSoon"), ending)
        self.assertEqual(fps["Holdby"]["endingSoon"], ending)          # held: the trigger still sees it
        self.assertEqual(fps["Holdby"]["published"], OLD)              # but the page keeps the old sheets'
        self.assertNotIn("endingSoon", fps["Noneham"])                 # a build without one clears it

    def test_none_takes_the_sheets_down(self):
        self.assertEqual(self.run_publish(), 0)
        fps, pub = self.read("fingerprints.json")["towns"], self.read("published-outcomes.json")
        self.assertEqual(pub["Noneham"]["kind"], "RED")
        self.assertEqual(fps["Noneham"]["decision"], "none")
        self.assertNotIn("published", fps["Noneham"])

    def test_the_buses_of_a_town_without_a_map_follow_its_last_build(self):
        """`buses` goes into state for a town that did not draw or was held, and goes once its map is live
        (16 December 2026)."""
        buses = [{"route": "1", "operator": "Test Buses", "days": "Mon-Sat"}]
        fp, rp = os.path.join(self.state, "fingerprints.json"), os.path.join(self.records, "record-tile-01", "record.json")
        with open(fp, encoding="utf-8") as fh:
            old = json.load(fh)
        reach = [{"routes": ["1"], "places": ["Midway"]}]
        old["towns"]["Pubton"].update(buses=buses, busPlaces=reach)
        self.write(fp, old)
        with open(rp, encoding="utf-8") as fh:
            recs = json.load(fh)
        recs["Noneham"]["buses"] = recs["Holdby"]["buses"] = buses
        recs["Noneham"]["busPlaces"] = reach
        self.write(rp, recs)
        self.assertEqual(self.run_publish(), 0)
        fps = self.read("fingerprints.json")["towns"]
        self.assertEqual(fps["Noneham"].get("buses"), buses)
        self.assertEqual(fps["Holdby"].get("buses"), buses)
        self.assertNotIn("buses", fps["Pubton"])
        self.assertEqual(fps["Noneham"].get("busPlaces"), reach)
        self.assertNotIn("busPlaces", fps["Pubton"])

    def test_publish_not_uploaded_is_not_live(self):
        """A failed upload: the gate said publish, but the sheets are not in the store, so nothing
        about the town moves and the run is red."""
        up = os.path.join(self.tmp.name, "uploaded.json")
        self.write(up, {"_upload": {"status": "failed", "why": "the store refused"}})
        self.assertEqual(self.run_publish("--uploaded", up), 1)
        fps, pub = self.read("fingerprints.json")["towns"], self.read("published-outcomes.json")
        self.assertEqual(pub["Pubton"], self.old_outcomes["Pubton"])
        self.assertEqual(fps["Pubton"]["published"], OLD)
        self.assertEqual(fps["Pubton"]["fingerprint"], "old")
        self.assertEqual(self.read("last-run.json")["upload"]["notLive"], ["Pubton"])

    def edit_record(self, **towns):
        p = os.path.join(self.records, "record-tile-01", "record.json")
        with open(p, encoding="utf-8") as fh:
            recs = json.load(fh)
        for name, change in towns.items():
            recs[name].update(change)
        self.write(p, recs)

    def test_a_drawn_town_with_no_sheets_is_unfinished_and_red(self):
        """tile_record.py's "drawn, but no printed sheets" (decision none, kind S5), whatever broke the
        print step: nothing about the town moves, so the next run builds it again (review BM-01)."""
        self.edit_record(Pubton=record("none", "S5", "redrawn; no printed sheets to publish (print_sheets.py)"))
        rc = self.run_publish()
        fps, pub = self.read("fingerprints.json")["towns"], self.read("published-outcomes.json")
        self.assertEqual(pub["Pubton"], self.old_outcomes["Pubton"])
        self.assertEqual(fps["Pubton"], dict(town_state("S5"), changeComing=None))
        self.assertNotIn("Pubton", self.read("colours.json"))
        self.assertEqual(self.read("last-run.json")["gate"].get("notFinished"), 1)
        self.assertEqual(rc, 1)

    def test_a_town_due_a_rebuild_it_did_not_get_is_not_called_checked(self):
        """checkedAt is what the page's "had not changed, so nothing needed redrawing" is read from, so it
        moves only when that is true (review BM-02)."""
        up = os.path.join(self.tmp.name, "uploaded.json")
        self.write(up, {"_upload": {"status": "done", "deferred": ["Pubton"]}})      # not uploaded
        self.edit_record(Holdby={"built": False}, Noneham={"built": False, "reasons": []})
        self.run_publish("--uploaded", up)
        fps = self.read("fingerprints.json")["towns"]
        self.assertNotIn("checkedAt", fps["Pubton"])       # due, drawn, not live
        self.assertNotIn("checkedAt", fps["Holdby"])       # due, and its tile did not finish it
        self.assertEqual(fps["Noneham"]["checkedAt"], TODAY)     # looked at, and nothing was due

    def test_a_failed_withdrawal_is_red(self):
        """A map a person took down that is still at its public address (review BM-03)."""
        up = os.path.join(self.tmp.name, "uploaded.json")
        doc = {"_upload": {"status": "done", "withdrawFailed": {}}, "Pubton": {"files": {}}}
        self.write(up, doc)
        self.assertEqual(self.run_publish("--uploaded", up), 0)
        doc["_upload"]["withdrawFailed"] = {"Badton": "move failed: refused"}
        self.write(up, doc)
        self.assertEqual(self.run_publish("--uploaded", up), 1)
        self.assertEqual(self.read("last-run.json")["upload"]["withdrawFailed"], {"Badton": "move failed: refused"})

    def test_a_missing_upload_record_is_red_even_with_nothing_to_publish(self):
        """The upload step died before writing anything, so no withdrawal was read back either."""
        self.edit_record(Pubton=record("unchanged", "S5", "the same sheets"))
        self.assertEqual(self.run_publish("--uploaded", os.path.join(self.tmp.name, "absent.json")), 1)


if __name__ == "__main__":
    unittest.main()
