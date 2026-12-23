// report.mjs -- the Cloudflare Worker that lets anyone ask for a rebuild or report a mistake on a
// town's map without a GitHub account. It opens the same GitHub issues the issue forms in
// .github/ISSUE_TEMPLATE open (labels `rebuild` and `mistake`, titles "Rebuild: <town>" and
// "Mistake: <town>"), so the build job (pipeline/plan_run.py, pipeline/publish.py) is unchanged:
// GitHub stays the place requests are kept, and stops being the door a reader has to go through.
//
// Routes. A GET only ever shows a page, so a crawler or a link preview can never open an issue:
//   GET  /rebuild?town=<name>                 a confirm page with the bot check
//   POST /rebuild                             opens the request, or says why not
//   GET  /mistake?town=<name>&sheet=<part>    the report form with the bot check
//   POST /mistake                             opens the report and answers it, or says why not
//
// The answer (plan item 25, agreed 22 December 2026): the form asks what a mistake is about (KINDS), and
// the Worker answers by that at once, twice in the same words: as the first comment on the issue, and on
// the page the reader sees, because a reader with no GitHub account is never told of a comment. The kind
// is also a label, which pipeline/mistakes.py counts by month; it closes a report after 60 days.
//
// What stops abuse: Cloudflare Turnstile on every POST; the town must be in the site's towns.json;
// one open rebuild request per town; at most MAX_OPEN_REBUILDS open rebuild requests in all; at most
// MAX_MISTAKES_PER_DAY reports opened in 24 hours; a report's text is length-limited and published
// inside a code fence, so it cannot mention anyone, embed an image or render as markdown; words holding
// an email address or a phone number are not published at all (personal()). The build
// honours at most --max-requests towns' requests per run (plan_run.py), whatever this lets through.
// Nothing about the reader is stored or sent on: no IP address, no browser details, no email.
//
// Settings (worker/wrangler.toml for the plain ones; `wrangler secret put` for the two secrets):
//   GITHUB_REPO            owner/name of the repository the issues go to
//   SITE_URL               where the town pages are served, ending in /; towns.json is read there
//   GITHUB_APP_ID          the GitHub App's numeric ID
//   GITHUB_APP_KEY         secret: the App's private key, PEM, as GitHub downloads it (PKCS#1) or PKCS#8
//   TURNSTILE_SITEKEY      the Turnstile widget's site key
//   TURNSTILE_SECRET       secret: the Turnstile widget's secret key
//   MAX_OPEN_REBUILDS      optional, default 50
//   MAX_MISTAKES_PER_DAY   optional, default 20
// With any of the first six missing, every page says the form is not set up yet and gives the email.
// How to set it up from nothing: worker/README.md.
//
// The build's clock. GitHub's own schedule for build.yml fires hours late or not at all (4 December:
// 8h37m late; 8 December: never; 11 December: 17h late), so a Cloudflare cron trigger calls this
// Worker every day at 05:45 UTC and, on a Tuesday or a Friday only, asks GitHub to run build.yml on
// main with scope "scheduled", which builds what a scheduled run builds. The day is decided here,
// not in the cron, because Cloudflare numbers weekdays from Sunday = 1 and GitHub from Sunday = 0,
// and a "2,5" typed into the wrong box would run on the wrong days without a word. GitHub's cron
// stays in build.yml as the later backstop. One more setting, a secret, and only for this:
//   GITHUB_DISPATCH_TOKEN  secret: a fine-grained token with Actions read and write on this one
//                          repository and nothing else (the App above can only open issues)
// Unset, the daily call fails, and the failure shows in the Worker's cron events; the form is unaffected.

