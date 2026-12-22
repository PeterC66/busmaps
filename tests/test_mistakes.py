"""pipeline/mistakes.py: the kind of each mistake report, which are closed at sixty days, and the count by
month; and that the Worker, the issue form and this script use the same words. `gh` is a fake in the test.
"""
import contextlib
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import mistakes  # noqa: E402

NOW = dt.datetime(2027, 3, 2, 6, 0, tzinfo=dt.timezone.utc)
ASK = "### What is the mistake about?\n\n{}\n\n### What is wrong, and what should it be?\n\n{}"


def issue(n, opened, *labels, state="OPEN", body=""):
    return {"number": n, "title": "Mistake: Chatteris", "body": body, "state": state, "createdAt": opened,
            "labels": [{"name": x} for x in ("mistake", *labels)]}


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as fh:
        return fh.read()


class Kind(unittest.TestCase):
    def test_the_worker_the_form_and_the_script_use_the_same_words(self):
        worker = dict(re.findall(r'\{ label: "(\w+)", text: "([^"]+)" \}', read("worker", "report.mjs")))
        self.assertEqual(worker, mistakes.KINDS)
        form = read(".github", "ISSUE_TEMPLATE", "mistake.yml")
        self.assertIn("label: What is the mistake about?", form)
        for words in mistakes.KINDS.values():
            self.assertIn(f'- "{words}"', form)

    def test_a_github_form_report_is_labelled_from_its_answer(self):
        body = ASK.format(mistakes.KINDS["place"], "### What is the mistake about?\n\n" + mistakes.KINDS["bus"])
        got = mistakes.plan([issue(1, "2027-03-01T10:00:00Z", body=body), issue(2, "2027-03-01T11:00:00Z", body="hello"),
                             issue(3, "2027-03-01T12:00:00Z", "engine", body=body)], NOW)
        self.assertEqual(got, [(1, "place", False), (2, "other", False)])


class Closing(unittest.TestCase):
    def test_only_an_open_report_sixty_days_old_is_closed(self):
        got = mistakes.plan([issue(1, "2027-01-01T05:59:00Z", "bus"), issue(2, "2027-01-01T06:01:00Z", "bus"),
                             issue(3, "2026-12-01T06:00:00Z", "bus", state="CLOSED"),
                             issue(4, "2026-12-01T06:00:00Z", "engine", "keep-open")], NOW)
        self.assertEqual(got, [(1, None, True)])

    def test_the_oldest_are_closed_first_and_the_rest_wait(self):
        many = [issue(n, f"2026-12-{31 - n:02}T06:00:00Z", "bus") for n in range(1, 6)]
        with mock.patch.object(mistakes, "MAX_CLOSE", 2):
            self.assertEqual([n for n, _, _ in mistakes.plan(many, NOW)], [5, 4])


class Count(unittest.TestCase):
    def test_a_finished_month_is_never_rewritten_and_an_empty_one_is_nought(self):
        before = {"countedOn": "2027-01-29", "months": {"2026-12": {"bus": 9, "place": 0, "engine": 0, "other": 0},
                                                        "2027-01": {"bus": 5, "place": 0, "engine": 0, "other": 0}}}
        got = mistakes.count([issue(1, "2026-12-05T00:00:00Z", "bus"), issue(2, "2027-01-30T00:00:00Z", "place", state="CLOSED"),
                              issue(3, "2027-03-01T00:00:00Z", "engine")], before, NOW)
        nought = {"bus": 0, "place": 0, "engine": 0, "other": 0}
        self.assertEqual(got["months"], {"2026-12": {**nought, "bus": 9}, "2027-01": {**nought, "place": 1},
                                         "2027-02": nought, "2027-03": {**nought, "engine": 1}})
        self.assertEqual(got["countedOn"], "2027-03-02")
        # the first count starts with the month it is made in
        self.assertEqual(list(mistakes.count([], {}, NOW)["months"]), ["2027-03"])


class Run(unittest.TestCase):
    def run_it(self, issues, *extra, ok=True):
        calls = []

        def gh(cmd, **kw):
            calls.append(cmd[1:])
            return mock.Mock(returncode=0 if ok or cmd[1] == "label" else 1, stdout="", stderr="no")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "issues.json")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(issues if isinstance(issues, str) else json.dumps(issues))
            with mock.patch.object(mistakes.subprocess, "run", gh), mock.patch.object(mistakes.time, "sleep"), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc = mistakes.main(["--issues", p, "--state", d, "--repo", "o/r", "--now", NOW.isoformat(), *extra])
            f = os.path.join(d, mistakes.FILE)
            wrote = json.load(open(f, encoding="utf-8")) if os.path.exists(f) else None
        return rc, [c for c in calls if c[0] == "issue"], wrote

    def test_an_old_report_is_labelled_then_closed_with_the_agreed_words(self):
        rc, calls, wrote = self.run_it([issue(7, "2026-12-01T00:00:00Z")])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [["issue", "edit", "7", "--repo", "o/r", "--add-label", "other,closed-60-days"],
                                 ["issue", "close", "7", "--repo", "o/r", "--reason", "not planned", "--comment", mistakes.CLOSING]])
        self.assertIn("This doesn't mean the mistake has been put right.", mistakes.CLOSING)
        self.assertEqual(list(wrote["months"]), ["2027-03"])

    def test_a_dry_run_touches_nothing_and_a_refusal_is_red_but_counted(self):
        self.assertEqual(self.run_it([issue(7, "2026-12-01T00:00:00Z")], "--dry-run"), (0, [], None))
        rc, calls, wrote = self.run_it([issue(7, "2026-12-01T00:00:00Z")], ok=False)
        self.assertEqual((rc, len(calls)), (1, 1))          # not closed when it could not be labelled
        self.assertIsNotNone(wrote)

    def test_an_unreadable_list_writes_no_count(self):
        for bad in ("", '{"message": "Bad credentials"}'):
            self.assertEqual(self.run_it(bad), (2, [], None))

    def test_the_build_runs_it_before_it_commits_the_state(self):
        y = read(".github", "workflows", "build.yml")
        step = y[y.index("- name: Look after the mistake reports"):y.index("- name: Commit state/ to main")]
        self.assertIn("if: always()", step)
        self.assertIn("busmaps/pipeline/mistakes.py", step)
        self.assertIn("(--dry-run)", step)
        self.assertIn("::warning::", step)


if __name__ == "__main__":
    unittest.main()
