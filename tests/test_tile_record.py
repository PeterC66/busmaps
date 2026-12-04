"""pipeline/tile_record.py: landmarks_licensed() and the published copy of landmarks.json that
`pack` writes with it (site readiness review L-01, busmaps 1c7e7e6). landmarks.json is
OpenStreetMap data, so it carries the ODbL and its attribution, never the site's CC BY.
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


if __name__ == "__main__":
    unittest.main()