export const SHEETS = [
  "The town map (Buses within ...)",
  "The places map (Buses from ... to nearby places)",
  "Both",
  "The web page",
];
// What a mistake is about: the label its issue gets, and the words of the form. .github/ISSUE_TEMPLATE/
// mistake.yml offers the same words and pipeline/mistakes.py reads them back; tests/test_mistakes.py
// holds the three together.
export const KINDS = [
  { label: "bus", text: "A bus: its number, route, days or stops" },
  { label: "place", text: "A place, landmark or street" },
  { label: "engine", text: "The drawing: something overlaps, is hard to read or is in the wrong position" },
  { label: "other", text: "The web page, or something else" },
];
const TEXT_MIN = 10, TEXT_MAX = 2000, NOTE_MAX = 500, BUS_MAX = 20;
const EMAIL = "info@busmaps.uk";
const GH = "https://api.github.com";
const UA = "busmaps-report-worker";
const SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
const REQUIRED = ["GITHUB_REPO", "SITE_URL", "GITHUB_APP_ID", "GITHUB_APP_KEY", "TURNSTILE_SITEKEY", "TURNSTILE_SECRET"];

export default {
  async fetch(request, env) {
    return handle(request, env, { fetch: (...a) => fetch(...a), now: () => Date.now() });
  },
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(dispatchBuild(env, { fetch: (...a) => fetch(...a) }, controller.scheduledTime));
  },
};

// ---- the build's clock ---------------------------------------------------------------------------

export const BUILD_DAYS = [2, 5];   // Tuesday and Friday, as Date.getUTCDay() numbers them
export const BUILD_WORKFLOW = "build.yml";

// Returns "dispatched" or "not a build day"; throws when GitHub refuses, so the cron event shows failed.
export async function dispatchBuild(env, deps, scheduledTime) {
  if (!BUILD_DAYS.includes(new Date(scheduledTime).getUTCDay())) return "not a build day";
  if (!env.GITHUB_DISPATCH_TOKEN || !env.GITHUB_REPO) throw new Error("GITHUB_DISPATCH_TOKEN or GITHUB_REPO is not set");
  const r = await deps.fetch(`${GH}/repos/${env.GITHUB_REPO}/actions/workflows/${BUILD_WORKFLOW}/dispatches`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.GITHUB_DISPATCH_TOKEN}`, accept: "application/vnd.github+json",
               "x-github-api-version": "2022-11-28", "user-agent": UA, "content-type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { scope: "scheduled" } }),
  });
  if (r.status !== 204) throw new Error(`GitHub refused the build dispatch: ${r.status}`);
  return "dispatched";
}

// ---- the request ---------------------------------------------------------------------------------

export async function handle(request, env, deps) {
  const url = new URL(request.url);
  const route = url.pathname.replace(/\/+$/, "");
  if (route !== "/rebuild" && route !== "/mistake") {
    return html(404, "Not found", `<p>There is nothing here. The bus maps are at <a href="${E(env.SITE_URL || "https://busmaps.uk/")}">${E(env.SITE_URL || "https://busmaps.uk/")}</a>.</p>`);
  }
  if (request.method !== "GET" && request.method !== "POST") {
    return html(405, "Not allowed", "<p>This page only answers GET and POST.</p>", { Allow: "GET, POST" });
  }
  const missing = REQUIRED.filter((k) => !env[k]);
  if (missing.length) {
    return html(503, "Not set up yet", `<p>This form is not working yet. Please email <a href="mailto:${EMAIL}">${EMAIL}</a> instead.</p>`);
  }
  const form = request.method === "POST" ? await readForm(request) : null;
  const asked = (form ? form.get("town") : url.searchParams.get("town")) || "";
  let towns;
  try {
    towns = await townIndex(env, deps);
  } catch (e) {
    return html(502, "Try again later", `<p>The list of towns could not be read just now. Please try again later, or email <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>`);
  }
  const town = towns.get(asked.trim().toLowerCase());
  if (!town) {
    return html(404, "Town not found", `<p>There is no town called “${E(asked)}” on BusMaps.uk. <a href="${E(env.SITE_URL)}">Find your town</a>.</p>`);
  }
  if (route === "/rebuild") {
    return form ? postRebuild(env, deps, town, form) : html(200, `Rebuild the maps for ${town.name}?`, rebuildForm(env, town), {}, env.TURNSTILE_SITEKEY);
  }
  const sheet = SHEETS.includes(url.searchParams.get("sheet")) ? url.searchParams.get("sheet") : "";
  return form ? postMistake(env, deps, town, form, url.origin) : html(200, `Report a mistake: ${town.name}`, mistakeForm(env, town, sheet), {}, env.TURNSTILE_SITEKEY);
}

