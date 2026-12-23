// report.test.mjs -- the Worker in report.mjs against a fake GitHub, a fake Turnstile and a fake
// towns.json: no network and no packages, Node's own test runner only. From the root of a checkout
// of this repository (there are no placeholders):
//
//     node --test worker/report.test.mjs
//
// tests/prove_red.py breaks report.mjs one way at a time and requires the matching test here to fail.
import test from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync, createVerify } from "node:crypto";
import worker, { handle, fence, clean, appJwt, _forgetTowns, SHEETS, KINDS, personal, dispatchBuild } from "./report.mjs";

const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const PKCS1 = privateKey.export({ type: "pkcs1", format: "pem" });
const PKCS8 = privateKey.export({ type: "pkcs8", format: "pem" });
const NOW = Date.UTC(2026, 11, 4, 12, 0);   // Friday 4 December 2026, after that morning's run

const ENV = {
  GITHUB_REPO: "PeterC66/busmaps", SITE_URL: "https://site.example.invalid/busmaps/",
  GITHUB_APP_ID: "123456", GITHUB_APP_KEY: PKCS1, TURNSTILE_SITEKEY: "sitekey", TURNSTILE_SECRET: "secret",
};
const TOWNS = { towns: [
  { name: "Chatteris", page: "https://site.example.invalid/busmaps/chatteris/", maps: true, busList: true, lat: 52.455, lon: 0.047,
    services: "https://site.example.invalid/busmaps/chatteris/services.json",
    councils: [{ name: "Cambridgeshire and Peterborough Combined Authority", page: "https://cpca.example.invalid/bus" }] },
  { name: "Wootton (Bedford)", page: "https://site.example.invalid/busmaps/wootton-bedford/", maps: false, busList: false,
    lat: null, lon: null, services: null, councils: [{ name: "A", page: "https://a.example.invalid/" }, { name: "Bs", page: "https://b.example.invalid/" }] },
] };

// A fake of everything the Worker fetches. `issues` is GitHub's list; `created` what it was sent.
function fakes({ issues = [], human = true, towns = TOWNS, comments = 201, down = "" } = {}) {
  const seen = { created: [], comments: [], calls: [], auth: [] };
  const fetch = async (url, init = {}) => {
    const u = new URL(url);
    seen.calls.push(`${init.method || "GET"} ${u.pathname}`);
    const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json" } });
    if (u.pathname.endsWith("/towns.json")) return json(towns);
    if (u.pathname.endsWith("/chatteris/services.json")) return json({ services: [
      { route: "302", operator: "Dews Coaches" }, { route: "X8", operator: "Red Bus / Blue Bus" }, { route: "X8", operator: "Red Bus" }] });
    if (u.host === "challenges.cloudflare.com") {
      seen.turnstile = Object.fromEntries(init.body.entries());
      return json({ success: human });
    }
    seen.auth.push(init.headers.authorization);
    // GitHub failing at one call: "refuses" with a 503, or "drops" the connection.
    if (down && `${init.method || "GET"} ${u.pathname}`.startsWith(down.call)) {
      if (down.how === "drops") throw new TypeError("connection lost");
      return json({ message: "Unavailable" }, 503);
    }
    if (u.pathname === "/repos/PeterC66/busmaps/installation") return json({ id: 99 });
    if (u.pathname === "/app/installations/99/access_tokens") return json({ token: "ghs_test", expires_at: new Date(NOW + 3600000).toISOString() }, 201);
    if (u.pathname === "/repos/PeterC66/busmaps/issues" && init.method === "POST") {
      const b = JSON.parse(init.body);
      seen.created.push(b);
      return json({ number: 500 + seen.created.length, html_url: `https://github.com/PeterC66/busmaps/issues/${500 + seen.created.length}` }, 201);
    }
    if (/^\/repos\/PeterC66\/busmaps\/issues\/\d+\/comments$/.test(u.pathname) && init.method === "POST") {
      seen.comments.push({ issue: +u.pathname.split("/")[5], body: JSON.parse(init.body).body });
      return json({}, comments);
    }
    if (u.pathname === "/repos/PeterC66/busmaps/issues") {
      const label = u.searchParams.get("labels"), state = u.searchParams.get("state");
      const page = +u.searchParams.get("page");
      const all = issues.filter((i) => i.labels.includes(label) && (state === "all" || i.state === state));
      return json(all.slice((page - 1) * 100, page * 100));
    }
    return json({ message: "Not Found" }, 404);
  };
  return { deps: { fetch, now: () => NOW }, seen };
}

