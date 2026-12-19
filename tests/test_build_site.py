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
import shutil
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


INDEPENDENT = ("BusMaps.uk is independent. It is not made, checked or endorsed by any council, bus operator "
               "or government department.")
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
            town = re.search(r"<h1>(?:Bus maps for|Where to find buses in|Buses in) ([^<]+)</h1>", text)
            self.assertIn(REPORT_URL + "/mistake?town=", text, p)
            self.assertNotIn("opens a public issue on GitHub", plain(got[p]), p)
            if "<h1>Bus maps for" in text:      # a page without a map leaves it to the form, which says the same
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
        self.assertIn('<span class="num" style="background:#CCBB44;color:#111111">302</span>', sec.group(1))
        # the external sheet's picture points a screen reader at the list (review A-03)
        self.assertIn('alt="Diagram of the buses from Chatteris to nearby places. Every place it names is in the '
                      'places table below."', text)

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

    def test_every_page_says_the_site_is_independent(self):
        got = pages(self.uk)
        self.assertEqual(sorted(p for p, t in got.items() if INDEPENDENT not in plain(t.split("<footer>")[1])), [])
        self.assertIn(INDEPENDENT, plain(got["about/index.html"].split("<footer>")[0]))

    def test_about_has_the_accessibility_statement(self):
        text = plain(pages(self.uk)["about/index.html"])
        for want in ("Accessibility", "PDFs are not set up for screen readers", "shown only on the maps",
                     "I will try to help"):
            self.assertIn(want, text)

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


BUCKS_DEAD = "https://www.buckinghamshire.gov.uk/parking-roads-and-transport/bus-passes-and-travel/check-bus-times/"


def section(text, cls):
    m = re.search(r'<section class="' + cls + r'">(.*?)</section>', text, re.S)
    return m.group(1) if m else ""


