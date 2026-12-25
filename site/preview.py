#!/usr/bin/env python3
"""preview.py -- build a version of the public site into a fixed local folder that keeps every version.

WHY. Peter asked on 2 December 2026 for a way to view each new version of the site locally that does
not change from one version to the next. Every version goes into its own folder under one root
(C:/Buses/site-previews by default), and the root's index.html lists them all, newest first, so one
address always shows every version:

    file:///C:/Buses/site-previews/index.html      opened straight from disk, or
    http://localhost:8765/                         with --serve, which "Towns near me" needs,
                                                   since browsers give a location only to https
                                                   or localhost

WHAT IT BUILDS. The site code of one version of this repository (by default the files on disk in the
checkout this script is in, so uncommitted work can be seen; with --ref, any commit or branch, read
with `git archive` and never checked out), run on one set of build inputs. The inputs are not part of
the version: until the scheduled build has published real state and sheets, the default inputs are
the C11 proof's 28 towns on this laptop. Each version folder records what it was built from in
preview.json, which is also what the index reads.

The same commit built from the same inputs again replaces its folder rather than adding another; a
working-tree build is always new, because what is on disk has no name.

Run from any folder; every <...> is a value you choose, and there are no other placeholders:

    python -I preview.py [--ref <git ref>] [--label <words>] [--serve]

  <git ref>   a branch, tag or commit of this repository, e.g. main or origin/main; omit it to build
              the files on disk
  <words>     a short note shown in the index, e.g. "town map, second try"

Other options, each with a default that is right on this laptop today: --root (the previews folder),
--state and --sheets (the build inputs, default the C11 proof in C:/Buses/runs/c11-proof_2026-12-02),
--towns (default towns/town-count_2026-11-27.csv of the version being built), --engine (default
C:/Buses/claude-skills/make-bus-leaflet/assets), --port (8765). --sheets-url <url> links the sheets where
the build job serves them (the repository variable SHEETS_URL) in place of --sheets, so a preview of
state/ on main shows the live sheets; --links <file> passes check_links.py's result to the site
generator. To serve the versions already built
without building another, use `--serve --no-build`.

Exit 0 built (and, with --serve, served until stopped), 1 built but the site generator reported towns
without sheets, 2 bad arguments or a failed build.
"""
import argparse
import datetime as dt
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PROOF = "C:/Buses/runs/c11-proof_2026-12-02"
E = html.escape


def git(*args, cwd=REPO):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:40]


def version_source(ref, tmp):
    """Where the version's files are, and what to call it."""
    if ref is None:
        sha = git("rev-parse", "--short=7", "HEAD")
        dirty = bool(git("status", "--porcelain", "--", "site", "towns"))
        return REPO, {"ref": git("rev-parse", "--abbrev-ref", "HEAD"), "sha": sha, "uncommitted": dirty,
                      "subject": git("log", "-1", "--format=%s", "HEAD")}
    sha = git("rev-parse", "--short=7", ref + "^{commit}")
    if not sha:
        return None, None
    data = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", sha, "site", "towns"],
                          capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        tf.extractall(tmp, filter="data")
    return tmp, {"ref": ref, "sha": sha, "uncommitted": False, "subject": git("log", "-1", "--format=%s", sha)}


