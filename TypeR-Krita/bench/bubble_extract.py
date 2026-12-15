# -*- coding: utf-8 -*-
"""The bubble each block went into, measured on a genuinely cleaned page.

Only the chapters sz6 found to be really cleaned are used: on those the
bubble is empty, so flooding the white from the middle of where the
lettering ended up gives the room the letterer had.
"""
import collections
import io
import json
import os
import sys

import numpy as np
from PIL import Image
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFont, QFontMetricsF

BLOCKS = sys.argv[1]
CLEANS = sys.argv[2]
OUT = sys.argv[3] if len(sys.argv) > 3 else "bubbles.json"
app = QApplication([])

STEP = 4
WHITE = 205
MAX_PAGE_FRACTION = 0.14

clean_dirs = json.load(io.open(CLEANS, encoding="utf-8"))
rows = json.load(io.open(BLOCKS, encoding="utf-8"))
DIALOGUE = {"Anime Ace 2.0 BB", "Anime Ace 3 BB", "CCWildWords",
            "ActionFigure BB", "Back Issues BB", "CCVictorySpeech"}
rows = [r for r in rows if r["font"] in DIALOGUE and r.get("path")
        and os.path.dirname(os.path.dirname(r["path"])) in clean_dirs]
print("%d blocks in the cleaned chapters" % len(rows))

_metrics = {}


def block_box(row):
    key = (row["font"], int(round(row["px"])), row["bold"])
    fm = _metrics.get(key)
    if fm is None:
        fn = QFont(row["font"])
        fn.setPixelSize(max(1, key[1]))
        fn.setBold(bool(row["bold"]))
        fm = _metrics[key] = QFontMetricsF(fn)
    xs, ys = row["x"], row["y"]
    left = min(xs)
    right = max(x + fm.horizontalAdvance(t) for x, t in zip(xs, row["lines"]))
    top = min(ys) - fm.ascent()
    bottom = max(ys) + fm.descent()
    return left, top, max(1.0, right - left), max(1.0, bottom - top)


