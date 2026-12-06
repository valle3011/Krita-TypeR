# -*- coding: utf-8 -*-
"""The patterns you already have, in front of the one you might build.

The pattern tab used to open on the generator: eight kinds, two numbers
and a preview. That is the right thing to show somebody who wants a
screentone that does not exist yet, and the wrong thing to show the far
more common case - somebody who made that screentone last week and wants
it again. Those patterns were two dialogs away, behind a button in a
panel, and nothing in the tab said they existed.

So the tab opens on the shelf now, and the workshop is one button away:

    Patterns          every pattern Krita has installed
    Custom Pattern    the ones you made or imported, and the one you can
                      cut out of the canvas selection right now

Nothing here knows about Krita. Where the patterns come from is passed
in as plain callables (see `sources`), which is what lets the whole
browser be built and clicked in a test with a handful of QImages.
"""

from ._qt import Qt, pyqtSignal, QSize
from ._qt import QIcon, QPixmap, QImage, QPainter, QColor, QBrush
from ._qt import QFontMetrics
from ._qt import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                  QLineEdit, QListWidget, QListWidgetItem, QTabWidget,
                  QFrame)

_FALLBACK = {
    "patlib_tab_krita": "Patterns",
    "patlib_tab_custom": "Custom Pattern",
    "patlib_make_own": "Make your own pattern",
    "patlib_search": "Search",
    "patlib_from_sel": "✥ From the selection",
    "patlib_import": "⭳ From a file…",
    "patlib_delete": "Delete",
    "patlib_nothing": "No pattern chosen",
    "patlib_shape": "{name} ({w} × {h})",
    "patlib_empty_custom": "Nothing of your own yet — build one, import "
                           "one, or cut one out of the selection.",
    "patlib_empty_krita": "Krita has no patterns installed.",
}

#: how big the thumbnails in the grid are
ICON = 64
#: how many patterns stand side by side, whatever they are called
COLS = 3


