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
  * The dated line: fingerprints.json's `published.drawnOn`, the date the published sheets were
    drawn, which is the date their own footer prints; `checkedAt` is the last run that looked.
  * The address: `public_page()` from the engine's draft_town.py, IMPORTED and never copied, so
    the page is always at the address the sheet's footer prints ("Spotted a mistake?
    busmaps.uk/<town>"). busmaps.uk/<slug> is written here as <out>/<slug>/index.html.
  * The landmark rule's numbers: the town's landmarks.json `rule` (walkM, sheetCap).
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
?v=<the date it was drawn>, so a cache that kept the old file is bypassed when a town is redrawn
under the same name.

Every link is relative, so the output works from disk and on any host. The output is a function
of the inputs only (no clock), so two runs on the same state give the same bytes.

Run from any folder; every <...> is a path you choose, and there are no other placeholders:

    python -I build_site.py --state <state folder> --towns <towns csv> --engine <engine assets>
           --out <site folder> [--sheets <sheets folder> | --sheets-url <url>]
           [--repo PeterC66/busmaps]

  <state folder>   state/ in a checkout of this repository
  <towns csv>      towns/town-count_2026-11-27.csv, the town list the build runs on
  <engine assets>  the make-bus-leaflet/assets folder of the engine the build ran, for public_page()
  <site folder>    receives the site; emptied first only of what this script writes
  <sheets folder>  the published sheets, one folder per town (the build job's sheets-<tile>)
  <url>            the base address the sheets are served from, once C12 has chosen it

Exit 0 written, 1 written with towns that have no sheets to show (listed), 2 bad arguments.
"""
import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
E = html.escape
SHEETS = (("internal", "Buses within {name}"), ("external", "Buses from {name} to nearby places"))
OSM_GUIDE = "https://wiki.openstreetmap.org/wiki/Beginners%27_guide"

# Why a town has no map, in words for the public, by classify's kind (sample_build.py).
NOT_DRAWN = {
    "RED": "so many bus routes share its streets that a map drawn without a person to lay it out "
           "would not be clear.",
    "census": "a bus route that serves it could not be traced in the open data, and a map missing "
              "a route would mislead.",
    "T6": "the automatic checks found a fault in the map it drew.",
    "sanity": "the automatic checks found a fault in the map it drew.",
    "centre": "the town centre could not be placed with confidence from the open data.",
    "other": "the automatic build did not finish.",
    # drawn, but held before it was ever published (the change gate, or C12's check of the PDF)
    "S5": "its first map is waiting to be checked by a person before it is published.",
}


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


def anchor(lta):
    return re.sub(r"[^a-z0-9]+", "-", lta.lower()).strip("-")


def page(title, body, depth, description="", canonical=""):
    up = "../" * depth
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
{f'<meta name="description" content="{E(description)}">' if description else ''}
<link rel="icon" href="{up}assets/favicon.ico" sizes="any">
<link rel="icon" href="{up}assets/busmaps-symbol-small.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}assets/site.css">
</head>
<body>
<div class="wrap">
<header class="site"><a class="logo" href="{up}index.html"><img class="light" src="{up}assets/busmaps-logo-colour.svg" alt="BusMaps.uk" width="187" height="40"><img class="dark" src="{up}assets/busmaps-logo-white.svg" alt="BusMaps.uk" width="187" height="40"></a>
<nav><a href="{up}towns/index.html">All towns</a><a href="{up}directory/index.html">Council bus maps</a><a href="{up}about/index.html">About</a></nav></header>
<main>
{body}
</main>
<footer>Maps © BusMaps.uk, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Bus data from the Bus Open Data Service, Open Government Licence v3.0. Places © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, ODbL. <a href="{up}about/index.html#england">England only.</a> <a href="https://github.com/PeterC66/busmaps">Code and data</a>, MIT.</footer>
</div>
</body>
</html>
"""


def issue_url(repo, template, title, **fields):
    q = {"template": template, "title": title, **fields}
    return f"https://github.com/{repo}/issues/new?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


def bustimes(name):
    return "https://bustimes.org/search?" + urllib.parse.urlencode({"q": bare(name)})


def authority_maps(auth, ltas, up):
    """The authority's own maps, from the directory: a list of <li>, or a sentence when none."""
    items = []
    for lta in ltas:
        r = auth.rows[lta]
        nm, tm = r.get("networkMap", {}), r.get("townMaps", {})
        if nm.get("url") and nm.get("status") in ("yes", "some"):
            what = "bus network map" if nm["status"] == "yes" else "map of part of its bus network"
            items.append(f'<li><a href="{E(nm["url"])}">{E(lta)}: {what}</a></li>')
        if tm.get("url") and tm.get("status") in ("yes", "some"):
            items.append(f'<li><a href="{E(tm["url"])}">{E(lta)}: town bus maps</a></li>')
        for o in r.get("alsoPublished", []):
            if o.get("url"):
                items.append(f'<li><a href="{E(o["url"])}">{E(o.get("publisher") or lta)}: '
                             f'{E(o.get("what") or "bus map")}</a></li>')
        if r.get("landingPage") and not any(r["landingPage"] in i for i in items):
            items.append(f'<li><a href="{E(r["landingPage"])}">{E(lta)}: bus information</a></li>')
    names = ", ".join(f'<a href="{up}directory/index.html#{anchor(l)}">{E(l)}</a>' for l in ltas)
    if items:
        return f"<ul class=\"links\">{''.join(items)}</ul>"
    if ltas:
        return f"<p>We know of no bus map published by {names}.</p>"
    return f'<p>We could not tell which council this town is in. <a href="{up}directory/index.html">The council bus maps</a> lists them all.</p>'


def landmark_rule(lm):
    r = (lm or {}).get("rule") or {}
    cap, walk = r.get("sheetCap", 30), r.get("walkM", 500)
    return (f"Up to {cap} places are drawn, chosen by one fixed rule: within {walk:,} m of a stop, scored by "
            f"kind, and only where there is room to print them. If a place is missing from OpenStreetMap or "
            f"tagged wrongly there, it cannot appear here; fix it in OpenStreetMap and it will be considered "
            f"at the next rebuild.")


def town_page(t, auth, repo, files, lm, up="../"):
    name, b = t["name"], bare(t["name"])
    st, pub = t["state"], t["state"].get("published") or {}
    crumb = " › ".join([f'<a href="{up}index.html">England</a>']
                       + ([" / ".join(f'<a href="{up}directory/index.html#{anchor(l)}">{E(l)}</a>'
                                      for l in t["ltas"])] if t["ltas"] else [])
                       + [E(name)])
    drawn = long_date(pub.get("drawnOn") or st.get("builtAt"))
    checked = st.get("checkedAt")
    seen = (f'<p class="small">The bus data was last checked for changes on {long_date(checked)}. '
            f'The maps are redrawn when it changes.</p>') if checked and checked != (pub.get("drawnOn") or "") else ""
    held = ""
    if st.get("decision") == "hold":
        because = ("its printed copy did not match the map drawn" if (st.get("why") or "").startswith("the PDF check")
                   else f'it differs a lot from these ({E(st.get("why") or "")})')
        held = (f'<p class="note">A newer rebuild of these maps, from {long_date(st.get("builtAt"))}, is waiting to be '
                f'checked, because {because}. These are the maps '
                f'published before it. <a href="https://github.com/{repo}/issues?q=is%3Aissue+is%3Aopen+label%3Aheld">'
                f'Held rebuilds</a></p>')
    figs = ""
    v = "?" + urllib.parse.urlencode({"v": pub.get("drawnOn") or st.get("builtAt") or ""})
    for side, cap in SHEETS:
        cap = cap.format(name=b)
        jpg = files.get(f"{side}.jpg") + v
        pdf = files.get(f"{side}.pdf")
        # The PDF is the print file (C12); a folder of the older kind has only the 300 dpi JPG.
        dl = (f'<a href="{E(pdf + v)}" download="busmaps-{t["slug"]}-{side}.pdf">A4 PDF, to print</a>' if pdf else
              f'<a href="{E(jpg)}" download="busmaps-{t["slug"]}-{side}.jpg">A4 JPG</a>')
        figs += (f'<figure><a href="{E(jpg)}"><img src="{E(jpg)}" alt="{E(cap)}: an A4 bus map" width="2400" '
                 f'height="1697" loading="lazy"></a><figcaption><span>{E(cap)}</span>'
                 f'<span class="dl">{dl}</span></figcaption></figure>')
    report = issue_url(repo, "mistake.yml", f"Mistake: {name}", town=name)
    rebuild = issue_url(repo, "rebuild.yml", f"Rebuild: {name}")
    data = (f' The places considered for this map are <a href="{E(files["landmarks.json"] + v)}">published as data</a>.'
            if files.get("landmarks.json") else "")
    body = f"""<p class="crumb">{crumb}</p>
<h1>Bus maps for {E(b)}</h1>
<p class="dated">Generated automatically on <b>{drawn}</b> from the Bus Open Data Service and OpenStreetMap. No person has checked these maps: check times with the operator before you travel.</p>
{seen}{held}
<div class="sheets">{figs}</div>
<div class="cols">
<div><h2>Spotted a mistake?</h2>
<p><a class="btn" href="{E(report)}">Report a mistake</a></p>
<p class="small">This opens a public issue on GitHub. These maps are drawn from open data, so most mistakes are fixed at the source: the operator corrects a bus in the Bus Open Data Service, and anyone can correct a place in <a href="https://www.openstreetmap.org/">OpenStreetMap</a>. The map is rebuilt by itself whenever the bus data changes.</p>
<p><a class="btn ghost" href="{E(rebuild)}">Fixed a place in OpenStreetMap? Rebuild this map</a></p>
<p class="small">A rebuild redraws both sheets from the latest bus data and OpenStreetMap at the next scheduled run. If neither has changed, the map comes out the same. Either way, the issue is closed with a note saying which.</p></div>
<div><h2>What these maps do not show</h2>
<p>School, community and pre-booked buses that the open data does not carry. They may be listed on <a href="{E(bustimes(name))}">bustimes.org</a>.</p>
<h2>Which places are drawn</h2>
<p>{E(landmark_rule(lm))} <a href="{OSM_GUIDE}">OpenStreetMap's beginners' guide</a> says how.{data}</p></div>
</div>"""
    return page(f"{name} bus maps | BusMaps.uk", body, 1,
                description=f"Free bus maps of {b}: the buses within the town and to nearby places, from open data.")


def refused_page(t, auth, repo, up="../"):
    name, b, st = t["name"], bare(t["name"]), t["state"]
    crumb = " › ".join([f'<a href="{up}index.html">England</a>']
                       + ([" / ".join(f'<a href="{up}directory/index.html#{anchor(l)}">{E(l)}</a>'
                                      for l in t["ltas"])] if t["ltas"] else [])
                       + [E(name)])
    kind = st.get("kind") or "other"
    why = NOT_DRAWN.get(kind, NOT_DRAWN["other"])
    ends = []
    for d in st.get("datedEnd") or []:
        m = re.match(r"(\S+) \(([^)]*)\) ends (\d{8})", d)
        if m:
            ends.append(f"route {E(m.group(1))} ({E(m.group(2))}) is due to end on "
                        f"{long_date(dt.datetime.strptime(m.group(3), '%Y%m%d').date().isoformat())}")
    if kind == "census" and ends:
        why = "; ".join(ends) + ", so a map drawn now would soon be wrong. It is tried again when the bus data changes."
    report = issue_url(repo, "mistake.yml", f"Mistake: {name}", town=name, sheet="The web page")
    body = f"""<p class="crumb">{crumb}</p>
<h1>Buses in {E(b)}</h1>
<p class="dated">There is no map of {E(b)} here, because {why}</p>
<p class="small">Checked automatically on {long_date(st.get("checkedAt") or st.get("builtAt"))}. {E(b)} is checked again at every scheduled run, and its maps appear here once they draw cleanly.</p>
<div class="cols">
<div><h2>Other bus maps for {E(b)}</h2>
{authority_maps(auth, t["ltas"], up)}
<p>Every bus in the open data, with times, is on <a href="{E(bustimes(name))}">bustimes.org</a>.</p></div>
<div><h2>Something wrong here?</h2>
<p><a class="btn ghost" href="{E(report)}">Report a problem with this page</a></p>
<p class="small">This opens a public issue on GitHub.</p></div>
</div>"""
    return page(f"{name} buses | BusMaps.uk", body, 1,
                description=f"Why there is no BusMaps.uk map of {b} yet, and where to find its buses.")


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


def home_page(towns, last, outline=None):
    drawn = sum(1 for t in towns if t["drawn"])
    index = json.dumps([[t["name"], t["slug"], 1 if t["drawn"] else 0] + list(t["at"] or (None, None))
                        for t in towns], ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    run = (f'<p class="small">The bus data was last checked for changes on {long_date(last.get("today"))}.</p>'
           if last.get("today") else "")
    fill, stroke, box = outline_svg(outline)
    # The map's figure is hidden until townmap.js has drawn its dots, so without the script the page is
    # the search and the A to Z, as before. The dots are not links (townmap.js says why).
    tmap = f"""<figure id="tm" class="townmap" hidden>
<svg id="tm-svg" viewBox="{box}" data-k="{MAP_K}" data-lon0="{MAP_LON0}" data-lat1="{MAP_LAT1}" role="img" aria-label="A map of England with a dot for each town checked. To find a town by name, use the search or the A to Z.">
<path class="land" d="{fill}"/><path class="coast" d="{stroke}"/>
<g id="tm-no" class="dot no"></g><g id="tm-yes" class="dot yes"></g>
<circle id="tm-ring" class="ring" r="0" style="display:none"/><circle id="tm-me" class="me" r="0" style="display:none"/>
</svg>
<div class="tm-zoom"><button type="button" id="tm-in" aria-label="Zoom in">+</button><button type="button" id="tm-out" aria-label="Zoom out">−</button><button type="button" id="tm-reset" disabled>All of England</button></div>
<a id="tm-tip" class="tip" hidden></a>
<figcaption><span><span class="key yes"></span>Maps</span> <span><span class="key no"></span>Checked, no map yet</span> <span class="small">Point at a town, or tap it. Zoom with the buttons, the mouse wheel or two fingers. Outline © OpenStreetMap contributors.</span></figcaption>
</figure>"""
    body = f"""<div class="home"><div>
<h1>Bus maps for towns in England</h1>
<p class="lead">Two A4 maps for each town, the buses within it and the buses to nearby places, drawn automatically from open data and free to print, share and reuse.</p>
<form class="find" role="search" action="towns/index.html" onsubmit="return false">
<label for="q">Find a town</label>
<input id="q" type="search" autocomplete="off" placeholder="Town name" aria-describedby="hits">
<button type="button" id="near" class="btn ghost" hidden>Towns near me</button>
</form>
<ul id="hits" class="hits" aria-live="polite"></ul>
<p>{drawn:,} town{'s' if drawn != 1 else ''} {'have' if drawn != 1 else 'has'} maps, of {len(towns):,} checked. <a href="towns/index.html">All towns, A to Z</a>. For a town without a map, <a href="directory/index.html">the council bus maps</a> lists what each local transport authority publishes.</p>
{run}
</div>
{tmap}
</div>
<script>
var T={index};
var q=document.getElementById("q"),h=document.getElementById("hits");
function norm(s){{return s.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g," ").trim()}}
q.addEventListener("input",function(){{var v=norm(q.value);h.innerHTML="";if(v.length<2)return;
var n=0;for(var i=0;i<T.length&&n<20;i++){{if(norm(T[i][0]).indexOf(v)===0||norm(T[i][0]).indexOf(" "+v)>=0){{
var li=document.createElement("li"),a=document.createElement("a");a.href=T[i][1]+"/index.html";a.textContent=T[i][0];
li.appendChild(a);if(!T[i][2]){{var s=document.createElement("span");s.className="nomap";s.textContent=" no map yet";li.appendChild(s)}}
h.appendChild(li);n++}}}}
if(!n){{var li=document.createElement("li");li.textContent="No town of that name has been checked yet.";h.appendChild(li)}}}});
</script>
<script src="assets/townmap.js"></script>"""
    return page("BusMaps.uk: bus maps for towns in England", body, 0,
                description="Free A4 bus maps for towns in England, drawn automatically from open data.")


def az_page(towns):
    groups = {}
    for t in towns:
        groups.setdefault(bare(t["name"])[:1].upper(), []).append(t)
    letters = "".join(f'<a href="#{l}">{l}</a>' for l in sorted(groups))
    secs = ""
    for l in sorted(groups):
        lis = "".join(f'<li><a href="../{t["slug"]}/index.html">{E(t["name"])}</a>'
                      + ("" if t["drawn"] else ' <span class="nomap">no map yet</span>') + "</li>"
                      for t in groups[l])
        secs += f'<h2 id="{l}">{l}</h2><ul class="az">{lis}</ul>'
    body = f'<h1>All towns, A to Z</h1><p class="small">Every town the build has checked. A town marked <span class="nomap">no map yet</span> has a page saying why, and where else to look.</p><p class="letters">{letters}</p>{secs}'
    return page("All towns | BusMaps.uk", body, 1)


def directory_page(auth, towns):
    ours = {}
    for t in towns:
        for l in t["ltas"]:
            ours.setdefault(l, []).append(t)
    rows = ""
    for lta in sorted(auth.rows, key=str.lower):
        here = ours.get(lta, [])
        mine = ("<p class=\"small\">Our maps here: " + ", ".join(
            f'<a href="../{t["slug"]}/index.html">{E(t["name"])}</a>' for t in here if t["drawn"]) + "</p>"
            if any(t["drawn"] for t in here) else "")
        rows += (f'<section class="lta" id="{anchor(lta)}"><h2>{E(lta)}</h2>{authority_maps(auth, [lta], "../")}'
                 f'{mine}<p class="small">Links checked on {long_date(auth.rows[lta].get("checked"))}.</p></section>')
    body = f"""<h1>Council bus maps</h1>
<p class="lead">What each of England's local transport authorities publishes: a map of its bus network, maps of its towns, or a page of bus information. Where a town has no map of ours, its council's map is the next place to look.</p>
<div class="dir">{rows}</div>"""
    return page("Council bus maps | BusMaps.uk", body, 1,
                description="The bus maps published by each local transport authority in England.")


def about_page(last):
    body = """<h1>About these maps</h1>
<p>Every map here is drawn by a program, from open data, with no person checking it. Each town gets two A4 sheets: the buses within the town, on its streets, and the buses from the town to the places they go. A town is redrawn when its buses change, when someone asks after fixing a place in OpenStreetMap, and at least every ninety days.</p>
<h2>Where the data comes from</h2>
<p>The buses, routes and times come from the <a href="https://www.bus-data.dft.gov.uk/">Bus Open Data Service</a>, which every operator of a local bus service in England must publish to, under the Open Government Licence v3.0. The streets and places come from <a href="https://www.openstreetmap.org/">OpenStreetMap</a>, © OpenStreetMap contributors, under the Open Database Licence. Bus stops come from NaPTAN, and town names and centres from the Office for National Statistics' index of place names.</p>
<h2 id="england">England only</h2>
<p>The Bus Open Data Service covers England, so these maps do too. Scotland and Wales are not in it, and no maps are drawn there.</p>
<h2>Reusing the maps</h2>
<p>The maps are © BusMaps.uk and licensed under <a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0</a>: print them, share them and change them, saying where they came from. The program that draws them and the pipeline that builds this site are open source, under the MIT licence, at <a href="https://github.com/PeterC66/busmaps">github.com/PeterC66/busmaps</a>, which also keeps the record of every town's last build.</p>
<h2 id="who">Who is behind this</h2>
<p>BusMaps.uk is run by me, Peter Cooper, as a volunteer, with no funding and no company behind it. I started it because good bus maps make buses easier to use, and many towns in England don't have a current one. I also enjoy using AI to do useful things. The maps on this site are a starting point. A program draws them with no person checking them, so they will sometimes be wrong or awkward, and I hope to make them better over time.</p>
<p>One person can only take this so far, so I'd love to hear from anyone who might want to take the whole project on and carry it forward. I'd also like to hear from anyone who cares about the map for their own town, whether that's a council, a bus operator, a community group or a keen local. My original idea was maps checked and shaped by the people who know the town, and I can't promise anything, but it may still be worth doing. If either sounds like you, or if you've found a mistake, please email <a href="mailto:info@busmaps.uk">info@busmaps.uk</a>.</p>"""
    return page("About | BusMaps.uk", body, 1)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def main(argv=None):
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
    a = ap.parse_args(argv)
    fps = (load_json(os.path.join(a.state, "fingerprints.json")) or {}).get("towns")
    if fps is None:
        print(f"--state {a.state!r} has no fingerprints.json", file=sys.stderr)
        return 2
    published = load_json(os.path.join(a.state, "published-outcomes.json"), {}) or {}
    last = load_json(os.path.join(a.state, "last-run.json"), {}) or {}
    with open(a.towns, encoding="utf-8") as fh:
        listed = {r["name"]: r for r in csv.DictReader(fh)}
    district = {n: r["district"] for n, r in listed.items()}
    outline = load_json(os.path.join(a.data, "england-outline.json"))
    try:
        public_page = import_public_page(a.engine)
    except ImportError as e:
        print(f"--engine {a.engine!r}: cannot import public_page from draft_town.py ({e})", file=sys.stderr)
        return 2
    auth = Authorities(a.data)

    towns, missing = [], []
    for name in sorted(fps, key=lambda n: (bare(n).lower(), n.lower())):
        slug = public_page(name).split("/", 1)[1]
        o = published.get(name) or {}
        towns.append({"name": name, "slug": slug, "state": fps[name], "ltas": auth.ltas(district.get(name, "")),
                      "drawn": o.get("kind") == "S5", "at": town_point(fps[name], listed.get(name))})
    slugs = {}
    for t in towns:
        if t["slug"] in slugs:
            print(f"two towns share the address busmaps.uk/{t['slug']}: {slugs[t['slug']]} and {t['name']}",
                  file=sys.stderr)
            return 2
        slugs[t["slug"]] = t["name"]

    os.makedirs(a.out, exist_ok=True)
    shutil.copytree(os.path.join(HERE, "assets"), os.path.join(a.out, "assets"), dirs_exist_ok=True)
    for t in towns:
        out = os.path.join(a.out, t["slug"], "index.html")
        lm = None
        if t["drawn"]:
            files = {}
            if a.sheets_url:
                base = a.sheets_url.rstrip("/") + "/" + t["slug"] + "/"
                files = {f: base + f for f in ("internal.jpg", "external.jpg", "internal.pdf", "external.pdf",
                                               "landmarks.json")}
            else:
                src = os.path.join(a.sheets or "", t["name"])
                if not (a.sheets and os.path.exists(os.path.join(src, "internal.jpg"))
                        and os.path.exists(os.path.join(src, "external.jpg"))):
                    missing.append(t["name"])
                    t["drawn"] = False
                else:
                    for f in sorted(os.listdir(src)):
                        if f.endswith((".jpg", ".pdf")) or f == "landmarks.json":
                            os.makedirs(os.path.dirname(out), exist_ok=True)
                            shutil.copy2(os.path.join(src, f), os.path.join(os.path.dirname(out), f))
                            files[f] = f
                    lm = load_json(os.path.join(src, "landmarks.json"))
            if t["drawn"]:
                write(out, town_page(t, auth, a.repo, files, lm))
                continue
        write(out, refused_page(t, auth, a.repo))

    write(os.path.join(a.out, "index.html"), home_page(towns, last, outline))
    write(os.path.join(a.out, "towns", "index.html"), az_page(towns))
    write(os.path.join(a.out, "directory", "index.html"), directory_page(auth, towns))
    write(os.path.join(a.out, "about", "index.html"), about_page(last))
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
