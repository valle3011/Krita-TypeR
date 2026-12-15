# -*- coding: utf-8 -*-
"""Language detection (Japanese / English), pairing of source + translation,
and detection of "Page" markers inside a translation script.

Kept free of any Qt dependency so it can be unit-tested in isolation.
"""

import os
import re


def detect_lang(text):
    """Rough per-line language detection: 'ja', 'en' or 'other'.

    Kana (Hiragana/Katakana) is a strong signal for Japanese, because English
    text never contains kana. An embedded English name inside a Japanese line
    therefore does not flip the detection.
    """
    kana = kanji = en = 0
    for ch in text:
        o = ord(ch)
        if (0x3040 <= o <= 0x30FF      # Hiragana + Katakana
                or 0xFF66 <= o <= 0xFF9D):  # half-width Katakana
            kana += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:  # Kanji
            kanji += 1
        elif ch.isascii() and ch.isalpha():
            en += 1
    if kana > 0:
        return "ja"
    if kanji > 0 and (en == 0 or kanji >= en):
        return "ja"
    if en > 0:
        return "en"
    if kanji > 0:
        return "ja"
    return "other"


# ---------------------------------------------------------------------------
# Page markers
#
# Translation scripts usually separate the dialogue per manga page with a line
# like "Page 1", "PAGE 01", "--- Page 3 ---", "[Page 5]" or the German "Seite 1".
# We detect such lines so the typesetter always knows which page the current
# line belongs to and can jump straight to a given page.
#
# A line that merely *looks* like a marker is not necessarily a real page
# number: a character on page 3 might have a line that is just "Page 5". Real
# page numbers never decrease, so we additionally validate the numbers and keep
# only those that form an increasing sequence (preferring consecutive pages).
# A "Page 5" sitting between page 3 and page 4 is out of order, so it is treated
# as ordinary dialogue instead of a page break.
# ---------------------------------------------------------------------------

# decoration that may surround a marker (dashes, brackets, dots, …)
_PAGE_DECOR = r'[\s\-=*_~#.:|/\\–—\[\](){}<>]*'

_PAGE_RE = re.compile(
    r'^' + _PAGE_DECOR +
    r'(?:page|seite)(?![a-z])'           # keyword, but not "pages"/"seiten"
    r'[\s.:=#\-–—]*'            # optional separators
    r'(\d+(?:\s*[\-–]\s*\d+)?)?'     # optional number, e.g. 5 or 4-5
    + _PAGE_DECOR + r'$',
    re.IGNORECASE,
)


def page_marker(line):
    """If `line` is a page marker, return its page label as a string
    (e.g. '3' or '4-5'); otherwise return None.

    A marker without a number (just "Page") returns '' so the caller can
    auto-number it. Whitespace inside a range is removed ('4 - 5' -> '4-5').
    """
    m = _PAGE_RE.match(line or "")
    if not m:
        return None
    num = m.group(1)
    if not num:
        return ""
    return re.sub(r"\s+", "", num)


def _page_number(label):
    """Leading integer of a page label ('4' or '4-5' -> 4); None if it has no
    number (a bare "Page")."""
    if not label:
        return None
    m = re.match(r"\d+", label)
    return int(m.group(0)) if m else None


#: file extensions a page image can wear, stripped before the number is read.
#: They stack: Krita saves `page_009.png.kra` next to the `page_009.png` it
#: came from, and both are page 9.
_PAGE_EXT = (".kra", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff",
             ".bmp", ".psd", ".xcf")

#: `page 9`, `p09`, `pg_9` - the number that is explicitly called a page.
_NAME_PAGE_RE = re.compile(r"(?:^|[^a-z0-9])(?:page|pg|p)[\s._-]*(\d+)",
                           re.IGNORECASE)
#: ...otherwise the last run of digits in the name, which is what a bare
#: `0012.png` or `ch90_05.jpg` means.
_NAME_LAST_RE = re.compile(r"(\d+)(?!.*\d)", re.DOTALL)


def page_number_from_name(name):
    """The page number an image file's name claims, or None.

    `page_009.png.kra` -> 9, `p12.jpg` -> 12, `ch90_05.png` -> 5,
    `cover.png` -> None. A number introduced by page/pg/p wins over any
    other, because `ch90_p05` is page 5 of chapter 90 and not page 90.

    Nothing here says which *script* page that is - a chapter whose files
    start at `page_000` is off by one against a script that starts at
    "Page 1". See :func:`page_label_for_name`, which is told the offset.
    """
    # both separators by hand: this has to give the same answer on a
    # machine that is not the one the path came from
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    low = base.lower()
    changed = True
    while changed:                      # `.png.kra` is two of them
        changed = False
        for ext in _PAGE_EXT:
            if low.endswith(ext):
                base, low = base[:-len(ext)], low[:-len(ext)]
                changed = True
    base = base.rstrip("~ ")            # Krita's backup copies
    if not base:
        return None
    m = _NAME_PAGE_RE.search(base)
    if m:
        return int(m.group(1))
    m = _NAME_LAST_RE.search(base)
    return int(m.group(1)) if m else None