async function readForm(request) {
  const type = request.headers.get("content-type") || "";
  if (!type.startsWith("application/x-www-form-urlencoded") && !type.startsWith("multipart/form-data")) return new FormData();
  try {
    return await request.formData();
  } catch {
    return new FormData();
  }
}

async function postRebuild(env, deps, town, form) {
  if (!(await humanCheck(env, deps, form))) return notHuman(env, town, "rebuild");
  const note = clean(form.get("what") || "").slice(0, NOTE_MAX);
  if (personal(note)) {
    return html(400, `Rebuild the maps for ${town.name}?`, notSent("request") + rebuildForm(env, town, note), {}, env.TURNSTILE_SITEKEY);
  }
  try {
    return await openRebuild(env, deps, town, note);
  } catch (e) {
    console.error(e.message);      // the call and GitHub's status, never the reader's words
    return html(502, `Rebuild the maps for ${town.name}?`, gitHubDown("request") + rebuildForm(env, town, note), {}, env.TURNSTILE_SITEKEY);
  }
}

async function openRebuild(env, deps, town, note) {
  const gh = await github(env, deps);
  const open = await listIssues(gh, env, deps, { labels: "rebuild", state: "open" }, 5);
  const title = `Rebuild: ${town.name}`.toLowerCase();
  const already = open.find((i) => (i.title || "").trim().replace(/\s*:\s*/, ": ").toLowerCase() === title);
  if (already) {
    return html(200, "Already asked", `<p>Somebody has already asked for ${E(town.name)} to be rebuilt, so there is nothing more to do. Runs are on Tuesdays and Fridays.</p>${follow(already)}${back(town)}`);
  }
  const cap = int(env.MAX_OPEN_REBUILDS, 50);
  if (open.length >= cap) {
    return html(429, "Too many requests waiting", `<p>${open.length} rebuild requests are already waiting for the next run, which is as many as it takes. Runs are on Tuesdays and Fridays; please ask again after the next one, or email <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>${back(town)}`);
  }
  const body = [
    `Asked for through the *Rebuild this map* button on ${town.page}, without a GitHub account.`,
    "",
    "### What did you fix? (optional)",
    "",
    note ? fence(note) : "_No response_",
    "",
    "A run on a Tuesday or a Friday, usually the next, redraws the map from the latest data and closes this issue saying whether anything changed.",
  ].join("\n");
  const issue = await createIssue(gh, env, deps, { title: `Rebuild: ${town.name}`, labels: ["rebuild"], body });
  return html(200, "Thank you: rebuild requested", `<p>The maps of ${E(town.name)} will be redrawn from the latest bus data and OpenStreetMap, usually at the next run. Runs are on Tuesdays and Fridays. If my copy of OpenStreetMap is less than a week old, your request waits for a newer one, which can take a run or two longer.</p><p>If nothing in either has changed, the maps come out the same. When the run is done, the date line on the town's page says when the maps were drawn.</p>${follow(issue)}${back(town)}`);
}

