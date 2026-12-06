"""Script comments — one model, several sources.

A translation script carries notes: "this is a pun", "check page 12", "not
sure about this line". Those live as comments in the document, and the
typesetter needs them *next to the line they belong to* — not in a separate
window they have to keep cross-referencing.

Where a comment comes from should not matter to the rest of TypeR, so both
sources normalise into the same `Comment`:

* **.docx** — `word/comments.xml` holds the text, and `document.xml` marks the
  anchored span with `commentRangeStart`/`commentRangeEnd`, which gives exact
  paragraph indices. Google Docs exports keep their comments, so this already
  works for scripts exported from Drive.
* **Google Docs API** — the Drive comments endpoint has no usable paragraph
  index (its `anchor` is opaque), but it does return `quotedFileContent`: the
  text the comment is attached to. Matching that against the script lines
  gives the same anchoring. See gdocs.py.

A comment is about the lines it marks - one or several - and it shows from
the first of them to the last, gaps included: whatever a quote skips over
in between (a page marker, a blank paragraph) is inside what the reader
marked, not outside it. `scope` only names which of the two a note is, for
the line it is labelled with.
"""

import re
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

SCOPE_LINE = "line"
SCOPE_PAGE = "page"


class Comment(object):
    """One note from the script, already tied to the lines it marks.

    `lines` are indices into the script's paragraph list. `scope` is derived,
    not stored by the author: a note that marks one line is about that line;
    one that spans several is about the page.
    """

    __slots__ = ("id", "author", "date", "text", "resolved", "replies",
                 "quoted", "lines")

    def __init__(self, id="", author="", date="", text="", resolved=False,
                 replies=None, quoted="", lines=None):
        self.id = id
        self.author = author
        self.date = date
        self.text = text
        self.resolved = resolved
        self.replies = list(replies or ())
        self.quoted = quoted
        self.lines = sorted(set(lines or ()))

    @property
    def scope(self):
        return SCOPE_LINE if len(self.lines) <= 1 else SCOPE_PAGE

    def __repr__(self):
        return "<Comment %s %s lines=%s %r>" % (
            self.id, self.scope, self.lines, self.text[:30])


def _runs(indices):
    """`indices` split into runs of consecutive numbers."""
    out = []
    for i in sorted(set(indices)):
        if out and i == out[-1][-1] + 1:
            out[-1].append(i)
        else:
            out.append([i])
    return out


#: how many lines a quote may skip over and still be one anchor. A quote
#: does skip: a page marker or a blank paragraph between two of its lines
#: is not part of any unit, so it matches nothing.
MAX_GAP = 2

#: how many lines a note with gaps in it may claim before it stops being
#: believable. A solid run is never capped - a note can be anchored to a
#: whole page of dialogue - but a scatter this wide is a common phrase.
MAX_SCATTER = 6


def _plausible(hits):
    """The hits that can be one anchor; the rest is a phrase turning up twice.

    A quote marks a stretch of the script, so its lines are neighbours or
    nearly so. Anything spread thinner is the matcher finding the same
    words somewhere else - and since a note shows from its first line to
    its last, keeping those would stretch it over everything in between.

    So: a few missing lines inside the stretch are fine, more than that
    and only the longest run of neighbours survives (a tie goes to the
    first, which is where the quote was read). What is left still has to
    be believable - a solid run of any length is, because a note can be
    anchored to a whole page of dialogue, but a wide scatter is not, and
    a quote that could be anywhere is better anchored nowhere. "Huh?" in
    a script full of "Huh?" has no one line to point at.
    """
    hits = sorted(set(hits))
    if len(hits) < 2:
        return hits
    span = hits[-1] - hits[0] + 1
    if span - len(hits) > MAX_GAP:
        hits = max(_runs(hits), key=len)
        span = hits[-1] - hits[0] + 1
    if span == len(hits) or len(hits) <= MAX_SCATTER:
        return hits
    return []


