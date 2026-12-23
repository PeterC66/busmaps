#!/usr/bin/env python3
"""print_sheets.py -- print each published town's two sheets to vector PDFs with headless Chrome,
make the 2400-pixel previews, and check every PDF against the build's own JPG before it can be
published. A town whose PDF fails a check is HELD, exactly as the change gate holds one.

WHY. Plan C12, buses-data's `BusMapsUK/Every English town, unattended - the plan 2026-11-30.md`,
agreed by Peter on 2 December 2026: a town publishes a vector PDF pair (the print file, a third
the weight of the 300 dpi JPG pair) and a 2400-pixel preview pair (the image a page shows and
people share), and no 300 dpi JPG. The JPG is the proven artefact (the engine's S5 render, the C6
footer check and the byte gates all judge it); the PDF comes from Chrome, a second renderer that
nothing else checks. So each PDF is checked here, and the town is held if any check fails:

  page     one page, A4 landscape (841.9 x 595.3 pt, within 1 pt)
  fonts    every embedded font is Arial or its metric twin Liberation Sans (what a runner without
           Arial substitutes); anything else means Chrome drew the text in a different face
  text     the PDF's text holds no "â€" or "Â": the first attempt on 2 December printed
           "Waterlooville â€" Portsmouth" from a page that did not declare UTF-8, while its pixels
           differed from the JPG by under 2 levels in 255, so only the text can see that fault; and there is some,
           because text that could not be read cannot be judged
  pixels   the PDF drawn back at 150 dpi against the JPG reduced to the same size: the mean
           difference over the sheet, and the worst 1 cm square, are both under a limit (below),
           so a sheet printed from the wrong SVG, or with a part missing, is caught

The preview is made from the build's JPG, the proven artefact, not from the PDF.

THE LIMITS, measured on the C6 rebuilds (four towns, eight sheets, Chrome 158 on the laptop) on
2 December 2026: a good PDF differs from its JPG by a mean of 1.3 to 2.4 levels in 255, and by
11.8 to 17.2 in its worst 1 cm square (anti-aliasing on the largest lettering). A sheet printed
from the town's other SVG differs by a mean of 16.1 to 25.4 and by 166 to 208 in its worst square;
a garbled en dash in a route name by 48 to 53 in its square. MEAN_LIMIT and BLOCK_LIMIT sit
between, with room for a runner's Liberation Sans. Re-measure on any build with --break and read
print.json.

A FINDING. With the charset left out, Chrome guessed the encoding right for five of the eight
sheets (their pixels were identical to the good print) and wrong for three, so the fault is
intermittent; that is why the check reads the PDF Chrome wrote, not the page it was given.

Run from any folder after `sample_build.py gate`; every <...> is a path you choose, and there are
no other placeholders:

    python -I print_sheets.py --root <build root> [--gate <gate.json>] [--chrome <chrome>]
           [--break charset|font|swap]

  <build root>  sample_build.py run's --root (Areas/, outcomes.json, gate.json)
  <gate.json>   the gate's decisions; defaults to <build root>/gate.json. REWRITTEN in place: a
                town whose PDF fails becomes `hold`, with the reason and an issue to open
  <chrome>      the Chrome or Chromium program; defaults to google-chrome, chromium or chrome on
                the PATH, then Chrome's usual Windows place
  --break       FOR PROVING THE CHECK ONLY: print every sheet with a fault the check must catch --
                charset (the page does not declare UTF-8), font (the sheet's text set in Times New
                Roman) or swap (each sheet printed from the town's other SVG). Never used by the build.

It writes, per town the gate publishes, <build root>/print/<town>/internal.pdf, external.pdf,
internal.jpg and external.jpg (the 2400-pixel previews), and <build root>/print.json, the
measurements of every sheet. It needs pdfinfo, pdffonts, pdftotext and pdftoppm (poppler) and
Pillow. Exit 0 every town printed and passed (or none to print), 10 one or more held, 2 bad
arguments, 3 a tool is missing or Chrome printed nothing for any sheet, which is a broken step and
not a held town. A hold is 10 and never 1, because Python exits 1 for any uncaught exception, and
build.yml once read a crash here as a hold (codebase review of 22 December 2026, BM-01).
"""
import argparse
import glob
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageChops, ImageStat

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from tile_record import dump_json, load_json, newest_s4, town_name  # noqa: E402

