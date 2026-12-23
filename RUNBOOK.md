# Runbook: when something goes wrong

What to do when a map, a run or the store goes wrong, one section each. The workflow is *Build the catalogue* ([`.github/workflows/build.yml`](.github/workflows/build.yml)); how it works in normal running is in [`pipeline/README.md`](pipeline/README.md). Everything here is done from the repository's pages on GitHub, or from a terminal with the GitHub CLI (`gh`) signed in to an account with write access; every `gh` command below runs from any folder, and its only placeholders are the ones written `<like this>`, explained beside it.

The levers, in one place:

| Lever | What it does | Where |
|---|---|---|
| The variable `PUBLISH_PAUSED` | Any text stops every upload and every site deploy of a build run, and says why. Runs still check towns and commit `state/`. | *Settings → Secrets and variables → Actions → Variables* |
| `state/suppressed.json` | Takes one town's sheets down and keeps them down until its entry is deleted | This repository, edited and committed |
| `state/keepers.json` | Chooses which of a group of near-copies keeps its sheet, the others' pages showing it | The same |
| The dispatch input `site_only` | Rebuilds and deploys the pages from `state/` on `main`, building nothing; about two minutes | *Actions → Build the catalogue → Run workflow* |
| The dispatch input `release` | Publishes a town the change gate held, by name, with a linked reason; only the logins in `RELEASERS` may | The same |
| The dispatch input `accept_feed` | Builds on a bus feed that fell by more than a fifth, when the fall is real | The same |

## Pause everything

Set the repository variable `PUBLISH_PAUSED` to the reason, for example `a bad engine pin, 8 December`. From the next run nothing new is uploaded and the pages are not redeployed; the runs go on checking towns and committing `state/`, so the sixty-day clock keeps running, and towns that would have published are tried again once the pause is lifted. Suppressed towns are still taken down while paused. Delete the variable to resume.

To take the **whole site** off the web at once, which a pause does not do: *Settings → Pages → Unpublish site*. To stop the runs themselves: *Actions → Build the catalogue → ⋯ → Disable workflow*; that also stops the commits the sixty-day rule needs, so re-enable it within sixty days.

## A bad map is live

1. Add the town to [`state/suppressed.json`](state/suppressed.json), spelt exactly as in the town list, with why and since when, and commit it to `main` (the GitHub web editor is enough):

   ```json
   {"Huntingdon": {"why": "shows the 66 on a road it left in November", "since": "2026-12-08"}}
   ```

2. Run the workflow with **site_only** ticked. In about two minutes the town's page shows no sheets and says they are withdrawn while a reported mistake is checked. From a terminal: `gh workflow run build.yml --repo PeterC66/busmaps -f site_only=true`.
3. The next build run moves the town's files in the store from `<slug>/` to `_withdrawn/<slug>/` (moved, never deleted, because the store keeps no earlier versions), clears its published outcome, and never rebuilds it while it is listed. To do that now rather than at the next scheduled run, run the workflow with **scope** set to the town's name: `gh workflow run build.yml --repo PeterC66/busmaps -f scope="<town>"`, where `<town>` is the name as in the town list.

The usual cause of a wrong map is wrong data. Bus routes and times are corrected by the operator in the Bus Open Data Service; places by anyone in OpenStreetMap.

## Lift a suppression

Delete the town's entry from `state/suppressed.json` and commit. The next build run rebuilds it (the reason `lifted`), and, with nothing published to compare with, publishes it as new if it draws. Its old files stay under `_withdrawn/<slug>/` in the store until someone deletes them in the Cloudflare dashboard.

## Choose which near-copy keeps its sheet

Two neighbouring places whose sheets draw exactly the same routes, over ground where at least half the stops of the place with fewer are the other's too, print one sheet, not two (plan C10, [`pipeline/near_copies.py`](pipeline/near_copies.py)). The one that keeps it is the **keeper**; the other's page shows the keeper's sheets and says why, and the keeper's page names it. The rule picks the keeper by a town built by hand first, then the most NaPTAN stops in the place's own locality, then the most stops within reach, then the name. It sometimes picks the less familiar name: Aiskew over Bedale, Bladon over Woodstock, Clayhanger over Brownhills, Knowsley over Huyton with Roby.

To choose the keeper yourself, add the town to keep to [`state/keepers.json`](state/keepers.json), spelt exactly as in the town list, with why and since when, and commit it to `main`:

