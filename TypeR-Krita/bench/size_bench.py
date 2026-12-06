# -*- coding: utf-8 -*-
"""Which box, and which shape, reproduces the size a letterer chose?"""
import io
import json
import os
import statistics
import sys
import types

ROOT = r"G:\Other computers\Mein Computer\ClaudeProgram\TypeR-Krita"
sys.path.insert(0, ROOT)
pkg = types.ModuleType("typer_kr")
pkg.__path__ = [os.path.join(ROOT, "typer_kr")]
sys.modules.setdefault("typer_kr", pkg)

from typer_kr._qt import QApplication, QFont, QFontMetricsF   # noqa: E402
from typer_kr import layout as L                              # noqa: E402

app = QApplication.instance() or QApplication([])
rows = json.load(io.open(sys.argv[1], encoding="utf-8"))
LINE_H = 1.15


def measurer_for(fam, bold):
    def measurer(px):
        px = max(1, int(round(px)))
        fn = QFont(fam)
        fn.setPixelSize(px)
        fn.setBold(bool(bold))
        fm = QFontMetricsF(fn)

        def width_of(x):
            runs = getattr(x, "runs", None)
            if runs is None:
                if isinstance(x, (list, tuple)):
                    runs = x
                else:
                    return fm.horizontalAdvance(x)
            return sum(fm.horizontalAdvance(r[0]) for r in runs)

        return (width_of, fm.horizontalAdvance(" "), px * LINE_H,
                fm.ascent(), fm.descent())
    return measurer


WMIN, WMAX = 2, 999


def run(name, box_of, shape, pad):
    ks = []
    for r in rows:
        text = " ".join(r["lines"])
        nw = len(text.split())
        if not (WMIN <= nw <= WMAX):
            continue
        box = box_of(r)
        if box[0] < 8 or box[1] < 8:
            continue
        try:
            got = L.fit_text(text, measurer_for(r["font"], r["bold"]),
                             box[0], box[1], 200, 8, pad, shape=shape)
        except Exception:                                   # noqa: BLE001
            continue
        px, _l, _lh, _a, _d, fitted = got
        if not px or not fitted:
            continue
        ks.append(r["px"] / float(px))
    if not ks:
        print("%-34s nothing" % name)
        return
    ks.sort()
    n = len(ks)
    med = statistics.median(ks)
    print("%-34s n=%3d  median %.2f   within +-10%%/15%%/25%% of it: "
          "%2d%% %2d%% %2d%%   spread 10th-90th %.2f-%.2f"
          % (name, n, med,
             100 * sum(1 for k in ks if med * .90 <= k <= med * 1.10) // n,
             100 * sum(1 for k in ks if med * .85 <= k <= med * 1.15) // n,
             100 * sum(1 for k in ks if med * .75 <= k <= med * 1.25) // n,
             ks[n // 10], ks[-n // 10]))


bub = lambda r: (r["bubble"][2], r["bubble"][3])
rect = lambda r: (r["rect"][2], r["rect"][3])
# the oval a letterer would actually select over a round bubble sits a
# little inside the blob's bounding box
oval = lambda r: (r["bubble"][2] * 0.92, r["bubble"][3] * 0.92)

print("--- by how much text there is, box = widest clear rect -----------")
for WMIN, WMAX in ((1, 1), (2, 3), (4, 7), (8, 15), (16, 999)):
    run("words %d-%d" % (WMIN, WMAX), rect, "rect", 0.12)
WMIN, WMAX = 2, 999
print()
print("--- the box, with TypeR's own 12 %% padding ------------------------")
run("bubble box, as a rectangle", bub, "rect", 0.12)
run("bubble box, as an ellipse", bub, "ellipse", 0.12)
run("92 %% of it, as an ellipse", oval, "ellipse", 0.12)
run("widest clear rect, rectangle", rect, "rect", 0.12)
run("widest clear rect, ellipse", rect, "ellipse", 0.12)

print("\n--- the widest clear rect at other paddings -----------------------")
for pad in (0.0, 0.06, 0.12, 0.18, 0.24):
    run("rect, padding %.0f %%" % (pad * 100), rect, "rect", pad)

print("\n--- and if the person's own line count is kept --------------------")


def fixed_lines(r):
    """The size that fits the rect with the number of lines they used."""
    text = " ".join(r["lines"])
    words = L.make_words(text, [False] * len(text))
    w, h = r["rect"][2], r["rect"][3]
    try:
        return L.fit_lines_k(words, measurer_for(r["font"], r["bold"]),
                             w * 0.88, h * 0.88, 200, 8, len(r["lines"]))
    except Exception:                                       # noqa: BLE001
        return None


ks = []
for r in rows:
    if len(" ".join(r["lines"]).split()) < 2:
        continue
    got = fixed_lines(r)
    if not got:
        continue
    px = got[0] if isinstance(got, (list, tuple)) else got
    if not px:
        continue
    ks.append(r["px"] / float(px))
if ks:
    ks.sort()
    n = len(ks)
    med = statistics.median(ks)
    print("%-34s n=%3d  median %.2f   within +-10%%/15%%/25%%: %2d%% %2d%% %2d%%"
          % ("rect, their own line count", n, med,
             100 * sum(1 for k in ks if med * .90 <= k <= med * 1.10) // n,
             100 * sum(1 for k in ks if med * .85 <= k <= med * 1.15) // n,
             100 * sum(1 for k in ks if med * .75 <= k <= med * 1.25) // n))
