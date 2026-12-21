# -*- coding: utf-8 -*-
"""Integration tests for the Krita-bound module (typer_kr/typer_kr.py).

A fake `krita` module + an offscreen Qt app let the real code run headless:
the insert path is exercised end to end and the SVG it hands to Krita is
captured and inspected; the font picker and the Excel importer are tested too.

Run:  python test_integration.py     (PyQt5 required; no real Krita needed)
"""
import json
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))
_pass = _fail = 0


def check(name, cond):
    global _pass, _fail
    if cond:
        _pass += 1
        print("  ok   " + name)
    else:
        _fail += 1
        print("  FAIL " + name)


# --- offscreen Qt + a fake `krita` module -----------------------------------
# binding-agnostic + must NOT import the typer_kr package yet (that pulls in
# `krita`, which is faked further down) — so import straight from PyQt6/PyQt5.
try:
    try:
        from PyQt6.QtWidgets import QApplication, QWidget, QDockWidget
        from PyQt6.QtGui import QColor
    except ImportError:
        from PyQt5.QtWidgets import QApplication, QWidget, QDockWidget
        from PyQt5.QtGui import QColor
    _app = QApplication.instance() or QApplication([])
except Exception as e:                          # pragma: no cover
    print("Qt unavailable, skipping integration tests:", e)
    sys.exit(0)


class _FakeNode:
    def __init__(self, kind="vector"):
        self.svg = None
        self.kind = kind
        self.pixels = None
        self.inherit_alpha = None
        self._kids = []

    def addShapesFromSvg(self, svg):
        self.svg = svg
        return True

    def addChildNode(self, node, above):
        self._kids.append(node)
        return True

    def childNodes(self):
        return list(self._kids)

    def setPixelData(self, buf, x, y, w, h):
        self.pixels = (len(buf), x, y, w, h)
        return True

    def setInheritAlpha(self, value):        # clip-to-layer-below (vector mode)
        self.inherit_alpha = value
        return True


class _FakeSelection:
    def __init__(self, x=100, y=50, w=40, h=20):
        self._x, self._y, self._w, self._h = x, y, w, h

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def pixelData(self, x, y, w, h):
        return bytes([255]) * (w * h)               # fully selected


class _FakeDoc:
    def __init__(self, w=800, h=600):
        self._w, self._h = w, h
        self.last = None
        self.sel = None
        self._root = _FakeNode("root")

    def width(self):
        return self._w

    def height(self):
        return self._h

    def selection(self):
        return self.sel

    def rootNode(self):
        return self._root

    def createVectorLayer(self, label):
        n = _FakeNode("vector")
        self.last = n
        return n

    def createNode(self, name, typ):            # raster (paint) insert path
        n = _FakeNode(typ)
        self.last = n
        return n

    def createGroupLayer(self, name):           # 'keep vector' clip path
        n = _FakeNode("grouplayer")
        self.last = n
        return n

    def setSelection(self, sel):
        self.sel = sel

    def setActiveNode(self, node):
        return None

    def waitForDone(self):
        return None

    def refreshProjection(self):
        return None

    def nodeByName(self, name):
        return None

    def topLevelNodes(self):
        return []


class _App:
    def __init__(self):
        self._doc = None
        self._settings = {}                      # (group, key) -> value
        # a second layer the suite's _settings.clear() does not reach, for the
        # handful of values that have to hold for the whole run
        self._defaults = {}

    def activeDocument(self):
        return self._doc

    def readSetting(self, group, key, default=""):
        if (group, key) in self._settings:
            return self._settings[(group, key)]
        return self._defaults.get((group, key), default)

    def writeSetting(self, group, key, val):
        self._settings[(group, key)] = val

    def addDockWidgetFactory(self, factory):     # called by register()
        return None

    def activeWindow(self):                      # used while building the docker
        return None

    def action(self, *a):
        return None

    def notifier(self):
        return _Notifier()


class _Notifier:
    def imageCreated(self):
        return self

    def connect(self, *a):
        return None


_krita = types.ModuleType("krita")
_KR_APP = _App()


class _Krita:
    @classmethod
    def instance(cls):
        return _KR_APP


_DockPosition = type("DockPosition", (object,), {"DockRight": 1, "DockLeft": 0})
_krita.Krita = _Krita
# Real Krita DockWidget extends QDockWidget (setWidget/widget), so the stub must
# too — otherwise building the full TyperDocker fails on self.setWidget(...).
_krita.DockWidget = type("DockWidget", (QDockWidget,), {})
_krita.DockWidgetFactory = type(
    "DockWidgetFactory", (object,),
    {"__init__": lambda self, *a, **k: None})
_krita.DockWidgetFactoryBase = type("DockWidgetFactoryBase", (object,),
                                    {"DockPosition": _DockPosition})
class _StubSelection:
    """Enough of Krita's Selection for the batch path: a rectangle that can be
    overwritten with an elliptical mask, and read back the way _sel_shape and
    insert_text_layer read it."""

    def __init__(self):
        self._x = self._y = self._w = self._h = 0
        self._data = b""

    def select(self, x, y, w, h, _value=255):
        self._x, self._y, self._w, self._h = int(x), int(y), int(w), int(h)
        self._data = bytes([255]) * (self._w * self._h)

    def setPixelData(self, data, x, y, w, h):
        self._x, self._y, self._w, self._h = int(x), int(y), int(w), int(h)
        self._data = bytes(data)

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def pixelData(self, x, y, w, h):
        if len(self._data) >= w * h:
            return self._data
        return bytes([255]) * (w * h)


_krita.Selection = _StubSelection
sys.modules["krita"] = _krita

sys.path.insert(0, _HERE)
try:
    from typer_kr._qt import (QAbstractItemView, Qt, QLineEdit, QKeyEvent,
                              QEvent)
    import typer_kr.typer_kr as TK
    import typer_kr.langpair as LP
    import typer_kr.credits as CR_MOD
    imported = True
except Exception as e:                          # pragma: no cover
    imported = False
    print("  FAIL  could not import typer_kr.typer_kr:", e)
    import traceback
    traceback.print_exc()

check("typer_kr module imports headless (with a fake krita)", imported)

# Every docker queues a what's-new check for the next turn of the event loop.
# Left due, the twenty-odd dockers this suite builds would all fire theirs when
# the pending deletes are flushed at the end and nest modal dialogs until the
# process dies. So the suite starts out having seen this version; the block that
# tests the feature sets it back deliberately.
if imported:
    _KR_APP._defaults[("typer_kr", "seenVersion")] = TK.VERSION
    # every docker would otherwise start a version check: twenty-odd real
    # requests to GitHub per run. The block that tests it enables it
    # explicitly, with the fetch stubbed.
    _KR_APP._defaults[("typer_kr", "updateCheck")] = "false"
if not imported:
    print("\n%d passed, %d failed" % (_pass, _fail + 1))
    sys.exit(1)

# =====================================================================
# insert_text_layer end to end (capture the SVG handed to Krita)
# =====================================================================
print("--- insert path (captured SVG) ---")


def insert(**kw):
    doc = _FakeDoc(800, 600)
    _KR_APP._doc = doc
    base = dict(line="THAT HE PISSES ME OFF, BUT", font_family="Arial",
                font_px=72, color=QColor(0, 0, 0), auto_fit=True, max_px=72,
                padding_frac=0.1, line_spacing=1.0, align="center",
                valign="middle", layer_index=1, box=(100, 100, 320, 320))
    base.update(kw)
    ok, key, fmt = TK.insert_text_layer(
        base.pop("line"), base.pop("font_family"), base.pop("font_px"),
        base.pop("color"), base.pop("auto_fit"), base.pop("max_px"),
        base.pop("padding_frac"), base.pop("line_spacing"), **base)
    return ok, key, (doc.last.svg if doc.last else None)


ok, key, svg = insert(outline=True, outline_color=QColor(255, 255, 255),
                      outline_px=6)
check("insert succeeds and hands an <svg> to Krita",
      ok and svg and svg.lstrip().startswith("<svg"))
check("single outline -> 2 text layers (outline + fill)",
      svg and svg.count("<text") == 2)

ok, key, svg = insert(outline=True, outline_color=QColor(255, 255, 255),
                      outline_px=6, outline2_color=QColor(0, 0, 0),
                      outline2_px=14)
check("double outline -> 3 text layers (outer + inner + fill)",
      svg and svg.count("<text") == 3)
check("double outline stroke widths are outer=14, inner=6 (no doubling)",
      svg and 'stroke-width="14' in svg and 'stroke-width="6' in svg)

# ...and two was only ever a number somebody picked. A list of any length
# goes the same way: one text copy per ring, widest laid down first so a
# narrow one is not buried by a wider one.
ok, key, svg = insert(outline=True, outline_color=QColor(255, 255, 255),
                      outline_px=6,
                      rings=[("#ffffff", 4), ("#ff0000", 9),
                             ("#000000", 15), ("#00ff00", 22)])
check("four outlines -> 5 text layers (four rings + fill)",
      svg and svg.count("<text") == 5)
check("...all four widths are there",
      svg and all('stroke-width="%d' % w in svg for w in (4, 9, 15, 22)))
check("...and they are laid down widest first",
      svg and (svg.index('stroke-width="22') < svg.index('stroke-width="15')
               < svg.index('stroke-width="9') < svg.index('stroke-width="4')))
check("the handed-in list wins over the two old arguments",
      svg and 'stroke-width="6' not in svg)
ok, key, svg = insert(outline=False, outline_color=QColor(255, 255, 255),
                      outline_px=6, rings=[("#fff", 4), ("#000", 9)])
check("outlines switched off switches ALL of them off",
      svg and svg.count("<text") == 1)

ok, key, svg = insert(outline=False, outline_color=QColor(255, 255, 255),
                      outline_px=0)
check("no outline -> a single fill text layer",
      svg and svg.count("<text") == 1)

# the 2nd outline is coupled to the outline switch: outline off -> no 2nd
# outline either, even when its width is set
ok, key, svg = insert(outline=False, outline_color=QColor(255, 255, 255),
                      outline_px=6, outline2_color=QColor(0, 0, 0),
                      outline2_px=14)
check("outline OFF drops the 2nd outline too (only the fill remains)",
      svg and svg.count("<text") == 1)

# A pattern-filled or soft/blurred outline can't be a Krita vector paint, so
# those styles must route the insert onto a RASTER (paint) layer instead; a
# plain outline stays a vector text layer.
from typer_kr._qt import QImage as _QImage


def insert_node(**kw):
    doc = _FakeDoc(800, 600)
    _KR_APP._doc = doc
    base = dict(line="THAT HE PISSES ME OFF, BUT", font_family="Arial",
                font_px=72, color=QColor(0, 0, 0), auto_fit=True, max_px=72,
                padding_frac=0.1, line_spacing=1.0, align="center",
                valign="middle", layer_index=1, box=(100, 100, 320, 320))
    base.update(kw)
    ok, key, fmt = TK.insert_text_layer(
        base.pop("line"), base.pop("font_family"), base.pop("font_px"),
        base.pop("color"), base.pop("auto_fit"), base.pop("max_px"),
        base.pop("padding_frac"), base.pop("line_spacing"), **base)
    return ok, doc.last


_pat = _QImage(8, 8, _QImage.Format.Format_ARGB32)
_pat.fill(QColor(200, 50, 50).rgb())
ok, node = insert_node(outline=True, outline_color=QColor(255, 255, 255),
                       outline_px=8, pattern_img=_pat)
check("pattern-filled outline routes onto a raster paint layer",
      ok and node is not None and node.kind == "paintlayer"
      and node.pixels is not None)
ok, node = insert_node(outline=True, outline_color=QColor(255, 255, 255),
                       outline_px=4, soft=True, soft_color=QColor(0, 0, 0),
                       soft_px=3, soft_blur=8)
check("soft/blurred outline routes onto a raster paint layer",
      ok and node is not None and node.kind == "paintlayer")
ok, node = insert_node(outline=True, outline_color=QColor(255, 255, 255),
                       outline_px=6)
check("a plain outline (no pattern/soft) stays a vector text layer",
      ok and node is not None and node.kind == "vector")
ok, node = insert_node(fill_pattern=_pat)
check("a pattern TEXT FILL routes onto a raster paint layer",
      ok and node is not None and node.kind == "paintlayer")

# 'keep text as vector': a fill pattern with vector_clip makes a GROUP holding
# an editable vector text layer + a pattern paint layer set to inherit-alpha
_vdoc = _FakeDoc(800, 600)
_KR_APP._doc = _vdoc
ok, key, _f = TK.insert_text_layer(
    "HELLO", "Arial", 48, QColor(0, 0, 0), True, 48, 0.1, 1.0,
    align="center", layer_index=1, box=(100, 100, 320, 220),
    fill_pattern=_pat, fill_scale=100, vector_clip=True)
_groups = [n for n in _vdoc._root.childNodes() if n.kind == "grouplayer"]
check("vector_clip fill pattern creates a group layer", ok and len(_groups) == 1)
if _groups:
    _kids = _groups[0].childNodes()
    _kinds = [k.kind for k in _kids]
    check("group holds an editable vector text layer (with SVG)",
          any(k.kind == "vector" and k.svg for k in _kids))
    check("group holds a pattern paint layer set to inherit-alpha",
          any(k.kind == "paintlayer" and k.inherit_alpha is True for k in _kids))
# vertical text keeps the vector path even if a pattern is set (raster is H-only)
ok, node = insert_node(outline=True, outline_color=QColor(255, 255, 255),
                       outline_px=6, pattern_img=_pat, vertical=True)
check("vertical text ignores the raster path (vector only)",
      ok and node is not None and node.kind == "vector")

# no document -> a clean failure, not a crash
_KR_APP._doc = None
ok, key, _f = TK.insert_text_layer("HI", "Arial", 40, QColor(0, 0, 0), True,
                                   40, 0.1, 1.0, box=None)
check("no active document -> (False, 'st_no_doc')",
      ok is False and key == "st_no_doc")

# =====================================================================
# FontPicker: case-insensitive match + adopt an uninstalled name
# =====================================================================
print("--- font picker ---")
fp = TK.FontPicker()
fp._all = ["Anime Ace 2", "CC Wild Words", "Comic Sans MS"]
fp._recents = []
fp._rebuild()

fp.setCurrentFamily("anime ace 2")               # wrong case
check("font picker matches case-insensitively",
      fp.currentFamily() == "Anime Ace 2")

fp.setCurrentFamily("CC Wild Words")             # exact
check("font picker exact match works",
      fp.currentFamily() == "CC Wild Words")

fp.setCurrentFamily("Totally Not Installed")     # missing -> adopt the name
check("font picker adopts an uninstalled font name (no silent keep)",
      fp.currentFamily() == "Totally Not Installed")

# =====================================================================
# Excel importer grid reader (real regression fixtures if present)
# =====================================================================
print("--- excel grid reader ---")
_grid = TK._read_xlsx_grid  # noqa: attribute exists
_sample = os.path.join(
    _HERE, "..", "..", "..", "Desktop", "manga scanlation",
    "Houkago no Idol ni wa Himitsu ga aru", "Fonts.xlsx")
if os.path.exists(_sample):
    rows = _grid(_sample)
    # find the header row with a 'Character' column, count characters+fonts
    hdr = char_col = -1
    for i, row in enumerate(rows):
        for j, c in enumerate(row):
            if c.strip().lower() == "character":
                hdr, char_col = i, j
                break
        if hdr >= 0:
            break
    n_presets = 0
    for row in rows[hdr + 1:] if hdr >= 0 else []:
        if char_col < len(row) and row[char_col].strip():
            n_presets += sum(1 for j in range(char_col + 1, len(row))
                             if j < len(row) and row[j].strip())
    check("real font-guide xlsx: header found + presets parsed",
          hdr >= 0 and n_presets >= 10)
else:
    check("excel grid reader is callable (sample file not present)",
          callable(_grid))

# =====================================================================
# Session persistence: save open tabs + progress, reopen them next start
# =====================================================================
print("--- session persistence ---")
from typer_kr._qt import QTabBar


class _FakeDocker:
    """Borrows the real save/restore methods, bound to a minimal object that
    only carries the state those methods touch."""
    _save_sessions = TK.TyperDocker._save_sessions
    _restore_sessions = TK.TyperDocker._restore_sessions

    def __init__(self):
        self._sessions = []
        self._next_sid = 1
        self._active_sid = None
        self.script_tabs = QTabBar()
        self._restored_sid = None

    def _session_index(self, sid):
        for i, s in enumerate(self._sessions):
            if s["id"] == sid:
                return i
        return -1

    def _snapshot_active(self):
        pass

    def _restore_by_sid(self, sid):
        self._restored_sid = sid

    def _schedule_session_save(self):
        pass

    def _tr(self, k):
        return k


_KR_APP._settings.clear()
d = _FakeDocker()
d._sessions = [
    {"id": 1, "name": "Chapter A", "path": "/a.txt", "text": "JP\nEN",
     "pairs": [("JP", "EN")], "pair_pages": [0], "pages": ["Page 1"],
     "index": 0, "done": {0}, "comments": []},
    {"id": 2, "name": "Chapter B", "path": "", "text": "hi there",
     "pairs": [("", "hi there")], "pair_pages": [0], "pages": [],
     "index": 0, "done": set(), "comments": []},
    {"id": 3, "name": "Untitled", "path": "", "text": "",  # empty -> skipped
     "pairs": [], "pair_pages": [], "pages": [], "index": 0,
     "done": set(), "comments": []},
]
d._active_sid = 2
for s in d._sessions:
    ti = d.script_tabs.addTab(s["name"])
    d.script_tabs.setTabData(ti, s["id"])
d._save_sessions()
check("saving writes the sessions setting",
      ("typer_kr", "sessions") in _KR_APP._settings)

# a fresh docker restores from that setting
d2 = _FakeDocker()
restored = d2._restore_sessions()
check("restore reports success", restored is True)
check("empty untitled tab is skipped, 2 real tabs restored",
      len(d2._sessions) == 2)
check("names + paths + text survive the round-trip",
      d2._sessions[0]["name"] == "Chapter A"
      and d2._sessions[0]["path"] == "/a.txt"
      and d2._sessions[0]["text"] == "JP\nEN")
check("parsed pairs come back as tuples",
      d2._sessions[0]["pairs"] == [("JP", "EN")])
check("progress (done marks + index) survives",
      d2._sessions[0]["done"] == {0} and d2._sessions[0]["index"] == 0)
check("the previously active tab is reactivated",
      d2._restored_sid is not None
      and d2._sessions[d2._session_index(d2._restored_sid)]["name"]
      == "Chapter B")

# no saved sessions -> restore is a clean no-op (caller then opens Untitled)
_KR_APP._settings.pop(("typer_kr", "sessions"), None)
check("no saved sessions -> restore returns False",
      _FakeDocker()._restore_sessions() is False)


# --- the font search: favourites first, each row in its own font -----------
try:
    from typer_kr.fontfav_ui import FontSearchDialog as _FSD
    _fams = ["Arial", "CC Wild Words", "Courier New", "Impact"]
    _dlg = _FSD(None, lambda k: k, _fams, stars=set(["cc wild words"]),
                preview=True)
    check("the search lists every font it was given",
          _dlg.list.count() == len(_fams))
    check("a favourite is marked, and still searchable by its plain name",
          "\u2605" in _dlg.list.item(1).text()
          and _dlg.list.item(1).data(Qt.ItemDataRole.UserRole)
          == "CC Wild Words")
    check("with the preview on, a row is drawn in its own font",
          _dlg.list.item(0).font().family() == "Arial"
          and _dlg.list.item(3).font().family() == "Impact")
    check("...and every row keeps one height, so the list does not jump",
          len(set(_dlg.list.item(i).sizeHint().height()
                  for i in range(_dlg.list.count()))) == 1)

    _seen = []
    _dlg2 = _FSD(None, lambda k: k, _fams, preview=False,
                 on_preview=_seen.append)
    check("switched off, the rows are left in the panel's own font",
          _dlg2.list.item(0).font().family() != "Arial")
    _dlg2.preview_chk.setChecked(True)
    check("turning it on draws them",
          _dlg2.list.item(0).font().family() == "Arial")
    check("...and the choice is handed back to be remembered",
          _seen == [True])
    _dlg2.preview_chk.setChecked(False)
    check("turning it off takes it back",
          _dlg2.list.item(0).font().family() != "Arial" and _seen == [True,
                                                                      False])
    _dlg3 = _FSD(None, lambda k: k, _fams)
    check("without the switch there is no checkbox and no preview",
          _dlg3.preview_chk is None
          and _dlg3.list.item(0).font().family() != "Arial")
    _dlg.close()
    _dlg2.close()
    _dlg3.close()
except Exception:                                   # pragma: no cover
    check("font-search preview test ran", False)
    import traceback
    traceback.print_exc()

# --- the fit follows the selection's outline -------------------------------
class _ShapedSelection:
    """A selection that is actually a shape, not a full rectangle."""

    def __init__(self, x, y, w, h, disc=True):
        self._x, self._y, self._w, self._h, self._disc = x, y, w, h, disc

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def pixelData(self, x, y, w, h):
        if not self._disc:
            return bytes([255]) * (w * h)
        # an oval with its lower left bitten off: lopsided on purpose, so
        # the lines below the middle have to move right. A symmetric disc
        # would place its lines exactly where the ellipse does - correctly,
        # and without telling us whether the shape was read at all.
        d = bytearray(w * h)
        for yy in range(h):
            for xx in range(w):
                dx = (xx - (w - 1) / 2.0) / (w / 2.0)
                dy = (yy - (h - 1) / 2.0) / (h / 2.0)
                if dx * dx + dy * dy > 1.0:
                    continue
                if yy > h * 0.55 and xx < w * 0.45:
                    continue
                d[yy * w + xx] = 255
        return bytes(d)


def _insert_with_sel(disc, **kw):
    doc = _FakeDoc(800, 600)
    doc.sel = _ShapedSelection(100, 100, 320, 320, disc)
    _KR_APP._doc = doc
    base = dict(line="THANK GOODNESS, SOMEONE I KNOW IN THIS TOWN",
                font_family="Arial", font_px=72, color=QColor(0, 0, 0),
                auto_fit=True, max_px=72, padding_frac=0.1, line_spacing=1.0,
                align="center", valign="middle", layer_index=1,
                box=(100, 100, 320, 320), shape="ellipse")
    base.update(kw)
    ok, key, fmt = TK.insert_text_layer(
        base.pop("line"), base.pop("font_family"), base.pop("font_px"),
        base.pop("color"), base.pop("auto_fit"), base.pop("max_px"),
        base.pop("padding_frac"), base.pop("line_spacing"), **base)
    return ok, (doc.last.svg if doc.last else None)


def _xs(svg):
    import re as _re
    return [float(v) for v in _re.findall(r'\sx="([-0-9.]+)"', svg or "")]


_ok_rect, _svg_rect = _insert_with_sel(False)
_ok_disc, _svg_disc = _insert_with_sel(True)
check("both inserts go through", _ok_rect and _ok_disc)
check("a shaped selection lays the line out differently than a marquee",
      _svg_rect != _svg_disc)
_xr, _xd = _xs(_svg_rect), _xs(_svg_disc)
check("...and a line in the narrow part is pushed off the box centre",
      len(set(_xd)) > 1)
check("every line still starts inside the box",
      _xd and all(100 <= x <= 420 for x in _xd))
_ok_round, _svg_round = _insert_with_sel(True, shape="rect")
check("a square box is left alone: no shape is read for it",
      _xs(_svg_round) and len(set(_xs(_svg_round))) >= 1
      and _svg_round != _svg_disc)

# --- Font-favourites panel (Qt widget, headless) ---------------------------
try:
    from typer_kr.fontfav_ui import FontFavoritesPanel
    _ff_blob = {"v": ""}
    _ff_applied = {"fam": None}
    _ff_panel = FontFavoritesPanel(
        families_fn=lambda: ["Arial", "CC Wild Words", "Anime Ace 2"],
        apply_fn=lambda f: _ff_applied.__setitem__("fam", f),
        load_fn=lambda: _ff_blob["v"],
        save_fn=lambda t: _ff_blob.__setitem__("v", t),
        tr=lambda k: k,
        current_font_fn=lambda: "CC Wild Words")
    check("favourites panel builds headless", _ff_panel is not None)
    _ff_panel.add_favorite("CC Wild Words", ["Dialog", "SFX"])
    _ff_panel.add_favorite("Anime Ace 2", ["Dialog"])
    check("adding favourites persists via save_fn", "CC Wild Words" in _ff_blob["v"])
    check("both favourites show in the list", _ff_panel.list.count() == 2)
    from typer_kr.fontfav_ui import _FontItemDelegate as _FFDel
    check("favourites list uses the per-font delegate (shows faces, stays fast)",
          isinstance(_ff_panel.list.itemDelegate(), _FFDel)
          and _ff_panel.list.uniformItemSizes())
    # category filter narrows to the SFX-tagged font
    _sfx_i = next((i for i in range(_ff_panel.cat_combo.count())
                   if _ff_panel.cat_combo.itemData(i) == "SFX"), None)
    check("SFX category is offered in the filter", _sfx_i is not None)
    _ff_panel.cat_combo.setCurrentIndex(_sfx_i)
    check("category filter narrows the list to 1", _ff_panel.list.count() == 1)
    # applying routes the family out through apply_fn
    _ff_panel.list.setCurrentRow(0)
    _ff_panel._apply_current()
    check("applying a favourite calls apply_fn with the family",
          _ff_applied["fam"] == "CC Wild Words")
    # a fresh panel reads the same persisted blob back AND restores the last
    # filter the user left on (SFX category → 1 match)
    _ff_panel2 = FontFavoritesPanel(
        families_fn=lambda: [], apply_fn=lambda f: None,
        load_fn=lambda: _ff_blob["v"], save_fn=lambda t: None, tr=lambda k: k)
    check("a new panel restores the last category filter (SFX → 1 match)",
          _ff_panel2.cat_combo.currentData() == "SFX"
          and _ff_panel2.list.count() == 1)
    # clearing the filter reveals both favourites again
    _ff_panel2.cat_combo.setCurrentIndex(0)
    check("clearing the filter shows both favourites again",
          _ff_panel2.list.count() == 2)
    # import/export + missing-font detection are wired
    check("panel exposes import/export buttons",
          hasattr(_ff_panel, "import_btn") and hasattr(_ff_panel, "export_btn"))
    check("panel has a right-click handler + missing-fonts dialog",
          hasattr(_ff_panel, "_list_context_menu")
          and hasattr(_ff_panel, "show_missing_fonts_dialog"))
    _miss = _ff_panel._store.missing_fonts(["Arial"])
    check("missing_fonts flags favourites that aren't installed",
          "CC Wild Words" in _miss and "Anime Ace 2" in _miss)
    # preview-size slider: bigger faces, remembered across panels
    check("panel offers a preview-size slider defaulting to the face size",
          hasattr(_ff_panel, "size_slider")
          and _ff_panel.size_slider.value() == _ff_panel._face_px)
    _ff_panel.size_slider.setValue(44)
    check("dragging the slider grows the delegate's face size + drops the cache",
          _ff_panel._face_px == 44
          and _ff_panel.list.itemDelegate()._size() == 44
          and not _ff_panel._face_cache)
    _ff_panel3 = FontFavoritesPanel(
        families_fn=lambda: [], apply_fn=lambda f: None,
        load_fn=lambda: _ff_blob["v"], save_fn=lambda t: None, tr=lambda k: k)
    check("a new panel restores the chosen preview size",
          _ff_panel3._face_px == 44)
    # perf: a tinted face is cached per (family, colour) — same colour reuses it
    from typer_kr._qt import QColor as _QC
    _c1, _c2 = _QC(200, 200, 200), _QC(255, 255, 255)
    check("tinting a face caches the result (reused on the next repaint)",
          _ff_panel3._tinted_face("Arial", _c1)
          is _ff_panel3._tinted_face("Arial", _c1))
    check("a different text colour makes its own tinted copy",
          _ff_panel3._tinted_face("Arial", _c2)
          is not _ff_panel3._tinted_face("Arial", _c1))
    # memory: the face/tint caches are bounded — oldest (off-screen) evicted
    import typer_kr.fontfav_ui as _FFUImod
    _old_max = _FFUImod._FACE_CACHE_MAX
    try:
        _FFUImod._FACE_CACHE_MAX = 20
        for _i in range(120):
            _fam = "Fam%03d" % _i
            _ff_panel3._ensure_face(_fam)
            _ff_panel3._tinted_face(_fam, _c1)
        check("face + tint caches stay bounded under the cap (no leak)",
              len(_ff_panel3._face_cache) <= 20
              and len(_ff_panel3._tint_cache) <= 20)
        check("eviction drops the oldest face and keeps the newest",
              "Fam000" not in _ff_panel3._face_cache
              and "Fam119" in _ff_panel3._face_cache)
    finally:
        _FFUImod._FACE_CACHE_MAX = _old_max
except Exception as _ff_e:                          # pragma: no cover
    check("font-favourites panel smoke test ran", False)
    import traceback
    traceback.print_exc()

