"""pipeline/faults.py: which towns have no map, and why (Peter, 13 December 2026).

Run from the repository root, as CI does (there are no placeholders):
python -I -m unittest discover -s tests -p test_faults.py -v
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import faults  # noqa: E402

TOWNS = {
    "Drew": {"kind": "S5", "decision": "publish", "checkedAt": "2026-12-13"},
    "Held": {"kind": "S5", "decision": "hold", "checkedAt": "2026-12-13"},
    "Crowded": {"kind": "RED", "decision": "none", "checkedAt": "2026-12-13"},
    "Ending": {"kind": "census", "decision": "none", "checkedAt": "2026-12-13",
               "datedEnd": ["631 (Carousel Buses) ends 20261218"]},
    "Pulled": {"kind": "S5", "decision": "publish", "checkedAt": "2026-12-13"},
}
SUPPRESSED = {"_about": "x", "Pulled": {"why": "a reported mistake", "since": "2026-12-10"}}


class Faults(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "fingerprints.json"), "w", encoding="utf-8") as fh:
            json.dump({"_about": "x", "towns": TOWNS}, fh)
        with open(os.path.join(self.dir, "suppressed.json"), "w", encoding="utf-8") as fh:
            json.dump(SUPPRESSED, fh)

    def run_json(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = faults.main(["--state", self.dir, "--json", *args])
        return code, {r["town"]: r["fault"] for r in json.loads(buf.getvalue())}

    def test_lists_every_fault_and_not_the_towns_that_drew(self):
        code, got = self.run_json()
        self.assertEqual(code, 0)
        self.assertEqual(got, {"Held": "held", "Crowded": "RED", "Ending": "census", "Pulled": "withdrawn"})

    def test_a_withdrawn_town_is_withdrawn_whatever_its_build_did(self):
        self.assertEqual(self.run_json("--kind", "withdrawn")[1], {"Pulled": "withdrawn"})

    def test_kind_filter_ignores_case_and_all_adds_the_towns_that_drew(self):
        self.assertEqual(self.run_json("--kind", "red")[1], {"Crowded": "RED"})
        self.assertEqual(self.run_json("--all")[1]["Drew"], "drew")

    def test_text_names_the_dated_end_in_the_site_words(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            faults.main(["--state", self.dir])
        text = buf.getvalue()
        self.assertIn("4 of 5 towns have a fault.", text)
        self.assertIn("ending: 631 (Carousel Buses) ends 20261218", text)
        self.assertIn(faults.NOT_DRAWN["census"], text)

    def test_an_unknown_town_exits_2(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(faults.main(["--state", self.dir, "--town", "Nowhere"]), 2)


if __name__ == "__main__":
    unittest.main()
