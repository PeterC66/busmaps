# BusMaps

Bus maps for every English town the open data can draw, built and refreshed by a scheduled job with nobody touching them.

**Status: being built. Nothing here is published yet.** The site at [busmaps.uk](https://busmaps.uk) is still the earlier, hand-checked service, and stays as it is until this pipeline replaces it.

## What it will do

For each town in the list in [`towns/`](towns/), the job draws two A4 sheets from open data: a map of the buses within the town, and a diagram of where its buses go. A town gets sheets when the engine can draw it and passes its own checks; a town it cannot draw, or that has too many routes for one A4 sheet, gets a page that says so and links its transport authority's own map. **England only**, because the bus timetable data used is published for England.

Each sheet carries the date it was made and says it was generated automatically and not checked by a person. A town is rebuilt when its bus services change in the data, when a change is coming within four weeks, when somebody asks after fixing a place in OpenStreetMap, or when its map is ninety days old. A rebuild that would take a town's sheets away, or lose more than half its routes, is held and an issue is opened instead, because that is what a broken or partial data feed looks like.

## Where things are

| What | Where |
|---|---|
| The town list and the script that makes it | [`towns/`](towns/) here |
| The engine that draws the sheets | [`make-bus-leaflet`](https://github.com/PeterC66/claude-skills/tree/engine-1.1/make-bus-leaflet) in `PeterC66/claude-skills`, tag `engine-1.1` |
| The build job | [`.github/workflows/build.yml`](.github/workflows/build.yml), with its scripts and how it runs in [`pipeline/`](pipeline/README.md) |
| What each town was last built from, and what is published | [`state/`](state/), committed by every run |
| The town pages | Generated from `state/` and the sheets by [`site/build_site.py`](site/README.md); where they are hosted is not yet decided |
| The sheets themselves | An object store, never git: a full catalogue is several gigabytes and is rebuilt every few months |
| The tests, and the workflow that runs them on every push and pull request | [`tests/`](tests/) and [`.github/workflows/tests.yml`](.github/workflows/tests.yml); see [Tests](#tests) |

## The town list

[`towns/town-count_2026-11-27.csv`](towns/town-count_2026-11-27.csv) has one row per English built-up area in the ONS Index of Place Names, with the regular bus routes within 0.6, 1.0 and 1.6 km of its centre in the national timetable feed for the week of 30 November 2026. A place qualifies for a sheet with at least two regular routes within 1 km: 3,294 places on that feed. The `built` column marks the twelve towns built by hand before this pipeline: thirteen rows, because The Shelfords spans two built-up areas.

To make the list again, run this from the `towns` folder of a checkout of this repository:

```
python -I town-count_2026-11-27.py --ipn "<IPN csv>" --gtfs "<all_gtfs.zip>" --week 2026-11-30 --out "<dir>"
```

`<IPN csv>` is `IPN_GB_2024.csv` from the ONS Index of Place Names 2024; `<all_gtfs.zip>` is the national GTFS file from the [Bus Open Data Service](https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/all/); `--week` is the Monday of the week the routes are counted in; and `<dir>` is the folder that receives `town-count.csv` and `sample.csv`. A later feed gives different counts.

## Tests

[`tests/`](tests/) holds unit tests for four pieces of the pipeline and the site. They use the standard library only (`unittest`, no pytest), touch no network and need no engine checkout. [`.github/workflows/tests.yml`](.github/workflows/tests.yml) runs them on every push and pull request.

- `test_build_site.py` builds the site twice from a fixture of four towns in [`tests/fixtures/site/`](tests/fixtures/site/). One town is published, one is held, one is too busy to draw and one was refused by the census. The tests check that every page asks not to be indexed while the site's address is on github.io, and that only `404.html` does at busmaps.uk. They check that each town's `landmarks.json` download is offered under the ODbL with the OpenStreetMap credit. They check that About quotes each source's statement and links the Open Government Licence, and that `services.json` and `towns.json` carry the statements. They check that no sentence claims the MIT licence for the engine or the data, and that a second build of the same state gives identical bytes. The fixture's `engine/draft_town.py` is a copy of the engine's `public_page()`, the one engine function the site imports; change it if the engine's address rule changes.
- `test_fingerprint.py` builds a two-town feed slice in SQLite and checks that a town whose services are unchanged is skipped, a town whose services changed is rebuilt while its neighbour is not, and a new engine rebuilds every town.
- `test_publish.py` folds one tile's record into a state folder with `--dry-run`. It checks what a `publish`, a `hold` and a `none` decision each do to the published outcome and the town page's date, and that a publish whose sheets did not reach the store changes nothing.
- `test_tile_record.py` checks `landmarks_licensed()` and that `pack` publishes `landmarks.json` with the ODbL in it.

To run them, from the root of a checkout of this repository (there are no placeholders):

```
python -I -m unittest discover -s tests -v
```

A test never seen to fail proves nothing. The tests of the site readiness fixes (commit 1c7e7e6) were run against 10913c8, the commit before those fixes, and failed there. For the rest, [`tests/prove_red.py`](tests/prove_red.py) breaks the code one way at a time in a temporary copy and requires the matching test to fail, after a control run of the whole suite has passed. Run it from the same folder, also with no placeholders:

```
python -I tests/prove_red.py
```

If a change to the code means one of its breaks no longer matches, it reports that instead of passing quietly. Update the break when you change the code.

## Licences

- **Code** in this repository: [MIT](LICENSE).
- **Maps, sheets and data** made here: [Creative Commons Attribution 4.0](LICENSE-maps.md), with the attributions the sources require, set out in that file.