# --- Font properties window (Qt widget, headless) --------------------------
try:
    from typer_kr import fontprops_ui as _FPU
    from typer_kr._qt import Qt as _FPQt
    from typer_kr.fontfav_ui import _FALLBACK as _FF_STR
    _fp_groups = {
        "Chainsaw Man": {"Denji": {"normal": {"font": "CC Wild Words"},
                                   "shout": {"font": "CC Wild Words Bold"}},
                         "": {"narration": {"font": "Arial"}}},
        "Berserk": {"Guts": {"normal": {"font": "CC Wild Words"}}},
    }
    _fp_families = ["Arial", "CC Wild Words", "CC Wild Words Bold",
                    "CCWildWords Italic", "Anime Ace 2"]
    _fp = _FPU.FontPropertiesDialog(
        "CC Wild Words", tr=lambda k: k,
        families_fn=lambda: _fp_families,
        categories_fn=lambda f: ["Dialog", "SFX"],
        files_fn=lambda f: [],
        presets_fn=lambda: _fp_groups,
        type_fonts_fn=lambda: {"SFX": "CC Wild Words Bold"})
    check("the properties window has the three tabs, like the shell's",
          _fp.tabs.count() == 3)
    check("the general tab names the font and its cut",
          _fp.v_name.text() == "CC Wild Words"
          and _fp.v_cut.text() == _FPU.FALLBACK["fp_cut_plain"])
    check("...and says it is a favourite, with its categories",
          _fp.v_fav.text() == _FPU.FALLBACK["fp_fav_yes"]
          and "SFX" in _fp.v_cats.text())
    check("the family tab lists every cut of the family",
          _fp.family_list.count() == 3)
    check("...each row drawn in its own font, the open one marked",
          _fp.family_list.item(0).font().family() == "CC Wild Words"
          and _FPU.FALLBACK["fp_this_one"]
          in _fp.family_list.item(0).text())
    check("the presets tab finds every preset that uses the font",
          _fp.used_tree.topLevelItemCount() == 3)
    _rows = [tuple(_fp.used_tree.topLevelItem(i).text(c) for c in range(4))
             for i in range(3)]
    check("...with manga, character and preset name in the row",
          ("Berserk", "Guts", "normal", "CC Wild Words") in _rows
          and ("Chainsaw Man", "Denji", "shout", "CC Wild Words Bold")
          in _rows)
    check("a preset saved without a character shows as the default one",
          not any(r[1] == "" for r in _rows))
    check("the spelling column shows up only because a cut differs",
          not _fp.used_tree.isColumnHidden(3))
    check("a text type set to the family is named too",
          "SFX" in _fp.types_hint.text())

    _fp.set_family("Anime Ace 2")
    check("double-clicking a relative moves the window to that font",
          _fp.v_name.text() == "Anime Ace 2"
          and _fp.family_list.count() == 1)
    check("...and a font in no preset is told so plainly",
          _fp.used_tree.topLevelItemCount() == 0
          and _fp.used_hint.text() == _FPU.FALLBACK["fp_used_none"].format(
              name="Anime Ace 2"))
    check("a column of nothing but the same spelling stays hidden",
          _fp.used_tree.isColumnHidden(3))

    _fp2 = _FPU.FontPropertiesDialog("Arial", tr=lambda k: k,
                                     families_fn=lambda: _fp_families)
    check("without a preset source the tab says so instead of 'unused'",
          _fp2.used_hint.text() == _FPU.FALLBACK["fp_no_presets"]
          and not _fp2.used_tree.isVisible())
    check("a font that is not a favourite says no",
          _fp2.v_fav.text() == _FPU.FALLBACK["fp_fav_no"])
    _fp.close()
    _fp2.close()

    _host = QWidget()
    _w1 = _FPU.open_for("Arial", _host, tr=lambda k: k,
                        families_fn=lambda: _fp_families)
    _w2 = _FPU.open_for("ARIAL", _host, tr=lambda k: k,
                        families_fn=lambda: _fp_families)
    check("asking twice for the same font raises the open window, not a second",
          _w1 is _w2 and len(_host._font_prop_windows) == 1)
    _w1.close()
    _w3 = _FPU.open_for("Arial", _host, tr=lambda k: k,
                        families_fn=lambda: _fp_families)
    check("once it is closed, asking again opens a fresh one",
          _w3 is not _w1 and len(_host._font_prop_windows) == 1)
    _w3.close()

    _ace_fams = ["Anime Ace", "Anime Ace 2.0 BB", "Anime Ace 2.0 BB Int Bold",
                 "Anime Ace 3 BB", "Anime Ace v3", "Arial"]
    _fp3 = _FPU.FontPropertiesDialog("Anime Ace 2.0 BB", tr=lambda k: k,
                                     families_fn=lambda: _ace_fams)
    _rows = [_fp3.family_list.item(i).text()
             for i in range(_fp3.family_list.count())]
    check("the family tab shows the other versions under their own heading",
          _FPU.FALLBACK["fp_family_rel"] in _rows
          and sum(1 for r in _rows if "Anime Ace" in r) == 5)
    _head = _rows.index(_FPU.FALLBACK["fp_family_rel"])
    check("...below the family's own cuts, and not selectable",
          _head == 1
          and not _fp3.family_list.item(_head).flags()
          & _FPQt.ItemFlag.ItemIsSelectable)
    check("the general tab counts them too",
          "4" in _fp3.v_family.text())
    _fp3.set_family("Arial")
    check("a font with no other version shows no heading",
          _FPU.FALLBACK["fp_family_rel"] not in
          [_fp3.family_list.item(i).text()
           for i in range(_fp3.family_list.count())])
    _fp3.close()

    # a German string that was never written falls back to English in
    # silence, so nothing in the window itself would ever show it missing
    import re as _re
    _de = TK.LANG["de"]

    def _holes(text):
        return sorted(_re.findall(r"\{(\w+)\}", text))

    _untranslated = sorted(k for k in _FPU.FALLBACK if k not in _de)
    check("every string of the properties window is translated into German",
          not _untranslated)
    _mismatch = sorted(k for k in _FPU.FALLBACK if k in _de
                       and _holes(_FPU.FALLBACK[k]) != _holes(_de[k]))
    check("...with the same placeholders, so neither language breaks",
          not _mismatch)

    check("the favourites list offers Properties on the right click",
          "fav_ctx_props" in _FF_STR
          and hasattr(_ff_panel, "show_properties"))
except Exception as _fp_e:                          # pragma: no cover
    check("font-properties window smoke test ran", False)
    import traceback
    traceback.print_exc()

# --- Writing and editing a script in the program ---------------------------
if imported:
    try:
        _ed = TK.TyperDocker()
        _ed.editor.setPlainText("Page 1\none\ntwo\nPage 2\nthree\nfour")
        _ed.analyze()
        check("a pasted script parses into its lines and pages",
              [p[1] for p in _ed._pairs] == ["one", "two", "three", "four"]
              and _ed._pair_pages == ["1", "1", "2", "2"])

        check("an empty script is one button away",
              hasattr(_ed, "new_script_btn"))
        _tabs_before = _ed.script_tabs.count()
        _ed.on_new_script()
        check("...and it opens an empty tab to type into",
              _ed.script_tabs.count() == _tabs_before + 1
              and _ed.editor.toPlainText() == "" and _ed._pairs == [])
        _ed.script_tabs.setCurrentIndex(0)
        check("switching back brings the parsed script with it",
              [p[1] for p in _ed._pairs] == ["one", "two", "three", "four"])

        # editing a line in the table
        check("the table can be edited now, but not by a stray keystroke",
              _ed.table.editTriggers()
              == QAbstractItemView.EditTrigger.EditKeyPressed)
        _ed.table.item(1, 1).setText("TWO!")
        check("a line edited in the table goes into the script itself",
              _ed._pairs[1][1] == "TWO!" and _ed._hand_edited)
        check("...and into what a batch run would place",
              _ed._unit_text(1) == "TWO!")

        # editing it in the field above the preview
        _ed._index = 0
        _ed._show_current()
        _ed.active_edit.setPlainText("ONE!")
        check("a correction in the active field reaches the script too",
              _ed._pairs[0][1] == "ONE!" and _ed._unit_text(0) == "ONE!")
        check("...and the table shows it", _ed.table.item(0, 1).text() == "ONE!")

        # ...but not when the field is showing something else than the line
        _ed._pairs[3] = ("", "Denji: four")
        _ed._index = 3
        _ed._field_verbatim = False          # as auto-character would leave it
        _ed.active_edit.setPlainText("four")
        check("a speaker prefix stripped for the preview is not an edit",
              _ed._pairs[3][1] == "Denji: four")

        # deleting, moving, page breaks
        _ed._done = {0, 3}
        _ed._index = 3
        _ed._delete_line_at(1)
        check("deleting a line moves the marks and the cursor with it",
              [p[1] for p in _ed._pairs] == ["ONE!", "three", "Denji: four"]
              and _ed._done == {0, 2} and _ed._index == 2)
        check("...and the table is rebuilt from the shortened script",
              _ed.table.rowCount() == 3)
        _ed._move_line(0, +1)
        check("moving a line takes its done-mark along",
              _ed._pairs[1][1] == "ONE!" and 1 in _ed._done)

        _ed._toggle_page_break(2, True)
        check("a page break set by hand opens a page there",
              _ed._pair_pages[2] != _ed._pair_pages[1]
              and _ed._pages == LP.rebuild_pages(_ed._pair_pages))
        _ed._toggle_page_break(2, False)
        check("...and taking it away folds the page back",
              _ed._pair_pages[2] == _ed._pair_pages[1])

        # --- one script, three views of it ----------------------------
        # the block above edited lines, so Analyze would ask first - and
        # a modal question in a headless run is a hang, not a failure
        _ed._hand_edited = False
        _ed.editor.setPlainText("Page 1\none\ntwo\nPage 2\nthree\nfour")
        _ed.analyze()
        _ed._bp_batch_refresh()
        _b_lst = _ed.bp_lines_list

        def _brow(unit):
            for _i in range(_b_lst.count()):
                if _b_lst.item(_i).data(Qt.ItemDataRole.UserRole) == unit:
                    return _b_lst.item(_i)
            return None

        _ed.table.item(0, 1).setText("ONE, corrected")
        check("an edit in the Type tab reaches the Batch tab's list",
              "ONE, corrected" in _brow(0).text()
              and _brow(0).data(TK.ScriptLineDelegate.TEXT_ROLE)
              == "ONE, corrected")
        check("...and the script text above, so it is not two scripts",
              "ONE, corrected" in _ed.editor.toPlainText()
              and "\none\n" not in _ed.editor.toPlainText())
        check("...so Analyze has nothing to undo",
              not _ed._hand_edited)
        _ed.analyze()
        check("...which it proves by re-reading the same wording",
              _ed._pairs[0][1] == "ONE, corrected")

        _brow(1).setData(TK.ScriptLineDelegate.TEXT_ROLE, "TWO, corrected")
        check("an edit in the Batch tab reaches the Type tab's table",
              _ed.table.item(1, 1).text() == "TWO, corrected")
        check("...and the script text",
              "TWO, corrected" in _ed.editor.toPlainText())

        # a wording that is in the text twice cannot be patched blind
        _ed.editor.setPlainText("Page 1\nsame\nsame\n")
        _ed.analyze()
        _ed._bp_batch_refresh()
        _ed.table.item(0, 1).setText("changed")
        check("a line whose old wording occurs twice is not guessed at",
              _ed.editor.toPlainText().count("same") == 2
              and _ed._pairs[0][1] == "changed")
        check("...and the label says the text and the lines have parted",
              _ed._hand_edited
              and _ed._tr("hand_edited") in _ed.lbl_script.text())

        check("the label says the lines were edited here",
              _ed._tr("hand_edited") in _ed.lbl_script.text())
        _ed.deleteLater()
    except Exception as _se_e:                      # pragma: no cover
        check("script-editing smoke test ran", False)
        import traceback
        traceback.print_exc()

# --- the font key, the hotkey list and the credits panel -------------------
if imported:
    try:
        _th = TK.TyperDocker()
        check("Ctrl+Space is one of TypeR's own keys",
              any(c == "Ctrl+Space" and m == "open_font_search"
                  for (c, m, _k) in TK.BUILTIN_KEYS))
        check("...and it names a method the docker really has",
              all(callable(getattr(_th, m, None))
                  for (_c, m, _k) in TK.BUILTIN_KEYS))
        check("...with a string for the list, in both languages",
              all(TK.LANG["en"].get(k) and TK.LANG["de"].get(k)
                  for (_c, _m, k) in TK.BUILTIN_KEYS))

        # the hotkey list: TypeR's own plus the user's, with their manga
        _th._keybinds = {"Chainsaw Man": {"A": ["Denji", "Normal"],
                                          "Ctrl+B": ["Makima", "Schrei"]},
                         "Berserk": {"G": ["Guts", "Normal"]}}
        _rows = _th.all_hotkeys()
        check("the list holds TypeR's own keys and the bound ones",
              len(_rows) == len(TK.BUILTIN_KEYS) + 3)
        check("...a preset key says which character and preset it is",
              ("A", "Denji \u00b7 Normal", "Chainsaw Man", None) in _rows)
        check("...and which manga it belongs to, since another may reuse it",
              ("G", "Guts \u00b7 Normal", "Berserk", None) in _rows)
        check("rubbish in the stored bindings is stepped over",
              _th.all_hotkeys.__self__ is _th
              and len(TK.TyperDocker.all_hotkeys(_th)) == len(_rows))
        _th._refresh_keys_table()
        check("the table shows every row",
              _th.keys_table.rowCount() == len(_rows))
        check("...and TypeR's own key sits in a field you can press into",
              isinstance(_th.keys_table.cellWidget(0, 0), TK.KeyChordEdit)
              and _th.keys_table.cellWidget(0, 0).combo()
              == _th._builtin_keys["open_font_search"])
        check("...while a preset key is only shown, not rebound here",
              _th.keys_table.cellWidget(len(TK.BUILTIN_KEYS), 0) is None)
        check("matching still uses Qt's portable spelling",
              "Ctrl+Space" in dict((c, m) for (c, m, _k) in TK.BUILTIN_KEYS))

        # the search over the list: "have I used this key already?"
        def _shown():
            return [r for r in range(_th.keys_table.rowCount())
                    if not _th.keys_table.isRowHidden(r)]
        _th.keys_search.setText("denji")
        check("the search finds a key by the character on it",
              len(_shown()) == 1
              and _th.keys_table.item(_shown()[0], 1).text()
              == "Denji · Normal")
        _th.keys_search.setText("berserk")
        check("...and by the manga it belongs to", len(_shown()) == 1)
        _th.keys_search.setText("ctrl")
        check("...and by the key itself, modifiers included",
              len(_shown()) == len(TK.BUILTIN_KEYS) + 1)
        check("...saying how many of how many matched",
              _th._tr("keys_found").format(n=len(_shown()),
                                           total=_th.keys_table.rowCount())
              == _th.keys_hint.text())
        _th.keys_search.setText("zzz nothing")
        check("a key nobody has says so, instead of an empty table",
              _shown() == [] and _th.keys_hint.text() == _th._tr("keys_free"))
        _th.keys_search.setText("")
        check("clearing it brings the whole list back",
              len(_shown()) == _th.keys_table.rowCount())
        _th.keys_search.setText("guts")
        _th._refresh_keys_table()
        check("...and a rebuild keeps the filter that is typed",
              len(_shown()) == 1)
        _th.keys_search.setText("")

        # rebinding
        class _Field:
            def __init__(self, c):
                self._c = c

            def combo(self):
                return self._c

        _real_confirm = _th._confirm
        _th._on_builtin_key_recorded("open_font_search", _Field("Ctrl+M"))
        check("a new combination is taken and kept",
              _th._builtin_keys["open_font_search"] == "Ctrl+M")
        check("...and the list shows it",
              _th.keys_table.cellWidget(0, 0).combo() == "Ctrl+M")
        # A key somebody already has is a question, not a refusal and not a
        # theft: it says what has it and where, and the answer decides.
        _asked = []
        _th._confirm = lambda title, text: (_asked.append((title, text)),
                                            _answer[0])[1]
        _answer = [False]
        _th._on_builtin_key_recorded("open_font_search", _Field("A"))
        check("a key a preset already owns asks instead of refusing",
              len(_asked) == 1)
        check("...and the question says what has it and where",
              "Denji" in _asked[0][1] and "Chainsaw Man" in _asked[0][1])
        check("...and saying no leaves both bindings alone",
              _th._builtin_keys["open_font_search"] == "Ctrl+M"
              and _th._keybinds["Chainsaw Man"].get("A") is not None)
        _answer[0] = True
        _th._on_builtin_key_recorded("open_font_search", _Field("A"))
        check("...while saying yes gives the key to the new one",
              _th._builtin_keys["open_font_search"] == "A")
        check("...and takes it off the one that had it",
              _th._keybinds["Chainsaw Man"].get("A") is None)
        # put the fixture back for what comes after
        _th._keybinds["Chainsaw Man"]["A"] = ["Denji", "Normal"]
        _th._builtin_keys["open_font_search"] = "Ctrl+M"
        # one of TypeR's own keys is checked too when a PRESET is bound -
        # it would otherwise swallow the key before the preset ever saw it
        _asked[:] = []
        _answer[0] = False
        _conflict = _th.key_owner("Ctrl+M")
        check("the owner lookup finds one of TypeR's own keys",
              _conflict and _conflict["kind"] == "builtin")
        check("...and reports what it does, not just that it is taken",
              _conflict["what"] and _conflict["where"])
        # the same key in ANOTHER manga is not a clash: that is the point of
        # preset keys belonging to a series
        _th._keybinds.setdefault("Chainsaw Man", {})["Q"] = ["Denji", "Normal"]
        _th._keybinds.setdefault("Berserk", {})["Q"] = ["Guts", "Normal"]
        check("the same key in another manga is not reported as a clash",
              _th.key_owner("Q", manga="Berserk",
                            skip_preset=("Guts", "Normal")) is None)
        check("...but the same key twice in ONE manga is",
              (_th.key_owner("Q", manga="Berserk") or {}).get("kind")
              == "preset")
        _th._keybinds["Chainsaw Man"].pop("Q", None)
        _th._keybinds["Berserk"].pop("Q", None)
        _th._confirm = _real_confirm
        _th._on_builtin_key_recorded("open_font_search", _Field(""))
        check("an empty recording changes nothing",
              _th._builtin_keys["open_font_search"] == "Ctrl+M")
        _th.reset_builtin_keys()
        check("the default keys come back",
              _th._builtin_keys["open_font_search"] == "Ctrl+Space")
        check("what is stored survives a reload",
              _th._load_builtin_keys()["open_font_search"] == "Ctrl+Space")

        # a new binding reaches the list without anyone refreshing it
        _th._keybinds["Berserk"]["H"] = ["Guts", "Schrei"]
        _th._save_keybinds()
        check("binding a key updates the list by itself",
              _th.keys_table.rowCount() == len(_rows) + 1)

        _th._refresh_credits_table()
        check("the credits panel lists every feature",
              _th.credits_table.rowCount() == len(CR_MOD.CREDITS))
        check("...with the idea and the writer beside it",
              _th.credits_table.item(0, 1).text()
              and _th.credits_table.item(0, 2).text() == "Claude")
        check("...translated, not as a key",
              "cr_" not in _th.credits_table.item(0, 0).text())
        check("the people behind the names are explained once",
              "Sakushi" in _th.credits_people.text()
              and "KSR" in _th.credits_people.text())
        _th.deleteLater()
    except Exception:                               # pragma: no cover
        check("hotkeys + credits smoke test ran", False)
        import traceback
        traceback.print_exc()

# --- Main-tab order/label integrity (regression) ---------------------------
# A custom, persisted tab order must reorder the *pages* together with the tab
# labels. The old _apply_tab_order blocked the tab bar's signals, so QTabWidget
# never moved its page stack — every tab then showed another tab's content
# (labels 'scrambled', the real Setup page hiding under a wrong label).
if imported:
    try:
        def _build_docker(tab_order):
            # pretend the one-time order repair already ran, so a custom order
            # is honoured (the repair would otherwise clear it on first build)
            _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
            _KR_APP._settings[("typer_kr", "tabOrder")] = tab_order
            return TK.TyperDocker()

        for _order in ("sfx,type,style,setup,bubblr,shapr",
                       "shapr,sfx,fonts,type,style,setup,bubblr", ""):
            _d = _build_docker(_order)
            _bar = _d.main_tabs.tabBar()
            _synced = all(
                _d.main_tabs.widget(i) is _d._tab_pages.get(_bar.tabData(i))
                for i in range(_d.main_tabs.count()))
            check("tab labels match their page content (order=%r)"
                  % (_order or "default"), _synced)
            # the Setup tab is never toggleable, so it must always be present
            check("Setup tab present (order=%r)" % (_order or "default"),
                  _d._tab_index_of("setup") is not None)
            if _order == "":
                check("Setup 'missing favourite fonts' button is present",
                      hasattr(_d, "fav_missing_btn"))
                # the properties window is only useful if the docker actually
                # handed the panel its presets - the panel builds either way,
                # so nothing else here would notice if the wiring broke
                _fp_panel = getattr(_d, "fonts_panel", None)
                check("the docker hands the favourites panel its presets",
                      _fp_panel is not None
                      and isinstance(_fp_panel._presets_fn(), dict)
                      and isinstance(_fp_panel._type_fonts_fn(), dict))
            _d.deleteLater()

        # Robustness: a saved order that names an ABSENT tab (BubblR hidden) and
        # omits a PRESENT one (Fonts) must not shuffle tabs around — the missing
        # id is ignored and the unlisted tab lands at the end, content in sync.
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        for _k in ("enableBatch", "enableSfx", "enableSwap",
                   "enableGiongo"):
            _KR_APP._settings[("typer_kr", _k)] = "true"
        _KR_APP._settings[("typer_kr", "enableBubblr")] = "false"
        _KR_APP._settings[("typer_kr", "tabOrder")] = \
            "type,style,setup,bubblr,shapr,sfx"
        _d = TK.TyperDocker()
        _bar = _d.main_tabs.tabBar()
        _got = [_bar.tabData(i) for i in range(_d.main_tabs.count())]
        check("absent id ignored + unlisted tabs appended at the end",
              _got == ["type", "style", "setup", "shapr", "sfx",
                       "batch", "fonts", "swap", "giongo"])
        check("content stays in sync with a ghost-id order",
              all(_d.main_tabs.widget(i) is _d._tab_pages.get(_bar.tabData(i))
                  for i in range(_d.main_tabs.count())))
        _d.deleteLater()

        # What a brand-new installation starts with. Ten tabs on the first
        # morning is the loudest single reason this is called harder to use
        # than the tool it is modelled on; every one of these is a tick in
        # Setup away.
        for _k in ("enableBubblr", "enableBatch", "enableSfx", "enableSwap",
                   "enableGiongo", "enableShapr", "enableFonts",
                   "tabDefaultsV3", "tabOrder"):
            _KR_APP._settings.pop(("typer_kr", _k), None)
        for _k in TK.TyperDocker._USED_BEFORE_KEYS:
            _KR_APP._settings.pop(("typer_kr", _k), None)
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _fresh = TK.TyperDocker()
        _fb = _fresh.main_tabs.tabBar()
        _ftabs = [_fb.tabData(i) for i in range(_fresh.main_tabs.count())]
        check("a fresh installation starts without the extra tabs",
              not ({"bubblr", "batch", "sfx", "swap", "giongo"}
                   & set(_ftabs)))
        check("...but with TextShapR and Fonts, which were asked for",
              "shapr" in _ftabs and "fonts" in _ftabs)
        check("...and it writes down that the question has been asked",
              _KR_APP._settings.get(("typer_kr", "tabDefaultsV3")) == "done")
        _fresh.deleteLater()
        # ...and somebody who has been using them does not lose them to an
        # update: the old answer is written out as if they had set it
        for _k in ("enableBubblr", "enableBatch", "enableSfx", "enableSwap",
                   "enableGiongo", "tabDefaultsV3"):
            _KR_APP._settings.pop(("typer_kr", _k), None)
        _KR_APP._settings[("typer_kr", "presets")] = "{}"   # an old hand
        _old = TK.TyperDocker()
        _ob = _old.main_tabs.tabBar()
        _otabs = [_ob.tabData(i) for i in range(_old.main_tabs.count())]
        check("an installation that has used TypeR keeps its tabs",
              {"batch", "sfx", "swap", "giongo"}.issubset(set(_otabs)))
        check("...written down explicitly, not left to the default",
              _KR_APP._settings.get(("typer_kr", "enableSfx")) == "true")
        _old.deleteLater()
        # the question is asked once: turning one off afterwards sticks
        _KR_APP._settings[("typer_kr", "enableSfx")] = "false"
        _again = TK.TyperDocker()
        check("...and the migration does not run a second time",
              _again._tab_index_of("sfx") is None)
        _again.deleteLater()
        for _k in TK.TyperDocker._USED_BEFORE_KEYS:
            _KR_APP._settings.pop(("typer_kr", _k), None)

        # One-time repair clears a corrupted order exactly once.
        _KR_APP._settings.pop(("typer_kr", "tabOrderRepairV2"), None)
        _KR_APP._settings[("typer_kr", "enableBubblr")] = "true"
        _KR_APP._settings[("typer_kr", "tabOrder")] = "sfx,fonts,type"
        _d = TK.TyperDocker()
        check("repair clears the saved order once",
              _KR_APP._settings.get(("typer_kr", "tabOrder")) == ""
              and _KR_APP._settings.get(("typer_kr", "tabOrderRepairV2")) == "done")
        _d.deleteLater()
        for _k in ("tabOrder", "tabOrderRepairV2", "enableBubblr"):
            _KR_APP._settings.pop(("typer_kr", _k), None)
    except Exception as _to_e:                      # pragma: no cover
        check("main-tab order regression ran", False)
        import traceback
        traceback.print_exc()

# --- 'Missing fonts' report: gathers from favourites + SFX + main presets --
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _md = TK.TyperDocker()
        check("TypeR version bumped for a real feature update (not 1.7)",
              TK.VERSION != "1.7")
        _sfxf = _md._sfx_fonts()
        check("SFX referenced fonts include the built-in presets",
              "CC Shout Out" in _sfxf and "Creepster" in _sfxf)
        # fonts that are never installed anywhere -> always 'missing'
        _md.fonts_panel.add_favorite("Zzz Fake Face 42", ["Dialog"])
        _md._groups = {"M": {"C": {"p": {"font": "Yyy Fake Face 99"}}}}
        check("missing report flags a favourite that isn't installed",
              "Zzz Fake Face 42" in _md._missing_of(_md._favorite_fonts()))
        _allmiss = _md._missing_of(_md._all_referenced_fonts())
        check("'all missing' spans favourites AND main presets",
              "Zzz Fake Face 42" in _allmiss and "Yyy Fake Face 99" in _allmiss)
        check("missing lists are de-duplicated case-insensitively",
              len(_md._dedup_ci(["Arial", "arial", "ARIAL"])) == 1)
        _md.deleteLater()
    except Exception:                               # pragma: no cover
        check("missing-fonts report ran", False)
        import traceback
        traceback.print_exc()

# --- main characters head the character + preset dropdowns -----------------
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _KR_APP._settings.pop(("typer_kr", "mainChars"), None)
        _mc = TK.TyperDocker()
        _mc._groups = {"Serie": {
            "Zenitsu": {"Normal": {"size": 10}},
            "Denji": {"Normal": {"size": 11}, "Shout": {"size": 30}},
            "aoi": {"Normal": {"size": 12}},
            "Makima": {"Calm": {"size": 13}},
        }}
        _mc._group = "Serie"
        _mc._main_chars_map = {}
        _mc._refresh_chars_combo()
        _plain = [_mc.char_combo.itemText(i)
                  for i in range(_mc.char_combo.count())]
        check("character dropdown is plain alphabetical without main characters",
              _plain == ["aoi", "Denji", "Makima", "Zenitsu"])

        _mc._toggle_main_char("Denji")
        _mc._toggle_main_char("Makima")
        _mc._refresh_chars_combo()
        _texts = [_mc.char_combo.itemText(i)
                  for i in range(_mc.char_combo.count())]
        _datas = [_mc.char_combo.itemData(i)
                  for i in range(_mc.char_combo.count())]
        check("main characters are starred and listed first",
              _texts[:2] == ["★ Denji", "★ Makima"] and _texts[-2:] == ["aoi", "Zenitsu"])
        check("a separator divides main characters from the rest",
              _datas.count(None) == 1 and _datas[2] is None)
        check("item data stays the plain character name",
              [d for d in _datas if d]
              == ["Denji", "Makima", "aoi", "Zenitsu"])
        check("selecting by name still finds the character",
              _mc.char_combo.findData("Zenitsu") == len(_datas) - 1)

        # the flat (simple-mode) preset list floats their presets up too
        _mc.by_char_chk.setChecked(False)
        _mc._refresh_presets_combo()
        _ptexts = [_mc.preset_combo.itemText(i)
                   for i in range(_mc.preset_combo.count())]
        check("main characters' presets head the flat preset list",
              _ptexts[1:4] == ["★ Calm", "★ Normal (Denji)", "★ Shout"],
              )
        check("the rest follows after a separator",
              _ptexts[-2:] == ["Normal (Zenitsu)", "Normal (aoi)"]
              or _ptexts[-2:] == ["Normal (aoi)", "Normal (Zenitsu)"])
        _pdata = [_mc.preset_combo.itemData(i)
                  for i in range(_mc.preset_combo.count())]
        check("preset items keep their (character, name) data",
              ("Denji", "Shout") in _pdata and ("aoi", "Normal") in _pdata)
        _mc.by_char_chk.setChecked(True)

        # toggling off, persistence, and cleanup when a character is deleted
        check("toggling a main character off reports the new state",
              _mc._toggle_main_char("Makima") is False
              and not _mc._is_main_char("Makima"))
        check("main characters are written to the Krita settings",
              json.loads(_KR_APP._settings[("typer_kr", "mainChars")])
              == {"Serie": ["Denji"]})
        _mc2 = TK.TyperDocker()
        check("they are read back on the next start",
              _mc2._load_main_chars() == {"Serie": ["Denji"]})
        _mc.char_combo.setCurrentIndex(_mc.char_combo.findData("Denji"))
        _mc.on_char_delete()
        check("deleting a character drops it from the main list",
              not _mc._is_main_char("Denji")
              and json.loads(_KR_APP._settings[("typer_kr", "mainChars")]) == {})

        # the Setup dialog edits a working copy and hands back the whole map
        _dlg = TK.MainCharsDialog(None, _mc._tr, {"Serie": {"Denji": {}, "aoi": {}},
                                                  "Andere": {"Bob": {}}},
                                  {"Andere": ["Bob"]}, "Serie")
        _dlg._boxes["aoi"].setChecked(True)
        check("the dialog stars a character of the selected manga",
              _dlg.result_map() == {"Andere": ["Bob"], "Serie": ["aoi"]})
        _dlg.manga_combo.setCurrentIndex(_dlg.manga_combo.findData("Andere"))
        check("switching manga rebuilds the list without losing the other one",
              sorted(_dlg._boxes) == ["Bob"] and _dlg._boxes["Bob"].isChecked()
              and _dlg.result_map()["Serie"] == ["aoi"])
        _dlg._clear()
        check("'none of them' clears only the manga on screen",
              _dlg.result_map() == {"Serie": ["aoi"]})
        _dlg.deleteLater()
        _mc.deleteLater()
        _mc2.deleteLater()
        _KR_APP._settings.pop(("typer_kr", "mainChars"), None)
    except Exception:                               # pragma: no cover
        check("main-character suite ran", False)
        import traceback
        traceback.print_exc()

