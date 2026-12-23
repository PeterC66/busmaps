#!/usr/bin/env python3
"""upload_sheets.py -- the publish job's upload: put each published town's sheets in the R2 bucket
under fixed names, read every object back, and write uploaded.json, the list publish.py trusts.

WHY. Plan C12, buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`,
agreed by Peter on 2 December 2026. The sheets live in one Cloudflare R2 bucket, never in git; the
pages link them at <sheets address>/<slug>/<file>. Each town's files go to FIXED names, so a town
the gate holds is simply not uploaded and its old sheets stay where its page points (C9's rule,
with no pruning job). A town's published outcome moves only once its upload is READ BACK, so the
gate never compares a rebuild with sheets that are not live: this writes the list of towns whose
every object answered a HEAD with the size that was sent, and publish.py moves only those.

  <slug>/internal.pdf, external.pdf   application/pdf, the print files
  <slug>/internal.jpg, external.jpg   image/jpeg, the 2400-pixel previews
  <slug>/internal-1200.jpg, ...       image/jpeg, the 1200-pixel previews a phone loads (plan C18;
                                      optional, so a town printed before C18 still uploads)
  <slug>/landmarks.json              application/json, the places considered (when the build made it)

each PDF also with Content-Disposition "attachment; filename=busmaps-<slug>-<file>", because a browser
ignores a link's download attribute when the file is on another address, as the sheets are; each
object with Cache-Control "public, max-age=86400"; the page adds ?v=<drawnOn>-<version> to its
links, where `version` is a hash of the bytes sent, so a redraw is never hidden behind a cached copy,
a second one on the same day included. <slug> is the address the sheet's own footer prints,
from the engine's public_page(), imported and never copied, as site/build_site.py does.

THE CREDENTIALS come from the environment, never an argument: AWS_ACCESS_KEY_ID and
AWS_SECRET_ACCESS_KEY (the workflow maps the secrets R2_ACCESS_KEY_ID and
R2_SECRET_ACCESS_KEY of the environment sheet-store onto them). When either is unset, or --account or --bucket is empty, or --skip
gives a reason, nothing is uploaded and uploaded.json says why: that is not a failure, and
publish.py then moves no town's published outcome, because none is live.

IN PARALLEL, WITH A DEADLINE, RECORDED AS IT GOES (site readiness review E-01, 4 December 2026).
Towns go up side by side (--workers), each town's files in order, previews and data first and PDFs
last. Once --deadline-minutes have passed no new town is started: the towns not started are listed
as `deferred`, which publish.py folds as not live but NOT red, so a first catalogue publication may
take several runs. uploaded.json is rewritten after every town with status "partial" until the
end, so a step killed part way still says which towns are live; publish.py reads a partial record
as red.

WITHDRAWN TOWNS (review O-05). Every town named in --suppressed (state/suppressed.json, which a
person edits) is never uploaded, and whatever is under <slug>/ in the bucket is MOVED to
_withdrawn/<slug>/ -- moved, not deleted, because R2 keeps no earlier versions -- and the prefix is
read back empty. That is done even when --paused stops the uploads, because taking a bad map down
is what a pause is for; --skip (a dry run, no store) does nothing at all.

Run from any folder; every <...> is a path or value you choose, and there are no other
placeholders:

    python -I upload_sheets.py --sheets <sheets folder> --engine <engine assets> --out <uploaded.json>
           --account <R2 account id> --bucket <bucket> [--skip <why>] [--paused <why>]
           [--suppressed <suppressed.json>] [--workers 16] [--deadline-minutes <minutes>]
           [--aws <aws program>]

  <sheets folder>  every tile's sheets-<tile> artifact, downloaded: one folder per published town,
                   named as in the town list, at any depth (tile_record.py pack's layout)
  <engine assets>  the engine's make-bus-leaflet/assets, for public_page()
  <uploaded.json>  written: {"_upload": {status, why, bucket, failed, deferred, withdrawn, ...},
                   "<town>": {slug, files, version}, ...}
  <R2 account id>  makes the endpoint https://<R2 account id>.r2.cloudflarestorage.com
  <bucket>         the bucket's name
  --skip           upload and withdraw nothing, and record this reason (a dry run)
  --paused         upload nothing, record this reason, but still withdraw suppressed towns (the
                   repository variable PUBLISH_PAUSED, RUNBOOK.md)
  <suppressed.json> state/suppressed.json: {"<town>": {"why": ..., "since": ...}}; missing is none
  --workers        towns uploaded at once
  <minutes>        start no town after this many minutes; unset, no deadline
  --aws            the AWS CLI; defaults to `aws` on the PATH (it is on GitHub's Ubuntu image)

Exit 0 written (every town uploaded or deferred, or the upload skipped or paused), 1 written with
towns that failed or a withdrawal that failed, 2 bad arguments. A town that fails keeps its old
sheets and its old published outcome.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

KEYS = (("internal.pdf", "application/pdf"), ("external.pdf", "application/pdf"),
        ("internal.jpg", "image/jpeg"), ("external.jpg", "image/jpeg"),
        ("internal-1200.jpg", "image/jpeg"), ("external-1200.jpg", "image/jpeg"),
        ("landmarks.json", "application/json"))
REQUIRED = {"internal.pdf", "external.pdf", "internal.jpg", "external.jpg"}
CACHE = "public, max-age=86400"
TRIES = 3


def dump_json(obj, p):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, p)


def towns_in(sheets):
    """{town name: folder} for every folder holding a sheet pair, at any depth."""
    out = {}
    for d, _subdirs, files in os.walk(sheets):
        if "internal.pdf" in files or "internal.jpg" in files:
            out[os.path.basename(d)] = d
    return out


def import_public_page(engine):
    sys.path.insert(0, os.path.abspath(engine))
    try:
        from draft_town import public_page
    finally:
        sys.path.pop(0)
    return public_page


def aws(cmd, endpoint):
    # The bucket's region is "auto" (Cloudflare's S3 page). The two checksum settings stop
    # AWS CLI 2.23 and later sending checksums by default; R2 did not accept them when they first
    # appeared, and asking for them only when an operation requires them costs nothing here.
    env = dict(os.environ, AWS_DEFAULT_REGION="auto", AWS_REQUEST_CHECKSUM_CALCULATION="WHEN_REQUIRED",
               AWS_RESPONSE_CHECKSUM_VALIDATION="WHEN_REQUIRED", AWS_PAGER="")
    return subprocess.run(cmd + ["--endpoint-url", endpoint], capture_output=True, text=True, env=env)


def put_and_read_back(awscli, endpoint, bucket, path, key, ctype):
    """'' when the object is live at the size sent with the content type asked for, else why not."""
    size, why = os.path.getsize(path), ""
    # The page's download="..." is ignored across addresses, so the PDF carries its own name.
    disp = f'attachment; filename="busmaps-{key.replace("/", "-")}"' if key.endswith(".pdf") else ""
    extra = ["--content-disposition", disp] if disp else []
    for _ in range(TRIES):
        p = aws([awscli, "s3", "cp", path, f"s3://{bucket}/{key}", "--content-type", ctype,
                 "--cache-control", CACHE, *extra, "--only-show-errors"], endpoint)
        if p.returncode:
            why = f"upload failed: {(p.stderr or p.stdout).strip()[-300:]}"
            continue
        h = aws([awscli, "s3api", "head-object", "--bucket", bucket, "--key", key, "--output", "json"], endpoint)
        if h.returncode:
            why = f"read back failed: {(h.stderr or h.stdout).strip()[-300:]}"
            continue
        try:
            head = json.loads(h.stdout)
        except ValueError:
            why = "read back answered something that is not JSON"
            continue
        if head.get("ContentLength") != size:
            why = f"read back {head.get('ContentLength')} bytes, sent {size}"
            continue
        if (head.get("ContentType") or "").split(";")[0] != ctype:
            why = f"read back as {head.get('ContentType')!r}, sent {ctype}"
            continue
        if disp and head.get("ContentDisposition") != disp:
            why = f"read back disposition {head.get('ContentDisposition')!r}, sent {disp!r}"
            continue
        return ""
    return why


def version_of(d, files):
    """Twelve hex digits that change when any byte of the town's published files does."""
    h = hashlib.sha256()
    for f in sorted(files):
        with open(os.path.join(d, f), "rb") as fh:
            h.update(f"{f}:{hashlib.sha256(fh.read()).hexdigest()}\n".encode())
    return h.hexdigest()[:12]


