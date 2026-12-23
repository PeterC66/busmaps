"""Plan C10, near-copies (buses-data `Development Docs/near-copies-rule_2026-12-04.md`): two places
whose sheets draw exactly the same routes, and share at least half the stops within reach of the
place with fewer, print one sheet, the keeper's. The five tests the paper names come first, each run
through publish.py over a tile record, as a build run would; then the parts that carry them out --
the sheets left out of the upload, a person's keeper list, a keeper change held, a town leaving a
group rebuilt, tile_record.py's reachStops and the town page. Always --dry-run, so no `gh` is called.

The two pairs are the paper's own, measured on feed 20261127_042338: Nutfield (16 stops within
reach, 12 in its own NaPTAN locality) and South Nutfield (20 and 6) share 12 stops and the routes
315 400 410 410A 612; Stow (4 and 3) and Sturton by Stow (8 and 9) share 2 and the routes 100 105
106 976 CRC1. Stop ids here are made up; only the counts are the paper's.
"""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "site"))
import fingerprint  # noqa: E402
import near_copies  # noqa: E402
import publish  # noqa: E402
import tile_record  # noqa: E402

TODAY = "2026-12-08"
FEED, ENGINE = "20261127_042338", "n" * 40
NUTFIELD_ROUTES = ["315", "400", "410", "410A", "612"]
STOW_ROUTES = ["100", "105", "106", "976", "CRC1"]


def stops(prefix, n, start=0):
    return [f"{prefix}{i:03d}" for i in range(start, start + n)]


def services(routes):
    return [{"route": r, "operator": "Test Buses", "where": "A – B", "days": "Mon-Sat", "notes": [],
             "colour": "#4477AA", "textOn": "#fff"} for r in routes]


def record(routes, reach, own, centre, decision="publish", kind="S5"):
    drawn = kind == "S5"
    return {"fingerprint": "f", "routes": [f"Test Buses|{r}" for r in routes], "reasons": ["new"],
            "changeComing": None, "checkedAt": TODAY, "feedVersion": FEED, "built": True,
            "outcome": {"kind": kind, "sheets": {"internal.svg": "h"} if drawn else {}},
            "gate": {"decision": decision, "why": "new" if drawn else "no sheets before or now (" + kind + ")"},
            "centre": centre, "builtAt": TODAY, "drawnOn": TODAY, "builtFeed": FEED, "builtEngine": ENGINE,
            "datedEnd": None, "services": services(routes) if drawn else None,
            "reachStops": sorted(reach) if drawn else None, "ownStops": own if drawn else None}


# Nutfield 16 stops, South Nutfield 20, 12 of them shared; South Nutfield has MORE stops within
# reach, so only the own-locality count (12 to 6) makes Nutfield the keeper, as the paper requires.
NUTFIELD = stops("N", 16)
SOUTH_NUTFIELD = stops("N", 12, 4) + stops("S", 8)
# Stow 4 stops, Sturton by Stow 8; `shared` of Stow's are Sturton's too.
def stow_pair(shared):
    sturton = stops("T", 8)
    return sturton[:shared] + stops("W", 4 - shared), sturton


def write(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False) if not isinstance(obj, str) else fh.write(obj)