# --- pattern generator (imgfx.make_pattern + the dialog) -------------------
if imported:
    try:
        from typer_kr import imgfx as _IMG

        def _opaque(im):
            return sum(1 for y in range(im.height()) for x in range(im.width())
                       if (im.pixel(x, y) >> 24) & 0xFF)

        for _k in _IMG.PATTERN_KINDS:
            _t = _IMG.make_pattern(_k, QColor(0, 0, 0), QColor(255, 255, 255),
                                   size=6, gap=6)
            check("make_pattern(%r) yields a non-empty tile" % _k,
                  _t is not None and not _t.isNull() and _opaque(_t) > 0)
        # a transparent background really leaves holes
        _dots = _IMG.make_pattern("dots", QColor(0, 0, 0), None, size=4, gap=12)
        _trans = sum(1 for y in range(_dots.height())
                     for x in range(_dots.width())
                     if ((_dots.pixel(x, y) >> 24) & 0xFF) == 0)
        check("transparent-bg pattern keeps transparent pixels", _trans > 0)
        # 'size' is the dot's WIDTH, as it is a stripe's width and a checker
        # cell's width. It used to be the radius, so "size 8" drew a 16 px
        # dot and copying a screentone off a page was guesswork.
        _d8 = _IMG.make_pattern("dots", QColor(0, 0, 0), QColor(255, 255, 255),
                                size=8, gap=8)
        check("a dots tile is size+gap across",
              _d8.width() == 16 and _d8.height() == 16)
        _row = [_x for _x in range(_d8.width())
                if QColor(_d8.pixel(_x, _d8.height() // 2)).lightness() < 128]
        check("a dot is 'size' px wide, not 'size' px in radius",
              _row and 7 <= (max(_row) - min(_row) + 1) <= 9)
        # the tone value: the one number that says two screentones match
        _W, _B = QColor(255, 255, 255), QColor(0, 0, 0)
        _ch = _IMG.make_pattern("checker", _B, _W, 4, 0)
        check("ink_fraction reads a checkerboard as half ink",
              abs(_IMG.ink_fraction(_ch, _B, _W) - 0.5) < 0.02)
        check("ink_fraction rises with the tone",
              _IMG.ink_fraction(_IMG.make_pattern("dots", _B, _W, 10, 6), _B, _W)
              > _IMG.ink_fraction(_IMG.make_pattern("dots", _B, _W, 4, 12),
                                  _B, _W) + 0.1)
        check("ink_fraction of a transparent tile is its coverage",
              0.0 < _IMG.ink_fraction(_dots, _B, None) < 0.5)
        # the screen in the SFX the user asked about: dots 16 px apart (11.3
        # on the diagonal, which is what you measure), tone ~40 %
        check("that 16 px / 40 % dot screen is size 8 + gap 8",
              abs(_IMG.ink_fraction(_d8, _B, _W) - 0.40) < 0.05)
        # the common manga screentones are all offered (dots, line tones incl.
        # diagonal, cross-hatch, sand/noise grain, shoujo sparkle)
        check("manga screentones present (dots/diagonal/noise/sparkle/…)",
              set(("dots", "hstripes", "vstripes", "diagonal", "crosshatch",
                   "noise", "sparkle")).issubset(set(_IMG.PATTERN_KINDS)))
        # and each has a working screentone-gradient variant (dense -> sparse)
        for _gk in ("diagonal", "noise", "sparkle"):
            _gg = _IMG.make_pattern_gradient(_gk, QColor(0, 0, 0), None,
                                             5, 7, 0.0, 200, 80)

            def _side(_im, _x0, _x1):
                return sum(1 for _y in range(0, _im.height(), 3)
                           for _x in range(_x0, _x1, 3)
                           if (_im.pixel(_x, _y) >> 24) & 0xFF)
            check("%r gradient is denser at the dark tail than the head" % _gk,
                  not _gg.isNull() and _side(_gg, 0, 50) > _side(_gg, 150, 200))

        from typer_kr.patterngen import PatternGeneratorDialog
        _pg = PatternGeneratorDialog(None, lambda k: k)
        _pg.kind.setCurrentIndex(0)
        check("pattern-generator dialog builds and makes a tile",
              _pg._current_tile() is not None
              and not _pg._current_tile().isNull())
        # live preview: every change emits the current tile so the host can
        # apply it to the real text preview while the dialog is open
        _emits = {"n": 0, "last": None}
        _pg.previewChanged.connect(
            lambda t: _emits.update(n=_emits["n"] + 1, last=t))
        _pg.kind.setCurrentIndex(3)
        _pg.size.setValue(9)
        check("generator emits a live tile on every change",
              _emits["n"] >= 2 and _emits["last"] is not None
              and not _emits["last"].isNull())
        # 'Save to library' button emits the current tile
        _saved = {}
        _pg.saveRequested.connect(lambda t: _saved.update(t=t))
        _pg.save_btn.click()
        check("generator's Save button emits the current tile",
              _saved.get("t") is not None and not _saved["t"].isNull())
        # the preview says what it looks like; the readout says what it is,
        # so a tone can be matched by number instead of by eye
        _kd = [_pg.kind.itemData(_i) for _i in range(_pg.kind.count())]
        _pg.kind.setCurrentIndex(_kd.index("dots"))
        _pg.size.setValue(8)
        _pg.gap.setValue(8)
        _want = int(round(100 * _IMG.ink_fraction(_pg._current_tile(),
                                                  QColor(0, 0, 0),
                                                  QColor(255, 255, 255))))
        check("the generator reads out the tile size and the tone",
              "16" in _pg.readout.text() and str(_want) in _pg.readout.text())
        # gradient (dark -> light) with a direction
        _grad = TK.IMG.make_gradient(QColor(0, 0, 0), QColor(255, 255, 255), 0, 48)
        check("make_gradient goes dark -> light across the tile",
              QColor(_grad.pixel(2, 24)).lightness()
              < QColor(_grad.pixel(45, 24)).lightness())
        _pg.gradient_chk.setChecked(True)
        check("generator gradient mode produces a tile",
              _pg.is_gradient() and _pg._current_tile() is not None
              and not _pg._current_tile().isNull())
        # screentone-density gradient: ink is dense at the tail, sparse at the
        # head (this is what lets the user recreate a manga tone fade)
        _kinds = [_pg.kind.itemData(_i) for _i in range(_pg.kind.count())]
        check("generator offers a 'smooth' gradient option next to the patterns",
              "smooth" in _kinds and "dots" in _kinds)
        _pg.kind.setCurrentIndex(_kinds.index("dots"))
        check("pattern kind stays live in gradient mode (it shapes the tone)",
              _pg.kind.isEnabled() and _pg.size.isEnabled())
        _spec = _pg.gradient_spec()
        check("gradient_spec exposes the params for re-rendering at size",
              _spec and _spec["kind"] == "dots" and "angle_deg" in _spec)
        _hg = TK.IMG.make_pattern_gradient("dots", QColor(0, 0, 0), None,
                                           6, 8, 0.0, 240, 80)

        def _ink(_x0, _x1):
            _n = 0
            for _y in range(0, _hg.height(), 3):
                for _x in range(_x0, _x1, 3):
                    if (_hg.pixel(_x, _y) >> 24) & 0xFF:
                        _n += 1
            return _n
        check("screentone gradient is denser at the dark tail than the light head",
              _ink(0, 60) > _ink(180, 240) * 1.5)
        _pg.gradient_chk.setChecked(False)

        # the live preview must render pattern/soft/fill without crashing
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _pd = TK.TyperDocker()
        # pattern fills + 'kind of text' are experimental and OFF by default
        check("pattern fills are experimental + off by default (controls hidden)",
              not _pd.enable_patterns_chk.isChecked()
              and _pd._style_pattern_box.isHidden()
              and _pd._fill_panel.isHidden()
              and not _pd._patterns_on())
        check("'kind of text' is experimental + off by default (panel hidden)",
              not _pd.enable_texttypes_chk.isChecked()
              and _pd._texttype_panel.isHidden())
        _pd.enable_patterns_chk.setChecked(True)   # opt in for the tests below
        check("enabling the experiment reveals the pattern controls",
              not _pd._style_pattern_box.isHidden()
              and not _pd._fill_panel.isHidden() and _pd._patterns_on())
        _pv = _pd.preview
        _pv.resize(220, 110)
        _pv.set_text("HELLO WORLD")

        def _pv_nonempty():
            _im = _pv.grab().toImage()
            return any((_im.pixel(x, y) >> 24) & 0xFF
                       for y in range(0, _im.height(), 5)
                       for x in range(0, _im.width(), 5))

        check("live preview paints normally", _pv_nonempty())
        _pd.outline_chk.setChecked(True)
        _pd._outline_pattern_img = _pat
        _pd.style_soft_chk.setChecked(True)
        _pd.style_soft_width_spin.setValue(3)
        _pd.style_soft_blur_spin.setValue(6)
        _pd._update_text_preview()
        check("live preview renders pattern outline + soft (no crash)",
              _pv_nonempty())

        # manual refresh button + NON-modal generator (so other style edits stay
        # live in the preview while the generator is open)
        check("live preview has a manual refresh button",
              hasattr(_pd, "preview_refresh_btn"))
        _pd.preview_refresh_btn.click()          # must not crash
        _pd._run_pattern_generator(QColor(0, 0, 0), "fill")
        _gdlg = _pd._patgen_dlg
        check("generator opens non-modally and live-applies to the fill",
              _gdlg is not None and not _gdlg.isModal()
              and _pd._fill_pattern_img is not None)
        _gdlg.size.setValue(13)                  # a change → live tile applied
        check("changing the generator keeps applying live",
              _pd._fill_pattern_img is not None)
        _gdlg.accept()
        check("accepting commits the pattern and closes the generator",
              _pd._patgen_dlg is None and bool(_pd._fill_pattern_path))
        # saved-pattern library: 'Saved…' buttons + persistence round-trip
        check("outline + fill rows have a 'Saved…' picker button",
              hasattr(_pd, "outline_pattern_saved_btn")
              and hasattr(_pd, "fill_pattern_saved_btn"))
        check("pattern library starts empty", _pd._load_pattern_library() == [])
        _tile = TK.IMG.make_pattern("dots", QColor(0, 0, 0), None, 5, 8)
        _ppath = _pd._save_generated_pattern(_tile)
        _pd._save_pattern_library([{"name": "My Dots", "path": _ppath}])
        check("a saved pattern persists and reloads",
              len(TK.TyperDocker()._load_pattern_library()) == 1)
        _KR_APP._settings.pop(("typer_kr", "patternLibrary"), None)
        try:
            os.remove(_ppath)
        except Exception:
            pass
        # fill a canvas SELECTION with a pattern (generator + fill-panel buttons)
        check("generator has a 'fill selection' button + signal",
              hasattr(_pg, "apply_sel_btn")
              and hasattr(_pg, "applyToSelectionRequested"))
        check("fill panel has a 'fill selection' button",
              hasattr(_pd, "fill_sel_btn"))
        _sdoc = _FakeDoc()
        _sdoc.sel = _FakeSelection(100, 50, 40, 20)
        _KR_APP._doc = _sdoc
        _pd._fill_selection_with_pattern(
            TK.IMG.make_pattern("checker", QColor(0, 0, 0), None, 6, 6))
        check("filling a selection makes a clipped paint layer at its position",
              _sdoc.last is not None and _sdoc.last.kind == "paintlayer"
              and _sdoc.last.pixels is not None
              and _sdoc.last.pixels[1] == 100 and _sdoc.last.pixels[2] == 50)
        # a gradient stretches across the selection (doesn't crash / tiles)
        _sdoc.last = None
        _pd._fill_selection_with_pattern(
            TK.IMG.make_gradient(QColor(0, 0, 0), QColor(255, 255, 255), 0, 48),
            stretch=True)
        check("a gradient fills the selection (stretched)",
              _sdoc.last is not None and _sdoc.last.kind == "paintlayer")
        # a screentone-gradient spec is re-rendered at the exact selection size
        # (round dots), with no source tile passed at all
        _sdoc.last = None
        _pd._fill_selection_with_pattern(
            None, True,
            {"kind": "dots", "fg": QColor(0, 0, 0), "bg": None,
             "size": 6, "gap": 8, "angle_deg": 0})
        check("a screentone-gradient spec fills the selection (re-rendered at size)",
              _sdoc.last is not None and _sdoc.last.kind == "paintlayer")
        # outline pattern can target the 1st / 2nd / both outlines
        check("outline pattern offers a 1st/2nd/both target",
              hasattr(_pd, "outline_pattern_target_combo")
              and _pd.outline_pattern_target_combo.count() == 3)
        _pd.deleteLater()
    except Exception:                               # pragma: no cover
        check("pattern-generator suite ran", False)
        import traceback
        traceback.print_exc()

# --- Font bundle: export favourites WITH font files, import + install ------
if imported:
    try:
        import zipfile as _zip
        import tempfile as _tf
        from typer_kr._qt import QFileDialog as _QFD, QMessageBox as _QMB
        from typer_kr.fontfav_ui import FontFavoritesPanel as _FP
        from typer_kr import fontfiles as _FFILES
        _QMB.information = staticmethod(lambda *a, **k: None)
        _QMB.warning = staticmethod(lambda *a, **k: None)
        _fdir = _tf.mkdtemp()
        _ff = os.path.join(_fdir, "MyFont.ttf")
        with open(_ff, "wb") as _fh:
            _fh.write(b"dummy-font")
        _b1 = {"v": ""}
        _pan = _FP(families_fn=lambda: ["Arial"], apply_fn=lambda f: None,
                   load_fn=lambda: _b1["v"],
                   save_fn=lambda t: _b1.__setitem__("v", t), tr=lambda k: k,
                   find_fonts_fn=lambda fams: ({"MyFont": _ff}
                                               if "MyFont" in fams else {}))
        _pan.add_favorite("MyFont", ["Dialog"])
        _zp = os.path.join(_fdir, "bundle.zip")
        _QFD.getSaveFileName = staticmethod(lambda *a, **k: (_zp, ""))
        _pan._export_favorites()
        _names = _zip.ZipFile(_zp).namelist()
        check("export bundles favourites.json + the actual font file",
              "favourites.json" in _names
              and any(n.startswith("fonts/") for n in _names))
        _inst = {"paths": None}
        _b2 = {"v": ""}
        _pan2 = _FP(
            families_fn=lambda: ["Arial"], apply_fn=lambda f: None,
            load_fn=lambda: _b2["v"], save_fn=lambda t: _b2.__setitem__("v", t),
            tr=lambda k: k,
            install_fonts_fn=lambda ps: (
                _inst.update(paths=[os.path.basename(x) for x in ps]),
                {"installed": [os.path.basename(x) for x in ps],
                 "skipped": [], "failed": []})[1])
        _QFD.getOpenFileName = staticmethod(lambda *a, **k: (_zp, ""))
        _pan2._import_favorites()
        check("import merges favourites AND installs the bundled font",
              _pan2._store.is_favorite("MyFont") and _inst["paths"] == ["MyFont.ttf"])
        # export bundles EVERY cut of a family, not just the file that matched
        _many = {"MyFont": [_ff, os.path.join(_fdir, "MyFont-Bold.ttf")]}
        with open(_many["MyFont"][1], "wb") as _fh:
            _fh.write(b"dummy-bold")
        _pan3 = _FP(families_fn=lambda: [], apply_fn=lambda f: None,
                    load_fn=lambda: _b1["v"], save_fn=lambda t: None,
                    tr=lambda k: k, find_fonts_fn=lambda fams: _many)
        _zp3 = os.path.join(_fdir, "bundle3.zip")
        _QFD.getSaveFileName = staticmethod(lambda *a, **k: (_zp3, ""))
        _pan3._export_favorites()
        _n3 = [n for n in _zip.ZipFile(_zp3).namelist() if n.startswith("fonts/")]
        check("export carries every cut of a family (regular + bold)",
              sorted(_n3) == ["fonts/MyFont-Bold.ttf", "fonts/MyFont.ttf"])
        # read-only: locating font files omits a font that isn't installed
        _fres = _FFILES.find_font_files(["Zzz Not A Real Font 9999"])
        check("find_font_files omits a font that isn't installed",
              isinstance(_fres, dict) and "Zzz Not A Real Font 9999" not in _fres)
    except Exception:                               # pragma: no cover
        check("font-bundle suite ran", False)
        import traceback
        traceback.print_exc()

# --- Font-file index: one family, all its files, tolerant spelling ----------
if imported:
    try:
        from typer_kr import fontfiles as _FI
        _decl = {
            r"C:\F\MyComicBB-Regular.otf": ({"My Comic BB"},
                                            {"My Comic BB Regular"}),
            r"C:\F\MyComicBB-Bold.otf": ({"My Comic BB"}, {"My Comic BB Bold"}),
            r"C:\F\MyComicBB-Ital.otf": ({"My Comic BB Italic"},
                                         {"My Comic BB Italic"}),
            r"C:\F\Unrelated.ttf": ({"Something Else"}, {"Something Else"}),
            r"C:\F\Vari.ttf": ({"Bahnschrift"}, {"Bahnschrift Regular"}),
        }
        _ix = _FI.FontFileIndex(list(_decl), names_fn=lambda p: _decl[p])
        _base = sorted(os.path.basename(p) for p in _ix.files_for("My Comic BB"))
        check("index returns every file of a family, cuts included",
              _base == ["MyComicBB-Bold.otf", "MyComicBB-Ital.otf",
                        "MyComicBB-Regular.otf"])
        check("index matches a squashed spelling",
              len(_ix.files_for("MyComicBB")) == 3)
        check("index matches a full name with the cut baked in",
              len(_ix.files_for("My Comic BB Regular")) == 3)
        check("index falls back to the base family of a named instance",
              [os.path.basename(p)
               for p in _ix.files_for("Bahnschrift SemiBold Condensed")]
              == ["Vari.ttf"])
        check("index reports nothing for a font it doesn't have",
              _ix.files_for("Zzz Nothing Here 9999") == [])
        check("a file that isn't a font parses to no names",
              _FI.font_file_names(os.path.join(_HERE, "run_tests.py"))
              == (set(), set()))
    except Exception:                               # pragma: no cover
        check("font-index suite ran", False)
        import traceback
        traceback.print_exc()

# --- Presets export as a self-installing bundle (presets + their fonts) -----
if imported:
    try:
        import zipfile as _z2
        import tempfile as _t2
        from typer_kr._qt import QFileDialog as _QFD2, QMessageBox as _QMB2
        from typer_kr import fontfiles as _FF2
        _QMB2.information = staticmethod(lambda *a, **k: None)
        _pdir = _t2.mkdtemp()
        _pfont = os.path.join(_pdir, "PresetFont.otf")
        with open(_pfont, "wb") as _fh:
            _fh.write(b"dummy-font")
        _orig_collect = _FF2.collect_font_files
        _FF2.collect_font_files = lambda fams, **kw: (
            {f: [_pfont] for f in fams if f == "PresetFont"},
            [f for f in fams if f != "PresetFont"])
        _pd2 = TK.TyperDocker()
        _pd2._groups = {"Manga": {"Bob": {"Dialog": {"font": "PresetFont",
                                                     "size": 12},
                                          "SFX": {"font": "Not Installed X"}}}}
        _pz = os.path.join(_pdir, "presets.zip")
        _pd2._export_presets_bundle(_pz)
        _pn = _z2.ZipFile(_pz).namelist()
        check("preset export writes presets.json + the fonts they name",
              "presets.json" in _pn and "fonts/PresetFont.otf" in _pn)
        check("preset export lists the fonts it could not bundle",
              _pd2.preset_font_names() == ["PresetFont", "Not Installed X"])
        # importing the bundle merges the presets AND installs the fonts
        _got = {"paths": None}
        _pd3 = TK.TyperDocker()
        _pd3._groups = {}
        _pd3._install_fonts_and_refresh = lambda ps: (
            _got.update(paths=[os.path.basename(p) for p in ps]),
            {"installed": [os.path.basename(p) for p in ps],
             "skipped": [], "failed": []})[1]
        _QFD2.getOpenFileName = staticmethod(lambda *a, **k: (_pz, ""))
        _pd3.on_preset_import()
        check("preset import restores the presets from a bundle",
              _pd3._groups.get("Manga", {}).get("Bob", {})
              .get("Dialog", {}).get("font") == "PresetFont")
        check("preset import installs the bundled fonts",
              _got["paths"] == ["PresetFont.otf"])
        # the SFX docker's own presets/rules export travels with its fonts too
        _sfxd = getattr(_pd2, "_sfx_docker", None)
        if _sfxd is not None:
            _sfxd._user_presets = [{"name": "Boom", "font": "PresetFont"}]
            _sfxd._font_rules = [{"keywords": ["bang"], "fonts": ["PresetFont"]}]
            check("SFX bundle collects the fonts of own presets + rules",
                  _sfxd._exported_fonts() == ["PresetFont"])
            _sz = os.path.join(_pdir, "sfx.zip")
            _sfxd._write_sfx_bundle(_sz, '{"manga_sfx": 1, "presets": [], '
                                         '"font_rules": []}')
            check("SFX bundle holds the json + the font files",
                  "manga_sfx_presets.json" in _z2.ZipFile(_sz).namelist()
                  and "fonts/PresetFont.otf" in _z2.ZipFile(_sz).namelist())
            _sdata, _sfonts = _sfxd._read_sfx_bundle(_sz)
            check("SFX bundle reads back its data and fonts",
                  _sdata.get("manga_sfx") == 1
                  and [os.path.basename(p) for p in _sfonts]
                  == ["PresetFont.otf"])
        _FF2.collect_font_files = _orig_collect
    except Exception:                               # pragma: no cover
        check("preset-bundle suite ran", False)
        import traceback
        traceback.print_exc()

# --- setting the size by hand while it is being chosen for you ------------
# With auto size on, the size comes from the balloon and the Style field is
# not used - so typing in it looked completely dead: the cards redrew and
# nothing changed. Typing now turns the automatic off.
if imported:
    try:
        _sd2 = TK.TyperDocker()
        _sw2 = _sd2.shapr_widget
        _sw2.autosize_btn.setChecked(True)
        # a window nobody showed gives focus to nobody, so the question
        # "did somebody type this?" is asked through its own method
        _typed = [False]
        _sd2._size_change_is_manual = lambda: _typed[0]
        _sd2.size_spin.setValue(44)
        check("size: a preset writing the size leaves the automatic alone",
              _sw2.autosize_btn.isChecked())
        _typed[0] = True
        _sd2.size_spin.setValue(45)
        check("size: setting it by hand switches the automatic off",
              not _sw2.autosize_btn.isChecked())
        check("...and says so, instead of just going quiet",
              _sd2.status.text() == _sd2._tr("st_size_manual"))
        _sd2.size_spin.setValue(46)
        check("size: with the automatic already off nothing more happens",
              not _sw2.autosize_btn.isChecked())
        _sd2.deleteLater()
    except Exception:                               # pragma: no cover
        check("manual size suite ran", False)
        import traceback
        traceback.print_exc()

# --- a rectangular marquee: the balloon is read out of the page -----------
# Auto size needs a selection that says where the balloon ends. A rectangle
# does not, and fitting to it comes out a third too big (1.36 against the
# letterer's own size, measured on a finished chapter; the traced balloon
# gives 1.04). So the rectangle is now traced - when there is a rim in it.
if imported:
    try:
        _SW, _SH = 80, 60
        _ell = TK.BB.ellipse_mask(_SW, _SH)
        _rows, _spans = TK.TextShapRWidget._profile_from_mask(_ell, _SW, _SH)
        check("trace: an ellipse profiles as narrow at the ends",
              _rows and _rows[0] < 0.5 and max(_rows) > 0.95)
        check("...which is what makes it count as shaped at all",
              min(_rows) < TK.TextShapRWidget._SHAPED_AT)
        check("...and its spans say where that width sits, not just how wide",
              _spans and _spans[len(_spans) // 2][0] < 0.1)
        _full = bytes([255]) * (_SW * _SH)
        _rows2, _ = TK.TextShapRWidget._profile_from_mask(_full, _SW, _SH)
        check("trace: a mask that fills its box is a rectangle, not a shape",
              min(_rows2) >= TK.TextShapRWidget._SHAPED_AT)
        _empty = bytes(_SW * _SH)
        check("trace: nothing marked gives nothing back, not a crash",
              TK.TextShapRWidget._profile_from_mask(_empty, _SW, _SH) == (None, None))
    except Exception:                               # pragma: no cover
        check("trace suite ran", False)
        import traceback
        traceback.print_exc()

# --- the preview backdrop follows the colour of the text ------------------
if imported:
    try:
        _cd = TK.TyperDocker()
        _cd._color = TK.QColor(255, 255, 255)
        _cd.outline_chk.setChecked(False)
        check("backdrop: a white text puts the preview on the dark check",
              TK._checker_dark(_cd.shapr_widget._opts()))
        _cd._color = TK.QColor(0, 0, 0)
        check("...and a black one leaves it light",
              not TK._checker_dark(_cd.shapr_widget._opts()))
        # white text in a black outline reads on the light check, and that is
        # what the page looks like too
        _cd._color = TK.QColor(255, 255, 255)
        _cd._outline_color = TK.QColor(0, 0, 0)
        _cd.outline_chk.setChecked(True)
        _cd.outline_spin.setValue(4)
        check("...white in a black outline stays on the light one",
              not TK._checker_dark(_cd.shapr_widget._opts()))
        # ...and both previews must actually PAINT. The backdrop is chosen
        # inside paintEvent, and the first version asked the live preview
        # for an opts dict it does not keep - which in Krita is a dialog
        # over the page, not a wrong colour. Rendering them here is the
        # cheapest way to make that impossible a second time.
        _pix = TK.QPixmap(120, 80)
        _tp = TK.TextPreview(_cd)
        _tp.set_text("white on white")
        _tp.resize(120, 80)
        _tp.render(_pix)
        check("backdrop: the live preview paints", True)
        _cd.font_picker.setCurrentFamily("Arial")
        _cd._current_text = lambda: "two short lines of text"
        _KR_APP._doc = _FakeDoc(500, 700)       # a card needs a box to fit
        _cd.shapr_widget.refresh()
        if _cd.shapr_widget._cards:
            _cd.shapr_widget._cards[0].render(TK.QPixmap(200, 120))
            check("backdrop: a shape card paints", True)
        else:
            check("backdrop: a shape card paints", False)
        _KR_APP._doc = None
        _cd.deleteLater()
    except Exception:                               # pragma: no cover
        check("backdrop suite ran", False)
        import traceback
        traceback.print_exc()

# --- TextShapR: a PICKED shape never silently changes on a style change ----
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _sd = TK.TyperDocker()
        _sw = _sd.shapr_widget
        _sd._current_text = (
            lambda: "make sure you plan out all of your summer homework tonight")
        _sd.insert_arrangement = lambda c, a, replace=None: True
        _KR_APP._doc = _FakeDoc(500, 700)
        _sd.font_picker.setCurrentFamily("Arial")
        _sw.refresh()
        if len(_sw._cards) >= 3:
            _sw._select(2, user=True)              # user pins card #3
            _pin = [TK.L.runs_text(r) for r in _sw._cands[_sw._sel]["lines"]]
            _sd.font_picker.setCurrentFamily("Times New Roman")
            _sw.restyle()
            check("a picked TextShapR shape survives a FONT change",
                  [TK.L.runs_text(r)
                   for r in _sw._cands[_sw._sel]["lines"]] == _pin)
            _sd.size_spin.setValue(max(10, _sd.size_spin.value() - 20))
            _sw.restyle()
            check("a picked TextShapR shape survives a SIZE change",
                  [TK.L.runs_text(r)
                   for r in _sw._cands[_sw._sel]["lines"]] == _pin)
            # Making the text SMALLER used to lose it. The pin is re-fitted
            # with the padding pair, and being handed the pair while using it
            # as a single number raised inside the re-fit - which the except
            # there read as "does not fit", so the pin was dropped on every
            # refresh and the shape only survived when the generator happened
            # to produce it again.
            _sw._select(2, user=True)
            _pin2 = [TK.L.runs_text(r) for r in _sw._cands[_sw._sel]["lines"]]
            _sd.size_spin.setValue(20)
            _sw.restyle()
            check("a picked shape survives the size being made SMALLER",
                  [TK.L.runs_text(r)
                   for r in _sw._cands[_sw._sel]["lines"]] == _pin2)
            check("...and the pin is still set afterwards, not quietly gone",
                  _sw._custom is not None)
            # padding that differs sideways from up-and-down is the shape of
            # the bug: the pair has to be read as a pair
            _sd.pad_spin.setValue(8)
            _sd.pad_v_spin.setValue(26)
            _sw.restyle()
            check("...and survives padding that is not the same both ways",
                  [TK.L.runs_text(r)
                   for r in _sw._cands[_sw._sel]["lines"]] == _pin2)
            # the size gives way, not the shape: re-fitted smaller, and the
            # card says which size it would insert
            _sd.pad_spin.setValue(12)
            _sd.pad_v_spin.setValue(12)
            _sd.size_spin.setValue(200)
            _sw.restyle()
            _px = _sw._cands[_sw._sel].get("px")
            check("the picked shape is re-fitted to a size that fits",
                  [TK.L.runs_text(r)
                   for r in _sw._cands[_sw._sel]["lines"]] == _pin2
                  and _px and _px <= 200)
            # a bubble far too small for it: the shape is still not swapped
            # for another one behind your back
            _KR_APP._doc = _FakeDoc(60, 40)
            _sw.restyle()
            check("an impossible box keeps the pin instead of picking anew",
                  _sw._custom is not None)
            _KR_APP._doc = _FakeDoc(500, 700)
            _sw.restyle()
            check("...and the shape comes back when there is room again",
                  [TK.L.runs_text(r)
                   for r in _sw._cands[_sw._sel]["lines"]] == _pin2)
            _sw._reshuffle()
            check("an explicit reshuffle (mode toggle) drops the pin",
                  _sw._custom is None)
        else:
            check("shaper produced cards for the lock test", False)
        _KR_APP._doc = None
        _sd.deleteLater()
    except Exception:                               # pragma: no cover
        check("shape-lock suite ran", False)

# --- TextShapR picks the size out of the bubble ---------------------------
# The cards were always fitted, but capped at "Max size" in the Type tab -
# so a big bubble got whatever that cap was and never more. Auto size takes
# the cap from the bubble instead: the largest size that fits the biggest
# rectangle inside the selection.
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _ad = TK.TyperDocker()
        _aw = _ad.shapr_widget
        _KR_APP._doc = _FakeDoc(1200, 1600)
        _ad.font_picker.setCurrentFamily("Arial")
        _text = "we both have the hiruno family name"
        _clean, _mask = TK.parse_bold(_text)
        check("auto size starts off, because a rectangle tells it nothing",
              _aw.autosize_btn.isChecked() is False)
        _aw.autosize_btn.setChecked(True)

        _oval = [0.35, 0.62, 0.82, 0.94, 1.0, 1.0, 1.0, 1.0, 0.94,
                 0.82, 0.62, 0.35]
        _ad.size_spin.setValue(20)
        _small = _aw.candidates_for(_clean, _mask, 600.0, 400.0,
                                    "round", _oval)
        _aw.autosize_btn.setChecked(False)
        _capped = _aw.candidates_for(_clean, _mask, 600.0, 400.0,
                                     "round", _oval)
        check("off, the cards are capped at Max size as before",
              _capped and _capped[0]["px"] <= 20)
        check("on, a roomy bubble gets a size the cap would never allow",
              _small and _small[0]["px"] > 20)
        _aw.autosize_btn.setChecked(True)

        _big = _aw.candidates_for(_clean, _mask, 1200.0, 800.0,
                                  "round", _oval)
        check("twice the room, bigger letters",
              _big and _small and _big[0]["px"] > _small[0]["px"])

        # a plain rectangle says nothing about where the balloon in it
        # ends, so it keeps the old cap rather than a guess
        _rect = _aw.candidates_for(_clean, _mask, 600.0, 400.0, "rect", None)
        check("a plain rectangle keeps Max size, it does not guess",
              _rect and _rect[0]["px"] <= 20)
        check("...and a silhouette of all-full rows counts as one",
              _aw._shaped("rect", [1.0] * 12) is False
              and _aw._shaped("round", _oval) is True)
        check("...while an ellipse with no silhouette still counts",
              _aw._shaped("round", None) is True)

        # a size asked for by name still wins: the batch does that
        _told = _aw.candidates_for(_clean, _mask, 1200.0, 800.0,
                                   "round", _oval, max_px=15)
        check("a size passed in by a caller is still the cap",
              _told and _told[0]["px"] <= 15)


        # Match keeps a page even, auto size or not
        _ad._last_insert_px = 14
        _aw.match_btn.setChecked(True)
        _matched = _aw.candidates_for(_clean, _mask, 1200.0, 800.0,
                                      "round", _oval)
        check("Match still holds the size down to the last bubble",
              _matched and _matched[0]["px"] <= 14)
        _aw.match_btn.setChecked(False)
        _ad._last_insert_px = None

        # the regression that mattered: the cards go through refresh(), and
        # refresh used to work the cap out itself and pass it in - which
        # reads as "the caller means this size" and switched auto off on
        # the one path that actually draws anything
        _ad._current_text = lambda: _text
        _ad.size_spin.setValue(18)
        _KR_APP._doc.sel = _ShapedSelection(100, 100, 600, 600, True)
        _aw.refresh()
        check("the CARDS get the automatic size, not just a direct call",
              _aw._cands and _aw._cands[0]["px"] > 18)
        _aw.autosize_btn.setChecked(False)
        _aw.refresh()
        check("...and go back to Max size when it is switched off",
              _aw._cands and _aw._cands[0]["px"] <= 18)
        _aw.autosize_btn.setChecked(True)

        # the button has to say which of the two happened, because
        # "it did nothing" and "it chose this" look the same otherwise
        _aw.candidates_for(_clean, _mask, 600.0, 400.0, "round", _oval)
        check("the button says the size it decided on",
              " px" in _aw.autosize_btn.text())
        _aw.candidates_for(_clean, _mask, 600.0, 400.0, "rect", None)
        check("...and says Max when the selection told it nothing",
              _aw.autosize_btn.text().endswith("Max"))
        _aw.autosize_btn.setChecked(False)
        _aw.candidates_for(_clean, _mask, 600.0, 400.0, "round", _oval)
        check("...and goes quiet when it is switched off",
              _aw.autosize_btn.text() == _ad._tr("shaper_size"))
        _aw.autosize_btn.setChecked(True)

        check("a selection too small to hold anything asks for nothing",
              _aw._auto_px(_clean, _mask,
                           _aw._fit_params("round", None)[0], 2.0, 2.0,
                           "round", _oval) is None)
        _KR_APP._doc = None
        _ad.deleteLater()
    except Exception:                               # pragma: no cover
        check("auto-size suite ran", False)
        import traceback
        traceback.print_exc()
        import traceback
        traceback.print_exc()

# --- Preset export: readable + reusable Excel table ------------------------
if imported:
    try:
        import zipfile as _zf2
        import tempfile as _tf2
        from typer_kr import xlsx as _XL
        # ONE manga -> a MATRIX: characters as rows, purposes as columns
        _chars = {
            "Luffy": {"Shout": {"font": "CC Wild Words"},
                      "Talk": {"font": "Anime Ace"}},
            "Nami": {"Talk": {"font": "Manga Temple"}},
            "": {"Narrator": {"font": "Times"}},   # simple-mode bucket char
        }
        _hdr, _rows = TK.presets_to_table(_chars, lambda k: k,
                                          default_char="(default)")
        check("matrix: character is the first column",
              _hdr[0] == "col_character")
        check("matrix: purposes become columns (most-used first -> Talk)",
              _hdr[1] == "Talk"
              and set(_hdr[1:]) == {"Talk", "Shout", "Narrator"})
        check("matrix: one row per character", len(_rows) == 3)
        _luffy = next(r for r in _rows if r[0] == "Luffy")
        _ti, _si, _ni = (_hdr.index("Talk"), _hdr.index("Shout"),
                         _hdr.index("Narrator"))
        check("matrix: fonts land in the right character x purpose cell",
              _luffy[_ti] == "Anime Ace" and _luffy[_si] == "CC Wild Words"
              and _luffy[_ni] == "")
        check("matrix: blank character shows the default label",
              any(r[0] == "(default)" for r in _rows))
        # a legacy bare-string preset (font name only) must not crash it
        _h2, _r2 = TK.presets_to_table({"C": {"P": "SomeFont"}}, lambda k: k)
        check("matrix: tolerates a legacy bare-font preset",
              _h2 == ["col_character", "P"] and _r2 == [["C", "SomeFont"]])
        # write a real .xlsx and read it back (valid zip + data present)
        _p = os.path.join(_tf2.mkdtemp(), "presets.xlsx")
        _XL.write_xlsx(_p, "Manga", _hdr, _rows, widths=[16] * len(_hdr),
                       freeze_rows=1, freeze_cols=1)
        _z = _zf2.ZipFile(_p)
        check("xlsx export is a zip with the expected parts",
              "xl/worksheets/sheet1.xml" in _z.namelist()
              and "xl/styles.xml" in _z.namelist()
              and "[Content_Types].xml" in _z.namelist())
        _sheet = _z.read("xl/worksheets/sheet1.xml")
        check("xlsx export carries the fonts matrix data",
              b"Luffy" in _sheet and b"CC Wild Words" in _sheet
              and b"Talk" in _sheet)
        check("xlsx export freezes the header row AND character column",
              b'xSplit="1"' in _sheet and b'ySplit="1"' in _sheet
              and b'state="frozen"' in _sheet)
        # every part is well-formed XML
        import xml.etree.ElementTree as _ET
        _wf = True
        for _n in _z.namelist():
            try:
                _ET.fromstring(_z.read(_n))
            except Exception:
                _wf = False
        check("xlsx export: all parts are well-formed XML", _wf)
    except Exception:                               # pragma: no cover
        check("preset Excel export suite ran", False)
        import traceback
        traceback.print_exc()

# --- The BubblR lock: a published build hides the AI tab, not the Batch tab -
# The lock exists so the unfinished AI detection is not shipped. What must NOT
# happen is that it takes the batch workflow with it -- marking bubbles by hand
# and filling them never needed the detector.
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _KR_APP._settings.pop(("typer_kr", "tabOrder"), None)
        _KR_APP._settings[("typer_kr", "enableBatch")] = "true"
        _was_locked = TK.BUBBLR_LOCKED
        TK.BUBBLR_LOCKED = True
        _lk = TK.TyperDocker()
        check("locked: the BubblR tab is gone",
              _lk._tab_index_of("bubblr") is None)
        check("locked: its enable toggle is hidden too",
              _lk.enable_bubblr_chk.isHidden())
        check("locked: the Batch tab is still there",
              _lk._tab_index_of("batch") is not None)
        check("locked: the Batch tab's Detect button goes with it",
              _lk.batch_detect_btn.isHidden())
        check("locked: the other marking tools stay",
              not _lk.batch_add_sel_btn.isHidden()
              and not _lk.batch_edit_btn.isHidden())
        _lk._on_bp_box_added(10.0, 20.0, 100.0, 80.0)
        _lk.editor.setPlainText("A line")
        _lk.analyze()
        _lk.on_bp_batch_assign()
        check("locked: marking and pairing still work",
              len(_lk._bp_boxes) == 1 and _lk._bp_assign == [0])
        _lk.deleteLater()

        TK.BUBBLR_LOCKED = False
        _ul = TK.TyperDocker()
        check("unlocked: the Detect button is offered again",
              not _ul.batch_detect_btn.isHidden())
        _ul.deleteLater()
        TK.BUBBLR_LOCKED = _was_locked
    except Exception:                               # pragma: no cover
        check("BubblR lock suite ran", False)
        import traceback
        traceback.print_exc()

# --- Picking lines the short way + a style of its own per line -------------
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _KR_APP._settings.pop(("typer_kr", "tabOrder"), None)
        _KR_APP._settings[("typer_kr", "batchStyle")] = "false"
        _ld = TK.TyperDocker()
        _KR_APP._doc = _FakeDoc(800, 1200)
        _ld.editor.setPlainText("Alpha line\nBeta line\nGamma line")
        _ld.analyze()
        _ld._bp_boxes = [{"x": 10, "y": 10, "w": 200, "h": 120,
                          "kind": "bubble", "shape": "rect", "fill": 1.0}
                         for _ in range(3)]
        _ld._bp_assign = []
        _ld.bp_batch_page_chk.blockSignals(True)
        _ld.bp_batch_page_chk.setChecked(False)
        _ld.bp_batch_page_chk.blockSignals(False)
        _ld.on_bp_batch_assign()

        # --- selecting several rows at once
        _ld.bp_batch_table.selectAll()
        check("select all really selects every row",
              _ld._bp_batch_rows() == [0, 1, 2])
        _ld.bp_batch_table.clearSelection()
        _ld.bp_batch_table.selectRow(1)
        check("one selected row is the row that is acted on",
              _ld._bp_batch_rows() == [1])
        check("a single row also arms that bubble",
              _ld._bp_current == 1)

        # --- take the current line (and the ones after it)
        _ld._bp_assign = [-1, -1, -1]
        _ld._index = 1                        # 'Beta line' is current
        _ld.bp_batch_table.clearSelection()
        _ld.bp_batch_table.selectRow(0)
        _ld.on_bp_batch_take_line()
        check("take gives the selected bubble the current line",
              _ld._bp_assign == [1, -1, -1])
        _ld.bp_batch_table.selectAll()
        _ld._index = 0
        _ld.on_bp_batch_take_line()
        check("take fills a multi-row selection with consecutive lines",
              _ld._bp_assign == [0, 1, 2])

        # --- assign by clicking through the script
        _ld._bp_assign = [-1, -1, -1]
        _ld.bp_batch_table.clearSelection()
        _ld.bp_batch_table.selectRow(0)
        _ld.bp_batch_pick_btn.setChecked(True)
        _ld.table.selectRow(2)                # click 'Gamma line'
        check("clicking a line assigns it to the armed bubble",
              _ld._bp_assign[0] == 2)
        check("... and steps on to the next bubble",
              _ld.bp_batch_table.currentRow() == 1)
        _ld.table.selectRow(0)
        _ld.table.selectRow(1)
        check("clicking on down the script fills the following bubbles",
              _ld._bp_assign == [2, 0, 1])
        check("the mode switches itself off once every bubble has a line",
              not _ld.bp_batch_pick_btn.isChecked())

        # an SFX box is stepped over while clicking
        _ld._bp_boxes[1]["kind"] = "sfx"
        _ld._bp_assign = [-1, -1, -1]
        _ld._bp_batch_refresh()
        _ld.bp_batch_table.clearSelection()
        _ld.bp_batch_table.selectRow(0)
        _ld.bp_batch_pick_btn.setChecked(True)
        _ld.table.selectRow(0)
        check("click-assign skips an SFX box instead of feeding it a line",
              _ld.bp_batch_table.currentRow() == 2)
        _ld.bp_batch_pick_btn.setChecked(False)
        _ld._bp_boxes[1]["kind"] = "bubble"

        # --- the line filter
        _ld._bp_assign = [0, 1, 2]
        _ld._bp_batch_refresh()
        _full = _ld.bp_batch_table.cellWidget(0, 1).count()
        _ld.bp_batch_search.setText("gamma")
        _combo = _ld.bp_batch_table.cellWidget(1, 1)
        check("the filter narrows the line pickers",
              _combo.count() < _full)
        check("a row's OWN line survives the filter (nothing is lost)",
              _combo.findData(1) >= 0)
        _ld.bp_batch_search.setText("")

        # --- per-line style: hidden until switched on
        check("the style columns are hidden by default",
              _ld.bp_batch_table.isColumnHidden(3)
              and _ld.bp_batch_table.isColumnHidden(4))
        _ld.bp_batch_style_chk.setChecked(True)
        check("switching the setting on shows font and preset columns",
              not _ld.bp_batch_table.isColumnHidden(3)
              and not _ld.bp_batch_table.isColumnHidden(4))
        check("the setting is remembered",
              _KR_APP._settings.get(("typer_kr", "batchStyle")) == "true")

        # --- stamping the current style onto selected rows
        _ld.font_picker.setCurrentFamily("Arial")
        _ld.bp_batch_table.clearSelection()
        _ld.bp_batch_table.selectRow(0)
        _ld.bp_batch_table.selectRow(2)
        _ld.on_bp_batch_stamp_style()
        check("the stamped rows carry the font",
              _ld._bp_style[2].get("font") == "Arial")
        check("an untouched row keeps the global style",
              _ld._bp_style[1] == {})
        _ld.on_bp_batch_clear_style()
        check("clearing the style gives the row back to the global one",
              _ld._bp_style[2] == {})

        # --- a row style really reaches the docker, and is given back
        _ld._bp_style = [{}, {"font": "Times New Roman"}, {}]
        _ld.font_picker.setCurrentFamily("Arial")
        check("applying a row style switches the docker's font",
              _ld._bp_apply_row_style(1)
              and _ld.font_picker.currentFamily() == "Times New Roman")
        check("a row without a style leaves the font alone",
              not _ld._bp_apply_row_style(0)
              and _ld.font_picker.currentFamily() == "Times New Roman")

        _ld.font_picker.setCurrentFamily("Arial")
        _ld._bp_assign = [0, 1, 2]
        _ld._bp_run = {"pairs": TK.BB.batch_pairs(_ld._bp_assign, 3),
                       "at": 0, "done": 0, "skipped": 0, "units": [],
                       "review": False, "waiting": False, "back_to": 0,
                       "restyled": False,
                       "style": _ld._collect_settings(),
                       "font": _ld.font_picker.currentFamily()}
        for _ in range(8):
            if _ld._bp_run is None:
                break
            _ld._bp_batch_tick()
        check("after a run with per-line styles the font is back to normal",
              _ld.font_picker.currentFamily() == "Arial")
        _ld.deleteLater()
        _KR_APP._doc = None
        _KR_APP._settings.pop(("typer_kr", "batchStyle"), None)
    except Exception:                               # pragma: no cover
        check("line picking / per-line style suite ran", False)
        import traceback
        traceback.print_exc()

# --- The Batch tab: its own view and tools, independent of BubblR ----------
# The point of the separate tab is that marking bubbles and filling them must
# not require the detection tab. Both tabs are views of ONE box list, so what
# is checked here is that the two views stay in step.
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _KR_APP._settings.pop(("typer_kr", "tabOrder"), None)
        _KR_APP._settings[("typer_kr", "enableBatch")] = "true"
        _td = TK.TyperDocker()
        check("the Batch tab is there once it is switched on",
              _td._tab_index_of("batch") is not None)
        check("marking, page view and the run live on the Batch tab",
              _td._panel_tab.get("batch_mark") == "batch"
              and _td._panel_tab.get("batch_overlay") == "batch"
              and _td._panel_tab.get("bubblr_batch") == "batch")
        check("BubblR keeps its own detection panel and page view",
              _td._panel_tab.get("bubblr_detect") == "bubblr"
              and _td._panel_tab.get("bubblr_overlay") == "bubblr")
        check("there are two page views, not one widget in two places",
              len(_td._bp_overlays) == 2
              and _td.bp_overlay is not _td.batch_overlay)

        # both views show the same boxes
        _td._bp_boxes = [{"x": 10, "y": 10, "w": 100, "h": 80,
                          "kind": "bubble", "shape": "rect", "fill": 1.0}]
        _td._bp_refresh_overlay()
        check("a box marked once shows up in both views",
              len(_td.bp_overlay._boxes) == 1
              and len(_td.batch_overlay._boxes) == 1)

        # the click modes are one mode with two sets of buttons
        _td.batch_edit_btn.setChecked(True)
        check("switching a mode on in the Batch tab arms it in BubblR too",
              _td.bp_edit_btn.isChecked())
        check("the mode really reaches the page views",
              _td.bp_overlay._edit and _td.batch_overlay._edit)
        _td.bp_sfxmark_btn.setChecked(True)
        check("modes stay exclusive ACROSS the two tabs",
              not _td.batch_edit_btn.isChecked()
              and not _td.bp_edit_btn.isChecked()
              and _td.batch_sfxmark_btn.isChecked())
        check("leaving edit mode also switches it off in the views",
              not _td.bp_overlay._edit and not _td.batch_overlay._edit)
        _td.bp_sfxmark_btn.setChecked(False)

        # clearing throws the boxes away in both views
        _td.on_batch_clear_boxes()
        check("clearing removes the boxes from both views",
              _td._bp_boxes == []
              and not _td.bp_overlay._boxes and not _td.batch_overlay._boxes)
        _td.deleteLater()

        # ... and none of it needs the BubblR tab to be switched on
        _KR_APP._settings[("typer_kr", "enableBubblr")] = "false"
        _bt = TK.TyperDocker()
        check("with BubblR switched off the Batch tab is still there",
              _bt._tab_index_of("bubblr") is None
              and _bt._tab_index_of("batch") is not None)
        _bt._on_bp_box_added(20.0, 30.0, 120.0, 90.0)
        check("marking by hand works with BubblR off",
              len(_bt._bp_boxes) == 1 and _bt._bp_boxes[0]["x"] == 20)
        _bt.editor.setPlainText("Only line")
        _bt.analyze()
        _bt.on_bp_batch_assign()
        check("pairing works with BubblR off",
              _bt._bp_assign == [0])
        _bt.deleteLater()
        _KR_APP._settings.pop(("typer_kr", "enableBubblr"), None)
    except Exception:                               # pragma: no cover
        check("Batch tab suite ran", False)
        import traceback
        traceback.print_exc()

# --- Batch placement: pair lines with bubbles, then fill them in one run ---
# The whole point of the batch is that it drives the NORMAL insert path once
# per bubble, so these tests check the wiring rather than the layout: does each
# bubble become the selection, does each line land on its own numbered layer,
# and does "undo batch" take back exactly those layers.
if imported:
    try:
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _bd = TK.TyperDocker()
        _bdoc = _FakeDoc(800, 1200)
        _KR_APP._doc = _bdoc
        _bd.editor.setPlainText("Page 1\nHello there\nSecond line\n"
                                "Page 2\nOn the next page")
        _bd.analyze()
        check("script parsed into units across two pages",
              len(_bd._pairs) == 3 and len(_bd._pages) == 2)

        _bd._bp_boxes = [{"x": 60, "y": 80, "w": 220, "h": 150,
                          "kind": "bubble", "shape": "rect", "fill": 1.0},
                         {"x": 380, "y": 300, "w": 240, "h": 160,
                          "kind": "bubble", "shape": "round", "fill": 0.78}]
        _bd._bp_assign = []
        _bd.bp_batch_page_chk.setChecked(True)
        _bd.on_bp_batch_assign()
        check("page 1's two lines pair with the two bubbles",
              _bd._bp_assign == [0, 1])
        check("the table shows one row per bubble",
              _bd.bp_batch_table.rowCount() == 2)
        check("the text column previews the paired line",
              _bd.bp_batch_table.item(0, 2).text() == "Hello there")

        # an SFX box must not consume a line
        _bd._bp_boxes.insert(1, {"x": 300, "y": 100, "w": 90, "h": 60,
                                 "kind": "sfx", "shape": "rect", "fill": 1.0})
        _bd._bp_assign = []
        _bd.on_bp_batch_assign()
        check("an SFX box is passed over, the next bubble keeps its line",
              _bd._bp_assign == [0, -1, 1])
        del _bd._bp_boxes[1]
        _bd._bp_assign = []
        _bd.on_bp_batch_assign()

        # a gap fixes an off-by-one after a false detection
        _bd._bp_assign = TK.BB.insert_gap(_bd._bp_assign, 0)
        check("inserting a gap moves the lines down one bubble",
              _bd._bp_assign == [-1, 0])
        _bd._bp_assign = TK.BB.remove_gap(_bd._bp_assign, 0, len(_bd._pairs))
        check("removing it again restores the pairing",
              _bd._bp_assign == [0, 1])

        # selecting a box really goes through Krita's selection
        check("a bubble box becomes the document selection",
              _bd._select_box(_bd._bp_boxes[0])
              and _bdoc.sel.x() == 60 and _bdoc.sel.width() == 220)
        check("a round bubble gets an elliptical selection, not a rectangle",
              _bd._select_box(_bd._bp_boxes[1])
              and _bdoc.sel.pixelData(0, 0, 240, 160).count(0) > 0)

        # the run itself: no dialog in review mode, so drive that one
        _bd.font_picker.setCurrentFamily("Arial")
        _bd.bp_batch_review_chk.setChecked(False)
        _placed = []
        _real_insert = _bd.insert_arrangement

        def _spy(cand, advance, replace=None):
            _placed.append((_bd._index, cand["px"]))
            return _real_insert(cand, advance, replace)

        _bd.insert_arrangement = _spy
        _bd._bp_run = {"pairs": TK.BB.batch_pairs(_bd._bp_assign,
                                                  len(_bd._pairs)),
                       "at": 0, "done": 0, "skipped": 0, "units": [],
                       "review": False, "waiting": False, "back_to": 0}
        # run the chain synchronously: tick until the run is over
        for _ in range(10):
            if _bd._bp_run is None:
                break
            _bd._bp_batch_tick()
        check("every paired bubble was filled once",
              len(_placed) == 2)
        check("each line was placed under its own unit index",
              [u for u, _px in _placed] == [0, 1])
        check("both lines are marked done",
              _bd._done == {0, 1})
        check("both bubbles are marked placed",
              _bd._bp_placed == {0, 1})
        _bd.insert_arrangement = _real_insert

        # 'this page only' really limits the range
        _bd._index = 2                       # a unit on page 2
        _bd._bp_assign = []
        _bd.on_bp_batch_assign()
        check("on page 2 the batch only offers that page's single line",
              _bd._bp_assign == [2, -1])
        _bd.bp_batch_page_chk.blockSignals(True)
        _bd.bp_batch_page_chk.setChecked(False)
        _bd.bp_batch_page_chk.blockSignals(False)
        _bd._bp_assign = []
        _bd.on_bp_batch_assign()
        check("switched off, it draws from the whole script",
              _bd._bp_assign == [0, 1])

        # --- the script's own side of the pairing ---------------------
        _bd.bp_batch_page_chk.setChecked(False)      # the whole script
        _lst = _bd.bp_lines_list

        def _u_row(unit):
            """The row holding this unit - the page bars have no unit."""
            for _i in range(_lst.count()):
                if _lst.item(_i).data(Qt.ItemDataRole.UserRole) == unit:
                    return _i
            return -1

        def _line_rows():
            return [_i for _i in range(_lst.count())
                    if isinstance(_lst.item(_i).data(Qt.ItemDataRole.UserRole),
                                  int)]

        check("the batch tab shows the script, not an empty table",
              len(_line_rows()) == len(_bd._pairs))
        check("...with every line ticked and already paired, unasked",
              all(_lst.item(i).checkState() == Qt.CheckState.Checked
                  for i in _line_rows())
              and _bd._bp_assign == [0, 1])
        check("...and each line says which bubble it goes into",
              _bd._tr("bp_lines_to").format(n=1)
              in _lst.item(_u_row(0)).text())
        check("the count counts lines, not the page bars between them",
              _bd.bp_lines_count.text()
              == _bd._tr("bp_lines_count").format(
                  n=2, total=len(_bd._pairs), boxes=len(_bd._bp_boxes)))
        check("...and a page bar sits where the page begins",
              any(not isinstance(_lst.item(i).data(Qt.ItemDataRole.UserRole),
                                 int) for i in range(_lst.count())))

        _lst.item(_u_row(0)).setCheckState(Qt.CheckState.Unchecked)
        check("unticking a line takes it out and moves the rest up",
              _bd._bp_assign == [1, 2])   # the 3rd line moves into bubble 2
        _lst.item(_u_row(0)).setCheckState(Qt.CheckState.Checked)
        check("ticking it again puts it back where it was",
              _bd._bp_assign == [0, 1])

        _bd._bp_lines_set_all(False)
        check("None leaves nothing to place", _bd._bp_assign == [-1, -1])
        _bd._bp_lines_set_all(True)
        check("All brings every line back", _bd._bp_assign == [0, 1])

        _bd._done = {0}
        _bd._bp_lines_only_open()
        check("'only unplaced' skips what is already marked done",
              _lst.item(_u_row(0)).checkState() == Qt.CheckState.Unchecked
              and _bd._bp_assign[0] == 1)
        _bd._done = set()
        _bd._bp_lines_set_all(True)

        _bd._bp_lines_row(_u_row(1))
        check("clicking a line arms the bubble it is going into",
              _bd.bp_batch_table.currentRow() == 1)

        # --- writing in the Batch tab ----------------------------------
        _bd._index = 0
        _bd.bp_batch_page_chk.setChecked(False)
        _bd._bp_lines_set_all(True)
        _lst.setCurrentRow(_u_row(0))
        check("picking a line shows it in the field under the list",
              _bd.bp_line_edit.toPlainText() == _bd._pairs[0][1])
        _bd.bp_line_edit.setPlainText("Written in the Batch tab")
        check("typing there changes the script itself",
              _bd._pairs[0][1] == "Written in the Batch tab")
        check("...and what the run would place",
              _bd._unit_text(0) == "Written in the Batch tab")
        check("...and the row says so without being rebuilt underneath",
              "Written in the Batch tab" in _lst.item(_u_row(0)).text()
              and _lst.item(_u_row(0)).data(
                  TK.ScriptLineDelegate.TEXT_ROLE)
              == "Written in the Batch tab"
              and _lst.item(_u_row(0)).checkState()
              == Qt.CheckState.Checked)
        check("...and the Type tab's table agrees",
              _bd.table.item(0, 1).text() == "Written in the Batch tab")

        # typing in the row itself, and Enter for the next line
        _row = _u_row(0)
        _lst.setCurrentRow(_row)
        _lst.editItem(_lst.item(_row))
        _edit = _lst.findChild(QLineEdit)
        check("a row opens an editor on the line, without its number",
              _edit is not None and _edit.text() == _bd._pairs[0][1])
        _edit.setText("Typed into the row")
        _n_before = len(_bd._pairs)
        _bd._bp_line_delegate.eventFilter(
            _edit, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                             Qt.KeyboardModifier.NoModifier))
        check("Enter keeps what was typed",
              _bd._pairs[0][1] == "Typed into the row")
        check("...and opens a new line under it",
              len(_bd._pairs) == _n_before + 1 and _bd._pairs[1] == ("", ""))
        check("...which is the one the editor is now on",
              _lst.currentItem().data(Qt.ItemDataRole.UserRole) == 1)
        _bd._delete_line_at(1)
        _bd._bp_lines_set_all(True)
        _lst.setCurrentRow(_u_row(0))          # back where the next check starts

        _before = len(_bd._pairs)
        _bd._bp_line_add()
        check("+ Line writes one in after the selected line",
              len(_bd._pairs) == _before + 1 and _bd._pairs[1] == ("", ""))
        check("...on the page the line before it is on",
              _bd._pair_pages[1] == _bd._pair_pages[0])
        check("...ticked, so it is placed without another click",
              _u_row(1) >= 0
              and _lst.item(_u_row(1)).checkState() == Qt.CheckState.Checked)
        _bd.bp_line_edit.setPlainText("A line the translator forgot")
        check("...and writing into it fills that line",
              _bd._pairs[1][1] == "A line the translator forgot")
        _bd._delete_line_at(1)

        # the picker: the open scripts, switchable without leaving the tab
        _tabs = _bd.script_tabs.count()
        _bd.on_new_script()
        check("the picker lists every open script",
              _bd.bp_script_combo.count() == _tabs + 1)
        check("...and follows the script that is open",
              _bd.bp_script_combo.currentData() == _bd._active_sid)
        _bd.bp_script_combo.setCurrentIndex(0)
        check("picking one here opens it, in both tabs",
              _bd.script_tabs.currentIndex() == 0
              and _bd._active_sid == _bd.script_tabs.tabData(0)
              and len(_bd._pairs) == _before)
        _bd._bp_lines_set_all(True)

        _bd._index = 2                                # a line on page 2
        _bd.bp_batch_page_chk.setChecked(True)
        check("switching to this page offers that page's lines, all ticked",
              [_lst.item(i).data(Qt.ItemDataRole.UserRole)
               for i in _line_rows()] == [2]
              and _bd._bp_assign == [2, -1])


        # undo removes exactly the layers of the last run
        _bd._bp_last_units = [0, 1]
        _bd._done = {0, 1}
        _removed = []
        _real_remove = TK._remove_existing_layers
        TK._remove_existing_layers = (
            lambda doc, idx, box=None: (_removed.append(idx) or 1))
        try:
            _bd.on_bp_batch_undo()
        finally:
            TK._remove_existing_layers = _real_remove
        check("undo batch removes the layer of every unit it wrote",
              _removed == [1, 2])          # layer numbers are 1-based
        check("undo batch clears the done marks it set",
              _bd._done == set())
        check("undo batch cannot run twice",
              _bd._bp_last_units == []
              and not _bd.bp_batch_undo_btn.isEnabled())

        # review mode: the run parks on each bubble and is continued by the
        # normal insert path, not by a button of its own
        _bd._done = set()
        _bd._bp_placed = set()
        _bd._bp_assign = [0, 1]
        _bd._bp_run = {"pairs": TK.BB.batch_pairs(_bd._bp_assign,
                                                  len(_bd._pairs)),
                       "at": 0, "done": 0, "skipped": 0, "units": [],
                       "review": True, "waiting": False, "back_to": 0}
        _bd._bp_batch_tick()
        check("review mode parks on the first bubble instead of placing it",
              _bd._bp_run is not None and _bd._bp_run["waiting"]
              and _bd._bp_run["done"] == 0)
        check("review mode arms the bubble it is waiting on",
              _bd._bp_current == 0 and _bd._index == 0)
        check("review mode has the shape cards ready to pick from",
              len(_bd.shapr_widget._cands) > 0)
        # applying a shape through the normal path books it and moves on
        _bd.insert_arrangement(_bd.shapr_widget._cands[0], False, replace=True)
        check("applying a shape continues the run to the next bubble",
              _bd._bp_run is not None and _bd._bp_run["done"] == 1
              and _bd._bp_run["units"] == [0])
        # What the run did, per balloon. "11 placed, 1 skipped" does not
        # say WHICH, and the sizes are where looking pays: the median is
        # the letterer's own, about half land within a tenth of it.
        _bd._bp_result = {0: {"px": 40}, 1: {"why": "nofit"},
                          2: {"px": 38}, 3: {"px": 42}, 4: {"px": 12}}
        _bd._bp_mark_odd_sizes()
        check("a size far from the page's median is marked",
              _bd._bp_result[4].get("odd") is True)
        check("...and the ones that agree with the page are not",
              not _bd._bp_result[0].get("odd")
              and not _bd._bp_result[2].get("odd"))
        check("a skipped balloon keeps its reason, not a size",
              _bd._bp_result[1].get("why") == "nofit"
              and not _bd._bp_result[1].get("px"))
        _few = {0: {"px": 40}, 1: {"px": 12}}
        _bd._bp_result = _few
        _bd._bp_mark_odd_sizes()
        check("with too few sizes nothing is called odd - there is no "
              "page to compare against yet",
              not any(r.get("odd") for r in _bd._bp_result.values()))
        # and the column shows it
        _bd._bp_boxes = [{"x": 0, "y": 0, "w": 50, "h": 40, "kind": "bubble"},
                         {"x": 60, "y": 0, "w": 50, "h": 40, "kind": "bubble"}]
        _bd._bp_assign = [-1, -1]
        _bd._bp_style = [{}, {}]
        _bd._bp_result = {0: {"px": 40}, 1: {"why": "nofit"}}
        _bd._bp_batch_refresh()
        _t = _bd.bp_batch_table
        check("the table has a column for the run",
              _t.columnCount() == 6)
        check("...with the size a balloon was set at",
              "40" in (_t.item(0, 5).text() if _t.item(0, 5) else ""))
        check("...and why one was left out",
              _t.item(1, 5) is not None
              and _t.item(1, 5).text() == _bd._tr("bp_res_nofit"))
        _bd._bp_result = {}
        _bd._bp_batch_refresh()
        check("with no run behind it the column is empty, not stale",
              (_t.item(0, 5).text() if _t.item(0, 5) else "") == "")

        # Stop leaves what is placed on the page
        _bd.on_bp_batch_stop()
        check("stopping ends the run and keeps what was placed",
              _bd._bp_run is None and _bd._bp_last_units == [0])

        # nothing paired -> the run refuses to start
        _bd._bp_assign = [-1, -1]
        _bd._bp_run = None
        _bd.on_bp_batch_start()
        check("with nothing paired the batch does not start",
              _bd._bp_run is None)
        _bd.deleteLater()
        _KR_APP._doc = None
    except Exception:                               # pragma: no cover
        check("batch placement suite ran", False)
        import traceback
        traceback.print_exc()

# --- preset keybinds: one key switches speaker + style ---------------------
if imported:
    try:
        from PyQt6.QtGui import QKeySequence, QKeyEvent
        from PyQt6.QtGui import QFocusEvent as _QFocusEvent
        from PyQt6.QtCore import Qt as _Qt, QEvent as _QEvent
        from PyQt6.QtWidgets import QPlainTextEdit as _QPlainTextEdit
    except ImportError:
        from PyQt5.QtGui import QKeySequence, QKeyEvent
        from PyQt5.QtGui import QFocusEvent as _QFocusEvent
        from PyQt5.QtCore import Qt as _Qt, QEvent as _QEvent
        from PyQt5.QtWidgets import QPlainTextEdit as _QPlainTextEdit

if imported:
    try:
        _KR_APP._settings.pop(("typer_kr", "presetKeys"), None)
        _kd = TK.TyperDocker()
        _kd._groups = {
            "Serie": {"Hizashi": {"Normal Talk": {"size": 11}},
                      "Kuromiya": {"Normal Talk": {"size": 33}}},
            "Andere": {"Bob": {"Shout": {"size": 44}}},
        }
        _kd._group = "Serie"
        _kd._char = "Hizashi"
        _kd._keybinds = {}
        # a taken key now ASKS, and headless there is nobody to ask: answer
        # yes, which is what every binding in this suite means to do
        _kd._confirm = lambda *_a: True
        _kd.show()                  # the hook ignores keys for a closed docker
        _kd._refresh_chars_combo(select="Hizashi")
        _kd._refresh_presets_combo(select="Normal Talk")

        def _bind(doc, key):
            """What the user does: press a combination into the field."""
            doc.preset_key_edit.set_combo(key)
            doc._on_preset_key_edited()

        # bind Kuromiya's style while standing on Hizashi's
        _kd._char = "Kuromiya"
        _kd._refresh_chars_combo(select="Kuromiya")
        _kd._refresh_presets_combo(select="Normal Talk")
        _bind(_kd, "Ctrl+Alt+2")
        check("a keybind is stored against the selected character + preset",
              _kd._keybinds == {"Serie": {"Ctrl+Alt+2":
                                          ["Kuromiya", "Normal Talk"]}})
        check("it is written to the Krita settings",
              json.loads(_KR_APP._settings[("typer_kr", "presetKeys")])
              == {"Serie": {"Ctrl+Alt+2": ["Kuromiya", "Normal Talk"]}})
        check("the preset dropdown shows the key next to the style",
              any("[Ctrl+Alt+2]" in _kd.preset_combo.itemText(i)
                  for i in range(_kd.preset_combo.count())))

        import time as _time

        def _key_ev(kind, key, mods, repeat=False):
            return QKeyEvent(kind, key, mods, 0, 0, 0, "", repeat)

        _CTRL_ALT = (_Qt.KeyboardModifier.ControlModifier
                     | _Qt.KeyboardModifier.AltModifier)
        _ev2 = _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_2, _CTRL_ALT)
        check("a key event renders the same spelling the field stored",
              TK.key_event_string(_ev2) == "Ctrl+Alt+2")
        check("the docker installed an application-wide key hook",
              _kd._key_hook is not None)

        # now stand on Hizashi and press the key
        _kd._char = "Hizashi"
        _kd._refresh_chars_combo(select="Hizashi")
        _kd._refresh_presets_combo(select="Normal Talk")
        _kd.size_spin.setValue(11)
        _kd._trigger_keybind("Kuromiya", "Normal Talk")
        check("pressing the key switches the character",
              _kd._char == "Kuromiya"
              and _kd.char_combo.currentData() == "Kuromiya")
        check("pressing the key applies that character's style",
              _kd.size_spin.value() == 33)
        check("and selects the preset it came from",
              _kd._preset_ref(_kd.preset_combo.currentData())[1] == "Normal Talk")
        check("the use is counted like a hand-picked preset",
              _kd._preset_usage["Serie"]["Kuromiya"]["Normal Talk"] >= 1)

        # a second preset on the same key takes it over
        _kd._char = "Hizashi"
        _kd._refresh_chars_combo(select="Hizashi")
        _kd._refresh_presets_combo(select="Normal Talk")
        _bind(_kd, "Ctrl+Alt+2")
        check("re-using a key moves it instead of binding it twice",
              _kd._keybinds["Serie"] == {"Ctrl+Alt+2": ["Hizashi",
                                                        "Normal Talk"]})
        check("the status line says which preset lost the key",
              "Kuromiya" in _kd.status.text() or "Normal Talk" in _kd.status.text())

        # bindings are per manga: the same key is free in the next series
        _kd._group = "Andere"
        _kd._char = "Bob"
        _kd._refresh_chars_combo(select="Bob")
        _kd._refresh_presets_combo(select="Shout")
        check("a key bound in another manga is left alone",
              _kd._key_hook.eventFilter(
                  None, _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_2,
                                _CTRL_ALT)) is False)
        _bind(_kd, "Ctrl+Alt+2")
        check("the same key binds again in the other manga",
              _kd._keybinds["Andere"] == {"Ctrl+Alt+2": ["Bob", "Shout"]}
              and _kd._keybinds["Serie"] == {"Ctrl+Alt+2": ["Hizashi",
                                                            "Normal Talk"]})

        # clearing, and a binding whose preset is gone
        _kd.on_preset_key_clear()
        check("the ✕ button unbinds the selected preset",
              "Andere" not in _kd._keybinds
              and _kd.preset_key_edit.combo() == "")
        _kd._group = "Serie"
        _kd._char = "Hizashi"
        _kd._refresh_chars_combo(select="Hizashi")
        _kd._refresh_presets_combo(select="Normal Talk")
        # deleting asks first now; headless there is nobody to answer, so
        # the seam is what answers. Both ways round, because "No" keeping
        # the preset is the whole point of asking.
        # the bin records what the WRITTEN table lost, so the presets this
        # test poked straight into _groups have to be written once first -
        # which is what on_preset_save does in real use
        _kd._save_groups()
        _kd._confirm = lambda *_a, **_k: False
        _kd.on_preset_delete()
        check("saying no to the question keeps the preset",
              "Normal Talk" in _kd._groups["Serie"]["Hizashi"])
        _kd._confirm = lambda *_a, **_k: True
        _kd.on_preset_delete()
        check("deleting a preset takes its keybind with it",
              _kd._keybinds.get("Serie", {}) == {})
        check("...and the preset itself is gone",
              "Normal Talk" not in _kd._groups["Serie"]["Hizashi"])
        check("...into the bin, with its settings",
              any(i["name"] == "Normal Talk" for i in _kd._trash))

        # a binding left over from an older session points nowhere: pressing
        # it says so once and cleans itself up
        _kd._keybinds = {"Serie": {"Ctrl+Alt+5": ["Kuromiya", "Weg"]}}
        _kd._trigger_keybind("Kuromiya", "Weg")
        check("a dead keybind removes itself instead of doing nothing",
              _kd._keybinds.get("Serie", {}) == {})

        # --- the key hook: the press itself, wherever the focus is -------
        _kd._char = "Kuromiya"
        _kd._refresh_chars_combo(select="Kuromiya")
        _kd._refresh_presets_combo(select="Normal Talk")
        _bind(_kd, "Ctrl+Alt+3")
        _kd._char = "Hizashi"
        _kd._refresh_chars_combo(select="Hizashi")
        _kd._refresh_presets_combo(select="Normal Talk")
        _kd.size_spin.setValue(11)

        _CTRL_ALT3 = lambda: _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_3,
                                     _CTRL_ALT)
        def _release(key, mods=_CTRL_ALT):
            _kd._key_hook.eventFilter(
                None, _key_ev(_QEvent.Type.KeyRelease, key, mods))

        check("the hook swallows a bound key and applies the preset",
              _kd._key_hook.eventFilter(None, _CTRL_ALT3()) is True
              and _kd._char == "Kuromiya" and _kd.size_spin.value() == 33)
        _release(_Qt.Key.Key_3)
        check("an unbound key passes straight through",
              _kd._key_hook.eventFilter(
                  None, _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_9,
                                _CTRL_ALT)) is False)
        _release(_Qt.Key.Key_9)
        check("a non-key event is not even looked at",
              _kd._key_hook.eventFilter(
                  None, _QEvent(_QEvent.Type.MouseMove)) is False)
        check("auto-repeat does not re-apply the preset",
              _kd._key_hook.eventFilter(
                  None, _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_3,
                                _CTRL_ALT, True)) is False)
        check("nothing is held between those presses", _kd._held == [])

        # ShortcutOverride is accepted AND consumed. Only accepting it leaves
        # a filter downstream free to ignore() it again, which hands the key
        # back to Krita's own action - the bug that made A+B do nothing.
        _over = _key_ev(_QEvent.Type.ShortcutOverride, _Qt.Key.Key_3, _CTRL_ALT)
        _over.ignore()
        check("ShortcutOverride for a bound key is claimed and consumed",
              _kd._key_hook.eventFilter(None, _over) is True
              and _over.isAccepted())

        # typing must never be eaten: an unmodified binding is ignored while a
        # text field has the focus
        _bind(_kd, "F9")
        _typing = _QPlainTextEdit()
        _typing.show()
        _typing.setFocus()
        _app.processEvents()
        _f9 = lambda: _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_F9,
                              _Qt.KeyboardModifier.NoModifier)
        check("a bare key is left to the text field that has the focus",
              _app.focusWidget() is _typing          # precondition, not a pass
              and _kd._key_hook.eventFilter(None, _f9()) is False)
        _release(_Qt.Key.Key_F9, _Qt.KeyboardModifier.NoModifier)
        _typing.hide()
        _typing.setParent(None)
        _typing.deleteLater()
        # a modified key, so only the recorder guard can be what saves it:
        # the focus lands on the field's internal line edit, not on the
        # QKeySequenceEdit, so this only passes if the guard walks upwards
        _bind(_kd, "Ctrl+Alt+4")
        for _i in range(_kd.main_tabs.count()):     # the field's own tab first
            _kd.main_tabs.setCurrentIndex(_i)
            _app.processEvents()
            if _kd.preset_key_edit.isVisible():
                break
        _kd.raise_()            # the text field above took the activation
        _kd.activateWindow()
        _kd.preset_key_edit.setFocus()
        _app.processEvents()
        _focus = _app.focusWidget()
        check("the key being recorded is not stolen by its own binding",
              _focus is not None and _focus is not _kd
              and TK.in_key_recorder(_focus)
              and _kd._key_hook.eventFilter(
                  None, _key_ev(_QEvent.Type.KeyPress, _Qt.Key.Key_4,
                                _CTRL_ALT)) is False)
        _release(_Qt.Key.Key_4)
        _kd.preset_key_edit.clearFocus()
        _app.processEvents()

        # --- combinations: A for Akarie, A+B (held together) for bold -----
        _kd._groups["Serie"]["Akarie"] = {"Normal": {"size": 12},
                                          "Bold": {"size": 40}}
        _kd._keybinds = {}
        _kd._held = []
        if _app.focusWidget() is not None:
            _app.focusWidget().clearFocus()        # bare keys, so no text field
            _app.processEvents()
        _kd._char = "Akarie"
        _kd._refresh_chars_combo(select="Akarie")
        _kd._refresh_presets_combo(select="Normal")
        _bind(_kd, "A")
        _kd._refresh_presets_combo(select="Bold")
        _bind(_kd, "A+B")
        check("a combination is stored like any other key",
              _kd._keybinds["Serie"] == {"A": ["Akarie", "Normal"],
                                         "A+B": ["Akarie", "Bold"]})
        check("the dropdown shows the combination next to the style",
              any("[A+B]" in _kd.preset_combo.itemText(i)
                  for i in range(_kd.preset_combo.count())))

        def _down(key, mods=None):
            return _key_ev(_QEvent.Type.KeyPress, key,
                           mods or _Qt.KeyboardModifier.NoModifier)

        def _up(key, mods=None):
            return _key_ev(_QEvent.Type.KeyRelease, key,
                           mods or _Qt.KeyboardModifier.NoModifier)

        _A, _B, _Z = _Qt.Key.Key_A, _Qt.Key.Key_B, _Qt.Key.Key_Z
        # press A on its own: the small binding, start to finish
        _kd.size_spin.setValue(11)
        check("pressing A applies the single-key binding",
              _kd._key_hook.eventFilter(None, _down(_A)) is True
              and _kd.size_spin.value() == 12)
        _kd._key_hook.eventFilter(None, _up(_A))
        check("letting go leaves nothing held",
              _kd._held == [] and _kd._held_applied is None)

        # hold A, add B: the bigger binding takes over, like Ctrl+C does
        _was = int(_kd._preset_usage.get("Serie", {})
                   .get("Akarie", {}).get("Normal", 0))
        _kd.size_spin.setValue(11)
        _kd._key_hook.eventFilter(None, _down(_A))
        check("A is remembered as held",
              _kd._held == [_A] and _kd.size_spin.value() == 12)
        check("adding B while A is down applies the combination",
              _kd._key_hook.eventFilter(None, _down(_B)) is True
              and _kd.size_spin.value() == 40)
        check("the style passed through on the way is not counted as used",
              int(_kd._preset_usage["Serie"]["Akarie"].get("Normal", 0)) == _was)
        check("the style actually asked for is",
              int(_kd._preset_usage["Serie"]["Akarie"].get("Bold", 0)) >= 1)
        _kd._key_hook.eventFilter(None, _up(_B))
        _kd._key_hook.eventFilter(None, _up(_A))
        check("both releases clear what is held", _kd._held == [])

        # the order the keys go down in is part of the binding
        _kd.size_spin.setValue(11)
        _kd._keybinds = {"Serie": {"A+B": ["Akarie", "Bold"]}}
        _kd._held = []
        check("B first, then A, is NOT the same combination",
              _kd._key_hook.eventFilter(None, _down(_B)) is False
              and _kd._key_hook.eventFilter(None, _down(_A)) is False
              and _kd.size_spin.value() == 11)
        check("it is held as B+A, which simply has no binding",
              _kd._held == [_B, _A])
        _kd._key_hook.eventFilter(None, _up(_A))
        _kd._key_hook.eventFilter(None, _up(_B))
        # bound the other way round, the same two keys are a second binding
        _kd._keybinds = {"Serie": {"A+B": ["Akarie", "Bold"],
                                   "B+A": ["Akarie", "Normal"]}}
        _kd._held = []
        _kd._key_hook.eventFilter(None, _down(_B))
        check("B then A reaches the binding written that way round",
              _kd._key_hook.eventFilter(None, _down(_A)) is True
              and _kd.size_spin.value() == 12)
        _kd._key_hook.eventFilter(None, _up(_A))
        _kd._key_hook.eventFilter(None, _up(_B))
        _kd.size_spin.setValue(11)
        _kd._key_hook.eventFilter(None, _down(_A))
        check("and A then B still reaches the other one",
              _kd._key_hook.eventFilter(None, _down(_B)) is True
              and _kd.size_spin.value() == 40)
        _kd._key_hook.eventFilter(None, _up(_B))
        _kd._key_hook.eventFilter(None, _up(_A))
        _kd._keybinds = {"Serie": {"A+B": ["Akarie", "Bold"]}}

        # a key that is part of no binding is Krita's, but still counted as
        # held, because it may yet complete one
        _kd.size_spin.setValue(11)
        check("a key that completes nothing passes through",
              _kd._key_hook.eventFilter(None, _down(_Z)) is False
              and _kd.size_spin.value() == 11 and _kd._held == [_Z])
        _kd._key_hook.eventFilter(None, _up(_Z))

        # auto-repeat from a held key must not re-apply anything
        _kd.size_spin.setValue(11)
        _kd._key_hook.eventFilter(None, _down(_B))
        _kd._key_hook.eventFilter(None, _down(_A))
        _kd.size_spin.setValue(11)
        check("auto-repeat of a held key changes nothing",
              _kd._key_hook.eventFilter(
                  None, _key_ev(_QEvent.Type.KeyPress, _A,
                                _Qt.KeyboardModifier.NoModifier, True)) is False
              and _kd.size_spin.value() == 11)
        check("the window going inactive forgets what was held",
              _kd._key_hook.eventFilter(
                  None, _QEvent(_QEvent.Type.WindowDeactivate)) is False
              and _kd._held == [])

        # --- the field: it records the gesture, not a count of presses ----
        _fld = _kd.preset_key_edit
        _recorded = []
        _fld.chordRecorded.connect(lambda: _recorded.append(_fld.combo()))
        _fld.set_combo("")
        _fld.keyPressEvent(_down(_A))
        check("the field shows the first key and keeps listening",
              _fld.combo() == "A" and _fld.is_recording()
              and _fld.text().endswith("\u2026"))
        _slow = _time.time() + 1.5             # no hidden window any more
        while _time.time() < _slow:
            _app.processEvents()
            _time.sleep(0.01)
        _fld.keyPressEvent(_down(_B))
        check("a second key held down joins the same combination",
              _fld.combo() == "A+B" and _recorded == [])
        _fld.keyReleaseEvent(_up(_B))
        check("letting go of one key is not the end of it",
              _recorded == [] and _fld.is_recording())
        _fld.keyReleaseEvent(_up(_A))
        check("letting go of the last key hands the combination over",
              _recorded == ["A+B"] and not _fld.is_recording()
              and _fld.text() == "A+B")

        # and it records the other order as the other binding
        _fld.set_combo("")
        _fld.keyPressEvent(_down(_B))
        _fld.keyPressEvent(_down(_A))
        check("holding B first records B+A, not A+B",
              _fld.combo() == "B+A")
        _fld.keyReleaseEvent(_up(_A))
        _fld.keyReleaseEvent(_up(_B))
        check("which is what gets handed over", _recorded[-1] == "B+A")

        # a modifier combination records exactly as it always did
        _fld.set_combo("")
        _fld.keyPressEvent(_down(_Qt.Key.Key_C,
                                _Qt.KeyboardModifier.ControlModifier))
        check("Ctrl+C is recorded as Ctrl+C",
              _fld.combo() == "Ctrl+C")
        _fld.keyReleaseEvent(_up(_Qt.Key.Key_C,
                                 _Qt.KeyboardModifier.ControlModifier))
        check("and is handed over when the key comes up",
              _recorded[-1] == "Ctrl+C")

        # Esc puts back what was bound; a lone modifier is not a key
        _n_rec = len(_recorded)                # whatever happened above
        _fld.set_combo("Ctrl+Alt+9")
        _fld.keyPressEvent(_down(_A))
        _fld.keyPressEvent(_down(_Qt.Key.Key_Control,
                                 _Qt.KeyboardModifier.ControlModifier))
        check("a modifier on its own is not recorded",
              _fld.combo() == "A")
        _fld.keyPressEvent(_down(_Qt.Key.Key_Escape))
        check("Esc puts back the binding that was there",
              _fld.combo() == "Ctrl+Alt+9" and not _fld.is_recording()
              and len(_recorded) == _n_rec)   # Esc records nothing

        # clicking in and straight back out must not unbind anything
        _fld.focusInEvent(_QFocusEvent(_QEvent.Type.FocusIn))
        _fld.focusOutEvent(_QFocusEvent(_QEvent.Type.FocusOut))
        check("clicking in and out leaves the binding alone",
              _fld.combo() == "Ctrl+Alt+9" and len(_recorded) == _n_rec)
        _fld.chordRecorded.disconnect()
        _fld.set_combo("")

        _kd._keybinds = {}
        _kd._held = []
        _kd._char = "Kuromiya"
        _kd._refresh_chars_combo(select="Kuromiya")
        _kd._refresh_presets_combo(select="Normal Talk")
        _bind(_kd, "Ctrl+Alt+3")
        _kd2 = TK.TyperDocker()
        check("bindings are read back on the next start",
              _kd2._load_keybinds()
              == {"Serie": {"Ctrl+Alt+3": ["Kuromiya", "Normal Talk"]}})
        _kd.hide()
        _kd2.deleteLater()
        _kd.deleteLater()
    except Exception:                               # pragma: no cover
        check("preset keybind suite ran", False)
        import traceback
        traceback.print_exc()