async function postMistake(env, deps, town, form, origin) {
  if (!(await humanCheck(env, deps, form))) return notHuman(env, town, "mistake");
  const sheet = form.get("sheet") || "";
  const kind = KINDS.find((k) => k.label === form.get("kind"));
  const bus = clean(form.get("bus") || "").slice(0, BUS_MAX);
  const text = clean(form.get("what") || "");
  const again = (why, status = 400) => html(status, `Report a mistake: ${town.name}`,
    why + mistakeForm(env, town, SHEETS.includes(sheet) ? sheet : "", text, kind ? kind.label : "", bus), {}, env.TURNSTILE_SITEKEY);
  if (!kind || !SHEETS.includes(sheet) || text.length < TEXT_MIN || text.length > TEXT_MAX) {
    const why = !kind ? "Please say what the mistake is about." :
      !SHEETS.includes(sheet) ? "Please say where the mistake is." :
      text.length < TEXT_MIN ? "Please say a little more about what is wrong." :
      `Please keep it under ${TEXT_MAX} characters; this was ${text.length}.`;
    return again(`<p class="err">${E(why)}</p>`);
  }
  if (personal(text) || personal(bus)) return again(notSent("report"));
  try {
    return await openMistake(env, deps, town, { sheet, kind, bus, text }, origin);
  } catch (e) {
    console.error(e.message);      // the call and GitHub's status, never the reader's words
    return again(gitHubDown("report"), 502);
  }
}

async function openMistake(env, deps, town, { sheet, kind, bus, text }, origin) {
  const gh = await github(env, deps);
  const day = deps.now() - 24 * 3600 * 1000;
  const recent = (await listIssues(gh, env, deps, { labels: "mistake", state: "all", sort: "created", direction: "desc" }, 1))
    .filter((i) => Date.parse(i.created_at) > day);
  if (recent.length >= int(env.MAX_MISTAKES_PER_DAY, 20)) {
    return html(429, "Too many reports today", `<p>So many reports have come in today that the form has paused until tomorrow. Please try again then, or email <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>${back(town)}`);
  }
  const body = [
    `Reported through the *Report a mistake* form on ${town.page}, without a GitHub account.`,
    "",
    "### Town", "", town.name, "",
    "### What is the mistake about?", "", kind.text, "",
    "### Where is the mistake?", "", sheet, "",
    ...(kind.label === "bus" && bus ? ["### Which bus?", "", fence(bus), ""] : []),
    "### What is wrong, and what should it be?", "", fence(text),
  ].join("\n");
  const answer = reply(kind.label, town, kind.label === "bus" ? await whoRuns(deps, town, bus) : null, origin);
  const issue = await createIssue(gh, env, deps, { title: `Mistake: ${town.name}`, labels: ["mistake", kind.label], body });
  try {
    await call(deps, "POST", `/repos/${env.GITHUB_REPO}/issues/${issue.number}/comments`, gh, { body: asMarkdown(answer) });
  } catch {
    // The report is in and the reader is about to read the same answer, so a refused comment is not an error page.
  }
  return html(200, "Thank you: mistake reported", `<p>Your report about ${E(town.name)} has been published.</p>
${asHtml(answer)}
<p class="small">The report is public at <a href="${E(issue.html_url)}">${E(issue.html_url)}</a>. You do not need an account to read it. If a report contains personal details, yours or anyone else's, email <a href="mailto:${EMAIL}">${EMAIL}</a> with its link and I will delete the whole report. Someone may already have copied it, because reports are public.</p>${back(town)}`);
}

// ---- the answer to a report ------------------------------------------------------------------------

