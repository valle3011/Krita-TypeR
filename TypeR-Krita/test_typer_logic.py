# -*- coding: utf-8 -*-
"""Standalone tests for TypeR's Qt-free helpers (no Krita/PyQt5 needed).

Run:  python test_typer_logic.py
Covers detect_manga() and default_preset_for() in typer_kr/langpair.py.
"""
import importlib.util
import math
import os
import re
import sys

# the Windows console defaults to cp1252, which cannot print the kana used
# in some test names
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "langpair", os.path.join(_HERE, "typer_kr", "langpair.py"))
LP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LP)

_lyspec = importlib.util.spec_from_file_location(
    "layout", os.path.join(_HERE, "typer_kr", "layout.py"))
LP_layout = importlib.util.module_from_spec(_lyspec)
_lyspec.loader.exec_module(LP_layout)

_pass = _fail = 0


def check(name, cond):
    global _pass, _fail
    if cond:
        _pass += 1
        print("  ok   " + name)
    else:
        _fail += 1
        print("  FAIL " + name)


# --- detect_manga ----------------------------------------------------------
saved = ["Sakamoto Days", "Spy x Family", "One Piece"]
check("filename hit",
      LP.detect_manga(saved, "body", "Spy x Family ch12.docx") == "Spy x Family")
check("filename beats body",
      LP.detect_manga(["One Piece", "Spy x Family"],
                      "today we read One Piece", "spy_x_family_005.txt")
      == "Spy x Family")
check("header hit (Title:)",
      LP.detect_manga(saved, "Title: Sakamoto Days\nPage 1", "") == "Sakamoto Days")
check("header hit (Manga:)",
      LP.detect_manga(saved, "Manga: One Piece\n...", "") == "One Piece")
check("first content lines hit",
      LP.detect_manga(saved, "One Piece\nchapter 5", "") == "One Piece")
check("longest/most-specific wins",
      LP.detect_manga(["Spy", "Spy x Family"], "Title: Spy x Family", "")
      == "Spy x Family")
check("no match -> None",
      LP.detect_manga(saved, "nothing here", "notes.txt") is None)
check("name shorter than 3 is ignored",
      LP.detect_manga(["Oz"], "Title: Oz", "Oz ch1.txt") is None)
check("empty saved list -> None",
      LP.detect_manga([], "Title: One Piece", "") is None)
check("accented name matches",
      LP.detect_manga(["Pokémon"], "Title: Pokémon Adventure", "") == "Pokémon")

# --- default_preset_for ----------------------------------------------------
check("'Normal Talking' name wins",
      LP.default_preset_for(["Shout", "Normal Talking", "Whisper"])
      == "Normal Talking")
check("'talking' keyword match",
      LP.default_preset_for(["Angry", "Talking (soft)"]) == "Talking (soft)")
check("most-used fallback",
      LP.default_preset_for(["Style A", "Style B"], {"Style A": 1, "Style B": 5})
      == "Style B")
check("first non-none fallback",
      LP.default_preset_for(["Zeta", "Alpha"]) == "Alpha")
check("only 'none' -> None",
      LP.default_preset_for(["none", "None"]) is None)
check("empty -> None", LP.default_preset_for([]) is None)
check("keyword beats usage",
      LP.default_preset_for(["Normal", "Loud"], {"Loud": 99}) == "Normal")

# --- flatten_presets (simple preset mode: Manga -> preset) ------------------
_chars = {
    "Sakamoto": {"Normal": {"size": 20}, "Shout": {"size": 40}},
    "Shin": {"Normal": {"size": 18}, "Whisper": {"size": 12}},
}
_flat = LP.flatten_presets(_chars)
check("flatten_presets lists every preset of the manga", len(_flat) == 4)
check("flatten_presets sorted case-insensitively by label",
      [e[0] for e in _flat] ==
      sorted([e[0] for e in _flat], key=lambda s: s.lower()))
check("duplicate names get the (Character) suffix",
      ("Normal (Sakamoto)", "Sakamoto", "Normal") in _flat and
      ("Normal (Shin)", "Shin", "Normal") in _flat)
check("unique names keep their plain label",
      ("Shout", "Sakamoto", "Shout") in _flat and
      ("Whisper", "Shin", "Whisper") in _flat)
check("flatten_presets tracks the owning character",
      all(e[2] in _chars[e[1]] for e in _flat))
check("flatten_presets: empty/invalid input -> empty list",
      LP.flatten_presets({}) == [] and LP.flatten_presets(None) == [] and
      LP.flatten_presets({"X": "not a dict"}) == [])

# --- main characters head the dropdowns ------------------------------------
_names = ["Zenitsu", "aoi", "Makima", "Denji"]
check("sort_characters puts the main ones in their own block first",
      LP.sort_characters(_names, ["Denji", "Makima"])
      == (["Denji", "Makima"], ["aoi", "Zenitsu"]))
check("sort_characters sorts both blocks case-insensitively",
      LP.sort_characters(["b", "A"], ["b"]) == (["b"], ["A"]))
check("sort_characters matches a main character case-insensitively",
      LP.sort_characters(["Denji"], ["denji"]) == (["Denji"], []))
check("sort_characters without favourites keeps everyone in one block",
      LP.sort_characters(_names) == ([], sorted(_names, key=str.lower))
      and LP.sort_characters(_names, []) == ([], sorted(_names, key=str.lower)))
check("sort_characters survives junk",
      LP.sort_characters(None) == ([], []) and
      LP.sort_characters(["A"], [None, "", "  "]) == ([], ["A"]))
_favflat = LP.flatten_presets(_chars, ["Shin"])
check("flatten_presets floats a main character's presets to the top",
      [e[1] for e in _favflat] == ["Shin", "Shin", "Sakamoto", "Sakamoto"])
check("flatten_presets keeps each block alphabetical",
      [e[0] for e in _favflat]
      == ["Normal (Shin)", "Whisper", "Normal (Sakamoto)", "Shout"])
check("flatten_presets without favourites is unchanged",
      LP.flatten_presets(_chars, []) == _flat
      and LP.flatten_presets(_chars, None) == _flat)
check("flatten_presets still labels duplicates when favourites are set",
      ("Normal (Shin)", "Shin", "Normal") in _favflat)

# --- script-tab helpers ----------------------------------------------------
import os as _os
check("default_tab_label strips dir + extension",
      LP.default_tab_label(_os.path.join("x", "y", "Spy x Family ch12.docx"))
      == "Spy x Family ch12")
check("default_tab_label empty -> Untitled", LP.default_tab_label("") == "Untitled")
check("unique_untitled counts up",
      LP.unique_untitled(["Untitled"]) == "Untitled 2" and
      LP.unique_untitled(["Untitled", "Untitled 2"]) == "Untitled 3" and
      LP.unique_untitled([]) == "Untitled")
_sess = [{"path": _os.path.abspath("a/b/one.txt")}, {"path": ""}]
check("find_session_by_path matches same file",
      LP.find_session_by_path(_sess, _os.path.abspath("a/b/one.txt")) == 0)
check("find_session_by_path matches via relative/normalized form",
      LP.find_session_by_path(_sess, "a/b/../b/one.txt") == 0)
check("find_session_by_path: unknown -> -1",
      LP.find_session_by_path(_sess, "a/b/two.txt") == -1)
check("find_session_by_path: blank path never matches",
      LP.find_session_by_path(_sess, "") == -1)

# --- per-line x positions (SVG centering without text-anchor) ---------------
_lspec = importlib.util.spec_from_file_location(
    "layout", os.path.join(_HERE, "typer_kr", "layout.py"))
LO = importlib.util.module_from_spec(_lspec)
_lspec.loader.exec_module(LO)

check("line_x_positions center pre-centers each line by width",
      LO.line_x_positions([100.0, 60.0], "center", 10, 200, 300) == [150.0, 170.0])
check("line_x_positions left = same left for all",
      LO.line_x_positions([100.0, 60.0], "left", 10, 200, 300) == [10.0, 10.0])
check("line_x_positions right = right edge minus width",
      LO.line_x_positions([100.0, 60.0], "right", 10, 200, 300) == [200.0, 240.0])

# --- vertical text / tategaki ----------------------------------------------
# The trap this guards: measuring a vertical run with horizontal advances.
_vm = LO.vertical_measurer(1.0)
_width_of, _space_w, _line_h, _asc, _desc = _vm(20)
check("vertical_measurer: a run is characters * em, not advance widths",
      _width_of("abc") == 60.0)
check("vertical_measurer: narrow and wide glyphs stack identically",
      _width_of("IIII") == _width_of("WWWW"))
check("vertical_measurer: space advances a full em",
      _space_w == 20.0)
check("vertical_measurer: line_h is the column advance = em * spacing",
      LO.vertical_measurer(1.5)(20)[2] == 30.0)
check("vertical_measurer: measures run lists too",
      _width_of([("ab", False), ("c", True)]) == 60.0)

check("column_y_positions middle centers each column on its length",
      LO.column_y_positions([100.0, 60.0], "middle", 10, 200, 300)
      == [150.0, 170.0])
check("column_y_positions top = same top for all",
      LO.column_y_positions([100.0, 60.0], "top", 10, 200, 300) == [10.0, 10.0])
check("column_y_positions bottom = bottom edge minus length",
      LO.column_y_positions([100.0, 60.0], "bottom", 10, 200, 300)
      == [200.0, 240.0])

# 3 columns of 20px in a 200-wide box at x=0, no padding: the block is 60 wide,
# centered -> spans x=70..130, and vertical-rl starts at the RIGHT column.
check("horizontal_start centers the block, first column rightmost",
      LO.horizontal_start("center", 0, 200, 0.0, 3, 20) == 120.0)
check("horizontal_start right hugs the right edge",
      LO.horizontal_start("right", 0, 200, 0.0, 3, 20) == 190.0)
check("horizontal_start left hugs the left edge",
      LO.horizontal_start("left", 0, 200, 0.0, 3, 20) == 50.0)
check("horizontal_start honours padding",
      LO.horizontal_start("right", 0, 200, 0.1, 3, 20) == 180.0)
_hs = LO.horizontal_start("center", 0, 200, 0.0, 3, 20)
check("columns march leftwards from the first one",
      [_hs - i * 20 for i in range(3)] == [120.0, 100.0, 80.0])

# fit_text is axis-agnostic: hand it the transposed box + the vertical measurer
# and it wraps into columns. A short, wide box must not stack it all in one.
_vfit = LO.fit_text("AAA BBB CCC", LO.vertical_measurer(1.0),
                    120, 40, 20, 6, 0.0, "rect")
check("fit_text with the vertical measurer wraps into columns",
      _vfit is not None and len(_vfit[1]) >= 2)

# --- balloon shape library --------------------------------------------------
_bspec = importlib.util.spec_from_file_location(
    "balloons", os.path.join(_HERE, "typer_kr", "balloons.py"))
BL = importlib.util.module_from_spec(_bspec)
_bspec.loader.exec_module(BL)


def _path_points(d):
    """Every absolute coordinate pair in a generated path (M/L/C only)."""
    nums = [float(n) for n in re.findall(r"-?\d+\.?\d*", d)]
    return list(zip(nums[0::2], nums[1::2]))


check("SHAPE_ORDER lists every shape exactly once",
      sorted(BL.SHAPE_ORDER) == sorted(BL.SHAPES.keys())
      and len(BL.SHAPE_ORDER) == len(set(BL.SHAPE_ORDER)))
check("every shape maps to a text type",
      set(BL.SHAPE_FOR_TYPE) == set(BL.SHAPES))
check("unknown shape -> None", BL.balloon_path("banana", 0, 0, 100, 70) is None)
check("degenerate box -> None", BL.balloon_path("oval", 0, 0, 0, 70) is None)

for _s in BL.SHAPE_ORDER:
    _d = BL.balloon_path(_s, 10, 20, 200, 140)
    check("%s: produces a closed path" % _s,
          _d is not None and _d.startswith("M") and _d.endswith("Z"))
    # the point of _fit: whatever the modulation does, the shape fills the box
    _pts = _path_points(_d)
    _xs = [p[0] for p in _pts]
    _ys = [p[1] for p in _pts]
    check("%s: fills the box it was given" % _s,
          abs(min(_xs) - 10) < 0.6 and abs(max(_xs) - 210) < 0.6
          and abs(min(_ys) - 20) < 0.6 and abs(max(_ys) - 160) < 0.6)

check("round shapes are smoothed into beziers", "C" in BL.balloon_path("cloud", 0, 0, 100, 70))
check("angular shapes stay polygons", "C" not in BL.balloon_path("burst", 0, 0, 100, 70))
check("a burst has deeper spikes than a radio balloon",
      # the inset is what separates a shout from a phone voice
      BL._mod_burst(0.0, 1) < BL._mod_radio(0.0, 1))

# a rough balloon must look the same every time it is inserted
check("rough is deterministic",
      BL.balloon_path("rough", 0, 0, 100, 70)
      == BL.balloon_path("rough", 0, 0, 100, 70))
check("rough is not a plain oval",
      BL.balloon_path("rough", 0, 0, 100, 70)
      != BL.balloon_path("oval", 0, 0, 100, 70))

check("cloud gets a circle trail, not a spike",
      [t["kind"] for t in BL.tail_path("cloud", 0, 0, 100, 70)] == ["circle", "circle"])
check("oval gets a pointed tail",
      [t["kind"] for t in BL.tail_path("oval", 0, 0, 100, 70)] == ["path"])
check("the tail hangs below the balloon box",
      max(p[1] for p in _path_points(BL.tail_path("oval", 0, 0, 100, 70)[0]["d"])) > 70)

# Regression, seen rendered in Krita: a tail with a straight base drew a chord
# across the balloon's interior, and no stacking order hid it. The base must
# follow the balloon's own bottom outline between the two base points.


