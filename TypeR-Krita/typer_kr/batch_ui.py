# -*- coding: utf-8 -*-
"""The page run, in one window: this page's lines, your marks, one button.

The Batch tab can already do this. It needs four panels, three button
presses and a trip to another tab to do it, and it works out which page
you are on from where the cursor sits in the script - which is not where
you are, it is where you were last reading.

So: Ctrl+Alt+B, with the page in front of you. The window reads the open
document's file name, finds that page in the script, shows its lines, and
shows what you have marked on the canvas. Marking is the Krita selection
you already know - draw round a balloon, hold Shift, draw round the next
one; one selection with several parts is what `bubbles.regions_from_mask`
takes apart again.

Nothing here talks to Krita. Everything it needs arrives as callables in
`source` (see :class:`BatchWindow`), which is what lets the whole window
be opened, clicked and read in a test with a few dicts - and what will
let the layout be rearranged without touching the plumbing.

A PROBE: the arrangement below is a first guess, meant to be looked at
and redrawn.
"""

from ._qt import Qt, pyqtSignal, QSize, QRect, QPoint, QTimer
from ._qt import QPixmap, QImage, QPainter, QColor, QPen, QFont, QBrush
from ._qt import (QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                  QPushButton, QListWidget, QListWidgetItem, QComboBox,
                  QCheckBox, QFrame, QSizePolicy, QLineEdit, QSpinBox)

from . import bubbles as BB

_FALLBACK = {
    "bw_title": "Fill this page",
    "bw_page": "Page:",
    "bw_page_unknown": "This file has no page number in its name.",
    "bw_page_nomatch": "The script has no page {n}.",
    "bw_script_page": "Script page",
    "bw_lines": "Lines on this page",
    "bw_marks": "What you marked",
    "bw_reread": "Start over from the selection",
    "bw_watch": "Watch the selection",
    "bw_advanced": "Advanced",
    "bw_advanced_tip": ("Give a line its own font or preset. Simple mode "
                        "letters the whole page in one style; this is for "
                        "the page that needs three."),
    "bw_adv_for": "Line {n}:",
    "bw_adv_none": "Pick a line on the left.",
    "bw_adv_search": "Search",
    "bw_adv_font": "Font for this line",
    "bw_adv_preset": "Preset for this line",
    "bw_adv_same": "\u2193 Give every line this",
    "bw_adv_clear": "Back to the page's style",
    "bw_adv_default": "(the page's style)",
    "bw_adv_count": "{n} line(s) have a style of their own.",
    "bw_detect": "Find the balloons",
    "bw_detect_tip": ("Runs the balloon detector. It never makes a mark by "
                      "itself: it may divide a mark that holds two "
                      "balloons, and point at a balloon you did not mark "
                      "(dashed - click it to take it)."),
    "bw_split_ai": "{n} mark(s) divided, because two balloons were in one.",
    "bw_missing": "{n} balloon(s) found that nothing is marked on - "
                  "dashed on the page. Click one to take it.",
    "bw_split": "Split a mark",
    "bw_split_tip": ("Two balloons in one mark: switch this on and click "
                     "the join. The cut runs across the mark's longer "
                     "side."),
    "bw_watched": "{n} of them seen while you were marking.",
    "bw_watched_none": ("Nothing seen while you were marking - these marks "
                        "come from one look at a selection that was already "
                        "finished, and two balloons that touch cannot be "
                        "told apart that way. Mark them one at a time with "
                        "TypeR running, or split the mark."),
    "bw_watch_tip": ("Two balloons that touch are one blob of pixels once "
                     "they are both selected, and nothing in a finished "
                     "selection can tell them apart. Watched as you draw, "
                     "each new one is its own mark."),
    "bw_order": "Click them in order",
    "bw_insert": "Insert",
    "bw_close": "Close",
    "bw_skip_done": "Leave out what is already typeset",
    "bw_hint": ("Draw round one balloon, then the next - each as its own "
                "selection. Every one is kept as you make it; right-click "
                "a mark to throw it away."),
    "bw_ready": "{n} marks, {m} lines - they match.",
    "bw_nothing": "Nothing marked on the page yet.",
    "bw_p_count": "{n} marks but {m} lines: every line after the odd one "
                  "out would go into the wrong balloon.",
    "bw_p_empty": "A chosen line has no text.",
    "bw_p_done": "{k} of these lines are already typeset.",
    "bw_p_overlap": "Two marks cover the same balloon.",
    "bw_p_giant": "One mark is far bigger than the rest - two balloons "
                  "caught as one?",
    "bw_p_tiny": "One mark is far smaller than the rest - a slip?",
    "bw_p_mismatch": ("{k} line(s) do not match the size of the balloon "
                      "they would go into - a long line in a small balloon "
                      "is what a pairing looks like when it has slipped by "
                      "one. The count alone cannot see that."),
    "bw_done_mark": "done",
}

