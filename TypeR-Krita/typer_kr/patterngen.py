"""A tiny 'make a pattern' dialog so the user doesn't have to hand-craft an
image to get a texture fill. Pick a kind (stripes, dots/screentone, checker,
grid…), two colours and the feature size/gap, watch the live preview, hit OK —
the caller gets a seamless QImage tile it can use as a text or outline fill.

Qt UI only; the actual tile is built by ``imgfx.make_pattern`` (testable).
"""

from ._qt import Qt, pyqtSignal
from ._qt import QColor, QPixmap, QPainter, QBrush
from ._qt import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QCheckBox, QSpinBox, QColorDialog, QDialogButtonBox, QFrame, QWidget,
)

from . import imgfx as IMG

_FALLBACK = {
    "patgen_title": "Make a pattern",
    "patgen_kind": "Pattern:",
    "patgen_fg": "Ink colour",
    "patgen_bg": "Background",
    "patgen_transparent": "Transparent background",
    "patgen_size": "Size",
    "patgen_gap": "Gap",
    "patgen_hstripes": "Horizontal stripes",
    "patgen_vstripes": "Vertical stripes",
    "patgen_checker": "Checkerboard",
    "patgen_dots": "Dots (screentone)",
    "patgen_grid": "Grid",
    "patgen_crosshatch": "Cross-hatch",
    "patgen_diagonal": "Diagonal lines",
    "patgen_noise": "Sand / noise (grain)",
    "patgen_sparkle": "Sparkles (stars)",
    "patgen_save": "★ Save to library…",
    "patgen_apply_sel": "▣ Fill the current selection",
    "patgen_gradient": "Gradient / screentone fade (dense → sparse)",
    "patgen_smooth": "Smooth colour",
    "patgen_readout": "Tile {px} px · {ink} % ink",
    "patgen_readout_grad": "Fade · {ink} % ink on average",
    "patgen_size_tip": "How wide one feature is: the dot, the line, the "
                       "checker cell.",
    "patgen_gap_tip": "The empty space after it. Size + gap is how far apart "
                      "two features sit — the number to match when you are "
                      "copying a screentone off a page.",
}


