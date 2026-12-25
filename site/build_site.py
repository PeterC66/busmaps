#!/usr/bin/env python3
"""build_site.py -- the public site: a home page, one page per town, the directory of other
authorities' bus maps and an about page, generated from the state/ the build job commits.

WHY. Plan C11, buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`,
in the layout Peter agreed on 1 and 2 December 2026 ("The public format"): a town page carries the
dated line, the two sheets with A4 downloads, a "Report a mistake" button, a "Rebuild this map"
button for someone who has fixed a place in OpenStreetMap, what the maps do not show with the
bustimes.org pointer, and the landmark rule stated in two sentences. It does NOT list the places
left off (decided 2 December); landmarks.json is linked as data instead. A town the engine did
not draw gets a page saying why, and linking its authority's own map from the directory.

WHERE EACH THING COMES FROM.
  * Which towns have pages: every town in state/fingerprints.json, i.e. every town a run has
    built. A town in towns/ that no run has built yet has no page.
  * Whether a town has sheets: state/published-outcomes.json, kind S5. A held town keeps the
    sheets published before the hold, so its page does too, with a note.
  * Whether a person has withdrawn a town's sheets: state/suppressed.json (site readiness
    review O-05). A suppressed town's page shows no sheets and says they are withdrawn while a
    reported mistake is checked, from the first build after the file names it, whatever
    published-outcomes.json still says; a site-only dispatch makes that build at once.
  * Near-copies (plan C10, pipeline/near_copies.py): a town whose state carries `nearCopy` shows
    its keeper's sheets, dated line and services, with one sentence saying why, as long as the
    keeper has sheets; the keeper's page names the places its maps also serve.
  * The dated line: fingerprints.json's `published.drawnOn`, the date the published sheets were
    drawn, which is the date their own footer prints; `checkedAt` is the last run that looked.
  * The address: `public_page()` from the engine's draft_town.py, IMPORTED and never copied, so
    the page is always at the address the sheet's footer prints ("Spotted a mistake?
    busmaps.uk/<town>"). busmaps.uk/<slug> is written here as <out>/<slug>/index.html.
  * The landmark rule's numbers: the town's landmarks.json `rule` (walkM, sheetCap).
  * The places you can reach by bus (plan C19): fingerprints.json's `published.places`, the external
    sheet's spokes as tile_record.py places_of read them, so the page names no place the sheet does
    not. One row a place, A to Z, with every bus whose spoke names it; no via list. It is the
    external sheet's text alternative (site readiness review A-03), and since a village has no page
    of its own, it is how a search for a village finds the town that serves it.
  * The buses of a town without a map (Peter, 16 December 2026): fingerprints.json's `buses`, the
    record of the build that did not draw, as tile_record.py buses_of reads it: number, days,
    operator and where it goes; and `busPlaces`, the places those buses reach, in the same table as
    a mapped town's, marking one reached only by services with a few journeys a week.
  * A town without a map also names the maps near it, with distances from the towns' own points, and
    the maps that name it (reverse_places), so the page is never a dead end (SC-06).
  * The search (assets/search.js) and the home page's map read towns/index.js and towns/places.js,
    which are fetched only when a reader uses them (E-04, SC-02).
  * The addresses of the site that was at busmaps.uk before this one, printed on sheets and sent in
    letters (P-01, P-02): data/old-addresses.json, each a page that sends the reader on.
  * The authority: the town list's district, through data/lad-to-lta.json, to a row of
    data/bus-map-directory.json. Both are copies of community-bus-maps' public files, which are
    themselves a projection of buses-data's private directory (data/README.md).
  * bustimes.org: a search for the town's name. That site's place pages are found by searching
    and checking the district (buses-data's bustimes_gap.py), so their address cannot be made
    from a name, and nothing here fetches from bustimes.org.

THE SHEETS (plan C12, agreed 2 December 2026). A town publishes two vector PDFs, the print files,
and two 2400-pixel previews named internal.jpg and external.jpg, which the page shows; there is
no 300 dpi JPG and no JPG download. With --sheets-url, as the build job runs it, the pages link
<url>/<slug>/<file>, the layout pipeline/upload_sheets.py writes into the R2 bucket, and nothing
is copied; the landmark rule is then stated with the engine's own numbers (30 places, 500 m),
since landmarks.json is not read. With --sheets, for a look on the laptop, it is a folder laid
out as tile_record.py pack leaves it (<town name>/internal.pdf, external.pdf, internal.jpg,
external.jpg, landmarks.json), and the files are copied beside each page. A folder of the older
kind, with the 300 dpi JPGs and no PDF, still works and offers the JPG. Every link to a sheet ends
?v=<the date it was drawn>-<the version of the published files> (sheet_version), so a cache that kept
the old file is bypassed when a town is redrawn under the same name, twice in one day included.

Every link is relative, so the output works from disk and on any host. The output is a function
of the inputs only (no clock), so two runs on the same state give the same bytes.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I build_site.py --state <state folder> --towns <towns csv> --engine <engine assets>
           --out <site folder> [--sheets <sheets folder> | --sheets-url <url>]
           [--repo PeterC66/busmaps] [--links <link check>]

  <state folder>   state/ in a checkout of this repository; its council-pages.json, if there, is what
                   check_links.py --pages last found on the councils' pages (plan item 14)
  <towns csv>      towns/town-count_2026-11-27.csv, the town list the build runs on
  <engine assets>  the make-bus-leaflet/assets folder of the engine the build ran, for public_page()
  <site folder>    receives the site; emptied first only of what this script writes
  <sheets folder>  the published sheets, one folder per town (the build job's sheets-<tile>)
  <url>            the base address the sheets are served from, once C12 has chosen it
  <link check>     check_links.py's result: a council page it found gone is shown as its site's
                   home page (plan item 14, change 2); without it, every link is shown as listed

Exit 0 written, 1 written with towns that have no sheets to show (listed), 2 bad arguments.
"""
import argparse
import csv
import datetime as dt
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
E = html.escape
# The site's own address, for the few places a relative link will not do (absolute()). --site-url
# sets it: the workflow passes where Pages serves the site, so it is right before and after the
# domain moves (stage E); busmaps.uk is the address every sheet's footer prints.
SITE = "https://busmaps.uk/"
# The address a town's embed snippet links to (embed_html). Not SITE: a snippet is pasted into
# somebody else's page and stays there for years, so it names the address every sheet's footer
# prints, which redirects to wherever the site is served (plan item 2) and is the site itself
# once the domain moves (stage E).
PRINTED = "https://busmaps.uk/"
# Where the two buttons go. --report-url (the repository variable REPORT_URL) is the address of the
# Worker in worker/, which opens the same GitHub issues for a reader with no GitHub account; unset,
# the buttons open GitHub's issue forms, which need one. worker/README.md says how to set it up. The
# privacy page names the Worker and Cloudflare Turnstile exactly when the buttons use them (plan item 11).
REPORT = ""
LICENCE = "https://creativecommons.org/licenses/by/4.0/"
# landmarks.json is the OpenStreetMap places each map considered, a derivative database, so it is
# offered under the ODbL alone, never CC BY (site readiness review L-01, 4 December 2026).
ODBL = "https://opendatacommons.org/licenses/odbl/1-0/"
OGL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
ENGINE = "https://github.com/PeterC66/claude-skills"
# The statement each source asks for, word for word (review L-02). The Ordnance Survey line is the
# ONS Index of Place Names 2024 user guide's, with the edition's year: the guide itself prints
# "20167", a typo. They are shown on About, and carried by services.json and towns.json.
STATEMENTS = (
    ("Bus Open Data Service and NaPTAN (Department for Transport)",
     "Contains public sector information licensed under the Open Government Licence v3.0."),
    ("ONS Index of Place Names", "Source: Office for National Statistics licensed under the Open Government Licence v3.0."),
    ("ONS Index of Place Names", "Contains Ordnance Survey data © Crown copyright and database right 2024."),
    ("OpenStreetMap", "© OpenStreetMap contributors, under the Open Database Licence."),
)
ATTRIBUTION = ("BusMaps.uk. Bus data from the Bus Open Data Service and NaPTAN, and place names from the ONS Index "
               "of Place Names. " + " ".join(st for _, st in STATEMENTS[:3]))
HEX = re.compile(r"^#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?$")
SHEETS = (("internal", "Buses within {name}"), ("external", "Buses from {name} to nearby places"))
# The version of services.json's and towns.json's shape, written in llms.txt and site/README.md (U-09): a
# field added leaves it alone; one renamed, removed or given another meaning raises it.
SCHEMA = 1
OSM_GUIDE = "https://wiki.openstreetmap.org/wiki/Beginners%27_guide"
# The "not official" sentence agreed by Peter on 14 December 2026 (review L-08): every page's footer, and About.
INDEPENDENT = "BusMaps.uk is independent. It is not made, checked or endorsed by any council, bus operator or government department."
# Cloudflare Web Analytics, cookieless (agreed by Peter 4 December 2026, review L-04). --analytics-token
# sets it: the workflow passes the repository variable CF_ANALYTICS_TOKEN, and while that is empty no
# page carries the beacon and the privacy page says nothing is counted. The token is public by design
# (it is in every page's source), and Cloudflare issues one per hostname, so it changes with SITE_URL.
ANALYTICS = ""
TOKEN = re.compile(r"^[0-9A-Za-z]{16,64}$")
# The privacy page's date: change it whenever privacy_page() says something new.
PRIVACY_CHANGED = "2026-12-22"

# Town names as a reader should see them, set by main() from the town list. SHARED holds the bare
# names more than one listed place carries, so those are shown with their district (review M-05: 321
# bare names are shared, and York's Murton has no bracket while Murton (County Durham) does). APOS
# maps a name as the bus feed spells it to the town list's spelling, "Kings Lynn" to "King's Lynn"
# (review U-01, design review R23), unless the plain spelling is itself a listed place.
SHARED, DISTRICT, APOS, APOS_RE = set(), {}, {}, None
# The council link check (plan item 14, change 2): check_links.py's result, read with --links.
LINKS = {}
# The council page watch (plan item 14): state/council-pages.json, which check_links.py --pages writes in
# every build run and explains at its top.
PAGES = {}
BORDER = {}      # data/border-towns.json, read by main(): border_note()
# The most of our towns the council directory lists in a line under one council; more become a count
# that opens to the list (Peter, 13 December 2026: a county's line would be unwieldy across England).
OURS_INLINE = 6
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Why a town has no map, in words for the public, by classify's kind (sample_build.py): a whole
# sentence each, for the page's first paragraph. Each is plain and promises nothing (plan item 14,
# change 1), and since 21 December 2026 none of them reads as the program failing the reader, or as a
# person who will come and put it right, because none will (SC-07, U-04, U-05).
NOT_DRAWN = {
    "RED": "So many bus routes share its streets that a map drawn without a person to lay it out "
           "would not be clear.",
    "census": "A bus route that serves it could not be traced in the open data, and a map missing "
              "a route would mislead.",
    "T6": "The map the program drew had names or lines in the wrong places, and the program could not fix them itself.",
    "sanity": "The program's own checks found a fault in the map it drew, so it was not published.",
    "centre": "The program could not tell where the town centre is from the data it uses.",
    "colours": "More bus routes serve it than a map has colours to tell apart.",
    # engine 1.2.16: three refusals it means, which were "other" until then
    "numbers": "Two different buses that serve it have the same number, and a map would show them as one.",
    "services": "The bus data lists no bus that serves it for long enough to put on a map.",
    "roadbox": "One of its buses goes so far without stopping that the program could not fit its road on a map.",
    # true because fingerprint.py rebuilds a town whose last build stopped (`unfinished`)
    "other": "The program stopped before it finished this map. It tries again at its next run.",
    # drawn, but held before it was ever published (the change gate, or C12's check of the PDF)
    "S5": "The program drew a first map but held it back, and a person has not looked at it.",
    # a person named it in state/suppressed.json (review O-05)
    "withdrawn": "Its maps are off the site while a reported mistake is looked at.",
}
# Why a newer rebuild of a town with maps was held, by its kind: the end of "The program tried to
# redraw these maps on <date>, but ..." (U-04). held_because() has the reasons a kind does not give.
HELD = {
    "RED": "so many bus routes now share the streets that the new map would not be clear",
    "census": "a bus route that serves the town could not be traced in the open data",
    "T6": "its own checks found names or lines in the wrong places",
    "sanity": "its own checks found a fault in the new map",
    "centre": "it could not tell where the town centre is from the data it uses",
    "colours": "more bus routes now serve the town than a map has colours to tell apart",
    "numbers": "two different buses that serve the town now have the same number",
    "services": "the bus data no longer lists a bus that serves the town",
    "roadbox": "one of the town's buses now goes too far without stopping to fit on a map",
    "other": "it stopped before it finished",
}

# Addresses no town may take: the site's own folders, and the old site's (P-02).
RESERVED = ("about", "assets", "directory", "m", "maps", "o", "privacy", "towns")
# The kinds whose page gives links only, never the list of buses (Peter, 16 December 2026): the build
# stopped before it had the right list (centre), or did not finish (other, and any kind not above);
# or a person has taken the maps down (withdrawn). A first map held for a person (S5) gives the list.
# "numbers" too: the list is grouped by number, so it would say what the map was refused for saying,
# that Lynx's 46 at Wisbech goes to March; and "services" has no bus to list.
LINKS_ONLY = ("centre", "other", "withdrawn", "numbers", "services")
# SC-06: the maps a town without one is pointed to, the nearest three within a bus ride, and how far
# apart two towns can be and still mean the same place when a map names one of them.
NEAR_MILES, NEAR_MOST, SAME_PLACE_MILES = 15, 3, 25
# A places table longer than this is folded on a page without a map, with its count (SC-06).
FOLD_PLACES = 15
# Up to this many towns with a page, the A to Z shows them all on one page beside the letter pages
# (SC-05); past it the one page was 135 phone screens long.
AZ_ONE_PAGE = 150


def load_json(p, default=None):
    if p and os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def long_date(iso):
    if not iso:
        return ""
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {d.strftime('%B')} {d.year}"


def bare(name):
    return re.sub(r"\s*\(.*\)", "", name).strip()


def shown(name):
    """A town's name in headings, descriptions and alt text (review M-05): the bare name, with its
    district after a comma when another listed place has the same bare name ("St Ives,
    Huntingdonshire"); the bracket gives the district, else the town list's district column."""
    b = bare(name)
    if b not in SHARED:
        return b
    m = re.search(r"\(([^)]*)\)", name)
    d = m.group(1) if m else (DISTRICT.get(name) or "").split(" / ")[0].strip()
    return f"{b}, {d}" if d and d != b else b      # "Cambridge", never "Cambridge, Cambridge"


def spelt(text):
    """Text from the bus feed with each town's name spelt as the town list spells it: the feed
    writes "Kings Lynn", the town is King's Lynn (review U-01, design review R23)."""
    if not APOS_RE or not text:
        return text
    return APOS_RE.sub(lambda m: APOS[m.group(0)], text)