class SiteReview(unittest.TestCase):
    """Plan item 14's changes, item 15, and the alt text (buses-data `BusMapsUK/Every English town,
    unattended - the plan 2026-11-30.md`, items 14 and 15; the design review of 6 December 2026,
    `Development Docs/site-design-review/site-design-review_2026-12-06.md`; readiness review M-05)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        links = os.path.join(cls.tmp.name, "links.json")
        with open(links, "w", encoding="utf-8") as fh:
            json.dump({"checked": "2026-12-08", "dead": {BUCKS_DEAD: "404"}, "kept": {}, "ok": 1}, fh)
        cls.out = os.path.join(cls.tmp.name, "site")
        cls.plain_out = os.path.join(cls.tmp.name, "site-unchecked")
        cls.rc = [build(cls.out, BUSMAPS, "--links", links), build(cls.plain_out, BUSMAPS)]
        cls.p = pages(cls.out)
        cls.u = pages(cls.plain_out)
        with open(os.path.join(ROOT, "site", "assets", "site.css"), encoding="utf-8") as fh:
            cls.css = fh.read()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_builds_exit_zero(self):
        self.assertEqual(self.rc, [0, 0])

    # (1) No-map pages
    def test_a_no_map_page_promises_nothing_and_leads_with_where_to_look(self):
        for p in ("beaconsfield/index.html", "wootton-bedford/index.html"):
            text = self.p[p]
            words = plain(text)
            self.assertNotIn("will appear here", words, p)
            self.assertNotIn("draw cleanly", words, p)
            self.assertNotIn("found a fault in the map", words, p)
            first_list, why = text.find('<ul class="links">'), text.find("Why there is no map of ")
            self.assertTrue(0 < first_list < why, p)
            self.assertIn("https://bustimes.org/search?q=", text[first_list:why], p)

    def test_a_no_map_page_lists_the_buses_we_know_of(self):
        buses = [{"route": "102", "operator": "Carousel Buses", "days": "Daily"},
                 {"route": "31", "operator": "Carousel <b>Buses", "days": "Mon-Sat"},
                 {"route": "631", "operator": "Carousel Buses", "days": "Mon-Fri", "few": True, "until": "2026-12-18"}]
        t = {"name": "Beaconsfield", "slug": "beaconsfield", "ltas": [], "at": None}

        def page_of(kind, **st):
            return build_site.refused_page(dict(t, state={"kind": kind, "checkedAt": "2026-12-16", **st}),
                                           build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y")
        title = '<h2 id="services">Bus services</h2>'
        for kind in ("RED", "census", "T6", "sanity", "colours", "S5"):
            text = page_of(kind, buses=buses)
            links, at, why = text.find('<ul class="links">'), text.find(title), text.find("Why there is no map of ")
            self.assertTrue(0 < links < at < why, kind)
            self.assertNotIn("did not finish", text, kind)
            self.assertIn("<h1>Buses in Beaconsfield</h1>", text, kind)
            self.assertIn(", but its buses are listed below. For other maps and times, see:", text, kind)
            self.assertIn('content="The buses of Beaconsfield, with the days each one runs and who runs it."', text, kind)
            words = plain(text[at:why])
            self.assertEqual(re.findall(r'<span class="num">([^<]*)</span>', text), ["31", "102", "631"], kind)
            self.assertRegex(words, r"Mon to Fri \(not at weekends\)\s+a few journeys a week · in the bus data until 18 December 2026")
            self.assertEqual(words.count("a few journeys a week"), 1)
            self.assertNotIn("Where it goes", words)         # built before engine 1.2.4
            self.assertNotIn("Places you can reach", words)
            self.assertIn("For where each bus goes and its times", words)
            self.assertNotIn("Carousel <b>Buses", text)
        text = page_of("RED", buses=buses + [{"route": "4S", "operator": "TransportConnect", "days": "Mon-Fri", "book": True}])
        self.assertEqual(plain(text).count("book before you travel"), 1)          # a dial-a-ride (engine 1.2.7)
        self.assertRegex(plain(text), r"Mon to Fri \(not at weekends\)\s+book before you travel")
        for kind in ("centre", "other", "withdrawn", "a kind not yet known"):
            text = page_of(kind, buses=buses)
            self.assertNotIn(title, text, kind)
            self.assertIn('<ul class="links">', text, kind)
            self.assertIn("<h1>Where to find buses in Beaconsfield</h1>", text, kind)      # links only
            self.assertIn(" These show its buses:</p>", text, kind)
        self.assertNotIn(title, page_of("RED"))      # not rebuilt since the list was first recorded

    def test_a_no_map_page_says_where_each_bus_goes_and_the_places_reached(self):
        """Peter, 16 December 2026, reversing that morning's "never destinations": the same two tables as
        a mapped town, and a place only a few journeys a week reach says so."""
        buses = [{"route": "7", "operator": "Stagecoach East", "days": "Daily", "where": "Cambridge – Aby and Bby – Sawston"},
                 {"route": "132", "operator": "A2B", "days": "Sun", "few": True, "where": "Aby and Bby – Saffron Walden"},
                 {"route": "9", "operator": "One", "days": "Daily"},
                 {"route": "9", "operator": "Two", "days": "Sat", "few": True}]
        places = [{"routes": ["132"], "places": ["Aby", "Sawston", "Saffron Walden"]}, {"routes": ["7"], "places": ["Sawston"]},
                  {"routes": ["9"], "places": ["Nineby"]}]
        t = {"name": "Aby and Bby", "slug": "aby-and-bby", "ltas": [], "at": None}

        def page_of(kind):
            return build_site.refused_page(dict(t, state={"kind": kind, "checkedAt": "2026-12-16", "buses": buses,
                                                          "busPlaces": places}),
                                           build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y")
        for kind in ("RED", "census", "T6", "S5"):
            text = page_of(kind)
            services, reach, why = (text.find(x) for x in ('<h2 id="services">', '<h2 id="places">', "Why there is no map of "))
            self.assertTrue(0 < services < reach < why, kind)
            self.assertIn("<h1>Buses in Aby and Bby</h1>", text)
            self.assertIn(", but its buses and the places they reach are listed below. For other maps and times, see:", text)
            self.assertIn('content="The buses of Aby and Bby: where each one goes, the days it runs and the places you can reach."', text)
            self.assertIn("<td>Cambridge – Aby and Bby – Sawston</td>", text)
            self.assertIn("<td>Saffron Walden</td>", text)            # the town's own name is left off the front
            self.assertIn("<td>See the operator</td>", text)          # a loop, whose ends could not be told
            self.assertIn("For its times, its operator", plain(text))
            rows = re.findall(r"<tr>.*?</tr>", text[reach:why])[1:]
            self.assertEqual([re.sub(r"\s+", " ", plain(r)).strip() for r in rows],
                             ["Nineby 9", "Saffron Walden a few journeys a week 132", "Sawston 7 132"])
        for kind in ("centre", "other", "withdrawn"):
            self.assertNotIn('<h2 id="places">', page_of(kind), kind)

    def test_a_no_map_page_says_not_yet_except_where_a_map_exists_or_did(self):
        """Peter, 16 December 2026: "not yet", and a hope for the future, on a town never mapped; and the
        same report line as a town with maps."""
        def page_of(kind, **st):
            return plain(build_site.refused_page(
                {"name": "Beaconsfield", "slug": "beaconsfield", "ltas": [], "at": None,
                 "state": {"kind": kind, "checkedAt": "2026-12-16", **st}},
                build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y"))
        hope = "We may find a way to draw a suitable map in future."
        for kind in ("RED", "census", "T6", "sanity", "colours", "centre", "other"):
            words = page_of(kind)
            self.assertIn("There is not yet a BusMaps.uk map of Beaconsfield.", words, kind)
            self.assertIn("Why there is no map of Beaconsfield yet", words, kind)
            self.assertIn(hope, words, kind)
        for kind in ("S5", "withdrawn"):
            words = page_of(kind)
            self.assertIn("There is no BusMaps.uk map of Beaconsfield at the moment.", words, kind)
            self.assertNotIn("not yet", words, kind)
            self.assertNotIn(hope, words, kind)
        ending = page_of("census", datedEnd=["631 (Carousel Buses) ends 20261218"])
        self.assertIn("The bus data lists route 631 (Carousel Buses) only until 18 December 2026, so a map drawn now", ending)
        self.assertIn("We try again when the bus data changes.", ending)
        self.assertNotIn(hope, ending)
        self.assertRegex(ending, r"Found something wrong\?\s+Report a mistake\s+or email\s+info@busmaps\.uk\s*\.")

    def test_a_route_left_off_as_ending_is_named_under_the_services_in_the_sheets_words(self):
        """Engine 1.2.12 (plan item 15): what the data says, never that the bus is withdrawn, one
        sentence per operator and date, and only for the published sheets."""
        ending = [{"route": "632", "operators": "Al's Coaches", "ends": "2026-12-18"},
                  {"route": "614", "operators": "Al's Coaches", "ends": "2026-12-18"},
                  {"route": "631", "operators": "Carousel Buses", "ends": "2026-12-18"}]
        self.assertEqual(plain(build_site.ending_html(ending)).strip(),
                         "Routes 614 and 632 (Al's Coaches) are not shown: the bus data lists them only until "
                         "18 December 2026. Route 631 (Carousel Buses) is not shown: the bus data lists it only "
                         "until 18 December 2026.")
        self.assertEqual(build_site.ending_html(None), "")
        files = {f: f for f in ("internal.jpg", "external.jpg", "internal.pdf", "external.pdf")}
        t = {"name": "Beaconsfield", "slug": "beaconsfield", "ltas": [], "at": None,
             "state": {"kind": "S5", "builtAt": "2026-12-17", "endingSoon": ending[2:],
                       "published": {"drawnOn": "2026-12-17", "services": [
                           {"route": "1", "operator": "Test Buses", "where": "A – B", "days": "Mon-Sat"}]}}}
        auth = build_site.Authorities(os.path.join(ROOT, "site", "data"))
        without = plain(build_site.town_page(t, auth, "x/y", files, {}))
        self.assertNotIn("is not shown", without)      # the build's, not the published sheets'
        t["state"]["published"]["endingSoon"] = ending[2:]
        svc = plain(section(build_site.town_page(t, auth, "x/y", files, {}), "svc"))
        self.assertIn("Route 631 (Carousel Buses) is not shown: the bus data lists it only until 18 December 2026.", svc)

    # (2) The council directory and its links
    def test_a_dead_council_link_becomes_its_sites_home_page(self):
        bea = self.p["beaconsfield/index.html"]
        self.assertNotIn(BUCKS_DEAD, bea)
        self.assertIn('href="https://www.buckinghamshire.gov.uk/"', bea)
        # without a link check the link is shown as listed
        self.assertIn(BUCKS_DEAD, self.u["beaconsfield/index.html"])

    def test_one_link_where_the_directory_gives_one_page_twice(self):
        d = self.u["directory/index.html"]
        sec = re.search(r'<section class="lta" id="buckinghamshire-council">(.*?)</section>', d, re.S).group(1)
        self.assertEqual(sec.count(BUCKS_DEAD), 1, sec)
        # and where two of its kinds share a page, the one link names both
        class Auth:
            rows = {"X": {"networkMap": {"url": "https://x/maps", "status": "yes"},
                          "townMaps": {"url": "https://x/maps", "status": "yes"}, "landingPage": "https://x/buses"}}
        got = build_site.authority_items(Auth(), ["X"])
        self.assertEqual(got, ['<li><a href="https://x/maps">X: bus network map and town bus maps</a></li>',
                               '<li><a href="https://x/buses">X: bus information</a></li>'])

    def test_the_directory_has_one_date_line_an_a_to_z_and_a_lookup(self):
        d = self.p["directory/index.html"]
        words = plain(d)
        self.assertNotIn("Links checked on", words)
        self.assertEqual(words.count("checked by hand on"), 1)
        self.assertIn("last tested by the program on 8 December 2026", words)
        self.assertNotIn("tested by the program", plain(self.u["directory/index.html"]))
        letters = re.search(r'<p class="letters"[^>]*>(.*?)</p>', d).group(1)
        self.assertIn('<a href="#bedford-borough-council">B</a>', letters)
        self.assertIn('id="cq"', d)
        js = files(self.out)["directory/councils.js"].decode("utf-8")
        data = json.loads(js[js.index("=") + 1:].rstrip().rstrip(";"))
        councils = [c[0] for c in data["councils"]]
        rows = {r[0]: r for r in data["places"]}
        self.assertEqual(councils[rows["Chatteris"][1][0]], "Cambridgeshire and Peterborough Combined Authority")
        self.assertEqual(rows["Chatteris"][2], "chatteris")
        self.assertEqual(len(rows["King's Lynn"]), 2)          # no page of its own

    def test_the_directory_leads_with_where_to_look_and_says_start_typing(self):
        words = plain(self.p["directory/index.html"])
        self.assertIn("Where a town has no map of ours, its council's website is the next place to look. Here is what", words)
        self.assertIn("Start typing your town to find its council", words)

    def test_a_council_with_many_of_our_towns_shows_a_count_that_opens(self):
        # Peter, 13 December 2026: listed in a line, a county's towns would be unwieldy across England.
        class Auth:
            rows = {"Few": {"landingPage": "https://few/buses"}, "Many": {"landingPage": "https://many/buses"}}
        n = build_site.OURS_INLINE
        towns = ([{"name": f"F{i}", "slug": f"f{i}", "drawn": True, "ltas": ["Few"]} for i in range(n)]
                 + [{"name": f"M{i}", "slug": f"m{i}", "drawn": True, "ltas": ["Many"]} for i in range(n + 1)]
                 + [{"name": "Undrawn", "slug": "u", "drawn": False, "ltas": ["Many"]}])
        d = build_site.directory_page(Auth(), towns)
        few = re.search(r'<section class="lta" id="few">(.*?)</section>', d, re.S).group(1)
        many = re.search(r'<section class="lta" id="many">(.*?)</section>', d, re.S).group(1)
        self.assertNotIn("<details", few)
        self.assertEqual(few.count('index.html">F'), n)
        self.assertIn(f"<summary>Our maps here: {n + 1} towns</summary>", many)
        self.assertEqual(many.count('index.html">M'), n + 1)    # every town still linked, inside the fold
        self.assertNotIn("Undrawn", many)

    # (3) The home page
    def test_the_home_page_shows_one_real_sheet_and_counts_the_maps(self):
        home = self.p["index.html"]
        fig = re.search(r'<figure class="sample">(.*?)</figure>', home, re.S)
        self.assertIsNotNone(fig, "no sample sheet on the home page")
        self.assertIn('src="https://sheets.example.invalid/chatteris/internal.jpg?v=2026-12-04"', fig.group(1))
        self.assertIn("buses within Chatteris", plain(fig.group(1)))
        self.assertIn("Maps are ready for 2 towns so far, of the 4 with a page.", plain(home))
        self.assertLess(home.index('<figure class="sample">'), home.index('<figure id="tm"'))

    # (4) A town not found
    def test_the_search_ignores_apostrophes_and_reads_saint_as_st(self):
        home = self.p["index.html"]
        norm = re.search(r"function norm\(s\)\{.*?\}\}?", home).group(0)
        cases = [["Kings Lynn", "King's Lynn"], ["Bishops Stortford", "Bishop’s Stortford"],
                 ["Saint Neots", "St Neots"], ["st. ives", "St Ives"]]
        js = norm + ";process.stdout.write(JSON.stringify(" + json.dumps(cases) + ".map(function(c){return norm(c[0])===norm(c[1])})))"
        import subprocess
        try:
            r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60)
        except FileNotFoundError:
            self.fail("node is not on the PATH, and this test needs it to run the page's own search code")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [True] * len(cases))

    def test_a_town_not_found_states_the_rule_and_where_else_to_look(self):
        home = html.unescape(self.p["index.html"])
        self.assertNotIn("has been checked yet", home)
        for want in ("at least two regular bus routes", "towns/index.html", "directory/index.html", "mailto:info@busmaps.uk"):
            self.assertIn(want, home[home.index('li.className="none"'):])

    def test_a_town_name_from_the_feed_takes_its_apostrophe(self):
        svc = section(self.p["chatteris/index.html"], "svc")
        self.assertIn("Wisbech / King&#x27;s Lynn", svc)
        self.assertNotIn("Kings Lynn", svc)

    # (5) The breadcrumb
    def test_the_breadcrumb_is_all_towns_then_the_town_and_the_council_is_a_line_below(self):
        text = self.p["chatteris/index.html"]
        crumb = re.search(r'<p class="crumb">(.*?)</p>', text).group(1)
        self.assertEqual(plain(crumb).split(), ["All", "towns", "›", "Chatteris"])
        self.assertIn('<p class="council">Local transport authority: <a href="../directory/index.html#cambridgeshire-and-'
                      'peterborough-combined-authority">', text)
        self.assertNotIn("text-overflow", re.search(r"\.crumb \{[^}]*\}", self.css).group(0))

    # (6) Phones
    def test_on_a_phone_both_maps_come_before_the_tables_and_the_header_row_is_kept(self):
        phone = self.css[self.css.index("@media (max-width: 640px)"):]
        order = {k: int(re.search(re.escape(k) + r" \{ order: (\d+)", phone).group(1))
                 for k in ("figure.internal", "figure.external", ".svc", ".reach")}
        self.assertLess(max(order["figure.internal"], order["figure.external"]), min(order[".svc"], order[".reach"]))
        thead = re.search(r"table\.services thead \{([^}]*)\}", phone).group(1)
        self.assertNotIn("display: none", thead)
        self.assertNotIn("td:nth-child(3)", phone)              # the day is body text, not the muted line
        full = re.search(r"a\.dl, a\.full \{([^}]*)\}", self.css).group(1)
        self.assertIn("min-height: 44px", full)

    # (7) Times and the table
    def test_the_services_table_is_sorted_says_not_times_and_links_each_operator(self):
        svc = section(self.p["chatteris/index.html"], "svc")
        self.assertEqual(re.findall(r'<th scope="row"><span class="num"[^>]*>([^<]*)</span>', svc), ["302", "T7"])
        self.assertIn("<caption>Bus services and operating days, not departure times</caption>", svc)
        self.assertEqual(svc.count("<td>Mon to Sat (no Sunday)</td>"), 2)
        self.assertIn('<a href="https://bustimes.org/search?q=Dews+Coaches">Dews Coaches', svc)
        self.assertEqual([build_site.days_text(d) for d in ("Mon-Fri", "Thu", "Mon & Fri", "Daily", "Sat-Sun", "Schooldays")],
                         ["Mon to Fri (not at weekends)", "Thu only", "Mon and Fri only", "Every day", "Sat to Sun only",
                          "Schooldays"])
        self.assertEqual(sorted(["12", "B2", "T5", "112", "117", "43A", "X46", "A"], key=lambda r: build_site.route_key({"route": r})),
                         ["12", "43A", "112", "117", "A", "B2", "T5", "X46"])

    # (8) Printing
    def test_download_is_the_button_report_is_a_link_and_each_link_names_its_map(self):
        text = self.p["chatteris/index.html"]
        names = [" ".join(plain(m).split()) for m in re.findall(r'<a class="(?:dl|full)"[^>]*>(.*?)</a>', text)]
        self.assertEqual(len(names), 4)
        self.assertEqual(len(set(names)), 4, names)
        self.assertTrue(all(n.startswith(("Download to print", "Open full size")) for n in names), names)
        self.assertIn("Download to print : the buses within Chatteris map, A4 PDF, 0.4 MB", names)
        mistake = re.search(r'<p class="mistake">(.*?)</p>', text).group(1)
        self.assertNotIn('class="btn', mistake)
        self.assertIn("Printing for someone else?", plain(text))
        self.assertEqual(len(re.findall(r'<p class="for">', text)), 2)
        dl = re.search(r"a\.dl \{([^}]*)\}", self.css).group(1)
        self.assertIn("background: var(--brand)", dl)

    def test_the_email_stands_beside_the_rebuild_button_until_the_worker_is_set(self):
        how = re.search(r'Rebuild this map</a>(.*?)</p>', self.p["chatteris/index.html"]).group(1)
        self.assertIn("mailto:info@busmaps.uk", how)

    # (9) Wording
    def test_checked_means_a_person_and_about_starts_with_who(self):
        for p, t in self.p.items():
            words = plain(t)
            for bad in ("checked so far", "towns checked", "Links checked on", "last checked on", "Checked, no map"):
                self.assertNotIn(bad, words, p)
        about = plain(self.p["about/index.html"])
        self.assertLess(about.index("Who is behind this"), about.index("Where the data comes from"))
        footer = re.search(r"<footer>(.*?)</footer>", self.p["about/index.html"], re.S).group(1)
        self.assertNotIn("NaPTAN", footer)
        self.assertNotIn("ODbL", footer)

    # Plan item 15
    def test_a_town_looked_at_again_says_so_under_the_warning(self):
        text = self.p["chatteris/index.html"]
        warn = text.index('<p class="warn">')
        again = text.find('<p class="again">')
        self.assertGreater(again, warn)
        self.assertEqual(text[text.index("</p>", warn) + 5:again].strip(), "")    # directly under it
        self.assertIn("Brought up to date on 8 December 2026: the buses in the latest bus data had not changed",
                      plain(text))
        self.assertNotIn('class="again"', self.p["leyburn/index.html"])          # a held rebuild says so itself

    def test_checked_again_tells_a_rebuild_from_a_skip(self):
        pub = {"drawnOn": "2026-12-04"}
        rebuilt = build_site.checked_again({"decision": "unchanged", "builtAt": "2026-12-08", "checkedAt": "2026-12-08"}, pub)
        skipped = build_site.checked_again({"decision": "publish", "builtAt": "2026-12-04", "checkedAt": "2026-12-08"}, pub)
        self.assertIn("gave the same maps", rebuilt)
        self.assertIn("had not changed", skipped)
        self.assertEqual(build_site.checked_again({"decision": "publish", "builtAt": "2026-12-04",
                                                   "checkedAt": "2026-12-04"}, pub), "")
        self.assertEqual(build_site.checked_again({"decision": "hold", "builtAt": "2026-12-08",
                                                   "checkedAt": "2026-12-08"}, pub), "")

    # The tenth change: alt text, the district of a shared name, and one logo
    def test_each_sheet_has_a_short_alt_that_points_to_its_table(self):
        alts = re.findall(r'<img src="[^"]*sheets[^"]*" [^>]*alt="([^"]*)"', self.p["chatteris/index.html"])
        self.assertEqual(alts, ["Map of the buses within Chatteris, each route in its own colour. Every bus on it is "
                                "in the bus services table below.",
                                "Diagram of the buses from Chatteris to nearby places. Every place it names is in the "
                                "places table below."])
        self.assertTrue(all(len(a) < 125 for a in alts))
        leyburn = re.findall(r'<img src="[^"]*sheets[^"]*" [^>]*alt="([^"]*)"', self.p["leyburn/index.html"])
        self.assertEqual(leyburn, ["Map of the buses within Leyburn, each route in its own colour.",
                                   "Diagram of the buses from Leyburn to nearby places."])

    def test_a_shared_name_carries_its_district(self):
        w = self.p["wootton-bedford/index.html"]
        self.assertIn("<h1>Where to find buses in Wootton, Bedford</h1>", w)
        self.assertIn('content="Where to find the buses of Wootton, Bedford', w)
        self.assertIn("<title>Wootton, Bedford buses | BusMaps.uk</title>", w)
        self.assertIn("<h1>Bus maps for Chatteris</h1>", self.p["chatteris/index.html"])

    def test_one_logo_image_whatever_the_colour_scheme(self):
        for p, t in self.p.items():
            head = re.search(r'<a class="logo"[^>]*>(.*?)</a>', t, re.S).group(1)
            self.assertEqual(len(re.findall(r"<img\b", head)), 1, p)
            self.assertIn('media="(prefers-color-scheme: dark)"', head, p)


class Embed(unittest.TestCase):
    """"Use these maps on your website" (13 December 2026): a snippet a reader pastes into their own page,
    which must name the sheet's FIXED address (no ?v=, so it follows each redraw), link the address the
    sheets' footer prints rather than wherever the site happens to be served, and carry the CC BY credit."""

    SHEETS = "https://sheets.example.invalid/"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, "site")
        cls.rc = build(cls.out, GITHUB_IO)
        cls.p = pages(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def snippets(self, text):
        return [html.unescape(s) for s in re.findall(r'<textarea class="code"[^>]*>(.*?)</textarea>', text, re.S)]

    def test_a_town_with_maps_offers_a_snippet_per_sheet_at_its_fixed_address(self):
        self.assertEqual(self.rc, 0)
        page = self.p["chatteris/index.html"]
        self.assertIn("<summary>Use these maps on your website</summary>", page)
        self.assertIn("link to them rather than copying them, because the maps redraw themselves", plain(page))
        got = self.snippets(page)
        self.assertEqual(len(got), 2)
        for side, s in zip(("internal", "external"), got):
            # no 1200-pixel file in this fixture, so the 2400-pixel preview, at its fixed address
            self.assertIn(f'<img src="{self.SHEETS}chatteris/{side}.jpg" width="2400" height="1697"', s)
            self.assertNotIn("?v=", s)
            # the printed address, even though this build's site is github.io
            self.assertIn('<a href="https://busmaps.uk/chatteris/">', s)
            self.assertNotIn("github.io", s)
            self.assertIn(f'a map by BusMaps.uk, <a href="{CC_BY}">CC BY 4.0</a>', s)
        self.assertIn(f'href="{self.SHEETS}chatteris/internal.pdf">{self.SHEETS}chatteris/internal.pdf</a>', page)
        self.assertIn(f'href="{self.SHEETS}chatteris/external.pdf">', page)
        self.assertIn("it will disappear from your page too, and the link will explain why", plain(page))

    def test_a_town_without_maps_offers_nothing_to_embed(self):
        self.assertNotIn("Use these maps on your website", self.p["beaconsfield/index.html"])
        self.assertNotIn("Use these maps on your website", self.p["wootton-bedford/index.html"])

    def test_the_phone_sized_picture_is_the_one_embedded_where_the_store_has_it(self):
        base = "https://sheets.busmaps.uk/soham/"
        files = {f: base + f for f in ("internal.jpg", "external.jpg", "internal-1200.jpg", "external-1200.jpg",
                                       "internal.pdf", "external.pdf")}
        got = self.snippets(build_site.embed_html({"slug": "soham"}, files, "Soham"))
        self.assertIn(f'<img src="{base}internal-1200.jpg" width="1200" height="848"', got[0])
        self.assertIn('alt="Bus map: Buses from Soham to nearby places"', got[1])

    def test_a_near_copy_embeds_its_keepers_sheets_and_links_its_own_page(self):
        files = {f: "https://sheets.busmaps.uk/keeper/" + f for f in ("internal.jpg", "external.jpg")}
        s = self.snippets(build_site.embed_html({"slug": "copy"}, files, "Keeper"))[0]
        self.assertIn('src="https://sheets.busmaps.uk/keeper/internal.jpg"', s)
        self.assertIn('<a href="https://busmaps.uk/copy/">', s)

    def test_a_local_folder_build_has_no_fixed_address_so_shows_nothing(self):
        self.assertEqual(build_site.embed_html({"slug": "soham"}, {"internal.jpg": "internal.jpg"}, "Soham"), "")


class StoryPage(unittest.TestCase):
    """Plan item 9 (C17): the story page, with the text Peter gave on 9 December 2026, and the feedback
    period that data/feedback.json switches. The facts are written out here, not imported, so a change to
    the builder cannot quietly change what the page says about the person who runs the site."""

    FORM = "https://forms.example.invalid/f/abc"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dirs = {}
        for name, fb in {
            "off": None,
            "open": {"formUrl": cls.FORM, "townField": "entry.42", "opens": "2026-12-01", "closes": "2027-03-01",
                     "heard": [{"theme": "Bigger print on the key", "outcome": "program"}]},
            "closed": {"formUrl": cls.FORM, "opens": "2026-11-01", "closes": "2026-12-03", "heard": []},
            "early": {"formUrl": cls.FORM, "opens": "2027-01-01", "closes": "2027-03-01", "heard": []},
            "noform": {"formUrl": "", "opens": "2026-12-01", "closes": "2027-03-01", "heard": []},
        }.items():
            data = os.path.join(cls.tmp.name, "data-" + name)
            shutil.copytree(os.path.join(ROOT, "site", "data"), data)
            if fb is not None:
                with open(os.path.join(data, "feedback.json"), "w", encoding="utf-8") as fh:
                    json.dump(fb, fh)
            out = os.path.join(cls.tmp.name, name)
            assert build(out, BUSMAPS, "--data", data) == 0
            cls.dirs[name] = pages(out)
        cls.sitemap = files(os.path.join(cls.tmp.name, "off"))["sitemap.xml"].decode("utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def story(self, name="off"):
        return self.dirs[name]["about/story/index.html"]

    def test_the_story_is_written_with_peters_four_facts_and_no_marker(self):
        self.assertIn("about/story/index.html", self.dirs["off"])
        text = plain(self.story())
        for fact in ("a course in Kidsgrove in the early 1960s", "a member of the u3a in St Ives, Cambridgeshire",
                     "mid 2026", "All of the program that draws these maps was written by an AI",
                     "I drew maps for twelve towns with it and checked them by hand, several of them with people who live there"):
            self.assertIn(fact, text)
        self.assertNotIn("[[PETER", self.story())
        self.assertNotIn("Almost all", text)

    def test_about_links_the_story_and_the_sitemap_lists_it(self):
        self.assertIn('href="story/index.html"', self.dirs["off"]["about/index.html"])
        self.assertIn(BUSMAPS + "about/story/", self.sitemap)

    def test_while_there_is_no_form_nothing_asks_for_feedback(self):
        for name in ("off", "noform", "early"):
            for path, text in self.dirs[name].items():
                self.assertNotIn('class="ask"', text, (name, path))
            self.assertNotIn("Feedback</h2>", self.story(name), name)

    def test_an_open_window_puts_the_panel_on_the_home_and_town_pages_with_the_town_filled_in(self):
        p = self.dirs["open"]
        self.assertIn("Tell us what you think, until 1 March 2027", section(p["index.html"], "ask"))
        town = section(p["chatteris/index.html"], "ask")
        self.assertIn(html.escape(self.FORM + "?entry.42=Chatteris"), town)
        none = section(p["beaconsfield/index.html"], "ask")       # a town without a map has the panel too
        self.assertIn(html.escape(self.FORM + "?entry.42=Beaconsfield"), none)
        self.assertIn("how it works for you", none)
        self.assertNotIn("how the maps work", none)
        self.assertIn("Until 1 March 2027", self.story("open"))
        self.assertIn("Bigger print on the key", self.story("open"))

    def test_a_closed_window_takes_the_panels_off_and_keeps_what_you_told_us(self):
        p = self.dirs["closed"]
        for path, text in p.items():
            self.assertNotIn('class="ask"', text, path)
        self.assertIn("That period has ended", self.story("closed"))

    def test_privacy_describes_the_form_only_once_the_window_has_opened(self):
        for name in ("off", "noform", "early"):
            self.assertNotIn('id="feedback"', self.dirs[name]["privacy/index.html"], name)
        for name in ("open", "closed"):
            text = plain(self.dirs[name]["privacy/index.html"])
            self.assertIn("I delete the answers six months after the form closes", text, name)
        # the section is new on the day the window opens, so the page's date follows it
        self.assertEqual(build_site.privacy_date({"opens": "2027-01-04"}, "open"), "2027-01-04")
        self.assertEqual(build_site.privacy_date({}, ""), build_site.PRIVACY_CHANGED)

    def test_the_window_is_judged_on_the_last_run_not_the_clock(self):
        # the fixture's last run is 4 December 2026: a window opening in January is not yet open, whatever today is
        self.assertEqual(build_site.feedback_state({"formUrl": "x", "opens": "2027-01-01", "closes": "2027-03-01"}, "2026-12-04"), "")
        self.assertEqual(build_site.feedback_state({"formUrl": "x", "opens": "2026-12-04", "closes": "2026-12-04"}, "2026-12-04"), "open")
        self.assertEqual(build_site.feedback_state({"formUrl": "x", "opens": "2026-12-01", "closes": "2026-12-03"}, "2026-12-04"), "closed")


class CheckLinks(unittest.TestCase):
    """site/check_links.py (plan item 14, change 2): dead is a 404 or 410 or a host that is gone;
    anything else keeps the link."""

    def setUp(self):
        import check_links
        self.cl = check_links

    def test_only_404_410_and_no_such_host_are_dead(self):
        import socket
        import urllib.error
        e = lambda code: urllib.error.HTTPError("https://x.invalid/", code, "", {}, None)
        self.assertEqual([self.cl.verdict(e(c)) for c in (404, 410, 403, 429, 500, 503)],
                         ["dead", "dead", None, None, None, None])
        self.assertEqual(self.cl.verdict(urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))), "dead")
        self.assertIsNone(self.cl.verdict(urllib.error.URLError(TimeoutError("timed out"))))
        self.assertIsNone(self.cl.verdict(None))

    def test_every_address_once(self):
        d = {"rows": [{"networkMap": {"url": "https://a/1"}, "townMaps": {"url": "https://a/1"}, "landingPage": "https://a/2",
                       "alsoPublished": [{"url": "https://b/3"}]}, {"networkMap": {}, "townMaps": {}, "landingPage": "https://a/2"}]}
        self.assertEqual(self.cl.urls_of(d), ["https://a/1", "https://a/2", "https://b/3"])

    def test_against_a_local_server(self):
        import http.server
        import threading

        class H(http.server.BaseHTTPRequestHandler):
            def answer(self):
                code = {"/ok": 200, "/gone": 404, "/robots-no": 403, "/no-head": 200}.get(self.path, 500)
                if self.path == "/no-head" and self.command == "HEAD":
                    code = 405
                self.send_response(code)
                self.send_header("Content-Length", "0")
                self.end_headers()
            do_HEAD = do_GET = answer

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            got = self.cl.check([base + p for p in ("/ok", "/gone", "/robots-no", "/no-head")], timeout=10, workers=2)
        finally:
            srv.shutdown()
        self.assertEqual(got["dead"], {base + "/gone": "404"})
        self.assertEqual(got["kept"], {base + "/robots-no": "403"})
        self.assertEqual(got["ok"], 2)


if __name__ == "__main__":
    unittest.main()
