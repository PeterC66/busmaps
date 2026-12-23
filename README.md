# BusMaps

Bus maps for every English town the open data can draw, built and refreshed by a scheduled job with nobody touching them.

**Status: live, and not yet announced.** The pages this job builds are published at <https://peterc66.github.io/busmaps/>, hidden from search engines until busmaps.uk points at them. Until then [busmaps.uk](https://busmaps.uk) is still the earlier, hand-checked service.

## What it does

For each town in the list in [`towns/`](towns/), the job draws two A4 sheets from open data: a map of the buses within the town, and a diagram of where its buses go. A town gets sheets when the engine can draw it and passes its own checks; a town it cannot draw, or that has too many routes for one A4 sheet, gets a page that says so and links its transport authority's own map. **England only**, because the bus timetable data used is published for England.

Each sheet carries the date it was made and says it was generated automatically and not checked by a person. A town is rebuilt when its bus services change in the data, when a change is coming within four weeks, when somebody asks after fixing a place in OpenStreetMap, or when its map is ninety days old. A rebuild that would take a town's sheets away, or lose more than half its routes, is held and an issue is opened instead, because that is what a broken or partial data feed looks like.

## Where things are

| What | Where |
|---|---|
| The town list and the script that makes it | [`towns/`](towns/) here |
| The engine that draws the sheets | [`make-bus-leaflet`](https://github.com/PeterC66/claude-skills/tree/f295b236f98bee7073295a4f538f8f27079afaba/make-bus-leaflet) in `PeterC66/claude-skills`, release 1.2.19, commit `f295b23` |
| The build job | [`.github/workflows/build.yml`](.github/workflows/build.yml), with its scripts and how it runs in [`pipeline/`](pipeline/README.md) |
| What each town was last built from, and what is published | [`state/`](state/), committed by every run |
| The town pages | Generated from `state/` and the sheets by [`site/build_site.py`](site/README.md), and deployed to GitHub Pages by the build job's `site` step, at <https://peterc66.github.io/busmaps/> until busmaps.uk is pointed there |
| The sheets themselves | An object store, never git: a full catalogue is several gigabytes and is rebuilt every few months |
| What to do when something goes wrong: pause, take a town down, release a held town, a red run | [`RUNBOOK.md`](RUNBOOK.md) |
| The report Worker, which lets a reader report a mistake or ask for a rebuild without a GitHub account | [`worker/`](worker/README.md) |
| How to contribute, and the terms a contribution is made under | [`CONTRIBUTING.md`](CONTRIBUTING.md) |
| The tests, and the workflow that runs them on every push and pull request | [`tests/`](tests/) and [`.github/workflows/tests.yml`](.github/workflows/tests.yml); see [Tests](#tests) |

## The town list

[`towns/town-count_2026-11-27.csv`](towns/town-count_2026-11-27.csv) has one row per English built-up area in the ONS Index of Place Names, with the regular bus routes within 0.6, 1.0 and 1.6 km of the centre its sheet is drawn round, in the national timetable feed for the week of 30 November 2026. A place qualifies for a sheet with at least two regular routes within 1 km: 3,384 places on that feed. A route is its number whatever its case, so `x81` and `X81` are one route; until 19 December 2026 they counted as two, and five places on the Welsh border, Bishop's Castle, Churchstoke, Clun, Llanymynech and Pant, qualified only that way (site readiness review C-07). The list shows each route as most of the place's journeys spell it. The `built` column marks the twelve towns built by hand before this pipeline: thirteen rows, because The Shelfords spans two built-up areas.

To make the list again, run this from the `towns` folder of a checkout of this repository:

```
python -I town-count_2026-11-27.py --ipn "<IPN csv>" --gtfs "<all_gtfs.zip>" --week 2026-11-30 --out "<dir>" --main main-district_2026-12-16.csv --centres centres_2026-12-16.csv
```

`<IPN csv>` is `IPN_GB_2024.csv` from the ONS Index of Place Names 2024; `<all_gtfs.zip>` is the national GTFS file from the [Bus Open Data Service](https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/all/); `--week` is the Monday of the week the routes are counted in; and `<dir>` is the folder that receives `town-count.csv` and `sample.csv`. A later feed gives different counts.

The ONS index has one point per district for a town that crosses a boundary, and `--main` is the file that says which district is the main one, so that the routes are counted round the part that is the town. Until 16 December 2026 they were counted round the alphabetically first part: St Neots was measured in a Bedford corner of it, and Telford 8 km out, with no regular route near. `--main` also puts the `district` column in order. The run stops if a town in more than one district is missing from the file or has other districts in it. For a new edition of the index, make the list without `--main`, run `main_district.py` on it as below, then make the list again with the new file.

The build does not draw every town round its ONS point. The engine checks the point against the town's name, and moves it when it lies in a neighbour, or when the town's buses meet more than 0.8 km away at a stop that OpenStreetMap also puts at the town's centre. `--centres` names the centre the engine uses for each town, and the routes are counted round that. `lat` and `lon` stay the ONS point, which the build gives the engine to check; `centre_lat`, `centre_lon` and `centre_source` say where the count was made. A town the engine refuses a centre is counted at its ONS point and marked `refused`, so it keeps its place on the list and its page, without a map. Until 17 December 2026 every town was counted at its ONS point: Bridgwater had 1 route there and has 7 where its sheet is drawn.

[`towns/centres-by-hand.csv`](towns/centres-by-hand.csv) holds the few towns the engine's rule gets wrong, each with the centre a person chose, the bus stop the sheet is rooted on (blank leaves that to the build) and the reason. The build reads the same file, so a town is counted where it is drawn. To add a town, give its code and full name exactly as the list has them, then make both files again: the centres with the command below, from the `towns` folder of a checkout, and the list with the command above. A town that already has a map moves at its next rebuild.

```
python -I engine_centres.py --ipn "<IPN csv>" --main main-district_2026-12-16.csv --engine "<engine assets>" --naptan "<naptan.sqlite>" --db "<bus.sqlite>" --osm "<osm.sqlite>" --hand centres-by-hand.csv --out centres_2026-12-16.csv
```

`<engine assets>` is the `make-bus-leaflet/assets` folder of a claude-skills checkout at the commit `build.yml` pins; `<naptan.sqlite>` is the stop register its `naptan_build.py --all` makes; `<bus.sqlite>` is the bus database its `national_feed_build.py` makes from the same `<all_gtfs.zip>`; `<osm.sqlite>` is the index its `osm_index.py` makes from Geofabrik's England extract.

A town that crosses a boundary has several names in its `district` column, and the first is its main one, because the site names the first one's council. The ONS index gives them in alphabetical order, which had St Neots under Bedford, so [`towns/main_district.py`](towns/main_district.py) works out the order: the district with at least 60% of the bus stops filed under the town's own name comes first, and the script's opening comment gives the steps for the towns that does not settle. [`towns/main-district_2026-12-16.csv`](towns/main-district_2026-12-16.csv) holds the evidence for every such town. From the `towns` folder of a checkout of this repository:

```
python -E -P main_district.py boundaries --pbf "<extract.osm.pbf>" --out "<boundaries.json>"
python -I main_district.py order --towns town-count_2026-11-27.csv --ipn "<IPN csv>" --naptan "<naptan.sqlite>" --boundaries "<boundaries.json>" --evidence main-district_2026-12-16.csv --apply
```

`<extract.osm.pbf>` is [Geofabrik's England extract](https://download.geofabrik.de/europe/united-kingdom/england.html), and the first command needs `osmium` installed; `<boundaries.json>` is a working file it writes, not kept in git; `<IPN csv>` is as above; `<naptan.sqlite>` is the stop register the engine's `naptan_build.py --all` makes. Without `--apply` the second command writes the evidence and leaves the list alone. A town the evidence gets wrong goes in the script's `BY_HAND` table, with the reason.

## Tests

[`tests/`](tests/) holds unit tests for the pipeline, the site and the workflow's operator guards. They use the standard library (`unittest`, no pytest) and, for `test_print_sheets.py`, Pillow; they touch no network and need no engine checkout. [`.github/workflows/tests.yml`](.github/workflows/tests.yml) runs them on every push and pull request.

- `test_build_site.py` builds the site twice from a fixture of four towns in [`tests/fixtures/site/`](tests/fixtures/site/). One town is published, one is held, one is too busy to draw and one was refused by the census. The tests check that every page asks not to be indexed while the site's address is on github.io, and that only `404.html` does at busmaps.uk. They check that each town's `landmarks.json` download is offered under the ODbL with the OpenStreetMap credit. They check that About quotes each source's statement and links the Open Government Licence, and that `services.json` and `towns.json` carry the statements. They check that no sentence claims the MIT licence for the engine or the data, and that a second build of the same state gives identical bytes. They check that every page links the privacy page, that Cloudflare Web Analytics' beacon is on every page exactly once with a token and on none without, that the privacy page says which, that it mentions Google Search Console only once the site is at its own address, and that a malformed token is refused. The fixture's `engine/draft_town.py` is a copy of the engine's `public_page()`, the one engine function the site imports; change it if the engine's address rule changes.
- `test_faults.py` checks `pipeline/faults.py`, the list of towns with a fault: a withdrawn town is `withdrawn` whatever its build did, a drawn town the gate held is `held`, the towns that drew are left out unless `--all`, `--kind` ignores case, a dated end is named, and an unknown `--town` exits 2.
- `test_main_district.py` checks `towns/main_district.py`: each step of the rule for a town's main district, the whole script over a made-up border, and that towns checked by hand, St Neots among them, name their own authority in the committed list.
- `test_town_point.py` checks where `towns/town-count_2026-11-27.py` measures a town in more than one district: round its main district's part, over a made-up index and timetable; that a `--main` file which does not fit the index stops the run; and that the committed list measures Telford, St Neots and five others in the town and agrees with the evidence file. It checks that a town is counted at the engine's centre and keeps its ONS point, that a refused town is counted at its ONS point, that a `--centres` file made for other points stops the run, and that the committed list, centres and hand file agree.
- `test_fingerprint.py` builds a two-town feed slice in SQLite and checks that a town whose services are unchanged is skipped, a town whose services changed is rebuilt while its neighbour is not, a new engine rebuilds every town, and a town whose last build stopped is tried again.
- `test_publish.py` folds one tile's record into a state folder with `--dry-run`. It checks what a `publish`, a `hold` and a `none` decision each do to the published outcome and the town page's date, and that a publish whose sheets did not reach the store changes nothing. A town drawn but not printed is unfinished and red, a town owed a rebuild it did not get is not dated as checked, and a failed withdrawal is red.
- `test_print_sheets.py` checks the PDF check, with Chrome and poppler faked and the pictures real: a good pair passes, each fault holds its town and no other, a sheet that times out holds one town, Chrome printing nothing at all is a broken step, and a hold exits 10, the one code besides 0 that `build.yml` goes on after.
- `test_tile_record.py` checks `landmarks_licensed()` and that `pack` publishes `landmarks.json` with the ODbL in it, and that a town that did not draw, or whose map was held, has its buses recorded, with where they go and the places they reach, and with a route the census refused it for added from the log.
- `worker/report.test.mjs` checks the report Worker under Node's own test runner, against a fake GitHub, Turnstile and `towns.json`: a GET never opens an issue, a POST needs Turnstile and a listed town, one open request per town, the caps on open requests and daily reports, a report's words fenced, a reader's words handed back with the email address when GitHub is down, and the App's signed token. Run it with `node --test worker/report.test.mjs` from the same folder; `tests.yml` runs it too.
- `test_mistakes.py` checks `pipeline/mistakes.py`: a report's kind, that only an open report sixty days old is closed, and that a finished month's count is never rewritten; and that the report Worker, GitHub's form and the script use the same words for the kinds.
- `test_operator.py` checks the guards of the site readiness review's operator findings (E-01, O-01, O-03, O-04, O-05), with the AWS CLI replaced by a fake in the test. The upload runs towns side by side, defers the towns its deadline leaves unstarted, and writes its record town by town; `publish.py` reads a deferred town as not live but not red, and a cut-short upload as red. A held town is released only by a login in `RELEASERS`, with a linked reason, in scope, and only its own tile's gate hears of it. The feed check stops a fall of more than a fifth and a feed that is not a zip, and a mass hold opens one issue. `record_failure.py` leaves a commit when the publish job did not. A suppressed town is not rebuilt, uploaded or shown, its files are moved to `_withdrawn/`, and lifting it rebuilds it. The workflow's own text is read for the timeouts, the always-run steps, the `record` job, the pause and the site-only dispatch. `plan_run.py` reuses the cached OpenStreetMap index across engine commits until `osm_index.py`, the osmium pin or 28 days changes it. It takes at most `--max-requests` asked-for towns a run, and `fingerprint.py` does not rebuild a deferred one; the Worker's copy of the schedule matches `build.yml`, and the site step is given `REPORT_URL`. A request newer than the OpenStreetMap extract refreshes it only when it is a week old, and otherwise waits. Every action in the workflows is pinned to a commit with its version beside it, only the two jobs that push keep the checkout's token, and the ONS index is checked against its hash.

To run them, from the root of a checkout of this repository (there are no placeholders):

```
python -I -m unittest discover -s tests -v
```

A test never seen to fail proves nothing. The tests of the site readiness fixes (commit 1c7e7e6) were run against 10913c8, the commit before those fixes, and failed there. For the rest, [`tests/prove_red.py`](tests/prove_red.py) breaks the code one way at a time in a temporary copy and requires the matching test to fail, after a control run of the whole suite has passed. It runs several at once and takes about three minutes; a word after the command runs only the breaks whose test's name contains it. Run it from the same folder, also with no placeholders:

```
python -I tests/prove_red.py
```

If a change to the code means one of its breaks no longer matches, it reports that instead of passing quietly. Update the break when you change the code.

## Licences

- **Code** in this repository: [MIT](LICENSE).
- **Maps, sheets and data** made here: [Creative Commons Attribution 4.0](LICENSE-maps.md), © Peter Cooper as BusMaps.uk, with the attributions the sources require, set out in that file. Each town's `landmarks.json` and `site/data/england-outline.json` are OpenStreetMap data under the Open Database Licence instead.
- **The logo**, symbol and favicon: the project's mark, under neither licence.
- **Contributions** are made under the licence of what they change: [CONTRIBUTING.md](CONTRIBUTING.md).
