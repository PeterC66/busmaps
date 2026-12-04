"""site/build_site.py over the four-town fixture in tests/fixtures/site.

What it holds the builder to: the site readiness review of 4 December 2026 (buses-data
`Development Docs/site-readiness-review_2026-12-04.md`, fixed in busmaps 1c7e7e6) -- M-01 noindex
while the site is on github.io, L-01 the ODbL on landmarks.json, L-02 the OGL statements, L-03 no
MIT claim for the engine or the data -- and the module's own promise that two builds of one state
give the same bytes. The statements and licence addresses are written out here, not imported, so a
change to the builder cannot quietly change what the test expects.
"""
import contextlib
import html
import io
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "site")
sys.path.insert(0, os.path.join(ROOT, "site"))
import build_site  # noqa: E402

GITHUB_IO = "https://peterc66.github.io/busmaps/"
BUSMAPS = "https://busmaps.uk/"
NOINDEX = '<meta name="robots" content="noindex">'
ODBL = "https://opendatacommons.org/licenses/odbl/1-0/"
OGL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
CC_BY = "https://creativecommons.org/licenses/by/4.0/"
OGL_STATEMENTS = (
    "Contains public sector information licensed under the Open Government Licence v3.0.",
    "Source: Office for National Statistics licensed under the Open Government Licence v3.0.",
    "Contains Ordnance Survey data © Crown copyright and database right 2024.",
)
OSM_STATEMENT = "© OpenStreetMap contributors, under the Open Database Licence."
REPORT_URL = "https://report.example.invalid"
ISSUE_FORM = "https://github.com/PeterC66/busmaps/issues/new?"
TOWN_PAGES = ("beaconsfield/index.html", "chatteris/index.html", "leyburn/index.html", "wootton-bedford/index.html")


TOKEN = "0123456789abcdef0123456789abcdef"
BEACON = "static.cloudflareinsights.com/beacon.min.js"


def build(out, site_url, *extra, token=None):
    argv = [*extra, "--state", os.path.join(FIX, "state"), "--towns", os.path.join(FIX, "towns.csv"),
            "--engine", os.path.join(FIX, "engine"), "--out", out,
            "--sheets-url", "https://sheets.example.invalid/", "--site-url", site_url]
    if token is not None:
        argv += ["--analytics-token", token]
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return build_site.main(argv)


def files(out):
    """Every file the build wrote, relative path -> bytes."""
    got = {}
    for d, _, fs in os.walk(out):
        for f in fs:
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                got[os.path.relpath(p, out).replace(os.sep, "/")] = fh.read()
    return got


def pages(out):
    return {p: b.decode("utf-8") for p, b in files(out).items() if p.endswith(".html")}


def json_ld(text):
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)]


def plain(text):
    """Text as a reader sees it: tags dropped, entities decoded."""
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


class BuildSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.gh = os.path.join(cls.tmp.name, "github-io")
        cls.gh2 = os.path.join(cls.tmp.name, "github-io-again")
        cls.uk = os.path.join(cls.tmp.name, "busmaps-uk")
        cls.rep = os.path.join(cls.tmp.name, "report-worker")
        cls.cf = os.path.join(cls.tmp.name, "busmaps-uk-counted")
        cls.rc = [build(cls.gh, GITHUB_IO), build(cls.gh2, GITHUB_IO), build(cls.uk, BUSMAPS),
                  build(cls.rep, BUSMAPS, "--report-url", REPORT_URL), build(cls.cf, BUSMAPS, token=TOKEN)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_builds_exit_zero_with_every_town_page(self):
        self.assertEqual(self.rc, [0, 0, 0, 0, 0])
        for out in (self.gh, self.uk, self.cf):
            got = pages(out)
            for p in TOWN_PAGES + ("index.html", "404.html", "about/index.html", "privacy/index.html"):
                self.assertIn(p, got)

    def test_github_io_every_page_is_noindex(self):
        got = pages(self.gh)
        self.assertGreaterEqual(len(got), 9)
        self.assertEqual(sorted(p for p, t in got.items() if NOINDEX not in t), [])

    def test_busmaps_uk_only_404_is_noindex(self):
        got = pages(self.uk)
        self.assertEqual(sorted(p for p, t in got.items() if NOINDEX in t), ["404.html"])

    def test_landmarks_download_is_odbl(self):
        text = pages(self.uk)["chatteris/index.html"]
        dataset = [n for block in json_ld(text) for n in block.get("@graph", []) if n.get("@type") == "Dataset"]
        self.assertEqual(len(dataset), 1)
        dist = dataset[0]["distribution"]
        lm = [d for d in dist if "landmarks.json" in d["contentUrl"]]
        self.assertEqual(len(lm), 1, dist)
        self.assertEqual(lm[0].get("license"), ODBL)
        self.assertIn("OpenStreetMap contributors", lm[0].get("creditText", ""))
        # the maps themselves stay CC BY: only the OpenStreetMap data is ODbL
        self.assertEqual(dataset[0]["license"], CC_BY)
        self.assertTrue(all(d.get("license") in (None,) for d in dist if d is not lm[0]))
        # and the page says so where it links the file
        self.assertRegex(text, r'published as data</a>, © OpenStreetMap contributors, under the <a href="'
                         + re.escape(ODBL) + '">Open Database Licence</a>')

    def test_about_carries_each_statement_and_the_ogl(self):
        text = pages(self.uk)["about/index.html"]
        seen = plain(text)
        for st in OGL_STATEMENTS + (OSM_STATEMENT,):
            self.assertIn(st, seen)
        self.assertIn(f'href="{OGL}"', text)
        self.assertIn('id="sources"', text)

    def test_services_json_and_towns_json_carry_the_ogl(self):
        got = files(self.uk)
        for p in ("chatteris/services.json", "towns.json"):
            doc = json.loads(got[p].decode("utf-8"))
            self.assertEqual(doc.get("sourceLicence"), OGL, p)
            self.assertEqual(doc.get("licence"), CC_BY, p)
            for st in OGL_STATEMENTS:
                self.assertIn(st, doc.get("attribution", ""), p)

    def test_no_mit_claim_for_the_engine_or_the_data(self):
        """MIT covers this repository's pipeline and nothing else: every clause that says MIT must
        be about the pipeline and must not mention the program, the engine or the data."""
        clauses = []
        for p, b in files(self.uk).items():
            if not p.endswith((".html", ".txt", ".json", ".xml")):
                continue
            for c in re.split(r"\.\s|;|\n", plain(b.decode("utf-8"))):
                if re.search(r"\bMIT\b", c):
                    clauses.append((p, " ".join(c.split())))
        self.assertTrue(clauses, "no page names the pipeline's MIT licence at all")
        for p, c in clauses:
            low = c.lower()
            self.assertIn("pipeline", low, f"{p}: {c}")
            for word in ("program", "engine", "data"):
                self.assertNotIn(word, low, f"{p}: {c}")
        for p in ("about/index.html", "llms.txt"):
            self.assertIn("Business Source License 1.1", plain(files(self.uk)[p].decode("utf-8")), p)

    def test_unset_the_buttons_open_githubs_issue_forms(self):
        got = pages(self.uk)
        drawn = html.unescape(got["chatteris/index.html"])
        self.assertIn(ISSUE_FORM + "template=mistake.yml&title=Mistake%3A%20Chatteris&town=Chatteris", drawn)
        self.assertIn(ISSUE_FORM + "template=rebuild.yml&title=Rebuild%3A%20Chatteris", drawn)
        self.assertNotIn(REPORT_URL, "".join(got.values()))

    def test_report_url_sends_every_button_to_the_worker(self):
        """A reader without a GitHub account must never meet GitHub's sign-in: with --report-url set,
        no page links an issue form, every town page's report button goes to the Worker, and no page
        says the button opens a GitHub issue."""
        got = pages(self.rep)
        self.assertEqual(sorted(p for p, t in got.items() if ISSUE_FORM in html.unescape(t)), [])
        for p in TOWN_PAGES:
            text = html.unescape(got[p])
            town = re.search(r"<h1>Bus(?:es| maps) (?:in|for) ([^<]+)</h1>", text)
            self.assertIn(REPORT_URL + "/mistake?town=", text, p)
            self.assertNotIn("opens a public issue on GitHub", plain(got[p]), p)
            self.assertIn("you do not need an account", plain(got[p]), p)
            self.assertTrue(town, p)
        drawn = html.unescape(got["chatteris/index.html"])
        self.assertIn(REPORT_URL + "/rebuild?town=Chatteris", drawn)
        self.assertIn(REPORT_URL + "/mistake?town=Chatteris\"", drawn)

    def test_report_url_must_be_https(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(build(d, BUSMAPS, "--report-url", "http://report.example.invalid"), 2)


    def test_places_you_can_reach_one_row_a_place_with_its_buses(self):
        """Plan C19: every place the fixture's external spokes name, A to Z, once, with the buses whose
        spokes name it in the Services panel's order; the town itself is not a place it reaches."""
        text = pages(self.uk)["chatteris/index.html"]
        sec = re.search(r'<section class="reach">(.*?)</section>', text, re.S)
        self.assertIsNotNone(sec, "no places section")
        self.assertIn("Places you can reach by bus from Chatteris", plain(sec.group(1)))
        rows = [(plain(p).strip(), re.findall(r'<span class="num"[^>]*>([^<]*)</span>', b))
                for p, b in re.findall(r'<tr><th scope="row">(.*?)</th><td>(.*?)</td></tr>', sec.group(1), re.S)]
        self.assertEqual(rows, [("Bluntisham", ["302"]), ("Doddington", ["T7", "302"]), ("Manea", ["T7"]),
                                ("March", ["T7", "302"]), ("Somersham", ["302"]), ("St Ives", ["302"]),
                                ("Wisbech", ["T7"])])
        # each number wears its sheet colour, as in the services table
        self.assertIn('<span class="num" style="background:#CCBB44;color:#1e2925">302</span>', sec.group(1))
        # the external sheet's picture points a screen reader at the list (review A-03)
        self.assertRegex(text, r'alt="Buses from Chatteris to nearby places: an A4 bus map\. The places it '
                               r'reaches are listed below\."')

    def test_services_json_gives_each_service_its_places_in_order(self):
        doc = json.loads(files(self.uk)["chatteris/services.json"].decode("utf-8"))
        got = {s["route"]: s["places"] for s in doc["services"]}
        self.assertEqual(got, {"T7": ["Manea", "March", "Wisbech", "Doddington", "Chatteris"],
                               "302": ["Somersham", "Bluntisham", "St Ives", "Doddington", "Chatteris", "March"]})
        self.assertIn("places", doc["about"])

    def test_a_town_published_before_c19_claims_no_places(self):
        """No `published.places` in the state: no section, no claim in the alt text, and no `places`
        key in services.json, rather than an empty list that would say the buses reach nowhere."""
        t = {"name": "Oldtown", "slug": "oldtown", "ltas": [], "at": None,
             "state": {"published": {"drawnOn": "2026-11-20", "services": [{"route": "1", "where": "A"}]}}}
        doc = build_site.services_doc(t, t["state"]["published"]["services"])
        self.assertNotIn("places", doc["services"][0])
        self.assertNotIn("places", doc["about"])
        self.assertEqual(build_site.place_rows("Oldtown", None, None), [])
        text = pages(self.uk)["leyburn/index.html"]
        self.assertNotIn('class="reach"', text)
        self.assertNotIn("places it reaches", text)

    def test_second_build_gives_identical_bytes(self):
        a, b = files(self.gh), files(self.gh2)
        self.assertEqual(sorted(a), sorted(b))
        self.assertEqual([p for p in a if a[p] != b[p]], [])


    # Review L-04 and Peter's decision of 4 December 2026: cookieless Cloudflare Web Analytics, off
    # until the token is set, and a privacy page that says only what the build switched on.
    def test_no_token_no_beacon_and_privacy_says_nothing_is_counted(self):
        got = pages(self.uk)
        self.assertEqual(sorted(p for p, t in got.items() if BEACON in t), [])
        self.assertIn("Nothing on these pages counts visitors", plain(got["privacy/index.html"]))

    def test_token_puts_the_beacon_on_every_page_once(self):
        got = pages(self.cf)
        self.assertEqual(sorted(p for p, t in got.items() if t.count(BEACON) != 1), [])
        self.assertEqual(sorted(p for p, t in got.items() if TOKEN not in t), [])
        text = plain(got["privacy/index.html"])
        self.assertIn("Cloudflare Web Analytics", text)
        self.assertIn("sets no cookies", text)
        self.assertNotIn("Nothing on these pages counts visitors", text)

    def test_every_page_links_the_privacy_page(self):
        for out in (self.gh, self.cf):
            got = pages(out)
            self.assertEqual(sorted(p for p, t in got.items() if "privacy/index.html" not in t), [])

    def test_search_console_only_once_the_site_is_at_its_own_address(self):
        self.assertNotIn("Search Console", pages(self.gh)["privacy/index.html"])
        self.assertIn("Search Console", pages(self.uk)["privacy/index.html"])
        self.assertIn("privacy/", files(self.uk)["sitemap.xml"].decode("utf-8"))

    def test_privacy_names_the_controller_rights_and_the_ico(self):
        text = plain(pages(self.uk)["privacy/index.html"])
        for want in ("Peter Cooper", "info@busmaps.uk", "Information Commissioner", "Towns near me", "can be read by anyone"):
            self.assertIn(want, text)

    # Plan item 11: before REPORT_URL is set, the page names the Worker and Turnstile, and only then.
    def test_privacy_names_the_worker_and_turnstile_when_the_buttons_use_them(self):
        page = self.privacy_html("https://busmaps-report.example.workers.dev/")
        text = plain(page)
        for want in ("Cloudflare Worker", "keeps nothing about you", "anyone can read it", "Cloudflare Turnstile",
                     "and no others", "legitimate interests", "may leave a cookie", "the one exception"):
            self.assertIn(want, text)
        self.assertIn("https://www.cloudflare.com/turnstile-privacy-policy/", page)
        self.assertNotIn("needs a GitHub account", text)

    def privacy_html(self, url):
        """The privacy page as built with the report Worker at url (REPORT, set by --report-url once
        work/report-form is merged), restoring REPORT afterwards so no other test sees it."""
        was = build_site.REPORT
        build_site.REPORT = url
        try:
            return build_site.privacy_page("PeterC66/busmaps")
        finally:
            build_site.REPORT = was

    def test_privacy_says_github_and_no_turnstile_while_the_buttons_open_github(self):
        text = plain(pages(self.uk)["privacy/index.html"])
        self.assertIn("needs a GitHub account", text)
        self.assertIn("This site sets no cookies", text)
        self.assertNotIn("Turnstile", text)
        self.assertNotIn("Cloudflare Worker", text)

    def test_a_malformed_token_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(build(os.path.join(d, "out"), BUSMAPS, token="x\"><script>"), 2)


if __name__ == "__main__":
    unittest.main()
