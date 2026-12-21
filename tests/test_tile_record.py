"""pipeline/tile_record.py: landmarks_licensed() and the published copy of landmarks.json that
`pack` writes with it (site readiness review L-01, busmaps 1c7e7e6). landmarks.json is
OpenStreetMap data, so it carries the ODbL and its attribution, never the site's CC BY. And
places_of() (plan C19): the places the external sheet names, spoke by spoke, and nothing it does
not, read the way gen_external_radial.js at engine 1.2.1 draws them.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import tile_record  # noqa: E402

ODBL = "https://opendatacommons.org/licenses/odbl/1-0/"
LANDMARKS = {"rule": {"walkM": 500, "sheetCap": 30},
             "places": [{"name": "Market Hill", "kind": "square", "osm": "way/1"}]}


def write(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh) if not isinstance(obj, str) else fh.write(obj)


class LandmarksLicensed(unittest.TestCase):
    def test_adds_the_odbl_and_the_attribution(self):
        out = tile_record.landmarks_licensed(LANDMARKS)
        self.assertIn("Open Database Licence", out["licence"])
        self.assertIn(ODBL, out["licence"])
        self.assertIn("© OpenStreetMap contributors", out["attribution"])
        self.assertNotIn("creativecommons", json.dumps(out))

    def test_keeps_the_data_and_leaves_the_input_alone(self):
        before = json.dumps(LANDMARKS, sort_keys=True)
        out = tile_record.landmarks_licensed(LANDMARKS)
        self.assertEqual(json.dumps(LANDMARKS, sort_keys=True), before)
        self.assertEqual(out["places"], LANDMARKS["places"])
        self.assertEqual(out["rule"], LANDMARKS["rule"])

    def test_passes_anything_else_through(self):
        for x in (None, [], "text"):
            self.assertIs(tile_record.landmarks_licensed(x), x)


class PackPublishesTheLicensedCopy(unittest.TestCase):
    def test_published_landmarks_json_carries_the_odbl(self):
        with tempfile.TemporaryDirectory() as d:
            root, town = os.path.join(d, "build"), "Chatteris"
            write(os.path.join(root, "outcomes.json"), {town: {"kind": "S5", "sheets": {}}})
            write(os.path.join(root, "gate.json"), {town: {"decision": "publish", "why": "new"}})
            write(os.path.join(root, "runs.json"), {"_run": {"feedVersion": "f1", "engineCommit": "e" * 40}})
            for f in tile_record.PUBLISHED:
                write(os.path.join(root, "print", town, f), "sheet")
            write(os.path.join(root, "Areas", town, "S4-generate", "2026-12-04_101500", "landmarks.json"), LANDMARKS)
            sel = os.path.join(d, "select.json")
            write(sel, {"_select": {"today": "2026-12-04", "feedVersion": "f1"},
                        town: {"fingerprint": "f", "changeComing": None, "routes": [], "reasons": ["new"],
                               "centre": [52.45, 0.05]}})
            a = SimpleNamespace(select=sel, root=root, tile="tile-01", out=os.path.join(d, "out"),
                                sheets=os.path.join(d, "sheets"))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tile_record.cmd_pack(a), 0)
            with open(os.path.join(d, "sheets", town, "landmarks.json"), encoding="utf-8") as fh:
                got = json.load(fh)
            self.assertIn(ODBL, got.get("licence", ""))
            self.assertIn("OpenStreetMap contributors", got.get("attribution", ""))
            self.assertEqual(got["places"], LANDMARKS["places"])


# An external sheet's routes.json, cut down to what places_of reads, with one of each case the
# generator has: a plain spoke; a route drawn as two arms (spoke keys "242#1" and "242#2"); a shared
# spoke carrying three badges; a lozenge label that differs from the last stop; a tick the labeller
# could not place; and a spoke of an operator the town's overrides hide.
ROUTES = {
    "operators": [{"name": "East Yorkshire", "routes": ["56", "242", "277"]},
                  {"name": "Hidden Coaches", "routes": ["X9"]}],
    "external": [
        {"route": "56", "label": "Cottingham", "stops": ["Fleet Estate", "Hull", "Cottingham"]},
        {"route": "242", "label": "Beverley", "stops": ["Ganstead", "Skirlaugh", "Long Riston", "Beverley"]},
        {"route": "242", "routes": ["242", "277"], "label": "Hedon", "stops": ["Wyton", "Preston", "Hedon"]},
        {"route": "277", "routes": ["277", "933", "956"], "label": "Hull (Paragon Interchange)",
         "stops": ["Hull"]},
        {"route": "X9", "label": "York", "stops": ["Market Weighton", "York"]},
    ],
}
UNPLACED = [{"id": "stop:Skirlaugh@242#1#1", "text": "Skirlaugh", "reason": "no candidate clear"}]


class PlacesOf(unittest.TestCase):
    def s4(self, d, routes=ROUTES, unplaced=UNPLACED, overrides={"hiddenOperators": ["Hidden Coaches"]}):
        f = os.path.join(d, "S4-generate", "v1.0_2026-12-04_1735")
        write(os.path.join(f, "routes.json"), routes)
        if unplaced is not None:
            write(os.path.join(f, "unplaced-external.json"), unplaced)
        if overrides is not None:
            write(os.path.join(f, "overrides.json"), overrides)
        return f

    def test_spokes_in_order_with_their_badges_and_only_the_printed_names(self):
        with tempfile.TemporaryDirectory() as d:
            got = tile_record.places_of(self.s4(d))
        self.assertEqual(got, [
            {"routes": ["56"], "places": ["Fleet Estate", "Hull", "Cottingham"]},
            # Skirlaugh's label was not placed on 242's first arm, so the sheet does not name it there
            {"routes": ["242"], "places": ["Ganstead", "Long Riston", "Beverley"]},
            {"routes": ["242", "277"], "places": ["Wyton", "Preston", "Hedon"]},
            # the lozenge prints the label, never the last stop's own name
            {"routes": ["277", "933", "956"], "places": ["Hull (Paragon Interchange)"]},
            # X9 belongs to a hidden operator, so its spoke is not drawn
        ])

    def test_without_the_sidecars_every_name_is_printed(self):
        with tempfile.TemporaryDirectory() as d:
            got = tile_record.places_of(self.s4(d, unplaced=None, overrides=None))
        self.assertEqual(len(got), 5)
        self.assertEqual(got[1]["places"], ["Ganstead", "Skirlaugh", "Long Riston", "Beverley"])
        self.assertEqual(got[4], {"routes": ["X9"], "places": ["Market Weighton", "York"]})

    def test_no_external_spokes_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(tile_record.places_of(self.s4(d, routes={"operators": []})))
            self.assertIsNone(tile_record.places_of(os.path.join(d, "nowhere")))
            self.assertIsNone(tile_record.places_of(None))

    def test_pack_carries_the_places_in_the_record(self):
        with tempfile.TemporaryDirectory() as d:
            root, town = os.path.join(d, "build"), "Bilton"
            write(os.path.join(root, "outcomes.json"), {town: {"kind": "S5", "sheets": {}}})
            write(os.path.join(root, "gate.json"), {town: {"decision": "unchanged", "why": "same"}})
            write(os.path.join(root, "runs.json"), {"_run": {"feedVersion": "f1", "engineCommit": "e" * 40}})
            self.s4(os.path.join(root, "Areas", town))
            sel = os.path.join(d, "select.json")
            write(sel, {"_select": {"today": "2026-12-04", "feedVersion": "f1"},
                        town: {"fingerprint": "f", "changeComing": None, "routes": [], "reasons": ["age"],
                               "centre": [53.78, -0.26]}})
            a = SimpleNamespace(select=sel, root=root, tile="tile-01", out=os.path.join(d, "out"),
                                sheets=os.path.join(d, "sheets"))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tile_record.cmd_pack(a), 0)
            with open(os.path.join(d, "out", "record.json"), encoding="utf-8") as fh:
                rec = json.load(fh)[town]
            self.assertEqual([sp["routes"] for sp in rec.get("places") or []], [["56"], ["242"], ["242", "277"], ["277", "933", "956"]])


# A census refusal's log, as services_census.py prints it at engine 1.2.2: a dated end, an operator with
# a bracket and a route missing from S1 with no dated end, each line printed twice as the draft does.
LOST_LOG = """services census: 5 route(s) call within 1.0 km of 51.6,-0.6; 2 live and listed, 0 left off by a person, 0 not live, 3 LOST
  LOST 631 (Carousel Buses): calls at High Street (040000001), 0.10 km from the centre; ends 20261218, inside 28 days and not at a date most of its operator's routes end on, so the feed cannot say whether it is being withdrawn; dropped by S1: its registration runs out on 20261218 -- inside the 28-day horizon
  LOST 7 (Coaches (Bucks) Ltd): calls at High Street (040000001), 0.10 km from the centre; runs to 20270827; not in S1's record at all
