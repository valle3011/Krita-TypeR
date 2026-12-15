# -*- coding: utf-8 -*-
"""Colour, pattern or gradient for the text - one window, three tabs.

The colour dialog is where somebody goes when they want the text to look
different, and for a long time the only thing it could offer was a
colour. The pattern generator was a window away, in a panel most people
never open, and the gradient was a checkbox inside that.

So the three live together now, and the rule is the simplest one there
is: **the tab you are on is the fill you get.** Nothing is combined,
nothing is remembered from the tab you left - a text is filled with a
colour or with a picture, never with both, and a window that pretended
otherwise would only raise the question of which one wins.

Neither half is rebuilt here. The colour tab is Qt's own colour dialog
with its buttons turned off, so it is the same picker it always was,
down to the custom-colour row. The other two are the pattern generator
itself, embedded twice with its gradient switch fixed - once off, once
on - because a pattern and a gradient are the same controls answering a
different question, and two panels that disagree about one checkbox are
cheaper than a third implementation of both.
"""
from ._qt import Qt, pyqtSignal, QColor
from ._qt import (QDialog, QVBoxLayout, QHBoxLayout, QWidget, QTabWidget,
                  QColorDialog, QDialogButtonBox, QLabel, QStackedWidget,
                  QPushButton, QCheckBox, QSpinBox)

from .patterngen import PatternGeneratorDialog
from .patternlib_ui import PatternBrowser
from . import outlines as OL

#: what the chooser is offering when each tab is in front
MODE_COLOR = "color"
MODE_PATTERN = "pattern"
MODE_GRADIENT = "gradient"

_MODES = (MODE_COLOR, MODE_PATTERN, MODE_GRADIENT)

_FALLBACK = {
    "fill_dlg_title": "Text fill",
    "fill_tab_color": "Color",
    "fill_tab_pattern": "Pattern",
    "fill_tab_gradient": "Gradient",
    "fill_pixels_note": ("A pattern or gradient fill is inserted as pixels, "
                         "not as an editable text layer."),
    "patlib_back": "← Back to the patterns",
    "fill_outline": "Outline",
    "fill_outline_tip": ("Rings around the letters, innermost first. As "
                         "many as you like - each one is another copy of "
                         "the text, so a page full of them is a page that "
                         "takes its time."),
    "fill_outline_add": "+ Another outline",
    "fill_outline_n": "{n}.",
    "fill_outline_drop": "Remove this outline",
}