def page_label_for_name(name, labels, offset=0):
    """The script page label that an image file belongs to, or ''.

    `labels` are the script's own page labels in order (what
    :func:`pair_lines_paged` returns as the first half of each `pages`
    entry). The file's number plus `offset` is looked for among them, by
    number rather than by text, so a script that writes "4-5" for a
    double spread is still found by either half... no: by its first
    number, which is the one the label leads with.

    The offset exists because nothing in either place says where the
    counting starts. Files named from zero and a script that calls the
    first page 1 differ by one, and there is no way to tell that from a
    single file name - so the caller remembers what the user corrected it
    to rather than guessing again every time.
    """
    num = page_number_from_name(name)
    if num is None:
        return ""
    want = num + int(offset or 0)
    for lab in labels or ():
        if _page_number(lab) == want:
            return lab
    return ""


def page_offset_guess(names, labels):
    """The offset that lines the most file names up with the script.

    Tried over a small range rather than reasoned about: a chapter whose
    files start at 000 and a script that starts at "Page 1" differ by
    one, the other way round happens too, and a cover that is not in the
    script shifts everything again. Whichever offset explains the most
    files wins; ties go to the smallest shift, and 0 wins a tie against
    everything because "the numbers already agree" is the likelier story.
    """
    nums = [n for n in (page_number_from_name(x) for x in names or ())
            if n is not None]
    want = set(n for n in (_page_number(l) for l in labels or ())
               if n is not None)
    if not nums or not want:
        return 0
    best, best_hits = 0, -1
    for off in sorted(range(-3, 4), key=lambda o: (abs(o), o)):
        hits = sum(1 for n in nums if n + off in want)
        if hits > best_hits:
            best, best_hits = off, hits
    return best


def _longest_increasing(nums):
    """Indices of a longest strictly-increasing subsequence of `nums`, chosen
    greedily so that an out-of-order spike (e.g. 5 between 3 and 4) is the value
    that gets dropped rather than the consecutive one."""
    import bisect
    tails = []        # tails[k] = index of the smallest tail of a length-(k+1) run
    tail_vals = []    # tail_vals[k] = nums at that index (kept sorted)
    prev = [-1] * len(nums)
    for i, v in enumerate(nums):
        pos = bisect.bisect_left(tail_vals, v)   # strictly increasing
        prev[i] = tails[pos - 1] if pos > 0 else -1
        if pos == len(tail_vals):
            tail_vals.append(v)
            tails.append(i)
        else:
            tail_vals[pos] = v
            tails[pos] = i
    keep = []
    k = tails[-1] if tails else -1
    while k != -1:
        keep.append(k)
        k = prev[k]
    keep.reverse()
    return keep


def _accepted_marker_lines(lines):
    """Return (accepted, labels): `accepted` is the set of line indices that are
    genuine page markers, `labels` maps a line index to its explicit label
    ('' for a bare "Page"). Numbered markers are filtered so their page numbers
    only ever increase; markers without a number are always kept."""
    candidates = []          # (line_index, label)
    for i, ln in enumerate(lines):
        label = page_marker(ln)
        if label is not None:
            candidates.append((i, label))

    numbered = [(i, lab) for (i, lab) in candidates
                if _page_number(lab) is not None]
    nums = [_page_number(lab) for (_i, lab) in numbered]
    keep_numbered = {numbered[j][0] for j in _longest_increasing(nums)}

    accepted = set()
    labels = {}
    for i, lab in candidates:
        if _page_number(lab) is None or i in keep_numbered:
            accepted.add(i)
            labels[i] = lab
    return accepted, labels


def split_page_segments(lines):
    """Split raw `lines` into page segments at every genuine "Page N" marker.

    Returns a list of (label, content_lines) tuples in document order. The
    leading segment before the first marker has the label '' (unknown page).
    Lines that look like a marker but break the increasing page order are kept
    as ordinary content. Markers without an explicit number are auto-numbered
    sequentially; an explicit number resets the auto counter so later unnumbered
    markers stay in sync.
    """
    accepted, labels = _accepted_marker_lines(lines)
    segments = []
    cur_label = ""
    cur_lines = []
    auto = 0
    started = False
    for i, ln in enumerate(lines):
        if i not in accepted:
            cur_lines.append(ln)
            continue
        # a marker ends the current segment and starts a new one
        if started or cur_lines:
            segments.append((cur_label, cur_lines))
        started = True
        label = labels[i]
        if label == "":
            auto += 1
            label = str(auto)
        else:
            auto = _page_number(label)
        cur_label = label
        cur_lines = []
    segments.append((cur_label, cur_lines))
    return segments


# ---------------------------------------------------------------------------
# Line cleaning
#
# Scripts come in many shapes. Two very common extras would otherwise end up as
# stray/garbled units, so they are filtered before pairing:
#   * column headers like a bare "JP" / "EN" line that label the source and
#     translation columns (they are not dialogue);
#   * leading "type" tags that mark the kind of bubble rather than being part of
#     the text, e.g. "{}: ", "“”: ", "SFX: ", "//: ", "[]: ".
# Only a fixed set of tags is stripped, so genuine text such as
# "Act93: Takaya" (where "Act93" is content, not a tag) is left untouched.
# ---------------------------------------------------------------------------