```json
{"Bedale": {"why": "the town people know; Aiskew is across the river", "since": "2026-12-08"}}
```

The named town keeps the sheet of any group it is in, but only once its own sheets are in the store. If it has been showing the other's sheets until now, it has none up, so the next build run leaves both pages as they are and rebuilds it (the reason `unmerged`); the run after that uploads its sheets, makes it the keeper, and the other page shows them. To have that happen in one run instead of two, run the workflow with **scope** set to the named town: `gh workflow run build.yml --repo PeterC66/busmaps -f scope="<keeper>"`, where `<keeper>` is the name as in the town list. Delete the entry to hand the choice back to the rule.

**A Keeper held email.** When the rule would change the keeper of a group that already has one, for example because a place's stops changed, the run keeps the old keeper and opens an issue titled *Keeper held: &lt;town&gt; - the near-copy rule would now keep &lt;other&gt;*, labelled `held`, because the change would swap the sheet two pages show. Nothing is wrong meanwhile. Decide which you want and name it in `state/keepers.json` as above; the run after that closes the issue.

## Which towns have a fault

A town with no map has a fault, the reason its page gives in its first paragraph: `T6` (names or lines in the wrong places), `RED` (too many routes share its streets), `census` (a route could not be traced; a route ending inside 28 days is named), `sanity`, `colours` (more routes than the palette has colours), `numbers` (one route number is two different buses), `services` (no bus left to draw), `roadbox` (a route's next stop is too far away), `centre`, `other`, `withdrawn` (in `state/suppressed.json`), and `held` (drawn, but the change gate held the new map). [`pipeline/faults.py`](pipeline/faults.py) lists them, grouped by fault, from the committed `state/`, in the town pages' own words. Pull `main` first, because every build run commits a new `state/`. From the repository's root, with no placeholders:

```
python -I pipeline/faults.py
```

Add `--kind T6` (any fault above, case ignored) for the towns with one fault, `--town "St Neots"` (spelt as in the town list) for one town's whole record, `--all` to list the towns that drew as well, and `--json` for a program.

## A Rebuild held email

GitHub emails you when a build run opens an issue titled *Rebuild held: &lt;town&gt; - &lt;reason&gt;*, labelled `held`. Whatever the reason, the town's published sheets stay up, so nothing is urgent, and the only part that is a person's alone is a release. Read the reason after the town's name:

| The reason says | What it usually is | What to do |
|---|---|---|
| `not drawn, refused by the colour register: <n> lines to draw and 12 colours in the palette` | More lines than the palette's twelve colours. A sheet never repeats a colour (decided 3 December 2026), so the town is held by design | Nothing. It stays held until the engine can draw it, and the issue is its record. A release does not help, because nothing was drawn |
| `routes fell from <n> to <m> (lost ...)`, or `<n> of its <m> routes are gone (lost ...; new ...)` | A partial bus feed, or services really withdrawn | Check the lost routes with the operator or Traveline. If the loss is real, release the town (next section) with that link. If not, do nothing: the next rebuild that passes the gate replaces it and closes the issue |
| `newly stops RED`, `not drawn, refused by` any other check, `not drawn, the build failed`, or `no longer drawn (...)` | A fault in the data or the engine, not a change in the buses | Ask a Claude session to diagnose it, with the prompt below |
| `colours changed without an edit to the colour register` | An engine fault, unless you meant to recolour | If you meant it, edit `state/colours.json` and commit; otherwise ask a session |
| `the PDF check failed` | The build machine changed (Chrome or its fonts) | Ask a session |

A *Mass hold* issue is one issue for many towns: see [A mass hold](#a-mass-hold). Issues opened before 5 December 2026 give a refusal as `no longer drawn (<check>)` and print the check beside the routes, as though it were one; Huntingdon's `no longer drawn (colours)`, issue 1, is the first row of the table.

The prompt for a session, where `<issue URL>` is the issue's address, from the email's *view it on GitHub* link:

```
A busmaps "Rebuild held" issue arrived: <issue URL>. Read the run it links, download the tile artifact holding the town's log, find why the build stopped, and say whether it is a feed problem, an engine fault or a real change, and what I need to do. Change nothing until I say.
```

## Release a held town

The change gate holds a rebuild that loses more than half its routes, stops drawing, or recolours a route; its issue, labelled `held`, says which. A broken or partial feed looks exactly like a real withdrawal, so a person decides. **Only the logins in `RELEASERS` in `build.yml` may release** (Peter alone, decided on 4 December 2026), and **the reason must link the evidence** that the change is real: an operator's notice, Traveline, a council page.

Run the workflow with **scope** containing the town and **release** set to `<town>=<why, with a link>`; several are separated by `;`. From a terminal:

```
gh workflow run build.yml --repo PeterC66/busmaps -f scope="<town>" -f release="<town>=<why the change is real, with its https:// link>"
```

`<town>` is the name as in the town list, twice; the reason must not contain `;`. The run refuses, before it builds anything, a release from anyone else, without a link, for a town outside the scope or for a suppressed town. The release publishes the change-gate hold only: a town held because its printed PDF failed its check stays held. The town's state records who released it and why, and its held issue is closed quoting the reason.

## A mass hold

When more towns are held in one run than ten or one in twenty of those checked, whichever is more, the run opens one issue, *Mass hold: &lt;n&gt; towns held on &lt;date&gt;*, instead of one a town, and goes red. Every town keeps its published sheets. The cause is almost never real: look at the issue's list of reasons.

- **Most say "the PDF check failed"**: the build machine changed (Chrome or its fonts). Read the `print.json` in a `tile-*` artifact of the run; the fix is in `pipeline/print_sheets.py` or the workflow, not in any town.
- **Most say they lost routes or stopped drawing**: the bus feed was partial. The feed check in prepare should have stopped the run; if it did not, the fall was under a fifth nationally but concentrated in one area.

Once the cause is fixed, the next run that passes the gate publishes the towns. Close the mass-hold issue by hand.

## The job is red

Open the run and read its summary. By what failed:

- **The bus feed is unusable, or fell too far** (prepare, the feed step). BODS answered with something that is not a zip, or the feed lost more than a fifth of its operators, routes or trips since the last feed built on. Nothing was built and the old sheets stay. Wait for the next run, which fetches a new feed. If the fall is real (a large operator left the open data), run again with **accept_feed** ticked; that feed becomes the next baseline.
- **Any other prepare failure** (Geofabrik, the ONS item, NaPTAN, an action): nothing was built. The `record` job still committed the failure into `state/last-run.json` as `failed`, so the schedule's sixty-day clock is not at risk.
- **A tile failed**: the other tiles' towns were folded in; that tile's are tried again next run. *Re-run failed jobs* re-runs it with the same inputs, kept in the cache until every tile has reported, and the publish job after it folds every tile's records onto `state/` as it now stands on `main`, the first attempt's commit included (review C-06).
- **A town drew but left no printed sheets**: the print step broke part way, not the town. It is folded as unfinished, its old sheets stay, and the next run builds it again. If it happens twice, read the *Print the sheets to PDF* step of its tile.
- **A withdrawal failed**: a suppressed town's sheets are still at their public address, though its page no longer links them. The next run tries again; to take them down now, download the files in the town's folder of the bucket (Cloudflare dashboard, *R2*), because the store keeps no earlier copies, and then delete that folder.
- **The upload failed**: those towns are folded as unfinished, keep their old sheets, and are tried again next run. Every town failing at once means the store's token (below) or Cloudflare.
- **The upload was cut short** (`uploaded.json` still "partial"): the step hit its 90 minutes. What went up is recorded; the rest goes up next run. Towns *deferred* by the upload's own 75-minute deadline are not a failure: a first publication of the whole catalogue takes several runs.
- **The pages failed to deploy**: the previous deployment stays up. The job already retries the deploy once after 30 seconds (a yellow warning on the run says so), so a red `site` job means both attempts failed. Run **site_only** once the cause is fixed, which starts a new run with its own artifact. Do not use *Re-run failed jobs* on the `site` job of the same run without first deleting that run's `github-pages` artifact: the re-run uploads a second artifact of the same name, and `actions/deploy-pages` then fails with "Multiple artifacts named github-pages were unexpectedly found", under a misleading "Is githubstatus.com reporting issues?" line. This happened on 8 December 2026 (run 48082401736), whose first deploy had failed with "No artifacts named github-pages were found" one second after the upload, a cause never proven (GitHub's artifact listing lagging behind the upload is the likeliest). To recover in the same run, from any folder, where `<run id>` is the number in the run's address and `<artifact id>` is the `id` of the older `github-pages` entry the first command lists: `gh api repos/PeterC66/busmaps/actions/runs/<run id>/artifacts --jq '.artifacts[] | select(.name=="github-pages") | {id, created_at}'`, then `gh api -X DELETE repos/PeterC66/busmaps/actions/artifacts/<artifact id>`, then `gh run rerun <run id> --repo PeterC66/busmaps --failed`.

## The schedule stopped

GitHub disables a public repository's schedules after sixty days without activity, and may drop a scheduled run when it is busy. Every run on `main` commits to `state/`, success or failure, so the first should not happen; if *Actions* shows the workflow disabled, re-enable it there. If a Tuesday or Friday run is missing, start one by hand: `gh workflow run build.yml --repo PeterC66/busmaps -f scope=scheduled`.

The run is normally started at 05:45 UTC by the report Worker's Cloudflare cron, and GitHub's own schedule at 07:41 is the backstop ([pipeline/README.md](pipeline/README.md#the-schedule-enabled-2-december-2026)). If the 05:45 run is missing, look in the Cloudflare dashboard, *Workers & Pages*, `busmaps-report`, *Settings*, *Trigger events*, at the cron's past events: a failed event means GitHub refused the call, most often because the token `GITHUB_DISPATCH_TOKEN` has expired or been revoked. Make a new one as [worker/README.md](worker/README.md#the-builds-clock) says, step 1, and replace the secret, step 2.

## Roll back the pages

The store keeps no earlier sheets, and the 90-day `sheets-*` artifacts of each run are the only copies. To put the pages back as they were, revert the `state/` commit of the bad run on `main` (`git revert <commit>` in a checkout, where `<commit>` is that run's *Build run …* commit, then push), and run **site_only**. That restores the pages' dates and links; the sheets in the store are whatever the last upload put there, so for a bad sheet, suppress the town instead.

## Rotate the R2 token

The token in use, read in Cloudflare on 14 December 2026: *Object Read & Write*, limited to the bucket `R2_BUCKET` names, with no expiry. Rotate it if it may have leaked, or at handover.

In Cloudflare: *R2 → Manage R2 API tokens*, create a token with *Object Read & Write* on the bucket only, and note its expiry. Here: replace the secrets `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` under *Settings → Environments → sheet-store*, the environment only `main` may use (review S-10). A repository secret of the same name, under *Settings → Secrets and variables → Actions*, is read only when the environment has none, and any branch can read it, so once a run has uploaded with the environment's pair, delete the repository's. Then delete the old token in Cloudflare. The next run's upload reads every object back, which proves the new token. An expired token shows as every town failing to upload; the old sheets stay up meanwhile.

## Spam through the report form

The report Worker ([`worker/README.md`](worker/README.md)) lets anyone open a `rebuild` or `mistake` issue without a GitHub account, behind Cloudflare Turnstile and its own caps: one open request per town, 50 open requests in all, 20 reports a day. If junk gets through anyway, close the issues (as *not planned*); a junk rebuild request costs only Actions time, because an unchanged town rebuilds to the same bytes and a run takes at most 25 asked-for towns. To stop the forms at once, delete the Worker's secret `TURNSTILE_SECRET` in Cloudflare (*Workers & Pages*, `busmaps-report`, *Settings*, *Variables and secrets*): every form page then says it is not working and gives the email address. To send the buttons back to GitHub's issue forms, delete the repository variable `REPORT_URL` and run **site_only**.

## Personal details in a report

The site promises that a whole report is deleted when somebody writes to info@busmaps.uk with its link. The form already refuses an email address or a phone number, so this is for a name, a home address or a child's school.

1. **Delete the issue**: open it, and use *Delete issue* at the foot of its sidebar. Only the account that owns the repository can. **Do not edit it instead**: anyone can read an issue's earlier words in its edit history.
2. Answer the email. Say that the report is gone from GitHub, and that a copy somebody took earlier is out of reach.

If the owner cannot be reached, a person with write access can edit the words out and then, from the issue's *edited* menu, open the earlier version and choose *Delete revision from history*. GitHub's documentation says this of comments; Peter tried it here on an issue's first post on 22 December 2026 and it worked. He did it as the owner, so a person with write access only should try it once on a test issue before relying on it.

## Move the nameservers and the mail

Not built yet: it is the plan's stage E, when busmaps.uk moves to Cloudflare and points at these pages. When it is written, it goes here. Until then, the mail for the domain and its records stay where they are, and nothing in this repository touches them.