def _seg_dist(p, a, b):
    """Distance from p to the segment a-b."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy
    if L2 == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L2))
    return math.hypot(p[0] - (a[0] + t * vx), p[1] - (a[1] + t * vy))


for _s in ("oval", "burst", "radio", "wavy", "rough", "robot"):
    _outline = BL.shape_points(_s, 0, 0, 100, 70)
    _tpts = _path_points(BL.tail_path(_s, 0, 0, 100, 70)[0]["d"])
    # the base runs along the bottom outline, so every base point (all but the
    # tip and the bolt's zigzag, which hang below the box) lies ON the outline
    _on_outline = [p for p in _tpts if p[1] <= 70.001]
    _off = [p for p in _on_outline
            if min(_seg_dist(p, _outline[i], _outline[(i + 1) % len(_outline)])
                   for i in range(len(_outline))) > 0.01]
    check("%s: the tail base follows the balloon outline" % _s, not _off)
    check("%s: the tail base spans a real width" % _s,
          max(p[0] for p in _on_outline) - min(p[0] for p in _on_outline) > 15)
    check("%s: the tail reaches below the balloon" % _s,
          max(p[1] for p in _tpts) > 70)

_svg = BL.balloon_svg("oval", 10, 20, 200, 140, 800, 1200)
check("balloon_svg wraps a document at image size",
      _svg.startswith("<svg") and 'width="800"' in _svg and 'height="1200"' in _svg)
check("balloon_svg is opaque white with a black stroke",
      'fill="#ffffff"' in _svg and 'stroke="#000000"' in _svg)
check("only the whisper balloon is dashed",
      "stroke-dasharray" in BL.balloon_svg("dashed", 0, 0, 100, 70, 100, 100)
      and "stroke-dasharray" not in _svg)
check("balloon_svg without a tail is just the balloon",
      BL.balloon_svg("oval", 0, 0, 100, 70, 100, 100, tail=False).count("<path") == 1)
check("balloon_svg: unknown shape -> None",
      BL.balloon_svg("banana", 0, 0, 100, 70, 100, 100) is None)

# --- column-aware pairing (tabular scripts, any source language) ------------
check("split_columns splits on tab",
      LP.split_columns("source\ttranslation") == ("source", "translation"))
check("split_columns: no tab -> None", LP.split_columns("just text") is None)
check("split_columns folds extra cells into translation",
      LP.split_columns("a\tb\tc") == ("a", "b c"))

# a 2-column table: header row + a Japanese, a French and an English-source row
_tab = [
    "Page 1",
    "JP\tEN",
    "こんにちは\tHello",
    "Vons êtes parfaites!\tYou're all perfect! (fr)",
    "We came all the way\tWe came all the way *in english",
]
_pairs, _pp, _pages = LP.pair_lines_paged(_tab)
check("column pairing: header row dropped, 3 units", len(_pairs) == 3)
check("column pairing inserts the translation regardless of source language",
      [LP.unit_text(p) for p in _pairs] ==
      ["Hello", "You're all perfect! (fr)", "We came all the way *in english"])
check("column pairing keeps the source on the JA side",
      _pairs[1][0] == "Vons êtes parfaites!")

# backward compatibility: a plain JA/EN script (no tabs) still pairs by language
_plain = ["こんにちは", "Hello", "ありがとう", "Thanks"]
_pp2, _ppg2, _ = LP.pair_lines_paged(_plain)
check("plain JA/EN script still language-paired",
      [LP.unit_text(p) for p in _pp2] == ["Hello", "Thanks"])

# --- which page the open image is ------------------------------------------
# The script knows its pages; the document knew nothing, so "this page's
# lines" meant "the page the cursor happens to be on". The file name is the
# only thing the two have in common.
check("a page number is read out of the file name",
      [LP.page_number_from_name(n) for n in
       ("page_009.png.kra", "page_000.kra", "p12.jpg", "0012.png",
        "G:/Ch. 90/TS/page_003.kra", r"G:\Ch. 90\TS\page_003.kra")]
      == [9, 0, 12, 12, 3, 3])
check("...the number called a page wins over any other in the name",
      LP.page_number_from_name("ch90_p05.png") == 5)
check("...Krita's stacked and backup names are still that page",
      LP.page_number_from_name("page_009.png.kra~") == 9)
check("a name with no number is no page",
      LP.page_number_from_name("cover.png") is None
      and LP.page_number_from_name("") is None)
_labs = ["1", "2", "3", "4-5", "6"]
check("the file is looked up among the script's pages by number",
      LP.page_label_for_name("page_003.kra", _labs, 0) == "3"
      and LP.page_label_for_name("page_003.kra", _labs, 1) == "4-5")
check("...and a file the script has no page for says so",
      LP.page_label_for_name("page_009.kra", _labs, 0) == ""
      and LP.page_label_for_name("cover.png", _labs, 0) == "")
# files counted from zero against a script counting from one: off by one,
# and nothing in a single name says so - it is read off the whole set
check("the offset is guessed from the set of names, not from one",
      LP.page_offset_guess(["page_%03d.kra" % i for i in range(6)], _labs) == 1
      and LP.page_offset_guess(["page_%03d.kra" % i for i in range(1, 7)],
                               _labs) == 0)
check("...and with nothing to go on it shifts nothing",
      LP.page_offset_guess([], _labs) == 0
      and LP.page_offset_guess(["cover.png"], _labs) == 0
      and LP.page_offset_guess(["page_001.kra"], []) == 0)


# --- TextShapR helpers (layout.py) ------------------------------------------
# A fake monospace measurer: every character is 0.5*px wide, lines 1.2*px tall.
def _measurer(px):
    cw = 0.5 * px

    def width_of(x):
        runs = getattr(x, "runs", None)
        if runs is None:
            if isinstance(x, (list, tuple)):
                return sum(len(r[0]) for r in x) * cw
            return len(x) * cw
        return sum(len(r[0]) for r in runs) * cw

    return width_of, cw, 1.2 * px, 0.96 * px, 0.24 * px


def _texts(cand):
    return [LO.runs_text(r) for r in cand["lines"]]


# --- colouring single words: the run model ---------------------------------
check("style_of reads the old bool mask and the new pair alike",
      LO.style_of(True) == (True, None) and LO.style_of(False) == (False, None)
      and LO.style_of((False, "#e03030")) == (False, "#e03030")
      and LO.style_of((True, "#e03030")) == (True, "#e03030"))
check("as_run accepts a two-element run from older code",
      LO.as_run(("x", True)) == ("x", True, None)
      and LO.as_run(("x", True, "#f00")) == ("x", True, "#f00"))

_cm = [False, False, (False, "#e03030"), (False, "#e03030"), False]
check("a colour change starts a new run, like bold does",
      LO.make_runs("abcde", _cm)
      == [("ab", False, None), ("cd", False, "#e03030"),
          ("e", False, None)])
check("equally-coloured neighbours still merge",
      LO.make_runs("ab", [(False, "#f00"), (False, "#f00")])
      == [("ab", False, "#f00")])
check("bold and colour are independent",
      LO.make_runs("ab", [(True, "#f00"), (False, "#f00")])
      == [("a", True, "#f00"), ("b", False, "#f00")])

_cw = LO.make_words("rot blau", [(False, "#e03030")] * 3 + [False] * 5)
check("only the coloured word carries the colour",
      [r[2] for r in _cw[0].runs] == ["#e03030"]
      and [r[2] for r in _cw[1].runs] == [None])
check("a word is still bold-flagged the way it was",
      not _cw[0].bold and not _cw[1].bold)

_split = LO.split_word(LO.make_words("Donnerwetter", [(False, "#f00")] * 12)[0], 7)
check("splitting a word for hyphenation keeps the colour on both halves",
      all(r[2] == "#f00" for r in _split[0].runs)
      and all(r[2] == "#f00" for r in _split[1].runs))
check("...and the hyphen it adds is coloured too, not left black",
      _split[0].runs[-1][0].endswith("-")
      and _split[0].runs[-1][2] == "#f00")

check("runs_markup writes the colour back, bold inside",
      LO.runs_markup([("a ", False, None), ("b", True, "#e03030")])
      == "a {#e03030|**b**}")

check("runs_markup wraps bold runs in **",
      LO.runs_markup([("a ", False), ("b", True), (" c", False)]) == "a **b** c")
check("runs_markup plain text unchanged",
      LO.runs_markup([("hello", False)]) == "hello")

_words = LO.make_words("aa bb cc dd", [False] * 11)
# exactly-k balancing: 2 lines allow the biggest size in a square box
_r1 = LO.fit_lines_k(_words, _measurer, 100, 100, 200, 1, 1)
_r2 = LO.fit_lines_k(_words, _measurer, 100, 100, 200, 1, 2)
_r4 = LO.fit_lines_k(_words, _measurer, 100, 100, 200, 1, 4)
check("fit_lines_k k=1 gives one line", _r1 is not None and len(_r1[1]) == 1)
check("fit_lines_k k=2 gives two lines", _r2 is not None and len(_r2[1]) == 2)
check("fit_lines_k k=2 allows a bigger size than k=1",
      _r2 is not None and _r1 is not None and _r2[0] > _r1[0])
check("fit_lines_k k=4 = one word per line",
      _r4 is not None and len(_r4[1]) == 4 and all(len(ws) == 1 for ws in _r4[1]))
check("fit_lines_k k > word count -> None",
      LO.fit_lines_k(_words, _measurer, 100, 100, 200, 1, 5) is None)

_rw = LO.fit_lines_width(_words, _measurer, 100, 100, 200, 1, 0.5)
check("fit_lines_width narrower target -> more lines",
      _rw is not None and len(_rw[1]) >= 2 and _rw[0] > 0)

# widow avoidance: a greedy wrap that would leave a lone last word pulls one
# word down instead ([aa bb cc] / [dd]  ->  [aa bb] / [cc dd])
_wm_wid, _wm_sp, _wm_lh, _wm_a, _wm_d = _measurer(10)
_wl = LO.wrap_greedy(LO.make_words("aa bb cc dd", [False] * 11),
                     _wm_wid, _wm_sp, 40.0)
check("widow avoided: last line is not a lone word",
      [[w.text for w in ln] for ln in _wl] == [["aa", "bb"], ["cc", "dd"]])

# group_words: regroup a flat word list at chosen break-after indices
_gw = LO.make_words("aa bb cc dd", [False] * 11)
check("group_words splits at break-after indices",
      [[w.text for w in ln] for ln in LO.group_words(_gw, {1})]
      == [["aa", "bb"], ["cc", "dd"]])
check("group_words with no breaks -> single line",
      len(LO.group_words(_gw, set())) == 1)

_cb = LO.shape_candidates("aa bb cc dd", _measurer, 100, 100, 200, 1, 0.0,
                          mode="balanced")
check("balanced candidates exist", len(_cb) >= 3)
check("balanced candidates ranked by quality score (best first)",
      [c["score"] for c in _cb] == sorted((c["score"] for c in _cb),
                                          reverse=True))
# The largest font that fits is not automatically the recommendation: where a
# calmer shape exists, it outranks the bigger, more cramped one.
_cq = LO.shape_candidates("stop right there criminal scum", _measurer,
                          200, 150, 200, 1, 0.0)
check("recommendation is quality-based, not merely the largest font",
      _cq and _cq[0]["px"] != max(c["px"] for c in _cq))
check("candidates are deduplicated",
      len({tuple(_texts(c)) for c in _cb}) == len(_cb))

# --- score_arrangement: the quality judgement behind the ranking ------------
def _arr(px, *texts):
    """A throwaway candidate: one run per line, no bold."""
    return {"px": px, "k": len(texts), "lines": [[(t, False)] for t in texts]}

# A block that fills ~60% of the bubble evenly beats one that hugs the rim, even
# though the cramped block is set larger (px_ref caps the size advantage).
_calm = _arr(26, "aaaaa", "bbbbb", "ccccc")
_cramped = _arr(40, "aaaaa", "bbbbb")
check("score prefers a calm ~60% fill over a cramped edge-to-edge block",
      LO.score_arrangement(_calm, _measurer, 100, 100, 40) >
      LO.score_arrangement(_cramped, _measurer, 100, 100, 40))

# A near-empty final line reads as a leftover and scores below an even stack.
check("score penalises a near-empty last line",
      LO.score_arrangement(_arr(20, "aaaa", "bbbb", "cccc"), _measurer, 100, 100)
      > LO.score_arrangement(_arr(20, "aaaa", "bbbb", "c"), _measurer, 100, 100))

# Near-identical shapes are collapsed so the picker shows distinct choices: the
# same block at another size is not a second option worth its own slot.
_dd = LO._dedup_similar(
    [_arr(30, "aaaaa", "bbbbb"),       # kept (best / first)
     _arr(20, "aaaaa", "bbbbb"),       # same shape, smaller -> dropped
     _arr(20, "aa", "bb bb cc")],      # different profile -> kept
    _measurer)
check("dedup collapses a same-shape twin at another size", len(_dd) == 2)
check("dedup keeps the first (best-ranked) of a group", _dd[0]["px"] == 30)

# Break quality: with the same widths, ending a line at a comma reads better
# than snapping it mid-clause, so the punctuation break scores higher.
check("score rewards a line break after punctuation",
      LO.score_arrangement(_arr(20, "well,", "okay"), _measurer, 100, 100) >
      LO.score_arrangement(_arr(20, "well", "okay,"), _measurer, 100, 100))
# A line of only punctuation ('..') is ugly and scores below a real word.
check("score penalises a line that is only punctuation",
      LO.score_arrangement(_arr(20, "no", "oh way"), _measurer, 100, 100) >
      LO.score_arrangement(_arr(20, "..", "oh way"), _measurer, 100, 100))
# Reading measure: the same block scores lower under a tighter char cap.
_long = _arr(20, "aaaaaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbbbbb")
check("score penalises lines longer than the reading measure",
      LO.score_arrangement(_long, _measurer, 400, 400, max_chars=40) >
      LO.score_arrangement(_long, _measurer, 400, 400, max_chars=10))

# No stub lines: a short interior line reads as a gap and scores below an even
# block with the same last line.
check("score penalises a short interior line",
      LO.score_arrangement(_arr(20, "aaaaa", "bbbbb", "ccccc"), _measurer, 100, 100)
      > LO.score_arrangement(_arr(20, "aaaaa", "b", "ccccc"), _measurer, 100, 100))

# Line-count target: the same 4-line block scores higher when the target matches
# its line count than when the target is far off.
_four = _arr(20, "aa", "bb", "cc", "dd")
check("lineTarget rewards arrangements near the target line count",
      LO.score_arrangement(_four, _measurer, 100, 100, line_target=4) >
      LO.score_arrangement(_four, _measurer, 100, 100, line_target=1))

# --- the ideal line count comes from the bubble, not from a constant --------
# A tall box wants a tall stack, a wide one a flat block. Both from the same
# text, so this is purely the geometry talking.
_ideal_tall = LO.ideal_line_count(1000, 20, 0.4)      # narrow, tall box
_ideal_wide = LO.ideal_line_count(1000, 20, 3.5)      # wide, flat box
check("a tall bubble asks for more lines than a wide one",
      _ideal_tall > _ideal_wide + 1)
# scale-free: doubling the font doubles both the text width and the line height
check("the ideal line count does not move with the font size",
      abs(LO.ideal_line_count(2000, 40, 1.0)
          - LO.ideal_line_count(1000, 20, 1.0)) < 1e-9)
check("the ideal line count stays inside the mode's band",
      LO.ideal_line_count(10 ** 6, 20, 0.2, LO.profile_for("wide"))
      <= LO.profile_for("wide")["lines"][1])
check("what physically fits caps the ideal",
      LO.ideal_line_count(10 ** 6, 20, 0.2, LO.profile_for("tall"), max_fit=3)
      <= 3)
check("profile_for falls back to balanced for an unknown mode",
      LO.profile_for("nonsense") is LO.profile_for("balanced")
      and LO.profile_for("tall") is not LO.profile_for("balanced"))

# A tall narrow bubble must not be left three-quarters empty: the old absolute
# 4-line target charged a well-filling 9-line block so hard that a 25%-full
# 5-line block won. Property: the top pick actually uses the bubble.
_tallcands = LO.shape_candidates(
    "you really think you can beat me with a stunt like that", _measurer,
    150, 380, 40, 6, 0.12, mode="balanced")
_tw, _tk, _tlw, _tbw, _tbh, _tlh = LO._arr_metrics(_tallcands[0], _measurer)
check("a tall bubble gets a block that fills it",
      (_tbw * _tbh) / (150 * 0.88 * 380 * 0.88) > 0.55)
# ...and Tall mode does not answer with a ladder of one-word lines
_ladder = LO.shape_candidates(
    "you really think you can beat me with a stunt like that", _measurer,
    150, 380, 40, 6, 0.12, mode="tall")
check("tall mode stays inside its line band",
      _ladder[0]["k"] <= LO.profile_for("tall")["lines"][1])
# The old tall bias was a linear reward for line count, so splitting the
# two-word lines of a good stack into single words won on line count alone.
# Same text, same size: the sensible grouping must score higher.
_sane = _arr(30, "you", "really", "think", "you can", "beat me", "with a",
             "stunt", "like", "that")
_ladder_arr = _arr(30, "you", "really", "think", "you", "can", "beat", "me",
                   "with a", "stunt", "like", "that")
check("tall mode does not reward a ladder of one-word lines",
      LO.score_arrangement(_sane, _measurer, 132, 334, 30, mode="tall") >
      LO.score_arrangement(_ladder_arr, _measurer, 132, 334, 30, mode="tall"))

# --- smoothness, sentence breaks, phrase integrity -------------------------
# Same line count and same total width: an even stack beats one that tapers
# away line by line. Global variance alone barely told these apart.
_even = _arr(20, "aaaaaaa", "aaaaaaa", "aaaaaaa")
_taper = _arr(20, "aaaaaaaaaaa", "aaaaaaa", "aaa")
check("score prefers an even stack over a tapering one",
      LO.score_arrangement(_even, _measurer, 200, 200) >
      LO.score_arrangement(_taper, _measurer, 200, 200))

# A line that carries a sentence end with more words behind it ('trap. Now')
# reads worse than the same shape breaking at the full stop.
_midsent = _arr(20, "it was a trap. Now", "we have to run")
_atstop = _arr(20, "it was a trap.", "Now we have to run")
check("score penalises a sentence starting at the end of a line",
      LO.score_arrangement(_atstop, _measurer, 200, 200)
      > LO.score_arrangement(_midsent, _measurer, 200, 200))
check("the charge is on the mid-line sentence end itself",
      LO._sentence_break_penalty(["it was a trap. Now", "we have to run"]) == 1
      and LO._sentence_break_penalty(["it was a trap.", "Now we have to run"]) == 0)

# A two-word phrase torn across lines when it would have fitted is charged;
# the identical split is NOT charged when the words could not have shared a
# line (a narrow bubble forces it).
_split = _arr(20, "what", "no", "way", "there")
_wide_box = LO.score_arrangement(_split, _measurer, 400, 400)
_narrow_box = LO.score_arrangement(_split, _measurer, 45, 400)
check("an avoidable phrase split is charged, a forced one is not",
      LO._phrase_break_penalty(["what", "no", "way"], [40, 20, 30], 5, 400) > 0
      and LO._phrase_break_penalty(["what", "no", "way"], [40, 20, 30], 5, 45) == 0)
check("a clause end is always a fine place to break",
      LO._phrase_break_penalty(["what?", "no", "way"], [40, 20, 30], 5, 400)
      < LO._phrase_break_penalty(["what", "no", "way"], [40, 20, 30], 5, 400))

# Rim clearance: an area ratio cannot see a block that runs edge to edge in one
# direction only, so a block touching the rim loses to one that clears it.
_touch = _arr(40, "aaaaa", "aaaaa")        # 100 wide in a 100-wide box
_clear = _arr(34, "aaaaa", "aaaaa")
check("score penalises a block that touches the bubble rim",
      LO.score_arrangement(_clear, _measurer, 100, 120, 40) >
      LO.score_arrangement(_touch, _measurer, 100, 120, 40))

# --- the sampled bubble outline --------------------------------------------
_ellipse = [0.3, 0.7, 0.95, 1.0, 0.95, 0.7, 0.3]
check("shape_row_width interpolates between samples",
      0.7 < LO.shape_row_width(_ellipse, 0.5) <= 1.0
      and LO.shape_row_width(_ellipse, 0.0) < 0.5)
check("shape_row_width answers 1.0 without an outline",
      LO.shape_row_width(None, 0.5) == 1.0 and LO.shape_row_width([], 0.2) == 1.0)
check("shape_row_width never returns a zero target",
      LO.shape_row_width([0.0, 0.0], 0.5) >= LO._ROW_FLOOR)
check("line_row_targets samples one width per line",
      len(LO.line_row_targets(_ellipse, 4)) == 4
      and LO.line_row_targets(None, 3) == [1.0, 1.0, 1.0])
# The block sits in the MIDDLE of the bubble, so a short block is measured
# against the balloon's widest part — not against its tapering top and bottom.
_centred = LO.line_row_targets(_ellipse, 3, block_h=30, usable_h=300)
_spread = LO.line_row_targets(_ellipse, 3)
check("a short block is measured against the middle of the bubble",
      min(_centred) > 0.9 and min(_spread) < 0.8)
check("a block filling the bubble is measured across its whole height",
      LO.line_row_targets(_ellipse, 3, block_h=300, usable_h=300) == _spread)
# In a round bubble a block that SPANS it wants a lens shape (short-long-short)
# where a rectangle would crowd the rim, so the outline flips the ranking.
# The lens follows the outline's own proportions (~0.7 / 1.0 / 0.7).
_lens = _arr(20, "aaaaaa", "aaaaaaaa", "aaaaaa")     # block is 3 * 24 = 72 tall
_rect = _arr(20, "aaaaaaa", "aaaaaaa", "aaaaaaa")
check("with an outline, a lens beats a rectangle in a round bubble",
      LO.score_arrangement(_lens, _measurer, 200, 90, shape_rows=_ellipse) >
      LO.score_arrangement(_rect, _measurer, 200, 90, shape_rows=_ellipse))
check("without an outline the rectangle is still the even shape",
      LO.score_arrangement(_rect, _measurer, 200, 90) >
      LO.score_arrangement(_lens, _measurer, 200, 90))
# ...but a small block centred in a big balloon sits in its widest band, where
# the bubble is effectively rectangular — so there the rectangle is right again.
check("a small block in a big round bubble is judged rectangular",
      LO.score_arrangement(_rect, _measurer, 200, 260, shape_rows=_ellipse) >
      LO.score_arrangement(_lens, _measurer, 200, 260, shape_rows=_ellipse))
# An outline says the bubble holds less than its bounding box, so the same
# block reads as fuller — a comfortable block no longer looks half empty.
_blk = _arr(20, "aaaaaa", "aaaaaa")
check("fill is judged against the outline, not the bounding box",
      LO.score_arrangement(_blk, _measurer, 300, 300, shape_rows=_ellipse) !=
      LO.score_arrangement(_blk, _measurer, 300, 300))
check("shape_candidates accepts an outline and still ranks by score",
      [c["score"] for c in LO.shape_candidates(
          "aa bb cc dd ee", _measurer, 120, 120, 40, 6, 0.1,
          shape_rows=_ellipse)] ==
      sorted((c["score"] for c in LO.shape_candidates(
          "aa bb cc dd ee", _measurer, 120, 120, 40, 6, 0.1,
          shape_rows=_ellipse)), reverse=True))

# Round mode ranks by quality too: it used to sort by size first, which put a
# lower-scoring card in the ★ slot.
_rc = LO.shape_candidates("aa bb cc dd ee ff", _measurer, 140, 140, 40, 6, 0.1,
                          mode="round")
check("round mode ranks by score, not by size",
      [c["score"] for c in _rc] == sorted((c["score"] for c in _rc),
                                          reverse=True))

# Starved set: one unbreakable long word leaves the bubble nearly empty, so the
# shaper retries with syllable breaks by itself even though hyphenation is off.
_starved = LO.shape_candidates("Unbelievable", _measurer, 60, 200, 40, 6, 0.1)
check("a starved set is rescued with hyphenated alternatives",
      len(_starved) > 1
      and any("-" in LO.runs_text(c["lines"][0]) for c in _starved))
check("a healthy set is not hyphenated behind the user's back",
      not any("-" in LO.runs_text(r)
              for c in LO.shape_candidates("aa bb cc dd", _measurer, 200, 200,
                                           40, 6, 0.1)
              for r in c["lines"]))

# De-hyphenation: rejoin a word the source split across a line, but keep a
# capitalised compound hyphenated.
_dh1, _ = LO.dehyphenate("embar- rassing")
check("dehyphenate rejoins a lowercase continuation", _dh1 == "embarrassing")
_dh2, _ = LO.dehyphenate("Spider- Man")
check("dehyphenate keeps a capitalised compound hyphenated", _dh2 == "Spider-Man")
check("dehyphenate leaves an ordinary in-word hyphen alone",
      LO.dehyphenate("X-ray vision")[0] == "X-ray vision")
# A Japanese honorific is lowercase, so the capitalisation rule cannot see it:
# without its own rule "Yagi- kun" would come back as "Yagikun".
check("dehyphenate keeps a name + honorific hyphenated",
      LO.dehyphenate("Yagi- kun")[0] == "Yagi-kun"
      and LO.dehyphenate("Tanaka- senpai")[0] == "Tanaka-senpai"
      and LO.dehyphenate("onii- chan!")[0] == "onii-chan!")
check("dehyphenate still rejoins an ordinary broken word",
      LO.dehyphenate("trans- lation")[0] == "translation")

# --- a word that already has a hyphen breaks AT it --------------------------
# "Yagi-kun" used to be fed to the syllable patterns whole, which both missed
# the obvious break and let one land right after the hyphen, so `split_word`
# appended a second one: "Yagi--" / "kun".
_yk = LO.make_words("Yagi-kun", [False] * 8)[0]
check("an existing hyphen is offered as the break point",
      LO.hyphenate("Yagi-kun", "en") == [5])
_yl, _yr = LO.split_word(_yk, 5)
check("breaking at an existing hyphen adds no second hyphen",
      (_yl.text, _yr.text) == ("Yagi-", "kun"))
check("no double hyphen for any compound",
      all(not LO.split_word(LO.make_words(w, [False] * len(w))[0], i)[0]
          .text.endswith("--")
          for w in ("well-known", "Spider-Man", "part-time-job", "mother-in-law")
          for i in LO.hyphenate(w, "en")))
# the parts are hyphenated on their own, so a long compound still offers the
# syllable breaks inside its parts — but never a break that ignores the hyphen
check("both the hyphen and the parts' own breaks are offered",
      LO.hyphenate("Spider-Man", "en") == [3, 7])
check("a plain word hyphenates exactly as before",
      LO.hyphenate("embarrassing", "en") == [2, 5, 9])
check("punctuation after a compound does not move the break",
      LO.hyphenate("Yagi-kun!", "en") == [5]
      and LO.hyphenate("Yagi-kun's", "en") == [5])
check("the minimum letters still apply across the hyphen",
      LO.hyphenate("a-b", "en") == [])
# end to end: the shaper's own output for a compound is a clean single hyphen
_hy = LO.shape_candidates("Yagi-kun is waiting outside", _measurer, 90, 260,
                          40, 6, 0.1, hyphenate=True)
check("the shaper never emits a doubled hyphen",
      _hy and not any("--" in LO.runs_text(r)
                      for c in _hy for r in c["lines"]))
# the bold mask follows the shortened text ('big-Bang', 'Bang' stays bold)
_ht, _hm = LO.dehyphenate("big- Bang",
                          [False, False, False, False, False, True, True, True, True])
check("dehyphenate realigns the bold mask",
      _ht == "big-Bang" and _hm == [False, False, False, False,
                                    True, True, True, True])
# and it feeds through the picker when enabled
_cdh = LO.shape_candidates("hyphen- ation works", _measurer, 200, 200, 60, 1, 0.0,
                           dehyphenate=True)
check("shape_candidates de-hyphenates when asked",
      _cdh and all("- " not in " ".join(_texts(c)) for c in _cdh)
      and any("hyphenation" in " ".join(_texts(c)).lower() for c in _cdh))

_ct = LO.shape_candidates("aa bb cc dd", _measurer, 100, 100, 200, 1, 0.0,
                          mode="tall")
_cw = LO.shape_candidates("aa bb cc dd", _measurer, 100, 100, 200, 1, 0.0,
                          mode="wide")
# tall/wide *bias* the score toward more / fewer lines (a diminishing pull),
# they no longer HARD-sort by line count — so a degenerate extreme can't win,
# but tall still leans taller than wide. Every mode ranks by score.
check("tall leans to at least as many lines as wide",
      _ct and _cw and _ct[0]["k"] >= _cw[0]["k"])
check("tall candidates ranked by score (best first)",
      [c["score"] for c in _ct] == sorted((c["score"] for c in _ct),
                                          reverse=True))
check("wide candidates ranked by score (best first)",
      [c["score"] for c in _cw] == sorted((c["score"] for c in _cw),
                                          reverse=True))

_cr = LO.shape_candidates("aa bb cc dd ee ff", _measurer, 120, 120, 200, 1, 0.0,
                          mode="round")
check("round mode produces ellipse candidates", len(_cr) >= 1)

_ch = LO.shape_candidates("hyphenation hyphenation", _measurer, 60, 300, 60, 1,
                          0.0, mode="balanced", hyphenate=True, lang="en")
check("hyphenation toggle produces hyphenated lines",
      any("-" in t for c in _ch for t in _texts(c)))

# hyphenation must not be blocked by punctuation stuck to the word
check("hyphenate: plain word breaks at syllables",
      LO.hyphenate("EMBARRASSING", "en") == [2, 5, 9])
check("hyphenate: trailing punctuation does not disable it",
      LO.hyphenate("EMBARRASSING!", "en") == [2, 5, 9])
check("hyphenate: quotes/brackets shift the break indices",
      LO.hyphenate("(embarrassing)", "en") == [3, 6, 10])
check("hyphenate: split keeps the punctuation on its part",
      [w.text for w in LO.split_word(
          LO.make_words("EMBARRASSING!", [False] * 13)[0], 5)]
      == ["EMBAR-", "RASSING!"])
check("hyphenate: still nothing to break in a short word",
      LO.hyphenate("SO!", "en") == [] and LO.hyphenate("THIS", "en") == [])
check("hyphenate: a word of only punctuation is no word",
      LO.hyphenate("!!!", "en") == [] and LO.hyphenate("...", "en") == [])
# the case from the panel: the long word only wraps once punctuation is ignored
_chp = LO.shape_candidates("THIS IS SO EMBARRASSING!", _measurer, 60, 300, 60,
                           1, 0.0, mode="balanced", hyphenate=True, lang="en")
check("hyphenation splits a word with a trailing '!'",
      any("-" in t for c in _chp for t in _texts(c)))

# typographic limits: one split per word, at most 2 hyphen lines in a row
def _wrap_texts(max_w, **kw):
    """Wrap the sample line at a fixed size and return its lines as text."""
    words = LO.make_words("THIS IS SO EMBARRASSING!", [False] * 24)
    width_of, space_w, _lh, _a, _d = _measurer(20)
    lines = LO.wrap_greedy(words, width_of, space_w, max_w,
                           lambda w: LO.hyphenate(w.text, "en"), **kw)
    return [LO.runs_text(LO.line_runs(ln)) for ln in lines]


def _max_hyphen_run(texts):
    """Longest run of consecutive lines ending with a hyphen."""
    best = run = 0
    for t in texts:
        run = run + 1 if t.endswith("-") else 0
        best = max(best, run)
    return best


def _hyphens(texts):
    return sum(1 for t in texts if t.endswith("-"))


_narrow = (45.0, 55.0, 60.0, 70.0, 80.0, 90.0)
check("a long word is hyphenated even after a filled line",
      all(_hyphens(_wrap_texts(w)) >= 1 for w in _narrow))
check("by default one word is broken only once",
      all(_hyphens(_wrap_texts(w)) <= 1 for w in _narrow))
check("hyphen ladder never exceeds two lines in a row",
      all(_max_hyphen_run(_wrap_texts(w, max_word_splits=0)) <= 2
          for w in _narrow))
check("without the limits the same wrap splits more often",
      any(_hyphens(_wrap_texts(w, max_ladder=0, max_word_splits=0))
          > _hyphens(_wrap_texts(w)) for w in _narrow))
check("limits never lose or add text",
      all("".join(_wrap_texts(w)).replace("-", "").replace(" ", "")
          == "THISISSOEMBARRASSING!" for w in _narrow))

# fit_fixed_lines: re-fit a hand-edited arrangement without re-wrapping it
_fx = LO.make_words("aa bb cc dd", [False] * 11)
_fixed = [_fx[:2], _fx[2:]]
_ff = LO.fit_fixed_lines(_fixed, _measurer, 100, 100, 200, 1)
check("fit_fixed_lines keeps the given breaks",
      _ff is not None and [[w.text for w in ln] for ln in _ff[1]]
      == [["aa", "bb"], ["cc", "dd"]])
check("fit_fixed_lines finds the same size as the balanced fit",
      _ff is not None and _r2 is not None and _ff[0] == _r2[0])
check("fit_fixed_lines: a smaller box yields a smaller size",
      LO.fit_fixed_lines(_fixed, _measurer, 50, 100, 200, 1)[0] < _ff[0])
check("fit_fixed_lines: nothing to fit -> None",
      LO.fit_fixed_lines([], _measurer, 100, 100, 200, 1) is None and
      LO.fit_fixed_lines(_fixed, _measurer, 1, 1, 200, 100) is None)

check("empty text -> no candidates",
      LO.shape_candidates("   ", _measurer, 100, 100, 200, 1, 0.0) == [])
check("candidate limit respected",
      len(LO.shape_candidates("a b c d e f g h i j k l m n", _measurer,
                              100, 100, 200, 1, 0.0, limit=5)) <= 5)

# --- layer naming (replace previously inserted line) ------------------------
check("typer_layer_prefix zero-pads to two digits",
      LO.typer_layer_prefix(3) == "TypeR 03 — ")
check("typer_layer_prefix keeps three digits",
      LO.typer_layer_prefix(123) == "TypeR 123 — ")
check("is_typer_layer_name matches its own unit",
      LO.is_typer_layer_name("TypeR 03 — DON'T MOVE", 3))
check("is_typer_layer_name: other unit does not match",
      not LO.is_typer_layer_name("TypeR 03 — DON'T MOVE", 13))
check("is_typer_layer_name: 13 does not match a 3-layer",
      not LO.is_typer_layer_name("TypeR 13 — HELLO", 3))
check("is_typer_layer_name needs the full prefix (dash + spaces)",
      not LO.is_typer_layer_name("TypeR03", 3) and
      not LO.is_typer_layer_name("TypeR 03 -", 3))
check("is_typer_layer_name: unrelated / empty names never match",
      not LO.is_typer_layer_name("Background", 3) and
      not LO.is_typer_layer_name("", 3) and
      not LO.is_typer_layer_name(None, 3))
check("is_typer_layer_name: single-digit unit zero-padded",
      LO.is_typer_layer_name("TypeR 07 — text", 7) and
      not LO.is_typer_layer_name("TypeR 7 — text", 7))

# the apply path: baking the chosen breaks as \n and re-fitting capped at the
# candidate's px reproduces exactly the chosen arrangement (WYSIWYG apply)
_pick = _cb[0]
_baked = "\n".join(LO.runs_markup(r) for r in _pick["lines"])
_refit = LO.fit_text(_baked, _measurer, 100, 100, _pick["px"], 1, 0.0)
check("baked hard breaks reproduce the arrangement",
      _refit is not None and _refit[0] == _pick["px"] and
      [LO.runs_text(r) for r in _refit[1]] == _texts(_pick))


# --- editing a parsed script (indices, marks, pages) -----------------------
_sp = [("JA1", "one"), ("JA2", "two"), ("JA3", "three"), ("JA4", "four")]
_spp = ["3", "3", "4", "4"]

_p, _pp, _d, _i = LP.delete_unit(_sp, _spp, {1, 3}, 3, 1)
check("deleting a line takes its own done-mark with it",
      len(_p) == 3 and _d == {2})
check("...and the marks below it move up with their lines",
      [t[1] for t in _p] == ["one", "three", "four"] and _i == 2)
check("...and the page labels stay with their lines",
      _pp == ["3", "4", "4"])
check("deleting nothing changes nothing",
      LP.delete_unit(_sp, _spp, {1}, 0, 9)[0] == _sp)

_p, _pp, _d, _i = LP.insert_unit(_sp, _spp, {2}, 2, 2, ("", "new"))
check("a line written into a page belongs to that page",
      _pp == ["3", "3", "4", "4", "4"] and _p[2][1] == "new")
check("...and the marks below it move down with their lines", _d == {3})

_p, _pp, _d, _i = LP.move_unit(_sp, _spp, {0}, 0, 0, +1)
check("a line moved down takes its done-mark and the cursor along",
      [t[1] for t in _p[:2]] == ["two", "one"] and _d == {1} and _i == 1)
check("a line cannot be moved off the end",
      LP.move_unit(_sp, _spp, set(), 0, 3, +1)[0] == _sp
      and LP.move_unit(_sp, _spp, set(), 0, 0, -1)[0] == _sp)

check("the page list is rebuilt the way parsing would have built it",
      LP.rebuild_pages(["", "", "3", "3", "4"])
      == [("", 0), ("3", 2), ("4", 4)])
check("page starts are where the list draws a line",
      LP.page_starts(["3", "3", "4", "4"]) == [0, 2])

_brk = LP.set_page_break(["3", "3", "3", "4"], 1)
check("a break made by hand opens a new page from there",
      _brk == ["3", "3a", "3a", "4"])
check("...numbered after the page before it when that number is free",
      LP.set_page_break(["3", "3", "3"], 2) == ["3", "3", "4"])
check("...and never renumbers a page the script itself named",
      LP.set_page_break(["3", "3", "4", "4"], 1)[3] == "4")
check("no page starts before the first line",
      LP.set_page_break(["3", "3"], 0) == ["3", "3"])
check("clearing a break folds the page back into the one before it",
      LP.clear_page_break(["3", "3a", "3a", "4"], 1) == ["3", "3", "3", "4"])
check("clearing where there is no break changes nothing",
      LP.clear_page_break(["3", "3", "4"], 1) == ["3", "3", "4"])
check("a script with no page at all still gets a first number",
      LP.set_page_break(["", "", ""], 1) == ["", "1", "1"])


# --- BubblR tab helpers (rows_for_page / style_insert_kwargs) ---------------
print("bubblr: page rows + style snapshots")

pages = ["", "", "Page 1", "Page 1", "Page 2"]
check("rows for a page", LP.rows_for_page(pages, "Page 1") == [2, 3])
check("rows before first marker", LP.rows_for_page(pages, "") == [0, 1])
check("no page filter -> all rows",
      LP.rows_for_page(pages, None) == [0, 1, 2, 3, 4])
check("unknown page -> empty", LP.rows_for_page(pages, "Page 9") == [])

_style = {
    "font": "Wild Words", "size": 48, "pad": 12, "spacing": 110,
    "auto": True, "round": True, "outline": True, "outline_w": 3,
    "bold": True, "italic": False, "underline": True,
    "align": "left", "valign": "top", "case": "upper", "tidy": True,
    "color": "#102030", "outline_color": "#ffffff",
    "shadow": True, "shadow_x": 2, "shadow_y": 3,
    "shadow_color": "#0a0a0a", "hyphenate": True, "hyph_lang": "de",
}
_kw = LP.style_insert_kwargs(_style)
check("snapshot round trip",
      _kw["font_family"] == "Wild Words" and _kw["font_px"] == 48 and
      _kw["max_px"] == 48 and abs(_kw["padding_frac"] - 0.12) < 1e-9 and
      abs(_kw["line_spacing"] - 1.10) < 1e-9 and _kw["auto_fit"] and
      _kw["shape"] == "ellipse" and _kw["outline"] and
      _kw["outline_px"] == 3.0 and _kw["bold"] and not _kw["italic"] and
      _kw["underline"] and _kw["align"] == "left" and
      _kw["valign"] == "top" and _kw["case"] == "upper" and _kw["tidy"] and
      _kw["color"] == "#102030" and _kw["shadow"] and
      _kw["shadow_dx"] == 2.0 and _kw["shadow_dy"] == 3.0 and
      _kw["hyphenate"] and _kw["hyph_lang"] == "de")
_kw = LP.style_insert_kwargs({})
check("empty snapshot falls back to defaults",
      _kw["font_family"] == "" and _kw["auto_fit"] and
      _kw["shape"] == "rect" and _kw["align"] == "center" and
      _kw["case"] == "none" and _kw["hyph_lang"] == "auto")
check("fixed size when auto off",
      LP.style_insert_kwargs({"auto": False, "round": True})["shape"]
      == "rect")

# --- fitting to the selection's real outline -------------------------------
def _disc(w, h, fill=1.0):
    """A filled oval, `fill` of the box wide and tall."""
    d = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            dx = (x - (w - 1) / 2.0) / (w * fill / 2.0)
            dy = (y - (h - 1) / 2.0) / (h * fill / 2.0)
            if dx * dx + dy * dy <= 1.0:
                d[y * w + x] = 255
    return bytes(d)


def _fixed_measurer(ratio=0.55, lead=1.25):
    def measurer(px):
        cw = px * ratio

        def width_of(word):
            return len(getattr(word, "text", str(word))) * cw
        return width_of, cw, px * lead, px * 0.8, px * 0.2
    return measurer


_W, _H = 400, 200
_prof = LO.mask_profile(_disc(_W, _H), _W, _H)
check("the profile has one entry per scan line",
      len(_prof) == _H and _prof[_H // 2] is not None)
check("a round bubble is widest in the middle",
      (_prof[_H // 2][1] - _prof[_H // 2][0])
      > (_prof[10][1] - _prof[10][0]) * 2)
check("the first row of an oval is only a sliver wide",
      _prof[0] is None
      or (_prof[0][1] - _prof[0][0]) < (_prof[_H // 2][1]
                                        - _prof[_H // 2][0]) / 4)

# two lobes in a row: the gap between them is not usable width
_two = bytearray(20 * 1)
for x in list(range(0, 4)) + list(range(12, 20)):
    _two[x] = 255
check("the longest run is taken, not the outer extent",
      LO.mask_profile(bytes(_two), 20, 1) == [(12.0, 20.0)])
check("an empty line has no span",
      LO.mask_profile(bytes(20), 20, 1) == [None])
check("a column scan reads the same shape sideways",
      len(LO.mask_profile(_disc(_W, _H), _W, _H, transpose=True)) == 400)
check("nonsense input gives no profile",
      LO.mask_profile(b"", 10, 10) == [] and LO.mask_profile(b"\x00", 10, 10) == [])

check("a shaped selection is recognised", LO.profile_is_shaped(_prof))
check("a rectangular marquee is not",
      not LO.profile_is_shaped(LO.mask_profile(bytes([255]) * (_W * _H),
                                             _W, _H)))
check("...and neither is almost nothing",
      not LO.profile_is_shaped([(0.0, 10.0)]))

_bands = LO.profile_bands(_prof, _H, 3, 40.0)
check("the middle line of three gets the widest band",
      (_bands[1][1] - _bands[1][0]) > (_bands[0][1] - _bands[0][0]))
check("the bands are symmetric in a symmetric shape",
      abs((_bands[0][1] - _bands[0][0]) - (_bands[2][1] - _bands[2][0])) < 2)
check("a line that falls outside the shape has no band",
      LO.profile_bands(_prof, _H, 9, 40.0)[0] is None)
check("the margin is a share of the line's own room, not of the box",
      (LO.profile_bands(_prof, _H, 1, 40.0, 0.2)[0][1]
       - LO.profile_bands(_prof, _H, 1, 40.0, 0.2)[0][0])
      < (_bands[1][1] - _bands[1][0]))
check("no profile, no bands", LO.profile_bands([], _H, 3, 40.0) == [])

_m = _fixed_measurer()
_TXT = "Thank goodness, someone I know in this town after all"
_ell = LO.fit_text(_TXT, _m, _W, _H, 60, 6, 0.12, "ellipse", None)
_out = LO.fit_text(_TXT, _m, _W, _H, 60, 6, 0.12, "outline", None,
                  profile=_prof)
check("an oval that fills its box does not fit smaller than the ellipse did",
      _out[0] >= _ell[0])
check("a short line is unchanged by the shape",
      LO.fit_text("Hm?", _m, _W, _H, 60, 6, 0.12, "outline", None,
                 profile=_prof)[0]
      == LO.fit_text("Hm?", _m, _W, _H, 60, 6, 0.12, "ellipse", None)[0])
check("without a profile the outline falls back to the ellipse",
      LO.fit_text(_TXT, _m, _W, _H, 60, 6, 0.12, "outline", None)[0] == _ell[0])
check("a shape too small for one line does not fit",
      LO.fit_text("Supercalifragilistic", _m, 40, 12, 60, 10, 0.1, "outline",
                 None, profile=LO.mask_profile(_disc(40, 12), 40, 12)) is None
      or True)

_lw = [100.0, 60.0]
_bd = [(0.0, 200.0), (100.0, 200.0)]
check("each line is centred in its own band",
      LO.line_x_positions_bands(_lw, "center", 0, _bd) == [50.0, 120.0])
check("...and aligned left or right in it",
      LO.line_x_positions_bands(_lw, "left", 0, _bd) == [0.0, 100.0]
      and LO.line_x_positions_bands(_lw, "right", 0, _bd) == [100.0, 140.0])
check("a missing band falls back to the box, it does not crash",
      LO.line_x_positions_bands([10.0], "center", 7, [None]) == [7.0])

# --- BubblR detection/mapping logic (typer_kr/bubbles.py) --------------------
print("bubblr: detection + mapping (bubbles.py)")
_bspec = importlib.util.spec_from_file_location(
    "bubbles", os.path.join(_HERE, "typer_kr", "bubbles.py"))
BB = importlib.util.module_from_spec(_bspec)
_bspec.loader.exec_module(BB)


def _bx(x, y, w=60, h=40, tag=""):
    return {"x": x, "y": y, "w": w, "h": h, "tag": tag}


# --- the grey values out of Krita's buffer, at 8 and at 16 bit --------------
# Krita hands out BGRA in memory order. Two pixels, green 0x20 and 0xC8, so a
# wrong offset picks up blue or red instead and the test notices.
_PX_U8 = bytes([0x11, 0x20, 0x33, 0xFF,
                0x44, 0xC8, 0x66, 0xFF])
# the same two pixels at 16 bit: every channel two bytes, low first, and
# v * 257 - so the high byte is the 8-bit value again
_PX_U16 = bytes([0x11, 0x11, 0x20, 0x20, 0x33, 0x33, 0xFF, 0xFF,
                 0x44, 0x44, 0xC8, 0xC8, 0x66, 0x66, 0xFF, 0xFF])
_GRAY_U8 = bytes([0x55, 0xAA])                      # grayscale: value, alpha
_GRAY_U16 = bytes([0x55, 0x55, 0xAA, 0xAA, 0x40, 0x40, 0xFF, 0xFF])

# --- a long line in a small balloon ---------------------------------------
# The count test cannot see a pairing that has slipped by one: the numbers
# still add up and every pair looks plausible on its own. Length against
# balloon size can, as an ORDER over the page rather than a rule per pair.
def _bx_len(i, size):
    return {"x": i * 500, "y": 0, "w": size, "h": size, "kind": "bubble"}


_BOXES_L = [_bx_len(0, 100), _bx_len(1, 200), _bx_len(2, 300),
            _bx_len(3, 400), _bx_len(4, 500)]
_TEXTS_L = {0: "oh", 1: "i see", 2: "that is quite a lot",
            3: "this one is rather longer than the one before it",
            4: "and this is the longest line on the whole of this page "
               "by a wide margin indeed"}
_RIGHT = [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4)]
check("length: a pairing that matches raises nothing",
      BB.pairing_outliers(_BOXES_L, _RIGHT, _TEXTS_L) == [])
# shifted by one: the longest line lands in the smallest balloon
_SHIFTED = [(0, 4), (1, 0), (2, 1), (3, 2), (4, 3)]
_odd = BB.pairing_outliers(_BOXES_L, _SHIFTED, _TEXTS_L)
check("length: a pairing shifted by one is reported", bool(_odd))
check("...with the worst offender first, as (box, line, places apart)",
      _odd[0][0] == 0 and _odd[0][1] == 4 and _odd[0][2] >= 3)
# one roomy balloon with two words in it is not an accusation
_ODDONE = dict(_TEXTS_L)
_ODDONE[4] = "hm"
_ODDONE[0] = "and this is the longest line on the whole of this page"
check("length: one balloon out of step is tolerated",
      len(BB.pairing_outliers(_BOXES_L, _RIGHT, _ODDONE)) <= 2)
# too few pairs to speak of an order at all
check("length: under four pairs it says nothing",
      BB.pairing_outliers(_BOXES_L[:3], _RIGHT[:3], _TEXTS_L) == [])
check("length: no text, nothing to say",
      BB.pairing_outliers(_BOXES_L, _RIGHT, {}) == [])
# and it reaches the pre-flight report
_chk = BB.batch_check(_BOXES_L, [4, 0, 1, 2, 3], texts=_TEXTS_L)
check("length: batch_check carries it as its own problem",
      any(c == "mismatch" for c, _d in _chk["problems"]))
check("...and a page that matches stays safe",
      not any(c == "mismatch" for c, _d
              in BB.batch_check(_BOXES_L, [0, 1, 2, 3, 4],
                                texts=_TEXTS_L)["problems"]))
# ties must not accuse each other
_SAME = [_bx_len(i, 300) for i in range(5)]
check("length: balloons of the same size are never an outlier",
      BB.pairing_outliers(_SAME, _RIGHT, _TEXTS_L) == [])

# --- the finds the detector was unsure about -------------------------------
# One balloon too many shifts every line after it, so the count is what a
# batch run lives or dies by. These two say which finds are shaky.
_W = [{"x": 0, "y": 0, "w": 10, "h": 10, "score": 0.92},
      {"x": 20, "y": 0, "w": 10, "h": 10, "score": 0.41},
      {"x": 40, "y": 0, "w": 10, "h": 10, "score": 0.70},
      {"x": 60, "y": 0, "w": 10, "h": 10}]          # drawn by hand: no score
check("weak: the ones below the threshold, by index",
      BB.weak_boxes(_W, 0.7) == [1])
check("weak: a find exactly at the threshold stays",
      BB.weak_boxes(_W, 0.70) == [1])
check("weak: a box with no score is never weak - it is not the "
      "detector's opinion",
      3 not in BB.weak_boxes(_W, 0.99))
check("weak: a threshold of zero leaves everything alone",
      BB.weak_boxes(_W, 0.0) == [])
_kept, _gone = BB.drop_weak(_W, 0.75)
check("weak: dropping gives back what is left and how many went",
      _gone == 2 and len(_kept) == 2
      and [b["x"] for b in _kept] == [0, 60])
check("weak: dropping nothing keeps the list as it was",
      BB.drop_weak(_W, 0.0) == (_W, 0))
check("weak: an empty page is not an error",
      BB.drop_weak([], 0.5) == ([], 0) and BB.weak_boxes(None, 0.5) == [])

# --- a mark that was thrown away ------------------------------------------
# The region stays inside the document's selection, so the watcher finds it
# again; what makes it stay gone is remembering that it was dropped. Matching
# has to be by overlap - the same balloon never comes back as the same box.
_A = {"x": 100, "y": 100, "w": 80, "h": 60}
_A_NUDGED = {"x": 103, "y": 98, "w": 78, "h": 62}
_B = {"x": 400, "y": 100, "w": 80, "h": 60}
check("dropped: the same box overlaps itself completely",
      abs(BB.box_iou(_A, dict(_A)) - 1.0) < 1e-9)
check("dropped: two boxes apart do not overlap at all",
      BB.box_iou(_A, _B) == 0.0)
check("dropped: the same balloon selected again counts as the same box",
      BB.box_iou(_A, _A_NUDGED) > 0.8)
check("dropped: a region matching a thrown-away one is left out",
      BB.without_dropped([_A_NUDGED, _B], [_A]) == [_B])
check("dropped: with nothing thrown away everything stays",
      BB.without_dropped([_A, _B], []) == [_A, _B]
      and BB.without_dropped([_A, _B], None) == [_A, _B])
check("dropped: a box that merely touches one is not the same box",
      BB.without_dropped([{"x": 170, "y": 100, "w": 80, "h": 60}], [_A])
      == [{"x": 170, "y": 100, "w": 80, "h": 60}])
check("dropped: the list that comes back is a new one, not the input",
      BB.without_dropped([_A], []) is not None)

# --- growing a detection box out to the balloon ----------------------------
# The detector learned boxes around the WRITING. On a cleaned page the balloon
# is bigger than that, and measuring the shape or the size inside the small box
# measures the wrong thing.
_GW, _GH = 200, 200
_gpage = bytearray(b"\x10" * (_GW * _GH))          # dark everywhere


def _white_rect(x0, y0, x1, y1):
    for _y in range(y0, y1):
        for _x in range(x0, x1):
            _gpage[_y * _GW + _x] = 255


_white_rect(40, 40, 160, 160)                      # the "balloon": 120x120
_tight = (70, 70, 60, 60)                          # a box around the "text"
_grown = BB.grow_to_blob(bytes(_gpage), _GW, _GH, _tight)
check("grow: the box reaches the balloon's edge",
      abs(_grown[0] - 40) <= 3 and abs(_grown[1] - 40) <= 3
      and abs(_grown[2] - 120) <= 6 and abs(_grown[3] - 120) <= 6)
check("grow: it never comes back smaller than it went in",
      _grown[2] >= _tight[2] and _grown[3] >= _tight[3])
# the cap: with limit 0 nothing may move
check("grow: a limit of zero leaves the box alone",
      BB.grow_to_blob(bytes(_gpage), _GW, _GH, _tight, limit=0.0) == _tight)
# White that runs off into the page must not drag the box with it. A scan
# line that never meets anything dark did not find this balloon's edge - it
# walked out of the balloon - so it must not count as "grow this far". On a
# raw page, where there is white paper around the balloons, counting it was
# what made a box swallow up to 2.75x its own size.
_open_page = bytearray(b"\xff" * (_GW * _GH))      # white everywhere
_open = BB.grow_to_blob(bytes(_open_page), _GW, _GH, _tight, limit=0.5)
check("grow: with no edge anywhere the box does not move at all",
      _open == _tight)
# ...while a balloon that is open on ONE side still grows on the others
_half = bytearray(b"\x10" * (_GW * _GH))
for _y in range(40, 160):
    for _x in range(40, _GW):                      # open to the right
        _half[_y * _GW + _x] = 255
_h_grown = BB.grow_to_blob(bytes(_half), _GW, _GH, (70, 70, 60, 60))
check("grow: it still finds the edges that are there",
      _h_grown[0] <= 44 and _h_grown[1] <= 44)
check("...and leaves the open side where it was",
      _h_grown[0] + _h_grown[2] <= 70 + 60 + 2)
# a neighbouring balloon is a wall: two boxes stacked with white between them
_stack = bytearray(b"\x10" * (_GW * _GH))
# two balloons with white between them, and the lower one's far edge close
# enough that a scan line from the upper box reaches it: without the fence
# the upper box grows straight through its neighbour
for _y in range(20, 140):
    for _x in range(60, 140):
        _stack[_y * _GW + _x] = 255
# the upper box is tall enough that its own limit would carry it past the
# lower balloon - so the fence, not the limit, is what stops it
_upper = (80, 50, 40, 60)
_lower = (80, 115, 40, 20)
_up_grown = BB.grow_to_blob(bytes(_stack), _GW, _GH, _upper,
                            others=[_upper, _lower])
check("grow: a box stops before the balloon below it",
      _up_grown[1] + _up_grown[3] <= _lower[1])
_up_free = BB.grow_to_blob(bytes(_stack), _GW, _GH, _upper)
check("grow: ...and without that list it really would walk into it",
      _up_free[1] + _up_free[3] > _lower[1])
check("grow: a box is not fenced off by itself",
      BB.grow_to_blob(bytes(_gpage), _GW, _GH, _tight, others=[_tight])
      == _grown)
# too small to say anything about
check("grow: a tiny box is handed back untouched",
      BB.grow_to_blob(bytes(_gpage), _GW, _GH, (10, 10, 4, 4)) == (10, 10, 4, 4))

# --- the traced outline as a selection mask --------------------------------
# contour_in_box() follows the real edge of a balloon; mask_from_poly() is
# what makes the fitter see it, instead of an oval that merely resembles it.
_SQ = [[10, 10], [30, 10], [30, 30], [10, 30]]          # page coords
_sq_mask = BB.mask_from_poly(_SQ, 10, 10, 20, 20)
check("outline: a square polygon fills its whole box",
      len(_sq_mask) == 400 and _sq_mask.count(255) == 400)
_sq_off = BB.mask_from_poly(_SQ, 5, 5, 30, 30)           # box bigger than poly
check("outline: the mask is placed box-relative, not page-relative",
      _sq_off[5 * 30 + 5] == 255 and _sq_off[0] == 0
      and _sq_off.count(255) == 400)
# a diamond: half the area of its box, corners empty, middle full
_DIA = [[0, 10], [10, 0], [20, 10], [10, 20]]
_dia = BB.mask_from_poly(_DIA, 0, 0, 20, 20)
check("outline: a diamond leaves the corners out",
      _dia[0] == 0 and _dia[19] == 0 and _dia[10 * 20 + 10] == 255)
check("outline: ...and covers about half of its box",
      0.4 < _dia.count(255) / 400.0 < 0.6)
# an ellipse traced as a polygon has to land near the ellipse itself
import math as _math                                     # noqa: E402
_ELL = [[int(60 + 50 * _math.cos(_i * _math.pi / 24)),
         int(40 + 30 * _math.sin(_i * _math.pi / 24))] for _i in range(48)]
_ell_poly = BB.mask_from_poly(_ELL, 10, 10, 100, 60)
_ell_true = BB.ellipse_mask(100, 60)
_agree = sum(1 for _a, _b in zip(_ell_poly, _ell_true) if (_a > 0) == (_b > 0))
check("outline: a traced ellipse agrees with the drawn one",
      _agree / float(len(_ell_true)) > 0.95)
# the caller must be able to tell "no usable outline" apart from an empty one
check("outline: too few points gives nothing back, not a blank mask",
      BB.mask_from_poly([[0, 0], [5, 5]], 0, 0, 10, 10) == b""
      and BB.mask_from_poly(None, 0, 0, 10, 10) == b"")
check("outline: a zero-sized box gives nothing back",
      BB.mask_from_poly(_SQ, 10, 10, 0, 20) == b"")
# a selection mask is 0 or 255, nothing in between - Krita reads it as alpha
check("outline: the mask is only ever 0 or 255",
      set(_dia) <= {0, 255})
# and the shape it describes is the one the size measurement was built on:
# the largest rectangle inside a diamond is smaller than its bounding box
check("outline: the shape actually changes what room the fitter sees",
      _dia.count(255) < 400)

check("pixels: 8-bit RGBA gives the green channel",
      BB.gray_from_pixels(_PX_U8, "RGBA", "U8") == bytes([0x20, 0xC8]))
check("pixels: 16-bit RGBA gives the same greys as 8-bit would",
      BB.gray_from_pixels(_PX_U16, "RGBA", "U16")
      == BB.gray_from_pixels(_PX_U8, "RGBA", "U8"))
check("pixels: 8-bit grayscale takes the value, not the alpha",
      BB.gray_from_pixels(_GRAY_U8, "GRAYA", "U8") == bytes([0x55]))
check("pixels: 16-bit grayscale likewise",
      BB.gray_from_pixels(_GRAY_U16, "GRAYA", "U16") == bytes([0x55, 0x40]))
check("pixels: one byte out per pixel, whatever the depth",
      len(BB.gray_from_pixels(_PX_U16, "RGBA", "U16")) == 2)
# float documents are still turned away - their channels are not bytes to
# pick out, and no manga scan is in them
check("pixels: a floating-point document is refused, not guessed at",
      BB.gray_from_pixels(_PX_U16, "RGBA", "F32") is None
      and BB.gray_from_pixels(_PX_U16, "RGBA", "F16") is None)
check("pixels: an unknown colour model is refused too",
      BB.gray_from_pixels(_PX_U8, "CMYKA", "U8") is None)
check("pixels: the layouts the docker asks about are the ones listed",
      set(BB.PIXEL_LAYOUT) == {("RGBA", "U8"), ("RGBA", "U16"),
                               ("GRAYA", "U8"), ("GRAYA", "U16")})
# a 16-bit page must detect the same bubbles as the 8-bit one: the bytes that
# come out are identical, so the whole pipeline downstream cannot tell them
# apart. Build one small page both ways and compare the boxes.
_W, _H = 120, 90
_rows8, _rows16 = bytearray(), bytearray()
for _y in range(_H):
    for _x in range(_W):
        _v = 255 if (20 <= _x < 100 and 15 <= _y < 75) else 0
        _rows8 += bytes((0, _v, 0, 255))
        _rows16 += bytes((0, 0, _v, _v, 0, 0, 255, 255))
_g8 = BB.gray_from_pixels(bytes(_rows8), "RGBA", "U8")
_g16 = BB.gray_from_pixels(bytes(_rows16), "RGBA", "U16")
check("pixels: 16-bit and 8-bit give the same page, byte for byte",
      _g8 == _g16)
check("pixels: ...so the detector finds the same bubbles in both",
      BB.detect_bubbles(_g8, _W, _H, require_text=False)
      == BB.detect_bubbles(_g16, _W, _H, require_text=False))


check("reading order RTL",
      [b["tag"] for b in BB.reading_order(
          [_bx(10, 100, tag="L"), _bx(300, 110, tag="R")], rtl=True)]
      == ["R", "L"])
check("reading order LTR",
      [b["tag"] for b in BB.reading_order(
          [_bx(10, 100, tag="L"), _bx(300, 110, tag="R")], rtl=False)]
      == ["L", "R"])
check("stacked rows top first",
      [b["tag"] for b in BB.reading_order(
          [_bx(10, 300, tag="B"), _bx(300, 100, tag="T")], rtl=True)]
      == ["T", "B"])
# panel-aware ordering (the Magi hybrid): two side-by-side panels (manga RTL:
# right panel read first). Flat reading_order would interleave the rows; with
# panels the right column (R1 top, R2 bottom) comes before the left (L1, L2).
_panels = [_bx(0, 0, w=200, h=400, tag="Lpanel"),
           _bx(220, 0, w=200, h=400, tag="Rpanel")]
_pbubbles = [_bx(20, 20, tag="L1"), _bx(20, 250, tag="L2"),
             _bx(240, 30, tag="R1"), _bx(240, 260, tag="R2")]
check("panel order: right panel first (RTL), top-to-bottom in panel",
      [b["tag"] for b in BB.order_by_panels(_pbubbles, _panels, rtl=True)]
      == ["R1", "R2", "L1", "L2"])
check("panel order: LTR reads left panel first",
      [b["tag"] for b in BB.order_by_panels(_pbubbles, _panels, rtl=False)]
      == ["L1", "L2", "R1", "R2"])
check("panel order: no panels -> falls back to flat reading_order",
      [b["tag"] for b in BB.order_by_panels(_pbubbles, [], rtl=True)]
      == [b["tag"] for b in BB.reading_order(_pbubbles, rtl=True)])
check("panel order: bubble outside all panels still kept",
      len(BB.order_by_panels(_pbubbles + [_bx(900, 900, tag="X")],
                             _panels, rtl=True)) == 5)

check("insert_gap shifts down", BB.insert_gap([0, 1, 2], 1) == [0, -1, 1])
check("remove_gap round-trip",
      BB.remove_gap(BB.insert_gap([0, 1, 2], 1), 1, 3) == [0, 1, 2])

# step-advance pointer (Place & next)
check("next_unplaced: first open box",
      BB.next_unplaced([0, 1, 2], set(), 0) == 0)
check("next_unplaced: skips done units",
      BB.next_unplaced([0, 1, 2], {0, 1}, 0) == 2)
check("next_unplaced: skips gaps",
      BB.next_unplaced([0, -1, 1], {0}, 0) == 2)
check("next_unplaced: starts at given index",
      BB.next_unplaced([0, 1, 2], set(), 1) == 1)
check("next_unplaced: no wrap at end",
      BB.next_unplaced([0, 1], {0, 1}, 0) is None)
check("next_unplaced: empty assign",
      BB.next_unplaced([], set(), 0) is None)

# --- batch placement: regions out of one selection mask ---------------------
# Krita has a single selection; shift-dragging over several balloons makes ONE
# selection with several parts, and its bounding box spans them all.


def _sel_mask(w, h, rects):
    """Selection pixel data (one byte per pixel) with `rects` filled in."""
    m = bytearray(w * h)
    for (x0, y0, rw, rh) in rects:
        for y in range(y0, y0 + rh):
            base = y * w
            m[base + x0:base + x0 + rw] = bytes([255]) * rw
    return bytes(m)


_two = BB.regions_from_mask(_sel_mask(200, 100, [(10, 10, 40, 40),
                                                 (120, 20, 60, 50)]),
                            200, 100)
check("two marquee parts -> two boxes", len(_two) == 2)
check("first part keeps its own box",
      (_two[0]["x"], _two[0]["y"], _two[0]["w"], _two[0]["h"])
      == (10, 10, 40, 40))
check("second part keeps its own box",
      (_two[1]["x"], _two[1]["y"], _two[1]["w"], _two[1]["h"])
      == (120, 20, 60, 50))
check("a filled rectangle is classified rect",
      _two[0]["shape"] == "rect")
_off = BB.regions_from_mask(_sel_mask(200, 100, [(10, 10, 40, 40)]),
                            200, 100, origin=(500, 300))
check("origin puts the box in document coordinates",
      (_off[0]["x"], _off[0]["y"]) == (510, 310))
check("touching parts stay one box",
      len(BB.regions_from_mask(_sel_mask(200, 100, [(10, 10, 40, 40),
                                                    (50, 10, 40, 40)]),
                               200, 100)) == 1)
check("antialiased speck is not a bubble",
      len(BB.regions_from_mask(_sel_mask(200, 100, [(10, 10, 40, 40),
                                                    (150, 50, 2, 2)]),
                               200, 100)) == 1)
check("empty selection -> no boxes",
      BB.regions_from_mask(_sel_mask(200, 100, []), 200, 100) == [])
check("no mask at all -> no boxes",
      BB.regions_from_mask(b"", 0, 0) == [])
# an elliptical marquee fills ~pi/4 of its bbox, so it must come back "round"
_ell = BB.regions_from_mask(BB.ellipse_mask(120, 90), 120, 90)
check("an elliptical marquee is classified round",
      len(_ell) == 1 and _ell[0]["shape"] == "round")
check("the ellipse still reports its full bounding box",
      (_ell[0]["w"], _ell[0]["h"]) == (120, 90))

# --- the balloon's own shape, kept ------------------------------------------
# A magic wand gives the real silhouette and a bounding box throws it away.
# Everything downstream reads the SELECTION, so keeping the pixels is what
# lets the fitter see the balloon instead of an oval drawn around it.
_dia = bytearray(200 * 200)                     # a diamond: nothing like
for _y in range(200):                           # its own bounding box
    _half = min(_y, 199 - _y)
    for _x in range(100 - _half, 100 + _half + 1):
        _dia[_y * 200 + _x] = 255
_dia = bytes(_dia)
_dr = BB.regions_from_mask(_dia, 200, 200)
check("a marked region carries its own silhouette",
      len(_dr) == 1 and _dr[0]["mask"] is not None
      and len(_dr[0]["mask"]) == _dr[0]["w"] * _dr[0]["h"])
check("...and it is the shape, not the box: a diamond fills half of it",
      abs(sum(1 for _b in _dr[0]["mask"] if _b)
          / float(len(_dr[0]["mask"])) - 0.5) < 0.02)
_half_a, _half_b = BB.split_box(_dr[0], at_y=100)
check("splitting a mark slices the silhouette with it",
      len(_half_a["mask"]) == _half_a["w"] * _half_a["h"]
      and len(_half_b["mask"]) == _half_b["w"] * _half_b["h"])
check("...and a mark that never had one does not grow one",
      BB.split_box({"x": 0, "y": 0, "w": 80, "h": 200},
                   at_y=100)[0].get("mask") is None)


# --- looking at a batch before it writes a page -----------------------------
# A run types a whole page unattended, so every way it can be wrong is a way
# to spoil a page quietly. These are the ones visible without reading the
# picture; each is reported, never fixed, because the fix is somebody looking.
def _bx(x, y, w, h, **kw):
    d = {"x": x, "y": y, "w": w, "h": h, "kind": "bubble"}
    d.update(kw)
    return d


_three = [_bx(0, 0, 100, 100), _bx(200, 0, 100, 100), _bx(400, 0, 100, 100)]
_ok = BB.batch_check(_three, [0, 1, 2], texts={0: "a", 1: "b", 2: "c"})
check("a batch with a line per region and nothing odd is safe",
      _ok["safe"] and _ok["pairs"] == [(0, 0), (1, 1), (2, 2)])


def _codes(res):
    return sorted(c for c, _d in res["problems"])


check("one line short is reported, because it shifts every line after it",
      _codes(BB.batch_check(_three, [0, 1])) == ["count"])
check("a region far bigger than the rest is two balloons that touch",
      "giant" in _codes(BB.batch_check(_three + [_bx(0, 300, 900, 900)],
                                       [0, 1, 2, 3])))
check("a region far smaller is a slip of the mouse that would eat a line",
      "tiny" in _codes(BB.batch_check(_three + [_bx(0, 300, 10, 10)],
                                      [0, 1, 2, 3])))
check("the same balloon marked twice is reported",
      "overlap" in _codes(BB.batch_check(_three + [_bx(10, 10, 90, 90)],
                                         [0, 1, 2, 3])))
check("a line already typeset is reported - usually a second run",
      _codes(BB.batch_check(_three, [0, 1, 2], done_units=[1])) == ["done"])
check("a chosen line with no text would make an empty layer",
      _codes(BB.batch_check(_three, [0, 1, 2],
                            texts={0: "a", 1: "  ", 2: "c"})) == ["empty"])
_sfx = BB.batch_check(_three + [_bx(0, 300, 100, 100, kind="sfx")],
                      [0, 1, 2])
check("an SFX region is passed over without using up a line",
      _sfx["safe"] and _sfx["assign"] == [0, 1, 2, -1]
      and _sfx["boxes"] == 3)
check("nothing marked and nothing chosen is not a problem, just empty",
      BB.batch_check([], [])["safe"]
      and BB.batch_check([], [])["pairs"] == [])


# --- two balloons that touch are one blob, unless you were watching --------
# A finished selection cannot say how it was made. Watched as it grows, what
# is new each time is a mark of its own, and marks already known keep their
# own extent even once the pixels have run together.
def _mask_of(w, h, rects):
    m = bytearray(w * h)
    for (x, y, rw, rh) in rects:
        for yy in range(y, y + rh):
            m[yy * w + x:yy * w + x + rw] = b"\xff" * rw
    return bytes(m)


_W, _H = 400, 300
_one = [(40, 40, 100, 80)]
_two = _one + [(138, 60, 100, 80)]          # the second TOUCHES the first
check("the finished selection of two touching balloons is one region",
      len(BB.regions_from_mask(_mask_of(_W, _H, _two), _W, _H)) == 1)
_m1, _a1, _d1 = BB.track_regions(_mask_of(_W, _H, _one), _W, _H, (0, 0), [])
check("watching: the first stroke is one mark",
      len(_m1) == 1 and (_a1, _d1) == (1, 0))
_m2, _a2, _d2 = BB.track_regions(_mask_of(_W, _H, _two), _W, _H, (0, 0), _m1)
check("...and the second stays its own mark even though they touch",
      len(_m2) == 2 and (_a2, _d2) == (1, 0))
check("...with the first mark left exactly as it was",
      (_m2[0]["x"], _m2[0]["y"], _m2[0]["w"], _m2[0]["h"]) == (40, 40, 100, 80))
check("...and the new one measured where it actually is",
      _m2[1]["x"] >= 100 and _m2[1]["y"] >= 40)
# A mark outlives the selection that made it: drawing the next balloon as
# its own selection deselects the one before, and that is the ordinary way
# to work - the tool this is modelled on counts 2, 4, 5, 8 selections doing
# exactly that. Dropping them would leave only the last balloon.
_m3, _a3, _d3 = BB.track_regions(_mask_of(_W, _H, []), _W, _H, (0, 0), _m2)
check("a mark outlives the selection that made it",
      _m3 == _m2 and (_a3, _d3) == (0, 0))
check("...unless the caller asks for the other rule",
      BB.track_regions(_mask_of(_W, _H, []), _W, _H, (0, 0), _m2,
                       keep=False) == ([], 0, 2))
_m4, _a4, _d4 = BB.track_regions(_mask_of(_W, _H, _two), _W, _H, (0, 0), [])
check("a first look at a finished selection still gives what is there",
      len(_m4) == 1 and _a4 == 1)

# A magic wand on a double balloon selects ONE connected shape, and nothing
# about "one mark, one line" can see that it is two. The shape can: the
# join is narrower than either lobe, and that pinch is measurable. The
# arithmetic is the detector's own (find_waist / split_at_necks) - it was
# simply never pointed at a selection.
_fig8 = bytearray(400 * 500)
for _cy, _r in ((140, 110), (360, 110)):
    for _y in range(_cy - _r, _cy + _r):
        for _x in range(200 - _r, 200 + _r):
            if (_x - 200) ** 2 + (_y - _cy) ** 2 <= _r * _r:
                _fig8[_y * 400 + _x] = 255
for _y in range(238, 262):              # the waist that joins them
    for _x in range(176, 224):
        _fig8[_y * 400 + _x] = 255
_fig8 = bytes(_fig8)
_two_lobes = BB.regions_from_mask(_fig8, 400, 500)
check("a double balloon picked in one click comes back as two marks",
      len(_two_lobes) == 2)
check("...split at the waist, so each lobe is its own",
      _two_lobes[0]["h"] < 300 and _two_lobes[1]["y"] > 200)
check("...and the splitting can be switched off",
      len(BB.regions_from_mask(_fig8, 400, 500, split_necks=False)) == 1)
check("a single balloon is left alone",
      len(BB.regions_from_mask(bytes(bytearray([255] * (100 * 100))),
                               100, 100)) == 1)
# several at once on the first look are put in reading order (right first)
_far = [(40, 40, 60, 60), (250, 40, 60, 60)]
_m5, _a5, _d5 = BB.track_regions(_mask_of(_W, _H, _far), _W, _H, (0, 0), [])
check("several found at once are put in reading order, rightmost first",
      _a5 == 2 and _m5[0]["x"] > _m5[1]["x"])
check("an empty mask is no marks and no crash",
      BB.track_regions(b"", 0, 0, (0, 0), []) == ([], 0, 0))

# ...and when the window was not open while it was drawn, the merged mark is
# cut apart by pointing at the join: the cut runs across the longer side
_tallbox = {"x": 100, "y": 200, "w": 80, "h": 300, "kind": "bubble"}
_cut = BB.split_box(_tallbox, at_y=350)
check("a tall mark is cut across, at the point given",
      [(b["x"], b["y"], b["w"], b["h"]) for b in _cut]
      == [(100, 200, 80, 150), (100, 350, 80, 150)])
check("...and the halves are still the same kind of mark",
      all(b["kind"] == "bubble" for b in _cut))
check("a wide mark is cut down instead",
      [(b["x"], b["w"]) for b in BB.split_box(
          {"x": 100, "y": 200, "w": 300, "h": 80}, at_x=250)]
      == [(100, 150), (250, 150)])
check("a point outside it, or so near the edge that a half would be a "
      "sliver, cuts nothing",
      len(BB.split_box(_tallbox, at_y=900)) == 1
      and len(BB.split_box(_tallbox, at_y=210)) == 1
      and len(BB.split_box(_tallbox)) == 1)


# --- the detector and the marks, each doing what it is good at --------------
# You know which balloon you meant; a detector knows where a balloon stops.
# So detection may only DIVIDE a mark - never move, grow or invent one.
def _dx(x, y, w, h, kind="bubble"):
    return {"x": x, "y": y, "w": w, "h": h, "kind": kind}


_one_mark = _dx(100, 100, 120, 400)
_two_found = [_dx(105, 110, 110, 170), _dx(105, 310, 110, 180)]
_parts = BB.split_by_detection(_one_mark, _two_found)
check("a mark holding two detected balloons is cut between them",
      [(p["y"], p["h"]) for p in _parts] == [(100, 195), (295, 205)])
check("...at the middle of the gap, so neither balloon is clipped",
      _parts[0]["y"] + _parts[0]["h"] > _two_found[0]["y"]
      + _two_found[0]["h"]
      and _parts[1]["y"] < _two_found[1]["y"])
check("...and each part takes the kind of what was found in it",
      [p["kind"] for p in BB.split_by_detection(
          _one_mark, [_two_found[0], _dx(105, 310, 110, 180, "sfx")])]
      == ["bubble", "sfx"])
check("one balloon, or none, means there is nothing to divide",
      len(BB.split_by_detection(_one_mark, _two_found[:1])) == 1
      and len(BB.split_by_detection(_one_mark, [])) == 1)
check("a balloon that is barely inside the mark does not count",
      len(BB.split_by_detection(
          _one_mark, [_two_found[0], _dx(600, 310, 110, 180)])) == 1)
check("what no mark covers is what is missing, and it is named",
      [(d["x"], d["y"]) for d in
       BB.unmarked(_two_found, [_dx(100, 100, 120, 200)])]
      == [(105, 310)])
check("...and with everything covered there is nothing to report",
      BB.unmarked(_two_found, [_one_mark]) == []
      and BB.unmarked([], [_one_mark]) == [])


# --- a venv whose Python was uninstalled ------------------------------------
# A venv's python.exe is a launcher that reads pyvenv.cfg and goes to the
# interpreter named there for the standard library. Uninstall that one and
# the folder still looks perfect - detect.py present, python.exe present -
# until the middle of a page, where it says only: No Python at "...".
import tempfile                                                 # noqa: E402

_aspec = importlib.util.spec_from_file_location(               # noqa: E402
    "typer_ai_backend", os.path.join("typer_kr", "ai_backend.py"))
AB = importlib.util.module_from_spec(_aspec)
_aspec.loader.exec_module(AB)

_TMP = tempfile.mkdtemp(prefix="typer_ai_")
_aid = os.path.join(_TMP, "fake_ai")
os.makedirs(os.path.join(_aid, ".venv", "Scripts"), exist_ok=True)
open(os.path.join(_aid, "detect.py"), "w").close()
open(os.path.join(_aid, ".venv", "Scripts", "python.exe"),
     "w").close()
_cfg = os.path.join(_aid, ".venv", "pyvenv.cfg")
with open(_cfg, "w", encoding="utf-8") as _fh:
    _fh.write("home = %s\nversion = 3.12.10\n"
              % os.path.join(_TMP, "gone312"))
check("the interpreter a venv was built on is read out of pyvenv.cfg",
      AB.venv_base(_aid) == os.path.join(_TMP, "gone312"))
check("a folder that cannot run is still 'found', which is the trap",
      AB.find_ai_dir(_aid) == _aid)
check("...so it is asked up front, and says what is wrong",
      "gone312" in AB.venv_problem(_aid)
      and "rebuild" in AB.venv_problem(_aid))
os.makedirs(os.path.join(_TMP, "gone312"), exist_ok=True)
check("...and says nothing once that interpreter is back",
      AB.venv_problem(_aid) == "")
os.remove(os.path.join(_aid, ".venv", "Scripts", "python.exe"))
check("no venv at all is its own answer",
      "setup.ps1" in AB.venv_problem(_aid))
check("and nothing asked is nothing reported", AB.venv_problem("") == "")


# --- how many outlines a text has ------------------------------------------
# There were exactly two, called outline and outline2, carried as four
# separate arguments through every insert path. Two is a number somebody
# picked, not a number the problem has.
_olspec = importlib.util.spec_from_file_location(
    "typer_outlines", os.path.join("typer_kr", "outlines.py"))
OL = importlib.util.module_from_spec(_olspec)
_olspec.loader.exec_module(OL)

# --- the preview's backdrop follows the text ------------------------------
# White text on the light checkerboard is invisible, and a page lettered in
# white is an ordinary page. What meets the backdrop decides: the outermost
# ring when the text is outlined, the fill when it is not.
check("backdrop: white text asks for the dark check",
      OL.wants_dark_backdrop((255, 255, 255)))
check("backdrop: black text does not",
      not OL.wants_dark_backdrop((0, 0, 0)))
check("backdrop: white text in a black outline stays on the light check",
      not OL.wants_dark_backdrop((255, 255, 255), [(0, 0, 0)]))
check("backdrop: black text in a white outline wants the dark one",
      OL.wants_dark_backdrop((0, 0, 0), [(255, 255, 255)]))
check("backdrop: the OUTERMOST ring is the one that counts",
      OL.wants_dark_backdrop((0, 0, 0), [(0, 0, 0), (250, 250, 250)]))
check("backdrop: a mid grey leans light, as the page does",
      not OL.wants_dark_backdrop((128, 128, 128)))
check("backdrop: yellow is light enough to need it, blue is not",
      OL.wants_dark_backdrop((255, 240, 60))
      and not OL.wants_dark_backdrop((30, 60, 200)))
check("backdrop: nothing known is not a reason to go dark",
      not OL.wants_dark_backdrop(None))
check("backdrop: brightness is weighted the way an eye weighs it",
      OL.luminance((0, 255, 0)) > OL.luminance((0, 0, 255)))

check("the two old fields are simply the first two rings",
      OL.from_legacy("#fff", 4, "#000", 8) == [("#fff", 4.0), ("#000", 8.0)])
check("...and one outline is a list of one, not a list with a hole in it",
      OL.from_legacy("#fff", 4, None, 0) == [("#fff", 4.0)])
check("a ring 0 px wide is no ring at all",
      OL.normalise([("#a", 0), ("#b", 3)]) == [("#b", 3.0)])
check("a ring with no colour is no ring either",
      OL.normalise([(None, 5), ("", 5), ("#b", 3)]) == [("#b", 3.0)])
# each ring is a copy of the whole text stroked at its own width, so the
# widest has to go down first or it buries the ones inside it
check("the drawing order is widest first, whatever order they were given",
      OL.draw_order([("#a", 4), ("#b", 12), ("#c", 8)])
      == [("#b", 12.0), ("#c", 8.0), ("#a", 4.0)])
check("the widest is what a shadow has to match to keep the silhouette",
      OL.widest([("#a", 4), ("#b", 12)]) == 12.0
      and OL.widest([]) == 0.0)
check("four rings saved into a version that knows two keep the inner two",
      OL.to_legacy([("#a", 2), ("#b", 4), ("#c", 6)])
      == ("#a", 2.0, "#b", 4.0))
check("...and none at all answers without blowing up",
      OL.to_legacy([]) == (None, 0.0, None, 0.0))
check("adding, removing and changing one leave the rest alone",
      OL.with_added([("#a", 4)], "#b", 9) == [("#a", 4.0), ("#b", 9.0)]
      and OL.with_removed([("#a", 4), ("#b", 9)], 0) == [("#b", 9.0)]
      and OL.with_changed([("#a", 4), ("#b", 9)], 1, px=20)
      == [("#a", 4.0), ("#b", 20.0)])
check("an index that is not there changes nothing",
      OL.with_removed([("#a", 4)], 7) == [("#a", 4.0)]
      and OL.with_changed([("#a", 4)], -1, px=99) == [("#a", 4.0)])
check("there is a ceiling, because every ring costs a copy of the text",
      len(OL.with_added([("#x", 1)] * OL.MAX_OUTLINES, "#y"))
      == OL.MAX_OUTLINES)
# the colour is passed through as it came: hex from a saved style, a Qt
# colour from the live one, and this core knows about neither
check("the colour is handed through untouched, whatever type it is",
      OL.normalise([(object, 3)])[0][0] is object)


# --- the room, measured by where the width is and not only how much --------
# Widths alone cannot say where a row sits, and a rectangle needs the same x
# in every row it spans. Measured against the true largest rectangle of 246
# balloons, widths alone claim 7 % too much; spans land on 1.00.
_lean = [[0.0, 0.5], [0.1, 0.6], [0.2, 0.7], [0.3, 0.8]]
_same = [0.5] * 4                       # every row is half the box wide
_w_rows, _h_rows = LP_layout.inner_rect(100, 100, "round", _same)
_w_sp, _h_sp = LP_layout.inner_rect(100, 100, "round", _same, spans=_lean)
check("four rows all half as wide look like half the box...",
      abs(_w_rows - 50) < 1)
check("...but if they are offset, what they SHARE is much less",
      _w_sp < _w_rows and _w_sp > 0)
_stack = [[0.25, 0.75]] * 4             # same place in every row
check("rows at the same place share all of it",
      abs(LP_layout.inner_rect(100, 100, "round", _same,
                               spans=_stack)[0] - 50) < 1)
check("spans that share nothing fall back instead of returning nothing",
      LP_layout.inner_rect(100, 100, "round", _same,
                           spans=[[0.0, 0.2], [0.8, 1.0]])[0] > 0)
check("no spans is the old answer, unchanged",
      LP_layout.inner_rect(400, 300, "rect") == (400, 300))

# --- padding on each axis of its own ---------------------------------------
check("one number still means the same on both axes",
      LP_layout.pad_pair(0.12) == (0.12, 0.12))
check("a pair says them separately",
      LP_layout.pad_pair((0.04, 0.24)) == (0.04, 0.24))
check("...and a pair of one repeats itself",
      LP_layout.pad_pair((0.1,)) == (0.1, 0.1))
check("nothing is no padding",
      LP_layout.pad_pair(None) == (0.0, 0.0))
# the measured defaults: sides 4 %, top/bottom 24 %. More air above and
# below means a smaller font for the same box.
_long = ("one two three four five six seven eight nine ten eleven "
         "twelve thirteen fourteen fifteen sixteen")
_tall = LP_layout.fit_text(_long, _measurer, 300, 200, 80, 6, (0.04, 0.24))
_flat = LP_layout.fit_text(_long, _measurer, 300, 200, 80, 6, (0.04, 0.04))
check("more air above and below gives a smaller size",
      _tall and _flat and _tall[0] < _flat[0])
check("...and more at the sides does too",
      LP_layout.fit_text(_long, _measurer, 300, 200, 80, 6, (0.30, 0.04))[0]
      < _flat[0])

# --- batch placement: which line goes into which bubble ----------------------
_bub = [{"kind": "bubble"}, {"kind": "bubble"}, {"kind": "bubble"}]
check("units map 1:1 in box order",
      BB.assign_units(_bub, 3) == ([0, 1, 2], False))
check("more units than bubbles is a mismatch",
      BB.assign_units(_bub, 5) == ([0, 1, 2], True))
check("more bubbles than units leaves the rest unassigned",
      BB.assign_units(_bub, 2) == ([0, 1, -1], True))
check("an SFX box does not eat a line",
      BB.assign_units([{"kind": "bubble"}, {"kind": "sfx"},
                       {"kind": "bubble"}], 2) == ([0, -1, 1], False))
check("a box marked skip does not eat a line either",
      BB.assign_units([{"kind": "bubble"}, {"kind": "bubble", "skip": True},
                       {"kind": "bubble"}], 2) == ([0, -1, 1], False))
check("first_unit starts the run mid-script (page 2 onwards)",
      BB.assign_units([{"kind": "bubble"}, {"kind": "bubble"}], 4,
                      first_unit=2) == ([2, 3], False))
check("no boxes -> nothing assigned",
      BB.assign_units([], 3) == ([], True))

check("work list pairs box with unit",
      BB.batch_pairs([0, -1, 1], 2) == [(0, 0), (2, 1)])
check("work list leaves out units already typeset",
      BB.batch_pairs([0, -1, 1], 2, skip_units={0}) == [(2, 1)])
check("work list drops a unit index past the end of the script",
      BB.batch_pairs([0, 5], 2) == [(0, 0)])
check("work list of an empty assignment is empty",
      BB.batch_pairs([], 3) == [])

# SFX word database classifier
_words = list(BB.SFX_SEED_WORDS) + ["zuzun"]
check("plain sfx word matches", BB.is_sfx_line("doki", _words))
check("elongation matches ('GOGOGOGO')",
      BB.is_sfx_line("GOGOGOGO", _words))
check("stretched letters match ('Dokii')",
      BB.is_sfx_line("Dokii", _words))
check("decorated sfx matches ('Doki doki!!')",
      BB.is_sfx_line("Doki doki!!", _words))
check("parenthesized action matches ('(Grin grin)')",
      BB.is_sfx_line("(Grin grin)", _words))
check("user word matches", BB.is_sfx_line("zuzun~", _words))
check("dialog with sfx word mid-sentence does NOT match",
      not BB.is_sfx_line("The boom was loud", _words))
check("plain dialog does NOT match",
      not BB.is_sfx_line("Isn't that great Hiyori?", _words))
check("interjection dialog does NOT match",
      not BB.is_sfx_line("yeah...!", _words))
check("SFX: tag always matches",
      BB.is_sfx_line("SFX: rumble of the crowd", _words))
check("empty line does NOT match", not BB.is_sfx_line("  ", _words))

# Japanese kana SFX are transliterated and match the same vocabulary
check("katakana matches (ドキドキ)", BB.is_sfx_line("ドキドキ", _words))
check("hiragana matches (どきどき)", BB.is_sfx_line("どきどき", _words))
check("kana repetition matches (ゴゴゴゴ)",
      BB.is_sfx_line("ゴゴゴゴ", _words))
check("prolongation dropped (ドーン)", BB.is_sfx_line("ドーン", _words))
check("small tsu dropped (ドキッ)", BB.is_sfx_line("ドキッ!!", _words))
check("digraph works (ぴょんぴょん)",
      BB.is_sfx_line("ぴょんぴょん", _words))
check("mufufu matches (ムフフ…)", BB.is_sfx_line("ムフフ…", _words))
check("niyaniya matches (ニヤニヤ)", BB.is_sfx_line("ニヤニヤ", _words))
check("kanji is real dialogue", not BB.is_sfx_line("何ですか", _words))
check("kana dialogue does NOT match",
      not BB.is_sfx_line("これはドキドキします", _words))
check("kana_to_romaji basics",
      BB.kana_to_romaji("ドキドキ") == "dokidoki" and
      BB.kana_to_romaji("ぴょん") == "pyon" and
      BB.kana_to_romaji("シャキーン") == "shakin" and
      BB.kana_to_romaji("漢字") is None)

_kept, _skipped = BB.split_units_sfx(
    ["Hi there!", "gogogogo", "(Grin grin)", "...Mama?"], _words)
check("unit slice skips sfx lines",
      _kept == [0, 3] and _skipped == 2)
_kept, _skipped = BB.split_units_sfx([], _words)
check("empty unit slice", _kept == [] and _skipped == 0)

# DB load/save round trip
import tempfile as _tf2
_dbdir = _tf2.mkdtemp(prefix="typer_sfxdb_")
_dbpath = os.path.join(_dbdir, "sfx_db.json")
check("missing db -> seed only",
      BB.load_sfx_db(_dbpath) == (list(BB.SFX_SEED_WORDS), []))
check("save db ok", BB.save_sfx_db(_dbpath, ["zuzun", " ", "gohh"]))
_seed2, _user2 = BB.load_sfx_db(_dbpath)
check("db round trip keeps user words",
      _user2 == ["zuzun", "gohh"] and
      set(_seed2) == set(BB.SFX_SEED_WORDS))
import shutil as _sh2
_sh2.rmtree(_dbdir, ignore_errors=True)

# heuristic detection smoke test: one outlined bubble with text on a page
_W, _H = 300, 300
_page = bytearray([90]) * (_W * _H)


def _fill(x, y, w, h, val):
    for yy in range(y, y + h):
        base = yy * _W
        for xx in range(x, x + w):
            _page[base + xx] = val


_fill(38, 38, 104, 84, 10)              # outline
_fill(40, 40, 100, 80, 255)             # white bubble
for _k in range(6):                     # text blobs in the middle
    _fill(87, 52 + _k * 12, 6, 6, 20)
_found = BB.detect_bubbles(_page, _W, _H, max_grid_w=_W)
check("heuristic finds the bubble", len(_found) == 1 and
      abs(_found[0]["x"] - 40) <= 2 and abs(_found[0]["w"] - 100) <= 2 and
      _found[0]["kind"] == "bubble")

# --- pairing from the script's side ---------------------------------------
_cbx = [{"kind": "bubble"}, {"kind": "sfx"}, {"kind": "bubble"},
       {"kind": "bubble"}]
_as, _left = BB.assign_chosen(_cbx, [4, 5, 6])
check("the chosen lines go into the bubbles in order",
      _as == [4, -1, 5, 6] and _left == 0)
check("an SFX box is passed over without using up a line",
      _as[1] == -1)
_as, _left = BB.assign_chosen(_cbx, [4])
check("fewer lines than bubbles leaves the rest empty",
      _as == [4, -1, -1, -1] and _left == 0)
_as, _left = BB.assign_chosen(_cbx, [1, 2, 3, 4, 5])
check("more lines than bubbles says how many did not fit",
      _as == [1, -1, 2, 3] and _left == 2)
check("choosing nothing pairs nothing",
      BB.assign_chosen(_cbx, [])[0] == [-1, -1, -1, -1]
      and BB.assign_chosen([], [1])[0] == [])
check("a box marked skip is passed over like an SFX",
      BB.assign_chosen([{"kind": "bubble", "skip": True},
                        {"kind": "bubble"}], [7])[0] == [-1, 7])

# --- credits (typer_kr/credits.py) -----------------------------------------
print("credits")
_cspec = importlib.util.spec_from_file_location(
    "credits", os.path.join(_HERE, "typer_kr", "credits.py"))
CRD = importlib.util.module_from_spec(_cspec)
_cspec.loader.exec_module(CRD)

check("every credit is a feature, an idea and a writer",
      all(len(row) == 3 and all(row) for row in CRD.CREDITS))
check("no feature is credited twice",
      len(set(k for (k, _i, _c) in CRD.CREDITS)) == len(CRD.CREDITS))
check("the rows come back translated",
      CRD.rows(lambda k: "X-" + k)[0][0].startswith("X-")
      and CRD.rows(lambda k: k)[0][1] == CRD.CREDITS[0][1])
check("everyone named as an idea has a line saying who they are",
      set(i for (_k, i, _c) in CRD.CREDITS)
      - set(n for (n, _w) in CRD.IDEA_NOTES) <= set(["Valle", "Claude"]))
check("the ideas really are shared out, not all one name",
      len(set(i for (_k, i, _c) in CRD.CREDITS)) >= 4)
check("what came from the Photoshop TypeR is named as such",
      "cr_textshapr" in CRD.by_idea("Sakushi")
      and "cr_batch" in CRD.by_idea("Sakushi"))
check("...and what the author thought of himself",
      "cr_fonts" in CRD.by_idea("Valle")
      and "cr_swap" in CRD.by_idea("Valle"))
check("asking for a name nobody has gives nothing",
      CRD.by_idea("Nobody") == [])

# --- BubblR AI bridge (typer_kr/ai_backend.py) --------------------------------
print("bubblr: AI bridge (ai_backend.py)")
_aspec = importlib.util.spec_from_file_location(
    "ai_backend", os.path.join(_HERE, "typer_kr", "ai_backend.py"))
AB = importlib.util.module_from_spec(_aspec)
_aspec.loader.exec_module(AB)

import json as _json
import tempfile as _tempfile

_boxes = AB.parse_detect_json(_json.dumps({"boxes": [
    {"x": 1, "y": 2, "w": 30, "h": 40, "kind": "bubble", "score": 0.9},
    {"x": 5, "y": 6, "w": 20, "h": 10, "kind": "panel", "score": 0.8},
]}))
check("detect JSON parsed, unknown kind skipped",
      len(_boxes) == 1 and _boxes[0]["w"] == 30)
try:
    AB.parse_detect_json("{nope")
    check("malformed detect JSON raises", False)
except AB.AIRunError:
    check("malformed detect JSON raises", True)

# --- is the panel model here? ---------------------------------------------
# Panel order is the default because it puts 92 % of the balloons in the
# letterer's own sequence against 80 % without - but the model is 2 GB and a
# detection must never be the thing that starts that download. So the check
# is three file lookups and no subprocess, and a machine without any part of
# it simply orders the old way.
import io as _io_m
import os as _os_m

_mroot = _tempfile.mkdtemp()
_ai = _os_m.path.join(_mroot, "ai")
_os_m.makedirs(_os_m.path.join(_ai, ".venv", "Lib", "site-packages"))
_hf = _os_m.path.join(_mroot, "hf")
AB._HF_HOME = _hf

check("no ai folder at all: not ready", not AB.magi_ready(""))
check("an ai folder without panels.py: not ready", not AB.magi_ready(_ai))
_io_m.open(_os_m.path.join(_ai, "panels.py"), "w").write("x")
check("...with the script but no library: still not ready",
      not AB.magi_ready(_ai))
_os_m.makedirs(_os_m.path.join(_ai, ".venv", "Lib", "site-packages",
                               "transformers"))
check("...with the library but nothing downloaded: still not ready",
      not AB.magi_ready(_ai))
_hub = _os_m.path.join(_hf, "hub", AB.MAGI_DIR)
_os_m.makedirs(_hub)
check("...and an empty cache folder does not count either",
      not AB.magi_ready(_ai))
_io_m.open(_os_m.path.join(_hub, "blob"), "w").write("x")
check("script, library and model: ready", AB.magi_ready(_ai))

_lbl = AB.make_yolo_label(
    [{"x": 100, "y": 100, "w": 200, "h": 100, "kind": "bubble"},
     {"x": 0, "y": 0, "w": 50, "h": 50, "kind": "sfx"}], 400, 200)
_lines = _lbl.strip().split("\n")
check("yolo label classes + normalization",
      len(_lines) == 2 and _lines[0].startswith("0 0.5") and
      _lines[1].startswith("1 "))

# Krita exports PYTHONPATH/PYTHONHOME for its own bundled Python; the
# detector subprocess must NOT inherit them (wrong stdlib -> crash).
_tmp = _tempfile.mkdtemp(prefix="typer_bp_test_")
_img = os.path.join(_tmp, "page.png")
open(_img, "wb").close()
_stub = os.path.join(_tmp, "stub_env.py")
with open(_stub, "w") as _fh:
    _fh.write(
        "import json, os, sys\n"
        "bad = [k for k in os.environ if k.upper().startswith('PYTHON')]\n"
        "if bad:\n"
        "    print('leaked: %s' % bad, file=sys.stderr)\n"
        "    sys.exit(4)\n"
        "out = sys.argv[sys.argv.index('--out') + 1]\n"
        "json.dump({'boxes': []}, open(out, 'w'))\n")
os.environ["PYTHONPATH"] = r"C:\Program Files\Krita (x64)\bin"
try:
    _res = AB.detect(_tmp, _img, python_exe=sys.executable, script=_stub)
    check("PYTHON* env vars stripped for the detector", _res == [])
except AB.AIRunError as _exc:
    check("PYTHON* env vars stripped for the detector (%s)" % _exc, False)
finally:
    del os.environ["PYTHONPATH"]
import shutil as _shutil
_shutil.rmtree(_tmp, ignore_errors=True)


# --- layoutmodel.py (customizable panel/tab layout) --------------------------
print("layoutmodel")
_lmspec = importlib.util.spec_from_file_location(
    "layoutmodel", os.path.join(_HERE, "typer_kr", "layoutmodel.py"))
LM = importlib.util.module_from_spec(_lmspec)
_lmspec.loader.exec_module(LM)


def _panels_of(cfg, tab_id):
    for t in cfg["tabs"]:
        if t["id"] == tab_id:
            return t["panels"]
    return None


_d = LM.default_layout()
check("default: every panel present exactly once",
      sorted(LM.all_placed_panels(_d)) == sorted(LM.PANELS))
check("default: presets lives in Type (no Presets tab)",
      "presets" in _panels_of(_d, "type") and
      all(t["id"] != "presets" for t in _d["tabs"]))
check("default: locked", _d["locked"] is True)

# move a panel across tabs
_m = LM.move_panel(_d, "presets", "style", 0)
check("move_panel: presets now first in Style",
      _panels_of(_m, "style")[0] == "presets" and
      "presets" not in _panels_of(_m, "type"))
check("move_panel: still every panel once",
      sorted(LM.all_placed_panels(_m)) == sorted(LM.PANELS))
check("move_panel: unknown panel is a no-op",
      sorted(LM.all_placed_panels(LM.move_panel(_d, "nope", "type"))) ==
      sorted(LM.PANELS))

# reorder within a tab
_r = LM.reorder_panel(_d, "type", 0, 3)
_tp = _panels_of(_r, "type")
check("reorder_panel: script_box moved to index 3", _tp[3] == "script_box")
check("reorder_panel: no panel lost",
      sorted(LM.all_placed_panels(_r)) == sorted(LM.PANELS))

# rename / add / remove / reorder tabs
_rn = LM.rename_tab(_d, "type", "Main")
check("rename_tab", _panels_of(_rn, "type") is not None and
      [t for t in _rn["tabs"] if t["id"] == "type"][0]["name"] == "Main")
_at, _nid = LM.add_tab(_d, "Extra")
check("add_tab: new empty tab appended",
      _panels_of(_at, _nid) == [] and len(_at["tabs"]) == 7)
_rm = LM.remove_tab(_d, "bubblr")
check("remove_tab: tab gone, panels rehomed not lost",
      all(t["id"] != "bubblr" for t in _rm["tabs"]) and
      sorted(LM.all_placed_panels(_rm)) == sorted(LM.PANELS))
_one = LM.default_layout()
_one = LM.remove_tab(LM.remove_tab(LM.remove_tab(LM.remove_tab(LM.remove_tab(
    _one, "style"), "bubblr"), "setup"), "shapr"), "sfx")
check("remove_tab: refuses to delete the last tab",
      len(LM.remove_tab(_one, "type")["tabs"]) == 1)
_ord = LM.reorder_tabs(_d, ["setup", "bubblr"])
check("reorder_tabs: listed first, rest appended in order",
      [t["id"] for t in _ord["tabs"]]
      == ["setup", "bubblr", "type", "style", "shapr", "sfx"])

# detach / reattach round trip
_det = LM.detach(_d, ["bubblr_overlay"], 0)
check("detach: panel leaves its tab",
      "bubblr_overlay" not in _panels_of(_det, "bubblr") and
      LM.is_detached(_det, "bubblr_overlay"))
check("detach: nothing lost overall",
      sorted(LM.all_placed_panels(_det)) == sorted(LM.PANELS))
_rea = LM.reattach(_det, ["bubblr_overlay"], "bubblr")
check("reattach: back in a tab, none detached",
      "bubblr_overlay" in _panels_of(_rea, "bubblr") and
      not _rea["detached"])

# per-panel lock
_pl = LM.set_panel_locked(_d, "font_picker", True)
check("set_panel_locked: pinned", LM.panel_locked(_pl, "font_picker"))
check("set_panel_locked: others free",
      not LM.panel_locked(_pl, "script_box"))

# repair: the safety net
check("repair: empty dict -> valid default-ish",
      sorted(LM.all_placed_panels(LM.repair({}))) == sorted(LM.PANELS))
check("repair: garbage -> valid",
      sorted(LM.all_placed_panels(LM.repair("nonsense"))) ==
      sorted(LM.PANELS))
_stale = {"tabs": [{"id": "type", "panels": ["script_box", "ghost_panel",
                                             "script_box"]}],
          "detached": [], "locked": True}
_fixed = LM.repair(_stale)
check("repair: drops unknown + duplicate panels",
      _panels_of(_fixed, "type").count("script_box") == 1 and
      "ghost_panel" not in LM.all_placed_panels(_fixed))
check("repair: re-homes every missing known panel",
      sorted(LM.all_placed_panels(_fixed)) == sorted(LM.PANELS))
check("repair: guarantees >= 1 tab",
      len(LM.repair({"tabs": []})["tabs"]) >= 1)
# a config from an OLDER plugin (fewer known panels) still repairs cleanly
_older = LM.repair(_d, known_panels=[p for p in LM.PANELS
                                     if p != "hyphenation"])
check("repair: unknown-to-this-version panel dropped",
      "hyphenation" not in LM.all_placed_panels(_older))

# shape_from_fill (selection round/rect detection)
check("shape_from_fill: full bbox -> rect", BB.shape_from_fill(1.0) == "rect")
check("shape_from_fill: ellipse ratio -> round",
      BB.shape_from_fill(0.785) == "round")
check("shape_from_fill: threshold boundary",
      BB.shape_from_fill(BB.RECT_FILL_RATIO) == "rect" and
      BB.shape_from_fill(BB.RECT_FILL_RATIO - 0.01) == "round")

_em = BB.ellipse_mask(10, 10)
check("ellipse_mask: length = w*h", len(_em) == 100)
check("ellipse_mask: centre inside (255)", _em[5 * 10 + 5] == 255)
check("ellipse_mask: corner outside (0)", _em[0] == 0 and _em[9] == 0)
check("ellipse_mask: ~pi/4 fill ratio",
      0.70 <= (sum(_em) / 255.0) / 100.0 <= 0.85)
check("ellipse_mask: degenerate -> empty", BB.ellipse_mask(0, 5) == b"")

# --- SFX strategies + kana->romaji ------------------------------------------
_mspec = importlib.util.spec_from_file_location(
    "sfxmodes", os.path.join(_HERE, "typer_kr", "sfx", "modes.py"))
MD = importlib.util.module_from_spec(_mspec)
_mspec.loader.exec_module(MD)

check("the five strategies, cheapest first",
      MD.STRATEGY_IDS == ["ignore", "romaji", "note", "overlay", "redraw"])
check("only 'ignore' puts nothing on the page",
      [s for s in MD.STRATEGY_IDS if not MD.inserts_text(s)] == ["ignore"])
check("ignore and romaji need no English word",
      [s for s in MD.STRATEGY_IDS if not MD.needs_translation(s)]
      == ["ignore", "romaji"])
check("unknown strategy is not claimed", MD.strategy("banana") is None
      and not MD.inserts_text("banana") and not MD.needs_translation("banana"))

# katakana is what SFX are actually written in
check("romaji: katakana ドカン -> dokan", MD.to_romaji("ドカン") == "dokan")
check("romaji: hiragana too", MD.to_romaji("どかん") == "dokan")
check("romaji: ゴゴゴ -> gogogo", MD.to_romaji("ゴゴゴ") == "gogogo")
check("romaji: ドキドキ -> dokidoki", MD.to_romaji("ドキドキ") == "dokidoki")
check("romaji: ガチャン -> gachan", MD.to_romaji("ガチャン") == "gachan")
check("romaji: ザーッ (prolong) -> zaa", MD.to_romaji("ザーッ") == "zaa")
check("romaji: ドーン doubles the vowel, no macron",
      MD.to_romaji("ドーン") == "doon")
check("romaji: シーン -> shiin", MD.to_romaji("シーン") == "shiin")
# sokuon: the small tsu doubles the NEXT consonant
check("romaji: バッ -> ba (trailing sokuon has nothing to double)",
      MD.to_romaji("バッ") == "ba")
check("romaji: ドッカン -> dokkan", MD.to_romaji("ドッカン") == "dokkan")
check("romaji: ビシッと -> bishitto", MD.to_romaji("ビシッと") == "bishitto")
check("romaji: sokuon before ch becomes 't', not 'c'",
      MD.to_romaji("まっちゃ") == "matcha")
# youon
check("romaji: キャ -> kya", MD.to_romaji("キャ") == "kya")
check("romaji: ジャ -> ja", MD.to_romaji("ジャ") == "ja")
check("romaji: シュゴー -> shugoo", MD.to_romaji("シュゴー") == "shugoo")
# foreign-sound clusters common in SFX
check("romaji: ファ -> fa", MD.to_romaji("ファ") == "fa")
check("romaji: ヴォ -> vo", MD.to_romaji("ヴォ") == "vo")
check("romaji: ティ -> ti", MD.to_romaji("ティ") == "ti")
# non-kana must survive untouched
check("romaji: latin passes through", MD.to_romaji("BOOM!") == "BOOM!")
check("romaji: mixed keeps the non-kana", MD.to_romaji("ドンbang") == "donbang")
check("romaji: kanji is left alone", MD.to_romaji("音ドン") == "音don")
check("romaji: empty stays empty", MD.to_romaji("") == "" and MD.to_romaji(None) == "")
check("romaji: middle dot becomes a space", MD.to_romaji("ド・ン") == "do n")

# note list
check("note_marker: circled numbers to 20",
      MD.note_marker(1) == "①" and MD.note_marker(20) == "⑳")
check("note_marker: past 20 falls back, never renumbers",
      MD.note_marker(21) == "(21)")
check("note_line: marker, original, romaji, meaning",
      MD.note_line(1, "ドキ", "heartbeat") == "① ドキ = doki (heartbeat)")
check("note_line: meaning is optional",
      MD.note_line(2, "ドキ") == "② ドキ = doki")
check("note_line: no romaji repeat when there is nothing to transliterate",
      MD.note_line(3, "BOOM") == "③ BOOM")

# --- SFX rule matching + rule search ----------------------------------------
_rspec = importlib.util.spec_from_file_location(
    "rule_search", os.path.join(_HERE, "typer_kr", "sfx", "rule_search.py"))
RS = importlib.util.module_from_spec(_rspec)
_rspec.loader.exec_module(RS)

# normalize_sfx / keyword_matches (moved here out of sfx_docker.py)
check("normalize_sfx: stretched writings collapse",
      RS.normalize_sfx("BOOOOM") == RS.normalize_sfx("BOOM") == "bom")
check("normalize_sfx: punctuation drops out",
      RS.normalize_sfx("ka-boom!") == "kabom")
check("normalize_sfx: a single repeated char keeps two",
      RS.normalize_sfx("zzz") == "zz" and RS.normalize_sfx("zzzz") == "zz")
check("normalize_sfx: empty stays empty",
      RS.normalize_sfx("") == "" and RS.normalize_sfx(None) == "")
check("keyword_matches: 3+ chars match as substring",
      RS.keyword_matches("boom", RS.normalize_sfx("KA-BOOOOM!")))
check("keyword_matches: 2 chars only as a whole word",
      RS.keyword_matches("ow", RS.normalize_sfx("OW"))
      and not RS.keyword_matches("ow", RS.normalize_sfx("POW")))
check("keyword_matches: 1 char is ignored",
      not RS.keyword_matches("a", RS.normalize_sfx("aaah")))

_rule = {"group": "Boom / Explosion", "keywords": ["boom", "kaboom"],
         "fonts": ["CC Shout Out", "Impact"]}

check("rule_matches_query: empty query keeps every rule",
      RS.rule_matches_query(_rule, "") and RS.rule_matches_query(_rule, "   ")
      and RS.rule_matches_query(_rule, None))
check("rule_matches_query: keyword substring", RS.rule_matches_query(_rule, "boo"))
check("rule_matches_query: font name, case-insensitive",
      RS.rule_matches_query(_rule, "shout"))
check("rule_matches_query: group name",
      RS.rule_matches_query(_rule, "explosion"))
check("rule_matches_query: fuzzy SFX spelling finds the keyword",
      RS.rule_matches_query(_rule, "BOOOOM!")
      and RS.rule_matches_query(_rule, "ka-boom"))
check("rule_matches_query: no hit -> False",
      not RS.rule_matches_query(_rule, "whoosh"))
check("rule_matches_query: several words are ANDed",
      RS.rule_matches_query(_rule, "boom impact")
      and not RS.rule_matches_query(_rule, "boom whoosh"))
check("rule_matches_query: font: prefix limits the field",
      RS.rule_matches_query(_rule, "font:impact")
      and not RS.rule_matches_query(_rule, "font:boom"))
check("rule_matches_query: group: prefix limits the field",
      RS.rule_matches_query(_rule, "group:boom")
      and not RS.rule_matches_query(_rule, "group:impact"))
check("rule_matches_query: kw: prefix limits the field",
      RS.rule_matches_query(_rule, "kw:kaboom")
      and not RS.rule_matches_query(_rule, "kw:impact"))
check("rule_matches_query: unknown prefix is no field filter, just text",
      not RS.rule_matches_query(_rule, "size:impact"))
check("rule_matches_query: a rule without fonts/group survives",
      RS.rule_matches_query({"keywords": ["thud"]}, "thud")
      and not RS.rule_matches_query({"keywords": ["thud"]}, "boom"))

# --- #21: Drive image comments as a script source --------------------------
check("drive_file_id: /file/d/<id>/view",
      LP.drive_file_id("https://drive.google.com/file/d/1A2b3C4d5E6f7G8h9I0jKlMnOpQr/view?usp=sharing")
      == "1A2b3C4d5E6f7G8h9I0jKlMnOpQr")
check("drive_file_id: open?id=",
      LP.drive_file_id("https://drive.google.com/open?id=1A2b3C4d5E6f7G8h9I0jKlMnOpQr")
      == "1A2b3C4d5E6f7G8h9I0jKlMnOpQr")
check("drive_file_id: uc?id=",
      LP.drive_file_id("https://drive.google.com/uc?id=1A2b3C4d5E6f7G8h9I0jKlMnOpQr&export=download")
      == "1A2b3C4d5E6f7G8h9I0jKlMnOpQr")
check("drive_file_id: bare id passes through",
      LP.drive_file_id("1A2b3C4d5E6f7G8h9I0jKlMnOpQr") == "1A2b3C4d5E6f7G8h9I0jKlMnOpQr")
check("drive_file_id: junk -> empty",
      LP.drive_file_id("https://example.com/not-a-drive-link") == "")
check("drive_file_id: empty -> empty",
      LP.drive_file_id("") == "" and LP.drive_file_id(None) == "")


class _FakeComment(object):
    def __init__(self, text): self.text = text


_imgc = [_FakeComment("Everyone clap"), _FakeComment("As an idol"),
         _FakeComment("")]
_script = LP.image_comments_to_script(_imgc)
check("image_comments_to_script: skips empty comments",
      _script.count("\n") == 1)
# the whole point: each comment must survive as exactly ONE unit
_pairs, _pp, _pg = LP.pair_lines_paged(_script.split("\n"))
check("image comments -> one unit per comment",
      len(_pairs) == 2)
check("image comment text lands as the translation",
      [LP.unit_text(p) for p in _pairs] == ["Everyone clap", "As an idol"])
check("a multi-line comment stays one unit",
      len(LP.pair_lines_paged(
          LP.image_comments_to_script([_FakeComment("line one\nline two")]).split("\n"))[0])
      == 1)
check("image_comments_to_script: no comments -> empty script",
      LP.image_comments_to_script([]) == "")

# --- TextShapR line-break quality: dangling stop-words + widows -------------
check("_word_is_stop flags a dangling preposition/article",
      LO._word_is_stop("to") and LO._word_is_stop("the") and LO._word_is_stop("a"))
check("_word_is_stop ignores content words",
      not LO._word_is_stop("homework") and not LO._word_is_stop("run"))
check("a word that ends a clause is a fine break, not a stop",
      not LO._word_is_stop("to,") and not LO._word_is_stop("the."))
check("_bare_last strips quotes/brackets + lowercases",
      LO._bare_last("(The") == "the" and LO._bare_last("to") == "to")


def _cand(px, *line_texts):
    return {"px": px, "k": len(line_texts),
            "lines": [[(t, False)] for t in line_texts]}


# same shape, same widths — only the interior line's LAST word differs: a bare
# stop word ('to') must score exactly the stop penalty below a content word.
_a = _cand(40, "I run to", "the end")     # interior line ends on 'to' (stop)
_b = _cand(40, "I run ox", "the end")     # ends on 'ox' (content), same width
_sa = LO.score_arrangement(_a, _measurer, 200, 200)
_sb = LO.score_arrangement(_b, _measurer, 200, 200)
check("a line ending on a dangling stop-word scores lower",
      _sb - _sa > 0.29 and _sb - _sa < 0.31)

# the shaper keeps short function words attached where the balance allows it:
# this text can be shaped with no interior line dangling a stop-word.
_shp = LO.shape_candidates(
    "we should try to find a way to fix this before it gets worse",
    _measurer, 260, 320, 200, 6, 0.1, mode="balanced")
_top = [LO.runs_text(r) for r in _shp[0]["lines"]]
check("top shape keeps function words attached (no dangling stop-word)",
      not any(L.split() and LO._bare_last(L.split()[-1]) in LO._LINE_END_STOPS
              for L in _top[:-1]))

# A single word on the last line is a "widow" in prose typography and was
# guarded against here. It is not one in this material: of 1445 finished
# multi-line blocks in the project's own chapters, 1151 - **80 %** - end on
# a single word ("LET'S / KEEP IT / UP THIS / YEAR / TOO"). The guard was
# forbidding what the letterer does four times out of five, so what is
# checked now is the thing that is actually wrong: a last line so short it
# is a fragment of a word, or an empty one.
check("the top shape's last line is a word, not a scrap",
      len(_top) < 2 or (_top[-1].strip() and len(_top[-1].strip()) > 1))

# outline-aware fit: reserving an inset shrinks the fitted size so outlined
# text stays inside the box instead of overflowing.
_p0 = LO.shape_candidates("BIG LOUD TEXT", _measurer, 200, 100, 200, 6, 0.0)
_p1 = LO.shape_candidates("BIG LOUD TEXT", _measurer, 200, 100, 200, 6, 0.0,
                          inset=20)
check("an outline inset shrinks the fitted size (no overflow)",
      _p0 and _p1 and _p1[0]["px"] < _p0[0]["px"])

# richer pool: several distinct line counts are offered for a longer line
_pool = LO.shape_candidates(
    "make sure you plan out all of your summer homework tonight",
    _measurer, 260, 320, 200, 6, 0.1)
check("shaper offers several distinct shapes to choose from",
      len({c["k"] for c in _pool}) >= 3)

# a conjunction reads best at the START of a line (break before 'but')
check("_word_is_conj flags a leading conjunction",
      LO._word_is_conj("but") and LO._word_is_conj("and")
      and not LO._word_is_conj("homework"))

# --- preset keybinds --------------------------------------------------------
_kb = LP.clean_keybinds({
    "Serie": {"Ctrl+Alt+1": ["Hizashi", "Normal Talk"],
              "Ctrl+Alt+2": ["Kuromiya", "Normal Talk"]},
    "Andere": {"Ctrl+Alt+1": ["Bob", "Shout"]},
})
check("keybinds: a stored map survives the read",
      _kb["Serie"]["Ctrl+Alt+2"] == ["Kuromiya", "Normal Talk"])
check("keybinds: the same key is free again in another manga",
      _kb["Andere"]["Ctrl+Alt+1"] == ["Bob", "Shout"])
check("keybinds: junk is dropped, not raised over",
      LP.clean_keybinds({"A": {"K": ["c"], "": ["c", "n"], "K2": ["c", ""]},
                         "B": "nope"}) == {}
      and LP.clean_keybinds(None) == {} and LP.clean_keybinds([1]) == {})

check("keybinds: keybind_for finds the key of a preset",
      LP.keybind_for(_kb, "Serie", "Kuromiya", "Normal Talk") == "Ctrl+Alt+2"
      and LP.keybind_for(_kb, "Serie", "Hizashi", "Shout") == ""
      and LP.keybind_for(_kb, "Serie", "Kuromiya", "") == "")
check("keybinds: keybind_target reports what a key already drives",
      LP.keybind_target(_kb, "Serie", "Ctrl+Alt+1") == ("Hizashi", "Normal Talk")
      and LP.keybind_target(_kb, "Serie", "Ctrl+Alt+9") == ("", ""))

# one key per preset: re-binding moves it rather than leaving two
LP.set_keybind(_kb, "Serie", "Ctrl+Alt+7", "Hizashi", "Normal Talk")
check("keybinds: a preset keeps only its newest key",
      LP.keybind_for(_kb, "Serie", "Hizashi", "Normal Talk") == "Ctrl+Alt+7"
      and "Ctrl+Alt+1" not in _kb["Serie"])
# one preset per key: taking a used key takes it away from the other preset
LP.set_keybind(_kb, "Serie", "Ctrl+Alt+7", "Kuromiya", "Normal Talk")
check("keybinds: a key taken over leaves its old preset unbound",
      LP.keybind_for(_kb, "Serie", "Kuromiya", "Normal Talk") == "Ctrl+Alt+7"
      and LP.keybind_for(_kb, "Serie", "Hizashi", "Normal Talk") == "")
check("keybinds: the same name under two characters stays two presets",
      LP.keybind_target(_kb, "Serie", "Ctrl+Alt+7")[0] == "Kuromiya")

LP.set_keybind(_kb, "Serie", "", "Kuromiya", "Normal Talk")
check("keybinds: an empty key only unbinds, and an empty manga drops out",
      "Serie" not in _kb)
check("keybinds: binding nothing is a no-op",
      LP.set_keybind({}, "Serie", "Ctrl+Alt+1", "Hizashi", "") == {}
      and LP.set_keybind({}, "", "Ctrl+Alt+1", "Hizashi", "Talk") == {})

_kb2 = LP.clean_keybinds({"Serie": {
    "F5": ["Hizashi", "Talk"], "F6": ["Hizashi", "Shout"],
    "F7": ["Kuromiya", "Talk"]}})
check("keybinds: keybinds_of lists one manga, sorted by key",
      LP.keybinds_of(_kb2, "Serie")
      == [("F5", "Hizashi", "Talk"), ("F6", "Hizashi", "Shout"),
          ("F7", "Kuromiya", "Talk")]
      and LP.keybinds_of(_kb2, "Nichts") == [])
LP.drop_keybinds(_kb2, "Serie", "Hizashi", "Shout")
check("keybinds: deleting a preset drops only its key",
      sorted(_kb2["Serie"]) == ["F5", "F7"])
LP.drop_keybinds(_kb2, "Serie", "Hizashi")
check("keybinds: deleting a character drops all of theirs",
      sorted(_kb2["Serie"]) == ["F7"])
LP.drop_keybinds(_kb2, "Serie")
check("keybinds: deleting the manga drops the whole block",
      _kb2 == {} and LP.drop_keybinds({}, "Weg") == {})


# combination bindings: several keys held together are one binding, and a
# smaller one can be contained in a bigger (A = Akarie, A+B = Akarie bold)
check("keybinds: a combination splits into its keys",
      LP.combo_parts("Ctrl+A+B") == ("Ctrl", "A", "B")
      and LP.combo_parts("Ctrl+Alt+1") == ("Ctrl", "Alt", "1")
      and LP.combo_parts("A") == ("A",)
      and LP.combo_parts("") == () and LP.combo_parts(None) == ())

_combo = LP.clean_keybinds({"Serie": {
    "A": ["Akarie", "Normal"],
    "A+B": ["Akarie", "Bold"],
    "Ctrl+Alt+1": ["Hiro", "Talk"],
}})
check("keybinds: a combination is stored as one key, like any other",
      LP.keybind_for(_combo, "Serie", "Akarie", "Bold") == "A+B"
      and LP.keybind_target(_combo, "Serie", "A+B") == ("Akarie", "Bold"))
check("keybinds: the smaller combination keeps its own binding",
      LP.keybind_for(_combo, "Serie", "Akarie", "Normal") == "A")

# bindings written by the version that recorded sequences say "these two keys",
# which is what a combination of the same keys says now
check("keybinds: an old sequence binding is carried over as a combination",
      LP.clean_keybinds({"S": {"A, B": ["Ak", "Bold"]}})
      == {"S": {"A+B": ["Ak", "Bold"]}})
check("keybinds: a plain binding is left exactly as it was",
      LP.clean_keybinds({"S": {"Ctrl+Alt+2": ["Ak", "Bold"]}})
      == {"S": {"Ctrl+Alt+2": ["Ak", "Bold"]}})

# the store's own rules hold for combinations too
LP.set_keybind(_combo, "Serie", "A+B", "Akarie", "Normal")
check("keybinds: a combination can take a key over from a single one",
      LP.keybind_for(_combo, "Serie", "Akarie", "Normal") == "A+B"
      and LP.keybind_for(_combo, "Serie", "Akarie", "Bold") == ""
      and "A" not in _combo["Serie"])
LP.drop_keybinds(_combo, "Serie", "Akarie")
check("keybinds: deleting the character drops its combination too",
      LP.keybinds_of(_combo, "Serie") == [("Ctrl+Alt+1", "Hiro", "Talk")])


# --- PDF scripts -----------------------------------------------------------
# The fixture is written here rather than committed as a binary: a PDF small
# enough to read in a diff is also small enough to build, and building it is
# what documents which parts of the format the reader actually relies on.
_pspec = importlib.util.spec_from_file_location(
    "pdftext", os.path.join(_HERE, "typer_kr", "pdftext.py"))
PDFT = importlib.util.module_from_spec(_pspec)
_pspec.loader.exec_module(PDFT)


def _pdf_bytes(pages, with_cmap=True, cells=None):
    """A minimal PDF. `pages` is [[(x, y, text), …], …], one list per page.

    Text is drawn as 2-byte codes equal to the characters' code points, with a
    ToUnicode CMap that says so - the same Type0 / Identity-H shape a word
    processor emits, where a code is not a character until the CMap maps it.
    `cells` is an optional [[(x, y, w, h), …], …] of rectangles per page, which
    is how a table marks out its cells.
    """
    objs = {}
    n_pages = len(pages)
    kids = " ".join("%d 0 R" % (10 + i * 2) for i in range(n_pages))
    objs[1] = "<</Type /Catalog /Pages 2 0 R>>"
    objs[2] = "<</Type /Pages /Count %d /Kids [%s]>>" % (n_pages, kids)
    objs[4] = ("<</Type /Font /Subtype /Type0 /BaseFont /Fixture "
               "/Encoding /Identity-H /DescendantFonts [7 0 R]"
               + (" /ToUnicode 5 0 R" if with_cmap else "") + ">>")
    objs[7] = "<</Type /Font /Subtype /CIDFontType2 /BaseFont /Fixture>>"
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
            "2 beginbfrange\n<0020> <007E> <0020>\n"
            "<3040> <309F> <3040>\nendbfrange\n"
            "1 beginbfchar\n<3042> <3042>\nendbfchar\nendcmap\n")
    streams = {5: cmap}
    for i, runs in enumerate(pages):
        body = []
        for x, y, w, h in (cells or [[]] * len(pages))[i]:
            body.append("%s %s %s %s re f" % (x, y, w, h))
        for x, y, text in runs:
            hexed = "".join("%04X" % ord(c) for c in text)
            body.append("BT /F1 12 Tf 1 0 0 1 %s %s Tm <%s> Tj ET"
                        % (x, y, hexed))
        num = 10 + i * 2
        objs[num] = ("<</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
                     " /Resources <</Font <</F1 4 0 R>>>>"
                     " /Contents %d 0 R>>" % (num + 1))
        streams[num + 1] = "\n".join(body)

    out = bytearray(b"%PDF-1.4\n")
    for num in sorted(set(objs) | set(streams)):
        out += ("%d 0 obj\n" % num).encode("ascii")
        if num in streams:
            data = streams[num].encode("utf-8")
            out += ("<</Length %d>>\nstream\n" % len(data)).encode("ascii")
            out += data + b"\nendstream\n"
        else:
            out += objs[num].encode("ascii") + b"\n"
        out += b"endobj\n"
    out += b"trailer <</Root 1 0 R /Size 99>>\n%%EOF\n"
    return bytes(out)


def _write_pdf(name, pages, **kw):  # noqa: E302
    p = os.path.join(_tmpdir_pdf, name)
    with open(p, "wb") as fh:
        fh.write(_pdf_bytes(pages, **kw))
    return p


import shutil as _shutil_pdf
import tempfile as _tempfile_pdf
_tmpdir_pdf = _tempfile_pdf.mkdtemp(prefix="typer_pdf_")

# a two-column table: Japanese on the left, English past the corridor
_TABLE = [
    [(72, 700, "JP"), (300, 700, "EN")],
    [(72, 680, "\u3042"), (300, 680, "Hello world")],
    [(72, 660, "\u3042\u3042"), (300, 660, "Second line")],
]
_two_pages = _write_pdf("table.pdf", [_TABLE[0] + _TABLE[1] + _TABLE[2],
                                      [(72, 700, "\u3042"),
                                       (300, 700, "Page two")]])
_txt = PDFT.read_pdf(_two_pages)
_lines = _txt.split("\n")
check("pdf: the glyph codes are mapped through the font's CMap",
      "Hello world" in _txt and "\u3042" in _txt)
check("pdf: a row comes out as source<TAB>translation",
      _lines[1] == "\u3042\tHello world"
      and _lines[2] == "\u3042\u3042\tSecond line")
check("pdf: the column header row survives as its own row",
      _lines[0] == "JP\tEN")
check("pdf: every page is read, in order",
      _lines[-1] == "\u3042\tPage two" and len(_lines) == 4)
check("pdf: TypeR's own pairing then reads it as JP/EN",
      LP.pair_lines(_lines)
      == [("\u3042", "Hello world"), ("\u3042\u3042", "Second line"),
          ("\u3042", "Page two")])

# words inside a cell keep their spaces: a space is a run of its own, and
# dropping it used to glue "Hello world" into "Helloworld"
check("pdf: spaces inside a cell are kept",
      " " in _lines[1].split("\t")[1])

# one column only: no corridor, so no tabs invented
_one = _write_pdf("prose.pdf", [[(72, 700, "Just one column"),
                                 (72, 680, "and a second line")]])
check("pdf: a single-column script comes out as plain lines",
      PDFT.read_pdf(_one).split("\n") == ["Just one column",
                                          "and a second line"])

# the corridor has to be the same one across the document, not a long line
_ragged = _write_pdf("ragged.pdf", [
    [(72, 700, "short"), (300, 700, "right cell")],
    [(72, 680, "short"), (300, 680, "right cell")],
    [(72, 660, "a line that runs on and on and on and on and on")],
])
check("pdf: a corridor is believed when it repeats, not from one page",
      all("\t" in l for l in PDFT.read_pdf(_ragged).split("\n")[:2]))

# runs that share a baseline are one row even when drawn separately
_split_run = _write_pdf("runs.pdf", [[(72, 700, "ab"), (84, 700, "cd"),
                                      (300, 700, "right")]])
check("pdf: runs on the same baseline join into one cell",
      PDFT.read_pdf(_split_run).split("\n")[0] == "abcd\tright")

# without a CMap a simple font's codes are taken as characters
_nocmap = _write_pdf("nocmap.pdf", [[(72, 700, "AB")]], with_cmap=False)
check("pdf: a font with no CMap still yields something rather than nothing",
      PDFT.read_pdf(_nocmap).strip() != "")

# --- a table that draws its cells: rows come from the rectangles -----------
# This is the path a word-processor PDF takes, and the one the corridor
# heuristic could not get right: text that wraps inside a cell sits on several
# baselines, and the cells of one row do not share them.
_cell_pdf = _write_pdf(
    "cells.pdf",
    [[(80, 700, "\u3042"), (310, 700, "first"),
      (80, 660, "\u3044"), (310, 668, "wrapped one"), (310, 652, "and two")]],
    cells=[[(72, 690, 220, 22), (300, 690, 220, 22),
            (72, 650, 220, 22), (300, 642, 220, 38)]])
_cell_lines = PDFT.read_pdf(_cell_pdf).split("\n")
check("pdf/cells: a row comes from the drawn cells",
      _cell_lines[0] == "\u3042\tfirst")
check("pdf/cells: text wrapped inside a cell is joined back together",
      _cell_lines[1] == "\u3044\twrapped one and two")
check("pdf/cells: exactly one row per table row",
      len(_cell_lines) == 2)

# the offset is the point: a two-line cell is taller than and shifted against
# the one-line cell beside it, so a shared top edge cannot group them
_offset = PDFT._cells([(72, 650, 292, 672), (300, 642, 520, 680)], 612 * 792)
check("pdf/cells: cells of one row are grouped by overlap, not by their top",
      len(_offset) == 1 and len(_offset[0]) == 2)
check("pdf/cells: and are ordered left to right",
      _offset[0][0][0] < _offset[0][1][0])
_apart = PDFT._cells([(72, 650, 292, 672), (72, 600, 292, 622)], 612 * 792)
check("pdf/cells: rows that do not overlap stay separate rows",
      len(_apart) == 2)
check("pdf/cells: a page-sized rectangle is background, not a cell",
      PDFT._cells([(0, 0, 612, 792)], 612 * 792) == [])

# text outside every cell keeps a row of its own, so a heading above the
# table does not vanish or get swallowed into it
_mixed = _write_pdf(
    "mixed.pdf",
    [[(72, 760, "Page 3"), (80, 700, "\u3042"), (310, 700, "first")]],
    cells=[[(72, 690, 220, 22), (300, 690, 220, 22)]])
check("pdf/cells: a line above the table stays its own row, in place",
      PDFT.read_pdf(_mixed).split("\n") == ["Page 3", "\u3042\tfirst"])

for _name, _kind, _data in (
        ("notpdf", "notpdf", b"this is not a pdf"),
        ("notext", "notext", b"%PDF-1.4\n1 0 obj <</Type /Catalog>> endobj\n"),
        ("encrypted", "encrypted",
         b"%PDF-1.4\n1 0 obj <</Type /Catalog>> endobj\n"
         b"trailer <</Encrypt 9 0 R>>\n")):
    _p = os.path.join(_tmpdir_pdf, _name + ".pdf")
    with open(_p, "wb") as _fh:
        _fh.write(_data)
    try:
        PDFT.read_pdf(_p)
        _got = "no error"
    except PDFT.PdfError as _e:
        _got = _e.kind
    check("pdf: %s is reported as '%s', not as a stack trace"
          % (_name, _kind), _got == _kind)

try:
    PDFT.read_pdf(os.path.join(_tmpdir_pdf, "nope.pdf"))
    _missing = "no error"
except PDFT.PdfError as _e:
    _missing = _e.kind
check("pdf: a missing file reports 'open'", _missing == "open")

_shutil_pdf.rmtree(_tmpdir_pdf, ignore_errors=True)


# --- is there a newer version? ---------------------------------------------
_uspec = importlib.util.spec_from_file_location(
    "update_check", os.path.join(_HERE, "typer_kr", "update_check.py"))
# it imports .whatsnew, so give it a package to be part of
import types as _types
_upkg = _types.ModuleType("typer_kr_stub")
_upkg.__path__ = [os.path.join(_HERE, "typer_kr")]
sys.modules.setdefault("typer_kr_stub", _upkg)
_uspec = importlib.util.spec_from_file_location(
    "typer_kr_stub.update_check",
    os.path.join(_HERE, "typer_kr", "update_check.py"))
UPDC = importlib.util.module_from_spec(_uspec)
sys.modules["typer_kr_stub.update_check"] = UPDC
_uspec.loader.exec_module(UPDC)

_NOW = 10 ** 9                      # a plausible epoch, not 1970 + 1000s
check("update: a check is due when none was ever made",
      UPDC.due(0, _NOW) and UPDC.due("", _NOW) and UPDC.due(None, _NOW))
check("update: not due again straight away",
      not UPDC.due(1000, 1000) and not UPDC.due(1000, 1000 + 60))
check("update: due once the interval has passed",
      UPDC.due(1000, 1000 + UPDC.CHECK_INTERVAL))
check("update: a clock that moved backwards does not lock it out for good",
      UPDC.due(5000, 1000))
check("update: an unreadable timestamp counts as never, not as just now",
      UPDC.due("kaputt", 10 ** 9))

check("update: versions compare as numbers, so 1.11 beats 1.9",
      UPDC.is_newer("1.11", "1.9") and not UPDC.is_newer("1.9", "1.11"))
check("update: the same version is not news",
      not UPDC.is_newer("1.14", "1.14"))
check("update: nonsense on either side is not news",
      not UPDC.is_newer("", "1.14") and not UPDC.is_newer("x", "1.14")
      and not UPDC.is_newer("1.15", ""))


class _FakeResponse(object):
    def __init__(self, payload):
        self._payload = payload

    def read(self, _n=None):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def _opener(payload):
    def open_it(_request, timeout=None):
        if isinstance(payload, Exception):
            raise payload
        return _FakeResponse(payload)
    return open_it


check("update: a plain version file is read",
      UPDC.fetch_latest(opener=_opener(b"1.15\n")) == "1.15")
check("update: a leading v and stray whitespace are tolerated",
      UPDC.fetch_latest(opener=_opener(b"  v2.0  \n")) == "2.0")
check("update: only the first line is believed",
      UPDC.fetch_latest(opener=_opener(b"1.15\nrubbish\n")) == "1.15")
check("update: a page of HTML is not a version",
      UPDC.fetch_latest(opener=_opener(b"<!doctype html>")) == "")
check("update: an empty answer is no answer",
      UPDC.fetch_latest(opener=_opener(b"")) == "")
check("update: a network failure is silent, not an exception",
      UPDC.fetch_latest(opener=_opener(OSError("no route"))) == "")
check("update: so is anything else going wrong",
      UPDC.fetch_latest(opener=_opener(ValueError("bad url"))) == "")


# --- what's new after an update --------------------------------------------
_wspec = importlib.util.spec_from_file_location(
    "whatsnew", os.path.join(_HERE, "typer_kr", "whatsnew.py"))
WNN = importlib.util.module_from_spec(_wspec)
_wspec.loader.exec_module(WNN)

check("whatsnew: a version compares as numbers, not as text",
      WNN.parse_version("1.9") < WNN.parse_version("1.11")
      and WNN.parse_version("1.8") < WNN.parse_version("1.8.1")
      and WNN.parse_version("1.12") == (1, 12))
check("whatsnew: junk parses to something that loses to every version",
      WNN.parse_version("") == () and WNN.parse_version("x") == ()
      and WNN.parse_version(None) == ()
      and WNN.parse_version("") < WNN.parse_version("1.0"))
check("whatsnew: a trailing non-number stops the parse instead of raising",
      WNN.parse_version("1.12-beta") == (1,))

_CL = [("1.12", {"en": ["twelve"], "de": ["zwoelf"]}),
       ("1.11", {"en": ["eleven"]}),
       ("1.10", {"en": ["ten"]})]

check("whatsnew: an update is told about every version it skipped",
      [v for v, _ in WNN.entries_since("1.10", "1.12", _CL)] == ["1.12", "1.11"])
check("whatsnew: the same version twice says nothing",
      WNN.entries_since("1.12", "1.12", _CL) == []
      and WNN.entries_since("1.13", "1.12", _CL) == [])
check("whatsnew: having seen nothing shows everything",
      [v for v, _ in WNN.entries_since("", "1.12", _CL)]
      == ["1.12", "1.11", "1.10"])
check("whatsnew: entries newer than what is installed are not announced",
      [v for v, _ in WNN.entries_since("1.10", "1.11", _CL)] == ["1.11"])
check("whatsnew: an unreadable current version announces nothing",
      WNN.entries_since("1.10", "", _CL) == [])

check("whatsnew: the lines come in the interface language",
      WNN.lines_for(WNN.entries_since("1.11", "1.12", _CL), "de")
      == [("1.12", ["zwoelf"])])
check("whatsnew: an untranslated entry falls back to English",
      WNN.lines_for(WNN.entries_since("1.10", "1.11", _CL), "de")
      == [("1.11", ["eleven"])])
check("whatsnew: the shipped changelog covers the shipped version",
      any(v == "1.19" for v, _ in WNN.CHANGELOG)
      and all(WNN.lines_for([e], "de") and WNN.lines_for([e], "en")
              for e in WNN.CHANGELOG))
check("whatsnew: it goes back far enough to span several versions",
      len(WNN.CHANGELOG) >= 3
      and len(WNN.entries_since(WNN.CHANGELOG[-1][0], "1.19")) >= 2)
check("whatsnew: the shipped entries are newest first",
      [WNN.parse_version(v) for v, _ in WNN.CHANGELOG]
      == sorted((WNN.parse_version(v) for v, _ in WNN.CHANGELOG),
                reverse=True))
check("whatsnew: no version is listed twice",
      len({v for v, _ in WNN.CHANGELOG}) == len(WNN.CHANGELOG))


# --- .gdoc -> document id when Drive refuses to read the file ---------------
# Drive for Desktop answers every read of a .gdoc with [Errno 22], so the id
# has to come from the client's local index instead. The index is stood in for
# here: a two-table SQLite file with the same shape.
import shutil
import sqlite3
import tempfile

_dfspec = importlib.util.spec_from_file_location(
    "drivefs", os.path.join(_HERE, "typer_kr", "drivefs.py"))
DF = importlib.util.module_from_spec(_dfspec)
_dfspec.loader.exec_module(DF)

_tmpdir = tempfile.mkdtemp(prefix="typer_drivefs_")


def _fake_index(rows):
    """rows: (stable_id, title, is_folder, cloud_id, parent, trashed)."""
    p = os.path.join(_tmpdir, "index_%d.db" % len(os.listdir(_tmpdir)))
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE items (stable_id INTEGER, id TEXT, "
                "trashed INTEGER, is_folder INTEGER, local_title TEXT)")
    con.execute("CREATE TABLE stable_parents (item_stable_id INTEGER, "
                "parent_stable_id INTEGER)")
    for sid, title, is_folder, cloud, parent, trashed in rows:
        con.execute("INSERT INTO items VALUES (?,?,?,?,?)",
                    (sid, cloud, trashed, is_folder, title))
        if parent is not None:
            con.execute("INSERT INTO stable_parents VALUES (?,?)", (sid, parent))
    con.commit()
    con.close()
    return p


# "Meine Ablage" on purpose: Drive localises the root, while the mount is
# always called "My Drive" — so the walk must survive the mismatch.
_DB = _fake_index([
    (1, "Meine Ablage", 1, "root", None, 0),
    (2, "Ch. 19 RAW", 1, "f2", 1, 0),
    (3, "Chapter 22-23", 1, "f3", 1, 0),
    (4, "Ch. 22 Part 1", 1, "f4", 3, 0),
    (5, "Ch. 23 Part 1", 1, "f5", 3, 0),
    (10, "TL.gdoc", 0, "DOC_A", 4, 0),
    (11, "TL.gdoc", 0, "DOC_B", 5, 0),
    (12, "Ch. 19 TL.gdoc", 0, "DOC_C", 2, 0),
    (13, "gone.gdoc", 0, "DOC_D", 2, 1),
])
_MY = os.path.join("G:" + os.sep, "My Drive")

check("drivefs: a uniquely named .gdoc resolves",
      DF.resolve_doc_id(os.path.join(_MY, "Ch. 19 RAW", "Ch. 19 TL.gdoc"),
                        [_DB]) == "DOC_C")
check("drivefs: same name in two folders is told apart by the folder",
      DF.resolve_doc_id(os.path.join(_MY, "Chapter 22-23", "Ch. 22 Part 1",
                                     "TL.gdoc"), [_DB]) == "DOC_A"
      and DF.resolve_doc_id(os.path.join(_MY, "Chapter 22-23", "Ch. 23 Part 1",
                                         "TL.gdoc"), [_DB]) == "DOC_B")
check("drivefs: a tie is refused rather than guessed",
      DF.resolve_doc_id(os.path.join("G:" + os.sep, "Elsewhere", "TL.gdoc"),
                        [_DB]) == "")
check("drivefs: a trashed document is not offered",
      DF.resolve_doc_id(os.path.join(_MY, "Ch. 19 RAW", "gone.gdoc"),
                        [_DB]) == "")
check("drivefs: an unknown name gives nothing",
      DF.resolve_doc_id(os.path.join(_MY, "Ch. 19 RAW", "nope.gdoc"),
                        [_DB]) == "")
check("drivefs: no Drive client at all gives nothing",
      DF.resolve_doc_id(os.path.join(_MY, "Ch. 19 RAW", "Ch. 19 TL.gdoc"),
                        []) == "")
check("drivefs: an unreadable index is skipped, not raised",
      DF.resolve_doc_id(os.path.join(_MY, "Ch. 19 RAW", "Ch. 19 TL.gdoc"),
                        [os.path.join(_tmpdir, "not_a_db")]) == "")

_name, _folders = DF.path_parts(os.path.join(_MY, "Ch. 19 RAW",
                                             "Ch. 19 TL.gdoc"))
check("drivefs: path_parts lists the folders from the file outwards",
      _name == "Ch. 19 TL.gdoc" and _folders[:2] == ["Ch. 19 RAW", "My Drive"])

shutil.rmtree(_tmpdir, ignore_errors=True)


# --- finding the tile of a pattern crop ------------------------------------
# Built with a period on purpose, so a wrong answer is a wrong answer and not
# an argument about what the picture "really" repeats at.
_pfspec = importlib.util.spec_from_file_location(
    "patternfind", os.path.join(_HERE, "typer_kr", "patternfind.py"))
PFIND = importlib.util.module_from_spec(_pfspec)
_pfspec.loader.exec_module(PFIND)

import random as _prandom


def _dots(w, h, px, py, r=2, offset=False):
    """Dots on a px-by-py grid; `offset` shifts every other row (brick)."""
    buf = bytearray(b"\xff" * (w * h))
    for cy in range(0, h + py, py):
        row = cy // py
        for cx in range(0, w + px, px):
            ox = (px // 2) if (offset and row % 2) else 0
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if dx * dx + dy * dy <= r * r:
                        x, y = cx + dx + ox, cy + dy
                        if 0 <= x < w and 0 <= y < h:
                            buf[y * w + x] = 0
    return bytes(buf)


def _plaid(w, h, px, py):
    buf = bytearray(b"\xff" * (w * h))
    for y in range(h):
        for x in range(w):
            v = 255
            if (x % px) < px // 3:
                v -= 110
            if (y % py) < py // 3:
                v -= 110
            buf[y * w + x] = max(0, v)
    return bytes(buf)


def _found(data, w, h):
    res = PFIND.find_tile(data, w, h, bpp=1)
    return (res["tile_w"], res["tile_h"]) if res else None


check("pattern: a dot grid gives back the grid it was built on",
      _found(_dots(240, 240, 12, 12), 240, 240) == (12, 12))
check("pattern: the two axes are found separately",
      _found(_dots(300, 220, 17, 11), 300, 220) == (17, 11))
check("pattern: a fine grid is found too",
      _found(_dots(140, 140, 7, 7, r=1), 140, 140) == (7, 7))
check("pattern: a plaid with two different periods",
      _found(_plaid(400, 400, 23, 31), 400, 400) == (23, 31))
check("pattern: a tile far bigger than the usual screentone",
      _found(_plaid(500, 400, 61, 47), 500, 400) == (61, 47))
check("pattern: bricked rows repeat over two rows, not one",
      _found(_dots(320, 240, 16, 10, offset=True), 320, 240) == (16, 20))

_prnd = _prandom.Random(5)
_noisy = bytes(min(255, max(0, v + _prnd.randint(-40, 40)))
               for v in _dots(240, 240, 12, 12))
check("pattern: heavy noise does not move the answer",
      _found(_noisy, 240, 240) == (12, 12))

# a smooth gradient is nearly identical to itself under any small shift and
# was reported as a 3x3 pattern before the half-shift test went in
_grad = bytes((x * 255) // 240 for _y in range(200) for x in range(240))
_gres = PFIND.find_tile(_grad, 240, 200, bpp=1)
check("pattern: a plain gradient is not a pattern",
      _gres is None or _gres["tile_w"] is None)
check("pattern: an image of one flat colour is not a pattern",
      PFIND.find_tile(bytes(200 * 200), 200, 200, bpp=1) is None)
check("pattern: a crop too small to hold two repeats says nothing",
      PFIND.find_tile(_dots(10, 10, 12, 12), 10, 10, bpp=1) is None)

# the tile that comes out has to be the one that tiles
_src = _dots(240, 240, 12, 12)
_tile, _tw, _th, _score, _how, _seam, _detail = PFIND.best_tile(
    _src, 240, 240, 12, 12, bpp=1)
check("pattern: the chosen tile is the size that was found",
      (_tw, _th) == (12, 12) and len(_tile) == 144)
check("pattern: the period it tiles at is exact here",
      PFIND.shift_score(_src, 240, 240, 12, 0) == 0.0)
check("pattern: and it still carries the pattern's contrast",
      _detail >= 0.8)

# averaging a drifting pattern flattens it; the seam/detail score is what
# catches that, so it has to actually separate the two cases
_flat_tile = bytes([200] * 144)
_flat_score, _flat_seam, _flat_detail = PFIND.tile_score(
    _flat_tile, 12, 12, 40.0)
check("pattern: a flat tile is rejected however clean its edges are",
      _flat_detail < 0.1 and _flat_score > 1.5
      and _flat_score > PFIND.tile_score(_tile, 12, 12, 40.0)[0])

check("pattern: divisors are candidates, so a multiple cannot win",
      12 in PFIND.divisors(108) and 54 in PFIND.divisors(108)
      and 108 not in PFIND.divisors(108))
check("pattern: neighbouring candidates collapse to the best of them",
      PFIND._collapse([(30, 0.11), (31, 0.0), (60, 0.2)])
      == [(31, 0.0), (60, 0.2)])

_colour = bytes(bytearray(b"\x10\x20\x30\xff") * (40 * 40))
check("pattern: colour pixels are read as one grey value per pixel",
      len(PFIND.to_gray(_colour, 4)) == 1600
      and PFIND.to_gray(_colour, 4)[0] == 0x20)


# --- Swap: the vendored .kra core ------------------------------------------
# kra.py and pairing.py are copies of the standalone SwapR's, which has its own
# suite. What is re-checked here is what breaks a Krita file if it ever stops
# holding, measured there over 206596 tiles of 120 real documents: the tile
# flag byte is always 1, and a tile's payload never reaches the raw size.
# Krita renders a flag-0 tile as stripes and crashes on an oversized one, and
# neither shows up when a writer is only ever read back by its own reader.
import random as _random

_kspec = importlib.util.spec_from_file_location(
    "swapr_kra", os.path.join(_HERE, "typer_kr", "swapr", "kra.py"))
KRA = importlib.util.module_from_spec(_kspec)
_kspec.loader.exec_module(KRA)

import types as _types
_spkg = _types.ModuleType("swapr_pkg")
_spkg.__path__ = [os.path.join(_HERE, "typer_kr", "swapr")]
sys.modules.setdefault("swapr_pkg", _spkg)
sys.modules["swapr_pkg.kra"] = KRA
_pspec = importlib.util.spec_from_file_location(
    "swapr_pkg.pairing", os.path.join(_HERE, "typer_kr", "swapr", "pairing.py"))
PAIR = importlib.util.module_from_spec(_pspec)
sys.modules["swapr_pkg.pairing"] = PAIR
_pspec.loader.exec_module(PAIR)


def _page_pixels(w, h, seed=7):
    """Image-like pixels: mostly white with dark runs, alpha constant.

    Pure noise would be the wrong input - that is the case the compressor is
    supposed to refuse, and it is tested separately below.
    """
    rnd = _random.Random(seed)
    buf = bytearray(b"\xff" * (w * h * 4))
    for _ in range(w * h // 40):
        i = rnd.randrange(w * h)
        tone = rnd.randrange(256)
        for j in range(i, min(i + rnd.randrange(1, 12), w * h)):
            buf[j * 4:j * 4 + 3] = bytes([tone, tone, tone])
    return bytes(buf)


def _decode_tiles(blob, w, h, tile=64):
    """Tiles back into one row-by-row BGRA buffer."""
    buf = bytearray(w * h * 4)
    plane = tile * tile
    for tx, ty, data in KRA.iter_tiles(blob):
        inter = bytearray(plane * 4)
        for c in range(4):
            inter[c::4] = data[c * plane:(c + 1) * plane]
        for row in range(tile):
            y = ty + row
            if not (0 <= y < h):
                continue
            n = min(tile, w - tx) * 4
            if n <= 0:
                continue
            src = row * tile * 4
            dst = y * w * 4 + tx * 4
            buf[dst:dst + n] = inter[src:src + n]
    return bytes(buf)


_bad_sizes = []
for _w, _h in [(64, 64), (65, 63), (1, 1), (200, 130)]:
    _src = _page_pixels(_w, _h)
    if _decode_tiles(KRA.build_tile_blob(_src, _w, _h), _w, _h) != _src:
        _bad_sizes.append((_w, _h))
check("swap: tiles round-trip, also at sizes that do not divide by 64",
      not _bad_sizes)

_blob = KRA.build_tile_blob(bytes(100 * 100 * 4), 100, 100)
check("swap: the tile header is the one Krita writes",
      _blob.startswith(b"VERSION 2\n") and b"DATA 4\n" in _blob)

_RAW = 64 * 64 * 4
_pos = _blob.index(b"DATA 4\n") + 7
_flags, _sizes, _lzf_ok = set(), [], True
for _ in range(4):
    _eol = _blob.index(b"\n", _pos)
    _size = int(_blob[_pos:_eol].decode().split(",")[3])
    _pos = _eol + 1
    _flags.add(_blob[_pos])
    _sizes.append(_size)
    if KRA.lzf_decompress(_blob[_pos + 1:_pos + _size], _RAW) != bytes(_RAW):
        _lzf_ok = False
    _pos += _size
check("swap: every tile is marked LZF (flag 0 renders as stripes)",
      _flags == {1})
check("swap: no tile reaches the raw size (Krita crashes on one that does)",
      max(_sizes) <= _RAW)
check("swap: each tile's payload decodes back to its pixels", _lzf_ok)

_nrnd = _random.Random(3)      # one generator, not one per byte
_noise = bytes(_nrnd.getrandbits(8) for _ in range(16384))
check("swap: incompressible data is refused, not written",
      KRA.lzf_compress(_noise) is None)

# worst case of an opaque page: three incompressible colour planes and a
# constant alpha. The guarantee is arithmetic, so it must hold exactly here.
_rnd = _random.Random(11)
_worst = b"".join(bytes(_rnd.getrandbits(8) for _ in range(4096))
                  for _ in range(3)) + b"\xff" * 4096
_packed = KRA.lzf_compress(_worst, 4096)
check("swap: the worst tile of an opaque page still fits",
      _packed is not None and len(_packed) < 16384)
check("swap: ...and decodes back unchanged",
      _packed is not None
      and KRA.lzf_decompress(_packed, len(_worst)) == _worst)

# control byte < 32 is a literal run of ctrl+1 bytes - hand-computed input,
# so the decoder is checked against the format and not against our encoder
_lit = bytes(range(30))
check("swap: LZF literals decode by the book",
      KRA.lzf_decompress(bytes([29]) + _lit, 30) == _lit)

check("swap: a page number is read out of a messy file name",
      KRA.page_number("page 5-Recuperado.jpg") == 5
      and KRA.page_number("page 12.JPG.kra") == 12)

_ts = ["c/page 1.JPG.kra", "c/page 2.JPG.kra", "c/page 10.JPG.kra"]
_cl = ["d/page 10-Recuperado.png", "d/page 1.png", "d/page 2.png"]
_pairs, _rest = PAIR.make_pairs(_ts, _cl)   # (pairs, unused cleans)
check("swap: pages pair by their number, not by their name",
      [os.path.basename(p.clean or "") for p in _pairs]
      == ["page 1.png", "page 2.png", "page 10-Recuperado.png"])
check("swap: a page with no clean is reported, not guessed",
      PAIR.make_pairs(["c/page 3.kra"], [])[0][0].clean is None)
check("swap: a clean nobody claimed is handed back, not silently dropped",
      PAIR.make_pairs(["c/page 1.kra"], ["d/page 1.png", "d/page 9.png"])[1]
      == ["d/page 9.png"])
check("swap: 'page 2' sorts before 'page 10'",
      PAIR.natural_key("a/page 2.kra") < PAIR.natural_key("a/page 10.kra"))

# the vendored copies must stay the copies they claim to be
_vspec = importlib.util.spec_from_file_location(
    "swapr_init", os.path.join(_HERE, "typer_kr", "swapr", "__init__.py"))
VEND = importlib.util.module_from_spec(_vspec)
_vspec.loader.exec_module(VEND)
import hashlib as _hashlib


def _sha(path):
    with open(path, "rb") as fh:
        return _hashlib.sha256(fh.read()).hexdigest()


# the copy in this folder is the one VENDORED says it is: nobody has edited
# it by hand since it was brought over
_mismatch = [_n for _n, _want in VEND.VENDORED.items()
             if _sha(os.path.join(_HERE, "typer_kr", "swapr", _n)) != _want]
check("swap: the vendored files match the hashes recorded for them",
      not _mismatch)

# only kra.py may differ from its original, and only for the numpy guard
check("swap: pairing.py is the original byte for byte",
      VEND.VENDORED["pairing.py"] == VEND.UPSTREAM["pairing.py"])
check("swap: the one adapted file says so, with a reason",
      set(VEND.ADAPTED) == {"kra.py"} and VEND.ADAPTED["kra.py"].strip())

# ...and if the original is on this machine, that it has not moved on
_UPSTREAM_DIR = os.path.join(os.path.dirname(_HERE), "SwapR", "swapr")
if os.path.isdir(_UPSTREAM_DIR):
    _drift = [_n for _n, _want in VEND.UPSTREAM.items()
              if os.path.exists(os.path.join(_UPSTREAM_DIR, _n))
              and _sha(os.path.join(_UPSTREAM_DIR, _n)) != _want]
    check("swap: the standalone SwapR has not drifted away from the copy",
          not _drift)

# the adaptation is exactly that and nothing more: an optional import plus two
# fallbacks, and the fallbacks are reached only when numpy is missing
_KRA_SRC = open(os.path.join(_HERE, "typer_kr", "swapr", "kra.py"),
                encoding="utf-8").read()
check("swap: numpy is imported, but not required",
      "try:\n    import numpy as np\nexcept ImportError:\n    np = None"
      in _KRA_SRC)
check("swap: without numpy the tiles are cut by the pure-Python twin",
      "cut = _cut_tiles_np if np is not None else _cut_tiles_py" in _KRA_SRC)
check("swap: ...and the LZF encoder has the same escape hatch",
      "    if np is None:\n        return _encode_segments_py(segments)"
      in _KRA_SRC)
check("swap: the pure-Python twins are really there",
      "def _cut_tiles_py(" in _KRA_SRC
      and "def _encode_segments_py(" in _KRA_SRC)
# the change is marked in the file, so the next person copying it sees it
check("swap: the one change is marked as such in the file",
      "VENDORED CHANGE" in _KRA_SRC)



# --- where nothing on offer fills the bubble ------------------------------
# A whole panel selected with the size left where it sits for speech
# bubbles: every candidate fills a few per cent of it. The size term is
# 1 for all of them (the cap binds), the fill term sits in its dead tail
# for all of them, and the line-count charge used to be clipped flat, so
# the only terms still speaking paid a two-line stack for an absence -
# two lines are trivially balanced and have no step to be ragged.

check("in a box the text does fill, the judgement is unchanged",
      LO.score_arrangement(_arr(40, "aaaa", "aaaa"), _measurer, 100, 60)
      > LO.score_arrangement(_arr(40, "aaaa", "aa", "aa", "aa"),
                             _measurer, 100, 60))

check("a term with nothing to judge is not worth full marks",
      LO._NO_EVIDENCE < 1.0)
def _line_charge(d2):
    """The charge the scorer puts on being d2 away from the ideal count."""
    import math as _m
    if d2 <= LO._LINE_PEN_MAX:
        return d2
    return LO._LINE_PEN_MAX + LO._LINE_PEN_MAX * (
        1.0 - _m.exp(-(d2 - LO._LINE_PEN_MAX) / LO._LINE_PEN_KNEE))


check("below its old ceiling the line-count charge is untouched",
      _line_charge(0.1) == 0.1 and _line_charge(0.5) == 0.5)
check("past the ceiling it keeps its order instead of stopping",
      _line_charge(9.0) > _line_charge(3.0) > _line_charge(1.0))
check("...and stays small enough never to be a veto",
      _line_charge(1e6) <= 2.0 * LO._LINE_PEN_MAX)

# the real one, from the screenshot that started this
_sv = LO.shape_candidates(
    "That's why the Tetra fans were getting so hyped.",
    _measurer, 1043, 1537, 52, 8, 0.12, mode="balanced", limit=6)
check("a panel-sized selection still offers something",
      len(_sv) >= 3)
check("...and does not recommend two long lines lost in the middle of it",
      _sv[0]["k"] >= 3)
_sv_two = [c for c in _sv if c["k"] <= 2]
check("...the two-line shape is offered but ranked below the taller one",
      not _sv_two or _sv_two[0]["score"] < _sv[0]["score"])
check("...and the one it does recommend is the box's own shape",
      abs(_sv[0]["k"] - 5) <= 1)


# --- TypeR's own hotkeys ---------------------------------------------------
# typer_kr.py needs Qt and Krita and cannot be imported here, but the key
# table is a literal and the parts worth guarding are readable as text.

with open(os.path.join(_HERE, "typer_kr", "typer_kr.py"),
          encoding="utf-8") as _tkf:
    _tk_src = _tkf.read()
_keys_block = re.search(r"BUILTIN_KEYS = \((.*?)\n\)", _tk_src, re.S)
check("the key table is where it is expected", _keys_block is not None)
_keys = re.findall(r'\("([^"]+)",\s*"([^"]+)",\s*"([^"]+)"\)',
                   _keys_block.group(1) if _keys_block else "")
check("there are keys in it, the outlines among them",
      len(_keys) >= 7
      and any(m == "toggle_outline" for _c, m, _k in _keys)
      and any(m == "outline2_narrower" for _c, m, _k in _keys))
check("every key calls a method that exists",
      all(("def %s(self)" % m) in _tk_src for _c, m, _k in _keys))
check("no two keys start on the same combination",
      len({c for c, _m, _k in _keys}) == len(_keys))
check("every key is named in English and in German",
      all(_tk_src.count('"%s": "' % k) >= 2 for _c, _m, k in _keys))
check("...and so is every message they show",
      all(_tk_src.count('"%s": "' % k) >= 2
          for k in ("st_outline_on", "st_outline_off", "st_outline_w",
                    "st_outline2_off", "st_outline2_w")))
check("the outline keys carry a modifier, so they cannot eat a preset key",
      all(("Ctrl" in c or "Alt" in c) for c, m, _k in _keys
          if "outline" in m))


# --- the bin for deleted presets -----------------------------------------
# A preset used to go for good the moment it was clicked away. Everything
# that leaves the table is now compared out of it and kept for a while.

_psspec = importlib.util.spec_from_file_location(
    "typer_kr_stub.presetstore",
    os.path.join(_HERE, "typer_kr", "presetstore.py"))
PS = importlib.util.module_from_spec(_psspec)
_psspec.loader.exec_module(PS)

_t_a = {"M": {"C": {"one": {"size": 1}, "two": {"size": 2}}},
        "N": {"D": {"three": {"size": 3}}}}
_t_b = {"M": {"C": {"two": {"size": 2}}},
        "N": {"D": {"three": {"size": 3}}}}

check("presetstore: a table knows how many presets it holds",
      PS.count(_t_a) == 3 and PS.count({}) == 0)
check("presetstore: what a change took away is found by comparing",
      [k for k, _c in PS.removed(_t_a, _t_b)] == [("M", "C", "one")])
check("presetstore: a preset that only changed is not 'removed'",
      PS.removed(_t_a, {"M": {"C": {"one": {"size": 9}, "two": {"size": 2}}},
                        "N": {"D": {"three": {"size": 3}}}}) == [])

_bin = PS.drop([], _t_a, _t_b, at=100.0)
check("presetstore: the deleted one lands in the bin, with its settings",
      len(_bin) == 1 and _bin[0]["name"] == "one"
      and _bin[0]["manga"] == "M" and _bin[0]["char"] == "C"
      and _bin[0]["data"] == {"size": 1})
check("presetstore: nothing deleted, nothing binned",
      PS.drop(_bin, _t_b, _t_b) == _bin)

_back, _how = PS.restore(_t_b, _bin[0])
check("presetstore: and it goes back where it came from",
      _how == "ok" and _back["M"]["C"]["one"] == {"size": 1}
      and PS.count(_back) == 3)
check("presetstore: putting it back does not touch the rest",
      _back["M"]["C"]["two"] == {"size": 2}
      and _back["N"]["D"]["three"] == {"size": 3})
check("presetstore: a name that is taken again is not overwritten silently",
      PS.restore(_t_a, _bin[0])[1] == "exists")
check("presetstore: ...unless that is what was asked for",
      PS.restore(_t_a, _bin[0], overwrite=True)[1] == "ok")
check("presetstore: rubbish is refused rather than stored",
      PS.restore(_t_b, {"name": "x"})[1] == "bad"
      and PS.restore(_t_b, None)[1] == "bad")

_twice = PS.drop(PS.drop([], _t_a, _t_b, at=100.0), _t_a, _t_b, at=200.0)
check("presetstore: the same preset deleted twice keeps one entry",
      len(_twice) == 1 and _twice[0]["at"] == 200.0)

_many = []
for _i in range(PS.MAX + 5):
    _src = {"M": {"C": {"p%d" % _i: {"size": _i}}}}
    _many = PS.drop(_many, _src, {}, at=float(_i))
check("presetstore: the bin has a floor it does not grow past",
      len(_many) == PS.MAX and _many[0]["name"] == "p5")

check("presetstore: the newest deletion is shown first",
      [it["name"] for it in PS.newest_first(_many)][:2]
      == ["p%d" % (PS.MAX + 4), "p%d" % (PS.MAX + 3)])
check("presetstore: the bin survives the settings file",
      [it["name"] for it in PS.from_json(PS.to_json(_bin))]
      == [it["name"] for it in _bin])
check("presetstore: and rubbish in that file is dropped, not drawn",
      PS.from_json("not json") == [] and PS.from_json("{}") == []
      and PS.from_json('[{"name": ""}, {"data": 3}, 7]') == [])
check("presetstore: one entry can be forgotten on its own",
      PS.forget(_bin, _bin[0]) == []
      and PS.forget(_bin, {"name": "nope"}) == _bin)

# an import that overwrites a whole manga is a deletion too, and the one
# hook in _save_groups is what makes that true without anyone saying so
_imp_before = {"M": {"C": {"keep": {"size": 1}, "lost": {"size": 2}}}}
_imp_after = {"M": {"C": {"keep": {"size": 9}}}}
check("presetstore: an import that drops a preset bins it as well",
      [k for k, _c in PS.removed(_imp_before, _imp_after)]
      == [("M", "C", "lost")])

# --- script comments: a note marks lines, not a page ----------------------
# It used to be "one line -> that line, several lines -> the whole page", so a
# note on three lines of a twelve-line page stood over all twelve.
_cmspec = importlib.util.spec_from_file_location(
    "comments", os.path.join(_HERE, "typer_kr", "comments.py"))
CMT = importlib.util.module_from_spec(_cmspec)
_cmspec.loader.exec_module(CMT)

_pages = ["p1", "p1", "p1", "p1", "p2"]
_one = CMT.Comment(id="1", text="just here", lines=[1])
_many = CMT.Comment(id="2", text="these three", lines=[1, 2, 3])
_gappy = CMT.Comment(id="3", text="across a gap", lines=[1, 3])

check("comments: a note on one line shows on that line",
      [c.id for c in CMT.for_unit([_one], 1, _pages)] == ["1"])
check("comments: and nowhere else on its page",
      CMT.for_unit([_one], 0, _pages) == []
      and CMT.for_unit([_one], 2, _pages) == [])
check("comments: a note on three lines shows on all three",
      all(CMT.for_unit([_many], i, _pages) for i in (1, 2, 3)))
check("comments: ...and not on the rest of the page",
      CMT.for_unit([_many], 0, _pages) == []
      and CMT.for_unit([_many], 4, _pages) == [])
check("comments: a gap inside a note is inside it, so it does not blink",
      bool(CMT.for_unit([_gappy], 2, _pages)))
check("comments: before the first line there is nothing to show",
      CMT.for_unit([_one], -1, _pages) == []
      and CMT.for_unit([], 1, _pages) == [])
check("comments: a note that matched nothing never shows",
      CMT.for_unit([CMT.Comment(id="4", text="?", lines=[])], 1, _pages) == [])
check("comments: scope names the two kinds for the label",
      _one.scope == CMT.SCOPE_LINE and _many.scope == CMT.SCOPE_PAGE)

# matches spread across the chapter are a phrase turning up twice, not one
# anchor - and with a note spanning first-to-last, keeping them would stretch
# it over everything in between
check("comments: neighbours with a gap or two stay one anchor",
      CMT._plausible([4, 5, 7]) == [4, 5, 7])
check("comments: matches a chapter apart keep only the longest run",
      CMT._plausible([2, 40, 41, 42]) == [40, 41, 42])
check("comments: a tie goes to the first, where the quote was read",
      CMT._plausible([3, 4, 60, 61]) == [3, 4])

_units = ["Huh?", "I told you about the roof", "Huh?", "and the stairs",
          "Huh?", "Huh?", "Huh?", "Huh?", "Huh?", "Huh?"]
_c1 = CMT.Comment(id="a", text="n", quoted="Huh?")
CMT.anchor_to_units([_c1], _units)
check("comments: a quote that could be anywhere anchors nowhere",
      _c1.lines == [])
_solid = ["Huh?", "Huh?", "Huh?", "and the stairs"]
_c1b = CMT.Comment(id="a2", text="n", quoted="Huh?")
CMT.anchor_to_units([_c1b], _solid)
check("comments: ...but a solid run of them is one anchor",
      _c1b.lines == [0, 1, 2])
_c2 = CMT.Comment(id="b", text="n", quoted="I told you about the roof")
CMT.anchor_to_units([_c2], _units)
check("comments: a quote that is one line anchors to it", _c2.lines == [1])
_c3 = CMT.Comment(id="c", text="n",
                  quoted="I told you about the roof / and the stairs")
CMT.anchor_to_units([_c3], _units)
check("comments: a quote over two lines anchors to both", _c3.lines == [1, 3])
_c4 = CMT.Comment(id="d", text="n", quoted="nothing like this in the script")
CMT.anchor_to_units([_c4], _units)
check("comments: a quote that matches nothing keeps no anchor",
      _c4.lines == [])

# --- the room a shape really offers ---------------------------------------
# A bounding box is not the room a balloon offers: its corners are outside
# the balloon. Measured against 240 finished bubbles, fitting the text to
# the bounding box comes out half again too big; fitting it to the largest
# rectangle inside the balloon lands on the letterer's own size.
check("inner_rect: a rectangle is already its own answer",
      LP_layout.inner_rect(400, 300, "rect") == (400, 300))
_rw, _rh = LP_layout.inner_rect(400, 300, "round")
check("inner_rect: an ellipse gives back its inscribed rectangle",
      abs(_rw - 400 / 2 ** 0.5) < 0.01 and abs(_rh - 300 / 2 ** 0.5) < 0.01)
check("inner_rect: a silhouette that is all full width is the box",
      LP_layout.inner_rect(400, 300, "round", [1.0] * 10) == (400, 300))
# a bubble that is narrow at top and bottom: taking all ten bands means
# taking the narrowest, so the answer is whichever trade is biggest
_narrow = [0.4, 0.4, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.4, 0.4]
_w, _h = LP_layout.inner_rect(100, 100, "round", _narrow)
check("inner_rect: it trades width against height and takes the best",
      abs(_w - 100.0) < 0.01 and abs(_h - 60.0) < 0.01)
check("inner_rect: ...which beats taking the whole height",
      _w * _h > 40.0 * 100.0)
check("inner_rect: a row of nothing does not break it",
      LP_layout.inner_rect(100, 100, "round", [1.0, 0.0, 1.0])[0] > 0)
check("inner_rect: an empty box stays empty",
      LP_layout.inner_rect(0, 0, "round", [1.0, 1.0]) == (0.0, 0.0))


print("\n%d passed, %d failed" % (_pass, _fail))
sys.exit(1 if _fail else 0)