# bare column-header lines (case-insensitive, optional trailing colon)
_HEADER_TOKENS = {
    "jp", "en", "jpn", "eng", "jap", "japanese", "english",
    "raw", "tl", "translation", "source", "target", "kr", "kor", "cn",
}

# known leading bubble-type tags: {} [] () <> "" "" 「」 『』 // SFX FX ST TN SE
_TYPE_PREFIX_RE = re.compile(
    r'^\s*'
    r'(?:\{\}|\[\]|\(\)|<>|""|“”|「」|『』|//|'
    r'SFX|FX|ST|TN|SE)'
    r'\s*[:：]\s*',
    re.IGNORECASE,
)


def is_header_line(text):
    """True for a standalone column header such as 'JP' or 'EN:' that labels the
    source/translation columns rather than carrying dialogue."""
    t = text.strip().strip(":：").strip().lower()
    return t in _HEADER_TOKENS


def strip_type_prefix(text):
    """Remove a known leading bubble-type tag like '{}: ', 'SFX: ' or
    '“”: '. Only the fixed tag set is stripped, so real text such as
    'Act93: Takaya' (where 'Act93' is content) is left untouched."""
    return _TYPE_PREFIX_RE.sub("", text, count=1)


def clean_lines(lines):
    """Drop column-header lines and strip bubble-type prefixes, returning the
    text lines that actually carry dialogue/translation."""
    out = []
    for t in lines:
        if t.strip() == "" or is_header_line(t):
            continue
        c = strip_type_prefix(t)
        if c.strip() == "":
            continue
        out.append(c)
    return out


# A leading speaker label such as "Sakamoto: Hi there". Conservative: the name
# must be letters (plus spaces/'/-/.), no digits, 1-4 words, with non-empty
# dialogue after the colon. So "Act93: ..." (digits) is NOT a speaker.
_SPEAKER_RE = re.compile(r"^\s*([A-Za-z][A-Za-z .'\-]{0,23}?)\s*:\s*(\S.*)$")


def split_speaker(text):
    """If `text` looks like 'Speaker: dialogue' with a plausible speaker name,
    return (speaker, dialogue); otherwise (None, text).

    Deliberately conservative – this only *detects* a possible speaker. The
    caller decides whether to act on it (e.g. only when the name matches a
    known character), so the occasional false positive is harmless."""
    text = text or ""
    # a known bubble-type tag ('SFX:', 'ST:', …) is not a speaker
    if strip_type_prefix(text) != text:
        return None, text
    m = _SPEAKER_RE.match(text)
    if not m:
        return None, text
    name = m.group(1).strip(" .")
    rest = m.group(2).strip()
    if not name or not rest:
        return None, text
    if any(ch.isdigit() for ch in name) or is_header_line(name):
        return None, text
    if not (1 <= len(name.split()) <= 4):
        return None, text
    return name, rest


def speaker_name(text):
    """The speaker label of a 'Speaker: dialogue' line, or None. See
    :func:`split_speaker`."""
    return split_speaker(text)[0]


# ---------------------------------------------------------------------------
# Explicit columns (tabular scripts)
#
# Many scripts are a two-column table: column 1 = source, column 2 = the
# translation. The source column is usually Japanese, but a chapter may mix in
# other languages (French, Chinese, English …) – and a French source line looks
# exactly like an English translation, so language detection alone can't tell
# them apart. When the file readers keep the table structure (one row per line,
# columns separated by a TAB), we pair by COLUMN instead, which works for ANY
# source language.
# ---------------------------------------------------------------------------

# --- Drive image comments as a script source (#21) -------------------------
# The translator sometimes writes the translation as comments straight on the
# raw image in Drive, so the comments ARE the script, not just QC notes. These
# two helpers turn that into the plain tab-separated script TypeR already
# parses, so nothing downstream (units, pages, the insert loop) has to change.
# Both are Qt-free and string-only, hence tested here rather than in the Qt UI.

import re as _re

# Drive file ids are long url-safe tokens; the URL forms all carry them the
# same way.
_DRIVE_ID = r"[A-Za-z0-9_-]{20,}"
_DRIVE_URL_PATTERNS = [
    _re.compile(r"/file/d/(" + _DRIVE_ID + r")"),      # .../file/d/<id>/view
    _re.compile(r"[?&]id=(" + _DRIVE_ID + r")"),        # ...open?id=<id>, uc?id=<id>
    _re.compile(r"/d/(" + _DRIVE_ID + r")"),            # short .../d/<id>
]
_DRIVE_ID_ONLY = _re.compile(r"^" + _DRIVE_ID + r"$")


def drive_file_id(url_or_id):
    """The Drive file id from a share URL, or a bare id passed through.

    Accepts what a translator actually pastes: a /file/d/<id>/view link, an
    open?id= / uc?id= link, or the id on its own. Returns "" for anything that
    is clearly neither, so the caller can say so instead of fetching nonsense.
    """
    s = (url_or_id or "").strip()
    if not s:
        return ""
    if _DRIVE_ID_ONLY.match(s):
        return s
    for pat in _DRIVE_URL_PATTERNS:
        m = pat.search(s)
        if m:
            return m.group(1)
    return ""