def here_404(out):
    """404.html links everything from the site's own address, because it is served at any depth; opened
    from disk it would take its styles and its search from the live site, so point it at this version."""
    path = os.path.join(out, "404.html")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    logo = re.search(r'<a class="logo" href="([^"]*)index\.html"', text)
    if logo and logo.group(1):
        text = re.sub(r'((?:href|src|srcset|action)=")' + re.escape(logo.group(1)) + r'([^"]*)',
                      lambda m: m.group(1) + "./" + m.group(2) + ("index.html" if m.group(2)[-1:] in ("", "/") else ""), text)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def write_index(root):
    rows = []
    for d in sorted(os.listdir(root)):
        meta_p = os.path.join(root, d, "preview.json")
        if os.path.isfile(meta_p):
            with open(meta_p, encoding="utf-8") as fh:
                m = json.load(fh)
            rows.append((m.get("built", ""), d, m))
    rows.sort(reverse=True)
    trs = ""
    for built, d, m in rows:
        ver = E(m.get("sha") or "?") + (" <em>+ uncommitted changes</em>" if m.get("uncommitted") else "")
        trs += (f'<tr><td><a href="{E(d)}/index.html">{E(built.replace("T", " "))}</a></td>'
                f'<td>{E(m.get("label") or "")}</td><td><code>{ver}</code> {E(m.get("ref") or "")}<br>'
                f'<span class="s">{E(m.get("subject") or "")}</span></td>'
                f'<td class="s" title="{E(m.get("inputs") or "")}">{E(m.get("from") or m.get("inputs") or "")}</td>'
                f'<td class="s">{E(m.get("result") or "")}</td></tr>')
    page = f"""<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Site previews</title>
<style>
:root {{ --bg:#fff; --fg:#1e2925; --muted:#5c6b64; --line:#d9e1dd; --brand:#24594a; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#121815; --fg:#e4ece8; --muted:#a3b3ab; --line:#2b3732; --brand:#7cc4a4; }} }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:16px/1.45 system-ui, sans-serif; }}
main {{ max-width:1100px; margin:0 auto; padding:16px; }}
h1 {{ font-size:26px; margin:8px 0; }} a {{ color:var(--brand); }} p {{ max-width:75ch; color:var(--muted); }}
.t {{ overflow-x:auto; }} table {{ border-collapse:collapse; width:100%; min-width:640px; }}
th, td {{ text-align:left; vertical-align:top; padding:8px 10px; border-bottom:1px solid var(--line); }}
th {{ font-size:14px; color:var(--muted); }} .s {{ font-size:14px; color:var(--muted); }}
</style></head><body><main>
<h1>BusMaps.uk site previews</h1>
<p>Every version of the public site built on this laptop by <code>site/preview.py</code> in the busmaps repository, newest first. Each opens as the home page of that version. Nothing here is published.</p>
<div class="t"><table><thead><tr><th>Built</th><th>Note</th><th>Version</th><th>Built from</th><th>Result</th></tr></thead>
<tbody>{trs or '<tr><td colspan="5">No versions yet.</td></tr>'}</tbody></table></div>
</main></body></html>
"""
    with open(os.path.join(root, "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    return len(rows)


def serve(root, port):
    # In this process rather than a child `python -m http.server`: a launcher can start this script
    # with a Python that may not start another (LibreOffice's bundled one refused, 2 December 2026).
    import functools
    import http.server
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    print(f"serving {root} at http://localhost:{port}/ until you stop it (Ctrl+C)", flush=True)
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as srv:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ref")
    ap.add_argument("--label", default="")
    ap.add_argument("--root", default="C:/Buses/site-previews")
    ap.add_argument("--state", default=PROOF + "/state")
    ap.add_argument("--sheets", default=PROOF + "/sheets")
    ap.add_argument("--sheets-url")
    ap.add_argument("--links")
    ap.add_argument("--towns")
    ap.add_argument("--engine", default="C:/Buses/claude-skills/make-bus-leaflet/assets")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--port", type=int, default=8765)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    os.makedirs(a.root, exist_ok=True)
    if a.no_build:
        write_index(a.root)
        return serve(a.root, a.port) if a.serve else 0

    with tempfile.TemporaryDirectory() as tmp:
        src, meta = version_source(a.ref, tmp)
        if not src:
            print(f"--ref {a.ref!r} is not a commit of {REPO}", file=sys.stderr)
            return 2
        now = dt.datetime.now().replace(microsecond=0)
        tag = meta["sha"] + ("-uncommitted" if meta["uncommitted"] else "")
        name = f"{now:%Y-%m-%d_%H%M%S}_{tag}" + (f"_{slug(a.label)}" if a.label else "")
        inputs = f"state {a.state}, sheets {a.sheets_url or a.sheets}" + (f", links {a.links}" if a.links else "")
        if not meta["uncommitted"] and a.ref is not None:
            # The same commit from the same inputs replaces its earlier folder.
            for d in os.listdir(a.root):
                p = os.path.join(a.root, d, "preview.json")
                if os.path.isfile(p):
                    with open(p, encoding="utf-8") as fh:
                        old = json.load(fh)
                    if old.get("sha") == meta["sha"] and not old.get("uncommitted") and old.get("inputs") == inputs:
                        shutil.rmtree(os.path.join(a.root, d))
        out = os.path.join(a.root, name)
        towns = a.towns or os.path.join(src, "towns", "town-count_2026-11-27.csv")
        r = subprocess.run([sys.executable, "-I", os.path.join(src, "site", "build_site.py"), "--state", a.state,
                            "--towns", towns, "--engine", a.engine, "--out", out,
                            *(["--sheets-url", a.sheets_url] if a.sheets_url else ["--sheets", a.sheets]),
                            *(["--links", a.links] if a.links else [])],
                           capture_output=True, text=True)
        sys.stderr.write(r.stderr)
        if r.returncode not in (0, 1) or not os.path.isfile(os.path.join(out, "index.html")):
            print(f"the site generator failed (exit {r.returncode}); nothing kept", file=sys.stderr)
            shutil.rmtree(out, ignore_errors=True)
            write_index(a.root)
            return 2
        here_404(out)
        engine = git("rev-parse", "--short=7", "HEAD", cwd=a.engine)
        meta.update({"label": a.label, "built": now.isoformat(), "inputs": inputs,
                     "from": os.path.basename(os.path.dirname(os.path.abspath(a.state))),
                     "engine": engine, "result": r.stdout.strip().split(" written to ")[0]})
        with open(os.path.join(out, "preview.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, indent=2)
            fh.write("\n")
    n = write_index(a.root)
    root_url = "file:///" + os.path.abspath(a.root).replace("\\", "/").lstrip("/")
    print(f"built {meta['sha']}{' with uncommitted changes' if meta['uncommitted'] else ''} into {out}")
    print(f"all {n} versions: {root_url}/index.html  (or http://localhost:{a.port}/ with --serve)")
    if a.serve:
        serve(a.root, a.port)
    return 1 if r.returncode == 1 else 0


if __name__ == "__main__":
    sys.exit(main())
