"""pipeline/print_sheets.py, the last gate before a sheet is published, with Chrome and poppler faked
(codebase review of 22 December 2026, BM-01, BM-05 and BM-06): a good pair passes, each fault the
check exists for holds the town, one sheet's timeout holds one town, and a crash never looks like a
hold. The pictures are real, so the pixel comparison is Pillow's own; nothing here needs Chrome,
poppler or a network. tests/prove_red.py breaks each check and requires its test to fail.
"""
import contextlib
import io
import json
import os
import re
import site
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    import PIL  # noqa: F401
except ModuleNotFoundError:     # `python -I` hides the user's own packages, where a laptop may keep Pillow
    sys.path.append(site.getusersitepackages())
from PIL import Image, ImageDraw  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import print_sheets  # noqa: E402

SIZE = (1754, 1240)            # A4 at 150 dpi, what pdftoppm draws
GOOD_FONTS = ("name                 type         encoding  emb sub uni object ID\n"
              "-------------------- ------------ --------- --- --- --- ---------\n"
              "AAAAAA+Arial-BoldMT  CID TrueType Identity-H yes yes yes 5 0\n")


def sheet(blot=None, shade=255):
    im = Image.new("L", SIZE, shade)
    d = ImageDraw.Draw(im)
    d.line((100, 200, 1600, 900), fill=60, width=12)
    if blot:
        d.rectangle(blot, fill=0)
    return im


class FakeTools:
    """print_sheets.run(): Chrome and the four poppler programs, each answering for a good sheet
    unless told otherwise. `only` limits the fault to PDFs whose path holds those words."""

    def __init__(self, only="", **fault):
        self.only, self.fault = only, fault

    def __call__(self, cmd, **kw):
        tool = os.path.basename(cmd[0])
        done = lambda out="", code=0: subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")  # noqa: E731
        pdf = next((c.split("=", 1)[1] for c in cmd if c.startswith("--print-to-pdf=")),
                   next((c for c in cmd if c.endswith(".pdf")), ""))
        f = self.fault if self.only in pdf.replace(os.sep, "/") else {}
        if tool == "chrome":
            if "--version" in cmd:
                return done("Chrome 0 (fake)\n")
            if f.get("timeout"):
                with open(pdf, "wb") as fh:
                    fh.write(b"%PDF-half")          # what a Chrome stopped part way can leave
                raise subprocess.TimeoutExpired(cmd, kw["timeout"])
            if f.get("crash"):
                raise OSError("a fault nobody foresaw")
            if not f.get("nothing"):
                with open(pdf, "wb") as fh:
                    fh.write(b"%PDF-fake")
            return done()
        if tool == "pdfinfo":
            return done(f.get("info", "Title:  A sheet\nPages:  1\nPage size:  841.89 x 595.28 pts (A4)\n"))
        if tool == "pdffonts":
            return done(f.get("fonts", GOOD_FONTS))
        if tool == "pdftotext":
            return done(f.get("text", "Buses within Alpha – 1\n\f"), f.get("textExit", 0))
        if tool == "pdftoppm":
            if not f.get("undrawable"):
                f.get("image", sheet()).save(cmd[-1] + ".png")
            return done()
        raise AssertionError(f"unexpected program {cmd}")


