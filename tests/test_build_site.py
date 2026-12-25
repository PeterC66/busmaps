"""site/build_site.py over the four-town fixture in tests/fixtures/site.

What it holds the builder to: the site readiness review of 4 December 2026 (buses-data
`Development Docs/site-readiness-review_2026-12-04.md`, fixed in busmaps 1c7e7e6) -- M-01 noindex
while the site is on github.io, L-01 the ODbL on landmarks.json, L-02 the OGL statements, L-03 no
MIT claim for the engine or the data -- and the module's own promise that two builds of one state
give the same bytes. The statements and licence addresses are written out here, not imported, so a
change to the builder cannot quietly change what the test expects.
"""
import contextlib
import csv
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "site")
sys.path.insert(0, os.path.join(ROOT, "site"))
import build_site  # noqa: E402
import check_site_url  # noqa: E402
import preview  # noqa: E402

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


def build(out, site_url, *extra, token=None, state=None):
    argv = [*extra, "--state", state or os.path.join(FIX, "state"), "--towns", os.path.join(FIX, "towns.csv"),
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


def pages(out, moved=False):
    """The site's pages; with `moved`, the old addresses' instead, which send the reader on (P-01, P-02)."""
    got = {p: b.decode("utf-8") for p, b in files(out).items() if p.endswith(".html")}
    return {p: t for p, t in got.items() if ('http-equiv="refresh"' in t) == moved}


def node(js):
    """What `js` prints, run by Node: the page's own search code (site/assets/search.js) is tested as it is served."""
    try:
        r = subprocess.run(["node", "-e", "const BM=require(process.argv[1]);process.stdout.write(JSON.stringify(" + js + "))",
                            os.path.join(ROOT, "site", "assets", "search.js")], capture_output=True, encoding="utf-8", timeout=60)
    except FileNotFoundError:
        raise AssertionError("node is not on the PATH, and this test needs it to run the page's own search code") from None
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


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
        got = {**pages(self.gh), **pages(self.gh, moved=True)}
        self.assertGreaterEqual(len(got), 9)
        self.assertEqual(sorted(p for p, t in got.items() if NOINDEX not in t), [])

    def test_busmaps_uk_only_404_is_noindex(self):
        got = pages(self.uk)
        self.assertEqual(sorted(p for p, t in got.items() if NOINDEX in t), ["404.html"])
        self.assertEqual([p for p, t in pages(self.uk, moved=True).items() if "noindex" in t], [])

    def test_a_page_with_neither_a_map_nor_buses_is_noindex_follow_and_off_the_sitemap(self):
        """M-03: in the fixture both towns without a map were built before their buses were recorded."""
        got, thin = pages(self.uk), ["beaconsfield/index.html", "wootton-bedford/index.html"]
        self.assertEqual(sorted(p for p, t in got.items() if '<meta name="robots" content="noindex, follow">' in t), thin)
        listed = files(self.uk)["sitemap.xml"].decode("utf-8")
        for t in ("beaconsfield", "wootton-bedford"):
            self.assertNotIn(BUSMAPS + t + "/", listed)
            self.assertIn(BUSMAPS + t + "/", files(self.uk)["towns.json"].decode("utf-8"))
            self.assertIn(t + "/index.html", got["towns/index.html"])
        self.assertIn(BUSMAPS + "chatteris/", listed)
        for gh in thin:
            self.assertIn(NOINDEX, pages(self.gh)[gh])
        st = {"kind": "RED", "buses": [{"route": "1", "operator": "A", "days": "Daily"}]}
        self.assertFalse(build_site.thin({"drawn": False, "state": st}))
        self.assertTrue(build_site.thin({"drawn": False, "state": dict(st, kind="other")}))      # not listed for that kind

    def test_every_old_address_sends_the_reader_on(self):
        """P-01, P-02: the sheets printed before this site say /m/<name>, and one QR code /m/<name>/services."""
        old = pages(self.uk, moved=True)
        with open(os.path.join(ROOT, "site", "data", "old-addresses.json"), encoding="utf-8") as fh:
            listed = json.load(fh)
        self.assertEqual(len(old), 2 * len(listed["maps"]) + len(listed["pages"]))
        for slug in ("st-ives", "ramsey", "st-neots-east", "the-shelfords", "ely-co-op"):
            self.assertIn(f"m/{slug}/index.html", old)
        def to(p):
            t = old[p]
            url = re.search(r'http-equiv="refresh" content="0; url=([^"]*)"', t).group(1)
            self.assertIn(f'<a href="{url}">', t, p)             # for a browser that does not follow it
            self.assertIn(f'<link rel="canonical" href="{url.split("#")[0]}">', t, p)
            return url
        self.assertEqual(to("m/chatteris/index.html"), BUSMAPS + "chatteris/")
        self.assertEqual(to("m/chatteris/services/index.html"), BUSMAPS + "chatteris/#services")
        self.assertIn('id="services"', pages(self.uk)["chatteris/index.html"])
        self.assertEqual(to("m/beaconsfield-waitrose/index.html"), BUSMAPS + "beaconsfield/")
        self.assertEqual(to("m/beaconsfield/services/index.html"), BUSMAPS + "beaconsfield/")    # no list on that page
        self.assertEqual(to("m/march/index.html"), BUSMAPS + "towns/")       # no page yet
        self.assertEqual(to("faq.html"), BUSMAPS + "about/")
        real = pages(self.uk)
        for p in old:
            path, _, frag = to(p)[len(BUSMAPS):].partition("#")
            self.assertIn(path + "index.html", real, p)
            if frag:
                self.assertIn(f'id="{frag}"', real[path + "index.html"], p)

    def test_the_old_addresses_name_towns_in_the_town_list(self):
        import csv
        with open(os.path.join(ROOT, "site", "data", "old-addresses.json"), encoding="utf-8") as fh:
            named = set(json.load(fh)["maps"].values())
        with open(os.path.join(ROOT, "towns", "town-count_2026-11-27.csv"), encoding="utf-8", newline="") as fh:
            self.assertEqual(sorted(named - {r["name"] for r in csv.DictReader(fh)}), [])

    def test_no_town_may_take_an_address_of_the_site_itself(self):
        src = os.path.join(self.tmp.name, "taken")
        shutil.copytree(os.path.join(FIX, "state"), os.path.join(src, "state"))
        p = os.path.join(src, "state", "fingerprints.json")
        with open(p, encoding="utf-8") as fh:
            st = json.load(fh)
        st["towns"]["Maps"] = st["towns"]["Beaconsfield"]
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        self.assertNotEqual(build(os.path.join(src, "out"), BUSMAPS, state=os.path.join(src, "state")), 0)

    def test_the_data_files_carry_their_schema_and_llms_txt_states_it(self):
        """U-09: an unversioned shape cannot be changed without breaking whoever reads it."""
        got = files(self.uk)
        docs = {p: json.loads(got[p].decode("utf-8")) for p in ("chatteris/services.json", "towns.json")}
        self.assertEqual([d.get("schema") for d in docs.values()], [1, 1])
        said = got["llms.txt"].decode("utf-8")
        self.assertIn("schema 1", said)
        for d in docs.values():
            for k in [*d, *(d.get("services") or d["towns"])[0]]:
                if k != "about":
                    self.assertIn(f"`{k}`", said)
        self.assertIn("`days` is a display string", said)
        self.assertIn("`days` is a display string", docs["chatteris/services.json"]["about"])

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
            self.assertNotIn("We may find", words, p)                     # said once, on About (SC-07)
            self.assertNotIn("Last updated", words, p)
            lead, looked, links, wrong = (text.find(x) for x in ('<p class="lead">', "The program last looked on 4 December 2026.",
                                                                 '<ul class="links">', "Found something wrong?"))
            self.assertTrue(0 < lead < looked < links < wrong, p)
            self.assertIn("https://bustimes.org/search?q=", text[links:wrong], p)
        self.assertIn("I hope to find ways to draw more of these towns in future", plain(self.p["about/index.html"]))

    def test_each_reason_is_a_sentence_in_the_first_paragraph(self):
        for kind, why in build_site.NOT_DRAWN.items():
            self.assertRegex(why, r"^[A-Z].*\.$", kind)
            text = build_site.refused_page({"name": "Beaconsfield", "slug": "b", "ltas": [], "at": None, "state": {"kind": kind}},
                                           build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y")
            lead = html.unescape(re.search(r'<p class="lead">(.*?)</p>', text).group(1))
            self.assertTrue(lead.endswith(" " + why), kind)
            for bad in ("did not finish", "a person to look", "needs a person", "waiting for"):
                self.assertNotIn(bad, lead, kind)

    def test_a_page_without_a_map_names_the_maps_near_it_and_the_maps_it_is_on(self):
        """SC-06: Fordham is on Soham's maps and eight miles from others, and its page said neither."""
        def town(name, at, drawn=True, **st):
            return {"name": name, "slug": name.lower(), "at": at, "drawn": drawn, "ltas": [], "state": st}
        soham = town("Soham", (52.334, 0.337), published={"places": [{"routes": ["12"], "places": ["Fordham", "Newmarket"]}]})
        ely, march = town("Ely", (52.399, 0.262)), town("March", (52.551, 0.088))
        far = town("Colne", (51.9, 0.9), published={"places": [{"routes": ["1"], "places": ["Fordham"]}]})     # another Fordham
        fordham = town("Fordham", (52.309, 0.391), drawn=False, kind="RED")
        towns = [soham, ely, march, far, fordham]
        build_site.point_nearby(towns, build_site.reverse_places(towns))
        text = build_site.refused_page(fordham, build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y")
        near = re.search(r'<p class="near">(.*?)</p>', text).group(1)
        self.assertEqual(plain(near).replace(" ,", ",").split(), "Fordham is on the Soham maps. Other BusMaps.uk maps nearby: Ely (8 miles).".split())
        self.assertIn('href="../soham/index.html"', near)
        self.assertLess(text.index('<p class="near">'), text.index('<ul class="links">'))

    def test_a_long_places_table_is_folded_on_a_page_without_a_map(self):
        def page_of(n):
            return build_site.refused_page(
                {"name": "A", "slug": "a", "ltas": [], "at": None, "state": {
                    "kind": "RED", "buses": [{"route": "1", "operator": "O", "days": "Daily"}],
                    "busPlaces": [{"routes": ["1"], "places": [f"P{i}" for i in range(n)]}]}},
                build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y")
        self.assertIn(f"<summary>Show all {build_site.FOLD_PLACES + 1} places</summary>", page_of(build_site.FOLD_PLACES + 1))
        self.assertNotIn("<summary>", page_of(build_site.FOLD_PLACES))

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
            why, links, at = text.find('<p class="lead">'), text.find('<ul class="links">'), text.find(title)
            self.assertTrue(0 < why < links < at, kind)
            self.assertNotIn("did not finish", text, kind)
            self.assertIn("<h1>Buses in Beaconsfield</h1>", text, kind)
            self.assertIn("Its buses are listed below. ", text, kind)
            self.assertIn("For other maps and times, see:", text, kind)
            self.assertIn('content="The buses of Beaconsfield, with the days each one runs and who runs it."', text, kind)
            words = plain(text[at:])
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
        for kind in ("centre", "other", "withdrawn", "numbers", "services", "a kind not yet known"):
            text = page_of(kind, buses=buses)
            self.assertNotIn(title, text, kind)
            self.assertIn('<ul class="links">', text, kind)
            self.assertIn("<h1>Where to find buses in Beaconsfield</h1>", text, kind)      # links only
            self.assertIn("<p>These show its buses:</p>", text, kind)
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
            why, services, reach = (text.find(x) for x in ('<p class="lead">', '<h2 id="services">', '<h2 id="places">'))
            self.assertTrue(0 < why < services < reach, kind)
            self.assertIn("<h1>Buses in Aby and Bby</h1>", text)
            self.assertIn("Its buses and the places they reach are listed below. ", text)
            self.assertIn('content="The buses of Aby and Bby: where each one goes, the days it runs and the places you can reach."', text)
            self.assertIn('<td role="cell">Cambridge – Aby and Bby – Sawston</td>', text)
            self.assertIn('<td role="cell">Saffron Walden</td>', text)            # the town's own name is left off the front
            self.assertIn('<td role="cell">See the bus company</td>', text)          # a loop, whose ends could not be told
            self.assertIn("For its times, the bus company", plain(text))
            rows = re.findall(r"<tr>.*?</tr>", text[reach:])[1:]
            self.assertEqual([re.sub(r"\s+", " ", plain(r)).strip() for r in rows],
                             ["Nineby 9", "Saffron Walden a few journeys a week 132", "Sawston 7 132"])
        for kind in ("centre", "other", "withdrawn"):
            self.assertNotIn('<h2 id="places">', page_of(kind), kind)

    def test_a_no_map_page_says_not_yet_except_where_a_map_exists_or_did(self):
        """Peter, 16 December 2026: "not yet" on a town never mapped; and the same report line as a town with
        maps. That a map may come one day is said on About, not on every page (SC-07)."""
        def page_of(kind, **st):
            return plain(build_site.refused_page(
                {"name": "Beaconsfield", "slug": "beaconsfield", "ltas": [], "at": None,
                 "state": {"kind": kind, "checkedAt": "2026-12-16", **st}},
                build_site.Authorities(os.path.join(ROOT, "site", "data")), "x/y"))
        for kind in ("numbers", "services", "roadbox"):          # engine 1.2.16: a refusal, not a stopped build
            self.assertNotIn("The program stopped", page_of(kind), kind)
            self.assertIn(kind, build_site.HELD)
        for kind in ("RED", "census", "T6", "sanity", "colours", "centre", "other", "numbers", "services", "roadbox"):
            words = page_of(kind)
            self.assertIn("There is not yet a BusMaps.uk map of Beaconsfield.", words, kind)
        for kind in ("S5", "withdrawn"):
            words = page_of(kind)
            self.assertIn("There is no BusMaps.uk map of Beaconsfield at the moment.", words, kind)
            self.assertNotIn("not yet", words, kind)
        ending = page_of("census", datedEnd=["631 (Carousel Buses) ends 20261218"])
        self.assertIn("The bus data lists route 631 (Carousel Buses) only until 18 December 2026, so a map drawn now", ending)
        self.assertIn("The program tries again when the bus data changes.", ending)
        self.assertRegex(ending, r"Found something wrong\?\s+Report a mistake\s+or email\s+info@busmaps\.uk\s*\.")

    def test_a_held_rebuild_says_why_in_plain_words(self):
        """U-04: the page printed the gate's own words, brackets and all."""
        because = build_site.held_because
        self.assertEqual(because({"why": "routes fell from 9 to 3 (lost 12, 14)", "kind": "S5"}),
                         "the new ones had only 3 bus routes, where these have 9")
        self.assertEqual(because({"why": "4 of its 5 routes are gone (lost 1, 2, 3, 4; new 6, 7, 8, 9)", "kind": "S5"}),
                         "4 of the 5 bus routes on these were not on the new ones")
        self.assertEqual(because({"why": "the PDF check of external.pdf: 2 pages", "kind": "S5"}), "the file for printing did not match the map")
        self.assertIn("colours of buses you may already know", because({"why": "colours changed without an edit: 5", "kind": "S5"}))
        self.assertIn("so many bus routes", because({"why": "newly stops RED", "kind": "RED"}))
        self.assertEqual(because({"why": "something new"}), "they differed a lot from these")
        for path, st in (("leyburn/index.html", None),):
            note = plain(re.search(r'<p class="note">(.*?)</p>', self.p[path]).group(1))
            self.assertRegex(note, r"^The program tried to redraw these maps on \d+ \w+ 2026, but .*A person has not looked at this, so these are still the maps from before\.")

    def test_days_a_reader_can_check(self):
        """SC-09: six days with a gap name the day that is missing; a bus whose days the data does not tell says until when."""
        self.assertEqual(build_site.days_text("Mon, Tue, Wed, Fri, Sat, Sun"), "Every day except Thursday")
        self.assertEqual(build_site.days_text("Mon-Sat"), "Mon to Sat (no Sunday)")
        self.assertEqual(build_site.days_text("until 18 December 2026"), "In the bus data until 18 December 2026")

    def test_another_councils_map_is_offered_only_where_it_covers(self):
        """SC-08: Derby and Leicester were given Nottinghamshire's map, whose label did not say so."""
        auth = build_site.Authorities(os.path.join(ROOT, "site", "data"))
        em, yk = "East Midlands Combined Authority", "York and North Yorkshire Combined Authority"
        def other(lta, districts=None):
            return [re.sub("<[^>]+>", "", i) for i in build_site.authority_items(auth, [lta], districts) if "bus map" in i and lta not in i]
        self.assertEqual(other(em, ["Derby"]), [])
        self.assertEqual(other(em, ["Nottingham"]), [])
        self.assertEqual(len(other(em, ["Mansfield"])), 1)
        self.assertTrue(other(em, ["Mansfield"])[0].endswith(": Nottinghamshire bus map"))
        self.assertEqual(other(yk, ["North Yorkshire"]), [])
        self.assertEqual(len(other(yk, ["York"])), 1)
        self.assertEqual(len(other(em)), 1)                           # the directory page lists them all
        import csv
        with open(os.path.join(ROOT, "towns", "town-count_2026-11-27.csv"), encoding="utf-8", newline="") as fh:
            known = {d for r in csv.DictReader(fh) for d in r["district"].split(" / ")}
        for row in auth.rows.values():
            for o in row.get("alsoPublished") or []:
                self.assertTrue(o["districts"] and set(o["districts"]) <= known, o)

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
        self.assertNotIn("checked by hand", words)
        self.assertEqual(words.count("Each council\u2019s pages were last read on 11 September 2026 (the last of them on 28 September 2026)."), 1)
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

    def test_each_a_to_z_row_has_a_role_so_its_label_is_read(self):
        # axe, 21 December 2026: a label on a plain paragraph may not be read out.
        for page, label in (("towns/index.html", "Towns, A to Z"), ("directory/index.html", "Councils, A to Z")):
            self.assertIn(f'<p class="letters" role="group" aria-label="{label}">', self.p[page])

    def test_the_directory_leads_with_where_to_look_and_says_start_typing(self):
        words = plain(self.p["directory/index.html"])
        self.assertIn("Where a town has no map here, its council's website is the next place to look. Here is what", words)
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
        self.assertIn(f"<summary>BusMaps.uk maps here: {n + 1} towns</summary>", many)
        self.assertEqual(many.count('index.html">M'), n + 1)    # every town still linked, inside the fold
        self.assertNotIn("Undrawn", many)

    # (3) The home page
    def test_the_home_page_shows_one_real_sheet_and_counts_the_maps(self):
        home = self.p["index.html"]
        fig = re.search(r'<figure class="sample">(.*?)</figure>', home, re.S)
        self.assertIsNotNone(fig, "no sample sheet on the home page")
        self.assertRegex(fig.group(1), r'src="https://sheets\.example\.invalid/chatteris/internal\.jpg\?v=2026-12-04-[0-9a-f]{12}"')
        self.assertIn("buses within Chatteris", plain(fig.group(1)))
        self.assertIn("Maps are ready for 2 towns so far, of the 4 with a page.", plain(home))
        self.assertLess(home.index('<figure class="sample">'), home.index('<figure id="tm"'))

    # SC-11 to SC-14, SC-19, SC-20
    def test_the_home_page_says_who_runs_it_and_how_far_to_rely_on_it(self):
        home = self.p["index.html"]
        words = " ".join(plain(home).split())
        self.assertIn("Run by one volunteer. A program draws every map from published bus data and no person checks it, "
                      "so check before you travel. About this site", words)
        self.assertIn("for each town the program can draw", words)        # about four towns in ten
        self.assertLess(home.index('class="who"'), home.index('id="q"'))
        self.assertIn('loading="lazy"', re.search(r'<figure class="sample">(.*?)</figure>', home, re.S).group(1))
        pictures = home[home.index('<div class="pictures">'):]
        self.assertLess(pictures.index('id="tm"'), pictures.index("</div>\n</div>"))   # the map in the sample's column

    # Plan item 25: what a reader is told about a mistake, and what the report Worker reads in towns.json
    def test_a_reader_is_told_whom_to_tell_and_how_a_report_is_removed(self):
        for p in ("index.html", "chatteris/index.html"):
            self.assertNotIn("published data, and missing", self.p[p])
        how = self.p["chatteris/index.html"].split("<h3>Fixing a mistake</h3>")[1]
        self.assertIn("If a bus is wrong, tell the bus company or the council; my maps redraw themselves from the bus companies' data.", how)
        self.assertIn("with its link and I will delete the whole report.", self.p["privacy/index.html"])
        self.assertIn("tell the bus company or the council", build_site.feedback_panel({"formUrl": "https://f.invalid/", "closes": "2027-03-31"}))

    def test_towns_json_gives_each_council_its_live_bus_page(self):
        class Auth:
            rows = {"A": {"landingPage": "https://a.invalid/"}, "B": {"landingPage": "https://b.invalid/"}}
        with mock.patch.object(build_site, "LINKS", {"dead": {"https://b.invalid/": 404}}):
            self.assertEqual(build_site.council_pages(Auth(), ["A", "B"]), [{"name": "A", "page": "https://a.invalid/"}])
        towns = {t["name"]: t for t in json.loads(files(self.out)["towns.json"])["towns"]}
        self.assertEqual([c["name"] for c in towns["Chatteris"]["councils"]], ["Cambridgeshire and Peterborough Combined Authority"])
        self.assertTrue(towns["Chatteris"]["councils"][0]["page"].startswith("https://"))
        for name, t in towns.items():
            page = self.p[t["page"].split("/")[-2] + "/index.html"]
            self.assertEqual(t["busList"], '<section class="svc">' in page or 'class="svc' in page, name)

    def test_a_town_by_the_border_says_the_streets_stop_there(self):
        with open(os.path.join(ROOT, "site", "data", "border-towns.json"), encoding="utf-8") as fh:
            border = json.load(fh)
        with open(os.path.join(ROOT, "towns", "town-count_2026-11-27.csv"), encoding="utf-8") as fh:
            listed = {r["name"] for r in csv.DictReader(fh)}
        self.assertEqual([n for c in ("Wales", "Scotland") for n in border[c] if n not in listed], [])
        with mock.patch.object(build_site, "BORDER", border):
            self.assertIn("Chester is close to the Welsh border. The street data I use covers England only, so the maps may "
                          "show no streets in Wales.", build_site.border_note("Chester", "Chester"))
            self.assertIn("the Scottish border", build_site.border_note("Berwick-upon-Tweed", "Berwick-upon-Tweed"))
            self.assertEqual(build_site.border_note("Chatteris", "Chatteris"), "")

    def test_the_site_speaks_as_one_person_in_plain_words(self):
        """SC-12, SC-14. The story's "What those maps taught us" is Peter's own sentence, of him and the people he
        worked with, so that page is read for "we" alone."""
        for p, text in self.p.items():
            words = html.unescape(plain(re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S)))
            self.assertIsNone(re.search(r"\b([Ww]e|[Ww]e'\w+|[Oo]urs?)\b(?! local town)", words), p)
            for jargon in ("ocal transport authorit", "next scheduled run", "every bus in the open data"):
                self.assertNotIn(jargon, words, p)
        # some sentences are on no page these towns make, so the generator's own text is read too
        with open(os.path.join(ROOT, "site", "build_site.py"), encoding="utf-8") as fh:
            self.assertEqual(re.findall(r"\b[Ww]e (?:know|could|can|can't|try|read|are|asked|ever)\b|\b[Ww]e'\w+", fh.read()), [])
        warn = re.search(r'<p class="warn">(.*?)</p>', self.p["chatteris/index.html"]).group(1)
        self.assertIn("Check times on bustimes.org or with the bus company before you travel.", plain(warn).replace("  ", " "))
        self.assertIn('href="https://bustimes.org/search?q=Chatteris"', warn)

    # SC-18
    def test_a_screen_reader_hears_a_count_after_a_pause_not_the_whole_list(self):
        for p in ("index.html", "towns/index.html", "towns/b/index.html", "directory/index.html"):
            self.assertNotIn("aria-live", self.p[p], p)
            self.assertNotIn("aria-describedby", self.p[p], p)
            self.assertIn('class="vh" role="status"></p>', self.p[p], p)
        def said(typed):
            return node(f"BM.said(BM.answer({json.dumps(typed)},{self.TOWNS},[['Fordham',[6],[]]],20))")
        self.assertEqual(said("york"), "3 towns found.")
        self.assertEqual(said("soham"), "1 town found.")
        self.assertEqual(said("fordham"), "1 place found on or near the maps.")
        self.assertEqual(said("Nothampton"), "No town found. 1 similar name listed.")
        self.assertEqual(said("zzzzzz"), "No town found.")
        self.assertIn("not its postcode", said("PE27 5AB"))
        # only the last of a burst of typing is put in the status line
        self.assertEqual(node("(()=>{const e={},real=setTimeout;let last=null;globalThis.setTimeout=f=>{last=f;return 1};"
                              "globalThis.clearTimeout=()=>{last=null};const s=BM.sayer(e);s('one');s('two');"
                              "const before=e.textContent;last();globalThis.setTimeout=real;return [before,e.textContent]})()"),
                         ["", "two"])

    def test_the_services_table_keeps_its_roles_on_a_phone(self):
        svc = section(self.p["chatteris/index.html"], "svc")
        for tag, role in (("table", "table"), ("thead", "rowgroup"), ("tbody", "rowgroup"), ("tr", "row"), ("td", "cell")):
            opened = re.findall(rf"<{tag}\b[^>]*>", svc)
            self.assertTrue(opened, tag)
            self.assertTrue(all(o.count(f'role="{role}"') == 1 for o in opened), tag)
        self.assertTrue(all('role="rowheader"' in o or 'role="columnheader"' in o for o in re.findall(r"<th\b[^>]*>", svc)))

    # SC-16
    def test_towns_near_me_names_a_town_with_a_map_when_few_of_the_five_have_one(self):
        def near(drawn, step=0.05):
            P = [{"n": f"T{i}", "d": int(i in drawn), "lat": 52 + i * step, "lon": 0} for i in range(9)]
            g = node(f"(()=>{{const g=BM.nearby({json.dumps(P)},52,0);return [g.five.map(o=>o.p.n),g.more&&g.more.p.n]}})()")
            self.assertEqual(g[0], ["T0", "T1", "T2", "T3", "T4"])
            return g[1]
        self.assertEqual(near({6, 7}), "T6")
        self.assertEqual(near({0, 1, 6}), "T6")
        self.assertIsNone(near({0, 1, 2, 6}))                 # three of the five is enough
        self.assertIsNone(near({6}, step=0.2))               # 83 miles off is not near
        self.assertIsNone(near(set()))

    # (4) A town not found
    def test_the_search_ignores_apostrophes_and_reads_saint_as_st(self):
        cases = [["Kings Lynn", "King's Lynn"], ["Bishops Stortford", "Bishop’s Stortford"],
                 ["Saint Neots", "St Neots"], ["st. ives", "St Ives"]]
        self.assertEqual(node(json.dumps(cases) + ".map(c=>BM.norm(c[0])===BM.norm(c[1]))"), [True] * len(cases))

    TOWNS = ("[['Northampton','n',0,0,0],['Norwich','w',1,0,0],['Goole','g',0,0,0,'East Riding of Yorkshire'],['York','y',0,0,0],"
             "['Yorkley','l',0,0,0],['Weston-super-Mare','s',0,0,0],['Soham','h',1,0,0],['Newport','p',0,0,0,'Isle of Wight']]")

    def names(self, typed, places="null", most=20):
        a = node(f"BM.answer({json.dumps(typed)},{self.TOWNS},{places},{most})")
        return [t[0] for t in a["towns"]], [t[0] for t in a["maybe"]], [p[0] for p in a["places"]], a

    def test_the_search_puts_the_town_itself_first(self):
        """SC-01: "York" was eighth of eight, behind towns whose district is East Riding of Yorkshire."""
        self.assertEqual(self.names("york")[0], ["York", "Yorkley", "Goole"])
        self.assertEqual(self.names("newport isle of")[0], ["Newport"])

    def test_the_search_forgives_one_slip_and_says_how_many_it_left_out(self):
        for typed in ("Nothampton", "northamtpon", "norhtampton"):
            self.assertEqual(self.names(typed)[1], ["Northampton"], typed)
        self.assertEqual(self.names("westonsupermare")[1], ["Weston-super-Mare"])
        self.assertEqual(self.names("yrok")[1], [])                  # four letters are too few to guess from
        got = self.names("nor", most=1)
        self.assertEqual((got[0], got[3]["total"]), (["Northampton"], 2))

    def test_the_search_finds_a_place_on_a_towns_maps_and_knows_a_postcode(self):
        """SC-02: a place with no page of its own, named on a town's maps, was "No town called"."""
        self.assertEqual(self.names("ford", "[['Fordham',[6],[]]]")[2], ["Fordham"])
        self.assertEqual(self.names("fo", "[['Fordham',[6],[]]]")[2], [])
        for typed in ("PE27 5AB", "pe27", "cb7 4"):
            self.assertTrue(self.names(typed)[3]["postcode"], typed)
        self.assertFalse(self.names("York")[3]["postcode"])
        js = files(self.out)["towns/places.js"].decode("utf-8")
        got = {r[0]: r for r in json.loads(js[js.index("=") + 1:].rstrip().rstrip(";"))}
        self.assertIn("Manea", got)
        index = files(self.out)["towns/index.js"].decode("utf-8")
        rows = json.loads(index[index.index("=") + 1:].rstrip().rstrip(";"))
        self.assertEqual(rows[got["Manea"][1][0]][:3], ["Chatteris", "chatteris", 1])
        self.assertIn(["Wootton", "wootton-bedford", 0, 52.096, -0.529, "Bedford"], rows)
        self.assertNotIn("Leyburn", got)                              # a town with a page is its own answer

    def test_the_town_index_is_not_in_the_page(self):
        """E-04: at 3,384 towns it was 191 kB, sent before anything else on the page."""
        home = self.p["index.html"]
        self.assertNotIn("leyburn", home)
        self.assertNotIn("towns/index.js", home)            # search.js adds it when a reader uses it
        for p in ("index.html", "towns/index.html", "towns/b/index.html"):
            t = self.p[p]
            self.assertLess(t.index('id="q"'), t.index("assets/search.js"), p)
            self.assertIn("assets/search.js", t, p)

    def test_a_town_not_found_states_the_rule_and_where_else_to_look(self):
        for p, up in (("index.html", ""), ("towns/b/index.html", "../../")):
            text = html.unescape(self.p[p])
            self.assertNotIn("has been checked yet", text)
            none = re.search(r'<template id="nohit">(.*?)</template>', text, re.S).group(1)
            for want in ("at least two regular bus routes", f'"{up}towns/index.html"', f'"{up}directory/index.html"', "mailto:info@busmaps.uk"):
                self.assertIn(want, none, p)

    # SC-05
    def test_the_a_to_z_has_a_page_a_letter(self):
        b = self.p["towns/b/index.html"]
        self.assertIn('<a href="../../beaconsfield/index.html">Beaconsfield</a>', b)
        self.assertNotIn("chatteris", b)
        self.assertIn('aria-current="page">B</a>', b)
        self.assertIn(BUSMAPS + "towns/b/", files(self.out)["sitemap.xml"].decode("utf-8"))
        one = self.p["towns/index.html"]
        self.assertIn('<a href="../towns/c/index.html">C</a>', one)
        self.assertIn("Wootton, Bedford</a>", self.p["towns/w/index.html"])
        many = [{"name": f"{c}town{i}", "slug": f"{c}{i}".lower(), "drawn": i % 2 == 0} for c in "ABC" for i in range(60)]
        got = build_site.az_pages(many)
        self.assertEqual(sorted(got), ["towns/", "towns/a/", "towns/b/", "towns/c/"])
        self.assertNotIn("Atown1<", got["towns/"])                    # past AZ_ONE_PAGE the first page is the letters
        self.assertEqual(got["towns/a/"].count('<li class="no">'), 30)     # what "Towns with maps only" hides
        self.assertIn("Atown1<", got["towns/a/"])

    # SC-03, SC-04: the map script's own guards, read from its text; the browser check is in site/README.md
    def test_the_home_map_counts_both_kinds_and_leaves_the_wheel_to_the_page(self):
        home = plain(self.p["index.html"])
        self.assertRegex(home, r"2 with maps\s+2 without")
        g = self.p["index.html"]
        self.assertLess(g.index('id="tm-yes"'), g.index('id="tm-no"'))          # drawn last, so on top
        self.assertNotRegex(g, r"<button[^>]* disabled")       # townmap.js sets aria-disabled and would never clear it
        with open(os.path.join(ROOT, "site", "assets", "townmap.js"), encoding="utf-8") as fh:
            js = fh.read()
        wheel = js[js.index('addEventListener("wheel"'):]
        self.assertLess(wheel.index("if (!(e.ctrlKey || e.metaKey || armed)) return;"), wheel.index("e.preventDefault()"))
        self.assertNotRegex(js, r"\.disabled\s*=")                           # A-10: a disabled button drops the keyboard's place

    # The critique's (c) rows, 25 December 2026
    def rule(self, selector):
        """The declarations of the one rule in site.css that starts a line with exactly this selector."""
        got = re.findall(r"^" + re.escape(selector) + r" \{([^}]*)\}", self.css, re.M)
        self.assertEqual(len(got), 1, selector)
        return dict(d.strip().split(": ", 1) for d in got[0].split(";") if ": " in d)

    def test_the_nav_the_letters_the_hits_and_the_map_buttons_are_a_finger_wide(self):
        """SC-23: 44 px each way. A hit is a 25.5 px line with its padding, 45.5 px."""
        for sel in ("nav a", ".letters a"):
            r = self.rule(sel)
            self.assertEqual((r["min-width"], r["min-height"], r["display"]), ("44px", "44px", "inline-flex"), sel)
        r = self.rule(".tm-zoom button")
        self.assertEqual((r["min-width"], r["height"]), ("44px", "44px"))
        r = self.rule("#hits li:not(.place, .none) > a")
        self.assertEqual((r["min-width"], r["display"]), ("44px", "inline-block"))
        self.assertGreaterEqual(17 * 1.5 + 2 * int(r["padding"].split("px")[0]), 44)

    def test_every_page_starts_with_a_link_past_the_header(self):
        """SC-24."""
        for p, t in self.p.items():
            body = t[t.index("<body>"):]
            self.assertEqual(re.search(r"<a [^>]*>", body).group(0), '<a class="skip" href="#main">', p)
            self.assertEqual(t.count(' id="main"'), 1, p)
            self.assertLess(body.index("</header>"), body.index('<main id="main">'), p)
        self.assertIn("top", self.rule(".skip:focus"))
        self.assertNotIn("display: none", self.css[self.css.index(".skip {"):self.css.index(".skip:focus")])

    def test_no_line_of_words_is_wider_than_66_characters(self):
        """SC-25: 72ch was about 93 characters a line."""
        self.assertIn("--measure: 66ch;", self.css)
        self.assertEqual([w for w in re.findall(r"max-width: (\d+)ch", self.css) if int(w) > 66], [])
        for sel in ("p", ".printing", ".ask", "details.how"):
            self.assertEqual(self.rule(sel)["max-width"], "var(--measure)", sel)

    def test_the_404_page_holds_the_search_and_works_at_any_depth(self):
        """SC-27: GitHub Pages serves it for any missing address, so nothing in it may be relative."""
        t = self.p["404.html"]
        for want in ('<input id="q"', f'<script src="{BUSMAPS}assets/search.js">'):
            self.assertIn(want, t)
        self.assertIn('BM.box(document.getElementById("q")', t)
        links = re.findall(r'(?:href|src|srcset|action)="([^"]*)"', t)
        self.assertEqual([u for u in links if not re.match(r"https://|mailto:|#main$", u)], [])
        self.assertNotIn("location", t)                        # no guess at a town from the address

    def test_a_preview_of_the_404_page_uses_its_own_version(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "404.html"), "w", encoding="utf-8") as fh:
                fh.write(self.p["404.html"])
            preview.here_404(d)
            with open(os.path.join(d, "404.html"), encoding="utf-8") as fh:
                t = fh.read()
        for want in ('href="./assets/site.css"', 'src="./assets/search.js"', 'href="./towns/index.html"', 'action="./towns/index.html"'):
            self.assertIn(want, t)
        self.assertNotRegex(t, r'(?:href|src|srcset|action)="' + re.escape(BUSMAPS))

    def test_the_ink_is_written_once_a_colour_scheme(self):
        """SC-29: three rules had it written out, where a change of colour would have missed them."""
        rules = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        rules = re.sub(r":root \{.*?\}", "", rules, flags=re.S)
        self.assertNotIn("1e2925", rules.lower())

    def test_paper_is_printed_in_the_light_colours_with_a_map_to_a_page(self):
        """SC-17: in dark mode Chrome printed light grey words on white paper."""
        light = re.search(r":root \{(.*?)\}", self.css, re.S).group(1)
        want = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", light))
        at = self.css.index("@media print {")
        self.assertGreater(at, self.css.index("@media (prefers-color-scheme: dark)"))
        printed = self.css[at:]
        got = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", printed[:printed.index("color-scheme: light")]))
        dark = self.css[self.css.index("@media (prefers-color-scheme: dark)"):]
        changed = set(re.findall(r"(--[\w-]+):", dark[:dark.index("}")]))
        self.assertTrue(changed <= set(got), changed - set(got))
        self.assertEqual(got, {**{k: want[k] for k in got}, "--bg": "#ffffff"})     # paper, not cream
        self.assertIn("figure.external { break-before: page;", printed)
        self.assertIn("Print-quality A4 PDFs are at busmaps.uk/chatteris", plain(self.p["chatteris/index.html"]))

    def test_a_town_name_from_the_feed_takes_its_apostrophe(self):
        svc = section(self.p["chatteris/index.html"], "svc")
        self.assertIn("Wisbech / King&#x27;s Lynn", svc)
        self.assertNotIn("Kings Lynn", svc)

    # (5) The breadcrumb
    def test_the_breadcrumb_is_all_towns_then_the_town_and_the_council_is_a_line_below(self):
        text = self.p["chatteris/index.html"]
        crumb = re.search(r'<p class="crumb">(.*?)</p>', text).group(1)
        self.assertEqual(plain(crumb).split(), ["All", "towns", "›", "Chatteris"])
        self.assertIn('<p class="council">Council: <a href="../directory/index.html#cambridgeshire-and-'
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
        self.assertEqual(re.findall(r'<th role="rowheader" scope="row"><span class="num"[^>]*>([^<]*)</span>', svc), ["302", "T7"])
        self.assertIn("<caption>Bus services and operating days, not departure times</caption>", svc)
        self.assertEqual(svc.count('<td role="cell">Mon to Sat (no Sunday)</td>'), 2)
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
        how = re.search(r'Ask for these maps to be redrawn</a>(.*?)</p>', self.p["chatteris/index.html"]).group(1)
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


class SheetVersion(unittest.TestCase):
    """The ?v= on every link to a sheet. It was the date drawn alone, so on 23 December 2026 a town built
    twice in one day kept its address and Cloudflare served the first build's files for up to a day."""

    def links(self, **published):
        """The distinct ?v= values on the town page and on the home page, with Chatteris's `published` changed."""
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state")
            shutil.copytree(os.path.join(FIX, "state"), state)
            p = os.path.join(state, "fingerprints.json")
            with open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
            doc["towns"]["Chatteris"]["published"].update(published)
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False)
            out = os.path.join(tmp, "site")
            self.assertEqual(build(out, BUSMAPS, state=state), 0)
            got = pages(out)
        find = lambda t: set(re.findall(r"/chatteris/[a-z0-9-]+\.(?:jpg|pdf)\?v=([^\" ]+)", t))  # noqa: E731
        town, home = find(got["chatteris/index.html"]), find(got["index.html"])
        self.assertEqual(len(town), 1)
        self.assertEqual(home, town)          # one copy in the cache, whichever page the reader came by
        return town.pop()

    def test_a_second_build_on_one_day_has_new_addresses(self):
        first, second = self.links(version="aaaaaaaaaaaa"), self.links(version="bbbbbbbbbbbb")
        self.assertNotEqual(first, second)
        self.assertEqual(first, self.links(version="aaaaaaaaaaaa"))    # and a page rebuilt alone keeps them

    def test_sheets_published_before_the_version_was_kept_still_tell_two_builds_apart(self):
        first = self.links()
        self.assertNotEqual(first, self.links(engine="0" * 40))
        self.assertNotEqual(first, self.links(feed="20261128_042338"))
        self.assertNotEqual(first, self.links(files={"internal.jpg": 1, "external.jpg": 2, "internal.pdf": 3,
                                                     "external.pdf": 4}))
        # words filled in later describe the same sheets, so they must not move the address
        self.assertEqual(first, self.links(places=[]))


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
        self.assertIn("Tell me what you think, until 1 March 2027", section(p["index.html"], "ask"))
        town = section(p["chatteris/index.html"], "ask")
        self.assertIn(html.escape(self.FORM + "?entry.42=Chatteris"), town)
        c = p["chatteris/index.html"]
        self.assertLess(c.index("Report a mistake"), c.index('class="ask"'))     # after the reader's own business (SC-10)
        none = section(p["beaconsfield/index.html"], "ask")       # a town without a map has one line
        self.assertIn(html.escape(self.FORM + "?entry.42=Beaconsfield"), none)
        self.assertIn("how it works for you", none)
        self.assertNotIn("how the maps work", none)
        self.assertNotIn("landmark", none.lower())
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


class CheckSiteUrl(unittest.TestCase):
    """site/check_site_url.py (M-02): a site on its own domain, still built as github.io's, is stopped."""
    def test_a_custom_domain_the_pages_are_not_built_for_stops_the_build(self):
        v = check_site_url.verdict
        self.assertEqual(v(GITHUB_IO, {"cname": None})[0], 0)
        code, said = v(GITHUB_IO, {"cname": "busmaps.uk"})
        self.assertEqual(code, 1)
        self.assertIn("https://busmaps.uk/", said)
        self.assertEqual(v(BUSMAPS, {"cname": "busmaps.uk"})[0], 0)
        self.assertEqual(v("https://www.busmaps.uk/", {"cname": "busmaps.uk"})[0], 1)
        for site, pages_ in ((BUSMAPS, {"cname": None}), (GITHUB_IO, {})):
            code, said = v(site, pages_)
            self.assertEqual((code, said[:11]), (0, "::warning::"))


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


class CouncilWatch(unittest.TestCase):
    """The council page watch (plan item 14): check_links.py --pages, and what the directory says of it."""
    PAGE = "https://x.gov.uk/buses"
    ROW = {"lta": "X Council", "networkMap": {"url": PAGE, "status": "yes"}, "townMaps": {}, "landingPage": PAGE, "checked": "2026-09-11"}

    def setUp(self):
        import check_links
        self.cl = check_links

    def html(self, *links):
        plain_links = "".join(f'<a href="/p{i}">Page {i}</a>' for i in range(6))
        return plain_links + "".join(f'<a href="{h}">{w}</a>' for h, w in links)

    def run_watch(self, before, today, *readings, row=None, survey=None):
        """One build's watch of X Council, its page answering each of `readings` in turn, the last for ever:
        a list of links, or a str, why it could not be read."""
        left = list(readings)

        def read(url, timeout):
            r = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(r, str):
                return None, r
            every, maps = self.cl.links_of(self.html(*r), url)
            return {"links": every, "maps": maps}, None
        return self.cl.watch({"rows": [row or self.ROW]}, before, today, read=read, survey=survey)

    OLD = [("/files/map-2025.pdf", "Bus map")]
    NEW = [("/files/map-2026.pdf", "Bus map")]

    def test_a_council_whose_map_link_changed_is_changed_until_it_is_read_again(self):
        x = lambda s: s["councils"]["X Council"]
        one = self.run_watch({}, "2026-12-23", self.OLD)
        self.assertEqual((x(one)["readOn"], x(one).get("changedOn")), ("2026-12-23", None))
        two = self.run_watch(one, "2026-12-26", self.OLD)
        self.assertEqual((x(two)["readOn"], x(two).get("changedOn")), ("2026-12-26", None))
        three = self.run_watch(two, "2026-12-30", self.NEW)
        self.assertEqual((x(three)["readOn"], x(three).get("changedOn"), x(three).get("changedPages")), ("2026-12-26", "2026-12-30", [self.PAGE]))
        four = self.run_watch(three, "2027-01-02", self.NEW)            # the next build does not make it the new normal
        self.assertEqual((x(four)["readOn"], x(four).get("changedOn")), ("2026-12-26", "2026-12-30"))
        refused = self.run_watch(four, "2027-01-03", "403")             # nor does a refusal
        self.assertEqual((x(refused)["readOn"], x(refused).get("changedOn")), ("2026-12-26", "2026-12-30"))
        back = self.run_watch(four, "2027-01-06", self.OLD)
        self.assertEqual((x(back)["readOn"], x(back).get("changedOn")), ("2027-01-06", None))
        person = self.run_watch(four, "2027-01-06", self.NEW, row={**self.ROW, "checked": "2027-01-05"})
        self.assertEqual((x(person)["readOn"], x(person).get("changedOn")), ("2027-01-06", None))

    def test_a_page_that_refuses_a_robot_keeps_its_date(self):
        one = self.run_watch({}, "2026-12-23", self.OLD)
        got = self.run_watch(one, "2026-12-26", "403")["councils"]["X Council"]
        self.assertEqual((got["readOn"], got["unread"], got.get("changedOn")), ("2026-12-23", {self.PAGE: "403"}, None))
        self.assertEqual(got["pages"], one["councils"]["X Council"]["pages"])
        never = self.run_watch({}, "2026-12-23", "403")["councils"]["X Council"]
        self.assertEqual(never["readOn"], "2026-09-11")

    def test_two_readings_that_disagree_are_no_reading(self):
        one = self.run_watch({}, "2026-12-23", self.OLD)
        got = self.run_watch(one, "2026-12-26", self.NEW, self.OLD)["councils"]["X Council"]
        self.assertEqual((got["readOn"], got.get("changedOn")), ("2026-12-23", None))
        self.assertIn("differ from one reading", got["unread"][self.PAGE])

    def test_a_map_the_survey_recorded_and_the_page_has_dropped(self):
        survey = {"rows": [{"lta": "X Council", "sources": [self.PAGE, "https://www.x.gov.uk/files/map-2025.pdf"]}]}
        x = lambda *a, **k: self.run_watch(*a, **k)["councils"]["X Council"]
        self.assertNotIn("mapGone", x({}, "2026-12-23", self.OLD, survey=survey))
        self.assertNotIn("mapGone", x({}, "2026-12-23", "403", survey=survey))
        got = x({}, "2026-12-23", self.NEW, survey=survey)
        self.assertEqual((got["readOn"], got["changedOn"], got["mapGone"]), ("2026-09-11", "2026-12-23", True))
        later = x({"councils": {"X Council": got}}, "2026-12-26", self.NEW)
        self.assertEqual((later["readOn"], later["changedOn"], later["mapGone"]), ("2026-09-11", "2026-12-23", True))

    def test_what_counts_as_a_map_link_and_how_two_are_compared(self):
        text = """<a href="/a.PDF?v=3">Leaflet</a> <a href="http://www.y.org/network-map/">See it</a> <a href="/n">Bus <b>maps</b></a>
            <a href="/i"><img alt="Route map" src="i.png"></a> <a href="/sitemap">Site map</a> <a href="/t">Times</a>
            <a href="mailto:map@x.gov.uk">map</a> <a href="http://[bad">map</a>"""
        every, maps = self.cl.links_of(text, "https://www.x.gov.uk/buses")
        self.assertEqual(maps, ["x.gov.uk/a.PDF", "x.gov.uk/i", "x.gov.uk/n", "y.org/network-map"])
        self.assertEqual(len(every), 6)

    def test_reading_a_page_over_http(self):
        import http.server
        import threading
        bodies = {"/good": self.html(*self.OLD), "/wall": "<p>Request unsuccessful. Incapsula incident</p>"}

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                b = bodies.get(self.path, "").encode()
                self.send_response(200 if b else 403)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            good, wall, no = (self.cl.read_page(base + p, 10) for p in ("/good", "/wall", "/no"))
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(good[0]["maps"], ["127.0.0.1/files/map-2025.pdf"])
        self.assertEqual(wall, (None, "answered, but with a page of almost no links"))
        self.assertEqual(no, (None, "403"))

    def test_the_directory_says_which_councils_have_changed_and_when_each_was_last_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state")
            shutil.copytree(os.path.join(FIX, "state"), state)
            rows = build_site.Authorities(os.path.join(ROOT, "site", "data")).rows
            councils = {l: {"surveyed": r["checked"], "readOn": "2026-12-23", "pages": {}} for l, r in rows.items()}
            councils["Slough Borough Council"].update(readOn="2026-09-11", changedOn="2026-12-20")
            councils["Hampshire County Council"].update(readOn="2026-12-19", unread={"https://h/": "403"})
            councils["Bedford Borough Council"].update(surveyed="2026-01-01", changedOn="2026-02-02")      # read by a person since
            with open(os.path.join(state, "council-pages.json"), "w", encoding="utf-8") as fh:
                json.dump({"looked": "2026-12-23", "councils": councils}, fh)
            out = os.path.join(tmp, "site")
            self.assertEqual(build(out, BUSMAPS, state=state), 0)
            d = pages(out)["directory/index.html"]
        sec = lambda slug: re.search(rf'<section class="lta" id="{slug}">(.*?)</section>', d, re.S).group(1)
        words = plain(d)
        self.assertIn("pages were last read on 23 December 2026, by a program that looks only for links to maps", words)
        self.assertNotIn("checked by hand", words)
        slough = sec("slough-borough-council")
        self.assertIn("has changed since they were last read on 11 September 2026", plain(slough))
        self.assertIn("Slough Borough Council: page that had its bus network map when last read</a>", slough)
        self.assertNotIn("Slough Borough Council: bus network map", slough)
        self.assertIn('<a href="https://www.slough.gov.uk/buses">Slough Borough Council: bus information</a>', slough)
        self.assertIn("Last read on 19 December 2026: the program could not open its page on 23 December 2026.", plain(sec("hampshire-county-council")))
        self.assertIn("Bedford Borough Council: bus network map and town bus maps</a>", sec("bedford-borough-council"))
        self.assertEqual(words.count("has changed since they were last read"), 1)
        self.assertEqual(words.count("the program could not open its page"), 1)


if __name__ == "__main__":
    unittest.main()