def read(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


TOWNS_CSV = ("code,name,district,lat,lon,built,routes_0.6km,routes_1.0km,routes_1.6km,routes_1.0km_list\n"
             "E1,Nutfield,Tandridge,51.23951,-0.12718,,5,5,5,\n"
             "E2,South Nutfield,Reigate and Banstead / Tandridge,51.21190,-0.14701,,5,5,5,\n"
             "E3,Stow (West Lindsey),West Lindsey,53.32742,-0.67592,,5,5,5,\n"
             "E4,Sturton by Stow,West Lindsey,53.31465,-0.66508,,5,5,5,\n"
             "E5,Ramsey,Huntingdonshire,52.45,-0.10,yes,5,5,5,\n"
             "E6,Bury,Huntingdonshire,52.44,-0.11,,5,5,5,\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.d = self.tmp.name
        self.state = os.path.join(d, "state")
        self.records = os.path.join(d, "records")
        self.sheets = os.path.join(d, "sheets")
        self.towns = os.path.join(d, "towns.csv")
        write(self.towns, TOWNS_CSV)
        self.plan = os.path.join(d, "plan.json")
        write(self.plan, {"today": TODAY, "tiles": {"tile-01": []}, "osm": {"extract": "england-261207"},
                          "engine": ENGINE, "scope": "all", "force": False, "requests": []})
        self.held = os.path.join(d, "held.json")
        write(self.held, [])
        write(os.path.join(self.state, "fingerprints.json"), {"towns": {}})
        self.failed, self.deferred = (), ()        # towns whose upload does not finish, or is not started

    def tearDown(self):
        self.tmp.cleanup()

    def tile(self, **towns):
        write(os.path.join(self.records, "tile-tile-01", "record.json"),
              {"_tile": {"tile": "tile-01", "feedVersion": FEED}, **towns})
        for name, rec in towns.items():
            if rec["gate"]["decision"] == "publish":
                for f in ("internal.pdf", "external.pdf", "internal.jpg", "external.jpg"):
                    write(os.path.join(self.sheets, name, f), "sheet")

    def uploaded(self):
        """What upload_sheets.py would write after the near-copies step: every folder left."""
        up = {"_upload": {"status": "ok", "deferred": list(self.deferred)}}
        for name in (os.listdir(self.sheets) if os.path.isdir(self.sheets) else []):
            if name in (*self.failed, *self.deferred):
                continue
            up[name] = {"files": {"internal.jpg": 1}}
        p = os.path.join(self.d, "uploaded.json")
        write(p, up)
        return p

    def run_build(self):
        """The publish job's two steps, as build.yml runs them: near_copies.py drops the merged
        towns' sheets before the upload, then publish.py folds what went up."""
        with contextlib.redirect_stdout(io.StringIO()):
            rc = near_copies.main(["--state", self.state, "--records", self.records, "--towns", self.towns,
                                   "--sheets", self.sheets])
        self.assertEqual(rc, 0)
        argv = ["--state", self.state, "--records", self.records, "--plan", self.plan, "--held", self.held,
                "--run-url", "https://example.invalid/run/1", "--dry-run", "--repo", "test/test",
                "--towns", self.towns, "--uploaded", self.uploaded()]
        env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT")}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            rc = publish.main(argv)
        self.out = out.getvalue()
        return rc

    def fps(self):
        return read(os.path.join(self.state, "fingerprints.json"))["towns"]

    def published(self):
        return read(os.path.join(self.state, "published-outcomes.json"))


class TheFiveTests(Base):
    """The paper's tests, each seen red before it was trusted (tests/prove_red.py)."""

    def test_nutfield_and_south_nutfield_merge_into_nutfield(self):
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272]),
                     "South Nutfield": record(NUTFIELD_ROUTES, SOUTH_NUTFIELD, 6, [51.2325, -0.1395])})
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertEqual((fps["South Nutfield"].get("nearCopy") or {}).get("keeper"), "Nutfield")
        self.assertNotIn("nearCopy", fps["Nutfield"])
        self.assertIn("published", fps["Nutfield"])
        self.assertNotIn("published", fps["South Nutfield"])
        self.assertNotIn("South Nutfield", self.published())
        self.assertFalse(os.path.exists(os.path.join(self.sheets, "South Nutfield")),
                         "a merged town's sheets must not reach the upload")
        self.assertTrue(os.path.exists(os.path.join(self.sheets, "Nutfield")))

    def test_one_route_more_on_one_side_does_not_merge(self):
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272]),
                     "South Nutfield": record(NUTFIELD_ROUTES + ["420"], SOUTH_NUTFIELD, 6, [51.2325, -0.1395])})
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertNotIn("nearCopy", fps["South Nutfield"])
        self.assertIn("published", fps["South Nutfield"])
        self.assertIn("South Nutfield", self.published())

    def test_stow_and_sturton_merge_at_two_shared_stops_of_four(self):
        stow, sturton = stow_pair(2)
        self.tile(**{"Stow (West Lindsey)": record(STOW_ROUTES, stow, 3, [53.3274, -0.6759]),
                     "Sturton by Stow": record(STOW_ROUTES, sturton, 9, [53.3147, -0.6651])})
        self.assertEqual(self.run_build(), 0)
        self.assertEqual((self.fps()["Stow (West Lindsey)"].get("nearCopy") or {}).get("keeper"), "Sturton by Stow")
        self.assertNotIn("nearCopy", self.fps()["Sturton by Stow"])

    def test_stow_and_sturton_do_not_merge_at_one_shared_stop(self):
        stow, sturton = stow_pair(1)
        self.tile(**{"Stow (West Lindsey)": record(STOW_ROUTES, stow, 3, [53.3274, -0.6759]),
                     "Sturton by Stow": record(STOW_ROUTES, sturton, 9, [53.3147, -0.6651])})
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertNotIn("nearCopy", fps["Stow (West Lindsey)"])
        self.assertIn("Stow (West Lindsey)", self.published())

    def test_a_refused_place_leaves_its_neighbour_published_as_itself(self):
        # Refused by the T6 sanity check after drawing: even a record that still carries the stops
        # and services it drew is no sheet to be a copy of.
        refused = record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272])
        refused.update(outcome={"kind": "T6", "sheets": {}},
                       gate={"decision": "none", "why": "no sheets before or now (T6)"})
        self.tile(**{"Nutfield": refused,
                     "South Nutfield": record(NUTFIELD_ROUTES, SOUTH_NUTFIELD, 6, [51.2325, -0.1395])})
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertNotIn("nearCopy", fps["Nutfield"], "a refused place is published as refused, never merged")
        self.assertNotIn("nearCopy", fps["South Nutfield"])
        self.assertIn("published", fps["South Nutfield"])
        self.assertTrue(os.path.exists(os.path.join(self.sheets, "South Nutfield")))