class PrintGate(unittest.TestCase):
    TOWNS = ("Alpha", "Beta")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        for town in self.TOWNS:
            s4 = os.path.join(self.root, "Areas", town, "S4-generate", "2026-12-23_0700")
            latest = os.path.join(self.root, "Areas", town, "_latest")
            os.makedirs(s4)
            os.makedirs(latest)
            for side in print_sheets.SIDES:
                with open(os.path.join(s4, side + ".svg"), "w", encoding="utf-8") as fh:
                    fh.write('<svg xmlns="http://www.w3.org/2000/svg"></svg>')
                sheet().save(os.path.join(latest, side + ".jpg"), quality=95)
        self.gate = os.path.join(self.root, "gate.json")
        self.before = {n: {"decision": "publish", "why": "redrawn"} for n in self.TOWNS}
        with open(self.gate, "w", encoding="utf-8") as fh:
            json.dump(self.before, fh)

    def tearDown(self):
        self.tmp.cleanup()

    def run_print(self, tools, which=lambda t: t):
        self.err = io.StringIO()
        with mock.patch.object(print_sheets, "run", tools), mock.patch.object(print_sheets.shutil, "which", which), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.err):
            return print_sheets.main(["--root", self.root, "--chrome", "chrome"])

    def read_gate(self):
        with open(self.gate, encoding="utf-8") as fh:
            return json.load(fh)

    def assert_beta_held(self, reason, **fault):
        """A fault in Beta's outside sheet alone holds Beta, for that reason, and nothing else."""
        code = self.run_print(FakeTools(only="Beta/external", **fault))
        gate = self.read_gate()
        self.assertEqual(gate["Beta"]["decision"], "hold", "the faulty sheet passed")
        self.assertEqual(len(gate["Beta"]["pdfFaults"]), 1, gate["Beta"]["pdfFaults"])
        self.assertRegex(gate["Beta"]["pdfFaults"][0], reason)
        self.assertEqual(gate["Alpha"], self.before["Alpha"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "print", "Beta")), "a held town could be packed")
        self.assertTrue(os.path.exists(os.path.join(self.root, "print", "Alpha", "internal.pdf")))
        self.assertEqual(code, 10)

    def test_a_good_pair_passes_with_every_file_to_publish(self):
        self.assertEqual(self.run_print(FakeTools()), 0)
        self.assertEqual(self.read_gate(), self.before)
        for town in self.TOWNS:
            self.assertEqual(sorted(os.listdir(os.path.join(self.root, "print", town))),
                             ["external-1200.jpg", "external.jpg", "external.pdf",
                              "internal-1200.jpg", "internal.jpg", "internal.pdf"])

    def test_a_second_page_is_held(self):
        self.assert_beta_held("not one A4 landscape page", info="Pages: 2\nPage size: 841.89 x 595.28 pts\n")

    def test_a_page_of_another_size_is_held(self):
        self.assert_beta_held("not one A4 landscape page", info="Pages: 1\nPage size: 595.28 x 841.89 pts\n")

    def test_another_typeface_is_held(self):
        self.assert_beta_held("fonts other than Arial", fonts=GOOD_FONTS.replace("Arial-BoldMT", "TimesNewRoma"))

    def test_a_font_left_out_of_the_file_is_held(self):
        self.assert_beta_held("fonts other than Arial", fonts=GOOD_FONTS.replace("yes yes yes", "no  yes yes"))

    def test_a_sheet_with_no_fonts_is_held(self):
        self.assert_beta_held("no font embedded", fonts="")

    def test_garbled_text_is_held(self):
        self.assert_beta_held("garbled text", text="Waterlooville â€“ Portsmouth")

    def test_a_sheet_with_no_text_is_held(self):
        """pdftotext ends each page with a form feed, so a page with no words is not quite empty."""
        self.assert_beta_held("no text", text="\n\f")

    def test_a_failed_text_reading_is_held(self):
        self.assert_beta_held("no text", text="Buses within", textExit=1)

    def test_a_sheet_that_cannot_be_drawn_back_is_held(self):
        self.assert_beta_held("could not draw", undrawable=True)

    def test_a_sheet_a_shade_off_all_over_is_held(self):
        self.assert_beta_held("differs from the build's JPG", image=sheet(shade=235))   # under the 1 cm limit

    def test_a_small_part_drawn_wrong_is_held(self):
        self.assert_beta_held("differs from the build's JPG", image=sheet(blot=(590, 1003, 648, 1061)))   # mean under 6

    def test_one_sheet_that_times_out_holds_its_town_only(self):
        self.assert_beta_held("Chrome printed nothing", timeout=True)

    def test_chrome_printing_nothing_at_all_is_a_broken_step(self):
        for fault in ("nothing", "timeout"):
            self.assertEqual(self.run_print(FakeTools(**{fault: True})), 3, fault)
            self.assertEqual(self.read_gate(), self.before, fault)

    def test_a_missing_tool_is_a_broken_step(self):
        self.assertEqual(self.run_print(FakeTools(), which=lambda t: None if t == "pdftotext" else t), 3)
        self.assertIn("missing pdftotext", self.err.getvalue())

    def test_the_workflow_takes_a_hold_and_nothing_else_for_a_hold(self):
        """Python exits 1 for any uncaught exception, so a hold must not be 1, and the workflow must
        stop on 1. The step's own last line is what decides, so that line is read here."""
        self.assertRaises(OSError, self.run_print, FakeTools(only="Beta/external", crash=True))
        with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
            text = fh.read()
        step = text[text.index("- name: Print the sheets to PDF"):text.index("- name: The tile's record")]
        accepted = re.findall(r'"\$rc" (\S+ \d+)', step)
        self.assertEqual(accepted, ["-eq 0", "-eq 10"])
        self.assertIn('|| exit "$rc"', step)


if __name__ == "__main__":
    unittest.main()
