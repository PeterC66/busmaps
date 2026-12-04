"""A stand-in for the engine's draft_town.py, so the site tests need no engine checkout.

build_site.py imports only public_page() from it. This is a copy of the rule in
PeterC66/claude-skills make-bus-leaflet/assets/draft_town.py (engine-1.1); if the engine's rule
changes, change this copy with it.
"""
import re
import unicodedata

PUBLIC_HOST = "busmaps.uk"


def public_page(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s.replace("&", " and ").replace("'", "")).strip("-")
    return f"{PUBLIC_HOST}/{s}"
