"""towns/main_district.py: which district of a town that crosses a boundary comes first in the town
list, and so which authority its page names (found 16 December 2026, when St Neots named Bedford).

The rule's steps are tested one by one through decide(); the whole script is run over a made-up
border at longitude 0, "Ayle" to the left and "Zeal" to the right; and the committed list is read
for towns whose council was checked by hand. Run from the repository root, as CI does (there are no
placeholders): python -I -m unittest discover -s tests -p test_main_district.py -v
"""
import contextlib
import csv
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "towns"))
sys.path.insert(0, os.path.join(ROOT, "site"))
import build_site  # noqa: E402
import main_district as md  # noqa: E402

NONE = Counter()


def decide(named=NONE, bracket="", locality=NONE, area=NONE, near=NONE, hand=None, districts=("A", "B", "C")):
    return md.decide(list(districts), named, bracket, locality, area, near, hand)


class Rule(unittest.TestCase):
    def test_most_of_the_towns_own_stops_decide_and_the_rest_follow_by_stops(self):
        self.assertEqual(decide(Counter(B=1, C=9), locality=Counter(A=1)), (["C", "B", "A"], "stops"))

    def test_a_close_split_of_stops_is_settled_by_the_ons_locality(self):
        self.assertEqual(decide(Counter(A=10, B=8), locality=Counter(B=1)), (["B", "A", "C"], "locality"))
        self.assertEqual(decide(Counter(A=8, B=10)), (["B", "A", "C"], "most"))

    def test_the_bracket_in_the_name_beats_a_locality_of_the_same_name_nearby(self):
        self.assertEqual(decide(bracket="B", locality=Counter(A=1)), (["B", "A", "C"], "bracket"))
        self.assertEqual(decide(bracket="near Elsewhere", locality=Counter(C=1))[1], "locality")

    def test_a_tie_is_no_answer(self):
        self.assertEqual(decide(Counter(A=2, B=2), locality=Counter(A=1, B=1), near=Counter(B=3)),
                         (["B", "A", "C"], "near"))

    def test_with_no_answer_a_district_with_no_stops_is_not_first(self):
        self.assertEqual(decide(near=Counter(B=1, C=1)), (["B", "C", "A"], "listed"))
        self.assertEqual(decide(), (["A", "B", "C"], "listed"))

    def test_a_correction_by_hand_beats_the_stops(self):
        self.assertEqual(decide(Counter(A=9), hand="C"), (["C", "A", "B"], "hand"))


class WholeScript(unittest.TestCase):
    """Eastham is mostly in Zeal, with a corner in Ayle that the ONS lists first."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.at = lambda n: os.path.join(tmp.name, n)
        cols = "ctry23nm descnm place23nm lad23nm lad23cd bua22cd lat long".split()
        places = [("BUA", "Eastham", "Ayle", "E1", -0.005), ("BUA", "Eastham", "Zeal", "E1", 0.02),
                  ("BUA", "Solo", "Zeal", "E2", 0.3), ("LOC", "Farm", "Ayle", "", -0.01)]
        with open(self.at("ipn.csv"), "w", encoding="cp1252", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for kind, name, d, code, lon in places:
                w.writerow(["England", kind, name, d, {"Ayle": "E07000001", "Zeal": "E07000002"}[d], code, 52.0, lon])
        with open(self.at("towns.csv"), "w", encoding="utf-8", newline="\n") as f:
            f.write("code,name,district,lat,lon\nE1,Eastham,Ayle / Zeal,52.00000,-0.00500\nE2,Solo,Zeal,52.00000,0.30000\n")
        box = lambda a, b: [[[a, 51], [b, 51], [b, 53], [a, 53], [a, 51]]]
        with open(self.at("b.json"), "w", encoding="utf-8") as f:
            json.dump({"E07000001": box(-1, 0), "zeal": box(0, 1)}, f)      # Zeal has no ONS code in the map
        db = sqlite3.connect(self.at("naptan.sqlite"))
        db.execute("create table naptan (ATCOCode, LocalityName, ParentLocalityName, Town, lat, lon, StopType)")
        for i, (loc, lon, kind) in enumerate([("Eastham", 0.01, "BCT"), ("Eastham", 0.02, "BCT"), ("Eastham", 0.03, "BCS"),
                                              ("Eastham", -0.004, "BCT"), ("Farm", -0.006, "BCT"),
                                              *[("Eastham", -0.01, "RLY")] * 9, *[("Eastham", -0.9, "BCT")] * 9]):
            db.execute("insert into naptan values (?,?,?,?,?,?,?)", (f"{i:03d}", loc, "", "", 52.0005, lon, kind))
        db.commit()
        db.close()

    def run_it(self, *more):
        with contextlib.redirect_stderr(io.StringIO()):
            code = md.main(["order", "--towns", self.at("towns.csv"), "--ipn", self.at("ipn.csv"), "--naptan",
                            self.at("naptan.sqlite"), "--boundaries", self.at("b.json"), "--evidence", self.at("e.csv"), *more])
        self.assertEqual(code, 0)
        with open(self.at("towns.csv"), encoding="utf-8", newline="") as f:
            return f.read()

    def test_only_the_order_changes_and_a_second_run_changes_nothing(self):
        before = self.run_it()
        self.assertIn("Eastham,Ayle / Zeal,", before)                       # no --apply, no change
        after = self.run_it("--apply")
        self.assertEqual(after, before.replace("Ayle / Zeal", "Zeal / Ayle"))
        self.assertEqual(self.run_it("--apply"), after)

    def test_the_evidence_counts_bus_stops_of_that_name_within_reach(self):
        self.run_it()
        with open(self.at("e.csv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([(r["name"], r["rule"], r["stops_named"]) for r in rows], [("Eastham", "stops", "Zeal 3; Ayle 1")])


class CommittedList(unittest.TestCase):
    """The authority named first for towns checked by hand on 16 December 2026, through the site's own lookup."""

    def test_border_towns_name_their_own_authority(self):
        with open(os.path.join(ROOT, "towns", "town-count_2026-11-27.csv"), encoding="utf-8") as f:
            district = {r["name"]: r["district"] for r in csv.DictReader(f)}
        auth = build_site.Authorities(os.path.join(ROOT, "site", "data"))
        for town, lta in {
                "St Neots": "Cambridgeshire and Peterborough Combined Authority",
                "Aldershot": "Hampshire County Council", "Ascot": "Royal Borough of Windsor and Maidenhead",
                "Alsager": "Cheshire East Council", "Stamford": "Lincolnshire County Council",
                "Haverhill": "Suffolk County Council", "Diss": "Norfolk County Council",
                "Dartford": "Kent County Council", "Harlow": "Essex County Council",
                "Haslemere": "Surrey County Council", "Cleveleys": "Lancashire County Council",
                "Kidsgrove": "Staffordshire County Council", "Yeovil": "Somerset Council",
                "Plaitford": "Hampshire County Council", "Wynyard": "Tees Valley Combined Authority"}.items():
            with self.subTest(town=town):
                self.assertEqual(auth.ltas(district[town])[0], lta)
        self.assertIn("Bedford Borough Council", auth.ltas(district["St Neots"]))       # the others still follow


if __name__ == "__main__":
    unittest.main()
