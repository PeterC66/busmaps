# The public site

[`build_site.py`](build_site.py) makes the website from what the build job commits to [`state/`](../state/) and the sheets it publishes: a home page with a town search, one page per town, an A to Z of towns, the council bus maps directory and an about page. It is stage C11 of the plan *Every English town, unattended* (`BusMapsUK/Every English town, unattended - the plan 2026-11-30.md` in the private buses-data repository), with C18's pass of 3 December 2026 on top: each town's bus services as a list and as data, the tags and files search engines and agents read, PDF titles, a phone-sized preview, subset web fonts and the paper-and-marigold design. The pages are hosted on GitHub Pages and the sheets stored in Cloudflare R2 (C12); the workflow's `site` job deploys them, and nothing run by hand here deploys anything.

## What it makes

| Page | Address | What is on it |
|---|---|---|
| Home | `index.html` | What the maps are, a search over every town checked, *Towns near me*, a map of England with a dot for every town checked, how many have maps, the date of the last check |
| A town with maps | `<slug>/index.html` | The map first: a one-line warning that a computer drew it on the dated day, the two A4 sheets with their PDF downloads and sizes, the bus services as the sheet's Services panel lists them (since C18), the places you can reach by bus, one row a place with the buses whose spokes on the external sheet name it (since C19; the external sheet's text alternative, review A-03), what the maps do not show with a bustimes.org link, and *Report a mistake*. The rest — how the maps are made, the licence, *Fixed a place in OpenStreetMap? Rebuild this map* and the landmark rule with `landmarks.json` linked as data — is folded under *How these maps are made* (C18's shorter page) |
| A town's services | `<slug>/services.json` | The same list as data (C18): per route its number, colour, operator, where it goes, days and notes, and since C19 `places`, the places its line on the external sheet names in order outward, the last being where it ends, with what the file is and its licence (CC BY 4.0). Only for a town whose state carries `published.services`; `places` only where it also carries `published.places`, so a town published before C19 claims nothing rather than an empty list |
| Page not found | `404.html` | What GitHub Pages serves for any missing address, at any depth, so every link in it is absolute; marked `noindex` |
| Sitemap | `sitemap.xml` | Every page, each dated by what it shows: a town by its drawn date, a town without maps by its last check |
| For crawlers | `robots.txt` | Allow everything, and where the sitemap is. Read only at a host's root, so it does nothing until the site is served from `busmaps.uk/` (stage E) |
| For agents | `llms.txt` | What the site is, how its addresses are made, and links to the town index, the sitemap and the code |
| Town index | `towns.json` | Every town checked: its page, whether it has maps, where it is, its council and its services file |
| A town without maps | `<slug>/index.html` | Why the engine did not draw it, in plain words (too crowded, a route ending soon, a fault the checks found, no confident centre), its council's own maps from the directory, and bustimes.org |
| All towns | `towns/index.html` | Every town checked, A to Z, marking those with no map yet |
| Council bus maps | `directory/index.html` | Each of England's 76 local transport authorities: its network map, town maps or bus information page, and our maps in its area |
| About | `about/index.html` | How the maps are made, the sources, England only, the licences |
| The story | `about/story/index.html` | Why the project exists, what AI does and does not do in it, what people did, where it might go, and the feedback period; linked by one sentence at the end of About. |

The layout is the town-page mock Peter agreed on 1 December 2026, with his decision of 2 December that the page states the landmark rule rather than listing the places left off. `<slug>` is `public_page()` from the engine's `draft_town.py`, imported rather than copied, so a page is always at the address its sheets' footer prints ("Spotted a mistake? busmaps.uk/wootton-bedford").

## Where each thing comes from

| On the page | From |
|---|---|
| Which towns have a page | `state/fingerprints.json`: every town a run has built. A town no run has built has none |
| Whether it has maps | `state/published-outcomes.json`, kind `S5`. A held town keeps the maps published before the hold, with a note saying a newer rebuild is held |
| *Generated automatically on …* | `published.drawnOn` in `fingerprints.json`: the day the published sheets were drawn, the date their own footer prints. Only a `publish` decision moves it |
| *Last checked for changes on …* | `checkedAt`, the last run that fingerprinted the town; shown when it differs from the drawn date |
| Why a town has no map | Its `kind` (`RED`, `census`, `T6`, `sanity`, `colours`, `centre`, `other`), and for a census refusal its `datedEnd`, which names the route and the date it ends |
| Bus services in a town without a map | `buses` in `fingerprints.json` (Peter, 16 December 2026): for a town whose last build did not draw, or whose map was held, each service of its S1 record with its operator and days, `few` for ten journeys a week or fewer, and `until`, the end date of a route the census refused the town for, which `tile_record.py`'s `buses_of()` reads and `publish.py` keeps. No destinations, because S1 has only stop names for them. The page shows links only, without the list, for `centre`, `other` and a withdrawn town (`LINKS_ONLY` in `build_site.py`), and for a town not rebuilt since the list was first recorded |
| The bus services list, and `services.json` | `published.services` in `fingerprints.json` (C18): the sheet's Services panel as data, which `pipeline/tile_record.py`'s `services_of()` reads from the `routes.json` the S4 folder drew from, so the list can never differ from the sheet. `publish.py` moves it only with the sheets it describes, and an `unchanged` decision fills it in for sheets published before C18 |
| The places you can reach by bus, and each service's `places` | `published.places` in `fingerprints.json` (C19): the external sheet's spokes, each with its badges and the names along it outward, which `tile_record.py`'s `places_of()` reads from the S4 folder's `routes.json` as `gen_external_radial.js` draws it. A tick name the labeller could not place (`unplaced-external.json`) and a spoke of an operator in `hiddenOperators` are left out, so the page names no place the sheet does not; bus stop names are never read. A spoke with several badges credits each of them with every place on it, as the sheet does. Moved and filled in exactly as `services` is, so the published towns gain it at their next rebuild |
| Which files a town offers, and each PDF's size | `published.files` in `fingerprints.json` (C18): the files `upload_sheets.py` put in the store, with their bytes, written by `publish.py --uploaded`. The phone's 1200-pixel preview is offered only where it is listed; without the record, the four C12 files are assumed and no size is stated |
| The landmark rule's numbers | The town's `landmarks.json` `rule` (`sheetCap`, `walkM`) |
| The council | The town list's district, through [`data/lad-to-lta.json`](data/lad-to-lta.json), to a row of [`data/bus-map-directory.json`](data/bus-map-directory.json) |
| bustimes.org | A search for the town's name: that site's place pages are found by searching and checking the district, so their address cannot be made from a name. Nothing here fetches from bustimes.org |
| A town's dot on the home page map | The `centre` its last build chose, in `fingerprints.json`; else its ONS point in the town list |
| England's outline on that map | [`data/england-outline.json`](data/england-outline.json), drawn from the OpenStreetMap England extract by [`make_outline.py`](make_outline.py) |
| The two buttons | With `--report-url` (the repository variable `REPORT_URL`), the report Worker's pages in [`worker/`](../worker/README.md), which need no GitHub account; without it, the issue forms in [`.github/ISSUE_TEMPLATE/`](../.github/ISSUE_TEMPLATE/), which apply the `rebuild` and `mistake` labels themselves |

**Not indexed while the site is on github.io, and what each file is licensed under.** Every page carries `<meta name="robots" content="noindex">` while `--site-url` (the workflow's `SITE_URL`) is a `github.io` address, so the temporary address is never ranked as the site's home and nothing indexed is stranded when the domain moves at stage E; setting `SITE_URL` to busmaps.uk lifts it with no other change (`temporary_host()`, site readiness review M-01, 4 December 2026). The maps, pages, `services.json` and `towns.json` are CC BY 4.0, and the two JSON files carry the Open Government Licence statements of the Bus Open Data Service, NaPTAN and the ONS Index of Place Names, Ordnance Survey's included; `landmarks.json` is OpenStreetMap data, so `pipeline/tile_record.py` writes the ODbL and its attribution into it and the town page's JSON-LD gives that download its own ODbL licence. The pipeline here is MIT, and the engine that draws the sheets is not: it is in `PeterC66/claude-skills` under the Business Source License 1.1. About's *Sources and licences* holds every statement word for word, and the footer links to it (review L-01, L-02, L-03).

**Privacy, and counting visits.** Every page's footer links `/privacy/`, which `privacy_page()` writes (site readiness review L-04). Peter agreed on 4 December 2026 to two privacy-preserving measures and nothing more: **Cloudflare Web Analytics**, which sets no cookie and keeps nothing on the visitor's device, and **Google Search Console**, verified through busmaps.uk's DNS once the domain is on Cloudflare, which puts nothing on the pages at all. `--analytics-token` (the workflow's repository variable **`CF_ANALYTICS_TOKEN`**) adds Cloudflare's beacon, its dashboard snippet word for word, to the foot of every page; while it is empty no page carries it, and the privacy page says nothing is counted. The token is public by design, since it is in every page's source, so it is a variable and not a secret; Cloudflare issues one per hostname, so it changes when `SITE_URL` does. The privacy page's *Google Search* paragraph appears only once `SITE_URL` is no longer a `github.io` address, because until then every page is `noindex` and Search Console has nothing to report. The beacon is the site's one third-party script. The *Reporting a mistake* section and the page's first sentence follow `REPORT`, the report Worker's address, which `--report-url` (the repository variable **`REPORT_URL`**, branch `work/report-form`) sets: empty, they describe GitHub's issue forms and say the site sets no cookies; set, they say the forms are served by a Cloudflare Worker that keeps nothing about the reader, that what is written is published on GitHub, and that Cloudflare Turnstile runs on those two pages and no others and may leave a cookie Cloudflare calls strictly necessary, in words read against Cloudflare's Turnstile Privacy Addendum (last updated 18 June 2025) and its cookies reference on 5 December 2026 (plan item 11). Whichever of `work/privacy` and `work/report-form` merges second keeps one `REPORT = ""` line. The feedback form (branch `work/story`) adds its own section to the privacy page when it opens: its purpose, lawful basis, retention period and Google as its host. Change `PRIVACY_CHANGED` whenever the page says something new.

**Why the buttons use issue forms.** The build only answers an issue labelled `rebuild` and titled `Rebuild: <town>`. A new-issue link carrying `labels=rebuild` returns *404 Not Found* to anyone without permission to label issues (GitHub's *Creating an issue*, read 2 December 2026), which is everyone the button is for. So the link names the form with `template=rebuild.yml` and fills in the title, and the form adds the label. GitHub documents field prefill by `id` for forms but not choosing a form by `template=` with a `.yml` name, so the first real request from someone outside the repository is what proves it (plan C13). An issue form needs the reader to sign in to GitHub, which Peter ruled out for the public site on 4 December 2026, so `--report-url` sends both buttons to the report Worker instead, which opens the same issues itself; the issue forms stay as the door when the Worker is not set up.

**The data files are copies of public files.** `bus-map-directory.json` and `lad-to-lta.json` are copied byte for byte from the public `PeterC66/community-bus-maps` repository (`public/data/bus-map-directory.json` and `src/search/data/lad-to-lta.json`, at its commit `8aa8551`, whose `sync-directory.mjs --check` said both were in step with their source that day). The directory there is a projection of a survey kept in the private buses-data repository: links only, without the survey's notes about each council's website. To refresh them, copy the two files again from a portal checkout whose `npm run sync:directory -- --check` passes. The ONS index spells some district names differently (*Bristol, City of*) and truncates one (*Bournemouth, Christchurch an*); `build_site.py` matches both.

**The assets** are BusMaps.uk's logo, symbol and favicon, from buses-data's `BusMapsUK/brand/logo/`, with two PNGs added in C18 — `busmaps-avatar-1024.png`, the image a shared link shows when a page has no sheet of its own, and `busmaps-symbol-180.png`, the icon a phone keeps on its home screen — and Atkinson Hyperlegible Regular and Bold under the SIL Open Font License ([`assets/fonts/OFL.txt`](assets/fonts/OFL.txt)), served from the site rather than from a font service. The logo is the project's mark and is not covered by the MIT licence of the code.

**The design** (C18) is paper and marigold: the page is the brand's paper `#FAF6EE` and each sheet sits on it in white, as a printed leaflet would; marigold `#E8A33D` is an accent only (the rule under the header, selected text), never text on a light ground, where it reaches only 2.0:1. The colours are named in the head of [`assets/site.css`](assets/site.css).

**The fonts are WOFF2 and WOFF files cut by [`make_fonts.py`](make_fonts.py)** (C18) from the two TTFs beside them, to Basic Latin, Latin-1, Latin Extended-A and the punctuation the pages print: about 19 KB each as WOFF2 and 24 KB as WOFF, where the TTFs are about 54 KB. `site.css` lists the WOFF2 first and the WOFF behind it. A character outside the cut falls back to the next font in the stack. The TTFs stay as the source. WOFF2 needs the Python `brotli` module, installed in the laptop's user site with Peter's agreement on 4 December 2026; without it the script writes only WOFF. **The slashed zero is kept on purpose**: Atkinson Hyperlegible has no plain-zero alternate (its `zero` and tabular `zero.tf` are the same slashed glyph), and the slash is why the brand chose the face, since 0 and O cannot then be confused in a route number such as X40. Run it again only if the TTFs or the cut change, from any folder, with no placeholders; `-E -P` rather than `-I`, because fontTools is in the user site:

```bash
python -E -P make_fonts.py
```

**The home page map** is SVG drawn at build time, not a slippy map: no tile server, no third-party script, nothing fetched, so it still works from disk and stays byte-stable. `build_site.py` writes England's outline into the page, and [`assets/townmap.js`](assets/townmap.js) draws a dot per town from the same index the search reads (`[name, slug, hasMaps, lat, lon]`), a green dot for a town with maps and a small grey one for a town checked without. Pointing at a dot names the town and a click opens its page; a tap on a phone pins the name as a link, so a tap never opens a page by accident. The buttons, the mouse wheel and, once zoomed in, two fingers zoom; at the full view one finger still scrolls the page. The dots are deliberately not links, because seven thousand tab stops would bury the page for a keyboard or a screen reader, which have the search and the A to Z. *Towns near me* asks the browser for its location, uses it only in the page, lists the five nearest towns in miles and frames them on the map; browsers offer it only on `https` or `localhost`, and the page suggests the search when the browser declines. Without the script, the map stays hidden and the page is as it was. Proved on 2 December 2026 on the 28-town state below, and with all 7,101 towns of the town list loaded into the page in the browser, which drew in 82 ms and zoomed in about 20 ms a step. One trap is recorded in `townmap.js`: drawing each dot as a zero-length round cap on one shared path looked cheaper, but Chrome drew only a few hundred of the 7,101, so each dot is its own `<circle>`.

**Recutting the outline** is needed only if the outline should change, never per run. The coastline runs up each estuary and the Welsh and Scottish borders meet it part way along, so the script joins the pieces across gaps of up to 10 km to close the mainland as land. From any folder; `<england .osm.pbf>` is Geofabrik's England extract (on the laptop, `C:/Buses/osm/england-261128/england-261128.osm.pbf`) and `<outline json>` is `data/england-outline.json` in this folder; there are no other placeholders. It takes about two and a half minutes. `-E -P` rather than `-I`, because pyosmium is in the user site:

```bash
python -E -P make_outline.py --pbf <england .osm.pbf> --out <outline json>
```

## The story page and the feedback period

Both were agreed with Peter on 3 December 2026 and are recorded in the plan *Every English town, unattended*, under *The story page and the feedback period*.

**The story page** is the `STORY` text in `build_site.py`, in Peter's own words as he gave them on 9 December 2026: why he started, what AI does and does not do, what people did, where it might go. The four facts about him (his computing background, St Ives and the u3a, that an AI wrote all of the program, that several of the twelve towns were checked with local people) are his, so change them only on his word. What it says about AI was read off the repositories on 3 December 2026: nothing in the build calls an AI. The page is always written, and the About page always links to it.

**The feedback period** is switched by [`data/feedback.json`](data/feedback.json), which ships empty, and so off:

| Key | What it is |
|---|---|
| `formUrl` | The address of the feedback form (a Google Form on Peter's own account). Empty means no feedback anywhere on the site |
| `townField` | Optional: the form's pre-fill key for its town question, such as `entry.1234567`, so a town page's button fills in the town |
| `opens`, `closes` | The window, as `YYYY-MM-DD`, both days included |
| `heard` | What people said and what happened to it: a list of `{"theme": "<plain words, no names>", "outcome": "<one of already, source, program, unattended, noted>"}`, shown on the story page as *What you told us* |

While the window is open, the home page and every town page, with or without a map, carry a *Tell us what you think, until <closes>* panel, and the story page a *Feedback* section. After it closes, the panels go and the story page says the period has ended, keeping *What you told us*. Whether the window is open is judged on the date of the last build run in `state/last-run.json`, never the clock, so the site stays a function of its inputs: the panel appears at the first scheduled build on or after `opens` and goes at the first one after `closes`. Closing the form itself, in Google Forms, is a separate step for Peter on the closing day.

## Running it

From any folder; every `<...>` is a path you choose, and there are no other placeholders:

```bash
python -I build_site.py --state <state folder> --towns <towns csv> --engine <engine assets> --out <site folder> --sheets <sheets folder> --site-url <site url> [--analytics-token <token>]
```

- `<state folder>`: `state/` in a checkout of this repository.
- `<towns csv>`: `towns/town-count_2026-11-27.csv`, the town list the build runs on.
- `<engine assets>`: the `make-bus-leaflet/assets` folder of the engine the build ran (the workflow's `ENGINE_SHA` of `PeterC66/claude-skills`), for `public_page()`.
- `<site folder>`: receives the site. Every link a visitor follows is relative, so it can be opened from disk or served from any host or folder; only what a search engine or another program reads (the canonical link, Open Graph, JSON-LD, the sitemap, `robots.txt`, `llms.txt`, `towns.json`) and the 404 page use absolute addresses, made from `--site-url`.
- `--site-url <site url>`: the address the pages are served at, ending in `/`. Default `https://busmaps.uk/`, the address every sheet's footer prints. The workflow passes the repository variable **`SITE_URL`**, and while that is unset, the repository's own Pages address (`https://peterc66.github.io/busmaps/`); set `SITE_URL` to `https://busmaps.uk/` when the domain moves (stage E).
- `--analytics-token <token>`, optional: the Cloudflare Web Analytics token for the address in `--site-url`, from Cloudflare's dashboard (Analytics & Logs, Web Analytics, the site's *Manage site*, the `token` in its JavaScript snippet). Left out, no page carries the beacon. The workflow passes the repository variable `CF_ANALYTICS_TOKEN`.
- `<sheets folder>`: the published sheets, one folder per town as the build job's `sheets-<tile>` artifacts hold them since C12: `<town>/internal.pdf` and `external.pdf` (the print files), `internal.jpg` and `external.jpg` (the 2400-pixel previews) and `landmarks.json`. They are copied beside each page. A folder of the older kind, with the 300 dpi JPGs and no PDF, still works and offers the JPG.
- `--sheets-url <url>`, in place of `--sheets`, is what the workflow uses: the pages link `<url>/<slug>/internal.jpg` and the rest, the layout [`pipeline/upload_sheets.py`](../pipeline/upload_sheets.py) writes into the R2 bucket, and nothing is copied. The landmark rule is then stated with the engine's own numbers (30 places, 500 m), since `landmarks.json` is not read.

A town page shows the two previews and offers the two PDFs, "A4 PDF, to print", with each PDF's size (read from the folder under `--sheets`, from `published.files` under `--sheets-url`); there is no JPG download (plan C12, agreed by Peter on 2 December 2026). Since C18 a phone loads `<side>-1200.jpg`, a 1200-pixel preview `pipeline/print_sheets.py` makes beside the 2400-pixel one, through `srcset`, wherever the store has it; a town printed before C18 has none and shows the 2400-pixel image. Each PDF's title, which a PDF reader shows in place of the file name and a search engine as the result's heading, is the sheet's own heading, *Buses within Leyburn | BusMaps.uk*. Every link to a sheet ends `?v=<the date it was drawn>`, because the files keep fixed names in the store and a cache must not serve the old sheet after a redraw.

It exits 0 when written, 1 when written but a town published as drawn had no sheets under `--sheets` (it is named, and shown without maps), and 2 on bad arguments. The same state always gives the same bytes: nothing reads the clock.

## Viewing a version on the laptop

**Every version of the site is kept in one place, `C:\Buses\site-previews\`, and one page lists them all, newest first: `file:///C:/Buses/site-previews/index.html`.** [`preview.py`](preview.py) builds a version into its own dated folder there, writes what it was built from into the folder's `preview.json`, and rewrites the list. Peter asked for this on 2 December 2026, so **a session that changes the site runs it and gives Peter the link**. A version is the site code of one commit, or of the files on disk, marked *uncommitted*; the build inputs are not part of it, and until the scheduled build has published real state and sheets they default to the C11 proof's 28 towns in `C:\Buses\runs\c11-proof_2026-12-02\`. Building the same commit from the same inputs again replaces its folder; a build of the files on disk always adds one. Nothing is published, and the folder is in no repository.

From any folder; `<git ref>` is a branch, tag or commit of this repository (omit `--ref` to build the files on disk in the checkout the script is in) and `<words>` is a short note for the list; there are no other placeholders:

```bash
python -I preview.py --ref <git ref> --label "<words>"
```

Opened from disk, every page works except *Towns near me*, because browsers give a location only to `https` or `localhost`. To look at them through `http://localhost:8765/`, serve the folder until you stop it with Ctrl+C:

```bash
python -I preview.py --serve --no-build
```

The other options (`--root`, `--state`, `--sheets`, `--towns`, `--engine`, `--port`) and their defaults are in the script's docstring. It exits 0 built, 1 built but the generator found towns without sheets, 2 on bad arguments or a failed build.

## How it was proved, 2 December 2026

On 28 towns built with engine `f1721c6` from feed `20261127_042338`: the four engine 1.0.1 rebuilds of plan C6 (Leyburn, Castle Cary, Waterlooville, Wootton (Bedford)) and the 24 towns of the C3 proof's national build, which add every kind of town without maps. Their build roots were joined and taken through the workflow's own steps on the laptop, `tiles.py`, `plan_run.py`, `sample_build.py classify`, `tile_record.py rehash`, `sample_build.py gate`, `fingerprint.py` on the national database, `tile_record.py pack` and `publish.py --dry-run`, so the site was built from a real `state/`: 18 towns with maps, and 10 without (3 RED, 6 refused by the checks, Horsham refused for route 398 ending on 18 December). Every one of the 36 sheets' footer addresses is a page the site made, every page's dated line is the date its sheets print, the pages were read in a browser at desktop and phone width against the mock, and a second run gave identical bytes. The proof's folders are on the laptop at `C:\Buses\runs\c11-proof_2026-12-02\`.

## Not done here

- **The workflow builds and deploys it** (C12) in its `site` job, to GitHub Pages, on `main` only, never on a dry run, and only once the repository variable `SHEETS_URL` is set: [the pipeline's README](../pipeline/README.md#where-the-sheets-and-pages-go-c12) says what has to exist first. Until then nothing is deployed.
- **Trigger 2, a change coming**, is not shown: building the map as it will be needs `draft_town.py --asof`.