#: the problem codes batch_check can raise, and the line each prints
_PROBLEM_KEY = {
    "count": "bw_p_count",
    "empty": "bw_p_empty",
    "done": "bw_p_done",
    "overlap": "bw_p_overlap",
    "giant": "bw_p_giant",
    "tiny": "bw_p_tiny",
    "mismatch": "bw_p_mismatch",
}


class PageView(QWidget):
    """The page with the marks drawn on it, numbered in placing order.

    The numbers are the whole point of looking: an order that is wrong is
    obvious here and invisible in a list of coordinates.
    """

    #: (mark index, x, y) - the point clicked, in document coordinates,
    #: because splitting a mark needs to know where inside it you pointed
    boxClicked = pyqtSignal(int, int, int)
    #: index into the ghosts - a balloon found but not marked, clicked
    ghostClicked = pyqtSignal(int)
    #: a mark the user wants rid of (right-click)
    boxRemoved = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img = None            # QImage of the page
        self._size = (1, 1)         # the document's own size
        self._boxes = []
        self._order = []            # box index -> number shown (0 = none)
        self._ghosts = []           # found by the detector, not marked
        self._shapes = []           # per mark: what it really covers
        self.setMinimumSize(220, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)

    def set_page(self, img, size):
        self._img = img
        self._size = (max(1, size[0]), max(1, size[1]))
        self.update()

    #: the longest side a mark's silhouette is kept at for drawing. The
    #: marks are a few hundred pixels on a page shown at thumbnail size;
    #: a full-resolution copy per mark would be paid on every repaint.
    SHAPE_PX = 160

    def set_boxes(self, boxes, order=None):
        self._boxes = list(boxes or [])
        self._order = list(order or range(1, len(self._boxes) + 1))
        self._shapes = [self._shape_of(b) for b in self._boxes]
        self.update()

    def _shape_of(self, b):
        """A small picture of what this mark actually covers, or None.

        Drawing the bounding box of a balloon somebody picked with the
        magic wand says the shape was thrown away - and it was not. It
        is kept, so it can be shown.
        """
        mask = b.get("mask")
        w, h = int(b.get("w", 0)), int(b.get("h", 0))
        if not mask or w <= 0 or h <= 0 or len(mask) < w * h:
            return None
        try:
            alpha = QImage(bytes(mask[:w * h]), w, h, w,
                           QImage.Format.Format_Alpha8).copy()
        except Exception:                           # noqa: BLE001
            return None
        k = min(1.0, float(self.SHAPE_PX) / max(w, h))
        if k < 1.0:
            alpha = alpha.scaled(
                max(1, int(w * k)), max(1, int(h * k)),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
        return alpha

    def _tinted(self, alpha, col):
        """The silhouette in one colour, ready to draw."""
        img = QImage(alpha.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(col)
        p = QPainter(img)
        p.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, alpha)
        p.end()
        return img

    def set_ghosts(self, boxes):
        """Balloons the detector found that nothing is marked on.

        Drawn dashed and without a number, because they are not marks
        yet - they are the answer to "which one did I miss".
        """
        self._ghosts = list(boxes or [])
        self.update()

    def _frame(self):
        """Where the page lands inside the widget, keeping its aspect."""
        pw, ph = self._size
        w, h = max(1, self.width()), max(1, self.height())
        k = min(w / float(pw), h / float(ph))
        dw, dh = int(pw * k), int(ph * k)
        return QRect((w - dw) // 2, (h - dh) // 2, dw, dh), k

    def paintEvent(self, _ev):                      # noqa: N802 (Qt)
        p = QPainter(self)
        rect, k = self._frame()
        p.fillRect(self.rect(), QColor(60, 60, 60))
        if self._img is not None and not self._img.isNull():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(rect, self._img)
        else:
            p.fillRect(rect, QColor(120, 120, 120))
        for g in self._ghosts:
            p.setPen(QPen(QColor(255, 90, 90), 2, Qt.PenStyle.DashLine))
            p.setBrush(QBrush(QColor(255, 90, 90, 30)))
            p.drawRect(rect.x() + int(g.get("x", 0) * k),
                       rect.y() + int(g.get("y", 0) * k),
                       max(2, int(g.get("w", 0) * k)),
                       max(2, int(g.get("h", 0) * k)))
        f = QFont(p.font())
        f.setBold(True)
        f.setPointSizeF(max(8.0, f.pointSizeF() * 1.2))
        p.setFont(f)
        for i, b in enumerate(self._boxes):
            x = rect.x() + int(b.get("x", 0) * k)
            y = rect.y() + int(b.get("y", 0) * k)
            w = max(2, int(b.get("w", 0) * k))
            h = max(2, int(b.get("h", 0) * k))
            sfx = b.get("kind") == "sfx" or b.get("skip")
            col = QColor(90, 170, 255) if sfx else QColor(255, 190, 60)
            alpha = (self._shapes[i] if i < len(self._shapes) else None)
            if alpha is not None:
                # what the mark really covers. A box drawn round a balloon
                # picked with the magic wand would say the shape had been
                # thrown away, and it has not been.
                p.setRenderHint(
                    QPainter.RenderHint.SmoothPixmapTransform, True)
                p.drawImage(QRect(x, y, w, h), self._tinted(
                    alpha, QColor(col.red(), col.green(), col.blue(), 150)))
            else:
                p.setPen(QPen(col, 2))
                p.setBrush(QBrush(
                    QColor(col.red(), col.green(), col.blue(), 40)))
                p.drawRect(x, y, w, h)
            n = self._order[i] if i < len(self._order) else 0
            if not n:
                continue
            tag = QRect(x + 2, y + 2, 22, 18)
            p.setBrush(QBrush(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(tag)
            p.setPen(QPen(QColor(20, 20, 20)))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, str(n))
        p.end()

    def mousePressEvent(self, ev):                  # noqa: N802 (Qt)
        rect, k = self._frame()
        pt = ev.pos() if hasattr(ev, "pos") else ev.position().toPoint()
        right = ev.button() == Qt.MouseButton.RightButton
        for i, b in enumerate(self._boxes):
            r = QRect(rect.x() + int(b.get("x", 0) * k),
                      rect.y() + int(b.get("y", 0) * k),
                      max(2, int(b.get("w", 0) * k)),
                      max(2, int(b.get("h", 0) * k)))
            if r.contains(QPoint(pt)):
                if right:               # a mark drawn by mistake
                    self.boxRemoved.emit(i)
                else:
                    self.boxClicked.emit(
                        i, int((pt.x() - rect.x()) / k),
                        int((pt.y() - rect.y()) / k))
                return
        for i, g in enumerate(self._ghosts):
            r = QRect(rect.x() + int(g.get("x", 0) * k),
                      rect.y() + int(g.get("y", 0) * k),
                      max(2, int(g.get("w", 0) * k)),
                      max(2, int(g.get("h", 0) * k)))
            if r.contains(QPoint(pt)):
                self.ghostClicked.emit(i)
                return


class BatchWindow(QDialog):
    """Mark the balloons on the page, look at the plan, fill them.

    `source` is a dict of callables, all optional:

    ``page_name()``   -> the open document's file name
    ``page_image()``  -> a QImage of it (a thumbnail is plenty)
    ``page_size()``   -> (width, height) of the document
    ``labels()``      -> the script's page labels, in order
    ``lines(label)``  -> [(unit, text, done), ...] for that page
    ``marks()``       -> the marked regions, reading order, box dicts
    ``watched()``     -> how many marks were seen appearing, rather than
                      read off a selection that was already finished
    ``forget_marks()`` -> start the page over
    ``set_marks(bs)`` -> the window changed them (a mark was split)
    ``set_watch(on)`` -> stop or start the watching
    ``fonts()``       -> font families to offer, favourites first
    ``presets()``     -> [(label, data), ...] the style presets

    ``insert`` is called with (pairs, styles): `styles` is one dict per
    pair, `{}` where the line is to be lettered in the page's own style.
    ``offset()``      -> the remembered file-number-to-script-page shift
    ``set_offset(n)`` -> remember a corrected one
    ``insert(pairs)`` -> place [(box, unit), ...]; called once, on Insert
    """

    def __init__(self, parent=None, tr=None, source=None):
        super().__init__(parent)
        self._tr = tr or (lambda k: _FALLBACK.get(k, k))
        self._src = dict(source or {})
        self._boxes = []
        self._order = []            # box index -> place number (1-based)
        self._picking = False       # "click them in order" is running
        self._splitting = False     # "split a mark" is running
        self._styles = {}           # unit -> {'font','preset'}, advanced
        self._lent = []             # panels borrowed from the docker
        self._page_style = {}       # what the page itself is set to
        self._applying = False      # guard: showing a style is not picking one
        self._found = []            # what the detector last saw
        self._missing = []          # ...of those, what nothing marks
        self._split_by_ai = 0       # marks it divided, for the report

        self._label = ""
        self.setWindowTitle(self.t("bw_title"))
        self._build()
        self.reload()

    def t(self, key):
        s = self._tr(key)
        return _FALLBACK.get(key, key) if s == key else s

    def _call(self, name, *a, default=None):
        fn = self._src.get(name)
        if not callable(fn):
            return default
        try:
            return fn(*a)
        except Exception:                           # noqa: BLE001
            return default

    # -- build -----------------------------------------------------------
    def _build(self):
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel(self.t("bw_page")))
        self.file_lbl = QLabel("")
        f = QFont(self.file_lbl.font())
        f.setBold(True)
        self.file_lbl.setFont(f)
        top.addWidget(self.file_lbl)
        top.addWidget(QLabel("→"))
        top.addWidget(QLabel(self.t("bw_script_page")))
        self.page_combo = QComboBox()
        self.page_combo.currentIndexChanged.connect(self._on_page_pick)
        top.addWidget(self.page_combo)
        top.addStretch(1)
        lay.addLayout(top)

        mid = QHBoxLayout()
        self.view = PageView(self)
        self.view.boxClicked.connect(self._on_box_click)
        self.view.ghostClicked.connect(self._on_ghost_click)
        self.view.boxRemoved.connect(self._on_box_remove)
        mid.addWidget(self.view, 3)

        right = QVBoxLayout()
        right.addWidget(QLabel(self.t("bw_lines")))
        self.lines_list = QListWidget()
        self.lines_list.setAlternatingRowColors(True)
        self.lines_list.currentRowChanged.connect(
            lambda _r: self._adv_show_line())
        right.addWidget(self.lines_list, 1)
        self.skip_done_chk = QCheckBox(self.t("bw_skip_done"))
        self.skip_done_chk.setChecked(True)
        self.skip_done_chk.toggled.connect(lambda _v: self._refresh_lines())
        right.addWidget(self.skip_done_chk)
        # The run's own size range. The Style tab's size field is about the
        # line being typed; a page run has no such line, so it says here how
        # big the text may get - and how small it is still allowed to be
        # before a bubble is handed back to the typesetter.
        size_row = QHBoxLayout()
        size_row.setContentsMargins(0, 0, 0, 0)
        size_row.addWidget(QLabel(self.t("bw_size")))
        lo, hi = self._call("size_cap", default=(6, 48)) or (6, 48)
        self.size_min = QSpinBox()
        self.size_min.setRange(4, 400)
        self.size_min.setValue(int(lo))
        self.size_max = QSpinBox()
        self.size_max.setRange(4, 400)
        self.size_max.setValue(int(hi))
        for _sp in (self.size_min, self.size_max):
            _sp.setToolTip(self.t("bw_size_tip"))
            _sp.setSuffix(" px")
            _sp.valueChanged.connect(lambda _v: self._on_size_cap())
        size_row.addWidget(self.size_min)
        size_row.addWidget(QLabel(self.t("bw_size_to")))
        size_row.addWidget(self.size_max)
        size_row.addStretch(1)
        right.addLayout(size_row)
        mid.addLayout(right, 2)

        # Advanced: the same window, one column wider. Simple mode letters
        # a page in one style, which is the ordinary case; this is for the
        # page that needs three, without making anybody who does not see
        # the controls for it.
        self.adv_panel = QWidget(self)
        adv = QHBoxLayout(self.adv_panel)
        adv.setContentsMargins(6, 0, 0, 0)
        # Two hosts, for the panels the docker lends: the shaper, and the
        # style side. They are the SAME widgets the tabs use - rebuilding
        # them would be a second copy of everything that holds the state,
        # and the two would drift apart the first time one was touched.
        self.adv_left = QWidget(self.adv_panel)
        self.adv_left_lay = QVBoxLayout(self.adv_left)
        self.adv_left_lay.setContentsMargins(0, 0, 0, 0)
        self.adv_right = QWidget(self.adv_panel)
        self.adv_right_lay = QVBoxLayout(self.adv_right)
        self.adv_right_lay.setContentsMargins(0, 0, 0, 0)
        adv.addWidget(self.adv_left, 3)
        adv.addWidget(self.adv_right, 3)
        self.adv_for = QLabel("", self)
        self.adv_count = QLabel("", self)
        self.adv_count.setStyleSheet("color: gray;")
        self.adv_panel.setVisible(False)
        mid.addWidget(self.adv_panel, 2)

        lay.addLayout(mid, 1)

        self.hint = QLabel(self.t("bw_hint"))
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: gray;")
        lay.addWidget(self.hint)

        self.verdict = QLabel("")
        self.verdict.setWordWrap(True)
        self.verdict.setFrameShape(QFrame.Shape.StyledPanel)
        lay.addWidget(self.verdict)

        row = QHBoxLayout()
        self.reread_btn = QPushButton(self.t("bw_reread"))
        self.reread_btn.clicked.connect(self.restart_marks)
        row.addWidget(self.reread_btn)
        self.order_btn = QPushButton(self.t("bw_order"))
        self.order_btn.setCheckable(True)
        self.order_btn.toggled.connect(self._on_order_toggle)
        row.addWidget(self.order_btn)
        self.adv_same_btn = QPushButton(self.t("bw_adv_same"))
        self.adv_same_btn.clicked.connect(self._adv_same_for_all)
        self.adv_same_btn.setVisible(False)
        row.addWidget(self.adv_same_btn)
        self.adv_clear_btn = QPushButton(self.t("bw_adv_clear"))
        self.adv_clear_btn.clicked.connect(self._adv_clear)
        self.adv_clear_btn.setVisible(False)
        row.addWidget(self.adv_clear_btn)
        self.adv_btn = QPushButton(self.t("bw_advanced"))
        self.adv_btn.setCheckable(True)
        self.adv_btn.setToolTip(self.t("bw_advanced_tip"))
        self.adv_btn.toggled.connect(self._on_advanced)
        row.addWidget(self.adv_btn)
        self.detect_btn = QPushButton(self.t("bw_detect"))
        self.detect_btn.setToolTip(self.t("bw_detect_tip"))
        self.detect_btn.clicked.connect(self._on_detect)
        row.addWidget(self.detect_btn)
        self.split_btn = QPushButton(self.t("bw_split"))
        self.split_btn.setCheckable(True)
        self.split_btn.setToolTip(self.t("bw_split_tip"))
        self.split_btn.toggled.connect(self._on_split_toggle)
        row.addWidget(self.split_btn)
        self.watch_chk = QCheckBox(self.t("bw_watch"))
        self.watch_chk.setToolTip(self.t("bw_watch_tip"))
        self.watch_chk.setChecked(True)
        self.watch_chk.toggled.connect(
            lambda on: self._call("set_watch", bool(on)))
        row.addWidget(self.watch_chk)
        row.addStretch(1)
        self.close_btn = QPushButton(self.t("bw_close"))
        self.close_btn.clicked.connect(self.reject)
        # only when the several-pages switch is on: the window is otherwise
        # about the page in front of you, and that is the recommendation
        self.next_page_btn = QPushButton(self.t("bw_next_page"))
        self.next_page_btn.setToolTip(self.t("bw_next_page_tip"))
        self.next_page_btn.clicked.connect(self._on_next_page)
        self.next_page_btn.setVisible(
            bool(self._call("multi_page", default=False)))
        row.addWidget(self.next_page_btn)
        row.addWidget(self.close_btn)
        self.insert_btn = QPushButton(self.t("bw_insert"))
        self.insert_btn.setDefault(True)
        self.insert_btn.clicked.connect(self._on_insert)
        row.addWidget(self.insert_btn)
        lay.addLayout(row)

    # -- the marks ---------------------------------------------------------
    # The watching itself is NOT done here. It cannot be: by the time this
    # window is opened the selection is usually finished, and a finished
    # selection cannot say how it was made. The docker watches from the
    # moment it exists and calls `marks_changed` when something moved.

    def _watch_report(self):
        """One line of what the watcher has been doing, for when it has
        seen nothing: that has two causes which look the same from here."""
        r = self._call("watch_report", default=None)
        if not r:
            return "[watcher: not there]"
        if r.get("error"):
            return "[watcher failed: %s]" % r["error"]
        return "[watcher: %s, %d looks, %d changes, %d marks]" % (
            "on" if r.get("watching") else "OFF",
            r.get("looks", 0), r.get("moves", 0), r.get("marks", 0))

    def _watched(self):
        """How many marks the watcher saw appear, rather than read off a
        selection that was already finished when it first looked."""
        return int(self._call("watched", default=0) or 0)

    #: the window keeps a slow beat of its own. The watcher pushes when it
    #: sees something move, so this is only a safety net - and the one
    #: thing that keeps the line about the watcher current when the answer
    #: is that nothing is happening at all.
    POLL_MS = 700

    def showEvent(self, ev):                        # noqa: N802 (Qt)
        super().showEvent(ev)
        if getattr(self, "_poll", None) is None:
            self._poll = QTimer(self)
            self._poll.timeout.connect(self._poll_tick)
        self._poll.start(self.POLL_MS)

    def hideEvent(self, ev):                        # noqa: N802 (Qt)
        if getattr(self, "_poll", None) is not None:
            self._poll.stop()
        super().hideEvent(ev)

    def _poll_tick(self):
        self.marks_changed()
        self._refresh_verdict()

    def marks_changed(self):
        """The watcher saw the selection move. Take the new marks."""
        before = self._boxes
        self._boxes = list(self._call("marks", default=[]) or [])
        if self._boxes == before:
            return
        self._order = list(range(1, len(self._boxes) + 1))
        self._picking = False
        self.order_btn.setChecked(False)
        self._redraw_marks()
        self._refresh_verdict()

    def restart_marks(self):
        """Forget what was marked and read the selection as it stands."""
        self._call("forget_marks")
        self._boxes = list(self._call("marks", default=[]) or [])
        self._order = list(range(1, len(self._boxes) + 1))
        self._picking = False
        self.order_btn.setChecked(False)
        self._redraw_marks()
        self._refresh_verdict()

    # -- reading the world -----------------------------------------------
    def _on_next_page(self):
        """Open the following page and start over on it."""
        res = self._call("next_page") or {}
        if res.get("error"):
            self.hint.setText(res["error"])
            return
        if not res.get("name"):
            return
        self._boxes = []
        self._order = []
        self._call("forget_marks")
        self.reload()
        self.hint.setText(self.t("st_bw_moved").format(name=res["name"]))

    def reload(self, keep_page=False):
        """Read the document, the script and the selection again."""
        name = self._call("page_name", default="") or ""
        self.file_lbl.setText(name or "-")
        img = self._call("page_image")
        size = self._call("page_size", default=(1, 1)) or (1, 1)
        self.view.set_page(img, size)

        labels = list(self._call("labels", default=[]) or [])
        want = self._label if keep_page else self._page_for(name, labels)
        self.page_combo.blockSignals(True)
        self.page_combo.clear()
        for lab in labels:
            self.page_combo.addItem(lab, lab)
        at = self.page_combo.findData(want)
        if at >= 0:
            self.page_combo.setCurrentIndex(at)
        self.page_combo.blockSignals(False)
        self._label = self.page_combo.currentData() or ""

        self.restart_marks()
        self._refresh_lines()

    def _page_for(self, name, labels):
        from . import langpair as LP
        off = self._call("offset", default=0) or 0
        return LP.page_label_for_name(name, labels, off)

    def _on_page_pick(self, _i=None):
        """A corrected page is remembered as a shift, not as this one page:
        a chapter is off by the same amount all the way through."""
        from . import langpair as LP
        new = self.page_combo.currentData() or ""
        if new == self._label:
            return
        self._label = new
        num = LP.page_number_from_name(self._call("page_name", default="")
                                       or "")
        want = LP._page_number(new)
        if num is not None and want is not None:
            self._call("set_offset", want - num)
        self._refresh_lines()

    # -- the two halves ---------------------------------------------------
    def _on_size_cap(self):
        """Keep the two ends in order, then hand the range over."""
        lo, hi = self.size_min.value(), self.size_max.value()
        if lo > hi:
            # whichever end was moved past the other pushes it along, so the
            # pair can never be read back as an empty range
            if self.sender() is self.size_min:
                self.size_max.blockSignals(True)
                self.size_max.setValue(lo)
                self.size_max.blockSignals(False)
                hi = lo
            else:
                self.size_min.blockSignals(True)
                self.size_min.setValue(hi)
                self.size_min.blockSignals(False)
                lo = hi
        self._call("set_size_cap", lo, hi)

    def _refresh_lines(self):
        rows = list(self._call("lines", self._label, default=[]) or [])
        if self.skip_done_chk.isChecked():
            rows = [r for r in rows if not r[2]]
        self._rows = rows
        self.lines_list.clear()
        for n, (_u, text, done) in enumerate(rows, 1):
            it = QListWidgetItem("%d.  %s%s" % (
                n, text, "   (%s)" % self.t("bw_done_mark") if done else ""))
            if done:
                it.setForeground(QColor(150, 150, 150))
            self.lines_list.addItem(it)
        self._redraw_marks()
        self._refresh_verdict()
        self._refresh_lines_marks()
        self._adv_show_line()

    def _redraw_marks(self):
        self.view.set_boxes(self._boxes, self._numbers())

    def _numbers(self):
        """What each mark is numbered on the page.

        Counting follows the lines, not the marks: an SFX takes no line,
        so it takes no number either. A number beside it would say it was
        the fourth line when the fourth line is somewhere else.
        """
        order = sorted(range(len(self._boxes)),
                       key=lambda i: (self._order[i] or 10 ** 6, i))
        out = [0] * len(self._boxes)
        n = 0
        for i in order:
            b = self._boxes[i]
            if b.get("kind") == "sfx" or b.get("skip"):
                continue
            if not self._order[i]:          # not clicked yet, in pick mode
                continue
            n += 1
            out[i] = n
        return out

    def plan(self):
        """What would be placed, and what is doubtful about it."""
        units = [r[0] for r in getattr(self, "_rows", [])]
        texts = dict((r[0], r[1]) for r in getattr(self, "_rows", []))
        done = [r[0] for r in getattr(self, "_rows", []) if r[2]]
        ordered = self._ordered_boxes()
        return BB.batch_check(ordered, units, texts=texts, done_units=done)

    def _ordered_boxes(self):
        """The marks in the order they will be filled."""
        pairs = sorted(((self._order[i] or 10 ** 6, i)
                        for i in range(len(self._boxes))))
        return [self._boxes[i] for _n, i in pairs]

    def _refresh_verdict(self):
        # say plainly whether the watching is contributing anything: when
        # it is not, the marks are whatever one look at a finished
        # selection gives, and that is the case where balloons merge
        if self._watched():
            self.hint.setText(self.t("bw_watched").format(n=self._watched()))
        elif self._boxes:
            self.hint.setText(self.t("bw_watched_none") + "  "
                              + self._watch_report())
        else:
            self.hint.setText(self.t("bw_hint"))
        res = self.plan()
        if not self._boxes:
            self.verdict.setText(self.t("bw_nothing"))
            self.insert_btn.setEnabled(False)
            return
        if res["safe"]:
            lines = [self.t("bw_ready").format(n=res["boxes"],
                                               m=res["lines"])]
            lines.extend(self._detector_lines())
            self.verdict.setText("\n".join(lines))
            self.verdict.setStyleSheet("")
        else:
            out = []
            for code, detail in res["problems"]:
                key = _PROBLEM_KEY.get(code)
                if not key:
                    continue
                # "count" reports numbers, the others report lists of what
                # they found; {k} is "how many", whichever it is
                items = detail.get("units")
                if items is None:
                    items = detail.get("boxes")
                if items is None and detail.get("n"):
                    items = [None] * int(detail["n"])
                k = len(items) if isinstance(items, (list, tuple)) else 1
                out.append(self.t(key).format(
                    n=res["boxes"], m=res["lines"], k=k))
            out.extend(self._detector_lines())
            self.verdict.setText("⚠  " + "\n⚠  ".join(out))
            self.verdict.setStyleSheet("color: #c06000;")
        # a doubtful plan can still be inserted - the user is looking at the
        # page and may well know better than the check does
        self.insert_btn.setEnabled(bool(res["pairs"]))

    # -- putting them in order -------------------------------------------
    def _on_order_toggle(self, on):
        self._picking = bool(on)
        if on and self.split_btn.isChecked():
            self.split_btn.setChecked(False)
        if on:
            self._order = [0] * len(self._boxes)
            self._redraw_marks()
            self._refresh_verdict()
        elif 0 in self._order:          # cancelled halfway: put it back
            self._order = list(range(1, len(self._boxes) + 1))
            self._redraw_marks()
            self._refresh_verdict()

    def _on_box_click(self, i, dx, dy):
        if self._splitting:
            self._split_at(i, dx, dy)
            return
        if not self._picking or not (0 <= i < len(self._order)):
            return
        if self._order[i]:
            return
        self._order[i] = max(self._order) + 1
        self._redraw_marks()
        self._refresh_verdict()
        if 0 not in self._order:
            self.order_btn.setChecked(False)

    # -- advanced: a line at a time ---------------------------------------
    def _on_advanced(self, on):
        """Widen the window by borrowing the panels, or hand them back.

        Borrowed rather than built: the shaper and the style panel are
        where the state lives, and a second copy of either would be one
        more thing to keep in step. The loan lasts exactly as long as
        the column is open.
        """
        on = bool(on)
        self.adv_panel.setVisible(on)
        self.adv_same_btn.setVisible(on)
        self.adv_clear_btn.setVisible(on)
        if on and not self._lent:
            for pid, box in (self._call("lend_panels", default=[]) or []):
                lay = (self.adv_left_lay if pid == "shapr_panel"
                       else self.adv_right_lay)
                lay.addWidget(box)
                box.show()
                self._lent.append(pid)
            if self._lent:
                self._page_style = self._call("current_style", default={}) \
                    or {}
                self._call("watch_style", self._on_style_changed)
            self._adv_show_line()
            self.adjustSize()
        elif not on and self._lent:
            self._give_panels_back()
        self._adv_count_text()

    def _give_panels_back(self):
        """Whichever way this ends - the switch, Close, Insert, the X."""
        if not self._lent:
            return
        self._call("unwatch_style")
        self._call("apply_style", dict(self._page_style or {}))
        self._call("return_panels")
        self._lent = []

    def closeEvent(self, ev):                       # noqa: N802 (Qt)
        self._give_panels_back()
        super().closeEvent(ev)

    def done(self, code):                           # noqa: D102
        self._give_panels_back()
        super().done(code)

    def _on_style_changed(self, style):
        """A font or preset was picked while a line is selected: that is
        what the line gets. Without a line selected it is the page's."""
        if self._applying:
            return
        unit = self._adv_unit()
        if unit is None:
            self._page_style = dict(style or {})
            return
        want = {k: v for k, v in (style or {}).items() if v}
        base = self._page_style or {}
        same = all(want.get(k) == base.get(k) for k in ("font", "preset"))
        if same:
            self._styles.pop(unit, None)
        else:
            self._styles[unit] = want
        self._adv_count_text()
        self._refresh_lines_marks()

    def _adv_show_line(self):
        """Point the borrowed panels at the line that is selected now.

        Two things, not one: the style the line carries, and the line
        itself. The shaper fits whatever the docker calls the current
        text into whatever the selection is, so clicking a line here has
        to move both or the cards keep showing the line before.
        """
        if not self.adv_btn.isChecked() or not self._lent:
            return
        unit = self._adv_unit()
        style = self._styles.get(unit) if unit is not None else None
        self._applying = True
        self._call("apply_style", dict(style or self._page_style or {}))
        self._applying = False
        if unit is None:
            return
        self._call("show_line", unit, self._box_for_line())

    def _box_for_line(self):
        """The mark this line would be placed in, or None.

        The plan pairs marks with lines in order, so the card grid can
        show the balloon this line is actually going into rather than
        whichever one the canvas happens to be selecting.
        """
        res = self.plan()
        ordered = self._ordered_boxes()
        unit = self._adv_unit()
        for i, u in res.get("pairs", []):
            if u == unit and 0 <= i < len(ordered):
                return dict(ordered[i])
        return None

    def _adv_same_for_all(self):
        """What this line has, for every line on the page."""
        unit = self._adv_unit()
        if unit is None:
            return
        style = dict(self._styles.get(unit, {}))
        for u, _t, _d in getattr(self, "_rows", []):
            if style:
                self._styles[u] = dict(style)
            else:
                self._styles.pop(u, None)
        self._adv_count_text()
        self._refresh_lines_marks()

    def _adv_clear(self):
        unit = self._adv_unit()
        if unit is None:
            return
        self._styles.pop(unit, None)
        self._adv_show_line()
        self._adv_count_text()
        self._refresh_lines_marks()

    def _adv_count_text(self):
        n = len(self._styles)
        self.adv_count.setText(self.t("bw_adv_count").format(n=n) if n
                               else "")

    def _adv_unit(self):
        """The unit the advanced column is talking about, or None."""
        row = self.lines_list.currentRow()
        rows = getattr(self, "_rows", [])
        return rows[row][0] if 0 <= row < len(rows) else None

    def _refresh_lines_marks(self):
        """A line with a style of its own says so, so the list is still
        the place you look to see what the page will do."""
        rows = getattr(self, "_rows", [])
        for i, (u, _t, _d) in enumerate(rows):
            it = self.lines_list.item(i)
            if it is None:
                continue
            txt = it.text()
            star = "• "
            has = u in self._styles
            if has and not txt.startswith(star):
                it.setText(star + txt)
            elif not has and txt.startswith(star):
                it.setText(txt[len(star):])

    def line_styles(self):
        """The per-line styles, for the host. Empty in simple mode."""
        return dict(self._styles)

    # -- what the detector is for ----------------------------------------
    def _on_detect(self):
        """Find the balloons, then let them do the two things they can.

        The detector never becomes a mark on its own. You said which
        balloons you meant; all it may do is **divide** a mark that holds
        two of them, and **point at** one you did not mark. Both are
        things it is better at than you; deciding what to typeset is not.
        """
        found = self._call("detect")
        if not found:
            self._found = []
            self.view.set_ghosts([])
            self._refresh_verdict()
            return
        self._found = list(found)
        split = 0
        out = []
        for m in self._boxes:
            parts = BB.split_by_detection(m, self._found)
            split += len(parts) - 1
            out.extend(parts)
        if split:
            self._boxes = out
            self._order = list(range(1, len(self._boxes) + 1))
            self._call("set_marks", self._boxes)
        self._split_by_ai = split
        self._show_missing()
        self._redraw_marks()
        self._refresh_verdict()

    def _detector_lines(self):
        """What the detector contributed, if it has run."""
        out = []
        if getattr(self, "_split_by_ai", 0):
            out.append(self.t("bw_split_ai").format(n=self._split_by_ai))
        if getattr(self, "_missing", []):
            out.append(self.t("bw_missing").format(n=len(self._missing)))
        return out

    def _show_missing(self):
        """Draw the balloons nothing is marked on, so a count becomes a
        place."""
        self._missing = BB.unmarked(getattr(self, "_found", []), self._boxes)
        self.view.set_ghosts(self._missing)

    def _on_box_remove(self, i):
        """Throw one mark away - right-click.

        Marks are kept now even after their selection is gone, which is
        what makes "one balloon at a time" work at all. The price is
        that a stray marquee stays too, so there has to be a way to say
        no to one without starting the page over.
        """
        if not (0 <= i < len(self._boxes)):
            return
        del self._boxes[i]
        self._order = list(range(1, len(self._boxes) + 1))
        self._call("set_marks", self._boxes)
        self._show_missing()
        self._redraw_marks()
        self._refresh_verdict()

    def _on_ghost_click(self, i):
        """Take a balloon the detector found and nothing marked."""
        missing = getattr(self, "_missing", [])
        if not (0 <= i < len(missing)):
            return
        self._boxes.append(dict(missing[i]))
        self._boxes = BB.reading_order(self._boxes)
        self._order = list(range(1, len(self._boxes) + 1))
        self._call("set_marks", self._boxes)
        self._show_missing()
        self._redraw_marks()
        self._refresh_verdict()

    # -- cutting one mark in two -----------------------------------------
    def _on_split_toggle(self, on):
        self._splitting = bool(on)
        if on and self.order_btn.isChecked():
            self.order_btn.setChecked(False)

    def _split_at(self, i, dx, dy):
        """Two balloons in one mark: point at the join, get two marks.

        Watching the selection grow keeps them apart when the window was
        open while they were drawn. When it was not - the selection was
        already there - no amount of looking at it can separate them, and
        this is the way back without starting the page over.
        """
        if not (0 <= i < len(self._boxes)):
            return
        parts = BB.split_box(self._boxes[i], at_x=dx, at_y=dy)
        if len(parts) < 2:
            return                  # outside, or one half would be a sliver
        self._boxes[i:i + 1] = parts
        self._order = list(range(1, len(self._boxes) + 1))
        self._picking = False
        # the watcher keeps the list; it has to hear about this, or its
        # next look would hand the merged mark straight back
        self._call("set_marks", self._boxes)
        self._redraw_marks()
        self._refresh_verdict()

    # -- the one button ---------------------------------------------------
    def _on_insert(self):
        res = self.plan()
        ordered = self._ordered_boxes()
        pairs = [(ordered[i], u) for i, u in res["pairs"]]
        if not pairs:
            return
        # one style per pair, in the same order: the run needs them
        # aligned with the boxes, not keyed by a line number it will
        # not see again
        styles = [dict(self._styles.get(u, {})) for _b, u in pairs]
        self._call("insert", pairs, styles)
        self.accept()