function post(path, fields) {
  return new Request(`https://report.example.invalid${path}`, {
    method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ "cf-turnstile-response": "tok", ...fields }).toString(),
  });
}
const get = (path) => new Request(`https://report.example.invalid${path}`);
const run = async (req, f, env = ENV) => { _forgetTowns(); const r = await handle(req, env, f.deps); return { status: r.status, text: await r.text(), r }; };

test("a GET never opens an issue, and shows the bot check", async () => {
  const f = fakes();
  for (const p of ["/rebuild?town=Chatteris", "/mistake?town=Chatteris&sheet=Both"]) {
    const { status, text } = await run(get(p), f);
    assert.equal(status, 200);
    assert.match(text, /class="cf-turnstile" data-sitekey="sitekey"/);
    assert.match(text, /<meta name="robots" content="noindex">/);
  }
  assert.equal(f.seen.created.length, 0);
  assert.ok(!f.seen.calls.some((c) => c.includes("/issues")), "a GET must not even list issues");
});

test("each form has a Cancel link back to the town's page, beside its button", async () => {
  const f = fakes();
  for (const p of ["/rebuild?town=Chatteris", "/mistake?town=Chatteris&sheet=Both"]) {
    const { text } = await run(get(p), f);
    assert.match(text, /<\/button> <a class="cancel" href="https:\/\/site\.example\.invalid\/busmaps\/chatteris\/">Cancel<\/a>/);
  }
  assert.equal(f.seen.created.length, 0);
});

test("a rebuild request opens the issue the build reads", async () => {
  const f = fakes();
  const { status, text } = await run(post("/rebuild", { town: "chatteris", what: "Added the new Tesco @someone" }), f);
  assert.equal(status, 200);
  assert.equal(f.seen.created.length, 1);
  const issue = f.seen.created[0];
  assert.equal(issue.title, "Rebuild: Chatteris");                 // plan_run.py's TITLE, the town as listed
  assert.deepEqual(issue.labels, ["rebuild"]);
  assert.match(issue.body, /```text\nAdded the new Tesco @someone\n```/);
  assert.match(text, /Tuesdays and Fridays/);
  assert.match(text, /issues\/501/);
  assert.equal(f.seen.turnstile.secret, "secret");
  assert.ok(!("remoteip" in f.seen.turnstile), "the reader's address is not sent on");
});

test("a second request for the same town opens nothing", async () => {
  const f = fakes({ issues: [{ number: 7, title: "Rebuild:Chatteris", state: "open", labels: ["rebuild"], html_url: "https://github.com/x/7" }] });
  const { status, text } = await run(post("/rebuild", { town: "Chatteris" }), f);
  assert.equal(status, 200);
  assert.equal(f.seen.created.length, 0);
  assert.match(text, /already asked/);
});

test("no more than MAX_OPEN_REBUILDS requests wait at once", async () => {
  const issues = Array.from({ length: 3 }, (_, i) => ({ number: i, title: `Rebuild: Town ${i}`, state: "open", labels: ["rebuild"] }));
  const f = fakes({ issues });
  const { status } = await run(post("/rebuild", { town: "Chatteris" }), f, { ...ENV, MAX_OPEN_REBUILDS: "3" });
  assert.equal(status, 429);
  assert.equal(f.seen.created.length, 0);
});