# Flush the pending deleteLater()s while the QApplication is still alive:
# the dockers own event filters installed on it, and letting those objects
# be destroyed at interpreter shutdown instead crashes inside Qt's teardown.
try:
    _app.processEvents()
except Exception:
    pass

# --- the mouse wheel must not change a control you are scrolling past ------
if imported:
    try:
        from typer_kr._qt import (Qt, QWheelEvent, QPoint, QPointF, QSlider,
                                  QSpinBox, QComboBox)
        from typer_kr.nowheel import (NoScrollSlider, NoScrollSpinBox,
                                      NoScrollComboBox)

        def _turn(widget, steps=1):
            centre = widget.rect().center()
            return QWheelEvent(QPointF(centre), widget.mapToGlobal(centre),
                               QPoint(0, 0), QPoint(0, 120 * steps),
                               Qt.MouseButton.NoButton,
                               Qt.KeyboardModifier.NoModifier,
                               Qt.ScrollPhase.ScrollUpdate, False)

        _ws = NoScrollSlider(Qt.Orientation.Horizontal)
        _ws.setRange(0, 100)
        _ws.setValue(50)
        _wsp = NoScrollSpinBox()
        _wsp.setRange(0, 100)
        _wsp.setValue(50)

        _ev = _turn(_ws)
        _app.sendEvent(_ws, _ev)
        check("a wheel turn over an unfocused slider changes nothing",
              _ws.value() == 50)
        check("...and the event is left for the scroll area underneath",
              not _ev.isAccepted())

        # A real focus chain needs an active window, which this suite has
        # not got - so the branch is driven directly: what is under test is
        # "the wheel works once the control has focus".
        _ws.hasFocus = lambda: True
        _app.sendEvent(_ws, _turn(_ws))
        check("a slider you clicked still answers the wheel",
              _ws.value() != 50)
        del _ws.hasFocus

        _app.sendEvent(_wsp, _turn(_wsp))
        check("the same rule holds for a spin box", _wsp.value() == 50)

        check("the wheel cannot hand focus to a control either",
              _ws.focusPolicy() == Qt.FocusPolicy.StrongFocus
              and _wsp.focusPolicy() == Qt.FocusPolicy.StrongFocus)

        # the panels must actually use them - this is the part that rots
        _KR_APP._settings[("typer_kr", "enableGiongo")] = "true"
        _wd = TK.TyperDocker()
        _plain = []
        for _panel, _label in ((_wd.giongo_panel, "Giongo"),
                               (_wd.fonts_panel, "Fonts")):
            if _panel is None:
                continue
            for _c in _panel.findChildren((QSlider, QSpinBox, QComboBox)):
                if not isinstance(_c, (NoScrollSlider, NoScrollSpinBox,
                                       NoScrollComboBox)):
                    _plain.append("%s: %s" % (_label, type(_c).__name__))
        if _plain:
            print("       ungeschuetzt: " + "; ".join(_plain[:6]))
        check("every slider and picker in the scrolling tabs is wheel-safe",
              not _plain)
        _wd.deleteLater()
        _app.processEvents()
    except Exception:                               # pragma: no cover
        check("wheel-guard suite ran", False)
        import traceback
        traceback.print_exc()

