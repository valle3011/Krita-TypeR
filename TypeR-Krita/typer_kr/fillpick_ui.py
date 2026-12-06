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
from ._qt import (QDialog, QVBoxLayout, QWidget, QTabWidget, QColorDialog,
                  QDialogButtonBox, QLabel, QStackedWidget, QPushButton)

from .patterngen import PatternGeneratorDialog
from .patternlib_ui import PatternBrowser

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
}


class FillChooserDialog(QDialog):
    """Pick a colour, a pattern or a gradient for the text."""

    #: (mode, colour, tile, gradient spec) every time anything changes, so
    #: the docker can paint it on the real preview while the window is open
    fillChanged = pyqtSignal(str, object, object, object)
    #: a tile the user asked to keep in the pattern library
    saveRequested = pyqtSignal(object)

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

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def t(self, key):
        s = self._tr(key)
        return _FALLBACK.get(key, key) if s == key else s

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
