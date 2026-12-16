"""Every script in pipeline/, site/ and towns/ finds its own neighbours when run as `python -I`.

build.yml runs each script as `python -I <script>`, and -I leaves the script's own folder off
sys.path, so a bare `import near_copies` in publish.py raised ModuleNotFoundError in the first
scheduled run to reach the publish job (run 48908598142, 12 December 2026), although every unit
test passed: the tests put pipeline/ on sys.path themselves and never ran a script as the workflow
does. This test does: it runs each script with --help in a fresh `python -I` process and fails if
the script cannot import a module that is one of the repository's own files. A missing third-party
package (PIL, fontTools, osmium), which the test job does not install, is not this test's business.

Run from the repository root, as CI does (there are no placeholders):
python -I -m unittest discover -s tests -p test_isolated_imports.py -v
"""
import glob
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS = ("pipeline", "site", "towns")
MISSING = re.compile(r"ModuleNotFoundError: No module named '([A-Za-z0-9_]+)")


def own_modules():
    names = set()
    for folder in FOLDERS:
        for p in glob.glob(os.path.join(ROOT, folder, "*.py")):
            names.add(os.path.splitext(os.path.basename(p))[0])
    return names


class IsolatedImports(unittest.TestCase):
    def test_every_script_finds_its_neighbours_under_dash_I(self):
        own = own_modules()
        scripts = sorted(p for f in FOLDERS for p in glob.glob(os.path.join(ROOT, f, "*.py")))
        self.assertTrue(scripts, "no scripts found under pipeline/, site/ or towns/")
        for script in scripts:
            rel = os.path.relpath(script, ROOT)
            with self.subTest(script=rel):
                r = subprocess.run([sys.executable, "-I", script, "--help"], cwd=ROOT,
                                   capture_output=True, text=True, timeout=60)
                m = MISSING.search(r.stderr)
                if m and m.group(1) in own:
                    self.fail(f"{rel} cannot import its neighbour {m.group(1)!r} under python -I: "
                              "put its own folder on sys.path before the import, as print_sheets.py does")


if __name__ == "__main__":
    unittest.main()