# --- Giongo must cost nothing while its tab is behind another --------------
# Krita builds every docker tab at startup. The panel used to schedule a
# preview in its constructor, so Krita froze for 2.2 s drawing a picture into
# a hidden widget at 640x480 - a size nobody would ever see.
if imported:
    try:
        _KR_APP._settings[("typer_kr", "enableGiongo")] = "true"
        _gd = TK.TyperDocker()
        _gp = _gd.giongo_panel
        check("the Giongo panel exists", _gp is not None)

        _gd.main_tabs.setCurrentIndex(0)
        _app.processEvents()
        check("a tab that is not in front is switched off",
              _gp is not None and _gp._active is False)

        _drawn = []
        _real_framed = _gp._framed
        _gp._framed = lambda *a, **k: _drawn.append(1) or _real_framed(*a, **k)
        _gp._refresh_preview()
        check("...and refuses to render while it is switched off",
              not _drawn and _gp._pending)

        # opening it pays the bill, once
        _gi_idx = _gd._tab_index_of("giongo")
        _gd.main_tabs.setCurrentIndex(_gi_idx)
        _app.processEvents()
        check("opening the tab switches it on", _gp._active is True)
        _gp._refresh_preview()
        check("...and then it does render", bool(_drawn))

        # leaving it again stops the work, and the pending render is kept
        _drawn[:] = []
        _gd.main_tabs.setCurrentIndex(0)
        _app.processEvents()
        _gp.text_edit.setPlainText("ドン")
        _gp._refresh_preview()
        check("editing a closed tab costs nothing but is not forgotten",
              not _drawn and _gp._pending)

        # a resize that changes nothing must not schedule anything either:
        # setting a pixmap changes the label's size hint, and an
        # unconditional reschedule there lets a layout pass feed itself
        _gp.set_active(True)
        _gp._refresh_preview()
        _gp._preview_timer.stop()
        from typer_kr._qt import QResizeEvent, QSize as _QSize
        _same = _QSize(_gp.preview.width(), _gp.preview.height())
        _gp.resizeEvent(QResizeEvent(_same, _same))
        check("a resize to the same size schedules no new render",
              not _gp._preview_timer.isActive())

        _gp._framed = _real_framed
        _gd.deleteLater()
        _app.processEvents()
    except Exception:                               # pragma: no cover
        check("giongo-idle suite ran", False)
        import traceback
        traceback.print_exc()