class TheRuleCarriedOut(Base):
    def test_a_hand_built_town_keeps_its_sheet_whatever_the_counts(self):
        # The paper's Ramsey and Bury: Bury has more stops of every kind, Ramsey was built by hand.
        self.tile(**{"Bury": record(["30", "31"], stops("B", 18), 30, [52.44, -0.11]),
                     "Ramsey": record(["30", "31"], stops("B", 10), 18, [52.45, -0.10])})
        self.assertEqual(self.run_build(), 0)
        self.assertEqual((self.fps()["Bury"].get("nearCopy") or {}).get("keeper"), "Ramsey")

    def test_a_person_names_the_keeper(self):
        write(os.path.join(self.state, "keepers.json"),
              {"_about": "x", "South Nutfield": {"why": "a test", "since": TODAY}})
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272]),
                     "South Nutfield": record(NUTFIELD_ROUTES, SOUTH_NUTFIELD, 6, [51.2325, -0.1395])})
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertEqual((fps["Nutfield"].get("nearCopy") or {}).get("keeper"), "South Nutfield")
        self.assertNotIn("nearCopy", fps["South Nutfield"])

    def test_a_named_keeper_with_no_sheets_up_is_rebuilt_before_it_takes_over(self):
        # South Nutfield was merged, so none of its sheets are in the store. A person names it keeper:
        # Nutfield's sheets stay on both pages for now, and South Nutfield is rebuilt for its own.
        write(os.path.join(self.state, "keepers.json"), {"South Nutfield": {"why": "a test", "since": TODAY}})
        write(os.path.join(self.state, "fingerprints.json"), {"towns": {
            "Nutfield": {"kind": "S5", "published": {"drawnOn": "2026-12-04"},
                         "drawnRoutes": NUTFIELD_ROUTES, "reachStops": NUTFIELD, "ownStops": 12},
            "South Nutfield": {"kind": "S5", "nearCopy": {"keeper": "Nutfield", "since": "2026-12-04"},
                               "drawnRoutes": NUTFIELD_ROUTES, "reachStops": SOUTH_NUTFIELD, "ownStops": 6}}})
        self.tile()
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertEqual((fps["South Nutfield"].get("nearCopy") or {}).get("keeper"), "Nutfield")
        self.assertEqual(fps["South Nutfield"].get("unmerged"), TODAY)
        self.assertNotIn("nearCopy", fps["Nutfield"])
        self.assertIn("published", fps["Nutfield"])

    def test_a_keeper_change_is_held_for_a_person(self):
        # Last run South Nutfield was kept; nothing a person wrote says so now, and the rule would keep
        # Nutfield. The old keeper stands and one held issue says why.
        write(os.path.join(self.state, "fingerprints.json"), {"towns": {
            "Nutfield": {"kind": "S5", "nearCopy": {"keeper": "South Nutfield", "since": "2026-12-04"},
                         "drawnRoutes": NUTFIELD_ROUTES, "reachStops": NUTFIELD, "ownStops": 12},
            "South Nutfield": {"kind": "S5", "published": {"drawnOn": "2026-12-04"},
                               "drawnRoutes": NUTFIELD_ROUTES, "reachStops": SOUTH_NUTFIELD, "ownStops": 6}}})
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272])})
        self.assertEqual(self.run_build(), 0)
        fps = self.fps()
        self.assertEqual((fps["Nutfield"].get("nearCopy") or {}).get("keeper"), "South Nutfield")
        acts = read(os.path.join(self.d, "actions.json"))
        opened = [a["title"] for a in acts if a["do"] == "open"]
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].startswith("Keeper held: South Nutfield - "), opened[0])

    def test_a_town_that_leaves_its_group_is_rebuilt(self):
        # Nutfield was merged; South Nutfield is now refused, so Nutfield leaves the group without
        # being rebuilt this run: it is marked, and the next fingerprint run rebuilds it.
        write(os.path.join(self.state, "fingerprints.json"), {"towns": {
            "Nutfield": {"kind": "S5", "nearCopy": {"keeper": "South Nutfield", "since": "2026-12-04"},
                         "drawnRoutes": NUTFIELD_ROUTES, "reachStops": NUTFIELD, "ownStops": 12,
                         "fingerprint": "same", "builtEngine": ENGINE, "builtAt": TODAY}}})
        self.tile(**{"South Nutfield": record(NUTFIELD_ROUTES, SOUTH_NUTFIELD, 6, [51.2325, -0.1395],
                                              decision="none", kind="RED")})
        self.assertEqual(self.run_build(), 0)
        st = self.fps()["Nutfield"]
        self.assertNotIn("nearCopy", st)
        self.assertEqual(st.get("unmerged"), TODAY)
        self.assertEqual(fingerprint.reasons_of(st, "same", ENGINE, dt_today(), 90, FEED), ["unmerged"])

    def south_nutfield_live(self, **more):
        """South Nutfield's own sheets are up; Nutfield is new, and would be the keeper."""
        write(os.path.join(self.state, "fingerprints.json"), {"towns": {
            "South Nutfield": {"kind": "S5", "published": {"drawnOn": "2026-12-04"}, "fingerprint": "old",
                               "drawnRoutes": NUTFIELD_ROUTES, "reachStops": SOUTH_NUTFIELD, "ownStops": 6}, **more}})
        write(os.path.join(self.state, "published-outcomes.json"), {"South Nutfield": {"kind": "S5", "sheets": {}}})

    def test_a_town_keeps_its_live_map_when_the_keepers_sheets_did_not_go_up(self):
        """Review BM-04: a `publish` decision is not a sheet in the store."""
        self.south_nutfield_live()
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272])})
        self.failed = ("Nutfield",)
        self.assertEqual(self.run_build(), 1)
        st = self.fps()["South Nutfield"]
        self.assertNotIn("nearCopy", st)
        self.assertEqual(st.get("published"), {"drawnOn": "2026-12-04"})
        self.assertIn("South Nutfield", self.published())
        self.assertEqual(read(os.path.join(self.state, "last-run.json"))["nearCopies"], {})

    def test_a_town_redrawn_beside_a_deferred_keeper_keeps_its_old_sheets_and_is_rebuilt(self):
        """Its own new sheets were left out of the upload for the keeper's sake, so they are not live
        either: nothing of the rebuild is recorded, it is marked, and a deferral is still not red."""
        self.south_nutfield_live()
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272]),
                     "South Nutfield": record(NUTFIELD_ROUTES, SOUTH_NUTFIELD, 6, [51.2325, -0.1395])})
        self.deferred = ("Nutfield",)
        self.assertEqual(self.run_build(), 0)
        st = self.fps()["South Nutfield"]
        self.assertNotIn("nearCopy", st)
        self.assertEqual(st.get("published"), {"drawnOn": "2026-12-04"})
        self.assertEqual(st["fingerprint"], "old")
        self.assertEqual(st.get("unmerged"), TODAY)

    def test_a_town_stays_on_its_old_keeper_when_the_new_ones_sheets_did_not_go_up(self):
        """Bury showed South Nutfield's sheets; a person names Nutfield keeper, whose upload fails. South
        Nutfield's are still up, so Bury goes on showing them rather than no map at all."""
        write(os.path.join(self.state, "keepers.json"), {"Nutfield": {"why": "a test", "since": TODAY}})
        self.south_nutfield_live(Bury={"kind": "S5", "drawnRoutes": NUTFIELD_ROUTES, "reachStops": SOUTH_NUTFIELD,
                                       "ownStops": 1, "nearCopy": {"keeper": "South Nutfield", "sharedStops": 20,
                                                                   "since": "2026-12-04"}})
        self.tile(**{"Nutfield": record(NUTFIELD_ROUTES, NUTFIELD, 12, [51.2395, -0.1272])})
        self.failed = ("Nutfield",)
        self.assertEqual(self.run_build(), 1)
        fps = self.fps()
        self.assertIn("published", fps["South Nutfield"])
        self.assertEqual(fps["Bury"].get("nearCopy"), {"keeper": "South Nutfield", "sharedStops": 20, "since": "2026-12-04"})
        self.assertNotIn("unmerged", fps["Bury"])

    def test_a_keeper_whose_printed_sheets_are_missing_still_keeps_its_group(self):
        """Drawn but not printed (decision none, kind S5) is an unfinished build, not a refusal: the
        keeper's old sheets are up, so the town that shows them goes on doing so."""
        self.south_nutfield_live(Nutfield={"kind": "S5", "drawnRoutes": NUTFIELD_ROUTES, "reachStops": NUTFIELD,
                                           "ownStops": 1, "nearCopy": {"keeper": "South Nutfield", "since": "2026-12-04"}})
        self.tile(**{"South Nutfield": record(NUTFIELD_ROUTES, SOUTH_NUTFIELD, 6, [51.2325, -0.1395], decision="none")})
        self.run_build()
        fps = self.fps()
        self.assertIn("published", fps["South Nutfield"])
        self.assertEqual((fps["Nutfield"].get("nearCopy") or {}).get("keeper"), "South Nutfield")