class PatternGeneratorDialog(QDialog):
    #: emitted with the current tile (QImage) whenever any control changes, so a
    #: host can live-apply it to its own preview while the dialog is still open.
    previewChanged = pyqtSignal(object)
    #: emitted with the current tile when the user clicks 'Save to library'.
    saveRequested = pyqtSignal(object)
    #: emitted with the current tile to fill the canvas selection with it.
    applyToSelectionRequested = pyqtSignal(object)

    def __init__(self, parent=None, tr=None, fg=None, bg=None):
        super().__init__(parent)
        self._tr = tr or (lambda k: _FALLBACK.get(k, k))
        self._fg = QColor(fg) if fg else QColor(0, 0, 0)
        self._bg = QColor(bg) if bg else QColor(255, 255, 255)
        self._image = None
        self.setWindowTitle(self.t("patgen_title"))
        self._build()
        self._update_preview()

    def t(self, key):
        s = self._tr(key)
        return _FALLBACK.get(key, key) if s == key else s

    # -- build --
    def _build(self):
        # Two boxes, the knobs and the picture, so that `embed(split=True)`
        # can hang them side by side without taking the panel apart row by
        # row. Stacked here, which is the shape a window of its own wants.
        root = QVBoxLayout(self)
        self._ctrl_box = QWidget(self)
        lay = QVBoxLayout(self._ctrl_box)
        lay.setContentsMargins(0, 0, 0, 0)

        row = QHBoxLayout()
        row.addWidget(QLabel(self.t("patgen_kind")))
        self.kind = QComboBox()
        for k in IMG.PATTERN_KINDS:
            self.kind.addItem(self.t("patgen_" + k), k)
        self.kind.addItem(self.t("patgen_smooth"), "smooth")   # gradient-only
        self.kind.currentIndexChanged.connect(
            lambda _i: (self._sync_gradient(), self._update_preview()))
        row.addWidget(self.kind, 1)
        lay.addLayout(row)

        crow = QHBoxLayout()
        self.fg_btn = QPushButton(self.t("patgen_fg"))
        self.fg_btn.clicked.connect(self._pick_fg)
        self.bg_btn = QPushButton(self.t("patgen_bg"))
        self.bg_btn.clicked.connect(self._pick_bg)
        crow.addWidget(self.fg_btn)
        crow.addWidget(self.bg_btn)
        lay.addLayout(crow)
        self.transparent = QCheckBox(self.t("patgen_transparent"))
        self.transparent.toggled.connect(lambda _v: (self._sync_bg_enabled(),
                                                     self._update_preview()))
        lay.addWidget(self.transparent)

        srow = QHBoxLayout()
        srow.addWidget(QLabel(self.t("patgen_size")))
        self.size = QSpinBox()
        self.size.setRange(1, 200)
        self.size.setValue(6)
        self.size.setToolTip(self.t("patgen_size_tip"))
        self.size.valueChanged.connect(lambda _v: self._update_preview())
        srow.addWidget(self.size)
        srow.addWidget(QLabel(self.t("patgen_gap")))
        self.gap = QSpinBox()
        self.gap.setRange(0, 200)
        self.gap.setValue(8)
        self.gap.setToolTip(self.t("patgen_gap_tip"))
        self.gap.valueChanged.connect(lambda _v: self._update_preview())
        srow.addWidget(self.gap)
        lay.addLayout(srow)

        # gradient: dark→light across the fill, in a chosen direction (great for
        # a screentone-free tonal SFX). Uses the two colours above as the stops.
        grow = QHBoxLayout()
        self.gradient_chk = QCheckBox(self.t("patgen_gradient"))
        self.gradient_chk.toggled.connect(
            lambda _v: (self._sync_gradient(), self._update_preview()))
        grow.addWidget(self.gradient_chk)
        self.grad_dir = QComboBox()
        for _lab, _ang in (("→", 0), ("↘", 45), ("↓", 90), ("↙", 135),
                           ("←", 180), ("↖", 225), ("↑", 270), ("↗", 315)):
            self.grad_dir.addItem(_lab, _ang)
        self.grad_dir.currentIndexChanged.connect(
            lambda _i: self._update_preview())
        grow.addWidget(self.grad_dir, 1)
        lay.addLayout(grow)

        self._view_box = QWidget(self)
        view = QVBoxLayout(self._view_box)
        view.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel()
        self.preview.setFrameShape(QFrame.Shape.StyledPanel)
        self.preview.setMinimumSize(220, 120)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        view.addWidget(self.preview, 1)

        # The preview says what it looks like; this says what it IS. Two
        # screentones match when their tone value and their spacing match,
        # and both are things you can read off a page with a ruler - so
        # they are the two numbers shown.
        self.readout = QLabel("")
        self.readout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        view.addWidget(self.readout)

        self.apply_sel_btn = QPushButton(self.t("patgen_apply_sel"))
        self.apply_sel_btn.clicked.connect(
            lambda: self.applyToSelectionRequested.emit(self._current_tile()))

        self.save_btn = QPushButton(self.t("patgen_save"))
        self.save_btn.clicked.connect(
            lambda: self.saveRequested.emit(self._current_tile()))

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)

        root.addWidget(self._ctrl_box)
        root.addWidget(self._view_box, 1)
        root.addWidget(self.apply_sel_btn)
        root.addWidget(self.save_btn)
        root.addWidget(bb)
        self._paint_color_btns()
        self._sync_gradient()

    # -- colours --
    def _pick_fg(self):
        c = QColorDialog.getColor(self._fg, self, self.t("patgen_fg"))
        if c.isValid():
            self._fg = c
            self._paint_color_btns()
            self._update_preview()

    def _pick_bg(self):
        c = QColorDialog.getColor(self._bg, self, self.t("patgen_bg"))
        if c.isValid():
            self._bg = c
            self._paint_color_btns()
            self._update_preview()

    def _paint_color_btns(self):
        self.fg_btn.setStyleSheet(
            "QPushButton { background-color: %s; }" % self._fg.name())
        self.bg_btn.setStyleSheet(
            "QPushButton { background-color: %s; }" % self._bg.name())

    def _sync_bg_enabled(self):
        self.bg_btn.setEnabled(not self.transparent.isChecked())

    def _sync_gradient(self):
        """Gradient mode now builds a *screentone-density* fade of the chosen
        pattern, so the pattern kind/size/gap stay live (they shape the tone).
        Only the direction picker is gradient-specific, and a 'smooth' colour
        gradient ignores the dot size/gap."""
        grad = self.gradient_chk.isChecked()
        self.grad_dir.setEnabled(grad)
        smooth = grad and self.kind.currentData() == "smooth"
        for w in (self.size, self.gap):
            w.setEnabled(not smooth)
        self._sync_bg_enabled()

    def _split_layout(self):
        """Knobs on the left, picture on the right.

        The same widgets, re-hung on a two-column frame: in a tab the
        room is wide and short, and a preview stacked under six rows of
        controls gets whatever height is left over - which is never
        enough to tell one screentone from another.
        """
        root = self.layout()
        # Only what moves is taken off. The button box and the fill-the-
        # selection button are already hidden and contribute nothing, and
        # taking a widget out of a layout in PyQt hands it back to Python
        # - the last thing holding it - so one that nothing else refers to
        # would quietly be deleted.
        for w in (self._ctrl_box, self._view_box, self.save_btn):
            root.removeWidget(w)
        cols = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self._ctrl_box)
        left.addStretch(1)
        left.addWidget(self.save_btn)       # the one button a tab still wants
        cols.addLayout(left, 2)
        cols.addWidget(self._view_box, 3)
        root.addLayout(cols)

    def embed(self, gradient=None):
        """Turn this dialog into a plain panel for another window to hold.

        Hides what only a window of its own needs - its button box and
        the fill-the-selection button, which is about the canvas and not
        about this text. With `gradient` given, the gradient switch is
        fixed to it and hidden: in a chooser with a tab per kind of fill
        the tab *is* the switch, and a second one inside it could only
        disagree with it. The plain pattern panel also loses the smooth
        colour fade, which exists only as a gradient.

        Returns self, so it reads as one expression at the call site.
        """
        self.setWindowFlags(Qt.WindowType.Widget)
        self.apply_sel_btn.setVisible(False)
        box = self.findChild(QDialogButtonBox)
        if box is not None:
            box.setVisible(False)
        if gradient is not None:
            self.gradient_chk.setChecked(bool(gradient))
            self.gradient_chk.setVisible(False)
            self.grad_dir.setVisible(bool(gradient))
            if not gradient:
                i = self.kind.findData("smooth")
                if i >= 0:
                    self.kind.removeItem(i)
            self._sync_gradient()
        self._split_layout()
        return self

    def current_tile(self):
        """The tile as it stands - what a host would apply or save."""
        return self._current_tile()

    def is_gradient(self):
        return self.gradient_chk.isChecked()

    def gradient_spec(self):
        """The parameters of the current gradient (or None if not in gradient
        mode), so the host can re-render it at the exact selection size — that
        keeps screentone dots round instead of stretched into ovals."""
        if not self.gradient_chk.isChecked():
            return None
        return {
            "kind": self.kind.currentData(),
            "fg": QColor(self._fg),
            "bg": None if self.transparent.isChecked() else QColor(self._bg),
            "size": self.size.value(),
            "gap": self.gap.value(),
            "angle_deg": self.grad_dir.currentData() or 0,
        }

    # -- preview / result --
    def _current_tile(self):
        if self.gradient_chk.isChecked():
            return IMG.make_pattern_gradient(
                self.kind.currentData(), self._fg,
                None if self.transparent.isChecked() else self._bg,
                self.size.value(), self.gap.value(),
                self.grad_dir.currentData() or 0)
        bg = None if self.transparent.isChecked() else self._bg
        return IMG.make_pattern(self.kind.currentData(), self._fg, bg,
                                self.size.value(), self.gap.value())

    def _update_preview(self):
        tile = self._current_tile()
        self._image = tile
        w, h = self.preview.width() or 220, self.preview.height() or 120
        pm = QPixmap(w, h)
        pm.fill(QColor(235, 235, 235))          # backdrop shows transparency
        p = QPainter(pm)
        if self.gradient_chk.isChecked():       # one span across (it's a fade)
            from ._qt import QRectF
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(QRectF(0, 0, w, h), tile, QRectF(tile.rect()))
        else:                                    # tiled repeat
            p.fillRect(0, 0, w, h, QBrush(QPixmap.fromImage(tile)))
        p.end()
        self.preview.setPixmap(pm)
        self._update_readout(tile)
        self.previewChanged.emit(tile)          # let the host live-apply it

    def _update_readout(self, tile):
        if tile is None or tile.isNull():
            self.readout.setText("")
            return
        bg = None if self.transparent.isChecked() else self._bg
        ink = int(round(100 * IMG.ink_fraction(tile, self._fg, bg)))
        if self.gradient_chk.isChecked():
            # a fade is one long image stretched over the fill, not a tile,
            # so its width is a number about nothing. Only the tone is real.
            self.readout.setText(self.t("patgen_readout_grad").format(ink=ink))
        else:
            self.readout.setText(
                self.t("patgen_readout").format(px=tile.width(), ink=ink))

    def image(self):
        """The chosen pattern tile (QImage), valid after the dialog is accepted."""
        return self._image

    def run(self):
        """Show modally; return the QImage tile on OK, else None."""
        if self.exec() != QDialog.DialogCode.Accepted:
            return None
        self._image = self._current_tile()
        return self._image
