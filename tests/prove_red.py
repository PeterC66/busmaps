"""prove_red.py -- break the code under test one way at a time, in a scratch copy, and require the
named test to FAIL on its assertion; first, a control run of the whole suite on the unbroken copy
must pass. A test never seen red proves nothing (README.md, "Tests").

The tests for the site readiness fixes (busmaps 1c7e7e6) were also run against 10913c8, the commit
before them, and failed there; this script covers the tests whose code that commit did not change.
A break whose text no longer matches the code is reported, never skipped: update it with the code.

Run from any folder; there are no placeholders:

    python -I tests/prove_red.py

Exit 0 every break went red and the control passed, 1 otherwise.
"""
import os, shutil, subprocess, sys, tempfile
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(tempfile.mkdtemp(prefix="busmaps-prove-red-"), "copy")
BREAKS = [
  ("site/build_site.py", "import argparse", "import argparse", "CONTROL"),
  ("site/build_site.py", 'return host == "github.io" or host.endswith(".github.io")', 'return True',
   "test_build_site.BuildSite.test_busmaps_uk_only_404_is_noindex"),
  ("site/build_site.py", 'body = f"""<h1>About these maps</h1>', 'body = f"""<h1>About these maps</h1><!-- {dt.datetime.now().isoformat()} -->',
   "test_build_site.BuildSite.test_second_build_gives_identical_bytes"),
  ("site/build_site.py", "write(out, refused_page(t, auth, a.repo))", "pass",
   "test_build_site.BuildSite.test_builds_exit_zero_with_every_town_page"),
  ("pipeline/fingerprint.py", 'why.append("new")', "pass",
   "test_fingerprint.Fingerprint.test_first_run_builds_every_town"),
  ("pipeline/fingerprint.py", 'if prev.get("fingerprint") != now:', "if True:",
   "test_fingerprint.Fingerprint.test_unchanged_town_is_skipped"),
  ("pipeline/fingerprint.py", 'why.append("services")', "pass",
   "test_fingerprint.Fingerprint.test_changed_town_is_rebuilt_and_its_neighbour_is_not"),
  ("pipeline/fingerprint.py", 'if prev.get("builtEngine") != a.engine:', "if False:",
   "test_fingerprint.Fingerprint.test_new_engine_rebuilds_every_town"),
  ("pipeline/publish.py", '        if g["decision"] == "publish":\n            st["published"]', '        if False:\n            st["published"]',
   "test_publish.Publish.test_publish_moves_the_outcome_and_the_dated_line"),
  ("pipeline/publish.py", 'if g["decision"] != "hold":\n', "if True:\n",
   "test_publish.Publish.test_hold_keeps_the_published_sheets_and_opens_an_issue"),
  ("pipeline/publish.py", 'st.pop("published", None)', "pass",
   "test_publish.Publish.test_none_takes_the_sheets_down"),
  ("pipeline/publish.py", "and name not in uploaded):", "and False):",
   "test_publish.Publish.test_publish_not_uploaded_is_not_live"),
]
bad = 0
for f, old, new, test in BREAKS:
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    for d in ("site", "pipeline", "tests"):
        shutil.copytree(os.path.join(SRC, d), os.path.join(WORK, d), ignore=shutil.ignore_patterns("__pycache__"))
    p = os.path.join(WORK, f)
    text = open(p, encoding="utf-8").read()
    n = text.count(old)
    if n != 1:
        print(f"BREAK NOT APPLIED ({n} matches): {f}: {old!r}"); bad += 1; continue
    open(p, "w", encoding="utf-8", newline="\n").write(text.replace(old, new))
    r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", *([] if test == "CONTROL" else ["-k", test.split(".")[-1]])], cwd=WORK,
                       capture_output=True, text=True)
    if test == "CONTROL":
        ok = r.returncode == 0 and "Ran 20 tests" in r.stderr
        print(("CONTROL GREEN (good)" if ok else "CONTROL NOT GREEN (bad)") + " " + r.stderr.strip().splitlines()[-1]); bad += 0 if ok else 1; continue
    ran = "Ran 1 test" in r.stderr
    verdict = "RED (good)" if r.returncode and ran and "FAILED (failures=1)" in r.stderr else "NOT A CLEAN RED (bad)"
    bad += 0 if verdict.startswith("RED") else 1
    last = [l for l in r.stderr.splitlines() if l.startswith(("AssertionError", "FAILED", "OK"))]
    print(f"{verdict:18} {test.split('.')[-1]}  <- {f}: {old.strip()[:50]!r}  | {last[0][:110] if last else ''}")
shutil.rmtree(os.path.dirname(WORK), ignore_errors=True)
print("all breaks went red" if not bad else f"{bad} PROBLEMS")
sys.exit(1 if bad else 0)