# --- a loaded pattern crop offers its tile ---------------------------------
if imported:
    try:
        _pd = TK.TyperDocker()

        def _dot_image(w, h, px, py, r=3):
            img = _QImage(w, h, _QImage.Format.Format_ARGB32)
            img.fill(QColor(255, 255, 255))
            for cy in range(0, h + py, py):
                for cx in range(0, w + px, px):
                    for dy in range(-r, r + 1):
                        for dx in range(-r, r + 1):
                            if dx * dx + dy * dy <= r * r:
                                x, y = cx + dx, cy + dy
                                if 0 <= x < w and 0 <= y < h:
                                    img.setPixelColor(x, y, QColor(0, 0, 0))
            return img

        _crop = _dot_image(240, 180, 16, 12)
        _tile, _rep = _pd._find_pattern_tile(_crop)
        check("a crop of a pattern is reduced to its tile",
              _tile is not None and (_tile.width(), _tile.height()) == (16, 12))
        check("the report says what was found and how well",
              _rep["tile_w"] == 16 and _rep["tile_h"] == 12
              and _rep["score_x"] <= 0.35 and _rep["score_y"] <= 0.35
              and _rep["detail"] >= 0.8
              and _rep["how"] in ("single", "averaged"))
        check("the tile keeps the crop's colours, not a grey copy",
              _tile.format() != _QImage.Format.Format_Grayscale8)

        # an image that is already one tile has nothing to offer
        _single = _dot_image(16, 12, 16, 12)
        _t2, _r2 = _pd._find_pattern_tile(_single)
        check("an image that is already a tile is left alone", _t2 is None)

        # a photo-ish gradient is not a pattern
        _grad = _QImage(200, 150, _QImage.Format.Format_ARGB32)
        for _x in range(200):
            _c = QColor(_x * 255 // 200, _x * 255 // 200, _x * 255 // 200)
            for _y in range(150):
                _grad.setPixelColor(_x, _y, _c)
        _t3, _r3 = _pd._find_pattern_tile(_grad)
        check("a gradient is not offered as a pattern", _t3 is None)

        # the preview is what makes the offer judgeable: it has to show the
        # tile repeated, not the single tile
        _prev = _pd._preview_tiling(_tile, 160)
        check("the offer previews the tile repeated",
              not _prev.isNull() and _prev.width() == 160)

        # nothing is asked about an image the finder cannot read
        _bad = _QImage()
        check("an unreadable image is passed through untouched",
              _pd._offer_pattern_tile(_bad) is _bad)

        _pd.deleteLater()
        _app.processEvents()
    except Exception:                               # pragma: no cover
        check("pattern-crop suite ran", False)
        import traceback
        traceback.print_exc()

# --- colouring single words -----------------------------------------------
if imported:
    _c, _m = TK.parse_markup("Das ist {red|wichtig} hier")
    check("colour markup is taken out of the text",
          _c == "Das ist wichtig hier")
    check("only the marked word carries a colour",
          "".join(ch for ch, tok in zip(_c, _m) if isinstance(tok, tuple))
          == "wichtig")
    check("a colour name becomes a hex value",
          TK.L.style_of(_m[8]) == (False, "#e03030"))

    _c, _m = TK.parse_markup("{#E03030|**Laut!**}")
    check("bold and colour nest in either order",
          TK.L.style_of(_m[0]) == (True, "#e03030"))
    check("an uppercased hex value is still read",
          TK.color_hex("#E03030") == "#e03030")
    check("a three-digit hex expands",
          TK.color_hex("#f00") == "#ff0000")
    check("a name reads whatever the case conversion did to it",
          TK.color_hex("RED") == "#e03030" and TK.color_hex("Red") == "#e03030")
    check("nonsense is not a colour", TK.color_hex("{x}") == ""
          and TK.color_hex("#12") == "" and TK.color_hex("") == "")

    _c, _m = TK.parse_markup("a {x} b {red|c")
    check("braces that open nothing stay in the text",
          _c == "a {x} b c" and TK.L.style_of(_m[0]) == (False, None))
    check("an unclosed colour simply runs to the end",
          TK.L.style_of(_m[-1]) == (False, "#e03030"))

    _t, _s, _e = TK.color_selection("Das ist wichtig hier", 8, 15, "#e03030")
    check("the button wraps the selection",
          _t == "Das ist {#e03030|wichtig} hier")
    check("...and the selection still covers the same word",
          _t[_s:_e] == "wichtig")
    check("colouring again replaces instead of nesting",
          TK.color_selection("Das ist {#e03030|wichtig} hier", 17, 24,
                             "#2d6cdf")[0]
          == "Das ist {#2d6cdf|wichtig} hier")
    check("clearing takes the markup out again",
          TK.color_selection("Das ist {#e03030|wichtig} hier", 17, 24, "")[0]
          == "Das ist wichtig hier")
    check("without a selection nothing is touched",
          TK.color_selection("abc", 2, 2, "#f00") == ("abc", 2, 2))

    # whole lines: no selection means the line the cursor is in
    check("line_bounds finds the line around the cursor",
          TK.line_bounds("eins\nzwei\ndrei", 6) == (5, 9)
          and TK.line_bounds("eins\nzwei", 0) == (0, 4)
          and TK.line_bounds("eins", 99) == (0, 4))
    check("line_bounds on an empty field gives an empty line",
          TK.line_bounds("", 0) == (0, 0))
    check("a newline is not part of the line it ends",
          TK.line_bounds("eins\nzwei", 4) == (0, 4))

    _s2, _e2 = TK.line_bounds("SAG NICHTS", 3)
    check("colouring a whole line needs no selection",
          TK.color_selection("SAG NICHTS", _s2, _e2, "#e03030")[0]
          == "{#e03030|SAG NICHTS}")
    _multi = "EINS\nZWEI"
    _s3, _e3 = TK.line_bounds(_multi, 6)
    check("only the line the cursor is in is coloured",
          TK.color_selection(_multi, _s3, _e3, "#2d6cdf")[0]
          == "EINS\n{#2d6cdf|ZWEI}")
    _already = "{#e03030|SAG NICHTS}"
    _s4, _e4 = TK.line_bounds(_already, 0)
    check("recolouring a whole line replaces, it does not nest",
          TK.color_selection(_already, _s4, _e4, "#2d6cdf")[0]
          == "{#2d6cdf|SAG NICHTS}")
    check("a line colour takes over a single word's colour inside it",
          TK.color_selection("SAG {red|NICHTS}", 0, 16, "#2d6cdf")[0]
          == "{#2d6cdf|SAG NICHTS}")
    _nested = "{#e03030|SAG {blue|NICHTS}}"
    check("clearing a whole line takes every colour out of it",
          TK.color_selection(_nested, 0, len(_nested), "")[0] == "SAG NICHTS")

    # the whole way through: the inserted SVG has to carry the colour
    _ok, _key, _svg = insert(line="SAG {red|NICHTS}", outline=True,
                             outline_color=QColor(255, 255, 255),
                             outline_px=6)
    check("the inserted SVG colours the marked word",
          _ok and 'fill="#e03030"' in _svg)
    check("the markup itself is not in the drawn text",
          "{red|" not in _svg and "}" not in _svg and "NICHTS" in _svg)
    _fill_copy = _svg.rsplit("<text ", 1)[-1]
    check("the colour rides on the fill copy",
          'fill="#e03030"' in _fill_copy)
    _outline_copies = _svg.rsplit("<text ", 1)[0]
    check("the outline copy keeps the outline colour, not the word's",
          'fill="#e03030"' not in _outline_copies)
    _ok, _key, _plain = insert(line="SAG NICHTS")
    check("a line without markup gets no per-run fill at all",
          _ok and "fill=" in _plain and "<tspan" in _plain
          and "fill=" not in _plain.split("<tspan", 1)[1])

    # a word colour must not leak into the next line that has none
    _ok, _key, _svg3 = insert(line="{blue|EINS} ZWEI")
    check("an uncoloured word stays on the element's own fill",
          _svg3.count('fill="#2d6cdf"') == 1)

# --- the Swap tab (raws out, cleaned pages in) -----------------------------
if imported:
    try:
        import shutil as _shutil
        import tempfile as _tempfile
        import time as _time
        import zipfile as _swzip
        import typer_kr.swapr_ui as _SWUI
        from typer_kr.swapr.kra import build_tile_blob as _build_tiles

        _swtmp = _tempfile.mkdtemp(prefix="typer-swaptab-")
        _ts_dir = os.path.join(_swtmp, "ts")
        _cl_dir = os.path.join(_swtmp, "clean")
        _out_dir = os.path.join(_swtmp, "out")
        for _d2 in (_ts_dir, _cl_dir, _out_dir):
            os.makedirs(_d2)

        def _mini_kra(path, w=40, h=30, opacity=140):
            maindoc = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                "<!DOCTYPE DOC PUBLIC '-//KDE//DTD krita 2.0//EN' "
                "'http://www.calligra.org/DTD/krita-2.0.dtd'>\n"
                '<DOC xmlns="http://www.calligra.org/DTD/krita" '
                'syntaxVersion="2.0"><IMAGE name="Unnamed" width="%d" '
                'height="%d" colorspacename="RGBA" x-res="72" y-res="72">'
                '<layers><layer name="Text" filename="layer2" '
                'nodetype="shapelayer" visible="1" opacity="255" '
                'compositeop="normal" x="0" y="0" uuid="{a}"/>'
                '<layer name="Background" filename="layer4" '
                'nodetype="paintlayer" visible="1" opacity="%d" '
                'compositeop="normal" x="0" y="0" uuid="{b}"/>'
                '</layers></IMAGE></DOC>' % (w, h, opacity))
            with _swzip.ZipFile(path, "w") as z:
                z.writestr("mimetype", "application/x-kra")
                z.writestr("maindoc.xml", maindoc)
                z.writestr("Unnamed/layers/layer2.shapelayer/content.svg",
                           b"<svg/>")
                z.writestr("Unnamed/layers/layer4",
                           _build_tiles(bytes((0, 0, 255, 255)) * (w * h),
                                        w, h))

        for _n in (1, 2):
            _mini_kra(os.path.join(_ts_dir, "page %d.kra" % _n))
        _clean_img = _QImage(40, 30, _QImage.Format.Format_ARGB32)
        _clean_img.fill(QColor(10, 200, 30))
        _clean_img.save(os.path.join(_cl_dir, "page 1-Recuperado.png"), "PNG")
        _clean_img.save(os.path.join(_cl_dir, "page 2.png"), "PNG")
        # one clean of the wrong size, to see the refusal in the table
        _small = _clean_img.scaled(20, 15)

        _KR_APP._settings[("typer_kr", "enableSwap")] = "true"
        _sd = TK.TyperDocker()
        check("the Swap tab is there when it is switched on",
              _sd._tab_index_of("swap") is not None
              and _sd.swap_panel is not None)

        _panel = _sd.swap_panel
        _panel.ts_edit.setText(_ts_dir)
        _panel.clean_edit.setText(_cl_dir)
        _panel._rescan()
        check("both pages show up, paired by page number",
              _panel.table.rowCount() == 2
              and [os.path.basename(p.clean or "") for p in _panel._pairs]
              == ["page 1-Recuperado.png", "page 2.png"])
        check("the table says what will happen, in the interface language",
              "Background" in _panel.table.item(0, 2).text())

        # the target folder may not be a source folder
        _panel.out_edit.setText(_ts_dir)
        _panel.log.clear()
        _panel._on_run()
        check("the typeset folder is refused as the target",
              _panel._worker is None
              and _panel.log.toPlainText().strip() != "")

        # a real run, with Krita's exporter replaced so no document is opened
        _exported = []

        def _stub_export(kra_path, png_path):
            _exported.append(kra_path)
            _QImage(40, 30, _QImage.Format.Format_ARGB32).save(png_path, "PNG")
            return ""

        _real_add_png = _SWUI.SW.add_png
        _SWUI.SW.add_png = (
            lambda out, exporter=None: _real_add_png(out, _stub_export))
        try:
            _panel.out_edit.setText(_out_dir)
            _panel.png_chk.setChecked(True)
            _panel._on_run()
            _deadline = _time.time() + 30
            while _panel._worker is not None and _time.time() < _deadline:
                _app.processEvents()
                _time.sleep(0.02)
            check("both pages were transferred",
                  os.path.exists(os.path.join(_out_dir, "page 1.kra"))
                  and os.path.exists(os.path.join(_out_dir, "page 2.kra")))
            check("the PNG step ran on the UI thread, once per page",
                  len(_exported) == 2)
            check("the PNGs are there too",
                  os.path.exists(os.path.join(_out_dir, "page 1.png")))
        finally:
            _SWUI.SW.add_png = _real_add_png

        with _swzip.ZipFile(os.path.join(_out_dir, "page 1.kra")) as _z:
            check("the text layer came through untouched",
                  _z.read("Unnamed/layers/layer2.shapelayer/content.svg")
                  == b"<svg/>")
            check("the finished page is the file's own preview now",
                  _z.read("mergedimage.png")[:4] == b"\x89PNG")
        _doc = _SWUI.SW.KraDocument(os.path.join(_out_dir, "page 1.kra"))
        _bg = [l for l in _doc.top_level_layers()
               if l.get("name") == "Background"][0]
        check("the dimmed raw is replaced by a fully opaque clean",
              _bg.get("opacity") == "255")

        # a second run must not overwrite without being told to
        _panel.log.clear()
        _panel.overwrite_chk.setChecked(False)
        _panel._on_run()
        _deadline = _time.time() + 30
        while _panel._worker is not None and _time.time() < _deadline:
            _app.processEvents()
            _time.sleep(0.02)
        check("existing files are kept unless overwriting is asked for",
              "page 1.kra" in _panel.log.toPlainText())

        # switching the tab off keeps the panel alive (a run may be going on)
        _sd._on_enable_swap(False)
        check("switching the tab off hides it but keeps the panel",
              _sd._tab_index_of("swap") is None and _sd.swap_panel is not None)
        _sd._on_enable_swap(True)
        check("and switching it back on brings it back",
              _sd._tab_index_of("swap") is not None)

        _panel.shutdown()
        _sd.deleteLater()
        _app.processEvents()
        _shutil.rmtree(_swtmp, ignore_errors=True)
    except Exception:                               # pragma: no cover
        check("swap-tab suite ran", False)
        import traceback
        traceback.print_exc()

# --- the update check in the docker ---------------------------------------
if imported:
    try:
        _KR_APP._settings[("typer_kr", "updateCheck")] = "true"
        _KR_APP._settings.pop(("typer_kr", "updateChecked"), None)
        _KR_APP._settings.pop(("typer_kr", "updateLatest"), None)
        _ud = TK.TyperDocker()

        check("the label is hidden while nothing newer is known",
              _ud.update_lbl.isHidden() and _ud.update_lbl.text() == "")

        _ud._on_update_answer("99.0")
        check("a newer version shows up as a link",
              not _ud.update_lbl.isHidden() and "99.0" in _ud.update_lbl.text()
              and TK.UPD.PROJECT_URL in _ud.update_lbl.text())
        check("and the answer is remembered so the next start is instant",
              _KR_APP._settings[("typer_kr", "updateLatest")] == "99.0"
              and _KR_APP._settings[("typer_kr", "updateChecked")])

        _ud._on_update_answer("0.1")
        check("an older published version is not announced",
              _ud.update_lbl.isHidden() and _ud.update_lbl.text() == "")

        # a failed check must not stamp the clock, or it would go quiet for a
        # day over a network that was only briefly down
        _KR_APP._settings[("typer_kr", "updateChecked")] = "123"
        _ud._on_update_answer("")
        check("a failed check says nothing and does not reset the clock",
              _ud.update_lbl.isHidden()
              and _KR_APP._settings[("typer_kr", "updateChecked")] == "123")

        # switched off, nothing is asked at all
        _ud._on_update_toggle(False)
        check("the toggle is remembered",
              _KR_APP._settings[("typer_kr", "updateCheck")] == "false")
        _ud._update_probe = None
        _ud._start_update_check(force=True)
        check("switched off, no check is started",
              _ud._update_probe is None)

        # on and due: it starts a probe, with the fetch stubbed so the suite
        # never touches the network
        _real_fetch = TK.UPD.fetch_latest
        TK.UPD.fetch_latest = lambda *_a, **_k: "98.7"
        try:
            _KR_APP._settings[("typer_kr", "updateCheck")] = "true"
            _ud.update_chk.setChecked(True)
            _KR_APP._settings.pop(("typer_kr", "updateChecked"), None)
            _ud._update_probe = None
            _ud._start_update_check(force=True)
            check("switched on, a probe is started", _ud._update_probe is not None)
            _waited = _time.time() + 5
            while _ud._update_probe is not None and _time.time() < _waited:
                _app.processEvents()
                _time.sleep(0.02)
            check("the answer comes back on the UI thread and is shown",
                  _ud._update_probe is None
                  and not _ud.update_lbl.isHidden()
                  and "98.7" in _ud.update_lbl.text())
        finally:
            TK.UPD.fetch_latest = _real_fetch

        _ud.deleteLater()
        _app.processEvents()
        _KR_APP._settings[("typer_kr", "updateCheck")] = "false"
    except Exception:                               # pragma: no cover
        check("update-check suite ran", False)
        import traceback
        traceback.print_exc()

# --- Fonts tab: previewing your own text in every font ---------------------
if imported:
    try:
        _fd = TK.TyperDocker()
        _fp = _fd.fonts_panel
        _fp.add_favorite("Arial")
        _fp.add_favorite("Courier New")
        _fp.refresh()
        _app.processEvents()

        check("with no sample, a face spells the font's own name",
              _fp.sample_text() == "")
        _plain = _fp._make_face("Arial")
        check("and it renders", _plain is not False and _plain.width() > 1)

        # the width of the rendered mask is what gives the text away: the
        # sample is far longer than "Arial", so the pixmap has to grow
        _fp.sample_edit.setText("DON'T MOVE, KEI-CHAN")
        _fp._apply_sample()
        # The prewarm timer refills exactly what the two checks below are
        # about. Letting events run here made them pass or fail by timing
        # (about one run in three): stop it, look at what the sample change
        # left behind, and let the rendering happen afterwards.
        _fp._face_timer.stop()
        check("typing a sample is picked up",
              _fp.sample_text() == "DON'T MOVE, KEI-CHAN")
        _wide = _fp._make_face("Arial")
        check("the face now draws the sample, not the name",
              _wide is not False and _wide.width() > _plain.width() * 2)

        check("changing it drops the cached faces, which are keyed by family",
              _fp._face_cache == {} and _fp._tint_cache == {})
        check("and every face is queued to re-render",
              "Arial" in _fp._face_pending and "Courier New" in _fp._face_pending)

        _app.processEvents()
        check("the sample is remembered for the next session",
              _fp._store.ui_get("sample_text", "") == "DON'T MOVE, KEI-CHAN")

        # the name must stay findable: the delegate puts it in the grey suffix
        # once the face no longer spells it
        _delegate = _fp.list.itemDelegate()
        check("the delegate is told what the faces spell",
              _delegate._panel.sample_text() == "DON'T MOVE, KEI-CHAN")

        _fp.sample_edit.setText("")
        _fp._apply_sample()
        _app.processEvents()
        check("clearing it goes back to the font's name",
              _fp.sample_text() == ""
              and _fp._make_face("Arial").width() == _plain.width())

        # typing does not re-render on every keystroke
        _fp.sample_edit.setText("ab")
        check("a keystroke only arms the timer",
              _fp._sample_timer.isActive() and _fp.sample_text() == "")
        _fp._sample_timer.stop()
        _fp._apply_sample()
        check("the pause is what applies it", _fp.sample_text() == "ab")
        _fp.sample_edit.setText("")
        _fp._apply_sample()

        _fd.deleteLater()
        _app.processEvents()
    except Exception:                               # pragma: no cover
        check("font preview-text suite ran", False)
        import traceback
        traceback.print_exc()

# --- read_script routes a .pdf to the PDF reader ---------------------------
if imported:
    try:
        import tempfile as _tf_pdf
        _pdir = _tf_pdf.mkdtemp(prefix="typer_pdf_int_")
        _ppath = os.path.join(_pdir, "script.pdf")
        _runs = [(72, 700, "JP"), (300, 700, "EN"),
                 (72, 680, "\u3042"), (300, 680, "Hello world")]
        _body = []
        for _x, _y, _t in _runs:
            _hex = "".join("%04X" % ord(_c) for _c in _t)
            _body.append("BT /F1 12 Tf 1 0 0 1 %s %s Tm <%s> Tj ET"
                         % (_x, _y, _hex))
        _cmap = ("/CIDInit /ProcSet findresource begin begincmap\n"
                 "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
                 "1 beginbfrange\n<0020> <007E> <0020>\nendbfrange\n"
                 "1 beginbfchar\n<3042> <3042>\nendbfchar\nendcmap\n")
        _content = "\n".join(_body).encode("utf-8")
        _cm = _cmap.encode("utf-8")
        _pdf = bytearray(b"%PDF-1.4\n")
        _pdf += b"1 0 obj\n<</Type /Catalog /Pages 2 0 R>>\nendobj\n"
        _pdf += b"2 0 obj\n<</Type /Pages /Count 1 /Kids [10 0 R]>>\nendobj\n"
        _pdf += (b"4 0 obj\n<</Type /Font /Subtype /Type0 /BaseFont /Fx"
                 b" /Encoding /Identity-H /DescendantFonts [7 0 R]"
                 b" /ToUnicode 5 0 R>>\nendobj\n")
        _pdf += ("5 0 obj\n<</Length %d>>\nstream\n" % len(_cm)).encode()
        _pdf += _cm + b"\nendstream\nendobj\n"
        _pdf += b"7 0 obj\n<</Type /Font /Subtype /CIDFontType2>>\nendobj\n"
        _pdf += (b"10 0 obj\n<</Type /Page /Parent 2 0 R"
                 b" /MediaBox [0 0 612 792]"
                 b" /Resources <</Font <</F1 4 0 R>>>>"
                 b" /Contents 11 0 R>>\nendobj\n")
        _pdf += ("11 0 obj\n<</Length %d>>\nstream\n" % len(_content)).encode()
        _pdf += _content + b"\nendstream\nendobj\n"
        _pdf += b"trailer <</Root 1 0 R>>\n%%EOF\n"
        with open(_ppath, "wb") as _fh:
            _fh.write(bytes(_pdf))

        _text = TK.read_script(_ppath)
        check("read_script reads a .pdf as tab-separated rows",
              _text.split("\n") == ["JP\tEN", "\u3042\tHello world"])
        check("the file dialog offers .pdf in both languages",
              all("*.pdf" in TK.LANG[_lang]["file_filter"]
                  for _lang in ("en", "de")))
        check("a PDF problem has its own sentence in both languages",
              all(TK.LANG[_lang]["st_pdf_notext"] for _lang in ("en", "de")))
        import shutil as _sh_pdf
        _sh_pdf.rmtree(_pdir, ignore_errors=True)
    except Exception:                               # pragma: no cover
        check("pdf read_script suite ran", False)
        import traceback
        traceback.print_exc()

# --- the hook against Krita's own shortcuts, through real event delivery ----
# Everything above calls handle_preset_key. This lets Qt deliver the events and
# puts an application shortcut on the same bare letters, which is what Krita's
# tool shortcuts are: if the hook declines the ShortcutOverride for the first
# key of a combination, that action eats the KeyPress and A+B never fires.
if imported:
    try:
        from PyQt6.QtGui import QAction as _QAction
        from PyQt6.QtCore import QObject
    except ImportError:
        from PyQt5.QtWidgets import QAction as _QAction
        from PyQt5.QtCore import QObject
    try:
        _rd = TK.TyperDocker()
        _rd._groups = {"S": {"Ak": {"Bold": {"size": 40}}}}
        _rd._group = "S"
        _rd._char = "Ak"
        _rd._keybinds = {"S": {"A+B": ["Ak", "Bold"]}}
        _rd._held = []
        _rd.show()
        _target = QWidget()
        _target.show()
        _target.raise_()
        _target.activateWindow()
        _target.setFocus()
        _app.processEvents()

        _fired = []

        def _krita_action(spec):
            _a = _QAction(_target)
            _a.setShortcut(QKeySequence(spec))
            _a.setShortcutContext(_Qt.ShortcutContext.ApplicationShortcut)
            _a.triggered.connect(lambda *_x, s=spec: _fired.append(s))
            _target.addAction(_a)
            return _a

        _acts = [_krita_action("A"), _krita_action("B")]

        class _Spoiler(QObject):
            """The canvas filter that wants the letter as its own shortcut.

            It ignore()s the ShortcutOverride, which undoes a claim that was
            only accepted - after which Qt's shortcut map runs and the action
            eats the KeyPress. Installed on the widget, so it runs after the
            application-wide hook.
            """

            def eventFilter(self, obj, ev):
                if ev.type() == _QEvent.Type.ShortcutOverride:
                    ev.ignore()
                return False

        _spoiler = _Spoiler()
        _target.installEventFilter(_spoiler)
        _app.processEvents()

        def _type(key, kinds=(_QEvent.Type.ShortcutOverride,
                              _QEvent.Type.KeyPress)):
            for _kind in kinds:
                QApplication.sendEvent(
                    _target, _key_ev(_kind, key,
                                     _Qt.KeyboardModifier.NoModifier))
            _app.processEvents()

        _rd.size_spin.setValue(11)
        _type(_Qt.Key.Key_A)
        check("the first key of a combination is kept from Krita's shortcut",
              _rd._held == [_Qt.Key.Key_A] and _fired == [])
        _type(_Qt.Key.Key_B)
        check("holding A and pressing B really applies the combination",
              _rd.size_spin.value() == 40 and _fired == [])
        check("even though the widget filter tried to hand B back to Krita",
              _fired == [])
        _type(_Qt.Key.Key_B, (_QEvent.Type.KeyRelease,))
        _type(_Qt.Key.Key_A, (_QEvent.Type.KeyRelease,))
        check("and the releases leave nothing held", _rd._held == [])

        # the other half of it: a key TypeR has no use for must still work
        _acts.append(_krita_action("Z"))
        _app.processEvents()
        del _fired[:]
        _type(_Qt.Key.Key_Z)
        check("a key with no binding still reaches Krita's own shortcut",
              _fired == ["Z"])

        _target.hide()
        _target.deleteLater()
        _rd.hide()
        _rd.deleteLater()
        _app.processEvents()
    except Exception:                               # pragma: no cover
        check("real-delivery keybind suite ran", False)
        import traceback
        traceback.print_exc()