test("the open requests are counted across pages", async () => {
  const issues = Array.from({ length: 120 }, (_, i) => ({ number: i, title: `Rebuild: Town ${i}`, state: "open", labels: ["rebuild"] }));
  const f = fakes({ issues });
  const { status } = await run(post("/rebuild", { town: "Chatteris" }), f, { ...ENV, MAX_OPEN_REBUILDS: "110" });
  assert.equal(status, 429);
});

test("a failed bot check opens nothing", async () => {
  for (const route of ["/rebuild", "/mistake"]) {
    const f = fakes({ human: false });
    const { status } = await run(post(route, { town: "Chatteris", kind: "bus", sheet: SHEETS[0], what: "The 46 runs on Sundays now" }), f);
    assert.equal(status, 403);
    assert.equal(f.seen.created.length, 0);
  }
});

test("a POST without a bot-check token opens nothing and asks nobody", async () => {
  const f = fakes();
  const req = new Request("https://report.example.invalid/rebuild", { method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" }, body: "town=Chatteris" });
  const { status } = await run(req, f);
  assert.equal(status, 403);
  assert.equal(f.seen.turnstile, undefined);
  assert.equal(f.seen.created.length, 0);
});

test("a town not in towns.json is refused", async () => {
  const f = fakes();
  const { status, text } = await run(post("/rebuild", { town: "Atlantis<script>" }), f);
  assert.equal(status, 404);
  assert.equal(f.seen.created.length, 0);
  assert.ok(!text.includes("<script>"), "the asked-for name is escaped");
});

test("a mistake report opens a labelled issue with the words fenced", async () => {
  const f = fakes();
  const what = "Route 33 is shown on Park Road ``` ![x](https://evil.invalid/a.png) @PeterC66";
  const { status } = await run(post("/mistake", { town: "Wootton (Bedford)", kind: "engine", sheet: SHEETS[1], what }), f);
  assert.equal(status, 200);
  const issue = f.seen.created[0];
  assert.equal(issue.title, "Mistake: Wootton (Bedford)");
  assert.deepEqual(issue.labels, ["mistake", "engine"]);
  assert.ok(issue.body.includes("````text\n" + what + "\n````"), "a fence longer than any run in the text");
  assert.ok(issue.body.includes(`### Where is the mistake?\n\n${SHEETS[1]}`));
});

test("a mistake report needs a place and some words, and not too many", async () => {
  for (const [sheet, what, kind = "bus"] of [["", "The 46 runs on Sundays now"], [SHEETS[0], "wrong"], [SHEETS[0], "x".repeat(2001)], ["Made up", "The 46 runs on Sundays"],
    [SHEETS[0], "The 46 runs on Sundays now", ""], [SHEETS[0], "The 46 runs on Sundays now", "made up"]]) {
    const f = fakes();
    const { status, text } = await run(post("/mistake", { town: "Chatteris", kind, sheet, what }), f);
    assert.equal(status, 400, `${sheet} / ${what.length}`);
    assert.equal(f.seen.created.length, 0);
    assert.match(text, /<form/);
  }
});

const report = (more) => post("/mistake", { town: "Chatteris", kind: "bus", sheet: SHEETS[0], what: "It runs on Sundays now @someone", ...more });

test("each kind of report is labelled and answered in its own words, on the issue and on the page", async () => {
  const says = { bus: "tell the bus company or the council", place: "leave a note there without an account",
                 engine: "a fault in the program that draws the maps", other: "I will look at this when I can" };
  for (const { label, text: words } of KINDS) {
    const f = fakes();
    const { status, text } = await run(report({ kind: label }), f);
    assert.equal(status, 200);
    assert.deepEqual(f.seen.created[0].labels, ["mistake", label]);
    assert.ok(f.seen.created[0].body.includes(`### What is the mistake about?\n\n${words}\n`));
    assert.equal(f.seen.comments.length, 1);
    assert.equal(f.seen.comments[0].issue, 501);
    assert.match(f.seen.comments[0].body, /^This is an automatic reply\./);
    const page = text.replace(/<[^>]+>/g, "").replace(/&#39;/g, "'");
    assert.ok(f.seen.comments[0].body.includes(says[label]) && page.includes(says[label]), label);
    assert.ok(!f.seen.comments[0].body.includes("@someone"), "the reader's words are never in the answer");
    for (const other of Object.keys(says)) if (other !== label) assert.ok(!page.includes(says[other]), `${label} also got ${other}`);
  }
});

test("a bus's answer names who runs it, from the town's own list, and the council's page", async () => {
  for (const [bus, first] of [["302", "The 302 is run by Dews Coaches. "], ["route x8", "The X8 is run by Red Bus and Blue Bus. "],
    ["99 [x](https://evil.invalid)", "The table on the town's page names the company that runs each bus. "], ["", "The table on the town's page"]]) {
    const f = fakes();
    await run(report({ bus }), f);
    const said = f.seen.comments[0].body;
    assert.ok(said.includes("\n\n" + first), said);
    assert.ok(!said.includes("evil"));
    assert.ok(said.includes("council: Cambridgeshire and Peterborough Combined Authority's bus page is [https://cpca.example.invalid/bus](https://cpca.example.invalid/bus). When"), said);
  }
  const f = fakes();
  await run(report({ town: "Wootton (Bedford)", bus: "302" }), f);
  assert.match(f.seen.comments[0].body, /\n\nMy maps are drawn .*council: A's bus page is \[\S+\]\(\S+\), and Bs' bus page is \[/);
});

test("a towns.json from before the councils were in it still gets an answer", async () => {
  const f = fakes({ towns: { towns: [{ name: "Chatteris", page: "https://site.example.invalid/busmaps/chatteris/" }] } });
  assert.equal((await run(report({ bus: "302" }), f)).status, 200);
  assert.match(f.seen.comments[0].body, /tell the bus company or the council\. When/);
});

test("a place's answer opens OpenStreetMap at the town, and asks for a rebuild here", async () => {
  const f = fakes();
  await run(report({ kind: "place" }), f);
  const said = f.seen.comments[0].body;
  assert.ok(said.includes("(https://www.openstreetmap.org/note/new#map=17/52.455/0.047)"));
  assert.ok(said.includes("(https://report.example.invalid/rebuild?town=Chatteris)"));
  const g = fakes();
  await run(report({ kind: "place", town: "Wootton (Bedford)" }), g);
  assert.ok(g.seen.comments[0].body.includes("(https://www.openstreetmap.org/note/new)"));
  assert.ok(g.seen.comments[0].body.includes("town=Wootton%20%28Bedford%29)"), "a bracket would end the link");
  assert.ok(!g.seen.comments[0].body.includes("left it off"), "it has no map");
});

test("a comment GitHub refuses does not lose the report or the reader's answer", async () => {
  const f = fakes({ comments: 403 });
  const { status, text } = await run(report(), f);
  assert.equal(status, 200);
  assert.equal(f.seen.created.length, 1);
  assert.match(text, /tell the bus company or the council/);
});

test("when GitHub is down the reader gets the email address and their own words back", async () => {
  const quiet = console.error;
  console.error = () => {};
  try {
    for (const how of ["refuses", "drops"]) {
      for (const call of ["GET /repos/PeterC66/busmaps/installation", "GET /repos/PeterC66/busmaps/issues", "POST /repos/PeterC66/busmaps/issues"]) {
        const f = fakes({ down: { call, how } });
        const m = await run(post("/mistake", { town: "Chatteris", sheet: "Both", kind: "bus", bus: "302", what: "The 302 no longer calls at <Tesco>." }), f);
        assert.equal(m.status, 502, `${call} ${how}`);
        assert.match(m.text, /has not been sent/);
        assert.match(m.text, /mailto:info@busmaps\.uk/);
        assert.match(m.text, />The 302 no longer calls at &lt;Tesco&gt;\.<\/textarea>/);
        assert.match(m.text, /value="302"/);
        const r = await run(post("/rebuild", { town: "Chatteris", what: "Added the new Tesco" }), f);
        assert.equal(r.status, 502, `${call} ${how}`);
        assert.match(r.text, /mailto:info@busmaps\.uk/);
        assert.match(r.text, />Added the new Tesco<\/textarea>/);
        assert.equal(f.seen.created.length, 0);
      }
    }
  } finally { console.error = quiet; }
});

test("an email address or a phone number is not published, and the words are kept to edit", async () => {
  for (const [route, more] of [["/mistake", {}], ["/mistake", { what: "The stop has moved, honest", bus: "a@b.co.uk" }], ["/rebuild", {}]]) {
    const f = fakes();
    const { status, text } = await run(post(route, { town: "Chatteris", kind: "place", sheet: SHEETS[1], what: "Ring me on 01480 123456 please", ...more }), f);
    assert.equal(status, 400);
    assert.equal(f.seen.created.length, 0);
    assert.match(text, /has not been sent, because it seems to contain an email address or phone number/);
    assert.ok(text.includes(more.what || "Ring me on 01480 123456 please"));
    if (route === "/mistake") assert.match(text, /value="place" required checked/);
  }
});

test("what counts as an email address or a phone number", () => {
  for (const t of ["me@example.com", "01480 123456", "(01480) 123456", "+44 1480 123456", "+44 (0)1480 123456", "0044 7700 900123", "07700-900-123", "tel:07700900123."]) {
    assert.ok(personal(t), t);
  }
  for (const t of ["The 0715, 0815 and 0915 are missing", "times 0715 0815 0915 1015", "@PeterC66 see route 66", "bus 01 and 02", "PE27 5AB",
    "stop 0500HSTIV012", "from 01/12/2026", "100 200 300 400 500", "52.455, 0.0471234567"]) {
    assert.ok(!personal(t), t);
  }
});

test("no page or answer says we, our or operator", async () => {
  const f = fakes();
  let all = "";
  for (const p of ["/rebuild?town=Chatteris", "/mistake?town=Chatteris"]) all += (await run(get(p), f)).text;
  for (const { label } of KINDS) all += (await run(report({ kind: label }), f)).text;
  all += (await run(post("/rebuild", { town: "Chatteris" }), f)).text;
  assert.doesNotMatch(all.replace(/<style>[^]*?<\/style>/g, ""), /\b(we|us|our|operators?|next scheduled run)\b/i);
});

test("no more than MAX_MISTAKES_PER_DAY reports in 24 hours", async () => {
  const at = (h) => new Date(NOW - h * 3600000).toISOString();
  const issues = [1, 2, 30].map((h, i) => ({ number: i, title: "Mistake: X", state: i ? "closed" : "open", labels: ["mistake"], created_at: at(h) }));
  let f = fakes({ issues });
  assert.equal((await run(post("/mistake", { town: "Chatteris", kind: "bus", sheet: SHEETS[2], what: "The 46 runs on Sundays now" }), f, { ...ENV, MAX_MISTAKES_PER_DAY: "2" })).status, 429);
  assert.equal(f.seen.created.length, 0);
  f = fakes({ issues });
  assert.equal((await run(post("/mistake", { town: "Chatteris", kind: "bus", sheet: SHEETS[2], what: "The 46 runs on Sundays now" }), f, { ...ENV, MAX_MISTAKES_PER_DAY: "3" })).status, 200);
});

test("unset, it says so and sends nothing anywhere", async () => {
  const f = fakes();
  const { status, text } = await run(post("/rebuild", { town: "Chatteris" }), f, { ...ENV, TURNSTILE_SECRET: "" });
  assert.equal(status, 503);
  assert.match(text, /info@busmaps\.uk/);
  assert.equal(f.seen.calls.length, 0);
});

test("other paths and methods", async () => {
  const f = fakes();
  assert.equal((await run(get("/"), f)).status, 404);
  assert.equal((await run(new Request("https://report.example.invalid/rebuild", { method: "PUT" }), f)).status, 405);
});

test("GitHub is asked as the App, then with the installation's token", async () => {
  const f = fakes();
  await run(post("/rebuild", { town: "Chatteris" }), f);
  assert.match(f.seen.auth[0], /^Bearer [\w-]+\.[\w-]+\.[\w-]+$/);
  assert.ok(f.seen.auth.slice(2).every((a) => a === "token ghs_test"));
});

for (const [kind, pem] of [["PKCS#1, as GitHub downloads it", PKCS1], ["PKCS#8", PKCS8]]) {
  test(`the App's token is a valid RS256 JWT from a ${kind} key`, async () => {
    const jwt = await appJwt("123456", pem, NOW);
    const [h, p, s] = jwt.split(".");
    const v = createVerify("RSA-SHA256");
    v.update(`${h}.${p}`);
    assert.ok(v.verify(publicKey, Buffer.from(s, "base64url")));
    const claims = JSON.parse(Buffer.from(p, "base64url"));
    assert.equal(claims.iss, "123456");
    assert.equal(claims.iat, NOW / 1000 - 60);
    assert.ok(claims.exp - claims.iat <= 600);
  });
}

test("fence and clean", () => {
  assert.equal(fence("a"), "```text\na\n```");
  assert.equal(fence("a ```` b"), "`````text\na ```` b\n`````");
  assert.equal(clean(" a\r\nb\u0000‮ "), "a\nb");
});

test("the default export answers through fetch", async () => {
  const r = await worker.fetch(get("/"), ENV);
  assert.equal(r.status, 404);
});

// ---- the build's clock: the cron trigger dispatches build.yml on Tuesdays and Fridays only ----------

function dispatchFake(status = 204) {
  const sent = [];
  const fetch = async (url, init = {}) => { sent.push({ url, init }); return new Response(null, { status }); };
  return { deps: { fetch }, sent };
}
const DENV = { GITHUB_REPO: "PeterC66/busmaps", GITHUB_DISPATCH_TOKEN: "github_pat_test" };
const at = (d) => Date.UTC(2026, 11, d, 5, 45);   // December 2026, 05:45 UTC: the 8th is a Tuesday

test("on a Tuesday and a Friday the cron dispatches build.yml on main with scope scheduled", async () => {
  for (const day of [8, 11]) {
    const f = dispatchFake();
    assert.equal(await dispatchBuild(DENV, f.deps, at(day)), "dispatched");
    assert.equal(f.sent.length, 1);
    assert.equal(f.sent[0].url, "https://api.github.com/repos/PeterC66/busmaps/actions/workflows/build.yml/dispatches");
    assert.equal(f.sent[0].init.method, "POST");
    assert.equal(f.sent[0].init.headers.authorization, "Bearer github_pat_test");
    assert.deepEqual(JSON.parse(f.sent[0].init.body), { ref: "main", inputs: { scope: "scheduled" } });
  }
});

test("on the other five days the cron asks GitHub nothing", async () => {
  for (const day of [6, 7, 9, 10, 12]) {
    const f = dispatchFake();
    assert.equal(await dispatchBuild(DENV, f.deps, at(day)), "not a build day");
    assert.equal(f.sent.length, 0);
  }
});

test("a refused dispatch or a missing token fails the cron event loudly", async () => {
  await assert.rejects(dispatchBuild(DENV, dispatchFake(403).deps, at(8)), /refused the build dispatch: 403/);
  const f = dispatchFake();
  await assert.rejects(dispatchBuild({ GITHUB_REPO: "PeterC66/busmaps" }, f.deps, at(8)), /GITHUB_DISPATCH_TOKEN/);
  assert.equal(f.sent.length, 0);
});

test("the default export's scheduled handler dispatches through waitUntil", async () => {
  const waits = [];
  const real = globalThis.fetch;
  const sent = [];
  globalThis.fetch = async (url, init) => { sent.push(url); return new Response(null, { status: 204 }); };
  try {
    await worker.scheduled({ scheduledTime: at(11), cron: "45 5 * * *" }, DENV, { waitUntil: (p) => waits.push(p) });
    assert.equal(await waits[0], "dispatched");
    assert.equal(sent.length, 1);
  } finally { globalThis.fetch = real; }
});
