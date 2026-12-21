# -*- coding: utf-8 -*-
"""
TypeR for Krita
===============

A Krita docker that recreates the core of the Photoshop plugin "TypeR" as far
as Krita's API allows:

  * Read translation scripts from Word (.docx), OpenOffice/LibreOffice (.odt)
    as well as .txt / .md
  * Split the text line by line, with one line active at a time
  * Navigate back / forward through the lines, preview the active line
  * Detect "Page" markers in the script so you always know which page you are
    on and can jump straight to a given page
  * Optionally skip empty lines
  * Insert the active line as a text layer in Krita (optionally centered on the
    current selection), with font, size and color

Important: the reader parses .docx / .odt correctly as ZIP-of-XML rather than
as plain text. That avoids any "character could not be read" error. Only
modules from the Python standard library are used (zipfile, xml.etree), so
nothing extra needs to be installed.
"""

import hashlib
import os
import html as _html
import math
import re
import json
import tempfile
import threading
import time
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

from ._qt import (Qt, pyqtSignal, QRectF, QEvent, QPoint, QPointF,
                          QMimeData, QTimer, QRect, QSize, QObject)
from ._qt import (QColor, QFont, QFontMetricsF, QImage, QPainter,
                         QPainterPath, QBrush, QPen, QPixmap, QTextCursor, QDrag,
                         QCursor, QKeySequence, QPolygonF, QIcon,
                         QTransform)
from ._qt import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QPlainTextEdit, QSpinBox, QCheckBox, QFileDialog, QColorDialog,
    QMessageBox, QSizePolicy, QFrame, QLineEdit, QListWidget, QListWidgetItem,
    QTextBrowser, QFontDialog,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QComboBox,
    QStyledItemDelegate,
    QInputDialog, QScrollArea, QTabBar, QTabWidget, QToolButton, QMenu,
    QDialog, QButtonGroup, QDialogButtonBox, QApplication,
    QShortcut, QLayout, QStackedWidget, QTextEdit,
    QAbstractSpinBox,
)

# Drag & drop mime type carrying a panel id while a PanelBox is dragged by
# its header (customize mode only).
PANEL_MIME = "application/x-typer-panel"

# How many generic host dockers are pre-registered so a panel can be detached
# into its own Krita-dockable window (kept in sync with layoutmodel).
MAX_DETACH_SLOTS = 3

# slot index -> live TyperExtraHost instance. Filled as Krita constructs the
# pre-registered host dockers; read by the main docker when detaching a panel.
_EXTRA_HOSTS = {}
from ._qt import font_families, binding_info

from krita import (DockWidget, DockWidgetFactory, DockWidgetFactoryBase,
                   Krita, Selection)

from . import layout as L
from . import imgfx as IMG
from . import xlsx as XLSX
from . import langpair as LP
from . import texttypes as TT
from . import credits as CR
from . import fontmatch as FM
from . import gauth as GA
from . import gdocs as GD
from . import presetstore as PS
from . import pdftext as PDF
from . import update_check as UPD
from . import report as RP
from . import patternfind as PFIND
from . import whatsnew as WN
from . import comments as CM
from . import bubbles as BB
from . import outlines as OL
from . import balloons as BAL
from . import ai_backend as AB


# Human-facing version number for this build (bump on releases).
# Version scheme: a real feature update bumps the minor (1.7 → 1.8 → 1.9 →
# 1.10 …); a pure bug-fix release bumps a third patch number (1.8 → 1.8.1 …).
VERSION = "1.25.2"

# BubblR (the AI bubble-detection tab) is still experimental and depends on the
# external BubblR-AI model. It is LOCKED OFF in public releases: the tab is
# hidden, its enable toggle is not shown, and the Batch tab's "Detect" button
# goes away with it. All the BubblR code stays in place, just dormant.
#
# BubblR is published as of 1.24, so the lock is off for everyone.
#
# It used to be ON unless a file named `bubblr_dev` sat next to this one -
# locked by default, because the arrangement before that was a hand-edited
# `= False` which every sync to the public repo carried along, and that is
# exactly how it once went out unlocked before it was ready. It is ready now,
# with the caveat the changelog states: it finds most balloons and sometimes
# marks something that is not one.
#
# The constant stays, and the three places that read it stay, so putting the
# tab away again is one line here rather than a hunt through the docker.
BUBBLR_LOCKED = False

# Build stamp = a short hash of THIS file's bytes, plus its timestamp.
#
# The timestamp alone cannot answer the one question the stamp exists for -
# "did my update actually take?". copy/xcopy carry the source's timestamp
# across rather than stamping the copy, and on a synced drive the source's own
# mtime gets written back by the sync client: measured here, typer_kr.py kept
# 2026-10-11 11:36:40 through a day of edits, so every update looked like no
# update at all. The hash changes whenever a single byte does.
def _build_stamp():
    try:
        with open(os.path.abspath(__file__), "rb") as fh:
            short = hashlib.sha1(fh.read()).hexdigest()[:7]
    except Exception:
        short = "???????"
    try:
        when = time.strftime("%Y-%m-%d %H:%M",
                             time.localtime(os.path.getmtime(__file__)))
    except Exception:
        when = "?"
    return "%s %s" % (short, when)


BUILD = _build_stamp()


# ---------------------------------------------------------------------------
# Wheel-safe widgets
#
# A QComboBox/QSpinBox changes its value on a mouse-wheel tick even when it
# only happens to be under the cursor while the user scrolls the panel. That
# silently switches the manga/character/preset/etc. by accident. These
# subclasses only react to the wheel when they actually have keyboard focus
# (i.e. the user clicked into them first); otherwise the wheel event is passed
# on so the surrounding scroll area scrolls instead.
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Preset keybinds: an application-wide key watcher
#
# A QShortcut is the obvious way to do this and does not work here. Krita's
# canvas input manager takes key events for itself before Qt's shortcut map is
# ever consulted, so a preset key only fired after clicking into the docker
# first - which defeats the point, since the hands are on the canvas exactly
# when the speaker changes.
#
# Qt walks the *application's* event filters before any filter installed on the
# receiving widget, so watching there sees the key wherever the focus is. Two
# event types matter: ShortcutOverride, which is Qt asking "is this a shortcut
# or is someone typing?" - accepting it takes the key away from Krita's own
# actions - and the KeyPress that follows, which is where the preset is
# actually applied.
#
# A binding can name several keys *held together*, the way Ctrl+C is one
# gesture: "A+B" means hold A and press B. Ordinary letters are not modifiers,
# so no single key event ever reports that - which is why the hook keeps track
# of what is currently down and spells the combination out itself. Matching is
# then a dict lookup again, with no partial state to keep and no timeout.
#
# Two event types matter, and both have to be CONSUMED, not merely accepted.
# ShortcutOverride is Qt asking "is this a shortcut or is someone typing?";
# letting it travel on after accepting it lets the canvas ignore() it again and
# hand the key back to Krita's own action, which then eats the KeyPress before
# this hook ever sees it.
# ---------------------------------------------------------------------------

#: Pressed on their own these are not a key, they are half of one.
MODIFIER_KEYS = frozenset((
    Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta,
    Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock, Qt.Key.Key_NumLock,
    Qt.Key.Key_ScrollLock,
))


def key_event_string(ev):
    """Qt's own spelling of a key event's combination, e.g. "Ctrl+Alt+1".

    The same spelling KeyChordEdit records a step as, so matching a binding
    is a plain string comparison rather than one of modifier bits.
    """
    try:
        combo = ev.keyCombination()              # Qt 6
    except AttributeError:                       # Qt 5: modifiers | key
        combo = int(ev.modifiers()) | int(ev.key())
    return QKeySequence(combo).toString()


#: TypeR's own keys, beside the preset keybinds the user makes. Each is
#: (combination, the docker method it calls, the string that names it in the
#: Setup tab's list). They go through the same application-wide watcher as
#: the preset keys, for the same reason: a QShortcut never sees them.
BUILTIN_KEYS = (
    ("Ctrl+Space", "open_font_search", "key_font_search"),
    # The outlines, which get switched on and nudged over and over on one
    # page. Ctrl+Alt because the preset keybinds are bare letters and
    # combinations of them, so anything simpler would eat one of those.
    ("Ctrl+Alt+O", "toggle_outline", "key_outline_toggle"),
    ("Ctrl+Alt+Up", "outline_wider", "key_outline_wider"),
    ("Ctrl+Alt+Down", "outline_narrower", "key_outline_narrower"),
    ("Ctrl+Alt+Shift+O", "toggle_outline2", "key_outline2_toggle"),
    ("Ctrl+Alt+Shift+Up", "outline2_wider", "key_outline2_wider"),
    ("Ctrl+Alt+Shift+Down", "outline2_narrower", "key_outline2_narrower"),
    # The colour dialog, which is two clicks away in the panel and wanted
    # mid-page. Krita's own Ctrl+Alt+C (canvas size) loses it while the
    # docker is up: the watcher accepts the ShortcutOverride.
    ("Ctrl+Alt+C", "on_pick_color", "key_text_color"),
    # The page run. It is the one thing you do with the page in front of
    # you rather than with the docker, so it should not need the docker:
    # mark the balloons, press this, look, insert.
    ("Ctrl+Alt+B", "open_batch_window", "key_batch_window"),
)

#: The padding a fresh install starts with, per axis, in percent.
#: Swept over 246 finished balloons with the room measured honestly:
#: 4 %% at the sides and 24 %% above and below puts the median size
#: exactly on the letterer's own and 49 %% of bubbles within 15 %% of it,
#: against 45 %% for the 12 %% both ways it used to be.
PAD_SIDE_DEFAULT = 4
PAD_UPDOWN_DEFAULT = 24

#: how far one press moves an outline. Outlines live between about 2 and
#: 12 px, so a pixel a press is the right grain; holding the key repeats.
OUTLINE_STEP = 1

#: what the second outline is put back to if it never had another width
OUTLINE2_DEFAULT = 4

#: written into the "greeted" setting to ask for the first-run greeting
#: once more - see TyperDocker._first_run_due
GREET_AGAIN = "again"

#: how long the start-up notices wait before looking again, when the way
#: is not clear. Long enough not to pester, short enough that it still
#: feels like a greeting rather than an interruption later on.
NOTICE_RETRY_MS = 2500


def key_name(key):
    """Qt's spelling of one key on its own, e.g. "A", "F5", "+"."""
    return QKeySequence(key).toString()


def modifier_prefix(ev):
    """Qt's own spelling of an event's modifiers, e.g. "Ctrl+Alt" (or "").

    Taken by removing the key's own name from the end of the full spelling
    rather than from a table of modifier names, so the set Qt recognises and
    the order it writes them in (Meta, Ctrl, Alt, Shift) stay Qt's business.
    """
    full = key_event_string(ev)
    name = key_name(ev.key())
    if name and full.endswith(name):
        return full[:-len(name)].rstrip("+")
    return ""


def combo_string(ev, held):
    """What is held down right now, spelled as one binding: "Ctrl+A+B".

    `held` is the non-modifier keys currently down **in the order they were
    pressed**, `ev` the press that completed it (its modifiers are the ones
    that count). The order is kept rather than sorted, so "A+B" means A down
    first and is a different binding from "B+A" - two styles can share a pair
    of keys and be told apart by which one you reach for first.
    """
    names = [n for n in (key_name(k) for k in held) if n]
    if not names:
        return ""
    prefix = modifier_prefix(ev)
    return "+".join(([prefix] if prefix else []) + names)


def key_has_modifier(ev):
    """True for Ctrl/Alt/Meta - i.e. "this was meant as a shortcut"."""
    m = ev.modifiers()
    return bool(m & (Qt.KeyboardModifier.ControlModifier
                     | Qt.KeyboardModifier.AltModifier
                     | Qt.KeyboardModifier.MetaModifier))


class UpdateProbe(QObject):
    """Asks the repository for the published version, off the UI thread.

    A blocking fetch on the UI thread freezes Krita for however long the
    connection takes to give up - the full timeout on a dead network. So the
    work happens on a plain daemon thread and the answer arrives as a signal,
    which Qt delivers back on the UI thread where it is safe to touch widgets.
    """

    answered = pyqtSignal(str)

    def start(self):
        thread = threading.Thread(target=self._run, name="typer-update-check")
        thread.daemon = True            # must never hold Krita's exit open
        thread.start()

    def _run(self):
        try:
            latest = UPD.fetch_latest()
        except Exception:               # noqa: BLE001 - never worth raising
            latest = ""
        try:
            self.answered.emit(latest)
        except Exception:               # noqa: BLE001 - docker already gone
            pass


class WhatsNewDialog(QDialog):
    """The one-time "this changed" box after an update.

    A Krita plugin updates by having its files overwritten, so nothing ever
    gets a chance to say what happened. This is that chance, and it is taken
    exactly once per version: the docker records which one it has announced.
    """

    def __init__(self, parent, tr, version, sections):
        super().__init__(parent)
        self.setWindowTitle(tr("whatsnew_title").format(version=version))
        lay = QVBoxLayout(self)
        body = QTextBrowser(self)
        body.setOpenExternalLinks(False)
        body.setHtml(self._html(tr, sections))
        body.setMinimumSize(470, 330)   # several versions at once fit
        lay.addWidget(body)
        self.again_chk = QCheckBox(tr("whatsnew_again"), self)
        self.again_chk.setChecked(True)
        lay.addWidget(self.again_chk)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)

    @staticmethod
    def _html(tr, sections):
        """`sections` is [(version, [line, ...]), ...], newest first."""
        parts = []
        for version, lines in sections:
            parts.append("<h3 style='margin-bottom:4px'>%s %s</h3>"
                         % (xml_escape(tr("whatsnew_version")),
                            xml_escape(version)))
            parts.append("<ul style='margin-top:0'>")
            parts.extend("<li style='margin-bottom:6px'>%s</li>"
                         % xml_escape(line) for line in lines)
            parts.append("</ul>")
        return "".join(parts)

    def keep_showing(self):
        return self.again_chk.isChecked()


class FirstRunDialog(QDialog):
    """The one thing a brand-new installation is told: there are keys.

    A docker teaches itself by being looked at, and the one thing in it
    that cannot be seen is what answers to the keyboard. So a fresh
    installation gets three lines and a way to the list, exactly once.

    Short on purpose. The moment of the first start is also the moment
    of the least patience, and anything longer turns into a tutorial,
    which is read by nobody and resented by everybody.
    """

    def __init__(self, parent, tr, key_text):
        super().__init__(parent)
        self.setWindowTitle(tr("welcome_title"))
        self._wants_keys = False
        lay = QVBoxLayout(self)
        body = QLabel(tr("welcome_body").format(key=key_text), self)
        body.setWordWrap(True)
        body.setMinimumWidth(380)
        lay.addWidget(body)
        buttons = QDialogButtonBox(self)
        keys_btn = buttons.addButton(tr("welcome_keys"),
                                     QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(tr("welcome_ok"),
                          QDialogButtonBox.ButtonRole.AcceptRole)
        keys_btn.clicked.connect(self._take_me_there)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)

    def _take_me_there(self):
        self._wants_keys = True
        self.accept()

    def wants_keys(self):
        """Did they ask to be shown the whole list?"""
        return self._wants_keys


def native_key_text(combo):
    """A binding spelled the way this keyboard's owner reads it.

    Matching stays on Qt's portable spelling ("Ctrl+Space") because that is
    what the watcher builds and what the settings store; only what the list
    shows is localized, so a German Windows says "Strg+Leertaste".
    """
    try:
        seq = QKeySequence(combo)
        text = seq.toString(QKeySequence.SequenceFormat.NativeText)
        return text or combo
    except Exception:                               # noqa: BLE001
        return combo


class KeyChordEdit(QLineEdit):
    """Records one key combination, the way a "press your shortcut" field does.

    QKeySequenceEdit would be the obvious widget and can only express what Qt
    calls a shortcut: modifiers plus one key. A binding here may name ordinary
    keys held together ("A+B"), which no key event reports as such, so the
    field watches presses and releases itself and spells out what is down.

    Nothing has to be confirmed: the combination grows while keys go down and
    is handed over when the last one comes back up - exactly the gesture being
    recorded. Esc cancels and puts back whatever was bound before; it is the
    one key that cannot be recorded, which also keeps clicking into the field
    by accident from being a trap.
    """

    chordRecorded = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self._combo = ""
        self._before = ""           # what Esc goes back to
        self._held = []             # in press order: that is part of the key
        self._recording = False

    # -- what the field holds --------------------------------------------
    def combo(self):
        return self._combo

    def set_combo(self, key):
        """Show a stored binding. Does not emit - this is not a recording."""
        self._combo = str(key or "").strip()
        self._recording = False
        self._held = []
        self._render()

    def is_recording(self):
        return self._recording

    def _render(self):
        # Localized for reading only: `combo()` keeps Qt's portable spelling,
        # which is what is matched and what is stored.
        shown = native_key_text(self._combo) if self._combo else ""
        self.setText((shown + " \u2026") if self._recording else shown)

    # -- recording -------------------------------------------------------
    def event(self, ev):
        # Qt asks the focus widget first whether a key is a shortcut. Claiming
        # it is what keeps Krita's own actions (and TypeR's own bindings) from
        # taking the keys being recorded; QKeySequenceEdit does the same.
        if ev.type() == QEvent.Type.ShortcutOverride:
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        if ev.key() in MODIFIER_KEYS:
            return                  # half a press, wait for the rest of it
        if ev.key() == Qt.Key.Key_Escape:
            self._cancel()
            ev.accept()
            return
        if ev.isAutoRepeat():
            return                  # a held key, not another one
        if not self._recording:
            self._before = self._combo
            self._held = []
            self._recording = True
        if ev.key() not in self._held:
            self._held.append(ev.key())
        combo = combo_string(ev, self._held)
        if combo:
            self._combo = combo     # grows as more keys go down, never shrinks
            self._render()
        ev.accept()

    def keyReleaseEvent(self, ev):
        if not ev.isAutoRepeat():
            self._held = [k for k in self._held if k != ev.key()]
            if self._recording and not self._held:
                self._finish()      # the last key is up: that was the gesture
        ev.accept()

    def focusOutEvent(self, ev):
        self._finish()
        super().focusOutEvent(ev)

    def _finish(self):
        """Hand the recorded combination over, once."""
        if not self._recording:
            return
        self._recording = False
        self._held = []
        self._render()
        self.chordRecorded.emit()

    def _cancel(self):
        """Esc: put back what was there, or just leave if nothing was being
        recorded."""
        if self._recording:
            self._recording = False
            self._held = []
            self._combo = self._before
            self._render()
        self.clearFocus()

# widgets where an unmodified key is someone typing, not a shortcut
TYPING_WIDGETS = (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox)


def in_key_recorder(widget):
    """True when the focus sits inside a keybind field.

    Walked upwards rather than compared: getting it wrong makes re-binding an
    already-bound key impossible, because the hook would swallow the very key
    press the field is waiting to record.
    """
    while widget is not None:
        if isinstance(widget, KeyChordEdit):
            return True
        widget = widget.parentWidget()
    return False


class PresetKeyHook(QObject):
    """Watches every key in Krita for one of the docker's preset keybinds.

    Its own object rather than a branch in the docker's event filter: this is
    called for *every* event Krita sends, so the path for the ones it does not
    care about has to be one type comparison and out.
    """

    def __init__(self, docker):
        super().__init__(docker)          # dies with the docker, filter and all
        self._docker = docker

    #: The event types a combination is built from. Releases matter as much as
    #: presses here, and a window going inactive is how a key that was down
    #: during an Alt-Tab stops counting as held.
    WATCHED = frozenset((QEvent.Type.KeyPress, QEvent.Type.KeyRelease,
                         QEvent.Type.ShortcutOverride,
                         QEvent.Type.WindowDeactivate))

    def eventFilter(self, obj, ev):
        try:
            et = ev.type()
            if et not in self.WATCHED:
                return False
            return self._docker.handle_preset_key(ev, et)
        except Exception:                 # never let a bug here eat typing
            return False


# The wheel-safe controls live in nowheel.py so the panel modules can use
# them too - they cannot import them from here, because this module imports
# them. The names stay, so every use below is unchanged.
from .nowheel import NoScrollComboBox, NoScrollSpinBox     # noqa: E402,F401
from .nowheel import NoScrollSlider                        # noqa: E402,F401


class ScriptLineDelegate(QStyledItemDelegate):
    """Editor for a line of the script, with Enter meaning "next line".

    Qt's own handling of Return is to commit and close the editor, which is
    right for a table of values and wrong for writing: nothing comes of the
    key and the next line has to be asked for with a button. The key is
    taken here before the base class sees it, so it commits AND says that a
    new line is wanted.
    """

    enterPressed = pyqtSignal()

    #: where the line itself lives. Not the edit role: a list item stores
    #: that in the same slot as what it displays, and the row displays the
    #: line number and the bubble as well as the line.
    TEXT_ROLE = Qt.ItemDataRole.UserRole + 1

    def setEditorData(self, editor, index):
        editor.setText(index.data(self.TEXT_ROLE) or "")

    def setModelData(self, editor, model, index):
        model.setData(index, editor.text(), self.TEXT_ROLE)

    def eventFilter(self, editor, ev):
        if (ev.type() == QEvent.Type.KeyPress
                and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not (ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)):
            self.commitData.emit(editor)
            self.closeEditor.emit(editor)
            self.enterPressed.emit()
            return True
        return super(ScriptLineDelegate, self).eventFilter(editor, ev)


class ScriptTabBar(QTabBar):
    """Tab bar for the loaded scripts. Adds browser-style middle-click-to-close
    on top of the normal close button."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            idx = self.tabAt(event.pos())
            if idx >= 0:
                self.tabCloseRequested.emit(idx)
                return
        super().mousePressEvent(event)


class OldDocError(Exception):
    """Old binary format (.doc/.xls) that cannot be read directly."""

    def __init__(self, fmt=".doc"):
        super().__init__(fmt)
        self.fmt = fmt


# ---------------------------------------------------------------------------
# User-interface translations
# ---------------------------------------------------------------------------

LANG = {
    "en": {
        "report_btn": "Report a problem\u2026",
        "report_tip": ("Gathers the version, Krita, Qt and the settings in "
                       "play, shows them, and lets you copy them or open "
                       "an issue. Nothing is sent on its own."),
        "title": "TypeR for Krita",
        "language": "Language:",
        "load_btn": "Load script (.docx / .odt / .txt / .pdf / .gdoc)",
        "new_script_btn": "+ New",
        "new_script_tip": ("Start an empty script and write the translation "
                           "here, instead of preparing it in a document "
                           "first. Double-click the tab to name it."),
        "st_new_script": "Empty script. Type the translation, one line per "
                         "bubble, then Analyze.",
        "tbl_edit": "Edit line (F2)",
        "tbl_insert_above": "Insert line above",
        "tbl_insert_below": "Insert line below",
        "tbl_delete": "Delete line",
        "tbl_up": "Move up",
        "tbl_down": "Move down",
        "tbl_page_break": "Page starts here",
        "tbl_page_clear": "No page break here",
        "tbl_page_tip": "Page {p}",
        "st_line_edited": "Line {n} changed.",
        "st_line_deleted": "Line {n} deleted.",
        "st_page_break": "Page {p} starts at line {n}.",
        "st_page_cleared": "Page break at line {n} removed.",
        "hand_edited": "edited here \u2014 Analyze re-reads the text above "
                       "and drops these changes",
        "analyze_lose_q": ("The lines were edited here. Analyzing re-reads "
                           "the text above and drops those changes. "
                           "Continue?"),
        "panel_keys": "Hotkeys",
        "panel_credits": "Credits",
        "keys_rebind_tip": ("Click and press the combination you want. Esc "
                            "puts the old one back."),
        "keys_reset": "TypeR\u2019s own keys are back to how they ship.",
        "keys_reset_btn": "Default keys",
        "keys_bound": "{key} is bound.",
        "keys_taken": "{key} already belongs to \u201c{what}\u201d ({where}).",
        "bp_cull": "Weak ones out",
        "bp_cull_tip": ("Throw out every find the detector was less sure "
                        "about than this. They are drawn with a dashed "
                        "border. One balloon too many shifts every line "
                        "after it, so the count is worth a look before a "
                        "run: measured on a finished chapter, a run that "
                        "takes every find pairs 22 %% of the lines with the "
                        "right balloon, and the sequence is not what is "
                        "wrong with it."),
        "st_bp_culled": "{n} weak find(s) out, {left} left.",
        "st_bp_cull_none": "Nothing below {pct} %% - all {left} stay.",
        "bp_panel_auto": "Order by panels",
        "bp_panel_auto_tip": ("After a detection, put the balloons in panel "
                              "order instead of plain reading order - 92 %% "
                              "of them land in the sequence the letterer "
                              "used, against 80 %% without. It costs about "
                              "50 seconds a page, because the panel model is "
                              "loaded afresh for every call and Krita waits "
                              "for it. Off by default for that reason, and "
                              "without the model installed it does nothing."),
        "st_bp_panel_order": "Ordered by {n} panel(s).",
        "keys_taken_title": "That key is taken",
        "keys_taken_ask": ("{key} already belongs to \u201c{what}\u201d "
                           "({where}).\n\nGive it to this one instead? "
                           "The other one is left without a key."),
        "keys_freed": ("{key} taken from \u201c{what}\u201d \u2013 it has "
                       "no key now."),
        "keys_search_ph": "Search a key, a character or a preset\u2026",
        "keys_found": "{n} of {total} keys match.",
        "keys_free": "Nothing is bound to that \u2014 it is free.",
        "keys_col_key": "Key",
        "keys_col_what": "What it does",
        "keys_col_where": "Where",
        "keys_builtin": "TypeR",
        "keys_none": "No preset keys bound yet.",
        "keys_hint": ("Everything TypeR listens for, including the preset "
                      "keys you bound yourself. Preset keys belong to their "
                      "manga, so the same key can mean something else in the "
                      "next series."),
        "cr_col_feature": "Feature",
        "cr_col_idea": "Idea",
        "cr_col_code": "Written by",
        "cr_note": ("Whose idea it was first, and who wrote it. A good part "
                    "of this plugin rebuilds somebody else\u2019s idea; the "
                    "code is written from scratch."),
        "typer_credit_sakushi": ("TypeR for Photoshop \u2014 the tool several "
                                 "of these were rebuilt from"),
        "typer_credit_giongo": ("the Giongo manga SFX tool "
                                "(tools.oyasumi-gamedev.com)"),
        "typer_credit_ksr": ("suggested writing the script inside the "
                             "program"),
        "cr_textshapr": "TextShapR \u2014 line-break proposals",
        "cr_outline": "Fitting the text to the bubble\u2019s outline",
        "cr_batch": "Batch tab \u2014 a whole page in one run",
        "cr_giongo": "Giongo \u2014 drawn SFX lettering",
        "cr_script_edit": "Writing and editing the script in the program",
        "cr_fonts": ("Fonts tab \u2014 favourites, previews, bundles, "
                     "properties"),
        "cr_font_search": "Ctrl+Space font search",
        "cr_keys_list": "This list of hotkeys",
        "cr_credits": "These credits",
        "cr_sfx": "SFX \u2014 strategies, rule search, SFX tab",
        "cr_presets": "Presets per manga and character, with keys",
        "cr_scripts": "Scripts from PDF, Google Docs and Word",
        "cr_colour": "Colouring single words and whole lines",
        "cr_patterns": "Patterns from a crop",
        "cr_bubblr": "BubblR \u2014 finding the bubbles",
        "cr_swap": "Swap \u2014 the typesetting onto the cleans",
        "cr_vertical": "Vertical text (tategaki)",
        "cr_balloons": "Balloon shapes and balloon tools",
        "cr_texttypes": "Text types and main characters",
        "cr_lab": "TypeR Lab \u2014 the layout experiment",
        "fav_preview_chk": "Preview",
        "fav_preview_tip": ("Draw every row in its own font. Switch it off "
                            "if the list feels slow, or if the names read "
                            "better plain."),
        "key_outline_toggle": "Outline on / off",
        "key_outline_wider": "Outline wider",
        "key_outline_narrower": "Outline narrower",
        "key_outline2_toggle": "2nd outline on / off",
        "key_outline2_wider": "2nd outline wider",
        "key_outline2_narrower": "2nd outline narrower",
        "key_text_color": "Pick the text color",
        "key_batch_window": "Fill the page (batch window)",
        "st_outline_on": "Outline on.",
        "st_outline_off": "Outline off.",
        "st_outline_w": "Outline: {px} px",
        "st_outline2_off": "2nd outline off.",
        "st_outline2_w": "2nd outline: {px} px",
        "fav_tab_search": "Search",
        "fav_tab_presets": "Presets",
        "fav_preset_key": "Hotkey: {key}",
        "fav_preset_nokey": "No hotkey for this one.",
        "fav_ctx_add": "\u2605 Add to favourites",
        "fav_ctx_remove": "Take out of favourites",
        "fav_tab_fonts": "Fonts",
        "key_font_search": "Find a font",
        "key_font_search_tip": ("Ctrl+Space anywhere in Krita: type a few "
                                "letters and the font is on the text. "
                                "Favourites first."),
        "st_font_picked": "Font: {name}",
        "st_no_fonts": "No fonts found.",
        "script_label": "Script (load a file or paste directly):",
        "editor_ph": "Paste the script here, or load a file above …",
        "skip_empty": "Skip empty lines",
        "analyze_btn": "Analyze · pair JP↔EN",
        "add_line_btn": "+ Add line",
        "add_line_dlg": "Add line",
        "add_line_prompt": "New line (translation text):",
        "save_script_btn": "Save to file",
        "save_script_dlg": "Save script",
        "save_script_confirm": "Overwrite the script file \"{name}\" with the current text?",
        "st_line_added": "Line added to the script.",
        "st_script_saved": "Script saved to {name}.",
        "st_save_script_fail": "Could not save the script: {err}",
        "align_label": "Japanese  ↔  Translation   (click to select a line)",
        "col_source": "Japanese (source)",
        "col_translation": "Translation",
        "prev": "◀ Back",
        "next": "Next ▶",
        "page_jump": "Jump to page:",
        "page_item": "Page {label}",
        "page_status": "Page {cur} / {n}",
        "page_status_intro": "before first page",
        "view_toggle": "⚙ Layout & sizes",
        "view_hint": "Show, resize or hide parts of this panel:",
        "view_preview": "Preview",
        "view_editor": "Script box",
        "view_table": "JP/EN table",
        "view_fonts": "Font list",
        "view_reset": "Reset layout",
        "font": "Font:",
        "font_search_ph": "Search font … (type to filter)",
        # --- text types ---
        "panel_text_type": "Text type",
        "text_type_label": "Kind of text:",
        "tt_apply": "Apply text type",
        "tt_none": "—",
        "tt_missing_font": "Wants “{font}” — not installed, using a stand-in.",
        "st_tt_pick": "Pick a kind of text first.",
        "st_tt_applied": "Text type “{name}” applied.",
        "panel_balloon": "Balloon",
        "balloon_tail": "Tail",
        "balloon_tail_tip": "Draw a tail hanging off the balloon. Move it to the speaker's mouth afterwards — TypeR can't know where that is.",
        "balloon_insert": "Insert balloon",
        "balloon_insert_tip": "Draw the balloon into the armed BubblR bubble, or into the selection. It becomes its own layer, so insert the balloon first and the text after it.",
        "balloon_hint": "The shape for: {kind}",
        "balloon_oval": "Oval (speech)",
        "balloon_cloud": "Cloud (thought)",
        "balloon_burst": "Burst (shout)",
        "balloon_radio": "Spiky (radio / phone)",
        "balloon_dashed": "Dashed (whisper)",
        "balloon_robot": "Cut corners (robot)",
        "balloon_wavy": "Wavy (weak voice)",
        "balloon_rough": "Rough (monster)",
        "st_balloon_no_box": "Select the area for the balloon first (or detect bubbles with BubblR).",
        "st_balloon_inserted": "Balloon “{shape}” inserted.",
        "st_balloon_fail": "Could not create the balloon layer: {exc}",
        "tt_dialogue": "Dialogue",
        "tt_emphasis": "Emphasis (bold-italic)",
        "tt_thought": "Thought",
        "tt_whisper": "Whisper",
        "tt_shout": "Shout / burst",
        "tt_weak": "Weak voice",
        "tt_radio": "Radio / phone / TV",
        "tt_robot": "Robot",
        "tt_telepathy": "Telepathy",
        "tt_monster": "Monster",
        "tt_song": "Song ♪",
        "tt_foreign": "Foreign language <>",
        "tt_distress": "Dying / unconscious",
        "tt_narration": "Narration / caption",
        "tt_monologue": "Inner monologue",
        "tt_offpanel": "Off-panel",
        "tt_aside": "Aside / handwritten",
        "tt_sfx": "SFX / sound word",
        "tt_signage": "Sign / label",
        "tt_display": "Title / display",
        "tt_tn": "Translator's note",
        "comic": "Comic lettering",
        "comic_tip": ("Comic-lettering grammar: keeps the double dash --\n"
                      "(comics do not use em dashes), an ellipsis is exactly\n"
                      "three dots and hugs the words, and a shouted question\n"
                      "is ?! with the question mark first."),
        "crossbar": "Crossbar-I",
        "crossbar_tip": ("Only the pronoun \u201cI\u201d and acronyms keep the barred I;\n"
                         "every other capital I is lowered so a comic font\n"
                         "renders the plain stroke. Needs a real comic font \u2014\n"
                         "with an ordinary font this looks like a typo."),
        "panel_google": "Google account (for .gdoc)",
        "g_client_label": "OAuth client ID (Desktop app):",
        "g_client_ph": "123-abc.apps.googleusercontent.com",
        "g_sign_in": "Sign in \u2026",
        "g_sign_out": "Sign out",
        "g_state_in": "Signed in.",
        "g_state_out": "Not signed in.",
        "g_hint": ("TypeR ships no Google credentials on purpose \u2014 this repository "
                   "is public. Create your own Cloud project, add an OAuth client of "
                   "type \u201cDesktop app\u201d and paste its ID here. Set the project to "
                   "\u201cIn production\u201d, otherwise Google drops the sign-in every 7 days."),
        "st_g_no_client": "Set your OAuth client ID in Setup first.",
        "st_g_not_signed_in": "Not signed in to Google yet (Setup \u2192 Google account).",
        "st_g_wait": "Finish the sign-in in your browser \u2026",
        "st_g_ok": "Signed in to Google.",
        "st_g_out": "Signed out.",
        "st_g_loading": "Fetching the document from Google \u2026",
        "st_g_loaded": "Loaded {name}: {n} lines, {c} comments.",
        "g_ask_id_title": "Google Doc",
        "g_ask_id_prompt": ("TypeR could not read this .gdoc \u2014 Google Drive no "
                            "longer lets any program\nread these shortcut files, and "
                            "it is not in Drive's local index either.\n\nOpen the "
                            "document in your browser and paste its link here:"),
        "st_g_bad_link": "That is not a Google Docs link.",
        "g_image_label": "Or: comments on a Drive image as the script",
        "g_image_ph": "paste the image's Drive share link",
        "g_image_btn": "Load image comments",
        "img_tab_label": "Image comments",
        "st_img_no_id": "Paste a Google Drive image link (or its file id) first.",
        "st_img_none": "That image has no comments (or none you can see).",
        "st_img_loaded": "Loaded {c} image comment(s) as a script.",
        "g_export_title": "Google Doc",
        "g_export_msg": ("A .gdoc is only a shortcut to Google Drive \u2014 the text lives "
                         "online.\n\nYour browser is already signed in, so it can export "
                         "the document without any setup. TypeR watches for the "
                         "download and loads it \u2014 comments included.\n\n(Signing in "
                         "under Setup \u2192 Google account skips this step.)"),
        "g_export_open": "Open export in browser",
        "st_g_waiting_dl": "Waiting for the download \u2026 save it and TypeR picks it up.",
        "st_g_dl_timeout": ("No download spotted. Open the saved .docx with "
                            "\u201cLoad script\u201d \u2014 it has the comments in it."),
        "g_export_cancel": "Cancel",
        "panel_comments": "Comments",
        "cm_line_n": "line {n}",
        "cm_lines_n": "lines {a}\u2013{b}",
        "st_loaded_c": "Loaded {name}: {n} lines, {c} comments.",
        "panel_tt_fonts": "Fonts per text type",
        "ttf_open": "Choose fonts \u2026",
        "ttf_hint": ("Which font each kind of text uses. The defaults are the comic "
                     "faces the convention asks for \u2014 those are licensed, so if "
                     "one is not installed a stand-in is used until you pick your own."),
        "ttf_title": "Fonts per text type",
        "ttf_intro": ("Pick the font for each kind of text. Anything you do not set "
                      "keeps the catalogue default, which falls back to a font you "
                      "actually have installed."),
        "ttf_choose": "Choose \u2026",
        "ttf_reset_one": "Reset",
        "ttf_reset_one_tip": "Back to the default for this text type",
        "ttf_reset_all": "Reset all",
        "ttf_close": "Close",
        "ttf_default": "{font}  (default)",
        "ttf_pick_for": "Font for \u201c{name}\u201d",
        "ttf_add": "Add text type \u2026",
        "ttf_add_tip": "Create your own text type with a name and a font.",
        "ttf_add_name": "Name of the new text type:",
        "ttf_add_style_q": ("Give the new type the current style (font + size + "
                            "colours + effects), or the neutral default?"),
        "ttf_add_current": "Use current style",
        "ttf_add_default": "Default + pick font",
        "ttf_remove": "Remove",
        "ttf_remove_tip": "Delete this custom text type",
        "style": "Style:",
        "bold": "Bold",
        "italic": "Italic",
        "underline": "Underline",
        "ligatures": "Ligatures",
        "ligatures_tip": ("Keep OpenType ligatures. Turn OFF so pairs like "
                          "“fi”/“fl” don’t fuse in "
                          "hand-lettered fonts."),
        "align": "Alignment:",
        "align_left": "Left",
        "align_center": "Center",
        "align_right": "Right",
        "valign_label": "Vertical:",
        "valign_top": "Top",
        "valign_middle": "Middle",
        "valign_bottom": "Bottom",
        "active_ph": "Active line — edit the wording; press Enter for a manual line break.",
        "preview_label": "Live preview (font + settings):",
        "preview_empty": "Preview — the active line will appear here.",
        "preview_refresh_tip": "Refresh the live preview",
        "reset_btn": "Reset progress",
        "st_progress_reset": "Progress reset.",
        "case_label": "Case:",
        "case_none": "Normal",
        "case_upper": "UPPERCASE",
        "case_lower": "lowercase",
        "bold_sel": "Bold selection",
        "bold_sel_tip": "Make the selected words bold (wraps them in **…**). Select text first, then click. Click again on the same selection to remove bold.",
        "st_bold_no_sel": "Select some text in the active line first.",
        # --- colouring single words inside a line ---
        "wc_black": "Black",
        "wc_blue": "Blue",
        "wc_brown": "Brown",
        "wc_btn": "Colour",
        "wc_btn_tip": ("Give the selected words their own colour - or the "
                       "whole line, when nothing is selected. The button "
                       "applies the colour shown; the arrow opens the list. "
                       "Written into the line as {#e03030|word}, so it "
                       "survives being saved and edited."),
        "st_color_line": "Whole line coloured.",
        "st_color_sel": "Selection coloured.",
        "st_color_empty": "There is nothing on this line to colour.",
        "wc_clear": "Remove colour",
        "wc_custom": "Pick a colour…",
        "wc_cyan": "Cyan",
        "wc_green": "Green",
        "wc_grey": "Grey",
        "wc_magenta": "Magenta",
        "wc_orange": "Orange",
        "wc_pink": "Pink",
        "wc_purple": "Purple",
        "wc_red": "Red",
        "wc_white": "White",
        "wc_yellow": "Yellow",
        "tidy": "Smart punctuation",
        "tidy_tip": "Turn straight quotes into curly ones, ... into …, -- into —.",
        "round": "Round bubble (fit ellipse)",
        "round_tip": "Fit the text into the ellipse inside the selection so it doesn't overflow a round balloon. Only with auto-fit.",
        "vertical": "Vertical text (tategaki)",
        "vertical_tip": "Set the text in columns running top to bottom, right to left – for narrow bubbles and signs. Alignment places the block of columns, vertical alignment the text inside each column.",
        "shadow": "Shadow",
        "shadow_color_btn": "Shadow color …",
        "shadow_off": "Offset X / Y (px):",
        "shadow_tip": "Drop shadow drawn as an offset copy behind the text.",
        "preset": "Preset:",
        "preset_none": "(none)",
        "panel_preset_trash": "Recently deleted",
        "trash_title": "Recently deleted",
        "trash_hint": ("Presets that left the list \u2014 deleted, or overwritten by an "
                       "import. Pick one and put it back. The last %d are kept; "
                       "for anything older there is the export."),
        "trash_empty": "Nothing has been deleted.",
        "trash_restore": "Put back",
        "trash_clear": "Empty the list",
        "trash_clear_ask": ("Forget all {n} deleted presets? They cannot be "
                            "put back afterwards."),
        "trash_exists": ("There is already a preset called \u2018{name}\u2019 there. "
                         "Overwrite it with the deleted one?"),
        "st_trash_restored": "Preset \u2018{name}\u2019 is back.",
        "st_trash_fail": "That one could not be put back.",
        "preset_del_ask": ("Delete the preset \u2018{name}\u2019 of \u2018{char}\u2019?\n\n"
                           "It goes to \u201cRecently deleted\u201d in Setup, so you "
                           "can put it back."),
        "preset_save": "Save …",
        "preset_del": "Delete",
        "preset_import": "Import …",
        "preset_export": "Export …",
        "preset_name_dlg": "Save preset",
        "preset_name_prompt": "Preset name:",
        "preset_file_save": "Export presets",
        "preset_file_open": "Import presets",
        "preset_filter": "TypeR presets (*.json);;All files (*.*)",
        "preset_bundle_filter": "TypeR preset bundle (*.zip)",
        "preset_open_filter": "TypeR presets (*.zip *.json);;Preset bundle (*.zip);;"
                              "JSON (*.json);;All files (*.*)",
        "xlsx_filter": "Excel spreadsheet (*.xlsx)",
        "preset_export_fmt_title": "Export presets",
        "preset_export_fmt_prompt": "Export as:",
        "preset_fmt_bundle": "Presets + fonts (.zip) — installs itself elsewhere",
        "preset_fmt_json": "TypeR presets (JSON) — presets only, no fonts",
        "preset_fmt_xlsx": "Excel spreadsheet (.xlsx) — fonts of this manga",
        "st_preset_exported_bundle": "Exported {n} preset(s) with {fonts} font "
                                     "files ({missing} font(s) not installed "
                                     "here).",
        "st_preset_imported_bundle": "Imported {n} preset(s). Fonts: {inst} "
                                     "installed, {skip} already there, {fail} "
                                     "failed.",
        "font_scan": "Reading the installed fonts once — this can take a "
                     "moment with a large collection…",
        "st_preset_exported_xlsx": "Exported {n} fonts to an Excel table.",
        "xls_sheet_presets": "Fonts",
        "xls_default_char": "(default)",
        "col_character": "Character",
        "col_font": "Font",
        "col_purpose": "Used for",
        "st_preset_saved": "Preset ‘{name}’ saved.",
        "st_preset_applied": "Preset ‘{name}’ applied.",
        "st_preset_deleted": "Preset ‘{name}’ deleted.",
        "preset_key": "Keybind:",
        "preset_key_ph": "click, then hold the keys",
        "preset_key_tip": ("Press a key combination to switch to this "
                           "character + style from anywhere in Krita — no "
                           "need to walk the dropdowns when the speaker "
                           "changes.\n\nClick the field and hold the "
                           "keys down together, the way you would press "
                           "Ctrl+C; letting go records it. Ordinary letters "
                           "work too, so A+B means hold A and press B — and "
                           "the order counts, so B+A is a different keybind. "
                           "Esc puts back what was there.\n\nA for Akarie and "
                           "A+B for Akarie bold can both be bound: holding A "
                           "applies Akarie at once, and adding B while it is "
                           "still down switches to the bold one.\n\n"
                           "Keybinds belong to this manga, so "
                           "the same keys are free again in the next series. "
                           "One key per style, one style per key.\n\nA bare "
                           "letter takes that key away from Krita’s own tool "
                           "shortcut while this manga is selected; a modifier "
                           "(Ctrl+Alt+1 …) never collides."),
        "preset_key_clear_tip": "Remove this keybind",
        "st_key_set": "{key} now switches to ‘{name}’.",
        "st_key_moved": "{key} switches to ‘{name}’ now (it was on "
                        "‘{old}’).",
        "st_key_cleared": "Keybind for ‘{name}’ removed.",
        "st_key_applied": "{char} — ‘{name}’.",
        "st_key_gone": "‘{name}’ no longer exists; its keybind was removed.",
        "st_preset_none": "No preset selected.",
        "st_preset_name_empty": "Please enter a name.",
        "st_preset_exported": "Exported {n} preset(s).",
        "st_preset_imported": "Imported {n} preset(s).",
        "st_preset_import_fail": "Could not read the preset file.",
        "preset_import_excel": "Import fonts from Excel …",
        "preset_excel_open": "Open a font guide (.xlsx)",
        "preset_excel_filter": "Excel font guide (*.xlsx *.xlsm);;All files (*.*)",
        "st_preset_excel_no_header": "No 'Character' column found in the sheet.",
        "st_preset_excel_empty": "No fonts found in the sheet.",
        "st_preset_excel_imported": "Imported {n} font preset(s) for {c} character(s) into ‘{manga}’.",
        "group": "Manga:",
        "group_new": "New manga …",
        "group_del": "Delete manga",
        "group_default": "Manga 1",
        "group_new_dlg": "New manga",
        "group_name_prompt": "Manga name:",
        "char": "Character:",
        "char_new": "New character …",
        "char_del": "Delete character",
        "char_default": "Character 1",
        "auto_char": "Auto-pick character from “Name:”",
        "auto_char_tip": ("If a line starts with a speaker name like “Sakamoto: …” "
                          "and that name matches one of your characters, switch to "
                          "that character (and apply its first style preset). The "
                          "name is also removed from the inserted text."),
        "st_auto_char": "Auto-character: switched to ‘{name}’.",
        "auto_manga": "Auto-pick manga from the script",
        "auto_manga_tip": ("When loading a script, detect the manga from its file "
                           "name, a “Title:”/“Manga:” header or the first lines, and "
                           "switch to that saved manga automatically (if it matches "
                           "one). The character's default style preset is then "
                           "selected as well."),
        "st_auto_manga": "Auto-manga: switched to ‘{name}’.",
        "char_new_dlg": "New character",
        "char_name_prompt": "Character name:",
        "style_label": "Style preset:",
        "st_preset_saved_in": "Preset ‘{name}’ saved for ‘{char}’.",
        "st_group_saved": "Manga ‘{name}’ created.",
        "st_group_deleted": "Manga ‘{name}’ deleted.",
        "st_group_none": "No manga selected.",
        "st_group_name_empty": "Please enter a manga name.",
        "st_char_saved": "Character ‘{name}’ created.",
        "st_char_deleted": "Character ‘{name}’ deleted.",
        "st_char_none": "No character selected.",
        "st_char_name_empty": "Please enter a character name.",
        "size_max": "Max. size (px):",
        "size_fixed": "Size (px):",
        "size_tip": "With auto-fit on: the largest allowed size.\nOtherwise: a fixed size.",
        "color_btn": "Color …",
        "padding": "Inner padding (%):",
        "padding_v": "top/bottom (%):",
        "padding_v_tip": ("How much air above and below. Far more than at the sides: measured on 222 finished balloons, 4.0 % of the page width at the sides and 7.5 % above and below - and the usual guidance says the same (30 px / 60 px in a round balloon)."),
        "padding_tip": "Space between the text and the edge of the selection.",
        "spacing": "Line spacing (%):",
        "outline": "Outline",
        "outline_tip": "Outlines the text – e.g. a white outline so black text stays readable on a dark background.",
        "outline_color_btn": "Outline color …",
        "outline_width": "Width (px):",
        "outline2_color_btn": "2nd outline …",
        "outline2_width": "2nd width (0=off):",
        "outline2_color_dlg": "Choose 2nd outline color",
        "outline_pattern_label": "Outline pattern (texture fill, rasterized):",
        "outline_pattern_pick": "Choose pattern…",
        "outline_pattern_krita": "Krita pattern…",
        "outline_pattern_bad": "That image could not be loaded.",
        "outline_pattern_none": "No Krita patterns found.",
        "outline_pattern_target_label": "Pattern on:",
        "outline_pattern_t1": "1st outline",
        "outline_pattern_t2": "2nd outline",
        "outline_pattern_tboth": "Both outlines",
        "style_soft": "Soft outline",
        "style_soft_pattern": "Use pattern",
        "style_soft_w": "Width",
        "style_soft_blur": "Blur",
        "pattern_generate": "Generate…",
        "pattern_saved": "Saved…",
        "patlib_title": "Saved patterns",
        # --- a loaded crop offers its tile ---
        "pat_found_done": "Pattern cut down to its tile ({w}x{h}).",
        "pat_found_keep": "Keep the whole image",
        "pat_found_msg": ("This image repeats every {w}x{h} pixels, so one "
                           "tile is enough of it ({src_w}x{src_h} loaded). "
                           "{quality}\n\nUse the single tile? It scales and "
                           "repeats cleanly; the whole crop would be stretched "
                           "as one big image."),
        "pat_found_title": "A repeating pattern",
        "pat_none": ("No repeat found in this image — a crop has to "
                     "show the pattern at least twice."),
        "pat_found_use": "Use the tile",
        "pat_q_good": "The edges line up.",
        "pat_q_rough": "The edges may show a little.",
        "patlib_name": "Pattern name:",
        "patlib_unnamed": "Pattern",
        "patlib_saved": "Saved pattern: {name}",
        "patlib_empty": "No saved patterns yet — make one with “Generate…”.",
        "patlib_delete": "Delete",
        "patlib_tab_krita": "Patterns",
        "patlib_tab_custom": "Custom Pattern",
        "patlib_make_own": "Make your own pattern",
        "patlib_search": "Search",
        "patlib_from_sel": "✥ From the selection",
        "patlib_from_sel_name": "From the selection",
        "patlib_import": "⭳ From a file…",
        "patlib_nothing": "No pattern chosen",
        "patlib_shape": "{name} ({w} × {h})",
        "patlib_empty_custom": "Nothing of your own yet — build one, import "
                               "one, or cut one out of the selection.",
        "patlib_empty_krita": "Krita has no patterns installed.",
        "patlib_back": "← Back to the patterns",
        "patgen_save": "★ Save to library…",
        "patgen_apply_sel": "▣ Fill the current selection",
        "patgen_gradient": "Gradient / screentone fade (dense → sparse)",
        "patgen_smooth": "Smooth colour",
        "patgen_readout": "Tile {px} px · {ink} % ink",
        "patgen_readout_grad": "Fade · {ink} % ink on average",
        "patgen_size_tip": "How wide one feature is: the dot, the line, the "
                           "checker cell.",
        "patgen_gap_tip": "The empty space after it. Size + gap is how far "
                          "apart two features sit — the number to match when "
                          "you are copying a screentone off a page.",
        "panel_style_fill": "Pattern → selection",
        "fill_pattern_hint": "Pick or make a pattern, then select an area on the "
                             "canvas (e.g. your text) and click “Fill selection”.",
        "fill_pattern_pick": "Choose pattern…",
        "fill_apply_sel": "▣ Fill selection with this pattern",
        "sel_none": "Select an area on the canvas first (e.g. your text).",
        "sel_filled": "Filled the selection with the pattern.",
        "sel_pattern_layer": "Pattern fill",
        "auto": "Auto-fit to selection (size + wrap)",
        "auto_tip": "On: select a speech bubble, pick a font – the text wraps and scales to the largest size that fits.\nOff: fixed size, centered in the image/selection.",
        "hyphenate": "Hyphenate long words",
        "hyphenate_tip": "Split words that are too wide at correct syllable points (with a “-”). Lets the text reach a bigger size in narrow bubbles. Only with auto-fit.",
        "hyph_lang": "Hyphenation language:",
        "hyph_auto": "Auto",
        "hyph_en": "English",
        "hyph_de": "Deutsch",
        "hyph_es": "Español",
        "hyph_fr": "Français",
        "hyph_pt": "Português",
        "hyph_it": "Italiano",
        "insert_btn": "Insert translation  ⏎  (and go to next)",
        "color_dlg": "Choose text color",
        "fill_dlg_title": "Text fill",
        "fill_tab_color": "Color",
        "fill_tab_pattern": "Pattern",
        "fill_tab_gradient": "Gradient",
        "fill_pixels_note": ("A pattern or gradient fill is inserted as "
                             "pixels, not as an editable text layer."),
        "outline_color_dlg": "Choose outline color",
        "file_dlg": "Choose a script file",
        "file_filter": "Scripts (*.docx *.xlsx *.xlsm *.odt *.txt *.md *.pdf *.gdoc);;All files (*.*)",
        # status
        "st_no_doc": "No document is open.",
        "st_empty_line": "The active line is empty.",
        "st_create_fail": "Could not create the text layer: {exc}",
        "st_inserted_min": "Inserted at minimum size ({px}px) – the text is very long for the selection.",
        "st_inserted_fit": "Inserted: {px}px, {n} line(s).",
        "st_inserted": "Line inserted.",
        "st_not_found": "File not found.",
        "st_bad_zip": "The file is damaged or not a valid .docx/.xlsx/.odt.",
        "st_no_content": "No text content was found in the document.",
        "st_old_doc": "The old {fmt} format can't be read directly. Please open it and save as .docx/.xlsx or .txt.",
        "st_read_fail": "Could not read the file: {exc}",
        "st_pdf_notext": ("This PDF has no text in it \u2014 its pages are "
                          "probably scans. Those need OCR first; or load the "
                          "script as .docx / .txt."),
        "st_pdf_encrypted": ("This PDF is password-protected. Save it without "
                             "the password and load that one."),
        "st_pdf_objstm": ("This PDF is packed in a way TypeR cannot unpack. "
                          "Re-save it as PDF 1.4, or export the script as "
                          ".docx."),
        "st_loaded": "Loaded: {name}  ({n} units)",
        "st_already_open": "‘{name}’ is already open – switched to its tab.",
        "tab_untitled": "Untitled",
        "tab_rename_dlg": "Rename tab",
        "st_nothing": "Nothing loaded. Paste a script and click ‘Analyze’.",
        "st_no_font": "No font selected.",
        # main tabs
        "tab_type": "Type",
        "tab_style": "Style",
        "tab_presets": "Presets",
        "tab_setup": "Setup",
        "tab_shapr": "TextShapR",
        "tab_sfx": "SFX",
        "tab_fonts": "Fonts",
        "tab_swap": "Swap",
        "tab_giongo": "Giongo",
        "st_font_applied": "Font applied: {name}",
        "st_font_starred": "★ Added to favourites: {name}",
        "fav_star_current": "☆ Favourite",
        "fav_star_current_tip": "Add the selected font to the Fonts tab's "
                                "favourites.",
        "missing_btn": "Missing fonts",
        "missing_title": "Missing fonts",
        "missing_intro": "Which fonts used by the plugin aren't installed on "
                         "this computer? Pick a group:",
        "missing_fav": "Missing favourite fonts",
        "missing_sfx": "Missing SFX fonts",
        "missing_all": "All missing fonts",
        "missing_back": "← Back",
        "missing_head": "{have} fonts installed on this computer.\n"
                        "{title}: {missing} of {ref} used fonts are missing.",
        "missing_none_line": "None missing — all installed ✓",
        # Setup-tab section headings (group the flat settings list)
        "setup_h_general": "General",
        "setup_h_fonts": "Fonts",
        "setup_h_google": "Google account",
        "close": "Close",
        "preset_actions": "Preset actions (save, delete, import, export)",
        "outline_more": "Outline settings …",
        "shadow_more": "Shadow settings …",
        # TextShapR
        "shaper_btn": "TextShapR …",
        "shaper_btn_tip": ("Pick from several shapes for the current line: the "
                           "same text arranged into different line counts and "
                           "proportions, each auto-fitted to the selection."),
        "shaper_title": "TextShapR",
        "shaper_balanced": "Balanced",
        "shaper_round": "Round",
        "shaper_tall": "Tall",
        "shaper_wide": "Wide",
        "shaper_hyph": "Hyphenation",
        "shaper_dehyph": "De-hyphenate",
        "shaper_dehyph_tip": "Rejoin words the source split across a line (e.g. \"embar- rassing\") before reshaping",
        "shaper_hint": "Click a shape to test it. Shift+number applies and advances.",
        "shaper_break_label": "Edit line breaks:",
        "shaper_break_tip": "One line per line. Edit the breaks (or a word); the preview follows.",
        "shaper_auto": "Auto shape",
        "shaper_auto_tip": "Fit an ellipse when the selection is a round bubble",
        "shaper_live": "Live on canvas",
        "shaper_live_tip": "Insert the picked shape onto the page as you select (replacing)",
        "shaper_best": "\u2605 Best",
        "shaper_best_tip": "Jump to the recommended arrangement (best-scoring shape)",
        "shaper_size": "Auto size",
        "shaper_size_tip": ("Take the size from the bubble instead of from "
                            "\u201cMax size\u201d in the Type tab.\n\n"
                            "It needs a selection that says what the room "
                            "is: an elliptical or freehand marquee on the "
                            "balloon. The size is then the largest one that "
                            "fits the biggest rectangle inside it \u2014 not "
                            "inside its bounding box, whose corners are "
                            "outside the balloon. Measured against 246 "
                            "finished bubbles, that lands at 0.88 of the "
                            "size the letterer chose.\n\n"
                            "A plain rectangle says nothing about where the "
                            "balloon inside it ends: dragged loosely round "
                            "one it gives a size 60 %% too big. So there "
                            "\u201cMax size\u201d stays the cap, as before "
                            "\u2014 and so it does when this is off."),
        "shaper_size_rect": "Max",
        "shaper_match": "Match size",
        "shaper_match_tip": "Cap the size at the last inserted bubble, for a uniform page",
        "shaper_apply": "Apply",
        "shaper_apply_next": "Apply + next",
        "shaper_empty": ("No arrangements to show. Pick a font and make sure "
                         "the active line has text."),
        "shaper_no_doc": "No document open – previews use a default box.",
        # replace previously inserted layers on re-insert
        "update_chk": "Look for a newer version on GitHub",
        "update_chk_tip": ("A Krita plugin has no updater behind it, so "
                           "nothing tells you a newer TypeR exists. With this "
                           "on, the published version is looked up in the "
                           "background \u2014 at most once a day, and nothing is "
                           "sent but the request itself. A failed check stays "
                           "quiet."),
        "st_update_available": "TypeR {version} is out \u2014 get it",
        "update_tip": ("Opens the project page. Download it, run UPDATE.bat "
                       "and restart Krita; the Build value at the bottom "
                       "right tells you it took."),
        "welcome_title": "Welcome to TypeR",
        "welcome_body": ("TypeR listens for keys anywhere in Krita \u2014 "
                         "the canvas included, so you never have to walk "
                         "back to the docker mid-page.<br><br>"
                         "<b>{key}</b> opens the font search: type a few "
                         "letters and the font is on the text.<br><br>"
                         "Your own keys \u2014 one per character or preset, "
                         "so a change of speaker is one press \u2014 are "
                         "under Setup, together with the full list."),
        "welcome_keys": "Show me the keys",
        "welcome_ok": "Start",
        "whatsnew_title": "What's new in TypeR {version}",
        "whatsnew_version": "Version",
        "whatsnew_again": "Tell me after the next update too",
        "whatsnew_chk": "Say what's new after an update",
        "whatsnew_chk_tip": ("A plugin updates by having its files replaced, "
                             "so nothing gets a chance to announce itself. "
                             "With this on, the first Krita start after an "
                             "update lists what changed — once per version."),
        "replace_existing": "Replace previously inserted line",
        "replace_existing_tip": ("Inserting a line again first deletes the "
                                 "layer(s) TypeR created for it earlier – so "
                                 "trying several TextShapR shapes for the same "
                                 "bubble replaces the text instead of stacking "
                                 "copies. Off: every insert adds a new layer."),
        "st_replaced": "Replaced previous layer.",
        # optional character level for presets
        "batch_auto_chk": "Batch picks the size from the balloon",
        "batch_auto_tip": ("A marked balloon carries its own outline, and the size that fits inside it is the size a letterer chose - measured, the median is exactly theirs. Off, a run uses Max size instead."),
        "sfx_merge_chk": "SFX: merge the outlines of overlapping letters",
        "sfx_merge_chk_tip": ("Off (default): where two letters overlap, the "
                              "nearer one's outline cuts into the one behind "
                              "— the look American comics use.\nOn: every "
                              "outline is drawn first and every fill after, "
                              "so the letters become one shape with one "
                              "outline round it.\nThis sets what a new sound "
                              "effect starts with; the Giongo tab's "
                              "“Outlines” dropdown still decides it per word."),
        "presets_by_char": "Organize presets by character",
        "mainchar_btn": "Main characters …",
        "mainchar_hint": "Main characters sit at the top of the character and "
                         "preset dropdowns — handy once a series has more names "
                         "than fit on screen. Right-clicking the character "
                         "dropdown stars one straight away.",
        "mainchar_title": "Main characters",
        "mainchar_intro": "Star the characters you typeset most. They are "
                          "listed first (★) in the character dropdown and, in "
                          "simple mode, their presets head the preset list. "
                          "Nothing else changes — no preset is moved or lost.",
        "mainchar_manga": "Manga:",
        "mainchar_none": "This manga has no characters yet.",
        "mainchar_clear": "None of them",
        "mainchar_ctx_add": "★ Mark as main character",
        "mainchar_ctx_remove": "Remove from main characters",
        "st_mainchar_saved": "{n} main character(s) for “{manga}”.",
        "st_mainchar_on": "“{name}” is now a main character.",
        "st_mainchar_off": "“{name}” is no longer a main character.",
        "presets_by_char_tip": ("On: pick Manga → Character → preset – each "
                                "character can have its own font and style. "
                                "Off: pick Manga → preset – one flat list of "
                                "the manga's text presets (the character level "
                                "is hidden; new presets are stored under the "
                                "manga's default character)."),
        # BubblR tab (automatic bubble detection + per-bubble styles)
        "tab_bubblr": "BubblR",
        "bp_backend_heur": "Heuristic (built-in)",
        "bp_backend_ai": "AI (BubblR-AI)",
        "bp_backend_tip": ("How bubbles/free text are found: the built-in "
                           "heuristic or the learned model in the BubblR "
                           "'ai' folder (run ai\\setup.ps1 once)."),
        "bp_detect": "Detect bubbles",
        "panel_batch_lines": "Script: which lines",
        "bp_lines_hint": "Ticked lines are placed, in this order.",
        "bp_script": "Script:",
        "bp_script_tip": ("Which of the open scripts the lines come from. "
                          "The same scripts as the tabs in the Type tab - "
                          "switching here switches there too."),
        "bp_line_lbl": "Line:",
        "bp_line_ph": "Pick a line to change it, or write a new one with "
                      "+ Line.",
        "bp_line_add": "+ Line",
        "bp_line_add_tip": ("Write a line that is not in the script: it goes "
                            "in after the selected one, on its page, and is "
                            "ticked straight away."),
        "bp_lines_all": "All",
        "bp_lines_all_tip": "Place every line of this page.",
        "bp_lines_none_tip": "Place none of them — then tick the few you want.",
        "bp_lines_none": "None",
        "bp_lines_open": "Only unplaced",
        "bp_lines_open_tip": ("Untick the lines already marked done, so a "
                              "second run over the page only fills what is "
                              "still empty."),
        "bp_lines_count": "{n} of {total} lines \u2192 {boxes} bubbles",
        "bp_lines_left": "{n} chosen line(s) found no bubble.",
        "bp_lines_to": "\u2192 {n}",
        "bp_lines_done": "\u2713",
        "panel_bubblr_batch": "Batch: line per bubble",
        "tab_batch": "Batch",
        "panel_batch_mark": "Mark bubbles",
        "panel_batch_overlay": "Page",
        "enable_batch": "Enable Batch tab",
        "enable_batch_tip": ("Mark the bubbles of a page and fill them all in "
                             "one run. Works on its own \u2014 BubblR does not "
                             "have to be switched on."),
        "batch_add_sel": "From selection",
        "batch_add_sel_tip": ("Turn the selection into bubble boxes. Hold "
                              "Shift while dragging the marquee over one "
                              "balloon after another and every part becomes "
                              "its own box."),
        "batch_edit": "Edit boxes",
        "batch_edit_tip": ("Draw a new box on empty canvas, drag a box to move "
                           "it, drag a corner to resize; right-click removes."),
        "batch_shape": "Toggle shape",
        "batch_shape_tip": ("While active, click a box to force it round <-> "
                            "rectangular. Worth doing for a caption that was "
                            "read as round \u2014 a round box is fitted as an "
                            "ellipse, so the text comes out smaller."),
        "batch_sfxmark": "Mark SFX",
        "batch_sfxmark_tip": ("While active, click a box to switch it between "
                              "speech bubble and SFX (blue). SFX boxes are "
                              "skipped when the lines are assigned."),
        "batch_order": "Set order",
        "batch_order_tip": ("Click the boxes in the order you want them "
                            "numbered \u2014 that order is the order the lines "
                            "are assigned in."),
        "batch_detect": "Detect",
        "batch_detect_tip": ("Let BubblR find the bubbles as a starting point. "
                             "An accelerator, not a requirement: everything "
                             "here works with hand-marked boxes."),
        "batch_clear": "Clear boxes",
        "batch_clear_tip": "Throw away every box and start marking again.",
        "batch_page": "Reload page",
        "batch_page_tip": ("Show the open document in the view above (happens "
                           "automatically when you open this tab)."),
        "batch_mark_hint": ("Mark the bubbles above, then pair a line with "
                            "each of them below."),
        "st_batch_boxes_cleared": "All boxes removed.",
        "bp_batch_assign": "Assign lines",
        "bp_batch_all": "Select all",
        "bp_batch_all_tip": ("Select every row, to give them all the same line "
                             "run, the same font or the same preset at once."),
        "bp_batch_take": "Take current line",
        "bp_batch_take_tip": ("Give the selected bubble(s) the line that is "
                              "current in the Type tab \u2014 and the ones after "
                              "it, when several rows are selected."),
        "bp_batch_pick": "Assign by clicking",
        "bp_batch_pick_tip": ("While active, clicking a line in the Type tab\u2019s "
                              "table gives it to the selected bubble and steps "
                              "to the next one, so a page is paired by clicking "
                              "down the script."),
        "bp_batch_style": "Style per line",
        "bp_batch_style_tip": ("Show a font and a preset column, so a single "
                               "line can look different from the rest \u2014 a "
                               "whisper, a shout, a sign. Empty means the style "
                               "from the Type/Style tabs, exactly as before."),
        "bp_batch_search_ph": "Filter lines\u2026",
        "bp_batch_col_font": "Font",
        "bp_batch_col_preset": "Preset",
        "st_bp_batch_took": "{n} bubble(s) given a line.",
        "st_bp_batch_pick_mode": ("Click the lines in the Type tab \u2014 each one "
                                  "goes to the selected bubble, then the next."),
        "st_bp_batch_pick_done": "Every bubble has a line.",
        "st_bp_batch_styled": "Style stored on {n} row(s).",
        "st_bp_batch_unstyled": "Style removed from {n} row(s).",
        "bp_batch_gap": "Insert gap",
        "bp_batch_ungap": "Remove gap",
        "bp_batch_clear": "Clear",
        "bp_batch_clear_tip": "Forget the pairing; the boxes stay.",
        "bp_batch_page": "This page only",
        "bp_batch_start": "Fill all bubbles",
        "bp_batch_stop": "Stop",
        "bp_batch_stop_tip": ("End the run after the bubble being placed. What is already on the page stays."),
        "bp_batch_review": "Review each",
        "bp_batch_undo": "Undo batch",
        "bp_batch_none": "\u2014",
        "bp_batch_round": "round",
        "bp_batch_rect": "rect",
        "bp_batch_sfx": "SFX",
        "bp_batch_col_bubble": "Bubble",
        "enable_multipage": "Batch across several pages",
        "enable_multipage_tip": ("Adds a Next page button to the batch "
                                 "window: it opens the following file and "
                                 "carries the window over. A page run stays "
                                 "the unit either way - measured on a "
                                 "finished chapter, a run that fills every "
                                 "balloon it is offered puts 22 %% of the "
                                 "lines in the right one, so a chapter done "
                                 "unattended is a chapter to check twice."),
        "bw_next_page": "Next page",
        "bw_next_page_tip": ("Open the following page and start again on it. "
                             "Nothing is saved for you."),
        "st_bw_unsaved": "Save this page first - it has unsaved changes.",
        "st_bw_last_page": "This is the last page in the folder.",
        "st_bw_moved": "Now on {name}.",
        "bp_batch_col_line": "Line",
        "bp_batch_col_text": "Text",
        "bp_batch_col_result": "Run",
        "bp_res_placed": "{px} px",
        "bp_res_odd": "{px} px \u2013 off the page's size",
        "bp_res_nofit": "left out: does not fit",
        "bp_res_nosel": "left out: the box could not be selected",
        "bp_res_failed": "left out: the insert failed",
        "bp_res_tip": ("What the last run did with this balloon. A size far "
                       "from the rest of the page is marked: the median size "
                       "the fitter picks is the one a letterer picks, but "
                       "only about half land within a tenth of it, so the "
                       "outliers are where looking pays."),
        "bp_batch_confirm_title": "Fill bubbles",
        "bp_batch_confirm": ("Place {n} line(s) into their bubbles now? "
                             "Each one gets the shape TextShapR recommends. "
                             "\u201cUndo batch\u201d takes it all back."),
        "bp_batch_assign_tip": ("Pair the lines with the bubbles 1:1 in "
                                "reading order. SFX boxes are passed over "
                                "without using up a line."),
        "bp_batch_gap_tip": ("The selected bubble gets no line and everything "
                             "below moves down one \u2014 the fix when a bubble "
                             "was detected that carries no dialogue."),
        "bp_batch_ungap_tip": "Pull the lines below the selected row back up.",
        "bp_batch_page_tip": ("Draw only from the current page\u2019s lines "
                              "(one image is usually one page). Off: the whole "
                              "script."),
        "bp_batch_start_tip": ("Fill every paired bubble in one run, best "
                               "shape each. Stop interrupts it; what is "
                               "already placed stays."),
        "bp_batch_review_tip": ("Stop at every bubble with the shape cards up "
                                "instead of taking the recommended shape "
                                "unattended. Applying one continues the run."),
        "bp_batch_undo_tip": ("Delete the layers the last batch created "
                              "(only those \u2014 nothing else on the page)."),
        "st_bp_batch_assigned": "{n} line(s) paired with bubbles.",
        "st_bp_batch_mismatch": ("{n} paired \u2014 but there are {lines} line(s) "
                                 "for {boxes} box(es). Correct the table before "
                                 "you fill."),
        "st_bp_batch_cleared": "Pairing cleared.",
        "st_bp_batch_pick_row": "Select a row in the table first.",
        "st_bp_batch_nothing": "No line is paired with a bubble yet.",
        "st_bp_batch_running": "Filling {cur} / {n} \u2026",
        "st_bp_batch_review": "Bubble {cur} / {n}: pick a shape, then Apply.",
        "st_bp_batch_done": "Batch finished: {n} placed, {skipped} skipped.",
        "st_bp_batch_stopped": "Batch stopped: {n} placed, {skipped} skipped.",
        "st_bp_batch_undone": "{n} layer(s) of the last batch removed.",
        "bp_add_sel": "Add bubble from selection",
        "bp_add_sel_tip": ("Turn the selection into bubble boxes. A "
                           "selection made of several parts (hold Shift "
                           "while dragging the marquee over one balloon "
                           "after another) is split into one box per "
                           "part, so a whole page can be marked in one "
                           "go and then filled by the batch."),
        "bp_reset": "Reset order",
        "bp_order": "Set order",
        "bp_order_tip": ("Click the bubbles in the order you want them "
                         "numbered (finish by clicking them all; click the "
                         "button again to cancel)."),
        "bp_sfxmark": "Mark SFX",
        "bp_sfxmark_tip": ("While active, click a box to switch it between "
                           "speech bubble and SFX / free text (blue). Click "
                           "the button again to leave the mode."),
        "bp_shapemark": "Toggle shape",
        "bp_shapemark_tip": ("While active, click a box to force its shape "
                             "round <-> rectangular (overrides the automatic "
                             "shape). Click the button again to leave."),
        "bp_edit": "Edit boxes",
        "bp_edit_tip": ("While active: drag on empty page to draw a new box, "
                        "drag a box to move it, drag a corner to resize. "
                        "Right-click removes. Shortcuts (click the image "
                        "first): E/Q next/prev, S = SFX, R = shape, Del = "
                        "remove."),
        "bp_panelorder": "Panel order",
        "bp_panelorder_tip": ("Detect comic panels (Magi AI) and renumber the "
                              "bubbles panel by panel — fixes wrong order "
                              "across side-by-side panels. First run downloads "
                              "the Magi model."),
        "bp_save_boxes": "Save boxes",
        "bp_save_boxes_tip": ("Save the current boxes to a .json file so you "
                              "can resume labelling this page later."),
        "bp_load_boxes": "Load boxes",
        "bp_load_boxes_tip": "Load boxes from a saved .json file.",
        "bp_model": "Model:",
        "bp_model_tip": ("Which detector weights to use. Auto uses your "
                         "fine-tuned model only if it beat the baseline in "
                         "eval; otherwise the baseline. Kitsumed = stronger "
                         "bubble model with real shape from a mask (bubbles "
                         "only); Hybrid = kitsumed bubbles + your model's SFX. "
                         "Both need the training setup and download on first "
                         "use."),
        "bp_model_auto": "Auto (best)",
        "bp_model_baseline": "Baseline",
        "bp_model_finetuned": "Fine-tuned",
        "bp_model_kitsumed": "kitsumed (bubbles + shape)",
        "bp_model_hybrid": "Hybrid (kitsumed + SFX)",
        "bp_conf": "Bubbles",
        "bp_conf_tip": ("Detection sensitivity: lower = more boxes (more "
                        "recall, more false ones), higher = fewer, surer "
                        "boxes."),
        "bp_sfxconf": "SFX",
        "bp_reset_tip": "Back to the automatic reading order.",
        "bp_chk_text": "Bubbles must contain text",
        "bp_chk_text_tip": ("Heuristic only: accept only white regions with "
                            "text inside (raw pages). Turn off for cleaned "
                            "pages."),
        "bp_chk_sfx": "Also detect free text (SFX)",
        "bp_chk_sfx_tip": ("Find handwritten SFX/mutterings without a bubble "
                           "and add them as blue boxes."),
        "bp_rtl": "Manga (right-to-left)",
        "bp_rtl_tip": ("Reading order: right-to-left for manga, unchecked = "
                       "left-to-right for western comics."),
        "bp_tile": "More accurate (slower)",
        "bp_tile_tip": ("Scan big pages in overlapping tiles so small SFX / "
                        "text are found at full resolution. Turn OFF on a "
                        "weak PC or laptop for a much faster (but coarser) "
                        "detection."),
        "bp_models": "Models…",
        "bp_models_tip": ("Show which detection models are installed and open "
                          "the folder they live in."),
        "bp_models_title": "BubblR models",
        "bp_models_none": ("No AI folder set yet — run a detection once and "
                           "point TypeR at your BubblR ai/ folder."),
        "bp_models_dir": "Models folder:",
        "bp_models_open": "Open folder",
        "bp_models_trainer": ("After training in BubblR Model Trainer the "
                              "weights land in runs\\<name>\\weights\\best.pt. "
                              "Export that to ONNX and copy it in here as "
                              "bubblr-finetuned.onnx to use it as 'finetuned'. "
                              "'auto' only uses it once eval.py promoted it."),
        "bp_overlay_tip": ("Click a box to make it the current bubble; "
                           "Ctrl+click boxes in the desired order to "
                           "renumber; right-click removes a box."),
        "bubble_of": "Bubble {cur} / {n}",
        "bubble_prev_tip": "Previous bubble (redo it — Insert replaces).",
        "bubble_next_tip": "Next bubble.",
        "panel_move_to": "Move to → {tab}",
        "panel_up": "Move up",
        "panel_down": "Move down",
        "panel_detach": "Detach into window",
        "panel_reattach": "Reattach into tab",
        "detach_host_hint": ("Detached TypeR panels appear here. "
                             "Use a panel's ⋮ menu → Reattach to send it back."),
        "panel_presets": "Presets",
        "panel_table": "Japanese / Translation",
        "panel_preview": "Preview",
        "panel_script": "Script",
        "panel_nav": "Navigation",
        "panel_active": "Text field",
        "panel_font": "Font & color",
        "panel_insert": "Insert",
        "panel_style_basic": "Style & alignment",
        "panel_style_size": "Size & fit",
        "panel_style_outline": "Outline",
        "panel_style_shadow": "Shadow",
        "panel_hyphenation": "Hyphenation",
        "panel_bubblr_detect": "Detection",
        "panel_bubblr_overlay": "Bubble preview",
        "panel_setup_general": "General",
        "panel_shapr": "TextShapR",
        "panel_sfx": "SFX Helper",
        "fill_outline": "Outline",
        "fill_outline_tip": ("Rings around the letters, innermost first. "
                             "As many as you like \u2014 each one is another "
                             "copy of the text, so a page full of them is a "
                             "page that takes its time."),
        "fill_outline_add": "+ Another outline",
        "fill_outline_n": "{n}.",
        "fill_outline_drop": "Remove this outline",
        "panel_ai_setup": "Bubble detection",
        "ai_hint": ("Where the balloon detector lives and what it is told. "
                    "It is used by the Batch window's \u201cFind balloons\u201d "
                    "and by the BubblR tab \u2014 the settings are here so they "
                    "can be reached without switching that tab on."),
        "ai_dir_btn": "Choose the AI folder\u2026",
        "ai_dir_missing": ("No AI folder found \u2014 only the built-in "
                           "detector is available."),
        "bp_backend": "Detector:",
        "panel_layout_sizes": "Layout & sizes",
        "exp_section": "Experimental",
        "enable_bubblr": "Enable BubblR (automatic bubble detection)",
        "enable_shapr": "Enable TextShapR",
        "enable_sfx": "Enable SFX tab",
        "enable_fonts": "Enable Fonts tab",
        # --- Swap tab (raws out, cleaned pages in) ---
        "enable_swap": "Enable Swap tab",
        "enable_swap_tip": ("Lift finished typesetting off the raws onto the "
                           "cleaned pages: only the bottom layer of each .kra is "
                           "replaced."),
        "enable_giongo": "Enable Giongo tab",
        "enable_giongo_tip": ("Type a sound effect and get drawn manga SFX "
                              "lettering: auto type, gacha, outlines, shadow."),
        "sw_busy": "Page {i} of {n}…",
        "sw_cancel": "Cancel",
        "sw_choose": "Choose…",
        "sw_clean_folder": "Clean pages:",
        "sw_col_clean": "Clean page",
        "sw_col_status": "What will happen",
        "sw_col_ts": "Typeset page",
        "sw_done": "Done: {ok} transferred, {fail} not.",
        "sw_exists": "skipped, already there",
        "sw_intro": ("Lift finished typesetting off the raws: every .kra "
                           "keeps its text and vector layers, only the bottom "
                           "layer is replaced by the cleaned page."),
        "sw_no_out": "Pick a target folder first.",
        "sw_none": "no clean page",
        "sw_nothing": "Nothing to transfer.",
        "sw_out_folder": "Target folder:",
        "sw_overwrite": "Overwrite files that are already there",
        "sw_png": "Also write a PNG (rendered by Krita)",
        "sw_png_tip": ("Krita opens each finished page in the background and "
                           "exports it. Slower, and the image also goes into the "
                           ".kra as its preview, so the file manager stops "
                           "showing the raw."),
        "sw_ready": "{ok} page(s) ready, {skip} without a clean.",
        "sw_replaced": "replaced ‘{layer}’ with {clean}",
        "sw_replaced_layers": "replaced ‘{layer}’ with {count} layer(s) from {clean}",
        "sw_run": "Transfer",
        "sw_same_folder": ("The target folder may not be the typeset or the "
                           "clean folder."),
        "sw_scale": "Scale the clean to canvas size",
        "sw_scale_tip": ("Off, a clean of a different size is refused so "
                           "nothing is distorted unnoticed. A clean that is "
                           "itself a .kra can never be scaled."),
        "sw_scaled_note": " (scaled)",
        "sw_st_aspect": "proportions do not match ({cw}x{ch} vs {w}x{h})",
        "sw_st_no_clean": "no clean page",
        "sw_st_ok": "OK – replaces ‘{layer}’",
        "sw_st_ok_layers": "OK – replaces ‘{layer}’ with {count} layer(s)",
        "sw_st_scaled": "scales {cw}x{ch} -> {w}x{h}, replaces ‘{layer}’",
        "sw_st_size": "size {cw}x{ch} != {w}x{h} – switch scaling on",
        "sw_st_size_kra": "size {cw}x{ch} != {w}x{h} – a clean .kra cannot be scaled",
        "sw_st_unreadable": "clean image not readable",
        "sw_ts_folder": "Typeset pages (.kra):",
        "enable_balloon": "Enable balloon tools (shape + Insert balloon)",
        "enable_patterns": "Enable pattern fills (experimental)",
        "enable_texttypes": "Enable text types / kinds (experimental)",
        "enable_balloon_tip": "Shows the Balloon panel on the Type tab: the "
                              "shape dropdown, the tail checkbox and “Insert "
                              "balloon”. Off by default — most pages already "
                              "have their balloons drawn.",
        "bp_hint": ("BubblR only marks the bubbles. Type the text on the "
                    "Type tab — Insert fills the current bubble and steps "
                    "to the next; ◀/▶ there redo a bubble."),
        "customize_layout": "Customize layout (rename && reorder tabs)",
        "customize_hint": ("Drag the tabs to reorder them; double-click a tab "
                           "to rename it. Panels can be moved between tabs in "
                           "a later update."),
        "layout_reset": "Reset layout",
        "layout_reset_done": "Layout reset to defaults.",
        "tab_rename_title": "Rename tab",
        "tab_rename_prompt": "Tab name (empty = default):",
        "bp_place_next": "Place && next",
        "bp_place_next_tip": ("Insert the current bubble's line and jump to "
                              "the next un-placed bubble — the Insert "
                              "rhythm of the Type tab."),
        "bp_selfollow": "Selection follows current bubble",
        "bp_selfollow_tip": ("The current bubble's rect becomes the Krita "
                             "selection, so Insert/TextShapR on the Type "
                             "tab work on it too. Off: your selection is "
                             "never touched."),
        "bp_sfx_db": "SFX words…",
        "bp_sfx_db_tip": ("Vocabulary used to recognize SFX lines in the "
                          "script (so they don't eat bubble slots while SFX "
                          "boxes are ignored). One word per line; "
                          "elongations like GOGOGOGO are matched "
                          "automatically."),
        "bp_sfx_dlg_hint": ("Your own SFX words, one per line (added to the "
                            "built-in list):"),
        "bp_src_sfx_suffix": ", {n} SFX skipped",
        "st_bp_all_done": "All mapped lines are placed.",
        "bp_src_page": "Lines: page {page} ({n} units)",
        "bp_src_all": "Lines: whole script ({n} units)",
        "bp_col_num": "#",
        "bp_col_text": "Text",
        "bp_col_style": "Style",
        "bp_up_tip": "Move the selected line up (previous box).",
        "bp_down_tip": "Move the selected line down (next box).",
        "bp_gap_add_tip": ("Insert a gap: this box gets no line; the lines "
                           "below shift down."),
        "bp_gap_rm_tip": ("Remove a gap: this box takes the next line; the "
                          "lines below shift up."),
        "bp_assign": "Assign current style",
        "bp_assign_tip": ("Store the current style (font, Style tab, preset) "
                          "on the selected row(s) – those bubbles keep it "
                          "when placing, others use the style active at "
                          "placement time."),
        "bp_unassign": "Use current style",
        "bp_unassign_tip": ("Remove the stored style from the selected "
                            "row(s); they follow the active style again "
                            "(auto-character styles are not re-applied)."),
        "bp_place": "Place all",
        "bp_place_sel": "Place selected",
        "bp_export": "Export training example",
        "bp_export_tip": ("Save this page + the corrected boxes as an AI "
                          "training sample into the ai folder's dataset."),
        "bp_pick_ai": "Select the BubblR 'ai' folder",
        "st_bp_no_script": "Load a script on the Type tab first.",
        "st_size_manual": ("Auto size off - the size is yours now. Switch "
                           "it back on in TextShapR."),
        "bw_size": "Size",
        "bw_p_mismatch": ("{k} line(s) do not match the size of the balloon "
                          "they would go into - a long line in a small "
                          "balloon is what a pairing looks like when it has "
                          "slipped by one. The count alone cannot see that."),
        "bw_size_to": "to",
        "bw_size_tip": ("The range a page run may pick a size from. The "
                        "Style tab's size is for the line you are typing "
                        "and has no say here. A bubble that cannot hold "
                        "the smallest size is left for you."),
        "st_bp_unsupported": ("Unsupported image: {model}/{depth} – only "
                              "8-bit RGBA or grayscale documents work."),
        "st_bp_detected": "{n} box(es) detected.",
        "st_bp_none": "No bubbles detected.",
        "st_bp_mismatch": ("Warning: {b} boxes but {u} script lines – only "
                           "matching pairs will be placed."),
        "st_bp_no_sel": "No selection – select a bubble first.",
        "st_bp_added": "Box {n} added from the selection.",
        "st_bp_added_n": ("{k} boxes added from the selection "
                          "({n} in total)."),
        "st_bp_renumbered": "New order applied.",
        "st_bp_order_mode": ("Set order: click the bubbles in reading "
                             "order."),
        "st_bp_sfx_mode": ("Mark SFX: click a box to switch it between "
                           "bubble and SFX."),
        "st_bp_shape_mode": ("Toggle shape: click a box to flip it round / "
                             "rectangular."),
        "st_bp_edit_mode": ("Edit boxes: drag empty = new, drag box = move, "
                            "drag corner = resize, right-click = remove."),
        "st_bp_panels_wait": "Detecting panels (Magi)…",
        "st_bp_panels": "Reordered by {n} panel(s).",
        "st_bp_saved": "Boxes saved to {name}.",
        "st_bp_loaded": "Loaded {n} box(es).",
        "st_bp_style_set": "Style stored on {n} row(s).",
        "st_bp_style_cleared": "Stored style removed from {n} row(s).",
        "st_bp_no_rows": "Select row(s) in the table first.",
        "st_bp_placed": "{n} line(s) placed.",
        "st_bp_ai_missing": ("AI backend not found – run ai\\setup.ps1 once, "
                             "then select the 'ai' folder."),
        "st_bp_ai_error": "AI detection failed: {msg}",
        "st_bp_exported": "Training example saved: {name}",
        "st_bp_export_none": "Nothing to export – detect boxes first.",
        "view_bubblr": "BubblR preview",
        "view_bmap": "BubblR table",
    },
    "de": {
        "report_btn": "Problem melden\u2026",
        "report_tip": ("Sammelt Version, Krita, Qt und die gerade "
                       "eingestellten Werte, zeigt sie, und du kannst sie "
                       "kopieren oder ein Issue \u00f6ffnen. Von allein "
                       "wird nichts gesendet."),
        "title": "TypeR für Krita",
        "language": "Sprache:",
        "load_btn": "Skript laden (.docx / .odt / .txt / .pdf / .gdoc)",
        "new_script_btn": "+ Neu",
        "new_script_tip": ("Ein leeres Skript anfangen und die \u00dcbersetzung "
                           "hier schreiben, statt sie erst in einem Dokument "
                           "vorzubereiten. Doppelklick auf den Reiter gibt "
                           "ihm einen Namen."),
        "st_new_script": "Leeres Skript. Schreib die \u00dcbersetzung, eine "
                         "Zeile pro Blase, dann Analysieren.",
        "tbl_edit": "Zeile bearbeiten (F2)",
        "tbl_insert_above": "Zeile dar\u00fcber einf\u00fcgen",
        "tbl_insert_below": "Zeile darunter einf\u00fcgen",
        "tbl_delete": "Zeile l\u00f6schen",
        "tbl_up": "Nach oben",
        "tbl_down": "Nach unten",
        "tbl_page_break": "Hier beginnt eine Seite",
        "tbl_page_clear": "Hier kein Seitenwechsel",
        "tbl_page_tip": "Seite {p}",
        "st_line_edited": "Zeile {n} ge\u00e4ndert.",
        "st_line_deleted": "Zeile {n} gel\u00f6scht.",
        "st_page_break": "Seite {p} beginnt bei Zeile {n}.",
        "st_page_cleared": "Seitenwechsel bei Zeile {n} entfernt.",
        "hand_edited": "hier bearbeitet \u2014 Analysieren liest den Text "
                       "oben neu und verwirft das",
        "analyze_lose_q": ("Die Zeilen wurden hier bearbeitet. Analysieren "
                           "liest den Text oben neu und verwirft diese "
                           "\u00c4nderungen. Weitermachen?"),
        "panel_keys": "Tastenk\u00fcrzel",
        "panel_credits": "Credits",
        "keys_rebind_tip": ("Anklicken und die gew\u00fcnschte Kombination "
                            "dr\u00fccken. Esc stellt die alte wieder her."),
        "keys_reset": "Die TypeR-eigenen Tasten sind wieder wie ausgeliefert.",
        "keys_reset_btn": "Standardtasten",
        "keys_bound": "{key} ist belegt.",
        "keys_taken": "{key} geh\u00f6rt schon zu \u201e{what}\u201c ({where}).",
        "bp_cull": "Schwache raus",
        "bp_cull_tip": ("Wirft jeden Fund raus, bei dem der Detektor "
                        "unsicherer war als das. Die sind gestrichelt "
                        "gezeichnet. Eine Blase zu viel verschiebt jede "
                        "Zeile danach, die Anzahl lohnt vor einem Lauf also "
                        "einen Blick: an einem fertigen Kapitel gemessen "
                        "paart ein Lauf, der jeden Fund nimmt, 22 %% der "
                        "Zeilen mit der richtigen Blase \u2013 und die "
                        "Reihenfolge ist nicht das Problem dabei."),
        "st_bp_culled": "{n} schwache Funde raus, {left} bleiben.",
        "st_bp_cull_none": "Nichts unter {pct} %% \u2013 alle {left} bleiben.",
        "bp_panel_auto": "Nach Panels ordnen",
        "bp_panel_auto_tip": ("Die Blasen nach einer Erkennung in "
                              "Panel-Reihenfolge bringen statt in reine "
                              "Leserichtung \u2013 92 %% landen in der "
                              "Reihenfolge, die der Letterer benutzt hat, "
                              "gegen 80 %% ohne. Kostet rund 50 Sekunden pro "
                              "Seite, weil das Panel-Modell bei jedem Aufruf "
                              "neu geladen wird und Krita darauf wartet. "
                              "Deshalb standardm\u00e4\u00dfig aus; ohne "
                              "installiertes Modell passiert ohnehin nichts."),
        "st_bp_panel_order": "Nach {n} Panel(s) geordnet.",
        "keys_taken_title": "Taste ist vergeben",
        "keys_taken_ask": ("{key} geh\u00f6rt schon zu \u201e{what}\u201c "
                           "({where}).\n\nStattdessen hierhin geben? "
                           "Das andere steht dann ohne Taste da."),
        "keys_freed": ("{key} von \u201e{what}\u201c genommen \u2013 es hat "
                       "jetzt keine Taste mehr."),
        "keys_search_ph": "Taste, Charakter oder Preset suchen\u2026",
        "keys_found": "{n} von {total} Tasten passen.",
        "keys_free": "Darauf liegt nichts \u2014 die Taste ist frei.",
        "keys_col_key": "Taste",
        "keys_col_what": "Was sie macht",
        "keys_col_where": "Wo",
        "keys_builtin": "TypeR",
        "keys_none": "Noch keine Preset-Tasten belegt.",
        "keys_hint": ("Alles, worauf TypeR h\u00f6rt, auch die Preset-Tasten, "
                      "die du selbst belegt hast. Preset-Tasten geh\u00f6ren "
                      "zu ihrem Manga \u2014 dieselbe Taste kann in der "
                      "n\u00e4chsten Serie etwas anderes hei\u00dfen."),
        "cr_col_feature": "Funktion",
        "cr_col_idea": "Idee",
        "cr_col_code": "Programmiert von",
        "cr_note": ("Von wem die Idee zuerst kam, und wer es geschrieben hat. "
                    "Ein guter Teil dieses Plugins baut die Idee von jemand "
                    "anderem nach; der Code ist neu geschrieben."),
        "typer_credit_sakushi": ("TypeR f\u00fcr Photoshop \u2014 das Werkzeug, "
                                 "aus dem mehreres hiervon nachgebaut ist"),
        "typer_credit_giongo": ("das Giongo-SFX-Werkzeug "
                                "(tools.oyasumi-gamedev.com)"),
        "typer_credit_ksr": ("hat vorgeschlagen, das Skript im Programm "
                             "selbst zu schreiben"),
        "cr_textshapr": "TextShapR \u2014 Umbruchvorschl\u00e4ge",
        "cr_outline": "Text in die Blasenkontur einpassen",
        "cr_batch": "Stapel-Tab \u2014 eine ganze Seite in einem Durchgang",
        "cr_giongo": "Giongo \u2014 gezeichnete SFX-Schrift",
        "cr_script_edit": "Das Skript im Programm schreiben und bearbeiten",
        "cr_fonts": ("Fonts-Tab \u2014 Favoriten, Vorschau, Pakete, "
                     "Eigenschaften"),
        "cr_font_search": "Schriftsuche mit Strg+Leertaste",
        "cr_keys_list": "Diese Tastenk\u00fcrzel-\u00dcbersicht",
        "cr_credits": "Diese Credits",
        "cr_sfx": "SFX \u2014 Strategien, Regelsuche, SFX-Tab",
        "cr_presets": "Presets pro Manga und Charakter, mit Tasten",
        "cr_scripts": "Skripte aus PDF, Google Docs und Word",
        "cr_colour": "Einzelne W\u00f6rter und ganze Zeilen einf\u00e4rben",
        "cr_patterns": "Muster aus einem Ausschnitt",
        "cr_bubblr": "BubblR \u2014 die Blasen finden",
        "cr_swap": "Swap \u2014 das Typesetting auf die Cleans",
        "cr_vertical": "Vertikaler Text (Tategaki)",
        "cr_balloons": "Blasenformen und Blasen-Werkzeuge",
        "cr_texttypes": "Textarten und Hauptcharaktere",
        "cr_lab": "TypeR Lab \u2014 das Layout-Experiment",
        "fav_preview_chk": "Vorschau",
        "fav_preview_tip": ("Jede Zeile in ihrer eigenen Schrift zeichnen. "
                            "Ausschalten, wenn die Liste tr\u00e4ge wird "
                            "oder die Namen sich schlicht besser lesen."),
        "key_outline_toggle": "Kontur an / aus",
        "key_outline_wider": "Kontur breiter",
        "key_outline_narrower": "Kontur schmaler",
        "key_outline2_toggle": "2. Kontur an / aus",
        "key_outline2_wider": "2. Kontur breiter",
        "key_outline2_narrower": "2. Kontur schmaler",
        "key_text_color": "Textfarbe wählen",
        "key_batch_window": "Seite füllen (Stapel-Fenster)",
        "st_outline_on": "Kontur an.",
        "st_outline_off": "Kontur aus.",
        "st_outline_w": "Kontur: {px} px",
        "st_outline2_off": "2. Kontur aus.",
        "st_outline2_w": "2. Kontur: {px} px",
        "fav_tab_search": "Suche",
        "fav_tab_presets": "Presets",
        "fav_preset_key": "Hotkey: {key}",
        "fav_preset_nokey": "Dafür gibt es keinen Hotkey.",
        "fav_ctx_add": "\u2605 Zu Favoriten hinzuf\u00fcgen",
        "fav_ctx_remove": "Aus den Favoriten nehmen",
        "fav_tab_fonts": "Schriften",
        "key_font_search": "Schrift suchen",
        "key_font_search_tip": ("Strg+Leertaste \u00fcberall in Krita: ein paar "
                                "Buchstaben tippen und die Schrift sitzt. "
                                "Favoriten zuerst."),
        "st_font_picked": "Schrift: {name}",
        "st_no_fonts": "Keine Schriften gefunden.",
        "script_label": "Skript (Datei laden oder direkt einfügen):",
        "editor_ph": "Hier das Skript einfügen oder oben eine Datei laden …",
        "skip_empty": "Leere Zeilen überspringen",
        "analyze_btn": "Analysieren · JP↔EN paaren",
        "add_line_btn": "+ Zeile",
        "add_line_dlg": "Zeile hinzufügen",
        "add_line_prompt": "Neue Zeile (Übersetzungstext):",
        "save_script_btn": "In Datei speichern",
        "save_script_dlg": "Skript speichern",
        "save_script_confirm": "Skriptdatei \"{name}\" mit dem aktuellen Text überschreiben?",
        "st_line_added": "Zeile zum Skript hinzugefügt.",
        "st_script_saved": "Skript gespeichert unter {name}.",
        "st_save_script_fail": "Skript konnte nicht gespeichert werden: {err}",
        "align_label": "Japanisch  ↔  Übersetzung   (Klick wählt die Zeile)",
        "col_source": "Japanisch (Quelle)",
        "col_translation": "Übersetzung",
        "prev": "◀ Zurück",
        "next": "Weiter ▶",
        "page_jump": "Zu Seite springen:",
        "page_item": "Seite {label}",
        "page_status": "Seite {cur} / {n}",
        "page_status_intro": "vor erster Seite",
        "view_toggle": "⚙ Layout & Größen",
        "view_hint": "Teile dieses Panels zeigen, vergrößern/verkleinern oder ausblenden:",
        "view_preview": "Vorschau",
        "view_editor": "Skript-Feld",
        "view_table": "JP/EN-Tabelle",
        "view_fonts": "Schriftliste",
        "view_reset": "Layout zurücksetzen",
        "font": "Schrift:",
        "font_search_ph": "Schrift suchen … (Tippen filtert)",
        # --- Textarten ---
        "panel_text_type": "Textart",
        "text_type_label": "Art des Textes:",
        "tt_apply": "Textart anwenden",
        "tt_none": "—",
        "tt_missing_font": "Braucht „{font}“ — nicht installiert, nutzt Ersatz.",
        "st_tt_pick": "Erst eine Textart wählen.",
        "st_tt_applied": "Textart „{name}“ angewendet.",
        "panel_balloon": "Sprechblase",
        "balloon_tail": "Schwanz",
        "balloon_tail_tip": "Zeichnet einen Schwanz an die Blase. Danach zum Mund der sprechenden Figur ziehen — wo der ist, kann TypeR nicht wissen.",
        "balloon_insert": "Blase einfügen",
        "balloon_insert_tip": "Zeichnet die Blase in die scharfgeschaltete BubblR-Blase oder in die Auswahl. Sie wird eine eigene Ebene — also erst die Blase einfügen, dann den Text.",
        "balloon_hint": "Die Form für: {kind}",
        "balloon_oval": "Oval (Sprache)",
        "balloon_cloud": "Wolke (Gedanke)",
        "balloon_burst": "Zacken (Schrei)",
        "balloon_radio": "Spitz (Funk / Telefon)",
        "balloon_dashed": "Gestrichelt (Flüstern)",
        "balloon_robot": "Gekappte Ecken (Roboter)",
        "balloon_wavy": "Wellig (schwache Stimme)",
        "balloon_rough": "Rau (Monster)",
        "st_balloon_no_box": "Erst den Bereich für die Blase auswählen (oder mit BubblR Blasen erkennen).",
        "st_balloon_inserted": "Blase „{shape}“ eingefügt.",
        "st_balloon_fail": "Konnte Blasenebene nicht erstellen: {exc}",
        "tt_dialogue": "Dialog",
        "tt_emphasis": "Betonung (fett-kursiv)",
        "tt_thought": "Gedanke",
        "tt_whisper": "Flüstern",
        "tt_shout": "Schreien / Burst",
        "tt_weak": "Schwache Stimme",
        "tt_radio": "Radio / Telefon / TV",
        "tt_robot": "Roboter",
        "tt_telepathy": "Telepathie",
        "tt_monster": "Monster",
        "tt_song": "Singen ♪",
        "tt_foreign": "Fremdsprache <>",
        "tt_distress": "Sterbend / bewusstlos",
        "tt_narration": "Erzählung / Caption",
        "tt_monologue": "Innerer Monolog",
        "tt_offpanel": "Off-Panel",
        "tt_aside": "Aside / Handschrift",
        "tt_sfx": "SFX / Soundwort",
        "tt_signage": "Schild / Label",
        "tt_display": "Titel / Display",
        "tt_tn": "Übersetzernotiz",
        "comic": "Comic-Lettering",
        "comic_tip": ("Comic-Lettering-Grammatik: beh\u00e4lt den Doppel-Dash --\n"
                      "(Comics nutzen keine Geviertstriche), Ellipse ist exakt\n"
                      "drei Punkte ohne Leerzeichen, und die geschriene Frage\n"
                      "ist ?! mit dem Fragezeichen zuerst."),
        "crossbar": "Crossbar-I",
        "crossbar_tip": ("Nur das Pronomen \u201eI\u201c und Akronyme behalten das I mit\n"
                         "Querbalken; jedes andere gro\u00dfe I wird gesenkt, damit ein\n"
                         "Comic-Font den glatten Strich zeigt. Braucht einen echten\n"
                         "Comic-Font \u2014 sonst sieht es wie ein Tippfehler aus."),
        "panel_google": "Google-Konto (f\u00fcr .gdoc)",
        "g_client_label": "OAuth-Client-ID (Desktop-App):",
        "g_client_ph": "123-abc.apps.googleusercontent.com",
        "g_sign_in": "Anmelden \u2026",
        "g_sign_out": "Abmelden",
        "g_state_in": "Angemeldet.",
        "g_state_out": "Nicht angemeldet.",
        "g_hint": ("TypeR liefert bewusst keine Google-Zugangsdaten mit \u2014 dieses "
                   "Repository ist \u00f6ffentlich. Leg ein eigenes Cloud-Projekt an, "
                   "erstelle einen OAuth-Client vom Typ \u201eDesktop-App\u201c und trag die "
                   "ID hier ein. Stell das Projekt auf \u201eIn production\u201c, sonst "
                   "verwirft Google die Anmeldung alle 7 Tage."),
        "st_g_no_client": "Erst die OAuth-Client-ID unter Einstellungen eintragen.",
        "st_g_not_signed_in": "Noch nicht bei Google angemeldet (Einstellungen \u2192 Google-Konto).",
        "st_g_wait": "Anmeldung im Browser abschlie\u00dfen \u2026",
        "st_g_ok": "Bei Google angemeldet.",
        "st_g_out": "Abgemeldet.",
        "st_g_loading": "Dokument wird von Google geholt \u2026",
        "st_g_loaded": "{name} geladen: {n} Zeilen, {c} Kommentare.",
        "g_ask_id_title": "Google-Doc",
        "g_ask_id_prompt": ("TypeR konnte diese .gdoc nicht lesen \u2014 Google Drive "
                            "l\u00e4sst diese\nVerkn\u00fcpfungsdateien von keinem Programm "
                            "mehr lesen, und im lokalen\nDrive-Index steht sie auch "
                            "nicht.\n\n\u00d6ffne das Dokument im Browser und f\u00fcge hier "
                            "seinen Link ein:"),
        "st_g_bad_link": "Das ist kein Google-Docs-Link.",
        "g_image_label": "Oder: Kommentare auf einem Drive-Bild als Skript",
        "g_image_ph": "Freigabe-Link des Bildes einfügen",
        "g_image_btn": "Bild-Kommentare laden",
        "img_tab_label": "Bild-Kommentare",
        "st_img_no_id": "Erst einen Google-Drive-Bild-Link (oder die Datei-ID) einfügen.",
        "st_img_none": "Dieses Bild hat keine (sichtbaren) Kommentare.",
        "st_img_loaded": "{c} Bild-Kommentar(e) als Skript geladen.",
        "g_export_title": "Google-Doc",
        "g_export_msg": ("Eine .gdoc ist nur eine Verkn\u00fcpfung zu Google Drive \u2014 der "
                         "Text liegt online.\n\nDein Browser ist bereits angemeldet, "
                         "kann das Dokument also ohne jedes Setup exportieren. TypeR "
                         "wartet auf den Download und l\u00e4dt ihn \u2014 samt Kommentaren."
                         "\n\n(Anmelden unter Einstellungen \u2192 Google-Konto spart diesen "
                         "Schritt.)"),
        "g_export_open": "Export im Browser \u00f6ffnen",
        "st_g_waiting_dl": "Warte auf den Download \u2026 speichern, TypeR holt ihn ab.",
        "st_g_dl_timeout": ("Kein Download gefunden. \u00d6ffne die gespeicherte .docx "
                            "mit \u201eSkript laden\u201c \u2014 die Kommentare sind darin."),
        "g_export_cancel": "Abbrechen",
        "panel_comments": "Kommentare",
        "cm_line_n": "Zeile {n}",
        "cm_lines_n": "Zeilen {a}\u2013{b}",
        "st_loaded_c": "{name} geladen: {n} Zeilen, {c} Kommentare.",
        "panel_tt_fonts": "Schriften je Textart",
        "ttf_open": "Schriften w\u00e4hlen \u2026",
        "ttf_hint": ("Welche Schrift jede Textart benutzt. Die Vorgaben sind die "
                     "Comic-Schriften der Konvention \u2014 die sind lizenziert, also "
                     "nimmt TypeR einen Ersatz, bis du deine eigene w\u00e4hlst."),
        "ttf_title": "Schriften je Textart",
        "ttf_intro": ("W\u00e4hle die Schrift f\u00fcr jede Textart. Was du nicht setzt, "
                      "beh\u00e4lt die Katalog-Vorgabe \u2014 die f\u00e4llt auf eine Schrift "
                      "zur\u00fcck, die du tats\u00e4chlich installiert hast."),
        "ttf_choose": "W\u00e4hlen \u2026",
        "ttf_reset_one": "Zur\u00fccksetzen",
        "ttf_reset_one_tip": "Zur\u00fcck zur Vorgabe f\u00fcr diese Textart",
        "ttf_reset_all": "Alle zur\u00fccksetzen",
        "ttf_close": "Schlie\u00dfen",
        "ttf_default": "{font}  (Vorgabe)",
        "ttf_pick_for": "Schrift f\u00fcr \u201e{name}\u201c",
        "ttf_add": "Textart hinzuf\u00fcgen \u2026",
        "ttf_add_tip": "Eine eigene Textart mit Name und Schrift anlegen.",
        "ttf_add_name": "Name der neuen Textart:",
        "ttf_add_style_q": ("Der neuen Textart den aktuellen Stil geben (Schrift "
                            "+ Gr\u00f6\u00dfe + Farben + Effekte) oder den neutralen "
                            "Standard?"),
        "ttf_add_current": "Aktuellen Stil \u00fcbernehmen",
        "ttf_add_default": "Standard + Schrift w\u00e4hlen",
        "ttf_remove": "Entfernen",
        "ttf_remove_tip": "Diese eigene Textart l\u00f6schen",
        "style": "Stil:",
        "bold": "Fett",
        "italic": "Kursiv",
        "underline": "Unterstrichen",
        "ligatures": "Ligaturen",
        "ligatures_tip": ("OpenType-Ligaturen behalten. AUS, damit Paare wie "
                          "„fi“/„fl“ in handgeletterten Schriften nicht "
                          "verschmelzen."),
        "align": "Ausrichtung:",
        "align_left": "Links",
        "align_center": "Zentriert",
        "align_right": "Rechts",
        "valign_label": "Vertikal:",
        "valign_top": "Oben",
        "valign_middle": "Mitte",
        "valign_bottom": "Unten",
        "active_ph": "Aktive Zeile — Wortlaut anpassen; Enter setzt einen manuellen Umbruch.",
        "preview_label": "Live-Vorschau (Schrift + Einstellungen):",
        "preview_empty": "Vorschau — die aktive Zeile erscheint hier.",
        "preview_refresh_tip": "Live-Vorschau aktualisieren",
        "reset_btn": "Fortschritt zurücksetzen",
        "st_progress_reset": "Fortschritt zurückgesetzt.",
        "case_label": "Schreibung:",
        "case_none": "Normal",
        "case_upper": "GROSSBUCHSTABEN",
        "case_lower": "kleinbuchstaben",
        "bold_sel": "Auswahl fett",
        "bold_sel_tip": "Markierte Wörter fett machen (umschließt sie mit **…**). Erst Text markieren, dann klicken. Erneut auf dieselbe Auswahl klicken hebt Fett wieder auf.",
        "st_bold_no_sel": "Bitte zuerst Text in der aktiven Zeile markieren.",
        # --- einzelne Wörter einfärben ---
        "wc_black": "Schwarz",
        "wc_blue": "Blau",
        "wc_brown": "Braun",
        "wc_btn": "Farbe",
        "wc_btn_tip": ("Gibt den markierten Wörtern eine eigene Farbe "
                       "— oder der ganzen Zeile, wenn nichts markiert ist. "
                       "Der Knopf nimmt die angezeigte Farbe, der Pfeil "
                       "öffnet die Liste. Steht als {#e03030|Wort} in der "
                       "Zeile und überlebt damit Speichern und Bearbeiten."),
        "st_color_line": "Ganze Zeile eingefärbt.",
        "st_color_sel": "Markierung eingefärbt.",
        "st_color_empty": "In dieser Zeile steht nichts zum Einfärben.",
        "wc_clear": "Farbe entfernen",
        "wc_custom": "Farbe wählen…",
        "wc_cyan": "Türkis",
        "wc_green": "Grün",
        "wc_grey": "Grau",
        "wc_magenta": "Magenta",
        "wc_orange": "Orange",
        "wc_pink": "Rosa",
        "wc_purple": "Lila",
        "wc_red": "Rot",
        "wc_white": "Weiß",
        "wc_yellow": "Gelb",
        "tidy": "Typografie verbessern",
        "tidy_tip": "Gerade Anführungszeichen werden typografisch, ... wird …, -- wird —.",
        "round": "Runde Sprechblase (Ellipse)",
        "round_tip": "Text in die Ellipse innerhalb der Auswahl einpassen, damit er nicht über eine runde Blase hinausragt. Nur mit Auto-Anpassung.",
        "vertical": "Vertikaltext (Tategaki)",
        "vertical_tip": "Text in Spalten von oben nach unten setzen, rechts beginnend – für schmale Blasen und Schilder. Die Ausrichtung platziert dann den Spaltenblock, die vertikale Ausrichtung den Text in der Spalte.",
        "shadow": "Schatten",
        "shadow_color_btn": "Schattenfarbe …",
        "shadow_off": "Versatz X / Y (px):",
        "shadow_tip": "Schlagschatten als versetzte Kopie hinter dem Text.",
        "preset": "Preset:",
        "preset_none": "(keins)",
        "panel_preset_trash": "K\u00fcrzlich gel\u00f6scht",
        "trash_title": "K\u00fcrzlich gel\u00f6scht",
        "trash_hint": ("Presets, die aus der Liste verschwunden sind \u2014 gel\u00f6scht "
                       "oder von einem Import \u00fcberschrieben. Eines ausw\u00e4hlen "
                       "und zur\u00fccklegen. Die letzten %d bleiben erhalten; f\u00fcr "
                       "\u00e4lteres gibt es den Export."),
        "trash_empty": "Es wurde nichts gel\u00f6scht.",
        "trash_restore": "Zur\u00fccklegen",
        "trash_clear": "Liste leeren",
        "trash_clear_ask": ("Alle {n} gel\u00f6schten Presets vergessen? Danach "
                            "lassen sie sich nicht mehr zur\u00fccklegen."),
        "trash_exists": ("Dort gibt es schon ein Preset namens \u201a{name}\u2018. "
                         "Mit dem gel\u00f6schten \u00fcberschreiben?"),
        "st_trash_restored": "Preset \u201a{name}\u2018 ist wieder da.",
        "st_trash_fail": "Das lie\u00df sich nicht zur\u00fccklegen.",
        "preset_del_ask": ("Preset \u201a{name}\u2018 von \u201a{char}\u2018 l\u00f6schen?\n\n"
                           "Es wandert in Setup nach \u201eK\u00fcrzlich gel\u00f6scht\u201c "
                           "und l\u00e4sst sich von dort zur\u00fccklegen."),
        "preset_save": "Speichern …",
        "preset_del": "Löschen",
        "preset_import": "Importieren …",
        "preset_export": "Exportieren …",
        "preset_name_dlg": "Preset speichern",
        "preset_name_prompt": "Preset-Name:",
        "preset_file_save": "Presets exportieren",
        "preset_file_open": "Presets importieren",
        "preset_filter": "TypeR-Presets (*.json);;Alle Dateien (*.*)",
        "preset_bundle_filter": "TypeR-Preset-Paket (*.zip)",
        "preset_open_filter": "TypeR-Presets (*.zip *.json);;Preset-Paket (*.zip);;"
                              "JSON (*.json);;Alle Dateien (*.*)",
        "xlsx_filter": "Excel-Tabelle (*.xlsx)",
        "preset_export_fmt_title": "Presets exportieren",
        "preset_export_fmt_prompt": "Exportieren als:",
        "preset_fmt_bundle": "Presets + Schriften (.zip) – installiert sich selbst",
        "preset_fmt_json": "TypeR-Presets (JSON) – nur Presets, ohne Schriften",
        "preset_fmt_xlsx": "Excel-Tabelle (.xlsx) – Schriften dieses Mangas",
        "st_preset_exported_bundle": "{n} Preset(s) mit {fonts} Schriftdateien "
                                     "exportiert ({missing} Schrift(en) hier "
                                     "nicht installiert).",
        "st_preset_imported_bundle": "{n} Preset(s) importiert. Schriften: "
                                     "{inst} installiert, {skip} schon "
                                     "vorhanden, {fail} fehlgeschlagen.",
        "font_scan": "Installierte Schriften werden einmalig eingelesen – bei "
                     "vielen Fonts dauert das einen Moment …",
        "st_preset_exported_xlsx": "{n} Schriften als Excel-Tabelle exportiert.",
        "xls_sheet_presets": "Schriften",
        "xls_default_char": "(Standard)",
        "col_character": "Charakter",
        "col_font": "Schrift",
        "col_purpose": "Wofür",
        "st_preset_saved": "Preset ‚{name}‘ gespeichert.",
        "st_preset_applied": "Preset ‚{name}‘ angewendet.",
        "preset_key": "Tastenkürzel:",
        "preset_key_ph": "klicken, dann Tasten halten",
        "preset_key_tip": ("Tastenkombination drücken, um von überall in "
                           "Krita auf diese Figur + diesen Stil zu wechseln "
                           "— kein Klicken durch die Auswahllisten, wenn "
                           "jemand anderes spricht.\n\nFeld anklicken "
                           "und die Tasten zusammen halten, so wie du Strg+C "
                           "drückst; Loslassen nimmt auf. Normale Buchstaben "
                           "gehen auch: A+B heißt A halten und B drücken — "
                           "und die Reihenfolge zählt, B+A ist ein anderes "
                           "Kürzel. Esc stellt das Vorherige wieder "
                           "her.\n\nA für "
                           "Akarie und A+B für Akarie fett lassen sich "
                           "beide belegen: A halten wendet sofort Akarie an, "
                           "und B dazu, während A noch unten ist, schaltet "
                           "auf die fette Variante.\n\nKürzel gehören zu "
                           "diesem Manga, "
                           "in der nächsten Serie sind dieselben Tasten also "
                           "wieder frei. Ein Kürzel pro Stil, ein Stil pro "
                           "Kürzel.\n\nEin bloßer Buchstabe nimmt diese "
                           "Taste Kritas eigenem Werkzeug-Kürzel weg, solange "
                           "dieses Manga gewählt ist; eine Modifikatortaste "
                           "(Strg+Alt+1 …) kollidiert nie."),
        "preset_key_clear_tip": "Dieses Kürzel entfernen",
        "st_key_set": "{key} wechselt jetzt zu ‚{name}‘.",
        "st_key_moved": "{key} wechselt jetzt zu ‚{name}‘ (lag vorher auf "
                        "‚{old}‘).",
        "st_key_cleared": "Kürzel für ‚{name}‘ entfernt.",
        "st_key_applied": "{char} — ‚{name}‘.",
        "st_key_gone": "‚{name}‘ gibt es nicht mehr; Kürzel entfernt.",
        "st_preset_deleted": "Preset ‚{name}‘ gelöscht.",
        "st_preset_none": "Kein Preset gewählt.",
        "st_preset_name_empty": "Bitte einen Namen eingeben.",
        "st_preset_exported": "{n} Preset(s) exportiert.",
        "st_preset_imported": "{n} Preset(s) importiert.",
        "st_preset_import_fail": "Preset-Datei konnte nicht gelesen werden.",
        "preset_import_excel": "Fonts aus Excel importieren …",
        "preset_excel_open": "Font-Guide öffnen (.xlsx)",
        "preset_excel_filter": "Excel-Font-Guide (*.xlsx *.xlsm);;Alle Dateien (*.*)",
        "st_preset_excel_no_header": "Keine ‚Character‘-Spalte in der Tabelle gefunden.",
        "st_preset_excel_empty": "Keine Fonts in der Tabelle gefunden.",
        "st_preset_excel_imported": "{n} Font-Preset(s) für {c} Charakter(e) in ‚{manga}‘ importiert.",
        "group": "Manga:",
        "group_new": "Neues Manga …",
        "group_del": "Manga löschen",
        "group_default": "Manga 1",
        "group_new_dlg": "Neues Manga",
        "group_name_prompt": "Manga-Name:",
        "char": "Charakter:",
        "char_new": "Neuer Charakter …",
        "char_del": "Charakter löschen",
        "char_default": "Charakter 1",
        "auto_char": "Charakter aus „Name:“ automatisch wählen",
        "auto_char_tip": ("Beginnt eine Zeile mit einem Sprechernamen wie "
                          "„Sakamoto: …“ und passt der Name zu einem deiner "
                          "Charaktere, wird zu diesem Charakter gewechselt (und "
                          "sein erstes Stil-Preset angewendet). Der Name wird "
                          "außerdem aus dem eingefügten Text entfernt."),
        "st_auto_char": "Auto-Charakter: zu ‚{name}‘ gewechselt.",
        "auto_manga": "Manga aus dem Script automatisch wählen",
        "auto_manga_tip": ("Beim Laden eines Scripts den Manga am Dateinamen, an "
                           "einer „Title:“/„Manga:“-Kopfzeile oder den ersten "
                           "Zeilen erkennen und automatisch zu diesem gespeicherten "
                           "Manga wechseln (sofern einer passt). Danach wird auch "
                           "das Standard-Stil-Preset des Charakters gewählt."),
        "st_auto_manga": "Auto-Manga: zu ‚{name}‘ gewechselt.",
        "char_new_dlg": "Neuer Charakter",
        "char_name_prompt": "Charakter-Name:",
        "style_label": "Stil-Preset:",
        "st_preset_saved_in": "Preset ‚{name}‘ für ‚{char}‘ gespeichert.",
        "st_group_saved": "Manga ‚{name}‘ erstellt.",
        "st_group_deleted": "Manga ‚{name}‘ gelöscht.",
        "st_group_none": "Kein Manga gewählt.",
        "st_group_name_empty": "Bitte einen Manga-Namen eingeben.",
        "st_char_saved": "Charakter ‚{name}‘ erstellt.",
        "st_char_deleted": "Charakter ‚{name}‘ gelöscht.",
        "st_char_none": "Kein Charakter gewählt.",
        "st_char_name_empty": "Bitte einen Charakter-Namen eingeben.",
        "size_max": "Max. Größe (px):",
        "size_fixed": "Größe (px):",
        "size_tip": "Bei aktiver Auto-Anpassung: größte erlaubte Schriftgröße.\nSonst: feste Schriftgröße.",
        "color_btn": "Farbe …",
        "padding": "Innenabstand (%):",
        "padding_v": "oben/unten (%):",
        "padding_v_tip": ("Wie viel Luft oben und unten. Deutlich mehr als seitlich: an 222 fertigen Blasen gemessen 4,0 % der Seitenbreite seitlich und 7,5 % oben/unten — und die übliche Lehre sagt dasselbe (30 px / 60 px bei runder Blase)."),
        "padding_tip": "Luft zwischen Text und Rand der Auswahl.",
        "spacing": "Zeilenabstand (%):",
        "outline": "Kontur",
        "outline_tip": "Umrandet den Text – z. B. weiße Kontur, damit schwarzer Text auf dunklem Hintergrund lesbar bleibt.",
        "outline_color_btn": "Konturfarbe …",
        "outline_width": "Breite (px):",
        "outline2_color_btn": "2. Kontur …",
        "outline2_width": "2. Breite (0=aus):",
        "outline2_color_dlg": "2. Konturfarbe wählen",
        "outline_pattern_label": "Outline-Muster (Textur-Füllung, gerastert):",
        "outline_pattern_pick": "Muster wählen…",
        "outline_pattern_krita": "Krita-Muster…",
        "outline_pattern_bad": "Bild konnte nicht geladen werden.",
        "outline_pattern_none": "Keine Krita-Muster gefunden.",
        "outline_pattern_target_label": "Muster auf:",
        "outline_pattern_t1": "1. Outline",
        "outline_pattern_t2": "2. Outline",
        "outline_pattern_tboth": "Beide Outlines",
        "style_soft": "Weiche Outline",
        "style_soft_pattern": "Muster nutzen",
        "style_soft_w": "Breite",
        "style_soft_blur": "Weichzeichnen",
        "pattern_generate": "Erzeugen…",
        "pattern_saved": "Gespeicherte…",
        "patlib_title": "Gespeicherte Muster",
        # --- ein geladener Ausschnitt bietet seine Kachel an ---
        "pat_found_done": "Muster auf seine Kachel gekürzt ({w}x{h}).",
        "pat_found_keep": "Ganzes Bild behalten",
        "pat_found_msg": ("Dieses Bild wiederholt sich alle {w}x{h} Pixel — "
                           "eine Kachel davon genügt ({src_w}x{src_h} "
                           "geladen). {quality}\n\nNur die Kachel verwenden? "
                           "Sie lässt sich sauber skalieren und wiederholen; "
                           "der ganze Ausschnitt würde als ein großes Bild "
                           "gedehnt."),
        "pat_found_title": "Ein sich wiederholendes Muster",
        "pat_none": ("Kein Rapport gefunden — der Ausschnitt muss das "
                     "Muster mindestens zweimal zeigen."),
        "pat_found_use": "Kachel verwenden",
        "pat_q_good": "Die Ränder passen zusammen.",
        "pat_q_rough": "Die Ränder könnten leicht sichtbar sein.",
        "patlib_name": "Muster-Name:",
        "patlib_unnamed": "Muster",
        "patlib_saved": "Muster gespeichert: {name}",
        "patlib_empty": "Noch keine gespeicherten Muster — mit „Erzeugen…“ anlegen.",
        "patlib_delete": "Löschen",
        "patlib_tab_krita": "Muster",
        "patlib_tab_custom": "Eigene Muster",
        "patlib_make_own": "Eigenes Muster bauen",
        "patlib_search": "Suchen",
        "patlib_from_sel": "✥ Aus der Auswahl",
        "patlib_from_sel_name": "Aus der Auswahl",
        "patlib_import": "⭳ Aus einer Datei…",
        "patlib_nothing": "Kein Muster gewählt",
        "patlib_shape": "{name} ({w} × {h})",
        "patlib_empty_custom": "Noch nichts Eigenes — bau eins, importier "
                               "eins, oder schneid eins aus der Auswahl.",
        "patlib_empty_krita": "Krita hat keine Muster installiert.",
        "patlib_back": "← Zurück zu den Mustern",
        "patgen_save": "★ In Bibliothek speichern…",
        "patgen_apply_sel": "▣ Auf aktuelle Auswahl anwenden",
        "panel_style_fill": "Muster → Auswahl",
        "fill_pattern_hint": "Muster wählen/erzeugen, dann eine Fläche auf der "
                             "Leinwand markieren (z. B. deinen Text) und „Auswahl "
                             "füllen“ klicken.",
        "fill_pattern_pick": "Muster wählen…",
        "fill_apply_sel": "▣ Auswahl mit diesem Muster füllen",
        "sel_none": "Erst eine Fläche auf der Leinwand markieren (z. B. deinen Text).",
        "sel_filled": "Auswahl mit dem Muster gefüllt.",
        "sel_pattern_layer": "Muster-Füllung",
        # Muster-Generator (Dialog)
        "patgen_title": "Muster erstellen",
        "patgen_kind": "Muster:",
        "patgen_fg": "Tintenfarbe",
        "patgen_bg": "Hintergrund",
        "patgen_transparent": "Transparenter Hintergrund",
        "patgen_size": "Größe",
        "patgen_gap": "Abstand",
        "patgen_hstripes": "Waagerechte Streifen",
        "patgen_vstripes": "Senkrechte Streifen",
        "patgen_checker": "Schachbrett",
        "patgen_dots": "Punkte (Raster)",
        "patgen_grid": "Gitter",
        "patgen_crosshatch": "Kreuzschraffur",
        "patgen_diagonal": "Diagonale Linien",
        "patgen_noise": "Sand / Rauschen (Körnung)",
        "patgen_sparkle": "Funkeln (Sterne)",
        "patgen_gradient": "Verlauf / Raster-Verlauf (dicht → dünn)",
        "patgen_smooth": "Weicher Farbverlauf",
        "patgen_readout": "Kachel {px} px · {ink} % Ton",
        "patgen_readout_grad": "Verlauf · im Schnitt {ink} % Ton",
        "patgen_size_tip": "Wie breit ein Element ist: der Punkt, die Linie, "
                           "das Schachfeld.",
        "patgen_gap_tip": "Der leere Platz danach. Größe + Abstand ist der "
                          "Abstand von einem Element zum nächsten — die Zahl, "
                          "die du abmisst, wenn du ein Raster nachbaust.",
        "auto": "Automatisch in Auswahl einpassen (Größe + Umbruch)",
        "auto_tip": "An: Auswahl als Sprechblase markieren, Font wählen – der Text bricht um und wird auf die größte passende Größe skaliert.\nAus: feste Größe, in der Bild-/Auswahlmitte.",
        "hyphenate": "Lange Wörter trennen",
        "hyphenate_tip": "Zu breite Wörter an korrekten Silbengrenzen trennen (mit „-“). So passt der Text in schmale Blasen größer. Nur mit Auto-Anpassung.",
        "hyph_lang": "Trennsprache:",
        "hyph_auto": "Auto",
        "hyph_en": "English",
        "hyph_de": "Deutsch",
        "hyph_es": "Español",
        "hyph_fr": "Français",
        "hyph_pt": "Português",
        "hyph_it": "Italiano",
        "insert_btn": "Übersetzung einfügen  ⏎  (und zur nächsten)",
        "color_dlg": "Textfarbe wählen",
        "fill_dlg_title": "Textf\u00fcllung",
        "fill_tab_color": "Farbe",
        "fill_tab_pattern": "Muster",
        "fill_tab_gradient": "Verlauf",
        "fill_pixels_note": ("Eine Muster- oder Verlaufsf\u00fcllung wird "
                             "als Pixel eingef\u00fcgt, nicht als "
                             "bearbeitbare Textebene."),
        "outline_color_dlg": "Konturfarbe wählen",
        "file_dlg": "Skript-Datei wählen",
        "file_filter": "Skripte (*.docx *.xlsx *.xlsm *.odt *.txt *.md *.pdf *.gdoc);;Alle Dateien (*.*)",
        # status
        "st_no_doc": "Kein geöffnetes Dokument.",
        "st_empty_line": "Die aktive Zeile ist leer.",
        "st_create_fail": "Konnte Textebene nicht erstellen: {exc}",
        "st_inserted_min": "Eingefügt bei Minimalgröße ({px}px) – Text ist für die Auswahl sehr lang.",
        "st_inserted_fit": "Eingefügt: {px}px, {n} Zeile(n).",
        "st_inserted": "Zeile eingefügt.",
        "st_not_found": "Datei nicht gefunden.",
        "st_bad_zip": "Datei ist beschädigt oder keine gültige .docx/.xlsx/.odt.",
        "st_no_content": "Im Dokument wurde kein Textinhalt gefunden.",
        "st_old_doc": "Das alte {fmt}-Format kann nicht direkt gelesen werden. Bitte öffnen und als .docx/.xlsx oder .txt speichern.",
        "st_read_fail": "Konnte Datei nicht lesen: {exc}",
        "st_pdf_notext": ("In diesem PDF steht kein Text \u2014 die Seiten sind "
                          "wahrscheinlich Scans. Die brauchen erst OCR; oder "
                          "lad das Skript als .docx / .txt."),
        "st_pdf_encrypted": ("Dieses PDF ist passwortgeschützt. Speicher es "
                             "ohne Passwort und lad diese Datei."),
        "st_pdf_objstm": ("Dieses PDF ist so gepackt, dass TypeR es nicht "
                          "auspacken kann. Speicher es als PDF 1.4, oder "
                          "exportier das Skript als .docx."),
        "st_loaded": "Geladen: {name}  ({n} Einheiten)",
        "st_already_open": "‚{name}‘ ist schon offen – zum Tab gewechselt.",
        "tab_untitled": "Unbenannt",
        "tab_rename_dlg": "Tab umbenennen",
        "st_nothing": "Nichts geladen. Erst Skript einfügen und ‚Analysieren‘ klicken.",
        "st_no_font": "Keine Schrift gewählt.",
        # main tabs
        "tab_type": "Setzen",
        "tab_style": "Stil",
        "tab_presets": "Presets",
        "tab_setup": "Einstellungen",
        "tab_shapr": "TextShapR",
        "tab_sfx": "SFX",
        "tab_fonts": "Schriften",
        "tab_swap": "Swap",
        "tab_giongo": "Giongo",
        "st_font_applied": "Schrift übernommen: {name}",
        "st_font_starred": "★ Zu Favoriten hinzugefügt: {name}",
        "fav_star_current": "☆ Favorit",
        "fav_star_current_tip": "Die gewählte Schrift zu den Favoriten im "
                                "Schriften-Tab hinzufügen.",
        # Font-Favoriten (Fonts-Tab)
        "fav_intro": "Schriften mit ★ merken und in Kategorien einsortieren "
                     "(Dialog, SFX, …). Eine Schrift kann in mehreren Kategorien "
                     "liegen. Nach Kategorie filtern oder nach Namen suchen, dann "
                     "doppelklicken zum Übernehmen.",
        "fav_all": "Alle Favoriten",
        "fav_uncat": "(ohne Kategorie)",
        "fav_search_ph": "Schrift suchen…",
        "fav_add_current": "★ Aktuelle Schrift merken",
        "fav_add": "Schrift hinzufügen…",
        "fav_edit_cats": "Kategorien…",
        "fav_remove": "Entfernen",
        "fav_manage": "Kategorien verwalten…",
        "fav_apply": "Schrift übernehmen",
        "fav_none": "Noch keine Favoriten. Mit „★ Aktuelle Schrift merken“ "
                    "anlegen.",
        "fav_pick_font": "Favoriten-Schrift hinzufügen",
        "fav_choose_cats": "Kategorien für diese Schrift:",
        "fav_new_cat_ph": "Neue Kategorie…",
        "fav_new_cat_add": "Hinzufügen",
        "fav_manage_title": "Kategorien verwalten",
        "fav_rename": "Umbenennen",
        "fav_delete": "Löschen",
        "fav_delete_font_q": "„{name}“ aus den Favoriten entfernen?",
        "fav_count": "{n} Schriften",
        "fav_size": "Aa",
        "fav_size_tip": "Vorschaugröße – ziehen, um die Schriften größer zu sehen.",
        "fav_sample": "Vorschau:",
        "fav_sample_ph": "der Name der Schrift selbst",
        "fav_sample_tip": ("Tipp hier etwas ein, und jede Schrift in der Liste "
                           "wird damit gezeichnet — deine echte Zeile, damit "
                           "du siehst, welche Schrift dazu passt. Leer zeigt "
                           "wieder den Namen jeder Schrift. Der Name bleibt "
                           "grau hinter der Vorschau lesbar."),
        "fav_ctx_props": "Eigenschaften",
        "fp_title": "{name} – Eigenschaften",
        "fp_tab_general": "Allgemein",
        "fp_tab_family": "Familie",
        "fp_tab_presets": "Presets",
        "fp_name": "Name:",
        "fp_cut": "Schnitt:",
        "fp_cut_plain": "Normal",
        "fp_family": "Familie:",
        "fp_family_of": "{base} ({n} Schnitte installiert)",
        "fp_family_alone": "{base} (nur dieser Schnitt)",
        "fp_styles": "Stile:",
        "fp_scripts": "Schriftsysteme:",
        "fp_traits": "Eigenschaften:",
        "fp_fixed": "feste Laufweite",
        "fp_proportional": "proportional",
        "fp_scalable": "skalierbar",
        "fp_bitmap": "Bitmap",
        "fp_favourite": "Favorit:",
        "fp_fav_yes": "ja",
        "fp_fav_no": "nein",
        "fp_cats": "Kategorien:",
        "fp_none": "—",
        "fp_files": "Schriftdateien:",
        "fp_location": "Ort:",
        "fp_size": "Größe:",
        "fp_find_files": "Schriftdateien suchen…",
        "fp_searching": "wird gesucht…",
        "fp_no_files": "keine Datei zu dieser Familie gefunden",
        "fp_preview": "Vorschau:",
        "fp_preview_text": "Handgloves 123",
        "fp_family_rel": "Andere Versionen und Schreibweisen dieser "
                         "Schrift:",
        "fp_family_rel_n": " \u2014 {n} verwandt",
        "fp_family_one": "Von „{base}“ ist nur dieser eine Schnitt "
                         "installiert.",
        "fp_family_many": "Von „{base}“ sind {n} Schnitte installiert. "
                          "Doppelklick zeigt einen davon.",
        "fp_this_one": "dieser",
        "fp_used_none": "„{name}“ wird in keinem Preset benutzt.",
        "fp_used_n": "„{name}“ wird in {n} Preset(s) benutzt.",
        "fp_used_family": "Davon {n} über einen anderen Schnitt der Familie.",
        "fp_no_presets": "Hier sind keine Presets verfügbar.",
        "fp_col_manga": "Manga",
        "fp_col_char": "Charakter",
        "fp_col_preset": "Preset",
        "fp_col_font": "gespeichert als",
        "fp_default_char": "(Standard)",
        "fp_types": "Als Schrift für Textarten gesetzt: {list}",
        "fp_close": "Schließen",
        "fav_ctx_edit": "Kategorien bearbeiten…",
        "fav_ctx_delete": "Löschen…",
        "fav_import": "Importieren…",
        "fav_export": "Exportieren…",
        "fav_import_done": "{n} neue Favoriten-Schriften importiert.",
        "fav_export_done": "{n} Favoriten mit {fonts} Font-Dateien exportiert "
                           "({missing} auf diesem PC nicht gefunden).",
        "fav_import_bundle_done": "{n} Favoriten importiert.\nSchriften: {inst} "
                                  "installiert, {skip} schon vorhanden, {fail} "
                                  "fehlgeschlagen.\nStarte Krita neu, falls eine "
                                  "neu installierte Schrift noch nicht auftaucht.",
        "fav_export_filter": "TypeR-Font-Paket (*.zip)",
        "fav_import_filter": "TypeR-Font-Paket (*.zip);;JSON (*.json);;"
                             "Alle Dateien (*)",
        "fav_io_error": "Datei konnte nicht gelesen/geschrieben werden:\n{err}",
        "fav_missing_title": "Fehlende Schriften",
        "fav_missing_intro": "Diese Favoriten-Schriften sind auf diesem Rechner "
                             "nicht installiert. Installiere/lade sie herunter, "
                             "damit der Text in der gewünschten Schrift erscheint:",
        "fav_missing_none": "Alle Favoriten-Schriften sind installiert. ✓",
        "missing_btn": "Fehlende Schriften",
        "missing_title": "Fehlende Schriften",
        "missing_intro": "Welche vom Plugin genutzten Schriften sind auf diesem "
                         "Rechner nicht installiert? Gruppe wählen:",
        "missing_fav": "Fehlende Favoriten-Schriften",
        "missing_sfx": "Fehlende SFX-Schriften",
        "missing_all": "Alle fehlenden Schriften",
        "missing_back": "← Zurück",
        "missing_head": "{have} Schriften auf diesem Rechner installiert.\n"
                        "{title}: {missing} von {ref} genutzten Schriften fehlen.",
        "missing_none_line": "Keine fehlen — alle installiert ✓",
        # Überschriften im Einstellungen-Tab (gruppieren die flache Liste)
        "setup_h_general": "Allgemein",
        "setup_h_fonts": "Schriften",
        "setup_h_google": "Google-Konto",
        "close": "Schließen",
        "preset_actions": "Preset-Aktionen (speichern, löschen, importieren, exportieren)",
        "outline_more": "Kontur-Einstellungen …",
        "shadow_more": "Schatten-Einstellungen …",
        # TextShapR
        "shaper_btn": "TextShapR …",
        "shaper_btn_tip": ("Für die aktive Zeile aus mehreren Formen wählen: "
                           "derselbe Text in verschiedenen Zeilenzahlen und "
                           "Proportionen, jeweils automatisch in die Auswahl "
                           "eingepasst."),
        "shaper_title": "TextShapR",
        "shaper_balanced": "Ausgewogen",
        "shaper_round": "Rund",
        "shaper_tall": "Hoch",
        "shaper_wide": "Breit",
        "shaper_hyph": "Silbentrennung",
        "shaper_dehyph": "Ent-Trennen",
        "shaper_dehyph_tip": "Vom Quelltext getrennte Wörter (z. B. \"embar- rassing\") vor dem Umbrechen wieder zusammenfügen",
        "shaper_hint": "Klick testet eine Form. Umschalt+Zahl fügt ein und geht weiter.",
        "shaper_break_label": "Umbrüche bearbeiten:",
        "shaper_break_tip": "Eine Zeile pro Zeile. Umbrüche (oder ein Wort) ändern; Vorschau folgt.",
        "shaper_auto": "Form auto",
        "shaper_auto_tip": "Ellipse fitten, wenn die Auswahl eine runde Blase ist",
        "shaper_live": "Live auf Leinwand",
        "shaper_live_tip": "Gewählte Form beim Auswählen direkt auf die Seite einfügen (ersetzend)",
        "shaper_best": "\u2605 Bester",
        "shaper_best_tip": "Zur empfohlenen Anordnung springen (am besten bewertete Form)",
        "shaper_size": "Auto-Gr\u00f6\u00dfe",
        "shaper_size_tip": ("Die Gr\u00f6\u00dfe aus der Blase nehmen statt "
                            "aus \u201eMax. Gr\u00f6\u00dfe\u201c im "
                            "Type-Reiter.\n\nDaf\u00fcr muss die Auswahl "
                            "sagen, wie viel Platz da ist: eine elliptische "
                            "oder freih\u00e4ndige Auswahl auf der Blase. "
                            "Genommen wird dann die gr\u00f6\u00dfte, die in "
                            "das gr\u00f6\u00dfte Rechteck darin passt "
                            "\u2014 nicht in deren umschlie\u00dfendes "
                            "Rechteck, dessen Ecken au\u00dferhalb der Blase "
                            "liegen. An 246 fertig gesetzten Blasen gemessen "
                            "landet das bei 0,88 der Gr\u00f6\u00dfe, die "
                            "der Setzer gew\u00e4hlt hat.\n\nEin einfaches "
                            "Rechteck sagt nichts dar\u00fcber, wo die Blase "
                            "darin aufh\u00f6rt: lose darum gezogen kommt "
                            "eine Gr\u00f6\u00dfe heraus, die 60 %% zu "
                            "gro\u00df ist. Dort bleibt \u201eMax. "
                            "Gr\u00f6\u00dfe\u201c der Deckel wie bisher "
                            "\u2014 und ebenso, wenn dies aus ist."),
        "shaper_size_rect": "Max",
        "shaper_match": "Größe angleichen",
        "shaper_match_tip": "Größe auf die zuletzt eingefügte Blase deckeln (einheitliche Seite)",
        "shaper_apply": "Einfügen",
        "shaper_apply_next": "Einfügen + weiter",
        "shaper_empty": ("Keine Formen anzeigbar. Erst eine Schrift wählen und "
                         "sicherstellen, dass die aktive Zeile Text hat."),
        "shaper_no_doc": "Kein Dokument offen – Vorschau nutzt eine Standard-Box.",
        # replace previously inserted layers on re-insert
        "update_chk": "Auf GitHub nach einer neueren Version sehen",
        "update_chk_tip": ("Ein Krita-Plugin hat keinen Updater \u2014 nichts "
                           "sagt dir, dass es ein neueres TypeR gibt. Mit "
                           "dieser Option wird die ver\u00f6ffentlichte Version "
                           "im Hintergrund nachgesehen, h\u00f6chstens einmal am "
                           "Tag, und es wird nichts \u00fcbertragen au\u00dfer der "
                           "Anfrage selbst. Schl\u00e4gt sie fehl, bleibt es "
                           "still."),
        "st_update_available": "TypeR {version} ist drau\u00dfen \u2014 holen",
        "update_tip": ("\u00d6ffnet die Projektseite. Herunterladen, UPDATE.bat "
                       "ausf\u00fchren, Krita neu starten; der Build-Wert unten "
                       "rechts sagt dir, dass es ankam."),
        "welcome_title": "Willkommen bei TypeR",
        "welcome_body": ("TypeR h\u00f6rt \u00fcberall in Krita auf Tasten "
                         "\u2014 auch auf der Leinwand, du musst also "
                         "mitten auf der Seite nicht zum Docker "
                         "zur\u00fcck.<br><br>"
                         "<b>{key}</b> \u00f6ffnet die Schriftsuche: ein "
                         "paar Buchstaben tippen und die Schrift sitzt."
                         "<br><br>Eigene Tasten \u2014 eine pro Charakter "
                         "oder Preset, ein Sprecherwechsel ist dann ein "
                         "Druck \u2014 vergibst du unter Setup, wo auch "
                         "die vollst\u00e4ndige Liste steht."),
        "welcome_keys": "Zeig mir die Tasten",
        "welcome_ok": "Los geht\u2019s",
        "whatsnew_title": "Neu in TypeR {version}",
        "whatsnew_version": "Version",
        "whatsnew_again": "Beim nächsten Update wieder zeigen",
        "whatsnew_chk": "Nach einem Update sagen, was neu ist",
        "whatsnew_chk_tip": ("Ein Plugin wird aktualisiert, indem seine "
                             "Dateien ersetzt werden — dabei kommt nichts "
                             "dazu, sich zu melden. Mit dieser Option listet "
                             "der erste Krita-Start nach einem Update auf, "
                             "was sich geändert hat — einmal pro Version."),
        "replace_existing": "Bereits eingefügte Zeile ersetzen",
        "replace_existing_tip": ("Beim erneuten Einfügen einer Zeile werden die "
                                 "zuvor von TypeR dafür erstellten Ebene(n) "
                                 "gelöscht – das Ausprobieren mehrerer "
                                 "TextShapR-Formen für dieselbe Blase ersetzt "
                                 "den Text also, statt Kopien zu stapeln. Aus: "
                                 "jedes Einfügen erzeugt eine neue Ebene."),
        "st_replaced": "Vorherige Ebene ersetzt.",
        # optional character level for presets
        "batch_auto_chk": "Stapel wählt die Größe aus der Blase",
        "batch_auto_tip": ("Eine markierte Blase bringt ihre eigene Form mit, und die Größe, die darin Platz hat, ist die, die ein Letterer gewählt hätte — gemessen trifft der Median genau. Aus nimmt ein Lauf die Max.-Größe."),
        "sfx_merge_chk": "SFX: Konturen überlappender Zeichen zusammenfassen",
        "sfx_merge_chk_tip": ("Aus (Standard): wo sich zwei Zeichen "
                              "überlappen, schneidet die Kontur des vorderen "
                              "in das Zeichen dahinter — der Look "
                              "amerikanischer Comics.\nAn: erst alle "
                              "Konturen, dann alle Füllungen, die Zeichen "
                              "werden eine Form mit einer Kontur außen "
                              "herum.\nDas legt fest, womit ein neuer "
                              "Soundeffekt anfängt; das Feld „Konturen“ im "
                              "Giongo-Tab entscheidet weiterhin pro Wort."),
        "presets_by_char": "Presets nach Charakteren gliedern",
        "mainchar_btn": "Hauptcharaktere …",
        "mainchar_hint": "Hauptcharaktere stehen ganz oben in der Charakter- "
                         "und der Preset-Liste – praktisch, sobald eine Serie "
                         "mehr Namen hat, als auf den Schirm passen. Ein "
                         "Rechtsklick auf die Charakter-Liste markiert direkt.",
        "mainchar_title": "Hauptcharaktere",
        "mainchar_intro": "Markiere die Charaktere, die du am häufigsten "
                          "setzt. Sie stehen dann mit ★ ganz oben in der "
                          "Charakter-Liste, und im einfachen Modus stehen ihre "
                          "Presets oben in der Preset-Liste. Sonst ändert sich "
                          "nichts – kein Preset wird verschoben oder gelöscht.",
        "mainchar_manga": "Manga:",
        "mainchar_none": "Dieses Manga hat noch keine Charaktere.",
        "mainchar_clear": "Keiner davon",
        "mainchar_ctx_add": "★ Als Hauptcharakter markieren",
        "mainchar_ctx_remove": "Nicht mehr als Hauptcharakter",
        "st_mainchar_saved": "{n} Hauptcharakter(e) für „{manga}“.",
        "st_mainchar_on": "„{name}“ ist jetzt Hauptcharakter.",
        "st_mainchar_off": "„{name}“ ist kein Hauptcharakter mehr.",
        "presets_by_char_tip": ("An: Manga → Charakter → Preset wählen – jeder "
                                "Charakter kann eigene Schrift und eigenen Stil "
                                "haben. Aus: Manga → Preset wählen – eine "
                                "flache Liste aller Text-Presets des Mangas "
                                "(die Charakter-Ebene ist ausgeblendet; neue "
                                "Presets landen beim Standard-Charakter des "
                                "Mangas)."),
        # BubblR tab (automatic bubble detection + per-bubble styles)
        "tab_bubblr": "BubblR",
        "bp_backend_heur": "Heuristik (eingebaut)",
        "bp_backend_ai": "KI (BubblR-AI)",
        "bp_backend_tip": ("Wie Bubbles/freier Text gefunden werden: "
                           "eingebaute Heuristik oder das gelernte Modell im "
                           "BubblR-'ai'-Ordner (einmalig ai\\setup.ps1 "
                           "ausführen)."),
        "bp_detect": "Bubbles erkennen",
        "panel_batch_lines": "Skript: welche Zeilen",
        "bp_lines_hint": "Angehakte Zeilen werden gesetzt, in dieser "
                         "Reihenfolge.",
        "bp_script": "Skript:",
        "bp_script_tip": ("Aus welchem der offenen Skripte die Zeilen "
                          "kommen. Dieselben Skripte wie die Reiter im "
                          "Setzen-Tab \u2014 hier umschalten schaltet dort "
                          "mit um."),
        "bp_line_lbl": "Zeile:",
        "bp_line_ph": "Zeile anklicken zum \u00c4ndern, oder mit + Zeile eine "
                      "neue schreiben.",
        "bp_line_add": "+ Zeile",
        "bp_line_add_tip": ("Eine Zeile schreiben, die nicht im Skript steht: "
                            "Sie kommt hinter die ausgew\u00e4hlte, auf deren "
                            "Seite, und ist gleich angehakt."),
        "bp_lines_all": "Alle",
        "bp_lines_all_tip": "Jede Zeile dieser Seite setzen.",
        "bp_lines_none_tip": "Keine setzen — dann die paar anhaken, die du willst.",
        "bp_lines_none": "Keine",
        "bp_lines_open": "Nur offene",
        "bp_lines_open_tip": ("Nimmt die als erledigt markierten Zeilen raus, "
                              "damit ein zweiter Durchgang \u00fcber die Seite "
                              "nur noch f\u00fcllt, was leer ist."),
        "bp_lines_count": "{n} von {total} Zeilen \u2192 {boxes} Blasen",
        "bp_lines_left": "{n} gew\u00e4hlte Zeile(n) haben keine Blase "
                         "gefunden.",
        "bp_lines_to": "\u2192 {n}",
        "bp_lines_done": "\u2713",
        "panel_bubblr_batch": "Stapel: Zeile pro Bubble",
        "tab_batch": "Stapel",
        "panel_batch_mark": "Bubbles markieren",
        "panel_batch_overlay": "Seite",
        "enable_batch": "Stapel-Reiter aktivieren",
        "enable_batch_tip": ("Die Bubbles einer Seite markieren und alle in "
                             "einem Lauf f\u00fcllen. Funktioniert eigenst\u00e4ndig "
                             "\u2014 BubblR muss daf\u00fcr nicht an sein."),
        "batch_add_sel": "Aus Auswahl",
        "batch_add_sel_tip": ("Macht aus der Auswahl Bubble-Boxen. Umschalt "
                              "halten und nacheinander \u00fcber die Blasen "
                              "ziehen \u2014 jeder Teil wird eine eigene Box."),
        "batch_edit": "Boxen bearbeiten",
        "batch_edit_tip": ("Auf freier Fl\u00e4che eine neue Box ziehen, eine Box "
                           "verschieben, an einer Ecke die Gr\u00f6\u00dfe \u00e4ndern; "
                           "Rechtsklick entfernt sie."),
        "batch_shape": "Form umschalten",
        "batch_shape_tip": ("Solange aktiv, schaltet ein Klick eine Box "
                            "zwischen rund und eckig um. Lohnt sich bei einem "
                            "Kasten, der als rund erkannt wurde \u2014 rund wird "
                            "als Ellipse eingepasst, der Text f\u00e4llt dadurch "
                            "kleiner aus."),
        "batch_sfxmark": "SFX markieren",
        "batch_sfxmark_tip": ("Solange aktiv, schaltet ein Klick eine Box "
                              "zwischen Sprechblase und SFX (blau) um. "
                              "SFX-Boxen werden beim Zuordnen \u00fcbersprungen."),
        "batch_order": "Reihenfolge setzen",
        "batch_order_tip": ("Die Boxen in der gew\u00fcnschten Reihenfolge "
                            "anklicken \u2014 diese Reihenfolge ist die, in der "
                            "die Zeilen zugeordnet werden."),
        "batch_detect": "Erkennen",
        "batch_detect_tip": ("L\u00e4sst BubblR die Blasen als Ausgangspunkt "
                             "finden. Eine Abk\u00fcrzung, keine Bedingung: alles "
                             "hier funktioniert auch mit Boxen von Hand."),
        "batch_clear": "Boxen leeren",
        "batch_clear_tip": ("Verwirft alle Boxen, damit du neu markieren "
                            "kannst."),
        "batch_page": "Seite neu laden",
        "batch_page_tip": ("Zeigt das offene Dokument in der Ansicht oben "
                           "(passiert beim \u00d6ffnen des Reiters automatisch)."),
        "batch_mark_hint": ("Oben die Bubbles markieren, unten jeder Bubble "
                            "eine Zeile zuordnen."),
        "st_batch_boxes_cleared": "Alle Boxen entfernt.",
        "bp_batch_assign": "Zeilen zuordnen",
        "bp_batch_all": "Alle ausw\u00e4hlen",
        "bp_batch_all_tip": ("W\u00e4hlt alle Reihen aus, um ihnen auf einmal "
                             "dieselbe Zeilenfolge, dieselbe Schrift oder "
                             "dasselbe Preset zu geben."),
        "bp_batch_take": "Aktuelle Zeile \u00fcbernehmen",
        "bp_batch_take_tip": ("Gibt der/den gew\u00e4hlten Bubble(s) die im "
                              "Type-Reiter aktuelle Zeile \u2014 und bei mehreren "
                              "Reihen die darauf folgenden."),
        "bp_batch_pick": "Per Klick zuweisen",
        "bp_batch_pick_tip": ("Solange aktiv, gibt ein Klick auf eine Zeile in "
                              "der Tabelle des Type-Reiters diese Zeile der "
                              "gew\u00e4hlten Bubble und springt zur n\u00e4chsten \u2014 "
                              "so ordnest du eine Seite zu, indem du das Skript "
                              "durchklickst."),
        "bp_batch_style": "Stil pro Zeile",
        "bp_batch_style_tip": ("Blendet eine Schrift- und eine Preset-Spalte "
                               "ein, damit eine einzelne Zeile anders aussehen "
                               "kann als der Rest \u2014 Fl\u00fcstern, Schreien, ein "
                               "Schild. Leer bedeutet: der Stil aus den "
                               "Type-/Stil-Reitern, genau wie bisher."),
        "bp_batch_search_ph": "Zeilen filtern\u2026",
        "bp_batch_col_font": "Schrift",
        "bp_batch_col_preset": "Preset",
        "st_bp_batch_took": "{n} Bubble(s) eine Zeile gegeben.",
        "st_bp_batch_pick_mode": ("Klicke die Zeilen im Type-Reiter an \u2014 jede "
                                  "geht an die gew\u00e4hlte Bubble, dann die "
                                  "n\u00e4chste."),
        "st_bp_batch_pick_done": "Jede Bubble hat eine Zeile.",
        "st_bp_batch_styled": "Stil auf {n} Reihe(n) gespeichert.",
        "st_bp_batch_unstyled": "Stil von {n} Reihe(n) entfernt.",
        "bp_batch_gap": "L\u00fccke einf\u00fcgen",
        "bp_batch_ungap": "L\u00fccke entfernen",
        "bp_batch_clear": "Leeren",
        "bp_batch_clear_tip": ("Vergisst die Zuordnung; die Boxen bleiben."),
        "bp_batch_page": "Nur diese Seite",
        "bp_batch_start": "Alle Bubbles f\u00fcllen",
        "bp_batch_stop": "Stopp",
        "bp_batch_stop_tip": ("Beendet den Lauf nach der gerade gesetzten Bubble. Bereits Gesetztes bleibt."),
        "bp_batch_review": "Einzeln pr\u00fcfen",
        "bp_batch_undo": "Stapel zur\u00fccknehmen",
        "bp_batch_none": "\u2014",
        "bp_batch_round": "rund",
        "bp_batch_rect": "eckig",
        "bp_batch_sfx": "SFX",
        "bp_batch_col_bubble": "Bubble",
        "enable_multipage": "Batch \u00fcber mehrere Seiten",
        "enable_multipage_tip": ("Gibt dem Batch-Fenster einen Knopf "
                                 "\u201eN\u00e4chste Seite\u201c: er "
                                 "\u00f6ffnet die folgende Datei und nimmt "
                                 "das Fenster mit. Die Einheit bleibt so "
                                 "oder so die Seite \u2013 an einem fertigen "
                                 "Kapitel gemessen setzt ein Lauf, der jede "
                                 "angebotene Blase f\u00fcllt, 22 %% der "
                                 "Zeilen in die richtige; ein unbeaufsichtigt "
                                 "gesetztes Kapitel ist eines zum "
                                 "Nachpr\u00fcfen."),
        "bw_next_page": "N\u00e4chste Seite",
        "bw_next_page_tip": ("\u00d6ffnet die folgende Seite und f\u00e4ngt "
                             "dort von vorn an. Gespeichert wird nichts "
                             "f\u00fcr dich."),
        "st_bw_unsaved": ("Erst diese Seite speichern \u2013 sie hat "
                          "ungesicherte \u00c4nderungen."),
        "st_bw_last_page": "Das ist die letzte Seite im Ordner.",
        "st_bw_moved": "Jetzt auf {name}.",
        "bp_batch_col_line": "Zeile",
        "bp_batch_col_text": "Text",
        "bp_batch_col_result": "Lauf",
        "bp_res_placed": "{px} px",
        "bp_res_odd": "{px} px \u2013 f\u00e4llt aus der Seite",
        "bp_res_nofit": "ausgelassen: passt nicht",
        "bp_res_nosel": "ausgelassen: Auswahl ging nicht",
        "bp_res_failed": "ausgelassen: Einf\u00fcgen schlug fehl",
        "bp_res_tip": ("Was der letzte Lauf mit dieser Blase gemacht hat. "
                       "Eine Gr\u00f6\u00dfe, die weit von der \u00fcbrigen "
                       "Seite abweicht, ist markiert: im Median trifft der "
                       "Fitter die Gr\u00f6\u00dfe des Letterers, aber nur "
                       "etwa die H\u00e4lfte landet innerhalb eines Zehntels "
                       "davon \u2013 die Ausrei\u00dfer sind es, bei denen "
                       "Hinsehen lohnt."),
        "bp_batch_confirm_title": "Bubbles f\u00fcllen",
        "bp_batch_confirm": ("Jetzt {n} Zeile(n) in ihre Bubbles setzen? "
                             "Jede bekommt die von TextShapR empfohlene Form. "
                             "\u201eStapel zur\u00fccknehmen\u201c macht alles "
                             "wieder r\u00fcckg\u00e4ngig."),
        "bp_batch_assign_tip": ("Ordnet die Zeilen den Bubbles 1:1 in "
                                "Lesereihenfolge zu. SFX-Boxen werden "
                                "\u00fcbersprungen, ohne eine Zeile zu "
                                "verbrauchen."),
        "bp_batch_gap_tip": ("Die gew\u00e4hlte Bubble bekommt keine Zeile, "
                             "alles darunter r\u00fcckt eins nach unten \u2014 "
                             "die Korrektur, wenn eine Bubble erkannt wurde, "
                             "in der kein Dialog steht."),
        "bp_batch_ungap_tip": ("Zieht die Zeilen unter der gew\u00e4hlten "
                               "Reihe wieder nach oben."),
        "bp_batch_page_tip": ("Nimmt nur die Zeilen der aktuellen Seite (ein "
                              "Bild ist meist eine Seite). Aus: das ganze "
                              "Skript."),
        "bp_batch_start_tip": ("F\u00fcllt alle zugeordneten Bubbles in einem "
                               "Lauf, jeweils mit der besten Form. Stopp "
                               "unterbricht; bereits Gesetztes bleibt."),
        "bp_batch_review_tip": ("H\u00e4lt bei jeder Bubble mit den Formkarten "
                                "an, statt die Empfehlung unbeaufsichtigt zu "
                                "nehmen. Ein \u00dcbernehmen setzt den Lauf "
                                "fort."),
        "bp_batch_undo_tip": ("L\u00f6scht die Ebenen des letzten Stapellaufs "
                              "(nur diese \u2014 sonst nichts auf der Seite)."),
        "st_bp_batch_assigned": "{n} Zeile(n) Bubbles zugeordnet.",
        "st_bp_batch_mismatch": ("{n} zugeordnet \u2014 aber es gibt {lines} "
                                 "Zeile(n) f\u00fcr {boxes} Box(en). Korrigiere "
                                 "die Tabelle vor dem F\u00fcllen."),
        "st_bp_batch_cleared": "Zuordnung geleert.",
        "st_bp_batch_pick_row": "W\u00e4hle zuerst eine Reihe in der Tabelle.",
        "st_bp_batch_nothing": "Noch ist keine Zeile einer Bubble zugeordnet.",
        "st_bp_batch_running": "F\u00fclle {cur} / {n} \u2026",
        "st_bp_batch_review": ("Bubble {cur} / {n}: Form w\u00e4hlen, dann "
                               "\u00dcbernehmen."),
        "st_bp_batch_done": ("Stapel fertig: {n} gesetzt, {skipped} "
                             "\u00fcbersprungen."),
        "st_bp_batch_stopped": ("Stapel gestoppt: {n} gesetzt, {skipped} "
                                "\u00fcbersprungen."),
        "st_bp_batch_undone": "{n} Ebene(n) des letzten Stapels entfernt.",
        "bp_add_sel": "Bubble aus Auswahl hinzufügen",
        "bp_add_sel_tip": ("Macht aus der Auswahl Bubble-Boxen. Eine "
                           "Auswahl aus mehreren Teilen (Umschalt halten "
                           "und nacheinander über die Blasen ziehen) wird "
                           "in eine Box pro Teil zerlegt — so lässt sich "
                           "eine ganze Seite in einem Rutsch markieren "
                           "und danach im Stapel füllen."),
        "bp_reset": "Reihenfolge zurücksetzen",
        "bp_order": "Reihenfolge festlegen",
        "bp_order_tip": ("Die Bubbles in der gewünschten Reihenfolge "
                         "anklicken (fertig, wenn alle geklickt sind; nochmal "
                         "auf den Knopf = abbrechen)."),
        "bp_sfxmark": "SFX markieren",
        "bp_sfxmark_tip": ("Wenn aktiv, eine Box anklicken, um zwischen "
                           "Sprechblase und SFX / freier Text (blau) zu "
                           "wechseln. Nochmal auf den Knopf = beenden."),
        "bp_shapemark": "Form wechseln",
        "bp_shapemark_tip": ("Wenn aktiv, eine Box anklicken, um ihre Form "
                             "rund <-> eckig zu erzwingen (überschreibt die "
                             "automatische Form). Nochmal auf den Knopf = "
                             "beenden."),
        "bp_edit": "Boxen bearbeiten",
        "bp_edit_tip": ("Wenn aktiv: auf leerer Seite ziehen = neue Box, "
                        "Box ziehen = verschieben, Ecke ziehen = Größe. "
                        "Rechtsklick entfernt. Tasten (vorher aufs Bild "
                        "klicken): E/Q vor/zurück, S = SFX, R = Form, "
                        "Entf = löschen."),
        "bp_panelorder": "Panel-Reihenfolge",
        "bp_panelorder_tip": ("Comic-Panels erkennen (Magi-KI) und die Bubbles "
                              "panelweise neu nummerieren — behebt falsche "
                              "Reihenfolge bei nebeneinanderliegenden Panels. "
                              "Erster Aufruf lädt das Magi-Modell herunter."),
        "bp_save_boxes": "Boxen speichern",
        "bp_save_boxes_tip": ("Aktuelle Boxen als .json speichern, um das "
                              "Labeln dieser Seite später fortzusetzen."),
        "bp_load_boxes": "Boxen laden",
        "bp_load_boxes_tip": "Boxen aus einer gespeicherten .json-Datei laden.",
        "bp_model": "Modell:",
        "bp_model_tip": ("Welche Detektor-Gewichte. Auto nutzt dein "
                         "trainiertes Modell nur, wenn es im Test besser "
                         "war als das Basis-Modell; sonst das Basis-Modell. "
                         "Kitsumed = stärkeres Blasen-Modell mit echter Form "
                         "aus einer Maske (nur Blasen); Hybrid = kitsumed-"
                         "Blasen + SFX deines Modells. Beide brauchen das "
                         "Training-Setup und laden beim ersten Mal herunter."),
        "bp_model_auto": "Auto (bestes)",
        "bp_model_baseline": "Basis",
        "bp_model_finetuned": "Trainiert",
        "bp_model_kitsumed": "kitsumed (Blasen + Form)",
        "bp_model_hybrid": "Hybrid (kitsumed + SFX)",
        "bp_conf": "Bubbles",
        "bp_conf_tip": ("Empfindlichkeit: niedriger = mehr Boxen (mehr "
                        "Treffer, aber auch mehr falsche), höher = weniger, "
                        "sicherere Boxen."),
        "bp_sfxconf": "SFX",
        "bp_reset_tip": "Zurück zur automatischen Lesereihenfolge.",
        "bp_chk_text": "Bubbles müssen Text enthalten",
        "bp_chk_text_tip": ("Nur Heuristik: nur weiße Flächen mit Text darin "
                            "akzeptieren (Raw-Seiten). Für gecleante Seiten "
                            "ausschalten."),
        "bp_chk_sfx": "Auch freien Text finden (SFX)",
        "bp_chk_sfx_tip": ("Handgeschriebene SFX/Murmeln ohne Bubble finden "
                           "und als blaue Boxen hinzufügen."),
        "bp_rtl": "Manga (rechts-nach-links)",
        "bp_rtl_tip": ("Leserichtung: rechts-nach-links für Manga, ohne "
                       "Haken = links-nach-rechts für westliche Comics."),
        "bp_tile": "Genauer (langsamer)",
        "bp_tile_tip": ("Große Seiten in überlappenden Kacheln absuchen, "
                        "damit kleine SFX / Texte in voller Auflösung "
                        "gefunden werden. Auf schwachem PC oder Laptop "
                        "ausschalten für eine viel schnellere (aber gröbere) "
                        "Erkennung."),
        "bp_models": "Modelle…",
        "bp_models_tip": ("Zeigt, welche Erkennungs-Modelle installiert sind, "
                          "und öffnet den Ordner, in dem sie liegen."),
        "bp_models_title": "BubblR-Modelle",
        "bp_models_none": ("Noch kein AI-Ordner gesetzt — einmal eine "
                           "Erkennung starten und TypeR auf deinen "
                           "BubblR-ai/-Ordner zeigen lassen."),
        "bp_models_dir": "Modell-Ordner:",
        "bp_models_open": "Ordner öffnen",
        "bp_models_trainer": ("Nach dem Training im BubblR Model Trainer "
                              "liegen die Gewichte in "
                              "runs\\<name>\\weights\\best.pt. Diese nach "
                              "ONNX exportieren und hier als "
                              "bubblr-finetuned.onnx ablegen, um sie als "
                              "'finetuned' zu nutzen. 'auto' benutzt sie erst, "
                              "wenn eval.py sie promoted hat."),
        "bp_overlay_tip": ("Klick macht eine Box zur aktuellen Bubble; "
                           "Strg+Klick in gewünschter Reihenfolge "
                           "nummeriert neu; Rechtsklick entfernt eine "
                           "Box."),
        "bubble_of": "Bubble {cur} / {n}",
        "bubble_prev_tip": ("Vorherige Bubble (neu machen — Insert "
                            "ersetzt)."),
        "bubble_next_tip": "Nächste Bubble.",
        "panel_move_to": "Verschieben nach → {tab}",
        "panel_up": "Nach oben",
        "panel_down": "Nach unten",
        "panel_detach": "In Fenster lösen",
        "panel_reattach": "Zurück in Tab",
        "detach_host_hint": ("Abgelöste TypeR-Panels erscheinen hier. "
                             "Über ⋮ → Zurück in Tab zurückholen."),
        "panel_presets": "Presets",
        "panel_table": "Japanisch / Übersetzung",
        "panel_preview": "Vorschau",
        "panel_script": "Skript",
        "panel_nav": "Navigation",
        "panel_active": "Textfeld",
        "panel_font": "Schrift & Farbe",
        "panel_insert": "Einfügen",
        "panel_style_basic": "Stil & Ausrichtung",
        "panel_style_size": "Größe & Anpassung",
        "panel_style_outline": "Kontur",
        "panel_style_shadow": "Schatten",
        "panel_hyphenation": "Silbentrennung",
        "panel_bubblr_detect": "Erkennung",
        "panel_bubblr_overlay": "Bubble-Vorschau",
        "panel_setup_general": "Allgemein",
        "panel_shapr": "TextShapR",
        "panel_sfx": "SFX Helper",
        "fill_outline": "Kontur",
        "fill_outline_tip": ("Ringe um die Buchstaben, der innerste zuerst. "
                             "So viele du willst \u2014 jeder ist eine "
                             "weitere Kopie des Textes, eine Seite voll "
                             "davon l\u00e4sst sich also Zeit."),
        "fill_outline_add": "+ Noch eine Kontur",
        "fill_outline_n": "{n}.",
        "fill_outline_drop": "Diese Kontur entfernen",
        "panel_ai_setup": "Blasen-Erkennung",
        "ai_hint": ("Wo der Blasen-Erkenner liegt und was man ihm sagt. Ihn "
                    "benutzen \u201eBlasen suchen\u201c im Stapel-Fenster und "
                    "der BubblR-Tab \u2014 die Einstellungen stehen hier, damit "
                    "man sie erreicht, ohne den Tab einzuschalten."),
        "ai_dir_btn": "AI-Ordner w\u00e4hlen\u2026",
        "ai_dir_missing": ("Kein AI-Ordner gefunden \u2014 es gibt nur die "
                           "eingebaute Erkennung."),
        "bp_backend": "Erkennung:",
        "panel_layout_sizes": "Layout & Größen",
        "exp_section": "Experimentell",
        "enable_bubblr": "BubblR aktivieren (automatische Bubble-Erkennung)",
        "enable_shapr": "TextShapR aktivieren",
        "enable_sfx": "SFX-Tab aktivieren",
        "enable_fonts": "Schriften-Tab aktivieren",
        # --- Swap-Tab (Raws raus, Cleans rein) ---
        "enable_swap": "Swap-Tab aktivieren",
        "enable_swap_tip": ("Hebt fertiges Typesetting von den Raws auf die "
                           "gecleanten Seiten: Nur die unterste Ebene jeder .kra "
                           "wird ersetzt."),
        "enable_giongo": "Giongo-Tab aktivieren",
        "enable_giongo_tip": ("Soundeffekt eintippen und als gezeichneten "
                              "Manga-Schriftzug bekommen: automatische Art, "
                              "Gacha, Konturen, Schatten."),
        "sw_busy": "Seite {i} von {n}…",
        "sw_cancel": "Abbrechen",
        "sw_choose": "Wählen…",
        "sw_clean_folder": "Clean-Seiten:",
        "sw_col_clean": "Clean-Seite",
        "sw_col_status": "Was passieren wird",
        "sw_col_ts": "Typeset-Seite",
        "sw_done": "Fertig: {ok} übertragen, {fail} nicht.",
        "sw_exists": "übersprungen, schon vorhanden",
        "sw_intro": ("Hebt fertiges Typesetting von den Raws auf die "
                           "gecleanten Seiten: Jede .kra behält Text- und "
                           "Vektorebenen, nur die unterste Ebene wird durch die "
                           "Clean-Seite ersetzt."),
        "sw_no_out": "Erst einen Zielordner wählen.",
        "sw_none": "keine Clean-Seite",
        "sw_nothing": "Nichts zu übertragen.",
        "sw_out_folder": "Zielordner:",
        "sw_overwrite": "Vorhandene Dateien überschreiben",
        "sw_png": "Zusätzlich als PNG ausgeben (von Krita gerendert)",
        "sw_png_tip": ("Krita öffnet jede fertige Seite im Hintergrund und "
                           "exportiert sie. Langsamer, dafür kommt das Bild auch "
                           "als Vorschau in die .kra — der Explorer zeigt dann "
                           "nicht mehr das Raw."),
        "sw_ready": "{ok} Seite(n) bereit, {skip} ohne Clean.",
        "sw_replaced": "„{layer}“ ersetzt durch {clean}",
        "sw_replaced_layers": "„{layer}“ ersetzt durch {count} Ebene(n) aus {clean}",
        "sw_run": "Übertragen",
        "sw_same_folder": ("Der Zielordner darf nicht der Typeset- oder "
                           "Clean-Ordner sein."),
        "sw_scale": "Clean auf Leinwandgröße skalieren",
        "sw_scale_tip": ("Ohne Haken wird ein Clean mit anderer Größe "
                           "abgelehnt, damit nichts unbemerkt verzerrt wird. Ein "
                           "Clean, das selbst eine .kra ist, kann nie skaliert "
                           "werden."),
        "sw_scaled_note": " (skaliert)",
        "sw_st_aspect": "Seitenverhältnis passt nicht ({cw}x{ch} vs {w}x{h})",
        "sw_st_no_clean": "keine Clean-Seite",
        "sw_st_ok": "OK – ersetzt „{layer}“",
        "sw_st_ok_layers": "OK – ersetzt „{layer}“ durch {count} Ebene(n)",
        "sw_st_scaled": "skaliert {cw}x{ch} -> {w}x{h}, ersetzt „{layer}“",
        "sw_st_size": "Größe {cw}x{ch} != {w}x{h} – Skalieren einschalten",
        "sw_st_size_kra": ("Größe {cw}x{ch} != {w}x{h} – eine Clean-.kra kann "
                           "nicht skaliert werden"),
        "sw_st_unreadable": "Clean-Bild nicht lesbar",
        "sw_ts_folder": "Typeset-Seiten (.kra):",
        "enable_balloon": "Blasen-Werkzeuge aktivieren (Form + Blase einfügen)",
        "enable_patterns": "Muster-Füllungen aktivieren (experimentell)",
        "enable_texttypes": "Textarten aktivieren (experimentell)",
        "enable_balloon_tip": "Zeigt das Panel „Sprechblase“ im Type-Tab: das "
                              "Formen-Dropdown, den Schwanz-Haken und „Blase "
                              "einfügen“. Standardmäßig aus — meist sind die "
                              "Blasen auf der Seite ja schon gezeichnet.",
        "bp_hint": ("BubblR markiert nur die Bubbles. Den Text schreibst du "
                    "im Type-Tab — Insert füllt die aktuelle Bubble und geht "
                    "weiter; ◀/▶ dort machen eine Bubble neu."),
        "customize_layout": "Layout anpassen (Tabs umbenennen && umordnen)",
        "customize_hint": ("Tabs ziehen zum Umordnen; Doppelklick auf einen "
                           "Tab zum Umbenennen. Panels lassen sich in einem "
                           "späteren Update zwischen Tabs verschieben."),
        "layout_reset": "Layout zurücksetzen",
        "layout_reset_done": "Layout auf Standard zurückgesetzt.",
        "tab_rename_title": "Tab umbenennen",
        "tab_rename_prompt": "Tab-Name (leer = Standard):",
        "bp_place_next": "Platzieren && weiter",
        "bp_place_next_tip": ("Zeile der aktuellen Bubble einfügen und zur "
                              "nächsten offenen Bubble springen — der "
                              "Insert-Rhythmus des Type-Tabs."),
        "bp_selfollow": "Auswahl folgt aktueller Bubble",
        "bp_selfollow_tip": ("Das Rechteck der aktuellen Bubble wird zur "
                             "Krita-Auswahl, damit auch Insert/TextShapR "
                             "vom Type-Tab darauf arbeiten. Aus: deine "
                             "Auswahl wird nie angefasst."),
        "bp_sfx_db": "SFX-Wörter…",
        "bp_sfx_db_tip": ("Wortschatz, mit dem SFX-Zeilen im Skript erkannt "
                          "werden (damit sie keine Bubbles verbrauchen, "
                          "solange SFX-Boxen ignoriert werden). Ein Wort "
                          "pro Zeile; Dehnungen wie GOGOGOGO werden "
                          "automatisch erkannt."),
        "bp_sfx_dlg_hint": ("Eigene SFX-Wörter, eins pro Zeile (ergänzt die "
                            "eingebaute Liste):"),
        "bp_src_sfx_suffix": ", {n} SFX übersprungen",
        "st_bp_all_done": "Alle zugeordneten Zeilen sind platziert.",
        "bp_src_page": "Zeilen: Seite {page} ({n} Einheiten)",
        "bp_src_all": "Zeilen: ganzes Skript ({n} Einheiten)",
        "bp_col_num": "#",
        "bp_col_text": "Text",
        "bp_col_style": "Stil",
        "bp_up_tip": "Markierte Zeile nach oben schieben (vorherige Box).",
        "bp_down_tip": "Markierte Zeile nach unten schieben (nächste Box).",
        "bp_gap_add_tip": ("Lücke einfügen: diese Box bekommt keine Zeile; "
                           "die folgenden Zeilen rutschen nach unten."),
        "bp_gap_rm_tip": ("Lücke entfernen: diese Box bekommt die nächste "
                          "Zeile; die folgenden rutschen nach oben."),
        "bp_assign": "Aktuellen Stil zuweisen",
        "bp_assign_tip": ("Speichert den aktuellen Stil (Schrift, Stil-Tab, "
                          "Preset) auf den markierten Zeilen – diese Bubbles "
                          "behalten ihn beim Platzieren, alle anderen nutzen "
                          "den dann aktiven Stil."),
        "bp_unassign": "Aktuellen Stil verwenden",
        "bp_unassign_tip": ("Entfernt den gespeicherten Stil von den "
                            "markierten Zeilen; sie folgen wieder dem "
                            "aktiven Stil (Auto-Charakter-Stile werden nicht "
                            "erneut gesetzt)."),
        "bp_place": "Alle platzieren",
        "bp_place_sel": "Markierte platzieren",
        "bp_export": "Trainingsbeispiel exportieren",
        "bp_export_tip": ("Diese Seite + die korrigierten Boxen als "
                          "KI-Trainingsbeispiel im dataset des ai-Ordners "
                          "speichern."),
        "bp_pick_ai": "BubblR-'ai'-Ordner auswählen",
        "st_bp_no_script": "Bitte zuerst ein Skript im Type-Tab laden.",
        "st_size_manual": ("Auto-Größe aus \u2013 die Größe gehört jetzt "
                           "dir. In TextShapR wieder einschaltbar."),
        "bw_size": "Größe",
        "bw_p_mismatch": ("{k} Zeile(n) passen nicht zur Größe der Blase, in "
                          "die sie kämen \u2013 eine lange Zeile in einer "
                          "kleinen Blase sieht so aus, wenn eine Paarung um "
                          "eins verrutscht ist. Die Anzahl allein sieht das "
                          "nicht."),
        "bw_size_to": "bis",
        "bw_size_tip": ("Der Bereich, aus dem ein Seitenlauf die Größe "
                        "wählen darf. Die Größe im Style-Tab gilt der Zeile, "
                        "die du gerade tippst, und hat hier nichts zu sagen. "
                        "Eine Blase, in die nicht einmal die kleinste Größe "
                        "passt, bleibt für dich liegen."),
        "st_bp_unsupported": ("Nicht unterstütztes Bild: {model}/{depth} – "
                              "nur 8-Bit-RGBA- oder Graustufen-Dokumente "
                              "funktionieren."),
        "st_bp_detected": "{n} Box(en) erkannt.",
        "st_bp_none": "Keine Bubbles erkannt.",
        "st_bp_mismatch": ("Achtung: {b} Boxen, aber {u} Skriptzeilen – nur "
                           "passende Paare werden platziert."),
        "st_bp_no_sel": "Keine Auswahl – bitte zuerst eine Bubble auswählen.",
        "st_bp_added": "Box {n} aus der Auswahl hinzugefügt.",
        "st_bp_added_n": ("{k} Boxen aus der Auswahl hinzugefügt "
                          "({n} insgesamt)."),
        "st_bp_renumbered": "Neue Reihenfolge übernommen.",
        "st_bp_order_mode": ("Reihenfolge festlegen: Bubbles in Lesereihen"
                             "folge anklicken."),
        "st_bp_sfx_mode": ("SFX markieren: Box anklicken, um zwischen "
                           "Bubble und SFX zu wechseln."),
        "st_bp_shape_mode": ("Form wechseln: Box anklicken, um sie rund / "
                             "eckig zu schalten."),
        "st_bp_edit_mode": ("Boxen bearbeiten: leer ziehen = neu, Box "
                            "ziehen = verschieben, Ecke = Größe, Rechtsklick "
                            "= löschen."),
        "st_bp_panels_wait": "Panels werden erkannt (Magi)…",
        "st_bp_panels": "Nach {n} Panel(s) neu geordnet.",
        "st_bp_style_set": "Stil auf {n} Zeile(n) gespeichert.",
        "st_bp_style_cleared": "Gespeicherter Stil von {n} Zeile(n) entfernt.",
        "st_bp_no_rows": "Bitte zuerst Zeile(n) in der Tabelle markieren.",
        "st_bp_placed": "{n} Zeile(n) platziert.",
        "st_bp_ai_missing": ("KI-Backend nicht gefunden – einmalig "
                             "ai\\setup.ps1 ausführen und den 'ai'-Ordner "
                             "auswählen."),
        "st_bp_ai_error": "KI-Erkennung fehlgeschlagen: {msg}",
        "st_bp_exported": "Trainingsbeispiel gespeichert: {name}",
        "st_bp_export_none": "Nichts zu exportieren – erst Boxen erkennen.",
        "view_bubblr": "BubblR-Vorschau",
        "view_bmap": "BubblR-Tabelle",
    },
    # Core localization for additional UI languages; any key not listed here
    # falls back to English via _tr().
    "es": {
        "title": "TypeR para Krita",
        "language": "Idioma:",
        "load_btn": "Cargar guion (.docx / .xlsx / .odt / .txt)",
        "script_label": "Guion (carga un archivo o pega directamente):",
        "skip_empty": "Omitir líneas vacías",
        "analyze_btn": "Analizar · emparejar JP↔EN",
        "align_label": "Japonés  ↔  Traducción   (clic para elegir la línea)",
        "col_source": "Japonés (origen)",
        "col_translation": "Traducción",
        "prev": "◀ Atrás",
        "next": "Siguiente ▶",
        "reset_btn": "Reiniciar progreso",
        "font": "Fuente:",
        "style": "Estilo:",
        "bold": "Negrita",
        "italic": "Cursiva",
        "underline": "Subrayado",
        "align": "Alineación:",
        "align_left": "Izquierda",
        "align_center": "Centro",
        "align_right": "Derecha",
        "valign_label": "Vertical:",
        "valign_top": "Arriba",
        "valign_middle": "Centro",
        "valign_bottom": "Abajo",
        "case_label": "Mayúsculas:",
        "case_none": "Normal",
        "case_upper": "MAYÚSCULAS",
        "case_lower": "minúsculas",
        "tidy": "Tipografía",
        "round": "Globo redondo (elipse)",
        "vertical": "Texto vertical (tategaki)",
        "shadow": "Sombra",
        "outline": "Contorno",
        "auto": "Ajustar a la selección (tamaño + salto)",
        "hyphenate": "Dividir palabras largas",
        "hyph_lang": "Idioma de división:",
        "size_max": "Tamaño máx. (px):",
        "size_fixed": "Tamaño (px):",
        "color_btn": "Color …",
        "padding": "Margen interior (%):",
        "spacing": "Interlineado (%):",
        "page_jump": "Ir a la página:",
        "insert_btn": "Insertar traducción  ⏎  (y siguiente)",
    },
    "fr": {
        "title": "TypeR pour Krita",
        "language": "Langue :",
        "load_btn": "Charger le script (.docx / .xlsx / .odt / .txt)",
        "script_label": "Script (chargez un fichier ou collez directement) :",
        "skip_empty": "Ignorer les lignes vides",
        "analyze_btn": "Analyser · associer JP↔EN",
        "align_label": "Japonais  ↔  Traduction   (clic pour choisir la ligne)",
        "col_source": "Japonais (source)",
        "col_translation": "Traduction",
        "prev": "◀ Retour",
        "next": "Suivant ▶",
        "reset_btn": "Réinitialiser la progression",
        "font": "Police :",
        "style": "Style :",
        "bold": "Gras",
        "italic": "Italique",
        "underline": "Souligné",
        "align": "Alignement :",
        "align_left": "Gauche",
        "align_center": "Centré",
        "align_right": "Droite",
        "valign_label": "Vertical :",
        "valign_top": "Haut",
        "valign_middle": "Milieu",
        "valign_bottom": "Bas",
        "case_label": "Casse :",
        "case_none": "Normal",
        "case_upper": "MAJUSCULES",
        "case_lower": "minuscules",
        "tidy": "Typographie",
        "round": "Bulle ronde (ellipse)",
        "vertical": "Texte vertical (tategaki)",
        "shadow": "Ombre",
        "outline": "Contour",
        "auto": "Ajuster à la sélection (taille + retour)",
        "hyphenate": "Couper les mots longs",
        "hyph_lang": "Langue de césure :",
        "size_max": "Taille max. (px) :",
        "size_fixed": "Taille (px) :",
        "color_btn": "Couleur …",
        "padding": "Marge intérieure (%) :",
        "spacing": "Interligne (%) :",
        "page_jump": "Aller à la page :",
        "insert_btn": "Insérer la traduction  ⏎  (et suivant)",
    },
    "pt": {
        "title": "TypeR para Krita",
        "language": "Idioma:",
        "load_btn": "Carregar roteiro (.docx / .xlsx / .odt / .txt)",
        "script_label": "Roteiro (carregue um arquivo ou cole direto):",
        "skip_empty": "Ignorar linhas vazias",
        "analyze_btn": "Analisar · parear JP↔EN",
        "align_label": "Japonês  ↔  Tradução   (clique para escolher a linha)",
        "col_source": "Japonês (origem)",
        "col_translation": "Tradução",
        "prev": "◀ Voltar",
        "next": "Próximo ▶",
        "reset_btn": "Reiniciar progresso",
        "font": "Fonte:",
        "style": "Estilo:",
        "bold": "Negrito",
        "italic": "Itálico",
        "underline": "Sublinhado",
        "align": "Alinhamento:",
        "align_left": "Esquerda",
        "align_center": "Centro",
        "align_right": "Direita",
        "valign_label": "Vertical:",
        "valign_top": "Topo",
        "valign_middle": "Meio",
        "valign_bottom": "Base",
        "case_label": "Caixa:",
        "case_none": "Normal",
        "case_upper": "MAIÚSCULAS",
        "case_lower": "minúsculas",
        "tidy": "Tipografia",
        "round": "Balão redondo (elipse)",
        "vertical": "Texto vertical (tategaki)",
        "shadow": "Sombra",
        "outline": "Contorno",
        "auto": "Ajustar à seleção (tamanho + quebra)",
        "hyphenate": "Hifenizar palavras longas",
        "hyph_lang": "Idioma da hifenização:",
        "size_max": "Tamanho máx. (px):",
        "size_fixed": "Tamanho (px):",
        "color_btn": "Cor …",
        "padding": "Margem interna (%):",
        "spacing": "Entrelinha (%):",
        "page_jump": "Ir para a página:",
        "insert_btn": "Inserir tradução  ⏎  (e próximo)",
    },
    "it": {
        "title": "TypeR per Krita",
        "language": "Lingua:",
        "load_btn": "Carica script (.docx / .xlsx / .odt / .txt)",
        "script_label": "Script (carica un file o incolla direttamente):",
        "skip_empty": "Salta righe vuote",
        "analyze_btn": "Analizza · abbina JP↔EN",
        "align_label": "Giapponese  ↔  Traduzione   (clic per scegliere la riga)",
        "col_source": "Giapponese (origine)",
        "col_translation": "Traduzione",
        "prev": "◀ Indietro",
        "next": "Avanti ▶",
        "reset_btn": "Azzera avanzamento",
        "font": "Carattere:",
        "style": "Stile:",
        "bold": "Grassetto",
        "italic": "Corsivo",
        "underline": "Sottolineato",
        "align": "Allineamento:",
        "align_left": "Sinistra",
        "align_center": "Centro",
        "align_right": "Destra",
        "valign_label": "Verticale:",
        "valign_top": "Alto",
        "valign_middle": "Centro",
        "valign_bottom": "Basso",
        "case_label": "Maiuscole:",
        "case_none": "Normale",
        "case_upper": "MAIUSCOLO",
        "case_lower": "minuscolo",
        "tidy": "Tipografia",
        "round": "Nuvoletta tonda (ellisse)",
        "vertical": "Testo verticale (tategaki)",
        "shadow": "Ombra",
        "outline": "Contorno",
        "auto": "Adatta alla selezione (dimensione + a capo)",
        "hyphenate": "Sillaba le parole lunghe",
        "hyph_lang": "Lingua sillabazione:",
        "size_max": "Dimensione max (px):",
        "size_fixed": "Dimensione (px):",
        "color_btn": "Colore …",
        "padding": "Margine interno (%):",
        "spacing": "Interlinea (%):",
        "page_jump": "Vai alla pagina:",
        "insert_btn": "Inserisci traduzione  ⏎  (e avanti)",
    },
}

LANG_ORDER = [("en", "English"), ("de", "Deutsch"), ("es", "Español"),
              ("fr", "Français"), ("pt", "Português"), ("it", "Italiano")]


# ---------------------------------------------------------------------------
# File readers  (pure standard library, no dependencies)
# ---------------------------------------------------------------------------

def _local(tag):
    """Return a tag name without its XML namespace, e.g. '{...}p' -> 'p'."""
    return tag.rsplit('}', 1)[-1]


def _decode_bytes(data):
    """Decode bytes to text without ever failing.

    Order: UTF-8 (with/without BOM), then Windows-1252, finally latin-1.
    latin-1 can map every byte and therefore never raises an exception, so a
    "character not readable" error can never occur.
    """
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _read_plain(path):
    with open(path, "rb") as fh:
        return _decode_bytes(fh.read())


def _read_docx(path):
    """Extract text from a .docx file.

    A .docx is a ZIP; the body text lives in word/document.xml. Standalone
    paragraphs <w:p> become one line each (<w:tab> -> tab, <w:br>/<w:cr> -> line
    break, as before).

    A TABLE is read COLUMN-AWARE: every row becomes one line whose cells are
    separated by a TAB. That lets a two-column "source | translation" script be
    paired by column (see langpair.split_columns), which works for ANY source
    language – not only Japanese. Inside a cell, tabs/breaks become spaces so a
    real TAB only ever marks a column boundary.
    """
    with zipfile.ZipFile(path) as zf:
        raw = zf.read("word/document.xml")
    root = ET.fromstring(raw)

    def para_text(p, cell):
        buf = []
        for node in p.iter():
            name = _local(node.tag)
            if name == "t":
                if node.text:
                    buf.append(node.text)
            elif name == "tab":
                buf.append(" " if cell else "\t")
            elif name in ("br", "cr"):
                buf.append(" " if cell else "\n")
        return "".join(buf)

    def cell_text(tc):
        # a cell may hold several paragraphs; join them with a space and keep it
        # free of tabs/newlines so the row stays a clean TAB-separated record
        ps = [n for n in tc.iter() if _local(n.tag) == "p"]
        return " ".join(para_text(p, True).strip() for p in ps).strip()

    lines = []

    def walk(parent):
        for child in parent:
            name = _local(child.tag)
            if name == "tbl":
                for tr in child:
                    if _local(tr.tag) != "tr":
                        continue
                    cells = [cell_text(tc) for tc in tr
                             if _local(tc.tag) == "tc"]
                    if cells:
                        lines.append("\t".join(cells))
            elif name == "p":
                lines.append(para_text(child, False))
            else:
                walk(child)            # descend into <w:body>, content controls …

    walk(root)
    return "\n".join(lines)


def _read_odt(path):
    """Extract text from a .odt file (LibreOffice / OpenOffice).

    A .odt is also a ZIP; the content lives in content.xml. Paragraphs are
    <text:p> / <text:h>; line break <text:line-break>, tab <text:tab>,
    multiple spaces <text:s>.
    """
    with zipfile.ZipFile(path) as zf:
        raw = zf.read("content.xml")
    root = ET.fromstring(raw)

    def collect(elem, out):
        # text of this node
        if elem.text:
            out.append(elem.text)
        for child in elem:
            name = _local(child.tag)
            if name == "line-break":
                out.append("\n")
            elif name == "tab":
                out.append("\t")
            elif name == "s":
                count = 1
                for k, v in child.attrib.items():
                    if _local(k) == "c":
                        try:
                            count = int(v)
                        except ValueError:
                            count = 1
                out.append(" " * count)
            else:
                collect(child, out)
            if child.tail:
                out.append(child.tail)

    lines = []
    for para in root.iter():
        if _local(para.tag) in ("p", "h"):
            out = []
            collect(para, out)
            lines.append("".join(out))
    return "\n".join(lines)


def _col_index(ref):
    """Column number from a cell reference such as 'B2' -> 2."""
    idx = 0
    for ch in ref:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return idx


def _read_xlsx(path):
    """Extract text from an Excel file (.xlsx).

    A .xlsx is a ZIP of XML. Text is usually stored in xl/sharedStrings.xml and
    referenced from the cells by an index. Every non-empty cell becomes its own
    line (row by row, left to right). If Japanese sits in one column and English
    in the next, that produces source/translation back to back - exactly what
    the later JP/EN pairing expects.
    """
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()

        shared = []
        if "xl/sharedStrings.xml" in names:
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot:
                if _local(si.tag) != "si":
                    continue
                parts = [t.text for t in si.iter()
                         if _local(t.tag) == "t" and t.text]
                shared.append("".join(parts))

        sheets = sorted(n for n in names
                        if n.startswith("xl/worksheets/") and n.endswith(".xml"))
        if not sheets:
            return ""
        wroot = ET.fromstring(zf.read(sheets[0]))

        lines = []
        for row in wroot.iter():
            if _local(row.tag) != "row":
                continue
            cells = []
            for c in row:
                if _local(c.tag) != "c":
                    continue
                col = _col_index(c.attrib.get("r", ""))
                ctype = c.attrib.get("t", "")
                val = ""
                if ctype == "s":
                    for ch in c:
                        if _local(ch.tag) == "v" and ch.text is not None:
                            try:
                                val = shared[int(ch.text)]
                            except (ValueError, IndexError):
                                val = ""
                            break
                elif ctype == "inlineStr":
                    val = "".join(t.text for t in c.iter()
                                  if _local(t.tag) == "t" and t.text)
                else:
                    for ch in c:
                        if _local(ch.tag) in ("v", "t") and ch.text is not None:
                            val = ch.text
                            break
                cells.append((col, val))
            cells.sort(key=lambda cv: cv[0])
            # one line per ROW, columns separated by a TAB, so a 2-column
            # source/translation sheet is paired by column (works for any source
            # language). Single-cell rows stay a plain line.
            vals = [("" if val is None else str(val)) for _col, val in cells]
            while vals and vals[-1].strip() == "":
                vals.pop()
            if not vals:
                continue
            lines.append("\t".join(vals) if len(vals) >= 2 else vals[0])
        return "\n".join(lines)


def _read_xlsx_grid(path):
    """Read an .xlsx as a list of rows, each a list of cell strings (missing
    cells filled with ""). Unlike `_read_xlsx` (which flattens to text for the
    script parser) this keeps the row/column layout, so a character/style
    font-guide sheet can be turned into presets."""
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot:
                if _local(si.tag) != "si":
                    continue
                parts = [t.text for t in si.iter()
                         if _local(t.tag) == "t" and t.text]
                shared.append("".join(parts))
        sheets = sorted(n for n in names
                        if n.startswith("xl/worksheets/") and n.endswith(".xml"))
        if not sheets:
            return []
        wroot = ET.fromstring(zf.read(sheets[0]))
        grid = []
        for row in wroot.iter():
            if _local(row.tag) != "row":
                continue
            cells, maxcol = {}, -1
            for c in row:
                if _local(c.tag) != "c":
                    continue
                col = _col_index(c.attrib.get("r", ""))
                ctype = c.attrib.get("t", "")
                val = ""
                if ctype == "s":
                    for ch in c:
                        if _local(ch.tag) == "v" and ch.text is not None:
                            try:
                                val = shared[int(ch.text)]
                            except (ValueError, IndexError):
                                val = ""
                            break
                elif ctype == "inlineStr":
                    val = "".join(t.text for t in c.iter()
                                  if _local(t.tag) == "t" and t.text)
                else:
                    for ch in c:
                        if _local(ch.tag) in ("v", "t") and ch.text is not None:
                            val = ch.text
                            break
                cells[col] = "" if val is None else str(val)
                maxcol = max(maxcol, col)
            grid.append([cells.get(i, "") for i in range(maxcol + 1)])
        return grid


def read_script(path):
    """Read a script file and return it as plain text (newline separated).

    Deliberately raises a clear, readable exception only on real problems
    (missing file, old .doc/.xls format), never because of individual
    characters.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return _read_docx(path)
    if ext == ".odt":
        return _read_odt(path)
    if ext in (".xlsx", ".xlsm"):
        return _read_xlsx(path)
    if ext == ".pdf":
        # rows come back tab separated, which is what pair_lines() reads as
        # source<TAB>translation - a JP/EN table arrives already paired
        return PDF.read_pdf(path)
    if ext == ".doc":
        raise OldDocError(".doc")
    if ext == ".xls":
        raise OldDocError(".xls")
    # treat .txt, .md and everything else as plain text
    return _read_plain(path)


# ---------------------------------------------------------------------------
# Line management
# ---------------------------------------------------------------------------

def split_lines(text, skip_empty):
    """Split text into lines. \r\n and \r are normalized."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if skip_empty:
        lines = [ln for ln in lines if ln.strip() != ""]
    return lines


# ---------------------------------------------------------------------------
# Insert a text layer into Krita
# ---------------------------------------------------------------------------

def _advance(fm, s):
    """Pixel width of a string (with a fallback for older Qt versions)."""
    try:
        return fm.horizontalAdvance(s)
    except AttributeError:
        return fm.width(s)


def _make_measurer(family, line_spacing, bold=False, italic=False):
    """measurer(px) -> (width_of, space_w, line_h, ascent, descent) via Qt.

    Bold/italic feed into the measurement so that auto-fit accounts for the
    actual (e.g. wider, bold) text width. width_of accepts a string OR a Word
    object (layout): for a Word the bold runs are measured individually with
    the matching (normal or bold) metric, so partially bold text wraps
    correctly."""
    def measurer(px):
        px = max(1, int(round(px)))
        fn = QFont(family)
        fn.setPixelSize(px)
        fn.setBold(bold)
        fn.setItalic(italic)
        fm = QFontMetricsF(fn)
        fb = QFont(family)
        fb.setPixelSize(px)
        fb.setBold(True)
        fb.setItalic(italic)
        fmb = QFontMetricsF(fb)
        space_w = _advance(fm, " ")
        line_h = fm.height() * line_spacing

        def width_of(x):
            runs = getattr(x, "runs", None)
            if runs is None:
                if isinstance(x, (list, tuple)):
                    runs = x          # a plain run list [(text, bold), ...]
                else:
                    return _advance(fm, x)   # a plain string
            tot = 0.0
            for run in runs:
                tot += _advance(fmb if (bold or run[1]) else fm, run[0])
            return tot

        return width_of, space_w, line_h, fm.ascent(), fm.descent()
    return measurer


def _style_rings(o):
    """The rings a settings dict wants, innermost first.

    `rings` when it has one, the two old fields otherwise - which is
    what every style saved before this still carries, and what a preset
    written by an older version hands back.
    """
    if not o.get("outline"):
        return []
    if o.get("rings"):
        return OL.normalise(o["rings"])
    return OL.from_legacy(o.get("outline_color"), o.get("outline_px", 0.0),
                          o.get("outline2_color"), o.get("outline2_px", 0.0))


def _hex(color):
    # a ring's colour travels as a QColor from the style and as a hex
    # string from a saved one; both end up here, and one of them is
    # already the answer
    if isinstance(color, str):
        return color
    return "#{:02x}{:02x}{:02x}".format(color.red(), color.green(), color.blue())


def _text_element(text_lines, line_pos, block_start, line_h, font_px, family,
                  fill_hex, stroke_hex=None, stroke_w=0.0,
                  bold=False, italic=False, underline=False, dx=0.0, dy=0.0,
                  vertical=False, ligatures=True, run_colors=False):
    """text_lines: list of run lists ([(subtext, bold, colour), ...] per line).

    Horizontal: `line_pos` is the absolute LEFT x of each line and `block_start`
    the baseline y of the first line; lines step downwards by line_h.
    Vertical (tategaki): the axes swap. `line_pos` is the absolute TOP y of each
    column and `block_start` the center x of the first column; columns step
    LEFTWARDS by line_h, because writing-mode 'vertical-rl' starts at the right.

    Lines are pre-centered/-aligned, so the element uses the default 'start'
    anchor – Krita's text tool keeps that absolute position when the shape is
    edited (a 'middle'/'end' anchor would be dropped and the text would snap to
    the corner). dx/dy shift the whole block (used for the offset shadow copy).
    Bold runs get font-weight='bold'.

    With `run_colors`, a run that carries its own colour gets its own `fill`.
    Only the top (fill) copy passes it: the shadow and outline copies are the
    same text underneath in their own colour, and a coloured word must not
    drag its colour into its shadow."""
    tspans = []
    for i, runs in enumerate(text_lines):
        if not runs:
            continue
        if vertical:
            x = block_start - i * line_h + dx
            y = line_pos[i] + dy
        else:
            x = line_pos[i] + dx
            y = block_start + dy + i * line_h
        first = True
        for run in runs:
            txt, rb, rc = L.as_run(run)
            weight = "bold" if (bold or rb) else "normal"
            own = ''
            if run_colors and rc and rc != fill_hex:
                own = ' fill="{c}"'.format(c=xml_escape(rc))
            if first:
                tspans.append(
                    '<tspan x="{x:.2f}" y="{y:.2f}" font-weight="{w}"{own}>'
                    "{txt}</tspan>".format(
                        x=x, y=y, w=weight, own=own, txt=xml_escape(txt)))
                first = False
            else:
                tspans.append(
                    '<tspan font-weight="{w}"{own}>{txt}</tspan>'.format(
                        w=weight, own=own, txt=xml_escape(txt)))
    attrs = (
        'text-anchor="start" fill="{fill}" '
        'font-family="{fam}" font-size="{size}"'
    ).format(fill=fill_hex, fam=xml_escape(family), size=int(round(font_px)))
    if vertical:
        # Krita parses both as plain presentation attributes
        # (KoSvgTextProperties::parseSvgTextAttribute); 'upright' is what stacks
        # Latin letters instead of rotating them onto their side.
        attrs += ' writing-mode="vertical-rl" text-orientation="upright"'
    if italic:
        attrs += ' font-style="italic"'
    if underline:
        attrs += ' text-decoration="underline"'
    if not ligatures:
        # Manga lettering usually wants ligatures OFF: "fi"/"fl" fusing looks
        # wrong in hand-lettered fonts. Krita's SVG text parses this
        # (KoSvgText::parseFontFeatureLigatures) and "none" disables all.
        attrs += ' font-variant-ligatures="none"'
    if stroke_hex is not None and stroke_w > 0:
        attrs += (
            ' stroke="{s}" stroke-width="{w:.2f}" '
            'stroke-linejoin="round" stroke-linecap="round"'
        ).format(s=stroke_hex, w=stroke_w)
    return "<text {attrs}>{spans}</text>".format(attrs=attrs, spans="".join(tspans))


def _build_svg(text_lines, line_pos, block_start, font_px, family, color, line_h,
               img_w, img_h,
               outline=False, outline_color=None, outline_px=0.0,
               bold=False, italic=False, underline=False,
               shadow=False, shadow_color=None, shadow_dx=0.0, shadow_dy=0.0,
               vertical=False, ligatures=True,
               outline2_color=None, outline2_px=0.0, rings=None):
    """SVG with optional shadow, optional (double) outline and style (bold/
    italic/underline). Alignment is baked into `line_pos` (per-line absolute
    position along the line axis) and the text uses the default 'start' anchor,
    so the inserted shape keeps its position when edited with Krita's text tool.
    See _text_element for what line_pos/block_start mean per writing direction.

    Bottom-to-top order: shadow, 2nd (outer) outline, outline, fill.
    Everything is drawn as extra text copies so it works independently of the
    renderer (no filter/paint-order needed).
    """
    fill_hex = _hex(color)
    # Any number of rings, innermost first - the two old arguments are
    # simply its first two entries when no list is handed over. Turning
    # the outline off turns all of them off: they are one feature.
    rings = OL.normalise(
        rings if rings is not None
        else OL.from_legacy(outline_color, outline_px,
                            outline2_color, outline2_px)) if outline else []
    body = ""
    if shadow and shadow_color is not None and (shadow_dx or shadow_dy):
        sh = _hex(shadow_color)
        # the shadow takes the WIDEST ring so it keeps the full silhouette
        sw = OL.widest(rings)
        body += _text_element(text_lines, line_pos, block_start, line_h, font_px,
                              family, fill_hex=sh,
                              stroke_hex=(sh if sw > 0 else None), stroke_w=sw,
                              bold=bold, italic=italic, underline=underline,
                              dx=shadow_dx, dy=shadow_dy, vertical=vertical,
                              ligatures=ligatures)
    # widest first: each ring is a copy of the whole text stroked at its
    # own width, so a narrow one laid down first would be buried
    for _col, _w in OL.draw_order(rings):
        _c = _hex(_col)
        body += _text_element(text_lines, line_pos, block_start, line_h, font_px,
                              family, fill_hex=_c, stroke_hex=_c, stroke_w=_w,
                              bold=bold, italic=italic, underline=underline,
                              vertical=vertical, ligatures=ligatures)
    body += _text_element(text_lines, line_pos, block_start, line_h, font_px,
                          family, fill_hex=fill_hex,
                          bold=bold, italic=italic, underline=underline,
                          vertical=vertical, ligatures=ligatures,
                          run_colors=True)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" '
        'width="{w}" height="{h}">{body}</svg>'
    ).format(w=img_w, h=img_h, body=body)


def _text_path(text_lines, line_pos, block_start, font_px, family, line_h,
               bold, italic):
    """Build one QPainterPath covering the whole (multi-line, per-run bold)
    block, positioned in DOCUMENT coordinates exactly like _build_svg — so the
    raster render lands where the vector one would. Returns (path, underlines)
    with `underlines` a list of (x0, x1, y) baselines for optional underlining."""
    px = max(1, int(round(font_px)))
    path = QPainterPath()
    underlines = []
    for i, runs in enumerate(text_lines):
        x = float(line_pos[i])
        baseline = block_start + i * line_h
        x0 = x
        # a line is a run list [(text, bold), ...]; fall back to a plain string
        seq = runs if isinstance(runs, (list, tuple)) else [(str(runs), False)]
        for (t, b) in (L.as_run(r)[:2] for r in seq):
            f = QFont(family)
            f.setPixelSize(px)
            f.setItalic(italic)
            f.setBold(bool(bold or b))
            path.addText(x, baseline, f, t)
            x += _advance(QFontMetricsF(f), t)
        underlines.append((x0, x, baseline))
    return path, underlines


def _scaled_pattern_brush(pattern_img, scale):
    """A QBrush that tiles `pattern_img` (a QImage) scaled by `scale` percent."""
    s = max(0.05, float(scale) / 100.0)
    w = max(1, int(round(pattern_img.width() * s)))
    h = max(1, int(round(pattern_img.height() * s)))
    pm = QPixmap.fromImage(pattern_img).scaled(
        w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return QBrush(pm)


def _fit_pattern_brush(pattern_img, x, y, w, h):
    """A QBrush that lays `pattern_img` over that box once, without tiling.

    A gradient is one picture of a fade. Tiled, the fade starts over
    every tile width, which is a stripe pattern and not a gradient. Laid
    over the text's own bounding box it means what it looks like: dark
    at one end of the words, light at the other.
    """
    iw = max(1, pattern_img.width())
    ih = max(1, pattern_img.height())
    brush = QBrush(QPixmap.fromImage(pattern_img))
    t = QTransform()
    t.translate(float(x), float(y))
    t.scale(max(1.0, float(w)) / iw, max(1.0, float(h)) / ih)
    brush.setTransform(t)
    return brush


def _fill_brush(pattern_img, scale, stretch, rect):
    """The brush a pattern fill paints with: fitted when it is a gradient."""
    if stretch:
        return _fit_pattern_brush(pattern_img, rect.x(), rect.y(),
                                  rect.width(), rect.height())
    return _scaled_pattern_brush(pattern_img, scale)


def presets_to_table(chars, header_of, default_char="(default)"):
    """Build a fonts MATRIX for ONE manga, like the user's own sheet: the first
    column is the character, then one column per purpose (preset name) used in
    the manga, and each cell holds the font that character uses for that purpose
    (blank if none). Purpose columns are ordered most-used first. Pure (no Qt),
    so it is unit-testable. Returns (headers, rows)."""
    counts = {}
    for presets in (chars or {}).values():
        for name in (presets or {}):
            counts[name] = counts.get(name, 0) + 1
    purposes = sorted(counts, key=lambda n: (-counts[n], str(n).lower()))
    headers = [header_of("col_character")] + purposes
    rows = []
    for char in sorted(chars or {}, key=lambda s: str(s).lower()):
        presets = chars[char] or {}
        row = [char if str(char).strip() else default_char]
        for p in purposes:
            cfg = presets.get(p)
            if cfg is None:
                row.append("")
            else:
                font = cfg.get("font", "") if isinstance(cfg, dict) else cfg
                row.append(font or "")
        rows.append(row)
    return headers, rows


def _render_text_raster(text_lines, line_pos, block_start, font_px, family,
                        line_h, color, bold, italic, underline,
                        outline, outline_color, outline_px,
                        outline2_color, outline2_px,
                        shadow, shadow_color, shadow_dx, shadow_dy,
                        pattern_img, pattern_scale,
                        soft, soft_color, soft_px, soft_blur, soft_pattern,
                        fill_pattern=None, fill_scale=100,
                        pattern_target="outline1", fill_stretch=False,
                        rings=None):
    """Render the text block to an ARGB QImage for the raster insert path (used
    when the text and/or outline is pattern-filled and/or has a soft/blurred
    halo — none of those can be a Krita vector paint). Returns (img, ox, oy)
    where (ox, oy) is the document-space top-left the image should be placed at.

    The primary outline is filled with the pattern when one is given; the second
    outline stays a solid colour; the text keeps its fill colour. Draw order
    (bottom→top): soft halo, shadow, 2nd outline, outline, fill — same as the
    vector path."""
    path, underlines = _text_path(text_lines, line_pos, block_start, font_px,
                                  family, line_h, bold, italic)
    if underline:
        uw = max(1.0, font_px * 0.06)
        for (x0, x1, base) in underlines:
            path.addRect(QRectF(x0, base + uw * 1.5, x1 - x0, uw))

    # any number of rings, innermost first; the two old arguments are
    # its first two entries when no list was handed over
    rings = OL.normalise(rings) if rings is not None else OL.from_legacy(
        outline_color, outline_px, outline2_color, outline2_px)
    if not outline:
        rings = []
    o1 = rings[0][1] if rings else 0.0
    o2 = rings[1][1] if len(rings) > 1 else 0.0
    soft_w = float(soft_px) if soft else 0.0
    soft_bl = float(soft_blur) if soft else 0.0
    soft_ext = (soft_w + 2.0 * soft_bl) if soft else 0.0
    sdx = float(shadow_dx) if shadow else 0.0
    sdy = float(shadow_dy) if shadow else 0.0

    rect = path.boundingRect()
    if shadow and (sdx or sdy):
        rect = rect.united(path.boundingRect().translated(sdx, sdy))
    spread = OL.widest(rings) / 2.0 + soft_ext + 3.0
    ox = int(math.floor(rect.left() - spread))
    oy = int(math.floor(rect.top() - spread))
    w = max(1, int(math.ceil(rect.right() + spread)) - ox)
    h = max(1, int(math.ceil(rect.bottom() + spread)) - oy)

    # the pattern fills the chosen outline(s); the other stays its solid colour
    _pat_brush = (_scaled_pattern_brush(pattern_img, pattern_scale)
                  if pattern_img is not None and not pattern_img.isNull()
                  else None)

    def _ring_brush(index, col):
        """The pattern goes on the ring the user aimed it at; the rest
        keep their own colour. Only the first two rings can be aimed at,
        because that is what the pattern target has ever been able to
        name - a third ring is a solid colour until it can."""
        want = {"outline1": (0,), "outline2": (1,),
                "both": (0, 1)}.get(pattern_target, ())
        if _pat_brush is not None and index in want:
            return _pat_brush
        return QBrush(QColor(col) if col is not None else QColor(0, 0, 0))

    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.translate(-ox, -oy)

    # soft halo: rendered isolated + blurred so the crisp text above stays sharp
    if soft and soft_bl > 0:
        if soft_pattern and pattern_img is not None and not pattern_img.isNull():
            sfill = pattern_img
        else:
            sfill = soft_color if soft_color is not None else QColor(0, 0, 0)
        halo = IMG.soft_outline_image(path.translated(-ox, -oy), img.size(),
                                      soft_bl, soft_w, sfill)
        p.drawImage(0, 0, halo)

    if shadow and (sdx or sdy):
        sp = QPainterPath(path)
        sp.translate(sdx, sdy)
        p.fillPath(sp, QBrush(shadow_color if shadow_color is not None
                              else QColor(0, 0, 0)))
    # widest first, so a narrow ring is not buried by a wider one
    _order = sorted(range(len(rings)), key=lambda i: -rings[i][1])
    for _i in _order:
        _col, _w = rings[_i]
        if _w <= 0:
            continue
        _pen = QPen(_ring_brush(_i, _col), _w)
        _pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        _pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.strokePath(path, _pen)
    if fill_pattern is not None and not fill_pattern.isNull():
        p.fillPath(path, _fill_brush(fill_pattern, fill_scale, fill_stretch,
                                     path.boundingRect()))
    else:
        p.fillPath(path, QBrush(color))
    p.end()
    return img, ox, oy


def _paint_layer_from_image(doc, img, ox, oy, label):
    """Place `img` (ARGB) onto a NEW paint layer at document coords (ox, oy),
    clipped to the canvas. Returns the node, or None if nothing lands on-canvas.
    Uses the same TypeR layer label as the vector path so replace-mode still
    recognises and removes it."""
    img_w, img_h = doc.width(), doc.height()
    px, py = int(round(ox)), int(round(oy))
    cx0, cy0 = max(0, px), max(0, py)
    cx1 = min(img_w, px + img.width())
    cy1 = min(img_h, py + img.height())
    if cx1 <= cx0 or cy1 <= cy0:
        return None
    if (cx0, cy0, cx1, cy1) != (px, py, px + img.width(), py + img.height()):
        img = img.copy(cx0 - px, cy0 - py, cx1 - cx0, cy1 - cy0)
    img = img.convertToFormat(QImage.Format.Format_ARGB32)     # memory layout = BGRA
    node = doc.createNode(label, "paintlayer")
    root = doc.rootNode()
    kids = root.childNodes()
    root.addChildNode(node, kids[-1] if kids else None)
    try:
        doc.setActiveNode(node)
        doc.waitForDone()
    except Exception:                                   # noqa: BLE001
        pass
    nbytes = (img.sizeInBytes() if hasattr(img, "sizeInBytes")
              else img.byteCount())
    buf = img.constBits()
    buf.setsize(nbytes)
    node.setPixelData(bytes(buf), cx0, cy0, img.width(), img.height())
    doc.refreshProjection()
    try:
        doc.waitForDone()
    except Exception:                                   # noqa: BLE001
        pass
    return node


def _insert_vector_clip_pattern(doc, svg, label, text_lines, line_pos,
                                block_start, font_px, family, line_h,
                                bold, italic, fill_pattern, fill_scale,
                                fill_stretch=False):
    """Keep the text as an EDITABLE vector layer while still giving it a pattern
    fill: a group holds the vector text plus a raster pattern layer above it set
    to 'inherit alpha', so the pattern shows only over the letters. Returns the
    group node, or None if Krita's API can't do it (caller then falls back to a
    flat raster)."""
    if not hasattr(doc, "createGroupLayer"):
        return None
    path, _u = _text_path(text_lines, line_pos, block_start, font_px, family,
                          line_h, bold, italic)
    rect = path.boundingRect()
    m = 3.0
    ox = int(math.floor(rect.left() - m))
    oy = int(math.floor(rect.top() - m))
    w = max(1, int(math.ceil(rect.right() + m)) - ox)
    h = max(1, int(math.ceil(rect.bottom() + m)) - oy)
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    if fill_stretch:
        p.fillRect(0, 0, w, h,
                   _fit_pattern_brush(fill_pattern, 0, 0, w, h))
    else:
        p.fillRect(0, 0, w, h, _scaled_pattern_brush(fill_pattern, fill_scale))
    p.end()
    img_w, img_h = doc.width(), doc.height()
    cx0, cy0 = max(0, ox), max(0, oy)
    cx1 = min(img_w, ox + w)
    cy1 = min(img_h, oy + h)
    if cx1 <= cx0 or cy1 <= cy0:
        return None
    if (cx0, cy0, cx1, cy1) != (ox, oy, ox + w, oy + h):
        img = img.copy(cx0 - ox, cy0 - oy, cx1 - cx0, cy1 - cy0)
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    try:
        group = doc.createGroupLayer(label)
        vlayer = doc.createVectorLayer(label)
        group.addChildNode(vlayer, None)
        try:
            doc.setActiveNode(vlayer)
            doc.waitForDone()
        except Exception:                               # noqa: BLE001
            pass
        vlayer.addShapesFromSvg(svg)
        patlayer = doc.createNode(label, "paintlayer")
        if not hasattr(patlayer, "setInheritAlpha"):
            return None                                 # -> caller uses raster
        group.addChildNode(patlayer, vlayer)            # above the text
        nbytes = (img.sizeInBytes() if hasattr(img, "sizeInBytes")
                  else img.byteCount())
        buf = img.constBits()
        buf.setsize(nbytes)
        patlayer.setPixelData(bytes(buf), cx0, cy0, img.width(), img.height())
        patlayer.setInheritAlpha(True)                  # clip to the text alpha
        doc.rootNode().addChildNode(group, None)
        doc.refreshProjection()
        try:
            doc.waitForDone()
        except Exception:                               # noqa: BLE001
            pass
        return group
    except Exception:                                   # noqa: BLE001
        return None


_LINKIFY = re.compile(r"https?://[^\s<>\"']+")


def tidy_text(s, comic=False):
    """Typographic clean-up: straight quotes -> curly quotes, ... -> …,
    -- -> —, multiple spaces -> one. Makes text look more professional
    without changing its content."""
    s = s.replace("...", "\u2026")
    if not comic:
        # comics keep the double dash; em/en dashes are not used there
        s = re.sub(r"(?<!-)--(?!-)", "\u2014", s)
    # opening double quote after line start / whitespace / bracket
    s = re.sub(r'(^|[\s([{<\u2014])"', "\\1\u201c", s)
    s = s.replace('"', "\u201d")
    s = re.sub(r"(^|[\s([{<\u2014])'", "\\1\u2018", s)
    s = s.replace("'", "\u2019")
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s


_ACRONYM = re.compile(r"(?:\b[A-Za-z]\.){2,}")


def _fix_crossbar_i(s):
    """Give the crossbar "I" only to the pronoun and to acronyms.

    Comic fonts put the barred I on uppercase ``I`` and the plain vertical
    stroke on lowercase ``i`` (both render as a capital in an all-caps comic
    face). So lowering every other capital I is what actually selects the
    right glyph. Blambot calls using the barred I everywhere "probably the
    biggest mistake seen among amateur letterers".
    """
    spans = [m.span() for m in _ACRONYM.finditer(s)]

    def in_acronym(idx):
        return any(a <= idx < b for a, b in spans)

    out = []
    n = len(s)
    for i, ch in enumerate(s):
        if ch != "I" or in_acronym(i):
            out.append(ch)
            continue
        prev = s[i - 1] if i else ""
        nxt = s[i + 1] if i + 1 < n else ""
        starts_word = not (prev.isalpha() or prev == "'" or prev == "\u2019")
        # the pronoun: a standalone I, or I'm / I'll / I've / I'd
        if starts_word and (nxt in ("'", "\u2019") or not nxt.isalpha()):
            out.append("I")
        else:
            out.append("i")
    return "".join(out)


def comic_letter(s, crossbar_i=False):
    """Comic-lettering grammar (Blambot, "Comic Book Grammar & Tradition").

    Deliberately different from ordinary typography:

    * an ellipsis is exactly three dots and hugs the words around it
    * interrupted speech uses a double dash ``--``; em/en dashes are not used
    * a shouted question is ``?!`` \u2014 the question mark comes first
    * one space after punctuation, never two

    `crossbar_i` is off by default because it only makes sense with a real
    comic font: it lowers non-pronoun capital I's so the font renders the
    plain stroke. With an ordinary font that would just look like a typo.

    Must run *after* the letter-case transform, since the crossbar rule
    depends on the final case.
    """
    # an ellipsis is exactly three dots, and nothing breathes around it
    s = re.sub(r"\.{2,}", "\u2026", s)
    s = re.sub(r"[ \t]*\u2026[ \t]*", "\u2026", s)
    # interrupted speech: a double dash, never an em/en dash
    s = re.sub(r"[\u2014\u2013]", "--", s)
    s = re.sub(r"-{3,}", "--", s)
    s = re.sub(r"[ \t]*--[ \t]*", "--", s)
    # a shouted question puts the question mark first
    s = s.replace("!?", "?!")
    s = re.sub(r"[ \t]{2,}", " ", s)
    if crossbar_i:
        s = _fix_crossbar_i(s)
    return s


#: colour names that may be typed instead of a hex value. Deliberately few:
#: every one of them is a name someone would reach for without looking it up.
COLOR_NAMES = {
    "red": "#e03030", "blue": "#2d6cdf", "green": "#2e9e4f",
    "yellow": "#e8c21c", "orange": "#e8821c", "purple": "#8b4fd0",
    "pink": "#e060a8", "brown": "#8b5a2b", "cyan": "#1fb6c8",
    "magenta": "#d02090", "grey": "#808080", "gray": "#808080",
    "white": "#ffffff", "black": "#000000",
}

_COLOR_OPEN = re.compile(r"\{(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}|[A-Za-z]{3,10})\|")


def color_hex(name):
    """A markup colour -> '#rrggbb', or "" when it is not one.

    Case-insensitive, because the text has usually been through the uppercase
    conversion before it is parsed.
    """
    if not name:
        return ""
    name = name.strip()
    if name.startswith("#"):
        body = name[1:]
        if len(body) == 3:
            body = "".join(ch * 2 for ch in body)
        if len(body) == 6:
            try:
                int(body, 16)
            except ValueError:
                return ""
            return "#" + body.lower()
        return ""
    return COLOR_NAMES.get(name.lower(), "")


def parse_markup(text):
    """``**bold**`` and ``{#e03030|coloured}`` -> (clean_text, mask).

    The mask has one element per character of clean_text: a bool while only
    bold is involved, a (bold, colour) pair where a colour applies - see
    layout.style_of. Keeping bold's old spelling means every caller that
    passes a mask on untouched did not have to change.

    A single ``*`` is kept as-is, and so is a ``{`` that does not open a known
    colour or a ``}`` with nothing open - a script with braces in it still
    reads as itself.
    """
    clean = []
    mask = []
    bold = False
    colors = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "*" and i + 1 < n and text[i + 1] == "*":
            bold = not bold
            i += 2
            continue
        if ch == "{":
            m = _COLOR_OPEN.match(text, i)
            if m:
                hexval = color_hex(m.group(1))
                if hexval:
                    colors.append(hexval)
                    i = m.end()
                    continue
        if ch == "}" and colors:
            colors.pop()
            i += 1
            continue
        clean.append(ch)
        mask.append((bold, colors[-1]) if colors else bold)
        i += 1
    return "".join(clean), mask


#: kept as the old name: both parse the same markup, and "bold" is what most
#: of the call sites are about.
parse_bold = parse_markup


def toggle_bold(text, start, end):
    """Add or remove bold markers (``**``) around the selection [start, end).
    Returns (new_text, new_start, new_end). Unchanged when there is no
    selection."""
    if start > end:
        start, end = end, start
    if start == end:
        return text, start, end
    sel = text[start:end]
    # markers directly outside the selection -> remove them (clear bold)
    if text[start - 2:start] == "**" and text[end:end + 2] == "**":
        new = text[:start - 2] + sel + text[end + 2:]
        return new, start - 2, end - 2
    # the selection itself is wrapped -> strip the markers
    if sel.startswith("**") and sel.endswith("**") and len(sel) >= 4:
        inner = sel[2:-2]
        new = text[:start] + inner + text[end:]
        return new, start, start + len(inner)
    # otherwise: wrap it
    new = text[:start] + "**" + sel + "**" + text[end:]
    return new, start + 2, end + 2


_COLOR_SPAN = re.compile(
    r"\{(?:#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}|[A-Za-z]{3,10})\|")


def _strip_colors(text):
    """Remove colour markers from a piece of text, keeping the text itself."""
    out = []
    i, n, depth = 0, len(text), 0
    while i < n:
        m = _COLOR_SPAN.match(text, i)
        if m and color_hex(m.group(0)[1:-1]):
            depth += 1
            i = m.end()
            continue
        if text[i] == "}" and depth:
            depth -= 1
            i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def line_bounds(text, pos):
    """The line around `pos` as (start, end), newlines excluded.

    A line here is what the user sees as one line in the field - the text
    between two newlines - not a wrapped line in the bubble, which depends on
    the font and the box and does not exist yet at this point.
    """
    if not text:
        return 0, 0
    pos = max(0, min(int(pos), len(text)))
    start = text.rfind("\n", 0, pos) + 1          # -1 + 1 == 0: first line
    end = text.find("\n", pos)
    if end < 0:
        end = len(text)
    return start, end


def color_selection(text, start, end, hexval):
    """Colour the selection [start, end) - or clear it when `hexval` is empty.

    Returns (new_text, new_start, new_end), unchanged without a selection.
    Any colour already inside the selection is replaced rather than nested, so
    pressing the button twice does not build up markup nobody can read.
    """
    if start > end:
        start, end = end, start
    if start == end:
        return text, start, end
    sel = _strip_colors(text[start:end])
    before, after = text[:start], text[end:]
    # a wrapper immediately around the selection belongs to it
    m = None
    for cand in _COLOR_SPAN.finditer(before):
        if cand.end() == len(before):
            m = cand
    if m is not None and after.startswith("}"):
        before = before[:m.start()]
        after = after[1:]
    if not hexval:
        new = before + sel + after
        return new, len(before), len(before) + len(sel)
    opener = "{" + hexval + "|"
    new = before + opener + sel + "}" + after
    s2 = len(before) + len(opener)
    return new, s2, s2 + len(sel)


def prepare_text(line, case, tidy, comic=False, crossbar_i=False):
    """Prepare text before setting it (order: clean up, then letter case).

    case: "none" (unchanged), "upper" (UPPERCASE) or "lower" (lowercase).
    For backward compatibility case=True behaves like "upper", case=False like
    "none"."""
    out = line
    if tidy:
        out = tidy_text(out, comic=comic)
    if case is True or case == "upper":
        out = out.upper()
    elif case == "lower":
        out = out.lower()
    if comic:
        # last: the crossbar-I rule depends on the final letter case
        out = comic_letter(out, crossbar_i=crossbar_i)
    return out


ALIGN_ANCHOR = {"left": "start", "center": "middle", "right": "end"}


def _rects_overlap(a, b):
    """True if two (x, y, w, h) rectangles share any area."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def _remove_existing_layers(doc, layer_index, box=None):
    """Remove earlier TypeR layers for the 1-based unit `layer_index` (matched
    by the exact 'TypeR NN — ' name prefix, so hand-made layers are never
    touched). Returns the number removed; never raises – a failed removal must
    not block the insert.

    With `box` (x, y, w, h) given, only a prior insert that OVERLAPS that box is
    dropped. That is what makes "Replace previously inserted line" behave when
    one script line is split across two bubbles: re-inserting into the same
    bubble replaces it, but placing the rest into a different bubble leaves the
    first piece alone. A layer whose bounds can't be read is treated as
    overlapping, so the old "replace all" behaviour is the safe fallback.
    Without `box`, every layer of the unit is removed (unchanged behaviour)."""
    removed = 0
    try:
        root = doc.rootNode()
        for node in list(root.childNodes()):
            try:
                if not L.is_typer_layer_name(node.name(), layer_index):
                    continue
                if box is not None:
                    b = node.bounds()
                    rect = (b.x(), b.y(), b.width(), b.height())
                    if rect[2] > 0 and rect[3] > 0 and not _rects_overlap(rect, box):
                        continue
                node.remove()
                removed += 1
            except Exception:
                pass
    except Exception:
        pass
    return removed


def insert_text_layer(line, font_family, font_px, color, auto_fit,
                      max_px, padding_frac, line_spacing,
                      outline=False, outline_color=None, outline_px=0.0,
                      bold=False, italic=False, underline=False,
                      align="center", case="none", tidy=False, shape="rect",
                      shadow=False, shadow_color=None, shadow_dx=0.0,
                      shadow_dy=0.0, valign="middle", layer_index=None,
                      hyphenate=False, hyph_lang="en", replace_existing=False,
                      box=None, comic=False, crossbar_i=False, vertical=False,
                      ligatures=True, outline2_color=None, outline2_px=0.0,
                      rings=None,
                      pattern_img=None, pattern_scale=100, soft=False,
                      soft_color=None, soft_px=0.0, soft_blur=0.0,
                      soft_pattern=False, fill_pattern=None, fill_scale=100,
                      vector_clip=False, pattern_target="outline1",
                      fill_stretch=False):
    """Insert a single line of text as a text layer.

    auto_fit=True: the line is wrapped automatically, balanced and scaled to the
    largest size that fits the current selection (= "where to"). Without a
    selection the whole image is used as the box.

    box: optional (x, y, w, h) tuple that overrides the selection as the
    target box — used by the BubblR tab, which places into detected bubbles
    without touching the user's selection.

    auto_fit=False: fixed size font_px, only split at embedded line breaks.

    vertical=True: tategaki – the text runs top-to-bottom in columns that march
    right-to-left (for narrow bubbles and signs). `align` then places the block
    of columns horizontally and `valign` the text along each column.

    outline: optional outline in outline_color with width outline_px (pixels).
    bold/italic/underline: font style (variant of the chosen font).
    Individual words can be marked bold in the text with ``**...**``.

    replace_existing: with a layer_index, delete the layer(s) TypeR inserted
    earlier for the same unit before creating the new one, so re-inserting a
    line (e.g. trying several TextShapR shapes) replaces instead of stacking.

    Returns (ok, key, fmt); the caller translates key via LANG. fmt contains
    'replaced': the number of old layers that were removed.
    """
    app = Krita.instance()
    doc = app.activeDocument()
    if doc is None:
        return False, "st_no_doc", {}
    if line.strip() == "":
        return False, "st_empty_line", {}

    line = prepare_text(line, case, tidy, comic=comic, crossbar_i=crossbar_i)
    line = line.replace("\r\n", "\n").replace("\r", "\n")
    clean, mask = parse_bold(line)
    if clean.strip() == "":
        return False, "st_empty_line", {}

    img_w = doc.width()
    img_h = doc.height()

    # determine the box + its center (explicit box > selection > image)
    if box is not None:
        box_x, box_y, box_w, box_h = box
    else:
        sel = doc.selection()
        has_sel = sel is not None
        if has_sel:
            try:
                box_x, box_y = sel.x(), sel.y()
                box_w, box_h = sel.width(), sel.height()
            except Exception:
                has_sel = False
        if not has_sel:
            box_x, box_y, box_w, box_h = 0, 0, img_w, img_h
    cx = box_x + box_w / 2.0
    cy = box_y + box_h / 2.0

    # The real outline of the bubble, when there is one. "Round" asks for a
    # shape; the selection mask IS the shape, and the ellipse was only ever
    # a stand-in for it. A rectangular marquee has no shape to follow, so it
    # keeps the ellipse - and so does anything that fails to read.
    profile = None
    if auto_fit and shape == "ellipse":
        try:
            _sel = doc.selection()
            if _sel is not None:
                _raw = _sel.pixelData(int(box_x), int(box_y),
                                      int(box_w), int(box_h))
                _prof = L.mask_profile(_raw, int(box_w), int(box_h),
                                       transpose=bool(vertical))
                if L.profile_is_shaped(_prof):
                    profile = _prof
                    shape = "outline"
        except Exception:                           # noqa: BLE001
            profile = None

    if vertical:
        measurer = L.vertical_measurer(line_spacing)
    else:
        measurer = _make_measurer(font_family, line_spacing, bold, italic)

    # the fitter always works "along the line, then across the lines", so
    # vertical text hands it the box transposed. This is only correct together
    # with the vertical measurer above — transposing on its own measures the
    # wrong axis.
    fit_w, fit_h = (box_h, box_w) if vertical else (box_w, box_h)

    if auto_fit:
        result = L.fit_text(clean, measurer, fit_w, fit_h, max_px, 6,
                            padding_frac, shape, mask,
                            hyphenate=hyphenate, lang=hyph_lang,
                            profile=profile)
        if result is None:
            return False, "st_empty_line", {}
        font_px, text_lines, line_h, ascent, descent, fitted = result
    else:
        # fixed size, split only at embedded line breaks (run lists per line)
        text_lines = [L.make_runs(pt, pm)
                      for (pt, pm) in L.split_paragraphs(clean, mask)]
        _wo, _sw, line_h, ascent, descent = measurer(font_px)
        fitted = True

    # alignment: each line gets its own absolute start position along its axis
    # (pre-centered/-aligned) so the SVG can use the default 'start' anchor –
    # this keeps the text in place when it's later edited with Krita's text tool
    # (text-anchor='middle' was getting dropped, snapping the shape into the
    # corner).
    width_of = measurer(font_px)[0]
    line_widths = [width_of(runs) for runs in text_lines]
    if vertical:
        # columns: position along y, block placed along x
        pad_y = box_h * padding_frac / 2.0
        line_pos = L.column_y_positions(
            line_widths, valign, box_y + pad_y, cy, box_y + box_h - pad_y)
        block_start = L.horizontal_start(align, box_x, box_w, padding_frac,
                                         len(text_lines), line_h)
    else:
        pad_x = box_w * padding_frac / 2.0
        if shape == "outline" and profile:
            # each line centred in its own part of the bubble: the middle of
            # the box is not the middle of the row a line sits in once the
            # shape is lopsided (a tail, a cloud, a shout)
            _bands = L.profile_bands(profile, fit_h, len(text_lines), line_h,
                                     padding_frac)
            line_pos = L.line_x_positions_bands(line_widths, align, box_x,
                                                _bands)
        else:
            line_pos = L.line_x_positions(
                line_widths, align, box_x + pad_x, cx, box_x + box_w - pad_x)
        # optical vertical centring: use the cap height (not the em ascent, which
        # carries empty ascender space) so all-caps lettering sits on the centre
        cap = None
        try:
            _capf = QFont(font_family)
            _capf.setPixelSize(int(font_px))
            _capf.setBold(bold)
            _capf.setItalic(italic)
            cap = QFontMetricsF(_capf).capHeight()
        except Exception:                       # noqa: BLE001
            cap = None
        block_start = L.vertical_start(valign, box_y, box_h, padding_frac,
                                       len(text_lines), line_h, ascent, descent,
                                       cap=cap)
    # A pattern-filled outline or a soft/blurred outline cannot be a Krita vector
    # paint, so those styles go onto a raster (paint) layer instead. Vertical
    # text keeps the vector path (the raster renderer is horizontal-only).
    has_pattern = (pattern_img is not None
                   and not (hasattr(pattern_img, "isNull") and pattern_img.isNull()))
    has_fill_pattern = (fill_pattern is not None
                        and not (hasattr(fill_pattern, "isNull")
                                 and fill_pattern.isNull()))
    use_raster = (not vertical) and (
        (outline and has_pattern)
        or has_fill_pattern
        or (soft and (soft_px > 0 or soft_blur > 0)))

    # replace mode: drop the layer(s) of an earlier insert of this unit first
    replaced = 0
    if replace_existing and layer_index is not None:
        replaced = _remove_existing_layers(doc, int(layer_index),
                                           (box_x, box_y, box_w, box_h))

    snippet = (L.runs_text(text_lines[0])[:24] if text_lines else "").strip()
    if layer_index is not None:
        label = L.typer_layer_prefix(int(layer_index)) + snippet
    else:
        label = "TypeR — " + snippet

    if use_raster:
        px = int(round(font_px))

        def _ok_result():
            if auto_fit and not fitted:
                return True, "st_inserted_min", {"px": px, "replaced": replaced}
            if auto_fit:
                return True, "st_inserted_fit", {"px": px, "n": len(text_lines),
                                                 "replaced": replaced}
            return True, "st_inserted", {"replaced": replaced}

        # 'Keep text as vector': the ONLY raster-forcing effect must be the text
        # fill pattern (a blurred/soft or pattern OUTLINE can't be vector). Then
        # the text stays an editable vector layer and the pattern rides on a
        # clip (inherit-alpha) layer above it. Falls back to flat raster if the
        # Krita build can't clip via the API.
        if (vector_clip and has_fill_pattern and not soft
                and not (outline and has_pattern)):
            svg_v = _build_svg(
                text_lines, line_pos, block_start, font_px, font_family, color,
                line_h, img_w, img_h, outline=outline,
                outline_color=outline_color, outline_px=outline_px,
                bold=bold, italic=italic, underline=underline,
                shadow=shadow, shadow_color=shadow_color, shadow_dx=shadow_dx,
                shadow_dy=shadow_dy, vertical=False, ligatures=ligatures,
                outline2_color=outline2_color, outline2_px=outline2_px,
                rings=rings)
            try:
                grp = _insert_vector_clip_pattern(
                    doc, svg_v, label, text_lines, line_pos, block_start,
                    font_px, font_family, line_h, bold, italic,
                    fill_pattern, fill_scale, fill_stretch)
            except Exception:                           # noqa: BLE001
                grp = None
            if grp is not None:
                return _ok_result()
            # else: unsupported -> fall through to the flat raster below

        try:
            img, ox, oy = _render_text_raster(
                text_lines, line_pos, block_start, font_px, font_family, line_h,
                color, bold, italic, underline,
                outline, outline_color, outline_px, outline2_color, outline2_px,
                shadow, shadow_color, shadow_dx, shadow_dy,
                (pattern_img if (outline and has_pattern) else None),
                pattern_scale,
                soft, soft_color, soft_px, soft_blur,
                (soft_pattern and has_pattern),
                (fill_pattern if has_fill_pattern else None), fill_scale,
                pattern_target, fill_stretch, rings=rings)
            node = _paint_layer_from_image(doc, img, ox, oy, label)
        except Exception as exc:  # pragma: no cover - Krita-version dependent
            return False, "st_create_fail", {"exc": exc}
        if node is None:
            return False, "st_create_fail", {"exc": "empty raster"}
        return _ok_result()

    svg = _build_svg(text_lines, line_pos, block_start, font_px, font_family,
                     color, line_h,
                     img_w, img_h, outline=outline, outline_color=outline_color,
                     outline_px=outline_px,
                     bold=bold, italic=italic, underline=underline,
                     shadow=shadow, shadow_color=shadow_color,
                     shadow_dx=shadow_dx, shadow_dy=shadow_dy,
                     vertical=vertical, ligatures=ligatures,
                     outline2_color=outline2_color, outline2_px=outline2_px,
                     rings=rings)

    try:
        root = doc.rootNode()
        vlayer = doc.createVectorLayer(label)
        root.addChildNode(vlayer, None)
        # Let Krita finish registering the new vector layer BEFORE we push SVG
        # shapes into it. Adding shapes to a just-created layer while Krita's
        # shape/vector subsystem is still spinning up is what crashes the very
        # first insert of a session; setting it active + waiting for the pending
        # work settles it first.
        try:
            doc.setActiveNode(vlayer)
            doc.waitForDone()
        except Exception:      # noqa: BLE001 — older Krita may lack waitForDone
            pass
        vlayer.addShapesFromSvg(svg)
        doc.refreshProjection()
        try:
            doc.waitForDone()
        except Exception:      # noqa: BLE001
            pass
    except Exception as exc:  # pragma: no cover - depends on the Krita version
        return False, "st_create_fail", {"exc": exc}

    px = int(round(font_px))
    if auto_fit and not fitted:
        return True, "st_inserted_min", {"px": px, "replaced": replaced}
    if auto_fit:
        return True, "st_inserted_fit", {"px": px, "n": len(text_lines),
                                         "replaced": replaced}
    return True, "st_inserted", {"replaced": replaced}


# ---------------------------------------------------------------------------
# BubblR: pixel grab + overlay preview (detection logic lives in bubbles.py,
# the external AI detector is reached through ai_backend.py)
# ---------------------------------------------------------------------------

def grab_gray(doc):
    """Return (gray_bytes, w, h) of the flattened document, or
    (None, colorModel, colorDepth) when unsupported.

    RGBA and grayscale are read at 8 and at 16 bit; which byte of a pixel
    carries the grey is BB.PIXEL_LAYOUT's business. A 16-bit page used to be
    refused here, which made BubblR unusable on a whole run of chapters -
    the detector only ever sees a grey image anyway, so there was nothing to
    refuse. Floating-point documents still are: see gray_from_pixels.
    """
    model = doc.colorModel()
    depth = doc.colorDepth()
    if (model, depth) not in BB.PIXEL_LAYOUT:
        return None, model, depth
    w, h = doc.width(), doc.height()
    data = bytes(doc.pixelData(0, 0, w, h))
    gray = BB.gray_from_pixels(data, model, depth)
    if gray is None or len(gray) != w * h:
        return None, model, depth
    return gray, w, h


class BubbleOverlay(QWidget):
    """Paints the page thumbnail with numbered bubble boxes on top.

    Plain left-click emits boxClicked(index, False) (select as current),
    Ctrl+left-click boxClicked(index, True) (renumber sequence), right-click
    boxRemoved(index); the docker owns the box list and the state. The
    current box is drawn with a thick border."""

    boxClicked = pyqtSignal(int, bool)
    boxRemoved = pyqtSignal(int)
    boxAdded = pyqtSignal(float, float, float, float)        # x, y, w, h (doc)
    boxChanged = pyqtSignal(int, float, float, float, float)  # idx + xywh

    _HANDLE = 9        # px radius around a corner that grabs it for resizing

    def __init__(self):
        super(BubbleOverlay, self).__init__()
        self._img = None
        self._doc_w = 1
        self._doc_h = 1
        self._weak_at = 0.0        # below this a find is drawn dashed
        self._boxes = []
        self._pending = {}
        self._current = -1
        self._edit = False        # draw/resize mode
        self._drag = None         # active draw/move/resize gesture
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_edit_mode(self, on):
        self._edit = bool(on)
        self._drag = None
        self.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_page(self, img, doc_w, doc_h):
        self._img = img
        self._doc_w = max(1, doc_w)
        self._doc_h = max(1, doc_h)
        self.update()

    def set_weak_at(self, frac):
        """Finds below this score are drawn dashed (0 = nothing is)."""
        self._weak_at = float(frac or 0.0)
        self.update()

    def set_boxes(self, boxes, pending=None, current=-1):
        self._boxes = boxes
        self._pending = pending or {}
        self._current = current
        self.update()

    def _target(self):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return QRectF(0, 0, 1, 1)
        scale = min(w / float(self._doc_w), h / float(self._doc_h))
        tw = self._doc_w * scale
        th = self._doc_h * scale
        return QRectF((w - tw) / 2.0, (h - th) / 2.0, tw, th)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(60, 60, 60))
        t = self._target()
        if self._img is not None and not self._img.isNull():
            p.drawImage(t, self._img,
                        QRectF(0, 0, self._img.width(), self._img.height()))
        scale = t.width() / float(self._doc_w)
        fnt = QFont()
        fnt.setBold(True)
        fnt.setPixelSize(14)
        p.setFont(fnt)
        for k, b in enumerate(self._boxes):
            r = QRectF(t.x() + b["x"] * scale, t.y() + b["y"] * scale,
                       b["w"] * scale, b["h"] * scale)
            pending = self._pending.get(k)
            if pending is not None:
                color = QColor(60, 200, 90)         # renumber in progress
            elif b.get("kind") == "sfx":
                color = QColor(70, 130, 230)        # free text / SFX
            else:
                color = QColor(230, 60, 60)         # bubble
            p.setPen(QPen(color, 4 if k == self._current else 2))
            p.setBrush(Qt.BrushStyle.NoBrush)      # outlines only — never fill the box
            # Always the plain detection rectangle: the preview shows exactly
            # the box the detector produced. Traced outlines/ellipses are still
            # used for fitting, but drawing them here only obscured what the AI
            # actually returned.
            p.drawRect(r)
            label = str(pending if pending is not None else k + 1)
            badge = QRectF(r.x(), r.y(), 22, 18)
            p.fillRect(badge, color)
            p.setPen(QPen(QColor(255, 255, 255)))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)
            # small corner handles while in draw/edit mode
            if self._edit:
                p.setBrush(QBrush(QColor(255, 255, 255)))
                p.setPen(QPen(QColor(30, 30, 30), 1))
                for hx, hy in ((r.left(), r.top()), (r.right(), r.top()),
                               (r.left(), r.bottom()), (r.right(), r.bottom())):
                    p.drawRect(QRectF(hx - 3, hy - 3, 6, 6))
        # the box currently being drawn / resized (dashed preview)
        rect = self._rect_of(self._drag) if self._drag else None
        if rect is not None:
            x, y, w, h = rect
            pr = QRectF(t.x() + x * scale, t.y() + y * scale,
                        w * scale, h * scale)
            pen = QPen(QColor(60, 200, 90), 2, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            p.drawRect(pr)
        p.end()

    def _hit(self, pos):
        t = self._target()
        if t.width() <= 0:
            return -1
        scale = t.width() / float(self._doc_w)
        x = (pos.x() - t.x()) / scale
        y = (pos.y() - t.y()) / scale
        best = -1
        best_area = None
        for k, b in enumerate(self._boxes):
            if b["x"] <= x <= b["x"] + b["w"] and \
               b["y"] <= y <= b["y"] + b["h"]:
                area = b["w"] * b["h"]
                if best_area is None or area < best_area:
                    best, best_area = k, area
        return best

    def _to_doc(self, pos):
        """Widget point -> document pixel coordinates."""
        t = self._target()
        if t.width() <= 0:
            return 0.0, 0.0
        scale = t.width() / float(self._doc_w)
        return (pos.x() - t.x()) / scale, (pos.y() - t.y()) / scale

    def _handle_at(self, pos):
        """What the press grabs in edit mode: (idx, 'nw'|'ne'|'sw'|'se') for a
        corner resize, (idx, 'move') inside a box, or None for empty canvas."""
        t = self._target()
        if t.width() <= 0:
            return None
        scale = t.width() / float(self._doc_w)
        best, best_area = None, None
        for k, b in enumerate(self._boxes):
            x0 = t.x() + b["x"] * scale
            y0 = t.y() + b["y"] * scale
            x1 = x0 + b["w"] * scale
            y1 = y0 + b["h"] * scale
            corners = {"nw": (x0, y0), "ne": (x1, y0),
                       "sw": (x0, y1), "se": (x1, y1)}
            for name, (cx, cy) in corners.items():
                if abs(pos.x() - cx) <= self._HANDLE \
                        and abs(pos.y() - cy) <= self._HANDLE:
                    return (k, name)
            if x0 <= pos.x() <= x1 and y0 <= pos.y() <= y1:
                area = b["w"] * b["h"]
                if best_area is None or area < best_area:
                    best, best_area = (k, "move"), area
        return best

    @staticmethod
    def _norm(ax, ay, bx, by):
        return (min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay))

    def _rect_of(self, d):
        """Current doc-space rect (x,y,w,h) of an in-progress gesture."""
        if not d:
            return None
        if d["mode"] == "new":
            return self._norm(d["x0"], d["y0"], d["cx"], d["cy"])
        if d["mode"] == "move":
            return (d["bx"] + (d["cx"] - d["px"]),
                    d["by"] + (d["cy"] - d["py"]), d["bw"], d["bh"])
        return self._norm(d["fx"], d["fy"], d["cx"], d["cy"])   # resize

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            idx = self._hit(event.pos())
            if idx >= 0:
                self.boxRemoved.emit(idx)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._edit:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._begin_edit(event.pos())
            return
        idx = self._hit(event.pos())
        if idx < 0:
            return
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        self.boxClicked.emit(idx, ctrl)

    def _begin_edit(self, pos):
        dx, dy = self._to_doc(pos)
        hit = self._handle_at(pos)
        if hit is None:
            self._drag = {"mode": "new", "x0": dx, "y0": dy,
                          "cx": dx, "cy": dy}
        elif hit[1] == "move":
            b = self._boxes[hit[0]]
            self._drag = {"mode": "move", "idx": hit[0],
                          "bx": b["x"], "by": b["y"],
                          "bw": b["w"], "bh": b["h"],
                          "px": dx, "py": dy, "cx": dx, "cy": dy}
        else:
            idx, corner = hit
            b = self._boxes[idx]
            # fixed = the opposite corner
            fx = b["x"] + b["w"] if corner in ("nw", "sw") else b["x"]
            fy = b["y"] + b["h"] if corner in ("nw", "ne") else b["y"]
            self._drag = {"mode": "resize", "idx": idx,
                          "fx": fx, "fy": fy, "cx": dx, "cy": dy}
        self.update()

    def mouseMoveEvent(self, event):
        if not self._edit or self._drag is None:
            return
        self._drag["cx"], self._drag["cy"] = self._to_doc(event.pos())
        self.update()

    def mouseReleaseEvent(self, event):
        if not self._edit or self._drag is None:
            return
        d, self._drag = self._drag, None
        rect = self._rect_of(d)
        self.update()
        if rect is None:
            return
        x, y, w, h = rect
        if w < 8 or h < 8:          # ignore stray clicks / tiny boxes
            return
        # clamp into the page
        x = max(0.0, min(x, self._doc_w - 1))
        y = max(0.0, min(y, self._doc_h - 1))
        w = min(w, self._doc_w - x)
        h = min(h, self._doc_h - y)
        if d["mode"] == "new":
            self.boxAdded.emit(x, y, w, h)
        else:
            self.boxChanged.emit(d["idx"], x, y, w, h)


# ---------------------------------------------------------------------------
# Font picker  (scales to thousands of fonts)
# ---------------------------------------------------------------------------

def font_match(family, query):
    """True if the search term (case-insensitive) occurs in the family name."""
    q = query.strip().lower()
    return q == "" or q in family.lower()


def order_with_recents(families, recents):
    """Recently used fonts first, the rest in their original order."""
    seen = set()
    out = []
    for r in recents:
        if r in families and r not in seen:
            out.append(r)
            seen.add(r)
    for f in families:
        if f not in seen:
            out.append(f)
            seen.add(f)
    return out


class FontPicker(QWidget):
    """Fast, searchable font picker.

    Unlike QFontComboBox, NOT every entry is rendered in its own font (that is
    exactly what makes QFontComboBox slow with thousands of fonts). Instead: a
    plain text list + instant text filter, recently used fonts on top, and a
    preview only for the currently selected font.
    """

    familyChanged = pyqtSignal(str)

    def __init__(self, recents=None, search_placeholder=""):
        super().__init__()
        self._all = list(font_families())
        self._recents = [r for r in (recents or []) if r in self._all]
        self._current = None

        lay = QVBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.setLayout(lay)

        self.search = QLineEdit()
        self.search.setPlaceholderText(search_placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        lay.addWidget(self.search)

        self.list = QListWidget()
        self.list.setUniformItemSizes(True)        # faster with many items
        self.list.setMinimumHeight(140)
        self.list.currentItemChanged.connect(self._on_select)
        lay.addWidget(self.list)

        self.preview = QLabel("")
        self.preview.setFrameShape(QFrame.Shape.StyledPanel)
        self.preview.setMinimumHeight(40)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.preview)

        self._rebuild()

    # -- public API --

    def families(self):
        """Every installed family, recently used ones first — the same order
        the list shows, so a picker built from this reads the same way."""
        return order_with_recents(self._all, self._recents)

    def currentFamily(self):
        return self._current

    def setCurrentFamily(self, family):
        """Select a font programmatically (for presets). Matches
        case-insensitively (so a preset's 'Anime ace 2' still finds the installed
        'Anime Ace 2'); if the font is genuinely not installed, the NAME is
        adopted anyway so the preset's font is honoured instead of silently
        keeping the previous one (Krita substitutes a fallback but keeps the
        name, so it renders correctly once the font is installed)."""
        if not family:
            return
        family = family.strip()
        target = family
        if family not in self._all:
            low = family.lower()
            match = next((f for f in self._all if f.lower() == low), None)
            if match:
                target = match
        # clear any active filter so the row is reachable
        self.search.blockSignals(True)
        self.search.setText("")
        self.search.blockSignals(False)
        self._apply_filter("")
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == target:
                self.list.setCurrentRow(i)
                self.list.scrollToItem(self.list.item(i))
                return
        # not installed: adopt the name so inserts use the preset's font
        self._current = family
        self.preview.setText(family + "  –  (?)")
        f = QFont(family)
        f.setPixelSize(20)
        self.preview.setFont(f)
        self.list.blockSignals(True)
        self.list.setCurrentRow(-1)
        self.list.blockSignals(False)
        self.familyChanged.emit(family)

    def setRecents(self, recents):
        self._recents = [r for r in recents if r in self._all]

    def reloadFamilies(self):
        """Re-read the installed font list (e.g. after fonts were installed) and
        keep the current selection."""
        cur = self._current
        self._all = list(font_families())
        self._recents = [r for r in self._recents if r in self._all]
        self._rebuild()
        if cur:
            self.setCurrentFamily(cur)

    def noteUsed(self, family):
        """Mark a font as recently used (after inserting)."""
        if not family:
            return
        self._recents = [family] + [r for r in self._recents if r != family]
        self._recents = self._recents[:12]

    def recents(self):
        return list(self._recents)

    def set_search_placeholder(self, text):
        self.search.setPlaceholderText(text)

    # -- internal --

    def _rebuild(self):
        ordered = order_with_recents(self._all, self._recents)
        self.list.blockSignals(True)
        self.list.clear()
        recents_set = set(self._recents)
        for fam in ordered:
            label = ("★ " + fam) if fam in recents_set else fam
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, fam)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._apply_filter(self.search.text())
        # select the first visible row
        for i in range(self.list.count()):
            if not self.list.item(i).isHidden():
                self.list.setCurrentRow(i)
                break

    def _apply_filter(self, text):
        first_visible = None
        for i in range(self.list.count()):
            item = self.list.item(i)
            fam = item.data(Qt.ItemDataRole.UserRole)
            hide = not font_match(fam, text)
            item.setHidden(hide)
            if not hide and first_visible is None:
                first_visible = i
        cur = self.list.currentItem()
        if (cur is None or cur.isHidden()) and first_visible is not None:
            self.list.setCurrentRow(first_visible)

    def _on_select(self, current, _previous):
        if current is None:
            return
        fam = current.data(Qt.ItemDataRole.UserRole)
        self._current = fam
        self.preview.setText(fam + "  –  AaBb 123")
        f = QFont(fam)
        f.setPixelSize(20)
        self.preview.setFont(f)
        self.familyChanged.emit(fam)


# ---------------------------------------------------------------------------
# Live preview
# ---------------------------------------------------------------------------

class TextPreview(QWidget):
    """Shows a WYSIWYG preview of the active text with font, color, outline,
    shadow, alignment and letter case – rendered in the same order as the
    inserted layer (shadow -> outline -> fill). The font size is fitted to the
    preview area; outline and shadow widths stay proportional to the configured
    size so the effect matches the later result."""

    _MARGIN = 10

    def __init__(self, docker):
        super().__init__()
        self._docker = docker
        self._tinted = {}        # colour -> sub-path, filled by _vertical_path
        self._text = ""
        # em advance while measuring vertical text; 0 = horizontal (see _word_w)
        self._vem = 0.0
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_text(self, text):
        self._text = text or ""
        self.update()

    # -- pull the settings from the docker --
    def _opts(self):
        d = self._docker
        try:
            family = d.font_picker.currentFamily() or ""
        except Exception:
            family = ""
        align = d.align_combo.currentData() or "center"
        valign = d.valign_combo.currentData() or "middle"
        size_ref = max(1, d.size_spin.value())
        return {
            "family": family,
            "bold": d.bold_chk.isChecked(),
            "italic": d.italic_chk.isChecked(),
            "underline": d.underline_chk.isChecked(),
            "color": QColor(d._color),
            "align": align,
            "valign": valign,
            "case": d.case_combo.currentData() or "none",
            "tidy": d.tidy_chk.isChecked(),
            "comic": d.comic_chk.isChecked(),
            "crossbar_i": d.crossbar_chk.isChecked(),
            "vertical": d.vertical_chk.isChecked(),
            "spacing": d.spacing_spin.value() / 100.0,
            "size_ref": size_ref,
            "outline": d.outline_chk.isChecked(),
            "outline_color": QColor(d._outline_color),
            "outline_px": float(d.outline_spin.value()),
            "outline2_color": QColor(d._outline2_color),
            "outline2_px": float(d.outline2_spin.value()),
            "rings": d._all_rings(),
            "shadow": d.shadow_chk.isChecked(),
            "shadow_color": QColor(d._shadow_color),
            "shadow_dx": float(d.shadow_x_spin.value()),
            "shadow_dy": float(d.shadow_y_spin.value()),
            "hyphenate": d.hyph_chk.isChecked() and d.auto_chk.isChecked(),
            "hyph_lang": d._hyph_lang_for(self._text),
            **self._pattern_opts(d),
        }

    def _pattern_opts(self, d):
        """Pattern-fill / soft-outline data for the preview (guarded: these
        controls are built after the preview, so default to 'off' if missing)."""
        out = {"outline_pattern_img": None, "outline_pattern_scale": 100,
               "outline_pattern_target": "outline1",
               "soft": False, "soft_px": 0.0, "soft_blur": 0.0,
               "soft_color": QColor(0, 0, 0), "soft_pattern": False,
               "fill_pattern_img": None, "fill_scale": 100,
               "fill_stretch": False}
        # The fill the user picked by hand comes first and is not part of the
        # pattern experiment: it was asked for in so many words, through the
        # fill chooser, rather than switched on in a panel.
        try:
            out["fill_pattern_img"] = d._ensure_fill_pattern_img()
            out["fill_scale"] = d.fill_pattern_scale_spin.value()
            out["fill_stretch"] = bool(getattr(d, "_fill_pattern_stretch",
                                               False))
        except Exception:                               # noqa: BLE001
            pass
        if not (hasattr(d, "_patterns_on") and d._patterns_on()):
            return out                         # experiment off -> no pattern fx
        try:
            outline_on = d.outline_chk.isChecked()
            if outline_on:
                out["outline_pattern_img"] = d._ensure_outline_pattern_img()
                out["outline_pattern_scale"] = d.outline_pattern_scale_spin.value()
                out["outline_pattern_target"] = (
                    d.outline_pattern_target_combo.currentData() or "outline1")
                out["soft"] = d.style_soft_chk.isChecked()
                out["soft_px"] = float(d.style_soft_width_spin.value())
                out["soft_blur"] = float(d.style_soft_blur_spin.value())
                out["soft_color"] = QColor(d._style_soft_color)
                out["soft_pattern"] = d.style_soft_pattern_chk.isChecked()
        except Exception:                               # noqa: BLE001
            pass
        return out

    def _fonts(self, o, px):
        fn = QFont(o["family"]) if o["family"] else QFont()
        fn.setItalic(o["italic"])
        fn.setBold(o["bold"])
        fn.setPixelSize(px)
        fb = QFont(o["family"]) if o["family"] else QFont()
        fb.setItalic(o["italic"])
        fb.setBold(True)
        fb.setPixelSize(px)
        return fn, fb

    def _word_w(self, word, fmn, fmb, gbold):
        """Length of a word ALONG its line: the advance width horizontally, the
        stacked em height in vertical text (same reasoning as
        L.vertical_measurer — an upright glyph advances by one em whatever its
        width, so the font metrics are the wrong tape measure there)."""
        if self._vem:
            return sum(len(r[0]) for r in word.runs) * self._vem
        tot = 0.0
        for (t, b, _c) in (L.as_run(r) for r in word.runs):
            tot += (fmb if (gbold or b) else fmn).horizontalAdvance(t)
        return tot

    def _line_w(self, words, fmn, fmb, gbold, space_w):
        if not words:
            return 0.0
        return (sum(self._word_w(w, fmn, fmb, gbold) for w in words)
                + space_w * (len(words) - 1))

    def _hyph_split(self, word, avail, fmn, fmb, gbold, lang):
        """Split `word` (preview) so the first part incl. hyphen fits `avail`;
        latest valid break wins. Returns (left, right) or None."""
        breaks = L.hyphenate(word.text, lang)
        if not breaks:
            return None
        best = None
        for b in breaks:
            left, right = L.split_word(word, b)
            if self._word_w(left, fmn, fmb, gbold) <= avail:
                best = (left, right)
            else:
                break
        return best

    def _wrap_words(self, paras, fmn, fmb, gbold, space_w, avail_w, hyph=None):
        """Greedily wrap words (with bold runs) to width, per paragraph. With
        `hyph` (a language code) an over-wide word is split at a syllable break,
        so the preview matches the inserted result — including the same
        typographic limits as L.wrap_greedy (hyphen ladder, splits per word)."""
        lines = []
        for words in paras:
            if not words:
                lines.append([])
                continue
            cur, cur_w = [], 0.0
            queue = list(words)
            guard = 0
            ladder = 0                # lines in a row ending with a hyphen
            splits = 0                # splits of the word in hand
            pending = None            # its tail, to keep the split count

            def may_split():
                return (bool(hyph)
                        and ladder < L.HYPH_MAX_LADDER
                        and splits < L.HYPH_MAX_WORD_SPLITS)

            while queue and guard < 100000:
                guard += 1
                wd = queue.pop(0)
                if wd is not pending:
                    splits = 0
                pending = None
                ww = self._word_w(wd, fmn, fmb, gbold)
                if not cur:
                    if ww <= avail_w:
                        cur, cur_w = [wd], ww
                        ladder = 0
                    else:
                        res = (self._hyph_split(wd, avail_w, fmn, fmb, gbold, hyph)
                               if may_split() else None)
                        if res:
                            left, right = res
                            lines.append([left])
                            queue.insert(0, right)
                            cur, cur_w = [], 0.0
                            ladder += 1
                            splits += 1
                            pending = right
                        else:
                            cur, cur_w = [wd], ww
                            ladder = 0
                elif cur_w + space_w + ww <= avail_w:
                    cur.append(wd)
                    cur_w += space_w + ww
                else:
                    avail = avail_w - cur_w - space_w
                    res = (self._hyph_split(wd, avail, fmn, fmb, gbold, hyph)
                           if may_split() else None)
                    if res:
                        left, right = res
                        cur.append(left)
                        lines.append(cur)
                        queue.insert(0, right)
                        cur, cur_w = [], 0.0
                        ladder += 1
                        splits += 1
                        pending = right
                    elif ww > avail_w and may_split():
                        # too wide for the rest AND for a whole line: close this
                        # line and retry the word against the full width
                        lines.append(cur)
                        cur, cur_w = [], 0.0
                        ladder = 0
                        queue.insert(0, wd)
                        pending = wd
                    else:
                        lines.append(cur)
                        cur, cur_w = [wd], ww
                        ladder = 0
            if cur:
                lines.append(cur)
        return lines

    def _metrics(self, o, px):
        """(fmn, fmb, space_w, line_h) for a size. In vertical text a glyph
        advances by the em down the column and the columns step by the em
        across, so neither comes from the horizontal font metrics."""
        fn, fb = self._fonts(o, px)
        fmn, fmb = QFontMetricsF(fn), QFontMetricsF(fb)
        if o.get("vertical"):
            return fmn, fmb, float(px), px * o["spacing"]
        return fmn, fmb, fmn.horizontalAdvance(" "), fmn.height() * o["spacing"]

    def _fit(self, o, paras, avail_w, avail_h):
        """Largest integer pixel size at which the wrapped words fit.
        Returns (px, lines); lines is a list of word lists.

        Vertical text runs the same search with the axes swapped: a line runs
        down `avail_h` and the block of columns spreads across `avail_w`."""
        lo, hi, best = 6, 160, 6
        best_lines = [[]]
        hyph = o["hyph_lang"] if o.get("hyphenate") else None
        along, across = ((avail_h, avail_w) if o.get("vertical")
                         else (avail_w, avail_h))
        while lo <= hi:
            mid = (lo + hi) // 2
            self._vem = float(mid) if o.get("vertical") else 0.0
            fmn, fmb, space_w, line_h = self._metrics(o, mid)
            lines = self._wrap_words(paras, fmn, fmb, o["bold"], space_w,
                                     along, hyph)
            total_across = line_h * len(lines)
            max_along = max((self._line_w(ws, fmn, fmb, o["bold"], space_w)
                             for ws in lines), default=0.0)
            if total_across <= across and max_along <= along:
                best, best_lines = mid, lines
                lo = mid + 1
            else:
                hi = mid - 1
        self._vem = float(best) if o.get("vertical") else 0.0
        return best, best_lines

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = self.width(), self.height()
        self._paint_background(p, w, h)
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(0, 0, w - 1, h - 1)

        o = self._opts()
        prepared = prepare_text(self._text, o["case"], o["tidy"],
                                comic=o.get("comic", False),
                                crossbar_i=o.get("crossbar_i", False))
        prepared = prepared.replace("\r\n", "\n").replace("\r", "\n")
        clean, mask = parse_bold(prepared)
        if not clean.strip():
            p.setPen(QColor(0, 0, 0, 110))
            f = QFont()
            f.setItalic(True)
            f.setPixelSize(13)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       self._docker._tr("preview_empty"))
            p.end()
            return

        paras = [L.make_words(pt, pm)
                 for (pt, pm) in L.split_paragraphs(clean, mask)]

        m = self._MARGIN
        avail_w = max(10, w - 2 * m)
        avail_h = max(10, h - 2 * m)
        fs, lines = self._fit(o, paras, avail_w, avail_h)
        fn, fb = self._fonts(o, fs)
        fmn, fmb, space_w, line_h = self._metrics(o, fs)
        scale = fs / float(o["size_ref"])

        if o.get("vertical"):
            # _vertical_path builds one path; the coloured runs are collected
            # on the side because they have to be filled after it
            self._tinted = {}
            vpath = self._vertical_path(
                o, lines, fs, fn, fb, fmn, fmb, space_w, line_h,
                m, avail_w, avail_h)
            self._paint_path(p, vpath, o, scale, self._tinted)
            return

        ascent = fmn.ascent()
        block_h = line_h * len(lines)

        if o["valign"] == "top":
            y0 = m + ascent
        elif o["valign"] == "bottom":
            y0 = m + (avail_h - block_h) + ascent
        else:
            y0 = m + (avail_h - block_h) / 2.0 + ascent

        underline_th = max(1.0, fs * 0.06)
        gbold = o["bold"]

        path = QPainterPath()
        tinted = {}
        for i, words in enumerate(lines):
            line_w = self._line_w(words, fmn, fmb, gbold, space_w)
            if o["align"] == "left":
                x = float(m)
            elif o["align"] == "right":
                x = m + (avail_w - line_w)
            else:
                x = m + (avail_w - line_w) / 2.0
            baseline = y0 + i * line_h
            x_start = x
            for wi, wd in enumerate(words):
                if wi > 0:
                    x += space_w
                for (txt, b, c) in (L.as_run(r) for r in wd.runs):
                    rf = fb if (gbold or b) else fn
                    if txt:
                        path.addText(x, baseline, rf, txt)
                        if c:
                            tinted.setdefault(c, QPainterPath()).addText(
                                x, baseline, rf, txt)
                        x += (fmb if (gbold or b) else fmn).horizontalAdvance(txt)
            if o["underline"] and words:
                uy = baseline + max(1.0, fs * 0.12)
                path.addRect(x_start, uy, x - x_start, underline_th)

        self._paint_path(p, path, o, scale, tinted)

    def _vertical_path(self, o, lines, fs, fn, fb, fmn, fmb, space_w, line_h,
                       m, avail_w, avail_h):
        """The text as columns running down, marching leftwards from the right
        (vertical-rl) — the preview twin of the SVG that insert_text_layer
        emits. Each glyph sits in an em-high cell, centered across the column.

        `align` places the block of columns horizontally and `valign` the text
        along each column, matching the insert path.
        """
        em = float(fs)
        block_w = line_h * len(lines)
        if o["align"] == "left":
            right = m + block_w
        elif o["align"] == "right":
            right = m + avail_w
        else:
            right = m + (avail_w + block_w) / 2.0
        gbold = o["bold"]
        # baseline inside an em cell: center the ascent/descent span in the cell
        cell_baseline = (em + fmn.ascent() - fmn.descent()) / 2.0

        path = QPainterPath()
        for i, words in enumerate(lines):
            col_len = self._line_w(words, fmn, fmb, gbold, space_w)
            if o["valign"] == "top":
                y = float(m)
            elif o["valign"] == "bottom":
                y = m + (avail_h - col_len)
            else:
                y = m + (avail_h - col_len) / 2.0
            cx = right - line_h / 2.0 - i * line_h
            for wi, wd in enumerate(words):
                if wi > 0:
                    y += space_w
                for (txt, b, c) in (L.as_run(r) for r in wd.runs):
                    rf = fb if (gbold or b) else fn
                    rfm = fmb if (gbold or b) else fmn
                    for ch in txt:
                        # upright: the glyph is centered in its column, not
                        # started at its left edge
                        gx = cx - rfm.horizontalAdvance(ch) / 2.0
                        path.addText(gx, y + cell_baseline, rf, ch)
                        if c:
                            self._tinted.setdefault(
                                c, QPainterPath()).addText(
                                    gx, y + cell_baseline, rf, ch)
                        y += em
        return path

    def _paint_path(self, p, path, o, scale, tinted=None):
        """`tinted` maps a colour to the sub-path of the runs that asked for
        it; those are filled last, over the finished text, so they keep the
        outline and shadow the full path gave them."""
        out_pat = o.get("outline_pattern_img")
        fill_pat = o.get("fill_pattern_img")
        # soft (blurred) outline / glow, under everything — rendered isolated so
        # the crisp text on top stays sharp (mirrors the raster insert path)
        if o.get("soft") and (o.get("soft_px", 0) > 0 or o.get("soft_blur", 0) > 0):
            dev = p.device()
            size = QSize(max(1, dev.width()), max(1, dev.height()))
            if o.get("soft_pattern") and out_pat is not None:
                sfill = out_pat
            else:
                sfill = o.get("soft_color") or QColor(0, 0, 0)
            try:
                halo = IMG.soft_outline_image(
                    path, size, o["soft_blur"] * scale, o["soft_px"] * scale,
                    sfill)
                p.drawImage(0, 0, halo)
            except Exception:                           # noqa: BLE001
                pass
        if o["shadow"]:
            sp = QPainterPath(path)
            sp.translate(o["shadow_dx"] * scale, o["shadow_dy"] * scale)
            p.fillPath(sp, QBrush(o["shadow_color"]))
        _tgt = o.get("outline_pattern_target", "outline1")
        _obr = (_scaled_pattern_brush(
                    out_pat, o.get("outline_pattern_scale", 100) * scale)
                if out_pat is not None else None)
        _rings = _style_rings(o)
        _want = {"outline1": (0,), "outline2": (1,),
                 "both": (0, 1)}.get(_tgt, ())
        for _i in sorted(range(len(_rings)), key=lambda i: -_rings[i][1]):
            _col, _w = _rings[_i]
            _br = (_obr if (_obr is not None and _i in _want)
                   else QBrush(QColor(_col)))
            _pen = QPen(_br, max(0.5, _w * scale))
            _pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            _pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.strokePath(path, _pen)
        if fill_pat is not None:
            p.fillPath(path, _fill_brush(
                fill_pat, o.get("fill_scale", 100) * scale,
                o.get("fill_stretch", False), path.boundingRect()))
        else:
            p.fillPath(path, QBrush(o["color"]))
        # a pattern fill replaces the colour of every glyph, so a per-word
        # colour under one would be a promise the insert cannot keep either
        if tinted and fill_pat is None:
            for hexval, sub_path in tinted.items():
                p.fillPath(sub_path, QBrush(QColor(hexval)))
        p.end()

    def _paint_background(self, p, w, h):
        # the live preview has no stored opts dict - it asks the docker each
        # time it paints, which is also where the colours come from
        _paint_checker(p, w, h, dark=_checker_dark(self._opts()))


def _checker_dark(opts):
    # Called from paintEvent, so it has to be impossible for this to raise:
    # a wrong guess costs contrast, an exception costs the whole preview
    # (and in Krita a dialog saying so, over the page).
    """Does this style need the dark check? See OL.wants_dark_backdrop.

    A pattern fill is left on the light one: its colours are the pattern's,
    not the style's, and guessing from a fill nobody set would be worse than
    the one case it is wrong for.
    """
    try:
        if not hasattr(opts, "get"):
            return False
        if opts.get("fill_pattern") or opts.get("fill_pat"):
            return False
        # a ring's colour comes through as a QColor or as "#rrggbb",
        # depending on whether it was set in the UI or read from a style
        rings = [c for c in (_rgb_of(col) for col, _w in _style_rings(opts))
                 if c]
        return OL.wants_dark_backdrop(_rgb_of(opts.get("color")), rings)
    except Exception:                               # noqa: BLE001
        return False


def _rgb_of(col):
    """(r, g, b) from a QColor or a #rrggbb string, or None."""
    if col is None:
        return None
    if hasattr(col, "red"):
        return (col.red(), col.green(), col.blue())
    try:
        c = QColor(col)
        return (c.red(), c.green(), c.blue()) if c.isValid() else None
    except Exception:                               # noqa: BLE001
        return None


def _paint_checker(p, w, h, dark=False):
    """The checkerboard behind a preview.

    Light by default, dark when the text would vanish on it - white text on
    a light check is invisible, and a page lettered in white is an ordinary
    page, not a corner case.
    """
    base, alt = ((0x3C, 0x33) if dark else (0xEE, 0xDB))
    p.fillRect(0, 0, w, h, QColor(base, base, base))
    tile = 9
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(alt, alt, alt))
    y = 0
    row = 0
    while y < h:
        x = (row % 2) * tile
        while x < w:
            p.fillRect(x, y, tile, tile, QColor(alt, alt, alt))
            x += 2 * tile
        y += tile
        row += 1


# ---------------------------------------------------------------------------
# TextShapR: visual picker for text-shape arrangements
# ---------------------------------------------------------------------------

# Auto-fit floor for the TextShapR candidate search: the smallest size a shape
# may shrink to before it is rejected. Not the docker's target size (size_spin),
# which is the *maximum*; there is no separate minimum-size setting to route to.
SHAPER_MIN_PX = 6

#: the ceiling for the automatic size. Nothing in the measurements wanted
#: one - the median ratio holds for a single word as it does for fifteen -
#: but with no selection at all the "box" is the whole page, and lettering
#: half a page high helps nobody.
AUTO_SIZE_MAX_PX = 400


class ShapeCard(QFrame):
    """One numbered thumbnail in the TextShapR grid: a fixed arrangement of the
    text (run lists per line) painted with the docker's current font/color/
    effects, scaled by the shared factor `scale` so all cards are comparable."""

    clicked = pyqtSignal(int)
    W, H = 200, 120

    def __init__(self, index, cand, opts, scale, best=False, w=None, h=None,
                 custom=False):
        super().__init__()
        self._index = index
        self._cand = cand
        self._o = opts
        self._scale = scale
        self._selected = False
        self._best = best
        self._custom = custom
        self.setFixedSize(int(w or self.W), int(h or self.H))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_size(self, w, h, scale):
        self._scale = scale
        self.setFixedSize(int(w), int(h))
        self.update()

    def set_selected(self, on):
        if self._selected != bool(on):
            self._selected = bool(on)
            self.update()

    def set_custom(self, on):
        """Mark this card as a hand-edited arrangement (✎ instead of ★)."""
        if self._custom != bool(on):
            self._custom = bool(on)
            self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._index)
        super().mousePressEvent(event)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = self.width(), self.height()
        _paint_checker(p, w, h, dark=_checker_dark(self._o))

        o = self._o
        s = self._scale
        lines = self._cand["lines"]
        fpx = max(1, int(round(self._cand["px"] * s)))
        fn = QFont(o["family"]) if o["family"] else QFont()
        fn.setBold(o["bold"])
        fn.setItalic(o["italic"])
        fn.setPixelSize(fpx)
        fb = QFont(fn)
        fb.setBold(True)
        fmn, fmb = QFontMetricsF(fn), QFontMetricsF(fb)
        line_h = fmn.height() * o["spacing"]

        def run_w(runs):
            return sum((fmb if (o["bold"] or b) else fmn).horizontalAdvance(t)
                       for (t, b, _c) in (L.as_run(r) for r in runs))

        block_h = line_h * len(lines)
        y0 = (h - block_h) / 2.0 + fmn.ascent()
        path = QPainterPath()
        underline_th = max(1.0, fpx * 0.06)
        # place each line with the SAME helper the insert path uses, so the
        # thumbnail's alignment matches the layer that Apply will produce.
        xs = L.line_x_positions([run_w(r) for r in lines],
                                o["align"], 6.0, w / 2.0, w - 6.0)
        for i, runs in enumerate(lines):
            x = xs[i]
            baseline = y0 + i * line_h
            x_start = x
            for (txt, b) in (L.as_run(r)[:2] for r in runs):
                rf = fb if (o["bold"] or b) else fn
                if txt:
                    path.addText(x, baseline, rf, txt)
                    x += (fmb if (o["bold"] or b) else fmn).horizontalAdvance(txt)
            if o["underline"] and runs:
                path.addRect(x_start, baseline + max(1.0, fpx * 0.12),
                             x - x_start, underline_th)

        # same bottom-to-top order as the inserted layer: shadow, 2nd outline,
        # outline, fill
        if o["shadow"]:
            sp = QPainterPath(path)
            sp.translate(o["shadow_dx"] * s, o["shadow_dy"] * s)
            p.fillPath(sp, QBrush(o["shadow_color"]))
        for _col, _w in _style_rings(o):
            _pen = QPen(QColor(_col))
            _pen.setWidthF(max(0.5, _w * s))
            _pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            _pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.strokePath(path, _pen)
        p.fillPath(path, QBrush(o["color"]))

        # number badge (top-right) + selection frame
        p.setPen(QColor(0, 0, 0, 130))
        bf = QFont()
        bf.setPixelSize(11)
        p.setFont(bf)
        p.drawText(self.rect().adjusted(0, 3, -6, 0),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, str(self._index + 1))
        # the size this arrangement would come out at. Which size you are
        # getting was the one thing the cards never said, and it is the
        # whole question as soon as the size is chosen for you.
        p.setPen(QColor(0, 0, 0, 120))
        p.drawText(self.rect().adjusted(0, 0, -6, -3),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                   "%d px" % int(round(self._cand.get("px") or 0)))
        if self._custom:                     # hand-edited arrangement
            p.setPen(QColor(0x2D, 0x8C, 0xEB))
            p.drawText(self.rect().adjusted(6, 3, 0, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, "\u270e")
        elif self._best:
            p.setPen(QColor(0x2E, 0x8B, 0x57))
            p.drawText(self.rect().adjusted(6, 3, 0, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, "\u2605")
        frame = QPen(QColor(0x2D, 0x8C, 0xEB), 2) if self._selected \
            else QPen(QColor(0, 0, 0, 70), 1)
        p.setPen(frame)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(1, 1, w - 2, h - 2)
        p.end()


class TextShapRWidget(QWidget):
    """TextShapR picker as its own docker tab: shows the current line wrapped
    into several candidate shapes (mode bar: Balanced / Round / Tall / Wide,
    plus a Hyphenation toggle) as numbered thumbnails that reflow to the docker
    width. Click selects; Apply inserts the chosen arrangement through the
    normal insert path; Apply + next also advances. Number keys select a card,
    Shift+number applies and advances."""

    _MODES = ("balanced", "round", "tall", "wide")

    def __init__(self, docker):
        super().__init__()
        self._docker = docker
        t = docker._tr

        lay = QVBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        self.setLayout(lay)

        bar = FlowLayout(margin=0, spacing=4)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        for i, mode in enumerate(self._MODES):
            b = QPushButton(t("shaper_" + mode))
            b.setCheckable(True)
            if i == 0:
                b.setChecked(True)
            self._mode_group.addButton(b, i)
            bar.addWidget(b)
        self._mode_group.buttonClicked.connect(lambda *_a: self._reshuffle())
        # auto-pick the round shape when the selection is an ellipse
        self.auto_shape_btn = QPushButton(t("shaper_auto"))
        self.auto_shape_btn.setCheckable(True)
        self.auto_shape_btn.setChecked(True)
        self.auto_shape_btn.setToolTip(t("shaper_auto_tip"))
        self.auto_shape_btn.toggled.connect(lambda *_a: self._reshuffle())
        bar.addWidget(self.auto_shape_btn)
        # live: insert the selected candidate onto the canvas (replacing)
        # so you see it at the real page position; off by default.
        self.live_btn = QPushButton(t("shaper_live"))
        self.live_btn.setCheckable(True)
        self.live_btn.setToolTip(t("shaper_live_tip"))
        self.live_btn.toggled.connect(self._on_live_toggle)
        bar.addWidget(self.live_btn)
        # the size out of the bubble rather than out of the Type tab's
        # "Max size" - see _auto_px for what "out of the bubble" means
        self.autosize_btn = QPushButton(t("shaper_size"))
        self.autosize_btn.setCheckable(True)
        # off to begin with: it only knows the room when the selection
        # says what it is, and a rectangle - which is what people draw -
        # does not. See _shaped.
        self.autosize_btn.setChecked(False)
        self.autosize_btn.setToolTip(t("shaper_size_tip"))
        self.autosize_btn.toggled.connect(lambda *_a: self._reshuffle())
        bar.addWidget(self.autosize_btn)
        # match: cap the size at the last inserted bubble for a uniform page
        self.match_btn = QPushButton(t("shaper_match"))
        self.match_btn.setCheckable(True)
        self.match_btn.setToolTip(t("shaper_match_tip"))
        self.match_btn.toggled.connect(lambda *_a: self._reshuffle())
        bar.addWidget(self.match_btn)
        # hyphenation is a toggle on top of the mode, not exclusive with it
        self.hyph_btn = QPushButton(t("shaper_hyph"))
        self.hyph_btn.setCheckable(True)
        self.hyph_btn.setChecked(docker.hyph_chk.isChecked())
        self.hyph_btn.toggled.connect(lambda *_a: self._reshuffle())
        bar.addWidget(self.hyph_btn)
        # de-hyphenation: rejoin words the source split across a line before
        # reshaping (the inverse of hyphenation; off by default).
        self.dehyph_btn = QPushButton(t("shaper_dehyph"))
        self.dehyph_btn.setCheckable(True)
        self.dehyph_btn.setToolTip(t("shaper_dehyph_tip"))
        self.dehyph_btn.toggled.connect(lambda *_a: self._reshuffle())
        bar.addWidget(self.dehyph_btn)
        lay.addLayout(bar)

        self._empty = QLabel(t("shaper_empty"))
        self._empty.setWordWrap(True)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._empty)

        # The thumbnails reflow to the available width, so their rows follow the
        # docker size (a wider docker fits more cards per row).
        self._grid_host = QWidget()
        self._flow = FlowLayout(margin=0, spacing=8)
        self._grid_host.setLayout(self._flow)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.StyledPanel)
        scroll.setWidget(self._grid_host)
        lay.addWidget(scroll, 1)

        self._hint = QLabel(t("shaper_hint"))
        self._hint.setStyleSheet("color: gray;")
        self._hint.setWordWrap(True)
        lay.addWidget(self._hint)

        # Manual break editor: a plain text field showing the arrangement,
        # one line per line. Edit the breaks (or a word) directly; the
        # thumbnail follows and the canvas preview follows shortly after.
        self._brk_box = QWidget()
        _brk_lay = QVBoxLayout()
        _brk_lay.setContentsMargins(0, 0, 0, 0)
        _brk_lay.setSpacing(2)
        self._brk_box.setLayout(_brk_lay)
        self.lbl_break = QLabel(t("shaper_break_label"))
        self.lbl_break.setStyleSheet("color: gray;")
        _brk_lay.addWidget(self.lbl_break)
        self.break_edit = QPlainTextEdit()
        self.break_edit.setToolTip(t("shaper_break_tip"))
        self.break_edit.setMaximumHeight(90)
        self.break_edit.textChanged.connect(self._on_break_text_changed)
        _brk_lay.addWidget(self.break_edit)
        self._brk_box.setVisible(False)
        self._break_timer = QTimer(self)
        self._break_timer.setSingleShot(True)
        self._break_timer.setInterval(350)
        self._break_timer.timeout.connect(self._live_preview)
        lay.addWidget(self._brk_box)

        foot = QHBoxLayout()
        self.best_btn = QPushButton(t("shaper_best"))
        self.best_btn.setToolTip(t("shaper_best_tip"))
        self.best_btn.clicked.connect(self._select_best)
        foot.addWidget(self.best_btn)
        foot.addStretch(1)
        self.apply_btn = QPushButton(t("shaper_apply"))
        self.apply_btn.clicked.connect(lambda: self._apply(False))
        foot.addWidget(self.apply_btn)
        self.apply_next_btn = QPushButton(t("shaper_apply_next"))
        self.apply_next_btn.setDefault(True)
        self.apply_next_btn.clicked.connect(lambda: self._apply(True))
        foot.addWidget(self.apply_next_btn)
        lay.addLayout(foot)

        self._cards = []
        self._cands = []
        self._sel = -1
        # What the cards were built from, so a re-fit (size/style/mode change)
        # can put the selection back instead of jumping to card 1.
        self._text_key = None
        # The PINNED arrangement (markup lines). Once the user picks a card its
        # exact line breaks are pinned here and re-fitted on every style change,
        # so the selected shape NEVER silently turns into another one — only new
        # text or an explicit reshuffle (mode/hyphenation toggle) drops it.
        self._custom = None
        self._custom_index = 0         # the slot it was picked/edited in
        self._custom_hand = False      # True only for a hand-EDITED pin (badge)
        self._last_box = (1.0, 1.0)
        self._last_cap = 0             # the size cap the cards were fitted to
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(120)
        self._resize_timer.timeout.connect(self._relayout_cards)
        self.refresh()

    def showEvent(self, ev):
        # Refresh when the tab becomes visible: the current line, selection or
        # style may have changed while another tab was in front.
        super().showEvent(ev)
        self.refresh()

    # -- data --

    def _box(self):
        """Box to fit into: the selection, else the whole image, else a
        default box (no document open). Returns (w, h, has_doc, shape,
        rows, spans)
        where shape is 'round' for a roughly elliptical selection, else
        'rect'/None, and rows is its sampled outline (see `_sel_shape`) or
        None when there is no selection to sample."""
        try:
            doc = Krita.instance().activeDocument()
        except Exception:
            doc = None
        if doc is None:
            return 400.0, 300.0, False, None, None, None
        sel = doc.selection()
        if sel is not None:
            try:
                w, h = float(sel.width()), float(sel.height())
                if w > 0 and h > 0:
                    kind, rows, spans = self._sel_shape(sel)
                    if not self._shaped(kind, rows):
                        # a plain rectangle says nothing about the balloon
                        # inside it - so look at the page and trace it
                        got = self._traced_shape(doc, sel)
                        if got:
                            kind, rows, spans = got
                    return w, h, True, kind, rows, spans
            except Exception:
                pass
        return (float(doc.width()), float(doc.height()), True,
                None, None, None)

    def _traced_shape(self, doc, sel):
        """The balloon inside a rectangular marquee, as (kind, rows, spans).

        None when there is nothing to trace: a page whose text is still on
        it, a rectangle over open art, a selection too big to be a balloon.
        Cached per document and rectangle, because the page has to be read
        whole for it and a refresh happens on every keystroke.
        """
        try:
            x, y = int(sel.x()), int(sel.y())
            bw, bh = int(sel.width()), int(sel.height())
            key = (doc.fileName() or id(doc), x, y, bw, bh)
            if getattr(self, "_trace_key", None) == key:
                return self._trace_val
            self._trace_key = key
            self._trace_val = None
            if bw < 16 or bh < 16:
                return None
            gray, w, h = grab_gray(doc)
            if gray is None:
                return None                     # a format we cannot read
            poly = BB.contour_in_box(gray, w, h, (x, y, bw, bh))
            if not poly or len(poly) < 3:
                return None                     # no rim in there to follow
            mask = BB.mask_from_poly(poly, x, y, bw, bh)
            if not mask:
                return None
            rows, spans = self._profile_from_mask(mask, bw, bh)
            if not rows or min(rows) >= self._SHAPED_AT:
                return None                     # it filled the rectangle
            self._trace_val = ("round", rows, spans)
            return self._trace_val
        except Exception:                       # noqa: BLE001
            return None                         # never break a refresh

    @classmethod
    def _profile_from_mask(cls, mask, bw, bh):
        """The same profile _sel_shape samples, taken from a mask instead of
        a selection: per band the widest run as a fraction, and the stretch
        of x that every row of the band shares."""
        rows, spans = [], []
        widest = 0.0
        for i in range(cls._SHAPE_ROWS):
            y0 = int(i * bh / cls._SHAPE_ROWS)
            y1 = max(y0 + 1, int((i + 1) * bh / cls._SHAPE_ROWS))
            lo, hi, wide = 1.0, 0.0, 0.0
            for y in range(y0, min(y1, bh)):
                base = y * bw
                first = last = -1
                for x in range(bw):
                    if mask[base + x]:
                        if first < 0:
                            first = x
                        last = x
                if first < 0:
                    continue
                wide = max(wide, (last - first + 1) / float(bw))
                lo = min(lo, first / float(bw))
                hi = max(hi, (last + 1) / float(bw))
            widest = max(widest, wide)
            rows.append(wide)
            spans.append((lo, hi) if hi > lo else (0.0, 0.0))
        if widest <= 0:
            return None, None
        # normalised to the widest row, the way _sel_shape reports it
        return [r / widest for r in rows], spans

    #: How many rows of the selection are sampled for its outline profile.
    #: A speech balloon's silhouette is smooth, so a couple of dozen samples
    #: describe it as well as hundreds would.
    _SHAPE_ROWS = 20

    @classmethod
    def _sel_shape(cls, sel):
        """(kind, rows) for a selection: 'round' when it fills clearly less
        than its bounding box (an elliptical marquee is ~pi/4), else 'rect';
        `rows` is its outline sampled top to bottom as `_SHAPE_ROWS` width
        fractions normalised to the widest row — the shaper judges fill, rim
        clearance and silhouette against that instead of the bounding box.
        Returns ('rect', None) when the mask can't be read."""
        try:
            w, h = int(sel.width()), int(sel.height())
            if w <= 0 or h <= 0:
                return "rect", None
            data = sel.pixelData(sel.x(), sel.y(), w, h)
            if not data or len(data) < w * h:
                return "rect", None
            col_step = max(1, w // 160)         # bound the work on huge selections
            sub = max(1, min(4, h // cls._SHAPE_ROWS))
            marked = total = 0
            rows, spans = [], []

            def run_of(y):
                """(first, last, columns) of the longest marked run in
                row `y`. A row's total marked width is not a usable
                width - it can be two lobes with a gap - and it does not
                say where the width sits either."""
                base = y * w
                best_a = best_b = cur_a = -1
                best_n = at = 0
                hits = 0
                for x in range(0, w, col_step):
                    if data[base + x]:
                        hits += 1
                        if cur_a < 0:
                            cur_a = at
                        if at - cur_a + 1 > best_n:
                            best_n = at - cur_a + 1
                            best_a, best_b = cur_a, at
                    else:
                        cur_a = -1
                    at += 1
                return best_a, best_b, max(1, at), hits, at

            for i in range(cls._SHAPE_ROWS):
                # the wrap asks how wide the balloon is ON THIS LINE, so
                # the profile is one row's own width, as it always was
                mid = min(h - 1, int((i + 0.5) / cls._SHAPE_ROWS * h))
                a, b, cols, hits, seen = run_of(mid)
                marked += hits
                total += seen
                rows.append(((b - a + 1) / float(cols)) if b >= a else 0.0)
                # the SIZE asks what width a rectangle gets across the
                # whole band, which is what every row in it shares
                lo, hi = 0.0, 1.0
                for k in range(sub):
                    y = min(h - 1, int((i + (k + 0.5) / sub)
                                       / cls._SHAPE_ROWS * h))
                    a2, b2, cols2, _hits, _seen = run_of(y)
                    if b2 < a2:
                        lo, hi = 0.0, 0.0
                        break
                    lo = max(lo, a2 / float(cols2))
                    hi = min(hi, (b2 + 1) / float(cols2))
                    if hi <= lo:
                        lo, hi = 0.0, 0.0
                        break
                spans.append((lo, hi))
            widest = max(rows) if rows else 0.0
            if widest <= 0:
                return "rect", None, None
            profile = [r / widest for r in rows]
            frac = marked / float(total) if total else 0.0
            return ("round" if frac < 0.9 else "rect"), profile, spans
        except Exception:
            return "rect", None, None

    def _opts(self):
        d = self._docker
        return {
            "family": d.font_picker.currentFamily() or "",
            "bold": d.bold_chk.isChecked(),
            "italic": d.italic_chk.isChecked(),
            "underline": d.underline_chk.isChecked(),
            "color": QColor(d._color),
            "align": d.align_combo.currentData() or "center",
            "spacing": d.spacing_spin.value() / 100.0,
            "outline": d.outline_chk.isChecked(),
            "outline_color": QColor(d._outline_color),
            "outline_px": float(d.outline_spin.value()),
            "outline2_color": QColor(d._outline2_color),
            "outline2_px": float(d.outline2_spin.value()),
            "rings": d._all_rings(),
            "shadow": d.shadow_chk.isChecked(),
            "shadow_color": QColor(d._shadow_color),
            "shadow_dx": float(d.shadow_x_spin.value()),
            "shadow_dy": float(d.shadow_y_spin.value()),
        }

    def _card_dims(self, box_w, box_h):
        """Card size from the current width: wider docker = bigger cards,
        and the height follows the bubble proportion so text is not cut."""
        avail = max(140, self.width() - 12)
        cols = max(1, int(avail // 210))
        cw = max(160, min(440, int(avail / cols) - 8))
        ratio = (box_h / float(box_w)) if box_w > 0 else 0.62
        ch = int(max(90, min(cw * 1.7, cw * ratio)))
        return cw, ch

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if hasattr(self, "_resize_timer"):
            self._resize_timer.start()

    def _relayout_cards(self):
        """Resize existing cards to the new docker width (no regeneration,
        so the selection is kept)."""
        if not self._cards:
            return
        box_w, box_h = self._last_box
        cw, ch = self._card_dims(box_w, box_h)
        scale = min((cw - 12) / box_w, (ch - 12) / box_h)
        for card in self._cards:
            card.set_size(cw, ch, scale)

    @staticmethod
    def _cand_key(cand):
        """Identity of an arrangement: its lines as markup. Only 'px' changes
        when the same arrangement is re-fitted at another size, so this key
        survives a size/style change and can restore the selection."""
        try:
            return tuple(L.runs_markup(r) for r in (cand.get("lines") or []))
        except Exception:
            return ()

    def _fit_params(self, sel_shape, max_px=None):
        """(measurer, mode, max_px) for the current style and box shape.

        Shared by the card refresh and the batch run so a batched bubble is
        fitted with exactly the settings the picker would have shown for it —
        including "match size", which is what keeps a batched page uniform.
        """
        d = self._docker
        measurer = _make_measurer(d.font_picker.currentFamily(),
                                  d.spacing_spin.value() / 100.0,
                                  d.bold_chk.isChecked(),
                                  d.italic_chk.isChecked())
        mode = self._MODES[max(0, self._mode_group.checkedId())]
        if self.auto_shape_btn.isChecked() and sel_shape == "round":
            # An elliptical selection gets an ellipse fitted into it.
            # A batch run was briefly made to force this, on a
            # measurement that turned out to be an artefact of the
            # bench's own measurer: with that fixed, the mode makes no
            # difference to the SIZE (1.02-1.03 either way) and the
            # round fit is the WORSE one for the arrangement (its own
            # shape first 31 % of the time against 36-38 %). So it
            # stays what the user asked for.
            mode = "round"
        if max_px is None:
            max_px = d.size_spin.value()
            last = getattr(d, "_last_insert_px", None)
            if self.match_btn.isChecked() and last:
                max_px = min(max_px, int(last))   # match neighbouring bubbles
        return measurer, mode, max_px

    #: a silhouette whose narrowest band is at least this wide is a
    #: rectangle for this purpose - nothing about it says where the
    #: balloon inside it ends
    _SHAPED_AT = 0.92

    @classmethod
    def _shaped(cls, sel_shape, sel_rows):
        """Does the selection say what room there is?

        An elliptical or freehand marquee describes the balloon, and
        the largest rectangle inside it is the room: measured against
        246 finished bubbles, the size that comes out is 0.88 of the
        one the letterer chose.

        A plain rectangle does not. Dragged loosely round a balloon -
        which is how a rectangle gets drawn - it gives 0.62, half again
        too big, and the lettering spills over the balloon's sides.
        Reading the balloon out of the page was tried: a flood fill
        walks straight over the rim at any scale cheap enough to run on
        every keystroke, and BubblR's own detector wants text inside a
        balloon, which a cleaned one has not got. So a rectangle keeps
        the old cap - "Max size" - rather than a guess.
        """
        if sel_shape == "round" and not sel_rows:
            return True
        if not sel_rows:
            return False
        return min(sel_rows) < cls._SHAPED_AT

    def _note_cap(self, auto, sel_shape, sel_rows):
        """Write on the button where the size cap just came from.

        Which size you are getting, and why, is the whole question once
        the size is chosen for you - and "it did nothing" and "it chose
        this" look identical from outside. So the button says: the size
        when it decided one, "Max" when the selection told it nothing,
        and nothing at all when it is switched off.
        """
        try:
            name = self._docker._tr("shaper_size")
            if not self.autosize_btn.isChecked():
                self.autosize_btn.setText(name)
            elif auto:
                self.autosize_btn.setText("%s · %d px" % (name, auto))
            elif not self._shaped(sel_shape, sel_rows):
                self.autosize_btn.setText("%s · %s"
                                          % (name, self._docker._tr(
                                              "shaper_size_rect")))
            else:
                self.autosize_btn.setText(name)
        except Exception:                                   # noqa: BLE001
            pass

    def _auto_px(self, clean, mask, measurer, box_w, box_h,
                 sel_shape, sel_rows, sel_spans=None):
        """The size the bubble itself asks for, or None.

        The largest size the text fits at inside the biggest rectangle
        that fits inside the selection. The bounding box is the wrong
        room to measure: its corners are outside the balloon, and
        fitting to it comes out half again too big (measured - see
        L.inner_rect). The arrangement is free to use the balloon's
        full shape afterwards; this only decides how big the letters
        are.
        """
        d = self._docker
        if not self._shaped(sel_shape, sel_rows):
            return None             # see _shaped: a rectangle says nothing
        iw, ih = L.inner_rect(box_w, box_h, sel_shape or "rect", sel_rows,
                              spans=sel_spans)
        if iw < 4 or ih < 4:
            return None
        try:
            px, _lines, _lh, _a, _d2, fitted = L.fit_text(
                clean, measurer, iw, ih, AUTO_SIZE_MAX_PX, SHAPER_MIN_PX,
                d.pad_pair(), shape="rect", mask=mask,
                hyphenate=self.hyph_btn.isChecked(),
                lang=d._hyph_lang_for(clean))
        except Exception:                                   # noqa: BLE001
            return None
        return px if (px and fitted) else None

    def candidates_for(self, clean, mask, box_w, box_h,
                       sel_shape=None, sel_rows=None, max_px=None, limit=10,
                       sel_spans=None, auto=None, size_cap=None):
        """Ranked arrangements for `clean` in a box — no widgets touched.

        The card grid is one caller, the batch run the other: the batch needs
        the same ★ pick the user would see, for a bubble that is not the one
        currently on screen, so the fitting had to come apart from the cards.
        Returns [] on any failure (no font, no text, a fitter that gave up).
        """
        d = self._docker
        if not d.font_picker.currentFamily() or not clean.strip():
            return []
        caller_px = max_px          # a size asked for by name wins over auto
        measurer, mode, max_px = self._fit_params(sel_shape, max_px)
        # A batch run brings its own range (size_cap) and the Style tab's
        # size field does not apply to it: a page is lettered bubble by
        # bubble, and what the tab happens to show is about the one line
        # someone was typing. The floor is handed to the fitter, so a
        # bubble that cannot hold readable text is skipped rather than
        # filled with something too small to read.
        cap_lo, cap_hi = 0, 0
        if size_cap:
            try:
                cap_lo, cap_hi = int(size_cap[0] or 0), int(size_cap[1] or 0)
            except Exception:                   # noqa: BLE001
                cap_lo, cap_hi = 0, 0
        if caller_px is None and cap_hi > 0:
            max_px = cap_hi
            last = getattr(d, "_last_insert_px", None)
            if self.match_btn.isChecked() and last:
                max_px = min(max_px, int(last))
        self._last_cap = max_px     # what the cards were actually fitted to
        # `auto` is the caller's answer to "size it yourself?" and only the
        # card grid leaves it open; a batch run brings its own setting and
        # must not be overruled by the button on a tab it never shows. The
        # size that comes out is a different thing - auto_px - and reusing
        # the one name for both is how the argument used to get lost here.
        want_auto = (self.autosize_btn.isChecked() if auto is None
                     else bool(auto))
        auto_px = None
        if caller_px is None and want_auto:
            auto_px = self._auto_px(clean, mask, measurer, box_w, box_h,
                                    sel_shape, sel_rows, sel_spans)
            if auto_px:
                max_px = auto_px
                if cap_hi > 0:
                    max_px = min(max_px, cap_hi)
                last = getattr(d, "_last_insert_px", None)
                if self.match_btn.isChecked() and last:
                    max_px = min(max_px, int(last))   # a page stays even
                self._last_cap = max_px
        if caller_px is None:
            self._note_cap(auto_px, sel_shape, sel_rows)
        try:
            return L.shape_candidates(
                clean, measurer, box_w, box_h,
                max_px, max(SHAPER_MIN_PX, cap_lo), d.pad_pair(),
                mode=mode, hyphenate=self.hyph_btn.isChecked(),
                lang=d._hyph_lang_for(clean), mask=mask, limit=limit,
                dehyphenate=self.dehyph_btn.isChecked(),
                inset=self._outline_inset(),
                shape_rows=sel_rows)
        except Exception:
            return []

    def refresh(self):
        """Regenerate the candidates for the current line and rebuild the
        cards. Never raises; with no font/text it shows a hint instead.

        As long as the text stays the same, the chosen card stays chosen: the
        arrangement is looked up again after the re-fit (and a hand-edited one
        is re-fitted and kept). Only new text starts over at the best card."""
        if not hasattr(self._docker, "font_picker"):
            return
        d = self._docker
        prev_key = self._cand_key(self._cands[self._sel]) \
            if 0 <= self._sel < len(self._cands) else None
        # The pin outranks whatever is selected right now: a refresh that
        # could not fit the pinned shape leaves the selection on some other
        # card, and without this the NEXT refresh would restore that card
        # instead of the shape you picked - the pin would survive in name
        # only. The pin is already stored in the key's own form.
        if self._custom:
            prev_key = tuple(self._custom)
        prev_index = self._sel
        for card in self._cards:
            self._flow.removeWidget(card)
            card.setParent(None)
            card.deleteLater()
        self._cards = []
        self._cands = []
        self._sel = -1

        family = d.font_picker.currentFamily()
        clean, mask = parse_bold(d._prepared_text(d._current_text()))
        box_w, box_h, has_doc, sel_shape, sel_rows, sel_spans = self._box()
        same_text = (self._text_key == clean)
        self._text_key = clean
        if not same_text:                  # a new line starts over
            prev_key = None
            prev_index = -1
            self._custom = None
            self._custom_hand = False

        if family and clean.strip():
            measurer, _mode, _cap = self._fit_params(sel_shape)
            # No cap passed on purpose: one place decides it, and passing
            # one here would read as "the caller means this size" and turn
            # the automatic size off on the very path that draws the cards.
            self._cands = self.candidates_for(clean, mask, box_w, box_h,
                                              sel_shape, sel_rows, limit=10)
            # a hand-edited arrangement survives the re-fit as its own card
            if self._custom:
                self._readd_custom(measurer, box_w, box_h,
                                   d.pad_pair(),
                                   self._last_cap)

        have = bool(self._cands)
        self._empty.setVisible(not have)
        self.apply_btn.setEnabled(have)
        self.apply_next_btn.setEnabled(have)
        self.best_btn.setEnabled(have)
        self._hint.setText(self._docker._tr(
            "shaper_hint" if has_doc else "shaper_no_doc"))
        if not have:
            self._brk_box.setVisible(False)
            return
        o = self._opts()
        self._last_box = (box_w, box_h)
        cw, ch = self._card_dims(box_w, box_h)
        # one shared scale so the size differences between shapes stay visible
        scale = min((cw - 12) / box_w, (ch - 12) / box_h)
        for i, cand in enumerate(self._cands):
            custom = bool(cand.get("custom"))
            card = ShapeCard(i, cand, o, scale, best=(i == 0 and not custom),
                             w=cw, h=ch, custom=custom)
            card.clicked.connect(lambda i: self._select(i, user=True))
            self._flow.addWidget(card)
            self._cards.append(card)
        self._select(self._restore_index(prev_key, prev_index))

    def _readd_custom(self, measurer, box_w, box_h, pad_frac, max_px):
        """Re-fit the picked arrangement to the current style/box and put it
        back into the candidate list (at the slot it was picked from).

        This is what "the shape you pick stays picked" rests on: the line
        breaks are fixed and only the SIZE is searched, so a style change
        makes the text smaller rather than making it a different shape.

        `pad_frac` is (sideways, up-and-down) - one number is still accepted,
        because a saved style from before there were two has only one. Being
        handed the pair and using it as a single number is how this used to
        fail: the multiplication raised, the except below read it as "does
        not fit", and the pin was dropped on every refresh.
        """
        word_lines = []
        for ln in self._custom:
            c, m = parse_bold(ln)
            ws = L.make_words(c, list(m))
            if ws:
                word_lines.append(ws)
        if not word_lines:
            return
        try:
            pad_w, pad_h = pad_frac
        except TypeError:
            pad_w = pad_h = pad_frac
        _ins = 2.0 * self._outline_inset()
        try:
            res = L.fit_fixed_lines(word_lines, measurer,
                                    box_w * (1.0 - pad_w) - _ins,
                                    box_h * (1.0 - pad_h) - _ins,
                                    max_px, SHAPER_MIN_PX)
        except Exception:                           # noqa: BLE001
            res = None
        if not res:
            # It does not fit even at the smallest size the shaper will go
            # to - a bubble that small, or an outline that wide. The pin is
            # KEPT: the next change to the style may well make room again,
            # and silently handing back a different shape is the thing this
            # whole path exists to prevent.
            return
        px, wl = res
        runs = [L.line_runs(ws) for ws in wl]
        cand = {"px": px, "k": len(runs), "lines": runs,
                "words": [list(ws) for ws in wl],
                "custom": bool(self._custom_hand)}
        key = self._cand_key(cand)
        if any(self._cand_key(c) == key for c in self._cands):
            return                       # the edit matches a generated shape
        i = self._custom_index
        if not 0 <= i <= len(self._cands):
            i = len(self._cands)
        self._cands.insert(i, cand)      # back into the slot it was edited in

    def _outline_inset(self):
        """Per-side px to reserve for the outline so outlined text stays inside
        the bubble (the stroke extends ~half its width beyond the glyph; a soft
        outline spreads further)."""
        d = self._docker
        if not d.outline_chk.isChecked():
            return 0.0
        px = max(d.outline_spin.value(), d.outline2_spin.value()) / 2.0
        try:
            if d._patterns_on() and d.style_soft_chk.isChecked():
                px += (d.style_soft_width_spin.value()
                       + 2.0 * d.style_soft_blur_spin.value())
        except Exception:                               # noqa: BLE001
            pass
        return float(px)

    def _restore_index(self, key, index):
        """Card to select after a rebuild: the same arrangement if it is still
        there, else the same slot, else the recommended first card."""
        if key:
            for i, cand in enumerate(self._cands):
                if self._cand_key(cand) == key:
                    return i
        if 0 <= index < len(self._cands):
            return index
        return 0

    # -- interaction --

    def restyle(self):
        """Re-fit after a style change (font, size, spacing, alignment).

        Rebuilds the cards with the new style and, when 'live' is on, pushes
        the selection back onto the page — so changing the size shows the
        difference here AND on the canvas straight away."""
        self.refresh()
        self._live_preview()

    def _select(self, index, user=False):
        if not (0 <= index < len(self._cards)):
            return
        self._sel = index
        for i, card in enumerate(self._cards):
            card.set_selected(i == index)
        self._load_break_editor(index)
        if user:
            # PIN the chosen arrangement: its exact line breaks are re-fitted on
            # every later style change (size/font/colour/outline/pattern), so the
            # selection never silently morphs into a different shape.
            cand = self._cands[index]
            self._custom = tuple(L.runs_markup(r) for r in cand.get("lines", []))
            self._custom_index = index
            self._custom_hand = bool(cand.get("custom"))
            self._live_preview()

    def _reshuffle(self):
        """Explicit 'give me different shapes' (mode / auto-shape / match /
        hyphenation toggle): drop the pinned selection so the fresh best for the
        new setting is shown."""
        self._custom = None
        self._custom_hand = False
        self.refresh()

    def _live_preview(self):
        """When 'live' is on, insert the selected candidate onto the
        canvas (replacing the line's previous layer) so it shows at the
        real page position."""
        if not (hasattr(self, "live_btn") and self.live_btn.isChecked()):
            return
        if 0 <= self._sel < len(self._cands):
            try:
                self._docker.insert_arrangement(
                    self._cands[self._sel], False, replace=True)
            except Exception:
                pass

    def _on_live_toggle(self, on):
        if on:
            self._live_preview()

    def _load_break_editor(self, index):
        """Show the selected candidate's arrangement in the editable text
        field (one line per line, bold as **...**)."""
        cand = self._cands[index] if 0 <= index < len(self._cands) else None
        lines = cand.get("lines") if cand else None
        if not lines:
            self._brk_box.setVisible(False)
            return
        text = "\n".join(L.runs_markup(runs) for runs in lines)
        self.break_edit.blockSignals(True)
        self.break_edit.setPlainText(text)
        self.break_edit.blockSignals(False)
        self._brk_box.setVisible(True)

    def _on_break_text_changed(self):
        """Rebuild the selected candidate from the edited text (one line
        per line); update the thumbnail now, the canvas preview shortly."""
        if not (0 <= self._sel < len(self._cands)):
            return
        lines = [ln for ln in self.break_edit.toPlainText().split("\n")
                 if ln.strip()]
        if not lines:
            return
        runs = []
        for ln in lines:
            clean, mask = parse_bold(ln)
            runs.append(L.make_runs(clean, mask))
        cand = self._cands[self._sel]
        cand["lines"] = runs
        cand["k"] = len(runs)
        cand["custom"] = True
        cand.pop("words", None)
        # remember the edit so a later re-fit (size, style, mode) keeps it
        self._custom = tuple(L.runs_markup(r) for r in runs)
        self._custom_index = self._sel
        self._custom_hand = True                 # hand-edited -> show the badge
        self._cards[self._sel].set_custom(True)
        self._cards[self._sel].update()
        self._break_timer.start()

    def _select_best(self):
        """Pick the recommended candidate (the first, biggest-fitting)."""
        if self._cards:
            self._select(0, user=True)
            self._cards[0].setFocus()

    def _apply(self, advance):
        if not (0 <= self._sel < len(self._cands)):
            return
        ok = self._docker.insert_arrangement(self._cands[self._sel], advance)
        if ok and advance:
            self.refresh()        # show the shapes for the next line

    @staticmethod
    def _digit(event):
        """Digit 0-9 of a key event, robust against Shift (which turns the key
        into a symbol on most layouts). None if not a digit key."""
        vk = event.nativeVirtualKey()      # Windows/X11: VK stays '0'..'9'
        if 0x30 <= vk <= 0x39:
            return vk - 0x30
        k = event.key()
        if Qt.Key.Key_0 <= k <= Qt.Key.Key_9:
            return k - Qt.Key.Key_0
        return None

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_Right, Qt.Key.Key_Down) \
                and self._cards:
            step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
            cur = self._sel if self._sel >= 0 else 0
            self._select(max(0, min(cur + step, len(self._cards) - 1)),
                         user=True)
            return
        digit = self._digit(event)
        if digit is not None:
            index = 9 if digit == 0 else digit - 1       # key 0 = card 10
            if 0 <= index < len(self._cards):
                self._select(index, user=True)
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self._apply(True)
            return
        super().keyPressEvent(event)


# ---------------------------------------------------------------------------
# Movable panel wrapper (customizable layout, step 2a)
# ---------------------------------------------------------------------------

class FlowLayout(QLayout):
    """A layout that lays widgets out left-to-right and wraps to the next line
    when they don't fit the available width (Qt's classic flow-layout example).

    Used for the BubblR control rows so the buttons/fields reflow to the
    docker width instead of overflowing off the right edge."""

    def __init__(self, margin=0, spacing=4):
        super(FlowLayout, self).__init__()
        self._items = []
        self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        # empty flags = don't expand. Qt 6 dropped the Qt.Orientations flags
        # wrapper and Orientation is itself a flag, so Qt.Orientation(0) is the
        # one spelling that means "no directions" on both PyQt5 and PyQt6.
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super(FlowLayout, self).setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        x = rect.x() + m.left()
        y = rect.y() + m.top()
        right = rect.right() - m.right()
        line_h = 0
        space = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            w, h = hint.width(), hint.height()
            if x + w > right and line_h > 0:      # wrap to next line
                x = rect.x() + m.left()
                y = y + line_h + space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += w + space
            line_h = max(line_h, h)
        return y + line_h - rect.y() + m.bottom()


class PanelBox(QFrame):
    """A relocatable panel: a small header bar (title + a ⋮ menu that moves
    the panel to another tab) above its content. The header only shows in
    "Customize layout" mode, so in normal use the panel looks like plain
    content. The docker owns the actual move logic (`_move_panel_to_tab`)."""

    def __init__(self, pid, docker):
        super(PanelBox, self).__init__()
        self._pid = pid
        self._docker = docker
        self._edit = False
        self._locked = False           # pinned: excluded from dragging
        self._drag_pos = None          # press point on the header (drag start)
        self._drop_zone = None         # "top"/"bottom" while a panel hovers
        # declared early: event filters below can fire during construction
        self._resize_grip = None
        self._resize_ref = None
        self._user_height = 0
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAcceptDrops(True)      # a panel can be dropped onto this one
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        self._header = QWidget()
        h = QHBoxLayout(self._header)
        h.setContentsMargins(4, 0, 2, 0)
        h.setSpacing(2)
        # A grip glyph hints the header is a drag handle in customize mode.
        self._grip = QLabel("⠿")
        self._grip.setStyleSheet("color: palette(mid);")
        h.addWidget(self._grip)
        self._title = QLabel()
        self._title.setStyleSheet("color: palette(mid); font-weight: bold;")
        h.addWidget(self._title, 1)
        # padlock: pin a panel so it can't be dragged even in customize mode
        self._lock_btn = QToolButton()
        self._lock_btn.setAutoRaise(True)
        self._lock_btn.setCheckable(True)
        self._lock_btn.setText("🔓")
        self._lock_btn.toggled.connect(
            lambda on: self._docker._set_panel_locked(self._pid, on))
        h.addWidget(self._lock_btn)
        self._menu_btn = QToolButton()
        self._menu_btn.setText("⋮")
        self._menu_btn.setAutoRaise(True)
        self._menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self._menu_btn)
        menu.aboutToShow.connect(self._build_menu)
        self._menu = menu
        self._menu_btn.setMenu(menu)
        h.addWidget(self._menu_btn)
        v.addWidget(self._header)
        # The header (title + grip) is the drag handle. Watch its mouse events.
        self._header.installEventFilter(self)
        self._title.installEventFilter(self)
        self._grip.installEventFilter(self)
        self._header.setCursor(Qt.CursorShape.OpenHandCursor)
        self.body = QWidget()
        self._body_lay = QVBoxLayout(self.body)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(6)
        v.addWidget(self.body, 1)
        # resize handle along the bottom edge, shown only in Customize mode;
        # drag it to set the panel's height (persisted by the docker).
        self._resize_grip = QWidget()
        self._resize_grip.setFixedHeight(7)
        self._resize_grip.setCursor(Qt.CursorShape.SizeVerCursor)
        self._resize_grip.setStyleSheet(
            "background: palette(mid); border-radius: 2px;")
        self._resize_grip.setVisible(False)
        self._resize_grip.installEventFilter(self)
        v.addWidget(self._resize_grip)
        self._user_height = 0          # 0 = natural size, >0 = fixed height
        self._resize_ref = None
        self._header.setVisible(False)

    def body_layout(self):
        return self._body_lay

    def set_title(self, text):
        self._title.setText(text)

    def set_edit(self, on):
        self._edit = bool(on)
        self._header.setVisible(self._edit)
        self._resize_grip.setVisible(self._edit)
        self._apply_frame()

    def set_user_height(self, h):
        """Fix the panel height to `h` px (0 = back to natural sizing)."""
        self._user_height = int(h) if h and h > 0 else 0
        if self._user_height > 0:
            self.setMinimumHeight(self._user_height)
            self.setMaximumHeight(self._user_height)
        else:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)

    def set_locked(self, on):
        """Pin/unpin the panel (reflects docker state; does not re-save)."""
        self._locked = bool(on)
        self._lock_btn.blockSignals(True)
        self._lock_btn.setChecked(self._locked)
        self._lock_btn.setText("🔒" if self._locked else "🔓")
        self._lock_btn.blockSignals(False)
        self._header.setCursor(
            Qt.CursorShape.ForbiddenCursor if self._locked else Qt.CursorShape.OpenHandCursor)

    def _apply_frame(self):
        self.setFrameShape(QFrame.Shape.StyledPanel if self._edit else QFrame.Shape.NoFrame)
        if self._edit and self._drop_zone == "top":
            self.setStyleSheet("PanelBox { border-top: 2px solid palette(highlight); }")
        elif self._edit and self._drop_zone == "bottom":
            self.setStyleSheet("PanelBox { border-bottom: 2px solid palette(highlight); }")
        else:
            self.setStyleSheet("")

    def _build_menu(self):
        self._menu.clear()
        self._docker._fill_panel_menu(self._menu, self._pid)

    # -- drag source (drag the header to relocate the panel) ----------------

    def eventFilter(self, obj, ev):
        if obj is self._resize_grip and self._edit:
            et = ev.type()
            if et == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                self._resize_ref = (ev.globalPos().y(), self.height())
                return True
            if et == QEvent.Type.MouseMove and self._resize_ref is not None:
                dy = ev.globalPos().y() - self._resize_ref[0]
                self.set_user_height(max(80, self._resize_ref[1] + dy))
                return True
            if et == QEvent.Type.MouseButtonRelease and self._resize_ref is not None:
                self._resize_ref = None
                self._docker._save_panel_heights()
                return True
        if (obj in (self._header, self._title, self._grip)
                and self._edit and not self._locked):
            et = ev.type()
            if et == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                self._drag_pos = ev.pos()
            elif et == QEvent.Type.MouseMove and self._drag_pos is not None:
                if ((ev.pos() - self._drag_pos).manhattanLength()
                        >= QApplication.startDragDistance()):
                    self._drag_pos = None
                    self._start_drag()
                    return True
            elif et == QEvent.Type.MouseButtonRelease:
                self._drag_pos = None
        return super(PanelBox, self).eventFilter(obj, ev)

    def _start_drag(self):
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(PANEL_MIME, self._pid.encode("utf-8"))
        drag.setMimeData(mime)
        pm = self.grab()
        if pm.width() > 320:
            pm = pm.scaledToWidth(320, Qt.TransformationMode.SmoothTransformation)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(20, 10))
        self._docker._panel_drag_started()
        drag.exec(Qt.DropAction.MoveAction)
        self._docker._panel_drag_finished()

    # -- drop target (another panel dropped onto this one) ------------------

    def dragEnterEvent(self, ev):
        if self._edit and ev.mimeData().hasFormat(PANEL_MIME):
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def dragMoveEvent(self, ev):
        if not (self._edit and ev.mimeData().hasFormat(PANEL_MIME)):
            ev.ignore()
            return
        zone = "top" if ev.pos().y() < self.height() / 2 else "bottom"
        if zone != self._drop_zone:
            self._drop_zone = zone
            self._apply_frame()
        ev.acceptProposedAction()

    def dragLeaveEvent(self, ev):
        if self._drop_zone is not None:
            self._drop_zone = None
            self._apply_frame()

    def dropEvent(self, ev):
        after = self._drop_zone == "bottom"
        self._drop_zone = None
        self._apply_frame()
        if not (self._edit and ev.mimeData().hasFormat(PANEL_MIME)):
            ev.ignore()
            return
        src = bytes(ev.mimeData().data(PANEL_MIME)).decode("utf-8")
        self._docker._drop_panel_rel(src, self._pid, after)
        ev.acceptProposedAction()


# ---------------------------------------------------------------------------
# Detach host dockers
# ---------------------------------------------------------------------------

class TyperExtraHost(DockWidget):
    """A generic host docker for a *detached* TypeR panel. Krita only shows
    dockers registered at startup, so a small pool of these is pre-registered
    (see :func:`register`). They stay empty until the user detaches a panel
    into one; each registers itself in ``_EXTRA_HOSTS`` by its slot so the
    main docker can find a free host."""

    _SLOT = 0     # overridden per registered subclass

    def __init__(self):
        super(TyperExtraHost, self).__init__()
        slot = self.__class__._SLOT
        self._slot = slot
        self.setWindowTitle("TypeR panel %d" % (slot + 1))
        host = QWidget()
        self._lay = QVBoxLayout(host)
        self._lay.setContentsMargins(4, 4, 4, 4)
        self._lay.setSpacing(4)
        self._placeholder = QLabel("")
        self._placeholder.setStyleSheet("color: gray;")
        self._placeholder.setWordWrap(True)
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lay.addWidget(self._placeholder)
        self._lay.addStretch(1)
        self.setWidget(host)
        _EXTRA_HOSTS[slot] = self

    def host_layout(self):
        return self._lay

    def set_hint(self, text):
        self._placeholder.setText(text)

    def show_placeholder(self, on):
        self._placeholder.setVisible(bool(on))

    def canvasChanged(self, canvas):
        pass


# ---------------------------------------------------------------------------
# Docker UI
# ---------------------------------------------------------------------------

class MainCharsDialog(QDialog):
    """Mark a manga's main characters.

    In a long series the character list grows to dozens of names while three or
    four of them speak on nearly every page. Starring those keeps them at the
    top of the character dropdown — and of the flat preset list in simple mode,
    where every character's styles share one combo. Purely a view: no preset
    data is touched, so unstarring never loses anything.
    """

    def __init__(self, parent, tr, groups, main_map, current_manga):
        QDialog.__init__(self, parent)
        self._tr = tr
        self._groups = groups or {}
        # working copy — only written back when the dialog is accepted
        self._map = {str(m): [str(c) for c in (names or [])]
                     for m, names in (main_map or {}).items()}
        self._boxes = {}

        self.setWindowTitle(tr("mainchar_title"))
        self.setMinimumWidth(360)
        outer = QVBoxLayout(self)

        intro = QLabel(tr("mainchar_intro"))
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#999;")
        outer.addWidget(intro)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr("mainchar_manga")))
        self.manga_combo = QComboBox()
        for g in sorted(self._groups.keys(), key=lambda s: s.lower()):
            self.manga_combo.addItem(g, g)
        idx = self.manga_combo.findData(current_manga)
        if idx >= 0:
            self.manga_combo.setCurrentIndex(idx)
        self.manga_combo.currentIndexChanged.connect(self._on_manga)
        row.addWidget(self.manga_combo, 1)
        outer.addLayout(row)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setMinimumHeight(220)
        outer.addWidget(self._scroll, 1)

        self.clear_btn = QPushButton(tr("mainchar_clear"))
        self.clear_btn.clicked.connect(self._clear)
        btns = QHBoxLayout()
        btns.addWidget(self.clear_btn)
        btns.addStretch(1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        btns.addWidget(box)
        outer.addLayout(btns)

        self._build_list()

    # -- internals ---------------------------------------------------------
    def _manga(self):
        return self.manga_combo.currentData() or ""

    def _build_list(self):
        """One checkbox per character of the selected manga."""
        manga = self._manga()
        chars = self._groups.get(manga) or {}
        body = QWidget()
        lay = QVBoxLayout(body)
        self._boxes = {}
        starred = set(c.lower() for c in self._map.get(manga, []))
        names = sorted((str(c) for c in chars.keys()), key=lambda s: s.lower())
        if not names:
            empty = QLabel(self._tr("mainchar_none"))
            empty.setStyleSheet("color:#999;")
            lay.addWidget(empty)
        for name in names:
            cb = QCheckBox("%s  (%d)" % (name, len(chars.get(name) or {})))
            cb.setChecked(name.lower() in starred)
            cb.toggled.connect(lambda _c=False, n=name: self._on_toggle(n))
            self._boxes[name] = cb
            lay.addWidget(cb)
        lay.addStretch(1)
        self._scroll.setWidget(body)

    def _collect(self):
        """Store the current checkbox state for the selected manga."""
        manga = self._manga()
        if not manga or not self._boxes:
            return
        chosen = [n for n, cb in self._boxes.items() if cb.isChecked()]
        chosen.sort(key=lambda s: s.lower())
        if chosen:
            self._map[manga] = chosen
        else:
            self._map.pop(manga, None)

    def _on_toggle(self, _name):
        self._collect()

    def _on_manga(self):
        self._build_list()

    def _clear(self):
        for cb in self._boxes.values():
            cb.setChecked(False)
        self._collect()

    # -- API ---------------------------------------------------------------
    def result_map(self):
        """{manga: [main characters]} as the user left it."""
        self._collect()
        return {m: list(v) for m, v in self._map.items() if v}


class TextTypeFontsDialog(QDialog):
    """Pick the font for each kind of text.

    The catalogue names a font per type, but those are the comic faces the
    convention asks for — licensed, and often not installed. So the defaults are
    only ever a suggestion: this is where someone says what their dialogue
    actually looks like. Every row can go back to the default on its own, and
    the whole set can go back at once.
    """

    def __init__(self, parent, tr, installed, overrides, docker):
        QDialog.__init__(self, parent)
        self._tr = tr
        self._installed = installed
        self._ov = dict(overrides or {})
        self._docker = docker          # for labels + add/remove of custom types
        self._rows = {}

        self.setWindowTitle(tr("ttf_title"))
        self.setMinimumWidth(520)
        outer = QVBoxLayout(self)

        intro = QLabel(tr("ttf_intro"))
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#999;")
        outer.addWidget(intro)

        # more rows than fit a screen comfortably; the grid rebuilds itself when
        # the user adds or removes a custom type.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._body = QWidget()
        self._grid = QGridLayout(self._body)
        self._grid.setColumnStretch(1, 1)
        scroll.setWidget(self._body)
        outer.addWidget(scroll, 1)
        self._build_rows()

        btns = QHBoxLayout()
        self.add_btn = QPushButton(tr("ttf_add"))
        self.add_btn.setToolTip(tr("ttf_add_tip"))
        self.add_btn.clicked.connect(self._add_type)
        btns.addWidget(self.add_btn)
        self.reset_all_btn = QPushButton(tr("ttf_reset_all"))
        self.reset_all_btn.clicked.connect(self._reset_all)
        btns.addWidget(self.reset_all_btn)
        btns.addStretch(1)
        close = QPushButton(tr("ttf_close"))
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        outer.addLayout(btns)

        self._refresh()

    def _clear_grid(self):
        while self._grid.count():
            it = self._grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _build_rows(self):
        """(Re)build one row per text type. Built-in rows offer Reset; custom
        rows offer Remove."""
        self._clear_grid()
        self._rows = {}
        for r, tid in enumerate(TT.ids()):
            self._grid.addWidget(QLabel(self._docker._tt_label(tid)), r, 0)
            val = QLabel()
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._grid.addWidget(val, r, 1)
            pick = QPushButton(self._tr("ttf_choose"))
            pick.clicked.connect(lambda _c=False, t=tid: self._choose(t))
            self._grid.addWidget(pick, r, 2)
            if TT.is_custom(tid):
                rm = QPushButton(self._tr("ttf_remove"))
                rm.setToolTip(self._tr("ttf_remove_tip"))
                rm.clicked.connect(lambda _c=False, t=tid: self._remove(t))
                self._grid.addWidget(rm, r, 3)
                self._rows[tid] = (val, None)
            else:
                rst = QPushButton(self._tr("ttf_reset_one"))
                rst.setToolTip(self._tr("ttf_reset_one_tip"))
                rst.clicked.connect(lambda _c=False, t=tid: self._reset_one(t))
                self._grid.addWidget(rst, r, 3)
                self._rows[tid] = (val, rst)

    def overrides(self):
        """What the user chose; only real choices, never the defaults."""
        return {k: v for k, v in self._ov.items() if v}

    def _refresh(self):
        for tid, (val, rst) in self._rows.items():
            own = self._ov.get(tid)
            fam = TT.effective_font(tid, self._installed, self._ov)
            if own:
                val.setText(fam)
                val.setStyleSheet("")
            else:
                # say it is a default, so "why is this not my font" never comes up
                val.setText(self._tr("ttf_default").format(font=fam))
                val.setStyleSheet("color:#888;")
            if rst is not None:
                rst.setEnabled(bool(own))
        self.reset_all_btn.setEnabled(any(self._ov.values()))

    def _choose(self, tid):
        cur = QFont(TT.effective_font(tid, self._installed, self._ov))
        font, ok = QFontDialog.getFont(cur, self, self._tr("ttf_pick_for").format(
            name=self._docker._tt_label(tid)))
        if ok:
            self._ov[tid] = font.family()
            self._refresh()

    def _reset_one(self, tid):
        self._ov.pop(tid, None)
        self._refresh()

    def _reset_all(self):
        self._ov = {}
        self._refresh()

    def _add_type(self):
        """Create a user text type: ask for a name, then let the user decide
        between snapshotting the current style or the neutral default (only when
        they explicitly pick "current style"), then register it via the docker."""
        name, ok = QInputDialog.getText(
            self, self._tr("ttf_add"), self._tr("ttf_add_name"))
        if not ok or not name.strip():
            return
        name = name.strip()
        box = QMessageBox(self)
        box.setWindowTitle(self._tr("ttf_add"))
        box.setText(self._tr("ttf_add_style_q"))
        b_current = box.addButton(self._tr("ttf_add_current"),
                                  QMessageBox.ButtonRole.AcceptRole)
        b_default = box.addButton(self._tr("ttf_add_default"),
                                  QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(b_default)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_current:
            # snapshot the docker's current look (font + style)
            style = self._docker._collect_preset()
            font = style.pop("font", "") or ""
            self._docker._add_custom_type(name, font, style)
        elif clicked is b_default:
            cur = QFont(self._installed[0] if self._installed else "")
            font, ok2 = QFontDialog.getFont(cur, self, self._tr("ttf_add"))
            self._docker._add_custom_type(name, font.family() if ok2 else "")
        else:
            return                              # cancelled
        self._build_rows()
        self._refresh()

    def _remove(self, tid):
        self._docker._remove_custom_type(tid)
        self._ov.pop(tid, None)         # keep the working copy consistent
        self._build_rows()
        self._refresh()


class TyperDocker(DockWidget):

    def __init__(self):
        super().__init__()
        self._keep_old_tab_defaults()   # before anything reads them

        self._pairs = []
        self._pair_pages = []        # page label per unit (parallel to _pairs)
        self._pages = []             # ordered (label, first_unit_index)
        self._index = 0
        self._done = set()
        self._color = QColor(0, 0, 0)
        self._outline_color = QColor(255, 255, 255)
        self._outline2_color = QColor(0, 0, 0)   # 2nd (outer) outline colour
        # Rings three and up. One and two are the Style tab's own widgets,
        # which stay the truth for themselves - a second copy of them here
        # would be two answers to one question.
        self._extra_rings = []
        self._shadow_color = QColor(0, 0, 0)
        # pattern-filled + soft (blurred) outline (raster insert path). Source is
        # a file OR a Krita pattern resource, resolved lazily to a QImage (cache).
        self._style_soft_color = QColor(0, 0, 0)
        self._outline_pattern_path = ""
        self._outline_pattern_krita_name = ""
        self._outline_pattern_img = None
        # pattern/gradient used to fill a hand-made SELECTION (Style tab)
        self._fill_pattern_path = ""
        self._fill_pattern_krita_name = ""
        self._fill_pattern_img = None
        self._fill_pattern_stretch = False   # True for a gradient (fit, no tile)
        self._fill_pattern_grad_spec = None  # gradient params, re-rendered at size
        RP.hook_excepthook()
        self._lang = self._load_lang()
        self._groups = self._load_groups()
        # what the table looked like when it was last written, so
        # `_save_groups` can see what a change took away, and the bin it
        # takes it to
        self._groups_written = json.loads(json.dumps(self._groups))
        self._trash = self._load_trash()
        # Reopen on the manga (and character) worked on last time; _ensure_levels
        # falls back to the first one if it was since renamed or deleted.
        _last = self._load_last_manga()
        self._group = _last.get("group", "")
        self._char = _last.get("char", "")
        self._script_path = ""             # file name of the active script
        # The active script's comments. Must exist from the start: the docker
        # opens an empty "Untitled" session before anything is ever loaded, and
        # snapshotting that session already reads this.
        self._script_comments = []
        self._preset_usage = self._load_preset_usage()
        # Who the main characters are, per manga: they head the character and
        # preset dropdowns instead of being buried in a long alphabetical list.
        self._main_chars_map = self._load_main_chars()
        # {manga: {key: [character, preset]}}, so a change of speaker is one
        # key press on the canvas. Read live by the key hook below, which is
        # installed once the docker's state is complete.
        self._keybinds = self._load_keybinds()
        self._builtin_keys = self._load_builtin_keys()
        # Asked here, before anything is built: starting up writes settings
        # of TypeR's own, and any one of them makes the installation look
        # used. See _first_run_due.
        self._greet_due = self._first_run_due()
        # Set before anything can fire: the first canvas may arrive before
        # the start-up timer does, when Krita reopens a document.
        self._notices_pending = True
        self._key_hook = None
        # the keys held down right now, in the order they were pressed (the
        # order is part of the binding), and the preset a smaller combination
        # already applied while they were, so a bigger one can take its usage
        # count back - see handle_preset_key
        self._held = []
        self._held_applied = None
        self._update_probe = None       # the version check, while it runs
        # Multiple loaded scripts ("tabs"). Each session is a dict with a unique
        # id; the QTabBar stores that id as tab data, so tab order and the
        # session list stay decoupled (reordering tabs is harmless). The live
        # self._pairs/_index/_done/… always mirror the ACTIVE session and are
        # snapshotted back into it on every tab switch/close.
        self._sessions = []
        #: True once the parsed lines were changed here rather than
        #: read out of the text above; kept per script
        self._hand_edited = False
        self._active_sid = None
        self._next_sid = 1

        # Load user-defined text types before any text-type list is built, so
        # they appear everywhere the built-ins do (Style combo, Fonts dialog).
        # Stored in kritarc, so they and the font choices survive plugin updates.
        # Defensive: a bad stored value must never abort the whole docker.
        try:
            TT.register_custom(self._load_custom_types())
        except Exception:
            pass

        # The docker is organized into four top-level tabs so the everyday
        # workflow (Type: script -> line -> bubble -> font -> insert) stays
        # uncluttered; styling, presets and setup are one click away. Each
        # page scrolls on its own so nothing ever squishes or clips.
        main = QWidget()
        outer = QVBoxLayout()
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)
        main.setLayout(outer)

        self.main_tabs = QTabWidget()
        outer.addWidget(self.main_tabs, 1)

        def _page():
            page = QWidget()
            lay = QVBoxLayout()
            lay.setContentsMargins(8, 8, 8, 8)
            lay.setSpacing(6)
            page.setLayout(lay)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(page)
            self.main_tabs.addTab(scroll, "")
            return lay

        lay_type = _page()       # everyday insert loop
        lay_style = _page()      # font variants, alignment, effects, fitting
        lay_setup = _page()      # language + panel layout
        lay_bubblr = _page()     # auto-detect bubbles + per-bubble styles
        lay_batch = _page()      # mark bubbles by hand + fill a page in one run
        lay_shapr = _page()      # TextShapR: pick a shape arrangement
        lay_sfx = _page()        # SFX Helper (embedded MangaSFX docker)
        lay_fonts = _page()      # Font favourites (starred fonts + categories)
        lay_swap = _page()       # Swap: raws out, cleaned pages in
        lay_giongo = _page()     # Giongo: typed sound -> drawn SFX lettering

        # Presets are no longer their own tab: they live inside the Type
        # tab as a self-contained panel container. Building them into this
        # container's layout keeps every `lay_presets.addWidget(...)` call
        # below unchanged; the container is inserted into the Type tab.
        self.presets_panel = QWidget()
        lay_presets = QVBoxLayout()
        lay_presets.setContentsMargins(0, 0, 0, 0)
        lay_presets.setSpacing(6)
        self.presets_panel.setLayout(lay_presets)

        # movable-panel registry (customizable layout, step 2a)
        self._tab_layouts = {"type": lay_type, "style": lay_style,
                             "setup": lay_setup, "bubblr": lay_bubblr,
                             "batch": lay_batch,
                             "shapr": lay_shapr, "sfx": lay_sfx,
                             "fonts": lay_fonts}
        self._panels = {}          # panel id -> PanelBox
        self._panel_tab = {}       # panel id -> current tab id
        self._panel_home = {}      # panel id -> default (home) tab id
        self._detached = {}        # panel id -> slot int, or "float"
        self._float_dialogs = {}   # panel id -> floating QDialog (fallback)

        # BubblR tab state. BubblR DETECTS and orders the bubbles; single lines
        # are still typed/placed from the Type tab (Insert fills the current
        # bubble and steps to the next). The batch panel adds the other route:
        # a script unit per bubble, then fill them all in one run.
        self._bp_boxes = []        # ordered detected box dicts (x/y/w/h/shape)
        self._bp_click_seq = []    # box indices Ctrl-clicked for renumbering
        self._bp_current = -1      # current bubble (Insert target / step ptr)
        self._bp_placed = set()    # bubble indices already filled with text
        self._bp_assign = []       # unit index per box (-1 = none), for batch
        self._bp_run = None        # live batch run state (see _bp_batch_tick)
        self._bp_last_units = []   # units the last batch wrote (for its undo)
        self._bp_style = []        # per box: {'font','preset'} or {} (opt-in)
        self._bp_overlays = []     # every page view (BubblR tab + Batch tab)
        self._bp_result = {}       # box index -> what the last run did
        self._bp_mode_btns = {}    # click mode -> its buttons in every tab
        self._bp_page_thumb = None # (img, doc_w, doc_h) last shown, for new views

        # Make a Setup section collapsible under a checkable button, exactly
        # like the "Layout & sizes" / "Experimental" sections: the button shows/
        # hides a content box and remembers its open/closed state across
        # restarts. Returns (button, inner_layout); callers add content to the
        # inner layout so it lives inside the collapsible box (and travels with
        # the panel when the layout is customized).
        def _collapsible(body_lay, setting_key, default_open=True):
            app = Krita.instance()
            btn = QPushButton()
            btn.setCheckable(True)
            is_open = app.readSetting(
                "typer_kr", setting_key,
                "true" if default_open else "false") == "true"
            btn.setChecked(is_open)
            body_lay.addWidget(btn)
            box = QWidget()
            inner = QVBoxLayout()
            inner.setContentsMargins(6, 2, 6, 2)
            inner.setSpacing(4)
            box.setLayout(inner)
            body_lay.addWidget(box)
            box.setVisible(is_open)
            btn.toggled.connect(
                lambda on, b=box, k=setting_key: (
                    b.setVisible(bool(on)),
                    Krita.instance().writeSetting(
                        "typer_kr", k, "true" if on else "false")))
            return btn, inner

        # --- general settings panel (language + insert/preset options) ---
        _sg_pb = self._new_panel("setup_general", "setup")
        self.setup_general_toggle, _sgl = _collapsible(
            _sg_pb.body_layout(), "setupGeneralOpen")
        lang_row = QHBoxLayout()
        self.lang_label = QLabel()
        self.lang_combo = NoScrollComboBox()
        for code, name in LANG_ORDER:
            self.lang_combo.addItem(name, code)
        start = 0
        for i, (code, _name) in enumerate(LANG_ORDER):
            if code == self._lang:
                start = i
        self.lang_combo.setCurrentIndex(start)
        self.lang_combo.currentIndexChanged.connect(self._on_lang_change)
        lang_row.addWidget(self.lang_label)
        lang_row.addWidget(self.lang_combo, 1)
        _sgl.addLayout(lang_row)
        # replace the layer(s) of an earlier insert when a line is re-inserted
        self.replace_chk = QCheckBox()
        self.replace_chk.setChecked(self._load_replace_existing())
        self.replace_chk.toggled.connect(self._on_replace_toggle)
        _sgl.addWidget(self.replace_chk)
        # look for a newer published version (once a day, in the background)
        self.update_chk = QCheckBox()
        self.update_chk.setChecked(self._load_update_on())
        self.update_chk.toggled.connect(self._on_update_toggle)
        _sgl.addWidget(self.update_chk)
        # say what changed, once, after the plugin files have been replaced
        self.whatsnew_chk = QCheckBox()
        self.whatsnew_chk.setChecked(self._load_whatsnew_on())
        self.whatsnew_chk.toggled.connect(self._on_whatsnew_toggle)
        _sgl.addWidget(self.whatsnew_chk)
        # a batch run chooses the size from the balloon's own shape
        self.batch_auto_chk = QCheckBox()
        self.batch_auto_chk.setChecked(self._batch_auto_size())
        self.batch_auto_chk.toggled.connect(self._on_batch_auto_toggle)
        _sgl.addWidget(self.batch_auto_chk)
        # SFX: do overlapping letters cut into each other, or merge?
        self.sfx_merge_chk = QCheckBox()
        self.sfx_merge_chk.setChecked(self._load_sfx_merge())
        self.sfx_merge_chk.toggled.connect(self._on_sfx_merge_toggle)
        _sgl.addWidget(self.sfx_merge_chk)
        # presets: with a character level (default) or one flat list per manga
        self.by_char_chk = QCheckBox()
        self.by_char_chk.setChecked(self._load_by_char())
        self.by_char_chk.toggled.connect(self._on_by_char_toggle)
        _sgl.addWidget(self.by_char_chk)
        # which characters head the preset dropdowns
        self.main_chars_btn = QPushButton()
        self.main_chars_btn.clicked.connect(self.on_main_chars)
        _sgl.addWidget(self.main_chars_btn)
        self.main_chars_hint = QLabel()
        self.main_chars_hint.setWordWrap(True)
        self.main_chars_hint.setStyleSheet("color:#999;")
        _sgl.addWidget(self.main_chars_hint)
        lay_setup.addWidget(_sg_pb)

        # --- what was deleted lately, and how to get it back ------------
        # A preset used to go for good the moment it was clicked away.
        # Everything that leaves the table now lands here first.
        _tr_pb = self._new_panel("preset_trash", "setup")
        self.trash_toggle, _trl = _collapsible(_tr_pb.body_layout(),
                                               "setupTrashOpen", False)
        self.trash_hint = QLabel()
        self.trash_hint.setStyleSheet("color: gray;")
        self.trash_hint.setWordWrap(True)
        _trl.addWidget(self.trash_hint)
        self.trash_empty = QLabel()
        self.trash_empty.setStyleSheet("color: gray;")
        _trl.addWidget(self.trash_empty)
        self.trash_list = QListWidget()
        self.trash_list.setMaximumHeight(170)
        self.trash_list.itemDoubleClicked.connect(
            lambda _i: self.on_trash_restore())
        _trl.addWidget(self.trash_list)
        _trow = QHBoxLayout()
        self.trash_restore_btn = QPushButton()
        self.trash_restore_btn.clicked.connect(self.on_trash_restore)
        _trow.addWidget(self.trash_restore_btn)
        _trow.addStretch(1)
        self.trash_clear_btn = QPushButton()
        self.trash_clear_btn.clicked.connect(self.on_trash_clear)
        _trow.addWidget(self.trash_clear_btn)
        _trl.addLayout(_trow)
        lay_setup.addWidget(_tr_pb)
        self._refresh_trash()

        # --- collapsible "Layout & sizes" panel ---
        # Lets the user resize or hide the big parts of the docker (preview,
        # script box, JP/EN table, font list) and remembers it across restarts.
        # --- fonts per text type ---
        # --- every hotkey, TypeR's own and the ones the user bound -----
        _ky_pb = self._new_panel("keys_overview", "setup")
        self.keys_toggle, _kyl = _collapsible(_ky_pb.body_layout(),
                                              "setupKeysOpen")
        self.keys_hint = QLabel()
        self.keys_hint.setStyleSheet("color: gray;")
        self.keys_hint.setWordWrap(True)
        _kyl.addWidget(self.keys_hint)
        self.keys_search = QLineEdit()
        self.keys_search.setClearButtonEnabled(True)
        self.keys_search.textChanged.connect(
            lambda *_a: self._filter_keys_table())
        _kyl.addWidget(self.keys_search)
        self.keys_table = QTableWidget(0, 3)
        self.keys_table.verticalHeader().setVisible(False)
        self.keys_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.keys_table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection)
        self.keys_table.setAlternatingRowColors(True)
        _h = self.keys_table.horizontalHeader()
        _h.setStretchLastSection(False)
        _h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        _h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        _h.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.keys_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        _kyl.addWidget(self.keys_table)
        self.keys_reset_btn = QPushButton()
        self.keys_reset_btn.clicked.connect(self.reset_builtin_keys)
        _kyl.addWidget(self.keys_reset_btn)
        lay_setup.addWidget(_ky_pb)

        # --- credits ----------------------------------------------------
        _cr_pb = self._new_panel("credits", "setup")
        self.credits_toggle, _crl = _collapsible(_cr_pb.body_layout(),
                                                 "setupCreditsOpen",
                                                 default_open=False)
        self.credits_note = QLabel()
        self.credits_note.setStyleSheet("color: gray;")
        self.credits_note.setWordWrap(True)
        _crl.addWidget(self.credits_note)
        self.credits_table = QTableWidget(0, 3)
        self.credits_table.verticalHeader().setVisible(False)
        self.credits_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.credits_table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection)
        self.credits_table.setAlternatingRowColors(True)
        _h = self.credits_table.horizontalHeader()
        _h.setStretchLastSection(False)
        # the feature takes the slack; two names need what they need, and
        # three columns all sized to their contents do not fit a docker
        _h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        _h.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        _h.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.credits_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        _crl.addWidget(self.credits_table)
        self.credits_people = QLabel()
        self.credits_people.setStyleSheet("color: gray;")
        self.credits_people.setWordWrap(True)
        _crl.addWidget(self.credits_people)
        lay_setup.addWidget(_cr_pb)

        # --- the detector's settings, where they can be reached ---------
        # They lived on the BubblR tab, which is off to begin with - so
        # the settings of a feature were inside the thing they configure.
        _ai_pb = self._new_panel("ai_setup", "setup")
        self.setup_ai_toggle, _ail = _collapsible(
            _ai_pb.body_layout(), "setupAiOpen", default_open=False)
        self.ai_hint = QLabel()
        self.ai_hint.setWordWrap(True)
        self.ai_hint.setStyleSheet("color:#999;")
        _ail.addWidget(self.ai_hint)

        _airow = QHBoxLayout()
        self.ai_dir_btn = QPushButton()
        self.ai_dir_btn.clicked.connect(self.on_ai_pick_dir)
        _airow.addWidget(self.ai_dir_btn)
        self.ai_models_btn = QPushButton()
        self.ai_models_btn.clicked.connect(self.on_bp_show_models)
        _airow.addWidget(self.ai_models_btn)
        _ail.addLayout(_airow)
        self.ai_status_lbl = QLabel()
        self.ai_status_lbl.setWordWrap(True)
        _ail.addWidget(self.ai_status_lbl)

        _brow = QHBoxLayout()
        self.ai_backend_lbl = QLabel()
        _brow.addWidget(self.ai_backend_lbl)
        self.ai_backend_combo = NoScrollComboBox()
        self.ai_backend_combo.addItem("", "heur")
        self.ai_backend_combo.addItem("", "ai")
        self.ai_backend_combo.currentIndexChanged.connect(
            lambda *_a: self._write_ai_opt(
                "bpBackend", self.ai_backend_combo.currentData() or "heur"))
        _brow.addWidget(self.ai_backend_combo, 1)
        _ail.addLayout(_brow)

        _mrow = QHBoxLayout()
        self.ai_model_lbl = QLabel()
        _mrow.addWidget(self.ai_model_lbl)
        self.ai_model_combo = NoScrollComboBox()
        for _m in ("auto", "baseline", "finetuned", "kitsumed", "hybrid"):
            self.ai_model_combo.addItem("", _m)
        self.ai_model_combo.currentIndexChanged.connect(
            lambda *_a: self._write_ai_opt(
                "bpModel", self.ai_model_combo.currentData() or "auto"))
        _mrow.addWidget(self.ai_model_combo, 1)
        _ail.addLayout(_mrow)

        _crow = FlowLayout()
        self.ai_conf_lbl = QLabel()
        _crow.addWidget(self.ai_conf_lbl)
        self.ai_conf_spin = NoScrollSpinBox()
        self.ai_conf_spin.setRange(5, 95)
        self.ai_conf_spin.setSuffix(" %")
        self.ai_conf_spin.valueChanged.connect(
            lambda v: self._write_ai_opt("bpConf", v))
        _crow.addWidget(self.ai_conf_spin)
        self.ai_sfxconf_lbl = QLabel()
        _crow.addWidget(self.ai_sfxconf_lbl)
        self.ai_sfxconf_spin = NoScrollSpinBox()
        self.ai_sfxconf_spin.setRange(5, 95)
        self.ai_sfxconf_spin.setSuffix(" %")
        self.ai_sfxconf_spin.valueChanged.connect(
            lambda v: self._write_ai_opt("bpSfxConf", v))
        _crow.addWidget(self.ai_sfxconf_spin)
        _ail.addLayout(_crow)

        self.ai_tile_chk = QCheckBox()
        self.ai_tile_chk.toggled.connect(
            lambda on: self._write_ai_opt("bpTile", "true" if on else "false"))
        _ail.addWidget(self.ai_tile_chk)
        lay_setup.addWidget(_ai_pb)

        _ttf_pb = self._new_panel("tt_fonts", "setup")
        self.setup_fonts_toggle, _ttfl = _collapsible(
            _ttf_pb.body_layout(), "setupFontsOpen")
        self.tt_fonts_hint = QLabel()
        self.tt_fonts_hint.setWordWrap(True)
        self.tt_fonts_hint.setStyleSheet("color:#999;")
        _ttfl.addWidget(self.tt_fonts_hint)
        self.tt_fonts_btn = QPushButton()
        self.tt_fonts_btn.clicked.connect(self.on_tt_fonts)
        _ttfl.addWidget(self.tt_fonts_btn)
        # Which starred (Fonts-tab) fonts aren't installed on this machine?
        self.fav_missing_btn = QPushButton(self._tr("missing_btn"))
        self.fav_missing_btn.clicked.connect(self._show_missing_fonts)
        _ttfl.addWidget(self.fav_missing_btn)
        lay_setup.addWidget(_ttf_pb)

        # --- Google account: the user brings their own client ID, because a
        # public plugin cannot ship credentials (see gauth.py) ---
        _g_pb = self._new_panel("google", "setup")
        self.setup_google_toggle, _gl = _collapsible(
            _g_pb.body_layout(), "setupGoogleOpen", default_open=False)
        self.lbl_g_client = QLabel()
        _gl.addWidget(self.lbl_g_client)
        self.g_client_edit = QLineEdit()
        self.g_client_edit.setText(self._g_client_id())
        self.g_client_edit.editingFinished.connect(self._on_g_client_edited)
        _gl.addWidget(self.g_client_edit)
        _grow = QHBoxLayout()
        self.g_sign_in_btn = QPushButton()
        self.g_sign_in_btn.clicked.connect(self.on_g_sign_in)
        _grow.addWidget(self.g_sign_in_btn)
        self.g_sign_out_btn = QPushButton()
        self.g_sign_out_btn.clicked.connect(self.on_g_sign_out)
        _grow.addWidget(self.g_sign_out_btn)
        _gl.addLayout(_grow)
        self.g_status = QLabel()
        _gl.addWidget(self.g_status)
        self.g_hint = QLabel()
        self.g_hint.setWordWrap(True)
        self.g_hint.setStyleSheet("color:#999;")
        _gl.addWidget(self.g_hint)

        # --- #21: a Drive image's comments AS the script -------------------
        # When the translation arrives as comments on the raw image (not a
        # Doc), the comments are the script. Paste the image's share link and
        # each comment becomes a line to typeset. Needs sign-in above — no
        # download carries an image's comments, so this path is OAuth-only.
        self.lbl_g_image = QLabel()
        _gl.addWidget(self.lbl_g_image)
        self.g_image_edit = QLineEdit()
        _gl.addWidget(self.g_image_edit)
        self.g_image_btn = QPushButton()
        self.g_image_btn.clicked.connect(self.on_load_image_comments)
        _gl.addWidget(self.g_image_btn)
        lay_setup.addWidget(_g_pb)

        _lz_pb = self._new_panel("layout_sizes", "setup")
        _lzl = _lz_pb.body_layout()
        v = self._load_view()
        defaults = self._view_defaults()
        for k, dv in defaults.items():
            v.setdefault(k, dv)

        self.view_toggle = QPushButton()
        self.view_toggle.setCheckable(True)
        self.view_toggle.setChecked(bool(v["open"]))
        _lzl.addWidget(self.view_toggle)

        self.view_box = QWidget()
        view_lay = QVBoxLayout()
        view_lay.setContentsMargins(6, 2, 6, 2)
        view_lay.setSpacing(4)
        self.view_box.setLayout(view_lay)
        self.view_hint = QLabel()
        self.view_hint.setStyleSheet("color: gray;")
        self.view_hint.setWordWrap(True)
        view_lay.addWidget(self.view_hint)
        view_grid = QGridLayout()
        view_grid.setHorizontalSpacing(8)

        def _view_row(r, chk_attr, spin_attr, lo, hi, val, show):
            chk = QCheckBox()
            chk.setChecked(bool(show))
            spin = NoScrollSpinBox()
            spin.setRange(lo, hi)
            spin.setSingleStep(10)
            spin.setValue(int(val))
            spin.setSuffix(" px")
            setattr(self, chk_attr, chk)
            setattr(self, spin_attr, spin)
            view_grid.addWidget(chk, r, 0)
            view_grid.addWidget(spin, r, 1)

        _view_row(0, "v_preview_chk", "v_preview_h", 40, 1200,
                  v["preview_h"], v["preview_show"])
        _view_row(1, "v_editor_chk", "v_editor_h", 40, 1200,
                  v["editor_h"], v["editor_show"])
        _view_row(2, "v_table_chk", "v_table_h", 60, 1600,
                  v["table_h"], v["table_show"])
        _view_row(3, "v_fonts_chk", "v_fonts_h", 40, 1200,
                  v["fonts_h"], v["fonts_show"])
        _view_row(4, "v_bubblr_chk", "v_bubblr_h", 80, 1600,
                  v["bubblr_h"], v["bubblr_show"])
        _view_row(5, "v_bmap_chk", "v_bmap_h", 60, 1600,
                  v["bmap_h"], v["bmap_show"])
        view_grid.setColumnStretch(0, 1)
        view_lay.addLayout(view_grid)
        self.view_reset_btn = QPushButton()
        self.view_reset_btn.clicked.connect(self._on_view_reset)
        view_lay.addWidget(self.view_reset_btn)
        _lzl.addWidget(self.view_box)
        lay_setup.addWidget(_lz_pb)

        # --- collapsible "Experimental" section ---
        # Groups the not-yet-final features: enabling/disabling BubblR and
        # TextShapR, and the customizable layout (rename/reorder tabs; panel
        # drag/detach follows in a later phase).
        app = Krita.instance()
        self.exp_toggle = QPushButton()
        self.exp_toggle.setCheckable(True)
        self.exp_toggle.setChecked(
            app.readSetting("typer_kr", "expOpen", "false") == "true")
        self.exp_toggle.toggled.connect(self._on_exp_toggle)
        lay_setup.addWidget(self.exp_toggle)

        self.exp_box = QWidget()
        exp_lay = QVBoxLayout()
        exp_lay.setContentsMargins(6, 2, 6, 2)
        exp_lay.setSpacing(4)
        self.exp_box.setLayout(exp_lay)

        # enable/disable the BubblR tab and the TextShapR button
        self.enable_bubblr_chk = QCheckBox()
        self.enable_bubblr_chk.setChecked(
            (not BUBBLR_LOCKED)
            and app.readSetting("typer_kr", "enableBubblr", "false") == "true")
        self.enable_bubblr_chk.toggled.connect(self._on_enable_bubblr)
        exp_lay.addWidget(self.enable_bubblr_chk)
        # locked off in public releases → hide the toggle so it can't be enabled
        self.enable_bubblr_chk.setVisible(not BUBBLR_LOCKED)
        # the Batch tab is independent of BubblR on purpose: marking bubbles by
        # hand and filling them in one run needs no detection at all
        self.enable_batch_chk = QCheckBox()
        self.enable_batch_chk.setChecked(
            app.readSetting("typer_kr", "enableBatch", "false") == "true")
        self.enable_batch_chk.toggled.connect(self._on_enable_batch)
        exp_lay.addWidget(self.enable_batch_chk)
        self.enable_multipage_chk = QCheckBox()
        self.enable_multipage_chk.setChecked(
            app.readSetting("typer_kr", "batchMultiPage", "false") == "true")
        self.enable_multipage_chk.toggled.connect(
            lambda on: Krita.instance().writeSetting(
                "typer_kr", "batchMultiPage", "true" if on else "false"))
        exp_lay.addWidget(self.enable_multipage_chk)
        self.enable_shapr_chk = QCheckBox()
        self.enable_shapr_chk.setChecked(
            app.readSetting("typer_kr", "enableShapr", "true") == "true")
        self.enable_shapr_chk.toggled.connect(self._on_enable_shapr)
        exp_lay.addWidget(self.enable_shapr_chk)
        self.enable_sfx_chk = QCheckBox()
        self.enable_sfx_chk.setChecked(
            app.readSetting("typer_kr", "enableSfx", "false") == "true")
        self.enable_sfx_chk.toggled.connect(self._on_enable_sfx)
        exp_lay.addWidget(self.enable_sfx_chk)
        self.enable_fonts_chk = QCheckBox()
        self.enable_fonts_chk.setChecked(
            app.readSetting("typer_kr", "enableFonts", "true") == "true")
        self.enable_fonts_chk.toggled.connect(self._on_enable_fonts)
        exp_lay.addWidget(self.enable_fonts_chk)
        self.enable_swap_chk = QCheckBox()
        self.enable_swap_chk.setChecked(
            app.readSetting("typer_kr", "enableSwap", "false") == "true")
        self.enable_swap_chk.toggled.connect(self._on_enable_swap)
        exp_lay.addWidget(self.enable_swap_chk)
        self.enable_giongo_chk = QCheckBox()
        self.enable_giongo_chk.setChecked(
            app.readSetting("typer_kr", "enableGiongo", "false") == "true")
        self.enable_giongo_chk.toggled.connect(self._on_enable_giongo)
        exp_lay.addWidget(self.enable_giongo_chk)
        # balloon tools are off by default: most pages come with their balloons
        self.enable_balloon_chk = QCheckBox()
        self.enable_balloon_chk.setChecked(
            app.readSetting("typer_kr", "enableBalloon", "false") == "true")
        self.enable_balloon_chk.toggled.connect(self._on_enable_balloon)
        exp_lay.addWidget(self.enable_balloon_chk)
        # pattern fills (outline/soft/text pattern + generator) — experimental,
        # off by default so the Style tab stays simple until it's opted in.
        self.enable_patterns_chk = QCheckBox()
        self.enable_patterns_chk.setChecked(
            app.readSetting("typer_kr", "enablePatterns", "false") == "true")
        self.enable_patterns_chk.toggled.connect(self._on_enable_patterns)
        exp_lay.addWidget(self.enable_patterns_chk)
        # 'kind of text' (text types + per-type fonts) — experimental, off by
        # default.
        self.enable_texttypes_chk = QCheckBox()
        self.enable_texttypes_chk.setChecked(
            app.readSetting("typer_kr", "enableTextTypes", "false") == "true")
        self.enable_texttypes_chk.toggled.connect(self._on_enable_texttypes)
        exp_lay.addWidget(self.enable_texttypes_chk)

        exp_lay.addWidget(self._hline())
        self.customize_chk = QCheckBox()
        self.customize_chk.setChecked(
            app.readSetting("typer_kr", "customize", "false") == "true")
        self.customize_chk.toggled.connect(self._on_customize_toggle)
        exp_lay.addWidget(self.customize_chk)
        self.customize_hint = QLabel()
        self.customize_hint.setWordWrap(True)
        self.customize_hint.setStyleSheet("color: gray;")
        self.customize_hint.setVisible(self.customize_chk.isChecked())
        exp_lay.addWidget(self.customize_hint)
        self.layout_reset_btn = QPushButton()
        self.layout_reset_btn.clicked.connect(self.on_layout_reset)
        exp_lay.addWidget(self.layout_reset_btn)

        lay_setup.addWidget(self.exp_box)
        self.exp_box.setVisible(self.exp_toggle.isChecked())
        lay_setup.addStretch(1)
        self.view_box.setVisible(self.view_toggle.isChecked())

        # wire up after the initial values are set, so nothing fires early
        self.view_toggle.toggled.connect(self._on_view_toggle)
        for _w in (self.v_preview_chk, self.v_editor_chk, self.v_table_chk,
                   self.v_fonts_chk, self.v_bubblr_chk, self.v_bmap_chk):
            _w.toggled.connect(self._on_view_changed)
        for _w in (self.v_preview_h, self.v_editor_h, self.v_table_h,
                   self.v_fonts_h, self.v_bubblr_h, self.v_bmap_h):
            _w.valueChanged.connect(self._on_view_changed)

        # --- presets (Presets tab) ---
        self.lbl_preset = QLabel()
        lay_presets.addWidget(self.lbl_preset)
        group_row = QHBoxLayout()
        self.lbl_group = QLabel()
        group_row.addWidget(self.lbl_group)
        self.group_combo = NoScrollComboBox()
        self.group_combo.currentIndexChanged.connect(self._on_group_selected)
        group_row.addWidget(self.group_combo, 1)
        self.group_new_btn = QPushButton()
        self.group_new_btn.clicked.connect(self.on_group_new)
        self.group_del_btn = QPushButton()
        self.group_del_btn.clicked.connect(self.on_group_delete)
        group_row.addWidget(self.group_new_btn)
        group_row.addWidget(self.group_del_btn)
        lay_presets.addLayout(group_row)
        char_row = QHBoxLayout()
        self.lbl_char = QLabel()
        char_row.addWidget(self.lbl_char)
        self.char_combo = NoScrollComboBox()
        self.char_combo.currentIndexChanged.connect(self._on_char_selected)
        # right-click stars a character without a trip to the Setup tab
        self.char_combo.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.char_combo.customContextMenuRequested.connect(
            self._char_context_menu)
        char_row.addWidget(self.char_combo, 1)
        self.char_new_btn = QPushButton()
        self.char_new_btn.clicked.connect(self.on_char_new)
        self.char_del_btn = QPushButton()
        self.char_del_btn.clicked.connect(self.on_char_delete)
        char_row.addWidget(self.char_new_btn)
        char_row.addWidget(self.char_del_btn)
        lay_presets.addLayout(char_row)
        # Auto-pick character from a "Name:" speaker prefix (optional)
        self.auto_char_chk = QCheckBox()
        self.auto_char_chk.setChecked(self._load_auto_char())
        self.auto_char_chk.toggled.connect(self._on_auto_char_toggle)
        lay_presets.addWidget(self.auto_char_chk)
        # Auto-pick manga from the script's file name / header / first lines
        self.auto_manga_chk = QCheckBox()
        self.auto_manga_chk.setChecked(self._load_auto_manga())
        self.auto_manga_chk.toggled.connect(self._on_auto_manga_toggle)
        lay_presets.addWidget(self.auto_manga_chk)
        preset_row = QHBoxLayout()
        self.preset_combo = NoScrollComboBox()
        # `activated` (not currentIndexChanged) so re-picking the SAME preset
        # re-applies it: after tweaking the font/size you can click the preset
        # again to get its values back, without hopping to another one and back.
        self.preset_combo.activated.connect(self._on_preset_selected)
        preset_row.addWidget(self.preset_combo, 1)
        # the rarely-used preset actions live in one compact "⋯" menu instead
        # of two full button rows
        self.preset_menu_btn = QToolButton()
        self.preset_menu_btn.setText("⋯")
        self.preset_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        preset_menu = QMenu(self.preset_menu_btn)
        self.preset_save_act = preset_menu.addAction("")
        self.preset_save_act.triggered.connect(self.on_preset_save)
        self.preset_del_act = preset_menu.addAction("")
        self.preset_del_act.triggered.connect(self.on_preset_delete)
        preset_menu.addSeparator()
        self.preset_import_act = preset_menu.addAction("")
        self.preset_import_act.triggered.connect(self.on_preset_import)
        self.preset_import_excel_act = preset_menu.addAction("")
        self.preset_import_excel_act.triggered.connect(self.on_preset_import_excel)
        self.preset_export_act = preset_menu.addAction("")
        self.preset_export_act.triggered.connect(self.on_preset_export)
        self.preset_menu_btn.setMenu(preset_menu)
        preset_row.addWidget(self.preset_menu_btn)
        lay_presets.addLayout(preset_row)
        # Keybind for the preset selected above: press the combination into the
        # field and it switches to that character + style from anywhere in
        # Krita. One field rather than a list, because a binding is a property
        # of the preset on screen — see LP.set_keybind for the two rules that
        # makes possible.
        key_row = QHBoxLayout()
        self.lbl_preset_key = QLabel()
        key_row.addWidget(self.lbl_preset_key)
        self.preset_key_edit = KeyChordEdit()
        self.preset_key_edit.chordRecorded.connect(self._on_preset_key_edited)
        key_row.addWidget(self.preset_key_edit, 1)
        self.preset_key_clear_btn = QToolButton()
        self.preset_key_clear_btn.setText("✕")
        self.preset_key_clear_btn.clicked.connect(self.on_preset_key_clear)
        key_row.addWidget(self.preset_key_clear_btn)
        lay_presets.addLayout(key_row)
        # (no trailing stretch: this is a compact panel inside the Type tab)

        # --- load a file + script input (Type tab) ---
        # Wrapped as one movable "script" panel (load button, script tabs,
        # the parsed-text editor and the analyze row) so it can be reordered
        # relative to the presets / preview / table panels.
        _script_pb = self._new_panel("script_box", "type")
        _slay = _script_pb.body_layout()
        self.load_btn = QPushButton()
        self.load_btn.clicked.connect(self.on_load)
        _slay.addWidget(self.load_btn)

        # Generously sized so the parsed/pasted script is easy to read and edit.
        self.lbl_script = QLabel()
        _slay.addWidget(self.lbl_script)
        # Tabs for several loaded scripts (browser-style: closable + middle-click,
        # reorderable, eliding long names, with scroll buttons in a narrow dock).
        self.script_tabs = ScriptTabBar()
        self.script_tabs.setTabsClosable(True)
        self.script_tabs.setMovable(True)
        self.script_tabs.setExpanding(False)
        self.script_tabs.setDrawBase(False)
        self.script_tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.script_tabs.setUsesScrollButtons(True)
        self.script_tabs.currentChanged.connect(self._on_tab_changed)
        self.script_tabs.tabCloseRequested.connect(self._close_tab)
        self.script_tabs.tabBarDoubleClicked.connect(self._rename_tab)
        # remember the tab ORDER when the user drags tabs around
        self.script_tabs.tabMoved.connect(
            lambda *_a: self._schedule_session_save())
        tabs_row = QHBoxLayout()
        tabs_row.addWidget(self.script_tabs, 1)
        self.new_script_btn = QToolButton()
        self.new_script_btn.clicked.connect(self.on_new_script)
        tabs_row.addWidget(self.new_script_btn)
        _slay.addLayout(tabs_row)
        self.editor = QPlainTextEdit()
        self.editor.setMinimumHeight(170)
        self.editor.setMaximumHeight(320)
        # remember edits to the script text too (debounced)
        self.editor.textChanged.connect(self._schedule_session_save)
        _slay.addWidget(self.editor)

        opt_row = QHBoxLayout()
        self.skip_empty = QCheckBox()
        self.skip_empty.setChecked(True)
        self.skip_empty.stateChanged.connect(self.on_analyze)
        opt_row.addWidget(self.skip_empty)
        self.analyze_btn = QPushButton()
        self.analyze_btn.clicked.connect(self.on_analyze)
        opt_row.addWidget(self.analyze_btn)
        _slay.addLayout(opt_row)

        # Add a line to the script and write the script back to its file.
        edit_row = QHBoxLayout()
        self.add_line_btn = QPushButton()
        self.add_line_btn.clicked.connect(self.on_add_line)
        edit_row.addWidget(self.add_line_btn)
        self.save_script_btn = QPushButton()
        self.save_script_btn.clicked.connect(self.on_save_script)
        edit_row.addWidget(self.save_script_btn)
        _slay.addLayout(edit_row)
        lay_type.addWidget(_script_pb)

        lay_type.addWidget(self._hline())

        # --- two-column JP/EN view ---
        self.lbl_align = QLabel()
        lay_type.addWidget(self.lbl_align)
        self.table = QTableWidget(0, 2)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        # F2 and the context menu, not a click or a keystroke: the Type tab
        # answers letter keys with preset keybinds, and a table that started
        # editing on any key would swallow them.
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.EditKeyPressed)
        self.table.itemChanged.connect(self._on_table_edit)
        self.table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.setWordWrap(True)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.table.itemSelectionChanged.connect(self._on_table_select)
        self.table.cellDoubleClicked.connect(self._on_table_double)
        _pb = self._new_panel("jp_en_table", "type")
        _pb.body_layout().addWidget(self.table)
        lay_type.addWidget(_pb, 1)

        # --- navigation panel (line nav + bubble stepper + page jump) ---
        _nav_pb = self._new_panel("nav_line", "type")
        _navl = _nav_pb.body_layout()
        nav_row = QHBoxLayout()
        self.prev_btn = QPushButton()
        self.prev_btn.clicked.connect(self.on_prev)
        self.next_btn = QPushButton()
        self.next_btn.clicked.connect(self.on_next)
        self.reset_btn = QPushButton()
        self.reset_btn.clicked.connect(self.on_reset_progress)
        self.counter = QLabel("0 / 0")
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav_row.addWidget(self.prev_btn)
        nav_row.addWidget(self.counter, 1)
        nav_row.addWidget(self.next_btn)
        nav_row.addWidget(self.reset_btn)
        _navl.addLayout(nav_row)

        # --- BubblR bubble stepper (only useful once bubbles are detected) ---
        # Lets Insert on the Type tab fill the current bubble; ◀/▶ step the
        # bubble pointer so a bubble can be redone. Hidden until Detect runs.
        bnav_row = QHBoxLayout()
        self.bubble_prev_btn = QToolButton()
        self.bubble_prev_btn.setText("◀")
        self.bubble_prev_btn.clicked.connect(lambda: self._bp_step(-1))
        self.bubble_lbl = QLabel("")
        self.bubble_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bubble_next_btn = QToolButton()
        self.bubble_next_btn.setText("▶")
        self.bubble_next_btn.clicked.connect(lambda: self._bp_step(1))
        bnav_row.addWidget(self.bubble_prev_btn)
        bnav_row.addWidget(self.bubble_lbl, 1)
        bnav_row.addWidget(self.bubble_next_btn)
        self.bubble_nav_widget = QWidget()
        self.bubble_nav_widget.setLayout(bnav_row)
        self.bubble_nav_widget.setVisible(False)
        _navl.addWidget(self.bubble_nav_widget)

        # --- page indicator + jump (only shown when the script has "Page" markers) ---
        page_row = QHBoxLayout()
        self.lbl_page = QLabel()
        self.page_combo = NoScrollComboBox()
        # 'activated' fires only on user interaction, so syncing the combo to the
        # current page while navigating does not trigger another jump.
        self.page_combo.activated.connect(self.on_jump_page)
        self.page_status = QLabel("")
        self.page_status.setStyleSheet("color: gray;")
        page_row.addWidget(self.lbl_page)
        page_row.addWidget(self.page_combo, 1)
        page_row.addWidget(self.page_status)
        _navl.addLayout(page_row)
        lay_type.addWidget(_nav_pb)

        # --- active text field panel (edit + bold + JP reference) ---
        _act_pb = self._new_panel("active_field", "type")
        _actl = _act_pb.body_layout()
        self.active_edit = QPlainTextEdit()
        self.active_edit.setMinimumHeight(42)
        self.active_edit.setMaximumHeight(70)
        self.active_edit.textChanged.connect(self._update_text_preview)
        self.active_edit.textChanged.connect(self._write_back_active)
        _actl.addWidget(self.active_edit)
        bold_row = QHBoxLayout()
        self.bold_sel_btn = QPushButton()
        self.bold_sel_btn.clicked.connect(self.on_bold_selection)
        bold_row.addWidget(self.bold_sel_btn)
        # colour a word (or a few) inside the line
        self.wordcolor_btn = QToolButton()
        self.wordcolor_btn.setPopupMode(
            QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.wordcolor_btn.clicked.connect(self.on_color_selection)
        self._wordcolor = Krita.instance().readSetting(
            "typer_kr", "wordColor", "#e03030") or "#e03030"
        self._build_wordcolor_menu()
        bold_row.addWidget(self.wordcolor_btn)
        bold_row.addStretch(1)
        _actl.addLayout(bold_row)
        self.jp_ref = QLabel("")
        self.jp_ref.setWordWrap(True)
        self.jp_ref.setStyleSheet("color: gray;")
        _actl.addWidget(self.jp_ref)
        lay_type.addWidget(_act_pb)

        # --- live preview panel ---
        self.lbl_preview = QLabel("")
        self.lbl_preview.setStyleSheet("color: gray; margin-top: 2px;")
        self.preview = TextPreview(self)
        # --- script comments: the translator's notes for the line/page in
        # front of you. Hidden entirely when there is nothing to say. ---
        _cm_pb = self._new_panel("comments", "type")
        _cml = _cm_pb.body_layout()
        self.comments_view = QTextBrowser()
        self.comments_view.setOpenExternalLinks(True)
        self.comments_view.setMinimumHeight(80)
        _cml.addWidget(self.comments_view)
        self._comments_panel = _cm_pb
        _cm_pb.setVisible(False)
        lay_type.addWidget(_cm_pb)

        _pb = self._new_panel("live_preview", "type")
        _prev_head = QHBoxLayout()
        _prev_head.addWidget(self.lbl_preview)
        _prev_head.addStretch(1)
        self.preview_refresh_btn = QToolButton()
        self.preview_refresh_btn.setText("↻")
        self.preview_refresh_btn.setToolTip(self._tr("preview_refresh_tip"))
        self.preview_refresh_btn.clicked.connect(self._update_text_preview)
        _prev_head.addWidget(self.preview_refresh_btn)
        _pb.body_layout().addLayout(_prev_head)
        _pb.body_layout().addWidget(self.preview)
        lay_type.addWidget(_pb)

        # --- presets panel (Manga -> Character -> style preset) ---
        _pb = self._new_panel("presets", "type")
        _pb.body_layout().addWidget(self.presets_panel)
        lay_type.addWidget(_pb)

        # --- font picker + text color panel ---
        _font_pb = self._new_panel("font_picker", "type")
        _fontl = _font_pb.body_layout()
        self.lbl_font = QLabel()
        _fontl.addWidget(self.lbl_font)
        self.font_picker = FontPicker(self._load_recents(),
                                      self._tr("font_search_ph"))
        _fontl.addWidget(self.font_picker)
        # Right-click a font row: star it / drop it straight into a category,
        # without switching to the Fonts tab.
        self.font_picker.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.font_picker.list.customContextMenuRequested.connect(
            self._font_context_menu)
        # One-click star: drop the picked font into the Fonts tab's favourites
        # without leaving the insert loop.
        fav_row = QHBoxLayout()
        self.fav_add_btn = QPushButton(self._tr("fav_star_current"))
        self.fav_add_btn.setToolTip(self._tr("fav_star_current_tip"))
        self.fav_add_btn.clicked.connect(self._star_current_font)
        fav_row.addWidget(self.fav_add_btn)
        fav_row.addStretch(1)
        _fontl.addLayout(fav_row)
        color_row = QHBoxLayout()
        self.color_btn = QPushButton()
        self.color_btn.clicked.connect(self.on_pick_color)
        color_row.addWidget(self.color_btn, 1)
        _fontl.addLayout(color_row)
        self._update_color_btn()
        lay_type.addWidget(_font_pb)

        # --- insert + TextShapR panel ---
        _ins_pb = self._new_panel("insert", "type")
        _insl = _ins_pb.body_layout()
        insert_row = QHBoxLayout()
        self.insert_btn = QPushButton()
        self.insert_btn.clicked.connect(self.on_insert)
        insert_row.addWidget(self.insert_btn, 1)
        _insl.addLayout(insert_row)
        lay_type.addWidget(_ins_pb)

        # --- balloon panel: draw the bubble itself, not just the text in it ---
        _bal_pb = self._new_panel("balloon", "type")
        _ball = _bal_pb.body_layout()
        bal_row = QHBoxLayout()
        self.balloon_combo = NoScrollComboBox()
        for _sid in BAL.SHAPE_ORDER:
            self.balloon_combo.addItem("", _sid)
        bal_row.addWidget(self.balloon_combo, 1)
        self.balloon_tail_chk = QCheckBox()
        self.balloon_tail_chk.setChecked(True)
        bal_row.addWidget(self.balloon_tail_chk)
        _ball.addLayout(bal_row)
        self.balloon_btn = QPushButton()
        self.balloon_btn.clicked.connect(self.on_insert_balloon)
        _ball.addWidget(self.balloon_btn)
        self.balloon_hint = QLabel()
        self.balloon_hint.setWordWrap(True)
        self.balloon_hint.setStyleSheet("color:#999;")
        _ball.addWidget(self.balloon_hint)
        self.balloon_combo.currentIndexChanged.connect(self._on_balloon_changed)
        lay_type.addWidget(_bal_pb)

        # --- text type panel: one click sets the whole look for a kind of text ---
        _tt_pb = self._new_panel("text_type", "style")
        _ttl = _tt_pb.body_layout()
        tt_row = QHBoxLayout()
        self.lbl_text_type = QLabel()
        tt_row.addWidget(self.lbl_text_type)
        self.text_type_combo = NoScrollComboBox()
        self.text_type_combo.addItem("", "")          # "-" = don't touch the style
        for _tid in TT.ids():
            self.text_type_combo.addItem("", _tid)
        tt_row.addWidget(self.text_type_combo, 1)
        _ttl.addLayout(tt_row)
        self.text_type_apply_btn = QPushButton()
        self.text_type_apply_btn.clicked.connect(self.on_text_type_apply)
        _ttl.addWidget(self.text_type_apply_btn)
        self.text_type_hint = QLabel()
        self.text_type_hint.setWordWrap(True)
        self.text_type_hint.setStyleSheet("color:#999;")
        _ttl.addWidget(self.text_type_hint)
        self.text_type_combo.currentIndexChanged.connect(self._on_text_type_changed)
        lay_style.addWidget(_tt_pb)
        self._texttype_panel = _tt_pb        # gated by the 'text types' experiment

        # --- basic style panel: variant + alignment + text processing ---
        _sb_pb = self._new_panel("style_basic", "style")
        _sbl = _sb_pb.body_layout()
        style_row = QHBoxLayout()
        self.lbl_style = QLabel()
        style_row.addWidget(self.lbl_style)
        self.bold_chk = QCheckBox()
        self.italic_chk = QCheckBox()
        self.underline_chk = QCheckBox()
        # Ligatures on/off (like sakushi's TypeR). Default ON = unchanged
        # behaviour; a letterer usually turns it OFF so "fi"/"fl" don't fuse in
        # hand-lettered fonts. Persisted with the other style toggles.
        self.liga_chk = QCheckBox()
        self.liga_chk.setChecked(True)
        style_row.addWidget(self.bold_chk)
        style_row.addWidget(self.italic_chk)
        style_row.addWidget(self.underline_chk)
        style_row.addWidget(self.liga_chk)
        style_row.addStretch(1)
        _sbl.addLayout(style_row)

        align_row = QHBoxLayout()
        self.lbl_alignment = QLabel()
        align_row.addWidget(self.lbl_alignment)
        self.align_combo = NoScrollComboBox()
        for code in ("left", "center", "right"):
            self.align_combo.addItem("", code)
        self.align_combo.setCurrentIndex(1)  # center
        align_row.addWidget(self.align_combo, 1)
        _sbl.addLayout(align_row)

        valign_row = QHBoxLayout()
        self.lbl_valign = QLabel()
        valign_row.addWidget(self.lbl_valign)
        self.valign_combo = NoScrollComboBox()
        for code in ("top", "middle", "bottom"):
            self.valign_combo.addItem("", code)
        self.valign_combo.setCurrentIndex(1)  # middle
        valign_row.addWidget(self.valign_combo, 1)
        _sbl.addLayout(valign_row)

        text_row = QHBoxLayout()
        self.case_label = QLabel()
        self.case_combo = NoScrollComboBox()
        for code in ("none", "upper", "lower"):
            self.case_combo.addItem("", code)
        self.case_combo.setCurrentIndex(0)
        text_row.addWidget(self.case_label)
        text_row.addWidget(self.case_combo)
        self.tidy_chk = QCheckBox()
        text_row.addWidget(self.tidy_chk)
        text_row.addStretch(1)
        _sbl.addLayout(text_row)

        # own row: the case combo plus three toggles overflow a narrow docker
        comic_row = QHBoxLayout()
        self.comic_chk = QCheckBox()
        comic_row.addWidget(self.comic_chk)
        self.crossbar_chk = QCheckBox()
        comic_row.addWidget(self.crossbar_chk)
        self.comic_chk.toggled.connect(
            lambda on: self.crossbar_chk.setEnabled(on))
        self.crossbar_chk.setEnabled(False)
        comic_row.addStretch(1)
        _sbl.addLayout(comic_row)
        lay_style.addWidget(_sb_pb)

        # --- size / spacing / auto-fit panel ---
        _ss_pb = self._new_panel("style_size", "style")
        _ssl = _ss_pb.body_layout()
        grid = QGridLayout()
        self.size_label = QLabel()
        grid.addWidget(self.size_label, 0, 0)
        self.size_spin = NoScrollSpinBox()
        self.size_spin.setRange(4, 2000)
        self.size_spin.setValue(72)
        grid.addWidget(self.size_spin, 0, 1)

        self.lbl_pad = QLabel()
        grid.addWidget(self.lbl_pad, 1, 0)
        self.pad_spin = NoScrollSpinBox()
        self.pad_spin.setRange(0, 45)
        self.pad_spin.setValue(PAD_SIDE_DEFAULT)
        # Top and bottom want far more than the sides. Measured on 222
        # finished balloons: 4.0 % of the page width at the sides, 7.5 %
        # above and below - and a beginners' guide asks for the same 1:2
        # (30 px / 60 px in a round balloon). Inside the usable rectangle
        # the gap is wider still, because that rectangle has already
        # taken the sides. One number could not say any of it.
        self.pad_v_spin = NoScrollSpinBox()
        self.pad_v_spin.setRange(0, 60)
        self.pad_v_spin.setValue(PAD_UPDOWN_DEFAULT)
        # Both in the ONE cell. Given a column of their own they would
        # widen the whole grid and leave every other row trailing empty
        # space beside it - two numbers about one thing should not cost
        # the rows around them their shape. The arrows carry what a
        # second label would have said.
        self.pad_spin.setPrefix("\u2194 ")
        self.pad_v_spin.setPrefix("\u2195 ")
        self.lbl_pad_v = QLabel()
        self.lbl_pad_v.setVisible(False)    # the arrows say it instead
        pad_cell = QWidget()
        pad_row = QHBoxLayout(pad_cell)
        pad_row.setContentsMargins(0, 0, 0, 0)
        pad_row.setSpacing(4)
        pad_row.addWidget(self.pad_spin, 1)
        pad_row.addWidget(self.pad_v_spin, 1)
        grid.addWidget(pad_cell, 1, 1)

        self.lbl_spacing = QLabel()
        grid.addWidget(self.lbl_spacing, 2, 0)
        self.spacing_spin = NoScrollSpinBox()
        # Line spacing as a percentage of the font's line height. Unclamped on
        # purpose: 0 collapses the lines onto one baseline, and values well past
        # 100 spread them as far apart as wanted.
        self.spacing_spin.setRange(0, 1000)
        self.spacing_spin.setValue(105)
        grid.addWidget(self.spacing_spin, 2, 1)
        _ssl.addLayout(grid)

        self.auto_chk = QCheckBox()
        self.auto_chk.setChecked(True)
        self.auto_chk.stateChanged.connect(self._on_auto_toggle)
        _ssl.addWidget(self.auto_chk)

        self.round_chk = QCheckBox()
        self.round_chk.stateChanged.connect(self._on_auto_toggle)
        _ssl.addWidget(self.round_chk)

        self.vertical_chk = QCheckBox()
        _ssl.addWidget(self.vertical_chk)
        lay_style.addWidget(_ss_pb)

        # --- outline panel: checkbox on the tab, color + width in a popup ---
        self.outline_dlg = QDialog(main)
        out_dlg_lay = QVBoxLayout()
        self.outline_dlg.setLayout(out_dlg_lay)
        out_opts = QHBoxLayout()
        self.outline_color_btn = QPushButton()
        self.outline_color_btn.clicked.connect(self.on_pick_outline_color)
        out_opts.addWidget(self.outline_color_btn)
        self.lbl_outline_width = QLabel()
        out_opts.addWidget(self.lbl_outline_width)
        self.outline_spin = NoScrollSpinBox()
        self.outline_spin.setRange(1, 200)
        self.outline_spin.setValue(4)
        out_opts.addWidget(self.outline_spin)
        out_dlg_lay.addLayout(out_opts)
        # second (outer) outline for a double rim (width 0 = off), e.g. white
        # outer + black inner + white text.
        out2_opts = QHBoxLayout()
        self.outline2_color_btn = QPushButton()
        self.outline2_color_btn.clicked.connect(self.on_pick_outline2_color)
        out2_opts.addWidget(self.outline2_color_btn)
        self.lbl_outline2_width = QLabel()
        out2_opts.addWidget(self.lbl_outline2_width)
        self.outline2_spin = NoScrollSpinBox()
        self.outline2_spin.setRange(0, 200)
        self.outline2_spin.setValue(0)
        out2_opts.addWidget(self.outline2_spin)
        out_dlg_lay.addLayout(out2_opts)

        # pattern/texture fill for the (primary) outline — an image tiled into
        # the outline stroke instead of a flat colour. Needs the raster insert
        # path (Krita vector text can't take a pattern), so choosing one routes
        # the insert through pixels. File OR a pattern from Krita's resources.
        # pattern + soft-outline controls, wrapped in one box so the whole thing
        # can be hidden when the experimental 'pattern fills' feature is off.
        self._style_pattern_box = QWidget()
        pbl = QVBoxLayout(self._style_pattern_box)
        pbl.setContentsMargins(0, 0, 0, 0)
        self.lbl_outline_pattern = QLabel()
        pbl.addWidget(self.lbl_outline_pattern)
        pat_row = QHBoxLayout()
        self.outline_pattern_btn = QPushButton()
        self.outline_pattern_btn.clicked.connect(self._pick_outline_pattern_file)
        pat_row.addWidget(self.outline_pattern_btn, 1)
        self.outline_pattern_krita_btn = QPushButton()
        self.outline_pattern_krita_btn.clicked.connect(
            self._pick_outline_pattern_krita)
        pat_row.addWidget(self.outline_pattern_krita_btn)
        self.outline_pattern_gen_btn = QPushButton()
        self.outline_pattern_gen_btn.clicked.connect(
            self._generate_outline_pattern)
        pat_row.addWidget(self.outline_pattern_gen_btn)
        self.outline_pattern_saved_btn = QPushButton()
        self.outline_pattern_saved_btn.clicked.connect(self._pick_outline_saved)
        pat_row.addWidget(self.outline_pattern_saved_btn)
        self.outline_pattern_clear_btn = QPushButton("✕")
        self.outline_pattern_clear_btn.setFixedWidth(28)
        self.outline_pattern_clear_btn.clicked.connect(self._clear_outline_pattern)
        pat_row.addWidget(self.outline_pattern_clear_btn)
        pbl.addLayout(pat_row)
        self.outline_pattern_scale_spin = NoScrollSpinBox()
        self.outline_pattern_scale_spin.setRange(10, 400)
        self.outline_pattern_scale_spin.setValue(100)
        self.outline_pattern_scale_spin.setSuffix(" %")
        self.outline_pattern_scale_spin.valueChanged.connect(
            lambda _v: self._update_text_preview())
        pbl.addWidget(self.outline_pattern_scale_spin)
        # which outline the pattern fills: the 1st (inner), 2nd (outer) or both
        tgt_row = QHBoxLayout()
        self.lbl_outline_pattern_target = QLabel()
        tgt_row.addWidget(self.lbl_outline_pattern_target)
        self.outline_pattern_target_combo = NoScrollComboBox()
        for _key in ("outline1", "outline2", "both"):
            self.outline_pattern_target_combo.addItem("", _key)
        self.outline_pattern_target_combo.currentIndexChanged.connect(
            lambda _i: self._update_text_preview())
        tgt_row.addWidget(self.outline_pattern_target_combo, 1)
        pbl.addLayout(tgt_row)

        # soft (blurred) outline / glow: solid colour OR the pattern above
        soft_row = QHBoxLayout()
        self.style_soft_chk = QCheckBox()
        self.style_soft_chk.toggled.connect(
            lambda _v: (self._update_soft_enabled(), self._update_text_preview()))
        soft_row.addWidget(self.style_soft_chk)
        self.style_soft_pattern_chk = QCheckBox()
        self.style_soft_pattern_chk.toggled.connect(
            lambda _v: self._update_text_preview())
        soft_row.addWidget(self.style_soft_pattern_chk)
        self.style_soft_color_btn = QPushButton()
        self.style_soft_color_btn.clicked.connect(self.on_pick_style_soft_color)
        soft_row.addWidget(self.style_soft_color_btn, 1)
        pbl.addLayout(soft_row)
        soft_w_row = QHBoxLayout()
        self.lbl_style_soft_w = QLabel()
        soft_w_row.addWidget(self.lbl_style_soft_w)
        self.style_soft_width_spin = NoScrollSpinBox()
        self.style_soft_width_spin.setRange(0, 40)
        self.style_soft_width_spin.setValue(3)
        self.style_soft_width_spin.valueChanged.connect(
            lambda _v: self._update_text_preview())
        soft_w_row.addWidget(self.style_soft_width_spin)
        self.lbl_style_soft_blur = QLabel()
        soft_w_row.addWidget(self.lbl_style_soft_blur)
        self.style_soft_blur_spin = NoScrollSpinBox()
        self.style_soft_blur_spin.setRange(1, 60)
        self.style_soft_blur_spin.setValue(8)
        self.style_soft_blur_spin.valueChanged.connect(
            lambda _v: self._update_text_preview())
        soft_w_row.addWidget(self.style_soft_blur_spin)
        pbl.addLayout(soft_w_row)
        out_dlg_lay.addWidget(self._style_pattern_box)

        self.outline_close_btn = QPushButton()
        self.outline_close_btn.clicked.connect(self.outline_dlg.accept)
        out_dlg_lay.addWidget(self.outline_close_btn)
        self._update_style_soft_btn()
        self._update_outline_pattern_btn()
        self._update_soft_enabled()

        _out_pb = self._new_panel("style_outline", "style")
        out_row = QHBoxLayout()
        self.outline_chk = QCheckBox()
        self.outline_chk.stateChanged.connect(self._on_outline_toggle)
        out_row.addWidget(self.outline_chk)
        self.outline_more_btn = QPushButton()
        self.outline_more_btn.clicked.connect(self.outline_dlg.show)
        out_row.addWidget(self.outline_more_btn)
        out_row.addStretch(1)
        _out_pb.body_layout().addLayout(out_row)
        lay_style.addWidget(_out_pb)
        self._update_outline_btn()
        self._update_outline2_btn()

        # --- pattern fill for a SELECTION: pick/generate a pattern, then drop
        # it into a hand-made canvas selection (the text itself is never auto
        # pattern-filled — you mark the area yourself). ---
        _fill_pb = self._new_panel("style_fill", "style")
        _fl = _fill_pb.body_layout()
        self.fill_pattern_hint = QLabel()
        self.fill_pattern_hint.setWordWrap(True)
        self.fill_pattern_hint.setStyleSheet("color: gray;")
        _fl.addWidget(self.fill_pattern_hint)
        fillp_row = QHBoxLayout()
        self.fill_pattern_btn = QPushButton()
        self.fill_pattern_btn.clicked.connect(self._pick_fill_pattern_file)
        fillp_row.addWidget(self.fill_pattern_btn, 1)
        self.fill_pattern_krita_btn = QPushButton()
        self.fill_pattern_krita_btn.clicked.connect(self._pick_fill_pattern_krita)
        fillp_row.addWidget(self.fill_pattern_krita_btn)
        self.fill_pattern_gen_btn = QPushButton()
        self.fill_pattern_gen_btn.clicked.connect(self._generate_fill_pattern)
        fillp_row.addWidget(self.fill_pattern_gen_btn)
        self.fill_pattern_saved_btn = QPushButton()
        self.fill_pattern_saved_btn.clicked.connect(self._pick_fill_saved)
        fillp_row.addWidget(self.fill_pattern_saved_btn)
        self.fill_pattern_clear_btn = QPushButton("✕")
        self.fill_pattern_clear_btn.setFixedWidth(28)
        self.fill_pattern_clear_btn.clicked.connect(self._clear_fill_pattern)
        fillp_row.addWidget(self.fill_pattern_clear_btn)
        _fl.addLayout(fillp_row)
        self.fill_pattern_scale_spin = NoScrollSpinBox()
        self.fill_pattern_scale_spin.setRange(10, 400)
        self.fill_pattern_scale_spin.setValue(100)
        self.fill_pattern_scale_spin.setSuffix(" %")
        _fl.addWidget(self.fill_pattern_scale_spin)
        # fill a hand-made canvas SELECTION with the current pattern
        self.fill_sel_btn = QPushButton()
        self.fill_sel_btn.clicked.connect(self._fill_selection_current)
        _fl.addWidget(self.fill_sel_btn)
        lay_style.addWidget(_fill_pb)
        self._fill_panel = _fill_pb          # gated by the 'patterns' experiment
        self._update_fill_pattern_btn()

        # --- shadow panel: checkbox on the tab, color + offset in a popup ---
        self.shadow_dlg = QDialog(main)
        sh_dlg_lay = QVBoxLayout()
        self.shadow_dlg.setLayout(sh_dlg_lay)
        sh_opts = QHBoxLayout()
        self.shadow_color_btn = QPushButton()
        self.shadow_color_btn.clicked.connect(self.on_pick_shadow_color)
        sh_opts.addWidget(self.shadow_color_btn)
        self.lbl_shadow_off = QLabel()
        sh_opts.addWidget(self.lbl_shadow_off)
        self.shadow_x_spin = NoScrollSpinBox()
        self.shadow_x_spin.setRange(-100, 100)
        self.shadow_x_spin.setValue(3)
        self.shadow_y_spin = NoScrollSpinBox()
        self.shadow_y_spin.setRange(-100, 100)
        self.shadow_y_spin.setValue(3)
        sh_opts.addWidget(self.shadow_x_spin)
        sh_opts.addWidget(self.shadow_y_spin)
        sh_dlg_lay.addLayout(sh_opts)
        self.shadow_close_btn = QPushButton()
        self.shadow_close_btn.clicked.connect(self.shadow_dlg.accept)
        sh_dlg_lay.addWidget(self.shadow_close_btn)

        _sh_pb = self._new_panel("style_shadow", "style")
        sh_row = QHBoxLayout()
        self.shadow_chk = QCheckBox()
        self.shadow_chk.stateChanged.connect(self._on_shadow_toggle)
        sh_row.addWidget(self.shadow_chk)
        self.shadow_more_btn = QPushButton()
        self.shadow_more_btn.clicked.connect(self.shadow_dlg.show)
        sh_row.addWidget(self.shadow_more_btn)
        sh_row.addStretch(1)
        _sh_pb.body_layout().addLayout(sh_row)
        lay_style.addWidget(_sh_pb)
        self._update_shadow_btn()

        # --- hyphenation panel (split long words at syllable points) ---
        _hy_pb = self._new_panel("hyphenation", "style")
        _hyl = _hy_pb.body_layout()
        self.hyph_chk = QCheckBox()
        self.hyph_chk.stateChanged.connect(self._on_hyph_toggle)
        _hyl.addWidget(self.hyph_chk)
        hyph_row = QHBoxLayout()
        self.lbl_hyph_lang = QLabel()
        hyph_row.addWidget(self.lbl_hyph_lang)
        self.hyph_lang_combo = NoScrollComboBox()
        # only offer languages whose hyphenation patterns are bundled
        for code in ("auto",) + L.HYPH_LANGS:
            self.hyph_lang_combo.addItem("", code)
        self.hyph_lang_combo.currentIndexChanged.connect(
            lambda *_a: self._update_text_preview())
        hyph_row.addWidget(self.hyph_lang_combo, 1)
        _hyl.addLayout(hyph_row)
        lay_style.addWidget(_hy_pb)
        lay_style.addStretch(1)

        # --- BubblR tab (auto-detect bubbles + per-bubble styles) ---
        self._build_bubblr_tab(lay_bubblr)

        # --- Batch tab (mark bubbles by hand, then fill the page in one run) ---
        # Built after BubblR because it reuses that tab's handlers and box list;
        # it does NOT need the BubblR tab to be enabled.
        self._build_batch_tab(lay_batch)

        # --- TextShapR tab (a movable panel, so it joins the custom layout) ---
        self.shapr_widget = TextShapRWidget(self)
        _shapr_pb = self._new_panel("shapr_panel", "shapr")
        _shapr_pb.body_layout().addWidget(self.shapr_widget)
        lay_shapr.addWidget(_shapr_pb)

        # TextShapR reads the style from these controls, so a change to any of
        # them has to re-fit the arrangements (and the live preview) right away
        # — otherwise the cards keep showing the previous size/font/effects.
        # Outline and shadow (enable + size) are included so the cards repaint
        # with the effect as soon as it is switched on or resized.
        for _w in (self.size_spin, self.pad_spin,
                   self.pad_v_spin, self.spacing_spin,
                   self.outline_spin, self.outline2_spin,
                   self.shadow_x_spin, self.shadow_y_spin):
            _w.valueChanged.connect(self._on_style_changed)
        # Setting the size by hand while the size is being chosen for you
        # did nothing at all: the automatic size wins, the cards redraw, and
        # the number you typed is simply not used. Typing one now switches
        # the automatic off, because that is plainly what it means.
        self.size_spin.valueChanged.connect(self._on_size_typed)
        for _w in (self.bold_chk, self.italic_chk, self.vertical_chk,
                   self.liga_chk, self.outline_chk, self.shadow_chk):
            _w.toggled.connect(self._on_style_changed)
        for _w in (self.align_combo, self.valign_combo):
            _w.currentIndexChanged.connect(self._on_style_changed)
        self.font_picker.familyChanged.connect(self._on_style_changed)
        self.preset_combo.currentIndexChanged.connect(self._on_style_changed)

        # --- SFX tab (embed the MangaSFX docker in a movable panel) ---
        # Defensive: a failure to build the SFX panel must never take TypeR down.
        self._sfx_docker = None
        _sfx_pb = self._new_panel("sfx_panel", "sfx")
        # Let the SFX panel grow to fill the tab instead of sitting at its
        # natural height at the top.
        _sfx_pb.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        try:
            from .sfx.sfx_docker import MangaSFXDocker
            self._sfx_docker = MangaSFXDocker()
            _sfx_root = self._sfx_docker.widget()
            # The docker wraps its content in a QScrollArea. takeWidget() cleanly
            # DETACHES the inner content so OUR layout owns its size — plain
            # .widget() leaves the old scroll area still managing it, which is why
            # it kept a fixed size and ignored the docker resizing (too small when
            # narrow, empty space when wide, no vertical fill). Never host a second
            # resizable QScrollArea here: nesting two loops the layout and crashes
            # Krita. The tab's own single scroll handles overflow.
            _inner = None
            if hasattr(_sfx_root, "takeWidget"):
                _inner = _sfx_root.takeWidget()
            elif hasattr(_sfx_root, "widget"):
                _inner = _sfx_root.widget()
            _sfx_content = _inner if _inner is not None else _sfx_root
            _sfx_content.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            _sfx_pb.body_layout().addWidget(_sfx_content)
        except Exception as _sfx_exc:      # noqa: BLE001
            _lbl = QLabel("SFX Helper could not load:\n%s" % _sfx_exc)
            _lbl.setWordWrap(True)
            _lbl.setStyleSheet("color: gray;")
            _sfx_pb.body_layout().addWidget(_lbl)
        # Stretch so the panel takes the full tab height (the tab's own single
        # scroll handles any overflow — no second scroll area here).
        lay_sfx.addWidget(_sfx_pb, 1)

        # --- Fonts tab (starred fonts sorted into categories) ---------
        # Decoupled panel: it only talks to us through callbacks, so a failure
        # to build it must never take TypeR down.
        self.fonts_panel = None
        try:
            from .fontfav_ui import FontFavoritesPanel
            from . import fontfiles as _FF
            self.fonts_panel = FontFavoritesPanel(
                families_fn=lambda: sorted(font_families()),
                apply_fn=self._apply_favorite_font,
                load_fn=self._load_font_favorites,
                save_fn=self._save_font_favorites,
                tr=self._tr,
                current_font_fn=lambda: (self.font_picker.currentFamily() or ""),
                # ALL files of each family (Regular/Bold/Italic/…), so an
                # exported bundle needs no manual installing on the other side
                find_fonts_fn=lambda fams: _FF.collect_font_files(
                    fams, parent=self.widget(), label=self._tr("font_scan"))[0],
                install_fonts_fn=self._install_fonts_and_refresh,
                # what the properties window shows under "Presets"
                presets_fn=lambda: getattr(self, "_groups", {}),
                type_fonts_fn=self._tt_font_labels)
            # a holder that stays put: the panel is lent to the font
            # search window and has to come back to something that is
            # certainly still there
            self._fonts_holder = QWidget()
            _fh = QVBoxLayout(self._fonts_holder)
            _fh.setContentsMargins(0, 0, 0, 0)
            _fh.addWidget(self.fonts_panel, 1)
            lay_fonts.addWidget(self._fonts_holder, 1)
        except Exception as _ff_exc:      # noqa: BLE001
            _lbl = QLabel("Font favourites could not load:\n%s" % _ff_exc)
            _lbl.setWordWrap(True)
            _lbl.setStyleSheet("color: gray;")
            lay_fonts.addWidget(_lbl)

        # --- Swap tab (lift typesetting off the raws onto the cleans) -----
        # Same deal as the fonts panel: it only talks to us through callbacks,
        # so it cannot take the docker down with it.
        self.swap_panel = None
        try:
            from .swapr_ui import SwapPanel
            self.swap_panel = SwapPanel(
                tr=self._tr,
                get_setting=lambda k, d="": Krita.instance().readSetting(
                    "typer_kr", k, d),
                set_setting=lambda k, v: Krita.instance().writeSetting(
                    "typer_kr", k, v))
            lay_swap.addWidget(self.swap_panel, 1)
        except Exception as _sw_exc:      # noqa: BLE001
            _lbl = QLabel("Swap could not load:\n%s" % _sw_exc)
            _lbl.setWordWrap(True)
            _lbl.setStyleSheet("color: gray;")
            lay_swap.addWidget(_lbl)

        # --- Giongo tab (typed sound -> drawn SFX lettering) --------------
        # Same deal again: a language getter and settings callbacks only.
        self.giongo_panel = None
        try:
            from .giongo_ui import GiongoPanel
            self.giongo_panel = GiongoPanel(
                lang_fn=lambda: self._lang,
                get_setting=lambda k, d="": Krita.instance().readSetting(
                    "typer_kr", k, d),
                set_setting=lambda k, v: Krita.instance().writeSetting(
                    "typer_kr", k, v),
                families_fn=font_families,
                # the panel does not know the pattern library; the
                # docker already has the picker for it
                pick_pattern_fn=self._pick_saved_pattern)
            lay_giongo.addWidget(self.giongo_panel, 1)
            # built while another tab is in front: no preview until it is
            # actually opened (a hidden render cost 2.2 s of Krita's startup)
            self.giongo_panel.set_active(False)
        except Exception as _gi_exc:      # noqa: BLE001
            _lbl = QLabel("Giongo could not load:\n%s" % _gi_exc)
            _lbl.setWordWrap(True)
            _lbl.setStyleSheet("color: gray;")
            lay_giongo.addWidget(_lbl)

        # status line below the tabs, always visible
        self.status = QLabel("")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        # build stamp so you can see at a glance which version Krita loaded
        # the detected Qt binding (auto-chosen at import: PyQt6 on Krita 6,
        # PyQt5 on Krita 5) — shown for transparency / bug reports
        # the build stamp and the way to report a problem belong together:
        # a report without the version in it is half a report
        stamp = QHBoxLayout()
        stamp.addStretch(1)
        self.build_lbl = QLabel("TypeR v" + VERSION + " · Build " + BUILD
                                + " · " + binding_info())
        self.build_lbl.setStyleSheet("color: gray; font-size: 10px;")
        self.build_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        stamp.addWidget(self.build_lbl)
        self.report_btn = QPushButton(self._tr("report_btn"))
        self.report_btn.setToolTip(self._tr("report_tip"))
        self.report_btn.clicked.connect(self.on_report)
        stamp.addWidget(self.report_btn)
        outer.addLayout(stamp)
        # Only ever shown when there IS a newer version, so an up-to-date
        # install carries no row of furniture telling it so.
        self.update_lbl = QLabel("")
        self.update_lbl.setStyleSheet("font-size: 10px;")
        self.update_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.update_lbl.setOpenExternalLinks(True)
        self.update_lbl.setVisible(False)
        outer.addWidget(self.update_lbl)

        self.setWidget(main)

        # --- tab customization (rename / reorder / reset) ---
        # Each tab carries a stable id in its tabData, so text and order stay
        # correct even after the user drags tabs around. Custom names and the
        # order are persisted; the panel-level drag/detach comes in a later
        # phase and builds on layoutmodel.py.
        self._tab_defaults = [("type", "tab_type"), ("style", "tab_style"),
                              ("setup", "tab_setup"), ("bubblr", "tab_bubblr"),
                              ("batch", "tab_batch"),
                              ("shapr", "tab_shapr"), ("sfx", "tab_sfx"),
                              ("fonts", "tab_fonts"),
                              ("swap", "tab_swap"),
                              ("giongo", "tab_giongo")]
        self._tab_pages = {}          # id -> tab page widget (kept when hidden)
        for i, (tid, _nk) in enumerate(self._tab_defaults):
            self.main_tabs.tabBar().setTabData(i, tid)
            self._tab_pages[tid] = self.main_tabs.widget(i)
        self._tab_names = self._load_tab_names()      # id -> custom name
        # apply the BubblR-tab / TextShapR-button enable state now that both
        # the tabs and the toggles exist
        self._on_enable_bubblr(self.enable_bubblr_chk.isChecked(), save=False)
        self._on_enable_batch(self.enable_batch_chk.isChecked(), save=False)
        self._on_enable_shapr(self.enable_shapr_chk.isChecked(), save=False)
        self._on_enable_sfx(self.enable_sfx_chk.isChecked(), save=False)
        self._on_enable_fonts(self.enable_fonts_chk.isChecked(), save=False)
        self._on_enable_swap(self.enable_swap_chk.isChecked(), save=False)
        self._on_enable_giongo(self.enable_giongo_chk.isChecked(), save=False)
        self._on_enable_balloon(self.enable_balloon_chk.isChecked(), save=False)
        self._on_enable_patterns(self.enable_patterns_chk.isChecked(), save=False)
        self._on_enable_texttypes(
            self.enable_texttypes_chk.isChecked(), save=False)
        # One-time repair: an earlier build could persist a corrupted main-tab
        # order (a symptom of the old label/content desync). Clear the saved
        # order ONCE so everyone lands back on the clean default; the robust
        # _apply_tab_order keeps any future customization correct from here on.
        self._repair_tab_order_once()
        self._apply_tab_order(self._load_tab_order())
        self._retranslate_tabs()
        self.main_tabs.tabBar().setMovable(self.customize_chk.isChecked())
        self.main_tabs.tabBar().tabMoved.connect(self._on_tab_moved)
        self.main_tabs.tabBarDoubleClicked.connect(self._on_tab_rename)
        # restore saved panel placements (tab) + within-tab order + header
        self._apply_panel_positions()
        self._normalize_setup_order_once()
        self._apply_panel_order()
        # re-detach panels into their host windows once those dockers exist
        # (deferred: the host dockers are constructed by Krita separately)
        QTimer.singleShot(0, self._apply_detached)

        # remember the last-used main tab across restarts
        self.main_tabs.setCurrentIndex(self._load_ui_tab())
        self.main_tabs.currentChanged.connect(self._save_ui_tab)

        self._apply_settings(self._load_settings())
        self._on_outline_toggle()
        self._on_shadow_toggle()
        self._on_auto_toggle()
        self._refresh_groups_combo()
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._refresh_pages_combo()
        self._wire_preview()
        self._retranslate()
        self._refresh_view()
        self._apply_view()
        self._apply_preset_mode()          # show/hide the character level
        self._update_text_preview()
        self._init_first_session()         # start with one empty "Untitled" tab
        self._install_key_hook()           # preset keybinds, from anywhere
        # Deferred: a modal dialog must not run while Krita is still building
        # its dockers, and self.widget() needs to exist to parent it. The timer
        # belongs to the docker rather than being a bare QTimer.singleShot,
        # which would still fire after the docker is gone and reach a deleted
        # C++ object - a hard crash, not an exception.
        self._whatsnew_timer = QTimer(self)
        self._whatsnew_timer.setSingleShot(True)
        self._whatsnew_timer.timeout.connect(self._startup_notices)
        self._whatsnew_timer.start(0)
        self._start_update_check()
        self._start_mark_watch()

    # -- language --

    def _tr(self, key):
        table = LANG.get(self._lang, LANG["en"])
        return table.get(key, LANG["en"].get(key, key))

    def _load_lang(self):
        try:
            v = Krita.instance().readSetting("typer_kr", "uiLang", "")
            return v if v in LANG else "en"
        except Exception:
            return "en"

    def _save_lang(self):
        try:
            Krita.instance().writeSetting("typer_kr", "uiLang", self._lang)
        except Exception:
            pass

    # -- font favourites (fonts tab) ---------------------------------------
    def _apply_favorite_font(self, family):
        """Route a font picked in the Fonts tab into the live picker so the next
        insert (and the preview) use it — WITHOUT leaving the Fonts tab, so you
        can keep browsing/trying fonts."""
        if not family:
            return
        try:
            self.font_picker.setCurrentFamily(family)
        except Exception:
            pass
        try:
            self.status.setText(self._tr("st_font_applied").format(name=family))
        except Exception:
            pass

    def _star_current_font(self):
        """★ button next to the picker: add the current font to the Fonts tab's
        favourites (idempotent), then confirm in the status line."""
        self._star_font(self.font_picker.currentFamily())

    def _star_font(self, family, category=None):
        """Add *family* to favourites (optionally tagged with *category*) and
        confirm in the status line."""
        if not family:
            return
        panel = getattr(self, "fonts_panel", None)
        if panel is None:
            return
        panel.add_favorite(family, [category] if category else None)
        try:
            self.status.setText(self._tr("st_font_starred").format(name=family))
        except Exception:
            pass

    # -- 'Missing fonts' report (Setup tab) --------------------------------
    def _favorite_fonts(self):
        panel = getattr(self, "fonts_panel", None)
        if panel is None:
            return []
        try:
            return list(panel._store.fonts())
        except Exception:                               # noqa: BLE001
            return []

    def _sfx_fonts(self):
        d = getattr(self, "_sfx_docker", None)
        if d is None or not hasattr(d, "referenced_fonts"):
            return []
        try:
            return list(d.referenced_fonts())
        except Exception:                               # noqa: BLE001
            return []

    def _main_preset_fonts(self):
        out = []
        for manga in getattr(self, "_groups", {}).values():
            for char in (manga or {}).values():
                for cfg in (char or {}).values():
                    if isinstance(cfg, dict):
                        f = (cfg.get("font") or "").strip()
                        if f:
                            out.append(f)
        return out

    def _all_referenced_fonts(self):
        return (self._favorite_fonts() + self._sfx_fonts()
                + self._main_preset_fonts())

    def _dedup_ci(self, fonts):
        seen, out = set(), []
        for f in fonts:
            fl = (f or "").strip().lower()
            if fl and fl not in seen:
                seen.add(fl)
                out.append(f.strip())
        return out

    def _font_index(self):
        """Tolerant matcher over the installed families.

        The font names in rules, presets and favourites are hand-written and
        travel between machines, so they drift from what the system reports:
        "CC Wild Words" here, "CCWildWords" there; a Fonts.com kit registering
        as "ImaginaryFriendBBW00-Rg"; a repack that baked the cut into the
        family name. Matching through the index means a mere spelling
        difference stops counting as a missing font. See typer_kr.fontmatch for
        the tiers -- and for the near misses it deliberately refuses to bridge,
        because "BadaBoom Pro BB" really is not "BadaBoom BB"."""
        return FM.FontIndex(self._installed_families())

    def _missing_of(self, fonts):
        """Referenced fonts that resolve to nothing installed at all."""
        idx = self._font_index()
        return sorted(idx.missing(self._dedup_ci(fonts)),
                      key=lambda s: s.lower())

    def _show_missing_fonts(self):
        """Setup-tab 'Missing fonts' report: one window that switches between a
        menu (favourite / SFX / all) and the result list, with a Back button and
        a header showing how many fonts are installed vs. missing."""
        dlg = QDialog(self.widget())
        dlg.setWindowTitle(self._tr("missing_title"))
        dlg.resize(380, 440)
        outer = QVBoxLayout(dlg)
        stack = QStackedWidget()
        outer.addWidget(stack)

        menu = QWidget()
        mlay = QVBoxLayout(menu)
        intro = QLabel(self._tr("missing_intro"))
        intro.setWordWrap(True)
        mlay.addWidget(intro)
        b_fav = QPushButton(self._tr("missing_fav"))
        b_sfx = QPushButton(self._tr("missing_sfx"))
        b_all = QPushButton(self._tr("missing_all"))
        for b in (b_fav, b_sfx, b_all):
            b.setMinimumHeight(34)
            mlay.addWidget(b)
        mlay.addStretch(1)
        stack.addWidget(menu)

        page = QWidget()
        play = QVBoxLayout(page)
        head = QLabel()
        head.setWordWrap(True)
        play.addWidget(head)
        lst = QListWidget()
        play.addWidget(lst, 1)
        back = QPushButton(self._tr("missing_back"))
        play.addWidget(back)
        stack.addWidget(page)

        def _add(text, family):
            it = QListWidgetItem(text)
            ff = QFont(family)
            ff.setPixelSize(14)
            it.setFont(ff)
            lst.addItem(it)

        def _show(title, fonts):
            ref = self._dedup_ci(fonts)
            _, renamed, missing = self._font_index().report(ref)
            head.setText(self._tr("missing_head").format(
                title=title, have=len(self._installed_families()),
                ref=len(ref), missing=len(missing)))
            lst.clear()
            # Names that only differ in spelling are not missing. Listing them
            # first, rendered in the face they actually resolve to, turns the
            # report into something actionable: these are the entries whose
            # spelling the user may want to correct, and the preview proves the
            # match is the right face. The arrow needs no translation.
            for wanted, m in sorted(renamed, key=lambda p: p[0].lower()):
                _add("%s  →  %s" % (wanted, m.family), m.family)
            if missing:
                for f in missing:
                    _add(f, f)
            elif not renamed:
                lst.addItem(self._tr("missing_none_line"))
            stack.setCurrentWidget(page)

        b_fav.clicked.connect(
            lambda: _show(self._tr("missing_fav"), self._favorite_fonts()))
        b_sfx.clicked.connect(
            lambda: _show(self._tr("missing_sfx"), self._sfx_fonts()))
        b_all.clicked.connect(
            lambda: _show(self._tr("missing_all"), self._all_referenced_fonts()))
        back.clicked.connect(lambda: stack.setCurrentWidget(menu))
        dlg.exec()

    def _font_context_menu(self, pos):
        """Right-click menu on the font picker: star the font under the cursor,
        or add it directly to one of the existing categories."""
        lst = self.font_picker.list
        it = lst.itemAt(pos)
        fam = (it.data(Qt.ItemDataRole.UserRole) if it is not None
               else self.font_picker.currentFamily())
        if not fam:
            return
        panel = getattr(self, "fonts_panel", None)
        menu = QMenu(lst)
        act_fav = menu.addAction(self._tr("fav_star_current"))
        cat_actions = {}
        if panel is not None:
            cats = panel.category_names()
            if cats:
                menu.addSeparator()
                for c in cats:
                    cat_actions[menu.addAction("→ " + c)] = c
        chosen = menu.exec(lst.mapToGlobal(pos))
        if chosen is None or panel is None:
            return
        if chosen is act_fav:
            self._star_font(fam)
        elif chosen in cat_actions:
            self._star_font(fam, cat_actions[chosen])

    def _install_fonts_and_refresh(self, paths):
        """Install bundled fonts (per-user, Windows) and refresh the picker so
        they show up right away."""
        from . import fontfiles as _FF
        res = _FF.install_fonts(paths)
        try:
            self.font_picker.reloadFamilies()
        except Exception:                               # noqa: BLE001
            pass
        return res

    def _load_font_favorites(self):
        try:
            return Krita.instance().readSetting("typer_kr", "fontFavorites", "")
        except Exception:
            return ""

    def _save_font_favorites(self, text):
        try:
            Krita.instance().writeSetting("typer_kr", "fontFavorites", text)
        except Exception:
            pass

    def _load_auto_char(self):
        try:
            return Krita.instance().readSetting(
                "typer_kr", "autoChar", "true") != "false"
        except Exception:
            return True

    def _on_auto_char_toggle(self, checked):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "autoChar", "true" if checked else "false")
        except Exception:
            pass
        if checked:
            self._show_current()      # auf die aktuelle Zeile sofort anwenden

    def _load_auto_manga(self):
        try:
            return Krita.instance().readSetting(
                "typer_kr", "autoManga", "true") != "false"
        except Exception:
            return True

    def _load_replace_existing(self):
        try:
            return Krita.instance().readSetting(
                "typer_kr", "replaceExisting", "true") != "false"
        except Exception:
            return True

    def _on_replace_toggle(self, checked):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "replaceExisting", "true" if checked else "false")
        except Exception:
            pass

    # ---- SFX: what happens where two letters overlap ----------------------

    def _load_sfx_merge(self):
        """True = a new SFX starts with its outlines merged.

        Where two letters overlap, the nearer one's outline is drawn over
        the one behind by default - the cut-apart look American comics
        use. Merged draws every outline first and every fill after, so
        the group becomes one shape with one outline round it. Which of
        the two somebody wants is a habit; the Giongo tab's own dropdown
        still decides it per word.
        """
        try:
            return Krita.instance().readSetting(
                "typer_kr", "giongoOutlineMerged", "false") == "true"
        except Exception:                               # noqa: BLE001
            return False

    def _on_sfx_merge_toggle(self, checked):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "giongoOutlineMerged",
                "true" if checked else "false")
        except Exception:                               # noqa: BLE001
            pass
        panel = getattr(self, "giongo_panel", None)
        if panel is not None:               # show it, don't just promise it
            panel.use_merged_outlines(bool(checked))

    # ---- preset mode: with a character level, or one flat list per manga ----

    def _load_by_char(self):
        try:
            return Krita.instance().readSetting(
                "typer_kr", "presetsByCharacter", "true") != "false"
        except Exception:
            return True

    def _by_char(self):
        """True = Manga -> Character -> preset (default); False = simple mode
        (Manga -> preset, character level hidden)."""
        chk = getattr(self, "by_char_chk", None)
        return True if chk is None else chk.isChecked()

    def _on_by_char_toggle(self, checked):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "presetsByCharacter", "true" if checked else "false")
        except Exception:
            pass
        self._apply_preset_mode()

    def _apply_preset_mode(self):
        """Show/hide the character level and rebuild the preset dropdown for
        the active mode. Simple mode is only a view – the stored 3-level
        preset data is never migrated or renamed."""
        by_char = self._by_char()
        for w in (self.lbl_char, self.char_combo, self.char_new_btn,
                  self.char_del_btn):
            w.setVisible(by_char)
        self.auto_char_chk.setVisible(by_char)
        self._refresh_presets_combo()

    # ---- main characters (the ones pinned to the top of the dropdowns) ----
    def _load_main_chars(self):
        """{manga: [character, …]} — who is a main character, per manga."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "mainChars", "")
            data = json.loads(raw) if raw else {}
        except Exception:
            return {}
        if not isinstance(data, dict):
            return {}
        out = {}
        for manga, names in data.items():
            if isinstance(names, list):
                out[str(manga)] = [str(n) for n in names if str(n).strip()]
        return out

    def _save_main_chars(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "mainChars", json.dumps(self._main_chars_map))
        except Exception:
            pass

    def _main_chars(self, manga=None):
        """The main characters of a manga (the current one by default)."""
        return list(self._main_chars_map.get(manga or self._group, []))

    def _is_main_char(self, char, manga=None):
        low = (char or "").strip().lower()
        return any(c.lower() == low for c in self._main_chars(manga))

    def _toggle_main_char(self, char, manga=None):
        """Star/unstar a character. Returns True when it is a main character
        afterwards."""
        char = (char or "").strip()
        if not char:
            return False
        manga = manga or self._group
        names = [c for c in self._main_chars_map.get(manga, [])]
        low = char.lower()
        hit = [c for c in names if c.lower() == low]
        if hit:
            names = [c for c in names if c.lower() != low]
            now_main = False
        else:
            names.append(char)
            now_main = True
        if names:
            self._main_chars_map[manga] = names
        else:
            self._main_chars_map.pop(manga, None)
        self._save_main_chars()
        return now_main

    def _forget_main_char(self, char, manga=None):
        """Drop a character from the main list (used when it is deleted)."""
        manga = manga or self._group
        names = self._main_chars_map.get(manga)
        if not names:
            return
        low = (char or "").strip().lower()
        rest = [c for c in names if c.lower() != low]
        if rest:
            self._main_chars_map[manga] = rest
        else:
            self._main_chars_map.pop(manga, None)
        self._save_main_chars()

    def on_main_chars(self):
        """Setup button: pick each manga's main characters."""
        dlg = MainCharsDialog(self.widget(), self._tr, self._groups,
                              self._main_chars_map, self._group)
        if dlg.exec():
            self._main_chars_map = dlg.result_map()
            self._save_main_chars()
            self._refresh_chars_combo(select=self._char)
            self._refresh_presets_combo()
            self._set_status(self._tr("st_mainchar_saved").format(
                n=len(self._main_chars()), manga=self._group))

    def _char_context_menu(self, pos):
        """Right-click the character dropdown: star/unstar without leaving the
        page you are working on."""
        ch = self.char_combo.currentData()
        if not ch:
            return
        menu = QMenu(self.char_combo)
        is_main = self._is_main_char(ch)
        act = menu.addAction(self._tr(
            "mainchar_ctx_remove" if is_main else "mainchar_ctx_add"))
        menu.addSeparator()
        act_manage = menu.addAction(self._tr("mainchar_btn"))
        chosen = menu.exec(self.char_combo.mapToGlobal(pos))
        if chosen is act:
            now = self._toggle_main_char(ch)
            self._refresh_chars_combo(select=ch)
            self._refresh_presets_combo()
            self._set_status(self._tr(
                "st_mainchar_on" if now else "st_mainchar_off").format(name=ch))
        elif chosen is act_manage:
            self.on_main_chars()

    def _preset_ref(self, data):
        """(owning character, preset name) for a preset-combo item's data.
        Character mode stores just the name (owner = current character);
        simple mode stores the (character, name) tuple. ('', '') for none."""
        if isinstance(data, (tuple, list)) and len(data) == 2:
            return str(data[0]), str(data[1])
        if data:
            return self._char, str(data)
        return "", ""

    def _bucket_char(self):
        """Character that receives newly saved presets in simple mode: the
        localized default character if the manga has one, else its first
        character (created on demand by _ensure_levels)."""
        self._ensure_levels()
        chars = self._groups[self._group]
        cd = self._tr("char_default")
        if cd in chars:
            return cd
        return sorted(chars.keys(), key=lambda s: s.lower())[0]

    def _on_auto_manga_toggle(self, checked):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "autoManga", "true" if checked else "false")
        except Exception:
            pass

    def _maybe_auto_manga(self, text, filename=""):
        """If 'auto manga' is on, detect which saved manga this script belongs
        to (file name / header / first lines) and switch to it. Does nothing
        when the feature is off or no manga matches."""
        chk = getattr(self, "auto_manga_chk", None)
        if chk is None or not chk.isChecked():
            return
        match = LP.detect_manga(list(self._groups.keys()), text, filename)
        if not match or match == self._group:
            return
        self._group = match
        self._char = ""
        self._refresh_groups_combo(select=match)
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._apply_default_preset()      # default style for the new character
        self._save_last_manga()
        self._set_status(self._tr("st_auto_manga").format(name=match))

    def _maybe_auto_character(self, text):
        """If 'auto character' is on and the line starts with a speaker name
        ('Name: …') that matches a character in the current manga, switch to
        that character (and apply its default style preset). Returns the text
        without the speaker prefix so the bubble stays clean; otherwise the
        text unchanged."""
        if not self._by_char():
            return text        # simple mode: characters are not in the workflow
        chk = getattr(self, "auto_char_chk", None)
        if chk is None or not chk.isChecked():
            return text
        name, rest = LP.split_speaker(text)
        if not name:
            return text
        match = None
        for ch in self._cur_chars():
            if ch.lower() == name.lower():
                match = ch
                break
        if not match:
            return text
        if match != self._char:
            self._char = match
            self._refresh_chars_combo(select=match)
            self._apply_default_preset()
            self._set_status(self._tr("st_auto_char").format(name=match))
        return rest

    # ---- preset usage learning (per manga/character) ----
    def _load_preset_usage(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "presetUsage", "")
            data = json.loads(raw) if raw else {}
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_preset_usage(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "presetUsage", json.dumps(self._preset_usage))
        except Exception:
            pass

    def _record_preset_usage(self, manga, char, preset, n=1):
        """Count that `preset` was used for (manga, char) so the default-preset
        picker can learn the most-used style over time.

        `n` can be negative to take a count back: a sequence binding applies
        the shorter style on its way to the longer one, and that was never the
        style the user asked for.
        """
        if not (manga and char and preset):
            return
        by_manga = self._preset_usage.setdefault(manga, {})
        by_char = by_manga.setdefault(char, {})
        by_char[preset] = max(0, int(by_char.get(preset, 0)) + n)
        self._save_preset_usage()

    def _apply_default_preset(self):
        """Auto-select the current character's default preset (normal/talking,
        else most-used, else first non-none). Does nothing if the character has
        no real preset. In simple mode the default is picked from ALL presets
        of the manga (usage counts merged across characters)."""
        if not self._by_char():
            entries = LP.flatten_presets(self._cur_chars())
            usage_by_char = self._preset_usage.get(self._group, {})
            usage = {}
            for _label, ch, name in entries:
                n = int(usage_by_char.get(ch, {}).get(name, 0))
                if n:
                    usage[name] = usage.get(name, 0) + n
            name = LP.default_preset_for([e[2] for e in entries], usage)
            for _label, ch, nm in entries:
                if name and nm == name:
                    self._apply_preset(self._cur_chars()[ch][nm])
                    self._refresh_presets_combo(select=(ch, nm))
                    return
            self._refresh_presets_combo()
            return
        presets = self._cur_presets()
        usage = self._preset_usage.get(self._group, {}).get(self._char, {})
        name = LP.default_preset_for(list(presets.keys()), usage)
        if name and name in presets:
            self._apply_preset(presets[name])
            self._refresh_presets_combo(select=name)
        else:
            self._refresh_presets_combo()

    def _on_lang_change(self):
        self._lang = self.lang_combo.currentData() or "en"
        self._save_lang()
        self._retranslate()
        self._refresh_view()

    def _retranslate(self):
        t = self._tr
        self.setWindowTitle(t("title"))
        self._retranslate_tabs()
        self.lang_label.setText(t("language"))
        self.setup_general_toggle.setText("⚙ " + t("setup_h_general"))
        self.keys_toggle.setText("⌨ " + t("panel_keys"))
        self.trash_toggle.setText("🗑 " + t("panel_preset_trash"))
        self.trash_hint.setText(t("trash_hint") % PS.MAX)
        self.trash_empty.setText(t("trash_empty"))
        self.trash_restore_btn.setText(t("trash_restore"))
        self.trash_clear_btn.setText(t("trash_clear"))
        self._refresh_trash()
        self.keys_reset_btn.setText(t("keys_reset_btn"))
        self.keys_search.setPlaceholderText(t("keys_search_ph"))
        self.credits_toggle.setText("❤ " + t("panel_credits"))
        self.setup_fonts_toggle.setText("🅰 " + t("setup_h_fonts"))
        self.setup_google_toggle.setText("🔑 " + t("setup_h_google"))
        self.view_toggle.setText(t("view_toggle"))
        self.view_hint.setText(t("view_hint"))
        self.v_preview_chk.setText(t("view_preview"))
        self.v_editor_chk.setText(t("view_editor"))
        self.v_table_chk.setText(t("view_table"))
        self.v_fonts_chk.setText(t("view_fonts"))
        self.v_bubblr_chk.setText(t("view_bubblr"))
        self.v_bmap_chk.setText(t("view_bmap"))
        self.view_reset_btn.setText(t("view_reset"))
        self.load_btn.setText(t("load_btn"))
        self.lbl_script.setText(t("script_label"))
        self.new_script_btn.setText(t("new_script_btn"))
        self.new_script_btn.setToolTip(t("new_script_tip"))
        self._refresh_hand_note()
        self.editor.setPlaceholderText(t("editor_ph"))
        self.skip_empty.setText(t("skip_empty"))
        self.analyze_btn.setText(t("analyze_btn"))
        self.add_line_btn.setText(t("add_line_btn"))
        self.save_script_btn.setText(t("save_script_btn"))
        if hasattr(self, "fav_add_btn"):
            self.fav_add_btn.setText(t("fav_star_current"))
            self.fav_add_btn.setToolTip(t("fav_star_current_tip"))
        self.lbl_align.setText(t("align_label"))
        self.table.setHorizontalHeaderLabels([t("col_source"), t("col_translation")])
        self.prev_btn.setText(t("prev"))
        self.next_btn.setText(t("next"))
        self.bubble_prev_btn.setToolTip(t("bubble_prev_tip"))
        self.bubble_next_btn.setToolTip(t("bubble_next_tip"))
        self.reset_btn.setText(t("reset_btn"))
        self.lbl_page.setText(t("page_jump"))
        self.active_edit.setPlaceholderText(t("active_ph"))
        self.lbl_preview.setText(t("preview_label"))
        if hasattr(self, "preview_refresh_btn"):
            self.preview_refresh_btn.setToolTip(t("preview_refresh_tip"))
        self._update_text_preview()
        self.lbl_font.setText(t("font"))
        self.font_picker.set_search_placeholder(t("font_search_ph"))
        self.lbl_text_type.setText(t("text_type_label"))
        self.tt_fonts_btn.setText(t("ttf_open"))
        if hasattr(self, "fav_missing_btn"):
            self.fav_missing_btn.setText(t("missing_btn"))
        self.tt_fonts_hint.setText(t("ttf_hint"))
        self.lbl_g_client.setText(t("g_client_label"))
        self.g_client_edit.setPlaceholderText(t("g_client_ph"))
        self.g_sign_in_btn.setText(t("g_sign_in"))
        self.g_sign_out_btn.setText(t("g_sign_out"))
        self.g_hint.setText(t("g_hint"))
        self.lbl_g_image.setText(t("g_image_label"))
        self.g_image_edit.setPlaceholderText(t("g_image_ph"))
        self.g_image_btn.setText(t("g_image_btn"))
        self._refresh_g_status()
        self.text_type_apply_btn.setText(t("tt_apply"))
        self.text_type_combo.setItemText(0, t("tt_none"))
        for _i, _tid in enumerate(TT.ids()):
            self.text_type_combo.setItemText(_i + 1, self._tt_label(_tid))
        self._on_text_type_changed()
        for _i, _sid in enumerate(BAL.SHAPE_ORDER):
            self.balloon_combo.setItemText(_i, t("balloon_" + _sid))
        self.balloon_tail_chk.setText(t("balloon_tail"))
        self.balloon_tail_chk.setToolTip(t("balloon_tail_tip"))
        self.balloon_btn.setText(t("balloon_insert"))
        self.balloon_btn.setToolTip(t("balloon_insert_tip"))
        self._on_balloon_changed()
        self.lbl_style.setText(t("style"))
        self.bold_chk.setText(t("bold"))
        self.italic_chk.setText(t("italic"))
        self.underline_chk.setText(t("underline"))
        self.liga_chk.setText(t("ligatures"))
        self.liga_chk.setToolTip(t("ligatures_tip"))
        self.lbl_alignment.setText(t("align"))
        self.align_combo.setItemText(0, t("align_left"))
        self.align_combo.setItemText(1, t("align_center"))
        self.align_combo.setItemText(2, t("align_right"))
        self.lbl_valign.setText(t("valign_label"))
        self.valign_combo.setItemText(0, t("valign_top"))
        self.valign_combo.setItemText(1, t("valign_middle"))
        self.valign_combo.setItemText(2, t("valign_bottom"))
        self.case_label.setText(t("case_label"))
        self.case_combo.setItemText(0, t("case_none"))
        self.case_combo.setItemText(1, t("case_upper"))
        self.case_combo.setItemText(2, t("case_lower"))
        self.bold_sel_btn.setText(t("bold_sel"))
        self.bold_sel_btn.setToolTip(t("bold_sel_tip"))
        self.tidy_chk.setText(t("tidy"))
        self.comic_chk.setText(t("comic"))
        self.comic_chk.setToolTip(t("comic_tip"))
        self.crossbar_chk.setText(t("crossbar"))
        self.crossbar_chk.setToolTip(t("crossbar_tip"))
        self.tidy_chk.setToolTip(t("tidy_tip"))
        self.round_chk.setText(t("round"))
        self.round_chk.setToolTip(t("round_tip"))
        self.vertical_chk.setText(t("vertical"))
        self.vertical_chk.setToolTip(t("vertical_tip"))
        self.shadow_chk.setText(t("shadow"))
        self.shadow_chk.setToolTip(t("shadow_tip"))
        self.shadow_color_btn.setText(t("shadow_color_btn"))
        self.lbl_shadow_off.setText(t("shadow_off"))
        self.lbl_preset.setText(t("style_label"))
        self.lbl_group.setText(t("group"))
        self.group_new_btn.setText(t("group_new"))
        self.group_del_btn.setText(t("group_del"))
        self.lbl_char.setText(t("char"))
        self.char_new_btn.setText(t("char_new"))
        self.char_del_btn.setText(t("char_del"))
        self.auto_char_chk.setText(t("auto_char"))
        self.auto_char_chk.setToolTip(t("auto_char_tip"))
        self.auto_manga_chk.setText(t("auto_manga"))
        self.auto_manga_chk.setToolTip(t("auto_manga_tip"))
        self.lbl_preset_key.setText(t("preset_key"))
        self.preset_key_edit.setToolTip(t("preset_key_tip"))
        self.preset_key_edit.setPlaceholderText(t("preset_key_ph"))
        self.preset_key_clear_btn.setToolTip(t("preset_key_clear_tip"))
        self.preset_menu_btn.setToolTip(t("preset_actions"))
        self.preset_save_act.setText(t("preset_save"))
        self.preset_del_act.setText(t("preset_del"))
        self.preset_import_act.setText(t("preset_import"))
        self.preset_import_excel_act.setText(t("preset_import_excel"))
        self.preset_export_act.setText(t("preset_export"))
        # relabel the first combo entry (no preset)
        if self.preset_combo.count() > 0:
            self.preset_combo.blockSignals(True)
            self.preset_combo.setItemText(0, t("preset_none"))
            self.preset_combo.blockSignals(False)
        self.size_label.setText(
            t("size_max") if self.auto_chk.isChecked() else t("size_fixed"))
        self.size_spin.setToolTip(t("size_tip"))
        self.color_btn.setText(t("color_btn"))
        self.lbl_pad.setText(t("padding"))
        self.pad_spin.setToolTip(t("padding_tip"))
        self.lbl_pad_v.setText(t("padding_v"))
        self.pad_v_spin.setToolTip(t("padding_v_tip"))
        self.lbl_spacing.setText(t("spacing"))
        self.outline_chk.setText(t("outline"))
        self.outline_chk.setToolTip(t("outline_tip"))
        self.outline_color_btn.setText(t("outline_color_btn"))
        self.lbl_outline_width.setText(t("outline_width"))
        self.outline2_color_btn.setText(t("outline2_color_btn"))
        self.lbl_outline2_width.setText(t("outline2_width"))
        self.outline_more_btn.setText(t("outline_more"))
        self.outline_dlg.setWindowTitle(t("outline"))
        self.lbl_outline_pattern.setText(t("outline_pattern_label"))
        self.outline_pattern_krita_btn.setText(t("outline_pattern_krita"))
        self.outline_pattern_gen_btn.setText(t("pattern_generate"))
        self.outline_pattern_saved_btn.setText(t("pattern_saved"))
        self.lbl_outline_pattern_target.setText(t("outline_pattern_target_label"))
        for _i, _k in enumerate(("outline_pattern_t1", "outline_pattern_t2",
                                 "outline_pattern_tboth")):
            self.outline_pattern_target_combo.setItemText(_i, t(_k))
        self._update_outline_pattern_btn()
        self.fill_pattern_hint.setText(t("fill_pattern_hint"))
        self.fill_pattern_krita_btn.setText(t("outline_pattern_krita"))
        self.fill_pattern_gen_btn.setText(t("pattern_generate"))
        self.fill_pattern_saved_btn.setText(t("pattern_saved"))
        self.fill_sel_btn.setText(t("fill_apply_sel"))
        self._update_fill_pattern_btn()
        self.style_soft_chk.setText(t("style_soft"))
        self.style_soft_pattern_chk.setText(t("style_soft_pattern"))
        self.lbl_style_soft_w.setText(t("style_soft_w"))
        self.lbl_style_soft_blur.setText(t("style_soft_blur"))
        self.outline_close_btn.setText(t("close"))
        self.shadow_more_btn.setText(t("shadow_more"))
        self.shadow_dlg.setWindowTitle(t("shadow"))
        self.shadow_close_btn.setText(t("close"))
        self.auto_chk.setText(t("auto"))
        self.auto_chk.setToolTip(t("auto_tip"))
        self.hyph_chk.setText(t("hyphenate"))
        self.hyph_chk.setToolTip(t("hyphenate_tip"))
        self.lbl_hyph_lang.setText(t("hyph_lang"))
        for i in range(self.hyph_lang_combo.count()):
            code = self.hyph_lang_combo.itemData(i)
            self.hyph_lang_combo.setItemText(
                i, t("hyph_auto" if code == "auto" else "hyph_" + str(code)))
        self.insert_btn.setText(t("insert_btn"))
        self.replace_chk.setText(t("replace_existing"))
        self.replace_chk.setToolTip(t("replace_existing_tip"))
        self.update_chk.setText(t("update_chk"))
        self.update_chk.setToolTip(t("update_chk_tip"))
        self.whatsnew_chk.setText(t("whatsnew_chk"))
        self.whatsnew_chk.setToolTip(t("whatsnew_chk_tip"))
        self.batch_auto_chk.setText(t("batch_auto_chk"))
        self.batch_auto_chk.setToolTip(t("batch_auto_tip"))
        self.sfx_merge_chk.setText(t("sfx_merge_chk"))
        self.sfx_merge_chk.setToolTip(t("sfx_merge_chk_tip"))
        self.by_char_chk.setText(t("presets_by_char"))
        self.main_chars_btn.setText(t("mainchar_btn"))
        self.main_chars_hint.setText(t("mainchar_hint"))
        self.by_char_chk.setToolTip(t("presets_by_char_tip"))
        self.ai_hint.setText(t("ai_hint"))
        self.ai_dir_btn.setText(t("ai_dir_btn"))
        self.ai_models_btn.setText(t("bp_models"))
        self.ai_backend_lbl.setText(t("bp_backend"))
        self.ai_backend_combo.setItemText(0, t("bp_backend_heur"))
        self.ai_backend_combo.setItemText(1, t("bp_backend_ai"))
        self.ai_model_lbl.setText(t("bp_model"))
        for _i, _k in enumerate(("bp_model_auto", "bp_model_baseline",
                                 "bp_model_finetuned", "bp_model_kitsumed",
                                 "bp_model_hybrid")):
            self.ai_model_combo.setItemText(_i, t(_k))
        self.ai_model_combo.setToolTip(t("bp_model_tip"))
        self.ai_conf_lbl.setText(t("bp_conf"))
        self.ai_conf_spin.setToolTip(t("bp_conf_tip"))
        self.ai_sfxconf_lbl.setText(t("bp_sfxconf"))
        self.ai_sfxconf_spin.setToolTip(t("bp_conf_tip"))
        self.ai_tile_chk.setText(t("bp_tile"))
        self.ai_tile_chk.setToolTip(t("bp_tile_tip"))
        self.setup_ai_toggle.setText(t("panel_ai_setup"))
        self._sync_ai_widgets()
        self._refresh_ai_status()
        self._retranslate_panels()
        self.exp_toggle.setText("⚗ " + t("exp_section"))
        self.enable_bubblr_chk.setText(t("enable_bubblr"))
        self.enable_multipage_chk.setText(t("enable_multipage"))
        self.enable_multipage_chk.setToolTip(t("enable_multipage_tip"))
        self.enable_batch_chk.setText(t("enable_batch"))
        self.enable_batch_chk.setToolTip(t("enable_batch_tip"))
        self.enable_shapr_chk.setText(t("enable_shapr"))
        self.enable_sfx_chk.setText(t("enable_sfx"))
        self.enable_fonts_chk.setText(t("enable_fonts"))
        self.enable_swap_chk.setText(t("enable_swap"))
        if hasattr(self, "wordcolor_btn"):
            self._build_wordcolor_menu()
        self.enable_swap_chk.setToolTip(t("enable_swap_tip"))
        _swp = getattr(self, "swap_panel", None)
        if _swp is not None:
            _swp.retranslate()
        self.enable_giongo_chk.setText(t("enable_giongo"))
        self.enable_giongo_chk.setToolTip(t("enable_giongo_tip"))
        _gip = getattr(self, "giongo_panel", None)
        if _gip is not None:
            _gip.retranslate()
        self.enable_balloon_chk.setText(t("enable_balloon"))
        self.enable_patterns_chk.setText(t("enable_patterns"))
        self.enable_texttypes_chk.setText(t("enable_texttypes"))
        self.enable_balloon_chk.setToolTip(t("enable_balloon_tip"))
        self.customize_chk.setText(t("customize_layout"))
        self.customize_hint.setText(t("customize_hint"))
        self.layout_reset_btn.setText(t("layout_reset"))
        # BubblR tab
        self.bp_backend_combo.setItemText(0, t("bp_backend_heur"))
        self.bp_backend_combo.setItemText(1, t("bp_backend_ai"))
        self.bp_backend_combo.setToolTip(t("bp_backend_tip"))
        self.bp_detect_btn.setText(t("bp_detect"))
        self.bp_add_sel_btn.setText(t("bp_add_sel"))
        self.bp_add_sel_btn.setToolTip(t("bp_add_sel_tip"))
        self.bp_reset_btn.setText(t("bp_reset"))
        self.bp_order_btn.setText(t("bp_order"))
        self.bp_order_btn.setToolTip(t("bp_order_tip"))
        self.bp_sfxmark_btn.setText(t("bp_sfxmark"))
        self.bp_sfxmark_btn.setToolTip(t("bp_sfxmark_tip"))
        self.bp_shape_btn.setText(t("bp_shapemark"))
        self.bp_shape_btn.setToolTip(t("bp_shapemark_tip"))
        self.bp_edit_btn.setText(t("bp_edit"))
        self.bp_edit_btn.setToolTip(t("bp_edit_tip"))
        self.bp_panelorder_btn.setText(t("bp_panelorder"))
        self.bp_panelorder_btn.setToolTip(t("bp_panelorder_tip"))
        self.bp_save_btn.setText(t("bp_save_boxes"))
        self.bp_save_btn.setToolTip(t("bp_save_boxes_tip"))
        self.bp_load_btn.setText(t("bp_load_boxes"))
        self.bp_load_btn.setToolTip(t("bp_load_boxes_tip"))
        self.bp_model_lbl.setText(t("bp_model"))
        self.bp_model_combo.setItemText(0, t("bp_model_auto"))
        self.bp_model_combo.setItemText(1, t("bp_model_baseline"))
        self.bp_model_combo.setItemText(2, t("bp_model_finetuned"))
        self.bp_model_combo.setItemText(3, t("bp_model_kitsumed"))
        self.bp_model_combo.setItemText(4, t("bp_model_hybrid"))
        self.bp_model_combo.setToolTip(t("bp_model_tip"))
        self.bp_models_btn.setText(t("bp_models"))
        self.bp_models_btn.setToolTip(t("bp_models_tip"))
        self.bp_conf_lbl.setText(t("bp_conf"))
        self.bp_conf_spin.setToolTip(t("bp_conf_tip"))
        self.bp_sfxconf_lbl.setText(t("bp_sfxconf"))
        self.bp_sfxconf_spin.setToolTip(t("bp_conf_tip"))
        self.bp_reset_btn.setToolTip(t("bp_reset_tip"))
        self.bp_text_chk.setText(t("bp_chk_text"))
        self.bp_text_chk.setToolTip(t("bp_chk_text_tip"))
        self.bp_sfx_chk.setText(t("bp_chk_sfx"))
        self.bp_sfx_chk.setToolTip(t("bp_chk_sfx_tip"))
        self.bp_rtl_chk.setText(t("bp_rtl"))
        self.bp_rtl_chk.setToolTip(t("bp_rtl_tip"))
        self.bp_tile_chk.setText(t("bp_tile"))
        self.bp_cull_btn.setText(t("bp_cull"))
        self.bp_cull_btn.setToolTip(t("bp_cull_tip"))
        self.bp_cull_spin.setToolTip(t("bp_cull_tip"))
        self.bp_panels_chk.setText(t("bp_panel_auto"))
        self.bp_panels_chk.setToolTip(t("bp_panel_auto_tip"))
        self.bp_tile_chk.setToolTip(t("bp_tile_tip"))
        self.bp_overlay.setToolTip(t("bp_overlay_tip"))
        self.bp_hint_lbl.setText(t("bp_hint"))
        self.bp_selfollow_chk.setText(t("bp_selfollow"))
        self.bp_selfollow_chk.setToolTip(t("bp_selfollow_tip"))
        self.bp_sfx_db_btn.setText(t("bp_sfx_db"))
        self.bp_sfx_db_btn.setToolTip(t("bp_sfx_db_tip"))
        self.bp_export_btn.setText(t("bp_export"))
        self.bp_export_btn.setToolTip(t("bp_export_tip"))
        # Batch tab: its own marking tools
        for name, key in (("batch_add_sel_btn", "batch_add_sel"),
                          ("batch_edit_btn", "batch_edit"),
                          ("batch_shape_btn", "batch_shape"),
                          ("batch_sfxmark_btn", "batch_sfxmark"),
                          ("batch_order_btn", "batch_order"),
                          ("batch_detect_btn", "batch_detect"),
                          ("batch_clear_btn", "batch_clear"),
                          ("batch_page_btn", "batch_page")):
            w = getattr(self, name, None)
            if w is not None:
                w.setText(t(key))
                w.setToolTip(t(key + "_tip"))
        self.batch_mark_hint.setText(t("batch_mark_hint"))
        self.batch_overlay.setToolTip(t("bp_overlay_tip"))
        # batch panel
        for name, key in (("bp_batch_assign_btn", "bp_batch_assign"),
                          ("bp_batch_gap_btn", "bp_batch_gap"),
                          ("bp_batch_ungap_btn", "bp_batch_ungap"),
                          ("bp_batch_clear_btn", "bp_batch_clear"),
                          ("bp_batch_page_chk", "bp_batch_page"),
                          ("bp_batch_style_chk", "bp_batch_style"),
                          ("bp_batch_all_btn", "bp_batch_all"),
                          ("bp_batch_take_btn", "bp_batch_take"),
                          ("bp_batch_pick_btn", "bp_batch_pick"),
                          ("bp_batch_stamp_btn", "bp_assign"),
                          ("bp_batch_unstamp_btn", "bp_unassign"),
                          ("bp_batch_start_btn", "bp_batch_start"),
                          ("bp_batch_stop_btn", "bp_batch_stop"),
                          ("bp_batch_review_chk", "bp_batch_review"),
                          ("bp_batch_undo_btn", "bp_batch_undo"),
                          ("bp_lines_all_btn", "bp_lines_all"),
                          ("bp_lines_none_btn", "bp_lines_none"),
                          ("bp_lines_open_btn", "bp_lines_open"),
                          ("bp_line_add_btn", "bp_line_add")):
            w = getattr(self, name, None)
            if w is not None:
                w.setText(t(key))
                w.setToolTip(t(key + "_tip"))
        self._refresh_keys_table()
        self._refresh_credits_table()
        self.bp_lines_hint.setText(t("bp_lines_hint"))
        self.bp_script_lbl.setText(t("bp_script"))
        self.bp_script_combo.setToolTip(t("bp_script_tip"))
        self.bp_line_lbl.setText(t("bp_line_lbl"))
        self.bp_line_edit.setPlaceholderText(t("bp_line_ph"))
        self.bp_batch_search.setPlaceholderText(t("bp_batch_search_ph"))
        self.bp_batch_table.setHorizontalHeaderLabels(
            [t("bp_batch_col_bubble"), t("bp_batch_col_line"),
             t("bp_batch_col_text"), t("bp_batch_col_font"),
             t("bp_batch_col_preset"), t("bp_batch_col_result")])
        self._bp_batch_refresh()      # shape/SFX labels are translated too
        # re-label the page combo / status in the new language
        self._refresh_pages_combo()

    # -- UI helpers --

    def _hline(self):
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    def _update_color_btn(self):
        self.color_btn.setStyleSheet(
            "QPushButton {{ background-color: {}; }}".format(self._color.name())
        )
        self._update_text_preview()

    def _update_outline_btn(self):
        self.outline_color_btn.setStyleSheet(
            "QPushButton {{ background-color: {}; }}".format(
                self._outline_color.name())
        )
        self._update_text_preview()

    def _update_outline2_btn(self):
        self.outline2_color_btn.setStyleSheet(
            "QPushButton {{ background-color: {}; }}".format(
                self._outline2_color.name())
        )
        self._update_text_preview()

    # -- pattern-filled + soft (blurred) outline ---------------------------
    def _update_style_soft_btn(self):
        self.style_soft_color_btn.setStyleSheet(
            "QPushButton {{ background-color: {}; }}".format(
                self._style_soft_color.name()))

    def on_pick_style_soft_color(self):
        prev = QColor(self._style_soft_color)

        def _apply(col):
            if col.isValid():
                self._style_soft_color = QColor(col)
                self._update_style_soft_btn()
                self._update_text_preview()

        dlg = QColorDialog(self._style_soft_color, self.widget())
        dlg.currentColorChanged.connect(_apply)
        if dlg.exec():
            _apply(dlg.selectedColor())
        else:
            _apply(prev)

    def _update_soft_enabled(self):
        """Soft-outline sub-controls follow the enable checkbox; the solid-colour
        button is disabled when the halo is set to use the pattern instead."""
        on = self.style_soft_chk.isChecked()
        for w in (self.style_soft_pattern_chk, self.style_soft_width_spin,
                  self.style_soft_blur_spin):
            w.setEnabled(on)
        self.style_soft_color_btn.setEnabled(
            on and not self.style_soft_pattern_chk.isChecked())

    def _update_outline_pattern_btn(self):
        """Show the chosen pattern's name on the button (or the 'choose' hint)."""
        name = ""
        if self._outline_pattern_path:
            name = os.path.basename(self._outline_pattern_path)
        elif self._outline_pattern_krita_name:
            name = self._outline_pattern_krita_name
        self.outline_pattern_btn.setText(name or self._tr("outline_pattern_pick"))

    def _krita_pattern_image(self, name):
        """QImage of a Krita-stored pattern resource, or None."""
        try:
            res = Krita.instance().resources("pattern")
            r = res.get(name) if res else None
            img = r.image() if r is not None else None
            if img is not None and not img.isNull():
                return img
        except Exception:                               # noqa: BLE001
            pass
        return None

    def _ensure_outline_pattern_img(self):
        """Lazily resolve + cache the outline pattern QImage (file OR Krita
        resource); None when nothing valid is chosen."""
        if (self._outline_pattern_img is not None
                and not self._outline_pattern_img.isNull()):
            return self._outline_pattern_img
        if self._outline_pattern_path and os.path.exists(self._outline_pattern_path):
            img = QImage(self._outline_pattern_path)
            if not img.isNull():
                self._outline_pattern_img = img
                return img
        if self._outline_pattern_krita_name:
            img = self._krita_pattern_image(self._outline_pattern_krita_name)
            if img is not None:
                self._outline_pattern_img = QImage(img)
                return self._outline_pattern_img
        return None

    def _pick_outline_pattern_file(self):
        path, _f = QFileDialog.getOpenFileName(
            self.widget(), self._tr("outline_pattern_pick"), "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            self._set_status(self._tr("outline_pattern_bad"), error=True)
            return
        img = self._offer_pattern_tile(img)
        self._outline_pattern_path = path
        self._outline_pattern_krita_name = ""
        self._outline_pattern_img = img
        self._update_outline_pattern_btn()
        self._update_text_preview()

    def _pick_outline_pattern_krita(self):
        nm, img = self._choose_krita_pattern()
        if not nm or img is None:
            return
        self._outline_pattern_krita_name = nm
        self._outline_pattern_path = ""
        self._outline_pattern_img = QImage(img)
        self._update_outline_pattern_btn()
        self._update_text_preview()

    def _clear_outline_pattern(self):
        self._outline_pattern_path = ""
        self._outline_pattern_krita_name = ""
        self._outline_pattern_img = None
        self._update_outline_pattern_btn()
        self._update_text_preview()

    def _outline_pattern_active(self):
        return self._ensure_outline_pattern_img() is not None

    # -- shared pattern helpers (used by both outline + text fill) ----------
    def _choose_krita_pattern(self):
        """Modal picker over Krita's stored patterns. Returns (name, QImage) or
        (None, None)."""
        try:
            res = Krita.instance().resources("pattern")
        except Exception:                               # noqa: BLE001
            res = None
        if not res:
            self._set_status(self._tr("outline_pattern_none"), error=True)
            return None, None
        dlg = QDialog(self.widget())
        dlg.setWindowTitle(self._tr("outline_pattern_krita"))
        lay = QVBoxLayout(dlg)
        lst = QListWidget()
        lst.setViewMode(QListWidget.ViewMode.IconMode)
        lst.setIconSize(QSize(64, 64))
        lst.setResizeMode(QListWidget.ResizeMode.Adjust)
        lst.setMovement(QListWidget.Movement.Static)
        lst.setMinimumSize(430, 340)
        for nm in sorted(res.keys(), key=lambda s: s.lower()):
            img = self._krita_pattern_image(nm)
            if img is None:
                continue
            it = QListWidgetItem(nm[:22])
            it.setData(Qt.ItemDataRole.UserRole, nm)
            it.setToolTip(nm)
            it.setIcon(QIcon(QPixmap.fromImage(img).scaled(
                64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            lst.addItem(it)
        if lst.count() == 0:
            self._set_status(self._tr("outline_pattern_none"), error=True)
            return None, None
        lst.itemDoubleClicked.connect(lambda _i: dlg.accept())
        lay.addWidget(lst)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None, None
        it = lst.currentItem()
        if it is None:
            return None, None
        nm = it.data(Qt.ItemDataRole.UserRole)
        return nm, self._krita_pattern_image(nm)

    def _patterns_dir(self):
        """Stable folder for generated pattern PNGs (persisted by path)."""
        base = os.path.join(os.path.expanduser("~"), "TypeR-Patterns")
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:                               # noqa: BLE001
            base = tempfile.gettempdir()
        return base

    def _save_generated_pattern(self, img):
        """Write a generated tile to a PNG so it survives restarts; return the
        path (or '' on failure)."""
        try:
            path = os.path.join(self._patterns_dir(),
                                "pattern_%d.png" % int(time.time() * 1000))
            return path if img.save(path, "PNG") else ""
        except Exception:                               # noqa: BLE001
            return ""

    # -- saved-pattern library (make a pattern, keep it, reuse it) ----------
    def _load_pattern_library(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "patternLibrary", "")
            data = json.loads(raw) if raw else []
            return [e for e in data
                    if isinstance(e, dict) and e.get("path")]
        except Exception:                               # noqa: BLE001
            return []

    def _save_pattern_library(self, lib):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "patternLibrary", json.dumps(lib))
        except Exception:                               # noqa: BLE001
            pass

    def _save_pattern_to_library(self, img):
        """Prompt for a name and store the tile (as a PNG) in the reusable
        pattern library."""
        if img is None or img.isNull():
            return
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("patlib_title"), self._tr("patlib_name"))
        if not ok:
            return
        name = (name or "").strip() or self._tr("patlib_unnamed")
        if self._add_pattern_to_library(img, name):
            self._set_status(self._tr("patlib_saved").format(name=name))

    def _add_pattern_to_library(self, img, name):
        """Write the tile out and remember it. Returns its path, or ''.

        The path IS the pattern's identity everywhere else - the style
        saves it, the browser deletes by it - so it is what comes back.
        """
        if img is None or img.isNull():
            return ""
        path = self._save_generated_pattern(img)
        if not path:
            return ""
        lib = self._load_pattern_library()
        lib.append({"name": name, "path": path})
        self._save_pattern_library(lib)
        return path

    # -- where the fill chooser's pattern shelf gets its patterns ---------
    def _pattern_sources(self):
        """Plain callables, so the browser needs to know nothing about
        Krita - and can be built and clicked in a test without it."""
        return {
            "krita": self._krita_pattern_rows,
            "saved": self._saved_pattern_rows,
            "delete": self._forget_saved_pattern,
            "import": self._import_pattern_file,
            "selection": self._pattern_from_selection,
        }

    def _krita_pattern_rows(self):
        """Every pattern Krita has installed, as (name, image)."""
        try:
            res = Krita.instance().resources("pattern") or {}
        except Exception:                               # noqa: BLE001
            return []
        rows = []
        for nm in sorted(res.keys(), key=lambda s: s.lower()):
            img = self._krita_pattern_image(nm)
            if img is not None:
                rows.append((nm, QImage(img)))
        return rows

    def _saved_pattern_rows(self):
        """Your own, as (name, image, path). A library entry whose file
        has gone is skipped rather than shown as a blank tile."""
        rows = []
        for e in self._load_pattern_library():
            path = e.get("path") or ""
            img = QImage(path)
            if img.isNull():
                continue
            rows.append((e.get("name") or os.path.basename(path), img, path))
        return rows

    def _forget_saved_pattern(self, path):
        """Take it off the shelf. The PNG itself stays: a style saved
        last month may still be pointing at it."""
        self._save_pattern_library(
            [e for e in self._load_pattern_library() if e.get("path") != path])
        return True

    def _import_pattern_file(self):
        path, _f = QFileDialog.getOpenFileName(
            self.widget(), self._tr("patlib_import"), "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)")
        if not path:
            return None
        img = QImage(path)
        if img.isNull():
            self._set_status(self._tr("outline_pattern_bad"), error=True)
            return None
        name = os.path.splitext(os.path.basename(path))[0]
        key = self._add_pattern_to_library(img, name)
        if not key:
            return None
        self._set_status(self._tr("patlib_saved").format(name=name))
        return (name, img, key)

    def _pattern_from_selection(self):
        """Krita's own 'make a pattern out of what is selected', for our
        shelf: the canvas as it looks, cut to the selection's box.

        The box, not the shape - a pattern is a rectangle that repeats,
        and a tile with the outside of a lasso punched out of it would
        tile into a grid of holes.
        """
        doc = Krita.instance().activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return None
        sel = doc.selection()
        if sel is None or sel.width() <= 0 or sel.height() <= 0:
            self._set_status(self._tr("sel_none"), error=True)
            return None
        try:
            img = doc.projection(sel.x(), sel.y(), sel.width(), sel.height())
        except Exception:                               # noqa: BLE001
            img = None
        if img is None or img.isNull():
            self._set_status(self._tr("sel_none"), error=True)
            return None
        img = QImage(img)
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("patlib_title"), self._tr("patlib_name"),
            QLineEdit.EchoMode.Normal, self._tr("patlib_from_sel_name"))
        if not ok:
            return None
        name = (name or "").strip() or self._tr("patlib_unnamed")
        key = self._add_pattern_to_library(img, name)
        if not key:
            return None
        self._set_status(self._tr("patlib_saved").format(name=name))
        return (name, img, key)

    def _fill_selection_with_pattern(self, tile, stretch=False, grad_spec=None):
        """Fill the document's current selection with `tile`, clipped to the
        selection shape, on a NEW paint layer. Lets the user pick the area (e.g.
        their own text) by hand and drop a pattern into it. `stretch` fits the
        image once across the whole selection (for a gradient) instead of tiling
        it (for a repeating pattern). `grad_spec`, when given, re-renders the
        gradient at the exact selection size — so screentone dots stay round
        instead of being stretched into ovals."""
        doc = Krita.instance().activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        if grad_spec is None and (tile is None or tile.isNull()):
            return
        sel = doc.selection()
        if sel is None:
            self._set_status(self._tr("sel_none"), error=True)
            return
        sx, sy, sw, sh = sel.x(), sel.y(), sel.width(), sel.height()
        if sw <= 0 or sh <= 0:
            self._set_status(self._tr("sel_none"), error=True)
            return
        img = QImage(sw, sh, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        if grad_spec is not None:     # re-render the fade at the real size
            fresh = IMG.make_pattern_gradient(width=sw, height=sh, **grad_spec)
            p.drawImage(0, 0, fresh)
        elif stretch:                 # one span across the whole selection
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(QRectF(0, 0, sw, sh), tile, QRectF(tile.rect()))
        else:
            p.fillRect(0, 0, sw, sh, _scaled_pattern_brush(tile, 100))
        try:                          # clip to the selection's actual shape
            mbytes = bytes(sel.pixelData(sx, sy, sw, sh))
            if len(mbytes) >= sw * sh:
                mask = QImage(mbytes, sw, sh, sw,
                              QImage.Format.Format_Alpha8).copy()
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                p.drawImage(0, 0, mask)
        except Exception:             # noqa: BLE001 — fall back to the bbox fill
            pass
        p.end()
        img = img.convertToFormat(QImage.Format.Format_ARGB32)
        node = _paint_layer_from_image(doc, img, sx, sy,
                                       self._tr("sel_pattern_layer"))
        if node is not None:
            self._set_status(self._tr("sel_filled"))
        else:
            self._set_status(self._tr("sel_none"), error=True)

    def _fill_selection_current(self):
        """Fill-panel button: use the currently chosen selection-fill pattern."""
        img = self._ensure_fill_pattern_img()
        if img is None:
            self._set_status(self._tr("fill_pattern_pick"), error=True)
            return
        self._fill_selection_with_pattern(
            img, getattr(self, "_fill_pattern_stretch", False),
            getattr(self, "_fill_pattern_grad_spec", None))

    def _pick_saved_pattern(self):
        """Modal picker over the saved-pattern library (with delete). Returns
        (QImage, path) or (None, None)."""
        lib = self._load_pattern_library()
        if not lib:
            self._set_status(self._tr("patlib_empty"), error=True)
            return None, None
        dlg = QDialog(self.widget())
        dlg.setWindowTitle(self._tr("patlib_title"))
        dlg.resize(430, 380)
        lay = QVBoxLayout(dlg)
        lst = QListWidget()
        lst.setViewMode(QListWidget.ViewMode.IconMode)
        lst.setIconSize(QSize(72, 72))
        lst.setResizeMode(QListWidget.ResizeMode.Adjust)
        lst.setMovement(QListWidget.Movement.Static)

        def _fill():
            lst.clear()
            for e in self._load_pattern_library():
                img = QImage(e["path"])
                if img.isNull():
                    continue
                it = QListWidgetItem(e.get("name", ""))
                it.setData(Qt.ItemDataRole.UserRole, e["path"])
                it.setToolTip(e.get("name", ""))
                it.setIcon(QIcon(QPixmap.fromImage(img).scaled(
                    72, 72, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)))
                it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
                lst.addItem(it)
        _fill()
        lst.itemDoubleClicked.connect(lambda _i: dlg.accept())
        lay.addWidget(lst)
        row = QHBoxLayout()
        del_btn = QPushButton(self._tr("patlib_delete"))

        def _delete():
            it = lst.currentItem()
            if it is None:
                return
            p = it.data(Qt.ItemDataRole.UserRole)
            self._save_pattern_library(
                [e for e in self._load_pattern_library() if e.get("path") != p])
            _fill()
        del_btn.clicked.connect(_delete)
        row.addWidget(del_btn)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        row.addWidget(bb)
        lay.addLayout(row)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None, None
        it = lst.currentItem()
        if it is None:
            return None, None
        path = it.data(Qt.ItemDataRole.UserRole)
        img = QImage(path)
        return (img if not img.isNull() else None), path

    def _pick_outline_saved(self):
        img, path = self._pick_saved_pattern()
        if img is None:
            return
        self._outline_pattern_path = path
        self._outline_pattern_krita_name = ""
        self._outline_pattern_img = img
        self._update_outline_pattern_btn()
        self._update_text_preview()

    def _pick_fill_saved(self):
        img, path = self._pick_saved_pattern()
        if img is None:
            return
        self._fill_pattern_path = path
        self._fill_pattern_krita_name = ""
        self._fill_pattern_img = img
        self._fill_pattern_stretch = False
        self._fill_pattern_grad_spec = None
        self._update_fill_pattern_btn()
        self._update_text_preview()

    def _run_pattern_generator(self, fg, target):
        """Open the 'make a pattern' dialog and LIVE-apply every change to the
        text preview (better workflow: you see the pattern on the real text as
        you tweak it). `target` is 'fill' or 'outline'. Cancelling restores the
        previous pattern; OK commits it (saved to disk for persistence)."""
        try:
            from .patterngen import PatternGeneratorDialog
        except Exception:                               # noqa: BLE001
            return
        if target == "fill":
            prev = (self._fill_pattern_path, self._fill_pattern_krita_name,
                    self._fill_pattern_img)
        else:
            prev = (self._outline_pattern_path,
                    self._outline_pattern_krita_name, self._outline_pattern_img)

        def _live(tile):
            if target == "fill":
                self._fill_pattern_img = tile
            else:
                self._outline_pattern_img = tile
            self._update_text_preview()

        # NON-modal on purpose: with the generator open you can keep working on
        # the style (outlines, colours, size …) and the live preview reflects
        # BOTH the pattern-in-progress and your other edits — no need to close
        # it or detour through TextShapR to force a refresh.
        old = getattr(self, "_patgen_dlg", None)
        if old is not None:
            try:
                old.close()
            except Exception:                           # noqa: BLE001
                pass
        dlg = PatternGeneratorDialog(self.widget(), self._tr, fg=fg)
        dlg.setModal(False)
        dlg.previewChanged.connect(_live)
        dlg.saveRequested.connect(self._save_pattern_to_library)
        dlg.applyToSelectionRequested.connect(
            lambda t: self._fill_selection_with_pattern(
                t, dlg.is_gradient(), dlg.gradient_spec()))

        def _finish(result):
            if result == QDialog.DialogCode.Accepted:
                img = dlg._current_tile()
                path = self._save_generated_pattern(img)
                if target == "fill":
                    self._fill_pattern_img = img
                    self._fill_pattern_path = path
                    self._fill_pattern_krita_name = ""
                    self._fill_pattern_stretch = dlg.is_gradient()
                    self._fill_pattern_grad_spec = dlg.gradient_spec()
                    self._update_fill_pattern_btn()
                else:
                    self._outline_pattern_img = img
                    self._outline_pattern_path = path
                    self._outline_pattern_krita_name = ""
                    self._update_outline_pattern_btn()
            else:                                       # restore the old pattern
                if target == "fill":
                    (self._fill_pattern_path, self._fill_pattern_krita_name,
                     self._fill_pattern_img) = prev
                    self._update_fill_pattern_btn()
                else:
                    (self._outline_pattern_path,
                     self._outline_pattern_krita_name,
                     self._outline_pattern_img) = prev
                    self._update_outline_pattern_btn()
            self._update_text_preview()
            self._patgen_dlg = None

        dlg.finished.connect(_finish)
        self._patgen_dlg = dlg              # keep a reference (non-modal)
        _live(dlg._current_tile())          # apply immediately on open
        dlg.show()
        dlg.raise_()

    # -- text fill pattern (Style tab) -------------------------------------
    def _update_fill_pattern_btn(self):
        name = ""
        if self._fill_pattern_path:
            name = os.path.basename(self._fill_pattern_path)
        elif self._fill_pattern_krita_name:
            name = self._fill_pattern_krita_name
        self.fill_pattern_btn.setText(name or self._tr("fill_pattern_pick"))

    def _ensure_fill_pattern_img(self):
        if (self._fill_pattern_img is not None
                and not self._fill_pattern_img.isNull()):
            return self._fill_pattern_img
        if self._fill_pattern_path and os.path.exists(self._fill_pattern_path):
            img = QImage(self._fill_pattern_path)
            if not img.isNull():
                self._fill_pattern_img = img
                return img
        if self._fill_pattern_krita_name:
            img = self._krita_pattern_image(self._fill_pattern_krita_name)
            if img is not None:
                self._fill_pattern_img = QImage(img)
                return self._fill_pattern_img
        return None

    def _fill_pattern_active(self):
        return self._ensure_fill_pattern_img() is not None

    @staticmethod
    def _image_gray(img):
        """(grey bytes, w, h) of a QImage, one byte per pixel."""
        g = img.convertToFormat(QImage.Format.Format_Grayscale8)
        w, h = g.width(), g.height()
        stride = g.bytesPerLine()
        bits = g.constBits()
        size = (g.sizeInBytes() if hasattr(g, "sizeInBytes")
                else g.byteCount())
        try:
            bits.setsize(size)
        except AttributeError:                      # pragma: no cover - PyQt6
            pass
        raw = bytes(bits)
        if stride == w:
            return raw, w, h
        return b"".join(raw[y * stride:y * stride + w]
                        for y in range(h)), w, h

    def _find_pattern_tile(self, img):
        """(tile QImage, report dict) for a crop, or (None, None).

        Returns None when the image shows no repeat, or when it already *is*
        one tile - there is nothing to offer then.
        """
        gray, w, h = self._image_gray(img)
        if w < 8 or h < 8:
            return None, None
        res = PFIND.find_tile(gray, w, h, bpp=1)
        if not res:
            return None, None
        tw = res["tile_w"] or w
        th = res["tile_h"] or h
        if tw >= w and th >= h:
            return None, None                   # already a single tile
        got = PFIND.best_tile(gray, w, h, tw, th, bpp=1, gray=gray)
        if got is None:
            return None, None
        _tile, tw, th, score, how, seam, detail = got
        # the tile is cut from the colour image, not rebuilt from the grey
        # copy the search ran on, so colours and transparency survive
        if how == "averaged":
            tile_img = self._average_tile_image(img, tw, th)
        else:
            tile_img = img.copy(0, 0, tw, th)
        report = dict(res)
        report.update(tile_w=tw, tile_h=th, seam=seam, detail=detail,
                      how=how, score=score)
        return tile_img, report

    @staticmethod
    def _average_tile_image(img, tw, th):
        """The averaged tile, in colour - QImage in, QImage out."""
        src = img.convertToFormat(QImage.Format.Format_ARGB32)
        w, h = src.width(), src.height()
        stride = src.bytesPerLine()
        bits = src.constBits()
        size = (src.sizeInBytes() if hasattr(src, "sizeInBytes")
                else src.byteCount())
        try:
            bits.setsize(size)
        except AttributeError:                      # pragma: no cover - PyQt6
            pass
        raw = bytes(bits)
        if stride != w * 4:
            raw = b"".join(raw[y * stride:y * stride + w * 4]
                           for y in range(h))
        data = PFIND.average_tile(raw, w, h, tw, th, bpp=4)
        return QImage(data, tw, th, tw * 4,
                      QImage.Format.Format_ARGB32).copy()

    def _offer_pattern_tile(self, img):
        """Ask whether to cut a loaded crop down to its tile; return the
        image to use.

        Only asks when a repeat was actually found - a pattern file that is
        already one tile goes through untouched, with no dialog in the way.
        """
        try:
            tile, report = self._find_pattern_tile(img)
        except Exception:                           # noqa: BLE001
            return img
        if tile is not None and report is None:     # pragma: no cover
            return img
        if tile is None or tile.isNull():
            # Say so when a crop plainly meant as a pattern yields nothing -
            # most often because it does not hold the repeat twice, and a
            # period you can only see once cannot be confirmed. Silence here
            # would read as "the feature did nothing".
            if report is None and img.width() >= 64 and img.height() >= 64:
                self._set_status(self._tr("pat_none"))
            return img
        # how cleanly it repeats is the period's own score - the two edges
        # of the tile are the crop one period apart
        worst = max([v for v in (report["score_x"], report["score_y"])
                     if v is not None] or [1.0])
        quality = (self._tr("pat_q_good") if worst <= 0.35
                   else self._tr("pat_q_rough"))
        text = self._tr("pat_found_msg").format(
            w=report["tile_w"], h=report["tile_h"],
            src_w=img.width(), src_h=img.height(), quality=quality)
        box = QMessageBox(self.widget())
        box.setWindowTitle(self._tr("pat_found_title"))
        box.setText(text)
        box.setIconPixmap(QPixmap.fromImage(
            self._preview_tiling(tile, 160)))
        box.setStandardButtons(QMessageBox.StandardButton.Yes
                               | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        box.button(QMessageBox.StandardButton.Yes).setText(
            self._tr("pat_found_use"))
        box.button(QMessageBox.StandardButton.No).setText(
            self._tr("pat_found_keep"))
        if box.exec() != QMessageBox.StandardButton.Yes:
            return img
        self._set_status(self._tr("pat_found_done").format(
            w=report["tile_w"], h=report["tile_h"]))
        return tile

    @staticmethod
    def _preview_tiling(tile, size):
        """The tile laid out across a square, so seams are visible at a
        glance - a single tile shown on its own tells you nothing about
        whether it repeats cleanly."""
        out = QImage(size, size, QImage.Format.Format_ARGB32)
        out.fill(QColor(255, 255, 255))
        p = QPainter(out)
        tw = max(1, tile.width())
        th = max(1, tile.height())
        zoom = max(1, min(6, size // max(tw, th, 1) // 2 or 1))
        big = tile.scaled(tw * zoom, th * zoom,
                          Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.FastTransformation)
        y = 0
        while y < size:
            x = 0
            while x < size:
                p.drawImage(x, y, big)
                x += big.width()
            y += big.height()
        p.end()
        return out

    def _pick_fill_pattern_file(self):
        path, _f = QFileDialog.getOpenFileName(
            self.widget(), self._tr("fill_pattern_pick"), "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            self._set_status(self._tr("outline_pattern_bad"), error=True)
            return
        img = self._offer_pattern_tile(img)
        self._fill_pattern_path = path
        self._fill_pattern_krita_name = ""
        self._fill_pattern_img = img
        self._fill_pattern_stretch = False
        self._fill_pattern_grad_spec = None
        self._update_fill_pattern_btn()
        self._update_text_preview()

    def _pick_fill_pattern_krita(self):
        nm, img = self._choose_krita_pattern()
        if not nm or img is None:
            return
        self._fill_pattern_krita_name = nm
        self._fill_pattern_path = ""
        self._fill_pattern_img = QImage(img)
        self._fill_pattern_stretch = False
        self._fill_pattern_grad_spec = None
        self._update_fill_pattern_btn()
        self._update_text_preview()

    def _generate_fill_pattern(self):
        self._run_pattern_generator(self._color, "fill")

    def _generate_outline_pattern(self):
        self._run_pattern_generator(self._outline_color, "outline")

    def _clear_fill_pattern(self):
        self._fill_pattern_path = ""
        self._fill_pattern_krita_name = ""
        self._fill_pattern_img = None
        self._fill_pattern_stretch = False
        self._fill_pattern_grad_spec = None
        self._update_fill_pattern_btn()
        self._update_text_preview()

    def _on_outline_toggle(self):
        on = self.outline_chk.isChecked()
        self.outline_color_btn.setEnabled(on)
        self.outline_spin.setEnabled(on)
        # the 2nd outline is coupled to the outline switch
        if hasattr(self, "outline2_spin"):
            self.outline2_color_btn.setEnabled(on)
            self.outline2_spin.setEnabled(on)
        if hasattr(self, "outline_more_btn"):
            self.outline_more_btn.setEnabled(on)

    def _update_shadow_btn(self):
        self.shadow_color_btn.setStyleSheet(
            "QPushButton {{ background-color: {}; }}".format(
                self._shadow_color.name())
        )
        self._update_text_preview()

    def _on_shadow_toggle(self):
        on = self.shadow_chk.isChecked()
        self.shadow_color_btn.setEnabled(on)
        self.shadow_x_spin.setEnabled(on)
        self.shadow_y_spin.setEnabled(on)
        if hasattr(self, "shadow_more_btn"):
            self.shadow_more_btn.setEnabled(on)

    def on_pick_shadow_color(self):
        # Live shadow-colour picking (see on_pick_color): applies while dragging.
        prev = QColor(self._shadow_color)

        def _apply(col):
            if col.isValid():
                self._shadow_color = QColor(col)
                self._update_shadow_btn()
                self._on_style_changed()

        dlg = QColorDialog(self._shadow_color, self.widget())
        dlg.setWindowTitle(self._tr("shadow_color_btn"))
        dlg.currentColorChanged.connect(_apply)
        if dlg.exec():
            _apply(dlg.selectedColor())
        else:
            _apply(prev)                  # cancelled -> restore the old colour

    def on_report(self, *_a):
        """Gather what a bug report needs and show it, to be sent by hand."""
        from . import report_ui as RU
        info = {"TypeR": VERSION, "Build": BUILD, "Qt": binding_info()}
        try:
            info["Krita"] = Krita.instance().version()
        except Exception as exc:                    # noqa: BLE001
            info["Krita"] = "unknown (%s)" % exc
        settings = None
        try:
            panel = getattr(self, "giongo_panel", None)
            if panel is not None:
                settings = {"giongo": panel.params(), "text": panel.text()}
        except Exception:                           # noqa: BLE001
            settings = None
        RU.open_for(self, info, settings, self._lang)

    def _set_status(self, msg, error=False):
        # an error the user is shown is the one worth having in a report
        if error:
            try:
                RP.record("status", None, str(msg))
            except Exception:                       # noqa: BLE001
                pass
        self.status.setStyleSheet("color: #c0392b;" if error else "color: gray;")
        self.status.setText(msg)

    # -- main tabs (remember the last-used one) --

    # -- tab customization (rename / reorder / reset) ----------------------

    def _tab_namekey(self, tid):
        for t, nk in self._tab_defaults:
            if t == tid:
                return nk
        return None

    def _tab_label(self, tid):
        """Display name of a tab: the user's custom name if set, else the
        localized default."""
        custom = self._tab_names.get(tid)
        if custom:
            return custom
        nk = self._tab_namekey(tid)
        return self._tr(nk) if nk else (tid or "")

    def _retranslate_tabs(self):
        bar = self.main_tabs.tabBar()
        for i in range(self.main_tabs.count()):
            self.main_tabs.setTabText(i, self._tab_label(bar.tabData(i)))

    def _current_tab_order(self):
        bar = self.main_tabs.tabBar()
        return [bar.tabData(i) for i in range(self.main_tabs.count())]

    def _apply_tab_order(self, order):
        """Reorder the tab bar so its tab ids follow `order` (unknown/missing
        ids are ignored / left in place). Done by moving tabs into position.

        IMPORTANT: we must NOT block the tab bar's signals here. QTabWidget keeps
        its page stack in sync with the tab bar *through* the tabMoved signal;
        blocking it moves only the labels+data while the pages stay put, so every
        tab ends up showing another tab's content (labels look 'scrambled' and
        e.g. the real Setup page hides under a different label). Instead we guard
        our own save handler with a flag so a programmatic reorder does not
        churn the setting."""
        if not order:
            return
        bar = self.main_tabs.tabBar()
        # Build a clean permutation of the tabs that are ACTUALLY present:
        #  - drop ids from the saved order that have no tab right now (e.g. a
        #    hidden BubblR tab) — otherwise their target slot is wasted and every
        #    following tab lands one place off;
        #  - append any present tab the saved order doesn't mention (e.g. a newly
        #    added Fonts tab) so it goes to the end instead of being shuffled in.
        present = self._current_tab_order()
        present_set = set(present)
        wanted = [t for t in order if t in present_set]
        seen = set(wanted)
        wanted += [t for t in present if t not in seen]
        self._reordering = True
        try:
            for target, tid in enumerate(wanted):
                cur = next((i for i in range(self.main_tabs.count())
                            if bar.tabData(i) == tid), None)
                if cur is not None and cur != target:
                    bar.moveTab(cur, target)
        except Exception:
            pass
        finally:
            self._reordering = False

    def _on_tab_moved(self, *_a):
        if getattr(self, "_reordering", False):
            return
        Krita.instance().writeSetting(
            "typer_kr", "tabOrder", ",".join(self._current_tab_order()))

    def _on_tab_rename(self, index):
        if not self.customize_chk.isChecked():
            return
        if not (0 <= index < self.main_tabs.count()):
            return
        tid = self.main_tabs.tabBar().tabData(index)
        cur = self._tab_label(tid)
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("tab_rename_title"),
            self._tr("tab_rename_prompt"), text=cur)
        if not ok:
            return
        name = name.strip()
        if name and name != self._tr(self._tab_namekey(tid) or ""):
            self._tab_names[tid] = name
        else:
            self._tab_names.pop(tid, None)      # empty / default -> reset name
        self._save_tab_names()
        self._retranslate_tabs()

    def _on_customize_toggle(self, on):
        self.main_tabs.tabBar().setMovable(bool(on))
        if hasattr(self, "customize_hint"):
            self.customize_hint.setVisible(bool(on))
        for pid, box in getattr(self, "_panels", {}).items():
            box.set_edit(on or pid in self._detached)
        Krita.instance().writeSetting(
            "typer_kr", "customize", "true" if on else "false")

    def _on_exp_toggle(self, on):
        if hasattr(self, "exp_box"):
            self.exp_box.setVisible(bool(on))
        Krita.instance().writeSetting(
            "typer_kr", "expOpen", "true" if on else "false")

    # -- movable panels (customizable layout, step 2a) ---------------------

    _PANEL_TITLES = {"presets": "panel_presets",
                     "jp_en_table": "panel_table",
                     "live_preview": "panel_preview",
                     "script_box": "panel_script",
                     "nav_line": "panel_nav",
                     "active_field": "panel_active",
                     "font_picker": "panel_font",
                     "insert": "panel_insert",
                     "text_type": "panel_text_type",
                     "comments": "panel_comments",
                     "google": "panel_google",
                     "tt_fonts": "panel_tt_fonts",
                     "style_basic": "panel_style_basic",
                     "style_size": "panel_style_size",
                     "style_outline": "panel_style_outline",
                     "style_fill": "panel_style_fill",
                     "style_shadow": "panel_style_shadow",
                     "hyphenation": "panel_hyphenation",
                     "bubblr_detect": "panel_bubblr_detect",
                     "keys_overview": "panel_keys",
                     "credits": "panel_credits",
                     "batch_lines": "panel_batch_lines",
                     "bubblr_batch": "panel_bubblr_batch",
                     "batch_mark": "panel_batch_mark",
                     "batch_overlay": "panel_batch_overlay",
                     "bubblr_overlay": "panel_bubblr_overlay",
                     "setup_general": "panel_setup_general",
                     "preset_trash": "panel_preset_trash",
                     "layout_sizes": "panel_layout_sizes",
                     "ai_setup": "panel_ai_setup",
                     "shapr_panel": "panel_shapr",
                     "balloon": "panel_balloon",
                     "sfx_panel": "panel_sfx"}

    def _new_panel(self, pid, tab_id):
        """Create a PanelBox for panel `pid`, initially living in `tab_id`.
        Called during UI build; the caller adds the box to that tab's
        layout."""
        box = PanelBox(pid, self)
        self._panels[pid] = box
        self._panel_tab[pid] = tab_id
        self._panel_home[pid] = tab_id     # default tab, used by layout reset
        return box

    def _panel_title(self, pid):
        return self._tr(self._PANEL_TITLES.get(pid, pid))

    def _retranslate_panels(self):
        for pid, box in self._panels.items():
            box.set_title(self._panel_title(pid))

    def _fill_panel_menu(self, menu, pid):
        """Populate a panel's ⋮ menu: reorder within the tab (up/down), move
        to another tab, and detach into / reattach from a separate window."""
        if pid in self._detached:
            act = menu.addAction("⧉  " + self._tr("panel_reattach"))
            act.triggered.connect(
                lambda _c=False, p=pid: self._reattach_panel(p))
            return
        up = menu.addAction("▲  " + self._tr("panel_up"))
        up.triggered.connect(lambda _c=False, p=pid: self._reorder_panel(p, -1))
        down = menu.addAction("▼  " + self._tr("panel_down"))
        down.triggered.connect(
            lambda _c=False, p=pid: self._reorder_panel(p, 1))
        menu.addSeparator()
        cur = self._panel_tab.get(pid)
        for i in range(self.main_tabs.count()):
            tid = self.main_tabs.tabBar().tabData(i)
            if tid == cur or tid not in self._tab_layouts:
                continue
            act = menu.addAction(self._tr("panel_move_to").format(
                tab=self.main_tabs.tabText(i)))
            act.triggered.connect(
                lambda _c=False, t=tid, p=pid: self._move_panel_to_tab(p, t))
        menu.addSeparator()
        det = menu.addAction("⧉  " + self._tr("panel_detach"))
        det.triggered.connect(lambda _c=False, p=pid: self._detach_panel(p))

    def _panel_layout_index(self, lay, box):
        for i in range(lay.count()):
            if lay.itemAt(i).widget() is box:
                return i
        return None

    def _reorder_panel(self, pid, delta):
        """Move the panel up/down by one position within its current tab.
        Swaps past whatever widget is adjacent (panel or inline section)."""
        box = self._panels.get(pid)
        lay = self._tab_layouts.get(self._panel_tab.get(pid))
        if box is None or lay is None:
            return
        idx = self._panel_layout_index(lay, box)
        if idx is None:
            return
        lay.removeWidget(box)
        target = idx + delta
        # after removal the max insert index is lay.count(); clamp, but skip a
        # trailing stretch so the panel never ends up below it
        maxpos = lay.count()
        if maxpos > 0 and lay.itemAt(maxpos - 1).spacerItem() is not None:
            maxpos -= 1
        target = max(0, min(target, maxpos))
        lay.insertWidget(target, box)
        box.show()
        self._sync_gated_panels()
        self._save_panel_order()

    def _save_panel_order(self):
        """Persist the per-tab panel order (list of panel ids per tab), so
        reordering survives a restart."""
        order = {}
        for tid, lay in self._tab_layouts.items():
            ids = []
            for i in range(lay.count()):
                w = lay.itemAt(i).widget()
                if isinstance(w, PanelBox):
                    ids.append(w._pid)
            order[tid] = ids
        try:
            Krita.instance().writeSetting(
                "typer_kr", "panelOrder", json.dumps(order))
        except Exception:
            pass

    def _panels_in_tab(self, lay):
        """List of (pid, layout_index) for the PanelBoxes in a tab layout,
        in layout order."""
        out = []
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if isinstance(w, PanelBox):
                out.append((w._pid, i))
        return out

    def _normalize_setup_order_once(self):
        """One-time: make the General section sit above Layout & sizes in the
        Setup tab — that is the default (code) order, but a saved layout from
        earlier dragging may have them swapped. Fix that saved order once,
        leaving every other panel where the user put it, then never touch it
        again (the user can still reorder freely)."""
        app = Krita.instance()
        if app.readSetting("typer_kr", "setupOrderFix", "") == "done":
            return
        try:
            raw = app.readSetting("typer_kr", "panelOrder", "")
            order = json.loads(raw) if raw else {}
        except Exception:
            order = {}
        ids = order.get("setup")
        if (isinstance(ids, list) and "setup_general" in ids
                and "layout_sizes" in ids
                and ids.index("setup_general") > ids.index("layout_sizes")):
            ids.remove("setup_general")
            ids.insert(ids.index("layout_sizes"), "setup_general")
            order["setup"] = ids
            try:
                app.writeSetting("typer_kr", "panelOrder", json.dumps(order))
            except Exception:
                pass
        try:
            app.writeSetting("typer_kr", "setupOrderFix", "done")
        except Exception:
            pass

    def _apply_panel_order(self):
        """Restore the saved within-tab panel order. Panels are reordered
        RELATIVE to each other only; inline (non-panel) sections keep their
        place. Best effort — a bubble pass swaps out-of-order neighbours."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "panelOrder", "")
            order = json.loads(raw) if raw else {}
        except Exception:
            return
        for tid, ids in order.items():
            lay = self._tab_layouts.get(tid)
            if lay is None:
                continue
            present = [pid for pid, _i in self._panels_in_tab(lay)]
            desired = [p for p in ids if p in present]
            desired += [p for p in present if p not in desired]
            for _ in range(len(desired) * len(desired) + 1):
                pos = dict(self._panels_in_tab(lay))
                swapped = False
                for a, b in zip(desired, desired[1:]):
                    if pos.get(a, -1) > pos.get(b, 1 << 30):
                        box = self._panels[a]
                        lay.removeWidget(box)
                        bi = self._panel_layout_index(
                            lay, self._panels[b])
                        lay.insertWidget(bi if bi is not None
                                         else lay.count(), box)
                        box.show()
                        swapped = True
                        break
                if not swapped:
                    break
        self._sync_gated_panels()

    def _move_panel_to_tab(self, pid, tab_id, save=True):
        box = self._panels.get(pid)
        if box is None or tab_id not in self._tab_layouts:
            return
        src = self._panel_tab.get(pid)
        if src in self._tab_layouts:
            self._tab_layouts[src].removeWidget(box)
        lay = self._tab_layouts[tab_id]
        # insert before a trailing stretch so the panel stays visible
        pos = lay.count()
        if pos > 0 and lay.itemAt(pos - 1).spacerItem() is not None:
            pos -= 1
        lay.insertWidget(pos, box)
        box.show()
        self._sync_gated_panels()
        self._panel_tab[pid] = tab_id
        if save:
            self._save_panel_tabs()
            self._save_panel_order()

    def _drop_panel_rel(self, dragged, target, after):
        """Drop `dragged` next to `target` (before it, or after it when
        `after`). Handles both within-tab reordering and moving into the
        target's tab. Called by PanelBox.dropEvent."""
        if dragged == target:
            return
        box = self._panels.get(dragged)
        tgt = self._panels.get(target)
        if box is None or tgt is None:
            return
        tab_id = self._panel_tab.get(target)
        lay = self._tab_layouts.get(tab_id)
        if lay is None:
            return
        src = self._panel_tab.get(dragged)
        if src in self._tab_layouts:
            self._tab_layouts[src].removeWidget(box)
        # recompute the target index after a possible same-tab removal
        ti = self._panel_layout_index(lay, tgt)
        if ti is None:
            pos = lay.count()
            if pos > 0 and lay.itemAt(pos - 1).spacerItem() is not None:
                pos -= 1
            lay.insertWidget(pos, box)
        else:
            lay.insertWidget(ti + (1 if after else 0), box)
        box.show()
        self._sync_gated_panels()
        self._panel_tab[dragged] = tab_id
        self._save_panel_tabs()
        self._save_panel_order()

    def _panel_drag_started(self):
        self._panel_dragging = True
        if getattr(self, "_drag_scroll_timer", None) is None:
            self._drag_scroll_timer = QTimer(self)
            self._drag_scroll_timer.setInterval(30)
            self._drag_scroll_timer.timeout.connect(self._drag_scroll_tick)
        self._drag_scroll_timer.start()

    def _panel_drag_finished(self):
        self._panel_dragging = False
        if getattr(self, "_drag_scroll_timer", None) is not None:
            self._drag_scroll_timer.stop()

    def _drag_scroll_tick(self):
        """While a panel is being dragged, auto-scroll the current tab's
        scroll area when the cursor nears its top/bottom edge, so a panel can
        be dropped past the visible region."""
        sa = self.main_tabs.currentWidget()
        if not isinstance(sa, QScrollArea):
            return
        vp = sa.viewport()
        pos = vp.mapFromGlobal(QCursor.pos())
        if not (0 <= pos.x() <= vp.width()):
            return                       # cursor is outside this list
        margin, step = 34, 26
        bar = sa.verticalScrollBar()
        if pos.y() < margin:
            bar.setValue(bar.value() - step)
        elif pos.y() > vp.height() - margin:
            bar.setValue(bar.value() + step)

    def _ensure_tabbar_dnd(self):
        """One-time: let the top tab bar accept panel drops (drop a panel on
        a tab to move it into that tab)."""
        if getattr(self, "_tabbar_dnd_ready", False):
            return
        bar = self.main_tabs.tabBar()
        bar.setAcceptDrops(True)
        bar.installEventFilter(self)
        self._tabbar_dnd_ready = True

    def eventFilter(self, obj, ev):
        """Handle panel drops onto the top tab bar (cross-tab move)."""
        try:
            bar = self.main_tabs.tabBar()
        except RuntimeError:
            # the docker is gone and Qt still has the filter installed;
            # nothing to do and nothing worth reporting
            return False
        if obj is bar:
            et = ev.type()
            if et in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
                if ev.mimeData().hasFormat(PANEL_MIME):
                    i = bar.tabAt(ev.pos())
                    if i >= 0:
                        # preview the destination tab so a following body drop
                        # lands where the user expects
                        self.main_tabs.setCurrentIndex(i)
                    ev.acceptProposedAction()
                    return True
                ev.ignore()
                return True
            if et == QEvent.Type.Drop:
                if ev.mimeData().hasFormat(PANEL_MIME):
                    pid = bytes(ev.mimeData().data(PANEL_MIME)).decode("utf-8")
                    i = bar.tabAt(ev.pos())
                    tid = bar.tabData(i) if i >= 0 else None
                    if tid in self._tab_layouts:
                        self._move_panel_to_tab(pid, tid)
                    ev.acceptProposedAction()
                    return True
                ev.ignore()
                return True
        return super(TyperDocker, self).eventFilter(obj, ev)

    def _set_panel_locked(self, pid, on):
        """Pin/unpin a panel (called by its padlock button) and persist it."""
        box = self._panels.get(pid)
        if box is None:
            return
        box.set_locked(on)
        self._save_panel_locked()

    def _save_panel_locked(self):
        locked = [pid for pid, box in self._panels.items()
                  if getattr(box, "_locked", False)]
        try:
            Krita.instance().writeSetting(
                "typer_kr", "panelLocked", json.dumps(locked))
        except Exception:
            pass

    def _load_panel_locked(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "panelLocked", "")
            return json.loads(raw) if raw else []
        except Exception:
            return []

    def _save_panel_heights(self):
        heights = {pid: box._user_height
                   for pid, box in self._panels.items()
                   if getattr(box, "_user_height", 0) > 0}
        try:
            Krita.instance().writeSetting(
                "typer_kr", "panelHeights", json.dumps(heights))
        except Exception:
            pass

    def _load_panel_heights(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "panelHeights", "")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    # -- detach into a separate window (customizable layout, step 2c) -------

    def _free_detach_slot(self):
        """Lowest host-docker slot that exists and holds no panel yet."""
        used = {s for s in self._detached.values() if isinstance(s, int)}
        for s in range(MAX_DETACH_SLOTS):
            if s in _EXTRA_HOSTS and s not in used:
                return s
        return None

    def _detach_panel(self, pid, prefer=None):
        """Move a panel out of its tab into its own window: a pre-registered
        host docker when one is free, otherwise a floating tool dialog."""
        box = self._panels.get(pid)
        if box is None or pid in self._detached:
            return
        src = self._panel_tab.get(pid)
        if src in self._tab_layouts:
            self._tab_layouts[src].removeWidget(box)
        slot = prefer if (isinstance(prefer, int)
                          and prefer in _EXTRA_HOSTS
                          and prefer not in
                          {s for s in self._detached.values()
                           if isinstance(s, int)}) else None
        if slot is None and prefer != "float":
            slot = self._free_detach_slot()
        if slot is not None:
            host = _EXTRA_HOSTS[slot]
            host.show_placeholder(False)
            host.host_layout().insertWidget(0, box)
            host.setVisible(True)
            host.raise_()
            self._detached[pid] = slot
        else:
            dlg = QDialog(self, Qt.WindowType.Tool)
            dlg.setWindowTitle(self._panel_title(pid))
            dl = QVBoxLayout(dlg)
            dl.setContentsMargins(4, 4, 4, 4)
            dl.addWidget(box)
            dlg.resize(320, 420)
            dlg.finished.connect(
                lambda _r=0, p=pid: self._reattach_panel(p))
            self._float_dialogs[pid] = dlg
            self._detached[pid] = "float"
            dlg.show()
        box.show()
        self._sync_gated_panels()
        box.set_edit(True)   # keep the header (⋮ Reattach) reachable
        self._save_detached()

    def _reattach_panel(self, pid):
        """Bring a detached panel back into its home tab."""
        box = self._panels.get(pid)
        if box is None or pid not in self._detached:
            return
        slot = self._detached.pop(pid)
        if slot == "float":
            dlg = self._float_dialogs.pop(pid, None)
            box.setParent(None)
            if dlg is not None:
                dlg.deleteLater()
        else:
            host = _EXTRA_HOSTS.get(slot)
            if host is not None:
                host.host_layout().removeWidget(box)
                box.setParent(None)
                # show the placeholder again if the host is now empty
                if not any(s == slot for s in self._detached.values()):
                    host.show_placeholder(True)
        home = self._panel_home.get(pid, "type")
        self._panel_tab[pid] = None
        self._move_panel_to_tab(pid, home)
        box.set_edit(self.customize_chk.isChecked())
        self._save_detached()

    def _save_detached(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "panelDetached", json.dumps(self._detached))
        except Exception:
            pass

    def _load_detached(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "panelDetached", "")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def _apply_detached(self):
        """Re-detach panels that were detached last session. Runs deferred so
        the pre-registered host dockers are already constructed."""
        saved = self._load_detached()
        for pid, slot in saved.items():
            if pid == "balloon" and not self.enable_balloon_chk.isChecked():
                continue          # switched off: no empty window for it
            if pid in self._panels and pid not in self._detached:
                self._detach_panel(
                    pid, prefer=slot if isinstance(slot, int) else "float")
        for host in _EXTRA_HOSTS.values():
            host.set_hint(self._tr("detach_host_hint"))

    def _save_panel_tabs(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "panelTabs", json.dumps(self._panel_tab))
        except Exception:
            pass

    def _load_panel_tabs(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "panelTabs", "")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def _apply_panel_positions(self):
        """Restore saved panel->tab placements, and reflect the current
        customize-mode state on every panel header."""
        self._ensure_tabbar_dnd()
        saved = self._load_panel_tabs()
        for pid, tid in saved.items():
            if (pid in self._panels and tid in self._tab_layouts
                    and tid != self._panel_tab.get(pid)):
                self._move_panel_to_tab(pid, tid)
        locked = set(self._load_panel_locked())
        for pid, box in self._panels.items():
            box.set_locked(pid in locked)
        heights = self._load_panel_heights()
        for pid, box in self._panels.items():
            box.set_user_height(heights.get(pid, 0))
        edit = self.customize_chk.isChecked()
        for box in self._panels.values():
            box.set_edit(edit)

    def _tab_index_of(self, tid):
        bar = self.main_tabs.tabBar()
        for i in range(self.main_tabs.count()):
            if bar.tabData(i) == tid:
                return i
        return None

    def _show_tab(self, tid):
        """Bring the tab with id `tid` to the front (no-op when it is hidden
        or does not exist). Returns True when it is now in front."""
        idx = self._tab_index_of(tid)
        if idx is None:
            return False
        self.main_tabs.setCurrentIndex(idx)
        return True

    def _on_enable_bubblr(self, on, save=True):
        """Show or hide the BubblR tab. The page widget is kept alive when
        hidden so its state (detected boxes, mapping) survives re-enabling."""
        idx = self._tab_index_of("bubblr")
        if on and idx is None:
            page = self._tab_pages.get("bubblr")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("bubblr"))
                self.main_tabs.tabBar().setTabData(i, "bubblr")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableBubblr", "true" if on else "false")

    def _on_enable_batch(self, on, save=True):
        """Show or hide the Batch tab (kept alive when hidden)."""
        idx = self._tab_index_of("batch")
        if on and idx is None:
            page = self._tab_pages.get("batch")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("batch"))
                self.main_tabs.tabBar().setTabData(i, "batch")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableBatch", "true" if on else "false")

    def _on_enable_shapr(self, on, save=True):
        """Show or hide the TextShapR tab. The page widget is kept alive when
        hidden so its state survives re-enabling."""
        idx = self._tab_index_of("shapr")
        if on and idx is None:
            page = self._tab_pages.get("shapr")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("shapr"))
                self.main_tabs.tabBar().setTabData(i, "shapr")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableShapr", "true" if on else "false")

    def _on_enable_sfx(self, on, save=True):
        """Show or hide the SFX tab (kept alive when hidden)."""
        idx = self._tab_index_of("sfx")
        if on and idx is None:
            page = self._tab_pages.get("sfx")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("sfx"))
                self.main_tabs.tabBar().setTabData(i, "sfx")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableSfx", "true" if on else "false")

    def _on_enable_fonts(self, on, save=True):
        """Show or hide the Fonts (favourites) tab (kept alive when hidden)."""
        idx = self._tab_index_of("fonts")
        if on and idx is None:
            page = self._tab_pages.get("fonts")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("fonts"))
                self.main_tabs.tabBar().setTabData(i, "fonts")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableFonts", "true" if on else "false")

    def _on_enable_swap(self, on, save=True):
        """Show or hide the Swap tab (kept alive when hidden, so a running
        transfer is not interrupted by switching it off)."""
        idx = self._tab_index_of("swap")
        if on and idx is None:
            page = self._tab_pages.get("swap")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("swap"))
                self.main_tabs.tabBar().setTabData(i, "swap")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableSwap", "true" if on else "false")

    def _on_enable_giongo(self, on, save=True):
        """Show or hide the Giongo tab (kept alive when hidden, so its
        settings and the last rolled options survive switching it off)."""
        idx = self._tab_index_of("giongo")
        if on and idx is None:
            page = self._tab_pages.get("giongo")
            if page is not None:
                i = self.main_tabs.addTab(page, self._tab_label("giongo"))
                self.main_tabs.tabBar().setTabData(i, "giongo")
        elif not on and idx is not None:
            self.main_tabs.removeTab(idx)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableGiongo", "true" if on else "false")

    def _sync_gated_panels(self):
        """Re-apply the switches that hide a whole panel. Every layout move
        ends in box.show(), so this has to run after those, too."""
        chk = getattr(self, "enable_balloon_chk", None)
        box = getattr(self, "_panels", {}).get("balloon")
        if chk is not None and box is not None:
            box.setVisible(chk.isChecked())

    def _on_enable_balloon(self, on, save=True):
        """Show or hide the Balloon panel (shape dropdown + tail + Insert
        balloon). The panel is only hidden, never destroyed, so its settings
        survive. A detached panel comes home first, so switching it off cannot
        leave an empty window behind."""
        if not on and "balloon" in getattr(self, "_detached", {}):
            self._reattach_panel("balloon")
        self._sync_gated_panels()
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableBalloon", "true" if on else "false")

    def _on_enable_patterns(self, on, save=True):
        """Show/hide the experimental pattern-fill controls (outline pattern +
        soft outline in the outline popup, and the text-fill pattern panel)."""
        if hasattr(self, "_style_pattern_box"):
            self._style_pattern_box.setVisible(on)
        if hasattr(self, "_fill_panel"):
            self._fill_panel.setVisible(on)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enablePatterns", "true" if on else "false")
        if hasattr(self, "preview"):
            self._update_text_preview()

    def _patterns_on(self):
        chk = getattr(self, "enable_patterns_chk", None)
        return bool(chk and chk.isChecked())

    def _on_enable_texttypes(self, on, save=True):
        """Show/hide the experimental 'kind of text' (text-type) panel."""
        if hasattr(self, "_texttype_panel"):
            self._texttype_panel.setVisible(on)
        if save:
            Krita.instance().writeSetting(
                "typer_kr", "enableTextTypes", "true" if on else "false")

    def on_layout_reset(self):
        """Back to the built-in tab names/order AND panel homes (unpin
        everything, drop custom panel order + placement)."""
        self._tab_names = {}
        self._save_tab_names()
        self._apply_tab_order([t for t, _nk in self._tab_defaults])
        self._on_tab_moved()
        self._retranslate_tabs()
        # panels: reattach any detached, unpin, clear saved state, send home
        for pid in list(self._detached.keys()):
            self._reattach_panel(pid)
        for box in self._panels.values():
            box.set_locked(False)
            box.set_user_height(0)
        for pid, home in self._panel_home.items():
            self._move_panel_to_tab(pid, home, save=False)
        try:
            app = Krita.instance()
            app.writeSetting("typer_kr", "panelOrder", "")
            app.writeSetting("typer_kr", "panelTabs", "")
            app.writeSetting("typer_kr", "panelLocked", "")
            app.writeSetting("typer_kr", "panelDetached", "")
            app.writeSetting("typer_kr", "panelHeights", "")
        except Exception:
            pass
        self._set_status(self._tr("layout_reset_done"))

    def _load_tab_names(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "tabNames", "")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def _save_tab_names(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "tabNames", json.dumps(self._tab_names))
        except Exception:
            pass

    def _repair_tab_order_once(self):
        """Clear a possibly-corrupted saved tab order exactly once (guarded by a
        flag), so users hit by the old desync bug land on the default order
        again. Tab names are left untouched — they were never corrupted."""
        try:
            app = Krita.instance()
            if app.readSetting("typer_kr", "tabOrderRepairV2", "") != "done":
                app.writeSetting("typer_kr", "tabOrder", "")
                app.writeSetting("typer_kr", "tabOrderRepairV2", "done")
        except Exception:
            pass

    def _load_tab_order(self):
        raw = Krita.instance().readSetting("typer_kr", "tabOrder", "")
        return [t for t in raw.split(",") if t] if raw else []

    def _load_ui_tab(self):
        try:
            return max(0, min(3, int(
                Krita.instance().readSetting("typer_kr", "uiTab", "0"))))
        except Exception:
            return 0

    def _save_ui_tab(self, index):
        try:
            Krita.instance().writeSetting("typer_kr", "uiTab", str(int(index)))
        except Exception:
            pass
        # Opening the Batch tab shows the open page in its overlay, so marking
        # by hand works straight away — without this you would have to run
        # detection once just to see the page. Re-read on every visit so
        # switching documents in Krita is picked up; never mid-run.
        _gi = getattr(self, "giongo_panel", None)
        if _gi is not None:
            try:
                _gi.set_active(
                    self.main_tabs.tabBar().tabData(index) == "giongo")
            except Exception:                           # noqa: BLE001
                pass
        try:
            bar = self.main_tabs.tabBar()
            if bar.tabData(index) == "batch" and self._bp_run is None:
                self.batch_show_page(quiet=True)
        except Exception:
            pass

    # -- layout / view (sizes + show/hide of docker parts) --

    _QWIDGET_MAX = 16777215  # Qt's QWIDGETSIZE_MAX (no height cap)

    def _view_defaults(self):
        return {
            "open": False,
            "preview_show": True, "preview_h": 120,
            "editor_show": True, "editor_h": 200,
            "table_show": True, "table_h": 240,
            "fonts_show": True, "fonts_h": 160,
            "bubblr_show": True, "bubblr_h": 280,
            "bmap_show": True, "bmap_h": 160,
        }

    def _load_view(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "view", "")
            data = json.loads(raw) if raw else {}
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_view(self):
        try:
            Krita.instance().writeSetting("typer_kr", "view", json.dumps({
                "open": self.view_toggle.isChecked(),
                "preview_show": self.v_preview_chk.isChecked(),
                "preview_h": self.v_preview_h.value(),
                "editor_show": self.v_editor_chk.isChecked(),
                "editor_h": self.v_editor_h.value(),
                "table_show": self.v_table_chk.isChecked(),
                "table_h": self.v_table_h.value(),
                "fonts_show": self.v_fonts_chk.isChecked(),
                "fonts_h": self.v_fonts_h.value(),
                "bubblr_show": self.v_bubblr_chk.isChecked(),
                "bubblr_h": self.v_bubblr_h.value(),
                "bmap_show": self.v_bmap_chk.isChecked(),
                "bmap_h": self.v_bmap_h.value(),
            }))
        except Exception:
            pass

    def _apply_view(self):
        """Apply the chosen visibility + heights to the docker widgets.

        Fixed-height parts (preview, script box, font list) are pinned to their
        value; the JP/EN table uses the value as a minimum and still expands to
        fill spare space. A widget's label is hidden together with it."""
        if not hasattr(self, "preview"):
            return

        def fixed(w, h):
            w.setMinimumHeight(h)
            w.setMaximumHeight(h)

        pv = self.v_preview_chk.isChecked()
        self.lbl_preview.setVisible(pv)
        self.preview.setVisible(pv)
        fixed(self.preview, self.v_preview_h.value())
        self.v_preview_h.setEnabled(pv)

        ev = self.v_editor_chk.isChecked()
        self.lbl_script.setVisible(ev)
        self.editor.setVisible(ev)
        fixed(self.editor, self.v_editor_h.value())
        self.v_editor_h.setEnabled(ev)

        tv = self.v_table_chk.isChecked()
        self.lbl_align.setVisible(tv)
        self.table.setVisible(tv)
        self.table.setMinimumHeight(self.v_table_h.value())
        self.table.setMaximumHeight(self._QWIDGET_MAX)
        self.v_table_h.setEnabled(tv)

        fv = self.v_fonts_chk.isChecked()
        self.lbl_font.setVisible(fv)
        self.font_picker.setVisible(fv)
        fixed(self.font_picker.list, self.v_fonts_h.value())
        self.v_fonts_h.setEnabled(fv)

        if hasattr(self, "bp_overlay"):
            # The overlay always FILLS its panel: a small floor so it can never
            # collapse to nothing, no upper cap, and it expands via its stretch
            # in the panel. Its size now follows the panel size (drag the
            # panel's bottom edge in Customize mode to resize it); the old
            # height slider no longer fights the layout.
            self.bp_overlay.setVisible(self.v_bubblr_chk.isChecked())
            self.bp_overlay.setMinimumHeight(140)
            self.bp_overlay.setMaximumHeight(self._QWIDGET_MAX)
            self.v_bubblr_h.setEnabled(False)
            self.v_bmap_h.setEnabled(False)

    def _on_view_toggle(self, checked):
        self.view_box.setVisible(checked)
        self._save_view()

    def _on_view_changed(self, *_a):
        self._apply_view()
        self._save_view()

    def _on_view_reset(self):
        d = self._view_defaults()
        widgets = (self.v_preview_chk, self.v_editor_chk, self.v_table_chk,
                   self.v_fonts_chk, self.v_preview_h, self.v_editor_h,
                   self.v_table_h, self.v_fonts_h,
                   self.v_bubblr_chk, self.v_bubblr_h,
                   self.v_bmap_chk, self.v_bmap_h)
        for w in widgets:
            w.blockSignals(True)
        self.v_preview_chk.setChecked(d["preview_show"])
        self.v_preview_h.setValue(d["preview_h"])
        self.v_editor_chk.setChecked(d["editor_show"])
        self.v_editor_h.setValue(d["editor_h"])
        self.v_table_chk.setChecked(d["table_show"])
        self.v_table_h.setValue(d["table_h"])
        self.v_fonts_chk.setChecked(d["fonts_show"])
        self.v_fonts_h.setValue(d["fonts_h"])
        self.v_bubblr_chk.setChecked(d["bubblr_show"])
        self.v_bubblr_h.setValue(d["bubblr_h"])
        self.v_bmap_chk.setChecked(d["bmap_show"])
        self.v_bmap_h.setValue(d["bmap_h"])
        for w in widgets:
            w.blockSignals(False)
        self._apply_view()
        self._save_view()

    # -- actions --

    def _load_recents(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "recentFonts", "")
            return json.loads(raw) if raw else []
        except Exception:
            return []

    def _save_recents(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "recentFonts",
                json.dumps(self.font_picker.recents()),
            )
        except Exception:
            pass

    def _load_settings(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "settings", "")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def pad_pair(self):
        """(sideways, up-and-down) as fractions.

        A style saved before there were two only has the one number;
        `_apply_settings` puts it into both, so an old preset keeps
        doing exactly what it did.
        """
        return (self.pad_spin.value() / 100.0,
                self.pad_v_spin.value() / 100.0)

    def _all_rings(self):
        """Every ring the text has, innermost first.

        The Style tab owns the first two (its colour buttons and spin
        boxes); anything past that was added in the fill window and
        lives here. Put together on demand rather than stored twice.
        """
        rings = OL.normalise(
            OL.from_legacy(self._outline_color, self.outline_spin.value(),
                           self._outline2_color, self.outline2_spin.value())
            + list(getattr(self, "_extra_rings", [])))
        # hex all the way out: a style is saved as JSON, and a QColor in
        # it would be a file that cannot be written
        return [(c if isinstance(c, str) else c.name(), px)
                for c, px in rings]

    def _set_all_rings(self, rings):
        """Take a whole list back: the first two into the Style widgets,
        the rest into the store."""
        rings = OL.normalise(rings)
        c1, p1, c2, p2 = OL.to_legacy(rings)
        if c1 is not None:
            self._outline_color = QColor(c1)
            self.outline_spin.blockSignals(True)
            self.outline_spin.setValue(max(1, int(round(p1))))
            self.outline_spin.blockSignals(False)
        self._outline2_color = QColor(c2) if c2 is not None \
            else self._outline2_color
        self.outline2_spin.blockSignals(True)
        self.outline2_spin.setValue(max(0, int(round(p2))))
        self.outline2_spin.blockSignals(False)
        self._extra_rings = [(QColor(c).name() if not isinstance(c, str)
                              else c, px) for c, px in rings[2:]]
        self._update_outline_btn()

    def _collect_settings(self):
        return {
            "size": self.size_spin.value(),
            "pad": self.pad_spin.value(),
            "pad_v": self.pad_v_spin.value(),
            "spacing": self.spacing_spin.value(),
            "auto": self.auto_chk.isChecked(),
            "round": self.round_chk.isChecked(),
            "vertical": self.vertical_chk.isChecked(),
            "outline": self.outline_chk.isChecked(),
            "outline_w": self.outline_spin.value(),
            "outline2_w": self.outline2_spin.value(),
            "bold": self.bold_chk.isChecked(),
            "italic": self.italic_chk.isChecked(),
            "underline": self.underline_chk.isChecked(),
            "ligatures": self.liga_chk.isChecked(),
            "align": self.align_combo.currentData() or "center",
            "valign": self.valign_combo.currentData() or "middle",
            "case": self.case_combo.currentData() or "none",
            "tidy": self.tidy_chk.isChecked(),
            "comic": self.comic_chk.isChecked(),
            "crossbar_i": self.crossbar_chk.isChecked(),
            "color": self._color.name(),
            "outline_color": self._outline_color.name(),
            "outline2_color": self._outline2_color.name(),
            "shadow": self.shadow_chk.isChecked(),
            "shadow_x": self.shadow_x_spin.value(),
            "shadow_y": self.shadow_y_spin.value(),
            "shadow_color": self._shadow_color.name(),
            "hyphenate": self.hyph_chk.isChecked(),
            "hyph_lang": self.hyph_lang_combo.currentData() or "auto",
            # pattern-filled + soft (blurred) outline
            "outline_pattern_path": self._outline_pattern_path,
            "outline_pattern_krita": self._outline_pattern_krita_name,
            "outline_pattern_scale": self.outline_pattern_scale_spin.value(),
            "outline_pattern_target": (
                self.outline_pattern_target_combo.currentData() or "outline1"),
            "soft_outline": self.style_soft_chk.isChecked(),
            "soft_outline_pattern": self.style_soft_pattern_chk.isChecked(),
            "soft_outline_color": self._style_soft_color.name(),
            "soft_outline_w": self.style_soft_width_spin.value(),
            "soft_outline_blur": self.style_soft_blur_spin.value(),
            # the current selection-fill pattern (chosen, applied by hand)
            "fill_pattern_path": self._fill_pattern_path,
            "fill_pattern_krita": self._fill_pattern_krita_name,
            "fill_pattern_scale": self.fill_pattern_scale_spin.value(),
        }

    def _save_settings(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "settings", json.dumps(self._collect_settings()))
        except Exception:
            pass

    def _apply_settings(self, d):
        if not isinstance(d, dict) or not d:
            return
        try:
            if "size" in d:
                self.size_spin.setValue(int(d["size"]))
            if "pad" in d:
                self.pad_spin.setValue(int(d["pad"]))
                # a style from before the split says nothing about the
                # second axis: it meant the same on both
                self.pad_v_spin.setValue(int(d.get("pad_v", d["pad"])))
            if "spacing" in d:
                self.spacing_spin.setValue(int(d["spacing"]))
            if "auto" in d:
                self.auto_chk.setChecked(bool(d["auto"]))
            if "round" in d:
                self.round_chk.setChecked(bool(d["round"]))
            if "vertical" in d:
                self.vertical_chk.setChecked(bool(d["vertical"]))
            if "outline" in d:
                self.outline_chk.setChecked(bool(d["outline"]))
            if "outline_w" in d:
                self.outline_spin.setValue(int(d["outline_w"]))
            if "outline2_w" in d:
                self.outline2_spin.setValue(int(d["outline2_w"]))
            if "bold" in d:
                self.bold_chk.setChecked(bool(d["bold"]))
            if "italic" in d:
                self.italic_chk.setChecked(bool(d["italic"]))
            if "underline" in d:
                self.underline_chk.setChecked(bool(d["underline"]))
            if "ligatures" in d:
                self.liga_chk.setChecked(bool(d["ligatures"]))
            if d.get("case") in ("none", "upper", "lower"):
                self.case_combo.setCurrentIndex(
                    {"none": 0, "upper": 1, "lower": 2}[d["case"]])
            elif "caps" in d:                       # old presets/settings
                self.case_combo.setCurrentIndex(1 if d["caps"] else 0)
            if "tidy" in d:
                self.tidy_chk.setChecked(bool(d["tidy"]))
            if "comic" in d:
                self.comic_chk.setChecked(bool(d["comic"]))
            if "crossbar_i" in d:
                self.crossbar_chk.setChecked(bool(d["crossbar_i"]))
            self.crossbar_chk.setEnabled(self.comic_chk.isChecked())
            if d.get("align") in ("left", "center", "right"):
                idx = {"left": 0, "center": 1, "right": 2}[d["align"]]
                self.align_combo.setCurrentIndex(idx)
            if d.get("valign") in ("top", "middle", "bottom"):
                vidx = {"top": 0, "middle": 1, "bottom": 2}[d["valign"]]
                self.valign_combo.setCurrentIndex(vidx)
            if "color" in d:
                self._color = QColor(d["color"])
                self._update_color_btn()
            if "outline_color" in d:
                self._outline_color = QColor(d["outline_color"])
                self._update_outline_btn()
            if "outline2_color" in d:
                self._outline2_color = QColor(d["outline2_color"])
                self._update_outline2_btn()
            # pattern-filled + soft (blurred) outline
            if "outline_pattern_path" in d or "outline_pattern_krita" in d:
                self._outline_pattern_path = d.get("outline_pattern_path", "") or ""
                self._outline_pattern_krita_name = \
                    d.get("outline_pattern_krita", "") or ""
                self._outline_pattern_img = None
                self._update_outline_pattern_btn()
            if "outline_pattern_scale" in d:
                self.outline_pattern_scale_spin.setValue(
                    int(d["outline_pattern_scale"]))
            if "outline_pattern_target" in d:
                _ti = self.outline_pattern_target_combo.findData(
                    d["outline_pattern_target"])
                if _ti >= 0:
                    self.outline_pattern_target_combo.setCurrentIndex(_ti)
            if "soft_outline_color" in d:
                self._style_soft_color = QColor(d["soft_outline_color"])
                self._update_style_soft_btn()
            if "soft_outline_w" in d:
                self.style_soft_width_spin.setValue(int(d["soft_outline_w"]))
            if "soft_outline_blur" in d:
                self.style_soft_blur_spin.setValue(int(d["soft_outline_blur"]))
            if "soft_outline_pattern" in d:
                self.style_soft_pattern_chk.setChecked(
                    bool(d["soft_outline_pattern"]))
            if "soft_outline" in d:
                self.style_soft_chk.setChecked(bool(d["soft_outline"]))
            self._update_soft_enabled()
            # the chosen selection-fill pattern
            if "fill_pattern_path" in d or "fill_pattern_krita" in d:
                self._fill_pattern_path = d.get("fill_pattern_path", "") or ""
                self._fill_pattern_krita_name = d.get("fill_pattern_krita", "") or ""
                self._fill_pattern_img = None
                self._update_fill_pattern_btn()
            if "fill_pattern_scale" in d:
                self.fill_pattern_scale_spin.setValue(int(d["fill_pattern_scale"]))
            if "shadow" in d:
                self.shadow_chk.setChecked(bool(d["shadow"]))
            if "shadow_x" in d:
                self.shadow_x_spin.setValue(int(d["shadow_x"]))
            if "shadow_y" in d:
                self.shadow_y_spin.setValue(int(d["shadow_y"]))
            if "shadow_color" in d:
                self._shadow_color = QColor(d["shadow_color"])
                self._update_shadow_btn()
            if "hyphenate" in d:
                self.hyph_chk.setChecked(bool(d["hyphenate"]))
            if d.get("hyph_lang") in ("auto", "en", "de"):
                hidx = {"auto": 0, "en": 1, "de": 2}[d["hyph_lang"]]
                self.hyph_lang_combo.setCurrentIndex(hidx)
        except Exception:
            pass

    # -- presets: three levels (Manga -> Character -> style preset) --

    _CFG_KEYS = ("size", "font", "color", "align", "valign", "case",
                 "caps", "outline", "shadow", "spacing", "pad")

    def _is_cfg(self, d):
        return isinstance(d, dict) and any(k in d for k in self._CFG_KEYS)

    def _normalize(self, data):
        """Convert any old format into the 3-level structure
        {Manga: {Character: {Name: config}}}.
        - flat     {Name: config}                       -> default Manga/Character
        - 2-level  {Group: {Name: config}}              -> Group as Manga, default Character
        - 3-level  {Manga: {Character: {Name: config}}} -> unchanged
        """
        if not isinstance(data, dict) or not data:
            return {}
        md = self._tr("group_default")
        cd = self._tr("char_default")
        if any(self._is_cfg(v) for v in data.values()):
            return {md: {cd: {str(n): c for n, c in data.items()
                              if isinstance(c, dict)}}}
        two = False
        for v in data.values():
            if isinstance(v, dict) and any(self._is_cfg(vv) for vv in v.values()):
                two = True
                break
        if two:
            out = {}
            for g, presets in data.items():
                if isinstance(presets, dict):
                    out[str(g)] = {cd: {str(n): c for n, c in presets.items()
                                        if isinstance(c, dict)}}
            return out
        out = {}
        for m, chars in data.items():
            if not isinstance(chars, dict):
                continue
            out[str(m)] = {}
            for ch, presets in chars.items():
                if isinstance(presets, dict):
                    out[str(m)][str(ch)] = {str(n): c for n, c in presets.items()
                                            if isinstance(c, dict)}
        return out

    def _load_groups(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "presets", "")
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {}
        return self._normalize(data)

    def _load_trash(self):
        """The bin of deleted presets, as it was left."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "presetTrash", "")
        except Exception:               # noqa: BLE001
            raw = ""
        return PS.from_json(raw)

    def _save_groups(self):
        """Write the table - and bin whatever it no longer holds.

        The comparison is against the table that was written last, not
        against anything the delete action says, so every way a preset
        can disappear goes through here: the delete button, an import
        that overwrote a group, a reset, a rename gone wrong.
        """
        try:
            before = getattr(self, "_groups_written", None)
            if before is not None:
                binned = PS.drop(getattr(self, "_trash", []), before,
                                 self._groups)
                if binned != getattr(self, "_trash", []):
                    self._trash = binned
                    Krita.instance().writeSetting(
                        "typer_kr", "presetTrash", PS.to_json(binned))
                    self._refresh_trash()
            Krita.instance().writeSetting(
                "typer_kr", "presets", json.dumps(self._groups))
            self._groups_written = json.loads(json.dumps(self._groups))
        except Exception:
            pass

    def _save_trash(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "presetTrash", PS.to_json(self._trash))
        except Exception:               # noqa: BLE001
            pass
        self._refresh_trash()

    # --- the bin ---------------------------------------------------------

    def _refresh_trash(self):
        """(Re)fill the "Recently deleted" list in Setup."""
        if not hasattr(self, "trash_list"):
            return
        self.trash_list.clear()
        items = PS.newest_first(getattr(self, "_trash", []))
        for item in items:
            when = ""
            try:
                when = time.strftime("%d.%m. %H:%M",
                                      time.localtime(item["at"]))
            except Exception:           # noqa: BLE001
                pass
            where = " / ".join(x for x in (item.get("manga"),
                                           item.get("char")) if x)
            row = QListWidgetItem("%s   \u2014   %s   \u00b7   %s"
                                  % (item.get("name", ""), where, when))
            row.setData(Qt.ItemDataRole.UserRole, item)
            self.trash_list.addItem(row)
        self.trash_list.setVisible(bool(items))
        self.trash_empty.setVisible(not items)
        self.trash_restore_btn.setEnabled(bool(items))
        self.trash_clear_btn.setEnabled(bool(items))

    def on_trash_restore(self):
        """Put the chosen preset back where it came from."""
        row = self.trash_list.currentItem()
        if row is None:
            return
        item = row.data(Qt.ItemDataRole.UserRole)
        groups, how = PS.restore(self._groups, item)
        if how == "exists":
            if not self._confirm(
                    self._tr("trash_title"),
                    self._tr("trash_exists").format(
                        name=item.get("name", ""))):
                return
            groups, how = PS.restore(self._groups, item, overwrite=True)
        if how != "ok":
            self._set_status(self._tr("st_trash_fail"), error=True)
            return
        self._groups = groups
        self._trash = PS.forget(self._trash, item)
        self._save_groups()
        self._save_trash()
        self._refresh_groups_combo()
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._set_status(self._tr("st_trash_restored").format(
            name=item.get("name", "")))

    def on_trash_clear(self):
        if not getattr(self, "_trash", []):
            return
        if not self._confirm(
                self._tr("trash_title"),
                self._tr("trash_clear_ask").format(n=len(self._trash))):
            return
        self._trash = []
        self._save_trash()

    def _load_last_manga(self):
        """The manga/character worked on last session, so we reopen on it."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "lastManga", "")
            d = json.loads(raw) if raw else {}
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save_last_manga(self):
        """Remember the current manga/character as the one worked on last."""
        try:
            Krita.instance().writeSetting(
                "typer_kr", "lastManga",
                json.dumps({"group": self._group, "char": self._char}))
        except Exception:
            pass

    def _ensure_levels(self):
        """Ensure at least one Manga + one Character, and keep the selection valid."""
        if not self._groups:
            self._groups = {self._tr("group_default"): {}}
        if self._group not in self._groups:
            self._group = sorted(self._groups.keys(), key=lambda s: s.lower())[0]
        chars = self._groups[self._group]
        if not chars:
            chars[self._tr("char_default")] = {}
        if self._char not in chars:
            self._char = sorted(chars.keys(), key=lambda s: s.lower())[0]

    def _cur_chars(self):
        return self._groups.get(self._group, {})

    # ---- Text types ----
    def _tt_overrides(self):
        """The user's font per text type, if they picked one."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "ttFonts", "")
            d = json.loads(raw) if raw else {}
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _tt_font_labels(self):
        """{text type as the user sees it: the font set for it}.

        Only the docker can name a text type - a custom one is whatever the
        user called it - so the label is resolved here and the properties
        window only has to read it.
        """
        out = {}
        for tid, fam in (self._tt_overrides() or {}).items():
            if fam:
                out[self._tt_label(tid) or str(tid)] = str(fam)
        return out

    def _save_tt_overrides(self, d):
        try:
            Krita.instance().writeSetting("typer_kr", "ttFonts",
                                          json.dumps(d or {}))
        except Exception:
            pass

    # --- user-defined text types (persist in kritarc, survive updates) -----
    def _load_custom_types(self):
        """The user's own text types: [{id, label, font}, ...]. Empty on error."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "ttCustom", "")
            d = json.loads(raw) if raw else []
            return d if isinstance(d, list) else []
        except Exception:
            return []

    def _save_custom_types(self, types):
        try:
            Krita.instance().writeSetting("typer_kr", "ttCustom",
                                          json.dumps(types or []))
        except Exception:
            pass

    def _tt_label(self, tid):
        """Display name for a text type: the stored label for a custom type,
        else the built-in's translated name."""
        return TT.label(tid) or self._tr("tt_" + tid)

    def _rebuild_text_type_combo(self):
        """Repopulate the Style-tab text-type combo from the current catalogue
        (built-ins + custom), keeping the current selection if it still exists."""
        combo = self.text_type_combo
        prev = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(self._tr("tt_none"), "")
        for tid in TT.ids():
            combo.addItem(self._tt_label(tid), tid)
        idx = combo.findData(prev)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _add_custom_type(self, label, font, style=None):
        """Create a user text type, persist it, and make it appear everywhere at
        once. Returns its new id (or None if the name was empty).

        `style` is optional: pass a captured style dict (from _collect_preset,
        minus its font) to snapshot the current look; omit it for the neutral
        default look."""
        label = (label or "").strip()
        if not label:
            return None
        types = self._load_custom_types()
        entry = {"label": label, "font": (font or "").strip()}
        if isinstance(style, dict) and style:
            entry["style"] = style
        types.append(entry)
        # register_custom assigns the final (unique) ids; store those back so the
        # id stays stable across restarts and the font override can key on it.
        registered = TT.register_custom(types)
        self._save_custom_types(registered)
        self._rebuild_text_type_combo()
        return registered[-1]["id"] if registered else None

    def _remove_custom_type(self, tid):
        """Delete a user text type (and any font override keyed on it)."""
        types = [e for e in self._load_custom_types() if e.get("id") != tid]
        registered = TT.register_custom(types)
        self._save_custom_types(registered)
        ov = self._tt_overrides()
        if tid in ov:
            ov.pop(tid, None)
            self._save_tt_overrides(ov)
        self._rebuild_text_type_combo()

    def on_tt_fonts(self):
        dlg = TextTypeFontsDialog(self.widget(), self._tr,
                                  self._installed_families(),
                                  self._tt_overrides(), self)
        dlg.exec()
        self._save_tt_overrides(dlg.overrides())
        self._on_text_type_changed()          # the stand-in hint may be stale now

    def _installed_families(self):
        try:
            return list(font_families())
        except Exception:
            return []

    def _on_text_type_changed(self):
        """Show which face the chosen kind of text really wants."""
        tid = self.text_type_combo.currentData() or ""
        if not tid:
            self.text_type_hint.setText("")
            return
        want = TT.missing_font(tid, self._installed_families(),
                               self._tt_overrides())
        self.text_type_hint.setText(
            self._tr("tt_missing_font").format(font=want) if want else "")

    def on_text_type_apply(self):
        """Apply a whole kind of text (font + style) in one step."""
        tid = self.text_type_combo.currentData() or ""
        if not tid:
            self._set_status(self._tr("st_tt_pick"), error=True)
            return
        style = TT.style_for(tid, self._installed_families(),
                             self._tt_overrides())
        if not style:
            return
        self._apply_preset(style)
        self._set_status(self._tr("st_tt_applied").format(
            name=self._tt_label(tid)))

    def _on_g_client_edited(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "gClientId", self.g_client_edit.text().strip())
        except Exception:
            pass

    def _cur_presets(self):
        return self._cur_chars().get(self._char, {})

    def _collect_preset(self):
        p = self._collect_settings()
        p["font"] = self.font_picker.currentFamily() or ""
        return p

    def _apply_preset(self, p):
        if not isinstance(p, dict):
            return
        self._apply_settings(p)
        fam = p.get("font")
        if fam:
            self.font_picker.setCurrentFamily(fam)
        self._on_outline_toggle()
        self._on_shadow_toggle()
        self._on_auto_toggle()

    # ---- Manga level ----
    def _refresh_groups_combo(self, select=None):
        self._ensure_levels()
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        for g in sorted(self._groups.keys(), key=lambda s: s.lower()):
            self.group_combo.addItem(g, g)
        target = select or self._group
        idx = self.group_combo.findData(target)
        if idx >= 0:
            self.group_combo.setCurrentIndex(idx)
            self._group = target
        self.group_combo.blockSignals(False)

    def _on_group_selected(self):
        g = self.group_combo.currentData()
        if g is not None and g in self._groups:
            self._group = g
            self._char = ""
            self._refresh_chars_combo()
            self._refresh_presets_combo()
            self._save_last_manga()

    def on_group_new(self):
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("group_new_dlg"),
            self._tr("group_name_prompt"))
        if not ok:
            return
        name = name.strip()
        if not name:
            self._set_status(self._tr("st_group_name_empty"), error=True)
            return
        if name not in self._groups:
            self._groups[name] = {self._tr("char_default"): {}}
        self._group = name
        self._char = ""
        self._save_groups()
        self._save_last_manga()
        self._refresh_groups_combo(select=name)
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._set_status(self._tr("st_group_saved").format(name=name))

    def on_group_delete(self):
        g = self.group_combo.currentData()
        if g is None or g not in self._groups:
            self._set_status(self._tr("st_group_none"), error=True)
            return
        del self._groups[g]
        if self._main_chars_map.pop(g, None) is not None:
            self._save_main_chars()
        LP.drop_keybinds(self._keybinds, g)
        self._save_keybinds()
        self._char = ""
        self._ensure_levels()
        self._save_groups()
        self._refresh_groups_combo()
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._set_status(self._tr("st_group_deleted").format(name=g))

    # ---- Character level ----
    def _refresh_chars_combo(self, select=None):
        """Rebuild the character dropdown: main characters on top (starred),
        a separator, then the rest. Item data stays the plain name, so
        everything that looks a character up is unaffected."""
        self._ensure_levels()
        self.char_combo.blockSignals(True)
        self.char_combo.clear()
        main, rest = LP.sort_characters(self._cur_chars().keys(),
                                        self._main_chars())
        for ch in main:
            self.char_combo.addItem("★ " + ch, ch)
        if main and rest:
            self.char_combo.insertSeparator(self.char_combo.count())
        for ch in rest:
            self.char_combo.addItem(ch, ch)
        target = select or self._char
        idx = self.char_combo.findData(target)
        if idx >= 0:
            self.char_combo.setCurrentIndex(idx)
            self._char = target
        self.char_combo.blockSignals(False)

    def _on_char_selected(self):
        ch = self.char_combo.currentData()
        if ch is not None and ch in self._cur_chars():
            self._char = ch
            self._apply_default_preset()   # auto-select the default style
            self._save_last_manga()

    def on_char_new(self):
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("char_new_dlg"),
            self._tr("char_name_prompt"))
        if not ok:
            return
        name = name.strip()
        if not name:
            self._set_status(self._tr("st_char_name_empty"), error=True)
            return
        self._ensure_levels()
        if name not in self._groups[self._group]:
            self._groups[self._group][name] = {}
        self._char = name
        self._save_groups()
        self._save_last_manga()
        self._refresh_chars_combo(select=name)
        self._refresh_presets_combo()
        self._set_status(self._tr("st_char_saved").format(name=name))

    def on_char_delete(self):
        ch = self.char_combo.currentData()
        if ch is None or ch not in self._cur_chars():
            self._set_status(self._tr("st_char_none"), error=True)
            return
        del self._groups[self._group][ch]
        self._forget_main_char(ch)
        LP.drop_keybinds(self._keybinds, self._group, ch)
        self._save_keybinds()
        self._char = ""
        self._ensure_levels()
        self._save_groups()
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._set_status(self._tr("st_char_deleted").format(name=ch))

    # ---- style preset level ----
    def _refresh_presets_combo(self, select=None):
        """Rebuild the preset dropdown. Character mode lists the current
        character's presets (item data = name); simple mode lists every preset
        of the manga (item data = (character, name), duplicate names get a
        '(Character)' suffix). A bound key is shown after the label, which is
        the only place the bindings of a manga can be read at a glance."""
        keyed = self._keyed_label
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem(self._tr("preset_none"), None)
        if self._by_char():
            for name in sorted(self._cur_presets().keys(),
                               key=lambda s: s.lower()):
                self.preset_combo.addItem(keyed(name, self._char, name), name)
        else:
            # simple mode lists every character's presets in one dropdown, so
            # the main characters' styles go to the top of it
            mains = self._main_chars()
            prev_main = None
            for label, ch, name in LP.flatten_presets(self._cur_chars(), mains):
                is_main = self._is_main_char(ch)
                if prev_main and not is_main:
                    self.preset_combo.insertSeparator(self.preset_combo.count())
                prev_main = is_main
                self.preset_combo.addItem(
                    keyed("★ " + label if is_main else label, ch, name),
                    (ch, name))
        if select is not None:
            # manual match: findData compares QVariants, which is unreliable
            # for python tuples
            for i in range(self.preset_combo.count()):
                if self.preset_combo.itemData(i) == select:
                    self.preset_combo.setCurrentIndex(i)
                    break
        self.preset_combo.blockSignals(False)
        # the key field follows whatever ended up selected; the bindings
        # themselves need no rebuild - the key hook reads them live
        self._sync_preset_key_edit()

    def _keyed_label(self, label, char, name):
        """`label` with its bound key appended, if it has one."""
        key = LP.keybind_for(self._keybinds, self._group, char, name)
        return "%s  [%s]" % (label, key) if key else label

    def _on_preset_selected(self):
        ch, name = self._preset_ref(self.preset_combo.currentData())
        self._sync_preset_key_edit()   # the key field follows the selection
        presets = self._cur_chars().get(ch, {})
        if name and name in presets:
            self._apply_preset(presets[name])
            self._record_preset_usage(self._group, ch, name)
            self._save_last_manga()
            self._set_status(self._tr("st_preset_applied").format(name=name))

    # ---- is there a newer one? ----
    def _load_update_on(self):
        try:
            return Krita.instance().readSetting(
                "typer_kr", "updateCheck", "true") != "false"
        except Exception:
            return True

    def _on_update_toggle(self, checked):
        try:
            Krita.instance().writeSetting("typer_kr", "updateCheck",
                                          "true" if checked else "false")
        except Exception:
            pass
        if checked:
            self._start_update_check(force=True)
        else:
            self._show_update(None)

    def _start_update_check(self, force=False):
        """Ask the repository, at most once a day, on a worker thread."""
        if not self._load_update_on():
            return
        app = Krita.instance()
        try:
            last = app.readSetting("typer_kr", "updateChecked", "")
            seen = (app.readSetting("typer_kr", "updateLatest", "") or "").strip()
        except Exception:
            last, seen = "", ""
        if seen:
            self._show_update(seen)     # yesterday's answer, shown at once
        if not force and not UPD.due(last, time.time()):
            return
        if self._update_probe is not None:
            return                      # one in flight is enough
        self._update_probe = UpdateProbe(self)
        self._update_probe.answered.connect(self._on_update_answer)
        self._update_probe.start()

    def _on_update_answer(self, latest):
        """Back on the UI thread with the published version, or "" for no answer.

        A failed check is not reported: there is nothing the user could do
        about their network from here, and nothing is broken. The timestamp is
        only written on an answer, so a dead connection means it tries again
        next time rather than going quiet for a day.
        """
        self._update_probe = None
        if not latest:
            return
        try:
            app = Krita.instance()
            app.writeSetting("typer_kr", "updateChecked", str(int(time.time())))
            app.writeSetting("typer_kr", "updateLatest", latest)
        except Exception:
            pass
        self._show_update(latest)

    def _show_update(self, latest):
        """Put the answer next to the build stamp, as a link, or clear it."""
        label = getattr(self, "update_lbl", None)
        if label is None:
            return
        if latest and UPD.is_newer(latest, VERSION):
            label.setText(
                '<a href="%s" style="color:#e8a33d">%s</a>'
                % (UPD.PROJECT_URL,
                   self._tr("st_update_available").format(version=latest)))
            label.setToolTip(self._tr("update_tip"))
            label.setVisible(True)
        else:
            label.clear()
            label.setVisible(False)

    # ---- what's new after an update ----
    def _load_whatsnew_on(self):
        try:
            return Krita.instance().readSetting(
                "typer_kr", "whatsNewOn", "true") != "false"
        except Exception:
            return True

    def _on_whatsnew_toggle(self, checked):
        try:
            Krita.instance().writeSetting("typer_kr", "whatsNewOn",
                                          "true" if checked else "false")
        except Exception:
            pass

    #: Settings that only exist once TypeR has actually been used. Any of them
    #: is proof this is an update rather than a first install.
    _USED_BEFORE_KEYS = ("presets", "sessions", "settings", "lastManga",
                         "tabOrder", "panelTabs", "fontFavorites")

    #: the tabs a brand-new installation starts without. They are good
    #: features; they are not the first thing anybody needs, and ten tabs
    #: on the first morning is the single loudest reason this is called
    #: harder to use than the tool it is modelled on. Each is one tick in
    #: Setup away.
    _TABS_OFF_AT_FIRST = ("enableBubblr", "enableBatch", "enableSfx",
                          "enableSwap", "enableGiongo")
    #: ...and the marker that says this installation has already been
    #: asked the question, so an old hand is never quietly stripped of a
    #: tab they have been using for months.
    _TAB_DEFAULTS_KEY = "tabDefaultsV3"

    def _used_typer_before(self):
        """Has this installation ever run TypeR? Anything stored says yes."""
        app = Krita.instance()
        for key in self._USED_BEFORE_KEYS:
            try:
                if (app.readSetting("typer_kr", key, "") or "").strip():
                    return True
            except Exception:                       # noqa: BLE001
                pass
        return False

    def _keep_old_tab_defaults(self):
        """Write the old defaults down for anybody who already had them.

        Turning a default off is invisible to whoever set it by hand and
        brutal to everybody else: tabs they have used for months would
        simply be gone after an update, with nothing saying why. So the
        first time this version runs, an installation that has used TypeR
        before has the old answer written out explicitly - which is what
        it would have said if anyone had asked it. A fresh one has
        nothing written, and gets the new, quieter start.
        """
        try:
            app = Krita.instance()
            if (app.readSetting("typer_kr", self._TAB_DEFAULTS_KEY, "")
                    or "").strip():
                return
            if self._used_typer_before():
                for key in self._TABS_OFF_AT_FIRST:
                    if not (app.readSetting("typer_kr", key, "") or "").strip():
                        app.writeSetting("typer_kr", key, "true")
            app.writeSetting("typer_kr", self._TAB_DEFAULTS_KEY, "done")
        except Exception:                           # noqa: BLE001
            pass        # a default is not worth breaking the docker over

    def _whatsnew_baseline(self):
        """Which version counts as "already announced" when none is recorded.

        An installation that predates this feature has nothing recorded, and
        that very update is the one worth announcing - so anything else TypeR
        has ever stored counts as proof there was a previous version, and the
        baseline is "nothing seen". A genuinely fresh install has none of it
        and starts quiet instead of greeting a first-time user with release
        notes.
        """
        app = Krita.instance()
        for key in self._USED_BEFORE_KEYS:
            try:
                if (app.readSetting("typer_kr", key, "") or "").strip():
                    return ""                 # used before -> show everything
            except Exception:
                pass
        return VERSION                        # fresh install -> show nothing

    def _whatsnew_due(self):
        """What there is to announce, in the interface language, newest first.

        Also records this version as announced - including when the box is
        switched off, so turning it back on later does not produce a pile of
        old news. Kept apart from showing it so the decision can be tested
        without opening a modal dialog.
        """
        try:
            app = Krita.instance()
            seen = (app.readSetting("typer_kr", "seenVersion", "") or "").strip()
            if not seen:
                seen = self._whatsnew_baseline()
            entries = WN.entries_since(seen, VERSION)
            app.writeSetting("typer_kr", "seenVersion", VERSION)
        except Exception:
            return []
        if not entries or not self._load_whatsnew_on():
            return []
        return WN.lines_for(entries, self._lang)

    def _first_run_due(self):
        """True exactly once, for an installation that has never run TypeR.

        The same evidence the release notes go by: anything TypeR has
        ever stored means there was a previous version, and somebody who
        has used it does not need to be told that it has keys.

        Only decided here - writing it down happens when the window
        actually goes up, in _maybe_greet. The two are far apart in time
        because the greeting waits for a canvas, and a session that
        never opens a document must not quietly eat its own greeting.

        The word "again" in that setting asks for it once more. Without
        it the greeting is the one thing in TypeR that nobody who has
        TypeR can ever look at, which also means nobody can check it:

            Krita.instance().writeSetting("typer_kr", "greeted", "again")
        """
        try:
            app = Krita.instance()
            seen = (app.readSetting("typer_kr", "greeted", "") or "").strip()
            if seen == GREET_AGAIN:
                return True                       # asked for on purpose
            if seen:
                return False
            return not self._used_typer_before()  # an old hand is not new
        except Exception:                           # noqa: BLE001
            return False

    def _show_greeting(self, key_text):
        """Put the greeting on screen; True if they asked for the list.

        A seam, like _confirm: headless, a modal dialog is an access
        violation, so the tests answer this instead of opening it.
        """
        dlg = FirstRunDialog(self.widget(), self._tr, key_text)
        dlg.exec()
        wants = dlg.wants_keys()
        dlg.deleteLater()
        return wants

    def _maybe_greet(self):
        """The hello, if this installation is new. True when it was shown."""
        if not getattr(self, "_greet_due", False):
            return False
        self._greet_due = False                   # once, whatever happens next
        try:
            Krita.instance().writeSetting("typer_kr", "greeted", VERSION)
        except Exception:                           # noqa: BLE001
            pass
        key = native_key_text(
            (self._builtin_keys or {}).get("open_font_search", "Ctrl+Space"))
        if self._show_greeting(key):
            self.show_keys_panel()
        return True

    def show_keys_panel(self):
        """Bring the hotkey list into view, wherever the user keeps it.

        The panel can have been dragged into another tab, collapsed, or
        pulled out into a window of its own, and the greeting promised a
        list either way.
        """
        pid = "keys_overview"
        box = self._panels.get(pid)
        self.raise_()                 # TypeR may be tabbed behind another
        if pid in self._detached:
            win = box.window() if box is not None else None
            if win is not None:
                win.raise_()
            return True
        if not self._show_tab(self._panel_tab.get(pid, "setup")):
            return False
        toggle = getattr(self, "keys_toggle", None)
        if toggle is not None and not toggle.isChecked():
            toggle.setChecked(True)               # a shut drawer is no answer
        area = self.main_tabs.currentWidget()
        if box is not None and isinstance(area, QScrollArea):
            area.ensureWidgetVisible(box)
        return True

    def _notices_ready(self):
        """Is there anything on screen for a notice to stand in front of?

        Krita starts on a start screen: no document, and the dockers are
        not shown yet. A greeting there floats over nothing, and its
        "show me the keys" button moves a tab nobody can see - measured,
        and the reason this check started existing.

        A canvas existing is not the same as somebody being free to look
        at something, though. The next thing measured was the greeting
        arriving on top of the "Create new document" dialog, in the
        middle of filling it in. So: the docker on screen, no dialog
        waiting for an answer, and Krita actually in front - a window
        that takes the focus while its owner is in another application
        is not a greeting, it is a theft.
        """
        try:
            body = self.widget()
            if body is None or not body.isVisible():
                return False
            if QApplication.activeModalWidget() is not None:
                return False        # they are answering something already
            top = self.window()
            if top is None or not top.isActiveWindow():
                return False        # Krita is not even the front window
        except Exception:                           # noqa: BLE001
            return False
        try:
            win = Krita.instance().activeWindow()
            return win is not None and win.activeView() is not None
        except Exception:                           # noqa: BLE001
            return True        # the docker is on screen; that will do

    def _startup_notices(self):
        """What the docker says of its own accord, once it is up.

        A fresh installation gets the greeting and nothing else: it has
        no news to hear, and two windows at the first start is one too
        many. The news is still *asked* for, because asking is what
        records this version as announced - otherwise the second start
        would hand a brand-new user the whole changelog.

        Called from two directions - the timer at start-up and the first
        canvas - so it is written to be harmless twice.
        """
        if not getattr(self, "_notices_pending", False):
            return
        if not self._notices_ready():
            # canvasChanged brings us back when a document arrives, but
            # nothing calls back when a dialog is simply closed - so ask
            # again in a moment. The timer stops of its own accord: this
            # runs only while something is still pending.
            try:
                self._whatsnew_timer.start(NOTICE_RETRY_MS)
            except Exception:                       # noqa: BLE001
                pass
            return
        self._notices_pending = False
        greeted = self._maybe_greet()
        sections = self._whatsnew_due()
        if greeted or not sections:
            return
        dlg = WhatsNewDialog(self.widget(), self._tr, VERSION, sections)
        dlg.exec()
        if not dlg.keep_showing():
            self.whatsnew_chk.setChecked(False)    # also writes the setting
        dlg.deleteLater()

    # ---- preset keybinds ----
    def _load_keybinds(self):
        """{manga: {key: [character, preset]}} from the settings."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "presetKeys", "")
            return LP.clean_keybinds(json.loads(raw) if raw else {})
        except Exception:
            return {}

    def _save_keybinds(self):
        # the Setup tab lists them, so it has to hear about a change
        self._refresh_keys_table()
        try:
            Krita.instance().writeSetting("typer_kr", "presetKeys",
                                          json.dumps(self._keybinds))
        except Exception:
            pass

    def _sync_preset_key_edit(self):
        """Show the selected preset's key (blank when it has none)."""
        edit = getattr(self, "preset_key_edit", None)
        if edit is None:
            return
        ch, name = self._preset_ref(self.preset_combo.currentData())
        key = LP.keybind_for(self._keybinds, self._group, ch, name)
        edit.set_combo(key)
        edit.setEnabled(bool(name))

    def _on_preset_key_edited(self):
        """Bind what was pressed to the preset currently on screen."""
        ch, name = self._preset_ref(self.preset_combo.currentData())
        if not name:
            self._sync_preset_key_edit()
            self._set_status(self._tr("st_preset_none"), error=True)
            return
        # whatever combination the field recorded
        key = self.preset_key_edit.combo().strip()
        if not key:
            # editingFinished also fires on a plain focus loss, so an empty
            # field is only an unbind when there was something to unbind
            if LP.keybind_for(self._keybinds, self._group, ch, name):
                self.on_preset_key_clear()
            return
        # Anything that already answers to this key: one of TypeR's own
        # (which would eat the key before the preset ever saw it) or another
        # preset of THIS manga. Another manga's preset is left alone.
        owner = self.key_owner(key, skip_preset=(ch, name),
                               manga=self._group)
        if owner is not None:
            if not self.ask_take_key(key, owner):
                self._sync_preset_key_edit()
                return
            self.free_key(owner)
        taken = LP.keybind_target(self._keybinds, self._group, key)
        LP.set_keybind(self._keybinds, self._group, key, ch, name)
        self._save_keybinds()
        self._refresh_presets_combo(
            select=name if self._by_char() else (ch, name))
        if taken[1] and taken != (ch, name):
            self._set_status(self._tr("st_key_moved").format(
                key=key, old=taken[1], name=name))
        else:
            self._set_status(self._tr("st_key_set").format(key=key, name=name))

    def on_preset_key_clear(self):
        ch, name = self._preset_ref(self.preset_combo.currentData())
        if not name:
            self._sync_preset_key_edit()
            return
        LP.set_keybind(self._keybinds, self._group, "", ch, name)
        self._save_keybinds()
        self._refresh_presets_combo(
            select=name if self._by_char() else (ch, name))
        self._set_status(self._tr("st_key_cleared").format(name=name))

    def _install_key_hook(self):
        """Start watching Krita's keys for this docker's preset bindings."""
        if self._key_hook is not None:
            return
        app = QApplication.instance()
        if app is None:
            return                                  # no GUI (import-time only)
        self._key_hook = PresetKeyHook(self)
        app.installEventFilter(self._key_hook)

    # --- the Setup tab's two lists -----------------------------------------
    def all_hotkeys(self):
        """[(key, what it does, where it applies)] - every key TypeR takes.

        TypeR's own first, then the preset bindings grouped by manga. A
        preset key belongs to its manga, so the same key really can mean
        two things and the third column is the one that says which.
        """
        rows = []
        for _combo, method, label in BUILTIN_KEYS:
            rows.append((self._builtin_keys.get(method, _combo),
                         self._tr(label), self._tr("keys_builtin"), method))
        for manga in sorted(self._keybinds or {}, key=lambda s: s.lower()):
            per = self._keybinds.get(manga) or {}
            for combo in sorted(per, key=lambda s: s.lower()):
                ref = per[combo]
                if not isinstance(ref, (list, tuple)) or len(ref) < 2:
                    continue
                char, preset = ref[0], ref[1]
                what = ("%s \u00b7 %s" % (char, preset)) if char else preset
                rows.append((combo, what, manga, None))
        return rows

    @staticmethod
    def _fit_table_height(table, cap=260):
        """As tall as its rows, and no taller than `cap`.

        A list of five hotkeys should not leave 150 px of empty grid in a
        docker where every pixel is somebody's canvas.
        """
        head = table.horizontalHeader().height()
        # a hidden row still reports its height, and a filtered list that
        # keeps the height of the unfiltered one is just empty grid
        rows = sum(table.rowHeight(r) for r in range(table.rowCount())
                   if not table.isRowHidden(r))
        table.setFixedHeight(min(cap, head + rows + 4))

    def _refresh_keys_table(self):
        """Rebuild the hotkey list. Cheap, so it runs whenever it might
        have changed rather than trying to work out whether it did."""
        table = getattr(self, "keys_table", None)
        if table is None:
            return
        rows = self.all_hotkeys()
        # what the search matches against, one string per row, kept beside
        # the table because column 0 is a widget and has no text to read
        self._keys_haystack = [
            " ".join((key, native_key_text(key), what, where)).lower()
            for key, what, where, _m in rows]
        table.setHorizontalHeaderLabels([self._tr("keys_col_key"),
                                         self._tr("keys_col_what"),
                                         self._tr("keys_col_where")])
        table.setRowCount(len(rows))
        for r, (key, what, where, method) in enumerate(rows):
            for c, text in enumerate((native_key_text(key), what, where)):
                if c == 0 and method:
                    # TypeR's own keys are editable in place, with the same
                    # field the preset keys use
                    field = KeyChordEdit()
                    field.set_combo(key)
                    field.setToolTip(self._tr("keys_rebind_tip"))
                    field.chordRecorded.connect(
                        lambda _m=method, _f=field:
                        self._on_builtin_key_recorded(_m, _f))
                    table.setCellWidget(r, c, field)
                    continue
                it = QTableWidgetItem(text)
                if c == 0:
                    f = QFont(it.font())
                    f.setBold(True)
                    it.setFont(f)
                table.setItem(r, c, it)
        self._filter_keys_table()

    def _filter_keys_table(self):
        """Show the rows that match what is in the search field."""
        table = getattr(self, "keys_table", None)
        if table is None:
            return
        hay = getattr(self, "_keys_haystack", [])
        field = getattr(self, "keys_search", None)
        terms = ((field.text() if field is not None else "")
                 or "").lower().split()
        shown = 0
        for r in range(table.rowCount()):
            text = hay[r] if r < len(hay) else ""
            hide = bool(terms) and not all(t in text for t in terms)
            table.setRowHidden(r, hide)
            if not hide:
                shown += 1
        self._fit_table_height(table)
        total = table.rowCount()
        if terms:
            self.keys_hint.setText(
                self._tr("keys_found").format(n=shown, total=total)
                if shown else self._tr("keys_free"))
            return
        only_builtin = total <= len(BUILTIN_KEYS)
        self.keys_hint.setText(
            self._tr("keys_hint")
            + ("  " + self._tr("keys_none") if only_builtin else ""))

    def _refresh_credits_table(self):
        """Fill the credits from `credits.py` - no decisions here."""
        table = getattr(self, "credits_table", None)
        if table is None:
            return
        rows = CR.rows(self._tr)
        table.setHorizontalHeaderLabels([self._tr("cr_col_feature"),
                                         self._tr("cr_col_idea"),
                                         self._tr("cr_col_code")])
        table.setRowCount(len(rows))
        for r, (feature, idea, code) in enumerate(rows):
            for c, text in enumerate((feature, idea, code)):
                table.setItem(r, c, QTableWidgetItem(text))
        table.resizeRowsToContents()
        self._fit_table_height(table, cap=320)
        self.credits_note.setText(self._tr("cr_note"))
        self.credits_people.setText("\n".join(
            "%s \u2014 %s" % (name, what) for (name, what)
            in CR.people(self._tr)))

    # --- TypeR's own keys, as the user bound them --------------------------
    def _load_builtin_keys(self):
        """{method: combination} - the defaults, with the user's on top."""
        out = dict((m, c) for (c, m, _k) in BUILTIN_KEYS)
        try:
            raw = Krita.instance().readSetting("typer_kr", "builtinKeys", "")
            saved = json.loads(raw) if raw else {}
            if isinstance(saved, dict):
                for method, combo in saved.items():
                    if method in out and isinstance(combo, str) and combo:
                        out[method] = combo
        except Exception:                           # noqa: BLE001
            pass
        return out

    def _save_builtin_keys(self):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "builtinKeys", json.dumps(self._builtin_keys))
        except Exception:                           # noqa: BLE001
            pass
        self._refresh_keys_table()

    def key_owner(self, combo, skip_method=None, skip_preset=None,
                  manga=None):
        """Who already has `combo`, or None.

        Returns a dict: `kind` ("builtin" or "preset"), `what` it does,
        `where` that is, and what it takes to free it - `method` for one of
        TypeR's own keys, `manga` and `key` for a preset binding.

        `skip_method` / `skip_preset` leave the binding being edited out of
        the search, so re-recording the key a thing already has is not a
        collision with itself. `manga` limits the preset search to one
        series: a preset key belongs to its manga, and the same key in
        another series is not a clash but the whole idea.
        """
        combo = (combo or "").strip()
        if not combo:
            return None
        for method, bound in (self._builtin_keys or {}).items():
            if bound == combo and method != skip_method:
                label = next((k for (_c, m, k) in BUILTIN_KEYS
                              if m == method), method)
                return {"kind": "builtin", "method": method,
                        "what": self._tr(label),
                        "where": self._tr("keys_builtin")}
        for name, per in (self._keybinds or {}).items():
            if manga is not None and name != manga:
                continue
            ref = (per or {}).get(combo)
            if not (isinstance(ref, (list, tuple)) and len(ref) >= 2):
                continue
            if skip_preset and tuple(ref[:2]) == tuple(skip_preset):
                continue
            what = ("%s \u00b7 %s" % (ref[0], ref[1])) if ref[0] else ref[1]
            return {"kind": "preset", "manga": name, "key": combo,
                    "what": what, "where": name}
        return None

    def ask_take_key(self, combo, owner):
        """Say what the key already does and ask whether to move it.

        The message is the whole point of the feature: a key that is quietly
        refused looks broken, and one that is quietly stolen is worse.
        """
        return self._confirm(
            self._tr("keys_taken_title"),
            self._tr("keys_taken_ask").format(
                key=native_key_text(combo), what=owner["what"],
                where=owner["where"]))

    def free_key(self, owner):
        """Take the key away from whoever has it, so it can be given away."""
        if owner["kind"] == "builtin":
            self._builtin_keys[owner["method"]] = ""
            self._save_builtin_keys()
        else:
            per = (self._keybinds or {}).get(owner["manga"]) or {}
            per.pop(owner["key"], None)
            self._save_keybinds()

    def _on_builtin_key_recorded(self, method, field):
        """A new combination was pressed into one of TypeR's own fields."""
        combo = (field.combo() or "").strip()
        if not combo or combo == self._builtin_keys.get(method):
            self._refresh_keys_table()
            return
        owner = self.key_owner(combo, skip_method=method)
        if owner is not None:
            if not self.ask_take_key(combo, owner):
                self._refresh_keys_table()  # puts the old one back on screen
                return
            self.free_key(owner)
            self._set_status(self._tr("keys_freed").format(
                key=native_key_text(combo), what=owner["what"]))
        self._builtin_keys[method] = combo
        self._save_builtin_keys()
        self._set_status(self._tr("keys_bound").format(
            key=native_key_text(combo)))

    def reset_builtin_keys(self):
        """Back to the keys the plugin ships with."""
        self._builtin_keys = dict((m, c) for (c, m, _k) in BUILTIN_KEYS)
        self._save_builtin_keys()
        self._set_status(self._tr("keys_reset"))

    # --- TypeR's own keys --------------------------------------------------
    def _builtin_key(self, ev):
        """The method this key event calls, or None.

        Guarded the same way the preset keys are: nothing fires while the
        docker is gone, and nothing fires into a field that is recording a
        binding. A typing field is not guarded against here - these keys all
        carry a modifier, which is what tells a shortcut from typing.
        """
        win = self.window()
        if win is None or not win.isVisible():
            return None
        if in_key_recorder(QApplication.focusWidget()):
            return None
        combo = combo_string(ev, [ev.key()])
        for method, bound in (self._builtin_keys or {}).items():
            if bound == combo:
                return getattr(self, method, None)
        return None

    def _load_search_preview(self):
        """Is the font search drawing each row in its own font?"""
        try:
            return Krita.instance().readSetting(
                "typer_kr", "fontSearchPreview", "true") == "true"
        except Exception:                           # noqa: BLE001
            return True

    def _save_search_preview(self, on):
        try:
            Krita.instance().writeSetting("typer_kr", "fontSearchPreview",
                                          "true" if on else "false")
        except Exception:                           # noqa: BLE001
            pass

    # --- the outlines, by key --------------------------------------------

    def toggle_outline(self):
        """The outline on or off, without opening its dialog."""
        self.outline_chk.toggle()
        self._set_status(self._tr(
            "st_outline_on" if self.outline_chk.isChecked()
            else "st_outline_off"))

    def _nudge_outline(self, spin, step, what):
        """Move one outline's width by `step`, and say where it landed."""
        if spin is None:
            return
        was = spin.value()
        now = max(spin.minimum(), min(spin.maximum(), was + step))
        if now == was:
            return
        spin.setValue(now)
        self._set_status(self._tr(what).format(px=now))

    def outline_wider(self):
        self._nudge_outline(self.outline_spin, OUTLINE_STEP, "st_outline_w")

    def outline_narrower(self):
        self._nudge_outline(self.outline_spin, -OUTLINE_STEP, "st_outline_w")

    def toggle_outline2(self):
        """The second outline has no switch of its own: 0 is off.

        So the toggle has to remember the width it is switching away
        from, or switching it back on would land on a number nobody
        chose.
        """
        spin = getattr(self, "outline2_spin", None)
        if spin is None:
            return
        if spin.value() > 0:
            self._outline2_was = spin.value()
            spin.setValue(0)
            self._set_status(self._tr("st_outline2_off"))
            return
        back = getattr(self, "_outline2_was", 0) or OUTLINE2_DEFAULT
        spin.setValue(min(spin.maximum(), back))
        self._set_status(self._tr("st_outline2_w").format(px=spin.value()))

    def outline2_wider(self):
        self._nudge_outline(getattr(self, "outline2_spin", None),
                            OUTLINE_STEP, "st_outline2_w")

    def outline2_narrower(self):
        self._nudge_outline(getattr(self, "outline2_spin", None),
                            -OUTLINE_STEP, "st_outline2_w")

    def _preset_key_map(self):
        """{(manga, character, preset): key} - spelled for this machine.

        The font window shows these as a preset's tooltip, and how a key
        is written is this file's business: Ctrl here is Strg there.
        """
        out = {}
        for manga, per in (getattr(self, "_keybinds", {}) or {}).items():
            for combo, ref in (per or {}).items():
                if not isinstance(ref, (list, tuple)) or len(ref) < 2:
                    continue
                out[(str(manga), str(ref[0] or ""), str(ref[1]))] = \
                    native_key_text(combo)
        return out

    def open_font_search(self):
        """Type a few letters, press Enter, the font is on the text.

        Favourites come first: the Fonts tab is where the fonts worth having
        already are, and a list of three thousand families is a worse answer
        to "which font" than the twenty you starred.
        """
        try:
            fams = sorted(font_families())
        except Exception:                           # noqa: BLE001
            fams = []
        favs = []
        panel = getattr(self, "fonts_panel", None)
        if panel is not None:
            try:
                favs = list(panel._store.fonts())
            except Exception:                       # noqa: BLE001
                favs = []
        low = set(f.lower() for f in favs)
        ordered = favs + [f for f in fams if f.lower() not in low]
        if not ordered:
            self._set_status(self._tr("st_no_fonts"), error=True)
            return
        # imported here, like the panel itself: a failure to build the
        # Fonts tab must not take the rest of the docker with it
        from .fontfav_ui import FontSearchDialog
        dlg = FontSearchDialog(self.widget(), self._tr, ordered, stars=low,
                               title_key="key_font_search",
                               preview=self._load_search_preview(),
                               on_preview=self._save_search_preview,
                               panel=panel,
                               presets=getattr(self, "_groups", {}),
                               preset_keys=self._preset_key_map())
        if panel is not None:
            dlg.take_panel()
        try:
            family, ok = dlg.run()
        finally:
            # back into the Fonts tab whichever way the window went away,
            # and before the window itself is gone
            if panel is not None:
                dlg.give_panel_back()
                self._fonts_holder.layout().addWidget(panel)
                panel.show()
        if not ok or not family:
            return
        self._apply_favorite_font(family)
        self._set_status(self._tr("st_font_picked").format(name=family))

    def handle_preset_key(self, ev, et):
        """One key event seen anywhere in Krita. True = swallowed by TypeR.

        Reads `_keybinds` live, so there is nothing to rebuild when a binding
        or the manga changes; the guards below are what keeps an
        application-wide watcher from being a nuisance.
        """
        if et == QEvent.Type.WindowDeactivate:
            # whatever was down when the window went away is not held any more
            # as far as this machine is concerned
            self._held = []
            self._held_applied = None
            return False
        if ev.key() in MODIFIER_KEYS:
            return False                            # half a press
        if et == QEvent.Type.KeyRelease:
            if not ev.isAutoRepeat():
                self._held = [k for k in self._held if k != ev.key()]
                if not self._held:
                    self._held_applied = None       # the gesture is over
            return False
        if ev.isAutoRepeat():
            return False
        # TypeR's own keys first: they work with no preset bound at all, so
        # they cannot sit behind the early exit below
        fixed = self._builtin_key(ev)
        if fixed is not None:
            if et == QEvent.Type.ShortcutOverride:
                ev.accept()         # take it off Krita before the press
                return True
            fixed()
            return True
        binds = self._keybinds.get(self._group) or {}
        if not binds:
            return False
        win = self.window()
        if win is None or not win.isVisible():
            return False                            # docker closed / torn down
        # ShortcutOverride comes first and the KeyPress for the same key right
        # after, so only the press is allowed to change what is held
        held = list(self._held)
        if ev.key() not in held:
            held.append(ev.key())
        combo = combo_string(ev, held)
        ref = binds.get(combo)
        # A key that only STARTS a bound combination has to be claimed too.
        # Declining its ShortcutOverride leaves Krita's own shortcut to
        # consume the press - measured: with an action bound to "A", the
        # KeyPress for A is then never delivered at all - and the combination
        # could never record its first key.
        starts_longer = ref is None and any(k.startswith(combo + "+")
                                            for k in binds)
        if ref is None and not starts_longer:
            if et == QEvent.Type.KeyPress:
                self._held = held       # may yet be part of a bigger one
            return False
        focus = QApplication.focusWidget()
        if in_key_recorder(focus) or (isinstance(focus, TYPING_WIDGETS)
                                      and not key_has_modifier(ev)):
            # a key being recorded, or someone typing - but still a key that
            # is down, so the bookkeeping has to see it
            if et == QEvent.Type.KeyPress:
                self._held = held
            return False
        if et == QEvent.Type.ShortcutOverride:
            # "not a shortcut - send it on as a key press", which takes the key
            # away from Krita's own actions and hands it to the branch below.
            # Consumed rather than passed on: accepting it and letting it
            # travel leaves any filter downstream free to ignore() it again,
            # and the canvas does exactly that for a letter it wants as its own
            # shortcut - after which Qt's shortcut map runs, Krita's action
            # eats the KeyPress and this hook never sees it. That is why single
            # keys worked while A+B did not: B is Krita's brush shortcut.
            # No state changes here: the KeyPress for this same key follows.
            ev.accept()
            return True
        self._held = held
        if ref is None:
            return True                 # held, waiting for the rest of it
        # Holding A applies Akarie at once; adding B while it is still down
        # switches to Akarie bold. The first one was never the style being
        # asked for, so it does not get to keep its usage count.
        self._trigger_keybind(ref[0], ref[1], supersedes=self._held_applied)
        self._held_applied = (str(ref[0]), str(ref[1]))
        return True

    def _trigger_keybind(self, char, name, supersedes=None):
        """A bound key was pressed: switch to that character and style.

        `supersedes` is the (character, preset) a smaller combination applied
        while the same keys were going down; its usage count is taken back,
        since it was never the style being asked for.
        """
        presets = self._cur_chars().get(char, {})
        if name not in presets:
            # renamed or deleted behind the binding's back — drop the dead key
            # rather than leaving one that quietly does nothing
            LP.drop_keybinds(self._keybinds, self._group, char, name)
            self._save_keybinds()
            self._refresh_presets_combo()
            self._set_status(self._tr("st_key_gone").format(name=name),
                             error=True)
            return
        if self._by_char() and char and char != self._char:
            self._char = char
            self._refresh_chars_combo(select=char)
        self._apply_preset(presets[name])
        self._record_preset_usage(self._group, char, name)
        if supersedes and tuple(supersedes) != (char, name):
            self._record_preset_usage(self._group, supersedes[0],
                                      supersedes[1], n=-1)
        self._save_last_manga()
        self._refresh_presets_combo(
            select=name if self._by_char() else (char, name))
        self._set_status(self._tr("st_key_applied").format(
            char=char, name=name) if char else
            self._tr("st_preset_applied").format(name=name))

    def on_preset_save(self):
        _ch, current = self._preset_ref(self.preset_combo.currentData())
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("preset_name_dlg"),
            self._tr("preset_name_prompt"), text=current)
        if not ok:
            return
        name = name.strip()
        if not name:
            self._set_status(self._tr("st_preset_name_empty"), error=True)
            return
        self._ensure_levels()
        # simple mode saves into the manga's default bucket character
        target = self._char if self._by_char() else self._bucket_char()
        self._groups[self._group].setdefault(target, {})[name] = \
            self._collect_preset()
        self._save_groups()
        self._refresh_presets_combo(
            select=name if self._by_char() else (target, name))
        self._set_status(self._tr("st_preset_saved_in").format(
            name=name, char=target))

    def _confirm(self, title, text):
        """Ask yes/no. The one place that does, so a test can answer it.

        Headless there is no window to be modal to, and QMessageBox is an
        access violation rather than a dialog - so every confirmation in
        the docker goes through here and a test replaces this method.
        """
        return QMessageBox.question(
            self.widget(), title, text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes

    def on_preset_delete(self):
        ch, name = self._preset_ref(self.preset_combo.currentData())
        presets = self._cur_chars().get(ch, {})
        if not name or name not in presets:
            self._set_status(self._tr("st_preset_none"), error=True)
            return
        if not self._confirm(
                self._tr("preset_del"),
                self._tr("preset_del_ask").format(name=name, char=ch)):
            return
        del self._groups[self._group][ch][name]
        LP.drop_keybinds(self._keybinds, self._group, ch, name)
        self._save_keybinds()
        self._save_groups()
        self._refresh_presets_combo()
        self._set_status(self._tr("st_preset_deleted").format(name=name))

    def on_preset_export(self):
        # ask what to export as: the self-contained bundle (presets + the fonts
        # they name, so the other machine has nothing left to install), the bare
        # JSON, or a readable Excel table for sharing / spreadsheet editing
        fmts = [self._tr("preset_fmt_bundle"), self._tr("preset_fmt_json"),
                self._tr("preset_fmt_xlsx")]
        choice, ok = QInputDialog.getItem(
            self.widget(), self._tr("preset_export_fmt_title"),
            self._tr("preset_export_fmt_prompt"), fmts, 0, False)
        if not ok:
            return
        if choice == fmts[0]:
            manga = self._group or ""
            default = "TypeR presets (%s).zip" % manga if manga \
                else "typer_presets.zip"
            path, _ = QFileDialog.getSaveFileName(
                self.widget(), self._tr("preset_file_save"),
                default, self._tr("preset_bundle_filter"))
            if not path:
                return
            if not path.lower().endswith(".zip"):
                path += ".zip"
            self._export_presets_bundle(path)
            return
        if choice == fmts[2]:
            manga = self._group or ""
            default = "Fonts (%s).xlsx" % manga if manga else "Fonts.xlsx"
            path, _ = QFileDialog.getSaveFileName(
                self.widget(), self._tr("preset_file_save"),
                default, self._tr("xlsx_filter"))
            if not path:
                return
            if not path.lower().endswith(".xlsx"):
                path += ".xlsx"
            self._export_presets_xlsx(path)
            return
        path, _ = QFileDialog.getSaveFileName(
            self.widget(), self._tr("preset_file_save"),
            "typer_presets.json", self._tr("preset_filter"))
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self._groups, fh, ensure_ascii=False, indent=2)
            n = sum(len(pr) for chars in self._groups.values()
                    for pr in chars.values())
            self._set_status(self._tr("st_preset_exported").format(n=n))
        except Exception as exc:
            self._set_status(self._tr("st_read_fail").format(exc=exc), error=True)

    def preset_font_names(self):
        """Every font family named by a saved preset, once each, order kept."""
        return self._dedup_ci(self._main_preset_fonts())

    def _export_presets_bundle(self, path):
        """Write presets.json PLUS every font file the presets name into a .zip.

        Presets are useless without their fonts — importing them on another
        machine used to mean hunting down and installing most of the families by
        hand. The bundle carries every cut of every family found here, and the
        import side installs them.
        """
        from . import fontfiles as _FF
        fams = self.preset_font_names()
        app = QApplication.instance()
        if app is not None:
            app.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            files, missing = _FF.collect_font_files(
                fams, parent=self.widget(), label=self._tr("font_scan"))
        except Exception:                               # noqa: BLE001
            files, missing = {}, list(fams)
        finally:
            if app is not None:
                app.restoreOverrideCursor()
        try:
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("presets.json",
                           json.dumps(self._groups, ensure_ascii=False, indent=2))
                n_files = _FF.add_fonts_to_zip(z, files)
        except Exception as exc:                        # noqa: BLE001
            self._set_status(self._tr("st_read_fail").format(exc=exc), error=True)
            return
        n = sum(len(pr) for chars in self._groups.values()
                for pr in chars.values())
        self._set_status(self._tr("st_preset_exported_bundle").format(
            n=n, fonts=n_files, missing=len(missing)))
        if missing:
            self._warn_preset_fonts_missing(missing)

    def _warn_preset_fonts_missing(self, missing):
        """Say which preset fonts couldn't be bundled — they aren't installed
        here, so the other machine will still be short of them."""
        QMessageBox.information(
            self.widget(), self._tr("fav_missing_title"),
            self._tr("fav_missing_intro") + "\n\n• " + "\n• ".join(missing[:40])
            + ("\n…" if len(missing) > 40 else ""))

    def _export_presets_xlsx(self, path):
        """Write a fonts matrix for the CURRENT manga only (characters as rows,
        purposes as columns, fonts in the cells) — the style of the user's own
        sheet. Dependency-free writer; character column + header row frozen."""
        chars = self._groups.get(self._group, {})
        headers, rows = presets_to_table(
            chars, self._tr, default_char=self._tr("xls_default_char"))
        sheet = self._group or self._tr("xls_sheet_presets")
        widths = [24] + [20] * (len(headers) - 1)
        try:
            XLSX.write_xlsx(path, sheet, headers, rows, widths=widths,
                            freeze_rows=1, freeze_cols=1)
            self._set_status(
                self._tr("st_preset_exported_xlsx").format(n=len(rows)))
        except Exception as exc:
            self._set_status(self._tr("st_read_fail").format(exc=exc), error=True)

    def on_preset_import(self):
        path, _ = QFileDialog.getOpenFileName(
            self.widget(), self._tr("preset_file_open"),
            "", self._tr("preset_open_filter"))
        if not path:
            return
        fonts = []
        try:
            if zipfile.is_zipfile(path):
                data, fonts = self._read_preset_bundle(path)
            else:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError("not a preset object")
        except Exception:
            self._set_status(self._tr("st_preset_import_fail"), error=True)
            return
        incoming = self._normalize(data)
        count = 0
        for m, chars in incoming.items():
            dst_m = self._groups.setdefault(str(m), {})
            for ch, presets in chars.items():
                dst_c = dst_m.setdefault(str(ch), {})
                for name, cfg in presets.items():
                    dst_c[str(name)] = cfg
                    count += 1
        self._save_groups()
        self._refresh_groups_combo()
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        if fonts:
            res = self._install_fonts_and_refresh(fonts) or {}
            self._set_status(self._tr("st_preset_imported_bundle").format(
                n=count, inst=len(res.get("installed", [])),
                skip=len(res.get("skipped", [])),
                fail=len(res.get("failed", []))))
        else:
            self._set_status(self._tr("st_preset_imported").format(n=count))

    def _read_preset_bundle(self, path):
        """(preset data, [extracted font file paths]) from an exported .zip."""
        data = {}
        fonts = []
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            member = "presets.json" if "presets.json" in names else next(
                (n for n in names if n.lower().endswith(".json")), "")
            if member:
                data = json.loads(z.read(member).decode("utf-8"))
            wanted = [n for n in names
                      if n.startswith("fonts/") and not n.endswith("/")]
            if wanted:
                tmp = tempfile.mkdtemp(prefix="typer_presets_fonts_")
                for nm in wanted:
                    dest = os.path.join(tmp, os.path.basename(nm))
                    with open(dest, "wb") as fh:
                        fh.write(z.read(nm))
                    fonts.append(dest)
        return data, fonts

    def on_preset_import_excel(self):
        """Import a character/style font-guide sheet (.xlsx) as presets: a row
        per character, a column per style (a cell = the font for that style).
        Each non-empty cell becomes a preset named after the style column, under
        the character, in a manga named after the sheet's folder."""
        path, _ = QFileDialog.getOpenFileName(
            self.widget(), self._tr("preset_excel_open"), "",
            self._tr("preset_excel_filter"))
        if not path:
            return
        try:
            rows = _read_xlsx_grid(path)
        except Exception:
            self._set_status(self._tr("st_preset_import_fail"), error=True)
            return
        # find the header row: the one carrying a "Character" column
        hdr_i = char_col = -1
        for i, row in enumerate(rows):
            for j, cell in enumerate(row):
                if cell.strip().lower() == "character":
                    hdr_i, char_col = i, j
                    break
            if hdr_i >= 0:
                break
        if hdr_i < 0:
            self._set_status(self._tr("st_preset_excel_no_header"), error=True)
            return
        header = rows[hdr_i]
        style_cols = [(j, header[j].strip())
                      for j in range(char_col + 1, len(header))
                      if header[j].strip()]
        # the manga is named after the sheet's folder ("…/<Manga>/Fonts.xlsx"),
        # else the file itself
        manga = (os.path.basename(os.path.dirname(path))
                 or os.path.splitext(os.path.basename(path))[0])
        dst_m = self._groups.setdefault(manga, {})
        n_presets = n_chars = 0
        for row in rows[hdr_i + 1:]:
            if char_col >= len(row):
                continue
            ch = row[char_col].strip()
            if not ch:
                continue
            dst_c = dst_m.setdefault(ch, {})
            made = 0
            for j, style in style_cols:
                font = row[j].strip() if j < len(row) else ""
                if font:
                    dst_c[style] = {"font": font}
                    made += 1
            if made:
                n_chars += 1
                n_presets += made
            elif not dst_c:
                dst_m.pop(ch, None)          # character with no fonts: drop it
        if n_presets == 0:
            self._set_status(self._tr("st_preset_excel_empty"), error=True)
            return
        self._group, self._char = manga, ""
        self._save_groups()
        self._save_last_manga()
        self._refresh_groups_combo(select=manga)
        self._refresh_chars_combo()
        self._refresh_presets_combo()
        self._set_status(self._tr("st_preset_excel_imported").format(
            n=n_presets, c=n_chars, manga=manga))

    # ==================================================================
    #  Script tabs (several loaded scripts at once)
    # ==================================================================
    def _session_index(self, sid):
        """Index of the session with id `sid` in self._sessions, or -1."""
        for i, s in enumerate(self._sessions):
            if s["id"] == sid:
                return i
        return -1

    def _tab_index(self, sid):
        """Index of the tab carrying session id `sid`, or -1."""
        for i in range(self.script_tabs.count()):
            if self.script_tabs.tabData(i) == sid:
                return i
        return -1

    def _snapshot_active(self):
        """Save the live editor text + parse state into the active session."""
        i = self._session_index(self._active_sid)
        if i < 0:
            return
        s = self._sessions[i]
        s["text"] = self.editor.toPlainText()
        s["pairs"] = self._pairs
        s["pair_pages"] = self._pair_pages
        s["pages"] = self._pages
        s["index"] = self._index
        s["done"] = self._done
        s["edited"] = self._hand_edited
        s["path"] = self._script_path
        s["comments"] = self._script_comments

    def _restore_by_sid(self, sid):
        """Load the session with id `sid` into the live view (no re-parsing)."""
        i = self._session_index(sid)
        if i < 0:
            return
        s = self._sessions[i]
        self._active_sid = sid
        self._script_path = s["path"]
        self._pairs = s["pairs"]
        self._pair_pages = s["pair_pages"]
        self._script_comments = s.get("comments") or []
        self._pages = s["pages"]
        self._index = s["index"]
        self._done = s["done"]
        self._hand_edited = bool(s.get("edited"))
        self._refresh_hand_note()
        self.editor.blockSignals(True)
        self.editor.setPlainText(s["text"])
        self.editor.blockSignals(False)
        self._populate_table()
        self._repaint_done()
        self._refresh_pages_combo()
        self._refresh_view()

    def _add_session(self, name, path, text, do_analyze):
        """Create a new session + tab and make it active."""
        self._snapshot_active()
        sid = self._next_sid
        self._next_sid += 1
        self._sessions.append({
            "id": sid, "name": name, "path": path, "text": text,
            "pairs": [], "pair_pages": [], "pages": [], "index": 0, "done": set(),
            "edited": False, "comments": [],
        })
        self._hand_edited = False
        self._refresh_hand_note()
        self._active_sid = sid
        self._script_path = path
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        if do_analyze:
            self.analyze()                 # fills the live state from the text
        else:
            self._pairs, self._pair_pages, self._pages = [], [], []
            self._index = 0
            self._done = set()
            self._populate_table()
            self._refresh_pages_combo()
            self._refresh_view()
        self._snapshot_active()            # store the parsed state in the session
        self.script_tabs.blockSignals(True)
        idx = self.script_tabs.addTab(name)
        self.script_tabs.setTabData(idx, sid)
        self.script_tabs.setTabToolTip(idx, path or name)
        self.script_tabs.setCurrentIndex(idx)
        self.script_tabs.blockSignals(False)
        # the tab bar's signals are blocked above, so the Batch tab would
        # keep showing the script that was open before this one
        self._bp_batch_refresh()
        self._bp_script_refresh()
        self._schedule_session_save()

    def _new_untitled(self):
        """Add an empty, unnamed script tab."""
        name = LP.unique_untitled([s["name"] for s in self._sessions],
                                  base=self._tr("tab_untitled"))
        self._add_session(name, "", "", do_analyze=False)

    def _init_first_session(self):
        """At startup: reopen the scripts that were open last time (with their
        progress); if there were none, start with one empty tab."""
        if self._sessions:
            return
        if self._restore_sessions():
            return
        self._new_untitled()

    # --- persist the open script tabs (order + text + progress) --------------
    def _schedule_session_save(self):
        """Debounced save so rapid edits/navigation coalesce into one write."""
        t = getattr(self, "_sessions_save_timer", None)
        if t is None:
            t = QTimer(self.widget())
            t.setSingleShot(True)
            t.setInterval(800)
            t.timeout.connect(self._save_sessions)
            self._sessions_save_timer = t
        t.start()

    def _save_sessions(self):
        """Write every open tab (in tab-bar order) — its text, parsed units,
        current line and green 'done' marks — so a restart reopens them exactly.
        Empty untitled tabs are skipped. Never raises."""
        try:
            self._snapshot_active()
            out = {"active": self._active_sid, "sessions": []}
            for i in range(self.script_tabs.count()):
                sid = self.script_tabs.tabData(i)
                j = self._session_index(sid) if sid is not None else -1
                if j < 0:
                    continue
                s = self._sessions[j]
                if not (s.get("text") or "").strip() and not s.get("pairs"):
                    continue                       # nothing worth remembering
                out["sessions"].append({
                    "sid": sid,
                    "name": s.get("name") or "",
                    "path": s.get("path") or "",
                    "text": s.get("text") or "",
                    "pairs": [list(p) for p in s.get("pairs", [])],
                    "pair_pages": list(s.get("pair_pages", [])),
                    "pages": list(s.get("pages", [])),
                    "index": int(s.get("index", 0)),
                    "done": sorted(int(x) for x in s.get("done", set())),
                    "edited": bool(s.get("edited")),
                })
            blob = json.dumps(out)
            if len(blob) > 4_000_000:              # keep kritarc sane
                return
            Krita.instance().writeSetting("typer_kr", "sessions", blob)
        except Exception:
            pass

    def _restore_sessions(self):
        """Rebuild the saved script tabs (no file re-read, so progress is kept).
        Returns True if at least one tab was restored."""
        try:
            raw = Krita.instance().readSetting("typer_kr", "sessions", "")
            data = json.loads(raw) if raw else {}
        except Exception:
            return False
        saved = data.get("sessions") if isinstance(data, dict) else None
        if not saved:
            return False
        want_active = data.get("active")
        active_tab = 0
        self.script_tabs.blockSignals(True)
        for sd in saved:
            sid = self._next_sid
            self._next_sid += 1
            sess = {
                "id": sid,
                "name": sd.get("name") or self._tr("tab_untitled"),
                "path": sd.get("path") or "",
                "text": sd.get("text") or "",
                "pairs": [tuple(p) if isinstance(p, list) else p
                          for p in sd.get("pairs", [])],
                "pair_pages": list(sd.get("pair_pages", [])),
                "pages": list(sd.get("pages", [])),
                "index": int(sd.get("index", 0)),
                "done": set(int(x) for x in sd.get("done", [])),
                "edited": bool(sd.get("edited")),
                "comments": [],
            }
            self._sessions.append(sess)
            idx = self.script_tabs.addTab(sess["name"])
            self.script_tabs.setTabData(idx, sid)
            self.script_tabs.setTabToolTip(idx, sess["path"] or sess["name"])
            if sd.get("sid") == want_active:
                active_tab = idx
        self.script_tabs.setCurrentIndex(active_tab)
        self.script_tabs.blockSignals(False)
        self._active_sid = None                    # force a full restore
        cur = self.script_tabs.tabData(active_tab)
        if cur is not None:
            self._restore_by_sid(cur)
        return True

    def _on_tab_changed(self, tab_i):
        if tab_i < 0:
            return
        sid = self.script_tabs.tabData(tab_i)
        if sid is None or sid == self._active_sid:
            return
        self._snapshot_active()
        self._restore_by_sid(sid)
        self._bp_batch_refresh()
        self._bp_script_refresh()
        self._schedule_session_save()

    def _close_tab(self, tab_i):
        sid = self.script_tabs.tabData(tab_i)
        if sid is None:
            return
        self._snapshot_active()
        i = self._session_index(sid)
        if i >= 0:
            del self._sessions[i]
        self.script_tabs.blockSignals(True)
        self.script_tabs.removeTab(tab_i)
        self.script_tabs.blockSignals(False)
        if not self._sessions:
            self._active_sid = None
            self._new_untitled()           # never leave zero tabs
            self._schedule_session_save()
            return
        # activate whatever tab Qt now shows as current
        cur = self.script_tabs.currentIndex()
        self._active_sid = None            # force a full restore
        self._restore_by_sid(self.script_tabs.tabData(cur))
        self._schedule_session_save()

    def _rename_tab(self, tab_i):
        if tab_i < 0:
            return
        sid = self.script_tabs.tabData(tab_i)
        i = self._session_index(sid)
        if i < 0:
            return
        name, ok = QInputDialog.getText(
            self.widget(), self._tr("tab_rename_dlg"),
            self._tr("tab_rename_prompt"), text=self._sessions[i]["name"])
        if not ok:
            return
        name = name.strip()
        if not name:
            return
        self._sessions[i]["name"] = name
        self.script_tabs.setTabText(tab_i, name)
        self._schedule_session_save()

    def on_load(self):
        path, _ = QFileDialog.getOpenFileName(
            self.widget(),
            self._tr("file_dlg"),
            "",
            self._tr("file_filter"),
        )
        if not path:
            return
        # already open? -> just switch to its tab instead of opening twice
        existing = LP.find_session_by_path(self._sessions, path)
        if existing >= 0:
            self.script_tabs.setCurrentIndex(
                self._tab_index(self._sessions[existing]["id"]))
            self._set_status(self._tr("st_already_open").format(
                name=os.path.basename(path)))
            return
        if GD.is_gdoc(path):
            self._load_gdoc(path)
            return
        try:
            text = read_script(path)
        except FileNotFoundError:
            self._set_status(self._tr("st_not_found"), error=True)
            return
        except zipfile.BadZipFile:
            self._set_status(self._tr("st_bad_zip"), error=True)
            return
        except KeyError:
            self._set_status(self._tr("st_no_content"), error=True)
            return
        except OldDocError as exc:
            self._set_status(self._tr("st_old_doc").format(fmt=exc.fmt),
                             error=True)
            return
        except PDF.PdfError as exc:
            key = "st_pdf_" + exc.kind
            said = self._tr(key)
            self._set_status(said if said != key else str(exc), error=True)
            return
        except Exception as exc:
            self._set_status(self._tr("st_read_fail").format(exc=exc), error=True)
            return

        self._script_comments = CM.from_docx(path)
        self._add_session(LP.default_tab_label(path), path, text, do_analyze=True)
        if self._script_comments:
            self._set_status(self._tr("st_loaded_c").format(
                name=os.path.basename(path), n=len(self._pairs),
                c=len(self._script_comments)))
        else:
            self._set_status(self._tr("st_loaded").format(
                name=os.path.basename(path), n=len(self._pairs)))

    # ---- Google Docs ----
    def _g_client_id(self):
        try:
            return Krita.instance().readSetting("typer_kr", "gClientId", "").strip()
        except Exception:
            return ""

    def _g_token(self):
        try:
            raw = Krita.instance().readSetting("typer_kr", "gToken", "")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def _g_store_token(self, tok):
        try:
            Krita.instance().writeSetting("typer_kr", "gToken",
                                          json.dumps(tok or {}))
        except Exception:
            pass

    def on_g_sign_in(self):
        """Run the browser sign-in. The client ID stays the user's own."""
        cid = self._g_client_id()
        if not cid:
            self._set_status(self._tr("st_g_no_client"), error=True)
            return
        self._set_status(self._tr("st_g_wait"))
        try:
            tok = GA.sign_in(cid)
        except GA.AuthError as e:
            self._set_status(str(e), error=True)
            return
        self._g_store_token(tok)
        self._refresh_g_status()
        self._set_status(self._tr("st_g_ok"))

    def on_g_sign_out(self):
        self._g_store_token({})
        self._refresh_g_status()
        self._set_status(self._tr("st_g_out"))

    def _refresh_g_status(self):
        tok = self._g_token()
        self.g_status.setText(self._tr("g_state_in") if tok.get("refresh_token")
                              else self._tr("g_state_out"))

    def _g_ready_token(self):
        """A usable access token, or None (with the reason already shown)."""
        cid = self._g_client_id()
        if not cid:
            self._set_status(self._tr("st_g_no_client"), error=True)
            return None
        tok = self._g_token()
        if not tok.get("refresh_token"):
            self._set_status(self._tr("st_g_not_signed_in"), error=True)
            return None
        try:
            tok = GA.ensure(tok, cid)
        except GA.AuthError as e:
            self._set_status(str(e), error=True)
            return None
        self._g_store_token(tok)
        return tok

    def _download_dirs(self):
        """Where a browser is likely to drop the export.

        ~/Downloads is only the default: Windows lets the folder be moved
        (onto another drive, into a cloud folder), and then the registry is
        the only place that knows where it went.
        """
        home = os.path.expanduser("~")
        dirs = [os.path.join(home, "Downloads"), os.path.join(home, "Download")]
        try:
            import winreg
            key = (r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                   r"\Shell Folders")
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                # FOLDERID_Downloads
                val, _ = winreg.QueryValueEx(
                    k, "{374DE290-123F-4565-9164-39C4925E467B}")
                if val:
                    dirs.insert(0, os.path.expandvars(val))
        except Exception:
            pass                       # not Windows, or the value is absent
        seen = []
        for d in dirs:
            if os.path.isdir(d) and d not in seen:
                seen.append(d)
        return seen

    def _docx_snapshot(self):
        seen = {}
        for d in self._download_dirs():
            try:
                for n in os.listdir(d):
                    if n.lower().endswith((".docx", ".odt")):
                        p = os.path.join(d, n)
                        try:
                            seen[p] = os.path.getmtime(p)
                        except OSError:
                            pass
            except OSError:
                pass
        return seen

    def _offer_export(self, doc_id):
        """No sign-in needed: let the browser export it, then pick it up.

        The browser is already signed in to Google, so this needs no
        credentials, no consent screen and no API quota — and the .docx export
        carries the comments along, which is the whole point.
        """
        box = QMessageBox(self.widget())
        box.setWindowTitle(self._tr("g_export_title"))
        box.setText(self._tr("g_export_msg"))
        openb = box.addButton(self._tr("g_export_open"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self._tr("g_export_cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not openb:
            return
        import webbrowser
        self._exp_before = self._docx_snapshot()
        self._exp_deadline = time.time() + 120
        webbrowser.open(GD.export_url(doc_id))
        self._set_status(self._tr("st_g_waiting_dl"))
        self._exp_timer = QTimer(self.widget())
        self._exp_timer.setInterval(700)
        self._exp_timer.timeout.connect(self._check_export)
        self._exp_timer.start()

    def _stop_export_watch(self):
        t = getattr(self, "_exp_timer", None)
        if t is not None:
            t.stop()
            self._exp_timer = None

    def _check_export(self):
        """Poll for a freshly downloaded export; give up politely."""
        now = self._docx_snapshot()
        before = getattr(self, "_exp_before", {})
        fresh = [p for p, m in now.items()
                 if p not in before or m > before.get(p, 0)]
        if fresh:
            newest = max(fresh, key=lambda p: now[p])
            # a browser writes the file in chunks; wait until it stops growing
            try:
                size = os.path.getsize(newest)
            except OSError:
                return
            if getattr(self, "_exp_last_size", None) != size:
                self._exp_last_size = size
                return                          # still downloading
            self._stop_export_watch()
            self._exp_last_size = None
            self._load_exported(newest)
            return
        if time.time() > getattr(self, "_exp_deadline", 0):
            self._stop_export_watch()
            self._set_status(self._tr("st_g_dl_timeout"), error=True)

    def _load_exported(self, path):
        """Load a downloaded export exactly like any other script."""
        try:
            text = read_script(path)
        except Exception as exc:
            self._set_status(self._tr("st_read_fail").format(exc=exc),
                             error=True)
            return
        cs = CM.from_docx(path)
        self._script_comments = cs
        self._add_session(LP.default_tab_label(path), path, text,
                          do_analyze=True)
        self._script_comments = cs
        self._set_status(self._tr("st_g_loaded").format(
            name=os.path.basename(path), n=len(self._pairs), c=len(cs)))

    def _ask_doc_id(self):
        """Last resort: have the user paste the document's link.

        Needed because Drive can refuse to let *anything* read a .gdoc (see
        drivefs.py). A link works with no Drive client involved at all.
        """
        text, ok = QInputDialog.getText(
            self.widget(), self._tr("g_ask_id_title"),
            self._tr("g_ask_id_prompt"))
        if not ok:
            return ""
        doc_id = LP.drive_file_id(text)
        if not doc_id:
            self._set_status(self._tr("st_g_bad_link"), error=True)
        return doc_id

    def _load_gdoc(self, path):
        """Fetch a Google Doc script (and its comments) into a new tab."""
        try:
            doc_id = GD.read_stub(path)
        except FileNotFoundError:
            self._set_status(self._tr("st_not_found"), error=True)
            return
        except ValueError:
            # nothing legible in the shortcut — the link is the way in
            doc_id = self._ask_doc_id()
            if not doc_id:
                return
        tok = self._g_ready_token()
        if tok is None:
            self._offer_export(doc_id)
            return
        self._set_status(self._tr("st_g_loading"))
        try:
            lines, cs = GD.load(doc_id, tok)
        except GA.AuthError as e:
            self._set_status(str(e), error=True)
            return
        except Exception as e:
            self._set_status(self._tr("st_read_fail").format(exc=e), error=True)
            return
        self._script_comments = cs
        self._add_session(LP.default_tab_label(path), path, "\n".join(lines),
                          do_analyze=True)
        self._script_comments = cs
        self._set_status(self._tr("st_g_loaded").format(
            name=os.path.basename(path), n=len(self._pairs), c=len(cs)))

    def on_load_image_comments(self):
        """#21: load a Drive image's comments as a new script.

        The comment threads on a raw image are, for this group, a way the
        translation arrives — so turn them into a session where each comment is
        a line to place. No image format carries its comments in a download, so
        this is OAuth-only by nature; the export fallback that the Doc path has
        does not exist here.
        """
        raw = self.g_image_edit.text().strip()
        file_id = LP.drive_file_id(raw)
        if not file_id:
            self._set_status(self._tr("st_img_no_id"), error=True)
            return
        tok = self._g_ready_token()
        if tok is None:
            # _g_ready_token already said why (no client id / not signed in).
            return
        self._set_status(self._tr("st_g_loading"))
        try:
            cs = GD.fetch_comments(file_id, tok)
        except GA.AuthError as e:
            self._set_status(str(e), error=True)
            return
        except Exception as e:                      # noqa: BLE001
            self._set_status(self._tr("st_read_fail").format(exc=e), error=True)
            return
        if not cs:
            self._set_status(self._tr("st_img_none"), error=True)
            return
        # createdTime order ≈ reading order on a page; the typesetter re-steps
        # if not.
        cs.sort(key=lambda c: (c.date, c.id))
        text = LP.image_comments_to_script(cs)
        label = self._tr("img_tab_label")
        self._add_session(label, None, text, do_analyze=True)
        # Note: the comments are the SCRIPT now (each text became a line), not
        # notes-on-lines — so they are deliberately NOT set as _script_comments.
        # analyze() anchors notes by quoted text, which an image comment lacks,
        # so keeping them would just be a dead assignment. Showing author/reply
        # threads beside each derived line would be a separate follow-up (it
        # needs the comment→unit mapping, which the empty-skip breaks 1:1).
        n_placed = len([c for c in cs if (c.text or "").strip()])
        self._set_status(self._tr("st_img_loaded").format(c=n_placed))

    def on_analyze(self, *_a):
        """The Analyze button, and the toggle that re-reads the text.

        Re-reading throws away whatever was edited in the table or in the
        active field, because those live in the parsed units and not in the
        text. Losing an hour of corrections to a stray click is not
        something to find out about afterwards - so this asks, and
        `analyze()` itself stays a method any code path can call.
        """
        if getattr(self, "_hand_edited", False):
            if QMessageBox.question(
                    self.widget(), self._tr("analyze_btn"),
                    self._tr("analyze_lose_q")) != \
                    QMessageBox.StandardButton.Yes:
                return
        self.analyze()

    def analyze(self):
        lines = split_lines(self.editor.toPlainText(), self.skip_empty.isChecked())
        # pair_lines_paged also pulls out the "Page N" markers and tells us which
        # page every unit belongs to (so we can show it and jump between pages).
        self._pairs, self._pair_pages, self._pages = LP.pair_lines_paged(lines)
        self._index = 0
        self._done = set()
        # auto-switch the manga before the first line is shown (auto-character
        # then runs against the right character set)
        self._maybe_auto_manga(self.editor.toPlainText(), self._script_path)
        if self._script_comments:
            CM.anchor_to_units(self._script_comments,
                               [LP.unit_text(p) + " " + (p[0] or "")
                                for p in self._pairs])
        self._hand_edited = False
        self._refresh_hand_note()
        self._populate_table()
        self._refresh_pages_combo()
        self._refresh_view()
        self._bp_batch_refresh()
        self._schedule_session_save()

    # --- writing the script inside the program -----------------------------
    def on_new_script(self):
        """An empty script to type a translation into."""
        self._new_untitled()
        self.editor.setFocus()
        self._set_status(self._tr("st_new_script"))

    def _mark_hand_edited(self):
        """The parsed lines no longer come from the text above."""
        self._hand_edited = True
        self._refresh_hand_note()
        self._schedule_session_save()

    def _refresh_hand_note(self):
        """Say it next to the script label, rather than let Analyze quietly
        throw the edits away."""
        lbl = getattr(self, "lbl_script", None)
        if lbl is None:
            return
        base = self._tr("script_label")
        if getattr(self, "_hand_edited", False):
            lbl.setText("%s  (%s)" % (base, self._tr("hand_edited")))
        else:
            lbl.setText(base)

    def _write_back_active(self):
        """Keep what was typed in the active field in the script itself.

        Without this the field is a scratch pad: the correction goes onto the
        one bubble being placed and a batch run, which reads the units, puts
        the old wording on the page.

        Skipped when the field is not showing the line verbatim - a speaker
        prefix stripped by auto-character is not the user editing anything,
        and writing it back would quietly delete the name from the script.
        """
        if not getattr(self, "_field_verbatim", False):
            return
        if not (0 <= self._index < len(self._pairs)):
            return
        ja, en = self._pairs[self._index]
        new = self.active_edit.toPlainText()
        if new == en:
            return
        self._pairs[self._index] = (ja, new)
        self._set_table_cell(self._index, 1, new)
        self._bp_lines_relabel(self._index, new)
        if self._sync_editor_text(en, new):
            self._schedule_session_save()
        else:
            self._mark_hand_edited()

    def _sync_editor_text(self, old, new):
        """Put a corrected line back into the script text. True if it could.

        Only an unambiguous replacement is made: the units are a reading of
        that text, not an index into it, so the only safe patch is one whose
        old wording appears exactly once.
        """
        old = (old or "").strip()
        new = new or ""
        if not old:
            return False
        text = self.editor.toPlainText()
        if text.count(old) != 1:
            return False
        self.editor.blockSignals(True)
        cur = self.editor.textCursor()
        at = cur.position()
        self.editor.setPlainText(text.replace(old, new, 1))
        cur = self.editor.textCursor()
        cur.setPosition(min(at, len(self.editor.toPlainText())))
        self.editor.setTextCursor(cur)
        self.editor.blockSignals(False)
        return True

    def _line_changed(self, unit, old, new):
        """One line was rewritten: carry it to every view of the script."""
        self._set_table_cell(unit, 1, new)
        self._bp_lines_relabel(unit, new)
        if unit == self._index:
            self._show_current()
        if self._sync_editor_text(old, new):
            self._schedule_session_save()      # text and units still agree
        else:
            self._mark_hand_edited()

    def _set_table_cell(self, row, col, text):
        """Write a cell without the write-back firing on our own change."""
        if not (0 <= row < self.table.rowCount()):
            return
        self.table.blockSignals(True)
        it = self.table.item(row, col)
        if it is None:
            self.table.setItem(row, col, QTableWidgetItem(text))
        else:
            it.setText(text)
        self.table.blockSignals(False)

    def _on_table_edit(self, item):
        """A line edited in the table goes into the script, not just the view."""
        row, col = item.row(), item.column()
        if not (0 <= row < len(self._pairs)) or col not in (0, 1):
            return
        ja, en = self._pairs[row]
        text = item.text()
        self._pairs[row] = (text, en) if col == 0 else (ja, text)
        if col == 0:
            if row == self._index:
                self._show_current()
            if not self._sync_editor_text(ja, text):
                self._mark_hand_edited()
            else:
                self._schedule_session_save()
        else:
            self._line_changed(row, en, text)
        self._set_status(self._tr("st_line_edited").format(n=row + 1))

    def _table_menu(self, pos):
        """Right-click a line: edit it, move it, delete it, break the page."""
        row = self.table.rowAt(pos.y())
        if row < 0 or not self._pairs:
            return
        self.table.selectRow(row)
        m = QMenu(self.table)
        a_edit = m.addAction(self._tr("tbl_edit"))
        m.addSeparator()
        a_above = m.addAction(self._tr("tbl_insert_above"))
        a_below = m.addAction(self._tr("tbl_insert_below"))
        a_del = m.addAction(self._tr("tbl_delete"))
        m.addSeparator()
        a_up = m.addAction(self._tr("tbl_up"))
        a_up.setEnabled(row > 0)
        a_down = m.addAction(self._tr("tbl_down"))
        a_down.setEnabled(row < len(self._pairs) - 1)
        m.addSeparator()
        starts = row > 0 and (self._pair_pages[row]
                              != self._pair_pages[row - 1])
        a_page = m.addAction(self._tr("tbl_page_clear") if starts
                             else self._tr("tbl_page_break"))
        a_page.setEnabled(row > 0)
        chosen = m.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is a_edit:
            self.table.editItem(self.table.item(row, 1))
        elif chosen is a_above:
            self._insert_line_at(row)
        elif chosen is a_below:
            self._insert_line_at(row + 1)
        elif chosen is a_del:
            self._delete_line_at(row)
        elif chosen is a_up:
            self._move_line(row, -1)
        elif chosen is a_down:
            self._move_line(row, +1)
        elif chosen is a_page:
            self._toggle_page_break(row, not starts)

    def _after_script_edit(self, select=None):
        """Everything that points at a line, brought up to date at once.

        `select` is only passed when the edit means to put the cursor
        somewhere - on a line just written, say. Otherwise the current line
        is whatever the edit made of it: it followed its own line through
        the change, which is the whole point of doing the bookkeeping in
        `langpair` rather than guessing a row here.
        """
        self._pages = LP.rebuild_pages(self._pair_pages)
        self._populate_table()
        self._refresh_pages_combo()
        want = self._index if select is None else select
        self._index = max(0, min(want, max(0, len(self._pairs) - 1)))
        self._refresh_view()
        # the batch tab is reading the same lines; its list keeps its ticks
        # because the same units are still on offer, only their text moved
        self._bp_lines_refresh(keep=True)
        self._mark_hand_edited()

    def _insert_line_at(self, row):
        (self._pairs, self._pair_pages, self._done,
         self._index) = LP.insert_unit(self._pairs, self._pair_pages,
                                       self._done, self._index, row, ("", ""))
        self._after_script_edit(row)
        self.table.editItem(self.table.item(row, 1))

    def _delete_line_at(self, row):
        (self._pairs, self._pair_pages, self._done,
         self._index) = LP.delete_unit(self._pairs, self._pair_pages,
                                       self._done, self._index, row)
        self._after_script_edit()
        self._set_status(self._tr("st_line_deleted").format(n=row + 1))

    def _move_line(self, row, delta):
        (self._pairs, self._pair_pages, self._done,
         self._index) = LP.move_unit(self._pairs, self._pair_pages,
                                     self._done, self._index, row, delta)
        self._after_script_edit()

    def _toggle_page_break(self, row, on):
        if on:
            label = LP.next_page_label(self._pair_pages, row)
            self._pair_pages = LP.set_page_break(self._pair_pages, row, label)
            self._set_status(
                self._tr("st_page_break").format(p=label, n=row + 1))
        else:
            self._pair_pages = LP.clear_page_break(self._pair_pages, row)
            self._set_status(
                self._tr("st_page_cleared").format(n=row + 1))
        self._after_script_edit()

    def _populate_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._pairs))
        # where a page begins, so the script reads as pages and not as one
        # long column - the same information the page jump works from
        starts = {}
        for label, first in LP.rebuild_pages(getattr(self, "_pair_pages", [])):
            starts[first] = label
        tint = QColor(self.table.palette().highlight().color())
        tint.setAlpha(38)
        for r, (ja, en) in enumerate(self._pairs):
            for c, text in ((0, ja), (1, en)):
                it = QTableWidgetItem(text)
                if r in starts and r > 0:
                    it.setBackground(QBrush(tint))
                    it.setToolTip(self._tr("tbl_page_tip").format(
                        p=starts[r] or "?"))
                self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.table.resizeRowsToContents()

    def on_add_line(self):
        """Add a line to the script: append it to the editor (the script's own
        text, so it is kept and can be written back to the file) AND to the
        parsed units, then select it. Existing done-marks/indices are untouched
        because the new unit goes at the end."""
        text, ok = QInputDialog.getMultiLineText(
            self.widget(), self._tr("add_line_dlg"), self._tr("add_line_prompt"))
        if not ok:
            return
        text = text.strip()
        if not text:
            return
        cur = self.editor.toPlainText()
        if cur and not cur.endswith("\n"):
            cur += "\n"
        self.editor.blockSignals(True)
        self.editor.setPlainText(cur + text + "\n")
        self.editor.blockSignals(False)
        self._pairs.append(("", text))                 # a new EN-only unit
        pp = getattr(self, "_pair_pages", None)
        if pp is not None:
            pp.append(pp[-1] if pp else 0)             # same page as the last unit
        self._index = len(self._pairs) - 1
        self._populate_table()
        self._refresh_pages_combo()
        self._refresh_view()
        self._snapshot_active()
        self._set_status(self._tr("st_line_added"))

    def on_save_script(self):
        """Write the current script text back to a file: overwrite the loaded
        .txt/.md in place, or (for a pasted script or a binary format like
        .docx/.xlsx that can't be rewritten) save a new .txt via a dialog."""
        text = self.editor.toPlainText()
        path = self._script_path
        is_text = bool(path) and path.lower().endswith((".txt", ".md"))
        if is_text:
            if QMessageBox.question(
                    self.widget(), self._tr("save_script_dlg"),
                    self._tr("save_script_confirm").format(
                        name=os.path.basename(path))) != QMessageBox.StandardButton.Yes:
                return
            target = path
        else:
            default = (os.path.splitext(path)[0] + ".txt") if path else "script.txt"
            target, _ = QFileDialog.getSaveFileName(
                self.widget(), self._tr("save_script_dlg"), default,
                "Text (*.txt);;Markdown (*.md)")
            if not target:
                return
        try:
            with open(target, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as e:                         # noqa: BLE001
            self._set_status(
                self._tr("st_save_script_fail").format(err=str(e)), error=True)
            return
        # point the active session/tab at the saved file
        self._script_path = target
        base = os.path.basename(target)
        i = self._session_index(self._active_sid)
        if i >= 0:
            self._sessions[i]["path"] = target
            self._sessions[i]["name"] = base
            ti = self.script_tabs.currentIndex()
            if ti >= 0:
                self.script_tabs.setTabText(ti, base)
                self.script_tabs.setTabToolTip(ti, target)
        self._snapshot_active()
        self._set_status(self._tr("st_script_saved").format(name=base))

    def _on_table_select(self):
        model = self.table.selectionModel()
        if model is None:
            return
        rows = model.selectedRows()
        if rows:
            self._index = rows[0].row()
            self._show_current()
            # 'assign by clicking' turns this table into the batch's line
            # picker: the clicked line goes to the armed bubble and the batch
            # steps to the next one
            self._bp_batch_line_clicked(self._index)

    def _on_table_double(self, *args):
        # double-click on a row = insert immediately
        self.on_insert()

    def on_prev(self):
        if self._pairs:
            self._index = (self._index - 1) % len(self._pairs)
        self._refresh_view()

    def on_next(self):
        if self._pairs:
            self._index = (self._index + 1) % len(self._pairs)
        self._refresh_view()

    def on_reset_progress(self):
        self._done = set()
        self._repaint_done()
        self._show_current()
        self._set_status(self._tr("st_progress_reset"))

    # -- pages ("Page N" markers in the script) --

    def _page_labels(self):
        """Ordered list of the non-empty page labels found in the script."""
        return [label for label, _first in self._pages if label]

    def _current_page_label(self):
        """Page label of the currently active unit ('' if before page 1)."""
        if 0 <= self._index < len(self._pair_pages):
            return self._pair_pages[self._index]
        return ""

    def _page_unit_range(self):
        """(first, last_exclusive) unit indices of the current unit's page.

        One image is one manga page, so this is the slice a batch over the
        open document may draw from. Without page markers the whole script is
        one range, which is the right answer for a one-page script.
        """
        n = len(self._pairs)
        pp = self._pair_pages
        if not n:
            return 0, 0
        if len(pp) != n:
            return 0, n
        label = self._current_page_label()
        first = last = None
        for i, p in enumerate(pp):
            if p == label:
                if first is None:
                    first = i
                last = i
        if first is None:
            return 0, n
        return first, last + 1

    def _refresh_pages_combo(self):
        """Rebuild the jump-to-page combo and show/hide the whole page row
        depending on whether the script actually contains "Page" markers."""
        labels = self._page_labels()
        self.page_combo.blockSignals(True)
        self.page_combo.clear()
        for label, first in self._pages:
            if not label:
                continue
            self.page_combo.addItem(
                self._tr("page_item").format(label=label), first)
        self.page_combo.blockSignals(False)
        has_pages = bool(labels)
        self.lbl_page.setVisible(has_pages)
        self.page_combo.setVisible(has_pages)
        self.page_status.setVisible(has_pages)
        self._sync_page_indicator()

    def on_jump_page(self, combo_index):
        """Jump to the first unit of the selected page."""
        first = self.page_combo.itemData(combo_index)
        if first is None:
            return
        self._index = int(first)
        self._refresh_view()

    def _sync_page_indicator(self):
        """Update the "Page X / N" label and keep the combo in sync with the
        page of the current unit (without triggering a jump)."""
        labels = self._page_labels()
        if not labels:
            self.page_status.setText("")
            return
        cur = self._current_page_label()
        if cur in labels:
            self.page_status.setText(self._tr("page_status").format(
                cur=cur, n=len(labels)))
            self.page_combo.blockSignals(True)
            self.page_combo.setCurrentIndex(labels.index(cur))
            self.page_combo.blockSignals(False)
        else:
            self.page_status.setText(self._tr("page_status_intro"))

    def _done_brush(self):
        # subtle green that works in both the light and dark Krita theme
        c = QColor(70, 160, 90)
        c.setAlpha(60)
        return c

    def _mark_done_row(self, row):
        if not (0 <= row < self.table.rowCount()):
            return
        brush = self._done_brush()
        for col in range(self.table.columnCount()):
            it = self.table.item(row, col)
            if it is not None:
                it.setBackground(brush)

    def _repaint_done(self):
        empty = QColor(0, 0, 0, 0)
        for row in range(self.table.rowCount()):
            for col in range(self.table.columnCount()):
                it = self.table.item(row, col)
                if it is not None:
                    it.setBackground(self._done_brush() if row in self._done else empty)

    def on_pick_color(self):
        """Colour, pattern or gradient for the text - one window.

        The tab in front is the fill: picking a colour drops a pattern
        and picking a pattern drops the colour, because a text is filled
        with one or the other and a window that allowed both would only
        raise the question of which wins.

        Everything is live while the window is open, as the colour
        always was - the TextShapR cards, the preview and the canvas
        layer under "Live on canvas" all follow - and Cancel puts back
        what was there, pattern included.
        """
        try:
            from .fillpick_ui import FillChooserDialog, MODE_COLOR
        except Exception:                               # noqa: BLE001
            return self._pick_color_plain()             # no tabs, still a colour
        was = (QColor(self._color), self._fill_pattern_path,
               self._fill_pattern_krita_name, self._fill_pattern_img,
               getattr(self, "_fill_pattern_stretch", False),
               getattr(self, "_fill_pattern_grad_spec", None))
        was_rings = (self.outline_chk.isChecked(), self._all_rings())

        def _live(mode, color, tile, spec):
            if mode == MODE_COLOR:
                if color is not None and color.isValid():
                    self._color = QColor(color)
                self._fill_pattern_img = None
            else:
                self._fill_pattern_img = tile
            self._fill_pattern_stretch = spec is not None
            self._fill_pattern_grad_spec = spec
            self._update_color_btn()
            self._on_style_changed()

        def _live_rings(on, rings):
            """An outline is not a fill, so it travels on its own wire -
            but it is just as live: the preview, the cards and the layer
            under "Live on canvas" follow it while the window is open."""
            self.outline_chk.blockSignals(True)
            self.outline_chk.setChecked(bool(on))
            self.outline_chk.blockSignals(False)
            self._set_all_rings(rings)
            self._on_outline_toggle()
            self._on_style_changed()

        dlg = FillChooserDialog(self.widget(), self._tr, self._color,
                                self._pattern_sources())
        dlg.set_outlines(*was_rings)
        dlg.outlinesChanged.connect(_live_rings)
        dlg.fillChanged.connect(_live)
        # saving puts it on the shelf, so the shelf has to look again
        dlg.saveRequested.connect(
            lambda t: (self._save_pattern_to_library(t),
                       dlg.refresh_patterns()))
        if dlg.exec():
            self._take_fill(dlg)
        else:
            (self._color, self._fill_pattern_path,
             self._fill_pattern_krita_name, self._fill_pattern_img,
             self._fill_pattern_stretch, self._fill_pattern_grad_spec) = was
            self.outline_chk.blockSignals(True)
            self.outline_chk.setChecked(was_rings[0])
            self.outline_chk.blockSignals(False)
            self._set_all_rings(was_rings[1])
            self._on_outline_toggle()
        self._refresh_fill_btns()
        self._on_style_changed()
        dlg.deleteLater()

    def _take_fill(self, dlg):
        """Keep what the chooser was showing when it was accepted.

        A generated tile is written to disk, the way the pattern
        generator's own OK does it: a style is saved as paths and names,
        and an image that lives only in memory would come back empty in
        the next session.
        """
        from .fillpick_ui import MODE_COLOR
        if dlg.mode() == MODE_COLOR:
            col = dlg.color()
            if col.isValid():
                self._color = QColor(col)
            self._fill_pattern_img = None
            self._fill_pattern_path = ""
            self._fill_pattern_krita_name = ""
            self._fill_pattern_stretch = False
            self._fill_pattern_grad_spec = None
            return
        tile = dlg.tile()
        self._fill_pattern_img = tile
        self._fill_pattern_path = (self._save_generated_pattern(tile)
                                   if tile is not None else "")
        self._fill_pattern_krita_name = ""
        self._fill_pattern_grad_spec = dlg.gradient_spec()
        self._fill_pattern_stretch = self._fill_pattern_grad_spec is not None

    def _refresh_fill_btns(self):
        """The colour swatch and the pattern button, after either changed."""
        self._update_color_btn()
        if hasattr(self, "fill_pattern_btn"):
            self._update_fill_pattern_btn()

    def _pick_color_plain(self):
        """The colour on its own - what there is if the chooser cannot load."""
        prev = QColor(self._color)

        def _apply(col):
            if col.isValid():
                self._color = QColor(col)
                self._update_color_btn()
                self._on_style_changed()

        dlg = QColorDialog(self._color, self.widget())
        dlg.setWindowTitle(self._tr("color_dlg"))
        dlg.currentColorChanged.connect(_apply)
        if dlg.exec():
            _apply(dlg.selectedColor())
        else:
            _apply(prev)                  # cancelled -> restore the old colour

    def on_pick_outline_color(self):
        # Live outline-colour picking (see on_pick_color): applies while dragging.
        prev = QColor(self._outline_color)

        def _apply(col):
            if col.isValid():
                self._outline_color = QColor(col)
                self._update_outline_btn()
                self._on_style_changed()

        dlg = QColorDialog(self._outline_color, self.widget())
        dlg.setWindowTitle(self._tr("outline_color_dlg"))
        dlg.currentColorChanged.connect(_apply)
        if dlg.exec():
            _apply(dlg.selectedColor())
        else:
            _apply(prev)                  # cancelled -> restore the old colour

    def on_pick_outline2_color(self):
        # Live 2nd-outline-colour picking (see on_pick_color).
        prev = QColor(self._outline2_color)

        def _apply(col):
            if col.isValid():
                self._outline2_color = QColor(col)
                self._update_outline2_btn()
                self._on_style_changed()

        dlg = QColorDialog(self._outline2_color, self.widget())
        dlg.setWindowTitle(self._tr("outline2_color_dlg"))
        dlg.currentColorChanged.connect(_apply)
        if dlg.exec():
            _apply(dlg.selectedColor())
        else:
            _apply(prev)                  # cancelled -> restore the old colour

    def _on_auto_toggle(self):
        auto = self.auto_chk.isChecked()
        self.size_label.setText(
            self._tr("size_max") if auto else self._tr("size_fixed"))
        self.pad_spin.setEnabled(auto)
        self.pad_v_spin.setEnabled(auto)
        self.round_chk.setEnabled(auto)
        if hasattr(self, "hyph_chk"):
            self.hyph_chk.setEnabled(auto)
            self.hyph_lang_combo.setEnabled(auto and self.hyph_chk.isChecked())
        self._update_text_preview()

    def _on_hyph_toggle(self):
        self.hyph_lang_combo.setEnabled(
            self.auto_chk.isChecked() and self.hyph_chk.isChecked())
        self._update_text_preview()

    def _resolve_hyph(self, code, text):
        """Resolve a hyphenation-language code. An explicit choice wins.
        'Auto' prefers the UI language (when its patterns are bundled), then
        a simple accent heuristic, then English."""
        if code and code != "auto":
            return code
        if self._lang in L.HYPH_LANGS:
            return self._lang
        return self._accent_lang(text) or "en"

    def _hyph_lang_for(self, text):
        """Hyphenation language for the CURRENT UI choice."""
        return self._resolve_hyph(
            self.hyph_lang_combo.currentData() or "auto", text)

    @staticmethod
    def _accent_lang(text):
        """Very rough language guess from a few distinctive accents (only used
        when the UI language has no bundled patterns). None if undecided."""
        t = text or ""
        if any(c in "ñ¡¿" for c in t):
            return "es"
        if any(c in "ãõ" for c in t):
            return "pt"
        if any(c in "œ" for c in t):
            return "fr"
        if any(c in "äöüßÄÖÜ" for c in t):
            return "de"
        return None

    def _current_text(self):
        # prefer the (possibly edited) content of the active field
        txt = self.active_edit.toPlainText()
        if txt.strip():
            return txt
        if not self._pairs:
            return ""
        return LP.unit_text(self._pairs[self._index])

    def _unit_text(self, index):
        """The script text of unit `index`.

        Unlike `_current_text` this never looks at the active field: a batch
        places many units and only one of them can be in the field, so reading
        it would paste the same line into every bubble.
        """
        if not (0 <= index < len(self._pairs)):
            return ""
        return LP.unit_text(self._pairs[index])

    def _prepared_text(self, text):
        """Apply the Style tab's text transforms (case, smart punctuation,
        comic lettering) and normalise line endings — the step every fitter
        input goes through before it is measured."""
        out = prepare_text(text,
                           self.case_combo.currentData() or "none",
                           self.tidy_chk.isChecked(),
                           comic=self.comic_chk.isChecked(),
                           crossbar_i=self.crossbar_chk.isChecked())
        return out.replace("\r\n", "\n").replace("\r", "\n")

    def on_bold_selection(self):
        """Toggle bold (``**...**``) on the selected words in the active field."""
        tc = self.active_edit.textCursor()
        start, end = tc.selectionStart(), tc.selectionEnd()
        if start == end:
            self._set_status(self._tr("st_bold_no_sel"))
            return
        text = self.active_edit.toPlainText()
        new, ns, ne = toggle_bold(text, start, end)
        self.active_edit.setPlainText(new)          # triggers textChanged -> preview
        cur = self.active_edit.textCursor()
        cur.setPosition(max(0, ns))
        cur.setPosition(max(0, ne), QTextCursor.MoveMode.KeepAnchor)
        self.active_edit.setTextCursor(cur)
        self.active_edit.setFocus()

    def _color_icon(self, hexval):
        """A small filled square, so the menu reads as colours and not words."""
        pm = QPixmap(14, 14)
        pm.fill(QColor(hexval))
        return QIcon(pm)

    def _build_wordcolor_menu(self):
        """(Re)build the colour menu: the named colours, a picker, and clear."""
        menu = QMenu(self.widget())
        for name, hexval in sorted(COLOR_NAMES.items()):
            if name == "gray":            # same colour as 'grey', listed once
                continue
            act = menu.addAction(self._color_icon(hexval),
                                 self._tr("wc_" + name) or name)
            act.triggered.connect(
                lambda _c=False, h=hexval: self._apply_word_color(h))
        menu.addSeparator()
        pick = menu.addAction(self._tr("wc_custom"))
        pick.triggered.connect(self._pick_word_color)
        clear = menu.addAction(self._tr("wc_clear"))
        clear.triggered.connect(lambda _c=False: self._apply_word_color(""))
        self.wordcolor_btn.setMenu(menu)
        self.wordcolor_btn.setIcon(self._color_icon(self._wordcolor))
        self.wordcolor_btn.setText(self._tr("wc_btn"))
        self.wordcolor_btn.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.wordcolor_btn.setToolTip(self._tr("wc_btn_tip"))

    def _pick_word_color(self):
        col = QColorDialog.getColor(QColor(self._wordcolor), self.widget(),
                                    self._tr("wc_custom"))
        if col.isValid():
            self._apply_word_color(_hex(col))

    def _apply_word_color(self, hexval):
        """Colour the selection - or clear its colour when hexval is empty."""
        if hexval:
            self._wordcolor = hexval
            Krita.instance().writeSetting("typer_kr", "wordColor", hexval)
            self.wordcolor_btn.setIcon(self._color_icon(hexval))
        self.on_color_selection(hexval)

    def on_color_selection(self, hexval=None):
        """Put ``{#rrggbb|...}`` around the selection in the active field.

        With nothing selected this colours the whole line the cursor is in -
        the common case, and one that should not cost a selection first.
        """
        tc = self.active_edit.textCursor()
        start, end = tc.selectionStart(), tc.selectionEnd()
        text = self.active_edit.toPlainText()
        whole_line = start == end
        if whole_line:
            start, end = line_bounds(text, start)
            if start == end:                    # an empty line has no text
                self._set_status(self._tr("st_color_empty"))
                return
        if hexval is None:
            hexval = self._wordcolor
        new, ns, ne = color_selection(text, start, end, hexval)
        self.active_edit.setPlainText(new)      # triggers textChanged -> preview
        cur = self.active_edit.textCursor()
        cur.setPosition(max(0, ns))
        cur.setPosition(max(0, ne), QTextCursor.MoveMode.KeepAnchor)
        self.active_edit.setTextCursor(cur)
        self.active_edit.setFocus()
        self._set_status(self._tr(
            "st_color_line" if whole_line else "st_color_sel"))

    def _update_text_preview(self):
        """Redraw the live preview from the current (possibly edited) text."""
        if not hasattr(self, "preview"):
            return
        try:
            self.preview.set_text(self._current_text())
        except Exception:
            pass

    def _wire_preview(self):
        """Connect every control that affects appearance to the preview
        refresh."""
        try:
            self.font_picker.list.currentItemChanged.connect(
                lambda *a: self._update_text_preview())
            # also on familyChanged: a font set programmatically (a preset, or an
            # uninstalled name adopted by setCurrentFamily) blocks the list
            # signal above, so without this the live preview would keep the old
            # font while TextShapR already switched.
            self.font_picker.familyChanged.connect(
                lambda *a: self._update_text_preview())
        except Exception:
            pass
        for chk in (self.bold_chk, self.italic_chk, self.underline_chk,
                    self.liga_chk,
                    self.tidy_chk, self.comic_chk, self.crossbar_chk,
                    self.outline_chk, self.vertical_chk,
                    self.shadow_chk):
            chk.toggled.connect(lambda *a: self._update_text_preview())
        for combo in (self.align_combo, self.valign_combo, self.case_combo):
            combo.currentIndexChanged.connect(
                lambda *a: self._update_text_preview())
        for spin in (self.size_spin, self.pad_spin, self.spacing_spin,
                     self.outline_spin, self.outline2_spin,
                     self.shadow_x_spin, self.shadow_y_spin):
            spin.valueChanged.connect(lambda *a: self._update_text_preview())

    def _on_size_typed(self, *_a):
        """A size set BY HAND turns the automatic size off.

        Only when the field has the focus: every preset, every style that
        is applied and every batched row writes into this box too, and
        those must not turn anything off behind your back.
        """
        sw = getattr(self, "shapr_widget", None)
        if sw is None or not self._size_change_is_manual():
            return
        btn = getattr(sw, "autosize_btn", None)
        if btn is None or not btn.isChecked():
            return
        btn.setChecked(False)           # this re-fits through _reshuffle
        self._set_status(self._tr("st_size_manual"))

    def _size_change_is_manual(self):
        """Did the size field change because somebody typed in it?

        The field has the focus then, and does not when a preset or a
        batched row writes into it. Its own method so a test can answer
        it: a window that was never shown gives focus to nobody.
        """
        try:
            return bool(self.size_spin.hasFocus())
        except Exception:                           # noqa: BLE001
            return False

    def _bp_link_active(self):
        """True when a detected BubblR bubble is armed to receive the next
        Insert (boxes exist and a valid current bubble is set). While this
        holds, the Type tab's Insert fills that bubble (and advances) instead
        of using the document selection."""
        return (bool(self._bp_boxes)
                and 0 <= self._bp_current < len(self._bp_boxes))

    def _bp_step(self, delta):
        """Step the current-bubble pointer by delta (for the ◀/▶ redo
        buttons); clamps to the ends."""
        if not self._bp_boxes:
            return
        cur = self._bp_current if self._bp_current >= 0 else 0
        self._bp_set_current(max(0, min(cur + delta, len(self._bp_boxes) - 1)))

    def _bp_update_nav(self):
        """Show/label the Type-tab bubble stepper to mirror BubblR state."""
        if not hasattr(self, "bubble_nav_widget"):
            return
        have = bool(self._bp_boxes)
        self.bubble_nav_widget.setVisible(have)
        if have:
            cur = self._bp_current + 1 if self._bp_current >= 0 else 0
            self.bubble_lbl.setText(
                self._tr("bubble_of").format(cur=cur, n=len(self._bp_boxes)))

    def on_insert(self):
        if not self._pairs:
            self._set_status(self._tr("st_nothing"), error=True)
            return
        family = self.font_picker.currentFamily()
        if not family:
            self._set_status(self._tr("st_no_font"), error=True)
            return
        text = self._current_text()
        # default shape from the auto-fit + round toggles
        shape = "ellipse" if (self.auto_chk.isChecked()
                              and self.round_chk.isChecked()) else "rect"
        # When a BubblR bubble is armed, Insert fills THAT bubble: use its
        # rect as the box and its detected shape (round bubbles -> ellipse).
        box = None
        linked = self._bp_link_active()
        if linked:
            b = self._bp_boxes[self._bp_current]
            box = (b["x"], b["y"], b["w"], b["h"])
            # Fit to whatever suits the bubble: an ellipse for round speech
            # bubbles, a rectangle for caption boxes / SFX / free text.
            if self.auto_chk.isChecked():
                shape = ("rect" if b.get("kind") == "sfx"
                         else ("ellipse" if b.get("shape") == "round"
                               else "rect"))
        ok, key, fmt = insert_text_layer(
            text,
            family,
            self.size_spin.value(),
            self._color,
            self.auto_chk.isChecked(),
            self.size_spin.value(),
            self.pad_spin.value() / 100.0,
            self.spacing_spin.value() / 100.0,
            self.outline_chk.isChecked(),
            self._outline_color,
            self.outline_spin.value(),
            self.bold_chk.isChecked(),
            self.italic_chk.isChecked(),
            self.underline_chk.isChecked(),
            self.align_combo.currentData() or "center",
            self.case_combo.currentData() or "none",
            self.tidy_chk.isChecked(),
            shape,
            self.shadow_chk.isChecked(),
            self._shadow_color,
            self.shadow_x_spin.value(),
            self.shadow_y_spin.value(),
            self.valign_combo.currentData() or "middle",
            self._index + 1,
            hyphenate=self.hyph_chk.isChecked(),
            hyph_lang=self._hyph_lang_for(text),
            replace_existing=self.replace_chk.isChecked(),
            box=box,
            comic=self.comic_chk.isChecked(),
            crossbar_i=self.crossbar_chk.isChecked(),
            vertical=self.vertical_chk.isChecked(),
            ligatures=self.liga_chk.isChecked(),
            outline2_color=self._outline2_color,
            outline2_px=self.outline2_spin.value(),
            pattern_img=(self._ensure_outline_pattern_img()
                         if (self._patterns_on()
                             and self.outline_chk.isChecked()) else None),
            pattern_scale=self.outline_pattern_scale_spin.value(),
            soft=(self._patterns_on() and self.outline_chk.isChecked()
                  and self.style_soft_chk.isChecked()),
            soft_color=self._style_soft_color,
            soft_px=self.style_soft_width_spin.value(),
            soft_blur=self.style_soft_blur_spin.value(),
            soft_pattern=self.style_soft_pattern_chk.isChecked(),
            pattern_target=(self.outline_pattern_target_combo.currentData()
                            or "outline1"),
            fill_pattern=self._ensure_fill_pattern_img(),
            fill_scale=self.fill_pattern_scale_spin.value(),
            fill_stretch=getattr(self, "_fill_pattern_stretch", False),
        )
        self._set_status(self._insert_msg(key, fmt), error=not ok)
        if ok:
            self.font_picker.noteUsed(family)
            self._save_recents()
            self._save_settings()
            self._done.add(self._index)
            self._mark_done_row(self._index)
            self._schedule_session_save()
            if self._index < len(self._pairs) - 1:
                self._index += 1
            self._refresh_view()
            # in the BubblR flow, mark this bubble filled and step to the next
            if linked:
                self._bp_placed.add(self._bp_current)
                nxt = self._bp_next_bubble(self._bp_current + 1)
                self._bp_set_current(nxt if nxt is not None else -1)

    def _on_balloon_changed(self, *_args):
        """Name the text type the selected shape carries, so the shape list
        reads as what it means (cloud = thought) and not just how it looks."""
        sid = self.balloon_combo.currentData() or ""
        tid = BAL.SHAPE_FOR_TYPE.get(sid)
        self.balloon_hint.setText(
            self._tr("balloon_hint").format(kind=self._tr("tt_" + tid))
            if tid else "")

    def on_insert_balloon(self):
        """Draw the balloon itself as its own vector layer.

        Uses the same box as Insert does — the armed BubblR bubble if there is
        one, otherwise the selection — so a detected bubble can be redrawn in
        place. The balloon is a separate layer from the text on purpose: it has
        to sit under it, and the typesetter still has to move the tail to the
        speaker's mouth.
        """
        app = Krita.instance()
        doc = app.activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        if self._bp_link_active():
            b = self._bp_boxes[self._bp_current]
            box = (b["x"], b["y"], b["w"], b["h"])
        else:
            sel = doc.selection()
            if sel is None:
                self._set_status(self._tr("st_balloon_no_box"), error=True)
                return
            box = (sel.x(), sel.y(), sel.width(), sel.height())
        shape = self.balloon_combo.currentData() or "oval"
        svg = BAL.balloon_svg(shape, box[0], box[1], box[2], box[3],
                              doc.width(), doc.height(),
                              tail=self.balloon_tail_chk.isChecked())
        if svg is None:
            self._set_status(self._tr("st_balloon_no_box"), error=True)
            return
        try:
            vlayer = doc.createVectorLayer(
                "TypeR — balloon ({})".format(shape))
            doc.rootNode().addChildNode(vlayer, None)
            vlayer.addShapesFromSvg(svg)
            doc.refreshProjection()
        except Exception as exc:   # pragma: no cover - depends on the Krita version
            self._set_status(
                self._tr("st_balloon_fail").format(exc=exc), error=True)
            return
        self._set_status(self._tr("st_balloon_inserted").format(
            shape=self._tr("balloon_" + shape)))

    def _insert_msg(self, key, fmt):
        """Status message for an insert result; notes when old layer(s) of the
        same line were replaced."""
        if fmt.get("px"):
            self._last_insert_px = fmt["px"]   # for TextShapR 'match size'
        msg = self._tr(key).format(**fmt)
        if fmt.get("replaced"):
            msg += "  " + self._tr("st_replaced")
        return msg

    def insert_arrangement(self, cand, advance, replace=None):
        """Insert a TextShapR candidate through the normal insert path. The
        chosen line breaks (and any hyphens) are baked into the text as hard
        breaks, and the size is capped at the candidate's px, so the layer
        matches the thumbnail exactly. Returns True on success."""
        family = self.font_picker.currentFamily()
        if not family:
            self._set_status(self._tr("st_no_font"), error=True)
            return False
        baked = "\n".join(L.runs_markup(runs) for runs in cand["lines"])
        ok, key, fmt = insert_text_layer(
            baked,
            family,
            cand["px"],
            self._color,
            True,                  # auto-fit (respects the baked hard breaks)
            cand["px"],            # cap at the candidate's size = WYSIWYG
            self.pad_spin.value() / 100.0,
            self.spacing_spin.value() / 100.0,
            self.outline_chk.isChecked(),
            self._outline_color,
            self.outline_spin.value(),
            self.bold_chk.isChecked(),
            self.italic_chk.isChecked(),
            self.underline_chk.isChecked(),
            self.align_combo.currentData() or "center",
            "none",                # case/tidy were applied at candidate time
            False,
            "rect",                # breaks are baked in -> rect reproduces them
            self.shadow_chk.isChecked(),
            self._shadow_color,
            self.shadow_x_spin.value(),
            self.shadow_y_spin.value(),
            self.valign_combo.currentData() or "middle",
            self._index + 1,
            hyphenate=False,       # hyphens are already in the baked text
            replace_existing=(self.replace_chk.isChecked()
                              if replace is None else replace),
            ligatures=self.liga_chk.isChecked(),
            outline2_color=self._outline2_color,
            outline2_px=self.outline2_spin.value(),
            pattern_img=(self._ensure_outline_pattern_img()
                         if (self._patterns_on()
                             and self.outline_chk.isChecked()) else None),
            pattern_scale=self.outline_pattern_scale_spin.value(),
            soft=(self._patterns_on() and self.outline_chk.isChecked()
                  and self.style_soft_chk.isChecked()),
            soft_color=self._style_soft_color,
            soft_px=self.style_soft_width_spin.value(),
            soft_blur=self.style_soft_blur_spin.value(),
            soft_pattern=self.style_soft_pattern_chk.isChecked(),
            pattern_target=(self.outline_pattern_target_combo.currentData()
                            or "outline1"),
            fill_pattern=self._ensure_fill_pattern_img(),
            fill_scale=self.fill_pattern_scale_spin.value(),
            fill_stretch=getattr(self, "_fill_pattern_stretch", False),
        )
        self._set_status(self._insert_msg(key, fmt), error=not ok)
        if ok:
            self.font_picker.noteUsed(family)
            self._save_recents()
            self._save_settings()
            if self._pairs:
                self._done.add(self._index)
                self._mark_done_row(self._index)
                self._schedule_session_save()
                if advance and self._index < len(self._pairs) - 1:
                    self._index += 1
                self._refresh_view()
        # a batch in review mode is waiting for exactly this: the shape for
        # the current bubble was applied, so book it and move on
        if ok and self._bp_run is not None and self._bp_run.get("waiting"):
            self._bp_batch_continue()
        return ok

    def _show_current(self):
        # The notes belong to the line being shown, so they are refreshed
        # here rather than in _refresh_view: the table's own selection
        # never went through that one.
        self._refresh_comments()
        total = len(self._pairs)
        if total == 0:
            self.counter.setText("0 / 0")
            self.active_edit.blockSignals(True)
            self.active_edit.setPlainText("")
            self.active_edit.blockSignals(False)
            self.jp_ref.setText("")
            self._sync_page_indicator()
            self._update_text_preview()
            return
        self.counter.setText("{} / {}   \u2713 {}".format(
            self._index + 1, total, len(self._done)))
        ja, en = self._pairs[self._index]
        main_txt = en if en.strip() else ja
        # optional: pick the character from a "Name:" speaker prefix and strip it
        main_txt = self._maybe_auto_character(main_txt)
        # whether what the field shows IS the line, which decides if an edit
        # in it may be written back (see _write_back_active)
        self._field_verbatim = (main_txt == en)
        self.active_edit.blockSignals(True)
        self.active_edit.setPlainText(main_txt)
        self.active_edit.blockSignals(False)
        if en.strip() and ja.strip():
            self.jp_ref.setText("JP: " + ja)
        else:
            self.jp_ref.setText("")
        self._sync_page_indicator()
        # refresh the live preview (textChanged is blocked here)
        self._update_text_preview()

    def _comment_where(self, c):
        """"line 5" or "lines 4\u20136" - what the note is actually about.

        It used to say "this line" or "this page". "This page" was both
        wrong and unhelpful: wrong because a note marking three lines is
        not a note about the page, and unhelpful because the one thing
        worth saying is how far it reaches - which is also the answer to
        "why is this still up, I have moved on".
        """
        if not c.lines:
            return ""
        first, last = c.lines[0] + 1, c.lines[-1] + 1
        if first == last:
            return self._tr("cm_line_n").format(n=first)
        return self._tr("cm_lines_n").format(a=first, b=last)

    def _refresh_comments(self):
        """The notes for the line in front of you, or nothing at all.

        Called from _show_current, which is every path that puts a line
        in front - stepping, clicking a row, loading a script, a batch
        run moving on. It used to hang off _refresh_view, which the
        table's own selection does not go through, so clicking from
        line to line left the line before's notes standing until
        something else happened to refresh.

        Rebuilt only when the notes themselves change: setHtml scrolls a
        long note back to the top, and the line in front is re-shown for
        all sorts of reasons that have nothing to do with the notes.
        """
        panel = getattr(self, "_comments_panel", None)
        if panel is None:
            return
        cs = (CM.for_unit(getattr(self, "_script_comments", []) or [],
                          self._index, self._pair_pages)
              if self._pairs else [])
        if not cs:
            self._comments_shown = None
            panel.setVisible(False)          # nothing to say -> take no room
            return
        parts = []
        for c in cs:
            where = self._comment_where(c)
            head = " \u00b7 ".join(x for x in (c.author, c.date, where) if x)
            body = _html.escape(c.text).replace("\n", "<br>")
            body = _LINKIFY.sub(r'<a href="\g<0>">\g<0></a>', body)
            for r in c.replies:
                body += ("<br><span style='color:#888'>\u21b3 %s</span>"
                         % _html.escape(r))
            parts.append(
                "<div style='margin-bottom:9px'>"
                "<span style='color:#888;font-size:11px'>%s</span><br>%s</div>"
                % (_html.escape(head), body))
        html = "".join(parts)
        if html != getattr(self, "_comments_shown", None):
            self.comments_view.setHtml(html)
            self._comments_shown = html
        panel.setVisible(True)

    def _refresh_view(self):
        self._show_current()            # which refreshes the notes
        # sync the table selection without feedback
        if self._pairs and 0 <= self._index < self.table.rowCount():
            self.table.blockSignals(True)
            self.table.selectRow(self._index)
            self.table.blockSignals(False)

    # mandatory override from DockWidget
    # ------------------------------------------------------------------
    # BubblR tab: detect bubbles, map script lines, per-bubble styles
    # ------------------------------------------------------------------

    def _build_batch_tab(self, lay):
        """The Batch tab: mark the bubbles, pair a line with each, fill them.

        Deliberately independent of the BubblR tab. The marking tools here are
        a second set of buttons for the SAME modes (see `_bp_register_mode_btn`)
        and the overlay is a second view of the SAME box list, so you can mark
        in either tab — but you never need to open BubblR, and it can stay
        switched off entirely. Detection is offered as an accelerator, not as a
        prerequisite.
        """
        app = Krita.instance()

        # marking tools: everything needed to get boxes onto the page
        _mk_pb = self._new_panel("batch_mark", "batch")
        mk = _mk_pb.body_layout()

        row = FlowLayout()
        self.batch_add_sel_btn = QPushButton()
        self.batch_add_sel_btn.clicked.connect(self.on_bp_add_from_selection)
        row.addWidget(self.batch_add_sel_btn)
        self.batch_edit_btn = QPushButton()
        self.batch_edit_btn.setCheckable(True)
        self.batch_edit_btn.toggled.connect(self._on_bp_edit_toggle)
        self._bp_register_mode_btn("edit", self.batch_edit_btn)
        row.addWidget(self.batch_edit_btn)
        self.batch_shape_btn = QPushButton()
        self.batch_shape_btn.setCheckable(True)
        self.batch_shape_btn.toggled.connect(self._on_bp_shapemark_toggle)
        self._bp_register_mode_btn("shape", self.batch_shape_btn)
        row.addWidget(self.batch_shape_btn)
        self.batch_sfxmark_btn = QPushButton()
        self.batch_sfxmark_btn.setCheckable(True)
        self.batch_sfxmark_btn.toggled.connect(self._on_bp_sfxmark_toggle)
        self._bp_register_mode_btn("sfx", self.batch_sfxmark_btn)
        row.addWidget(self.batch_sfxmark_btn)
        self.batch_order_btn = QPushButton()
        self.batch_order_btn.setCheckable(True)
        self.batch_order_btn.toggled.connect(self._on_bp_order_toggle)
        self._bp_register_mode_btn("order", self.batch_order_btn)
        row.addWidget(self.batch_order_btn)
        self.batch_detect_btn = QPushButton()
        self.batch_detect_btn.clicked.connect(self.on_bp_detect)
        # detection is BubblR's: when that is locked off, this goes with it.
        # Everything else on this tab keeps working — marking by hand never
        # needed the detector.
        self.batch_detect_btn.setVisible(not BUBBLR_LOCKED)
        row.addWidget(self.batch_detect_btn)
        self.batch_clear_btn = QPushButton()
        self.batch_clear_btn.clicked.connect(self.on_batch_clear_boxes)
        row.addWidget(self.batch_clear_btn)
        # explicit refresh for when the document changed while the tab was open
        self.batch_page_btn = QPushButton()
        self.batch_page_btn.clicked.connect(lambda *_a: self.batch_show_page())
        row.addWidget(self.batch_page_btn)
        mk.addLayout(row)

        self.batch_mark_hint = QLabel("")
        self.batch_mark_hint.setStyleSheet("color: gray;")
        self.batch_mark_hint.setWordWrap(True)
        mk.addWidget(self.batch_mark_hint)
        lay.addWidget(_mk_pb)

        # the tab's own page view
        _ov_pb = self._new_panel("batch_overlay", "batch")
        self.batch_overlay = self._new_bubble_overlay()
        _ov_pb.body_layout().addWidget(self.batch_overlay, 2)
        lay.addWidget(_ov_pb, 2)

        # the script's own side of the pairing: the lines of this page,
        # ticked, in the order they will be placed
        _bl_pb = self._new_panel("batch_lines", "batch")
        bl = _bl_pb.body_layout()
        srow = QHBoxLayout()
        self.bp_script_lbl = QLabel()
        srow.addWidget(self.bp_script_lbl)
        self.bp_script_combo = NoScrollComboBox()
        self.bp_script_combo.currentIndexChanged.connect(
            self._bp_script_pick)
        srow.addWidget(self.bp_script_combo, 1)
        bl.addLayout(srow)
        self.bp_lines_hint = QLabel()
        self.bp_lines_hint.setStyleSheet("color: gray;")
        self.bp_lines_hint.setWordWrap(True)
        bl.addWidget(self.bp_lines_hint)
        self.bp_lines_list = QListWidget()
        self.bp_lines_list.setAlternatingRowColors(True)
        self.bp_lines_list.setMinimumHeight(120)
        # a click on the selected row opens it for typing, the way a list of
        # lines in a script tool does; F2 does too
        self.bp_lines_list.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed)
        self._bp_line_delegate = ScriptLineDelegate(self.bp_lines_list)
        self._bp_line_delegate.enterPressed.connect(self._bp_line_enter)
        self.bp_lines_list.setItemDelegate(self._bp_line_delegate)
        self.bp_lines_list.itemChanged.connect(self._bp_lines_changed)
        self.bp_lines_list.currentRowChanged.connect(self._bp_lines_row)
        self.bp_lines_list.currentRowChanged.connect(
            self._bp_lines_row_edit)
        bl.addWidget(self.bp_lines_list, 1)
        row = FlowLayout()
        self.bp_lines_all_btn = QPushButton()
        self.bp_lines_all_btn.clicked.connect(
            lambda *_a: self._bp_lines_set_all(True))
        row.addWidget(self.bp_lines_all_btn)
        self.bp_lines_none_btn = QPushButton()
        self.bp_lines_none_btn.clicked.connect(
            lambda *_a: self._bp_lines_set_all(False))
        row.addWidget(self.bp_lines_none_btn)
        self.bp_lines_open_btn = QPushButton()
        self.bp_lines_open_btn.clicked.connect(self._bp_lines_only_open)
        row.addWidget(self.bp_lines_open_btn)
        bl.addLayout(row)
        erow = QHBoxLayout()
        self.bp_line_lbl = QLabel()
        erow.addWidget(self.bp_line_lbl)
        self.bp_line_add_btn = QPushButton()
        self.bp_line_add_btn.clicked.connect(self._bp_line_add)
        erow.addWidget(self.bp_line_add_btn)
        bl.addLayout(erow)
        self.bp_line_edit = QPlainTextEdit()
        self.bp_line_edit.setMaximumHeight(62)
        self.bp_line_edit.textChanged.connect(self._bp_line_typed)
        bl.addWidget(self.bp_line_edit)
        self.bp_lines_count = QLabel("")

        self.bp_lines_count.setStyleSheet("color: gray;")
        bl.addWidget(self.bp_lines_count)
        lay.addWidget(_bl_pb, 1)

        # batch: which line goes into which bubble, then fill them all
        _bt_pb = self._new_panel("bubblr_batch", "batch")
        bt = _bt_pb.body_layout()

        row = FlowLayout()
        self.bp_batch_assign_btn = QPushButton()
        self.bp_batch_assign_btn.clicked.connect(self.on_bp_batch_assign)
        row.addWidget(self.bp_batch_assign_btn)
        self.bp_batch_gap_btn = QPushButton()
        self.bp_batch_gap_btn.clicked.connect(self.on_bp_batch_gap)
        row.addWidget(self.bp_batch_gap_btn)
        self.bp_batch_ungap_btn = QPushButton()
        self.bp_batch_ungap_btn.clicked.connect(self.on_bp_batch_ungap)
        row.addWidget(self.bp_batch_ungap_btn)
        self.bp_batch_clear_btn = QPushButton()
        self.bp_batch_clear_btn.clicked.connect(self.on_bp_batch_clear)
        row.addWidget(self.bp_batch_clear_btn)
        # whole script vs. just this page: with page markers the batch draws
        # from the current page, which is what one image usually holds
        self.bp_batch_page_chk = QCheckBox()
        self.bp_batch_page_chk.setChecked(True)
        self.bp_batch_page_chk.toggled.connect(
            lambda *_a: self._bp_lines_refresh(keep=False))
        row.addWidget(self.bp_batch_page_chk)
        # per-line style is off by default: the extra columns would only be in
        # the way on a page where every bubble is ordinary dialogue
        self.bp_batch_style_chk = QCheckBox()
        self.bp_batch_style_chk.setChecked(
            app.readSetting("typer_kr", "batchStyle", "false") == "true")
        self.bp_batch_style_chk.toggled.connect(self._on_bp_batch_style_toggle)
        row.addWidget(self.bp_batch_style_chk)
        bt.addLayout(row)

        # picking a line for a bubble, made short
        row = FlowLayout()
        self.bp_batch_all_btn = QPushButton()
        self.bp_batch_all_btn.clicked.connect(
            lambda *_a: self.bp_batch_table.selectAll())
        row.addWidget(self.bp_batch_all_btn)
        self.bp_batch_take_btn = QPushButton()
        self.bp_batch_take_btn.clicked.connect(self.on_bp_batch_take_line)
        row.addWidget(self.bp_batch_take_btn)
        self.bp_batch_pick_btn = QPushButton()
        self.bp_batch_pick_btn.setCheckable(True)
        self.bp_batch_pick_btn.toggled.connect(self._on_bp_batch_pick_toggle)
        row.addWidget(self.bp_batch_pick_btn)
        self.bp_batch_stamp_btn = QPushButton()
        self.bp_batch_stamp_btn.clicked.connect(self.on_bp_batch_stamp_style)
        row.addWidget(self.bp_batch_stamp_btn)
        self.bp_batch_unstamp_btn = QPushButton()
        self.bp_batch_unstamp_btn.clicked.connect(self.on_bp_batch_clear_style)
        row.addWidget(self.bp_batch_unstamp_btn)
        bt.addLayout(row)

        # filter for the line pickers: a long script makes a 200-entry dropdown
        self.bp_batch_search = QLineEdit()
        self.bp_batch_search.setClearButtonEnabled(True)
        self.bp_batch_search.textChanged.connect(
            lambda *_a: self._bp_batch_refresh())
        bt.addWidget(self.bp_batch_search)

        self.bp_batch_table = QTableWidget(0, 6)
        self.bp_batch_table.verticalHeader().setVisible(False)
        self.bp_batch_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        # several rows at once: give three bubbles the same preset, clear a
        # block of pairings, stamp a style onto a whole conversation
        self.bp_batch_table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.bp_batch_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.bp_batch_table.itemSelectionChanged.connect(
            self._on_bp_batch_row)
        hh = self.bp_batch_table.horizontalHeader()
        hh.setStretchLastSection(True)
        bt.addWidget(self.bp_batch_table, 1)

        row = FlowLayout()
        self.bp_batch_start_btn = QPushButton()
        self.bp_batch_start_btn.clicked.connect(self.on_bp_batch_start)
        self.bp_batch_start_btn.setEnabled(False)
        row.addWidget(self.bp_batch_start_btn)
        self.bp_batch_stop_btn = QPushButton()
        self.bp_batch_stop_btn.clicked.connect(self.on_bp_batch_stop)
        self.bp_batch_stop_btn.setEnabled(False)
        row.addWidget(self.bp_batch_stop_btn)
        # review: stop at every bubble with the shape cards up, instead of
        # taking the recommended one unattended
        self.bp_batch_review_chk = QCheckBox()
        row.addWidget(self.bp_batch_review_chk)
        self.bp_batch_undo_btn = QPushButton()
        self.bp_batch_undo_btn.clicked.connect(self.on_bp_batch_undo)
        self.bp_batch_undo_btn.setEnabled(False)
        row.addWidget(self.bp_batch_undo_btn)
        bt.addLayout(row)

        self.bp_batch_status = QLabel("")
        self.bp_batch_status.setStyleSheet("color: gray;")
        self.bp_batch_status.setWordWrap(True)
        bt.addWidget(self.bp_batch_status)
        lay.addWidget(_bt_pb, 1)

    def on_batch_clear_boxes(self):
        """Throw away every box and start marking from scratch."""
        if not self._bp_boxes:
            return
        self._bp_boxes = []
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()
        self._set_status(self._tr("st_batch_boxes_cleared"))

    def batch_show_page(self, quiet=False):
        """Load the open document into the Batch tab's overlay without running
        detection — marking by hand needs the page, nothing else.

        `quiet` suppresses the "no document" complaint, for the automatic
        refresh when the tab is opened.
        """
        doc = Krita.instance().activeDocument()
        if doc is None:
            if not quiet:
                self._set_status(self._tr("st_no_doc"), error=True)
            return False
        w, h = doc.width(), doc.height()
        try:
            thumb = doc.thumbnail(600, max(1, int(h * 600 / float(w))))
        except Exception:
            return False
        self._bp_set_page(thumb, w, h)
        return True

    def _build_bubblr_tab(self, lay):
        app = Krita.instance()

        # detection controls live in one movable panel; the overlay preview in
        # another so the two can be reordered / moved like every other panel.
        _det_pb = self._new_panel("bubblr_detect", "bubblr")
        det = _det_pb.body_layout()

        # detection row: backend + actions (wraps to the docker width)
        row = FlowLayout()
        self.bp_backend_combo = NoScrollComboBox()
        self.bp_backend_combo.addItem("", "heur")
        self.bp_backend_combo.addItem("", "ai")
        saved = app.readSetting("typer_kr", "bpBackend", "")
        if not saved:
            saved = "ai" if AB.find_ai_dir(
                app.readSetting("typer_kr", "aidir", "")) else "heur"
        self.bp_backend_combo.setCurrentIndex(1 if saved == "ai" else 0)
        self.bp_backend_combo.currentIndexChanged.connect(
            self._on_bp_backend)
        row.addWidget(self.bp_backend_combo)
        self.bp_detect_btn = QPushButton()
        self.bp_detect_btn.clicked.connect(self.on_bp_detect)
        row.addWidget(self.bp_detect_btn)
        self.bp_add_sel_btn = QPushButton()
        self.bp_add_sel_btn.clicked.connect(self.on_bp_add_from_selection)
        row.addWidget(self.bp_add_sel_btn)
        self.bp_reset_btn = QPushButton()
        self.bp_reset_btn.clicked.connect(self.on_bp_reset_order)
        row.addWidget(self.bp_reset_btn)
        # "Set reading order": while active, click the bubbles in the order
        # you want them numbered (finish by clicking them all, or click again
        # to cancel). Same effect as Ctrl+clicking, but as an explicit mode.
        self.bp_order_btn = QPushButton()
        self.bp_order_btn.setCheckable(True)
        self.bp_order_btn.toggled.connect(self._on_bp_order_toggle)
        self._bp_register_mode_btn("order", self.bp_order_btn)
        row.addWidget(self.bp_order_btn)
        # "Mark SFX": while active, click a box to flip it between speech
        # bubble and SFX / free text (blue). Same mode idea as 'Set order'.
        self.bp_sfxmark_btn = QPushButton()
        self.bp_sfxmark_btn.setCheckable(True)
        self.bp_sfxmark_btn.toggled.connect(self._on_bp_sfxmark_toggle)
        self._bp_register_mode_btn("sfx", self.bp_sfxmark_btn)
        row.addWidget(self.bp_sfxmark_btn)
        # "Toggle shape": while active, click a box to force it round <-> rect
        # (overrides the auto shape from the fill ratio).
        self.bp_shape_btn = QPushButton()
        self.bp_shape_btn.setCheckable(True)
        self.bp_shape_btn.toggled.connect(self._on_bp_shapemark_toggle)
        self._bp_register_mode_btn("shape", self.bp_shape_btn)
        row.addWidget(self.bp_shape_btn)
        # "Edit boxes": draw a new box on empty canvas, drag a box body to move
        # it, drag a corner to resize; right-click still removes.
        self.bp_edit_btn = QPushButton()
        self.bp_edit_btn.setCheckable(True)
        self.bp_edit_btn.toggled.connect(self._on_bp_edit_toggle)
        self._bp_register_mode_btn("edit", self.bp_edit_btn)
        row.addWidget(self.bp_edit_btn)
        # "Panel order": use Magi to detect comic panels and renumber the
        # bubbles panel-by-panel (fixes interleaving across side-by-side panels)
        self.bp_panelorder_btn = QPushButton()
        self.bp_panelorder_btn.clicked.connect(self.on_bp_panel_order)
        row.addWidget(self.bp_panelorder_btn)
        # Save / load the current boxes to a JSON sidecar, so labelling a page
        # can be paused and resumed (correct now, export later).
        self.bp_save_btn = QPushButton()
        self.bp_save_btn.clicked.connect(self.on_bp_save_boxes)
        row.addWidget(self.bp_save_btn)
        self.bp_load_btn = QPushButton()
        self.bp_load_btn.clicked.connect(self.on_bp_load_boxes)
        row.addWidget(self.bp_load_btn)
        det.addLayout(row)

        # AI model + sensitivity (which weights, and the detection thresholds)
        mrow = FlowLayout()
        self.bp_model_lbl = QLabel()
        mrow.addWidget(self.bp_model_lbl)
        self.bp_model_combo = NoScrollComboBox()
        self.bp_model_combo.addItem("", "auto")
        self.bp_model_combo.addItem("", "baseline")
        self.bp_model_combo.addItem("", "finetuned")
        self.bp_model_combo.addItem("", "kitsumed")
        self.bp_model_combo.addItem("", "hybrid")
        _mi = {"auto": 0, "baseline": 1, "finetuned": 2,
               "kitsumed": 3, "hybrid": 4}.get(
            app.readSetting("typer_kr", "bpModel", "auto"), 0)
        self.bp_model_combo.setCurrentIndex(_mi)
        self.bp_model_combo.currentIndexChanged.connect(
            lambda *_a: Krita.instance().writeSetting(
                "typer_kr", "bpModel",
                self.bp_model_combo.currentData() or "auto"))
        mrow.addWidget(self.bp_model_combo)
        # "where are my models?" — lists what is installed and opens the folder
        self.bp_models_btn = QPushButton()
        self.bp_models_btn.clicked.connect(self.on_bp_show_models)
        mrow.addWidget(self.bp_models_btn)
        self.bp_conf_lbl = QLabel()
        mrow.addWidget(self.bp_conf_lbl)
        self.bp_conf_spin = NoScrollSpinBox()
        self.bp_conf_spin.setRange(5, 95)
        self.bp_conf_spin.setSuffix(" %")
        self.bp_conf_spin.setValue(self._read_int_setting("bpConf", 40))
        self.bp_conf_spin.valueChanged.connect(
            lambda v: Krita.instance().writeSetting(
                "typer_kr", "bpConf", str(v)))
        mrow.addWidget(self.bp_conf_spin)
        self.bp_sfxconf_lbl = QLabel()
        mrow.addWidget(self.bp_sfxconf_lbl)
        self.bp_sfxconf_spin = NoScrollSpinBox()
        self.bp_sfxconf_spin.setRange(5, 95)
        self.bp_sfxconf_spin.setSuffix(" %")
        self.bp_sfxconf_spin.setValue(self._read_int_setting("bpSfxConf", 20))
        self.bp_sfxconf_spin.valueChanged.connect(
            lambda v: Krita.instance().writeSetting(
                "typer_kr", "bpSfxConf", str(v)))
        mrow.addWidget(self.bp_sfxconf_spin)
        det.addLayout(mrow)

        # options row (SFX handling is off by default for now: sfx boxes are
        # dropped AND script lines matching the SFX word DB are skipped)
        row = FlowLayout()
        self.bp_text_chk = QCheckBox()
        self.bp_text_chk.setChecked(
            app.readSetting("typer_kr", "bpReqText", "true") == "true")
        self.bp_text_chk.toggled.connect(
            lambda on: Krita.instance().writeSetting(
                "typer_kr", "bpReqText", "true" if on else "false"))
        row.addWidget(self.bp_text_chk)
        self.bp_panels_chk = QCheckBox()
        # OFF by default, and the reason is the clock, not the quality:
        # panels.py loads the 2 GB model on every call, measured at 52 s
        # per page, and the detection waits for it - which from the outside
        # is Krita hanging. Worth switching on for a page that is ordered
        # badly, not for every detection.
        self.bp_panels_chk.setChecked(
            self.ai_opt("bpPanelOrder", "false") == "true")
        self.bp_panels_chk.toggled.connect(
            lambda on: self._write_ai_opt("bpPanelOrder",
                                          "true" if on else "false"))
        self.bp_sfx_chk = QCheckBox()
        self.bp_sfx_chk.setChecked(
            app.readSetting("typer_kr", "bpSfx", "false") == "true")
        self.bp_sfx_chk.toggled.connect(self._on_bp_sfx_toggle)
        row.addWidget(self.bp_sfx_chk)
        self.bp_rtl_chk = QCheckBox()
        self.bp_rtl_chk.setChecked(
            app.readSetting("typer_kr", "bpRtl", "true") == "true")
        self.bp_rtl_chk.toggled.connect(self._on_bp_rtl)
        row.addWidget(self.bp_rtl_chk)
        # Tiling: more accurate on big pages (finds small SFX/text) but slower
        # on weak machines. On by default; turn off for a fast, low-power run.
        self.bp_tile_chk = QCheckBox()
        self.bp_tile_chk.setChecked(
            app.readSetting("typer_kr", "bpTile", "false") == "true")
        self.bp_tile_chk.toggled.connect(
            lambda on: Krita.instance().writeSetting(
                "typer_kr", "bpTile", "true" if on else "false"))
        row.addWidget(self.bp_tile_chk)
        row.addWidget(self.bp_panels_chk)
        self.bp_cull_spin = NoScrollSpinBox()
        self.bp_cull_spin.setRange(5, 95)
        self.bp_cull_spin.setSuffix(" %")
        self.bp_cull_spin.setValue(self._read_int_setting("bpCull", 70))
        self.bp_cull_spin.valueChanged.connect(self._on_bp_cull_at)
        self.bp_cull_btn = QPushButton()
        self.bp_cull_btn.clicked.connect(self.on_bp_cull)
        row.addWidget(self.bp_cull_spin)
        row.addWidget(self.bp_cull_btn)
        det.addLayout(row)

        row = FlowLayout()
        self.bp_selfollow_chk = QCheckBox()
        self.bp_selfollow_chk.setChecked(
            app.readSetting("typer_kr", "bpSelFollow", "true") == "true")
        self.bp_selfollow_chk.toggled.connect(
            lambda on: Krita.instance().writeSetting(
                "typer_kr", "bpSelFollow", "true" if on else "false"))
        row.addWidget(self.bp_selfollow_chk)
        self.bp_sfx_db_btn = QPushButton()
        self.bp_sfx_db_btn.clicked.connect(self.on_bp_sfx_db)
        row.addWidget(self.bp_sfx_db_btn)
        det.addLayout(row)

        # short hint: BubblR only marks the bubbles; text is placed from Type
        self.bp_hint_lbl = QLabel("")
        self.bp_hint_lbl.setStyleSheet("color: gray;")
        self.bp_hint_lbl.setWordWrap(True)
        det.addWidget(self.bp_hint_lbl)

        # actions: only training export remains (placement is done in Type)
        row = QHBoxLayout()
        self.bp_export_btn = QPushButton()
        self.bp_export_btn.clicked.connect(self.on_bp_export_training)
        row.addWidget(self.bp_export_btn)
        row.addStretch(1)
        det.addLayout(row)
        lay.addWidget(_det_pb)


        # overlay preview: the numbered bubbles on the page thumbnail
        _ov_pb = self._new_panel("bubblr_overlay", "bubblr")
        self.bp_overlay = self._new_bubble_overlay()
        _ov_pb.body_layout().addWidget(self.bp_overlay, 2)
        lay.addWidget(_ov_pb, 2)

        self._on_bp_backend()

    def _new_bubble_overlay(self):
        """A page overlay wired to the shared box list.

        There is more than one of these — the BubblR tab has one and the Batch
        tab has its own — because a Qt widget can only live in one place at a
        time. They are *views*, not owners: every one of them renders
        `_bp_boxes` and reports clicks to the same handlers, so it makes no
        difference which one you mark in.
        """
        ov = BubbleOverlay()
        ov.boxClicked.connect(self._on_bp_box_clicked)
        ov.boxRemoved.connect(self._on_bp_box_removed)
        ov.boxAdded.connect(self._on_bp_box_added)
        ov.boxChanged.connect(self._on_bp_box_changed)
        ov.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # keyboard shortcuts while the overlay has focus (fast labelling)
        for keys, fn in (
                (("E", "."), lambda: self._bp_step(1)),
                (("Q", ","), lambda: self._bp_step(-1)),
                (("Delete", "Backspace"), self._bp_delete_current),
                (("S",), self._bp_toggle_current_sfx),
                (("R",), self._bp_toggle_current_shape)):
            for key in keys:
                sc = QShortcut(QKeySequence(key), ov)
                sc.setContext(Qt.ShortcutContext.WidgetShortcut)
                sc.activated.connect(fn)
        ov.set_weak_at(self._read_int_setting("bpCull", 70) / 100.0)
        self._bp_overlays.append(ov)
        if self._bp_page_thumb is not None:
            ov.set_page(*self._bp_page_thumb)      # a later view catches up
        return ov

    def _on_bp_backend(self, *_a):
        mode = self.bp_backend_combo.currentData() or "heur"
        Krita.instance().writeSetting("typer_kr", "bpBackend", mode)
        # the text filter is a heuristic-only concept
        self.bp_text_chk.setVisible(mode == "heur")

    def _on_bp_sfx_toggle(self, on):
        """Whether free-text (SFX) boxes are kept; applied on the next
        Detect run."""
        Krita.instance().writeSetting(
            "typer_kr", "bpSfx", "true" if on else "false")

    # -- SFX word database ---------------------------------------------------

    def _bp_sfx_db_path(self):
        """Path of sfx_db.json in the shared ai folder, or None (then the
        user words live in the Krita setting 'sfxDb')."""
        d = AB.find_ai_dir(
            Krita.instance().readSetting("typer_kr", "aidir", ""))
        return os.path.join(d, "sfx_db.json") if d else None

    def _bp_sfx_words(self):
        """Combined seed + user SFX vocabulary."""
        path = self._bp_sfx_db_path()
        if path:
            seed, user = BB.load_sfx_db(path)
        else:
            seed = list(BB.SFX_SEED_WORDS)
            try:
                raw = Krita.instance().readSetting("typer_kr", "sfxDb", "")
                user = json.loads(raw) if raw else []
            except Exception:
                user = []
        return list(seed) + [w for w in user if w]

    def _bp_user_sfx_words(self):
        path = self._bp_sfx_db_path()
        if path:
            return BB.load_sfx_db(path)[1]
        try:
            raw = Krita.instance().readSetting("typer_kr", "sfxDb", "")
            return json.loads(raw) if raw else []
        except Exception:
            return []

    def _bp_save_user_sfx_words(self, words):
        path = self._bp_sfx_db_path()
        if path:
            seed, _user = BB.load_sfx_db(path)
            BB.save_sfx_db(path, words, seed)
        else:
            try:
                Krita.instance().writeSetting(
                    "typer_kr", "sfxDb", json.dumps(list(words)))
            except Exception:
                pass

    def on_bp_sfx_db(self):
        """Tiny editor for the user part of the SFX vocabulary."""
        dlg = QDialog(self.widget())
        dlg.setWindowTitle(self._tr("bp_sfx_db"))
        lay = QVBoxLayout(dlg)
        hint = QLabel(self._tr("bp_sfx_dlg_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        edit = QPlainTextEdit()
        edit.setPlainText("\n".join(self._bp_user_sfx_words()))
        lay.addWidget(edit, 1)
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        dlg.resize(320, 380)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        words = [w.strip() for w in edit.toPlainText().split("\n")
                 if w.strip()]
        self._bp_save_user_sfx_words(words)

    # -- batch: which line goes into which bubble ------------------------------

    def _bp_batch_range(self):
        """(first, last_exclusive) script units the batch may draw from —
        the current page, or the whole script when that is switched off."""
        if self.bp_batch_page_chk.isChecked() and self._pages:
            return self._page_unit_range()
        return 0, len(self._pairs)

    def on_bp_batch_assign(self):
        """Map the script's lines onto the boxes, 1:1 in reading order.

        This is a *proposal*, not a commitment: detection is never perfect, so
        the point of the table below is that a wrong pairing can be corrected
        before anything is written to the page.
        """
        first, last = self._bp_batch_range()
        self._bp_assign, mismatch = BB.assign_units(
            self._bp_boxes, last, first_unit=first)
        self._bp_batch_refresh()
        n = sum(1 for u in self._bp_assign if u >= 0)
        if mismatch:
            self._bp_batch_note("st_bp_batch_mismatch", n=n,
                                lines=max(0, last - first),
                                boxes=len(self._bp_boxes))
        else:
            self._bp_batch_note("st_bp_batch_assigned", n=n)

    def on_bp_batch_clear(self):
        """Forget the pairing (the boxes themselves stay)."""
        self._bp_assign = [-1] * len(self._bp_boxes)
        self._bp_batch_refresh()
        self._bp_batch_note("st_bp_batch_cleared")

    def on_bp_batch_gap(self):
        """Insert a gap at the selected row: that bubble gets no line and
        everything below moves down one. The fix for a bubble detection
        missed — without it every following line would be off by one."""
        row = self.bp_batch_table.currentRow()
        if row < 0 or not self._bp_assign:
            self._bp_batch_note("st_bp_batch_pick_row")
            return
        self._bp_assign = BB.insert_gap(self._bp_assign, row)
        self._bp_batch_refresh()

    def on_bp_batch_ungap(self):
        """The counterpart: pull the lines below back up by one."""
        row = self.bp_batch_table.currentRow()
        if row < 0 or not self._bp_assign:
            self._bp_batch_note("st_bp_batch_pick_row")
            return
        self._bp_assign = BB.remove_gap(self._bp_assign, row, len(self._pairs))
        self._bp_batch_refresh()

    def _bp_batch_note(self, key, **fmt):
        """Write a line into the batch panel's own status label (the docker's
        status bar belongs to the Type tab's insert path)."""
        self.bp_batch_status.setText(self._tr(key).format(**fmt))

    def _on_bp_batch_row(self):
        """Selecting a single row arms that bubble, so the page view highlights
        the bubble whose line you are looking at. A multi-row selection arms
        nothing — it is about to be acted on as a block."""
        if len(self._bp_batch_rows()) != 1:
            return
        row = self.bp_batch_table.currentRow()
        if 0 <= row < len(self._bp_boxes) and row != self._bp_current:
            self._bp_set_current(row)

    @staticmethod
    def _short(text, n=40):
        """One-line, shortened preview of a script line."""
        text = (text or "").replace("\n", " ").strip()
        return text if len(text) <= n else text[:n - 1] + "…"

    def _bp_batch_unit_combo(self, row, first, last):
        """The per-row line picker: '—' plus every unit of the range, so a
        pairing can be corrected by hand without counting rows.

        The search box filters what is offered — a 200-line script otherwise
        makes a dropdown nobody wants to scroll. The row's OWN line always
        stays in the list, or changing an unrelated row's filter would silently
        drop pairings.
        """
        query = self.bp_batch_search.text().strip().lower()
        want = self._bp_assign[row] if row < len(self._bp_assign) else -1
        combo = NoScrollComboBox()
        combo.addItem(self._tr("bp_batch_none"), -1)
        for u in range(first, last):
            text = self._unit_text(u)
            if query and query not in text.lower() and u != want:
                continue
            combo.addItem("{n}  {t}".format(n=u + 1, t=self._short(text)), u)
        idx = combo.findData(want)
        combo.setCurrentIndex(max(0, idx))
        combo.currentIndexChanged.connect(
            lambda *_a, r=row, c=combo: self._on_bp_batch_pick(r, c))
        return combo

    def _bp_batch_font_combo(self, row):
        """Per-row font override: '—' means "use the font from the Type tab"."""
        combo = NoScrollComboBox()
        combo.addItem(self._tr("bp_batch_none"), "")
        for fam in self.font_picker.families():
            combo.addItem(fam, fam)
        want = (self._bp_style[row] or {}).get("font", "")
        idx = combo.findData(want)
        combo.setCurrentIndex(max(0, idx))
        combo.currentIndexChanged.connect(
            lambda *_a, r=row, c=combo: self._on_bp_batch_style_pick(
                r, "font", c.currentData()))
        return combo

    def _bp_batch_preset_combo(self, row):
        """Per-row preset override, offering the same presets as the Type tab
        (they are per manga/character, so the list follows the current one)."""
        combo = NoScrollComboBox()
        combo.addItem(self._tr("bp_batch_none"), None)
        for i in range(self.preset_combo.count()):
            data = self.preset_combo.itemData(i)
            if data is None:
                continue                    # the combo's own "(none)" entry
            combo.addItem(self.preset_combo.itemText(i), data)
        want = (self._bp_style[row] or {}).get("preset")
        idx = combo.findData(want) if want is not None else 0
        combo.setCurrentIndex(max(0, idx))
        combo.currentIndexChanged.connect(
            lambda *_a, r=row, c=combo: self._on_bp_batch_style_pick(
                r, "preset", c.currentData()))
        return combo

    def _on_bp_batch_style_pick(self, row, key, value):
        if not (0 <= row < len(self._bp_style)):
            return
        style = dict(self._bp_style[row] or {})
        if value:
            style[key] = value
        else:
            style.pop(key, None)
        self._bp_style[row] = style

    def _bp_batch_rows(self):
        """Selected rows, or the current one when nothing is selected."""
        rows = sorted({i.row() for i in
                       self.bp_batch_table.selectedIndexes()})
        if rows:
            return rows
        cur = self.bp_batch_table.currentRow()
        return [cur] if cur >= 0 else []

    def on_bp_batch_take_line(self):
        """Give the selected bubble(s) the line that is current in the Type
        tab, and the ones after it — the fast way to fix a whole run of
        pairings without opening a dropdown per row."""
        rows = self._bp_batch_rows()
        if not rows:
            self._bp_batch_note("st_bp_batch_pick_row")
            return
        unit = self._index
        for row in rows:
            if unit < len(self._pairs):
                self._bp_assign[row] = unit
                unit += 1
            else:
                self._bp_assign[row] = -1
        self._bp_batch_refresh()
        self._bp_batch_note("st_bp_batch_took", n=len(rows))

    def _on_bp_batch_pick_toggle(self, on):
        """'Assign by clicking': while on, clicking a line in the Type tab's
        table gives it to the current bubble row and steps to the next one, so
        a page is paired by clicking down the script."""
        if on:
            self._bp_batch_note("st_bp_batch_pick_mode")
            if self.bp_batch_table.currentRow() < 0 \
                    and self.bp_batch_table.rowCount():
                self.bp_batch_table.selectRow(0)

    def _bp_batch_line_clicked(self, unit):
        """A line was clicked in the Type tab while 'assign by clicking' is on."""
        if not getattr(self, "bp_batch_pick_btn", None) \
                or not self.bp_batch_pick_btn.isChecked():
            return False
        row = self.bp_batch_table.currentRow()
        if not (0 <= row < len(self._bp_assign)):
            return False
        self._bp_assign[row] = unit
        self._bp_batch_refresh()
        nxt = row + 1
        while nxt < len(self._bp_boxes) and (
                self._bp_boxes[nxt].get("kind") == "sfx"):
            nxt += 1                       # SFX boxes take no line
        if nxt < self.bp_batch_table.rowCount():
            self.bp_batch_table.selectRow(nxt)
        else:
            self.bp_batch_pick_btn.setChecked(False)
            self._bp_batch_note("st_bp_batch_pick_done")
        return True

    def on_bp_batch_stamp_style(self):
        """Store the current style (font + preset) on the selected rows."""
        rows = self._bp_batch_rows()
        if not rows:
            self._bp_batch_note("st_bp_batch_pick_row")
            return
        if not self.bp_batch_style_chk.isChecked():
            self.bp_batch_style_chk.setChecked(True)      # or it stays hidden
        style = {}
        fam = self.font_picker.currentFamily()
        if fam:
            style["font"] = fam
        data = self.preset_combo.currentData()
        if data is not None:
            style["preset"] = data
        for row in rows:
            if 0 <= row < len(self._bp_style):
                self._bp_style[row] = dict(style)
        self._bp_batch_refresh()
        self._bp_batch_note("st_bp_batch_styled", n=len(rows))

    def on_bp_batch_clear_style(self):
        """Drop the stored style from the selected rows (back to the global
        style from the Type/Style tabs)."""
        rows = self._bp_batch_rows()
        if not rows:
            self._bp_batch_note("st_bp_batch_pick_row")
            return
        for row in rows:
            if 0 <= row < len(self._bp_style):
                self._bp_style[row] = {}
        self._bp_batch_refresh()
        self._bp_batch_note("st_bp_batch_unstyled", n=len(rows))

    def _on_bp_batch_style_toggle(self, on):
        Krita.instance().writeSetting("typer_kr", "batchStyle",
                                      "true" if on else "false")
        self._bp_batch_refresh()

    def _on_bp_batch_pick(self, row, combo):
        if 0 <= row < len(self._bp_assign):
            data = combo.currentData()
            self._bp_assign[row] = -1 if data is None else int(data)
            self._bp_batch_fill_preview(row)

    def _bp_batch_fill_preview(self, row):
        """Put the assigned line's text into the preview column."""
        u = self._bp_assign[row] if row < len(self._bp_assign) else -1
        text = self._unit_text(u).replace("\n", " ").strip() if u >= 0 else ""
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        self.bp_batch_table.setItem(row, 2, item)

    def _bp_batch_fill_result(self, row, res):
        """The last run's verdict for one balloon, in the result column."""
        table = self.bp_batch_table
        if not res:
            table.setItem(row, 5, QTableWidgetItem(""))
            return
        if res.get("px"):
            key = "bp_res_odd" if res.get("odd") else "bp_res_placed"
            text = self._tr(key).format(px=int(res["px"]))
        else:
            text = self._tr("bp_res_" + (res.get("why") or "nofit"))
        item = QTableWidgetItem(text)
        item.setToolTip(self._tr("bp_res_tip"))
        table.setItem(row, 5, item)

    def _bp_batch_refresh(self):
        """Rebuild the assignment table from the boxes, the pairing and the
        per-row styles. Keeps the selection, so acting on several rows in a row
        does not mean re-selecting them each time."""
        table = getattr(self, "bp_batch_table", None)
        if table is None:
            return
        # the lines on offer changed (another page, another script, lines
        # edited): rebuild the list first, which pairs them and comes back
        lst = getattr(self, "bp_lines_list", None)
        if lst is not None and not getattr(self, "_bp_lines_busy", False):
            have = [u for u in (lst.item(i).data(Qt.ItemDataRole.UserRole)
                                for i in range(lst.count()))
                    if isinstance(u, int)]
            if have != self._bp_lines_units():
                # a different set of lines is on offer, so the ticks from the
                # old one mean nothing: another page starts with all of its
                # lines wanted, which is the ordinary case
                self._bp_lines_refresh(keep=False)
                return
        n = len(self._bp_boxes)
        if len(self._bp_assign) != n:
            self._bp_assign = (self._bp_assign + [-1] * n)[:n]
        if len(self._bp_style) != n:
            self._bp_style = (self._bp_style + [{}] * n)[:n]
        first, last = self._bp_batch_range()
        styled = self.bp_batch_style_chk.isChecked()
        keep = self._bp_batch_rows() if table.rowCount() == n else []
        cur = table.currentRow()
        table.blockSignals(True)
        table.setRowCount(n)
        table.setColumnHidden(3, not styled)
        table.setColumnHidden(4, not styled)
        results = getattr(self, "_bp_result", {}) or {}
        for row, b in enumerate(self._bp_boxes):
            self._bp_batch_fill_result(row, results.get(row))
            kind = b.get("kind", "bubble")
            label = "{n}  {k}".format(
                n=row + 1,
                k=self._tr("bp_batch_sfx") if kind == "sfx"
                else self._tr("bp_batch_" + (b.get("shape") or "rect")))
            table.setItem(row, 0, QTableWidgetItem(label))
            table.setCellWidget(row, 1,
                                self._bp_batch_unit_combo(row, first, last))
            self._bp_batch_fill_preview(row)
            if styled:
                table.setCellWidget(row, 3, self._bp_batch_font_combo(row))
                table.setCellWidget(row, 4, self._bp_batch_preset_combo(row))
            else:
                table.removeCellWidget(row, 3)
                table.removeCellWidget(row, 4)
        for row in keep:
            if 0 <= row < n:
                table.selectRow(row)
        if 0 <= cur < n:
            table.setCurrentCell(cur, 0)
        table.blockSignals(False)
        table.resizeColumnToContents(0)
        self._bp_lines_sync()
        self._bp_batch_update_buttons()

    # --- the script's side of a batch pairing ------------------------------
    def _bp_script_refresh(self):
        """The open scripts, as a picker, without losing the current one."""
        combo = getattr(self, "bp_script_combo", None)
        if combo is None:
            return
        combo.blockSignals(True)
        combo.clear()
        for i in range(self.script_tabs.count()):
            sid = self.script_tabs.tabData(i)
            combo.addItem(self.script_tabs.tabText(i), sid)
        idx = combo.findData(self._active_sid)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _bp_script_pick(self, _i=None):
        """Switching the script here switches the tab over there: one script
        is open at a time, and two places disagreeing about which would be
        worse than the walk to the other tab."""
        sid = self.bp_script_combo.currentData()
        if sid is None or sid == self._active_sid:
            return
        for i in range(self.script_tabs.count()):
            if self.script_tabs.tabData(i) == sid:
                self.script_tabs.setCurrentIndex(i)
                break

    def _bp_line_unit(self):
        """The unit the line field is showing, or -1."""
        lst = getattr(self, "bp_lines_list", None)
        it = lst.currentItem() if lst is not None else None
        if it is None:
            return -1
        u = it.data(Qt.ItemDataRole.UserRole)
        return u if isinstance(u, int) and 0 <= u < len(self._pairs) else -1

    def _bp_line_show(self):
        """Put the selected line into the field, without that counting as
        typing it."""
        field = getattr(self, "bp_line_edit", None)
        if field is None:
            return
        u = self._bp_line_unit()
        field.blockSignals(True)
        field.setPlainText(self._pairs[u][1] if u >= 0 else "")
        field.setEnabled(u >= 0)
        field.blockSignals(False)

    def _bp_line_typed(self):
        """What is typed goes into the script, so the run places it."""
        u = self._bp_line_unit()
        if u < 0:
            return
        ja, en = self._pairs[u]
        new = self.bp_line_edit.toPlainText()
        if new == en:
            return
        self._pairs[u] = (ja, new)
        self._line_changed(u, en, new)

    def _bp_lines_relabel(self, unit, text):
        """Keep the list row in step with the line, without rebuilding the
        list under the cursor while somebody is typing in it."""
        it = self._bp_lines_item(unit)
        if it is None:
            return
        self._bp_lines_busy = True
        self._bp_line_label(it, unit, text)
        self._bp_lines_busy = False

    def _bp_lines_item(self, unit):
        """The row holding this unit, or None - a page bar holds no unit."""
        lst = getattr(self, "bp_lines_list", None)
        if lst is None:
            return None
        for i in range(lst.count()):
            it = lst.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == unit:
                return it
        return None

    def _bp_line_add(self):
        """A line the script does not have, written where it is missed."""
        if not self._pairs:
            row = 0
        else:
            u = self._bp_line_unit()
            row = (u + 1) if u >= 0 else len(self._pairs)
        (self._pairs, self._pair_pages, self._done,
         self._index) = LP.insert_unit(self._pairs, self._pair_pages,
                                       self._done, self._index, row, ("", ""))
        self._pages = LP.rebuild_pages(self._pair_pages)
        self._populate_table()
        self._refresh_pages_combo()
        self._bp_lines_refresh(keep=True)
        lst = self.bp_lines_list
        for i in range(lst.count()):
            if lst.item(i).data(Qt.ItemDataRole.UserRole) == row:
                lst.setCurrentRow(i)
                break
        self.bp_line_edit.setFocus()
        self._mark_hand_edited()

    def _bp_page_row(self, label):
        """The bar that says a page begins here. It holds no line: it is not
        selectable, not tickable and not typed into."""
        it = QListWidgetItem(self._tr("tbl_page_tip").format(p=label))
        it.setData(Qt.ItemDataRole.UserRole, None)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        tint = QColor(self.bp_lines_list.palette().highlight().color())
        tint.setAlpha(46)
        it.setBackground(QBrush(tint))
        f = QFont(it.font())
        f.setBold(True)
        it.setFont(f)
        return it

    def _bp_line_label(self, item, unit, text=None):
        """Write the row: the number and the bubble in what is shown, the
        line itself in what is edited."""
        if text is None:
            text = self._pairs[unit][1] if unit < len(self._pairs) else ""
        flat = " ".join((text or "").split())
        where = ""
        for box, u in enumerate(self._bp_assign or []):
            if u == unit:
                where = "   " + self._tr("bp_lines_to").format(n=box + 1)
                break
        item.setData(ScriptLineDelegate.TEXT_ROLE, text or "")
        item.setData(Qt.ItemDataRole.DisplayRole,
                     "%d  %s%s" % (unit + 1, flat, where))

    def _bp_line_enter(self):
        """Enter in a line: write the next one under it."""
        self._bp_line_add()

    def _bp_lines_units(self):
        """The unit indices on offer - this page, or the whole script."""
        first, last = self._bp_batch_range()
        return list(range(max(0, first), min(last, len(self._pairs))))

    def _bp_lines_refresh(self, keep=True):
        """Rebuild the line list for the current range.

        `keep` carries the ticks over when the same lines are still on offer;
        a different page starts with everything ticked, because the ordinary
        case is "this page's lines go onto this page".
        """
        lst = getattr(self, "bp_lines_list", None)
        if lst is None:
            return
        units = self._bp_lines_units()
        before = self._bp_lines_checked() if keep else None
        starts = dict((first, label) for (label, first)
                      in LP.rebuild_pages(self._pair_pages))
        self._bp_lines_busy = True
        lst.clear()
        for u in units:
            if u in starts and starts[u] not in ("", None):
                lst.addItem(self._bp_page_row(starts[u]))
            text = self._pairs[u][1] if u < len(self._pairs) else ""
            if not (text or "").strip() and u < len(self._pairs):
                text = self._pairs[u][0]
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, u)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable
                        | Qt.ItemFlag.ItemIsEditable)
            on = (u in before) if before is not None else True
            it.setCheckState(Qt.CheckState.Checked if on
                             else Qt.CheckState.Unchecked)
            if u in self._done:
                it.setToolTip(self._tr("bp_lines_done"))
            self._bp_line_label(it, u, text)
            lst.addItem(it)
        self._bp_lines_busy = False
        self._bp_script_refresh()
        self._bp_line_show()
        self._bp_lines_apply()

    def _bp_lines_checked(self):
        """The ticked unit indices, in list order - the order they go in."""
        lst = getattr(self, "bp_lines_list", None)
        if lst is None:
            return []
        out = []
        for i in range(lst.count()):
            it = lst.item(i)
            u = it.data(Qt.ItemDataRole.UserRole)
            if isinstance(u, int) and it.checkState() == Qt.CheckState.Checked:
                out.append(u)
        return out

    def _bp_lines_apply(self):
        """Pair the ticked lines with the bubbles and show the result."""
        if getattr(self, "_bp_lines_busy", False):
            return
        chosen = self._bp_lines_checked()
        self._bp_assign, left = BB.assign_chosen(self._bp_boxes, chosen)
        if left:
            self._bp_batch_note("bp_lines_left", n=left)
        self._bp_batch_refresh()

    def _bp_lines_changed(self, item=None):
        """A row changed: either it was ticked, or it was typed into."""
        if item is not None and not getattr(self, "_bp_lines_busy", False):
            unit = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(unit, int) and 0 <= unit < len(self._pairs):
                typed = item.data(ScriptLineDelegate.TEXT_ROLE)
                if typed is not None and typed != self._pairs[unit][1]:
                    ja, _en = self._pairs[unit]
                    self._pairs[unit] = (ja, typed)
                    self._bp_lines_busy = True
                    self._bp_line_label(item, unit, typed)
                    self._bp_lines_busy = False
                    self._line_changed(unit, _en, typed)
                    self._bp_line_show()
        self._bp_lines_apply()

    def _bp_lines_row_edit(self, _row=None):
        self._bp_line_show()

    def _bp_lines_row(self, row):
        """Clicking a line arms the bubble it is going into, so the page
        view shows where this line will land."""
        lst = getattr(self, "bp_lines_list", None)
        if lst is None or row < 0 or getattr(self, "_bp_lines_busy", False):
            return
        unit = lst.item(row).data(Qt.ItemDataRole.UserRole)
        if not isinstance(unit, int):
            return
        for box, u in enumerate(self._bp_assign or []):
            if u == unit:
                self.bp_batch_table.selectRow(box)
                break

    def _bp_lines_set_all(self, on):
        lst = getattr(self, "bp_lines_list", None)
        if lst is None:
            return
        self._bp_lines_busy = True
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for i in range(lst.count()):
            if isinstance(lst.item(i).data(Qt.ItemDataRole.UserRole), int):
                lst.item(i).setCheckState(state)
        self._bp_lines_busy = False
        self._bp_lines_apply()

    def _bp_lines_only_open(self):
        """Tick what is not marked done yet."""
        lst = getattr(self, "bp_lines_list", None)
        if lst is None:
            return
        self._bp_lines_busy = True
        for i in range(lst.count()):
            it = lst.item(i)
            u = it.data(Qt.ItemDataRole.UserRole)
            if not isinstance(u, int):
                continue
            it.setCheckState(Qt.CheckState.Unchecked if u in self._done
                             else Qt.CheckState.Checked)
        self._bp_lines_busy = False
        self._bp_lines_apply()

    def _bp_lines_sync(self):
        """Show which bubble each line is going into, without re-pairing."""
        lst = getattr(self, "bp_lines_list", None)
        if lst is None:
            return
        where = {}
        for box, u in enumerate(self._bp_assign or []):
            if u is not None and u >= 0:
                where[u] = box + 1
        self._bp_lines_busy = True
        for i in range(lst.count()):
            it = lst.item(i)
            u = it.data(Qt.ItemDataRole.UserRole)
            if isinstance(u, int):
                self._bp_line_label(it, u)
        self._bp_lines_busy = False
        # the page bars are rows too, and counting them as lines would
        # claim the script has more than it has
        total = sum(1 for i in range(lst.count())
                    if isinstance(lst.item(i).data(Qt.ItemDataRole.UserRole),
                                  int))
        self.bp_lines_count.setText(self._tr("bp_lines_count").format(
            n=len(where), total=total, boxes=len(self._bp_boxes)))

    def _bp_batch_update_buttons(self):
        """Start is only meaningful with something to place."""
        btn = getattr(self, "bp_batch_start_btn", None)
        if btn is None:
            return
        running = self._bp_run is not None
        pairs = BB.batch_pairs(self._bp_assign, len(self._pairs))
        btn.setEnabled(bool(pairs) and not running)
        self.bp_batch_stop_btn.setEnabled(running)
        for name in ("bp_batch_assign_btn", "bp_batch_gap_btn",
                     "bp_batch_ungap_btn", "bp_batch_clear_btn",
                     "bp_batch_page_chk"):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(not running)

    # -- batch: the run --------------------------------------------------------

    #: Pause between two bubbles. The run is a chain of single-shot timers
    #: rather than a loop so the canvas repaints and Stop stays clickable —
    #: a loop would freeze the docker for the length of a whole page.
    _BATCH_TICK_MS = 40

    def on_bp_batch_start(self):
        """Fill every assigned bubble with its line, one bubble per tick."""
        if self._bp_run is not None:
            return
        if Krita.instance().activeDocument() is None:
            self._bp_batch_note("st_no_doc")
            return
        if not self.font_picker.currentFamily():
            self._bp_batch_note("st_no_font")
            return
        pairs = BB.batch_pairs(self._bp_assign, len(self._pairs))
        if not pairs:
            self._bp_batch_note("st_bp_batch_nothing")
            return
        review = self.bp_batch_review_chk.isChecked()
        if not review:
            # an unattended run writes a whole page; ask once
            box = QMessageBox(self)
            box.setWindowTitle(self._tr("bp_batch_confirm_title"))
            box.setText(self._tr("bp_batch_confirm").format(n=len(pairs)))
            box.setStandardButtons(QMessageBox.StandardButton.Yes
                                   | QMessageBox.StandardButton.No)
            if box.exec() != QMessageBox.StandardButton.Yes:
                return
        self._bp_run = {"pairs": pairs, "at": 0, "done": 0, "skipped": 0,
                        "units": [], "review": review, "waiting": False,
                        "back_to": self._index, "restyled": False,
                        # the user's own style, restored when the run ends
                        "style": self._collect_settings(),
                        "font": self.font_picker.currentFamily()}
        self._bp_batch_update_buttons()
        QTimer.singleShot(0, self._bp_batch_tick)

    def _batch_auto_size(self):
        """Does a batch run choose the size itself? Default yes."""
        try:
            return Krita.instance().readSetting(
                "typer_kr", "batchAutoSize", "true") != "false"
        except Exception:                           # noqa: BLE001
            return True

    def _batch_size_cap(self):
        """(smallest, largest) font size a batch run may use, in px.

        The batch window owns these, not the Style tab: that tab's size
        field belongs to the line someone is typing, and a page run has no
        such line. Unset on the first run, the pair starts from the size
        the Style tab is showing, so nothing changes until it is changed.
        """
        try:
            app = Krita.instance()
            lo = int(app.readSetting("typer_kr", "batchMinPx", "") or 0)
            hi = int(app.readSetting("typer_kr", "batchMaxPx", "") or 0)
        except Exception:                           # noqa: BLE001
            lo, hi = 0, 0
        if hi <= 0:
            try:
                hi = int(self.size_spin.value())
            except Exception:                       # noqa: BLE001
                hi = 48
        if lo <= 0:
            lo = SHAPER_MIN_PX
        if lo > hi:
            lo = hi
        return lo, hi

    def _batch_set_size_cap(self, lo, hi):
        """The window changed the range; remember it."""
        try:
            app = Krita.instance()
            app.writeSetting("typer_kr", "batchMinPx", str(int(lo)))
            app.writeSetting("typer_kr", "batchMaxPx", str(int(hi)))
        except Exception:                           # noqa: BLE001
            pass

    def _on_batch_auto_toggle(self, checked):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "batchAutoSize", "true" if checked else "false")
        except Exception:                           # noqa: BLE001
            pass

    # -- Ctrl+Alt+B: the page run, in front of the page ------------------

    def open_batch_window(self):
        """One window: this page's lines, what you marked, one button.

        Modeless on purpose. The marking is Krita's own selection, drawn
        on the canvas while this is open - a modal window would block the
        very thing it is asking for.
        """
        win = getattr(self, "_batch_win", None)
        if win is not None:
            win.reload()
            win.show()
            win.raise_()
            win.activateWindow()
            return
        try:
            from .batch_ui import BatchWindow
        except Exception:                           # noqa: BLE001
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        win = BatchWindow(self.widget(), self._tr, self._batch_sources())
        win.setModal(False)
        win.finished.connect(lambda _r: setattr(self, "_batch_win", None))
        self._batch_win = win
        win.show()

    def _batch_sources(self):
        """Where the batch window gets what it shows. Plain callables, so
        the window itself never touches Krita (and can be tested)."""
        return {
            "page_name": self._batch_page_name,
            "page_image": self._batch_page_image,
            "page_size": self._batch_page_size,
            "labels": self._page_labels,
            "lines": self._batch_lines_for,
            "marks": self._batch_marks,
            "watched": self._batch_watched,
            "forget_marks": self._batch_forget_marks,
            "set_marks": self._batch_set_marks,
            "set_watch": self._batch_set_watch,
            "detect": self._batch_detect,
            "fonts": self._batch_fonts,
            "presets": self._batch_presets,
            "lend_panels": self._batch_lend_panels,
            "return_panels": self._batch_return_panels,
            "watch_style": self._batch_watch_style,
            "unwatch_style": self._batch_unwatch_style,
            "apply_style": self._batch_apply_style,
            "show_line": self._batch_show_line,
            "current_style": self._batch_current_style,
            "watch_report": self._batch_watch_report,
            "offset": self._batch_offset,
            "set_offset": self._batch_set_offset,
            "insert": self._batch_insert,
            "size_cap": self._batch_size_cap,
            "multi_page": self._batch_multi_page,
            "next_page": self._batch_next_page,
            "set_size_cap": self._batch_set_size_cap,
        }

    def _batch_doc(self):
        return Krita.instance().activeDocument()

    def _batch_multi_page(self):
        """Is the several-pages switch on? Off is the default and the
        recommendation: a page is the unit somebody checks."""
        try:
            return Krita.instance().readSetting(
                "typer_kr", "batchMultiPage", "false") == "true"
        except Exception:                           # noqa: BLE001
            return False

    def _batch_page_files(self):
        """Every page file next to the open one, in page order."""
        doc = self._batch_doc()
        path = (doc.fileName() or "") if doc is not None else ""
        folder = os.path.dirname(path)
        if not folder or not os.path.isdir(folder):
            return [], path
        ext = os.path.splitext(path)[1].lower()
        names = [f for f in os.listdir(folder)
                 if os.path.splitext(f)[1].lower() == ext]

        def order(name):
            num = LP.page_number_from_name(name)
            # a file whose name carries no number sorts after the ones that
            # do, by name, rather than jumping to the front as a 0 would
            return (0, num, name.lower()) if num is not None \
                else (1, 0, name.lower())

        return [os.path.join(folder, f) for f in sorted(names, key=order)], path

    def _batch_next_page(self):
        """Open the page after this one and return its name, or None.

        Refuses while the page on screen has unsaved changes: this opens a
        document and leaves the old one behind, and losing a page of
        lettering to a convenience button would be the worst trade in the
        plugin. The reason comes back as a string so the window can say it.
        """
        doc = self._batch_doc()
        if doc is None:
            return None
        try:
            if doc.modified():
                return {"error": self._tr("st_bw_unsaved")}
        except Exception:                           # noqa: BLE001
            pass
        files, path = self._batch_page_files()
        if path not in files:
            return None
        i = files.index(path) + 1
        if i >= len(files):
            return {"error": self._tr("st_bw_last_page")}
        try:
            app = Krita.instance()
            nxt = app.openDocument(files[i])
            if nxt is None:
                return None
            app.activeWindow().addView(nxt)
            app.setActiveDocument(nxt)
        except Exception as exc:                    # noqa: BLE001
            return {"error": str(exc)}
        return {"name": os.path.basename(files[i])}

    def _batch_page_name(self):
        doc = self._batch_doc()
        return os.path.basename(doc.fileName() or "") if doc else ""

    def _batch_page_image(self):
        doc = self._batch_doc()
        if doc is None:
            return None
        w, h = doc.width(), doc.height()
        if w <= 0 or h <= 0:
            return None
        try:
            return doc.thumbnail(600, max(1, int(h * 600 / float(w))))
        except Exception:                           # noqa: BLE001
            return None

    def _batch_page_size(self):
        doc = self._batch_doc()
        return (doc.width(), doc.height()) if doc else (1, 1)

    def _batch_lines_for(self, label):
        """(unit, text, done) for every unit on that script page.

        A script without page markers has one page, which is the right
        answer for a one-page script and the only one available.
        """
        pp = getattr(self, "_pair_pages", [])
        out = []
        for u, pair in enumerate(self._pairs):
            if len(pp) == len(self._pairs) and label and pp[u] != label:
                continue
            text = (pair[1] or "").strip() or (pair[0] or "")
            out.append((u, text, u in self._done))
        return out

    def _batch_marks(self):
        """The marked regions as the watcher has them.

        Not read off the selection here: by the time anybody asks, the
        selection is finished, and a finished selection cannot say which
        of its parts were drawn separately. The watcher has been keeping
        them apart since the stroke that made each one.
        """
        timer = getattr(self, "_mark_timer", None)
        if timer is not None and timer.isActive():
            self._mark_watch_tick()     # be current, not nearly current
        seen = getattr(self, "_mark_seen", None)
        if seen:
            return [dict(b) for b in seen]
        # the watching is off, or it has nothing: one look is better
        # than an empty window
        doc = self._batch_doc()
        if doc is None:
            return []
        sel = doc.selection()
        if sel is None or sel.width() <= 0 or sel.height() <= 0:
            return []
        return self._boxes_from_selection(sel) or []

    def _batch_set_watch(self, on):
        """Stop or start the watching, from the window's own switch."""
        timer = getattr(self, "_mark_timer", None)
        if timer is None:
            return
        if on:
            timer.start(self.MARK_WATCH_MS)
        else:
            timer.stop()

    # -- watching the selection, all the time ----------------------------
    #: how often the selection is looked at. Seeing that a page-sized mask
    #: has not changed costs about 0.2 ms; taking apart one that has costs
    #: about 25 ms. Nobody draws faster than this, and nothing is paid
    #: while nothing moves.
    MARK_WATCH_MS = 400

    def _start_mark_watch(self):
        """Watch the selection from the moment the docker exists.

        This used to live in the batch window, and that was wrong: by the
        time the window is opened the selection is usually finished, and
        a finished selection cannot say how it was made. Two balloons
        that touch are one blob of pixels by then. The only moment the
        difference exists is while it is being drawn - which is before
        anybody thinks to open a window about it.
        """
        self._mark_raw = None           # the selection as last seen
        self._mark_doc = None           # which document it belonged to
        self._mark_seen = []            # the marks, in the order they came
        self._mark_added = 0            # how many of them we watched appear
        self._mark_looks = 0            # how often it woke up at all
        self._mark_moves = 0            # how often it found something moved
        self._mark_error = ""           # what it swallowed, if anything
        self._mark_timer = QTimer(self)
        self._mark_timer.timeout.connect(self._mark_watch_tick)
        self._mark_timer.start(self.MARK_WATCH_MS)

    def _mark_watch_tick(self):
        self._mark_looks = getattr(self, "_mark_looks", 0) + 1
        try:
            self._mark_watch()
        except Exception as exc:                    # noqa: BLE001
            # A watcher must never be the thing that breaks - but a
            # watcher that fails in silence is worse than none, because
            # it looks exactly like "there was nothing to see". It says
            # so in the window instead.
            self._mark_error = "%s: %s" % (type(exc).__name__, exc)

    def _mark_watch(self):
        doc = self._batch_doc()
        key = (doc.fileName() or id(doc)) if doc is not None else None
        if key != self._mark_doc:       # another page: start again
            self._mark_doc = key
            self._mark_raw = None
            self._mark_seen = []
            self._mark_added = 0
            self._mark_dropped = []
        if doc is None:
            return
        got = self._batch_selection_mask()
        if got == self._mark_raw:       # a byte compare, and almost free
            return
        self._mark_raw = got
        self._mark_moves = getattr(self, "_mark_moves", 0) + 1
        if got is None:
            # Deselecting does NOT throw the marks away. Drawing the next
            # balloon as its own selection deselects the one before, and
            # that is the ordinary way to work - the tool this is
            # modelled on counts 2, 4, 5, 8 selections exactly like that.
            # "Start over" is how you clear them on purpose.
            return
        data, x, y, w, h = got
        seen, added, _dropped = BB.track_regions(
            data, w, h, origin=(x, y), known=self._mark_seen)
        # the ones that were thrown away are not marks again just because
        # the selection they came out of is still on the page
        kept = BB.without_dropped(seen, getattr(self, "_mark_dropped", None))
        added -= len(seen) - len(kept)
        self._mark_seen = kept
        self._mark_added += max(0, added)
        win = getattr(self, "_batch_win", None)
        if win is not None:
            win.marks_changed()

    def _batch_watched(self):
        """How many of the marks were watched appearing, rather than read
        off a selection that was already finished."""
        return getattr(self, "_mark_added", 0)

    def _batch_watch_report(self):
        """What the watcher has actually been doing, in one line.

        "Nothing seen" has two causes that look identical from outside:
        the selection really was finished before anybody looked, or the
        watcher is not running. The counters tell them apart - looks is
        how often it woke up, moves how often it found the selection
        changed - and an error that was swallowed is named.
        """
        return {"looks": getattr(self, "_mark_looks", 0),
                "moves": getattr(self, "_mark_moves", 0),
                "marks": len(getattr(self, "_mark_seen", []) or []),
                "watching": bool(getattr(self, "_mark_timer", None)
                                 is not None
                                 and self._mark_timer.isActive()),
                "error": getattr(self, "_mark_error", "")}

    def _batch_forget_marks(self):
        """Start the page over: forget the marks and read what is there."""
        self._mark_raw = None
        self._mark_seen = []
        self._mark_added = 0
        self._mark_dropped = []     # starting over un-throws them too
        self._mark_watch_tick()     # the guarded one: this is called from
        #                             the window, where a failure to look
        #                             must not take the window with it

    #: what the window's advanced column is made of. The real panels,
    #: lent out - a rebuilt shaper or font picker would be a second copy
    #: of the thing that holds the state, and the two would drift.
    _BATCH_PANELS = ("shapr_panel", "font_picker", "presets")

    def _batch_lend_panels(self):
        """Take the panels out of their tabs and hand them over."""
        out = []
        self._batch_lent = []
        for pid in self._BATCH_PANELS:
            box = self._panels.get(pid)
            if box is None or pid in self._detached:
                continue
            src = self._panel_tab.get(pid)
            if src in self._tab_layouts:
                self._tab_layouts[src].removeWidget(box)
            self._panel_tab[pid] = None
            self._batch_lent.append(pid)
            out.append((pid, box))
        return out

    def _batch_return_panels(self):
        """Put them back where they live, in their proper order."""
        for pid in list(getattr(self, "_batch_lent", [])):
            box = self._panels.get(pid)
            if box is None:
                continue
            box.setParent(None)
            self._move_panel_to_tab(pid, self._panel_home.get(pid, "type"))
        self._batch_lent = []
        try:
            self._apply_panel_order()
        except Exception:                           # noqa: BLE001
            pass

    def _batch_show_line(self, unit, box=None):
        """Point the docker - and so the borrowed shaper - at this line.

        The shaper fits `_current_text()` into whatever the SELECTION is,
        which is how it works for everything else and the reason it is
        worth borrowing rather than rebuilding. It just has to be told:
        clicking a line in the window moved nothing it could see.

        Selecting the balloon would look like somebody drawing to the
        mark watcher, so what it would have seen is written off as
        already seen. The box is a mark it already knows, so nothing is
        lost by that.
        """
        try:
            if not (0 <= int(unit) < len(self._pairs)):
                return
        except (TypeError, ValueError):
            return
        self._index = int(unit)
        try:
            self._show_current()
        except Exception:                           # noqa: BLE001
            pass
        if box:
            try:
                self._select_box(box)
                self._mark_raw = self._batch_selection_mask()
            except Exception:                       # noqa: BLE001
                pass
        w = getattr(self, "shapr_widget", None)
        if w is not None:
            try:
                w.refresh()
            except Exception:                       # noqa: BLE001
                pass

    def _batch_current_style(self):
        """The font and preset the controls are showing right now."""
        try:
            return {"font": self.font_picker.currentFamily() or "",
                    "preset": self.preset_combo.currentData()}
        except Exception:                           # noqa: BLE001
            return {}

    def _batch_watch_style(self, fn):
        """Tell `fn` whenever the font or the preset is changed.

        This is what makes the borrowed panels act on the line that is
        selected: the window hears the change and books it against that
        line instead of the page.
        """
        self._batch_style_fn = fn

        def _fired(*_a):
            cb = getattr(self, "_batch_style_fn", None)
            if cb is not None:
                cb(self._batch_current_style())
        self._batch_style_relay = _fired
        try:
            self.font_picker.familyChanged.connect(_fired)
            self.preset_combo.currentIndexChanged.connect(_fired)
        except Exception:                           # noqa: BLE001
            pass

    def _batch_unwatch_style(self):
        relay = getattr(self, "_batch_style_relay", None)
        self._batch_style_fn = None
        if relay is None:
            return
        for sig in ("font_picker", "preset_combo"):
            w = getattr(self, sig, None)
            if w is None:
                continue
            try:
                (w.familyChanged if sig == "font_picker"
                 else w.currentIndexChanged).disconnect(relay)
            except Exception:                       # noqa: BLE001
                pass
        self._batch_style_relay = None

    def _batch_apply_style(self, style):
        """Show a line's own style in the panels (or the page's again)."""
        style = style or {}
        try:
            data = style.get("preset")
            at = self.preset_combo.findData(data)
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(at if at >= 0 else 0)
            self.preset_combo.blockSignals(False)
            fam = style.get("font")
            if fam:
                self.font_picker.blockSignals(True)
                self.font_picker.setCurrentFamily(fam)
                self.font_picker.blockSignals(False)
        except Exception:                           # noqa: BLE001
            pass

    def _batch_fonts(self):
        """Families to offer per line: the starred ones first.

        A page that needs three fonts needs them quickly, and the
        starred list is the one somebody has already curated. The rest
        follows so nothing is out of reach.
        """
        fams = []
        try:
            fams = [f for f in (self._favorite_fonts() or []) if f]
        except Exception:                           # noqa: BLE001
            fams = []
        try:
            rest = [f for f in (self.font_picker.families() or [])
                    if f and f not in set(fams)]
        except Exception:                           # noqa: BLE001
            rest = []
        return fams + rest

    def _batch_presets(self):
        """(label, data) for every preset the Type tab is offering."""
        out = []
        combo = getattr(self, "preset_combo", None)
        if combo is None:
            return out
        for i in range(combo.count()):
            data = combo.itemData(i)
            if data is None:            # "no preset" is the window's own
                continue
            out.append((combo.itemText(i), data))
        return out

    def _batch_detect(self):
        """Find the balloons on the page; box dicts, or None on failure.

        The same detection the BubblR tab runs, said once: AI when that
        is what the settings ask for and it is reachable, the built-in
        one otherwise. The caller does not get to care which.
        """
        doc = self._batch_doc()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return None
        gray, w, h = grab_gray(doc)
        if gray is None:
            self._set_status(
                self._tr("st_bp_unsupported").format(model=w, depth=h),
                error=True)
            return None
        if self._ai_backend() == "ai":
            boxes = self._bp_detect_ai(gray, w, h)
            if boxes is None:
                return None
        else:
            boxes = BB.detect_bubbles(gray, w, h, require_text=True)
            boxes = boxes + BB.detect_text_blocks(gray, w, h, boxes)
        return BB.reading_order(
            boxes, rtl=self.ai_opt("bpRtl", "true") == "true")

    def _batch_set_marks(self, boxes):
        """The window changed them (a mark was split, or thrown away).

        A mark that is gone from the window's list was thrown away on
        purpose, and it has to stay gone: the region is still inside the
        document's selection, so the watcher would hand it back the next
        time anything about the selection changes - which looks exactly
        like a box that cannot be removed.
        """
        new = [dict(b) for b in (boxes or [])]
        old = list(getattr(self, "_mark_seen", []) or [])
        dropped = list(getattr(self, "_mark_dropped", []) or [])
        for b in old:
            if not any(BB.box_iou(b, n) >= 0.5 for n in new):
                dropped.append(dict(b))
        self._mark_dropped = dropped
        self._mark_seen = new

    def _batch_selection_mask(self):
        """The raw selection, for watching it grow: (bytes, x, y, w, h).

        Handed over whole rather than already taken apart, because the
        window compares it with the one before - and two balloons that
        touch can only be told apart by what changed between the two.
        """
        doc = self._batch_doc()
        if doc is None:
            return None
        sel = doc.selection()
        if sel is None:
            return None
        w, h = int(sel.width()), int(sel.height())
        if w <= 0 or h <= 0:
            return None
        try:
            data = bytes(sel.pixelData(sel.x(), sel.y(), w, h) or b"")
        except Exception:                           # noqa: BLE001
            return None
        if len(data) < w * h:
            return None
        return (data, sel.x(), sel.y(), w, h)

    def _batch_offset(self):
        """How far the file numbers sit from the script's page numbers.

        Guessed once from the whole folder, because one file name cannot
        say it: files counted from zero and a script whose first page is
        1 differ by one, and a cover that is not in the script shifts it
        again. Corrected by hand in the window, and then remembered.
        """
        app = Krita.instance()
        saved = app.readSetting("typer_kr", "batchPageOffset", "")
        if saved not in ("", None):
            try:
                return int(saved)
            except ValueError:
                pass
        doc = self._batch_doc()
        names = []
        try:
            folder = os.path.dirname(doc.fileName() or "") if doc else ""
            if folder and os.path.isdir(folder):
                names = os.listdir(folder)
        except Exception:                           # noqa: BLE001
            names = []
        return LP.page_offset_guess(names, self._page_labels())

    def _batch_set_offset(self, n):
        try:
            Krita.instance().writeSetting(
                "typer_kr", "batchPageOffset", str(int(n)))
        except Exception:                           # noqa: BLE001
            pass

    def _batch_insert(self, pairs, styles=None):
        """Hand the window's plan to the batch run that already exists.

        Nothing new writes to the page: the boxes and the pairing are
        dropped into the same two fields the Batch tab fills in, and the
        same run places them - with the same confirmation, the same
        per-bubble tick and the same single undo.
        """
        if not pairs:
            return
        self._bp_boxes = [dict(b) for b, _u in pairs]
        self._bp_assign = [u for _b, u in pairs]
        # Advanced mode's per-line fonts and presets. The run already has
        # a channel for exactly this - `_bp_style`, one entry per box,
        # applied for the length of one bubble and put back afterwards.
        # Simple mode sends nothing and every bubble keeps the page style.
        self._bp_style = [dict(st or {}) for st in (styles or [])]
        while len(self._bp_style) < len(self._bp_boxes):
            self._bp_style.append({})
        self._bp_click_seq = []
        self._bp_result = {}
        self._bp_refresh()
        # the marks have been spent, the way the counter in the tool this
        # is modelled on goes away when you paste
        self._batch_forget_marks()
        self.on_bp_batch_start()

    def on_bp_batch_stop(self):
        """Stop after the bubble currently being placed. What is already on
        the page stays there — 'Undo batch' is the way to take it back."""
        if self._bp_run is not None:
            self._bp_batch_finish(stopped=True)

    def _bp_batch_tick(self):
        """Place one bubble, then hand control back to Qt."""
        run = self._bp_run
        if run is None:
            return
        if run["at"] >= len(run["pairs"]):
            self._bp_batch_finish()
            return
        box_index, unit = run["pairs"][run["at"]]
        run["at"] += 1
        self._bp_batch_note("st_bp_batch_running",
                            cur=run["at"], n=len(run["pairs"]))

        if not (0 <= box_index < len(self._bp_boxes)) \
                or not self._select_box(self._bp_boxes[box_index]):
            run["skipped"] += 1
            self._bp_result[box_index] = {"why": "nosel"}
            QTimer.singleShot(0, self._bp_batch_tick)
            return
        self._bp_current = box_index
        self._bp_refresh_overlay()
        self._bp_update_nav()
        self._index = unit          # insert_arrangement numbers the layer
        self._refresh_comments()    # the notes belong to this line now
        # a row with its own font/preset becomes the current style before it is
        # fitted, so the candidates already reflect it
        if self._bp_apply_row_style(box_index):
            run["restyled"] = True

        shapr = self.shapr_widget
        clean, mask = parse_bold(self._prepared_text(self._unit_text(unit)))
        (box_w, box_h, _has_doc, sel_shape,
         sel_rows, sel_spans) = shapr._box()
        # Auto size, unless it is switched off. The reason the card grid
        # has it off - a rectangle dragged loosely round a balloon says
        # nothing about the balloon - does not apply here: a mark carries
        # the balloon's own silhouette, which is the case the size was
        # measured for (median 1.00 against the letterer's own, against
        # 0.62 for a bounding box). An unshaped mark still falls back to
        # Max size on its own, in _shaped.
        cands = shapr.candidates_for(clean, mask, box_w, box_h,
                                     sel_shape, sel_rows,
                                     limit=10 if run["review"] else 1,
                                     sel_spans=sel_spans,
                                     auto=self._batch_auto_size(),
                                     size_cap=self._batch_size_cap())
        if not cands:
            # nothing fits (empty line, or the bubble is smaller than the
            # minimum size): leave it for the typesetter rather than guess
            run["skipped"] += 1
            self._bp_result[box_index] = {"why": "nofit"}
            QTimer.singleShot(0, self._bp_batch_tick)
            return

        if run["review"]:
            # hand the bubble to the user: the cards are up, Apply continues
            # the run (see the hook at the end of insert_arrangement)
            run["waiting"] = True
            run["box"] = box_index
            run["unit"] = unit
            self._show_tab("shapr")
            shapr.refresh()
            shapr._select_best()
            msg = self._tr("st_bp_batch_review").format(
                cur=run["at"], n=len(run["pairs"]))
            self._bp_batch_note("st_bp_batch_review",
                                cur=run["at"], n=len(run["pairs"]))
            self._set_status(msg)     # the BubblR panel is not in front now
            return

        if self.insert_arrangement(cands[0], False, replace=True):
            run["done"] += 1
            run["units"].append(unit)
            self._bp_placed.add(box_index)
            self._bp_result[box_index] = {"px": cands[0].get("px")}
        else:
            run["skipped"] += 1
            self._bp_result[box_index] = {"why": "failed"}
        QTimer.singleShot(self._BATCH_TICK_MS, self._bp_batch_tick)

    def _bp_apply_row_style(self, row):
        """Put the row's stored style into the docker's own controls.

        The whole insert path reads the live controls, so a per-row style has
        to BE the current style for the length of one bubble — there is no
        second style channel to pass down, and inventing one would mean a
        second copy of the Style tab. `_bp_batch_finish` puts the user's
        settings back.
        """
        style = (self._bp_style[row] if 0 <= row < len(self._bp_style)
                 else None) or {}
        if not style:
            return False
        data = style.get("preset")
        if data is not None:
            ch, name = self._preset_ref(data)
            preset = self._cur_chars().get(ch, {}).get(name)
            if isinstance(preset, dict):
                self._apply_preset(preset)      # font + the whole Style tab
        fam = style.get("font")
        if fam:
            self.font_picker.setCurrentFamily(fam)   # font wins over the preset
        return True

    def _bp_batch_continue(self):
        """Called from the insert path when a reviewed bubble was applied:
        book it and move on to the next one.

        Hooking the insert path rather than a button of our own means the run
        continues no matter how the user applied the shape — the Apply button,
        Apply + next, or a number key.
        """
        run = self._bp_run
        if run is None or not run.get("waiting"):
            return
        run["waiting"] = False
        run["done"] += 1
        run["units"].append(run.get("unit", self._index))
        self._bp_placed.add(run.get("box", self._bp_current))
        QTimer.singleShot(self._BATCH_TICK_MS, self._bp_batch_tick)

    def _bp_batch_finish(self, stopped=False):
        """End the run and report what happened."""
        run = self._bp_run
        self._bp_run = None
        if run is None:
            return
        if run.get("restyled"):
            # per-row styles borrowed the docker's controls; give them back
            try:
                self._apply_settings(run["style"])
                if run.get("font"):
                    self.font_picker.setCurrentFamily(run["font"])
                self._on_outline_toggle()
                self._on_shadow_toggle()
                self._on_auto_toggle()
            except Exception:
                pass
        self._bp_mark_odd_sizes()
        self._bp_last_units = list(run["units"])
        self.bp_batch_undo_btn.setEnabled(bool(self._bp_last_units))
        self._bp_batch_update_buttons()
        self._bp_batch_refresh()
        self._bp_batch_note(
            "st_bp_batch_stopped" if stopped else "st_bp_batch_done",
            n=run["done"], skipped=run["skipped"])

    #: a size this far from the page's median is worth a second look
    _ODD_SIZE = 0.25

    def _bp_mark_odd_sizes(self):
        """Mark the sizes that do not belong to the rest of the page.

        One bubble set much smaller than its neighbours is the shape a bad
        fit takes: the text went in, nothing failed, and it looks wrong.
        The median is the page's own answer, so the comparison needs no
        settings and no training.
        """
        sizes = sorted(r["px"] for r in (self._bp_result or {}).values()
                       if r.get("px"))
        if len(sizes) < 4:
            return                      # too few to say what "the page" is
        mid = sizes[len(sizes) // 2]
        if not mid:
            return
        for res in self._bp_result.values():
            px = res.get("px")
            if px:
                res["odd"] = abs(px - mid) > self._ODD_SIZE * mid

    def on_bp_batch_undo(self):
        """Delete the layers the last batch created.

        Krita's Python API has no way to fold N inserts into one undo step, so
        undoing a batch by hand would mean N times Ctrl+Z. Removing exactly the
        `TypeR NN — ` layers the run wrote is both shorter and more precise: it
        cannot eat anything the batch did not create.
        """
        doc = Krita.instance().activeDocument()
        units = getattr(self, "_bp_last_units", [])
        if doc is None or not units:
            return
        removed = 0
        for unit in units:
            removed += _remove_existing_layers(doc, unit + 1)
            self._done.discard(unit)
            self._mark_done_row(unit)
        try:
            doc.refreshProjection()
        except Exception:
            pass
        self._bp_last_units = []
        self._bp_placed = set()
        self.bp_batch_undo_btn.setEnabled(False)
        self._bp_batch_note("st_bp_batch_undone", n=removed)

    # -- current bubble + selection sync ---------------------------------------

    def _select_box(self, b):
        """Make one bubble box the document's selection. True on success.

        Everything downstream — the fitter, TextShapR's shape profile, the
        insert path — reads the *selection*, never a box, so putting the box
        into the selection is what lets a batch reuse the whole normal path
        bubble by bubble instead of growing a second one.
        """
        doc = Krita.instance().activeDocument()
        if doc is None:
            return False
        x, y = int(b["x"]), int(b["y"])
        w, h = int(b["w"]), int(b["h"])
        try:
            sel = Selection()
            sel.select(x, y, w, h, 255)
            # The balloon's own silhouette, when it was kept: a magic wand
            # gives the real shape, and an ellipse drawn round the box was
            # only ever a stand-in for it. Everything downstream reads the
            # selection, so putting the pixels back gives the fitter the
            # true shape without any of it knowing about this at all.
            own = b.get("mask")
            poly = b.get("poly")
            small = 0 < w * h <= 4000000
            if own and len(own) >= w * h and small:
                sel.setPixelData(own[:w * h], x, y, w, h)
            elif poly and b.get("kind") != "sfx" and small:
                # BubblR traced this balloon's own outline from the pixels.
                # It was only ever drawn in the preview; putting it into the
                # selection is what lets the fitter measure the balloon
                # instead of an oval that merely looks like it.
                shaped = BB.mask_from_poly(poly, x, y, w, h)
                if shaped and sum(shaped) > 0:
                    sel.setPixelData(shaped, x, y, w, h)
                elif b.get("shape") == "round":
                    sel.setPixelData(BB.ellipse_mask(w, h), x, y, w, h)
            elif (b.get("shape") == "round" and b.get("kind") != "sfx"
                    and small):
                # no outline was traced (a plain marquee, or a mark that was
                # split by hand): the oval is still better than the corners
                sel.setPixelData(BB.ellipse_mask(w, h), x, y, w, h)
            doc.setSelection(sel)
            return True
        except Exception:
            return False

    def _bp_apply_selection(self):
        """Make the current bubble the Krita selection (when enabled), so
        the Type tab's Insert/TextShapR work on it too."""
        if not self.bp_selfollow_chk.isChecked():
            return
        if not (0 <= self._bp_current < len(self._bp_boxes)):
            return
        self._select_box(self._bp_boxes[self._bp_current])

    def _bp_set_current(self, idx):
        """Move the current-bubble pointer (and the doc selection) to `idx`."""
        if not (0 <= idx < len(self._bp_boxes)):
            idx = -1
        self._bp_current = idx
        self._bp_refresh_overlay()
        self._bp_apply_selection()
        self._bp_update_nav()

    def _bp_reset_state(self):
        """After a (re)detect / reorder: forget which bubbles were placed and
        point at the first one. The batch pairing is dropped too — box numbers
        have just changed, so keeping it would pair lines with the wrong
        bubbles."""
        self._bp_placed = set()
        self._bp_result = {}            # the last run's verdicts, by box
        self._bp_assign = [-1] * len(self._bp_boxes)
        self._bp_set_current(0 if self._bp_boxes else -1)
        self._bp_batch_refresh()

    def _bp_next_bubble(self, start):
        """Next bubble index >= start that has not been placed yet, or None."""
        for k in range(max(0, start), len(self._bp_boxes)):
            if k not in self._bp_placed:
                return k
        return None

    # -- detection -----------------------------------------------------------

    def _on_style_changed(self, *_args):
        """A style control changed — re-fit TextShapR and its live preview.

        Debounced: dragging a spin box fires per tick, and each re-fit runs the
        full candidate search (plus a canvas insert when live is on), so doing
        it on every tick would stutter."""
        if getattr(self, "shapr_widget", None) is None:
            return
        t = getattr(self, "_style_timer", None)
        if t is None:
            t = QTimer(self.widget())
            t.setSingleShot(True)
            t.setInterval(250)
            t.timeout.connect(self._apply_style_changed)
            self._style_timer = t
        t.start()

    def _apply_style_changed(self):
        w = getattr(self, "shapr_widget", None)
        if w is None:
            return
        try:
            w.restyle()
        except Exception:      # noqa: BLE001 — a re-fit must never kill the UI
            pass

    def on_bp_show_models(self):
        """Answer "which models do I have and where are they?": list the
        weights the detector can load, mark which ones exist, and open the
        folder. Also points at where the trainer leaves a freshly trained
        model, since that is the file you copy in as the fine-tuned one."""
        app = Krita.instance()
        ai_dir = AB.find_ai_dir(app.readSetting("typer_kr", "aidir", ""))
        if not ai_dir:
            QMessageBox.information(self.widget(),
                                    self._tr("bp_models_title"),
                                    self._tr("bp_models_none"))
            return
        models_dir = os.path.join(ai_dir, "models")
        rows = []
        for choice, fname in (("baseline", "comic-text-bubble-detector.onnx"),
                              ("finetuned", "bubblr-finetuned.onnx")):
            path = os.path.join(models_dir, fname)
            if os.path.exists(path):
                state = "%.0f MB" % (os.path.getsize(path) / 1048576.0)
                if os.path.exists(path + ".promoted"):
                    state += " + promoted"
            else:
                state = "—"
            rows.append("  %-10s %-34s %s" % (choice, fname, state))
        msg = (self._tr("bp_models_dir") + "\n" + models_dir + "\n\n"
               + "\n".join(rows) + "\n\n" + self._tr("bp_models_trainer"))
        box = QMessageBox(self.widget())
        box.setWindowTitle(self._tr("bp_models_title"))
        box.setText(msg)
        box.setIcon(QMessageBox.Icon.Information)
        open_btn = box.addButton(self._tr("bp_models_open"),
                                 QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_btn:
            try:
                os.startfile(models_dir if os.path.isdir(models_dir)
                             else ai_dir)
            except (OSError, AttributeError):      # non-Windows / missing dir
                pass

    def _bp_ai_dir(self):
        app = Krita.instance()
        d = AB.find_ai_dir(app.readSetting("typer_kr", "aidir", ""))
        if d:
            return d
        picked = QFileDialog.getExistingDirectory(
            self.widget(), self._tr("bp_pick_ai"))
        if picked and AB.find_ai_dir(picked):
            app.writeSetting("typer_kr", "aidir", picked)
            return picked
        return None

    @staticmethod
    def _bp_save_page_png(gray, w, h, path):
        """Write the grayscale page to a PNG (input for the AI detector)."""
        data = bytes(gray)
        img = QImage(data, w, h, w, QImage.Format.Format_Grayscale8)
        return img.save(path, "PNG")

    #: a box this empty is a cleaned balloon and may grow out to its edge;
    #: anything fuller still holds its writing and already IS the balloon
    _GROW_FILL = 0.90

    @staticmethod
    def _bp_refine_shapes(boxes, gray, w, h):
        """Round vs. rect for AI bubble boxes, decided by the outline.

        The outline is traced first and it answers both questions at once: a
        caption box is white right into its corners, so contour_in_box() finds
        nothing to trace and says rect; a balloon leaves the corners dark and
        comes back as a polygon. The polygon is then thrown away: it is what
        ANSWERS the question, not what gets drawn. A balloon becomes an
        ellipse in its (grown) box, because that is what a speech bubble
        looks like and a simplified outline has corners.

        How white the box is cannot decide this on a CLEANED page - the
        balloons are empty there, and on Ch. 96 page 13 the fill test called
        13 of 14 balloons a caption box. The fraction is still measured,
        because the panel shows it, but it no longer chooses the shape.
        """
        # Every bubble box, so no balloon grows into its neighbour below.
        others = [(b["x"], b["y"], b["w"], b["h"]) for b in boxes
                  if b.get("kind") == "bubble"]
        for b in boxes:
            if b.get("kind") != "bubble":
                continue
            step = max(1, int(((b["w"] * b["h"]) / 20000.0) ** 0.5))
            white = total = 0
            for y in range(b["y"], min(h, b["y"] + b["h"]), step):
                base = y * w
                for x in range(b["x"], min(w, b["x"] + b["w"]), step):
                    total += 1
                    if gray[base + x] >= BB.BRIGHT_THRESH:
                        white += 1
            b["fill"] = white / float(total or 1)
            # Growing the box out to the balloon is for a CLEANED page. The
            # detector learned boxes around the writing; with the writing
            # gone the box marks where it used to be, which is smaller than
            # the balloon. On a page that still HAS its text the box already
            # is the balloon, and there is white paper around the balloons
            # for the growth to run into - measured on a raw page, up to
            # 2.75x the box, which is simply wrong. An almost-empty box is
            # what tells the two apart: measured, boxes on a raw page fill
            # 0.65-0.88 of themselves, on a cleaned page 0.86-0.97.
            if b["fill"] >= TyperDocker._GROW_FILL:
                try:
                    nx, ny, nw, nh = BB.grow_to_blob(
                        gray, w, h, (b["x"], b["y"], b["w"], b["h"]),
                        others=others)
                    b["x"], b["y"], b["w"], b["h"] = nx, ny, nw, nh
                except Exception:               # never let it crash a detect
                    pass
            b.pop("poly", None)
            try:
                poly = BB.contour_in_box(
                    gray, w, h, (b["x"], b["y"], b["w"], b["h"]))
            except Exception:                   # never let shape refine crash
                poly = None
            if poly and len(poly) >= 3:
                # Round, and that is all the trace is for. The polygon
                # itself is NOT kept: simplified to a few dozen points it
                # has visible corners, and a speech bubble has to read as
                # an oval. The ellipse now sits in the GROWN box, so it is
                # the balloon's own oval rather than one drawn around the
                # text - which is where the corners came from.
                b["shape"] = "round"
            else:
                b["shape"] = "rect"

    def _bp_detect_ai(self, gray, w, h):
        """Run the external detector; boxes or None (status already set)."""
        ai_dir = self._bp_ai_dir()
        if not ai_dir:
            self._set_status(self._tr("st_bp_ai_missing"), error=True)
            return None
        tmp = os.path.join(tempfile.gettempdir(),
                           "typer_bp_page_%d.png" % os.getpid())
        try:
            if not self._bp_save_page_png(gray, w, h, tmp):
                self._set_status(
                    self._tr("st_bp_ai_error").format(
                        msg="could not write page"), error=True)
                return None
            try:
                # from the settings, not from a tab's widgets: the
                # Batch window has no such widgets and must be able to
                # ask for the same thing
                boxes = AB.detect(ai_dir, tmp, **self._ai_detect_opts())
            except AB.AIUnavailableError:
                self._set_status(self._tr("st_bp_ai_missing"), error=True)
                return None
            except AB.AIRunError as exc:
                self._set_status(
                    self._tr("st_bp_ai_error").format(msg=exc), error=True)
                return None
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if not self.bp_sfx_chk.isChecked():
            boxes = [b for b in boxes if b.get("kind") != "sfx"]
        self._bp_refine_shapes(boxes, gray, w, h)
        boxes = self._bp_panel_order(ai_dir, gray, w, h, boxes)
        return boxes

    def _bp_panel_order(self, ai_dir, gray, w, h, boxes):
        """Put the balloons in panel order, when the panel model is here.

        Which panel a balloon is in decides the order far better than its
        position alone: measured against a finished chapter, 92 % of the
        balloons come out in the letterer's own sequence this way against
        80 % without. The model is not fetched for this - see
        AB.magi_ready - so a machine without it simply orders as before.
        """
        if len(boxes) < 2 or not self.bp_panels_chk.isChecked():
            return boxes
        if not AB.magi_ready(ai_dir):
            return boxes
        tmp = os.path.join(tempfile.gettempdir(),
                           "typer_bp_panels_%d.png" % os.getpid())
        try:
            if not self._bp_save_page_png(gray, w, h, tmp):
                return boxes
            panels = AB.detect_panels(ai_dir, tmp)
        except Exception:                           # noqa: BLE001
            return boxes                            # never lose a detection
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if not panels:
            return boxes
        out = BB.order_by_panels(boxes, panels,
                                 rtl=self.bp_rtl_chk.isChecked())
        self._bp_panels_used = len(panels)
        return out

    def on_bp_detect(self):
        # BubblR marks bubbles on the page image — a loaded script is NOT
        # required (text is placed later from the Type tab).
        doc = Krita.instance().activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        gray, a, b = grab_gray(doc)
        if gray is None:
            self._set_status(
                self._tr("st_bp_unsupported").format(model=a, depth=b),
                error=True)
            return
        w, h = a, b
        if self._ai_backend() == "ai":
            boxes = self._bp_detect_ai(gray, w, h)
            if boxes is None:
                return
        else:
            boxes = BB.detect_bubbles(
                gray, w, h, require_text=self.bp_text_chk.isChecked())
            if self.bp_sfx_chk.isChecked():
                boxes = boxes + BB.detect_text_blocks(gray, w, h, boxes)
        self._bp_boxes = BB.reading_order(
            boxes, rtl=self.bp_rtl_chk.isChecked())
        self._bp_click_seq = []
        thumb = doc.thumbnail(600, max(1, int(h * 600 / float(w))))
        self._bp_set_page(thumb, w, h)
        self._bp_reset_state()
        self._bp_refresh()
        if self._bp_boxes:
            self._set_status(
                self._tr("st_bp_detected").format(n=len(self._bp_boxes)))
        else:
            self._set_status(self._tr("st_bp_none"), error=True)

    def _on_bp_rtl(self, checked):
        Krita.instance().writeSetting(
            "typer_kr", "bpRtl", "true" if checked else "false")
        if self._bp_boxes:
            self._bp_boxes = BB.reading_order(self._bp_boxes, rtl=checked)
            self._bp_click_seq = []
            self._bp_reset_state()
            self._bp_refresh()

    def on_bp_reset_order(self):
        if self._bp_boxes:
            self._bp_boxes = BB.reading_order(
                self._bp_boxes, rtl=self.bp_rtl_chk.isChecked())
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()

    def on_bp_save_boxes(self):
        """Write the current boxes to a JSON sidecar so labelling can resume
        later (correct now, export another day)."""
        if not self._bp_boxes:
            self._set_status(self._tr("st_bp_export_none"), error=True)
            return
        doc = Krita.instance().activeDocument()
        base = "boxes"
        if doc is not None and doc.fileName():
            base = os.path.splitext(os.path.basename(doc.fileName()))[0]
        path, _ = QFileDialog.getSaveFileName(
            self, self._tr("bp_save_boxes"), base + ".bubblr.json",
            "BubblR boxes (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                # the kept silhouette is raw bytes and has no place in a
                # JSON sidecar; the box is what this file is for
                json.dump({"boxes": [{k: v for k, v in b.items()
                                      if k != "mask"}
                                     for b in self._bp_boxes]}, fh)
            self._set_status(self._tr("st_bp_saved").format(
                name=os.path.basename(path)))
        except Exception as exc:                    # noqa: BLE001
            self._set_status(str(exc), error=True)

    def on_bp_load_boxes(self):
        """Load boxes from a JSON sidecar written by on_bp_save_boxes."""
        path, _ = QFileDialog.getOpenFileName(
            self, self._tr("bp_load_boxes"), "", "BubblR boxes (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            raw = data.get("boxes", data) if isinstance(data, dict) else data
            boxes = []
            for b in raw:
                boxes.append({"x": int(b["x"]), "y": int(b["y"]),
                              "w": int(b["w"]), "h": int(b["h"]),
                              "kind": b.get("kind", "bubble"),
                              "shape": b.get("shape", "rect"),
                              "score": float(b.get("score", 1.0))})
        except Exception as exc:                    # noqa: BLE001
            self._set_status(str(exc), error=True)
            return
        self._bp_boxes = boxes
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()
        self._set_status(self._tr("st_bp_loaded").format(n=len(boxes)))

    def on_bp_panel_order(self):
        """Panel-aware reading order: detect comic panels with Magi, then
        renumber the bubbles panel by panel (a hybrid with the online model)."""
        if not self._bp_boxes:
            self._set_status(self._tr("st_bp_export_none"), error=True)
            return
        doc = Krita.instance().activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        ai_dir = self._bp_ai_dir()
        if not ai_dir:
            self._set_status(self._tr("st_bp_ai_missing"), error=True)
            return
        gray, w, h = grab_gray(doc)
        if gray is None:
            self._set_status(
                self._tr("st_bp_unsupported").format(model=w, depth=h),
                error=True)
            return
        self._set_status(self._tr("st_bp_panels_wait"))
        tmp = os.path.join(tempfile.gettempdir(),
                           "typer_panels_%d.png" % os.getpid())
        try:
            self._bp_save_page_png(gray, w, h, tmp)
            try:
                panels = AB.detect_panels(ai_dir, tmp)
            except AB.AIUnavailableError:
                self._set_status(self._tr("st_bp_ai_missing"), error=True)
                return
            except AB.AIRunError as exc:
                self._set_status(
                    self._tr("st_bp_ai_error").format(msg=exc), error=True)
                return
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        self._bp_boxes = BB.order_by_panels(
            self._bp_boxes, panels, rtl=self.bp_rtl_chk.isChecked())
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()
        self._set_status(self._tr("st_bp_panels").format(n=len(panels)))

    def _selection_fill(self, sel):
        """Fraction of the selection's bounding box that is actually
        selected (marked px / bbox area). A rectangular marquee is ~1.0,
        an elliptical one ~pi/4. Subsampled for speed; 1.0 on any error so
        the shape falls back to 'rect'."""
        try:
            w, h = int(sel.width()), int(sel.height())
            if w <= 0 or h <= 0:
                return 1.0
            data = sel.pixelData(sel.x(), sel.y(), w, h)
            if not data:
                return 1.0
            n = len(data)
            step = max(1, n // 20000)      # cap the work on huge selections
            marked = total = 0
            for i in range(0, n, step):
                total += 1
                if data[i]:
                    marked += 1
            return marked / float(total) if total else 1.0
        except Exception:
            return 1.0

    def on_bp_add_from_selection(self):
        doc = Krita.instance().activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        sel = doc.selection()
        if sel is None or sel.width() <= 0 or sel.height() <= 0:
            self._set_status(self._tr("st_bp_no_sel"), error=True)
            return
        added = self._boxes_from_selection(sel)
        if not added:
            self._set_status(self._tr("st_bp_no_sel"), error=True)
            return
        self._bp_boxes.extend(added)
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()
        self._set_status(
            self._tr("st_bp_added_n" if len(added) > 1 else "st_bp_added")
            .format(n=len(self._bp_boxes), k=len(added)))

    def _boxes_from_selection(self, sel):
        """Box dicts for a selection — one per unconnected part.

        Krita has a single selection, so shift-dragging the marquee across
        five balloons produces ONE selection whose bounding box spans the
        whole page. Splitting it into its parts is what makes "select the
        bubbles, then fill them all" possible at all; a plain one-bubble
        marquee simply comes back as a list of one.

        Falls back to the bounding box when the mask cannot be read (older
        Krita builds, a vector selection), which is exactly the old behaviour.
        """
        try:
            w, h = int(sel.width()), int(sel.height())
            data = sel.pixelData(sel.x(), sel.y(), w, h)
            if data and len(data) >= w * h:
                boxes = BB.regions_from_mask(bytes(data), w, h,
                                             origin=(sel.x(), sel.y()))
                if boxes:
                    return BB.reading_order(
                        boxes, rtl=self.bp_rtl_chk.isChecked())
        except Exception:
            pass
        fill = self._selection_fill(sel)
        return [{"x": sel.x(), "y": sel.y(),
                 "w": sel.width(), "h": sel.height(),
                 "kind": "bubble",
                 "shape": BB.shape_from_fill(fill),
                 "fill": fill}]

    # -- overlay interaction ---------------------------------------------------

    # -- what the detector is told, from one place -----------------------
    # These used to be read off the BubblR tab's widgets, which made the
    # settings of a feature live inside a tab that is off by default -
    # and the Batch window, which never had those widgets, could not say
    # what it wanted. They are read from where they were always stored.

    def ai_opt(self, key, default=""):
        try:
            return (Krita.instance().readSetting("typer_kr", key, default)
                    or default)
        except Exception:                           # noqa: BLE001
            return default

    def _ai_backend(self):
        saved = self.ai_opt("bpBackend", "")
        if saved in ("ai", "heur"):
            return saved
        # never asked: the detector if it is actually there, else the
        # one that needs nothing installed
        return "ai" if AB.find_ai_dir(self.ai_opt("aidir", "")) else "heur"

    def _ai_detect_opts(self):
        return {"model": self.ai_opt("bpModel", "auto"),
                "conf": self._read_int_setting("bpConf", 40) / 100.0,
                "sfx_conf": self._read_int_setting("bpSfxConf", 20) / 100.0,
                "tile": ("auto" if self.ai_opt("bpTile", "true") == "true"
                         else "off")}

    def _sync_ai_widgets(self):
        """Put the stored values into every control that shows them.

        The same settings are on the BubblR tab and in Setup, which is
        two places that can disagree. They cannot here: whoever changed
        one writes it down, and this puts the written answer into both
        without the writing setting anything off again.
        """
        want_backend = self._ai_backend()
        want = self._ai_detect_opts()
        for name, data in (("bp_backend_combo", want_backend),
                           ("ai_backend_combo", want_backend),
                           ("bp_model_combo", want["model"]),
                           ("ai_model_combo", want["model"])):
            w = getattr(self, name, None)
            if w is None:
                continue
            i = w.findData(data)
            if i >= 0 and w.currentIndex() != i:
                w.blockSignals(True)
                w.setCurrentIndex(i)
                w.blockSignals(False)
        for name, val in (("bp_conf_spin", int(round(want["conf"] * 100))),
                          ("ai_conf_spin", int(round(want["conf"] * 100))),
                          ("bp_sfxconf_spin",
                           int(round(want["sfx_conf"] * 100))),
                          ("ai_sfxconf_spin",
                           int(round(want["sfx_conf"] * 100)))):
            w = getattr(self, name, None)
            if w is None or w.value() == val:
                continue
            w.blockSignals(True)
            w.setValue(val)
            w.blockSignals(False)
        on = want["tile"] == "auto"
        for name in ("bp_tile_chk", "ai_tile_chk"):
            w = getattr(self, name, None)
            if w is None or w.isChecked() == on:
                continue
            w.blockSignals(True)
            w.setChecked(on)
            w.blockSignals(False)

    def _write_ai_opt(self, key, value):
        try:
            Krita.instance().writeSetting("typer_kr", key, str(value))
        except Exception:                           # noqa: BLE001
            pass
        self._sync_ai_widgets()
        self._refresh_ai_status()

    def on_ai_pick_dir(self):
        """Point TypeR at the detector's folder (the one with `detect.py`)."""
        start = AB.find_ai_dir(self.ai_opt("aidir", "")) or ""
        picked = QFileDialog.getExistingDirectory(
            self.widget(), self._tr("ai_dir_btn"), start)
        if not picked:
            return
        self._write_ai_opt("aidir", picked)

    def _refresh_ai_status(self):
        """Say, in Setup, whether the detector is actually reachable."""
        lbl = getattr(self, "ai_status_lbl", None)
        if lbl is None:
            return
        d = AB.find_ai_dir(self.ai_opt("aidir", ""))
        if not d:
            lbl.setText(self._tr("ai_dir_missing"))
            lbl.setStyleSheet("color:#c06000;")
            return
        # the folder being there is not the same as it being able to run
        trouble = AB.venv_problem(d)
        lbl.setText(d if not trouble else "%s\n⚠ %s" % (d, trouble))
        lbl.setStyleSheet("color:#999;" if not trouble else "color:#c06000;")

    def _read_int_setting(self, key, default):
        try:
            return int(Krita.instance().readSetting(
                "typer_kr", key, str(default)) or default)
        except Exception:
            return default

    def _bp_register_mode_btn(self, name, btn):
        """Register a click-mode button under its mode `name`.

        A mode can have more than one button — the BubblR tab has a set and the
        Batch tab has its own — but there is only ONE mode. Registering them
        keeps the sets showing the same state and keeps the modes exclusive
        across tabs, so 'edit boxes' cannot be on in one tab and off in the
        other while the overlays share their boxes.
        """
        self._bp_mode_btns.setdefault(name, []).append(btn)

    def _bp_sync_mode_btns(self, name, on):
        """Put every button of mode `name` into state `on` without re-firing
        the toggled handlers."""
        for btn in self._bp_mode_btns.get(name, ()):
            if btn.isChecked() != on:
                btn.blockSignals(True)
                btn.setChecked(on)
                btn.blockSignals(False)

    def _bp_exclusive_modes(self, keep):
        """Switch off every click mode except `keep` so only one is active."""
        for name in self._bp_mode_btns:
            if name != keep:
                self._bp_sync_mode_btns(name, False)
                self._bp_apply_mode(name, False)

    #: Click modes on the page overlay: id -> the status line shown on entry.
    _BP_MODES = {"order": "st_bp_order_mode", "sfx": "st_bp_sfx_mode",
                 "shape": "st_bp_shape_mode", "edit": "st_bp_edit_mode"}

    def _bp_apply_mode(self, name, on):
        """What a click mode actually does, independent of which button (or
        which tab) asked for it."""
        if name == "edit":
            for ov in self._bp_overlays:
                ov.set_edit_mode(on)
        elif name == "order" and not on and self._bp_click_seq:
            self._bp_click_seq = []     # leaving mid-way cancels the numbering
            self._bp_refresh_overlay()

    def _on_bp_mode_toggle(self, name, on):
        """A click-mode button was toggled — in either tab."""
        self._bp_sync_mode_btns(name, on)
        if on:
            self._bp_exclusive_modes(name)
            self._set_status(self._tr(self._BP_MODES[name]))
        self._bp_apply_mode(name, on)

    def _on_bp_edit_toggle(self, on):
        """Enter/leave 'edit boxes' mode (draw / move / resize on the page)."""
        self._on_bp_mode_toggle("edit", on)

    def _on_bp_box_added(self, x, y, w, h):
        self._bp_boxes.append({"x": int(round(x)), "y": int(round(y)),
                               "w": int(round(w)), "h": int(round(h)),
                               "kind": "bubble", "shape": "rect",
                               "score": 1.0})
        self._bp_click_seq = []
        self._bp_refresh()
        self._bp_set_current(len(self._bp_boxes) - 1)

    def _on_bp_box_changed(self, idx, x, y, w, h):
        if 0 <= idx < len(self._bp_boxes):
            b = self._bp_boxes[idx]
            b["x"], b["y"] = int(round(x)), int(round(y))
            b["w"], b["h"] = int(round(w)), int(round(h))
            b.pop("poly", None)     # box moved/resized -> old outline is stale
            self._bp_refresh_overlay()

    def _bp_delete_current(self):
        if 0 <= self._bp_current < len(self._bp_boxes):
            self._on_bp_box_removed(self._bp_current)

    def _bp_toggle_current_sfx(self):
        if 0 <= self._bp_current < len(self._bp_boxes):
            b = self._bp_boxes[self._bp_current]
            b["kind"] = "bubble" if b.get("kind") == "sfx" else "sfx"
            self._bp_refresh_overlay()

    def _bp_toggle_current_shape(self):
        if 0 <= self._bp_current < len(self._bp_boxes):
            b = self._bp_boxes[self._bp_current]
            b["shape"] = "rect" if b.get("shape") == "round" else "round"
            b.pop("poly", None)     # explicit override -> drop the traced outline
            self._bp_refresh_overlay()

    def _on_bp_order_toggle(self, on):
        """Enter/leave 'set reading order' mode. Leaving mid-way cancels the
        partial numbering."""
        self._on_bp_mode_toggle("order", on)

    def _on_bp_sfxmark_toggle(self, on):
        """Enter/leave 'mark SFX' mode: clicking a box flips bubble <-> SFX."""
        self._on_bp_mode_toggle("sfx", on)

    def _on_bp_shapemark_toggle(self, on):
        """Enter/leave 'toggle shape' mode: clicking a box flips round <->
        rect, overriding the automatic shape."""
        self._on_bp_mode_toggle("shape", on)

    def _on_bp_box_clicked(self, idx, ctrl):
        # 'mark SFX' mode: a click toggles the box kind (bubble <-> sfx).
        if (not ctrl and getattr(self, "bp_sfxmark_btn", None) is not None
                and self.bp_sfxmark_btn.isChecked()):
            if 0 <= idx < len(self._bp_boxes):
                b = self._bp_boxes[idx]
                b["kind"] = "bubble" if b.get("kind") == "sfx" else "sfx"
                self._bp_refresh_overlay()
            return
        # 'toggle shape' mode: a click flips the box shape (round <-> rect).
        if (not ctrl and getattr(self, "bp_shape_btn", None) is not None
                and self.bp_shape_btn.isChecked()):
            if 0 <= idx < len(self._bp_boxes):
                b = self._bp_boxes[idx]
                b["shape"] = "rect" if b.get("shape") == "round" else "round"
                b.pop("poly", None)   # explicit override -> drop traced outline
                self._bp_refresh_overlay()
            return
        ordering = ctrl or (hasattr(self, "bp_order_btn")
                            and self.bp_order_btn.isChecked())
        if not ordering:
            # plain click: make this the current bubble
            self._bp_set_current(idx)
            return
        if idx in self._bp_click_seq:
            return
        self._bp_click_seq.append(idx)
        if len(self._bp_click_seq) == len(self._bp_boxes):
            # every box clicked once -> apply the new order
            self._bp_boxes = [self._bp_boxes[i] for i in self._bp_click_seq]
            self._bp_click_seq = []
            if hasattr(self, "bp_order_btn"):
                self.bp_order_btn.setChecked(False)   # leave the mode
            self._bp_reset_state()
            self._bp_refresh()
            self._set_status(self._tr("st_bp_renumbered"))
            return
        self._bp_refresh_overlay()

    def _on_bp_cull_at(self, pct):
        """The threshold moved: remember it and redraw the dashed ones."""
        Krita.instance().writeSetting("typer_kr", "bpCull", str(int(pct)))
        for ov in self._bp_overlays:
            ov.set_weak_at(int(pct) / 100.0)

    def on_bp_cull(self):
        """Throw out every find below the threshold, in one go."""
        pct = self.bp_cull_spin.value()
        kept, gone = BB.drop_weak(self._bp_boxes, pct / 100.0)
        if not gone:
            self._set_status(self._tr("st_bp_cull_none").format(
                pct=pct, left=len(kept)))
            return
        self._bp_boxes = kept
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()
        self._set_status(self._tr("st_bp_culled").format(
            n=gone, left=len(kept)))

    def _on_bp_box_removed(self, idx):
        del self._bp_boxes[idx]
        self._bp_click_seq = []
        self._bp_reset_state()
        self._bp_refresh()

    def _bp_set_page(self, img, doc_w, doc_h):
        """Show the page in every overlay, and remember it for views that are
        built later (the Batch tab's overlay may not exist yet)."""
        self._bp_page_thumb = (img, doc_w, doc_h)
        for ov in self._bp_overlays:
            ov.set_page(img, doc_w, doc_h)

    def _bp_refresh_overlay(self):
        pending = {b: n + 1 for n, b in enumerate(self._bp_click_seq)}
        for ov in self._bp_overlays:
            ov.set_boxes(self._bp_boxes, pending, current=self._bp_current)

    def _bp_refresh(self):
        self._bp_refresh_overlay()
        self._bp_update_nav()

    # -- training-data export ------------------------------------------------------------

    def on_bp_export_training(self):
        doc = Krita.instance().activeDocument()
        if doc is None:
            self._set_status(self._tr("st_no_doc"), error=True)
            return
        if not self._bp_boxes:
            self._set_status(self._tr("st_bp_export_none"), error=True)
            return
        gray, a, b = grab_gray(doc)
        if gray is None:
            self._set_status(
                self._tr("st_bp_unsupported").format(model=a, depth=b),
                error=True)
            return
        w, h = a, b
        ai_dir = self._bp_ai_dir()
        if not ai_dir:
            self._set_status(self._tr("st_bp_ai_missing"), error=True)
            return
        base = os.path.splitext(
            os.path.basename(doc.fileName() or "page"))[0]
        base = "".join(ch if (ch.isalnum() or ch in "-_") else "_"
                       for ch in base) or "page"
        stem = "%s_%d" % (base, int(time.time()))
        boxes = list(self._bp_boxes)
        path = AB.export_training_example(
            ai_dir, stem,
            lambda p: self._bp_save_page_png(gray, w, h, p),
            boxes, w, h,
            save_preview_fn=lambda p: self._bp_save_preview_png(
                gray, w, h, boxes, p))
        self._set_status(
            self._tr("st_bp_exported").format(name=os.path.basename(path)))

    @staticmethod
    def _bp_save_preview_png(gray, w, h, boxes, path):
        """Write a human-viewable copy of the page with the markings drawn on
        top: numbered boxes, red = speech bubble, blue = SFX / free text,
        ellipse for round bubbles and rectangle otherwise. This is only for
        eyeballing what was labelled; training uses the plain PNG + .txt."""
        data = bytes(gray)
        base = QImage(data, w, h, w, QImage.Format.Format_Grayscale8)
        img = base.convertToFormat(QImage.Format.Format_RGB888)
        p = QPainter(img)
        try:
            f = p.font()
            f.setPixelSize(max(14, h // 90))
            f.setBold(True)
            p.setFont(f)
            pen_w = max(2, w // 400)
            bw, bh = max(26, w // 70), max(20, h // 110)
            for i, b in enumerate(boxes, 1):
                sfx = b.get("kind") == "sfx"
                col = QColor(70, 130, 230) if sfx else QColor(230, 60, 60)
                pen = QPen(col, pen_w)
                # a find the detector was unsure about is drawn dashed: the
                # count is what a batch run lives or dies by, so which ones
                # are shaky has to be visible without clicking them
                score = b.get("score")
                if score is not None and float(score) < self._weak_at:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                r = QRectF(float(b["x"]), float(b["y"]),
                           float(b["w"]), float(b["h"]))
                poly = b.get("poly")
                if poly and not sfx and len(poly) >= 3:
                    p.drawPolygon(QPolygonF(
                        [QPointF(float(px), float(py)) for px, py in poly]))
                elif b.get("shape") == "round" and not sfx:
                    p.drawEllipse(r)
                else:
                    p.drawRect(r)
                badge = QRectF(float(b["x"]), float(b["y"]),
                               float(bw), float(bh))
                p.fillRect(badge, col)
                p.setPen(QPen(QColor(255, 255, 255)))
                p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(i))
        finally:
            p.end()
        return img.save(path, "PNG")

    def canvasChanged(self, canvas):
        """Krita has a canvas now - which is what the notices waited for."""
        try:
            self._startup_notices()
        except Exception:                           # noqa: BLE001
            pass                    # never let a greeting break the canvas


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register():
    instance = Krita.instance()
    factory = DockWidgetFactory(
        "typer_kr",
        DockWidgetFactoryBase.DockPosition.DockRight,
        TyperDocker,
    )
    instance.addDockWidgetFactory(factory)
    # Pre-register a small pool of host dockers so detached panels can live in
    # a real Krita-dockable window. Krita only shows dockers registered here at
    # startup, hence the fixed pool; empty hosts just sit in the Dockers menu.
    for slot in range(MAX_DETACH_SLOTS):
        cls = type("TyperExtraHost%d" % (slot + 1),
                   (TyperExtraHost,), {"_SLOT": slot})
        instance.addDockWidgetFactory(DockWidgetFactory(
            "typer_extra_%d" % (slot + 1),
            DockWidgetFactoryBase.DockPosition.DockRight,
            cls,
        ))