def image_comments_to_script(comments):
    """Turn a Drive image's comments into a TypeR script string.

    One comment becomes one line to typeset. Each is emitted as an explicit
    two-column row so it lands as exactly one translation unit (empty source,
    the comment text as the translation) — a comment's own line breaks are
    folded to spaces so it does not split into several units, which the reader
    never intends.

    `comments` is any sequence of objects with a `.text` attribute (TypeR's
    Comment, or a plain stand-in in tests). Empty comments are skipped. Order is
    the caller's — fetch sorts by creation time, which is close to reading
    order on a page.
    """
    lines = []
    for c in comments:
        text = " ".join((getattr(c, "text", "") or "").split())
        if not text:
            continue
        # leading TAB => split_columns yields ("", text) => one unit
        lines.append("\t" + text)
    return "\n".join(lines)


def split_columns(line):
    """If `line` is an explicit two-column row ('source<TAB>translation'),
    return (source, translation); otherwise None. Extra tab-separated cells are
    folded into the translation side."""
    if "\t" not in (line or ""):
        return None
    parts = (line or "").split("\t")
    left = parts[0].strip()
    right = " ".join(p.strip() for p in parts[1:] if p.strip())
    return left, right


def pair_lines(lines):
    """Group lines into (source, translation) pairs.

    Two modes, freely mixed:
      * EXPLICIT columns – a line containing a TAB is 'source<TAB>translation'
        and is paired by column. This works for ANY source language (e.g. a
        2-column Word/Excel table whose left column isn't Japanese).
      * LANGUAGE-BASED – tab-less lines are paired the original way (auto-detect
        JA/EN order). Pasted/plain scripts keep working exactly as before.

    Column header rows ('JP'<TAB>'EN') and bubble-type prefixes are removed.
    Returns a list of (ja, en); either part may be an empty string.
    """
    pairs = []
    buf = []                         # consecutive tab-less lines (language path)

    def flush():
        if buf:
            pairs.extend(_pair_by_language(buf))
            del buf[:]

    for raw in lines:
        cols = split_columns(raw)
        if cols is None:
            buf.append(raw)
            continue
        src, tgt = cols
        if is_header_line(src) and is_header_line(tgt):
            continue                 # the 'JP | EN' column-header row
        src = strip_type_prefix(src).strip()
        tgt = strip_type_prefix(tgt).strip()
        if not src and not tgt:
            continue
        flush()
        pairs.append((src, tgt))
    flush()
    return pairs


def _pair_by_language(lines):
    """Original language-based pairing for tab-less lines.

    Detects automatically whether the script lists Japanese first or English
    first by looking at neighbouring lines. Each unit consists of a 'head' line
    in the dominant source language plus every following line of the other
    language as its translation. Column headers and bubble-type prefixes are
    removed first via :func:`clean_lines`. For monolingual scripts every line
    becomes its own unit.
    """
    toks = [(detect_lang(t), t) for t in clean_lines(lines)]
    n = len(toks)
    if n == 0:
        return []

    # Determine ordering: does JA->EN or EN->JA occur more often?
    ja_first = en_first = 0
    for (la, _ta), (lb, _tb) in zip(toks, toks[1:]):
        if la == "ja" and lb == "en":
            ja_first += 1
        elif la == "en" and lb == "ja":
            en_first += 1

    # If there is no Japanese line at all -> English is the head, so that a
    # monolingual EN script turns every line into its own unit.
    any_ja = any(l == "ja" for l, _ in toks)
    any_en = any(l == "en" for l, _ in toks)
    if not any_ja:
        head = "en"
    elif not any_en:
        head = "ja"
    else:
        head = "ja" if ja_first >= en_first else "en"

    pairs = []
    i = 0
    while i < n:
        lang, text = toks[i]
        if lang == head:
            head_text = text
            i += 1
            body = []
            while i < n and toks[i][0] != head:
                body.append(toks[i][1])
                i += 1
            body_text = " ".join(body)
            if head == "ja":
                pairs.append((head_text, body_text))
            else:
                pairs.append((body_text, head_text))
        else:
            # line without a preceding head -> put it on the matching side
            if lang == "ja":
                pairs.append((text, ""))
            else:
                pairs.append(("", text))
            i += 1
    return pairs


def pair_lines_paged(lines):
    """Like :func:`pair_lines`, but also tracks "Page N" markers.

    Pairing is performed per page segment, which is exactly what we want: a
    translation unit never spans a page boundary, and every unit can be tagged
    with the page it belongs to.

    Returns (pairs, pair_pages, pages):
        pairs       - list of (ja, en) units (same shape as pair_lines)
        pair_pages  - parallel list: the page label for each unit ('' if the
                      unit appears before the first marker)
        pages       - ordered list of (label, first_unit_index) used to build
                      the "jump to page" control; only segments that actually
                      contain units are listed.
    """
    segments = split_page_segments(lines)
    pairs = []
    pair_pages = []
    pages = []
    for label, seg_lines in segments:
        seg_pairs = pair_lines(seg_lines)
        if not seg_pairs:
            continue
        pages.append((label, len(pairs)))
        for p in seg_pairs:
            pairs.append(p)
            pair_pages.append(label)
    return pairs, pair_pages, pages