HELD = 10                      # the exit code for a hold, which build.yml accepts; never 1, a crash's
SIDES = ("internal", "external")
PREVIEW_W, PREVIEW_Q = 2400, 82
PHONE_W = 1200                 # the second preview, <side>-1200.jpg, which a phone's page loads (C18)
DPI = 150                      # 1754 x 1240 pixels: the 300 dpi JPG halved exactly
BLOCK = 59                     # pixels at 150 dpi: 1 cm
MEAN_LIMIT = 6.0               # levels in 255 over the whole sheet
BLOCK_LIMIT = 40.0             # levels in 255 in the worst 1 cm square
A4_PT = (841.89, 595.28)
FONT_OK = re.compile(r"^(?:[A-Z]{6}\+)?(?:Arial|LiberationSans)", re.I)
GARBLED = ("â€", "Â")

# The page Chrome prints. Its <title> becomes the PDF's Title (plan C18), which a PDF reader shows in
# place of the file name and a search engine shows as the result's heading: the sheet's own heading.
TITLES = {"internal": "Buses within {town}", "external": "Buses from {town} to nearby places"}
PAGE = ('<!doctype html>\n<html lang="en-GB"><head>{charset}<title>{title}</title><style>@page{{size:297mm 210mm;margin:0}}'
        'html,body{{margin:0;padding:0}}svg{{display:block;width:297mm;height:210mm}}</style></head>'
        '<body>\n{svg}\n</body></html>\n')


def find_chrome(given):
    if given:
        return given if (os.path.isfile(given) or shutil.which(given)) else None
    for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        if shutil.which(c):
            return shutil.which(c)
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
        if os.path.isfile(p):
            return p
    return None


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def page_html(svg_text, fault, title=""):
    svg = re.sub(r"^\s*(<\?xml[^>]*\?>\s*)?(<!DOCTYPE[^>]*>\s*)?", "", svg_text)
    if fault == "font":
        svg = svg.replace('font-family="Arial"', 'font-family="Times New Roman"')
    return PAGE.format(charset="" if fault == "charset" else '<meta charset="utf-8">', svg=svg,
                       title=html.escape(title))


def print_pdf(chrome, html_path, pdf_path, profile):
    if os.path.exists(pdf_path):
        os.remove(pdf_path)
    # --no-sandbox: Ubuntu 24.04 runners refuse Chrome's sandbox its user namespace, and the page is
    # our own SVG. A profile of its own, so a Chrome the user has open on the laptop is not touched.
    try:
        p = run([chrome, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={profile}",
                 "--no-first-run", "--no-pdf-header-footer", "--print-to-pdf-no-header",
                 f"--print-to-pdf={pdf_path}", "file:///" + html_path.replace(os.sep, "/").lstrip("/")],
                timeout=120)
    except subprocess.TimeoutExpired:
        return False, "it had not finished after 120 seconds"      # this sheet's fault, not the tile's
    return os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0, (p.stderr or "").strip()[-300:]


def pdf_page(pdf):
    out = run(["pdfinfo", pdf]).stdout
    pages = re.search(r"^Pages:\s+(\d+)", out, re.M)
    size = re.search(r"^Page size:\s+([\d.]+) x ([\d.]+) pts", out, re.M)
    title = re.search(r"^Title:\s+(.*)$", out, re.M)
    return (int(pages.group(1)) if pages else 0,
            (float(size.group(1)), float(size.group(2))) if size else None,
            title.group(1).strip() if title else None)


def pdf_fonts(pdf):
    lines = run(["pdffonts", pdf]).stdout.splitlines()
    fonts = []
    for ln in lines[2:]:
        parts = ln.split()
        if not parts:
            continue
        # name type... emb sub uni object ID: emb is the 5th field from the end
        fonts.append({"name": parts[0], "embedded": parts[-5] == "yes"})
    return fonts


def pdf_text(pdf):
    p = run(["pdftotext", "-enc", "UTF-8", pdf, "-"])
    return p.stdout if p.returncode == 0 else ""       # part of a sheet's text is not its text