def dt_today():
    import datetime
    return datetime.date.fromisoformat(TODAY)


class ReachStops(unittest.TestCase):
    def test_pack_records_the_stops_within_reach_and_the_locality_count(self):
        with tempfile.TemporaryDirectory() as d:
            root, town = os.path.join(d, "build"), "Nutfield"
            db = os.path.join(d, "bus.sqlite")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE stops (stop_id TEXT, stop_lat TEXT, stop_lon TEXT)")
            # 0.5 km and 1.1 km north are within reach (1.2 km); 1.3 km north is not
            con.executemany("INSERT INTO stops VALUES (?,?,?)",
                            [("near", "51.2440", "-0.1272"), ("edge", "51.2494", "-0.1272"),
                             ("far", "51.2512", "-0.1272"), ("nowhere", "", "")])
            con.commit()
            con.close()
            write(os.path.join(root, "outcomes.json"), {town: {"kind": "S5", "sheets": {}}})
            write(os.path.join(root, "gate.json"), {town: {"decision": "unchanged", "why": "same"}})
            write(os.path.join(root, "runs.json"), {
                "_run": {"feedVersion": FEED, "engineCommit": ENGINE},
                town: {"centre": {"centre": [51.2395, -0.1272], "source": "ons", "nameCentre": {"stops": 12}}}})
            write(os.path.join(root, "Areas", town, "S4-generate", "2026-12-08_101500", "routes.json"),
                  {"internalDesc": {"315": ["Redhill – Oxted", "Mon-Sat"]}})
            sel = os.path.join(d, "select.json")
            write(sel, {"_select": {"today": TODAY, "feedVersion": FEED},
                        town: {"fingerprint": "f", "changeComing": None, "routes": [], "reasons": ["engine"],
                               "centre": [51.2395, -0.1272]}})
            a = SimpleNamespace(select=sel, root=root, tile="tile-01", out=os.path.join(d, "out"),
                                sheets=os.path.join(d, "sheets"), db=db, engine=None, naptan=None, ipn=None)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tile_record.cmd_pack(a), 0)
            rec = read(os.path.join(d, "out", "record.json"))[town]
            self.assertEqual(rec.get("reachStops"), ["edge", "near"])
            self.assertEqual(rec.get("ownStops"), 12)