def unit_text(pair):
    """Which text gets inserted: the translation (EN) if present, else the
    source (JA)."""
    ja, en = pair
    return en if en.strip() else ja


# ---------------------------------------------------------------------------
# Loose normalization (shared by manga / preset matching)
# ---------------------------------------------------------------------------

def _norm_loose(text):
    """Lowercase, replace every non-alphanumeric char with a space and collapse
    runs of whitespace. Keeps unicode letters/digits, so accented or Japanese
    names still match. '' for empty input."""
    out = []
    for ch in (text or "").lower():
        out.append(ch if (ch.isalnum() or ch.isspace()) else " ")
    return re.sub(r"\s+", " ", "".join(out)).strip()


# ---------------------------------------------------------------------------
# Manga detection
#
# When a translation script is loaded we try to recognise which of the user's
# saved mangas it belongs to, so the docker can switch to it automatically
# (just like "auto character" switches to a speaker's character). Sources are
# tried in order of trust:
#   1) the file name (scripts are often named "<Manga> ch12.docx"),
#   2) explicit header lines ("Title:", "Manga:", "Series:" and localized
#      variants),
#   3) the first ~10 non-empty content lines.
# Matching is done on the loose-normalized form and a saved name must appear as
# a substring. Among several matches the longest (most specific) saved name
# wins; a hit in the file name beats a hit in the body. Saved names shorter
# than 3 characters are ignored to avoid accidental matches.
# ---------------------------------------------------------------------------

_MANGA_HEADER_RE = re.compile(
    r'^\s*(?:title|manga|series|serie|titel|t[ií]tulo|titre|s[eé]rie|'
    r'titolo|obra|werk)\s*[:：]\s*(.+)$',
    re.IGNORECASE,
)


def _manga_header_values(lines):
    """Explicit 'Title:'/'Manga:'/… values found in `lines`."""
    vals = []
    for ln in lines:
        m = _MANGA_HEADER_RE.match(ln or "")
        if m:
            vals.append(m.group(1))
    return vals


def detect_manga(saved_names, script_text, filename=""):
    """Return the saved manga name that best matches the loaded script, or None.

    Priority: file name > explicit header lines > first ~10 content lines.
    Within a source the longest matching saved name wins. Saved names shorter
    than 3 characters are ignored. See the section comment above for details.
    """
    names = [n for n in (saved_names or []) if n and len(n.strip()) >= 3]
    if not names:
        return None
    # longest first so the most specific name wins on a tie
    names_sorted = sorted(names, key=lambda s: len(s), reverse=True)

    def first_hit(haystack):
        h = _norm_loose(haystack)
        if not h:
            return None
        for name in names_sorted:
            if _norm_loose(name) in h:
                return name
        return None

    # 1) file name (without directory and extension)
    base = re.sub(r'.*[\\/]', '', filename or "")     # strip path
    base = re.sub(r'\.[A-Za-z0-9]+$', '', base)        # strip extension
    hit = first_hit(base)
    if hit:
        return hit

    lines = [ln for ln in (script_text or "").splitlines() if ln.strip()]
    # 2) explicit header lines (scan the first ~20 non-empty lines for headers)
    hit = first_hit("\n".join(_manga_header_values(lines[:20])))
    if hit:
        return hit

    # 3) first ~10 non-empty content lines
    return first_hit("\n".join(lines[:10]))


# ---------------------------------------------------------------------------
# Default preset picking
#
# When the docker switches to a character we auto-select that character's
# "default" dialogue preset. Priority:
#   1) a preset whose name contains a known dialogue keyword ('normal talking',
#      'normal', 'talking', 'speech', 'default', …), most specific first;
#   2) the most-used preset (optional usage mapping name -> count);
#   3) the first preset (alphabetical) that is not literally 'none'.
# ---------------------------------------------------------------------------

_DEFAULT_PRESET_KEYWORDS = (
    "normal talking", "normal speech", "normal", "talking", "speech", "default",
)


# ---------------------------------------------------------------------------
# Script "tabs" / sessions
#
# The docker can keep several loaded scripts open at once, each in its own tab.
# These helpers are the Qt-free part of that: normalizing a path so the same
# file isn't opened twice, deriving a tab label from a file name, and numbering
# unnamed scripts ("Untitled", "Untitled 2", …).
# ---------------------------------------------------------------------------

def norm_script_path(path):
    """Normalized, comparable form of a file path (for de-duplicating open
    scripts). An empty path stays empty, so pasted/unsaved scripts never match
    one another."""
    if not path:
        return ""
    try:
        return os.path.normcase(os.path.abspath(path))
    except Exception:
        return os.path.normcase(path)


def find_session_by_path(sessions, path):
    """Index of the session whose 'path' matches `path` (after normalization),
    or -1. A blank path never matches (unsaved scripts are always new tabs)."""
    key = norm_script_path(path)
    if not key:
        return -1
    for i, s in enumerate(sessions or []):
        if norm_script_path((s or {}).get("path", "")) == key:
            return i
    return -1


def default_tab_label(path):
    """Tab label from a file path: the file name without its directory or
    extension. Falls back to 'Untitled' for an empty path."""
    base = os.path.basename(path or "")
    name = os.path.splitext(base)[0]
    return name or "Untitled"