def pixel_diff(pdf, jpg, tmp):
    stem = os.path.join(tmp, "page")
    run(["pdftoppm", "-r", str(DPI), "-png", "-singlefile", pdf, stem])
    png = stem + ".png"
    if not os.path.exists(png):
        return None
    with Image.open(jpg) as j, Image.open(png) as p:
        ref = j.convert("L")
        ref = ref.reduce(2) if ref.size == (3508, 2480) else ref
        got = p.convert("L")
        if got.size != ref.size:
            got = got.resize(ref.size, Image.LANCZOS)
        d = ImageChops.difference(ref, got)
        mean = ImageStat.Stat(d).mean[0]
        w, h = d.size
        worst, at = 0.0, None
        for y in range(0, h - BLOCK + 1, BLOCK):
            for x in range(0, w - BLOCK + 1, BLOCK):
                m = ImageStat.Stat(d.crop((x, y, x + BLOCK, y + BLOCK))).mean[0]
                if m > worst:
                    worst, at = m, (round(x / BLOCK), round(y / BLOCK))
    os.remove(png)
    return {"mean": round(mean, 2), "worstCm": round(worst, 1), "worstAtCm": at}


def preview(jpg, out, width=PREVIEW_W):
    with Image.open(jpg) as im:
        w, h = im.size
        im.convert("RGB").resize((width, round(width * h / w)), Image.LANCZOS).save(
            out, "JPEG", quality=PREVIEW_Q, optimize=True)


def check(pdf, jpg, tmp):
    """The measurements of one sheet's PDF, and the faults found (empty when it passes)."""
    m, faults = {"pdfBytes": os.path.getsize(pdf)}, []
    pages, size, title = pdf_page(pdf)
    m["page"] = {"pages": pages, "pt": size}
    m["title"] = title              # recorded, not judged: a missing title does not make a map wrong
    if pages != 1 or not size or abs(size[0] - A4_PT[0]) > 1 or abs(size[1] - A4_PT[1]) > 1:
        faults.append(f"not one A4 landscape page ({pages} pages, {size} pt)")
    fonts = pdf_fonts(pdf)
    m["fonts"] = sorted({f["name"] for f in fonts})
    bad = sorted({f["name"] for f in fonts if not FONT_OK.match(f["name"]) or not f["embedded"]})
    if not fonts:
        faults.append("no font embedded, so the sheet's text was not printed as text")
    if bad:
        faults.append(f"fonts other than Arial or Liberation Sans, or not embedded: {', '.join(bad)}")
    text = pdf_text(pdf)
    m["textChars"] = len(text)
    if not text.strip():
        faults.append("no text could be read from it, so its words cannot be checked")
    hits = [g for g in GARBLED if g in text]
    if hits:
        at = text.find(hits[0])
        faults.append(f"garbled text ({' and '.join(hits)}), e.g. {text[max(0, at - 20):at + 10]!r}: the page's "
                      f"character set was not UTF-8")
    px = pixel_diff(pdf, jpg, tmp)
    m["pixels"] = px
    if px is None:
        faults.append("pdftoppm could not draw the PDF")
    elif px["mean"] > MEAN_LIMIT or px["worstCm"] > BLOCK_LIMIT:
        faults.append(f"drawn back, it differs from the build's JPG by a mean of {px['mean']} levels in 255 "
                      f"(limit {MEAN_LIMIT}) and {px['worstCm']} in the worst 1 cm square (limit {BLOCK_LIMIT}), "
                      f"{px['worstAtCm'][0]} cm across and {px['worstAtCm'][1]} cm down" if px["worstAtCm"] else
                      f"drawn back, it differs from the build's JPG by a mean of {px['mean']} levels in 255")
    return m, faults


