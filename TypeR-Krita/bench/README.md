# Judging the shaper against finished pages

The shaper's score is a dozen weighted judgements, and until now the only
way to know whether a change to them helped was to look at a few bubbles
and form an opinion. Finished chapters are better than an opinion: they
are what a letterer actually chose.

Two scripts, both read-only. Neither touches the chapters.

```bash
# 1. pull the lettering out of the .kra pages
python bench/ts_extract.py blocks.json "…/Ch. 95/TS" "…/Ch. 94/TS" …

# 2. ask where the letterer's own line breaking comes out in the ranking
python bench/ts_bench.py blocks.json
```

`ts_extract` reads each page's zip: a TypeR text layer is a `shapelayer`
whose `content.svg` holds one `<text>` with a `<tspan>` per line and the
family and pixel size in its style. That is everything the shaper is
judged on - the words, how they were broken, the font, and the size a
person settled on - plus the gap between the tspans, which gives the
line height that was really used.

`ts_bench` gives the shaper the same words at the same size and asks
where the person's own arrangement lands in the ranking.

## What it can and cannot say

**The bubble is not in the .kra.** Only the block is, so the box has to
be the block with the padding added back. The person's shape therefore
starts with the box's own proportions, which flatters it.

So a pass proves little. **A miss proves a lot**: among arrangements of
the same words at the same size, in a box the person's own block fits,
the scorer preferred something else. Read the misses, not the
percentage.

The percentage is still the right thing to watch *across a change*,
because the flattery is the same on both sides of it.

## What it measured

1238 dialogue blocks (two lines or more, three words or more) from
**eleven** chapters of *Houkago no Idol ni wa Himitsu ga aru* (85-95),
2367 text layers in all.

Eighteen chapters were read; seven of them gave nothing. Before TypeR
named its layers they are Krita's own `Vector Layer 1`, and the
extractor only takes layers whose name says TypeR. Those chapters are
reachable with `ANY=1`, at the risk of picking up lettering that was
not done with the plugin - see the held-out set below, which is exactly
that.

| | first | top three | offered at all |
|---|---|---|---|
| before | 36.1 % | 81.3 % | 97.3 % |
| the starved-bubble fix | 37.9 % | 83.8 % | 97.6 % |
| with `_SENSE_LEAN` | **45.9 %** | **86.6 %** | **97.6 %** |

Two things came out of it that no amount of looking at bubbles would
have.

**The first attempt at the starved-bubble fix was worse than doing
nothing** - 79.4 % on the top three against 81.0 % - because it
softened the line-count charge from zero and so weakened it for the
candidates near the ideal, which is nearly all of them. That is how the
knee came to be shaped the way it is.

**The shaper wanted one line too few.** Of the blocks where the
letterer's own shape missed the top three, 86 % were a disagreement
about the *number* of lines, and in 134 of those the shaper's pick had
exactly one line fewer. A half-line lean towards more, shorter lines
(`_SENSE_LEAN`) is worth eight points of exact agreement.

That second number deserves its caveat: a box built from the letterer's
own block is as tall as their line count, so the measurement flatters
counts near theirs. What says the lean is real anyway is the shape of
the sweep - it peaks at +0.75 and collapses by +1.5. A purely circular
measurement would just keep climbing.

## The held-out set

Chapters 78-84 are lettered from before TypeR named its layers, so they
were invisible to the extractor while `_SENSE_LEAN` was being chosen.
They are a clean out-of-sample test - 859 blocks that had no say in the
number:

| | first | top three |
|---|---|---|
| without the lean | 34.6 % | 74.2 % |
| with it | **40.2 %** | **77.1 %** |

The gain survives on pages that played no part in producing it, which
is the strongest thing that can be said for a constant like this.

Their absolute agreement is lower (40 % against 46 %) and the shaper
fails to offer the letterer's shape at all 11.4 % of the time against
2.4 %. These are older chapters, in places lettered by somebody else -
so they are the right thing to validate against and the wrong thing to
tune on.

## The second question: how big?

The same pages answer "what size would a letterer have chosen", and that
one needs the bubble as well as the lettering - the room a person was
looking at when they picked a size.

```bash
# 1. the lettering, as above (ts_extract now records each page's path)
python bench/ts_extract.py blocks.json "…/Ch. 90/TS" …

# 2. which folder in each chapter really holds the CLEANED pages
python bench/find_clean.py blocks.json cleanfolders.json

# 3. the bubble each block went into
python bench/bubble_extract.py blocks.json cleanfolders.json bubbles.json

# 4. what a fit would have chosen, against what the person chose
python bench/size_bench.py bubbles.json
```

**The folder names cannot be trusted.** `clean`, `CLRD`, `CLEAN`,
`Cleaned` hold different things in different chapters: in some the raw
with its Japanese still in it, in others the finished page with the
English. `find_clean.py` asks the pages instead - wherever the English
ended up, the raw has Japanese there and the finished page has English,
so the folder with the least ink inside the lettering's own boxes is
the cleaned one. Of the chapters whose layers TypeR named (85 and up),
four came back genuinely clean: 87, 89, 90 and 96.

The `.kra`'s own `mergedimage.png` is not a substitute. These pages are
raws with text layers over them, so the bubbles in it are full of
Japanese.

**What it found**, over 240 blocks of two words or more:

| the box the text is fitted to | person's size / fitted size |
|---|---|
| the bubble's bounding box, as a rectangle | 0.62 |
| the bubble's bounding box, as an ellipse | 0.67 |
| **the largest rectangle inside the bubble** | **1.00** |

Fit to the bounding box and the answer is half again too big. Fit to the
largest rectangle that fits inside the balloon and it is the size the
letterer chose - the median ratio is 1.00, and it stays 1.00 for one
word (n=68), for four to seven (n=102) and for eight to fifteen (n=60).

Padding, the shape passed to the fitter and keeping the person's own
line count all move the median around but none of them tightens the
spread: it sits at about half the blocks within 15 % whatever is done,
which says the rest is the person, not the model. Agreement does climb
with how much text there is - 68 % within 15 % at eight words or more,
against 30 % for a single word, where the size is a free choice.

That is where `L.inner_rect` and TextShapR's **Auto size** come from.

### What this one cannot say

The bubbles are found by flooding the white a block sits in, on a page
that was cleaned by hand. Two bubbles that touch come back as one, a
balloon whose outline has a gap floods out onto the page (about a fifth
of them, dropped), and the measurement is on a quarter-scale grid. The
ranking of the three boxes is far too wide a gap to be an artefact of
that; the 1.00 is not worth more than two decimal places.