class PatternBrowser(QWidget):
    """Pick a pattern that already exists, or ask for the generator."""

    #: the chosen tile (QImage), or None when the choice was cleared
    patternChosen = pyqtSignal(object)
    #: "Make your own pattern" - the host swaps in the generator
    makeOwnRequested = pyqtSignal()

    def __init__(self, parent=None, tr=None, sources=None):
        """`sources` is a dict of callables, all optional:

        ``krita()``     -> [(name, QImage), …]            the installed ones
        ``saved()``     -> [(name, QImage, key), …]       your own
        ``delete(key)`` -> truthy when it went
        ``import()``    -> (name, QImage, key) or None    pick a file
        ``selection()`` -> (name, QImage, key) or None    cut out the canvas

        A source that is not given simply takes its button or its tab
        away, so the browser is honest about what it can reach instead
        of offering a button that explains it cannot.
        """
        super().__init__(parent)
        self._tr = tr or (lambda k: _FALLBACK.get(k, k))
        self._src = dict(sources or {})
        self._tile = None
        self._key = None
        self._build()
        self.reload()

    def t(self, key):
        s = self._tr(key)
        return _FALLBACK.get(key, key) if s == key else s

    # -- build -----------------------------------------------------------
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        self.title = QLabel(self.t("patlib_nothing"))
        lay.addWidget(self.title)

        mid = QHBoxLayout()
        left = QVBoxLayout()

        self.tabs = QTabWidget(self)
        self.krita_list = self._new_list()
        self.custom_list = self._new_list()
        self.tabs.addTab(self.krita_list, self.t("patlib_tab_krita"))
        self.tabs.addTab(self.custom_list, self.t("patlib_tab_custom"))
        # the tab you are on decides which list the choice comes from, so
        # changing tab re-reads the choice rather than leaving the preview
        # showing something from the list you just left
        self.tabs.currentChanged.connect(lambda _i: self._on_pick())
        left.addWidget(self.tabs, 1)

        self.search = QLineEdit()
        self.search.setPlaceholderText(self.t("patlib_search"))
        self.search.textChanged.connect(lambda _s: self._apply_filter())
        left.addWidget(self.search)

        btns = QHBoxLayout()
        self.sel_btn = QPushButton(self.t("patlib_from_sel"))
        self.sel_btn.clicked.connect(lambda: self._add_via("selection"))
        self.import_btn = QPushButton(self.t("patlib_import"))
        self.import_btn.clicked.connect(lambda: self._add_via("import"))
        self.del_btn = QPushButton(self.t("patlib_delete"))
        self.del_btn.clicked.connect(self._delete_current)
        for b, k in ((self.sel_btn, "selection"), (self.import_btn, "import"),
                     (self.del_btn, "delete")):
            b.setVisible(callable(self._src.get(k)))
            btns.addWidget(b)
        btns.addStretch(1)
        left.addLayout(btns)
        mid.addLayout(left, 2)

        self.preview = QLabel()
        self.preview.setFrameShape(QFrame.Shape.StyledPanel)
        self.preview.setMinimumSize(200, 200)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mid.addWidget(self.preview, 3)
        lay.addLayout(mid, 1)

        self.own_btn = QPushButton(self.t("patlib_make_own"))
        self.own_btn.clicked.connect(self.makeOwnRequested)
        lay.addWidget(self.own_btn)

    def _new_list(self):
        lst = QListWidget()
        lst.setViewMode(QListWidget.ViewMode.IconMode)
        lst.setIconSize(QSize(ICON, ICON))
        lst.setResizeMode(QListWidget.ResizeMode.Adjust)
        lst.setMovement(QListWidget.Movement.Static)
        lst.setMinimumHeight(150)
        lst.currentItemChanged.connect(lambda _a, _b: self._on_pick())
        return lst

    # -- the shelf -------------------------------------------------------
    def reload(self):
        """Read both lists again, keeping the chosen pattern if it survived."""
        want = self._key
        self._fill(self.krita_list, self._call("krita"), False)
        self._fill(self.custom_list, self._call("saved"), True)
        self._relayout_grid()
        self._apply_filter()
        if want is not None and not self._select_key(want):
            self._set_tile(None, None, "")
        self._refresh_buttons()

    def _call(self, name):
        fn = self._src.get(name)
        if not callable(fn):
            return []
        try:
            return list(fn() or [])
        except Exception:                               # noqa: BLE001
            return []

    def _fill(self, lst, rows, keyed):
        lst.blockSignals(True)
        lst.clear()
        for row in rows:
            if keyed:
                name, img, key = (list(row) + [None, None, None])[:3]
            else:
                name, img = (list(row) + [None, None])[:2]
                key = ("krita", name)
            if img is None or img.isNull():
                continue
            it = QListWidgetItem(str(name))      # cut to the cell by _relayout
            it.setData(Qt.ItemDataRole.UserRole, key)
            it.setData(Qt.ItemDataRole.UserRole + 1, img)
            it.setData(Qt.ItemDataRole.UserRole + 2, str(name))
            it.setToolTip("%s (%d × %d)" % (name, img.width(), img.height()))
            it.setIcon(QIcon(self._thumb(img)))
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter
                                | Qt.AlignmentFlag.AlignBottom)
            lst.addItem(it)
        lst.blockSignals(False)

    def _relayout_grid(self):
        """Three patterns to a row, whatever they are called.

        Left to itself an icon view makes every cell as wide as its own
        label, and Krita ships patterns called
        `09b_drawed_CrossedLine.png`: two of those and the row is full,
        the thumbnails lost in a field of text. So the cell width comes
        from the room there is, not from the names, and the name is cut
        to fit the cell. The whole name is still in the tooltip, and the
        search box still searches the whole name.
        """
        for lst in (self.krita_list, self.custom_list):
            room = max(COLS * 76, lst.viewport().width() - 4)
            cell = room // COLS
            fm = QFontMetrics(lst.font())
            size = QSize(cell, ICON + fm.height() + 12)
            lst.setGridSize(size)
            for i in range(lst.count()):
                it = lst.item(i)
                full = it.data(Qt.ItemDataRole.UserRole + 2) or ""
                it.setText(fm.elidedText(full, Qt.TextElideMode.ElideRight,
                                         cell - 8))
                it.setSizeHint(size)

    def _thumb(self, img):
        """A small tile repeated; a big one scaled down.

        Blowing a 16 px screentone up to 64 turns it into a grey smudge,
        and a shelf of grey smudges tells you nothing. What tells two
        tones apart is the repeat, so small tiles are repeated.
        """
        if img.width() >= ICON or img.height() >= ICON:
            return QPixmap.fromImage(img).scaled(
                ICON, ICON, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
        pm = QPixmap(ICON, ICON)
        pm.fill(QColor(255, 255, 255))
        p = QPainter(pm)
        p.fillRect(0, 0, ICON, ICON, QBrush(QPixmap.fromImage(img)))
        p.end()
        return pm

    def _apply_filter(self):
        """Hide what the search box does not match, in both lists."""
        needle = self.search.text().strip().lower()
        for lst in (self.krita_list, self.custom_list):
            for i in range(lst.count()):
                it = lst.item(i)
                name = (it.data(Qt.ItemDataRole.UserRole + 2) or "").lower()
                it.setHidden(bool(needle) and needle not in name)

    def _current_list(self):
        return (self.custom_list if self.tabs.currentIndex() == 1
                else self.krita_list)

    def _select_key(self, key):
        for lst, idx in ((self.krita_list, 0), (self.custom_list, 1)):
            for i in range(lst.count()):
                if lst.item(i).data(Qt.ItemDataRole.UserRole) == key:
                    self.tabs.setCurrentIndex(idx)
                    lst.setCurrentRow(i)
                    return True
        return False

    # -- the choice ------------------------------------------------------
    def _on_pick(self):
        it = self._current_list().currentItem()
        if it is None:
            self._set_tile(None, None, "")
        else:
            self._set_tile(it.data(Qt.ItemDataRole.UserRole + 1),
                           it.data(Qt.ItemDataRole.UserRole),
                           it.data(Qt.ItemDataRole.UserRole + 2) or "")
        self._refresh_buttons()

    def _set_tile(self, img, key, name):
        self._tile = img
        self._key = key
        if img is None or img.isNull():
            self.title.setText(self.t("patlib_nothing"))
            self.preview.setPixmap(QPixmap())
            self.preview.setText(self._empty_note())
        else:
            self.title.setText(self.t("patlib_shape").format(
                name=name, w=img.width(), h=img.height()))
            self.preview.setText("")
            self._draw_preview(img)
        self.patternChosen.emit(img)

    def _empty_note(self):
        return self.t("patlib_empty_custom" if self.tabs.currentIndex() == 1
                      else "patlib_empty_krita")

    def _draw_preview(self, img):
        w = max(60, self.preview.width())
        h = max(60, self.preview.height())
        pm = QPixmap(w, h)
        pm.fill(QColor(235, 235, 235))      # a backdrop, so holes show as holes
        p = QPainter(pm)
        # tiled at its own size: this is what the fill will look like, and a
        # scaled-to-fit preview would lie about how coarse the tone is
        p.fillRect(0, 0, w, h, QBrush(QPixmap.fromImage(img)))
        p.end()
        self.preview.setPixmap(pm)

    def resizeEvent(self, ev):                          # noqa: N802 (Qt)
        super().resizeEvent(ev)
        self._relayout_grid()
        if self._tile is not None and not self._tile.isNull():
            self._draw_preview(self._tile)

    def _refresh_buttons(self):
        # only your own can be thrown away; Krita's belong to Krita
        self.del_btn.setEnabled(self.tabs.currentIndex() == 1
                                and self._current_list().currentItem()
                                is not None)

    # -- adding and removing ---------------------------------------------
    def _add_via(self, which):
        fn = self._src.get(which)
        if not callable(fn):
            return
        try:
            got = fn()
        except Exception:                               # noqa: BLE001
            got = None
        if not got:
            return
        name, img, key = (list(got) + [None, None, None])[:3]
        self.reload()
        if key is not None:
            self._select_key(key)

    def _delete_current(self):
        fn = self._src.get("delete")
        it = self.custom_list.currentItem()
        if not callable(fn) or it is None:
            return
        try:
            fn(it.data(Qt.ItemDataRole.UserRole))
        except Exception:                               # noqa: BLE001
            return
        self._key = None
        self.reload()

    # -- what the host asks for ------------------------------------------
    def tile(self):
        """The chosen pattern, or None."""
        return self._tile

    def clear_choice(self):
        for lst in (self.krita_list, self.custom_list):
            lst.setCurrentItem(None)
        self._set_tile(None, None, "")