class FillChooserDialog(QDialog):
    """Pick a colour, a pattern or a gradient for the text."""

    #: (mode, colour, tile, gradient spec) every time anything changes, so
    #: the docker can paint it on the real preview while the window is open
    fillChanged = pyqtSignal(str, object, object, object)
    #: a tile the user asked to keep in the pattern library
    saveRequested = pyqtSignal(object)
    #: (on, [(hex, px), ...]) whenever the rings change. Not part of
    #: fillChanged: an outline is not a fill. The tab in front says what
    #: the letters are made of; the rings sit around them either way,
    #: which is why they are under the tabs and not one of them.
    outlinesChanged = pyqtSignal(bool, object)

    def __init__(self, parent=None, tr=None, color=None, sources=None):
        super().__init__(parent)
        self._tr = tr or (lambda k: _FALLBACK.get(k, k))
        start = QColor(color) if color is not None else QColor(0, 0, 0)
        self.setWindowTitle(self.t("fill_dlg_title"))

        lay = QVBoxLayout(self)
        self.tabs = QTabWidget(self)

        # --- the colour Qt already knows how to pick ---------------------
        self.color_dlg = QColorDialog(start, self)
        self.color_dlg.setOptions(
            QColorDialog.ColorDialogOption.NoButtons
            | QColorDialog.ColorDialogOption.DontUseNativeDialog)
        self.color_dlg.setWindowFlags(Qt.WindowType.Widget)
        self.color_dlg.currentColorChanged.connect(lambda _c: self._announce())
        self.tabs.addTab(self.color_dlg, self.t("fill_tab_color"))

        # --- the same generator twice, asked a different question --------
        self.pattern = PatternGeneratorDialog(
            self, self._tr, fg=start).embed(gradient=False)
        self.gradient = PatternGeneratorDialog(
            self, self._tr, fg=start).embed(gradient=True)
        for gen in (self.pattern, self.gradient):
            gen.previewChanged.connect(lambda _t: self._announce())
            gen.saveRequested.connect(self.saveRequested)

        # The pattern tab has two faces: the patterns that exist, and the
        # one you are building. The shelf is in front, because wanting a
        # pattern again is far commoner than wanting a new one - and the
        # generator used to hide the whole library behind itself.
        self.browser = PatternBrowser(self, self._tr, sources)
        self.browser.patternChosen.connect(lambda _t: self._announce())
        self.browser.makeOwnRequested.connect(self.show_generator)

        gen_page = QWidget(self)
        gen_col = QVBoxLayout(gen_page)
        gen_col.setContentsMargins(0, 0, 0, 0)
        self.back_btn = QPushButton(self.t("patlib_back"), gen_page)
        self.back_btn.clicked.connect(self.show_library)
        gen_col.addWidget(self.back_btn)
        gen_col.addWidget(self.pattern)

        self.pattern_stack = QStackedWidget(self)
        self.pattern_stack.addWidget(self.browser)      # 0: what you have
        self.pattern_stack.addWidget(gen_page)          # 1: what you build
        self.pattern_stack.currentChanged.connect(lambda _i: self._announce())
        self.tabs.addTab(self._with_note(self.pattern_stack),
                         self.t("fill_tab_pattern"))
        self.tabs.addTab(self._with_note(self.gradient),
                         self.t("fill_tab_gradient"))

        self.tabs.currentChanged.connect(lambda _i: self._announce())
        lay.addWidget(self.tabs)

        # --- the rings, under the tabs rather than as one of them -------
        self._rings = []
        self.outline_chk = QCheckBox(self.t("fill_outline"), self)
        self.outline_chk.setToolTip(self.t("fill_outline_tip"))
        self.outline_chk.toggled.connect(lambda _v: self._rings_changed())
        lay.addWidget(self.outline_chk)
        self.rings_host = QWidget(self)
        self.rings_lay = QVBoxLayout(self.rings_host)
        self.rings_lay.setContentsMargins(12, 0, 0, 0)
        lay.addWidget(self.rings_host)
        self.add_ring_btn = QPushButton(self.t("fill_outline_add"), self)
        self.add_ring_btn.clicked.connect(self._add_ring)
        lay.addWidget(self.add_ring_btn)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def t(self, key):
        s = self._tr(key)
        return _FALLBACK.get(key, key) if s == key else s

    # --- the rings -------------------------------------------------------
    def set_outlines(self, on, rings):
        """Show the outlines the text has now, without announcing them."""
        self._rings = [(str(c), float(px)) for c, px in (rings or [])]
        self.outline_chk.blockSignals(True)
        self.outline_chk.setChecked(bool(on))
        self.outline_chk.blockSignals(False)
        self._build_rings()

    def outlines(self):
        return bool(self.outline_chk.isChecked()), list(self._rings)

    def _build_rings(self):
        """One row per ring: its colour, its width, and a way to say no.

        Rebuilt whole rather than edited in place - a handful of rows is
        nothing to redraw, and keeping row widgets in step with a list
        that can be added to and removed from in the middle is how off-
        by-one bugs are made.
        """
        while self.rings_lay.count():
            it = self.rings_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
        for i, (col, px) in enumerate(self._rings):
            row = QWidget(self.rings_host)
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(QLabel(self.t("fill_outline_n").format(n=i + 1), row))
            swatch = QPushButton("", row)
            swatch.setFixedWidth(46)
            swatch.setStyleSheet("QPushButton { background-color: %s; }" % col)
            swatch.clicked.connect(lambda _c=False, k=i: self._pick_ring(k))
            h.addWidget(swatch)
            spin = QSpinBox(row)
            spin.setRange(1, 200)
            spin.setSuffix(" px")
            spin.setValue(max(1, int(round(px))))
            spin.valueChanged.connect(
                lambda v, k=i: self._set_ring_px(k, v))
            h.addWidget(spin)
            drop = QPushButton("✕", row)
            drop.setFixedWidth(28)
            drop.setToolTip(self.t("fill_outline_drop"))
            drop.clicked.connect(lambda _c=False, k=i: self._drop_ring(k))
            h.addWidget(drop)
            h.addStretch(1)
            self.rings_lay.addWidget(row)
        self.add_ring_btn.setEnabled(len(self._rings) < OL.MAX_OUTLINES)
        self.rings_host.setEnabled(self.outline_chk.isChecked())
        self.add_ring_btn.setEnabled(
            self.outline_chk.isChecked()
            and len(self._rings) < OL.MAX_OUTLINES)

    def _pick_ring(self, i):
        if not (0 <= i < len(self._rings)):
            return
        col = QColorDialog.getColor(QColor(self._rings[i][0]), self,
                                    self.t("fill_outline"))
        if not col.isValid():
            return
        self._rings = OL.with_changed(self._rings, i, color=col.name())
        self._build_rings()
        self._rings_changed()

    def _set_ring_px(self, i, px):
        self._rings = OL.with_changed(self._rings, i, px=px)
        self._rings_changed()

    def _drop_ring(self, i):
        self._rings = OL.with_removed(self._rings, i)
        self._build_rings()
        self._rings_changed()

    def _add_ring(self):
        """One more, wider than the widest - which is where a new ring
        can actually be seen. Starting them all at the same width would
        make the first few additions look like nothing happened."""
        widest = OL.widest(self._rings)
        col = self._rings[-1][0] if self._rings else "#000000"
        self._rings = OL.with_added(self._rings, col,
                                    (widest + 4.0) if widest else
                                    OL.DEFAULT_PX)
        if not self.outline_chk.isChecked():
            self.outline_chk.blockSignals(True)
            self.outline_chk.setChecked(True)
            self.outline_chk.blockSignals(False)
        self._build_rings()
        self._rings_changed()

    def _rings_changed(self):
        self.rings_host.setEnabled(self.outline_chk.isChecked())
        self.add_ring_btn.setEnabled(
            self.outline_chk.isChecked()
            and len(self._rings) < OL.MAX_OUTLINES)
        self.outlinesChanged.emit(*self.outlines())

    def _with_note(self, panel):
        """A generator panel with the line about pixels under it.

        A pattern fill cannot be a Krita vector paint, so the text comes
        in as pixels and stops being editable. That is worth knowing
        before the insert, not after it.
        """
        page = QWidget(self)
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(panel)
        note = QLabel(self.t("fill_pixels_note"), page)
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        col.addWidget(note)
        return page

    # --- what is being offered ------------------------------------------
    def mode(self):
        """Which kind of fill the tab in front stands for."""
        i = self.tabs.currentIndex()
        return _MODES[i] if 0 <= i < len(_MODES) else MODE_COLOR

    def color(self):
        return QColor(self.color_dlg.currentColor())

    # --- the two faces of the pattern tab -------------------------------
    def show_generator(self):
        """Swap the shelf for the workshop."""
        self.pattern_stack.setCurrentIndex(1)

    def show_library(self):
        self.pattern_stack.setCurrentIndex(0)

    def building(self):
        """True while the generator is the face in front."""
        return self.pattern_stack.currentIndex() == 1

    def refresh_patterns(self):
        """Read the library again - after the host saved something into it."""
        self.browser.reload()

    def _generator(self):
        mode = self.mode()
        if mode == MODE_PATTERN:
            return self.pattern if self.building() else None
        if mode == MODE_GRADIENT:
            return self.gradient
        return None

    def tile(self):
        """The tile the tab in front would fill with, or None on Color."""
        if self.mode() == MODE_PATTERN and not self.building():
            return self.browser.tile()      # one off the shelf
        gen = self._generator()
        return None if gen is None else gen.current_tile()

    def gradient_spec(self):
        """The gradient's parameters, or None when this is not a gradient.

        The host re-renders a gradient at the size it is wanted, which is
        what keeps screentone dots round instead of stretched.
        """
        return (self.gradient.gradient_spec()
                if self.mode() == MODE_GRADIENT else None)

    def _announce(self):
        self.fillChanged.emit(self.mode(), self.color(), self.tile(),
                              self.gradient_spec())