def unique_untitled(existing, base="Untitled"):
    """A name like 'Untitled', 'Untitled 2', … that is not in `existing`."""
    taken = set(existing or [])
    if base not in taken:
        return base
    n = 2
    while ("%s %d" % (base, n)) in taken:
        n += 1
    return "%s %d" % (base, n)


def _fav_set(favorites):
    """Lower-cased set of the given character names (None/junk -> empty)."""
    if not favorites:
        return set()
    return set(str(f).strip().lower() for f in favorites if str(f).strip())


def sort_characters(names, favorites=None):
    """Character names ordered for a dropdown: the main characters first (in
    their own alphabetical block), then everybody else.

    A long-running series collects dozens of characters, and the handful that
    actually speak on most pages should not be hunted for in an alphabetical
    list. Returns ``(main, rest)`` so the caller can draw a separator between
    the two blocks; both are sorted case-insensitively.
    """
    favs = _fav_set(favorites)
    main, rest = [], []
    for n in (names or []):
        s = str(n)
        (main if s.lower() in favs else rest).append(s)
    key = lambda s: s.lower()                           # noqa: E731
    return sorted(main, key=key), sorted(rest, key=key)


def flatten_presets(chars, favorites=None):
    """Flatten a manga's ``{character: {preset_name: cfg}}`` dict into one
    sorted list of ``(label, character, name)`` for the 'simple' preset mode
    (no character level in the UI).

    The label is the preset name; when the same name exists under several
    characters each occurrence is disambiguated as ``'Name (Character)'``.
    Sorted case-insensitively by label (then character) — except that presets
    of the *main* characters in ``favorites`` come first, so the styles used on
    every page stay at the top of a long list."""
    if not isinstance(chars, dict):
        return []
    favs = _fav_set(favorites)
    entries = []
    counts = {}
    for ch, presets in chars.items():
        if not isinstance(presets, dict):
            continue
        for name in presets:
            key = str(name).lower()
            counts[key] = counts.get(key, 0) + 1
            entries.append((str(ch), str(name)))
    out = []
    for ch, name in entries:
        label = name if counts[name.lower()] == 1 else "%s (%s)" % (name, ch)
        out.append((label, ch, name))
    out.sort(key=lambda e: (0 if e[1].lower() in favs else 1,
                            e[0].lower(), e[1].lower()))
    return out


def default_preset_for(preset_names, usage=None):
    """Pick the best 'default' preset name for a character, or None when the
    character has no real preset. See the section comment above for the order."""
    names = [n for n in (preset_names or [])
             if n and str(n).strip().lower() != "none"]
    if not names:
        return None
    norm = {n: _norm_loose(n) for n in names}
    # 1) keyword match (most specific first); ties -> alphabetical
    for kw in _DEFAULT_PRESET_KEYWORDS:
        hits = sorted((n for n in names if kw in norm[n]), key=lambda s: s.lower())
        if hits:
            return hits[0]
    # 2) most used
    if usage:
        used = sorted((n for n in names if usage.get(n)),
                      key=lambda n: (-usage.get(n, 0), n.lower()))
        if used:
            return used[0]
    # 3) first alphabetical
    return sorted(names, key=lambda s: s.lower())[0]


# ---------------------------------------------------------------------------
# Preset keybinds
#
# A key that switches straight to "Kuromiya, normal talk" while the hands are
# on the canvas, instead of walking two dropdowns for every change of speaker.
#
# The binding belongs to a *manga*: the same handful of keys has to be free
# again in the next series, where those characters do not exist. Stored as
# ``{manga: {key: [character, preset]}}`` — the key string is whatever Qt
# renders a shortcut as, kept verbatim so it can go straight back into a
# QKeySequence.
#
# A key can be several keys *held together*, the way Ctrl+C is one gesture
# rather than two: ``"A+B"`` means hold A and press B. Ordinary letters are not
# modifiers, so no key event ever reports that combination - the docker tracks
# which keys are down and spells out what is held (see combo_string in
# typer_kr.py). For the store it is still one string, so matching a binding
# stays a dict lookup.
#
# That is what lets a family of styles share a key: ``A`` for Akarie, ``A+B``
# for Akarie bold. Holding A applies Akarie straight away, and adding B while
# it is still down switches to the bold one.
#
# Two rules keep the mapping a mapping, in both directions: one key drives one
# preset, and one preset answers to one key. Binding a key that is taken moves
# it; binding a preset that already has one replaces it. That is what lets the
# UI show the binding as a single field next to the selected preset instead of
# a list the user has to reason about.
# ---------------------------------------------------------------------------

def combo_parts(key):
    """The keys of a combination: ``"Ctrl+A+B"`` -> ``("Ctrl", "A", "B")``.

    Only used to read a stored binding back apart; what counts as a modifier
    and what as a key is Qt's business, not this module's.
    """
    return tuple(p for p in str(key or "").split("+") if p)