# --- what's new: announced once per version, and not to a new user ---------
if imported:
    try:
        # the suite runs with seenVersion already at the current one (see the
        # top); this block sets it back on purpose
        _KR_APP._settings[("typer_kr", "seenVersion")] = "1.0"
        _wd = TK.TyperDocker()
        _sections = _wd._whatsnew_due()
        check("an older seen version has something to announce",
              _sections and _sections[0][0] == TK.VERSION
              and len(_sections[0][1]) >= 1)
        check("and the version is recorded as announced",
              _KR_APP._settings[("typer_kr", "seenVersion")] == TK.VERSION)
        check("so asking again says nothing", _wd._whatsnew_due() == [])

        # switched off, it still records - turning it back on must not dump
        # a pile of old news
        _KR_APP._settings[("typer_kr", "seenVersion")] = "1.0"
        _wd.whatsnew_chk.setChecked(False)
        check("switched off it announces nothing", _wd._whatsnew_due() == [])
        check("but still records the version",
              _KR_APP._settings[("typer_kr", "seenVersion")] == TK.VERSION)
        _wd.whatsnew_chk.setChecked(True)
        check("the toggle is remembered in the settings",
              _KR_APP._settings[("typer_kr", "whatsNewOn")] == "true")

        # a fresh install is not greeted with release notes
        _KR_APP._settings.clear()
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        check("with nothing ever stored, the baseline is the current version",
              _wd._whatsnew_baseline() == TK.VERSION)
        _KR_APP._settings[("typer_kr", "presets")] = "{}"
        check("anything TypeR has stored means there was a previous version",
              _wd._whatsnew_baseline() == "")

        # the dialog renders the sections (built, not exec'd: it is modal)
        _KR_APP._settings[("typer_kr", "seenVersion")] = "1.0"
        _sections = _wd._whatsnew_due()
        _dlg = TK.WhatsNewDialog(None, _wd._tr, TK.VERSION, _sections)
        _html = TK.WhatsNewDialog._html(_wd._tr, _sections)
        check("the dialog lists every version it was given, with every line",
              all(v in _html for v, _ in _sections)
              and _html.count("<li") == sum(len(l) for _, l in _sections)
              and _html.count("<h3") == len(_sections))
        check("an older install gets more than just the newest version",
              len(_sections) > 1 and _sections[0][0] == TK.VERSION)
        check("it offers to keep showing after the next update",
              _dlg.keep_showing() is True)
        _dlg.deleteLater()
        _wd.deleteLater()
        _KR_APP._settings.clear()
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
    except Exception:                               # pragma: no cover
        check("what's-new suite ran", False)
        import traceback
        traceback.print_exc()

# --- the hello a brand-new installation gets ------------------------------
# The slot was free on purpose: a fresh install is not greeted with release
# notes. What it is greeted with is the one thing in a docker that cannot be
# seen - that it answers to the keyboard. It waits for a canvas, because at
# Krita's start screen there is no docker on screen to point at.
if imported:
    try:
        _KR_APP._settings.clear()
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _gd = TK.TyperDocker()
        # the decision is taken in __init__, before building the docker
        # writes settings of its own that would make it look used
        check("a brand-new installation is greeted", _gd._greet_due is True)
        check("but nothing is written down before it is shown",
              ("typer_kr", "greeted") not in _KR_APP._settings)

        # the seam the greeting goes through, so no modal opens headless
        _greet_key = []
        _gd._show_greeting = lambda key: (_greet_key.append(key), False)[1]

        _canvas = []
        _gd._notices_ready = lambda: bool(_canvas)
        _gd._notices_pending = True
        _gd._startup_notices()
        check("with no canvas it waits rather than greeting",
              _gd._greet_due is True and _gd._notices_pending is True
              and _greet_key == [])
        # closing a dialog calls nobody back, so it has to ask again itself
        check("...and arms itself to look again",
              _gd._whatsnew_timer.isActive() is True)
        # the real check, not the stub: this docker is never put on screen
        check("the real check says no while the docker is not shown",
              TK.TyperDocker._notices_ready(_gd) is False)
        _canvas.append(True)
        _gd.canvasChanged(None)
        check("the first canvas brings it", _gd._greet_due is False
              and _gd._notices_pending is False and len(_greet_key) == 1)
        check("it names the key the way this keyboard spells it",
              _greet_key[0] == TK.native_key_text("Ctrl+Space"))
        check("...and only then is it written down",
              _KR_APP._settings[("typer_kr", "greeted")] == TK.VERSION)
        check("so asking again says no", _gd._first_run_due() is False)
        check("and a second canvas says nothing more",
              _gd._maybe_greet() is False and _gd._startup_notices() is None)

        del _KR_APP._settings[("typer_kr", "greeted")]
        _KR_APP._settings[("typer_kr", "presets")] = "{}"
        check("someone who has used TypeR before is not greeted",
              _gd._first_run_due() is False)

        # ...but can ask for it, which is the only way anyone who has
        # TypeR can ever look at the thing
        _KR_APP._settings[("typer_kr", "greeted")] = TK.GREET_AGAIN
        check("asking for it brings it back", _gd._first_run_due() is True)
        _gd._greet_due = True
        _gd._maybe_greet()
        check("...and showing it uses the asking up",
              _KR_APP._settings[("typer_kr", "greeted")] == TK.VERSION
              and _gd._first_run_due() is False)

        # the button that was the point of the whole window
        _gd._show_greeting = lambda key: True
        _gd._greet_due = True
        _gd.keys_toggle.setChecked(False)
        _gd.main_tabs.setCurrentIndex(0)
        _gd._maybe_greet()
        _bar = _gd.main_tabs.tabBar()
        check("the keys button lands on the list: right tab, opened",
              _gd.keys_toggle.isChecked() is True
              and _bar.tabData(_gd.main_tabs.currentIndex()) == "setup")

        # moved to another tab, the greeting still has to find it
        _gd._panel_tab["keys_overview"] = "style"
        _gd.main_tabs.setCurrentIndex(0)
        check("wherever the panel has been dragged to",
              _gd.show_keys_panel() is True
              and _bar.tabData(_gd.main_tabs.currentIndex()) == "style")
        _gd._panel_tab["keys_overview"] = "setup"

        _fr = TK.FirstRunDialog(None, _gd._tr, "Strg+Leertaste")
        check("the window says the key in so many words",
              "Strg+Leertaste" in _fr.findChild(TK.QLabel).text())
        check("and does not jump to the list on its own",
              _fr.wants_keys() is False)
        _fr._take_me_there()
        check("the keys button asks for it", _fr.wants_keys() is True)
        _fr.deleteLater()

        _gd.deleteLater()
        _KR_APP._settings.clear()
        _KR_APP._settings[("typer_kr", "tabOrderRepairV2")] = "done"
        _KR_APP._settings[("typer_kr", "seenVersion")] = TK.VERSION
    except Exception:                               # pragma: no cover
        check("first-run suite ran", False)
        import traceback
        traceback.print_exc()

# --- the text fill: a colour, a pattern or a gradient, in one window ------
# The colour dialog is where somebody goes to make the text look different,
# and the pattern generator was a window away in a panel most people never
# open. The rule in the chooser is the only one that needs no explaining:
# the tab you are on is the fill you get.
if imported:
    try:
        from typer_kr.fillpick_ui import (FillChooserDialog as _FCD,
                                          MODE_COLOR as _M_COL,
                                          MODE_PATTERN as _M_PAT,
                                          MODE_GRADIENT as _M_GRAD)
        from typer_kr._qt import QRectF as _QRectF
        _fd = TK.TyperDocker()
        _fc = _FCD(None, _fd._tr, TK.QColor(10, 20, 30))
        check("the chooser has one tab per kind of fill",
              _fc.tabs.count() == 3)
        check("it opens on the colour, which is what it grew out of",
              _fc.mode() == _M_COL and _fc.tile() is None
              and _fc.gradient_spec() is None)
        check("...with the colour it was handed",
              _fc.color().name() == TK.QColor(10, 20, 30).name())

        _seen = []
        _fc.fillChanged.connect(lambda m, c, t, s: _seen.append(m))
        _fc.tabs.setCurrentIndex(1)
        check("the pattern tab opens on the patterns that already exist",
              _fc.mode() == _M_PAT and not _fc.building()
              and _fc.tile() is None)
        _fc.browser.own_btn.click()
        _tile = _fc.tile()
        check("'make your own' swaps in the generator, which has a tile",
              _fc.building() and _tile is not None and not _tile.isNull()
              and _fc.gradient_spec() is None)
        _fc.back_btn.click()
        check("and the way back to the shelf is one button",
              not _fc.building() and _fc.tile() is None)
        _fc.tabs.setCurrentIndex(2)
        _spec = _fc.gradient_spec()
        check("the gradient tab carries what it takes to re-render it",
              _fc.mode() == _M_GRAD and _spec is not None
              and "kind" in _spec and "angle_deg" in _spec)
        check("changing tab says so, so the preview can follow at once",
              _seen[:1] == [_M_PAT] and _seen[-1] == _M_GRAD)
        check("the tab is the switch: no second one inside a panel",
              _fc.pattern.gradient_chk.isHidden()
              and _fc.gradient.gradient_chk.isHidden()
              and _fc.pattern.is_gradient() is False
              and _fc.gradient.is_gradient() is True)
        check("a pattern panel drops the fade that is only a gradient",
              _fc.pattern.kind.findData("smooth") < 0
              and _fc.gradient.kind.findData("smooth") >= 0)
        check("and neither keeps the buttons of a window of its own",
              _fc.pattern.apply_sel_btn.isHidden()
              and _fc.pattern.findChild(TK.QDialogButtonBox).isHidden())
        # the rings: as many as you like, and NOT one of the tabs - an
        # outline is not a fill, it sits around whatever the fill is
        _seen_rings = []
        _fc.outlinesChanged.connect(
            lambda on, r: _seen_rings.append((on, list(r))))
        _fc.set_outlines(True, [("#ffffff", 4), ("#000000", 10)])
        check("the window shows the outlines the text has",
              _fc.outlines() == (True, [("#ffffff", 4.0), ("#000000", 10.0)])
              and _seen_rings == [])
        _fc._add_ring()
        _fc._add_ring()
        check("another one, and another, each wider than the widest",
              [px for _c, px in _fc.outlines()[1]] == [4.0, 10.0, 14.0, 18.0])
        check("...and every change is announced, so the preview can follow",
              len(_seen_rings) == 2)
        _fc._drop_ring(0)
        check("one can be taken out of the middle without disturbing the rest",
              [px for _c, px in _fc.outlines()[1]] == [10.0, 14.0, 18.0])
        _fc._set_ring_px(0, 2)
        check("...and one can be made narrower",
              _fc.outlines()[1][0][1] == 2.0)
        _fc.outline_chk.setChecked(False)
        check("switching outlines off says so without losing the list",
              _fc.outlines()[0] is False
              and len(_fc.outlines()[1]) == 3)
        _fc.deleteLater()

        # Setup's standing answer for SFX letters that overlap. It is a
        # default, not a lock: the Giongo tab's dropdown still wins per word.
        _KR_APP._settings.pop(("typer_kr", "giongoOutlineMerged"), None)
        check("overlapping SFX outlines cut apart unless told otherwise",
              _fd._load_sfx_merge() is False)
        _told = []
        _fd.giongo_panel = type("P", (), {
            "use_merged_outlines": lambda _s, on: _told.append(on)})()
        _fd._on_sfx_merge_toggle(True)
        check("turning it on is remembered",
              _KR_APP._settings.get(("typer_kr", "giongoOutlineMerged"))
              == "true" and _fd._load_sfx_merge() is True)
        check("...and the word on screen follows at once", _told == [True])
        _fd._on_sfx_merge_toggle(False)
        check("turning it off again is remembered too",
              _fd._load_sfx_merge() is False and _told == [True, False])
        _fd.giongo_panel = None

        # the shelf itself: where the patterns come from is handed in as
        # callables, so the whole browser can be clicked without Krita
        from typer_kr.patternlib_ui import PatternBrowser as _PB

        def _img(c):
            _i = TK.QImage(8, 8, TK.QImage.Format.Format_ARGB32)
            _i.fill(c)
            return _i
        _store = [("mine", _img(0xFF112233), "p1.png"),
                  ("other", _img(0xFF445566), "p2.png")]
        _gone, _made = [], []

        def _from_sel():
            _made.append(1)
            _store.append(("cut out", _img(0xFF778899), "p3.png"))
            return _store[-1]
        _long = "09b_drawed_CrossedLine_and_then_some.png"
        _pb = _PB(None, _fd._tr, {
            "krita": lambda: [("canvas", _img(0xFF010203)),
                              (_long, _img(0xFF030201))],
            "saved": lambda: list(_store),
            "delete": lambda k: _gone.append(k),
            "selection": _from_sel,
        })
        check("both shelves are filled from what was handed in",
              _pb.krita_list.count() == 2 and _pb.custom_list.count() == 2)
        # an icon view makes every cell as wide as its own label unless it
        # is told otherwise, and Krita's pattern names are long: two to a
        # row, thumbnails lost in a field of text
        _pb.resize(380, 340)
        _grid = _pb.krita_list
        check("three patterns to a row, however long the names",
              _grid.gridSize().width() * 3 <= _grid.viewport().width() + 8
              and _grid.gridSize().width() * 4 > _grid.viewport().width())
        check("...so a long name is cut to the cell, not the other way round",
              _grid.item(1).text() != _long
              and _long in _grid.item(1).toolTip())
        _pb.search.setText("crossed")
        check("and the search still searches the whole name",
              not _grid.item(1).isHidden() and _grid.item(0).isHidden())
        _pb.search.setText("")
        check("nothing is chosen until something is clicked",
              _pb.tile() is None)
        check("a source nobody handed in takes its button away",
              not _pb.sel_btn.isHidden() and _pb.import_btn.isHidden())
        _pb.tabs.setCurrentIndex(1)
        _pb.custom_list.setCurrentRow(0)
        check("clicking a pattern makes it the fill",
              _pb.tile() is not None
              and _pb.tile().pixel(1, 1) == 0xFF112233)
        check("...and its name and size are on show",
              "mine" in _pb.title.text() and "8" in _pb.title.text())
        _pb.search.setText("oth")
        check("the search box hides what it does not match",
              _pb.custom_list.item(0).isHidden()
              and not _pb.custom_list.item(1).isHidden())
        _pb.search.setText("")
        _pb.sel_btn.click()
        check("a pattern cut out of the selection lands on the shelf, chosen",
              len(_made) == 1 and _pb.custom_list.count() == 3
              and _pb.tile().pixel(1, 1) == 0xFF778899)
        _pb.custom_list.setCurrentRow(0)
        _pb.del_btn.click()
        check("delete asks the host to forget that one", _gone == ["p1.png"])
        _pb.tabs.setCurrentIndex(0)
        check("Krita's own patterns cannot be deleted - they are Krita's",
              not _pb.del_btn.isEnabled())
        _owned = []
        _pb.makeOwnRequested.connect(lambda: _owned.append(1))
        _pb.own_btn.click()
        check("'make your own' is a request, not a thing the shelf does",
              _owned == [1])
        _pb.deleteLater()

        # what the docker keeps when the window is accepted
        _fd._save_generated_pattern = lambda img: "pattern_test.png"
        _fc2 = _FCD(None, _fd._tr, TK.QColor(1, 2, 3))
        _fc2.tabs.setCurrentIndex(2)
        _fd._take_fill(_fc2)
        check("accepting a gradient keeps the tile, its file and its spec",
              _fd._fill_pattern_img is not None
              and _fd._fill_pattern_path == "pattern_test.png"
              and _fd._fill_pattern_stretch is True
              and _fd._fill_pattern_grad_spec is not None)
        _fc2.tabs.setCurrentIndex(1)
        _fc2.show_generator()
        _fd._take_fill(_fc2)
        check("a pattern is kept the same way but is not stretched",
              _fd._fill_pattern_img is not None
              and _fd._fill_pattern_stretch is False
              and _fd._fill_pattern_grad_spec is None)
        _fc2.tabs.setCurrentIndex(0)
        _fd._take_fill(_fc2)
        check("...and going back to a colour drops every bit of it",
              _fd._fill_pattern_img is None
              and _fd._fill_pattern_path == ""
              and _fd._fill_pattern_krita_name == ""
              and _fd._fill_pattern_stretch is False
              and _fd._fill_pattern_grad_spec is None)
        _fc2.deleteLater()

        # a gradient is one picture of a fade: tiled it is a stripe pattern
        _pimg = TK.QImage(4, 4, TK.QImage.Format.Format_ARGB32)
        _pimg.fill(0xFF000000)
        _tiled = TK._fill_brush(_pimg, 100, False, _QRectF(0, 0, 80, 20))
        _fitted = TK._fill_brush(_pimg, 100, True, _QRectF(0, 0, 80, 20))
        check("a pattern repeats across the text",
              _tiled.transform().isIdentity())
        check("a gradient is laid over it once instead",
              not _fitted.transform().isIdentity()
              and abs(_fitted.transform().m11() - 20.0) < 1e-6
              and abs(_fitted.transform().m22() - 5.0) < 1e-6)

        # and the preview is told about it again, with no experiment to tick
        _fd._fill_pattern_img = _pimg
        _fd._fill_pattern_stretch = True
        _opts = TK.TextPreview._pattern_opts(_fd.preview, _fd)
        check("the preview fills the text with it once more",
              _opts["fill_pattern_img"] is not None
              and _opts["fill_stretch"] is True)
        _fd._fill_pattern_img = None
        _fd._fill_pattern_stretch = False

        check("and the insert can be told to fit it, not tile it",
              "fill_stretch" in TK.insert_text_layer.__code__.co_varnames)
        _fd.deleteLater()
    except Exception:                               # pragma: no cover
        check("fill-chooser suite ran", False)
        import traceback
        traceback.print_exc()

# --- the script's comments follow the line in front of you ---------------
# They used to be refreshed from _refresh_view only, and clicking a row in
# the table does not go through that - so the line before's notes stayed up
# until something else happened to refresh. From the outside: notes that
# arrive too early, too late, or do not leave.
if imported:
    try:
        from typer_kr import comments as _CM
        _cd = TK.TyperDocker()
        _cd._pairs = [("", "one"), ("", "two"), ("", "three")]
        _cd._pair_pages = ["p1", "p1", "p2"]
        _cd._script_comments = [
            _CM.Comment(id="a", author="Mia", text="note on line two",
                        lines=[1]),
            _CM.Comment(id="b", author="Mia", text="note on page two",
                        lines=[2]),
        ]
        _cd._index = 0
        _cd._show_current()
        check("a line with no note shows no panel",
              _cd._comments_panel.isVisibleTo(_cd._comments_panel.parent())
              is False)

        # the way a typesetter actually moves: clicking the row
        _cd.table.setRowCount(3)
        for _r in range(3):
            _cd.table.setItem(_r, 0, TK.QTableWidgetItem(str(_r)))
        _cd.table.selectRow(1)
        _cd._on_table_select()
        check("clicking a row brings that line's note up",
              "note on line two" in _cd.comments_view.toHtml())
        _cd.table.selectRow(0)
        _cd._on_table_select()
        check("...and clicking away takes it down again",
              _cd._comments_shown is None)

        # stepping has to agree with clicking
        _cd._index = 1
        _cd._refresh_view()
        _html_two = _cd.comments_view.toHtml()
        check("stepping onto the same line shows the same note",
              "note on line two" in _html_two)

        # re-showing the line for some other reason must not redraw it:
        # setHtml scrolls a long note back to the top
        _drawn = []
        _real_set = _cd.comments_view.setHtml
        _cd.comments_view.setHtml = lambda h: (_drawn.append(h),
                                               _real_set(h))[1]
        _cd._show_current()
        _cd._show_current()
        check("showing the same line again does not redraw the note",
              _drawn == [])
        _cd._index = 2
        _cd._show_current()
        check("...but a different line does",
              len(_drawn) == 1 and "note on page two" in _drawn[0])
        _cd.comments_view.setHtml = _real_set

        # a batch run moves the line too
        _cd._index = 0
        _cd._show_current()
        _cd._index = 1
        _cd._refresh_comments()
        check("a line moved from anywhere else still updates the notes",
              "note on line two" in _cd.comments_view.toHtml())

        # no script, no notes - and no index into an empty list either
        _cd._pairs = []
        _cd._show_current()
        check("with no script there is nothing to show and nothing to crash",
              _cd._comments_shown is None)
        _cd.deleteLater()
    except Exception:                               # pragma: no cover
        check("script-comments suite ran", False)
        import traceback
        traceback.print_exc()

# --- the font search can show the Fonts tab beside its list ---------------
# The second tab holds the REAL panel, borrowed while the window is open.
# A copy would keep its own idea of the categories and the two would
# drift apart the first time anything was starred. It is borrowed through
# a holder on each side, so the panel is never pulled out of a layout
# that is being torn down - the bug that crashed Krita once already.

from typer_kr.fontfav_ui import FontSearchDialog as _FSD       # noqa: E402
from typer_kr._qt import QWidget as _QW2, QVBoxLayout as _QVL2  # noqa: E402
from typer_kr.fontfav_ui import _ROLE_FAMILY as _ROLE2   # noqa: E402
from typer_kr._qt import Qt as _Qt2                      # noqa: E402

_ftr = lambda k, **kw: k                                  # noqa: E731
_fhome = _QW2()
_fhl = _QVL2(_fhome)
_fpanel = _QW2()
_fhl.addWidget(_fpanel)

check("without a panel the font search is what it always was",
      _FSD(None, _ftr, ["Arial", "Impact"]).tabs is None)

# right-click a font in the search list to star it. The panel is on loan
# to the window anyway, so the star goes through its store: one store,
# one save, and the Fonts tab behind the tab bar is right at once.
from typer_kr.fontfav_ui import FontFavoritesPanel as _FFP   # noqa: E402
_sav = {}
_spanel = _FFP(families_fn=lambda: ["Arial", "Impact"],
               apply_fn=lambda f: None,
               load_fn=lambda: _sav.get("j", ""),
               save_fn=lambda j: _sav.__setitem__("j", j),
               tr=_ftr)
check("the panel can be told to star a family from outside",
      _spanel.set_favorite("Impact") and _spanel._store.fonts() == ["Impact"])
check("...and it is written down, not just shown",
      "Impact" in _sav.get("j", ""))
check("...asking for what is already so changes nothing",
      _spanel.set_favorite("Impact") is False)
check("...and it comes off again",
      _spanel.set_favorite("Impact", False) and _spanel._store.fonts() == [])
check("a family with no name is not starred",
      _spanel.set_favorite("   ") is False)

_sdlg = _FSD(None, _ftr, ["Arial", "Impact"], stars=set(), panel=_spanel)
check("the search list offers a menu when there is somewhere to star to",
      _sdlg.list.contextMenuPolicy()
      == _Qt2.ContextMenuPolicy.CustomContextMenu)
check("...and offers none when there is not",
      _FSD(None, _ftr, ["Arial"]).list.contextMenuPolicy()
      != _Qt2.ContextMenuPolicy.CustomContextMenu)
_sdlg._stars.add("impact")
_sdlg._restar_rows("Impact")
check("the row shows the star the moment it is given",
      _sdlg.list.item(1).text() == "★  Impact"
      and _sdlg.list.item(0).text() == "Arial")
_sdlg._stars.discard("impact")
_sdlg._restar_rows("Impact")
check("...and loses it again without collecting stars",
      _sdlg.list.item(1).text() == "Impact")

_fdlg = _FSD(None, _ftr, ["Arial", "Impact"], stars={"arial"}, panel=_fpanel)
check("with one it has two tabs",
      _fdlg.tabs is not None and _fdlg.tabs.count() == 2)
check("...the list first, the Fonts panel second",
      _fdlg.tabs.tabText(0) == "fav_tab_search"
      and _fdlg.tabs.tabText(1) == "fav_tab_fonts")
check("...and the list is still what OK applies to", _fdlg.list.count() == 2)

# the Preset tab: manga, then character, then the font each preset holds.
# Which font does this character talk in - a question the search tab
# cannot answer, because it is about a character and not about a name.
_fpre = {"Houkago": {"Rei": {"Normal": {"font": "Anime Ace 3 BB"},
                             "Shout": {"font": "Argone"}},
                     "Sakamoto": {"Talk": {"font": "CCWildWords"}}},
         "Uesugi": {"Character 1": {"Box": {"font": "CCTallTales"},
                                    "nameless": {}}}}
# resting on a preset says how to reach it without the mouse. The
# spellings come ready-made from the docker: Ctrl here is Strg there,
# and that is not the dialog's business.
_fkeys = {("Houkago", "Rei", "Normal"): "Strg+R",
          ("Uesugi", "", "Box"): "B"}
_pdlg = _FSD(None, _ftr, ["Arial"], presets=_fpre, preset_keys=_fkeys)
check("the presets get a tab of their own",
      _pdlg.tabs is not None
      and _pdlg.tabs.tabText(_pdlg.tabs.count() - 1) == "fav_tab_presets")
check("it starts on the first manga, with its characters beside it",
      _pdlg.manga_list.count() == 2
      and [_pdlg.char_list.item(i).text()
           for i in range(_pdlg.char_list.count())] == ["Rei", "Sakamoto"]
      and _pdlg.char_list.isVisibleTo(_pdlg._preset_page))
check("...and the first character's fonts under them, preset named",
      [_pdlg.preset_list.item(i).text()
       for i in range(_pdlg.preset_list.count())]
      == ["Anime Ace 3 BB — Normal", "Argone — Shout"])
_pdlg.char_list.setCurrentRow(1)
check("picking another character changes the fonts",
      _pdlg.preset_list.count() == 1
      and _pdlg.preset_list.item(0).data(_ROLE2) == "CCWildWords")
_pdlg.manga_list.setCurrentRow(1)
check("a manga whose presets have no characters skips that column",
      not _pdlg.char_list.isVisibleTo(_pdlg._preset_page))
check("...and shows its fonts straight away",
      _pdlg.preset_list.count() == 2
      and _pdlg.preset_list.item(0).data(_ROLE2) == "CCTallTales")
check("a preset naming no font cannot be picked",
      int(_pdlg.preset_list.item(1).flags()) == 0)
check("a preset bound without a character still finds its key",
      _pdlg.preset_list.item(0).toolTip() == "fav_preset_key")
_pdlg.manga_list.setCurrentRow(0)
check("resting on a preset shows its hotkey",
      _pdlg.preset_list.item(0).toolTip() == "fav_preset_key")
check("...and says so plainly when there is none",
      _pdlg.preset_list.item(1).toolTip() == "fav_preset_nokey")
check("OK follows the tab in front",
      _pdlg._chosen_list() is _pdlg.list)
_pdlg.tabs.setCurrentIndex(_pdlg.tabs.count() - 1)
check("...so on the Preset tab it is that list",
      _pdlg._chosen_list() is _pdlg.preset_list)

_fdlg.take_panel()
check("the panel moves into the window", _fpanel.parent() is not _fhome)
_fback = _fdlg.give_panel_back()
check("...and is handed back, not copied", _fback is _fpanel)
_fhl.addWidget(_fback)
check("...to where it came from", _fpanel.parent() is _fhome)
_fdlg.deleteLater()
check("the panel outlives the window it was lent to",
      _fpanel.parent() is _fhome)


