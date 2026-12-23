# The report Worker

A reader must not need a GitHub account to tell us a map is wrong or to ask for a town to be redrawn. This folder is a Cloudflare Worker that takes both from a plain web form and opens the GitHub issue on the reader's behalf, so the build job, which reads and answers those issues, is unchanged. Peter asked for it on 4 December 2026; the options considered and why this one was chosen are in buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`, next steps item 11.

| File | What it is |
|---|---|
| [`report.mjs`](report.mjs) | The Worker: one file, no imports, no packages |
| [`report.test.mjs`](report.test.mjs) | Its tests, against a fake GitHub, Turnstile and `towns.json`; Node's own test runner |
| [`wrangler.toml`](wrangler.toml) | Its plain settings and its cron trigger, for anyone who deploys with Cloudflare's `wrangler` tool rather than the dashboard |

## What a reader sees

On a town page, *Report a mistake* opens a short form on the Worker: what the mistake is about, which bus (optional), where it is, what is wrong, and Send. *Rebuild this map* opens a page saying when the next run is, with an optional "what did you fix?" box and one button. Each page carries Cloudflare Turnstile, which checks that a person sent it, usually without asking them anything. The answer page says what happens next and links the public issue, which anyone can read without an account. If GitHub is not answering, nothing is sent and the form comes back with the reader's words still in it and the email address to send them to instead.

The town pages send the buttons here only when the repository variable `REPORT_URL` is set. Unset, they open GitHub's issue forms as before, so the site works the same whether or not the Worker exists.

## What it opens

