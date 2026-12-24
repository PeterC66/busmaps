"""The operator's guards from the site readiness review of 4 December 2026 (buses-data
`Development Docs/site-readiness-review_2026-12-04.md`; the design is buses-data
`Development Docs/site-readiness-operator-fixes_2026-12-04.md`):

  E-01  the upload runs in parallel, keeps its own deadline and writes its record town by town;
        publish.py reads a deferred town as not live but not red, and a partial record as red
  O-01  a held town is released only by a releaser, with a linked reason, in scope; the release
        reaches its own tile's gate and is recorded
  O-03  the feed check stops a large fall, and a mass hold opens one issue, not one a town
  O-04  record_failure.py leaves a commit when the publish job did not, and nothing when it did
  O-05  a suppressed town is not rebuilt, uploaded or shown, its objects are withdrawn, and a lift
        rebuilds it; the workflow carries the pause, the site-only dispatch and the record job

Standard library only, no network, no `gh`, no AWS: the AWS CLI is replaced by a fake in-process.
"""
import contextlib
import csv
import io
import itertools
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "site"))
import build_site  # noqa: E402
import feed_check  # noqa: E402
import feed_endings  # noqa: E402
import plan_run  # noqa: E402
import publish  # noqa: E402
import record_failure  # noqa: E402
import release_args  # noqa: E402
import upload_sheets  # noqa: E402
import test_fingerprint as tf  # noqa: E402
import test_publish as tp  # noqa: E402

ENGINE_FIX = os.path.join(ROOT, "tests", "fixtures", "site", "engine")
RUN = "https://example.invalid/run/1"


def quiet(fn, *a, **k):
    env = {x: v for x, v in os.environ.items() if x not in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT")}
    with mock.patch.dict(os.environ, env, clear=True), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **k)