def clean_keybinds(data):
    """The stored keybind map with everything unreadable dropped.

    Settings are JSON the user can also have edited by hand (or that an older
    version wrote differently), so nothing here trusts its shape. A binding
    from the version that recorded *sequences* ("A, B") is carried over as the
    two keys held together ("A+B"), which is what it was trying to say.
    """
    out = {}
    if not isinstance(data, dict):
        return out
    for manga, binds in (data or {}).items():
        if not isinstance(binds, dict):
            continue
        keep = {}
        for key, ref in binds.items():
            k = str(key).strip()
            if "," in k:                       # a sequence from an older build
                k = "+".join(p.strip() for p in k.split(",") if p.strip())
            if not k or not isinstance(ref, (list, tuple)) or len(ref) != 2:
                continue
            ch, name = str(ref[0]).strip(), str(ref[1]).strip()
            if name:
                keep[k] = [ch, name]
        if keep:
            out[str(manga)] = keep
    return out


def set_keybind(binds, manga, key, char, name):
    """Point `key` at (char, name) under `manga`; an empty key only unbinds.

    Mutates and returns `binds` — the caller holds the one live map and saves
    it, the same way the preset dict itself is handled.
    """
    if not manga or not name:
        return binds
    per = binds.setdefault(str(manga), {})
    char, name = str(char), str(name)
    for k, ref in list(per.items()):            # this preset had another key
        if [str(ref[0]), str(ref[1])] == [char, name]:
            del per[k]
    key = str(key or "").strip()
    if key:
        per[key] = [char, name]                 # and the key had another preset
    if not per:
        binds.pop(str(manga), None)
    return binds


def drop_keybinds(binds, manga, char=None, name=None):
    """Forget the bindings of a deleted manga / character / preset."""
    per = binds.get(str(manga))
    if not per:
        return binds
    if char is None:
        binds.pop(str(manga), None)
        return binds
    for k, ref in list(per.items()):
        if str(ref[0]) == str(char) and (name is None or str(ref[1]) == str(name)):
            del per[k]
    if not per:
        binds.pop(str(manga), None)
    return binds


def keybind_for(binds, manga, char, name):
    """The key bound to this preset, or "" — what the UI shows next to it."""
    if not name:
        return ""
    for k, ref in (binds.get(str(manga)) or {}).items():
        if str(ref[0]) == str(char) and str(ref[1]) == str(name):
            return k
    return ""


def keybind_target(binds, manga, key):
    """``(character, preset)`` this key already drives, else ``("", "")``.

    Asked before binding, so the UI can say which preset a re-used key was
    taken from instead of letting it disappear.
    """
    ref = (binds.get(str(manga)) or {}).get(str(key or "").strip())
    return (str(ref[0]), str(ref[1])) if ref else ("", "")


def keybinds_of(binds, manga):
    """Every binding of one manga as sorted ``(key, character, preset)``."""
    per = binds.get(str(manga)) or {}
    return sorted(((k, str(r[0]), str(r[1])) for k, r in per.items()),
                  key=lambda e: e[0].lower())


# ---------------------------------------------------------------------------
# BubblR tab helpers (pure, Qt-free)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Editing a parsed script
#
# The script is held as three parallel things - the units, the page label of
# each unit, and a set of indices that are done - plus the index of the line
# being worked on. Every edit below keeps all four in step, because each of
# them is an index into the same list and an edit that forgets one of them
# moves somebody's progress onto a different line.
# ---------------------------------------------------------------------------


def rebuild_pages(pair_pages):
    """[(label, first unit index)] from the per-unit page labels.

    The same shape `pair_lines_paged` returns, so the page jump and the
    batch's "this page only" work off an edited script exactly as off a
    freshly parsed one.
    """
    out = []
    last = _NO_LABEL
    for i, label in enumerate(pair_pages or []):
        if label != last:
            out.append((label, i))
            last = label
    return out


_NO_LABEL = object()


def shift_marks(done, index, row, delta):
    """Move the done-marks and the current line after a unit was added or
    removed at `row`. `delta` is +1 for an insert, -1 for a delete."""
    out = set()
    for d in (done or ()):
        if d == row and delta < 0:
            continue                      # the deleted line's own mark goes
        out.add(d + delta if d > row else d)
    if index > row:
        index += delta
    return out, max(0, index)


def delete_unit(pairs, pair_pages, done, index, row):
    """Drop unit `row`. Returns (pairs, pair_pages, done, index)."""
    if not (0 <= row < len(pairs)):
        return pairs, pair_pages, set(done or ()), index
    pairs = list(pairs[:row]) + list(pairs[row + 1:])
    pair_pages = list(pair_pages[:row]) + list(pair_pages[row + 1:])
    done, index = shift_marks(done, index, row, -1)
    return pairs, pair_pages, done, min(index, max(0, len(pairs) - 1))


def insert_unit(pairs, pair_pages, done, index, row, unit):
    """Put `unit` (a (ja, en) tuple) in at `row`, on the page of the unit
    that was there - a line written into a page belongs to that page."""
    row = max(0, min(int(row), len(pairs)))
    label = ""
    if pair_pages:
        label = pair_pages[row] if row < len(pair_pages) else pair_pages[-1]
    pairs = list(pairs[:row]) + [tuple(unit)] + list(pairs[row:])
    pair_pages = list(pair_pages[:row]) + [label] + list(pair_pages[row:])
    done, index = shift_marks(done, index, row - 1, 1)
    return pairs, pair_pages, done, index


