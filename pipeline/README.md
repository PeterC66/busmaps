# The build pipeline

The workflow [`.github/workflows/build.yml`](../.github/workflows/build.yml) builds the catalogue: every qualifying town in [`towns/`](../towns/), drawn by the engine in [`PeterC66/claude-skills`](https://github.com/PeterC66/claude-skills), rebuilt only when one of the triggers below names it, gated so that a broken feed cannot replace good sheets, and recorded in [`state/`](../state/). It is stage C8 of the plan *Every English town, unattended* (`BusMapsUK/Every English town, unattended - the plan 2026-11-30.md` in the private buses-data repository), and the design it follows is that plan's C3: twenty tiles of towns, each job cutting its own slice of the national bus feed.

## What one run does

| Job | What it does |
|---|---|
| prepare | Downloads the national BODS feed and builds the NaPTAN register and the ONS index. Restores the OpenStreetMap index from the Actions cache, or builds it from Geofabrik's latest England extract when the cached one is 28 days old, or is at least seven days old and a rebuild request is newer than it (about an hour, because Geofabrik serves a runner at about 0.6 MB/s). Splits the town list into twenty tiles (`tiles.py`) and writes the plan (`plan_run.py`): the scope, the open rebuild requests, the extract. |
| tile, one per tile in scope, all at once | Cuts the tile's slice of the feed (`region_feed_build.py`), fingerprints every town in scope (`fingerprint.py`), and builds the towns a trigger names with `sample_build.py run`, then `classify`, then `gate` against `state/published-outcomes.json`. `tile_record.py` re-hashes the sheets before the gate. For each town the gate publishes, `print_sheets.py` prints both sheets to vector PDFs with Chrome, makes the 2400-pixel previews, and checks each PDF against the build's own JPG, holding the town if one fails (C12). `tile_record.py` then packs a record, and the PDFs and previews as `sheets-<tile>`. |
| publish | Leaves out the sheets of near-copies (`near_copies.py`, C10, below). Uploads each published town's PDFs, previews and `landmarks.json` to the R2 bucket and reads them back (`upload_sheets.py`, C12). Folds every tile's record into `state/` (`publish.py --uploaded`), moving a town's published outcome only if its upload was read back. Opens an issue for each town held, closes the held issues of towns that now pass, answers the rebuild requests, looks after the mistake reports (`mistakes.py`), and commits `state/` to `main`. It runs however the tile jobs ended, so every run commits. |
| site | Builds the pages from the `state/` just committed (`site/build_site.py --sheets-url`) and deploys them to GitHub Pages (C12). On `main` only, never on a dry run, and only once `SHEETS_URL` is set. |

The engine is pinned by commit in the workflow's `ENGINE_SHA`: `f295b23`, engine 1.2.19 (claude-skills #471), which carries the change gate, the colour register and the house style a drafted town carries. Changing it changes every town's engine, so the next run rebuilds every town. It does not rebuild the OpenStreetMap index (about an hour from Geofabrik) unless `osm_index.py` or the osmium version it pins changed, because that cache is keyed by those two and not by the engine commit (`plan_run.py`, `osm_builder`). Every path handed to the engine is absolute, because `sample_build.py` runs each draft with the engine folder as its working folder.

**Where the sheets and the pages go** is C12, [below](#where-the-sheets-and-pages-go-c12): the sheets in one Cloudflare R2 bucket, the pages on GitHub Pages. Until the bucket's secrets and variables exist, nothing is uploaded or deployed, and no town's published outcome moves; each tile still keeps its PDFs and previews as the run artifact `sheets-<tile>` for 90 days.

## The triggers

A town in scope is rebuilt when any of these holds; each run's `state/last-run.json` counts them.

| Reason | When | Plan trigger |
|---|---|---|
| `new` | The town has never been built by this job | — |
| `services` | Its fingerprint moved since its last build | 1, services changed |
| `asked` | An open issue labelled `rebuild` is titled `Rebuild: <town>`, the town spelt as in the list | 3, anyone asks |
| `age` | Its last build is 90 days old or older | 4, ninety days old |
| `datedEnd` | The census refused it for a route ending inside 28 days, and the feed version has changed since | 5, refused for a dated end |
| `endingSoon` | It was drawn with a minor route left off and named because the bus data lists it only until a date inside 28 days (engine 1.2.12), and the feed version has changed since, or that date has passed since the build, so the note comes off | — |
| `unfinished` | Its last build stopped before it finished (kind `other`), so its page's "It tries again at its next run" is true | — |
| `engine` | It was drawn by another engine commit | — |
| `force` | The run was started with *force* | — |
| `released` | A person released the town the change gate held (the dispatch input `release`, [RUNBOOK.md](../RUNBOOK.md#release-a-held-town)) | — |
| `lifted` | The town was in `state/suppressed.json` and no longer is, so it is drawn again | — |
| `unmerged` | The town showed a near-copy's sheet and has left its group without being rebuilt, so it is drawn again for sheets of its own (C10) | — |

A town listed in `state/suppressed.json` is never rebuilt, whatever else holds.

**A request newer than a young extract waits** (site readiness review S-11, 21 December 2026). Anyone can ask for a rebuild, usually after fixing a place in OpenStreetMap, and each ask used to cost an hour's refresh of England's streets. Now a refresh for a request needs an extract at least seven days old (`OSM_MIN_AGE_DAYS`, `plan_run.py --osm-min-age`); until then the request is marked `deferred` and `waitsForOsm` in the plan and stays open, because rebuilding on streets from before the fix would close it saying nothing had changed. With runs on Tuesdays and Fridays it waits one run at most, or two if the extract was made the day of a run.

**The fingerprint** of a town is a hash over every route calling within 2 km of the town's centre. For each route (operator and number) and each day type over the next 28 days (weekdays, Saturdays, Sundays), it records whether the route runs on a typical day, its trips a day as a doubling band, and the stops its typical journeys serve. It also records whether every service of the route ends inside those 28 days. It moves when what a sheet draws changes, and when a route's end comes inside the census's 28-day horizon. Measured on tile 6's 164 towns: from 11 January 2027, 9 move one week on. Across Christmas most move, because the typical day really changes. `fingerprint.py`'s own header has the measurements behind each choice.

**Trigger 2, a change is coming, is recorded but not built.** Each town's `changeComing` in `state/fingerprints.json` is the first of the next four weeks whose fingerprint differs from today's. Building the map as it will be on that date needs `draft_town.py --asof`, which engine 1.0.1 does not have, and showing it beside the current map needs C11. Until then the town rebuilds through trigger 1 once the change reaches today's window.

**How a request arrives.** Each town page's *Rebuild this map* button opens a request without the reader needing a GitHub account, through the report Worker in [`worker/`](../worker/README.md), whenever the repository variable `REPORT_URL` is set: the Worker opens the issue, labelled `rebuild` and titled `Rebuild: <town>`, on the reader's behalf. With `REPORT_URL` unset the button opens the issue form [`rebuild.yml`](../.github/ISSUE_TEMPLATE/rebuild.yml) with the title filled in, and the form applies the `rebuild` label, because a `labels=` parameter in a link gives a 404 to anyone who cannot label issues. *Report a mistake* goes the same two ways, to an issue labelled `mistake` ([`mistake.yml`](../.github/ISSUE_TEMPLATE/mistake.yml)), which no build is started by; [below](#the-mistake-reports). `publish.py` creates all three labels on every run, since a form's label is applied only if it exists.

**At most 25 asked-for towns a run.** Since anyone can ask, `plan_run.py --max-requests` (25) takes the oldest requests' towns first, a town counting once however many requests name it, and marks the rest `deferred`: this run neither rebuilds them nor answers them, so they stay open for the next. A deferred request does not make the run refresh the OpenStreetMap extract either.

**A rebuild request's answer.** The request is closed with what the rebuild found: new sheets drawn, nothing changed (and where to correct the data at source), held by the gate, or not drawn. "Nothing changed" is possible only because `tile_record.py rehash` masks engine 1.0.1's line *Generated automatically on &lt;date&gt;*, which the engine's own `classify` mask predates. A request naming no town in the list is closed saying so. An issue title is anyone's text, so it is compared in Python and never reaches a shell.

## The mistake reports

[`mistakes.py`](mistakes.py) runs in the publish job on every build run (buses-data's plan, item 25). It labels a report that has no kind, which is one made through GitHub's own form, from that form's answer; closes an open report that is sixty days old, labelled `closed-60-days`, unless it is labelled `keep-open`; and counts the reports of each month by kind into `state/mistake-reports.json`. The report Worker answers them ([`worker/README.md`](../worker/README.md#how-a-mistake-is-answered)); this never does. A failure is a warning on the run and holds nothing back.

## The state

| File | What it holds |
|---|---|
| `state/fingerprints.json` | Per town: the fingerprint and routes of its last build, that build's date, feed version, engine commit and centre, its outcome and the gate's decision, a census refusal's dated route, and the latest `changeComing` and `checkedAt`; and `published`, the day the published sheets were drawn and their feed and engine, which only a `publish` decision moves, so an unchanged or held rebuild leaves the town page's date alone |
| `state/published-outcomes.json` | Per town, the outcome now published, which the next gate compares with. A held town keeps its old outcome, because its old sheets stay |
| `state/colours.json` | Per town, its colour register (C15): which of the twelve colours each route is drawn in and since when, and the colours of withdrawn routes held back for 182 days before reuse. A town's entry moves only when its new sheets go live, so it always describes the sheets that are up. Recolouring a route is done by editing this file and nothing else; see below |
| `state/mistake-reports.json` | Mistake reports by the month they were opened and by kind (`bus`, `place`, `engine`, `other`), open or closed. A month that was over at the last count is never rewritten; a report deleted before then drops out |
| `state/last-run.json` | The last run: when, the data and engine, the scope, what each trigger selected, the gate's tally, any tile that did not report, and the issues touched; the towns released and suppressed, whether a mass hold was opened, and `feedCounts`, the operators, routes and trips of the feed it built on, which the next run's feed check compares with. A run whose state was not folded adds `failed` here instead (`record_failure.py`) |
| `state/suppressed.json` | Edited by a person, never by a run: the towns whose sheets are taken down, each with why and since when. A listed town is not rebuilt, uploaded or shown; its files are moved to `_withdrawn/<slug>/` in the store. Deleting its entry lifts it. [RUNBOOK.md](../RUNBOOK.md#a-bad-map-is-live) |
| `state/keepers.json` | Edited by a person, never by a run: the towns chosen to keep the sheet of a group of near-copies, each with why and since when, ahead of the rule's own order. [RUNBOOK.md](../RUNBOOK.md#choose-which-near-copy-keeps-its-sheet) |

**Near-copies (C10).** Two places whose sheets draw exactly the same routes, and where at least half the stops within 1.2 km of the centre of the place with fewer are within 1.2 km of the other's too, print one sheet, the keeper's; the rule and why are buses-data's `Development Docs/near-copies-rule_2026-12-04.md`, agreed by Peter on 4 December 2026, and `near_copies.py`'s header. `tile_record.py` records each drawn town's `reachStops` and `ownStops`; the publish job's first step, `near_copies.py`, works out the groups and removes each merged town's new sheets before the upload; `publish.py` reaches the same groups from the same inputs, gives each merged town `nearCopy` in `state/fingerprints.json` and no published outcome of its own, and keeps `drawnRoutes`, `reachStops` and `ownStops` for every drawn town so the next run can compare towns it does not rebuild. A keeper change is held with an issue (*Keeper held: …*), and a town that leaves its group is rebuilt (`unmerged`). Only towns that drew take part, so a refused place never merges and its neighbour publishes as itself.

## The house style (C15)

Engine 1.1 draws a town the way the hand-made maps do, and two of its parts need something from this repository.

**The colour register, `state/colours.json`.** Each draft reads its town's entry and keeps every route in the colour it already has. A new route takes the free colour most distinct from the routes that share its roads, and a withdrawn route's colour is held back for 182 days before another route may have it. The palette has twelve colours and no colour is drawn twice, so a town with more than twelve routes is not drawn: it is refused (`kind: colours`) and keeps whatever it had. The gate holds a rebuild that draws a published route in another colour unless this file, as committed before the run, already gives it that colour, so **the one way to recolour a route is to edit its `colour` here and commit**; the next rebuild then publishes and says "recoloured by the register". An edit that would put one colour on two routes is refused, never drawn.

**The buses the feed lacks, `towns/feed-lacks.json`.** Some towns have buses the open data does not carry (a dial-a-ride, a community minibus, a council-run service). The private repository records them, one entry each, in its `service-facts.json`; nothing public reads that repository, so [`feed_lacks.py`](feed_lacks.py) exports the entries decided as to be drawn with a line for the sheet, keyed by town as `towns/` spells it, and the export is committed here. A town with entries gets a short "Also serving" note on its map; every public sheet also carries one standing sentence in its footer saying that dial-a-ride and community buses not in the open data are not shown. Re-export after the private register changes, from the root of this repository; both paths are real on the laptop that holds both repositories, and there are no placeholders:

```bash
python -I pipeline/feed_lacks.py --facts "C:/Buses/buses-data/service-facts.json" --towns towns/town-count_2026-11-27.csv --out towns/feed-lacks.json
```

## Running it by hand

From the repository's **Actions** tab, choose *Build the catalogue*, then *Run workflow*. It takes three inputs:

- **scope**: `built` (the default: the twelve towns built by hand before this pipeline, plan C13), `all` (every qualifying town), or town names exactly as spelt in the town list, separated by `;`. A name not in the list stops the run before anything is built.
- **force**: rebuild every town in scope whatever its fingerprint says.
- **release**: publish towns the change gate held, `<town>=<why the change is real, with a link to the evidence>`, several separated by `;`. Only the logins in `RELEASERS` in the workflow may (Peter alone, decided on 4 December 2026); the town must be in the scope. [RUNBOOK.md](../RUNBOOK.md#release-a-held-town).
- **accept_feed**: the bus feed fell by more than a fifth since the last feed built on, and the fall is real; build on it.
- **site_only**: build nothing; rebuild and deploy the pages from `state/` on `main` as it stands, for a suppression or a rollback.
- **dry_run**: build and gate, but commit nothing and touch no issue. A run started from any branch other than `main` is always a dry run. The state it would have committed is kept as the run's `state` artifact.

The same from a terminal, from any folder, with no placeholders: `gh workflow run build.yml --repo PeterC66/busmaps -f scope=built -f dry_run=true`.

## The schedule: enabled 2 December 2026

**Twice a week, Tuesday and Friday at 07:41 UTC, building the twelve `built` towns until stage D, then every town.** Peter agreed it on 2 December 2026 and moved it from 06:17 to 07:41 on 8 December, and it is these lines under `on:` in the workflow, with the repository variable `SCHEDULE_SCOPE` left unset:

```yaml
  schedule:
    - cron: "41 7 * * 2,5"
```

- **Twice a week, not once.** The Actions cache evicts an entry unused for seven days, so a weekly run would usually find the 3.9 GB OpenStreetMap index gone and spend an hour rebuilding it from Geofabrik every week. Runs three and four days apart keep it, and an unchanged run costs only free minutes: 2 to 23 minutes to download the feed (both measured in C3), then about ten minutes a tile to cut its slice and fingerprint its towns (41 seconds for tile 6's 164 towns on the laptop).
- **Not daily.** BODS republishes daily, but a rebuild request promises no time, the census horizon is 28 days, and a change coming is seen four weeks ahead, so a three-to-four-day delay loses nothing a reader would notice. Daily runs would be seven twenty-job runs a week on a free account whose terms allow excessive use to be restricted.
- **Started by Cloudflare, with GitHub's schedule as the backstop (since 12 December 2026).** GitHub's scheduler was late or missing three times in a row: 4 December 8h37m late, 8 December never, 11 December 17h late (run 48908598142), and buses-data's daily cron drifted from about 03:30 to about 19:45 over a week, so moving the hour did not help. The report Worker now has a Cloudflare cron trigger, every day at 05:45 UTC, and on Tuesdays and Fridays it calls `workflow_dispatch` for this workflow on `main` with `scope` set to `scheduled`, which builds `SCHEDULE_SCOPE` exactly as a scheduled run does ([`worker/README.md`](../worker/README.md#the-builds-clock)). The cron above stays as the backstop: if the Worker's call never arrives, GitHub's still starts a run, however late. When both arrive, the second waits for the first in the `build-catalogue` concurrency group and skips every unchanged town, at the cost of free minutes. A dispatched run shows in *Actions* as `workflow_dispatch`, by the owner of the Worker's token, created a minute or so after 05:45. The bus-work worklist in claude-skills raises a row when the newest scheduled or dispatched run of this workflow on `main` is more than four days old.
- **07:41 UTC.** After BODS writes the day's feed (the feed of 27 November is stamped 04:23), off the hour, and clear of the 06:00 UTC surge of nightly jobs. It was 06:17 until 8 December, and a minute past the quarter was not enough: the 4 December run was queued 8h37m (06:17 to 14:54), and on 8 December nothing had started by 14:27. GitHub holds a scheduled event in an internal queue before it creates the run, so the delay is not the runner's, and moving the hour is the remedy. If 07:41 is also late, try an hour well away from the top of any hour and from 06:00 to 09:00, rather than another minute.
- **The twelve towns first.** A scheduled run has no inputs; it builds the repository variable `SCHEDULE_SCOPE`, or `built` while that is unset. The first build of every town is stage D, on a feed published after Christmas, so seasonal 28-day refusals do not fill it. Set `SCHEDULE_SCOPE` to `all` then, under *Settings → Secrets and variables → Actions → Variables*.
- **The sixty-day rule.** GitHub disables a public repository's schedules after sixty days without "repository activity". Every run on `main` commits to `state/`, however it ends: the publish job commits the folded state, and when it did not (prepare failed, or the publish job failed before its commit) the last job, `record`, commits the failure into `state/last-run.json` (`record_failure.py`, site readiness review O-04). GitHub does not define activity, nor say whether a commit made by the workflow's own token counts, and documents no warning before it disables a schedule; [RUNBOOK.md](../RUNBOOK.md#the-schedule-stopped) says what to do if it does.

## Where the sheets and pages go (C12)

**The sheets go in one Cloudflare R2 bucket and the pages on GitHub Pages**, agreed by Peter on 2 December 2026; the reasoning and the measurements are the plan's section *Hosting the pages and the sheets (C12)*. A town publishes a vector PDF pair, the print file, and a 2400-pixel preview pair, the image its page shows; the 300 dpi JPG is made and checked by every build but not published.

**The PDF check** ([`print_sheets.py`](print_sheets.py)). The JPG is the engine's proven artefact and the PDF comes from Chrome, a second renderer, so each PDF is checked against its JPG in the tile job, and a town that fails is held exactly as the change gate holds one: its old sheets stay and an issue titled *Rebuild held: &lt;town&gt; - the PDF check failed* lists what failed. It checks for one A4 landscape page; fonts that are Arial or Liberation Sans only, the face a runner without Arial substitutes; no `â€` or `Â` in the PDF's text, which is what an en dash looks like when the page's character set is not read as UTF-8; and the PDF drawn back at 150 dpi against the JPG, by the mean difference and by the worst 1 cm square. Every measurement is in the run's `tile-*` artifact as `print.json`. It was proved on 2 December 2026 by breaking each check on purpose (the script's `--break`, which the build never uses): a page with no character set, Times New Roman, and each sheet printed from the town's other SVG were held, and the eight good sheets passed. The limits and the measurements behind them are in the script's header.

**The upload** ([`upload_sheets.py`](upload_sheets.py)). Each town's files go to fixed names, `<slug>/internal.pdf`, `external.pdf`, `internal.jpg`, `external.jpg` and `landmarks.json`, with `Cache-Control: public, max-age=86400` (each PDF also with `Content-Disposition: attachment`, so it saves as `busmaps-<town>-<side>.pdf`, which a link's `download` attribute cannot do across addresses), and every object is read back with a `HEAD` whose size must match. A town the gate holds is not uploaded, so its old files stay where its page points. `uploaded.json` lists the towns whose every file was read back, each with `version`, a hash of its files that `publish.py` keeps as `published.version` and every link to a sheet carries, and `publish.py` moves `state/published-outcomes.json` and the town's dated line only for those. A town whose new sheets did not go up is folded as unfinished: none of its build is recorded, so whatever chose it chooses it again at the next run, and its rebuild request stays open. A failed upload makes the run red; an upload skipped because there is no store yet, because the run is a dry run, or because the variable `PUBLISH_PAUSED` is set, says so on the run's page and is not red.

**In parallel, inside a deadline** (site readiness review E-01). The upload runs sixteen towns at once, each town's previews and data before its PDFs, and starts no town after 75 minutes; the step stops at 90 and the publish job at 120. A town the deadline leaves unstarted is *deferred*: not live, tried again next run, and not red, because a first publication of the whole catalogue takes several runs (at about 2.3 seconds an object, seven objects a town, sixteen at once moves about a thousand towns an hour). `uploaded.json` is rewritten after every town, marked "partial" until the end, and the fold step runs whatever the upload did, so a step cut short still records what went up and goes red.

**What has to exist before it publishes anything**, all of it Peter's, in this order:

1. A Cloudflare account, with R2 added, and one bucket.
2. An R2 API token with *Object Read & Write* on that bucket only.
3. In this repository, under *Settings → Secrets and variables → Actions*: the secrets `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` from that token, and the variables `R2_ACCOUNT_ID` (the Cloudflare account id) and `R2_BUCKET` (the bucket's name). From the next run, new sheets are uploaded and their towns' outcomes move.
4. The bucket's public address: its `r2.dev` address until launch, then `https://sheets.busmaps.uk`.
5. *Settings → Pages*, with *GitHub Actions* as the source.
6. Last, the variable `SHEETS_URL`, set to the public address of step 4 with no slash at the end. From the next run on `main` the `site` job deploys the pages, at `https://peterc66.github.io/busmaps/` until busmaps.uk's nameservers move to Cloudflare at launch.

**Only the publish job's upload step names the secrets**, and the workflow runs only on `schedule` and `workflow_dispatch`, never on a pull request, so a fork cannot reach them.
