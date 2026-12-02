# The build pipeline

The workflow [`.github/workflows/build.yml`](../.github/workflows/build.yml) builds the catalogue: every qualifying town in [`towns/`](../towns/), drawn by the engine in [`PeterC66/claude-skills`](https://github.com/PeterC66/claude-skills), rebuilt only when one of the triggers below names it, gated so that a broken feed cannot replace good sheets, and recorded in [`state/`](../state/). It is stage C8 of the plan *Every English town, unattended* (`BusMapsUK/Every English town, unattended - the plan 2026-11-30.md` in the private buses-data repository), and the design it follows is that plan's C3: twenty tiles of towns, each job cutting its own slice of the national bus feed.

## What one run does

| Job | What it does |
|---|---|
| prepare | Downloads the national BODS feed and builds the NaPTAN register and the ONS index. Restores the OpenStreetMap index from the Actions cache, or builds it from Geofabrik's latest England extract when the cached one is 28 days old or a rebuild request is newer than it (about an hour, because Geofabrik serves a runner at about 0.6 MB/s). Splits the town list into twenty tiles (`tiles.py`) and writes the plan (`plan_run.py`): the scope, the open rebuild requests, the extract. |
| tile, one per tile in scope, all at once | Cuts the tile's slice of the feed (`region_feed_build.py`), fingerprints every town in scope (`fingerprint.py`), and builds the towns a trigger names with `sample_build.py run`, then `classify`, then `gate` against `state/published-outcomes.json`. `tile_record.py` re-hashes the sheets before the gate and packs a record after it. |
| publish | Folds every tile's record into `state/` (`publish.py`), opens an issue for each town the gate held, closes the held issues of towns that now pass, answers the rebuild requests, and commits `state/` to `main`. It runs however the tile jobs ended, so every run commits. |

The engine is pinned by commit in the workflow's `ENGINE_SHA`: `f1721c6`, which is the `engine-1.0.1` tag (`6638e91`) plus claude-skills #437, the change gate and the record of each run's inputs. The tag itself has no `gate`. Every path handed to the engine is absolute, because `sample_build.py` runs each draft with the engine folder as its working folder.

**Until C12 the sheets are not published anywhere public.** Each tile keeps the sheets of the towns the gate publishes as a run artifact, `sheets-<tile>`, for 90 days. C12 replaces that step with an upload to the object store. The pages are made from `state/` and those sheets by [`site/build_site.py`](../site/build_site.py) (C11, [`site/README.md`](../site/README.md)), which the workflow does not run until C12 chooses where they go.

## The triggers

A town in scope is rebuilt when any of these holds; each run's `state/last-run.json` counts them.

| Reason | When | Plan trigger |
|---|---|---|
| `new` | The town has never been built by this job | — |
| `services` | Its fingerprint moved since its last build | 1, services changed |
| `asked` | An open issue labelled `rebuild` is titled `Rebuild: <town>`, the town spelt as in the list | 3, anyone asks |
| `age` | Its last build is 90 days old or older | 4, ninety days old |
| `datedEnd` | The census refused it for a route ending inside 28 days, and the feed version has changed since | 5, refused for a dated end |
| `engine` | It was drawn by another engine commit | — |
| `force` | The run was started with *force* | — |

**The fingerprint** of a town is a hash over every route calling within 2 km of the town's centre. For each route (operator and number) and each day type over the next 28 days (weekdays, Saturdays, Sundays), it records whether the route runs on a typical day, its trips a day as a doubling band, and the stops its typical journeys serve. It also records whether every service of the route ends inside those 28 days. It moves when what a sheet draws changes, and when a route's end comes inside the census's 28-day horizon. Measured on tile 6's 164 towns: from 11 January 2027, 9 move one week on. Across Christmas most move, because the typical day really changes. `fingerprint.py`'s own header has the measurements behind each choice.

**Trigger 2, a change is coming, is recorded but not built.** Each town's `changeComing` in `state/fingerprints.json` is the first of the next four weeks whose fingerprint differs from today's. Building the map as it will be on that date needs `draft_town.py --asof`, which engine 1.0.1 does not have, and showing it beside the current map needs C11. Until then the town rebuilds through trigger 1 once the change reaches today's window.

**How a request arrives.** Each town page's *Rebuild this map* button opens the issue form [`rebuild.yml`](../.github/ISSUE_TEMPLATE/rebuild.yml) with the title filled in, and the form applies the `rebuild` label, because a `labels=` parameter in a link gives a 404 to anyone who cannot label issues. *Report a mistake* opens [`mistake.yml`](../.github/ISSUE_TEMPLATE/mistake.yml), labelled `mistake`, which the build does not read. `publish.py` creates all three labels on every run, since a form's label is applied only if it exists.

**A rebuild request's answer.** The request is closed with what the rebuild found: new sheets drawn, nothing changed (and where to correct the data at source), held by the gate, or not drawn. "Nothing changed" is possible only because `tile_record.py rehash` masks engine 1.0.1's line *Generated automatically on &lt;date&gt;*, which the engine's own `classify` mask predates. A request naming no town in the list is closed saying so. An issue title is anyone's text, so it is compared in Python and never reaches a shell.

## The state

| File | What it holds |
|---|---|
| `state/fingerprints.json` | Per town: the fingerprint and routes of its last build, that build's date, feed version, engine commit and centre, its outcome and the gate's decision, a census refusal's dated route, and the latest `changeComing` and `checkedAt`; and `published`, the day the published sheets were drawn and their feed and engine, which only a `publish` decision moves, so an unchanged or held rebuild leaves the town page's date alone |
| `state/published-outcomes.json` | Per town, the outcome now published, which the next gate compares with. A held town keeps its old outcome, because its old sheets stay |
| `state/last-run.json` | The last run: when, the data and engine, the scope, what each trigger selected, the gate's tally, any tile that did not report, and the issues touched |

## Running it by hand

From the repository's **Actions** tab, choose *Build the catalogue*, then *Run workflow*. It takes three inputs:

- **scope**: `built` (the default: the twelve towns built by hand before this pipeline, plan C13), `all` (every qualifying town), or town names exactly as spelt in the town list, separated by `;`. A name not in the list stops the run before anything is built.
- **force**: rebuild every town in scope whatever its fingerprint says.
- **dry_run**: build and gate, but commit nothing and touch no issue. A run started from any branch other than `main` is always a dry run. The state it would have committed is kept as the run's `state` artifact.

The same from a terminal, from any folder, with no placeholders: `gh workflow run build.yml --repo PeterC66/busmaps -f scope=built -f dry_run=true`.

## The schedule: enabled 2 December 2026

**Twice a week, Tuesday and Friday at 06:17 UTC, building the twelve `built` towns until stage D, then every town.** Peter agreed it on 2 December 2026, and it is these lines under `on:` in the workflow, with the repository variable `SCHEDULE_SCOPE` left unset:

```yaml
  schedule:
    - cron: "17 6 * * 2,5"
```

- **Twice a week, not once.** The Actions cache evicts an entry unused for seven days, so a weekly run would usually find the 3.9 GB OpenStreetMap index gone and spend an hour rebuilding it from Geofabrik every week. Runs three and four days apart keep it, and an unchanged run costs only free minutes: 2 to 23 minutes to download the feed (both measured in C3), then about ten minutes a tile to cut its slice and fingerprint its towns (41 seconds for tile 6's 164 towns on the laptop).
- **Not daily.** BODS republishes daily, but a rebuild request promises no time, the census horizon is 28 days, and a change coming is seen four weeks ahead, so a three-to-four-day delay loses nothing a reader would notice. Daily runs would be seven twenty-job runs a week on a free account whose terms allow excessive use to be restricted.
- **06:17 UTC.** After BODS writes the day's feed (the feed of 27 November is stamped 04:23), and off the hour, when GitHub says scheduled runs are delayed most and may be dropped.
- **The twelve towns first.** A scheduled run has no inputs; it builds the repository variable `SCHEDULE_SCOPE`, or `built` while that is unset. The first build of every town is stage D, on a feed published after Christmas, so seasonal 28-day refusals do not fill it. Set `SCHEDULE_SCOPE` to `all` then, under *Settings → Secrets and variables → Actions → Variables*.
- **The sixty-day rule.** Every run commits `state/last-run.json`, so a run that succeeds at least once in sixty days keeps the schedule alive. Whether GitHub counts a commit made by the workflow's own token as activity is not documented, which is what C13 (T9) reads back.