"""
LOST_LOG += LOST_LOG


class ServicesOf(unittest.TestCase):
    def test_until_a_date_stands_where_the_days_would(self):
        """Engine 1.2.15 prints it for a bus whose days the data does not tell (SC-09)."""
        with tempfile.TemporaryDirectory() as root:
            write(os.path.join(root, "routes.json"), {"internalDesc": {
                "40": ["High Wycombe – Thame", "until 18 December 2026 · via Stokenchurch"], "1": ["A – B", "Mon-Sat · until late"]}})
            got = {s["route"]: (s["days"], s["notes"]) for s in tile_record.services_of(root)}
        self.assertEqual(got, {"40": ("until 18 December 2026", ["via Stokenchurch"]), "1": ("Mon-Sat", ["until late"])})


class BusesOf(unittest.TestCase):
    def s1(self, root, town, run="2026-12-15_0610", services=None, not_on=(), feed=()):
        d = os.path.join(root, "Areas", town, "S1-services", run)
        write(os.path.join(d, "verified-services.json"), {"services": [
            {"route": "102", "operator": "Carousel Buses", "days": "Daily", "journeysPerWeek": 11},
            {"route": "BS1", "operator": "Imperial Coaches Ltd", "days": "Mon-Fri", "journeysPerWeek": 10,
             "termini": ["The Academy"], "headsigns": ["The Academy"]}] if services is None else services,
            "notOnLeaflet": list(not_on)})
        write(os.path.join(d, "gtfs-services.json"), {"services": list(feed)})

    def test_where_each_bus_goes_and_the_places_are_read_beside_the_record(self):
        """Engine 1.2.4's destinations.json: the buses carry its wording, a route it could not tell the
        ends of carries none, and the places are those of listed routes only."""
        with tempfile.TemporaryDirectory() as root:
            self.s1(root, "Beaconsfield", feed=[{"route": "631", "journeysPerWeek": 5}])
            write(os.path.join(root, "Areas", "Beaconsfield", "S1-services", "2026-12-15_0610", "destinations.json"),
                  {"where": {"102": "Slough – Beaconsfield – High Wycombe", "BS1": "", "631": "Beaconsfield – Slough"},
                   "spokes": [{"routes": ["102"], "places": ["Slough"]}, {"routes": ["631"], "places": ["Slough"]},
                              {"routes": ["999"], "places": ["Nowhere"]}, {"routes": ["BS1"], "places": []}]})
            plain = tile_record.buses_of(root, "Beaconsfield")
            lost = tile_record.buses_of(root, "Beaconsfield", LOST_LOG)
            self.assertEqual({b["route"]: b.get("where") for b in lost},
                             {"102": "Slough – Beaconsfield – High Wycombe", "BS1": None, "631": "Beaconsfield – Slough",
                              "7": None})
            self.assertEqual(tile_record.bus_places_of(root, "Beaconsfield", plain), [{"routes": ["102"], "places": ["Slough"]}])
            self.assertEqual([s["routes"] for s in tile_record.bus_places_of(root, "Beaconsfield", lost)], [["102"], ["631"]])
            self.s1(root, "Ramsey")
            self.assertIsNone(tile_record.bus_places_of(root, "Ramsey", tile_record.buses_of(root, "Ramsey")))

    def test_each_service_once_with_few_marked(self):
        with tempfile.TemporaryDirectory() as root:
            self.s1(root, "Beaconsfield")
            self.assertEqual(tile_record.buses_of(root, "Beaconsfield"), [
                {"route": "102", "operator": "Carousel Buses", "days": "Daily"},
                {"route": "BS1", "operator": "Imperial Coaches Ltd", "days": "Mon-Fri", "few": True}])

    def test_a_lost_route_is_added_with_its_days_and_end_date(self):
        with tempfile.TemporaryDirectory() as root:
            self.s1(root, "Beaconsfield", not_on=[{"route": "631", "days": "Mon-Fri"}, {"route": "999", "days": "Sat"}],
                    feed=[{"route": "631", "journeysPerWeek": 5}])
            got = {b["route"]: b for b in tile_record.buses_of(root, "Beaconsfield", LOST_LOG)}
        self.assertEqual(sorted(got), ["102", "631", "7", "BS1"])     # 999 was left off but not LOST
        self.assertEqual(got["631"], {"route": "631", "operator": "Carousel Buses", "days": "Mon-Fri", "few": True,
                                      "until": "2026-12-18"})
        self.assertEqual(got["7"], {"route": "7", "operator": "Coaches (Bucks) Ltd", "days": ""})

    def test_a_bus_whose_days_the_data_does_not_tell_says_until_when(self):
        """SC-09: the data held route 40 for one Friday, and the page said "Fri only"."""
        with tempfile.TemporaryDirectory() as root:
            self.s1(root, "Beaconsfield", feed=[{"route": "102", "journeysPerWeek": 40, "daysUntil": "20261218"}])
            got = {b["route"]: b for b in tile_record.buses_of(root, "Beaconsfield")}
        self.assertEqual(got["102"], {"route": "102", "operator": "Carousel Buses", "days": "", "until": "2026-12-18"})
        self.assertNotIn("until", got["BS1"])

    def test_a_dial_a_ride_left_off_the_sheet_is_listed_as_one_to_book(self):
        with tempfile.TemporaryDirectory() as root:
            self.s1(root, "Tallington", services=[], not_on=[
                {"route": "4S", "operator": "TransportConnect", "days": "Mon-Fri", "onDemand": True},
                {"route": "999", "operator": "X", "days": "Sat"}])
            self.assertEqual(tile_record.buses_of(root, "Tallington"), [
                {"route": "4S", "operator": "TransportConnect", "days": "Mon-Fri", "book": True}])

    def test_the_newest_s1_record_is_read_and_none_is_none(self):
        with tempfile.TemporaryDirectory() as root:
            self.s1(root, "Ramsey", services=[{"route": "31", "operator": "Old", "days": "Sat", "journeysPerWeek": 99}],
                    run="2026-12-01_0610")
            self.s1(root, "Ramsey", services=[{"route": "32", "operator": "New", "days": "Sat", "journeysPerWeek": 99}])
            self.assertEqual([b["route"] for b in tile_record.buses_of(root, "Ramsey")], ["32"])
            self.assertIsNone(tile_record.buses_of(root, "Nowhere"))
            self.s1(root, "Emptyton", services=[])
            self.assertIsNone(tile_record.buses_of(root, "Emptyton"))

    def test_pack_carries_the_buses_unless_the_map_drew_and_was_not_held(self):
        with tempfile.TemporaryDirectory() as d:
            root, kinds = os.path.join(d, "build"), {"Redton": "RED", "Endham": "census", "Tsixby": "T6", "Drewly": "S5",
                                                     "Heldby": "S5"}
            write(os.path.join(root, "outcomes.json"), {t: {"kind": k, "sheets": {}} for t, k in kinds.items()})
            write(os.path.join(root, "gate.json"), {t: {"decision": "hold" if t == "Heldby" else "none", "why": "x"}
                                                    for t in kinds})
            write(os.path.join(root, "runs.json"), {"_run": {"feedVersion": "f1", "engineCommit": "e" * 40}})
            write(os.path.join(root, "logs", "Endham.log"), LOST_LOG)
            for t in kinds:
                self.s1(root, t)
                write(os.path.join(root, "Areas", t, "S1-services", "2026-12-15_0610", "destinations.json"),
                      {"where": {}, "spokes": [{"routes": ["102"], "places": ["Slough"]}]})
            sel = os.path.join(d, "select.json")
            write(sel, {"_select": {"today": "2026-12-16", "feedVersion": "f1"},
                        **{t: {"fingerprint": "f", "changeComing": None, "routes": [], "reasons": ["force"],
                               "centre": [51.6, -0.6]} for t in kinds}})
            a = SimpleNamespace(select=sel, root=root, tile="tile-01", out=os.path.join(d, "out"),
                                sheets=os.path.join(d, "sheets"))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tile_record.cmd_pack(a), 0)
            with open(os.path.join(d, "out", "record.json"), encoding="utf-8") as fh:
                rec = json.load(fh)
        self.assertEqual({t: [b["route"] for b in rec[t].get("buses") or []] for t in kinds},
                         {"Redton": ["102", "BS1"], "Endham": ["102", "631", "7", "BS1"], "Tsixby": ["102", "BS1"],
                          "Drewly": [], "Heldby": ["102", "BS1"]})
        self.assertEqual({t for t in kinds if rec[t].get("busPlaces")}, {"Redton", "Endham", "Tsixby", "Heldby"})



# A drawn town's census, as services_census.py prints it at engine 1.2.12: two routes left off and named,
# one of them run by an operator whose name holds a bracket, each printed twice as the draft does.
ENDING_LOG = """services census: 6 route(s) call within 1.0 km of 51.6,-0.6; 4 live and listed, 0 left off by a person, 2 ending and left off, 0 not live, 0 LOST
  ENDING 614 (Al's Coaches): ends 20261218, not drawn; 3 trips here, the busiest route has 80
  ENDING Jo (Coaches (Bucks) Ltd): ends 20261231, not drawn; 1 trips here, the busiest route has 80
"""
ENDING_LOG += ENDING_LOG


class EndingOf(unittest.TestCase):
    def test_each_ending_route_once_with_its_operator_and_last_date(self):
        self.assertEqual(tile_record.ending_of(ENDING_LOG),
                         [{"route": "614", "operators": "Al's Coaches", "ends": "2026-12-18"},
                          {"route": "Jo", "operators": "Coaches (Bucks) Ltd", "ends": "2026-12-31"}])

    def test_a_lost_route_is_not_ending_and_no_line_is_none(self):
        self.assertIsNone(tile_record.ending_of(LOST_LOG))
        self.assertIsNone(tile_record.ending_of(""))

    def test_pack_carries_ending_soon_only_for_a_town_that_drew(self):
        with tempfile.TemporaryDirectory() as d:
            root, kinds = os.path.join(d, "build"), {"Drewly": "S5", "Redton": "RED"}
            write(os.path.join(root, "outcomes.json"), {t: {"kind": k, "sheets": {}} for t, k in kinds.items()})
            write(os.path.join(root, "gate.json"), {t: {"decision": "none", "why": "x"} for t in kinds})
            write(os.path.join(root, "runs.json"), {"_run": {"feedVersion": "f1", "engineCommit": "e" * 40}})
            for t in kinds:
                write(os.path.join(root, "logs", t + ".log"), ENDING_LOG)
            sel = os.path.join(d, "select.json")
            write(sel, {"_select": {"today": "2026-12-16", "feedVersion": "f1"},
                        **{t: {"fingerprint": "f", "changeComing": None, "routes": [], "reasons": ["force"],
                               "centre": [51.6, -0.6]} for t in kinds}})
            a = SimpleNamespace(select=sel, root=root, tile="tile-01", out=os.path.join(d, "out"),
                                sheets=os.path.join(d, "sheets"))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tile_record.cmd_pack(a), 0)
            with open(os.path.join(d, "out", "record.json"), encoding="utf-8") as fh:
                rec = json.load(fh)
        self.assertEqual([e["route"] for e in rec["Drewly"]["endingSoon"]], ["614", "Jo"])
        self.assertIsNone(rec["Redton"]["endingSoon"])

if __name__ == "__main__":
    unittest.main()