def set_names(listed):
    """SHARED, DISTRICT and APOS from the town list (name -> row)."""
    global SHARED, DISTRICT, APOS, APOS_RE
    counts = {}
    for n in listed:
        counts[bare(n)] = counts.get(bare(n), 0) + 1
    SHARED = {b for b, c in counts.items() if c > 1}
    DISTRICT = {n: r.get("district") or "" for n, r in listed.items()}
    APOS = {}
    for b in counts:
        plain_ = b.replace("'", "").replace("\u2019", "")
        if plain_ != b and plain_ not in counts:
            APOS[plain_] = b
    APOS_RE = (re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(APOS, key=len, reverse=True)) + r")\b")
               if APOS else None)


def days_text(days):
    """A service's days in words (plan item 14, change 7): "Mon-Sat" -> "Mon to Sat (no Sunday)",
    "Mon-Fri" -> "Mon to Fri (not at weekends)", "Thu" -> "Thu only", "Daily" -> "Every day"; six days
    with a gap say the day that is missing, "Every day except Thursday", which a reader can check
    (SC-09). "until 18 December 2026", which engine 1.2.15 prints for a bus whose days the data does
    not tell, says whose date it is. A string it cannot read is shown as it came."""
    s = (days or "").strip()
    if s.lower().startswith("until "):
        return "In the bus data " + s[0].lower() + s[1:]
    if s.lower() == "daily":
        return "Every day"
    got = set()
    for p in re.split(r"\s*(?:,|&|\band\b)\s*", s):
        m = re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:\s*-\s*(Mon|Tue|Wed|Thu|Fri|Sat|Sun))?", p)
        if not m:
            return s
        i, j = DAYS.index(m.group(1)), DAYS.index(m.group(2) or m.group(1))
        if j < i:
            return s
        got.update(DAYS[i:j + 1])
    words = re.sub(r"\s*-\s*", " to ", s).replace("&", "and")
    if len(got) == 7:
        return "Every day"
    if got == set(DAYS[:6]):
        return words + " (no Sunday)"
    if got == set(DAYS[:5]):
        return words + " (not at weekends)"
    if len(got) == 6:
        return "Every day except " + DAY_NAMES[next(i for i, d in enumerate(DAYS) if d not in got)]
    return words + " only"


def route_key(s):
    """The services table's order (plan item 14, change 7): numbers first, by number (12, 43A, 112),
    then the rest by letter and number (B2, T5, X46)."""
    r = str(s.get("route") or "")
    m = re.match(r"(\d+)(.*)", r)
    if m:
        return (0, int(m.group(1)), "", 0, m.group(2).lower(), r)
    m = re.match(r"(\D+?)(\d*)(.*)", r)
    return (1, 0, m.group(1).lower(), int(m.group(2) or 0), m.group(3).lower(), r)


def home_of(url):
    """A website's home page, put in place of a dead link to one of its pages (plan item 14, change 2)."""
    u = urllib.parse.urlsplit(url)
    return f"{u.scheme}://{u.netloc}/"


def import_public_page(engine):
    sys.path.insert(0, os.path.abspath(engine))
    try:
        from draft_town import public_page
    finally:
        sys.path.pop(0)
    return public_page


class Authorities:
    """District name (as the town list spells it) -> directory rows."""

    def __init__(self, data):
        lad = load_json(os.path.join(data, "lad-to-lta.json"), {}).get("districts", [])
        self.by_name = {}
        for d in lad:
            self.by_name.setdefault(d["name"], []).append(d["lta"])
        self.rows = {r["lta"]: r for r in load_json(os.path.join(data, "bus-map-directory.json"), {}).get("rows", [])}
        self.surveyed = load_json(os.path.join(data, "bus-map-directory.json"), {}).get("source", {})

    def ltas(self, district):
        out = []
        for d in (x.strip() for x in district.split(" / ")):
            names = self.by_name.get(d)
            if names is None:
                # The ONS index spells some names "Bristol, City of" and truncates a long one
                # ("Bournemouth, Christchurch an"); lad-to-lta.json has the short form.
                short = re.sub(r", (County|City) of$", "", d)
                names = self.by_name.get(short)
                if names is None:
                    hits = [n for n in self.by_name if n.startswith(d)]
                    names = self.by_name[hits[0]] if len(hits) == 1 else []
            for lta in names:
                if lta and lta in self.rows and lta not in out:
                    out.append(lta)
        return out


def miles(a, b):
    """Miles between two (lat, lon) points, straight and flat, which is within a few yards at this range."""
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 3958.8 * math.hypot(math.radians(b[0] - a[0]), x)


def how_far(m):
    n = round(m)
    return "under a mile" if m < 1 else f"{n} mile{'s' if n != 1 else ''}"


def reverse_places(towns):
    """{place in lower case: (the place as the page prints it, [towns whose maps name it], [towns with no
    map whose buses reach it])} (SC-02, SC-06), from the same records as the pages' places tables. A
    near-copy's places are its keeper's, so it is left out."""
    out = {}
    for t in towns:
        if t.get("keeper"):
            continue
        st = t["state"]
        spokes = (st.get("published") or {}).get("places") if t["drawn"] else st.get("busPlaces") if lists_buses(t) else None
        for sp in spokes or []:
            for p in sp.get("places", []):
                p = spelt(p).strip()
                if p.lower() == bare(t["name"]).lower():
                    continue
                on = out.setdefault(p.lower(), (p, [], []))[1 if t["drawn"] else 2]
                if t not in on:
                    on.append(t)
    return out


def point_nearby(towns, places):
    """For each town without a map: `near`, the nearest towns with one, and `onMaps`, the towns whose
    maps name it. A map naming a place of the same name far away is naming another place."""
    drawn = [t for t in towns if t["drawn"] and t["at"]]
    for t in towns:
        if t["drawn"] or not t["at"]:
            continue
        d = sorted(((miles(t["at"], o["at"]), o["name"], o) for o in drawn), key=lambda x: x[:2])
        t["near"] = [(m, o) for m, _, o in d[:NEAR_MOST] if m <= NEAR_MILES]
        t["onMaps"] = [o for o in places.get(bare(t["name"]).lower(), ("", [], []))[1]
                       if o["at"] and miles(t["at"], o["at"]) <= SAME_PLACE_MILES]


def and_list(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def anchor(lta):
    return re.sub(r"[^a-z0-9]+", "-", lta.lower()).strip("-")


def absolute(path):
    """An address on the site, from a path relative to its root ("leyburn/"), for the places a
    relative link will not do: canonical, Open Graph, JSON-LD, the sitemap, llms.txt, the 404 page."""
    return urllib.parse.urljoin(SITE, path)


def json_ld(obj):
    """A JSON-LD block, safe inside <script> (no "</" can close it early)."""
    return ('<script type="application/ld+json">'
            + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>")


def breadcrumbs(items):
    """schema.org BreadcrumbList from [(name, absolute address)], the last being the page itself."""
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(items, 1)]}


def temporary_host():
    """True while SITE is a github.io address (review M-01): every page then asks not to be indexed,
    so the temporary address is never ranked as the site's home and nothing is stranded when the
    domain moves (stage E). Setting SITE_URL to busmaps.uk lifts it with no other change."""
    host = urllib.parse.urlsplit(SITE).hostname or ""
    return host == "github.io" or host.endswith(".github.io")