class TownPage(unittest.TestCase):
    def test_a_merged_town_shows_its_keepers_sheets_and_the_keeper_names_it(self):
        import build_site
        with tempfile.TemporaryDirectory() as d:
            state, out, sheets = os.path.join(d, "state"), os.path.join(d, "site"), os.path.join(d, "sheets")
            pub = {"drawnOn": "2026-12-08", "feed": FEED, "engine": ENGINE, "services": services(NUTFIELD_ROUTES)}
            write(os.path.join(state, "fingerprints.json"), {"towns": {
                "Nutfield": {"kind": "S5", "decision": "publish", "published": pub, "centre": [51.24, -0.13]},
                "South Nutfield": {"kind": "S5", "decision": "publish", "centre": [51.23, -0.14],
                                   "nearCopy": {"keeper": "Nutfield", "since": "2026-12-08"}}}})
            write(os.path.join(state, "published-outcomes.json"), {"Nutfield": {"kind": "S5"}})
            for f in ("internal.jpg", "external.jpg", "internal.pdf", "external.pdf"):
                write(os.path.join(sheets, "Nutfield", f), "x")
            towns = os.path.join(d, "towns.csv")
            write(towns, TOWNS_CSV)
            engine = os.path.join(ROOT, "tests", "fixtures", "site", "engine")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc = build_site.main(["--state", state, "--towns", towns, "--engine", engine, "--out", out,
                                      "--sheets", sheets])
            self.assertEqual(rc, 0)
            with open(os.path.join(out, "south-nutfield", "index.html"), encoding="utf-8") as fh:
                merged = fh.read()
            with open(os.path.join(out, "nutfield", "index.html"), encoding="utf-8") as fh:
                keeper = fh.read()
            self.assertIn("Buses within Nutfield", merged)
            self.assertIn("same as Nutfield", merged)
            self.assertIn('href="../south-nutfield/"', keeper)


if __name__ == "__main__":
    unittest.main()
