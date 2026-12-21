#!/usr/bin/env python3
"""check_site_url.py -- is the address the pages are built for the address GitHub Pages serves them at?

WHY. Until the site has its own domain, every page asks not to be indexed and names github.io as its
home (build_site.py, temporary_host()), and one repository variable, SITE_URL, lifts that when the
domain moves. Forget it and the site is live at busmaps.uk, looks right, and stays out of every search
engine (site readiness review M-02, buses-data plan item 8). So the build stops when Pages reports a
custom domain and SITE_URL does not name it. The other way round, SITE_URL naming a domain Pages does
not have yet, is a warning: it is how the switch looks between its two steps.

Run from any folder; every <...> is a value you choose, and there are no other placeholders:

    python -I check_site_url.py --site-url <address> --pages <pages.json>

  <address>     what build_site.py's --site-url is given
  <pages.json>  `gh api repos/PeterC66/busmaps/pages`; a file without a `cname` key, as when the API gave
                no answer, is a warning, because a page that could not be asked about is no reason to
                stop a build

Exit 0 they agree, or a warning was printed; 1 Pages serves a custom domain SITE_URL does not name; 2 bad
arguments.
"""
import argparse
import json
import sys
import urllib.parse


def verdict(site_url, pages):
    """(exit code, what to print)"""
    host = (urllib.parse.urlsplit(site_url).hostname or "").lower()
    if "cname" not in pages:
        return 0, "::warning::GitHub did not say which address Pages serves, so SITE_URL is not checked"
    cname = (pages["cname"] or "").lower()
    if cname and host != cname:
        return 1, (f"::error::Pages serves this site at {cname}, but it would be built for {host}: set the repository "
                   f"variable SITE_URL to https://{cname}/ and run a site_only build")
    if not cname and not host.endswith(".github.io"):
        return 0, f"::warning::the pages are built for {host}, but Pages has no custom domain yet"
    return 0, f"the pages are built for {host}, which is where Pages serves them"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site-url", required=True)
    ap.add_argument("--pages", required=True)
    a = ap.parse_args(argv)
    try:
        with open(a.pages, encoding="utf-8") as fh:
            pages = json.load(fh)
    except (OSError, ValueError) as e:
        print(f"--pages {a.pages!r}: {e}", file=sys.stderr)
        return 2
    code, text = verdict(a.site_url, pages if isinstance(pages, dict) else {})
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
