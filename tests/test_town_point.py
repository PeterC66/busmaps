"""towns/town-count_2026-11-27.py: where a town in more than one district is measured (found 16
December 2026, when St Neots was measured in Bedford and Telford in Shropshire, 8 km out).

load_buas() is tested over a made-up ONS index, the whole script over a made-up timetable whose
buses call only in the town's main part, and the committed list is read for towns the old points got
wrong. Run from the repository root, as CI does (there are no placeholders):
python -I -m unittest discover -s tests -p test_town_point.py -v
"""
import contextlib
import csv
import importlib.util
import io
import os
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "towns", "town-count_2026-11-27.py")
spec = importlib.util.spec_from_file_location("town_count", SCRIPT)
tc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tc)

# Eastham is in Zeal, with a corner in Ayle that the ONS lists first, 7 km away. Solo is in one district.
INDEX = [("Eastham", "Ayle", "E1", 52.0, -0.1), ("Eastham", "Zeal", "E1", 52.0, 0.0), ("Solo", "Zeal", "E2", 52.5, 0.3)]


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.at = lambda n: os.path.join(tmp.name, n)
        with open(self.at("ipn.csv"), "w", encoding="latin-1", newline="") as f:
            w = csv.writer(f)
            w.writerow("ctry23nm descnm place23nm lad23nm bua22cd lat long".split())
            w.writerows(["England", "BUA", n, d, c, la, lo] for n, d, c, la, lo in INDEX)
        self.evidence("E1,Eastham,Zeal / Ayle")

    def evidence(self, *rows):
        with open(self.at("main.csv"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(("code,name,district",) + rows) + "\n")


class Point(Files):
    def points(self, main=True):
        buas = tc.load_buas(self.at("ipn.csv"), tc.read_main(self.at("main.csv")) if main else None)
        return [(b["name"], b["lad"], b["lat"], b["lon"]) for b in buas]

    def test_the_point_is_the_main_districts_part(self):
        self.assertEqual(self.points(), [("Eastham", "Zeal / Ayle", 52.0, 0.0), ("Solo", "Zeal", 52.5, 0.3)])

    def test_without_the_evidence_the_first_part_stands(self):
        self.assertEqual(self.points(False)[0], ("Eastham", "Ayle / Zeal", 52.0, -0.1))

    def test_evidence_that_does_not_fit_the_index_stops_the_run(self):
        for rows in ((), ("E1,Eastham,Zeal / Other",), ("E1,Eastham,Zeal",)):
            self.evidence(*rows)
            with self.assertRaises(SystemExit, msg=rows) as stop:
                self.points()
            self.assertIn("Eastham (E1)", str(stop.exception))


class WholeScript(Files):
    def test_routes_are_counted_round_the_main_part(self):
        with zipfile.ZipFile(self.at("feed.zip"), "w") as z:
            z.writestr("stops.txt", "stop_id,stop_lat,stop_lon\nS,52.001,0.001\n")
            z.writestr("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
                                       "start_date,end_date\nD,1,1,1,1,1,0,0,20261101,20271231\n")
            z.writestr("agency.txt", "agency_id,agency_name\nA,Buses\n")
            z.writestr("routes.txt", "route_id,agency_id,route_short_name,route_type\nR1,A,1,3\nR2,A,2,3\n")
            trips = [(f"{r}-{h}", r, f"{h:02d}:00:00") for r in ("R1", "R2") for h in range(8, 13)]
            z.writestr("trips.txt", "trip_id,route_id,service_id\n" + "".join(f"{t},{r},D\n" for t, r, _ in trips))
            z.writestr("stop_times.txt", "trip_id,stop_id,arrival_time,departure_time\n"
                       + "".join(f"{t},S,{at},{at}\n" for t, _r, at in trips))

        def count(*more):
            argv = ["x", "--ipn", self.at("ipn.csv"), "--gtfs", self.at("feed.zip"), "--week", "2026-11-30",
                    "--out", self.at("out"), *more]
            with mock.patch.object(tc.sys, "argv", argv), mock.patch.object(tc, "SAMPLE_N", 0), \
                    contextlib.redirect_stderr(io.StringIO()):
                tc.main()
            with open(self.at("out/town-count.csv"), encoding="utf-8", newline="") as f:
                return {r["name"]: (r["district"], r["lon"], r["routes_1.0km"]) for r in csv.DictReader(f)}

        self.assertEqual(count()["Eastham"], ("Ayle / Zeal", "-0.10000", "0"))
        self.assertEqual(count("--main", self.at("main.csv"))["Eastham"], ("Zeal / Ayle", "0.00000", "2"))


class CommittedList(unittest.TestCase):
    """The committed list is the one --main makes: the points are the ONS index's for the main district."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "towns", "town-count_2026-11-27.csv"), encoding="utf-8", newline="") as f:
            cls.rows = {r["code"]: r for r in csv.DictReader(f)}
        cls.by_name = {r["name"]: r for r in cls.rows.values()}

    def test_towns_the_old_points_missed_are_measured_in_the_town(self):
        for town, at, old in (("Telford", (52.6990, -2.4679), 0),
                              ("Milton Keynes", (52.0416, -0.7574), 1),
                              ("Runcorn", (53.3301, -2.7254), 0),
                              ("Northampton", (52.2476, -0.8713), 1),
                              ("Torquay", (50.4771, -3.5276), 1),
                              ("Newmarket", (52.2504, 0.3993), 0),
                              ("St Neots", (52.2253, -0.2583), 3)):
            with self.subTest(town=town):
                r = self.by_name[town]
                self.assertLess(tc.km(float(r["lat"]), float(r["lon"]), *at), 0.1)
                self.assertGreater(int(r["routes_1.0km"]), old)

    def test_the_list_and_the_evidence_name_the_same_main_district(self):
        main = tc.read_main(os.path.join(ROOT, "towns", "main-district_2026-12-16.csv"))
        split = {c: r["district"].split(" / ") for c, r in self.rows.items() if " / " in r["district"]}
        self.assertEqual(split, main)


if __name__ == "__main__":
    unittest.main()
