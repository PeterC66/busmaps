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

each with Cache-Control "public, max-age=86400"; the page adds ?v=<drawnOn> to its links, so a
redraw is never hidden behind a cached copy. <slug> is the address the sheet's own footer prints,
from the engine's public_page(), imported and never copied, as site/build_site.py does.

THE CREDENTIALS come from the environment, never an argument: AWS_ACCESS_KEY_ID and
AWS_SECRET_ACCESS_KEY (the workflow maps the repository secrets R2_ACCESS_KEY_ID and
R2_SECRET_ACCESS_KEY onto them). When either is unset, or --account or --bucket is empty, or --skip
gives a reason, nothing is uploaded and uploaded.json says why: that is not a failure, and
publish.py then moves no town's published outcome, because none is live.

Run from any folder; every <...> is a path or value you choose, and there are no other
placeholders:

    python -I upload_sheets.py --sheets <sheets folder> --engine <engine assets> --out <uploaded.json>
           --account <R2 account id> --bucket <bucket> [--skip <why>] [--aws <aws program>]

  <sheets folder>  every tile's sheets-<tile> artifact, downloaded: one folder per published town,
                   named as in the town list, at any depth (tile_record.py pack's layout)
  <engine assets>  the engine's make-bus-leaflet/assets, for public_page()
  <uploaded.json>  written: {"_upload": {status, why, bucket, ...}, "<town>": {slug, files}, ...}
  <R2 account id>  makes the endpoint https://<R2 account id>.r2.cloudflarestorage.com
  <bucket>         the bucket's name
  --skip           upload nothing and record this reason (the workflow passes it on a dry run)
  --aws            the AWS CLI; defaults to `aws` on the PATH (it is on GitHub's Ubuntu image)

Exit 0 written (every town uploaded, or the upload skipped), 1 written with towns that failed,
2 bad arguments. A town that fails keeps its old sheets and its old published outcome.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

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
    for _ in range(TRIES):
        p = aws([awscli, "s3", "cp", path, f"s3://{bucket}/{key}", "--content-type", ctype,
                 "--cache-control", CACHE, "--only-show-errors"], endpoint)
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
        return ""
    return why


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sheets", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--account", default="")
    ap.add_argument("--bucket", default="")
    ap.add_argument("--skip", default="")
    ap.add_argument("--aws", default="aws")
    a = ap.parse_args(argv)
    towns = towns_in(a.sheets) if os.path.isdir(a.sheets) else {}
    try:
        public_page = import_public_page(a.engine)
    except ImportError as e:
        print(f"--engine {a.engine!r}: cannot import public_page from draft_town.py ({e})", file=sys.stderr)
        return 2
    # Every slug is worked out before anything is skipped, so a dry run lists what would go up.
    slugs = {n: public_page(n).split("/", 1)[1] for n in towns}
    meta = {"status": "skipped", "bucket": a.bucket or None,
            "wouldUpload": {n: f"{slugs[n]}/" for n in sorted(towns)}}

    missing = [n for n, ok in (("the AWS_ACCESS_KEY_ID secret", os.environ.get("AWS_ACCESS_KEY_ID")),
                               ("the AWS_SECRET_ACCESS_KEY secret", os.environ.get("AWS_SECRET_ACCESS_KEY")),
                               ("the account id", a.account), ("the bucket name", a.bucket)) if not ok]
    why = a.skip or (f"no store configured ({', '.join(missing)} not set)" if missing else "")
    if not why and not towns:
        why = "no town has new sheets to publish"
    if why:
        meta["why"] = why
        dump_json({"_upload": meta}, a.out)
        print(f"nothing uploaded: {why}. No town's published outcome moves this run."
              + "".join(f"\n  would upload {n} -> {s}" for n, s in meta["wouldUpload"].items()))
        summ = os.environ.get("GITHUB_STEP_SUMMARY")
        if summ:
            with open(summ, "a", encoding="utf-8") as fh:
                fh.write(f"**Sheets not uploaded**: {why}.\n\n")
        return 0
    awscli = shutil.which(a.aws) or (a.aws if os.path.isfile(a.aws) else None)
    if not awscli:
        print(f"--aws {a.aws!r}: the AWS CLI is not on this machine", file=sys.stderr)
        return 2

    endpoint = f"https://{a.account}.r2.cloudflarestorage.com"
    out, failed = {}, {}
    for name in sorted(towns):
        d, slug = towns[name], slugs[name]
        present = set(os.listdir(d))
        if not REQUIRED <= present:
            failed[name] = f"the sheets folder lacks {', '.join(sorted(REQUIRED - present))}"
            continue
        files, err = {}, ""
        # The previews and the data first and the PDFs last, so that a town cut short part way
        # leaves its old PDFs, the print files, whole.
        for f, ctype in sorted(KEYS, key=lambda k: k[0].endswith(".pdf")):
            if f not in present:
                continue
            err = put_and_read_back(awscli, endpoint, a.bucket, os.path.join(d, f), f"{slug}/{f}", ctype)
            if err:
                err = f"{f}: {err}"
                break
            files[f] = os.path.getsize(os.path.join(d, f))
        if err:
            failed[name] = err
            print(f"FAILED {name} ({slug}): {err}", file=sys.stderr)
        else:
            out[name] = {"slug": slug, "files": files}
            print(f"uploaded {name} -> {slug}/ ({sum(files.values()):,} bytes, {len(files)} files, read back)")
    meta.pop("wouldUpload")
    meta.update(status="done", why=None, endpoint=endpoint, uploaded=len(out), failed=failed)
    dump_json({"_upload": meta, **out}, a.out)
    print(f"{len(out)} towns uploaded to {a.bucket} and read back, {len(failed)} failed")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"**Sheets uploaded**: {len(out)} towns to `{a.bucket}`, read back"
                     + (f"; **{len(failed)} failed**: " + "; ".join(f"{k}: {v}" for k, v in failed.items())
                        if failed else "") + "\n\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