def move_unit(pairs, pair_pages, done, index, row, delta):
    """Move unit `row` one place up (-1) or down (+1).

    The unit takes its done-mark with it and stays on its own page: moving a
    line is reordering a page's dialogue, not moving it to the next page.
    """
    other = row + (1 if delta > 0 else -1)
    if not (0 <= row < len(pairs)) or not (0 <= other < len(pairs)):
        return pairs, pair_pages, set(done or ()), index
    pairs = list(pairs)
    pair_pages = list(pair_pages)
    pairs[row], pairs[other] = pairs[other], pairs[row]
    done = set(done or ())
    here, there = row in done, other in done
    done.discard(row)
    done.discard(other)
    if here:
        done.add(other)
    if there:
        done.add(row)
    if index == row:
        index = other
    elif index == other:
        index = row
    return pairs, pair_pages, done, index


def next_page_label(pair_pages, row):
    """The label a page break made by hand at `row` should carry.

    One past the page before it, when that reads as a number - which is what
    somebody inserting a missing break means. If that number is already used
    further down (the script had the break, just not here), a letter is added
    rather than renumbering pages the script itself named: "3" -> "3a".
    """
    before = ""
    for i in range(min(row, len(pair_pages)) - 1, -1, -1):
        if pair_pages[i] not in ("", None):
            before = str(pair_pages[i])
            break
    used = set(str(p) for p in (pair_pages or []) if p not in ("", None))
    head = before.split("-")[-1].strip()
    if head.isdigit():
        guess = str(int(head) + 1)
        if guess not in used:
            return guess
    if not before:
        return "1" if "1" not in used else "1a"
    for suffix in "abcdefghijklmnopqrstuvwxyz":
        if before + suffix not in used:
            return before + suffix
    return before


def set_page_break(pair_pages, row, label=None):
    """Start a new page at `row`: it and everything up to the next break get
    `label`. Returns the new per-unit label list."""
    pair_pages = list(pair_pages or [])
    if not (0 < row < len(pair_pages)):
        return pair_pages                 # no page starts before the first unit
    if label is None:
        label = next_page_label(pair_pages, row)
    old = pair_pages[row]
    for i in range(row, len(pair_pages)):
        if pair_pages[i] != old:
            break
        pair_pages[i] = label
    return pair_pages


def clear_page_break(pair_pages, row):
    """Undo a break at `row`: the page is folded into the one before it."""
    pair_pages = list(pair_pages or [])
    if not (0 < row < len(pair_pages)) or pair_pages[row] == pair_pages[row - 1]:
        return pair_pages
    old, before = pair_pages[row], pair_pages[row - 1]
    for i in range(row, len(pair_pages)):
        if pair_pages[i] != old:
            break
        pair_pages[i] = before
    return pair_pages


def page_starts(pair_pages):
    """The unit indices a page begins at - what the UI marks in the list."""
    return [i for (_label, i) in rebuild_pages(pair_pages)]


def rows_for_page(pair_pages, label):
    """Absolute script-table row indices of the units on page `label`.

    `pair_pages` is the per-unit page-label list from pair_lines_paged().
    label=None means "no page filter" (scripts without Page markers) and
    returns every row. Used by the BubblR tab to translate its per-page
    unit indices into script-table rows (done-marking, layer numbering).
    """
    if label is None:
        return list(range(len(pair_pages)))
    return [i for i, p in enumerate(pair_pages) if p == label]


def style_insert_kwargs(style):
    """Map a style snapshot (the ``_collect_preset()`` dict: settings keys +
    ``font``, colors as hex strings) to ``insert_text_layer`` keyword
    values. Colors stay hex strings here so the function is Qt-free and
    testable; the docker converts them to QColor at insert time.

    Missing keys fall back to the same defaults the UI starts with, so old
    presets (which only store a subset) work unchanged.
    """
    style = style if isinstance(style, dict) else {}
    auto = bool(style.get("auto", True))
    size = int(style.get("size", 60))
    return {
        "font_family": style.get("font", "") or "",
        "font_px": size,
        "color": style.get("color", "#000000"),
        "auto_fit": auto,
        "max_px": size,
        "padding_frac": int(style.get("pad", 10)) / 100.0,
        "line_spacing": int(style.get("spacing", 100)) / 100.0,
        "outline": bool(style.get("outline", False)),
        "outline_color": style.get("outline_color", "#ffffff"),
        "outline_px": float(style.get("outline_w", 0)),
        "bold": bool(style.get("bold", False)),
        "italic": bool(style.get("italic", False)),
        "underline": bool(style.get("underline", False)),
        "align": style.get("align") or "center",
        "case": style.get("case") or "none",
        "tidy": bool(style.get("tidy", False)),
        "shape": "ellipse" if (auto and style.get("round")) else "rect",
        "shadow": bool(style.get("shadow", False)),
        "shadow_color": style.get("shadow_color", "#000000"),
        "shadow_dx": float(style.get("shadow_x", 0)),
        "shadow_dy": float(style.get("shadow_y", 0)),
        "valign": style.get("valign") or "middle",
        "hyphenate": bool(style.get("hyphenate", False)),
        "hyph_lang": style.get("hyph_lang", "auto"),
    }