// An answer is a list of paragraphs, each a list of strings and { text, href } links, so that the comment
// and the page say the same words. Nothing the reader wrote is ever in it: a bus is named as the town's
// own list spells it. Text agreed by Peter on 22 December 2026.
export function reply(kind, town, runs, origin) {
  const at = Number.isFinite(town.lat) && Number.isFinite(town.lon) ? `#map=17/${town.lat}/${town.lon}` : "";
  const mail = { text: EMAIL, href: `mailto:${EMAIL}` };
  const said = {
    bus: () => {
      const first = runs ? `The ${runs.route} is run by ${listed(runs.operators)}. ` :
        town.busList ? "The table on the town's page names the company that runs each bus. " : "";
      const pages = (town.councils || []).flatMap((c, i) => [`${i ? ", and " : ""}${owned(c.name)} bus page is `, { text: c.page, href: c.page }]);
      return [`${first}My maps are drawn from the data bus companies publish, so I can't correct a bus myself. Please tell the bus company or the council`,
        ...(pages.length ? [": ", ...pages] : []), ". When the company corrects its data, the map redraws itself."];
    },
    place: () => ["Places and streets come from OpenStreetMap, which anyone can correct. You can leave a note there without an account: ",
      { text: `open the map at ${town.name}`, href: `https://www.openstreetmap.org/note/new${at}` },
      ", move the marker to the right spot and say what is wrong. If you have an account, you can ",
      { text: "edit the map", href: `https://www.openstreetmap.org/edit${at}` }, " yourself. Once it is corrected, ",
      { text: "ask for the maps to be redrawn", href: `${origin}/rebuild?town=${encodeURIComponent(town.name).replace(/[()]/g, (c) => `%${c.charCodeAt(0).toString(16)}`)}` },
      town.maps === false ? "." : ". If it is already right there, my map may have left it off, because it only has room for some landmarks."],
    engine: () => ["This is a fault in the program that draws the maps. I don't correct one map by hand, so this one may stay as it is for now. Your report is counted, and the counts help me choose what to fix next. I can't promise when. If the map could send someone to the wrong place, please also email ",
      mail, ", because I can take a map down."],
    other: () => ["Thank you. I will look at this when I can, but I can't promise a change. If it is urgent, email ", mail, "."],
  };
  return [["This is an automatic reply. I read reports when I can, but I don't answer each one."], said[kind]()];
}

const owned = (name) => name + (name.endsWith("s") ? "'" : "'s");
const listed = (names) => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
const asMarkdown = (paras) => paras.map((p) => p.map((x) => typeof x === "string" ? x : `[${x.text}](${x.href})`).join("")).join("\n\n");
const asHtml = (paras) => paras.map((p) => `<p>${p.map((x) => typeof x === "string" ? E(x) : `<a href="${E(x.href)}">${E(x.text)}</a>`).join("")}</p>`).join("\n");

// Who runs the bus the reader named, from the town's own services.json; null when there is no such bus or
// the file cannot be read, and the answer then points at the page's table instead.
async function whoRuns(deps, town, bus) {
  const key = (v) => String(v).toUpperCase().replace(/^\s*(?:(?:BUS|ROUTE|SERVICE|NUMBER|NO\.?)\s+)+/, "").replace(/\s+/g, "");
  if (!town.services || !key(bus)) return null;
  try {
    const r = await deps.fetch(town.services, { headers: { "user-agent": UA } });
    if (!r.ok) return null;
    const mine = ((await r.json()).services || []).filter((s) => key(s.route) === key(bus) && s.operator);
    if (!mine.length) return null;
    return { route: mine[0].route, operators: [...new Set(mine.flatMap((s) => s.operator.split(" / ")))] };
  } catch {
    return null;
  }
}