def hold_issue(name, faults):
    body = (f"The unattended rebuild of **{name}** drew its sheets, but the PDF that Chrome printed from them "
            f"failed the check against the build's own JPG, so nothing was published and the sheets already "
            f"published stay:\n\n" + "\n".join(f"- {f}" for f in faults) +
            "\n\nThis is a fault in the print step (pipeline/print_sheets.py), not in the bus data. The run's "
            "`tile-*` artifact holds `print.json` with every measurement. A later rebuild whose PDFs pass "
            "publishes the town and closes this issue.")
    return {"title": f"Rebuild held: {name} - the PDF check failed", "body": body}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("--gate")
    ap.add_argument("--chrome")
    ap.add_argument("--break", dest="fault", choices=("charset", "font", "swap"))
    a = ap.parse_args(argv)
    a.root = os.path.abspath(a.root)          # Chrome writes the PDF relative to its own folder
    gate_path = a.gate or os.path.join(a.root, "gate.json")
    gate = load_json(gate_path)
    if not isinstance(gate, dict):
        print(f"--gate {gate_path!r} is not sample_build.py gate's output", file=sys.stderr)
        return 2
    todo = sorted(n for n, g in gate.items() if not n.startswith("_") and g.get("decision") == "publish")
    report = {"_print": {"limits": {"meanLevels": MEAN_LIMIT, "worstCmLevels": BLOCK_LIMIT, "dpi": DPI},
                         "preview": {"width": PREVIEW_W, "quality": PREVIEW_Q}, "break": a.fault}}
    if not todo:
        dump_json(report, os.path.join(a.root, "print.json"))
        print("no town to print: the gate publishes none")
        return 0
    chrome = find_chrome(a.chrome)
    missing = [t for t in ("pdfinfo", "pdffonts", "pdftotext", "pdftoppm") if not shutil.which(t)]
    if not chrome or missing:
        print(f"cannot print: {'no Chrome found' if not chrome else ''} "
              f"{('missing ' + ', '.join(missing)) if missing else ''}".strip(), file=sys.stderr)
        return 3
    report["_print"]["chrome"] = run([chrome, "--version"]).stdout.strip() or chrome
    held, broken = [], []
    with tempfile.TemporaryDirectory(prefix="print_sheets_") as tmp:
        profile = os.path.join(tmp, "profile")
        for name in todo:
            s4 = newest_s4(a.root, town_name(name))
            latest = os.path.join(a.root, "Areas", town_name(name), "_latest")
            dst = os.path.join(a.root, "print", name)
            os.makedirs(dst, exist_ok=True)
            town, faults = {}, []
            for side in SIDES:
                other = SIDES[1 - SIDES.index(side)]
                svg = s4 and os.path.join(s4, f"{other if a.fault == 'swap' else side}.svg")
                jpg = os.path.join(latest, f"{side}.jpg")
                if not (svg and os.path.exists(svg) and os.path.exists(jpg)):
                    faults.append(f"{side}: no SVG in the S4 folder or no JPG in _latest")
                    continue
                with open(svg, encoding="utf-8") as fh:
                    text = fh.read()
                html_path = os.path.join(tmp, f"{side}.html")
                with open(html_path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(page_html(text, a.fault,
                                       TITLES[side].format(town=town_name(name)) + " | BusMaps.uk"))
                pdf = os.path.join(dst, f"{side}.pdf")
                t0 = time.time()
                ok, err = print_pdf(chrome, html_path, pdf, profile)
                if not ok:
                    broken.append(f"{name} {side}: {err}")
                    faults.append(f"{side}: Chrome printed nothing")
                    continue
                m, f = check(pdf, jpg, tmp)
                m["seconds"] = round(time.time() - t0, 1)
                preview(jpg, os.path.join(dst, f"{side}.jpg"))
                m["previewBytes"] = os.path.getsize(os.path.join(dst, f"{side}.jpg"))
                # The phone's image (plan C18): a third of the 2400-pixel preview's weight.
                preview(jpg, os.path.join(dst, f"{side}-{PHONE_W}.jpg"), PHONE_W)
                m["phoneBytes"] = os.path.getsize(os.path.join(dst, f"{side}-{PHONE_W}.jpg"))
                town[side] = m
                faults += [f"{side} sheet: {x}" for x in f]
            town["faults"] = faults
            report[name] = town
            if faults:
                held.append(name)
                g = gate[name]
                gate[name] = {"decision": "hold", "why": "the PDF check failed", "gateDecision": g.get("decision"),
                              "gateWhy": g.get("why"), "pdfFaults": faults, "issue": hold_issue(name, faults)}
                shutil.rmtree(dst, ignore_errors=True)    # nothing of a held town may be packed
            px = "; ".join(f"{s} mean {town[s]['pixels']['mean']} worst cm {town[s]['pixels']['worstCm']}"
                           for s in SIDES if s in town and town[s].get("pixels"))
            print(f"{'HOLD ' if faults else 'ok   '}{name}: {px}" + (f" -- {'; '.join(faults)}" if faults else ""))
    dump_json(report, os.path.join(a.root, "print.json"))
    if broken and len(broken) == 2 * len(todo):
        print("Chrome printed nothing for any sheet, which is a broken step, not a held town, so the gate's "
              "decisions are left as they were:\n  " + "\n  ".join(broken[:4]), file=sys.stderr)
        return 3
    if held:
        dump_json(gate, gate_path)
    print(f"{len(todo)} towns printed, {len(todo) - len(held)} passed, {len(held)} held"
          + (f" (break: {a.fault})" if a.fault else ""))
    return HELD if held else 0


if __name__ == "__main__":
    sys.exit(main())
