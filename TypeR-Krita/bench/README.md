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

## The third question: does the real shape fix the size?

`bubble_extract.py` now also writes the balloon's **silhouette** - the
flooded shape sampled into width fractions the way `_sel_shape` samples
a selection - so the measurement can be run on what the plugin actually
has rather than on an ideal. `shape_bench.py` is that measurement.

246 finished bubbles, chapters 87/89/90/96, dialogue fonts only. The
number is the letterer's own size divided by TypeR's, so 1.00 means the
same size and below 1.00 means TypeR's is too big.

| what the text is fitted to | median | within ±15 % |
|---|---|---|
| the bounding box (a loose marquee) | 0.62 | 13 % |
| **the true largest rectangle inside the balloon** | **1.00** | 48 % |
| `inner_rect` from the sampled silhouette | 0.89 | 39 % |
| ...and the lines wrapped to the silhouette too | 0.76 | 31 % |

Three things come out of it.

**The silhouette is most of the win.** 0.62 → 0.89 is what a magic wand
buys over a rectangle dragged round the balloon, and it needs no setting.

**The last 11 % is not a sampling problem.** `inner_rect` claims 7 % more
width and 9 % more height than the true largest rectangle, and sampling
the shape four times as finely barely moves it (80 rows: 1.06/1.06,
size 0.91). The band search is simply generous. Padding is the lever
that is already there: at **20-22 %** instead of the current 12 % the
median lands on 1.00.

**Wrapping to the silhouette makes the size worse, not better** (0.76).
A letterer does not fill a balloon to its rim; letting the lines use the
full width at mid-height fits more text per line and so a bigger font.
The shape is right for *how the text is wrapped* and wrong for *how big
it is*: the two want different boxes.

The spread does not move. 39-40 % within ±15 % at every padding value
tried - the same wall the first measurement hit. What is left is the
letterer's own judgement, not a model that can be sharpened.

### The margin a letterer leaves

A beginners' guide gives 30 px left/right and 60 px top/bottom in a
round balloon (10/30 in a rectangular one). Measured on these pages,
inside the balloon's bounding box, on a 1920 px page:

| | left/right | top/bottom |
|---|---|---|
| round (n=222) | 77 px = 4.0 % of page width | 145 px = 7.5 % |
| rect (n=24) | 24 px = 1.2 % | 112 px = 5.9 % |

The guide's ratio is 1:2 and the measured one is 1:1.9 - the same rule,
on a page of a different size. **TypeR cannot express it**: `fit_text`
takes one `pad_frac` and applies it to both axes
(`usable_w = box_w * (1 - pad)`, same for the height). An anisotropic
padding - sides half of top and bottom - is what both the convention and
these pages are asking for.

### What was changed, and what it did to the numbers

The 11 % gap was not the letterer's judgement after all - it was the
estimate. Two causes, found by trying each on its own:

**A band was worth its centre row.** Where a balloon narrows fast, the
middle of a band is wider than its narrowest row. Taking the band's
minimum fixes the height (1.09 → 1.02) and nothing else.

**A width does not say where it is.** The profile was widths, and a
rectangle needs the same x in *every* row it spans: two rows equally
wide but offset share less than either. Reading per-band **x-spans** and
intersecting them over the run is the whole fix.

| room claimed vs the true rectangle | width | height | size |
|---|---|---|---|
| centre row, widths (was) | 1.07 | 1.09 | 0.89 |
| band minimum, widths | 1.07 | 1.02 | 0.92 |
| **band minimum, x-spans (now)** | **1.00** | **0.98** | **1.02** |

`inner_rect` takes `spans=` and `_sel_shape` reports them. 45 % of
bubbles within ±15 %, against 39 % before - and the padding did not have
to be touched for it.

### Padding, swept on both axes

With the room measured honestly, the two axes were swept against each
other. 12 % both ways (the old single number) gives median 1.03 and
45 %. The measured pair:

| sides | top/bottom | median | within ±15 % |
|---|---|---|---|
| 4 % | 16 % | 0.97 | 50 % |
| **4 %** | **24 %** | **1.00** | **49 %** |
| 4 % | 32 % | 1.03 | 51 % |
| 12 % | 12 % | 1.03 | 45 % |

`PAD_SIDE_DEFAULT = 4`, `PAD_UPDOWN_DEFAULT = 24`: the median lands
exactly on the letterer's own and the hit rate beats what the *true*
rectangle managed with one isotropic number (48 %). A style saved before
the split only has one number, and `_apply_settings` puts it into both,
so an old preset keeps doing what it did.

### Two things the first measurement missed

**The profile and the spans are not the same number.** Making
`_sel_shape` report the band intersection as its profile broke the
wrapping: the intersection is narrower than any row in the band, by a
lot where a balloon curves. On a real balloon the middle went 1.00 →
0.92 and the ends 0.36/0.32 → 0.16/0.11, so the text was squeezed into
a narrow column. *How wide is the balloon on this line* decides the
wrap and is the row's own width; *what width does a rectangle get
across these rows* decides the size and is the intersection. Only
`inner_rect` wants the second.

