# -*- coding: utf-8 -*-
"""Would a batch run have put each line in the balloon you put it in?

A batch run decides WHICH balloons a page has and pairs them with the
script's lines in reading order. An off-by-one there shifts every line after
it, and the page still looks plausible while being wrong throughout - nothing
on screen says so.

Finished chapters can answer it. A TypeR text layer is named
``TypeR 07 — ITS TEXT``, so the page records which script line the letterer
put where. This runs the detector over the matching cleaned page, orders the
balloons the way a batch run would, pairs them with the same lines in the
same order, and compares with the names on the layers.

    py -3.13 bench/batch_bench.py blocks.json "<clean dir>" "<ai dir>" [--rtl 0]

`blocks.json` comes from `bench/ts_extract.py`. Read-only: it never writes to
a chapter.

What it can say and what it cannot
----------------------------------
**It judges the pairing, on the balloons both sides agree about.** A unit
whose text sits where the detector found nothing cannot be paired at all, and
is counted apart rather than as a wrong pairing - that is a detection
question, measured elsewhere.

Two things the extraction makes necessary, both learned the hard way:

* a unit appears **once per layer**, and lettering a line usually leaves two
  (the text and its outline copy), so units are deduplicated or every count
  doubles;
* only the **dialogue fonts** count. Free text over the art is in the page
  too and belongs to no balloon, and counting it made a first version of
  this report say "17 balloons missing" on a page of sound effects.
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import types                                                   # noqa: E402
pkg = types.ModuleType("typer_kr")
pkg.__path__ = [os.path.join(ROOT, "typer_kr")]
sys.modules.setdefault("typer_kr", pkg)

from typer_kr import bubbles as BB                             # noqa: E402
from typer_kr import ai_backend as AB                          # noqa: E402
from PIL import Image                                          # noqa: E402

BLOCKS, CLEAN_DIR, AI_DIR = sys.argv[1], sys.argv[2], sys.argv[3]
RTL = "--rtl" not in sys.argv or sys.argv[sys.argv.index("--rtl") + 1] != "0"
CONF = float(sys.argv[sys.argv.index("--conf") + 1]) \
    if "--conf" in sys.argv else 0.4
_PJ = (sys.argv[sys.argv.index("--panels") + 1]
       if "--panels" in sys.argv else None)
#: fonts that are never a line in a balloon - handwriting and sound effects
#: over the art. Everything else counts, shout fonts included: a shout is
#: still a balloon, and leaving those out made a first version of this
#: report say the detector had found "6 balloons over" on a page of them.
FREE_TEXT = {"Ames", "Argone", "Cdx Noodle Doodle", "CC Credit Crunch Soft"}
_NAME = re.compile(r"TypeR\s+(\d+)")



# --- panels from the gutters, no model needed ------------------------------
# A manga page is cut by white gutters, so the panels can be found by
# splitting at bands with no ink in them, again and again (the classic
# recursive XY cut). Coarser than Magi - it will not split two panels that
# share an edge - but it costs nothing and needs no download.
_INK, _GUT, _MIN_AREA, _DEPTH = 200, 0.012, 0.02, 5


def _ink_grid(gray, w, h, target=360):
    step = max(1, int(max(w, h) / float(target)))
    gw, gh = (w + step - 1) // step, (h + step - 1) // step
    g = bytearray(gw * gh)
    for gy in range(gh):
        row = min(h - 1, gy * step) * w
        base = gy * gw
        for gx in range(gw):
            if gray[row + min(w - 1, gx * step)] < _INK:
                g[base + gx] = 1
    return g, gw, gh, step


def _empty_runs(flags, min_len):
    out, start = [], None
    for i, e in enumerate(list(flags) + [False]):
        if e and start is None:
            start = i
        elif not e and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    return out


def _cut(g, gw, rect, min_gut, min_side, depth, out):
    x0, y0, x1, y1 = rect
    if depth <= 0 or (x1 - x0) < min_side or (y1 - y0) < min_side:
        out.append(rect)
        return
    for horizontal in (True, False):
        if horizontal:
            flags = [not any(g[y * gw + x] for x in range(x0, x1))
                     for y in range(y0, y1)]
            span = y1 - y0
        else:
            flags = [not any(g[y * gw + x] for y in range(y0, y1))
                     for x in range(x0, x1)]
            span = x1 - x0
        cuts = [c for c in _empty_runs(flags, min_gut)
                if c[0] > 0 and c[1] < span]
        if not cuts:
            continue
        parts, at = [], (y0 if horizontal else x0)
        for a, b in cuts:
            off = (y0 if horizontal else x0)
            parts.append((x0, at, x1, a + off) if horizontal
                         else (at, y0, a + off, y1))
            at = b + off
        parts.append((x0, at, x1, y1) if horizontal else (at, y0, x1, y1))
        for part in parts:
            if (part[3] - part[1]) >= min_side and (part[2] - part[0]) >= min_side:
                _cut(g, gw, part, min_gut, min_side, depth - 1, out)
        return
    out.append(rect)


def panels_from_ink(gray, w, h):
    """Panel boxes from the gutters, or [] when the page does not come
    apart - a splash page is one panel and says nothing about order."""
    g, gw, gh, step = _ink_grid(gray, w, h)
    min_gut = max(2, int(_GUT * min(gw, gh)))
    min_side = max(4, int((_MIN_AREA ** 0.5) * min(gw, gh)))
    rows = [any(g[y * gw + x] for x in range(gw)) for y in range(gh)]
    cols = [any(g[y * gw + x] for y in range(gh)) for x in range(gw)]
    if not any(rows):
        return []
    y0, y1 = rows.index(True), gh - rows[::-1].index(True)
    x0, x1 = cols.index(True), gw - cols[::-1].index(True)
    out = []
    _cut(g, gw, (x0, y0, x1, y1), min_gut, min_side, _DEPTH, out)
    area = float(gw * gh)
    panels = [{"x": a * step, "y": b * step,
               "w": (c - a) * step, "h": (d - b) * step}
              for (a, b, c, d) in out
              if (c - a) * (d - b) >= _MIN_AREA * area]
    return panels if len(panels) > 1 else []


def unit_of(row):
    m = _NAME.search(row.get("layer") or "")
    return int(m.group(1)) if m else None


def centre(row):
    xs, ys = row.get("x") or [], row.get("y") or []
    if not xs or not ys:
        return None
    return sum(xs) / len(xs), sum(ys) / len(ys) - row.get("px", 0) * 0.35


def in_box(pt, b):
    return (b["x"] <= pt[0] <= b["x"] + b["w"]
            and b["y"] <= pt[1] <= b["y"] + b["h"])


if _PJ:
    MAGI_SRC = json.load(io.open(_PJ, encoding="utf-8"))
else:
    MAGI_SRC = {}
rows = [r for r in json.load(io.open(BLOCKS, encoding="utf-8"))
        if r.get("font") not in FREE_TEXT and unit_of(r) is not None
        and centre(r)]
pages = {}
for r in rows:
    page = os.path.splitext(r["page"])[0]
    # one entry per unit: the outline copy of a line is a layer of its own
    pages.setdefault(page, {}).setdefault(unit_of(r), r)

tot = right = unpaired = 0
tot_order = [0, 0]
per_way = {}
per_page = {}
MAGI = MAGI_SRC
whole_pages = seen_pages = 0
print("%d dialogue blocks, %d units on %d pages"
      % (len(rows), sum(len(u) for u in pages.values()), len(pages)))
print()
print("%-14s %5s %5s %6s  %s" % ("page", "balls", "units", "right", "note"))

for page, units in sorted(pages.items()):
    img = os.path.join(CLEAN_DIR, page + ".png")
    if not os.path.exists(img):
        continue
    found = [b for b in AB.detect(AI_DIR, img, conf=CONF, sfx_conf=0.25,
                                  tile="auto", model="auto")
             if b["kind"] == "bubble"]
    im = Image.open(img).convert("L")
    w, h = im.size
    gray = im.tobytes()
    others = [(b["x"], b["y"], b["w"], b["h"]) for b in found]
    for b, g in zip(found, [BB.grow_to_blob(gray, w, h, o, others=others)
                            for o in others]):
        b["x"], b["y"], b["w"], b["h"] = g
    ways = {"reading order": BB.reading_order(found, rtl=RTL)}
    geo = panels_from_ink(gray, w, h)
    if geo:
        ways["panels (gutters)"] = BB.order_by_panels(found, geo, rtl=RTL)
    magi = MAGI.get(page) if MAGI else None
    if magi:
        ways["panels (Magi)"] = BB.order_by_panels(found, magi, rtl=RTL)
    boxes = ways["reading order"]
    chosen = sorted(units)
    # Two questions, kept apart. (1) ORDER: taking only the balloons that
    # actually hold a line, does reading order put them in the sequence the
    # letterer used? (2) AS RUN: with every balloon the detector found, the
    # nth gets the nth line - which is what the plugin really does, and what
    # an extra balloon ruins from its position onwards.
    truth = []                            # (box index, unit) by reading order
    for i, box in enumerate(boxes):
        here = [u for u, r in units.items() if in_box(centre(r), box)]
        if here:
            truth.append((i, sorted(here)[0]))
    def order_score(order):
        """Of the balloons that hold a line, how many come in the sequence
        the letterer used?"""
        seq = [u for u in
               [next((v for v, r in units.items() if in_box(centre(r), b)),
                     None) for b in order] if u is not None]
        return sum(1 for got, want in zip(seq, sorted(seq)) if got == want), \
            len(seq)
    for label, order in ways.items():
        # kept per page, because a way that cannot order a page (no panels
        # on it) must not be compared on a different set of pages than the
        # others - that flatters whichever one skipped the hard ones
        per_page.setdefault(page, {})[label] = order_score(order)
    order_right = sum(1 for (_i, u), want in
                      zip(truth, sorted(u for _i, u in truth)) if u == want)
    page_order_pairs = len(truth)
    plan = dict(zip(range(len(boxes)), chosen))
    page_right = sum(1 for i, u in truth if plan.get(i) == u)
    page_pairs = len(truth)
    page_unpaired = 0
    tot_order[0] += page_order_pairs
    tot_order[1] += order_right
    placed = set()
    for u, r in units.items():
        if not any(in_box(centre(r), b) for b in boxes):
            page_unpaired += 1
        else:
            placed.add(u)
    tot += page_pairs
    right += page_right
    unpaired += page_unpaired
    seen_pages += 1
    whole = page_pairs and page_right == page_pairs and not page_unpaired
    whole_pages += 1 if whole else 0
    note = []
    if page_unpaired:
        note.append("%d unit(s) in no balloon" % page_unpaired)
    if len(boxes) > len(units):
        note.append("%d balloon(s) over" % (len(boxes) - len(units)))
    if page_pairs and page_right < page_pairs and not page_unpaired:
        note.append("order")
    print("%-14s %5d %5d %5d   %s"
          % (page, len(boxes), len(units), page_right, ", ".join(note)))

print()
if tot_order[0]:
    print("reading order right: %d of %d (%.0f %%) - the balloons that hold "
          "a line, in the sequence the letterer used"
          % (tot_order[1], tot_order[0], 100.0 * tot_order[1] / tot_order[0]))
if tot:
    print("pairs right as a run would make them: %d of %d (%.0f %%) - every "
          "balloon the detector found takes a line"
          % (right, tot, 100.0 * right / tot))
labels = set()
for scores in per_page.values():
    labels |= set(scores)
both = [p for p, sc in per_page.items() if set(sc) == labels]
if len(labels) > 1:
    print("the orderings, on the %d page(s) every one of them could order:"
          % len(both))
    for label in sorted(labels):
        got = sum(per_page[p][label][0] for p in both)
        total = sum(per_page[p][label][1] for p in both)
        if total:
            print("  %-20s %d of %d (%.0f %%)"
                  % (label, got, total, 100.0 * got / total))
    skipped = len(per_page) - len(both)
    if skipped:
        print("  (%d page(s) left out: not every ordering had panels there)"
              % skipped)
print("pages right throughout: %d of %d" % (whole_pages, seen_pages))
print("units whose text sits where no balloon was found: %d" % unpaired)