// An email address, or a UK phone number: ten or eleven digits from 0, or +44 and the rest, however spaced.
// Reports are public and an edit on GitHub keeps the old words, so these are stopped before they are sent.
export function personal(text) {
  return /[^\s@]+@[^\s@]+\.[a-z]{2,}/i.test(text) ||
    /(?<![\w+]|\d\.)(?:(?:\+|00)44[\s().-]*(?:0[\s().-]*)?\d(?:[\s().-]*\d){8,9}|\(?0(?!\.)(?:[\s().-]*\d){9,10})(?![\s().-]*\d|\w)/.test(text);
}

const notSent = (what) => `<p class="err">Your ${what} has not been sent, because it seems to contain an email address or phone number and ${what}s are public. Please take it out and send again, or email <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>`;

// GitHub did not take it: the form comes back with the reader's words still in it, to send again or to email.
const gitHubDown = (what) => `<p class="err">Your ${what} has not been sent, because GitHub, where ${what}s are kept, is not answering. What you wrote is still below. Please send it again later, or copy it into an email to <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>`;

// ---- the pages -----------------------------------------------------------------------------------

function rebuildForm(env, town, note = "") {
  return `<p>Fixed a landmark in <a href="https://www.openstreetmap.org/">OpenStreetMap</a>, or know the bus data has changed? Ask for the maps of <b>${E(town.name)}</b> to be redrawn from the latest data. Runs are on Tuesdays and Fridays.</p>
<form method="post" action="rebuild">
<input type="hidden" name="town" value="${E(town.name)}">
<label for="what">What did you fix? <span class="small">(optional)</span></label>
<textarea id="what" name="what" rows="3" maxlength="${NOTE_MAX}">${E(note)}</textarea>
${published()}
<div class="cf-turnstile" data-sitekey="${E(env.TURNSTILE_SITEKEY)}"></div>
<p class="act"><button type="submit">Ask for a rebuild</button> ${cancel(town)}</p>
</form>`;
}

function mistakeForm(env, town, sheet, text = "", kind = "", bus = "") {
  const opts = [`<option value=""${sheet ? "" : " selected"} disabled>Choose one</option>`]
    .concat(SHEETS.map((s) => `<option${s === sheet ? " selected" : ""}>${E(s)}</option>`)).join("");
  const kinds = KINDS.map((k) => `<label class="pick"><input type="radio" name="kind" value="${k.label}" required${k.label === kind ? " checked" : ""}><span>${E(k.text)}</span></label>`).join("\n");
  return `<p>Tell me what is wrong on the maps of <b>${E(town.name)}</b>. The next page says who can put it right.</p>
<form method="post" action="mistake">
<input type="hidden" name="town" value="${E(town.name)}">
<fieldset><legend>What is the mistake about?</legend>
${kinds}
</fieldset>
<label for="bus">Which bus? <span class="small">(optional)</span></label>
<input id="bus" name="bus" type="text" maxlength="${BUS_MAX}" autocomplete="off" value="${E(bus)}">
<label for="sheet">Where is the mistake?</label>
<select id="sheet" name="sheet" required>${opts}</select>
<label for="what">What is wrong, and what should it be?</label>
<textarea id="what" name="what" rows="6" minlength="${TEXT_MIN}" maxlength="${TEXT_MAX}" required>${E(text)}</textarea>
${published()}
<div class="cf-turnstile" data-sitekey="${E(env.TURNSTILE_SITEKEY)}"></div>
<p class="act"><button type="submit">Send</button> ${cancel(town)}</p>
</form>`;
}

function published() {
  return `<p class="small">What you write is published on GitHub, the public website where these maps are built, so anyone can read it. You do not need an account. Please leave out your name, email address and anything else personal. Prefer to write privately? Email <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>`;
}

function notHuman(env, town, kind) {
  const again = `${kind}?town=${encodeURIComponent(town.name)}`;
  return html(403, "Please try again", `<p>The check that this came from a person did not pass, so nothing was sent. <a href="${E(again)}">Try again</a>, or email <a href="mailto:${EMAIL}">${EMAIL}</a>.</p>${back(town)}`);
}

const follow = (issue) => `<p class="small">The request is public at <a href="${E(issue.html_url)}">${E(issue.html_url)}</a>, where the answer will appear. You do not need an account to read it.</p>`;
const back = (town) => `<p><a href="${E(town.page)}">Back to the maps of ${E(town.name)}</a></p>`;
// Beside a form's button, in place of back(): a link, so it never sends the form (Peter, 13 December 2026).
const cancel = (town) => `<a class="cancel" href="${E(town.page)}">Cancel</a>`;

const STYLE = `body{font:17px/1.5 system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem;color:#1a1a1a}
h1{font-size:1.5rem;line-height:1.25}fieldset{border:0;margin:1rem 0 0;padding:0}legend{font-weight:600;padding:0;margin-bottom:.3rem}
label.pick{display:flex;gap:.6rem;font-weight:400;margin:0;padding:.35rem 0}.pick input{flex:none;width:1.1rem;height:1.1rem;margin:.2rem 0 0}a{overflow-wrap:anywhere}
label{display:block;font-weight:600;margin:1rem 0 .3rem}
textarea,select,#bus{width:100%;font:inherit;padding:.4rem;border:1px solid #767676;border-radius:4px;box-sizing:border-box}#bus{width:8rem}
button{font:inherit;font-weight:600;padding:.55rem 1.1rem;border:0;border-radius:4px;background:#1b5e20;color:#fff;cursor:pointer}
.small{font-size:.9rem;color:#444}.err{color:#b00020;font-weight:600}.cf-turnstile{margin-top:1rem}a{color:#1b5e20}
.act{display:flex;gap:.75rem;align-items:center}.cancel{font-weight:600;padding:.5rem 1.05rem;border:1px solid #1b5e20;border-radius:4px;text-decoration:none}`;

function html(status, title, body, headers = {}, turnstile = "") {
  const script = turnstile ? `<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>\n` : "";
  const page = `<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>${E(title)} | BusMaps.uk</title>
<style>${STYLE}</style>
${script}</head>
<body>
<p><a href="https://busmaps.uk/">BusMaps.uk</a></p>
<h1>${E(title)}</h1>
${body}
</body>
</html>
`;
  return new Response(page, {
    status,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "referrer-policy": "no-referrer",
               "x-content-type-options": "nosniff", ...headers },
  });
}

