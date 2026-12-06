# -*- coding: utf-8 -*-
"""Which folder in a chapter really holds the cleaned pages?

The names say clean, CLRD, CLEAN, Cleaned - and they hold different
things in different chapters: in some the raw with its Japanese still
in, in some the finished page with the English in. Names cannot be
trusted, so ask the pages.

The test is the lettering's own boxes. Wherever the English went, the
raw has Japanese and the finished page has English; only the cleaned
page has nothing there. So: the folder with the least ink inside those
boxes is the cleaned one, and if even that has plenty, the chapter has
no cleaned pages at all.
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
OUT = sys.argv[2] if len(sys.argv) > 2 else "cleanfolders.json"
app = QApplication([])

rows = json.load(io.open(BLOCKS, encoding="utf-8"))
DIALOGUE = {"Anime Ace 2.0 BB", "Anime Ace 3 BB", "CCWildWords",
            "ActionFigure BB", "Back Issues BB", "CCVictorySpeech"}
rows = [r for r in rows if r["font"] in DIALOGUE and r.get("path")]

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
    return (left, min(ys) - fm.ascent(),
            max(1.0, right - left),
            max(1.0, max(ys) + fm.descent() - (min(ys) - fm.ascent())))


by_page = collections.defaultdict(list)
for r in rows:
    by_page[r["path"]].append(r)

chapters = collections.defaultdict(list)
for path in by_page:
    chapters[os.path.dirname(os.path.dirname(path))].append(path)


def ink_in_boxes(img_path, blocks):
    """How much of the lettering's own boxes is ink on this page."""
    try:
        im = Image.open(img_path).convert("L")
    except Exception:                                   # noqa: BLE001
        return None
    a = np.asarray(im)
    out = []
    for r in blocks:
        bx, by, bw, bh = block_box(r)
        if r["page_w"] and abs(r["page_w"] - im.width) > 2:
            return None                       # a different page size
        x0, y0 = max(0, int(bx)), max(0, int(by))
        x1 = min(a.shape[1], int(bx + bw))
        y1 = min(a.shape[0], int(by + bh))
        if x1 <= x0 or y1 <= y0:
            continue
        patch = a[y0:y1, x0:x1]
        out.append(float((patch < 128).mean()))
    return out


print("%-24s %-14s %6s  %s" % ("chapter", "folder", "ink", "verdict"))
best = {}
for chapter, paths in sorted(chapters.items()):
    folders = [n for n in sorted(os.listdir(chapter))
               if os.path.isdir(os.path.join(chapter, n))]
    scores = []
    for folder in folders:
        full = os.path.join(chapter, folder)
        got = []
        for path in paths[:4]:                # four pages is enough to tell
            stem = os.path.basename(path)
            for suffix in (".kra", ".png", ".jpg", ".jpeg", ".psd"):
                if stem.lower().endswith(suffix):
                    stem = stem[: -len(suffix)]
            hit = None
            try:
                for name in os.listdir(full):
                    base, ext = os.path.splitext(name)
                    if ext.lower() in (".png", ".jpg", ".jpeg") and base == stem:
                        hit = os.path.join(full, name)
                        break
            except OSError:
                break
            if hit is None:
                continue
            vals = ink_in_boxes(hit, by_page[path])
            if vals:
                got.extend(vals)
        if len(got) >= 5:
            scores.append((sum(got) / len(got), folder))
    if not scores:
        print("%-24s %-14s %6s  no page matched" % (
            os.path.basename(chapter), "-", "-"))
        continue
    scores.sort()
    ink, folder = scores[0]
    verdict = "CLEAN" if ink < 0.02 else ("maybe" if ink < 0.05 else "not clean")
    print("%-24s %-14s %6.3f  %s   (next: %s)" % (
        os.path.basename(chapter), folder, ink, verdict,
        ", ".join("%s %.3f" % (f, v) for v, f in scores[1:3])))
    if ink < 0.02:
        best[chapter] = folder

io.open(OUT, "w", encoding="utf-8").write(
    json.dumps(best, ensure_ascii=False, indent=1))
print("\n%d chapter(s) with genuinely clean pages" % len(best))