def _para_text(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


# Google's .docx export glues a comment's reactions onto the end of its text,
# so "nah use it" arrives as "nah use it1 total reactionguilhbr reacted with 👍
# at 2025-09-28 09:12 AM". Cut it back to what the person actually wrote.
# No \b after "reaction": the export runs it straight into the next word
# ("…reactionguilhbr reacted with…"), so there is no word boundary to match.
_REACTIONS = re.compile(r"\d+\s*total\s*reactions?.*$", re.S | re.I)


def _clean(text):
    text = _REACTIONS.sub("", text or "")
    return text.replace("\xa0", " ").strip()


def from_docx(path):
    """Read the comments of a .docx, anchored to paragraph indices.

    Returns [] for a document without comments — that is the normal case, not
    an error.
    """
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return []
    try:
        names = z.namelist()
        if "word/comments.xml" not in names:
            return []

        meta = {}
        croot = ET.fromstring(z.read("word/comments.xml"))
        for cm in croot.iter(W + "comment"):
            cid = cm.get(W + "id")
            meta[cid] = {
                "author": cm.get(W + "author") or "",
                "date": (cm.get(W + "date") or "")[:10],
                "text": _clean("".join(t.text or "" for t in cm.iter(W + "t"))),
            }

        # walk the body once, remembering which paragraphs each id spans
        droot = ET.fromstring(z.read("word/document.xml"))
        body = droot.find(W + "body")
        spans = {}
        quoted = {}
        open_ids = set()
        for idx, p in enumerate(body.iter(W + "p")):
            starts = {s.get(W + "id") for s in p.iter(W + "commentRangeStart")}
            ends = {s.get(W + "id") for s in p.iter(W + "commentRangeEnd")}
            open_ids |= starts
            # a paragraph counts for every range that is open across it
            for cid in open_ids:
                spans.setdefault(cid, set()).add(idx)
                quoted.setdefault(cid, []).append(_para_text(p))
            open_ids -= ends

        out = []
        for cid, m in meta.items():
            out.append(Comment(
                id=cid, author=m["author"], date=m["date"], text=m["text"],
                quoted=" / ".join(t for t in quoted.get(cid, []) if t)[:200],
                lines=spans.get(cid, ()),
            ))
        out.sort(key=lambda c: (c.lines[0] if c.lines else 1 << 30, c.id))
        return out
    except Exception:
        # a malformed script must never stop the user from typesetting
        return []
    finally:
        try:
            z.close()
        except Exception:
            pass


def _norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def attach_by_quote(comments, lines):
    """Anchor comments that only know their quoted text (the Google path).

    Drive returns `quotedFileContent` rather than a paragraph index, so the
    quote is matched against the script lines. Comments that already know
    their lines are left alone.
    """
    norm_lines = [_norm(l) for l in lines]
    for c in comments:
        if c.lines or not c.quoted:
            continue
        q = _norm(c.quoted)
        if not q:
            continue
        hits = [i for i, l in enumerate(norm_lines) if l and (l in q or q in l)]
        if not hits:
            # fall back to the longest quoted fragment that does match
            for frag in sorted(re.split(r"\s*/\s*|\n", c.quoted),
                               key=len, reverse=True):
                fq = _norm(frag)
                if len(fq) < 3:
                    continue
                hits = [i for i, l in enumerate(norm_lines) if l and fq in l]
                if hits:
                    break
        c.lines = sorted(set(hits))
    return comments


def anchor_to_units(comments, unit_texts):
    """Re-anchor comments from script lines onto TypeR's translation units.

    A comment knows the paragraphs it marks, but TypeR works in *units* (a
    JA/EN pair), and pairing drops the source line numbers — so the paragraph
    index cannot be carried across. The quoted text can: it is matched against
    the units, exactly like the Google path does with `quotedFileContent`.

    Comments whose quote matches nothing keep no anchor and simply never show,
    which is better than pinning them to the wrong line.
    """
    norm_units = [_norm(t) for t in unit_texts]
    for c in comments:
        c.lines = []
        if not c.quoted:
            continue
        frags = [f for f in re.split(r"\s*/\s*|\n", c.quoted) if _norm(f)]
        hits = set()
        for frag in frags:
            fq = _norm(frag)
            if len(fq) < 3:
                continue
            # A unit that IS the fragment is the anchor, and nothing else
            # needs looking at: a short line ("Huh?") is a substring of half
            # the script, and that is how one note ended up on many lines.
            same = [i for i, u in enumerate(norm_units) if u and u == fq]
            if same:
                hits.update(same)
                continue
            hits.update(_plausible(
                [i for i, u in enumerate(norm_units)
                 if u and (fq in u or u in fq)]))
        c.lines = _plausible(hits)
    return comments


def covers(comment, index):
    """Is `index` one of the lines this note marks?

    From the first marked line to the last. A note on three lines is
    about those three - it used to be treated as a note about the whole
    page, which put it over every other line on the page as well - and
    the gaps inside its own span belong to it, so stepping through does
    not make it blink.
    """
    return bool(comment.lines) and comment.lines[0] <= index <= comment.lines[-1]


def for_unit(comments, index, unit_pages=None):
    """What to show while the typesetter sits on unit `index`.

    `unit_pages` is TypeR's per-unit page label list; it is no longer
    needed to decide this and is kept only so the call sites read the
    same.
    """
    if index is None or index < 0:
        return []
    return [c for c in comments if covers(c, index)]


def for_line(comments, line_index):
    """Comments a given line should show."""
    return [c for c in comments if covers(c, line_index)]


def for_lines(comments, line_indices):
    """Every comment touching any of `line_indices` (i.e. the current page)."""
    want = set(line_indices or ())
    if not want:
        return []
    out = []
    for c in comments:
        if not c.lines:
            continue
        # a note spans its whole range, not just the marked ends
        touched = set(range(c.lines[0], c.lines[-1] + 1))
        if touched & want:
            out.append(c)
    return out


def has_any(comments, line_indices):
    """Whether a page has anything to say — drives auto-hiding the docker."""
    return bool(for_lines(comments, line_indices))