Exactly what the issue forms in [`.github/ISSUE_TEMPLATE`](../.github/ISSUE_TEMPLATE) open: a `rebuild` issue titled `Rebuild: <town>`, which [`pipeline/plan_run.py`](../pipeline/plan_run.py) reads and [`pipeline/publish.py`](../pipeline/publish.py) answers and closes, and a `mistake` issue titled `Mistake: <town>`, also labelled with its kind, which the Worker answers at once ([below](#how-a-mistake-is-answered)). The issues are opened by the GitHub App, so they show as written by the App's bot rather than by a person. The reader's words go inside a code fence, so nothing in them can mention anyone, show an image or render as a link.

## How a mistake is answered

Nobody has to answer a report (buses-data's plan, item 25; every word agreed by Peter on 22 December 2026). The form asks what the mistake is about, and the Worker writes that kind's answer twice in the same words: as the first comment on the issue, and on the page the reader sees after *Send*, because a reader without a GitHub account is never told about a comment. If GitHub refuses the comment, the report and the page still stand.

| Kind and label | The answer |
|---|---|
| `bus` | Who runs the bus, if the number typed is in the town's `services.json`, then the bus information page of each of the town's councils |
| `place` | A link that opens an OpenStreetMap note at the town, which needs no account; one to edit the map; and one to ask for a rebuild |
| `engine` | It is a fault in the program, it is counted, and one map is not corrected by hand |
| `other` | It will be looked at, with no promise |

The words are in `reply()` in [`report.mjs`](report.mjs), and the kinds in `KINDS`, which GitHub's own form ([`mistake.yml`](../.github/ISSUE_TEMPLATE/mistake.yml)) and [`pipeline/mistakes.py`](../pipeline/mistakes.py) repeat; `tests/test_mistakes.py` fails if the three differ. A report made through GitHub's own form is labelled, closed and counted, but not answered. The councils' pages come from `towns.json` (`councils`), which the site build writes from `site/data/bus-map-directory.json` without the pages its link check found dead. Closing at sixty days and the monthly count are `mistakes.py`'s, in [`pipeline/README.md`](../pipeline/README.md#the-mistake-reports).

## What stops abuse

- A GET only shows a page. Only a POST opens an issue, and only after Turnstile passes, so a crawler, a link preview or a prefetch cannot open one.
- The town must be in the site's `towns.json`, read from `SITE_URL` and kept ten minutes.
- One open rebuild request per town: a second click is told somebody has already asked.
- At most `MAX_OPEN_REBUILDS` (50) rebuild requests open at once, and at most `MAX_MISTAKES_PER_DAY` (20) mistake reports opened in 24 hours. Past either, the page says so and gives the email address.
- A report is 10 to 2,000 characters; the rebuild note is cut at 500 and the bus number at 20.
- Words holding an email address or a UK phone number are not published: the form comes back with them still in it and asks for that part to be taken out (`personal()`).
- Whatever gets through, a run rebuilds at most 25 asked-for towns, the oldest first, and leaves the rest open for the next run (`plan_run.py --max-requests`). An unchanged town rebuilds to identical bytes, so a request costs only free Actions time.

## Privacy

The Worker stores nothing and logs nothing about a reader: it does not pass on their IP address, their browser's details or an email address, and the form asks them to leave out anything personal because what they write is published. Turnstile runs on the two form pages and is Cloudflare's; what it collects is in Cloudflare's Turnstile privacy addendum. A report with personal details in it is deleted, not edited: [`RUNBOOK.md`](../RUNBOOK.md#personal-details-in-a-report). The `/privacy/` page must say both of those things before `REPORT_URL` is set, in words read against Cloudflare's addendum on the day, not copied from here.

## Setting it up

Steps 1 to 4 are Peter's, because each creates an account-level thing or handles a key; steps 5 and 6 are a session's. Nothing needs installing: the Worker is pasted into Cloudflare's dashboard.

1. **The GitHub App.** At github.com, Settings, Developer settings, GitHub Apps, *New GitHub App*: name it something like *BusMaps reports*, homepage `https://busmaps.uk`, untick *Webhook: Active*, and under *Repository permissions* set *Issues* to *Read and write* (Metadata read-only comes with it); nothing else. *Only on this account.* Create it, note its **App ID**, then *Generate a private key*, which downloads a `.pem` file. Then *Install App*, choose *Only select repositories*, and pick `busmaps`. The App, not a personal token, because it does not expire, is not tied to a person, and moves with the repository when it goes to an organisation at handover.
2. **The Worker.** In the Cloudflare dashboard, *Workers & Pages*, *Create*, *Create Worker*, named `busmaps-report`; *Deploy* the starter, then *Edit code*, replace everything with the contents of [`report.mjs`](report.mjs), and *Deploy* again. Its address is `https://busmaps-report.<your subdomain>.workers.dev`, where `<your subdomain>` is the one Cloudflare shows on the Worker's page.
3. **Turnstile.** In the dashboard, *Turnstile*, *Add widget*: name it *BusMaps reports*, add the hostname `busmaps-report.<your subdomain>.workers.dev` from step 2, mode *Managed*. Note the **site key** and the **secret key**.
4. **The settings.** On the Worker's *Settings*, *Variables and secrets*, add, as plain text: `GITHUB_REPO` = `PeterC66/busmaps`, `SITE_URL` = `https://peterc66.github.io/busmaps/` (later `https://busmaps.uk/`, the same as the repository variable `SITE_URL`), `GITHUB_APP_ID` = the App ID from step 1, `TURNSTILE_SITEKEY` = the site key from step 3. Add, as **Secret**: `GITHUB_APP_KEY` = the whole text of the `.pem` file from step 1, `TURNSTILE_SECRET` = the secret key from step 3. Deploy. Then delete the downloaded `.pem` file, or keep it only in a password manager.
5. **Read it back** (a session): `GET <worker>/rebuild?town=Chatteris` shows the confirm page with the Turnstile widget, and `GET <worker>/mistake?town=Chatteris` the form; `GET <worker>/rebuild?town=Nowhere` answers 404. Then a person, in a private browser window and signed in to nothing, asks for a rebuild of one of the built towns; the issue must appear on `busmaps` labelled `rebuild`, written by the App, and the next run must answer it. That replaces plan item 11's "someone who is not a collaborator".
6. **Point the pages at it** (a session, after this branch is on `main` and the privacy page says what is above): set the repository variable, then dispatch a site-only build so the pages change at once. From any folder; `<worker address>` is step 2's address, with no path:

```
gh variable set REPORT_URL --repo PeterC66/busmaps --body "<worker address>"
```

When `busmaps.uk` is on Cloudflare the Worker can be given `report.busmaps.uk` as a custom domain instead; change `REPORT_URL` and the Turnstile hostname to match.

## The build's clock

GitHub's scheduler started build.yml 8h37m late on 4 December 2026, not at all on 8 December and 17 hours late on 11 December, so this Worker also starts the build. A Cloudflare cron trigger calls it every day at 05:45 UTC, and on Tuesdays and Fridays only it asks GitHub to run `build.yml` on `main` with `scope` set to `scheduled`, which builds what a scheduled run builds. Which days is decided in [`report.mjs`](report.mjs), not in the cron, because Cloudflare numbers weekdays from Sunday = 1 and GitHub from Sunday = 0, and a `2,5` typed into Cloudflare would quietly run on Mondays and Thursdays. GitHub's own schedule stays in the workflow at 07:41 as the backstop. Nothing about any reader is involved, and nothing is logged.

It needs one more secret, a token that can start a workflow and do nothing else: the GitHub App above can only open issues, and widening it would put workflow control behind the public form's key.

Steps 1 to 3 are Peter's, because the first makes a token and the next two handle it; step 4 is a session's.

1. **The token.** At github.com, your picture, *Settings*, *Developer settings*, *Personal access tokens*, *Fine-grained tokens*, *Generate new token*. Name it *busmaps build clock*; *Resource owner* PeterC66; *Expiration* as long as GitHub offers (no expiry if it offers that, otherwise a year, with the date in your diary, although the worklist row below will notice if it lapses); *Repository access* *Only select repositories*, and pick `busmaps`; under *Permissions*, *Repository permissions*, set *Actions* to *Read and write* and leave everything else as it is (*Metadata* read-only is added by itself). *Generate token* and copy it; GitHub shows it once.
2. **The secret and the code.** In the Cloudflare dashboard, *Workers & Pages*, `busmaps-report`: first *Edit code*, replace everything with the contents of [`report.mjs`](report.mjs) as it is on `main`, and *Deploy*. Then *Settings*, *Variables and secrets*, *Add*, type *Secret*, name `GITHUB_DISPATCH_TOKEN`, value the token from step 1, and *Deploy*. Close the page that showed the token; it is not needed again.
3. **The cron.** Still on `busmaps-report`, *Settings*, *Trigger events*, *Add*, *Cron Triggers*, and enter `45 5 * * *` exactly, which is every day at 05:45 UTC. *Add*. The Worker ignores the five days that are not Tuesday or Friday.
4. **Read it back** (a session), on the first Tuesday or Friday after: `gh run list --repo PeterC66/busmaps --workflow build.yml --limit 3` shows a `workflow_dispatch` run created a minute or two after 05:45 UTC, and its prepare job's log shows the scope `SCHEDULE_SCOPE` gives (`built` until stage D). In the dashboard, the cron's past events show that call as a success.

**When it stops.** A refused call (an expired or revoked token, the workflow disabled) makes the cron event fail, which the dashboard shows under *Trigger events*; the backstop still runs the build, late. The bus-work worklist in claude-skills raises a row when the newest scheduled or dispatched run on `main` is more than four days old, which catches both clocks failing. To stop the Worker starting builds, delete the cron trigger; the form is unaffected.

## Turning it off

This section is about the forms; the build's clock has its own off switch, above. Delete the repository variable `REPORT_URL` and dispatch a site-only build, and the buttons go back to GitHub's issue forms. To stop the forms at once without a build, remove the Worker's `TURNSTILE_SECRET`: every page then says the form is not working and gives the email address. [`RUNBOOK.md`](../RUNBOOK.md) has both under *Spam through the report form*.

## Tests

From the root of a checkout of this repository (there are no placeholders):

```
node --test worker/report.test.mjs
```

`.github/workflows/tests.yml` runs them on every push. [`tests/prove_red.py`](../tests/prove_red.py) breaks each guard above one at a time and requires its test to fail.
