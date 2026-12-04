#!/usr/bin/env python3
"""make_fonts.py -- the web fonts the site serves: Atkinson Hyperlegible Regular and Bold, cut down to
the characters English pages use and packed as WOFF (and WOFF2 when the brotli module is present).

WHY. Plan C18, buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`. The
site served the two TTFs whole, about 54 KB each, on every first visit. Cut to Basic Latin, Latin-1,
Latin Extended-A and the punctuation the pages print (dashes, curly quotes, the middle dot, the
breadcrumb's arrow, the minus on the zoom button), they are a fraction of that; a character outside
the cut falls back to the next font in the stack, so a name with a rare letter still prints.

WOFF2 needs the brotli module, which Peter agreed to on 4 December 2026 and which is installed in the
laptop's user site (brotli 1.2.1, `python -m pip install --user brotli`). With it the script writes
both, and site.css lists the .woff2 first with the .woff behind it; without it, only WOFF, which every
browser the site supports reads, and the .woff2 files already in assets/fonts/ are left as they are.
The slashed zero stays: Atkinson Hyperlegible has no plain-zero alternate (its
GSUB has only `zero` and the tabular `zero.tf`, which is the same slashed glyph), and the slash is the
reason the brand chose the face -- 0 and O cannot be confused in a route number such as X40.

Run from any folder; there are no placeholders. Run it again only if the TTFs or the cut change:

    python -E -P make_fonts.py

`-E -P` rather than `-I`, because fontTools is in the user site. It reads and writes assets/fonts/
beside this script. Exit 0 written, 1 a TTF is missing.
"""
import importlib.util
import os
import sys

from fontTools import subset

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "assets", "fonts")
FACES = ("AtkinsonHyperlegible-Regular", "AtkinsonHyperlegible-Bold")
# Basic Latin, Latin-1, Latin Extended-A, and the punctuation the pages print.
UNICODES = ("U+0020-007E,U+00A0-00FF,U+0100-017F,U+2010-2015,U+2018-201F,U+2022,U+2026,U+2032-2033,"
            "U+203A,U+20AC,U+2122,U+2190-2193,U+2212,U+00B7")


def main():
    flavours = ["woff"] + (["woff2"] if importlib.util.find_spec("brotli") else [])
    for face in FACES:
        src = os.path.join(FONTS, face + ".ttf")
        if not os.path.exists(src):
            print(f"missing {src}", file=sys.stderr)
            return 1
        for flavour in flavours:
            out = os.path.join(FONTS, f"{face}.{flavour}")
            opts = subset.Options()
            opts.flavor = flavour
            opts.layout_features = ["*"]          # keep tnum, case, frac and the rest
            opts.name_IDs = ["*"]
            opts.notdef_outline = True
            font = subset.load_font(src, opts)
            s = subset.Subsetter(opts)
            s.populate(unicodes=subset.parse_unicodes(UNICODES))
            s.subset(font)
            subset.save_font(font, out, opts)
            print(f"{face}.{flavour}: {os.path.getsize(out):,} bytes (the TTF is {os.path.getsize(src):,})")
    if "woff2" not in flavours:
        print("no WOFF2: the brotli module is not installed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