**The mode matters more than anything measured so far.** The bench used
`fit_text`; the batch uses `shape_candidates`, and that takes a mode:

| mode | median | within ±15 % |
|---|---|---|
| `round` | 1.03 | 45 % |
| `rect` | 2.00 | 10 % |
| `outline` | 2.00 | 10 % |

Single balloons: 256×412, letterer 36 px — round gives 31, rect gives
**9**. 408×796, letterer 55 — round 30, rect **13**. A round selection
fitted as a rectangle comes out about a third of the size. `_fit_params`
only chose the round fit when the *Auto shape* button happened to be
on, so a run's sizes depended on a button. It now takes
`force_shape=True` from a batch, where the mark always carries a shape.

### What the letterer's own line breaking looks like

Worth recording, because it looked like a defect and is not: in 243
multi-line blocks, **38 % hyphenate** at least one line, the median line
is **6 characters** long and the median balloon holds **4 lines**.
"SAKAMO- / TO-KUN AND / THE REST / SEEM TO BE / IN A DIF- / FERENT /
CLASS" is this project's house style, not something to be fitted away.

### A correction, and what the answer key really says

Two tables above were wrong and are kept only as a warning. The bench's
own measurer answered **0.0** for a run list - the shape of a line that
`shape_candidates` hands it - so every candidate's block width came out
zero, `score_arrangement` returned `-inf` for all of them, and the
"ranking" was whatever order the generator produced. Three sweeps
(`max_chars`, the line-count cap and spread, the hyphen charge) each
changed **nothing**, to two decimals, which is what finally gave it
away: a measurement that does not move when you move its input is not
measuring.

A measurer has to take a Word, a plain run list **or** a string. With
that fixed:

| mode | their shape is the top card | ...somewhere in the ten |
|---|---|---|
| balanced, no hyphens | **38 %** | **89 %** |
| balanced, hyphens | 36 % | 74 % |
| tall / wide | 37 / 38 % | 87-89 % |
| round | 31-34 % | 65 % |

And the size: **1.02-1.03 in every mode**, 45 % within ±15 %. The mode
does not change the size at all.

So the earlier conclusion - "a round selection fitted as a rectangle
comes out a third of the size, so a batch must force the round fit" -
was an artefact end to end. The forcing was withdrawn: round is in fact
the **worst** mode for the arrangement.

What stands: the recommended card is the letterer's own about a third
of the time, their shape is in the ten about 80 %, and when it is in the
ten but not first the card that won has **0.9 lines fewer** than theirs.
That last number is the one worth chasing.

### Taking the 0.9 lines out

With a measurer that works, the knobs respond, and two of them carry
the bias. A third, `_LINE_TARGET_WEIGHT`, does nothing at all and never
could: the code computes `target_pen = charge / _LINE_TARGET_WEIGHT`
and then subtracts `_LINE_TARGET_WEIGHT * target_pen`. They cancel.

| | was | is | why |
|---|---|---|---|
| `_LINE_PEN_MAX` | 0.55 | **0.9** | the ceiling on the line-count charge; 0.55 let every other term outvote the one term that was demonstrably right |
| `_SENSE_LEAN` | 0.5 | **0.75** | the peak the earlier measurement found and declined to take, for fear of circularity its box could not rule out |

What it did, on two benchmarks that disagree about almost everything
else:

| | before | after |
|---|---|---|
| 246 balloons, `balanced`: line bias | **−0.9** | **+0.1** |
| 246 balloons, `round`: line bias | −0.9 | −0.5 |
| 246 balloons, top card is theirs (`round`) | 31 % | **44 %** |
| 1182 blocks, top card is theirs | 45.7 % | **48.4 %** |
| 1182 blocks, in the top three | 86.0 % | **89.5 %** |

`_SENSE_LEAN = 0.75` was the value the 1238-block measurement found as
its peak and did not take, because its box was built from the
letterer's own block and could therefore flatter counts near theirs.
The balloon benchmark has no such box - it floods the real balloon -
and it agrees. Two measurements with different circularities pointing
at the same number is as close to settled as this gets.

### One guard was guarding the wrong thing

Raising the lean broke a test: *the top shape avoids a single-word
widow last line*. A widow is a flaw in prose typography. It is not one
here: of 1445 finished multi-line blocks in this project, **1151 (80 %)
end on a single word** - "LET'S / KEEP IT / UP THIS / YEAR / TOO". The
guard forbade what the letterer does four times out of five, so it was
replaced by one that checks what is actually wrong: a last line that is
a scrap rather than a word.

The other guard it threatened - 'tall' must not recommend an
over-hyphenated block - is real, and `_LINE_PEN_MAX = 0.9` is the
largest ceiling that leaves it standing. That is why it is 0.9 and not
the 1.2 the balloon benchmark alone preferred.
