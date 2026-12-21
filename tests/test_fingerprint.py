"""pipeline/fingerprint.py over a two-town feed slice built here: an unchanged town is skipped,
a town whose services changed is rebuilt, and a new engine rebuilds every town.

The slice is a few rows of GTFS in a fresh SQLite file, in the tables and columns region_feed_build.py
writes and fingerprint.py reads; nothing is downloaded.
"""
import contextlib
import csv
import datetime as dt
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import fingerprint  # noqa: E402

TODAY = "2026-12-07"
ENGINE = "a" * 40
FEED = "20261204_000000"
WEEKDAYS = ("1", "1", "1", "1", "1", "0", "0")

STOPS = (("A1", 52.000, 0.000), ("A2", 52.001, 0.001), ("B1", 53.000, -1.000), ("B2", 53.001, -1.001))
# route_id, short name, [(trip_id, [stops in order])]
ROUTES = (("R1", "1", [("T1", ["A1", "A2"]), ("T2", ["A1", "A2"])]),
          ("R2", "2", [("T3", ["B1", "B2"])]))
NEW_AT_BETA = ("R3", "3", [("T4", ["B2", "B1"])])


def make_slice(folder, routes):
    os.makedirs(folder, exist_ok=True)
    db = os.path.join(folder, "bus.sqlite")
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE stops (stop_id TEXT, stop_lat TEXT, stop_lon TEXT);
        CREATE TABLE agency (agency_id TEXT, agency_name TEXT);
        CREATE TABLE routes (route_id TEXT, agency_id TEXT, route_short_name TEXT);
        CREATE TABLE trips (trip_id TEXT, route_id TEXT, service_id TEXT);
        CREATE TABLE stop_times (trip_id TEXT, stop_id TEXT, stop_sequence TEXT);
        CREATE TABLE calendar (service_id TEXT, monday TEXT, tuesday TEXT, wednesday TEXT, thursday TEXT,
                               friday TEXT, saturday TEXT, sunday TEXT, start_date TEXT, end_date TEXT);
        CREATE TABLE calendar_dates (service_id TEXT, date TEXT, exception_type TEXT);
    """)
    con.executemany("INSERT INTO stops VALUES (?, ?, ?)", [(s, str(la), str(lo)) for s, la, lo in STOPS])
    con.execute("INSERT INTO agency VALUES ('AG', 'Test Buses')")
    con.execute("INSERT INTO calendar VALUES ('WK', ?, ?, ?, ?, ?, ?, ?, '20260101', '20271231')", WEEKDAYS)
    for rid, short, trips in routes:
        con.execute("INSERT INTO routes VALUES (?, 'AG', ?)", (rid, short))
        for tid, seq in trips:
            con.execute("INSERT INTO trips VALUES (?, ?, 'WK')", (tid, rid))
            con.executemany("INSERT INTO stop_times VALUES (?, ?, ?)", [(tid, s, str(i)) for i, s in enumerate(seq, 1)])
    con.commit()
    con.close()
    with open(os.path.join(folder, "feed_info.json"), "w", encoding="utf-8") as fh:
        json.dump({"feed_info": {"feed_version": FEED}}, fh)
    return db


class Fingerprint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.csv = os.path.join(self.dir, "tile.csv")
        with open(self.csv, "w", encoding="utf-8", newline="") as fh:
            fh.write("name,lat,lon\nAlpha,52.0,0.0\nBeta,53.0,-1.0\n")
        self.plan = os.path.join(self.dir, "plan.json")
        with open(self.plan, "w", encoding="utf-8") as fh:
            json.dump({"today": TODAY, "tiles": {"tile-01": ["Alpha", "Beta"]}, "requests": [], "force": False}, fh)

    def tearDown(self):
        self.tmp.cleanup()

    def run_fp(self, db, state, out, engine=ENGINE):
        argv = ["--db", db, "--tile-csv", self.csv, "--tile", "tile-01", "--plan", self.plan,
                "--state", state, "--engine", engine, "--out", out]
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"}
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fingerprint.main(argv), 0)
        with open(os.path.join(out, "select.json"), encoding="utf-8") as fh:
            sel = json.load(fh)
        with open(os.path.join(out, "rebuild.csv"), encoding="utf-8", newline="") as fh:
            rebuild = [r["name"] for r in csv.DictReader(fh)]
        return sel, rebuild

    def built_state(self, sel):
        """state/fingerprints.json as publish.py leaves it after building both towns today."""
        p = os.path.join(self.dir, "fingerprints.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"towns": {n: {"fingerprint": sel[n]["fingerprint"], "builtEngine": ENGINE, "builtAt": TODAY,
                                     "builtFeed": FEED, "centre": sel[n]["centre"]} for n in ("Alpha", "Beta")}}, fh)
        return p

    def test_first_run_builds_every_town(self):
        db = make_slice(os.path.join(self.dir, "slice"), ROUTES)
        sel, rebuild = self.run_fp(db, os.path.join(self.dir, "none.json"), os.path.join(self.dir, "o1"))
        self.assertEqual(sel["Alpha"]["reasons"], ["new"])
        self.assertEqual(sel["Beta"]["reasons"], ["new"])
        self.assertEqual(sel["Alpha"]["routes"], ["Test Buses|1"])
        self.assertEqual(rebuild, ["Alpha", "Beta"])

    def test_unchanged_town_is_skipped(self):
        db = make_slice(os.path.join(self.dir, "slice"), ROUTES)
        first, _ = self.run_fp(db, os.path.join(self.dir, "none.json"), os.path.join(self.dir, "o1"))
        state = self.built_state(first)
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o2"))
        self.assertEqual(sel["Alpha"]["reasons"], [])
        self.assertEqual(sel["Beta"]["reasons"], [])
        self.assertEqual(sel["Alpha"]["fingerprint"], first["Alpha"]["fingerprint"])
        self.assertEqual(rebuild, [])

    def test_a_build_that_stopped_is_tried_again(self):
        """Its page says so (build_site.NOT_DRAWN["other"]); every other kind waits for a change."""
        db = make_slice(os.path.join(self.dir, "slice"), ROUTES)
        first, _ = self.run_fp(db, os.path.join(self.dir, "none.json"), os.path.join(self.dir, "o1"))
        state = self.built_state(first)
        with open(state, encoding="utf-8") as fh:
            st = json.load(fh)
        st["towns"]["Alpha"]["kind"], st["towns"]["Beta"]["kind"] = "other", "RED"
        with open(state, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o2"))
        self.assertEqual(sel["Alpha"]["reasons"], ["unfinished"])
        self.assertEqual(rebuild, ["Alpha"])

    def test_changed_town_is_rebuilt_and_its_neighbour_is_not(self):
        folder = os.path.join(self.dir, "slice")
        first, _ = self.run_fp(make_slice(folder, ROUTES), os.path.join(self.dir, "none.json"),
                               os.path.join(self.dir, "o1"))
        state = self.built_state(first)
        db = make_slice(folder, ROUTES + (NEW_AT_BETA,))      # a new route at Beta's stops
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o2"))
        self.assertEqual(sel["Alpha"]["reasons"], [])
        self.assertEqual(sel["Beta"]["reasons"], ["services"])
        self.assertNotEqual(sel["Beta"]["fingerprint"], first["Beta"]["fingerprint"])
        self.assertEqual(sel["Beta"]["routes"], ["Test Buses|2", "Test Buses|3"])
        self.assertEqual(rebuild, ["Beta"])

    def test_new_engine_rebuilds_every_town(self):
        db = make_slice(os.path.join(self.dir, "slice"), ROUTES)
        first, _ = self.run_fp(db, os.path.join(self.dir, "none.json"), os.path.join(self.dir, "o1"))
        state = self.built_state(first)
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o2"), engine="b" * 40)
        self.assertEqual(sel["Alpha"]["reasons"], ["engine"])
        self.assertEqual(rebuild, ["Alpha", "Beta"])



class EndingSoon(unittest.TestCase):
    """A town drawn with a route left off and named as ending (engine 1.2.12) is rebuilt on a new feed,
    which may extend the route, and once on the day after the date, so the note comes off."""
    PREV = {"fingerprint": "f", "builtEngine": ENGINE, "builtAt": "2026-12-15", "builtFeed": FEED,
            "endingSoon": [{"route": "631", "operators": "Carousel Buses", "ends": "2026-12-18"}]}

    def why(self, today, feed=FEED, **prev):
        return fingerprint.reasons_of(dict(self.PREV, **prev), "f", ENGINE, dt.date.fromisoformat(today), 90, feed)

    def test_not_before_the_day_after_the_end_date_on_the_same_feed(self):
        self.assertEqual(self.why("2026-12-18"), [])

    def test_the_day_after_the_end_date(self):
        self.assertEqual(self.why("2026-12-19"), ["endingSoon"])

    def test_a_new_feed(self):
        self.assertEqual(self.why("2026-12-16", feed="20261216_040000"), ["endingSoon"])

    def test_once_only_and_never_without_an_ending_route(self):
        self.assertEqual(self.why("2026-12-20", builtAt="2026-12-19"), [])
        self.assertEqual(self.why("2026-12-19", endingSoon=None), [])

if __name__ == "__main__":
    unittest.main()
