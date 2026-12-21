# -*- coding: utf-8 -*-
"""How many outlines a text has, and in what order they are drawn.

There were exactly two, called `outline` and `outline2`, carried through
every insert path as four separate arguments. Two is a number somebody
picked, not a number the problem has: a heavy manga SFX wants three or
four rings, a caption wants none, and the code had no way to say either.

So the shape of the thing is a **list**, innermost first - the ring that
touches the letters is `[0]` - and the two old fields are its first two
entries. Nothing is drawn here; this is only the arithmetic, which is
what makes it testable without Qt or Krita.

Why the drawing order is not the list order: each ring is a copy of the
whole text stroked at its own width, laid on top of the one before. The
widest therefore has to go down first, or it buries the ones inside it.
"""

#: More than this and the fun stops: every ring is another full copy of
#: the text in the SVG, and Krita has to lay out the glyphs again for
#: each one. Sixteen is already far past anything lettering needs - the
#: limit is there so a typo in a spin box cannot produce a file nobody
#: can open.
MAX_OUTLINES = 16

#: what a ring that was never given a width gets, in px
DEFAULT_PX = 4.0


def _px(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalise(items, max_n=MAX_OUTLINES):
    """Clean a list of rings into [(colour, px), ...], innermost first.

    Accepts tuples, lists or dicts (`{"color": ..., "px": ...}`), which
    is what a saved style, a preset and the UI each happen to hand over.
    Rings without a colour or without a positive width are dropped: a
    ring 0 px wide is not a thin ring, it is no ring, and keeping it
    would make "how many outlines do I have" a different number from
    "how many can I see".
    """
    out = []
    for it in (items or []):
        if isinstance(it, dict):
            col, px = it.get("color"), _px(it.get("px"))
        elif isinstance(it, (list, tuple)) and len(it) >= 2:
            col, px = it[0], _px(it[1])
        else:
            continue
        # the colour is passed through as it came: the vector path
        # speaks in hex strings and the raster one in QColor, and a core
        # that insisted on either would have to know about Qt
        if col is None or col == "" or px <= 0:
            continue
        out.append((col, px))
        if len(out) >= max_n:
            break
    return out


def from_legacy(color1, px1, color2=None, px2=0.0):
    """The two fields every saved style still has, as a list."""
    return normalise([(color1, _px(px1)), (color2, _px(px2))])


def to_legacy(items):
    """(colour1, px1, colour2, px2) - what the old fields want.

    A style with four rings saved into a version that knows two keeps
    the two innermost, which is the pair that carries the look. The
    rest is lost, and that is better than the file refusing to load.
    """
    rings = normalise(items)
    c1, p1 = rings[0] if rings else (None, 0.0)
    c2, p2 = rings[1] if len(rings) > 1 else (None, 0.0)
    return c1, p1, c2, p2


def draw_order(items):
    """The rings widest first, which is the order they go down in.

    Stable, so two rings of the same width keep the order they were
    given - there is no right answer there and surprising somebody is
    worse than either choice.
    """
    rings = normalise(items)
    return sorted(rings, key=lambda cp: -cp[1])


def widest(items):
    """The widest ring's width, or 0.0 - what a shadow has to match to
    keep the whole silhouette, and how far a raster render must grow."""
    rings = normalise(items)
    return max([px for _c, px in rings] or [0.0])


def with_added(items, color, px=DEFAULT_PX, max_n=MAX_OUTLINES):
    """One more ring on the outside, unless the list is already full."""
    rings = normalise(items, max_n)
    if len(rings) >= max_n:
        return rings
    return rings + [(color, _px(px, DEFAULT_PX))]


def with_removed(items, index):
    """Without the ring at `index` (out of range changes nothing)."""
    rings = normalise(items)
    if not (0 <= index < len(rings)):
        return rings
    return rings[:index] + rings[index + 1:]


def with_changed(items, index, color=None, px=None):
    """One ring given a new colour, a new width, or both."""
    rings = normalise(items)
    if not (0 <= index < len(rings)):
        return rings
    old_c, old_px = rings[index]
    rings[index] = (color if color is not None else old_c,
                    _px(px, old_px) if px is not None else old_px)
    return normalise(rings)


def luminance(rgb):
    """Relative brightness of an (r, g, b) triple, 0.0 black to 1.0 white."""
    if not rgb:
        return 0.0
    r, g, b = (float(c) for c in rgb[:3])
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


def wants_dark_backdrop(fill_rgb, ring_rgbs=(), light_at=0.62):
    """Should a preview put light text on a DARK check?

    What meets the backdrop is the outermost ring when the text is outlined,
    and the fill when it is not: white text inside a black outline reads
    perfectly well on a light check, and putting it on a dark one would be
    the same mistake in the other direction.
    """
    seen = list(ring_rgbs or ())
    edge = seen[-1] if seen else fill_rgb
    return luminance(edge) >= light_at