# --- Ctrl+Alt+B: the page run, in front of the page ------------------------
# The Batch tab worked out which page you were on from where the cursor sat
# in the script, which is where you were last reading, not where you are.
if imported:
    try:
        from typer_kr.batch_ui import BatchWindow as _BW

        check("Ctrl+Alt+B is one of the built-in keys",
              ("Ctrl+Alt+B", "open_batch_window", "key_batch_window")
              in TK.BUILTIN_KEYS)
        _bd = TK.TyperDocker()
        check("...and the docker answers to it",
              callable(getattr(_bd, "open_batch_window", None)))
        _bd._pairs = [("あ", "one"), ("い", "two"), ("う", "three"),
                      ("え", "four")]
        _bd._pair_pages = ["9", "9", "10", "10"]
        _bd._done = set([2])
        check("the lines of a page are that page's, with what is done marked",
              _bd._batch_lines_for("10")
              == [(2, "three", True), (3, "four", False)])
        check("...and a script with no pages at all is one page",
              len(_bd._batch_lines_for("")) == 4)
        _started = []
        _bd.on_bp_batch_start = lambda: _started.append(
            (list(_bd._bp_boxes), list(_bd._bp_assign)))
        _bd._bp_refresh = lambda *_a: None
        _box = {"x": 0, "y": 0, "w": 10, "h": 10, "kind": "bubble"}
        _bd._batch_insert([(_box, 3)])
        check("inserting hands the plan to the run that already exists",
              _started == [([_box], [3])])
        # the balloon's own silhouette has to survive all the way into the
        # run, or the fitter is back to an oval drawn round the box
        _shaped = {"x": 0, "y": 0, "w": 4, "h": 4, "kind": "bubble",
                   "shape": "round", "mask": bytes([0, 255, 255, 0] * 4)}
        _bd._batch_insert([(_shaped, 3)])
        check("...with the kept silhouette still on it",
              _bd._bp_boxes[0].get("mask") == _shaped["mask"])

        # the window itself, with everything handed in
        _marks = [{"x": 300, "y": 10, "w": 80, "h": 60, "kind": "bubble"},
                  {"x": 40, "y": 20, "w": 80, "h": 60, "kind": "bubble"},
                  {"x": 100, "y": 200, "w": 70, "h": 50, "kind": "sfx"}]
        _got = []
        _off = [1]
        _bsrc = {
            "page_name": lambda: "page_009.png.kra",
            "page_image": lambda: None,
            "page_size": lambda: (400, 600),
            "labels": lambda: [str(i) for i in range(1, 13)],
            "lines": lambda lab: ([(7, "left one", False),
                                   (8, "right one", False)]
                                  if lab == "10" else []),
            "marks": lambda: _marks,
            "offset": lambda: _off[0],
            "set_offset": lambda n: _off.__setitem__(0, n),
            "insert": lambda pairs, styles=None:
                _got.append((pairs, styles)),
        }
        _bw = _BW(None, _bd._tr, _bsrc)
        check("the window finds the script page from the file name",
              _bw.page_combo.currentData() == "10")
        check("...and shows that page's lines",
              _bw.lines_list.count() == 2)
        _plan = _bw.plan()
        check("two marks for two lines is a plan with nothing to report",
              _plan["safe"] and len(_plan["pairs"]) == 2)
        check("an SFX mark takes no line and no number",
              _bw._numbers()[2] == 0 and sorted(_bw._numbers()) == [0, 1, 2])
        _bw._on_insert()
        check("Insert hands over the marks paired with the lines, in order",
              len(_got) == 1 and [u for _b, u in _got[0][0]] == [7, 8])
        check("...and a style per pair, empty while simple mode is on",
              _got[0][1] == [{}, {}])

        # Several pages: off by default, and the button is not even there.
        _bw_one = _BW(None, _bd._tr, _bsrc)
        # isVisible() is False for every widget of a window nobody showed,
        # so ask whether it was hidden on purpose
        check("without the switch the window has no next-page button",
              _bw_one.next_page_btn.isHidden())
        _nxt = [{"name": "page_010.png.kra"}]
        _bsrc_mp = dict(_bsrc)
        _bsrc_mp["multi_page"] = lambda: True
        _bsrc_mp["next_page"] = lambda: _nxt[0]
        _forgot = []
        _bsrc_mp["forget_marks"] = lambda: _forgot.append(1)
        _bw_mp = _BW(None, _bd._tr, _bsrc_mp)
        check("with the switch on it is there",
              not _bw_mp.next_page_btn.isHidden())
        _bw_mp._on_next_page()
        check("moving on says which page it landed on",
              "page_010" in _bw_mp.hint.text())
        check("...and the marks of the page before are let go",
              bool(_forgot))
        # a page with unsaved changes stops the move and says why
        _nxt[0] = {"error": "save first"}
        _bw_mp._on_next_page()
        check("an unsaved page stops the move, with the reason",
              _bw_mp.hint.text() == "save first")

        # the docker's end: the next file in page order, and no guessing
        import os as _os_p
        _pdir = _tempfile.mkdtemp()
        for _n in ("page_002.kra", "page_010.kra", "page_003.kra",
                   "notes.txt"):
            with open(_os_p.path.join(_pdir, _n), "w") as _fh:
                _fh.write("x")
        _real_batch_doc = _bd._batch_doc

        class _FD2(object):
            def __init__(self, name):
                self._n = name
                self.mod = False

            def fileName(self):
                return _os_p.path.join(_pdir, self._n)

            def modified(self):
                return self.mod

        _doc2 = _FD2("page_002.kra")
        _bd._batch_doc = lambda: _doc2
        _files, _cur = _bd._batch_page_files()
        check("the folder is read in page order, 2 before 3 before 10",
              [_os_p.path.basename(f) for f in _files]
              == ["page_002.kra", "page_003.kra", "page_010.kra"])
        check("...and a file of another kind is left out",
              all(not f.endswith(".txt") for f in _files))
        _doc2.mod = True
        check("an unsaved page is refused before anything is opened",
              (_bd._batch_next_page() or {}).get("error"))
        _doc2.mod = False
        _doc3 = _FD2("page_010.kra")
        _bd._batch_doc = lambda: _doc3
        check("the last page says so instead of wrapping around",
              (_bd._batch_next_page() or {}).get("error")
              == _bd._tr("st_bw_last_page"))
        _bd._batch_doc = _real_batch_doc

        # The run's own size range. The Style tab's size field is about the
        # line being typed and must not reach into a page run.
        _cap = [(11, 42)]
        _cap_set = []
        _bsrc2 = dict(_bsrc)
        _bsrc2["size_cap"] = lambda: _cap[0]
        _bsrc2["set_size_cap"] = lambda lo, hi: (_cap_set.append((lo, hi)),
                                                 _cap.__setitem__(0, (lo, hi)))
        _bw2 = _BW(None, _bd._tr, _bsrc2)
        check("the window starts from the size range it was handed",
              _bw2.size_min.value() == 11 and _bw2.size_max.value() == 42)
        _bw2.size_max.setValue(60)
        check("changing the largest size is handed straight back",
              _cap_set and _cap_set[-1] == (11, 60))
        _bw2.size_min.setValue(80)
        check("a smallest size pushed past the largest takes it along",
              _bw2.size_max.value() == 80 and _cap_set[-1] == (80, 80))
        _bw2.size_max.setValue(20)
        check("...and the other way round too",
              _bw2.size_min.value() == 20 and _cap_set[-1] == (20, 20))
        # a window whose host offers no range at all must still come up
        _bw3 = _BW(None, _bd._tr, _bsrc)
        check("a host that offers no range does not stop the window opening",
              _bw3.size_min.value() > 0 and _bw3.size_max.value() > 0)

        # the docker's own end of it: unset, the range starts from the size
        # the Style tab shows, so nothing changes until it is changed
        _bd.size_spin.setValue(37)
        TK.Krita.instance().writeSetting("typer_kr", "batchMinPx", "")
        TK.Krita.instance().writeSetting("typer_kr", "batchMaxPx", "")
        check("unset, the batch range ends at the size the Style tab shows",
              _bd._batch_size_cap()[1] == 37)
        check("...and starts at the smallest size the fitter knows",
              _bd._batch_size_cap()[0] == TK.SHAPER_MIN_PX)
        _bd._batch_set_size_cap(18, 30)
        check("a range that was set is the one that comes back",
              _bd._batch_size_cap() == (18, 30))
        _bd._batch_set_size_cap(50, 20)
        check("a range stored back to front is handed out in order",
              _bd._batch_size_cap()[0] <= _bd._batch_size_cap()[1])
        _bd._batch_set_size_cap(0, 0)

        # Advanced: the same window, one column wider - and the column
        # holds the REAL shaper and style panels, on loan from the docker.
        # Rebuilding them would be a second copy of everything that holds
        # the state, and the two would drift the first time one was used.
        # this block stands on its own: two marks, two lines, page 10
        _off[0] = 1
        _bsrc["marks"] = lambda: [
            {"x": 300, "y": 10, "w": 80, "h": 60, "kind": "bubble"},
            {"x": 40, "y": 20, "w": 80, "h": 60, "kind": "bubble"}]
        _lent, _back, _applied, _watch = [], [], [], []
        _page = {"font": "Anime Ace 2.0 BB", "preset": None}

        def _lend():
            _lent.append(1)
            return [("shapr_panel", _QW2()), ("font_picker", _QW2()),
                    ("presets", _QW2())]

        _bsrc["lend_panels"] = _lend
        _bsrc["return_panels"] = lambda: _back.append(1)
        _bsrc["current_style"] = lambda: dict(_page)
        _bsrc["apply_style"] = lambda st: _applied.append(dict(st or {}))
        _bsrc["watch_style"] = lambda fn: _watch.append(fn)
        _bsrc["unwatch_style"] = lambda: _watch.append(None)
        _adv = _BW(None, _bd._tr, _bsrc)
        check("it starts simple, with the column out of the way",
              _adv.adv_btn.isChecked() is False
              and _adv.adv_panel.isHidden() and not _lent)
        _adv.adv_btn.setChecked(True)
        check("switching it on borrows the panels rather than copying them",
              len(_lent) == 1 and len(_adv._lent) == 3
              and not _adv.adv_panel.isHidden())
        check("...the shaper on one side, the style on the other",
              _adv.adv_left_lay.count() == 1
              and _adv.adv_right_lay.count() == 2)
        check("...and it takes note of what the page itself is set to",
              _adv._page_style == _page and len(_watch) == 1)

        _fire = _watch[0]
        _adv.lines_list.setCurrentRow(0)
        _fire({"font": "CCWildWords", "preset": None})
        check("picking a font while a line is selected books it on THAT line",
              _adv.line_styles() == {7: {"font": "CCWildWords"}})
        check("...and says so in the list, where you look",
              _adv.lines_list.item(0).text().startswith("•"))
        _shown = []
        _adv._src["show_line"] = lambda u, box=None: _shown.append((u, box))
        _applied[:] = []
        _adv.lines_list.setCurrentRow(1)
        check("moving to a line with no style of its own shows the page's",
              _applied and _applied[-1] == _page)
        # the shaper fits the docker's current text into the selection, so
        # clicking a line here has to move both or the cards keep showing
        # the line before
        check("...and the docker is pointed at that line",
              _shown and _shown[-1][0] == 8)
        check("...with the balloon that line is going into",
              _shown[-1][1] is not None
              and _shown[-1][1]["x"] == 40)
        _applied[:] = []
        _adv.lines_list.setCurrentRow(0)
        check("...and moving back shows that line's own",
              _applied and _applied[-1] == {"font": "CCWildWords"})
        check("showing a style is not the same as picking one",
              _adv.line_styles() == {7: {"font": "CCWildWords"}})
        _fire(dict(_page))
        check("setting a line back to the page's style drops it again",
              7 not in _adv.line_styles())

        _fire({"font": "Argone", "preset": None})
        _adv._adv_same_for_all()
        check("'give every line this' does exactly that",
              all(v == {"font": "Argone"}
                  for v in _adv.line_styles().values())
              and len(_adv.line_styles()) == 2)
        _adv._adv_clear()
        check("and one line can be handed back to the page's style",
              7 not in _adv.line_styles() and 8 in _adv.line_styles())

        _got2 = []
        # the window took a copy of the sources when it was built, so this
        # has to go into ITS copy, not the dict it was built from
        _adv._src["insert"] = lambda pairs, styles=None: _got2.append(styles)
        _adv._on_insert()
        check("the styles go out in the order the pairs do",
              _got2 == [[{}, {"font": "Argone"}]])
        check("...and finishing hands the panels back",
              _back and _adv._lent == [])

        _adv2 = _BW(None, _bd._tr, _bsrc)
        _adv2.adv_btn.setChecked(True)
        _adv2.adv_btn.setChecked(False)
        check("switching it off hands them back too",
              _adv2._lent == [] and len(_back) >= 2)
        check("...and does not throw the choices away",
              _adv2.line_styles() == {})
        for _w in (_adv, _adv2):
            _w.deleteLater()
        for _k in ("lend_panels", "return_panels", "current_style",
                   "apply_style", "watch_style", "unwatch_style"):
            _bsrc.pop(_k, None)
        _bsrc["insert"] = lambda pairs, styles=None: _got.append(
            (pairs, styles))
        # correcting the page is remembered as a shift: a chapter is off by
        # the same amount all the way through
        _bw2 = _BW(None, _bd._tr, _bsrc)
        _bw2.page_combo.setCurrentIndex(_bw2.page_combo.findData("11"))
        check("a corrected page is remembered as an offset, not as one page",
              _off[0] == 2)
        # and the case that must never pass silently
        _bsrc["marks"] = lambda: _marks[:1]
        _bw3 = _BW(None, _bd._tr, _bsrc)
        check("one mark short is reported instead of filled in",
              not _bw3.plan()["safe"]
              and "count" in [c for c, _d in _bw3.plan()["problems"]])
        # Watching the selection is the DOCKER's job, not the window's: by
        # the time anybody opens a window about the marking, the marking is
        # finished, and a finished selection cannot say how it was made.
        def _mk(rects, w=400, h=300):
            m = bytearray(w * h)
            for (x, y, rw, rh) in rects:
                for yy in range(y, y + rh):
                    m[yy * w + x:yy * w + x + rw] = b"\xff" * rw
            return (bytes(m), 0, 0, w, h)

        class _FakeDoc(object):
            def fileName(self):
                return "page_009.png"

        _KR_APP._settings[("typer_kr", "enableBatch")] = "true"
        _sel = [_mk([(40, 40, 100, 80)])]
        _bd._batch_doc = lambda: _FD
        _FD = _FakeDoc()
        _bd._batch_selection_mask = lambda: _sel[0]
        _bd._mark_error = ""        # what the real Krita stub left behind
        _bd._batch_forget_marks()
        check("the watcher sees the first stroke", len(_bd._mark_seen) == 1)
        _sel[0] = _mk([(40, 40, 100, 80), (138, 60, 100, 80)])
        _bd._mark_watch()
        check("a second balloon that touches the first stays its own mark",
              len(_bd._mark_seen) == 2 and _bd._batch_watched() == 2)
        check("...which one look at the finished selection cannot do",
              len(TK.BB.regions_from_mask(_sel[0][0], 400, 300)) == 1)
        _bd._mark_watch()
        check("looking again when nothing moved changes nothing",
              len(_bd._mark_seen) == 2)
        # one balloon at a time, each its OWN selection - which is how the
        # tool this is modelled on works, and its counter still climbs. A
        # mark therefore outlives the selection that made it.
        _sel[0] = _mk([(250, 40, 90, 90)])
        _bd._mark_watch()
        check("a mark outlives the selection that made it",
              len(_bd._mark_seen) == 3)
        _sel[0] = _mk([])
        _bd._mark_watch()
        check("...and deselecting everything does not throw them away",
              len(_bd._mark_seen) == 3)
        _bd._batch_forget_marks()
        check("starting over is how they are cleared on purpose",
              _bd._mark_seen == [])

        # Throwing the shaky finds out, all at once. The button is the
        # answer to the count problem a batch run has: a person decides how
        # many balloons there are, and this makes deciding one click.
        _bd._bp_boxes = [{"x": 10, "y": 10, "w": 40, "h": 30,
                          "kind": "bubble", "score": 0.95},
                         {"x": 80, "y": 10, "w": 40, "h": 30,
                          "kind": "bubble", "score": 0.44},
                         {"x": 150, "y": 10, "w": 40, "h": 30,
                          "kind": "bubble", "score": 0.80}]
        _bd.bp_cull_spin.setValue(70)
        _bd.on_bp_cull()
        check("the weak find goes and the others stay",
              [b["score"] for b in _bd._bp_boxes] == [0.95, 0.80])
        check("...and the status says how many went and how many are left",
              "2" in _bd.status.text())
        _before = list(_bd._bp_boxes)
        _bd.on_bp_cull()
        check("pressing it again with nothing weak changes nothing",
              _bd._bp_boxes == _before)
        _bd.bp_cull_spin.setValue(90)
        check("moving the threshold tells the overlays what is dashed now",
              all(abs(ov._weak_at - 0.9) < 1e-9 for ov in _bd._bp_overlays))
        _bd.on_bp_cull()
        check("...and at 90 % only the surest find is left",
              [b["score"] for b in _bd._bp_boxes] == [0.95])
        _bd._bp_boxes = []

        # Throwing a mark away has to stick. The region is still inside the
        # document's selection, so the next thing that changes the selection
        # used to hand it straight back - a box that could not be removed,
        # only un-numbered.
        _sel[0] = _mk([(40, 40, 100, 80), (250, 40, 90, 90)])
        _bd._mark_watch()
        check("two balloons marked", len(_bd._mark_seen) == 2)
        _keep = [b for b in _bd._mark_seen if b["x"] < 200]
        _bd._batch_set_marks(_keep)          # right-click on the other one
        check("the window's answer is taken as it stands",
              len(_bd._mark_seen) == 1)
        _sel[0] = _mk([(40, 40, 100, 80), (250, 40, 90, 90), (60, 200, 70, 70)])
        _bd._mark_watch()
        check("the thrown-away mark does not come back with the next stroke",
              len(_bd._mark_seen) == 2
              and all(b["y"] > 150 or b["x"] < 200 for b in _bd._mark_seen))
        check("...and the new stroke still becomes a mark",
              any(b["y"] > 150 for b in _bd._mark_seen))
        # the same balloon marked deliberately again is a different matter:
        # starting over forgets what was thrown away
        _bd._batch_forget_marks()
        _sel[0] = _mk([(250, 40, 90, 90)])
        _bd._mark_watch()
        check("starting over un-throws them: the balloon can be marked again",
              any(b["x"] <= 250 < b["x"] + b["w"]
                  and b["y"] <= 40 < b["y"] + b["h"]
                  for b in _bd._mark_seen))
        _bd._batch_forget_marks()
        _sel[0] = _mk([(40, 40, 100, 80), (138, 60, 100, 80)])
        _bd._mark_watch()
        # "nothing seen" has two causes that look the same from outside, so
        # the watcher keeps a count of what it has actually been doing
        _rep = _bd._batch_watch_report()
        check("the watcher says how often it looked and what it found",
              _rep["looks"] >= 0 and _rep["moves"] >= 3
              and _rep["error"] == "" and _rep["watching"] is True)
        _boom = _bd._batch_selection_mask
        _bd._batch_selection_mask = lambda: 1 / 0
        _bd._mark_watch_tick()
        check("...and names what it swallowed instead of failing in silence",
              "ZeroDivisionError" in _bd._batch_watch_report()["error"])
        _bd._batch_selection_mask = _boom
        _bd._mark_error = ""

        # the window shows what the watcher has, and can cut one in two
        _bsrc["marks"] = _bd._batch_marks
        _bsrc["watched"] = _bd._batch_watched
        _bsrc["forget_marks"] = _bd._batch_forget_marks
        _bsrc["set_marks"] = _bd._batch_set_marks
        _sel[0] = _mk([(40, 40, 100, 200), (40, 238, 100, 200)])
        _bd._batch_forget_marks()
        check("a selection already finished when it is first seen merges them",
              len(_bd._mark_seen) == 1 and _bd._batch_watched() == 1)
        _bw4 = _BW(None, _bd._tr, _bsrc)
        check("the window shows the watcher's marks", len(_bw4._boxes) == 1)
        _tall = dict(_bw4._boxes[0])
        _bw4.split_btn.setChecked(True)
        _bw4._on_box_click(0, _tall["x"] + 50, _tall["y"] + _tall["h"] // 2)
        check("pointing at the join cuts the mark in two",
              len(_bw4._boxes) == 2
              and _bw4._boxes[0]["h"] + _bw4._boxes[1]["h"] == _tall["h"])
        check("...and the watcher is told, so it keeps them apart",
              len(_bd._mark_seen) == 2)
        _bd._mark_watch()
        _bw4.marks_changed()
        check("...so the next look does not put them back together",
              len(_bw4._boxes) == 2)
        check("...and the two halves are numbered in place",
              _bw4._numbers()[:2] == [1, 2])
        # the detector and the marks, each doing what it is good at: it may
        # DIVIDE a mark and POINT AT one you missed, never make one itself
        # the page is 400x300, so these are the two halves of the merged
        # mark plus one balloon well away from it
        _found = [{"x": 40, "y": 45, "w": 100, "h": 110, "kind": "bubble"},
                  {"x": 40, "y": 175, "w": 100, "h": 110, "kind": "bubble"},
                  {"x": 250, "y": 40, "w": 90, "h": 90, "kind": "bubble"}]
        _bsrc["detect"] = lambda: list(_found)
        _bw6 = _BW(None, _bd._tr, _bsrc)
        check("before it runs, one mark covers both balloons",
              len(_bw6._boxes) == 1)
        _bw6._on_detect()
        check("the detector divides the mark that held two balloons",
              len(_bw6._boxes) == 2 and _bw6._split_by_ai == 1)
        check("...and says so in the verdict instead of doing it quietly",
              _bw6._detector_lines()
              and "bw_split_ai" not in _bw6._detector_lines()[0])
        check("...and names the balloon nothing is marked on",
              len(_bw6._missing) == 1
              and (_bw6._missing[0]["x"], _bw6._missing[0]["y"]) == (250, 40))
        check("...which is drawn on the page, not just counted",
              len(_bw6.view._ghosts) == 1)
        _bw6._on_ghost_click(0)
        check("clicking it takes it as a mark, in reading order",
              len(_bw6._boxes) == 3 and _bw6._missing == []
              and _bw6._boxes[0]["x"] == 250)
        check("...and the watcher is told, so it is not handed back",
              len(_bd._mark_seen) == 3)
        _bsrc["detect"] = lambda: []
        _bw6._on_detect()
        check("a detector that finds nothing changes nothing",
              len(_bw6._boxes) == 3 and _bw6._missing == [])
        _bw6.deleteLater()

        _bw4.restart_marks()
        check("starting over reads the selection as it stands again",
              len(_bw4._boxes) == 1)
        _bw4.deleteLater()
        for _w in (_bw, _bw2, _bw3, _bw4):
            _w.deleteLater()
        _bd.deleteLater()
    except Exception:                               # pragma: no cover
        check("batch-window suite ran", False)
        import traceback
        traceback.print_exc()



# --- swapr/kra.py: the vendored numpy guard -------------------------------
# kra.py is SwapR's file with one change - numpy is optional, because Krita
# ships none. The fallbacks only earn that by producing the same bytes as the
# numpy path, which is what this checks. Krita itself is the real judge of a
# .kra, so the point is equality with the code that writes the files SwapR has
# been producing all along, not a round trip through our own decompressor.
import importlib.util as _ilu                                  # noqa: E402
import os as _os_k                                             # noqa: E402

_KRA_PATH = _os_k.path.join(_os_k.path.dirname(_os_k.path.abspath(__file__)),
                            "typer_kr", "swapr", "kra.py")


def _load_kra(name, pure):
    _s = _ilu.spec_from_file_location(name, _KRA_PATH)
    _m = _ilu.module_from_spec(_s)
    _s.loader.exec_module(_m)
    if pure:
        _m.np = None
    return _m


_KNP = _load_kra("swapr_kra_np", False)
_KPY = _load_kra("swapr_kra_py", True)

check("swap: this Python has numpy, so both paths can be compared",
      _KNP.np is not None and _KPY.np is None)

# A layer that is not a whole number of tiles wide or tall, with a grey bar,
# a transparent column and a fully empty tile row - the cases that separate
# the two implementations if they are going to separate at all.
_W, _H = 100, 70
_rows = []
for _y in range(_H):
    _v = 0x80 if 20 <= _y < 30 else 0xFF
    _row = bytearray()
    for _x in range(_W):
        # a hole has to be all four bytes zero - that is what Krita calls
        # an empty tile, and what skip_empty is allowed to leave out
        if _x > 90 or _y >= 64:
            _row += b"\x00\x00\x00\x00"
        else:
            _row += bytes((_v, _v, _v, 255))
    _rows.append(bytes(_row))
_LAYER = b"".join(_rows)

_diff = [(_ps, _skip)
         for _ps in (4, 8) for _skip in (False, True)
         if _KNP.build_tile_blob(_LAYER, _W, _H, 64, 64, _ps, _skip)
         != _KPY.build_tile_blob(_LAYER, _W, _H, 64, 64, _ps, _skip)]
check("swap: with and without numpy a layer comes out as the same bytes",
      not _diff)

# skip_empty must drop the same tiles on both paths, and really drop some
_blob_all = _KPY.build_tile_blob(_LAYER, _W, _H, 64, 64, 4, False)
_blob_few = _KPY.build_tile_blob(_LAYER, _W, _H, 64, 64, 4, True)
check("swap: skip_empty leaves out the tiles that are all zero",
      _KPY.read_tile_header(_blob_few)[0].count
      < _KPY.read_tile_header(_blob_all)[0].count)

# the two properties Krita insists on, measured on the fallback's own output
_hdr_k, _pos_k = _KPY.read_tile_header(_blob_all)
_flags, _too_big = set(), 0
while _pos_k < len(_blob_all):
    _eol = _blob_all.find(b"\n", _pos_k)
    _len = int(_blob_all[_pos_k:_eol].split(b",")[3])
    _pos_k = _eol + 1
    _flags.add(_blob_all[_pos_k])
    if _len - 1 >= _hdr_k.tile_w * _hdr_k.tile_h * _hdr_k.pixel_size:
        _too_big += 1
    _pos_k += _len
check("swap: every tile the fallback writes carries flag 1", _flags == {1})
check("swap: ...and none is bigger than the raw tile", _too_big == 0)


# --- BubblR: an ellipse for balloons, a rectangle for caption boxes --------
# The page is cleaned, so both are empty white - which is exactly the case
# the old "how white is the box" test could not tell apart. The outline can:
# a caption box is white into its corners and leaves nothing to trace.
_PW, _PH = 400, 200
_page = bytearray(b"\x20" * (_PW * _PH))           # dark background


def _fill_rect(x0, y0, x1, y1):
    for _y in range(y0, y1):
        for _x in range(x0, x1):
            _page[_y * _PW + _x] = 255


def _fill_ellipse(cx, cy, rx, ry):
    for _y in range(cy - ry, cy + ry + 1):
        for _x in range(cx - rx, cx + rx + 1):
            if 0 <= _x < _PW and 0 <= _y < _PH:
                _dx = (_x - cx) / float(rx)
                _dy = (_y - cy) / float(ry)
                if _dx * _dx + _dy * _dy <= 1.0:
                    _page[_y * _PW + _x] = 255


_fill_rect(20, 20, 180, 180)                        # caption box, 160x160
_fill_ellipse(300, 100, 80, 80)                     # balloon, 160x160
_boxes = [{"kind": "bubble", "x": 20, "y": 20, "w": 160, "h": 160},
          {"kind": "bubble", "x": 220, "y": 20, "w": 160, "h": 160},
          {"kind": "sfx", "x": 220, "y": 20, "w": 160, "h": 160}]
TK.TyperDocker._bp_refine_shapes(_boxes, bytes(_page), _PW, _PH)

check("bubblr: a caption box stays a rectangle",
      _boxes[0]["shape"] == "rect" and "poly" not in _boxes[0])
check("bubblr: a balloon becomes round",
      _boxes[1]["shape"] == "round")
# the traced outline decides that, but it is not what gets drawn: simplified
# to a few dozen points it has corners, and a speech bubble reads as an oval
check("bubblr: ...and keeps no polygon, so it is drawn as an ellipse",
      "poly" not in _boxes[1])
check("bubblr: free text (SFX) is left alone",
      "shape" not in _boxes[2] and "poly" not in _boxes[2])
# both are equally white, so the old fill test would have called both a box -
# that is the whole point of deciding by the outline instead
check("bubblr: ...and both are white enough to fool the fill test",
      _boxes[0]["fill"] > 0.9 and _boxes[1]["fill"] > 0.75)

# the ellipse has to be worth having: as a selection mask it must give the
# fitter visibly less room than the bounding box, or the text comes out too big
_bmask = TK.BB.ellipse_mask(160, 160)
check("bubblr: the balloon's outline covers clearly less than its box",
      0.5 < _bmask.count(255) / float(160 * 160) < 0.9)
check("bubblr: ...and the corners of the box are outside it",
      _bmask[0] == 0 and _bmask[159] == 0
      and _bmask[159 * 160] == 0 and _bmask[-1] == 0)
# a detection that is re-run must not keep a stale outline on a box that has
# become rectangular in the meantime
_flat = [{"kind": "bubble", "x": 20, "y": 20, "w": 160, "h": 160,
          "poly": [[0, 0], [1, 1], [2, 2]]}]
TK.TyperDocker._bp_refine_shapes(_flat, bytes(_page), _PW, _PH)
check("bubblr: a stale outline is dropped when the shape is a rectangle now",
      "poly" not in _flat[0] and _flat[0]["shape"] == "rect")

print("\n%d passed, %d failed" % (_pass, _fail))
sys.exit(1 if _fail else 0)