def upload_town(awscli, endpoint, bucket, d, slug):
    """({file: bytes}, '') when every file of the town is live, else (None, why not)."""
    present = set(os.listdir(d))
    if not REQUIRED <= present:
        return None, f"the sheets folder lacks {', '.join(sorted(REQUIRED - present))}"
    files = {}
    # The previews and the data first and the PDFs last, so that a town cut short part way
    # leaves its old PDFs, the print files, whole.
    for f, ctype in sorted(KEYS, key=lambda k: k[0].endswith(".pdf")):
        if f not in present:
            continue
        err = put_and_read_back(awscli, endpoint, bucket, os.path.join(d, f), f"{slug}/{f}", ctype)
        if err:
            return None, f"{f}: {err}"
        files[f] = os.path.getsize(os.path.join(d, f))
    return files, ""


def withdraw(awscli, endpoint, bucket, slug):
    """Move <slug>/ to _withdrawn/<slug>/ and read the prefix back empty: '' done, else why not."""
    p = aws([awscli, "s3", "mv", f"s3://{bucket}/{slug}/", f"s3://{bucket}/_withdrawn/{slug}/", "--recursive",
             "--only-show-errors"], endpoint)
    if p.returncode:
        return f"move failed: {(p.stderr or p.stdout).strip()[-300:]}"
    h = aws([awscli, "s3api", "list-objects-v2", "--bucket", bucket, "--prefix", f"{slug}/", "--max-items", "1",
             "--output", "json"], endpoint)
    if h.returncode:
        return f"read back failed: {(h.stderr or h.stdout).strip()[-300:]}"
    try:
        left = (json.loads(h.stdout or "{}") or {}).get("Contents") or []
    except ValueError:
        return "read back answered something that is not JSON"
    return f"{len(left)}+ objects still under {slug}/" if left else ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sheets", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--account", default="")
    ap.add_argument("--bucket", default="")
    ap.add_argument("--skip", default="")
    ap.add_argument("--paused", default="")
    ap.add_argument("--suppressed")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--deadline-minutes", type=float)
    ap.add_argument("--aws", default="aws")
    a = ap.parse_args(argv)
    if a.workers < 1:
        print("--workers must be 1 or more", file=sys.stderr)
        return 2
    suppressed = {}
    if a.suppressed and os.path.exists(a.suppressed):
        with open(a.suppressed, encoding="utf-8") as fh:
            suppressed = {k: v for k, v in (json.load(fh) or {}).items() if not k.startswith("_")}
    towns = towns_in(a.sheets) if os.path.isdir(a.sheets) else {}
    try:
        public_page = import_public_page(a.engine)
    except ImportError as e:
        print(f"--engine {a.engine!r}: cannot import public_page from draft_town.py ({e})", file=sys.stderr)
        return 2
    # Every slug is worked out before anything is skipped, so a dry run lists what would go up.
    slugs = {n: public_page(n).split("/", 1)[1] for n in set(towns) | set(suppressed)}
    held_back = sorted(n for n in towns if n in suppressed)
    for n in held_back:
        towns.pop(n)
    meta = {"status": "skipped", "bucket": a.bucket or None, "suppressed": sorted(suppressed),
            "wouldUpload": {n: f"{slugs[n]}/" for n in sorted(towns)}}

    missing = [n for n, ok in (("the AWS_ACCESS_KEY_ID secret", os.environ.get("AWS_ACCESS_KEY_ID")),
                               ("the AWS_SECRET_ACCESS_KEY secret", os.environ.get("AWS_SECRET_ACCESS_KEY")),
                               ("the account id", a.account), ("the bucket name", a.bucket)) if not ok]
    why = a.skip or (f"no store configured ({', '.join(missing)} not set)" if missing else "")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if why or (not towns and not suppressed):
        why = why or "no town has new sheets to publish"
        meta["why"] = why
        dump_json({"_upload": meta}, a.out)
        print(f"nothing uploaded: {why}. No town's published outcome moves this run."
              + "".join(f"\n  would upload {n} -> {s}" for n, s in meta["wouldUpload"].items()))
        if summ:
            with open(summ, "a", encoding="utf-8") as fh:
                fh.write(f"**Sheets not uploaded**: {why}.\n\n")
        return 0
    awscli = shutil.which(a.aws) or (a.aws if os.path.isfile(a.aws) else None)
    if not awscli:
        print(f"--aws {a.aws!r}: the AWS CLI is not on this machine", file=sys.stderr)
        return 2

    endpoint = f"https://{a.account}.r2.cloudflarestorage.com"
    withdrawn, withdraw_failed = {}, {}
    for name in sorted(suppressed):
        err = withdraw(awscli, endpoint, a.bucket, slugs[name])
        if err:
            withdraw_failed[name] = err
            print(f"WITHDRAW FAILED {name} ({slugs[name]}): {err}", file=sys.stderr)
        else:
            withdrawn[name] = f"_withdrawn/{slugs[name]}/"
            print(f"withdrawn {name}: {slugs[name]}/ moved to _withdrawn/{slugs[name]}/ and read back empty")
    if a.paused:
        meta.update(why=f"publishing paused: {a.paused}", withdrawn=withdrawn, withdrawFailed=withdraw_failed)
        meta.pop("wouldUpload")
        meta["notUploaded"] = sorted(towns)
        dump_json({"_upload": meta}, a.out)
        print(f"nothing uploaded: publishing paused ({a.paused}); {len(towns)} towns wait for the next run")
        if summ:
            with open(summ, "a", encoding="utf-8") as fh:
                fh.write(f"**Sheets not uploaded**: publishing paused ({a.paused}).\n\n")
        return 1 if withdraw_failed else 0

    out, failed, deferred = {}, {}, []
    lock = threading.Lock()
    meta.pop("wouldUpload")
    meta.update(status="partial", why=None, endpoint=endpoint, withdrawn=withdrawn, withdrawFailed=withdraw_failed)

    def record():
        dump_json({"_upload": dict(meta, uploaded=len(out), failed=dict(sorted(failed.items())),
                                   deferred=sorted(deferred)), **out}, a.out)

    record()   # before the first object, so a step killed at once still leaves a record
    start = time.monotonic()
    deadline = None if a.deadline_minutes is None else start + a.deadline_minutes * 60

    def one(name):
        if deadline is not None and time.monotonic() >= deadline:
            with lock:
                deferred.append(name)
                record()
            return
        files, err = upload_town(awscli, endpoint, a.bucket, towns[name], slugs[name])
        version = "" if err else version_of(towns[name], files)
        with lock:
            if err:
                failed[name] = err
                print(f"FAILED {name} ({slugs[name]}): {err}", file=sys.stderr)
            else:
                out[name] = {"slug": slugs[name], "files": files, "version": version}
                print(f"uploaded {name} -> {slugs[name]}/ ({sum(files.values()):,} bytes, {len(files)} files, read back)")
            record()

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for _ in ex.map(one, sorted(towns)):
            pass
    meta["status"] = "done"
    record()
    print(f"{len(out)} towns uploaded to {a.bucket} and read back, {len(failed)} failed, "
          f"{len(deferred)} deferred to the next run (deadline {a.deadline_minutes} minutes), "
          f"{len(withdrawn)} withdrawn, {int(time.monotonic() - start)} s")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"**Sheets uploaded**: {len(out)} towns to `{a.bucket}`, read back"
                     + (f"; **{len(failed)} failed**: " + "; ".join(f"{k}: {v}" for k, v in failed.items())
                        if failed else "")
                     + (f"; {len(deferred)} deferred to the next run by the deadline" if deferred else "")
                     + (f"; withdrawn: {', '.join(withdrawn)}" if withdrawn else "")
                     + (f"; **withdrawal failed**: {', '.join(withdraw_failed)}" if withdraw_failed else "")
                     + "\n\n")
    return 1 if failed or withdraw_failed else 0


if __name__ == "__main__":
    sys.exit(main())