def page(title, body, depth, description="", path=None, image=None, graph=None, up=None, noindex=False):
    """One page. `path` is its address relative to the site root ("leyburn/", "" for home), which
    gives the canonical and og:url; `image` is (absolute url, width, height, alt) for Open Graph and
    the Twitter card, the brand's avatar when None; `graph` is a list of JSON-LD nodes; `up` is the
    prefix to the site root, "../" * depth unless given (the 404 page, served at any depth, gives
    the absolute root). `noindex` True keeps the page out of a search engine; "follow" does too, and
    says its links still count, for a town page with neither a map nor a list of buses (M-03)."""
    up = "../" * depth if up is None else up
    robots_meta = "noindex" if temporary_host() or noindex is True else "noindex, follow" if noindex else ""
    img = image or (absolute("assets/busmaps-avatar-1024.png"), 1024, 1024, "BusMaps.uk: a bus route on a green tile")
    head = [f'<meta name="description" content="{E(description)}">' if description else "",
            f'<meta name="robots" content="{robots_meta}">' if robots_meta else ""]
    if path is not None:
        head.append(f'<link rel="canonical" href="{E(absolute(path))}">')
    head += ['<meta property="og:site_name" content="BusMaps.uk">', '<meta property="og:type" content="website">',
             '<meta property="og:locale" content="en_GB">', f'<meta property="og:title" content="{E(title)}">']
    if description:
        head.append(f'<meta property="og:description" content="{E(description)}">')
    if path is not None:
        head.append(f'<meta property="og:url" content="{E(absolute(path))}">')
    head += [f'<meta property="og:image" content="{E(img[0])}">',
             f'<meta property="og:image:width" content="{img[1]}">',
             f'<meta property="og:image:height" content="{img[2]}">',
             f'<meta property="og:image:alt" content="{E(img[3])}">',
             f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">']
    if graph:
        head.append(json_ld({"@context": "https://schema.org", "@graph": graph}))
    head = "\n".join(h for h in head if h)
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
{head}
<link rel="icon" href="{up}assets/favicon.ico" sizes="any">
<link rel="icon" href="{up}assets/busmaps-symbol-small.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{up}assets/busmaps-symbol-180.png">
<link rel="stylesheet" href="{up}assets/site.css">
</head>
<body>
<a class="skip" href="#main">Skip to the main content</a>
<div class="wrap">
<header class="site"><a class="logo" href="{up}index.html"><picture><source srcset="{up}assets/busmaps-logo-white.svg" media="(prefers-color-scheme: dark)"><img src="{up}assets/busmaps-logo-colour.svg" alt="BusMaps.uk" width="187" height="40"></picture></a>
<nav><a href="{up}towns/index.html">All towns</a><a href="{up}directory/index.html">Council bus maps</a><a href="{up}about/index.html">About</a></nav></header>
<main id="main">
{body}
</main>
<footer>Maps © BusMaps.uk, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Bus data from the Bus Open Data Service and the national register of bus stops, and place names from the Office for National Statistics, under the <a href="{OGL}">Open Government Licence v3.0</a>. Streets and landmarks © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, Open Database Licence. <a href="{up}about/index.html#sources">Sources and licences.</a> <a href="{up}about/index.html#england">England only.</a> <a href="{up}privacy/index.html">Privacy.</a> {INDEPENDENT}</footer>
</div>{beacon()}
</body>
</html>
"""


def beacon():
    """Cloudflare Web Analytics' snippet, word for word as its dashboard gives it, when a token is set."""
    if not ANALYTICS:
        return ""
    return ("\n<!-- Cloudflare Web Analytics --><script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' "
            f"data-cf-beacon='{{\"token\": \"{ANALYTICS}\"}}'></script><!-- End Cloudflare Web Analytics -->")


def issue_url(repo, template, title, **fields):
    q = {"template": template, "title": title, **fields}
    return f"https://github.com/{repo}/issues/new?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


def ask_url(repo, kind, name, sheet=None):
    """The address of a button: kind "mistake" or "rebuild". With REPORT set it is the Worker's page,
    which needs no account; without it, GitHub's issue form, which does."""
    extra = {"sheet": sheet} if sheet else {}
    if REPORT:
        q = {"town": name, **extra}
        return f"{REPORT}{kind}?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)
    if kind == "rebuild":
        return issue_url(repo, "rebuild.yml", f"Rebuild: {name}")
    return issue_url(repo, "mistake.yml", f"Mistake: {name}", town=name, **extra)


# Who can put a mistake right (plan item 25, agreed by Peter on 22 December 2026): no reader can correct
# "the bus company's published data", so the pages say whom to tell.
PUT_RIGHT = ("If a bus is wrong, tell the bus company or the council; my maps redraw themselves from the bus companies' "
             "data. If a landmark is missing or wrong, anyone can correct it in "
             '<a href="https://www.openstreetmap.org/">OpenStreetMap</a>.')


def where_it_goes():
    """One sentence on where a report goes, true of whichever door the buttons open."""
    if REPORT:
        return ("The report button opens a short form. What you write is published on GitHub, where these "
                "maps are built, and you do not need an account.")
    return "The report button opens a public issue on GitHub."


def bustimes(name):
    return "https://bustimes.org/search?" + urllib.parse.urlencode({"q": bare(name)})


def operator_html(op):
    """A service's operator, each linked to a search for it on bustimes.org, which has the times
    (plan item 14, change 7; design review R5). Linked, never fetched (buses-data CORR-009)."""
    names = [o.strip() for o in (op or "").split(" / ") if o.strip()]
    return " / ".join(f'<a href="{E(bustimes(o))}">{E(o)}<span class="vh"> on bustimes.org, with times</span></a>'
                      for o in names)


def council_read(auth, lta):
    """(the day a council's pages were last read, its entry in the page watch or {}). An entry made before
    a person read the council again says nothing of the row they wrote, so it is left out."""
    row = auth.rows[lta]
    e = (PAGES.get("councils") or {}).get(lta) or {}
    if e.get("surveyed") != row.get("checked"):
        e = {}
    return e.get("readOn") or row.get("checked"), e


def council_note(auth, lta):
    """What the directory says under a council whose pages have changed since they were last read, or
    could not be read; nothing for the rest, whose date is the page's one date line."""
    on, e = council_read(auth, lta)
    if not on:
        return ""
    if e.get("changedOn"):
        return (f'<p class="note">What this council&rsquo;s bus pages link to has changed since they were last read on '
                f'{long_date(on)}, so look there for any map it has now.</p>')
    if e.get("unread"):
        return (f'<p class="small">Last read on {long_date(on)}: the program could not open '
                f'{"its page" if len(e["unread"]) == 1 else "its pages"} on {long_date(PAGES["looked"])}.</p>')
    return ""


def authority_items(auth, ltas, districts=None):
    """The authority's own pages, from the directory, as <li>s: one per address, its labels joined
    where the directory gives one page twice (plan item 14, change 2; 37 of the 76 rows do), and a
    page the link check found dead replaced by its site's home page. A map another council publishes
    (`alsoPublished`) covers only its own `districts`, so a town's page passes the town's and is given
    it only there (SC-08: Derby was offered Nottinghamshire's map); the directory page passes none and
    lists them all. Where a council's pages have changed since they were last read, its pages are still
    linked but no longer said to have the map that was there (plan item 14)."""
    out = {}                           # address -> (publisher, [what it is]); insertion order kept
    moved = set()                      # addresses whose map may no longer be there
    for lta in ltas:
        r = auth.rows[lta]
        nm, tm = r.get("networkMap", {}), r.get("townMaps", {})
        found = []
        if nm.get("url") and nm.get("status") in ("yes", "some"):
            found.append((nm["url"], lta, "bus network map" if nm["status"] == "yes" else "map of part of its bus network"))
        if tm.get("url") and tm.get("status") in ("yes", "some"):
            found.append((tm["url"], lta, "town bus maps"))
        for o in r.get("alsoPublished", []):
            if o.get("url") and (districts is None or set(districts) & set(o.get("districts") or [])):
                found.append((o["url"], o.get("publisher") or lta, o.get("label") or "bus map"))
        if r.get("landingPage") and r["landingPage"] not in [f[0] for f in found]:
            found.append((r["landingPage"], lta, "bus information"))
        changed = council_read(auth, lta)[1].get("changedOn")
        for url, who, what in found:
            if url in (LINKS.get("dead") or {}):
                url, what = home_of(url), "website (the bus page it had has gone)"
            elif changed and what != "bus information":
                moved.add(url)
            whats = out.setdefault(url, (who, []))[1]
            if what not in whats:
                whats.append(what)
    say = lambda u, whats: f'page that had its {" and ".join(whats)} when last read' if u in moved else " and ".join(whats)
    return [f'<li><a href="{E(u)}">{E(who)}: {E(say(u, whats))}</a></li>' for u, (who, whats) in out.items()]


def authority_maps(auth, ltas, up):
    """The authority's own maps, from the directory: a list of <li>, or a sentence when none."""
    items = authority_items(auth, ltas)
    names = ", ".join(f'<a href="{up}directory/index.html#{anchor(l)}">{E(l)}</a>' for l in ltas)
    if items:
        return f"<ul class=\"links\">{''.join(items)}</ul>"
    if ltas:
        return f"<p>I know of no bus map published by {names}.</p>"
    return f'<p>The program could not tell which council this town is in. <a href="{up}directory/index.html">The council bus maps</a> lists them all.</p>'


def landmark_rule(lm):
    r = (lm or {}).get("rule") or {}
    cap, walk = r.get("sheetCap", 30), r.get("walkM", 500)
    return (f"A map shows up to {cap} landmarks within {walk:,} m of a stop, picked by kind and by whether there "
            f"is room to print them. A landmark (a point of interest, in OpenStreetMap's words) that is missing or "
            f"wrongly tagged in OpenStreetMap cannot appear; "
            f"fix it there and the next rebuild will consider it.")


def crumb_html(t, up):
    """All towns › the town (plan item 14, change 5; design review D5): the council's name clipped the
    town off on a phone ("Combin…"), so it moved to a line of its own (council_line) and the trail
    wraps rather than clipping."""
    return (f'<a href="{up}towns/index.html">All towns</a> › '
            f'<span aria-current="page">{E(shown(t["name"]))}</span>')


def council_line(t, up):
    """The town's transport authority, one line below the trail: the first of them, since the
    directory lists any others."""
    if not t["ltas"]:
        return ""
    l = t["ltas"][0]
    return (f'<p class="council">Council: '
            f'<a href="{up}directory/index.html#{anchor(l)}">{E(l)}</a></p>')


def sheet_alt(side, who, svcs, reach):
    """A sheet's text alternative (plan item 14, change 10): what it is in one short sentence, and
    where its words are as text, the tables below it, never a description of the drawing."""
    if side == "internal":
        return (f"Map of the buses within {who}, each route in its own colour."
                + (" Every bus on it is in the bus services table below." if svcs else ""))
    return (f"Diagram of the buses from {who} to nearby places."
            + (" Every place it names is in the places table below." if reach else ""))


def checked_again(st, pub):
    """Plan item 15: when the program has looked again since the sheets were drawn and drawn nothing
    new, say so under the warning, or a reader who asked for a rebuild sees an old date and no sign
    that anything happened. Two cases, from what publish.py records: a rebuild that drew the same
    sheets moves builtAt (decision "unchanged"); a run that found the town's buses unchanged and did
    not rebuild moves only checkedAt. A held rebuild says so in its own note, so it is left out."""
    drawn = pub.get("drawnOn") or ""
    if not drawn or st.get("decision") == "hold":
        return ""
    built, seen = st.get("builtAt") or "", st.get("checkedAt") or ""
    latest = max(built, seen)
    if latest <= drawn:
        return ""
    what = ("the buses in the latest bus data had not changed, so nothing needed redrawing." if seen > built else
            "the latest bus data and OpenStreetMap gave the same maps, so nothing needed redrawing.")
    return f'<p class="again">Brought up to date on {long_date(latest)}: {what}</p>'


def held_because(st):
    """Why the newest rebuild of a town with maps was held, in one plain clause (U-04). The gate's own
    words stay on GitHub, where the operator reads them; a page that printed them said "it differs a
    lot from these (routes fell from 9 to 3 (lost 12, 14))"."""
    why = st.get("why") or ""
    if why.startswith("the PDF check"):
        return "the file for printing did not match the map"
    m = re.match(r"routes fell from (\d+) to (\d+)", why)
    if m:
        return f"the new ones had only {m.group(2)} bus route{'s' if m.group(2) != '1' else ''}, where these have {m.group(1)}"
    m = re.match(r"(\d+) of its (\d+) routes are gone", why)      # engine 1.2.16: which routes, not how many
    if m:
        return f"{m.group(1)} of the {m.group(2)} bus routes on these were not on the new ones"
    if why.startswith("colours changed"):
        return "they would have changed the colours of buses you may already know"
    return HELD.get(st.get("kind"), "they differed a lot from these")


def luminance(hexcol):
    h = hexcol.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    ch = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    ch = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def ink_on(hexcol):
    """White or near-black, whichever reads better on a route colour, for the page's 17 px number.
    Near-black is #111111, the sheet's dark badge text since engine 1.2.13 (review A-06): the brand's
    ink, #1e2925, reached only 4.23:1 on the palette's teal, and #111111 reaches 4.5:1 or more."""
    lum = luminance(hexcol)
    return "#ffffff" if (1.05 / (lum + 0.05)) >= ((lum + 0.05) / (luminance("#111111") + 0.05)) else "#111111"


def embed_html(t, files, hsb):
    """"Use these maps on your website": a snippet per sheet to paste into another page, and the PDF
    addresses (13 December 2026). Each snippet names the sheet's FIXED address, with no ?v=, because
    the store serves the latest drawing there (max-age 86400), so a page that embeds it follows each
    redraw within a day, where a downloaded copy goes stale. It links the address the sheet's footer
    prints (PRINTED), not SITE. Only with --sheets-url: a local --sheets build has no fixed address
    to give, so it shows nothing.

    WITHDRAWN. upload_sheets.py moves a suppressed town's files to _withdrawn/<slug>/, so the fixed
    address answers 404 and an embedding page shows the snippet's alt text where the map was; its
    link still reaches the town page, which says the map is withdrawn and will be back. Lifting the
    suppression uploads to the same address, so the embed comes back with no change on that page.
    Nothing is put at the address in the map's place: a placeholder would have to be written into a
    prefix the withdrawal reads back as empty, for something that happens rarely."""
    if not (files.get("internal.jpg") or "").startswith(("https://", "http://")):
        return ""
    page_url = PRINTED + t["slug"] + "/"
    blocks = ""
    for side, cap in SHEETS:
        cap = cap.format(name=hsb)
        img, (w, h) = ((files[f"{side}-1200.jpg"], (1200, 848)) if files.get(f"{side}-1200.jpg")
                       else (files[f"{side}.jpg"], (2400, 1697)))
        code = (f'<a href="{page_url}"><img src="{img}" width="{w}" height="{h}" '
                f'style="max-width:100%;height:auto" alt="Bus map: {cap}"></a><br>\n'
                f'<a href="{page_url}">{cap}</a>, a map by BusMaps.uk, '
                f'<a href="{LICENCE}">CC BY 4.0</a>')
        pdf = files.get(f"{side}.pdf")
        blocks += (f'<h3>{E(cap)}</h3>'
                   f'<textarea class="code" readonly rows="4" spellcheck="false" '
                   f'aria-label="Code to show the {E(cap)} map on your website">{E(code)}</textarea>'
                   f'<button class="btn ghost copy" type="button" hidden>Copy the code</button>'
                   + (f'<p class="pdf">To link to the print file: <a href="{E(pdf)}">{E(pdf)}</a></p>' if pdf else ""))
    return f"""<details class="how embed"><summary>Use these maps on your website</summary>
<p>You are welcome to show these maps on your own website. Please link to them rather than copying them, because the maps redraw themselves when the buses change. The addresses below always show the latest map, so your page stays up to date, while a copy goes out of date without anyone noticing.</p>
<p>Paste the code into your page. It shows the map, links to this page and gives the credit the <a href="{LICENCE}">CC BY 4.0</a> licence asks for.</p>
{blocks}
<p>If I ever take a map down because it is wrong, it will disappear from your page too, and the link will explain why. It comes back by itself once the map is put right.</p>
</details>
<script>document.querySelectorAll("button.copy").forEach(function(b){{var t=b.previousElementSibling;b.hidden=!navigator.clipboard;b.addEventListener("click",function(){{navigator.clipboard.writeText(t.value).then(function(){{b.textContent="Copied"}},function(){{t.select();b.textContent="Selected: now copy it"}})}})}})</script>"""


def border_note(name, where):
    """The note on a town whose streets may stop at the Welsh or Scottish border, because the street data is
    England's alone (review C-07, plan item 25); the towns are listed by hand in data/border-towns.json."""
    for country, adjective in (("Wales", "Welsh"), ("Scotland", "Scottish")):
        if name in BORDER.get(country, []):
            return (f'<p class="missing">{E(where)} is close to the {adjective} border. The street data I use covers '
                    f'England only, so the maps may show no streets in {country}.</p>\n')
    return ""


def town_page(t, auth, repo, files, lm, up="../", sizes=None, ask=""):
    name, b, hb = t["name"], bare(t["name"]), shown(t["name"])
    sizes = sizes or {}
    st, pub = t["state"], t["state"].get("published") or {}
    crumb = crumb_html(t, up)
    keeper = t.get("keeper")
    sb = bare(keeper["name"]) if keeper else b         # the sheets carry their keeper's name (C10)
    hsb = shown(keeper["name"]) if keeper else hb
    copy = (f'<p class="note">The buses of {E(b)} are the same as {E(sb)}&rsquo;s, and {E(sb)}&rsquo;s map covers '
            f'much of the same ground, so these are <a href="{up}{keeper["slug"]}/">{E(sb)}&rsquo;s maps</a>.</p>'
            if keeper else "")
    if t.get("serves"):
        also = [f'<a href="{up}{x["slug"]}/">{E(bare(x["name"]))}</a>' for x in sorted(t["serves"], key=lambda x: x["name"])]
        copy = (f'<p>These maps also serve {", ".join(also[:-1]) + " and " + also[-1] if len(also) > 1 else also[0]}, '
                f'whose buses are the same.</p>')
    drawn_iso = pub.get("drawnOn") or st.get("builtAt")
    drawn = long_date(drawn_iso)
    checked = st.get("checkedAt")
    # "checked" is kept for a person's check (plan item 14, change 9); the program "looks".
    seen = (f'<p>The program last looked for changes in the bus data on {long_date(checked)}. '
            f'When it changes, the maps are redrawn.</p>') if checked and checked != (pub.get("drawnOn") or "") else ""
    again = checked_again(keeper["state"] if keeper else st, pub)
    held = ""
    if st.get("decision") == "hold" and not keeper:
        held = (f'<p class="note">The program tried to redraw these maps on {long_date(st.get("builtAt"))}, but '
                f'{E(held_because(st))}. A person has not looked at this, so these are still the maps from before. '
                f'<a href="https://github.com/{repo}/issues?q=is%3Aissue+is%3Aopen+label%3Aheld">'
                f'Maps held back, on GitHub</a></p>')
    svcs = pub.get("services")
    reach = place_rows(b, pub.get("places"), svcs)
    figs = ""
    v = sheet_version(pub, drawn_iso)
    purpose = {"internal": f"For getting about in {sb}: the streets each bus uses.",
               "external": "For trips out: where each bus goes, and the places on the way."}
    for side, cap in SHEETS:
        cap = cap.format(name=hsb)
        which = f"the {cap[0].lower()}{cap[1:]} map"   # "the buses within Soham map" (design review R22)
        jpg = files.get(f"{side}.jpg") + v
        phone = files.get(f"{side}-1200.jpg")
        pdf = files.get(f"{side}.pdf")
        # A phone loads the 1200-pixel image (C18) when the store has it; the sizes hint says a sheet
        # is the page's full width below 900 px and about half of the 1180 px column above.
        srcset = (f' srcset="{E(phone + v)} 1200w, {E(jpg)} 2400w" sizes="(max-width: 900px) 100vw, 580px"'
                  if phone else "")
        size = sizes.get(f"{side}.pdf" if pdf else f"{side}.jpg")
        mb = f", {size / 1e6:.1f} MB" if size else ""
        # The PDF is the print file (C12); a folder of the older kind has only the 300 dpi JPG. Each
        # link's accessible name carries the map's name, so a screen reader can tell the two pairs
        # apart (design review R22); the visible words come first, so the name contains the label.
        named = f'<span class="vh">: {E(which)},</span>'
        dl = (f'<a class="dl" href="{E(pdf + v)}" download="busmaps-{t["slug"]}-{side}.pdf">'
              f'Download to print{named} <span>A4 PDF{mb}</span></a>' if pdf else
              f'<a class="dl" href="{E(jpg)}" download="busmaps-{t["slug"]}-{side}.jpg">'
              f'Download to print{named} <span>A4 picture{mb}</span></a>')
        alt = sheet_alt(side, hsb, svcs, reach)
        lazy = "" if side == "internal" else ' loading="lazy"'   # the first map is the page's main image
        # The picture's own link is left out of the tab order: "Open full size" is the same link, and
        # two stops for one target was review A-17.
        figs += (f'<figure class="{side}"><h2 class="sheet">{E(cap)}</h2><p class="for">{E(purpose[side])}</p>'
                 f'<a class="sheet" href="{E(jpg)}" tabindex="-1"><img src="{E(jpg)}"{srcset} alt="{E(alt)}" '
                 f'width="2400" height="1697"{lazy}></a>'
                 f'<figcaption>{dl}<a class="full" href="{E(jpg)}">Open full size<span class="vh">: {E(which)}</span></a>'
                 f'</figcaption></figure>')
    printing = (f'<p class="printing"><strong>Printing for someone else?</strong> Print both maps, each on one sheet '
                f'of A4 turned sideways: the first for getting about in {E(sb)}, the second for trips to nearby '
                f'places.</p>')
    report = ask_url(repo, "mistake", name)
    rebuild = ask_url(repo, "rebuild", name)
    # Until the report Worker is set, the buttons need a GitHub account, so the email address stands
    # beside both of them as plain text (design review U-06).
    email_too = "" if REPORT else ' or email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>'
    data = (f' The landmarks considered for this map are <a href="{E(files["landmarks.json"] + v)}">published as data</a>, © OpenStreetMap contributors, under the <a href="{ODBL}">Open Database Licence</a>.'
            if files.get("landmarks.json") else "")
    body = f"""<p class="crumb">{crumb}</p>
<h1>Bus maps for {E(hb)}</h1>
{council_line(t, up)}
<p class="warn">Drawn by a computer on {drawn}, not checked by a person. Check times on <a href="{E(bustimes(name))}">bustimes.org</a> or with the bus company before you travel.</p>
{again}
{held}
{copy}
<p class="printonly">This is a reduced copy. Print-quality A4 PDFs are at {E(PRINTED.split("//")[1] + t["slug"])}</p>
<div class="maps"><div class="sheets">{figs}</div>
{printing}
{f'<section class="svc">{services_html(b, svcs)}{ending_html(pub.get("endingSoon"))}</section>' if svcs else ending_html(pub.get("endingSoon"))}
{f'<section class="reach">{places_html(b, reach, svcs)}</section>' if reach else ""}</div>
<p class="missing">Not shown: school, community and pre-booked buses missing from the open data. <a href="{E(bustimes(name))}">bustimes.org</a> may list them.</p>
{border_note(name, b)}<p class="mistake">Found something wrong? <a href="{E(report)}">Report a mistake</a> or email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>.</p>
{ask}<details class="how"><summary>How these maps are made</summary>
<p>A program drew both maps on {drawn} from the Bus Open Data Service and OpenStreetMap, and nobody checks them before they go up. You can print, share and change them under <a href="{LICENCE}">CC BY 4.0</a>, saying they came from BusMaps.uk.</p>
{seen}
<h3>Fixing a mistake</h3>
<p>{E(where_it_goes())} {PUT_RIGHT}</p>
<p><a class="btn ghost" href="{E(rebuild)}">Corrected a landmark in OpenStreetMap? Ask for these maps to be redrawn</a>{email_too}</p>
<p>The program runs twice a week. It redraws both maps from the latest data, and closes your request with a note saying whether anything changed.</p>
<h3>Which landmarks are drawn</h3>
<p>{E(landmark_rule(lm))} <a href="{OSM_GUIDE}">OpenStreetMap's beginners' guide</a> says how.{data}</p>
</details>
{embed_html(t, files, hsb)}"""
    here = absolute(t["slug"] + "/")
    desc = (f"Free bus maps of {hb}: the buses within the town and to nearby places, from open data."
            + (f" {len(svcs)} bus service{'s' if len(svcs) != 1 else ''}: "
               + ", ".join(s["route"] for s in svcs[:12]) + ("…" if len(svcs) > 12 else "") + "." if svcs else ""))
    img = urllib.parse.urljoin(here, files["internal.jpg"] + v)
    dist = [{"@type": "DataDownload", "name": f"{cap.format(name=sb)}, A4 PDF", "encodingFormat": "application/pdf",
             "contentUrl": urllib.parse.urljoin(here, files[f"{side}.pdf"] + v)}
            for side, cap in SHEETS if files.get(f"{side}.pdf")]
    if svcs:
        dist.append({"@type": "DataDownload", "name": f"Bus services in {b}", "encodingFormat": "application/json",
                     "contentUrl": here + "services.json"})
    if files.get("landmarks.json"):
        dist.append({"@type": "DataDownload", "name": f"Landmarks considered for the {b} map",
                     "encodingFormat": "application/json", "license": ODBL,
                     "creditText": "© OpenStreetMap contributors",
                     "contentUrl": urllib.parse.urljoin(here, files["landmarks.json"] + v)})
    graph = [breadcrumbs(town_crumbs(t)), place_node(t),
             {"@type": "Dataset", "@id": here + "#maps", "name": f"Bus maps for {b}", "description": desc,
              "url": here, "license": LICENCE, "isAccessibleForFree": True, "inLanguage": "en-GB",
              "creator": {"@type": "Organization", "name": "BusMaps.uk", "url": SITE},
              "dateModified": pub.get("drawnOn") or st.get("builtAt"), "spatialCoverage": {"@id": here + "#place"},
              "isBasedOn": ["https://www.bus-data.dft.gov.uk/", "https://www.openstreetmap.org/"],
              "image": img, "distribution": dist}]
    return page(f"{hb} bus maps | BusMaps.uk", body, 1, description=desc, path=t["slug"] + "/",
                image=(img, 2400, 1697, sheet_alt("internal", hsb, None, None)), graph=graph)


def town_crumbs(t):
    """The town page's trail as (name, absolute address), as crumb_html shows it: All towns, the town."""
    return [("All towns", absolute("towns/")), (shown(t["name"]), absolute(t["slug"] + "/"))]


def place_node(t):
    node = {"@type": "Place", "@id": absolute(t["slug"] + "/") + "#place", "name": bare(t["name"])}
    if t["at"]:
        node["geo"] = {"@type": "GeoCoordinates", "latitude": t["at"][0], "longitude": t["at"][1]}
    if t["ltas"]:
        node["containedInPlace"] = {"@type": "AdministrativeArea", "name": t["ltas"][0]}
    return node


def where_text(b, where):
    """Where a bus goes, as a town page prints it: "East Grinstead – Crawley" on every row says the
    town fourteen times, and the page is the town's, so it is left off the front."""
    return spelt(re.sub(r"^" + re.escape(b) + r"\s*[–—-]\s*", "", where or ""))


def ending_html(ending):
    """The routes a town's sheets leave off because the bus data lists them only until a date inside
    28 days (engine 1.2.12, buses-data plan item 15), in the sheet note's words: what the data says,
    never that the bus is withdrawn. One sentence per operator and date, as the sheet groups them."""
    groups = {}
    for e in ending or []:
        if e.get("route") and e.get("ends"):
            groups.setdefault((e.get("operators") or "", e["ends"]), []).append(e["route"])
    out = []
    for (ops, ends), routes in groups.items():
        rs = sorted(routes, key=lambda r: route_key({"route": r}))
        names = rs[0] if len(rs) == 1 else ", ".join(rs[:-1]) + " and " + rs[-1]
        who = f" ({ops})" if ops else ""
        one = len(rs) == 1
        out.append(f'{"Route" if one else "Routes"} {names}{who} {"is" if one else "are"} not shown: the bus data '
                   f'lists {"it" if one else "them"} only until {long_date(ends)}.')
    return f'<p class="note ending">{E(" ".join(out))}</p>' if out else ""


def table_roles(table):
    """The services table with its roles written out (SC-18). On a phone site.css lays its rows out as a
    grid, and a browser may stop telling a screen reader that a table whose display is changed is one."""
    for old, new in (("<table ", '<table role="table" '), ("<thead>", '<thead role="rowgroup">'),
                     ("<tbody>", '<tbody role="rowgroup">'), ("<tr>", '<tr role="row">'),
                     ('<th scope="col">', '<th role="columnheader" scope="col">'),
                     ('<th scope="row">', '<th role="rowheader" scope="row">'),
                     ("<td ", '<td role="cell" '), ("<td>", '<td role="cell">')):
        table = table.replace(old, new)
    return table


def services_html(b, svcs):
    """The sheet's Services panel as an HTML table (plan C18): what a search engine, a screen reader
    or an agent can read without the picture. The number wears the sheet's own colour."""
    rows = ""
    # Sorted by number (plan item 14, change 7; design review R15): the sheet's panel order (12, B2,
    # T5, 112, 117 at Soham) reads as no order at all. services.json keeps the panel's order.
    for s in sorted(svcs, key=route_key):
        style = chip(s.get("colour") or "")
        where = where_text(b, s.get("where"))
        notes = spelt(" · ".join(s.get("notes") or []))
        via = f'<span class="via">{E(notes)}</span>' if notes else ""
        rows += (f'<tr><th scope="row"><span class="num"{style}>{E(s["route"])}</span></th>'
                 f'<td>{E(where)}{via}</td>'
                 f'<td>{E(days_text(s.get("days")))}</td><td class="op">{operator_html(s.get("operator"))}</td></tr>')
    return (f'<h2 id="services">Bus services in {E(b)}</h2>'
            + table_roles(
                f'<table class="services"><caption>Bus services and operating days, not departure times</caption>'
                f'<thead><tr><th scope="col">Bus</th><th scope="col">Where it goes</th>'
                f'<th scope="col">Days</th><th scope="col">Bus company</th></tr></thead><tbody>{rows}</tbody></table>') +
            f'<p class="small">For times, each bus company&rsquo;s name links to its buses on bustimes.org. '
            f'These are the services printed on the map, also <a href="services.json">published as data</a>.</p>')


def service_places(route, places):
    """One service's places (plan C19), in order outward from the town: the names along every spoke
    that carries its badge, in the sheet's spoke order, each once. A service drawn only on the
    internal sheet has none."""
    out = []
    for sp in places or []:
        if str(route) in sp.get("routes", []):
            out += [p for p in sp.get("places", []) if p not in out]
    return out


def place_rows(b, places, svcs):
    """The page's "Places you can reach by bus" (plan C19): [(place, [route, ...])], A to Z, each
    place's buses in the Services panel's order and then any other badge in spoke order. The town
    itself is left out; a name on several spokes is one row."""
    order = [s["route"] for s in svcs or []]
    rows = {}
    for sp in places or []:
        for p in sp.get("places", []):
            if p.strip().lower() == b.lower():
                continue
            rs = rows.setdefault(p, [])
            rs += [r for r in sp.get("routes", []) if r not in rs]
    def rank(r):
        return order.index(r) if r in order else len(order)   # stable: other badges keep spoke order
    return [(p, sorted(rs, key=rank)) for p, rs in sorted(rows.items(), key=lambda kv: (kv[0].lower(), kv[0]))]


def bus_places_html(b, rows, few):
    """The places the buses of a town without a map reach (Peter, 16 December 2026), as places_html
    lists a mapped town's. There is no sheet to name and no colour to wear, and a place reached only by
    services with a few journeys a week (`few`, their numbers) says so, because without a sheet nothing
    else on the page would stop a reader planning on it."""
    body = ""
    for p, rs in rows:
        nums = " ".join(f'<span class="num">{E(r)}</span>' for r in rs)
        note = '<span class="via">a few journeys a week</span>' if all(r in few for r in rs) else ""
        body += f'<tr><th scope="row">{E(spelt(p))}{note}</th><td>{nums}</td></tr>'
    table = (f'<table class="places"><thead><tr><th scope="col">Place</th><th scope="col">Buses</th></tr></thead>'
             f'<tbody>{body}</tbody></table>')
    if len(rows) > FOLD_PLACES:         # High Wycombe's 71 rows were six phone screens (SC-06)
        table = f'<details class="fold"><summary>Show all {len(rows)} places</summary>{table}</details>'
    return (f'<h2 id="places">Places you can reach by bus from {E(b)}</h2>{table}'
            f'<p class="small">The main places on each bus&rsquo;s usual route, not every stop. Not every journey '
            f'goes all the way.</p>')


def places_html(b, rows, svcs):
    """The places the external sheet names as a table, one row a place with its buses (plan C19):
    the sheet's text alternative (review A-03), and what a search for a village finds. No via list:
    a long row hides the table's columns, and the sheet's own order is in services.json."""
    colour = {s["route"]: s.get("colour") or "" for s in svcs or []}
    body = ""
    for p, rs in rows:
        nums = " ".join(f'<span class="num"{chip(colour.get(r, ""))}>{E(r)}</span>' for r in rs)
        body += f'<tr><th scope="row">{E(spelt(p))}</th><td>{nums}</td></tr>'
    return (f'<h2 id="places">Places you can reach by bus from {E(b)}</h2>'
            f'<table class="places"><thead><tr><th scope="col">Place</th><th scope="col">Buses</th></tr></thead>'
            f'<tbody>{body}</tbody></table>'
            f'<p class="small">The places named on the map of buses from {E(b)} to nearby places. '
            f'The order each bus calls in is <a href="services.json">published as data</a>.</p>')


def chip(col):
    """A bus number's style: its sheet colour, with white or ink by contrast (C18)."""
    return f' style="background:{col};color:{ink_on(col)}"' if HEX.match(col or "") else ""


def services_doc(t, svcs):
    """<slug>/services.json: the Services panel as data, with what it is and its licence."""
    pub = t["state"].get("published") or {}
    places = pub.get("places")
    return {"schema": SCHEMA, "town": t["name"], "page": absolute(t["slug"] + "/"), "drawnOn": pub.get("drawnOn"),
            "about": "The bus services listed in the Services panel of this town's map, drawn automatically "
                     "from the Bus Open Data Service"
                     + (", each with `places`, the places its line on the map of buses to nearby places "
                        "names, in order outward from the town, the last being where it ends"
                        if places is not None else "")
                     + ". `days` is a display string, not a code to parse. No person has checked them: "
                       "check times with the operator before you travel.",
            "licence": LICENCE, "attribution": ATTRIBUTION, "sourceLicence": OGL,
            "services": [dict({k: s.get(k) for k in ("route", "operator", "where", "days", "notes", "colour")},
                              **({"places": service_places(s["route"], places)} if places is not None else {}))
                         for s in svcs]}


def lists_buses(t):
    """Whether a town without a map has its buses to list: not for a kind in LINKS_ONLY, nor for a
    town not rebuilt since the list was first recorded."""
    kind = t["state"].get("kind")
    return bool(t["state"].get("buses")) and kind in NOT_DRAWN and kind not in LINKS_ONLY


def thin(t):
    """A page with neither a map nor a list of buses, which only sends a reader elsewhere: it asks not to
    be indexed and is not in the sitemap, but stays in towns.json and the A to Z (M-03)."""
    return not t.get("drawn") and not lists_buses(t)


def known_buses_html(b, st):
    """The buses of a town without a map (Peter, 16 December 2026): number, days and operator from the
    build that did not draw it, or whose first map is held, in the order of the services table, with
    where each goes and the places reached when the build recorded them (engine 1.2.4 on). No colour,
    since there is no sheet for it to match. Empty for a kind in LINKS_ONLY, and for a town not
    rebuilt since the list was first recorded."""
    buses = st.get("buses")
    if not lists_buses({"state": st}):
        return ""
    rows, goes = "", any(s.get("where") for s in buses)
    for s in sorted(buses, key=lambda s: (route_key(s), s.get("operator") or "")):
        notes = (["book before you travel"] if s.get("book") else []) + (
            ["a few journeys a week"] if s.get("few") else []) + (
            [f"in the bus data until {long_date(s['until'])}"] if s.get("until") else [])
        note = f'<span class="via">{E(" · ".join(notes))}</span>' if notes else ""
        where = f'<td>{E(where_text(b, s.get("where")) or "See the bus company")}</td>' if goes else ""
        rows += (f'<tr><th scope="row"><span class="num">{E(s["route"])}</span></th>{where}'
                 f'<td>{E(days_text(s.get("days")) or ("" if notes else "See the bus company"))}{note}</td>'
                 f'<td class="op">{operator_html(s.get("operator"))}</td></tr>')
    few = {s["route"] for s in buses if s.get("few")} - {s["route"] for s in buses if not s.get("few")}
    # "Great Shelford" is no trip out of Great Shelford and Stapleford.
    own = {p.strip().lower() for p in re.split(r" and | with ", b)}
    reach = [r for r in place_rows(b, st.get("busPlaces"), sorted(buses, key=route_key)) if r[0].lower() not in own]
    places = f'<section class="reach">{bus_places_html(b, reach, few)}</section>' if reach else ""
    col = '<th scope="col">Where it goes</th>' if goes else ""
    lookup = "its times" if goes else "where each bus goes and its times"
    # The caption is services_html's, word for word. The heading leaves the town to the page's own
    # heading, "Buses in <town>", just above it (both Peter, 16 December 2026).
    return (f'<h2 id="services">Bus services</h2>'
            + table_roles(
                f'<table class="services"><caption>Bus services and operating days, not departure times</caption>'
                f'<thead><tr><th scope="col">Bus</th>{col}<th scope="col">Days</th>'
                f'<th scope="col">Bus company</th></tr></thead><tbody>{rows}</tbody></table>') +
            f'<p class="small">From the Bus Open Data Service, not checked by a person. For {lookup}, '
            f'the bus company&rsquo;s name links to bustimes.org. Not shown: school, community and pre-booked buses '
            f'missing from the open data.</p>{places}')


def refused_page(t, auth, repo, up="../", ask=""):
    """A town without a map (SC-06, SC-07): why, in the first sentence; the maps near it; where else to
    look; then the report line, and the buses the build had. Over half the pages will be this one."""
    name, b, hb, st = t["name"], bare(t["name"]), shown(t["name"]), t["state"]
    crumb = crumb_html(t, up)
    kind = st.get("kind") or "other"
    why = NOT_DRAWN.get(kind, NOT_DRAWN["other"])
    ends = []
    for d in st.get("datedEnd") or []:
        m = re.match(r"(\S+) \(([^)]*)\) ends (\d{8})", d)
        if m:
            # Review C-05: the date may be only how far the operator has published, so the page says
            # what the data lists, as the drawn page's "not shown" note does, not that the route ends.
            ends.append(f"he bus data lists route {m.group(1)} ({m.group(2)}) only until "
                        f"{long_date(dt.datetime.strptime(m.group(3), '%Y%m%d').date().isoformat())}")
    if kind == "census" and ends:
        why = "T" + "; t".join(ends) + ", so a map drawn now would soon be wrong. The program tries again when the bus data changes."
    report = ask_url(repo, "mistake", name, sheet="The web page")
    items = authority_items(auth, t["ltas"], t.get("districts"))
    items.append(f'<li><a href="{E(bustimes(name))}">Search bustimes.org for buses in {E(b)}, with times</a></li>')
    none = ("" if len(items) > 1 else
            f'<p>I know of no bus map published by its council. <a href="{up}directory/index.html">The council bus maps</a> lists every council&rsquo;s.</p>')
    # "Not yet" (Peter, 16 December 2026), but not of a town that has had a map (withdrawn) or has one
    # held back (S5). That a map may come one day is said once, on About, not on every page (SC-07).
    had = kind in ("withdrawn", "S5")
    lead = f"There is no BusMaps.uk map of {b} at the moment." if had else f"There is not yet a BusMaps.uk map of {b}."
    known = known_buses_html(b, st)
    reach = 'id="places"' in known
    # "Where to find buses" is a page that only sends people elsewhere; one that lists the buses is
    # "Buses in <town>", and says so before its links (Peter, 16 December 2026).
    title, about = f"Where to find buses in {hb}", "These show its buses:"
    desc = f"Where to find the buses of {hb}, which " + ("has no BusMaps.uk map at the moment." if had
                                                         else "does not yet have a BusMaps.uk map.")
    below = ""
    if known:
        title = f"Buses in {hb}"
        below = "Its buses and the places they reach are listed below. " if reach else "Its buses are listed below. "
        about = "For other maps and times, see:"
        desc = (f"The buses of {hb}: where each one goes, the days it runs and the places you can reach." if reach
                else f"The buses of {hb}, with the days each one runs and who runs it.")
    looked = long_date(st.get("checkedAt") or st.get("builtAt"))
    looked = f"The program last looked on {looked}." if looked else ""
    def link(o, text):
        return f'<a href="{up}{o["slug"]}/index.html">{E(text)}</a>'
    on = t.get("onMaps") or []
    # "Fordham is on the Soham maps": the three nearest, when more than three name it
    on = sorted(on, key=lambda o: miles(t["at"], o["at"]))[:NEAR_MOST]
    nearby = ""
    if on:
        nearby = f"{E(b)} is on the {and_list([link(o, bare(o['name'])) for o in on])} maps. "
    others = [(m, o) for m, o in t.get("near") or [] if o not in on]
    if others:
        nearby += ("Other BusMaps.uk maps nearby: " if on else "BusMaps.uk maps nearby: ") + ", ".join(
            f"{link(o, shown(o['name']))} ({how_far(m)})" for m, o in others) + "."
    nearby = f'<p class="near">{nearby.strip()}</p>' if nearby else ""
    body = f"""<p class="crumb">{crumb}</p>
<h1>{E(title)}</h1>
{council_line(t, up)}
<p class="lead">{E(lead)} {E(why)}</p>
<p>{E((below + looked).strip())}</p>
{nearby}
<p>{about}</p>
<ul class="links">{"".join(items)}</ul>
{none}
<p class="mistake">Found something wrong? <a href="{E(report)}">Report a mistake</a> or email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>.</p>
{known}
{ask}"""
    return page(f"{hb} buses | BusMaps.uk", body, 1,
                description=desc, noindex="follow" if thin(t) else False,
                path=t["slug"] + "/", graph=[breadcrumbs(town_crumbs(t)), place_node(t)])


# The home page's map. A plain equirectangular projection with longitude shrunk by cos(53.5 N),
# England's middle: across 50 to 56 N it is out by a few per cent at the ends, which a map for
# pointing at a town does not show. Units are hundredths of a degree of latitude. townmap.js reads
# the same three numbers from the <svg>, so the dots it draws land on the outline drawn here.
MAP_K, MAP_LON0, MAP_LAT1 = 0.5948, -6.5, 56.0


def town_point(fp, listed):
    """Where a town's dot goes: the centre its last build chose, else its ONS point."""
    c = (fp or {}).get("centre")
    if c:
        return round(float(c[0]), 3), round(float(c[1]), 3)
    if listed and listed.get("lat") and listed.get("lon"):
        return round(float(listed["lat"]), 3), round(float(listed["lon"]), 3)
    return None


def outline_svg(outline):
    """The outline as two path strings (land rings filled, open coast stroked) and a viewBox."""
    def pt(p):
        return f"{(p[1] - MAP_LON0) * MAP_K * 100:.1f} {(MAP_LAT1 - p[0]) * 100:.1f}"
    rings = (outline or {}).get("rings", [])
    lines = (outline or {}).get("lines", [])
    fill = "".join("M" + "L".join(pt(p) for p in r) + "Z" for r in rings)
    stroke = "".join("M" + "L".join(pt(p) for p in r) for r in lines)
    allp = [p for r in rings + lines for p in r] or [[50.0, -6.0], [55.8, 1.8]]
    xs = [(p[1] - MAP_LON0) * MAP_K * 100 for p in allp]
    ys = [(MAP_LAT1 - p[0]) * 100 for p in allp]
    pad = 6
    box = f"{min(xs) - pad:.0f} {min(ys) - pad:.0f} {max(xs) - min(xs) + 2 * pad:.0f} {max(ys) - min(ys) + 2 * pad:.0f}"
    return fill, stroke, box


# What a search that finds nothing says (plan item 14, change 4; design review R4, task 5, which no
# reviewer completed): the rule, then where else to look. It states the town list's own rule (two
# regular routes within 1 km), not "towns, not cities", because York and Leeds qualify.
NOT_LISTED = ('BusMaps.uk covers towns and other built-up places in England with at least two regular bus routes '
              'near their centre, and is adding them in stages, so yours may not be here yet. Check the spelling, look in '
              '<a href="{up}towns/index.html">All towns, A to Z</a> or <a href="{up}directory/index.html">the council '
              'bus maps</a>, or email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>.')


def find_html(up, near=False):
    """The search box (assets/search.js), on the home page and every A to Z page (SC-01, SC-05). Without
    the script it is a link to the A to Z, whose letters work without it."""
    button = '\n<button type="button" id="near" class="btn ghost" hidden>Towns near me</button>' if near else ""
    return f"""<form class="find" role="search" action="{up}towns/index.html">
<label for="q">Find a town</label>
<input id="q" type="search" autocomplete="off" placeholder="Town name">{button}
</form>
<p id="found" class="vh" role="status"></p>
<ul id="hits" class="hits"></ul>
<template id="nohit">{NOT_LISTED.format(up=up)}</template>"""


def find_script(up):
    return f"""<script src="{up}assets/search.js"></script>
<script>BM.box(document.getElementById("q"),document.getElementById("hits"),document.getElementById("nohit"),document.getElementById("found"))</script>"""


def js_file(name, data):
    return f"var {name}=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"


def search_files(towns, places, routes):
    """(towns/index.js, towns/places.js), whose shapes assets/search.js states. The towns with most bus
    routes come first (`routes`, name -> the town list's count), so of 71 names that fit "north" equally
    Northampton is not the last. A place is left out where a town with a page has its name nearby,
    because the town itself is the better answer."""
    order = sorted(towns, key=lambda t: (-routes.get(t["name"], 0), bare(t["name"]).lower(), t["name"]))
    at = {t["name"]: i for i, t in enumerate(order)}
    rows, by_bare = [], {}
    for t in order:
        b, full = bare(t["name"]), shown(t["name"])
        by_bare.setdefault(b.lower(), []).append(t)
        rows.append([b, t["slug"], 1 if t["drawn"] else 0] + list(t["at"] or (None, None))
                    + ([full[len(b) + 2:]] if full != b else []))
    found = []
    for key in sorted(places):
        name, on, reached = places[key]
        def other(t):
            return not any(x["at"] and t["at"] and miles(x["at"], t["at"]) <= SAME_PLACE_MILES
                           for x in by_bare.get(key, []))
        on, reached = [t for t in on if other(t)], [t for t in reached if other(t)]
        if on or reached:
            found.append([name, sorted(at[t["name"]] for t in on), sorted(at[t["name"]] for t in reached)])
    return js_file("TOWNS", rows), js_file("PLACES", found)


def sheet_version(pub, drawn):
    """The ?v= of every link to a town's sheets. The files keep fixed names and Cloudflare keeps each
    address for a day, so the address must change with every published build. The date alone did not: on
    23 December 2026 a second build in one day was hidden behind the first. `version` is
    upload_sheets.py's hash of the published files; sheets published before it was kept (23 December
    2026) are told apart by their feed, engine and file sizes, which publish.py records with them."""
    token = pub.get("version")
    if not token and pub:
        known = {k: pub.get(k) for k in ("drawnOn", "feed", "engine", "files")}
        token = hashlib.sha256(json.dumps(known, sort_keys=True).encode()).hexdigest()[:12]
    return "?" + urllib.parse.urlencode({"v": "-".join(x for x in (drawn, token) if x)})


def sample_town(towns):
    """The town whose map the home page shows (plan item 14, change 3; design review D3, unanimous):
    a town with its own sheets, not held, with the most services, then A to Z, so it follows the
    state and no person picks it."""
    can = [t for t in towns if t["drawn"] and not t.get("keeper") and t.get("files", {}).get("internal.jpg")
           and t["state"].get("decision") != "hold"]
    return min(can, key=lambda t: (-len((t["state"].get("published") or {}).get("services") or []), t["name"]),
               default=None)


def sample_html(t):
    if not t:
        return ""
    pub = t["state"].get("published") or {}
    v = sheet_version(pub, pub.get("drawnOn"))
    def at(f):
        u = t["files"][f]
        return (u if re.match(r"^https?://", u) else f'{t["slug"]}/{u}') + v
    phone = t["files"].get("internal-1200.jpg")
    src = at("internal-1200.jpg") if phone else at("internal.jpg")
    hb = shown(t["name"])
    return (f'<figure class="sample"><a href="{t["slug"]}/index.html" tabindex="-1">'
            f'<img src="{E(src)}" alt="{E(sheet_alt("internal", hb, None, None))}" width="2400" height="1697" loading="lazy"></a>'
            f'<figcaption>One of the maps: <a href="{t["slug"]}/index.html">buses within {E(hb)}</a>, drawn by the program '
            f'on {long_date(pub.get("drawnOn"))}. Each town with maps also has one of its buses to nearby places.</figcaption></figure>')


def home_page(towns, last, outline=None, ask=""):
    drawn = sum(1 for t in towns if t["drawn"])
    run = (f'<p class="small">The maps were last brought up to date on {long_date(last.get("today"))}.</p>'
           if last.get("today") else "")
    fill, stroke, box = outline_svg(outline)
    # The map's figure is hidden until townmap.js runs, so without the script the page is the search and
    # the A to Z, as before. The dots are not links (townmap.js says why). The towns with no map are drawn
    # last, on top, so England never looks more mapped than it is (SC-03).
    tmap = f"""<figure id="tm" class="townmap" hidden>
<svg id="tm-svg" viewBox="{box}" data-k="{MAP_K}" data-lon0="{MAP_LON0}" data-lat1="{MAP_LAT1}" role="img" aria-label="A map of England with a dot for each town with a page. To find a town by name, use the search or the A to Z.">
<path class="land" d="{fill}"/><path class="coast" d="{stroke}"/>
<g id="tm-yes" class="dot yes"></g><g id="tm-no" class="dot no"></g>
<circle id="tm-ring" class="ring" r="0" style="display:none"/><circle id="tm-me" class="me" r="0" style="display:none"/>
</svg>
<div class="tm-zoom"><button type="button" id="tm-in" aria-label="Zoom in">+</button><button type="button" id="tm-out" aria-label="Zoom out">−</button><button type="button" id="tm-reset" aria-disabled="true">All of England</button></div>
<a id="tm-tip" class="tip" hidden></a>
<figcaption><span><span class="key yes"></span>{drawn:,} with maps</span> <span><span class="key no"></span>{len(towns) - drawn:,} without</span> <span class="small">Point at a town, or tap it. Zoom with the buttons, two fingers, or the mouse wheel with Ctrl held. Outline © OpenStreetMap contributors.</span></figcaption>
</figure>"""
    body = f"""<div class="home"><div>
<h1>Bus maps for towns in England</h1>
<p class="lead">Two A4 maps for each town the program can draw: the buses within it, and the buses to nearby places. They are free to print, share and reuse.</p>
<p class="who">Run by one volunteer. A program draws every map from published bus data and no person checks it, so check before you travel. <a href="about/index.html">About this site</a>.</p>
{find_html("", near=True)}
<p>Maps are ready for {drawn:,} town{'s' if drawn != 1 else ''} so far, of the {len(towns):,} with a page. <a href="towns/index.html">All towns, A to Z</a>. For a town without a map, <a href="directory/index.html">the council bus maps</a> lists what each council publishes.</p>
{run}
</div>
<div class="pictures">{sample_html(sample_town(towns))}
{tmap}</div>
{ask}</div>
{find_script("")}
<script src="assets/townmap.js"></script>"""
    org = {"@type": "Organization", "@id": SITE + "#org", "name": "BusMaps.uk", "url": SITE,
           "logo": absolute("assets/busmaps-avatar-1024.png"), "email": "info@busmaps.uk"}
    site = {"@type": "WebSite", "@id": SITE + "#site", "name": "BusMaps.uk", "url": SITE, "inLanguage": "en-GB",
            "publisher": {"@id": SITE + "#org"},
            "description": "Free A4 bus maps for towns in England, drawn automatically from open data."}
    return page("BusMaps.uk: bus maps for towns in England", body, 0,
                description="Free A4 bus maps for towns in England, drawn automatically from open data.",
                path="", graph=[site, org])


def by_letter(towns):
    """{letter: [towns]}, in order; a name that starts with no letter goes under "0-9"."""
    groups = {}
    for t in towns:
        l = bare(t["name"])[:1].upper()
        groups.setdefault(l if re.match("[A-Z]$", l) else "0-9", []).append(t)
    return dict(sorted(groups.items()))


def az_list(ts, up):
    return '<ul class="az">' + "".join(
        ("<li>" if t["drawn"] else '<li class="no">') + f'<a href="{up}{t["slug"]}/index.html">{E(shown(t["name"]))}</a>'
        + ("" if t["drawn"] else ' <span class="nomap">no map yet</span>') + "</li>" for t in ts) + "</ul>"


def letter_bar(groups, up, here=None):
    return '<p class="letters" role="group" aria-label="Towns, A to Z">' + "".join(
        f'<a href="{up}towns/{l.lower()}/index.html" aria-current="page">{l}</a>' if l == here else
        f'<a href="{up}towns/{l.lower()}/index.html">{l}</a>' for l in groups) + "</p>"


# "Towns with maps only": hidden without the script, and carried from letter to letter in the address,
# because the site keeps nothing on the reader's device (privacy_page).
MAPS_ONLY = """<p class="only"><label hidden><input type="checkbox" id="only"> Towns with maps only</label></p>"""
MAPS_ONLY_JS = """<script>(function(){var c=document.getElementById("only"),L=document.querySelectorAll(".letters a");
function set(){document.body.classList.toggle("mapsonly",c.checked);L.forEach(function(a){a.hash=c.checked?"maps":""})}
c.parentNode.hidden=false;c.checked=location.hash==="#maps";c.addEventListener("change",function(){history.replaceState(null,"",c.checked?"#maps":location.pathname);set()});set()})()</script>"""


def az_pages(towns):
    """{address: page} for the A to Z (SC-05): /towns/, and a page a letter, /towns/b/, each with the
    letters, the search and the switch. One page of 3,384 towns was 135 phone screens long."""
    groups = by_letter(towns)
    marked = '<p class="small">A town marked <span class="nomap">no map yet</span> has a page saying why, and where else to look.</p>'
    drawn = sum(1 for t in towns if t["drawn"])
    whole = len(towns) <= AZ_ONE_PAGE
    lists = "".join(f'<h2 id="{l}">{l}</h2>{az_list(ts, "../")}' for l, ts in groups.items()) if whole else ""
    body = f"""<h1>All towns, A to Z</h1>
<p>{len(towns):,} town{'s' if len(towns) != 1 else ''} with a page so far, {drawn:,} of them with maps.{'' if whole else ' Choose the letter your town starts with, or type its name.'}</p>
{find_html("../")}
{letter_bar(groups, "../")}
{marked + MAPS_ONLY + lists if whole else ""}
{find_script("../")}{MAPS_ONLY_JS if whole else ""}"""
    out = {"towns/": page("All towns | BusMaps.uk", body, 1, path="towns/",
                          description="Every town in England with a BusMaps.uk page, A to Z.",
                          graph=[breadcrumbs([("England", SITE), ("All towns", absolute("towns/"))])])}
    for l, ts in groups.items():
        n = sum(1 for t in ts if t["drawn"])
        path = f"towns/{l.lower()}/"
        body = f"""<p class="crumb"><a href="../index.html">All towns</a> › <span aria-current="page">{l}</span></p>
<h1>Towns: {l}</h1>
{letter_bar(groups, "../../", here=l)}
<p>{len(ts):,} town{'s' if len(ts) != 1 else ''}, {n:,} with maps.</p>
{marked}
{MAPS_ONLY}
{az_list(ts, "../../")}
{letter_bar(groups, "../../", here=l)}
{find_html("../../")}
{find_script("../../")}{MAPS_ONLY_JS}"""
        out[path] = page(f"Towns beginning with {l} | BusMaps.uk", body, 2, path=path,
                         description=f"The towns in England beginning with {l} that have a BusMaps.uk page, {n:,} of them with maps.",
                         graph=[breadcrumbs([("England", SITE), ("All towns", absolute("towns/")), (l, absolute(path))])])
    return out


def councils_js(auth, listed, towns):
    """directory/councils.js, the council lookup's data (plan item 14, change 2): every place in the
    town list, with the authorities whose area it is in and, if it has one, its page. A script rather
    than JSON, so the lookup works from disk too; the directory page loads it on first use."""
    order = sorted(auth.rows, key=str.lower)
    at = {l: i for i, l in enumerate(order)}
    pages = {t["name"]: t["slug"] for t in towns}
    rows = []
    for name in sorted(listed, key=lambda n: (bare(n).lower(), n.lower())):
        ls = [at[l] for l in auth.ltas(DISTRICT.get(name, ""))]
        if ls:
            rows.append([shown(name), ls] + ([pages[name]] if name in pages else []))
    data = {"councils": [[l, anchor(l)] for l in order], "places": rows}
    return "var COUNCILS=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"


def directory_page(auth, towns):
    ours = {}
    for t in towns:
        for l in t["ltas"]:
            ours.setdefault(l, []).append(t)
    rows, letters = "", {}
    for lta in sorted(auth.rows, key=str.lower):
        drawn = [t for t in ours.get(lta, []) if t["drawn"]]
        links = ", ".join(f'<a href="../{t["slug"]}/index.html">{E(shown(t["name"]))}</a>' for t in drawn)
        # Up to OURS_INLINE towns are listed in a line; past that (a county, once all of England is
        # drawn) the line is a count that opens to the list, so no council's entry grows a paragraph.
        if not drawn:
            mine = ""
        elif len(drawn) <= OURS_INLINE:
            mine = f'<p class="small">BusMaps.uk maps here: {links}</p>'
        else:
            mine = f'<details class="ours small"><summary>BusMaps.uk maps here: {len(drawn)} towns</summary><p>{links}</p></details>'
        letters.setdefault(lta[:1].upper(), anchor(lta))
        rows += f'<section class="lta" id="{anchor(lta)}"><h2>{E(lta)}</h2>{authority_maps(auth, [lta], "../")}{council_note(auth, lta)}{mine}</section>'
    # One date line for the page, in place of the same date under every entry (plan item 14, change 2).
    # A person read the pages once and the program reads them every build, for links to maps alone, so the
    # line says which was which; a council the program could not vouch for has its own date (council_note).
    surveyed = sorted({r["checked"] for r in auth.rows.values() if r.get("checked")})
    read = sorted({council_read(auth, l)[0] for l in auth.rows if council_read(auth, l)[0]})
    if not read:
        when = ""
    elif read[-1] <= surveyed[-1]:
        when = (f"Each council&rsquo;s pages were last read on {long_date(read[0])}"
                + (f" (the last of them on {long_date(read[-1])})" if len(read) > 1 else "") + ".")
    else:
        when = (f"The councils&rsquo; pages were last read on {long_date(read[-1])}, by a program that looks only for links to "
                f"maps that have come or gone. They were first read, for the maps each council publishes, on {long_date(surveyed[0])}. Where the links have "
                f"changed, or the program could not open a page, the council&rsquo;s entry says so, with the date it was last read.")
    if LINKS.get("checked"):
        when += (f" Every link was last tested by the program on {long_date(LINKS['checked'])}; where a page has gone, "
                 f"the council&rsquo;s home page is linked instead.")
    index = "".join(f'<a href="#{a}">{l}</a>' for l, a in sorted(letters.items()))
    body = f"""<h1>Council bus maps</h1>
<p class="lead">Where a town has no map here, its council's website is the next place to look. Here is what each council or combined authority in charge of buses in England publishes: a map of its bus network, maps of its towns, or a page of bus information.</p>
<p class="small">{when}</p>
<form class="find" role="search" onsubmit="return false">
<label for="cq">Start typing your town to find its council</label>
<input id="cq" type="search" autocomplete="off" placeholder="Town name">
</form>
<p id="cfound" class="vh" role="status"></p>
<ul id="chits" class="hits"></ul>
<p class="letters" role="group" aria-label="Councils, A to Z">{index}</p>
<div class="dir">{rows}</div>
<script src="../assets/search.js"></script>
<script>
(function(){{var q=document.getElementById("cq"),h=document.getElementById("chits"),say=BM.sayer(document.getElementById("cfound")),asked=false;
function find(){{if(!window.COUNCILS)return;var v=BM.norm(q.value);h.innerHTML="";say("");if(v.length<2)return;
var C=COUNCILS.councils,all=BM.find(COUNCILS.places,v,function(p){{var k=p[0].split(", ");return [k[0],k[1]]}}),n=all.length;
say(n?n+(n===1?" place found.":" places found."):"No place found.");
all.slice(0,12).forEach(function(p){{
var li=document.createElement("li");li.appendChild(document.createTextNode(p[0]+": "));
p[1].forEach(function(c,k){{if(k)li.appendChild(document.createTextNode(", "));var a=document.createElement("a");a.href="#"+C[c][1];a.textContent=C[c][0];li.appendChild(a)}});
if(p[2]){{li.appendChild(document.createTextNode(" · "));var o=document.createElement("a");o.href="../"+p[2]+"/index.html";o.textContent="its page here";li.appendChild(o)}}
h.appendChild(li)}});
if(n>12){{var m=document.createElement("li");m.className="none";m.textContent="Showing 12 of "+n+". Keep typing.";h.appendChild(m)}}
if(!n){{var li=document.createElement("li");li.textContent="No place called “"+q.value.trim()+"” in the town list. Look for its council in the A to Z below.";h.appendChild(li)}}}}
q.addEventListener("input",function(){{if(!asked){{asked=true;var s=document.createElement("script");s.src="councils.js";s.onload=find;document.body.appendChild(s)}}find()}});
}})();
</script>"""
    return page("Council bus maps | BusMaps.uk", body, 1,
                description="The bus maps published by each council in charge of buses in England.",
                path="directory/", graph=[breadcrumbs([("England", SITE), ("Council bus maps", absolute("directory/"))])])


def about_page(last, story=True):
    statements = "\n".join(f"<li>{E(src)}: “{E(st)}”</li>" for src, st in STATEMENTS)
    body = f"""<h1>About these maps</h1>
<p>Every map here is drawn by a program, from open data, with no person checking it. Each town the program can draw gets two A4 sheets: the buses within the town, on its streets, and the buses from the town to the places they go. A town is redrawn when its buses change, when someone asks after fixing a landmark in OpenStreetMap, and at least every ninety days.</p>
<h2 id="no-map">Towns without a map</h2>
<p>Many towns have a page here but no map, because the program could not draw one that was clear and right. Each of those pages says why, and most of them list the town's buses. I hope to find ways to draw more of these towns in future, but I can't say which or when.</p>
<h2 id="who">Who is behind this</h2>
<p>BusMaps.uk is run by me, Peter Cooper, as a volunteer, with no funding and no company behind it. I started it because good bus maps make buses easier to use, and many towns in England don't have a current one. I also enjoy using AI to do useful things. The maps on this site are a starting point. A program draws them with no person checking them, so they will sometimes be wrong or awkward, and I hope to make them better over time.</p>
<p>{INDEPENDENT}</p>
<p>One person can only take this so far, so I'd love to hear from anyone who might want to take the whole project on and carry it forward. I'd also like to hear from anyone who cares about the map for their own town, whether that's a council, a bus operator, a community group or a keen local. My original idea was maps checked and shaped by the people who know the town, and I can't promise anything, but it may still be worth doing. If either sounds like you, or if you've found a mistake, please email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>.</p>
<p class="small">If you're curious how this is made, how AI is and isn't involved, and where it might go next, there is <a href="story/index.html">a longer note about the project</a>.</p>
<h2>Where the data comes from</h2>
<p>The buses, routes and times come from the <a href="https://www.bus-data.dft.gov.uk/">Bus Open Data Service</a>, which every operator of a local bus service in England must publish to, under the Open Government Licence v3.0. The streets and places come from <a href="https://www.openstreetmap.org/">OpenStreetMap</a>, © OpenStreetMap contributors, under the Open Database Licence. Bus stops come from NaPTAN, the Department for Transport's national register of bus stops, and town names and centres from the Office for National Statistics' index of place names.</p>
<h2 id="england">England only</h2>
<p>Every town here is in England, because the Bus Open Data Service is for local buses in England. Its data does reach over the border, with buses that cross into Wales or Scotland and a few that run there, but no town in Scotland, Wales or Northern Ireland has a page. Near the border a map may show no streets on the far side, because the street data used covers England only.</p>
<h2 id="accessibility">Accessibility</h2>
<p>Each town's page gives, as ordinary text, a table of its bus services and a table of the places you can reach by bus, with the buses that go there. The two maps are pictures, and their PDFs are not set up for screen readers. The streets each bus uses and the landmarks are shown only on the maps.</p>
<p>If you need something from a map in another form, or any part of this site is hard to use, email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a> and I will try to help.</p>
<h2 id="reuse">Reusing the maps</h2>
<p>The maps, the town pages and the services and towns data are © Peter Cooper, who publishes them as BusMaps.uk, and licensed under <a href="{LICENCE}">Creative Commons Attribution 4.0</a>: print them, share them and change them, saying where they came from and keeping the statements below. Each town's list of the landmarks considered for its map, <code>landmarks.json</code>, is OpenStreetMap data, so it is licensed under the <a href="{ODBL}">Open Database Licence 1.0</a> instead, © OpenStreetMap contributors.</p>
<p>The pipeline that builds the maps and this site is open source, under the MIT licence, at <a href="https://github.com/PeterC66/busmaps">github.com/PeterC66/busmaps</a>, which also keeps the record of every town's last build. The program that draws the maps is published at <a href="{ENGINE}">github.com/PeterC66/claude-skills</a> under the Business Source License 1.1, which allows non-commercial use and becomes the Apache License 2.0 on 9 August 2030.</p>
<h2 id="sources">Sources and licences</h2>
<p>The bus data, bus stops and place names are used under the <a href="{OGL}">Open Government Licence v3.0</a>, and the streets and places under the <a href="https://www.openstreetmap.org/copyright">Open Database Licence</a>. Each source asks for this statement:</p>
<ul>
{statements}
</ul>"""
    return page("About | BusMaps.uk", body, 1, path="about/",
                description="How BusMaps.uk draws its bus maps, where the data comes from, and who runs it.",
                graph=[breadcrumbs([("England", SITE), ("About", absolute("about/"))])])


def privacy_date(fb, state):
    """The privacy page's date. The feedback section appears by itself when the window opens, so from then
    the page has changed on that day."""
    return max(PRIVACY_CHANGED, fb["opens"]) if state else PRIVACY_CHANGED


# Text agreed by Peter on 14 December 2026. It stays after the window closes, while the answers are held.
FEEDBACK_PRIVACY = """<h2 id="feedback">The feedback form</h2>
<p>While feedback is open, <em>Give feedback</em> takes you to a Google Form. It does not ask for your name or email address, and you don't need to sign in. Please put nothing in your answers that identifies you or anyone else.</p>
<p>I am responsible for the answers. I use them only to improve the maps and the site, and the law calls the basis for this "legitimate interests". I read them, and I may use an AI (Anthropic's Claude) to help group them into themes. I publish the themes, not your words. I won't pass your answers to anyone who later takes over the project.</p>
<p>I delete the answers six months after the form closes. The published themes stay.</p>
<p>Google hosts the form and the answers in my Google account, and may process them outside the UK. Like any website, Google receives your internet address and browser details when you open the form, and may set cookies. See <a href="https://policies.google.com/privacy">Google's privacy policy</a>.</p>
<p>You can ask me to show or delete your answer, or object to my using it. Because I don't know who sent what, you would need to tell me roughly what you wrote and when. Email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>. If you are not happy with my reply, you can complain to the <a href="https://ico.org.uk/make-a-complaint/">Information Commissioner's Office</a>.</p>"""


def privacy_page(repo, fb=None, state=""):
    """/privacy/ (review L-04). Each paragraph says only what this build does: the counting paragraph
    follows --analytics-token, and the search paragraph appears once the site is at its own address,
    because on github.io every page is noindex and Search Console has nothing to report. The feedback
    form's section appears once its window has opened (feedback_state)."""
    if ANALYTICS:
        counting = """<h2 id="counting">Counting visits</h2>
<p>To know which towns' maps are used, and so what to improve, these pages use <a href="https://www.cloudflare.com/web-analytics/">Cloudflare Web Analytics</a>. It sets no cookies, stores nothing on your device and does not follow you from site to site. When a page loads, a small script from Cloudflare sends it the page's address, the page you came from, the kind of browser and device you are using and how long the page took to load. Cloudflare works out your country from your internet address.</p>
<p>I see only totals: visits to each page, and the countries, browsers and sites they came from. Nothing in them identifies you to me. The law calls the basis for this "legitimate interests". If you would rather not be counted, block <code>static.cloudflareinsights.com</code> with a content blocker, and the site works just the same.</p>"""
    else:
        counting = """<h2 id="counting">Counting visits</h2>
<p>Nothing on these pages counts visitors or follows what you do.</p>"""
    search = "" if temporary_host() else """
<h2 id="search">Google Search</h2>
<p>I use <a href="https://search.google.com/search-console/about">Google Search Console</a> to see how often busmaps.uk's pages appear in Google's results, for which searches, and how often people click them, all as totals. It is set up through the domain's own records, so nothing on these pages sends Google anything. What Google keeps about your searching is covered by <a href="https://policies.google.com/privacy">Google's privacy policy</a>."""
    body = f"""<h1>Privacy</h1>
<p class="lead">{E(lead_claim())} This page says what does reach someone when you use it, and why.</p>
<h2 id="who">Who is responsible</h2>
<p>BusMaps.uk is run by me, Peter Cooper, as a volunteer. Under UK data protection law I am responsible for the personal information the site uses. You can reach me at <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>.</p>
<h2 id="hosts">The services that send you the pages</h2>
<p>The pages come from <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement">GitHub Pages</a>, and the maps' PDFs and pictures from <a href="https://www.cloudflare.com/privacypolicy/">Cloudflare</a>. Like any web server, each receives your internet address and what your browser says about itself whenever you load a page or a map, and keeps it in its own records to run and protect its service. I do not see those records.</p>
{counting}{search}
<h2 id="near">Towns near me</h2>
<p>The home page's <em>Towns near me</em> button asks your browser where you are, and only if you press it. Your location is used inside the page to find the nearest towns, and is not sent anywhere or kept.</p>
{reports_section(repo)}{chr(10) + FEEDBACK_PRIVACY if state else ''}
<h2 id="rights">Your rights</h2>
<p>You can ask me what I hold about you, and ask me to correct it or delete it, and you can object to being counted. Email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>. If you are not happy with my answer, you can complain to the <a href="https://ico.org.uk/make-a-complaint/">Information Commissioner's Office</a>.</p>
<p class="nomap">Last changed {E(long_date(privacy_date(fb, state)))}.</p>"""
    return page("Privacy | BusMaps.uk", body, 1, path="privacy/",
                description="What reaches anyone when you use BusMaps.uk: no cookies, the hosts' records, counting visits, and your rights.",
                graph=[breadcrumbs([("England", SITE), ("Privacy", absolute("privacy/"))])])


def lead_claim():
    """The privacy page's first sentence. With the report Worker, its two form pages carry Turnstile,
    whose challenge can set cookies Cloudflare calls strictly necessary (its cookies reference, read
    5 December 2026), so the claim is narrowed to the map pages and the forms are named."""
    if not REPORT:
        return "This site sets no cookies, keeps nothing on your device and asks you for nothing."
    return ("The maps and their pages set no cookies, keep nothing on your device and ask you for nothing. "
            "The two forms for reporting a mistake are the one exception, below.")


def reports_section(repo):
    """The privacy page's part on the two buttons, true of whichever door they open (REPORT). With the
    Worker it says what plan item 11 and worker/README.md require before REPORT_URL is set: the Worker
    keeps nothing about the reader, what is written is published on GitHub, and Turnstile runs on those
    two pages, in words read against Cloudflare's Turnstile Privacy Addendum (last updated 18 June 2025)
    on 5 December 2026."""
    private = """If a report contains personal details, yours or anyone else's, email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a> with its link and I will delete the whole report. Someone may already have copied it, because reports are public. To tell me something privately, email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>: I use what you send only to answer you and to put the map right."""
    if not REPORT:
        return f"""<h2 id="reports">Reporting a mistake</h2>
<p>The <em>Report a mistake</em> and <em>Rebuild this map</em> buttons open an issue on <a href="https://github.com/{E(repo)}">GitHub</a>, which needs a GitHub account and can be read by anyone. Please put nothing personal in it. {private}</p>"""
    return f"""<h2 id="reports">Reporting a mistake</h2>
<p>The <em>Report a mistake</em> and <em>Rebuild this map</em> buttons open a short form, which needs no account. The form is a small program of mine that runs on Cloudflare (a Cloudflare Worker). When you send it, the program publishes what you wrote as an issue on <a href="https://github.com/{E(repo)}">GitHub</a>, where anyone can read it, and keeps nothing about you: it does not record or pass on your internet address, what your browser says about itself, or an email address. The issue shows as opened by the program, not by you. Please put nothing personal in what you write. {private}</p>
<p>Like the services above, Cloudflare receives your internet address and what your browser says about itself when the form loads, in its own records. The two form pages, and no others, also use <a href="https://www.cloudflare.com/turnstile-privacy-policy/">Cloudflare Turnstile</a> to check that a person rather than a program is sending them, usually without asking you anything. To do that, Turnstile reads signals from your browser, such as your internet address, what your browser says about itself and the details of its secure connection, and it may leave a cookie in your browser recording that the check was passed, which Cloudflare describes as strictly necessary for the check. Cloudflare uses the signals for me, to stop automated spam reaching the forms, and also on its own account to improve how it tells people from programs. Its <a href="https://www.cloudflare.com/turnstile-privacy-policy/">Turnstile privacy addendum</a> says what it collects and why, and that it does not use these signals to identify, profile or target you. The law calls the basis for this "legitimate interests": keeping the forms open to anyone without an account while keeping spam out.</p>"""


def not_found_page():
    """404.html, which GitHub Pages serves for any missing address at any depth, so every link in it
    is absolute (up=SITE) and it asks not to be indexed. It holds the search box itself (SC-27), and does
    not guess a town from the address: a wrong guess would send the reader to another town's buses."""
    body = f"""<h1>There is no page at this address</h1>
<p class="lead">If you typed it from a map's footer, check the spelling. Otherwise, find the town by name.</p>
{find_html(E(SITE))}
<p><a href="{E(absolute('towns/'))}">All towns, A to Z</a> · <a href="{E(absolute('directory/'))}">Council bus maps</a></p>
{find_script(E(SITE))}"""
    return page("Page not found | BusMaps.uk", body, 0, up=SITE, noindex=True)


def sitemap(towns, last, privacy_changed=PRIVACY_CHANGED):
    """sitemap.xml: every page worth finding, dated by what it shows (a town by its drawn date, a town
    without maps by its last check), never by the clock. A page with neither a map nor a list of buses
    asks not to be indexed, so it is not here (thin(), M-03)."""
    today = last.get("today")
    rows = [("", today), ("towns/", today), ("directory/", None), ("about/", None), ("about/story/", None), ("privacy/", privacy_changed)]
    rows[2:2] = [(f"towns/{l.lower()}/", today) for l in by_letter(towns)]
    for t in towns:
        if thin(t):
            continue
        st = t["state"]
        rows.append((t["slug"] + "/", ((st.get("published") or {}).get("drawnOn") if t["drawn"]
                                       else st.get("checkedAt") or st.get("builtAt"))))
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for p, d in rows:
        out.append(f"<url><loc>{E(absolute(p))}</loc>" + (f"<lastmod>{E(str(d)[:10])}</lastmod>" if d else "") + "</url>")
    return "\n".join(out + ["</urlset>", ""])


def robots():
    return f"User-agent: *\nAllow: /\n\nSitemap: {absolute('sitemap.xml')}\n"


def council_pages(auth, ltas):
    """Each of a town's councils with its bus information page, for the report Worker's answer about a bus
    (plan item 25). A page the link check found dead is left out."""
    pages = [(l, auth.rows[l].get("landingPage")) for l in ltas]
    return [{"name": l, "page": p} for l, p in pages if p and p not in (LINKS.get("dead") or {})]


def towns_index(towns, auth):
    """towns.json: every town checked, for a program or an agent: its page, whether it has maps,
    where it is, and its services file when it has one."""
    out = []
    for t in towns:
        pub = t["state"].get("published") or {}
        has = t["drawn"] and bool(pub.get("services"))
        out.append({"name": t["name"], "page": absolute(t["slug"] + "/"), "maps": t["drawn"],
                    "lat": t["at"][0] if t["at"] else None, "lon": t["at"][1] if t["at"] else None,
                    "council": t["ltas"][0] if t["ltas"] else None, "councils": council_pages(auth, t["ltas"]),
                    "busList": has or (not t["drawn"] and lists_buses(t)),
                    "drawnOn": pub.get("drawnOn") if t["drawn"] else None,
                    "services": absolute(t["slug"] + "/services.json") if has else None})
    return {"schema": SCHEMA, "about": "Every town in England the BusMaps.uk build has tried, and where its page is.",
            "licence": LICENCE, "attribution": ATTRIBUTION, "sourceLicence": OGL, "towns": out}


def llms_txt(towns):
    drawn = sum(1 for t in towns if t["drawn"])
    return f"""# BusMaps.uk

> Free A4 bus maps for towns in England, two per town (the buses within the town, and the buses from it to nearby places), drawn automatically from the Bus Open Data Service and OpenStreetMap. No person checks them before they are published. The maps are licensed CC BY 4.0.

{drawn} of the {len(towns)} towns with a page have maps. A town's page is {SITE}<town>/, where <town> is the address its map's footer prints. A town with maps also has <town>/services.json, the bus services its map lists (number, operator, where it goes, days, and the places each reaches, in order), and links its two maps as A4 PDFs. Its page lists the places you can reach by bus from it, with the buses that go there. A town without maps says why, links its council's own bus map and, where the build had them, lists the buses that serve it (number, days, operator).

## Pages

- [Home and town search]({SITE}): what the maps are, and a search over every town with a page
- [All towns, A to Z]({absolute('towns/')}): every town with a page, one page a letter ({absolute('towns/b/')}), marking those with no map yet
- [Council bus maps]({absolute('directory/')}): what each English local transport authority publishes
- [About]({absolute('about/')}): how the maps are made, the data sources, the licences, who runs it
- [How BusMaps.uk is made]({absolute('about/story/')}): why it exists, what AI does and does not do in it, what people did, where it might go

## Data

- [Town index]({absolute('towns.json')}): every town with a page, with its page, whether it has maps, its position, its council and its services file
- [Sitemap]({absolute('sitemap.xml')}): every page with a map or a list of buses, with the date each was drawn or last looked at
- [Code and build records](https://github.com/PeterC66/busmaps): the build pipeline (MIT) and the record of every town's last build; the drawing engine it runs is [claude-skills]({ENGINE}), under the Business Source License 1.1

### The shape of the data, schema {SCHEMA}

`schema` is the version of a file's shape: it changes only when a field is renamed, removed or given another meaning, so ignore fields you do not know.

- towns.json: `schema`, `about`, `licence`, `attribution`, `sourceLicence`, and `towns`, a list of `name`, `page`, `maps` (true or false), `lat`, `lon`, `council`, `councils` (each council of the town, with `name` and `page`, its bus information page), `busList` (whether the page has a table of buses), `drawnOn` (YYYY-MM-DD, null without maps) and `services` (the address of its services.json, or null)
- <town>/services.json: `schema`, `town`, `page`, `drawnOn`, `about`, `licence`, `attribution`, `sourceLicence`, and `services`, a list of `route`, `operator`, `where`, `days`, `notes` (a list), `colour` (its colour on the map) and `places` (in order outward from the town; absent for a map drawn before places were recorded)
- `days` is a display string, such as "Mon-Sat", "Daily" or "until 18 December 2026", not a code to parse

## Licences

- Maps, town pages, services.json and towns.json: CC BY 4.0, credit "BusMaps.uk"
- <town>/landmarks.json, the landmarks considered for a map: OpenStreetMap data, ODbL 1.0 ({ODBL}), © OpenStreetMap contributors
- Bus data: Bus Open Data Service and NaPTAN, Open Government Licence v3.0 ({OGL}): "Contains public sector information licensed under the Open Government Licence v3.0."
- Place names: ONS Index of Place Names, Open Government Licence v3.0: "Source: Office for National Statistics licensed under the Open Government Licence v3.0. Contains Ordnance Survey data © Crown copyright and database right 2024."
- Streets and landmarks: © OpenStreetMap contributors, ODbL
"""


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


# THE STORY PAGE (about/story/), agreed with Peter on 3 December 2026 and its text supplied by him on 9 December
# 2026: why the project exists, what AI does and does not do in it, what people did, where it might go, and
# the feedback period. What it says about AI was read off the repositories on 3 December 2026: nothing in the
# build calls an AI. The first and last sentences of "Why I started" and "What people did" are Peter's own
# facts; change them only on his word.
STORY = """<h1>How BusMaps.uk is made</h1>
<p class="lead">A longer note about the project: why it exists, what AI does and does not do in it, and where it might go.</p>
<h2>Why I started</h2>
<p>I have been involved with computers since a course in Kidsgrove in the early 1960s, and used them professionally and personally for many years. Now a member of the u3a in St Ives, Cambridgeshire, I teach and encourage members to use AI. When publicising a bus leaflet prepared lovingly for our local town by a group of volunteers, I asked myself if AI could have done it, so in mid 2026 I set out to try. One town led to another. I do this for fun: it is unpaid, nobody asked me to, and I enjoy it.</p>
<h2>What AI does, and what it doesn't</h2>
<p>All of the program that draws these maps was written by an AI, Anthropic's Claude, working with me. My part was to say what a good bus map needs, look at the drafts, say what was wrong, and decide the rules. Claude wrote and rewrote the program until the maps came out right, and it still does when something needs changing.</p>
<p>The maps themselves are not drawn by AI. When a town's bus data changes, an ordinary program runs on its own and draws the map again. Given the same data it draws the same map every time, and nothing in it guesses or makes anything up: if a bus or a place is on a map, it is in the data. So when a map is wrong, either the data is wrong or the program has a fault, and a fault in the program affects every town alike.</p>
<p>No AI checks a map before it is published, and no AI answers email. From time to time an AI may be asked to check a sample of maps against other sources, to measure how often they are wrong. That is a measurement only: it never holds a map back or changes one.</p>
<h2>What people did</h2>
<p>Before the program ran on its own, I drew maps for twelve towns with it and checked them by hand, several of them with people who live there. What those maps taught us became the rules the program now follows for every town: which buses to show, how to colour them, which landmarks to label, and when a town is too crowded to draw well and is better left without a map.</p>
<h2>Where it might go</h2>
<p>None of these is a promise. They are directions I'd like to explore if time and interest allow.</p>
<ul>
<li>Larger and busier towns, which are too crowded for the program to draw well today and so have no map.</li>
<li>Maps centred on one place, such as a hospital, a school or a station, showing the buses that serve it.</li>
<li>Someone to take the project on: a group or organisation that cares about buses and could keep it going for years.</li>
<li>Scotland, Wales and Northern Ireland, if their bus data is ever published openly in the same way.</li>
</ul>"""

# What happened to each piece of feedback: every response gets exactly one of these.
OUTCOMES = {
    "already": "The maps already do this; the site now says so more clearly",
    "source": "Fixed at the source, in the bus data or OpenStreetMap",
    "program": "Changed in the program, for every town",
    "unattended": "Not something a program running on its own can do",
    "noted": "Noted",
}


def feedback_state(fb, today):
    """'open', 'closed' or '' from data/feedback.json and the last run's date. No clock, so the page stays a
    function of its inputs: the panel appears and goes at the first scheduled build inside or after the window.
    The window runs from `opens` to `closes` inclusive, and only when there is a form to send people to."""
    if not (fb.get("formUrl") and fb.get("opens") and fb.get("closes") and today) or today < fb["opens"]:
        return ""
    return "open" if today <= fb["closes"] else "closed"


def feedback_panel(fb, town=None, drawn=True):
    """The 'tell me what you think' panel on the home page and each town page, while the window is open.
    A town without a map (`drawn` false) gets one line and the button: the whole panel was the largest
    thing on its page, and spoke of landmarks on maps the page does not have (SC-10)."""
    url = fb["formUrl"]
    if town and fb.get("townField"):
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({fb["townField"]: town})
    if not drawn:
        return f"""<section class="ask"><p>This site is new. Until {long_date(fb["closes"])}, you can tell me how it works for you.</p>
<p><a class="btn" href="{E(url)}">Give feedback</a></p></section>
"""
    return f"""<section class="ask">
<h2>Tell me what you think, until {long_date(fb["closes"])}</h2>
<p>This site is new, and I'd like to know how the maps work for you: what helps, what gets in the way, what is missing. I can only make changes that the program can apply to every town in the same way; I can't change one town's map by hand.</p>
<p><a class="btn" href="{E(url)}">Give feedback</a></p>
<p class="small">I read everything, but I can't reply to everyone or promise that anything will change. {PUT_RIGHT}</p>
</section>
"""


def story_page(fb, state):
    body = STORY
    if state:
        heard = "".join(f"<li>{E(h['theme'])}: <b>{E(OUTCOMES[h['outcome']])}</b></li>" for h in fb.get("heard", []))
        heard = (f"\n<h3>What you told me</h3>\n<p>The themes that came up, and what happened to each.</p>\n<ul>{heard}</ul>"
                 if heard else "")
        how = ("<p>I read every response and give each one of five outcomes: the maps already do it; it is fixed at "
               "the source, in the bus data or OpenStreetMap; it is changed in the program, for every town; it is not "
               "something a program running on its own can do; or it is noted. I can only make changes that apply "
               "to every town in the same way, and I can't promise any.</p>")
        if state == "open":
            body += (f'\n<h2 id="feedback">Feedback</h2>\n<p>Until {long_date(fb["closes"])} I am asking for comments '
                     f'on the site and the maps. <a href="{E(fb["formUrl"])}">Give feedback</a>.</p>\n{how}{heard}')
        else:
            body += (f'\n<h2 id="feedback">Feedback</h2>\n<p>From {long_date(fb["opens"])} to {long_date(fb["closes"])} '
                     f'I asked for comments on the site and the maps. That period has ended. The maps now run on their '
                     f'own, and the best way to improve one is to fix the data it is drawn from.</p>\n{how}{heard}')
    return page("How BusMaps.uk is made | BusMaps.uk", body, 2, path="about/story/",
                description="Why BusMaps.uk exists, what AI does and does not do in it, and where it might go.",
                graph=[breadcrumbs([("England", SITE), ("About", absolute("about/")),
                                    ("How it is made", absolute("about/story/"))])])


def moved_page(to):
    """The page at an old address: sends the reader on at once, and links the new page for a browser that
    will not. Its canonical address is the new page, which is how a search engine reads the move."""
    robots_ = '\n<meta name="robots" content="noindex">' if temporary_host() else ""
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>This page has moved | BusMaps.uk</title>{robots_}
<meta http-equiv="refresh" content="0; url={E(absolute(to))}">
<link rel="canonical" href="{E(absolute(to).split("#")[0])}">
</head>
<body><p>This page has moved to <a href="{E(absolute(to))}">{E(absolute(to))}</a>.</p></body>
</html>
"""


def old_addresses(old, by_name):
    """{file: where it now is} from data/old-addresses.json: each printed map's /m/<slug> and its
    /services go to its town's page, or to the A to Z while the town has none; the other pages to
    the page named."""
    out = {}
    for slug, town in (old.get("maps") or {}).items():
        t = by_name.get(town)
        to = t["slug"] + "/" if t else "towns/"
        lists = t and (((t["state"].get("published") or {}).get("services")) if t["drawn"] else lists_buses(t))
        out[f"m/{slug}/index.html"] = to
        out[f"m/{slug}/services/index.html"] = to + ("#services" if lists else "")
    for path, to in (old.get("pages") or {}).items():
        out[path if path.endswith(".html") else path.rstrip("/") + "/index.html"] = to
    return out


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def main(argv=None):
    global SITE, REPORT, ANALYTICS, LINKS, PAGES, BORDER
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", required=True)
    ap.add_argument("--towns", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--out", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--sheets")
    g.add_argument("--sheets-url")
    ap.add_argument("--repo", default="PeterC66/busmaps")
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    ap.add_argument("--site-url", default=SITE)
    ap.add_argument("--report-url", default="")
    ap.add_argument("--analytics-token", default="")
    ap.add_argument("--links", default="")
    a = ap.parse_args(argv)
    if not re.match(r"^https?://[^/]+(/.*)?$", a.site_url):
        print(f"--site-url {a.site_url!r} is not an http(s) address", file=sys.stderr)
        return 2
    SITE = a.site_url.rstrip("/") + "/"
    if a.report_url and not re.match(r"^https://[^/]+(/.*)?$", a.report_url):
        print(f"--report-url {a.report_url!r} is not an https address", file=sys.stderr)
        return 2
    REPORT = a.report_url.rstrip("/") + "/" if a.report_url else ""
    if a.analytics_token and not TOKEN.match(a.analytics_token):
        print(f"--analytics-token {a.analytics_token!r} is not a Cloudflare Web Analytics token", file=sys.stderr)
        return 2
    ANALYTICS = a.analytics_token
    fps = (load_json(os.path.join(a.state, "fingerprints.json")) or {}).get("towns")
    if fps is None:
        print(f"--state {a.state!r} has no fingerprints.json", file=sys.stderr)
        return 2
    published = load_json(os.path.join(a.state, "published-outcomes.json"), {}) or {}
    last = load_json(os.path.join(a.state, "last-run.json"), {}) or {}
    suppressed = {k for k in (load_json(os.path.join(a.state, "suppressed.json"), {}) or {}) if not k.startswith("_")}
    with open(a.towns, encoding="utf-8") as fh:
        listed = {r["name"]: r for r in csv.DictReader(fh)}
    district = {n: r["district"] for n, r in listed.items()}
    set_names(listed)
    # The council link check (check_links.py): a missing or unreadable file leaves every link as the
    # directory has it, because the check is a nicety and must never stop the pages being built.
    LINKS = {}
    if a.links:
        try:
            LINKS = load_json(a.links) or {}
        except ValueError as e:
            print(f"--links {a.links!r} is not readable JSON ({e}); the links are shown unchecked", file=sys.stderr)
        if not LINKS:
            print(f"--links {a.links!r} gave no result; the links are shown unchecked", file=sys.stderr)
    # The council page watch is the same kind of nicety: without it, each council has its survey's date.
    try:
        PAGES = load_json(os.path.join(a.state, "council-pages.json"), {}) or {}
    except ValueError as e:
        PAGES = {}
        print(f"council-pages.json is not readable JSON ({e}); the councils are shown as surveyed", file=sys.stderr)
    BORDER = load_json(os.path.join(a.data, "border-towns.json"), {}) or {}
    outline = load_json(os.path.join(a.data, "england-outline.json"))
    try:
        public_page = import_public_page(a.engine)
    except ImportError as e:
        print(f"--engine {a.engine!r}: cannot import public_page from draft_town.py ({e})", file=sys.stderr)
        return 2
    auth = Authorities(a.data)
    fb = load_json(os.path.join(a.data, "feedback.json"), {}) or {}
    fstate = feedback_state(fb, (last.get("at") or last.get("today") or "")[:10])

    towns, missing = [], []
    for name in sorted(fps, key=lambda n: (bare(n).lower(), n.lower())):
        slug = public_page(name).split("/", 1)[1]
        o = published.get(name) or {}
        st = fps[name]
        if name in suppressed:
            # withdrawn by a person: no sheets, no services, no dated line, whatever the outcome says
            st = {k: v for k, v in st.items() if k != "published"}
            st["kind"] = "withdrawn"
        towns.append({"name": name, "slug": slug, "state": st, "ltas": auth.ltas(district.get(name, "")),
                      "districts": [d.strip() for d in district.get(name, "").split(" / ")],
                      "drawn": o.get("kind") == "S5" and name not in suppressed,
                      "at": town_point(fps[name], listed.get(name))})
    # Near-copies (C10): a merged town takes its keeper's sheets, dated line and services.
    by_name = {t["name"]: t for t in towns}
    for t in towns:
        k = by_name.get((t["state"].get("nearCopy") or {}).get("keeper"))
        if k and k["drawn"] and t["name"] not in suppressed:
            t.update(keeper=k, drawn=True, state=dict(t["state"], published=k["state"].get("published") or {}))
            k.setdefault("serves", []).append(t)
    slugs = {s_: "a page of the site itself" for s_ in RESERVED}
    for t in towns:
        if t["slug"] in slugs:
            print(f"two pages share the address busmaps.uk/{t['slug']}: {slugs[t['slug']]} and {t['name']}",
                  file=sys.stderr)
            return 2
        slugs[t["slug"]] = t["name"]

    os.makedirs(a.out, exist_ok=True)
    # the TTFs are make_fonts.py's source; the pages load the WOFF it makes from them
    shutil.copytree(os.path.join(HERE, "assets"), os.path.join(a.out, "assets"), dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.ttf"))
    for t in towns:
        folder = os.path.join(a.out, t["slug"])
        if t["drawn"]:
            files, sizes = {}, {}
            own = t.get("keeper") or t          # whose sheets they are: a near-copy's are its keeper's
            if a.sheets_url:
                base = a.sheets_url.rstrip("/") + "/" + own["slug"] + "/"
                # What the upload read back (C18), else the C12 set every published town has.
                sizes = (t["state"].get("published") or {}).get("files") or {}
                files = {f: base + f for f in (sizes or ("internal.jpg", "external.jpg", "internal.pdf",
                                                         "external.pdf", "landmarks.json"))}
            else:
                src = os.path.join(a.sheets or "", own["name"])
                if not (a.sheets and os.path.exists(os.path.join(src, "internal.jpg"))
                        and os.path.exists(os.path.join(src, "external.jpg"))):
                    missing.append(t["name"])
                    t["drawn"] = False
                    continue
                for f in sorted(os.listdir(src)):
                    if f.endswith((".jpg", ".pdf")) or f == "landmarks.json":
                        os.makedirs(folder, exist_ok=True)
                        shutil.copy2(os.path.join(src, f), os.path.join(folder, f))
                        files[f] = f
                        sizes[f] = os.path.getsize(os.path.join(src, f))
                t["lm"] = load_json(os.path.join(src, "landmarks.json"))
            t["files"], t["sizes"] = files, sizes      # the home page's sample map (sample_town) reads them too
    # Which towns have maps is settled, so the pages can point at one another.
    places = reverse_places(towns)
    point_nearby(towns, places)
    for t in towns:
        out = os.path.join(a.out, t["slug"], "index.html")
        ask = feedback_panel(fb, t["name"], drawn=t["drawn"]) if fstate == "open" else ""
        if not t["drawn"]:
            write(out, refused_page(t, auth, a.repo, ask=ask))
            continue
        write(out, town_page(t, auth, a.repo, t["files"], t.get("lm"), sizes=t["sizes"], ask=ask))
        svcs = (t["state"].get("published") or {}).get("services")
        if svcs:
            write(os.path.join(a.out, t["slug"], "services.json"), dumps(services_doc(t, svcs)))

    write(os.path.join(a.out, "index.html"),
          home_page(towns, last, outline, ask=feedback_panel(fb) if fstate == "open" else ""))
    for path, text in az_pages(towns).items():
        write(os.path.join(a.out, *path.strip("/").split("/"), "index.html"), text)
    index_js, places_js = search_files(towns, places, {n: int(r.get("routes_1.0km") or 0) for n, r in listed.items()})
    write(os.path.join(a.out, "towns", "index.js"), index_js)
    write(os.path.join(a.out, "towns", "places.js"), places_js)
    write(os.path.join(a.out, "directory", "index.html"), directory_page(auth, towns))
    write(os.path.join(a.out, "directory", "councils.js"), councils_js(auth, listed, towns))
    write(os.path.join(a.out, "about", "index.html"), about_page(last))
    write(os.path.join(a.out, "about", "story", "index.html"), story_page(fb, fstate))
    write(os.path.join(a.out, "privacy", "index.html"), privacy_page(a.repo, fb, fstate))
    # For search engines and agents (plan C18). robots.txt is read only at a host's root, so it
    # works once the site is at busmaps.uk; under github.io/busmaps/ it is ignored, harmlessly, and
    # every page carries noindex instead (temporary_host(), review M-01).
    write(os.path.join(a.out, "404.html"), not_found_page())
    write(os.path.join(a.out, "sitemap.xml"), sitemap(towns, last, privacy_date(fb, fstate)))
    write(os.path.join(a.out, "robots.txt"), robots())
    write(os.path.join(a.out, "llms.txt"), llms_txt(towns))
    write(os.path.join(a.out, "towns.json"), dumps(towns_index(towns, auth)))
    for path, to in old_addresses(load_json(os.path.join(a.data, "old-addresses.json"), {}) or {}, by_name).items():
        write(os.path.join(a.out, *path.split("/")), moved_page(to))
    drawn = sum(1 for t in towns if t["drawn"])
    print(f"{len(towns)} town pages written to {a.out}: {drawn} with maps, {len(towns) - drawn} without; "
          f"{len(auth.rows)} authorities in the directory")
    if missing:
        print(f"published as drawn but no sheets found under --sheets, so shown without maps: {', '.join(missing)}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