def clean_page(kra_path):
    chapter = os.path.dirname(os.path.dirname(kra_path))
    folder = os.path.join(chapter, clean_dirs[chapter])
    stem = os.path.basename(kra_path)
    for suffix in (".kra", ".png", ".jpg", ".jpeg", ".psd"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
    for name in os.listdir(folder):
        base, ext = os.path.splitext(name)
        if ext.lower() in (".png", ".jpg", ".jpeg") and base == stem:
            return os.path.join(folder, name)
    return None


def flood(white, sx, sy, budget):
    h, w = white.shape
    if not (0 <= sx < w and 0 <= sy < h) or not white[sy, sx]:
        return None
    seen = np.zeros_like(white)
    stack = [(sx, sy)]
    seen[sy, sx] = True
    n = 1
    while stack:
        x, y = stack.pop()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and white[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                n += 1
                if n > budget:
                    return None
                stack.append((nx, ny))
    return seen


def widest_rect(mask):
    """The largest all-white axis-aligned rectangle in the blob.

    This is the box a letterer really has: a bubble's bounding box
    counts the corners it does not offer, and the text has to sit in
    something square. Largest-rectangle-in-histogram, row by row.
    """
    h, w = mask.shape
    heights = np.zeros(w, dtype=np.int32)
    best = (0, 0, 0, 0, 0)                   # area, x0, y0, x1, y1
    for y in range(h):
        heights = np.where(mask[y], heights + 1, 0)
        stack = []
        for x in range(w + 1):
            cur = heights[x] if x < w else 0
            start = x
            while stack and stack[-1][1] >= cur:
                sx, sh = stack.pop()
                area = sh * (x - sx)
                if area > best[0]:
                    best = (area, sx, y - sh + 1, x - 1, y)
                start = sx
            stack.append((start, cur))
    return best


by_page = collections.defaultdict(list)
for r in rows:
    by_page[r["path"]].append(r)

out = []
miss = leaked = nopage = 0
for path, blocks in sorted(by_page.items()):
    cpath = clean_page(path)
    if cpath is None:
        nopage += len(blocks)
        continue
    im = Image.open(cpath).convert("L")
    pw, ph = im.size
    a = np.asarray(im)[: (ph // STEP) * STEP, : (pw // STEP) * STEP]
    a = a.reshape(ph // STEP, STEP, pw // STEP, STEP).min(axis=(1, 3))
    white = a > WHITE
    budget = int(white.size * MAX_PAGE_FRACTION)
    for r in blocks:
        if r["page_w"] and abs(r["page_w"] - pw) > 2:
            nopage += 1
            continue
        bx, by, bw, bh = block_box(r)
        cx = min(white.shape[1] - 1, max(0, int((bx + bw / 2.0) / STEP)))
        cy = min(white.shape[0] - 1, max(0, int((by + bh / 2.0) / STEP)))
        mask = flood(white, cx, cy, budget)
        if mask is None:
            leaked += 1
            continue
        if mask.sum() < 16:
            miss += 1
            continue
        ys, xs = np.nonzero(mask)
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        sub = mask[y0:y1, x0:x1]
        area, rx0, ry0, rx1, ry1 = (int(v) for v in widest_rect(sub))
        # the silhouette the plugin would see: _sel_shape samples the
        # selection into 20 width fractions, normalised to the widest
        sh, sw = sub.shape

        def _profile(n):
            out = []
            for i in range(n):
                yy = min(sh - 1, int((i + 0.5) / float(n) * sh))
                out.append(float(sub[yy].sum()) / sw)
            top = max(out) or 1.0
            return [round(v / top, 4) for v in out]

        prof = _profile(20)
        top = 1.0

        def _spans(n):
            """Per band, the stretch of x the WHOLE band offers: the
            longest white run of each of its rows, intersected. A row's
            total white is not a usable width - it may be two lobes and
            a gap - and a rectangle needs the same x range in every row
            it spans."""
            out = []
            for i in range(n):
                lo, hi = 0.0, 1.0
                y0 = int(i / float(n) * sh)
                y1 = max(y0 + 1, int((i + 1) / float(n) * sh))
                for yy in range(y0, y1):
                    row = sub[yy]
                    xs = np.nonzero(row)[0]
                    if xs.size == 0:
                        lo, hi = 0.0, 0.0
                        break
                    # longest contiguous run in this row
                    brk = np.nonzero(np.diff(xs) > 1)[0]
                    starts = np.concatenate(([0], brk + 1))
                    ends = np.concatenate((brk, [xs.size - 1]))
                    k = int(np.argmax(ends - starts))
                    a, b = int(xs[starts[k]]), int(xs[ends[k]]) + 1
                    lo, hi = max(lo, a / float(sw)), min(hi, b / float(sw))
                    if hi <= lo:
                        lo, hi = 0.0, 0.0
                        break
                out.append([round(lo, 4), round(hi, 4)])
            return out
        fill = float(sub.sum()) / float(sh * sw)
        out.append({
            "chapter": r["chapter"], "page": r["page"], "font": r["font"],
            "px": r["px"], "bold": r["bold"], "lines": r["lines"],
            "nlines": len(r["lines"]),
            "block": [round(bx, 1), round(by, 1), round(bw, 1), round(bh, 1)],
            "bubble": [x0 * STEP, y0 * STEP, (x1 - x0) * STEP,
                       (y1 - y0) * STEP],
            "rect": [(x0 + rx0) * STEP, (y0 + ry0) * STEP,
                     (rx1 - rx0 + 1) * STEP, (ry1 - ry0 + 1) * STEP],
            "bubble_area": int(mask.sum()) * STEP * STEP,
            "rows": prof,
            "rows40": _profile(40),
            "rows80": _profile(80),
            "spans": _spans(20),
            "fill": round(fill, 4),
            "shape": "round" if fill < 0.9 else "rect",
            "page_w": r.get("page_w"),
            "clean": cpath,
            "path": path,
        })

io.open(OUT, "w", encoding="utf-8",
        newline="\n").write(json.dumps(out, ensure_ascii=False, indent=1))
print("%d measured | %d no clean page, %d leaked, %d not in white"
      % (len(out), nopage, leaked, miss))
if out:
    n = len(out)
    for name, f in (("bubble box", "bubble"), ("widest rect", "rect")):
        fw = sorted(r["block"][2] / float(r[f][2]) for r in out)
        fh = sorted(r["block"][3] / float(r[f][3]) for r in out)
        print("%-12s  block w / box w: %.2f (%.2f..%.2f)   "
              "block h / box h: %.2f (%.2f..%.2f)"
              % (name, fw[n // 2], fw[n // 10], fw[-n // 10],
                 fh[n // 2], fh[n // 10], fh[-n // 10]))