def write(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def read(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------- publish.py (E-01, O-01, O-03, O-05)

class OperatorPublish(unittest.TestCase):
    """publish.py on test_publish.py's three towns: Pubton publishes, Holdby is held, Noneham is none."""
    setUp, tearDown = tp.Publish.setUp, tp.Publish.tearDown
    write, read, run_publish = staticmethod(tp.Publish.write), tp.Publish.read, tp.Publish.run_publish

    def actions(self):
        return read(os.path.join(self.tmp.name, "actions.json"))

    def uploaded(self, doc):
        p = os.path.join(self.tmp.name, "uploaded.json")
        write(p, doc)
        return p

    def test_deferred_town_is_not_live_and_not_red(self):
        up = self.uploaded({"_upload": {"status": "done", "deferred": ["Pubton"], "failed": {}}})
        self.assertEqual(self.run_publish("--uploaded", up), 0)
        self.assertEqual(self.read("published-outcomes.json")["Pubton"], self.old_outcomes["Pubton"])
        self.assertEqual(self.read("fingerprints.json")["towns"]["Pubton"]["fingerprint"], "old")
        self.assertEqual(self.read("last-run.json")["gate"].get("deferred"), 1)

    def test_partial_upload_is_red_and_keeps_what_went_up(self):
        up = self.uploaded({"_upload": {"status": "partial", "deferred": [], "failed": {}},
                            "Pubton": {"slug": "pubton", "files": {"internal.pdf": 9}}})
        self.assertEqual(self.run_publish("--uploaded", up), 1)
        self.assertEqual(self.read("published-outcomes.json")["Pubton"], {"kind": "S5", "sheets": {"internal.svg": "x-S5"}})

    def test_the_uploaded_version_is_kept_with_the_sheets_it_names(self):
        up = self.uploaded({"_upload": {"status": "done", "deferred": [], "failed": {}},
                            "Pubton": {"slug": "pubton", "files": {"internal.pdf": 9}, "version": "0123456789ab"}})
        self.assertEqual(self.run_publish("--uploaded", up), 0)
        towns = self.read("fingerprints.json")["towns"]
        self.assertEqual(towns["Pubton"]["published"].get("version"), "0123456789ab")
        self.assertNotIn("version", towns["Holdby"]["published"])      # held: its old sheets are still up

    def test_released_town_is_recorded_and_its_held_issue_closed(self):
        recs = read(os.path.join(self.records, "record-tile-01", "record.json"))
        why = "the 4 was withdrawn on 30 November, https://example.invalid/notice"
        recs["Holdby"]["gate"] = {"decision": "publish", "why": "lost more than half its routes", "released": why}
        write(os.path.join(self.records, "record-tile-01", "record.json"), recs)
        write(self.held, [{"number": 7, "title": "Rebuild held: Holdby - lost more than half its routes"}])
        self.assertEqual(self.run_publish(), 0)
        st = self.read("fingerprints.json")["towns"]["Holdby"]
        self.assertIn("released", st)
        self.assertEqual(st["released"], {"on": tp.TODAY, "why": why, "run": "https://example.invalid/run/1"})
        self.assertEqual(self.read("last-run.json")["released"], {"Holdby": why})
        closes = [a for a in self.actions() if a["do"] == "close" and a["number"] == 7]
        self.assertEqual(len(closes), 1)
        self.assertIn("Released by a person", closes[0]["body"])
        self.assertIn(why, closes[0]["body"])

    def test_mass_hold_opens_one_issue_and_is_red(self):
        recs = read(os.path.join(self.records, "record-tile-01", "record.json"))
        for i in range(11):
            recs[f"Held{i:02}"] = tp.record("hold", "S5", "lost more than half its routes")
        write(os.path.join(self.records, "record-tile-01", "record.json"), recs)
        self.assertEqual(self.run_publish(), 1)
        opens = [a for a in self.actions() if a["do"] == "open"]
        self.assertEqual(len(opens), 1)
        self.assertTrue(opens[0]["title"].startswith("Mass hold: 12 towns held on "), opens[0]["title"])
        self.assertIn("- Holdby:", opens[0]["body"])
        self.assertTrue(self.read("last-run.json")["massHold"])
        # each town is still held exactly as before
        self.assertEqual(self.read("published-outcomes.json")["Holdby"], self.old_outcomes["Holdby"])

    def test_ten_holds_still_get_an_issue_each(self):
        recs = read(os.path.join(self.records, "record-tile-01", "record.json"))
        for i in range(9):
            recs[f"Held{i:02}"] = tp.record("hold", "S5", "lost more than half its routes")
        write(os.path.join(self.records, "record-tile-01", "record.json"), recs)
        self.assertEqual(self.run_publish(), 0)
        self.assertEqual(len([a for a in self.actions() if a["do"] == "open"]), 10)

    def test_suppressed_town_loses_its_sheets(self):
        write(os.path.join(self.state, "suppressed.json"), {"Pubton": {"why": "wrong terminus", "since": tp.TODAY}})
        self.assertEqual(self.run_publish(), 0)
        st = self.read("fingerprints.json")["towns"]["Pubton"]
        self.assertNotIn("Pubton", self.read("published-outcomes.json"))
        self.assertNotIn("published", st)
        self.assertEqual(st["suppressed"]["why"], "wrong terminus")
        self.assertEqual(st["fingerprint"], "old")      # its record was not folded

    def test_lifted_town_drops_its_mark_once_rebuilt(self):
        fps = self.read("fingerprints.json")
        fps["towns"]["Pubton"]["suppressed"] = {"why": "wrong terminus", "since": "2026-12-01"}
        write(os.path.join(self.state, "fingerprints.json"), fps)
        self.assertEqual(self.run_publish(), 0)
        st = self.read("fingerprints.json")["towns"]["Pubton"]
        self.assertNotIn("suppressed", st)
        self.assertEqual(st["published"]["drawnOn"], tp.TODAY)

    def test_feed_counts_become_the_baseline_or_are_kept(self):
        write(os.path.join(self.state, "last-run.json"), {"feedCounts": {"operators": 1, "routes": 2, "trips": 3}})
        self.assertEqual(self.run_publish(), 0)
        self.assertEqual(self.read("last-run.json")["feedCounts"], {"operators": 1, "routes": 2, "trips": 3})
        plan = read(self.plan)
        plan["feedCounts"] = {"operators": 5, "routes": 6, "trips": 7}
        plan["feedEndings"] = {"asOf": "2026-12-01", "share": 0.02}
        write(self.plan, plan)
        self.assertEqual(self.run_publish(), 0)
        self.assertEqual(self.read("last-run.json")["feedEndings"], {"asOf": "2026-12-01", "share": 0.02})
        self.assertEqual(self.read("last-run.json")["feedCounts"], {"operators": 5, "routes": 6, "trips": 7})


# ---------------------------------------------------------------- upload_sheets.py (E-01, O-05)

class FakeAws:
    """The AWS CLI as upload_sheets.aws() calls it, against a dict for a bucket."""

    def __init__(self, fail_key=None):
        self.bucket, self.fail_key = {}, fail_key
        self.dispositions = {}

    def __call__(self, cmd, endpoint):
        ok = lambda out="": mock.Mock(returncode=0, stdout=out, stderr="")  # noqa: E731
        if cmd[1:3] == ["s3", "cp"]:
            key = cmd[4].split("/", 3)[3]
            if key == self.fail_key:
                return mock.Mock(returncode=1, stdout="", stderr="refused")
            self.bucket[key] = (os.path.getsize(cmd[3]), cmd[cmd.index("--content-type") + 1])
            if "--content-disposition" in cmd:
                self.dispositions[key] = cmd[cmd.index("--content-disposition") + 1]
            return ok()
        if cmd[1:3] == ["s3api", "head-object"]:
            key = cmd[cmd.index("--key") + 1]
            size, ctype = self.bucket[key]
            head = {"ContentLength": size, "ContentType": ctype}
            if key in self.dispositions:
                head["ContentDisposition"] = self.dispositions[key]
            return ok(json.dumps(head))
        if cmd[1:3] == ["s3", "mv"]:
            src = cmd[3].split("/", 3)[3]
            dst = cmd[4].split("/", 3)[3]
            for k in [k for k in self.bucket if k.startswith(src)]:
                self.bucket[dst + k[len(src):]] = self.bucket.pop(k)
            return ok()
        if cmd[1:3] == ["s3api", "list-objects-v2"]:
            pre = cmd[cmd.index("--prefix") + 1]
            return ok(json.dumps({"Contents": [{"Key": k} for k in self.bucket if k.startswith(pre)]}))
        raise AssertionError(f"unexpected aws call {cmd}")


class Upload(unittest.TestCase):
    TOWNS = ("Alpha", "Beta", "Gamma")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sheets = os.path.join(self.tmp.name, "sheets")
        for t in self.TOWNS:
            d = os.path.join(self.sheets, "sheets-tile-01", t)
            os.makedirs(d)
            for f in ("internal.pdf", "external.pdf", "internal.jpg", "external.jpg"):
                with open(os.path.join(d, f), "wb") as fh:
                    fh.write(f"{t}/{f}".encode())
        self.out = os.path.join(self.tmp.name, "uploaded.json")
        self.env = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}

    def tearDown(self):
        self.tmp.cleanup()

    def run_upload(self, fake, *extra):
        argv = ["--sheets", self.sheets, "--engine", ENGINE_FIX, "--out", self.out, "--account", "acct",
                "--bucket", "b", "--aws", sys.executable, *extra]
        with mock.patch.object(upload_sheets, "aws", fake), mock.patch.dict(os.environ, self.env):
            return quiet(upload_sheets.main, argv)

    def test_every_town_goes_up_in_parallel_and_is_recorded(self):
        fake = FakeAws()
        self.assertEqual(self.run_upload(fake, "--workers", "3"), 0)
        doc = read(self.out)
        self.assertEqual(doc["_upload"]["status"], "done")
        self.assertEqual(sorted(k for k in doc if not k.startswith("_")), list(self.TOWNS))
        self.assertEqual(len(fake.bucket), 12)

    def test_the_version_follows_the_bytes_even_at_the_same_size(self):
        """What the pages put after ?v= (site/build_site.py sheet_version)."""
        def versions():
            self.assertEqual(self.run_upload(FakeAws()), 0)
            return {t: read(self.out)[t].get("version") for t in self.TOWNS}
        first = versions()
        self.assertRegex(first["Alpha"] or "", r"^[0-9a-f]{12}$")
        self.assertEqual(versions(), first)
        with open(os.path.join(self.sheets, "sheets-tile-01", "Alpha", "external.jpg"), "r+b") as fh:
            fh.write(b"X")                                             # one byte changed, the size kept
        second = versions()
        self.assertNotEqual(second["Alpha"], first["Alpha"])
        self.assertEqual(second["Beta"], first["Beta"])

    def test_a_pdf_downloads_under_its_own_name(self):
        fake = FakeAws()
        self.assertEqual(self.run_upload(fake), 0)
        self.assertEqual(len(fake.dispositions), 6)   # the PDFs only, not the pictures
        for key, disp in fake.dispositions.items():
            self.assertEqual(disp, f'attachment; filename="busmaps-{key.replace("/", "-")}"')

    def test_towns_go_up_side_by_side(self):
        import threading
        import time
        fake, lock, now, seen = FakeAws(), threading.Lock(), [0], [0]

        def slow(cmd, endpoint):
            if cmd[1:3] == ["s3", "cp"]:
                with lock:
                    now[0] += 1
                    seen[0] = max(seen[0], now[0])
                time.sleep(0.05)
                with lock:
                    now[0] -= 1
            return fake(cmd, endpoint)

        self.assertEqual(self.run_upload(slow, "--workers", "3"), 0)
        self.assertGreaterEqual(seen[0], 2, "no two towns were uploading at once")

    def test_the_deadline_defers_the_towns_not_started(self):
        clock = itertools.chain([0, 0], itertools.repeat(10_000))      # start, Alpha's check, then late
        with mock.patch.object(upload_sheets.time, "monotonic", side_effect=lambda: next(clock)):
            self.assertEqual(self.run_upload(FakeAws(), "--workers", "1", "--deadline-minutes", "1"), 0)
        doc = read(self.out)
        self.assertEqual(doc["_upload"]["status"], "done")
        self.assertIn("Alpha", doc)
        self.assertEqual(doc["_upload"]["deferred"], ["Beta", "Gamma"])

    def test_the_record_is_written_town_by_town(self):
        """Killed part way: what finished is on disk, marked partial."""
        real = upload_sheets.upload_town

        def dies_at_beta(awscli, endpoint, bucket, d, slug):
            if os.path.basename(d) == "Beta":
                raise KeyboardInterrupt("the step's timeout")
            return real(awscli, endpoint, bucket, d, slug)

        with mock.patch.object(upload_sheets, "upload_town", dies_at_beta), self.assertRaises(KeyboardInterrupt):
            self.run_upload(FakeAws(), "--workers", "1")
        doc = read(self.out)
        self.assertEqual(doc["_upload"]["status"], "partial")
        self.assertIn("Alpha", doc)
        self.assertNotIn("Beta", doc)

    def test_a_failed_object_is_red(self):
        self.assertEqual(self.run_upload(FakeAws(fail_key="beta/internal.pdf")), 1)
        doc = read(self.out)
        self.assertIn("Beta", doc["_upload"]["failed"])
        self.assertNotIn("Beta", doc)

    def test_a_suppressed_town_is_withdrawn_and_never_uploaded(self):
        fake = FakeAws()
        fake.bucket["beta/internal.pdf"] = (5, "application/pdf")
        sup = os.path.join(self.tmp.name, "suppressed.json")
        write(sup, {"Beta": {"why": "wrong terminus", "since": "2026-12-04"}})
        self.assertEqual(self.run_upload(fake, "--suppressed", sup), 0)
        doc = read(self.out)
        self.assertNotIn("Beta", doc)
        self.assertEqual(doc["_upload"]["withdrawn"], {"Beta": "_withdrawn/beta/"})
        self.assertIn("_withdrawn/beta/internal.pdf", fake.bucket)
        self.assertFalse([k for k in fake.bucket if k.startswith("beta/")])

    def test_paused_uploads_nothing_but_still_withdraws(self):
        fake = FakeAws()
        fake.bucket["beta/internal.pdf"] = (5, "application/pdf")
        sup = os.path.join(self.tmp.name, "suppressed.json")
        write(sup, {"Beta": {"why": "wrong terminus", "since": "2026-12-04"}})
        self.assertEqual(self.run_upload(fake, "--suppressed", sup, "--paused", "a bad engine pin"), 0)
        doc = read(self.out)
        self.assertEqual(doc["_upload"]["status"], "skipped")
        self.assertEqual(sorted(k for k in doc if not k.startswith("_")), [])
        self.assertEqual(list(fake.bucket), ["_withdrawn/beta/internal.pdf"])


# ---------------------------------------------------------------- plan_run.py and release_args.py (O-01)

class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.towns = os.path.join(d, "towns.csv")
        with open(self.towns, "w", encoding="utf-8", newline="") as fh:
            fh.write("name,district,routes_1.0km,built\nAlpha,X,3,1\nBeta,X,3,1\nGamma,X,3,\n")
        os.makedirs(os.path.join(d, "tiles"))
        with open(os.path.join(d, "tiles", "tile-01.csv"), "w", encoding="utf-8", newline="") as fh:
            fh.write("name\nAlpha\nBeta\nGamma\n")
        write(os.path.join(d, "issues.json"), [])
        write(os.path.join(d, "caches.json"), [])
        self.out = os.path.join(d, "plan.json")
        self.engine = os.path.join(d, "engine")
        self.engine_files()

    def engine_files(self, script="# the index builder\n", pin="osmium==4.3.2   # imported as: osmium"):
        os.makedirs(os.path.join(self.engine, "assets"), exist_ok=True)
        with open(os.path.join(self.engine, "assets", "osm_index.py"), "w", encoding="utf-8", newline="") as fh:
            fh.write(script)
        with open(os.path.join(self.engine, "requirements.txt"), "w", encoding="utf-8", newline="") as fh:
            fh.write("# osmium, for osm_index.py\npillow==12.2.0\n" + pin + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, release, actor="PeterC66", scope="built", suppressed=None):
        d = self.tmp.name
        sup = os.path.join(d, "suppressed.json")
        write(sup, suppressed or {})
        argv = ["--towns", self.towns, "--tiles", os.path.join(d, "tiles"), "--scope", scope,
                "--issues", os.path.join(d, "issues.json"), "--osm-caches", os.path.join(d, "caches.json"),
                "--engine", "e" * 40, "--engine-dir", self.engine, "--today", "2026-12-04", "--out", self.out, "--suppressed", sup,
                "--release", release, "--actor", actor, "--releasers", "PeterC66"]
        return quiet(plan_run.main, argv)

    GOOD = "Alpha=the 4 was withdrawn, https://example.invalid/notice"

    def test_a_linked_release_by_peter_goes_into_the_plan(self):
        self.assertEqual(self.plan(self.GOOD), 0)
        self.assertEqual(read(self.out)["releases"], {"Alpha": "the 4 was withdrawn, https://example.invalid/notice"})

    def test_only_a_releaser_may_release(self):
        self.assertEqual(self.plan(self.GOOD, actor="someone-else"), 2)

    def test_a_reason_without_a_link_is_refused(self):
        self.assertEqual(self.plan("Alpha=the 4 was withdrawn"), 2)

    def test_a_town_outside_the_scope_is_refused(self):
        self.assertEqual(self.plan("Gamma=gone, https://example.invalid/n"), 2)

    def test_a_suppressed_town_cannot_be_released(self):
        self.assertEqual(self.plan(self.GOOD, suppressed={"Alpha": {"why": "x", "since": "2026-12-01"}}), 2)

    def test_no_release_is_no_check(self):
        self.assertEqual(self.plan("", actor=""), 0)
        self.assertEqual(read(self.out)["releases"], {})

    def test_each_tile_gets_only_its_own_releases(self):
        plan = os.path.join(self.tmp.name, "p.json")
        write(plan, {"releases": {"Alpha": "why a https://x.invalid", "Gamma": "why g https://y.invalid"}})
        reb = os.path.join(self.tmp.name, "rebuild.csv")
        with open(reb, "w", encoding="utf-8", newline="") as fh:
            fh.write("name,lat,lon\nAlpha,52,0\nBeta,53,0\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(release_args.main(["--plan", plan, "--rebuild", reb]), 0)
        self.assertEqual(buf.getvalue().splitlines(), ["--release", "Alpha=why a https://x.invalid"])


class MapIndex(unittest.TestCase):
    """The OpenStreetMap index is cached by what builds it, not by the engine commit: an engine release
    that leaves osm_index.py alone reuses it (Peter, 16 December 2026; it cost an hour each time)."""
    setUp, tearDown, engine_files = Release.setUp, Release.tearDown, Release.engine_files
    MAIN = "refs/heads/main"

    def osm(self, key, engine="e" * 40, today="2026-12-16", env=None):
        d = self.tmp.name
        write(os.path.join(d, "caches.json"), [{"key": key, "createdAt": "2026-12-12T09:00:00Z", "ref": self.MAIN}])
        argv = ["--towns", self.towns, "--tiles", os.path.join(d, "tiles"), "--scope", "built",
                "--issues", os.path.join(d, "issues.json"), "--osm-caches", os.path.join(d, "caches.json"),
                "--engine", engine, "--engine-dir", self.engine, "--today", today, "--out", self.out,
                "--cache-refs", self.MAIN]
        with mock.patch.dict(os.environ, env or {"GITHUB_OUTPUT": ""}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(plan_run.main(argv), 0)
        return read(self.out)["osm"]

    def key(self):
        return "osm-index-england-261212-" + plan_run.osm_builder(self.engine)

    def test_a_new_engine_commit_reuses_the_index(self):
        key = self.key()
        for engine in ("e" * 40, "f" * 40):
            got = self.osm(key, engine)
            self.assertFalse(got["refresh"], got["why"])
            self.assertEqual((got["key"], got["extract"]), (key, "england-261212"))

    def test_a_changed_builder_or_library_rebuilds_it(self):
        key = self.key()
        self.engine_files(script="# the index builder, changed\n")
        self.assertTrue(self.osm(key)["refresh"])
        self.engine_files(pin="osmium==4.4.0")
        self.assertTrue(self.osm(key)["refresh"])
        self.engine_files(script="# the index builder\r\n")      # a Windows checkout of the same script
        self.assertFalse(self.osm(key)["refresh"])

    def test_an_old_index_and_one_keyed_by_engine_are_rebuilt(self):
        self.assertTrue(self.osm(self.key(), today="2027-01-09")["refresh"])      # 28 days
        self.assertTrue(self.osm("osm-index-england-261212-" + "e" * 40)["refresh"])

    def test_a_request_refreshes_the_streets_only_when_they_are_a_week_old(self):
        """S-11: anyone can ask for a rebuild, and each ask cost an hour's refresh of England's streets. A
        request that waits is deferred, not dropped, so it is not closed against streets older than it."""
        write(os.path.join(self.tmp.name, "issues.json"), [
            {"number": 7, "title": "Rebuild: Alpha", "body": "### Town\n\nAlpha\n", "createdAt": "2026-12-15T10:00:00Z",
             "labels": [{"name": "rebuild"}]}])
        if True:
            young = self.osm(self.key(), today="2026-12-16")
            asked = read(self.out)["requests"]
            self.assertFalse(young["refresh"], young["why"])
            self.assertIn("#7", young["why"])
            self.assertEqual([(r["number"], r["inScope"], r.get("deferred"), r.get("waitsForOsm")) for r in asked], [(7, False, True, True)])
            old = self.osm(self.key(), today="2026-12-19")
            self.assertTrue(old["refresh"])
            self.assertEqual([(r["number"], r["inScope"]) for r in read(self.out)["requests"]], [(7, True)])

    def test_an_engine_with_no_pinned_library_stops_the_run(self):
        self.engine_files(pin="")
        with self.assertRaises(ValueError):
            plan_run.osm_builder(self.engine)

    def test_the_workflow_saves_the_index_under_the_key_the_plan_looks_for(self):
        with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn('echo "key=osm-index-$EXTRACT-$BUILDER"', text)
        self.assertIn("BUILDER: ${{ steps.plan.outputs.osm_builder }}", text)
        out = os.path.join(self.tmp.name, "gh.txt")
        self.osm("none", env={"GITHUB_OUTPUT": out})
        with open(out, encoding="utf-8") as fh:
            self.assertIn("osm_builder=" + plan_run.osm_builder(self.engine), fh.read().splitlines())


class RequestCap(unittest.TestCase):
    """plan_run.py --max-requests: anyone can ask without a GitHub account (worker/), so a run
    rebuilds at most that many asked-for towns, oldest first, and leaves the rest open for the next."""
    setUp, tearDown, engine_files = Release.setUp, Release.tearDown, Release.engine_files

    def asked(self, issues, cap):
        write(os.path.join(self.tmp.name, "issues.json"), issues)
        d = self.tmp.name
        sup = os.path.join(d, "suppressed.json")
        write(sup, {})
        argv = ["--towns", self.towns, "--tiles", os.path.join(d, "tiles"), "--scope", "all",
                "--issues", os.path.join(d, "issues.json"), "--osm-caches", os.path.join(d, "caches.json"),
                "--engine", "e" * 40, "--engine-dir", self.engine, "--today", "2026-12-04", "--out", self.out, "--suppressed", sup,
                "--max-requests", str(cap)]
        self.assertEqual(quiet(plan_run.main, argv), 0)
        return {r["number"]: r for r in read(self.out)["requests"]}

    ISSUES = [{"number": 4, "title": "Rebuild: Gamma", "createdAt": "2026-12-03T10:00:00Z"},
              {"number": 1, "title": "Rebuild: Alpha", "createdAt": "2026-12-01T10:00:00Z"},
              {"number": 3, "title": "rebuild:alpha", "createdAt": "2026-12-02T12:00:00Z"},
              {"number": 2, "title": "Rebuild: Beta", "createdAt": "2026-12-02T10:00:00Z"}]

    def test_the_oldest_towns_are_taken_and_the_rest_deferred(self):
        got = self.asked(self.ISSUES, 2)
        self.assertEqual({n for n, r in got.items() if r["inScope"]}, {1, 2, 3})   # Alpha twice, then Beta
        self.assertEqual({n for n, r in got.items() if r.get("deferred")}, {4})
        self.assertFalse(got[4]["inScope"], "publish.py answers only requests in scope, so a deferred one stays open")

    def test_under_the_cap_nothing_is_deferred(self):
        got = self.asked(self.ISSUES, 25)
        self.assertTrue(all(r["inScope"] and not r.get("deferred") for r in got.values()))


class ReleaseFingerprint(unittest.TestCase):
    """fingerprint.py: `released` and `lifted` rebuild a town; a suppressed one is never rebuilt."""
    setUp, tearDown, run_fp, built_state = (tf.Fingerprint.setUp, tf.Fingerprint.tearDown, tf.Fingerprint.run_fp,
                                            tf.Fingerprint.built_state)

    def plan_with(self, **extra):
        plan = read(self.plan)
        plan.update(extra)
        write(self.plan, plan)

    def test_released_lifted_and_suppressed(self):
        db = tf.make_slice(os.path.join(self.dir, "slice"), tf.ROUTES)
        first, _ = self.run_fp(db, os.path.join(self.dir, "none.json"), os.path.join(self.dir, "o1"))
        state = self.built_state(first)
        fps = read(state)
        fps["towns"]["Beta"]["suppressed"] = {"why": "x", "since": "2026-12-01"}
        write(state, fps)
        self.plan_with(releases={"Alpha": "why https://x.invalid"}, suppressed=[])
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o2"))
        self.assertEqual(sel["Alpha"]["reasons"], ["released"])
        self.assertEqual(sel["Beta"]["reasons"], ["lifted"])
        self.plan_with(releases={}, suppressed=["Beta"], force=True)
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o3"))
        self.assertEqual(sel["Beta"]["reasons"], [])
        self.assertEqual(rebuild, ["Alpha"])


    def test_a_deferred_request_is_not_rebuilt(self):
        db = tf.make_slice(os.path.join(self.dir, "slice"), tf.ROUTES)
        first, _ = self.run_fp(db, os.path.join(self.dir, "none.json"), os.path.join(self.dir, "o1"))
        state = self.built_state(first)
        self.plan_with(requests=[{"number": 1, "town": "Alpha", "inScope": False, "deferred": True},
                                 {"number": 2, "town": "Beta", "inScope": True}])
        sel, rebuild = self.run_fp(db, state, os.path.join(self.dir, "o2"))
        self.assertNotIn("asked", sel["Alpha"]["reasons"])
        self.assertIn("asked", sel["Beta"]["reasons"])
        self.assertNotIn("Alpha", rebuild)

# ---------------------------------------------------------------- feed_check.py (O-03)

class FeedCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plan = os.path.join(self.tmp.name, "plan.json")
        write(self.plan, {"today": "2026-12-04"})
        self.last = os.path.join(self.tmp.name, "last-run.json")

    def tearDown(self):
        self.tmp.cleanup()

    def feed(self, operators, routes, trips):
        p = os.path.join(self.tmp.name, "all_gtfs.zip")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("agency.txt", "agency_id,agency_name\n" + "".join(f"A{i},Op {i}\n" for i in range(operators)))
            z.writestr("routes.txt", "route_id\n" + "".join(f"R{i}\n" for i in range(routes)))
            z.writestr("trips.txt", "trip_id\n" + "".join(f"T{i}\n" for i in range(trips)))
        return p

    def check(self, zipf, *extra):
        return quiet(feed_check.main, ["--zip", zipf, "--last", self.last, "--plan", self.plan, *extra])

    def test_no_baseline_passes_and_is_measured(self):
        self.assertEqual(self.check(self.feed(2, 10, 100)), 0)
        self.assertEqual(read(self.plan)["feedCounts"], {"operators": 2, "routes": 10, "trips": 100})

    def test_a_small_fall_passes(self):
        write(self.last, {"feedCounts": {"operators": 2, "routes": 10, "trips": 100}})
        self.assertEqual(self.check(self.feed(2, 9, 85)), 0)

    def test_a_large_fall_stops_the_run(self):
        write(self.last, {"feedCounts": {"operators": 2, "routes": 10, "trips": 100}})
        self.assertEqual(self.check(self.feed(2, 10, 70)), 1)

    def test_a_large_fall_accepted_by_a_person_passes(self):
        write(self.last, {"feedCounts": {"operators": 2, "routes": 10, "trips": 100}})
        self.assertEqual(self.check(self.feed(2, 10, 70), "--accept"), 0)
        self.assertTrue(read(self.plan)["feedCheck"]["accepted"])

    def test_not_a_zip_stops_the_run(self):
        p = os.path.join(self.tmp.name, "error.html")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("<html>503</html>")
        self.assertEqual(self.check(p), 1)


# ---------------------------------------------------------------- feed_endings.py (buses-data plan, item 7)

HORIZON_FIX = """
def horizon_of(ends, valid_to):
    near = sum(1 for e in ends if abs(int(e) - int(valid_to)) <= 14)
    return len(ends) >= 3 and near / len(ends) > 0.5, 0, len(ends)
"""


class FeedEndings(unittest.TestCase):
    """As of 1 December 2026. Big Co: 1 ends on the 20th and 2 to 4 run on. Horizon Co: all three end
    on the 20th. Gone Co's 9 ended in November. Big Co's 2 has a second route_id that ends sooner."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.plan, self.last = os.path.join(t, "plan.json"), os.path.join(t, "last-run.json")
        write(self.plan, {"today": "2026-12-01", "scope": "all"})
        os.makedirs(os.path.join(t, "engine", "assets"))
        with open(os.path.join(t, "engine", "assets", "publication_horizon.py"), "w", encoding="utf-8") as fh:
            fh.write(HORIZON_FIX)
        rows = [("b1", "B", "1", "dec"), ("b2", "B", "2x", "far"), ("b2b", "B", "2X", "dec"), ("b3", "B", "3", "far"),
                ("b4", "B", "4", "added"), ("h1", "H", "1", "dec"), ("h2", "H", "2", "dec"), ("h3", "H", "3", "dec"),
                ("g9", "G", "9", "nov")]
        self.zip = os.path.join(t, "all_gtfs.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("agency.txt", "agency_id,agency_name\nB,Big Co\nH,Horizon Co\nG,Gone Co\n")
            z.writestr("routes.txt", "route_id,agency_id,route_short_name\n" + "".join(f"{i},{o},{n}\n" for i, o, n, _ in rows))
            z.writestr("trips.txt", "route_id,service_id,trip_id\n" + "".join(f"{i},{s},t{i}\n" for i, _, _, s in rows))
            z.writestr("calendar.txt", "service_id,start_date,end_date\ndec,20260901,20261220\nfar,20260901,20270827\n"
                                       "added,20260901,20261210\nnov,20260901,20261115\n")
            z.writestr("calendar_dates.txt", "service_id,date,exception_type\nadded,20270301,1\ndec,20270401,2\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, zipf=None, *extra):
        return quiet(feed_endings.main, ["--zip", zipf or self.zip, "--engine-dir", os.path.join(self.tmp.name, "engine"),
                                         "--plan", self.plan, "--last", self.last, *extra])

    def test_only_an_ending_off_the_horizon_is_dropped(self):
        self.assertEqual(self.run_it(), 0)
        plan = read(self.plan)
        self.assertEqual(plan["feedEndings"], {"asOf": "2026-12-01", "days": 28, "routes": 7, "ending": 4,
                                               "dropped": 1, "share": 0.1429, "before": None})
        self.assertEqual(plan["scope"], "all")

    def test_an_end_beyond_28_days_is_not_ending(self):
        self.run_it(None, "--today", "2026-11-21")
        self.assertEqual(read(self.plan)["feedEndings"]["ending"], 0)

    def test_the_run_before_is_carried_for_the_trend(self):
        write(self.last, {"feedEndings": {"asOf": "2026-11-27", "share": 0.02, "routes": 9}})
        self.run_it()
        self.assertEqual(read(self.plan)["feedEndings"]["before"], {"asOf": "2026-11-27", "share": 0.02})

    def test_a_feed_it_cannot_read_never_stops_the_build(self):
        self.assertEqual(self.run_it(self.plan), 0)
        self.assertEqual(read(self.plan), {"today": "2026-12-01", "scope": "all"})


# ---------------------------------------------------------------- record_failure.py (O-04)

class RecordFailure(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state")
        self.msg = os.path.join(self.tmp.name, "commit-message.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def record(self):
        return quiet(record_failure.main, ["--state", self.state, "--run-url", RUN,
                                           "--jobs", "prepare=failure tile=skipped publish=skipped"])

    def test_a_failed_prepare_leaves_a_commit_and_keeps_the_baseline(self):
        write(os.path.join(self.state, "last-run.json"), {"run": "https://example.invalid/run/0",
                                                          "feedCounts": {"trips": 3}})
        self.assertEqual(self.record(), 0)
        last = read(os.path.join(self.state, "last-run.json"))
        self.assertIn("failed", last)
        self.assertEqual(last["failed"]["run"], RUN)
        self.assertEqual(last["failed"]["jobs"]["prepare"], "failure")
        self.assertEqual(last["feedCounts"], {"trips": 3})
        self.assertTrue(os.path.isfile(self.msg))

    def test_a_run_the_publish_job_committed_writes_nothing(self):
        write(os.path.join(self.state, "last-run.json"), {"run": RUN})
        self.assertEqual(self.record(), 0)
        self.assertEqual(read(os.path.join(self.state, "last-run.json")), {"run": RUN})
        self.assertFalse(os.path.exists(self.msg))


# ---------------------------------------------------------------- build_site.py (O-05)

class SuppressedPage(unittest.TestCase):
    def test_a_suppressed_town_shows_no_sheets(self):
        fix = os.path.join(ROOT, "tests", "fixtures", "site")
        with tempfile.TemporaryDirectory() as d:
            state = os.path.join(d, "state")
            for f in os.listdir(os.path.join(fix, "state")):
                with open(os.path.join(fix, "state", f), "rb") as a, open(os.path.join(state, f) if os.path.isdir(state)
                                                                          else (os.makedirs(state) or os.path.join(state, f)), "wb") as b:
                    b.write(a.read())
            write(os.path.join(state, "suppressed.json"), {"Chatteris": {"why": "wrong terminus", "since": "2026-12-04"}})
            out = os.path.join(d, "site")
            argv = ["--state", state, "--towns", os.path.join(fix, "towns.csv"), "--engine", ENGINE_FIX, "--out", out,
                    "--sheets-url", "https://sheets.example.invalid/", "--site-url", "https://busmaps.uk/"]
            self.assertEqual(quiet(build_site.main, argv), 0)
            with open(os.path.join(out, "chatteris", "index.html"), encoding="utf-8") as fh:
                page = fh.read()
            with open(os.path.join(out, "leyburn", "index.html"), encoding="utf-8") as fh:
                other = fh.read()
        self.assertNotIn("sheets.example.invalid/chatteris", page)
        self.assertIn("Its maps are off the site while a reported mistake is looked at.", page)
        self.assertIn("sheets.example.invalid/leyburn", other)


# ---------------------------------------------------------------- build.yml (E-01, O-01, O-03, O-04, O-05)

class SupplyChain(unittest.TestCase):
    """S-06 to S-08: what the workflows run, and what they leave on disk, read from their text."""
    def setUp(self):
        self.y = {}
        for f in ("build.yml", "tests.yml"):
            with open(os.path.join(ROOT, ".github", "workflows", f), encoding="utf-8") as fh:
                self.y[f] = fh.read()

    def test_every_action_is_pinned_to_a_commit_with_its_version(self):
        for f, text in self.y.items():
            uses = re.findall(r"uses: (.*)", text)
            self.assertTrue(uses, f)
            for u in uses:
                self.assertRegex(u, r"^[\w-]+/[\w/-]+@[0-9a-f]{40}   # v\d+\.\d+\.\d+$", f)

    def test_only_the_jobs_that_push_keep_the_checkouts_token(self):
        for f, text in self.y.items():
            jobs = re.split(r"(?m)^  (?=[a-z]+:\n)", text[text.index("\njobs:"):])
            kept = [j.split(":")[0] for j in jobs for b in j.split("uses: actions/checkout@")[1:]
                    if "persist-credentials: false" not in b.split("\n      - ")[0]]
            self.assertEqual(kept, ["publish", "record"] if f == "build.yml" else [], f)

    def test_the_ons_index_is_checked_against_its_hash(self):
        self.assertRegex(self.y["build.yml"], r"IPN_SHA256: [0-9a-f]{64}\n")
        self.assertIn('echo "$IPN_SHA256  IPN_GB_2024.csv" | sha256sum --check --strict -', self.y["build.yml"])

    def test_the_site_job_asks_pages_which_address_it_serves(self):
        site = self.y["build.yml"][self.y["build.yml"].index("\n  site:"):]
        self.assertIn("check_site_url.py", site)
        self.assertLess(site.index("check_site_url.py"), site.index("site/build_site.py"))


class Workflow(unittest.TestCase):
    """The workflow cannot run here, so what it must say is read from its text: no YAML parser in the
    standard library, so each job is the text from its `  <job>:` line to the next job's."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
            cls.text = fh.read()
        jobs = cls.text[cls.text.index("\njobs:\n"):]
        heads = list(re.finditer(r"^  ([a-z_]+):\n", jobs, re.M))
        cls.jobs = {m.group(1): jobs[m.start():(heads[i + 1].start() if i + 1 < len(heads) else len(jobs))]
                    for i, m in enumerate(heads)}

    def step(self, job, name):
        body = self.jobs[job]
        i = body.index(f"- name: {name}")
        j = body.find("\n      - ", i + 1)
        return body[i:j if j > 0 else len(body)]

    def test_the_pages_are_told_the_report_worker(self):
        body = self.step("site", "Build the pages")
        self.assertIn("REPORT_URL: ${{ vars.REPORT_URL }}", body)
        self.assertIn('--report-url "$REPORT_URL"', body)

    def test_the_council_links_are_tested_and_a_failed_test_never_stops_the_pages(self):
        """Plan item 14, change 2: check_links.py runs before the pages, may fail without failing the
        job, and the pages are given its result only when it wrote one."""
        test = self.step("site", "Test the council links")
        self.assertIn("continue-on-error: true", test)
        self.assertIn("busmaps/site/check_links.py --data busmaps/site/data --out links.json", test)
        body = self.step("site", "Build the pages")
        self.assertIn("[ -f links.json ] && LINKS=(--links links.json)", body)
        self.assertIn('"${LINKS[@]}"', body)
        self.assertLess(self.jobs["site"].index("- name: Test the council links"), self.jobs["site"].index("- name: Build the pages"))

    def test_the_council_pages_are_read_before_the_state_is_committed_and_never_stop_it(self):
        """Plan item 14: every build run reads them, into the state/ it then commits and the pages are built from."""
        step = self.step("publish", "Read the council pages")
        self.assertIn("if: always()", step)
        self.assertIn("continue-on-error: true", step)
        self.assertIn("busmaps/site/check_links.py --data busmaps/site/data --pages busmaps/state/council-pages.json", step)
        self.assertNotIn("secrets.", step)
        self.assertLess(self.jobs["publish"].index("- name: Read the council pages"),
                        self.jobs["publish"].index("- name: Commit state/ to main"))

    def test_publish_has_room_and_always_folds(self):
        self.assertRegex(self.jobs["publish"], r"\n    timeout-minutes: 120\n")
        up = self.step("publish", "Upload the new sheets")
        self.assertIn("timeout-minutes: 90", up)
        self.assertIn("--deadline-minutes 75", up)
        self.assertIn("--suppressed busmaps/state/suppressed.json", up)
        self.assertIn('--paused "$PAUSED"', up)
        self.assertIn("if: always()", self.step("publish", "Fold the records"))

    def test_releases_reach_the_gate_from_peter_only(self):
        self.assertIn("\n  RELEASERS: PeterC66\n", self.text)
        self.assertIn('--release "$RELEASE" --actor "$ACTOR" --releasers "$RELEASERS"', self.jobs["prepare"])
        self.assertIn("RELEASE: ${{ inputs.release }}", self.jobs["prepare"])
        gate = self.step("tile", "Classify and gate")
        self.assertIn("release_args.py", gate)
        self.assertIn('"${R[@]}"', gate)

    def test_the_feed_is_checked_before_building(self):
        feed = self.step("prepare", "The bus feed")
        self.assertIn("set -o pipefail", feed)
        self.assertIn("feed_check.py", feed)
        self.assertIn("ACCEPT: ${{ inputs.accept_feed", feed)
        self.assertRegex(feed, r'feed_endings\.py" --zip all_gtfs\.zip (.*\n){2}.*last-run\.json" \|\| echo')

    def test_every_run_on_main_leaves_a_commit(self):
        rec = self.jobs["record"]
        self.assertIn("needs: [prepare, tile, publish]", rec)
        self.assertRegex(rec, r"if: always\(\) && !inputs.site_only && !inputs.dry_run && github.ref == 'refs/heads/main'")
        self.assertIn("record_failure.py", rec)
        self.assertIn("contents: write", rec)

    def test_the_workers_dispatch_builds_what_a_schedule_builds(self):
        """The report Worker's cron dispatches with scope "scheduled" (worker/report.mjs, "the build's
        clock"); that must reach SCHEDULE_SCOPE exactly as a scheduled run with no inputs does, and a
        town named by hand must still win."""
        self.assertIn("SCOPE: ${{ inputs.scope != 'scheduled' && inputs.scope || vars.SCHEDULE_SCOPE || 'built' }}", self.text)
        self.assertIn('"scheduled"', re.search(r"\n      scope:\n(.*\n){1,3}", self.text).group(0))
        self.assertIn('cron: "41 7 * * 2,5"', self.text)   # the backstop stays

    def test_the_pause_and_the_site_only_dispatch(self):
        self.assertIn("PAUSED: ${{ vars.PUBLISH_PAUSED }}", self.text)
        self.assertIn("if: ${{ !inputs.site_only }}", self.jobs["prepare"])
        site_if = re.search(r"\n    if: (.*)\n", self.jobs["site"]).group(1)
        self.assertIn("inputs.site_only ||", site_if)
        self.assertIn("vars.PUBLISH_PAUSED == ''", site_if)
        self.assertIn("!inputs.dry_run", site_if)


if __name__ == "__main__":
    unittest.main()