// ---- small helpers -------------------------------------------------------------------------------

export function E(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Control characters other than tab and newline go; Windows line ends become \n; the ends are trimmed.
export function clean(s) {
  return String(s).replace(/\r\n?/g, "\n").replace(/[\u0000-\u0008\u000b-\u001f\u007f‪-‮⁦-⁩]/g, "").trim();
}

// A fence longer than any run of backticks in the text, so the text cannot close it: inside a fence
// GitHub renders nothing, so no @mention, image, link or heading in a reader's words takes effect.
export function fence(text) {
  const run = Math.max(0, ...(text.match(/`+/g) || []).map((r) => r.length));
  const f = "`".repeat(Math.max(3, run + 1));
  return `${f}text\n${text}\n${f}`;
}

function int(v, d) {
  const n = parseInt(v, 10);
  return Number.isFinite(n) && n > 0 ? n : d;
}

// ---- towns.json ----------------------------------------------------------------------------------

let townsMemo = null;   // { at, site, map } -- one isolate's copy, kept ten minutes
export function _forgetTowns() { townsMemo = null; tokenMemo = null; }

async function townIndex(env, deps) {
  const site = env.SITE_URL.replace(/\/?$/, "/");
  if (townsMemo && townsMemo.site === site && deps.now() - townsMemo.at < 600000) return townsMemo.map;
  const r = await deps.fetch(site + "towns.json", { headers: { "user-agent": UA } });
  if (!r.ok) throw new Error(`towns.json answered ${r.status}`);
  const doc = await r.json();
  const map = new Map();
  for (const t of doc.towns || []) {
    if (t && typeof t.name === "string" && typeof t.page === "string") map.set(t.name.toLowerCase(), t);
  }
  if (!map.size) throw new Error("towns.json lists no towns");
  townsMemo = { at: deps.now(), site, map };
  return map;
}

// ---- Turnstile -----------------------------------------------------------------------------------

async function humanCheck(env, deps, form) {
  const token = form.get("cf-turnstile-response");
  if (!token) return false;
  const body = new FormData();
  body.set("secret", env.TURNSTILE_SECRET);
  body.set("response", token);
  try {
    const r = await deps.fetch(SITEVERIFY, { method: "POST", body });
    const j = await r.json();
    return j.success === true;
  } catch {
    return false;
  }
}

// ---- GitHub, as the App ------------------------------------------------------------------------

let tokenMemo = null;   // { token, until }

async function github(env, deps) {
  if (tokenMemo && deps.now() < tokenMemo.until) return tokenMemo.token;
  const jwt = await appJwt(env.GITHUB_APP_ID, env.GITHUB_APP_KEY, deps.now());
  const inst = await call(deps, "GET", `/repos/${env.GITHUB_REPO}/installation`, jwt, null, "Bearer");
  const tok = await call(deps, "POST", `/app/installations/${inst.id}/access_tokens`, jwt, {}, "Bearer");
  tokenMemo = { token: tok.token, until: Math.min(Date.parse(tok.expires_at), deps.now() + 3600000) - 300000 };
  return tok.token;
}

async function listIssues(gh, env, deps, query, pages) {
  const out = [];
  for (let p = 1; p <= pages; p++) {
    const q = new URLSearchParams({ ...query, per_page: "100", page: String(p) });
    const got = await call(deps, "GET", `/repos/${env.GITHUB_REPO}/issues?${q}`, gh);
    out.push(...got.filter((i) => !i.pull_request));
    if (got.length < 100) break;
  }
  return out;
}

async function createIssue(gh, env, deps, issue) {
  return call(deps, "POST", `/repos/${env.GITHUB_REPO}/issues`, gh, issue);
}

async function call(deps, method, path, token, body = null, scheme = "token") {
  const r = await deps.fetch(GH + path, {
    method,
    headers: { authorization: `${scheme} ${token}`, accept: "application/vnd.github+json",
               "x-github-api-version": "2022-11-28", "user-agent": UA,
               ...(body ? { "content-type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error(`GitHub ${method} ${path.split("?")[0]} answered ${r.status}`);
  return r.json();
}

// A GitHub App's JSON Web Token, RS256, valid nine minutes from a minute ago (GitHub allows ten).
export async function appJwt(appId, pem, now) {
  const key = await crypto.subtle.importKey("pkcs8", pkcs8(pem), { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["sign"]);
  const iat = Math.floor(now / 1000) - 60;
  const part = (o) => b64url(new TextEncoder().encode(JSON.stringify(o)));
  const input = `${part({ alg: "RS256", typ: "JWT" })}.${part({ iat, exp: iat + 540, iss: String(appId) })}`;
  const sig = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(input));
  return `${input}.${b64url(new Uint8Array(sig))}`;
}

// GitHub downloads an App's key as PKCS#1 ("BEGIN RSA PRIVATE KEY"); WebCrypto imports only PKCS#8,
// so a PKCS#1 key is wrapped: SEQUENCE { INTEGER 0, SEQUENCE { rsaEncryption, NULL }, OCTET STRING key }.
export function pkcs8(pem) {
  const pkcs1 = /BEGIN RSA PRIVATE KEY/.test(pem);
  const der = Uint8Array.from(atob(pem.replace(/-----[^-]+-----/g, "").replace(/\s+/g, "")), (c) => c.charCodeAt(0));
  if (!pkcs1) return der;
  const len = (n) => n < 128 ? [n] : n < 256 ? [0x81, n] : n < 65536 ? [0x82, n >> 8, n & 255] : [0x83, n >> 16, (n >> 8) & 255, n & 255];
  const head = [0x02, 0x01, 0x00, 0x30, 0x0d, 0x06, 0x09, 0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x01, 0x01, 0x05, 0x00];
  const octet = [0x04, ...len(der.length)];
  const inner = head.length + octet.length + der.length;
  const out = new Uint8Array([0x30, ...len(inner), ...head, ...octet, ...der]);
  return out;
}

function b64url(bytes) {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
