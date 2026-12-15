# TypeR — what is where, and how to switch it off

A map of the plugin, so you can find a feature by name instead of reading 8,000
lines. Everything here is ours, so there is no "fork marker" to grep for — this
file is the index instead.

Line numbers drift; the names don't. Grep the name, not the number.

## The shape of it

| File | Lines | What it is |
|---|---:|---|
| `typer_kr.py` | ~13,200 | The docker: all six tabs, the insert path, the UI strings |
| `layout.py` | ~1,740 | The typesetting engine. **Qt-free, so it is unit-tested** |
| `bubbles.py` | ~1,400 | BubblR: bubble detection + batch pairing |
| `balloons.py` | ~290 | Balloon shape library. Qt-free, tested |
| `texttypes.py` | ~330 | The 21 manga text kinds + their fonts/styles |
| `langpair.py` | ~890 | Script parsing, JP↔EN pairing, presets |
| `comments.py` / `gdocs.py` / `gauth.py` | ~750 | Script comments from Word/Google Docs |
| `drivefs.py` | ~150 | The doc id behind a .gdoc Drive refuses to read. Qt-free, tested |
| `whatsnew.py` | ~120 | The changelog + which of it is new to you. Qt-free, tested |
| `pdftext.py` | ~565 | Reads a PDF script: text, rows, table columns. Qt-free, tested |
| `sfx/` | ~3,400 | The SFX tab (MangaSFX, vendored as a sub-package) |
| `sfx/modes.py` | ~230 | The five SFX strategies + kana→romaji. Qt-free, tested |
| `sfx/rule_search.py` | ~110 | SFX keyword matching + rule search. Qt-free, tested |

**Run the tests:** `python test_typer_logic.py` in the parent folder. They cover
everything Qt-free and need neither Krita nor PyQt.

## Features

### Vertical text (tategaki)

Columns running top to bottom, right to left, for narrow bubbles and signs.

- Engine: `layout.py` → `vertical_measurer()`, `column_y_positions()`,
  `horizontal_start()`
- Emitted as SVG: `typer_kr.py` → `_text_element(vertical=True)` writes
  `writing-mode="vertical-rl" text-orientation="upright"`
- Insert path: `insert_text_layer(vertical=…)`
- Preview: `PreviewWidget._vertical_path()`, `_metrics()`, `_vem`
- UI: `vertical_chk` in the Style tab; setting key `"vertical"`

**To switch off:** hide `vertical_chk`. The engine is dormant unless it is
checked. TextShapR ignores it on purpose — its candidates are fitted
horizontally.

**⚠ Before touching the fitter:** a vertical run's length is `characters × font
size`, **not** the sum of glyph advances — "I" and "W" differ in width but stack
identically. Transposing the box without `vertical_measurer` measures the wrong
axis and quietly breaks wrap and auto-fit. That is what `vertical_measurer`'s
docstring is about.

### Balloon shape library

Eight shapes drawn straight into a detected bubble or the selection.

- Generator: `balloons.py` — `shape_points()`, `balloon_path()`, `tail_path()`,
  `balloon_svg()`; the shapes themselves are the `SHAPES` table
- UI: `typer_kr.py` → the "Balloon" panel (`balloon_combo`, `balloon_btn`,
  `on_insert_balloon`)

**To switch off:** drop the `_new_panel("balloon", "type")` block in `_build_ui`.
`balloons.py` has no other caller.

**To add a shape:** add one row to `SHAPES` (a radius-modulation function, a
sample count, smooth or not) plus `SHAPE_ORDER`, `SHAPE_FOR_TYPE` and a
`balloon_<id>` string. Nothing else knows about the list.

**⚠ Krita does not stack `addShapesFromSvg` shapes in document order.** You
cannot hide anything under anything by ordering the SVG — that is why the tail's
base follows the balloon's real outline instead of being a straight chord.

### SFX strategies

The five ways to handle a Japanese sound effect: ignore / romaji / note /
overlay / redraw.

- Core: `sfx/modes.py` — `STRATEGIES`, `to_romaji()`, `note_marker()`,
  `note_line()`
- UI: `sfx/sfx_docker.py` → `strategy_combo` at the top of the tab,
  `_on_strategy_changed()`, the note row, `_place_note_list()`
- Behaviour: `_insert_sfx()` branches on the strategy; `_effective_text()` is
  where romaji is derived

**To switch off:** drop the strategy row in `_build_ui` and make `_strategy()`
return `"redraw"` — that is the old behaviour exactly.

**Not ported to Photoshop.** `sfx-core/` and `photoshop-sfx-helper-cep/` do not
have this yet.

### SFX rule search

A search box above the rule list in "Font suggestions", so ~80 built-in rules
plus your own stay findable.

- Core: `sfx/rule_search.py` — `rule_matches_query()`, plus `normalize_sfx()`
  and `keyword_matches()` (they used to live in `sfx_docker.py`). **Qt-free,
  tested**
- UI: `sfx/sfx_docker.py` → `rule_search`, `_on_rule_search()`,
  `rule_count_lbl` / `_update_rule_count()`; `_rebuild_rules()` filters
- Searches keyword, font and group; several words are ANDed; `font:`, `group:`
  and `kw:` limit a word to one field; stretched spellings still hit
  (`BOOOOM!` → the *boom* rule); Esc clears the field

**It is a view filter only** — `_all_rules()`, the suggestions and everything
persisted ignore it. To switch off: drop the `rule_search` widget in
`_build_ui`; `_rule_query` then stays `""` and nothing is filtered.

### Text types

21 kinds of manga text (dialogue, whisper, shout, radio, …), each with font
candidates and a full style.

- `texttypes.py` → `TEXT_TYPES`, `resolve_font()`, `effective_font()`,
  `missing_font()`
- UI: the "Kind of text" picker in the Style tab; per-type font overrides in
  Setup (`TextTypeFontsDialog`, setting key `ttFonts`)

**To add a type:** one entry in `TEXT_TYPES` + a `tt_<id>` string. Fonts are
*named, not shipped* — `resolve_font()` picks the first installed candidate.

### Main characters

Per manga, a set of characters that head the dropdowns instead of sitting in
the middle of an alphabetical list.

- setting key `mainChars` → `{manga: [character, …]}`
- `langpair.py` → `sort_characters()`, `flatten_presets(chars, favorites)`
  (Qt-free, so the ordering is unit-tested without Krita)
- UI: right-click the character combo (`_char_context_menu`), or Setup →
  `MainCharsDialog`; both dropdowns get a ★ and a separator between the blocks

**View only.** No preset is moved, renamed or copied, item data stays the plain
character name, and deleting a character or manga drops its entry. Anything that
reads a combo must keep using `currentData()`, never `currentText()` — the text
now carries the star.

### Font bundles (favourites, presets, SFX presets)

Everything that can be exported and names a font ships the font files with it,
so the receiving machine has nothing left to install by hand:

- favourites → `fontfav_ui.py` `_export_favorites()` (`favourites.json` + `fonts/`)
- main presets → `typer_kr.py` `_export_presets_bundle()` (`presets.json` + `fonts/`),
  `.json` and `.xlsx` stay available in the format dialog
- SFX presets/rules → `sfx/sfx_docker.py` `_write_sfx_bundle()`
- import side installs per user, no admin: `fontfiles.install_fonts()`

**The lookup is name-table based, not registry based** (`fontfiles.py`). Windows
registers a font under the name its installer chose, one entry per file, which
missed every repacked family whose registered name differs from the family Krita
lists — and could never find a family's Bold/Italic files. `FontFileIndex` reads
name IDs 1/2/4/16 out of every installed font file (`.ttc`/`.otc` faces and all
languages included), matches wanted families through the `fontmatch` ladder plus
a prefix-trim fallback for variable-font instance names, and returns **all** files
of a family. `collect_font_files(families) -> ({family: [paths]}, missing)`.

Parsing ~9000 font files cold takes tens of seconds, so results are cached on
disk (`%LOCALAPPDATA%\TypeR-Krita\fontindex.json`, keyed by mtime+size); later
runs re-read only what changed. Bump `_CACHE_VERSION` when the parser's output
changes, or stale entries survive.

### TextShapR

The visual picker for line-break arrangements.

- `layout.py` → the candidate search; `typer_kr.py` → `TextShapRWidget`,
  `ShapeCard`, `insert_arrangement()`

**The ★ is score-based, not "biggest that fits".** `score_arrangement()`
(`layout.py`) ranks every candidate in every mode — including Round, which used
to sort by size first and so put a lower-scoring card in the ★ slot.
`_dedup_similar()` then collapses shapes with the same line count and relative
width profile so the grid shows distinct choices.

**Shape outweighs bulk, deliberately:** aspect 1.1 + balance 0.8 + step 0.6 +
break quality 0.5 = 3.0 against fill 1.15 + size 1.0 = 2.15. When size and fill
carried more (they used to), "biggest and fullest" won nearly every ranking and
the shape terms could only break ties.

Two things the earlier model got structurally wrong, both fixed:

- **Line count came from a constant** (`_LINE_TARGET = 4`, charged
  `abs(k-4) ** 1.5` uncapped). In a tall bubble that charge reached 2.8 points
  and made a 25 %-full block beat a 77 %-full one. It now comes from the
  geometry — `ideal_line_count()` solves `k = sqrt(total_w / (line_h * aspect))`,
  which is scale-free — clamped to the mode's band and capped at
  `_LINE_PEN_MAX`. The old `_TALL_WIDE_BIAS` (a linear reward for line count,
  which turned Tall mode into a ladder of one-word lines) is gone.
- **One profile for all modes.** `_PROFILES` now holds the line band, line
  target, reading measure and stub ratio per mode, as the Photoshop original's
  `PROFILE_PRESETS` does; this port had hard-coded that table's *balanced*
  column everywhere.

New terms: **rim clearance** (a block running edge to edge in either direction —
an area ratio cannot see it), **line-to-line step** (a tapering stack scores like
the triangle it is), **sentence breaks** (`a trap. Now` at a line end) and
**phrase integrity** (`No / way!` split when it would have fitted — charged only
when the split was avoidable, so a narrow bubble's forced one-word lines are not
punished).

**The bubble outline is sampled, not assumed.** `TextShapRWidget._sel_shape()`
returns the selection's silhouette as ~20 normalised row widths, passed down as
`shape_candidates(..., shape_rows=…)`. With it, fill is judged against the real
bubble area, rim clearance against the bubble's width at each line's own height,
and "even lines" means each line uses its share of the room it has — a lens in a
balloon, a rectangle in a caption box. The block's vertical band matters:
a short block sits in the balloon's widest part and is judged rectangular; only
a block spanning the bubble wants the lens. Absent (no selection, other callers)
everything behaves rectangularly, exactly as before.

**A starved set rescues itself.** When the best candidate fills less than
`_STARVED_FILL` of the bubble — one long unbreakable word — the width sweep is
retried with syllable breaks even if the user left hyphenation off; the hyphen
penalty keeps those out of the way whenever a clean shape exists.

`shapr_probe.py` (repo root) prints the ★ and the runners-up for a dozen real
bubble/script combinations with the score broken down per term — that is how the
above was diagnosed, and how to check a weight change.

The score also weighs **break quality** — a bonus for lines that end at clause
punctuation (`_CLAUSE_END`), a penalty for a line of only punctuation — a
**reading measure** (per mode) that penalises over-long lines even when they fit,
and a **no-stub-line** penalty for a short interior line.
`dehyphenate()` (the inverse of `hyphenate()`/`split_word()`)
rejoins a word the source split across a line ("embar- rassing" -> "embarrassing",
but "Spider- Man" -> "Spider-Man"), realigning the bold mask; pass
`shape_candidates(..., dehyphenate=True)` to run it before shaping. These three
were adapted from the Photoshop TypeR's TextShapeR scoring model.

**The pick survives a re-fit.** Changing size/spacing/mode re-runs the whole
candidate search, so the card list is rebuilt — but `refresh()` remembers the
chosen arrangement (`_cand_key()`, its lines as markup) and selects it again;
`_restore_index()` falls back to the same slot, and only to card 1 when the text
itself changed. A hand-edited arrangement (break editor) is kept in `_custom`,
re-fitted with `L.fit_fixed_lines()` and put back into its slot, marked ✎.

### Hyphenation

Splitting long words at real syllable points (bundled TeX patterns) so the text
can be set bigger in a narrow bubble.

- `layout.py` → `hyphenate()`, `split_word()`, `wrap_greedy()`
- UI: "Hyphenate long words" in the Style tab, the *Hyphenation* toggle in
  TextShapR; the preview mirrors it in `_wrap_words()`

Four rules make it usable in practice:

1. **Punctuation is not part of the word** (`_core_span()`). Without this,
   `EMBARRASSING!` was not a plain word and never hyphenated — the common case
   at the end of a line of dialogue.
2. **A hyphen the word already has IS the break** (`_INWORD_BREAK`). A compound
   is split on its own hyphens first and each part hyphenated separately, and
   the position after an existing hyphen is offered as a break in its own right;
   `split_word()` then adds no second hyphen. Feeding `Yagi-kun` to the syllable
   patterns whole gave `Yag-` / `i-kun` (the obvious break missed) and
   `well-known` gave `well--` / `known` (a break landing right after the hyphen).
   The de-hyphenator knows the same thing from the other side: a lowercase
   Japanese honorific keeps its hyphen (`_KEEP_HYPHEN_SUFFIX`), so `Yagi- kun`
   comes back as `Yagi-kun` and not `Yagikun`.
3. **One split per word** (`HYPH_MAX_WORD_SPLITS`) and **at most two hyphen
   lines in a row** (`HYPH_MAX_LADDER`). Otherwise a word ends up shredded
   (`EM- / BAR- / RASS- / ING!`); when a split is refused, the size search just
   settles one step smaller.
4. **A word too wide for the rest of the line is retried on its own line**, so
   it is split against the full width instead of overflowing unhyphenated.

### Balloon tools

Drawing the balloon itself (shape dropdown + tail + "Insert balloon"), not just
the text in it.

- `balloons.py` + the `_new_panel("balloon", "type")` block; `on_insert_balloon()`

**Off by default.** Setup > Experimental > "Enable balloon tools" (setting
`enableBalloon`, default `false`) hides the whole panel — most pages already
come with their balloons drawn. `_on_enable_balloon()` only hides the panel, so
its settings survive; because every layout move ends in `box.show()`,
`_sync_gated_panels()` re-applies the switch after each of them.

### BubblR (AI bubble detection)

- `bubbles.py`, `ai_backend.py`; UI in the BubblR tab

**The switch:** `BUBBLR_LOCKED` at the top of `typer_kr.py`. When locked, the
tab and its enable toggle are hidden, and so is the Batch tab's "Detect" button
— everything else on the Batch tab keeps working, because marking by hand never
needed the detector.

**It is locked unless a file named `bubblr_dev` sits in `typer_kr/`.** The
marker is gitignored, so the published source is locked *by default* and a dev
machine stays unlocked across updates (`xcopy`/`cp` add files, they never delete
the marker). This replaced a hand-edited `BUBBLR_LOCKED = False`, which every
sync to `Krita-TypeR` faithfully carried along — which is how the AI tab ended
up published for months. Delete the marker to see exactly what everyone else
sees.

### Batch placement — the Batch tab

Mark the bubbles, pair each with a script line, press one button, and the whole
page is typeset. The everyday loop (Type tab: select a bubble, Insert, next)
stays exactly as it was — this is the second route, for a page whose bubbles are
already marked.

**It has its own tab, on purpose.** Marking bubbles and filling them is not an
AI feature, so it must not require the BubblR tab: `enableBatch` is independent
of `enableBubblr`, the Batch tab carries its own marking tools and its own page
view, and detection appears there as one accelerator button. With BubblR
switched off entirely, nothing here is lost.

- Tab: `_build_batch_tab()`; panels `batch_mark`, `batch_overlay`,
  `bubblr_batch` (the pairing table + the run). Toggle: "Enable Batch tab" in
  Setup > Experimental
- Core (Qt-free, tested): `bubbles.py` → `regions_from_mask()`,
  `assign_units()`, `batch_pairs()`, plus the older `insert_gap()` /
  `remove_gap()` which finally have a caller
- Run: `on_bp_batch_start()` → `_bp_batch_tick()` → `_bp_batch_finish()`;
  `on_bp_batch_undo()` takes a run back
- Headless fitting: `TextShapRWidget.candidates_for()` and `_fit_params()`,
  split out of `refresh()` so the batch gets the same ★ pick the cards would
  show for a bubble that is not on screen

**⚠ Two views, one box list.** A Qt widget lives in one place at a time, so the
BubblR tab and the Batch tab each build their own `BubbleOverlay`
(`_new_bubble_overlay`, registered in `_bp_overlays`). They are *views*:
`_bp_boxes` stays the single owner, `_bp_refresh_overlay` and `_bp_set_page`
fan out to every view. Boxes belong to the page, not to a tab — two separate
lists would break "detect in BubblR, then fill in Batch" and leave the user
with two contradictory markings.

The same goes for the click modes. `_bp_mode_btns` maps a mode
(`order`/`sfx`/`shape`/`edit`) to *all* its buttons across the tabs;
`_bp_sync_mode_btns` keeps them showing the same state and `_bp_apply_mode`
holds the effect, so a mode cannot be on in one tab and off in the other while
both overlays share their boxes. Anything driving a mode goes through
`_on_bp_mode_toggle`, never through a single button.

**Marking the bubbles.** Detection fills the box list as before, but
"Add bubble from selection" now splits a selection into its **unconnected
parts**: hold Shift, drag the marquee over one balloon after another, and each
part becomes its own box (`_boxes_from_selection` → `regions_from_mask`). Krita
has exactly one selection, so without that split the bounding box would span the
whole page.

**Pairing.** "Assign lines" maps the lines 1:1 onto the boxes in reading order.
SFX boxes are passed over *without consuming a line*, so one sound effect in the
middle does not shift every following bubble by one. The table below is
editable: each row has the bubble, a line picker and the text, and "Insert gap"
/ "Remove gap" fix an off-by-one after a false detection. "This page only"
limits the range to the current page's units (`_page_unit_range`) — one image is
one page.

**Picking a line, four ways.** The per-row dropdown is the precise one; the
other three exist because a 200-line script makes it slow. Rows are
multi-selectable (`_bp_batch_rows` — selection, else the current row):
"Take current line" gives the selected bubbles the Type tab's current line and
the ones after it; "Assign by clicking" (`_bp_batch_line_clicked`, hooked into
`_on_table_select`) turns the Type tab's table into the picker — click a line,
it goes to the armed bubble and the batch steps to the next, skipping SFX
boxes; and the search box filters what the dropdowns offer. **A row's own line
always survives the filter**, or filtering would silently drop pairings.

**Style per line (opt-in, setting `batchStyle`).** Two extra columns — font and
preset — appear only when the checkbox is on, because on a page of ordinary
dialogue they are just in the way. Empty means "use the Type/Style tabs", which
is the behaviour without the feature. `_bp_style` holds one dict per *box*
(`{"font":…, "preset":…}`), and "Assign current style" / "Use current style"
stamp or clear the current style on the selected rows (those two string keys had
been sitting unused since the first import).

**⚠ A per-row style becomes the docker's real style for one bubble.** The whole
insert path reads the live controls, so `_bp_apply_row_style` applies the preset
through the normal `_apply_preset` and sets the font on the real picker; a
second style channel would mean a second copy of the Style tab. It runs *before*
the fitting, so the candidates already reflect it. The run remembers the user's
own settings (`_collect_settings` at start) and `_bp_batch_finish` restores them
— only when something was actually restyled, so an ordinary run costs nothing.
The font wins over the preset's font when a row names both.

**⚠ The run drives the normal insert path, it is not a second one.** Each step
puts the box into the *document selection* (`_select_box`) and then calls
`insert_arrangement(..., replace=True)`. Everything downstream — the fitter, the
round-bubble shape profile, `TypeR NN — ` naming, the green done marks, "match
size" — therefore behaves exactly as it does for a hand-placed line, and there
is no second code path to keep in sync. A round box becomes an *elliptical*
selection, so the text is fitted to the balloon and not to its corners.

**⚠ It is a chain of single-shot timers, not a loop.** `_bp_batch_tick` places
one bubble and re-arms itself (`_BATCH_TICK_MS`). A plain loop would freeze the
docker for the length of a whole page and make Stop unclickable.

**Review mode** parks on every bubble with the shape cards up instead of taking
the recommendation unattended; the run is continued by the *insert path itself*
(the hook at the end of `insert_arrangement`), so applying a shape by button,
"Apply + next" or a number key all work.

**Undo.** Krita's Python API cannot fold N inserts into one undo step, so
undoing a batch by hand would be N times Ctrl+Z. `on_bp_batch_undo()` instead
removes exactly the `TypeR NN — ` layers the run wrote
(`_remove_existing_layers` per unit) — shorter, and it cannot eat anything the
batch did not create.

**To switch off:** uncheck "Enable Batch tab" (the page widget is kept alive,
like every other hideable tab). To remove it from the code, drop
`_build_batch_tab` and its call, plus the `batch` entries in `_tab_layouts` and
`_tab_defaults`. The `bubbles.py` helpers have no other caller; the hook in
`insert_arrangement` is guarded by `self._bp_run is None` and does nothing
without the panel.

### SFX tab

MangaSFX is vendored as `typer_kr/sfx/` and hosted inside TypeR's SFX tab.

- `typer_kr.py` → `_sfx_docker`, the `_new_panel("sfx_panel", "sfx")` block
- Switch: "Enable SFX tab" in Setup > Experimental

### Preset keybinds

A key that switches straight to "Kuromiya, normal talk" — character and
style in one press — instead of two dropdowns per change of speaker.

- `langpair.py` → `clean_keybinds` / `set_keybind` / `drop_keybinds` /
  `keybind_for` / `keybind_target` / `keybinds_of` / `combo_parts`
  (Qt-free, tested)
- `typer_kr.py` → `PresetKeyHook` / `handle_preset_key`, `combo_string`,
  `_trigger_keybind`, the `KeyChordEdit` row under the preset dropdown
- Stored in kritarc as `presetKeys`: `{manga: {key: [character, preset]}}`

**A binding can name several keys held together** — `A` for Akarie, `A+B` for
Akarie bold — which is what makes bare letters usable: a family of styles
shares a key instead of needing a different modifier combination each. It is
the `Ctrl+C` gesture with the restriction lifted that the first key has to be
a modifier.

That restriction is Qt's, and it is why the docker does the bookkeeping: an
ordinary letter is not a modifier, so no key event ever reports "A and B". The
hook keeps the non-modifier keys currently down **in the order they were
pressed** and spells out what is held (`combo_string`), taking the modifier
prefix from Qt's own rendering of the event rather than from a table of
modifier names. The order is kept rather than sorted, so `A+B` and `B+A` are
different bindings and one pair of keys can carry two styles. Matching is then
a dict lookup, with no partial state and no timeout — the earlier attempt at
this read the request as a *sequence* of presses and needed both. Releases are
watched as closely as presses, and `WindowDeactivate` clears everything: a key
that was down during an Alt-Tab would otherwise stay held for good.

**The `ShortcutOverride` has to be consumed, not merely accepted** — the
second half of the same lesson, and what made `A+B` do nothing while single
keys worked. Accepting it and letting it travel on leaves any filter
downstream free to `ignore()` it again, and the canvas does exactly that for
a letter it wants as its own shortcut; Qt's shortcut map then runs, Krita's
action eats the `KeyPress`, and the hook never sees it. Measured with an
action bound to `B` (the brush) and a filter that ignores the override:
accept-and-pass-on loses the press, accept-and-consume keeps it. `B`
collides with the brush shortcut; `A` collides with nothing, which is why
one key looked fine.

**A key that only *starts* a combination has to be claimed too**, which is
not obvious and was the first version's bug. Measured with a `QAction` bound
to `A` — which is what a Krita tool shortcut is — declining the
`ShortcutOverride` for A means the `KeyPress` is never delivered at all: the
action consumes it. So the first key of `A+B` was never recorded and the
combination could not fire. `starts_longer` tests the stored binding strings
for the prefix and claims the press, swallowing it without applying
anything. The cost is the one the user-facing docs already name: while that
manga is selected, the bare letter stops reaching Krita's own tool.

Every other keybind test calls `handle_preset_key`, which proves the
bookkeeping and nothing about delivery — which is exactly how that bug got
through. There is now one test that lets Qt deliver the events with a
competing application shortcut on the same letters, and it fails without
the prefix claim.

**`KeyChordEdit` replaces `QKeySequenceEdit`** because a QKeySequence can only
express what Qt calls a shortcut — modifiers plus one key — and cannot hold
`A+B` at all. The field watches presses and releases itself: the combination
grows while keys go down and is handed over when the last one comes back up,
which is the gesture being recorded, so there is nothing to confirm and no
window to guess at. An earlier version did guess, and it is worth remembering
why that failed: it ended a recording shortly after the last press, so at a
normal pace the first key was committed on its own and the field looked as if
it could only do single keys. `Esc` cancels and restores what was bound; a bare
modifier is not a press; nothing is cleared until the first press, so clicking
in and back out leaves a binding alone — unbinding stays the ✕ button's job.
`QKeySequence` is still used for the one thing it is good at: spelling a single
key event (`key_event_string`, `key_name`).

A smaller combination contained in a bigger one is the interesting case:
holding `A` applies Akarie at once and adding `B` switches to the bold one, so
the plain key is never slowed down waiting to see whether another one joins it.
Applying a preset only moves the docker's own controls, so doing it twice is
free; the one thing that would notice is the usage counter the default-preset
picker learns from, so the superseded count is withdrawn
(`_record_preset_usage(..., n=-1)`).

**Per manga, not per plugin**, because the same few keys have to be free
again in the next series, where those characters do not exist. **One key
per preset and one preset per key** in both directions: that is what lets
the binding be a single field next to the selected preset (and a `[key]`
suffix in the dropdown) instead of a list to reason about — re-using a key
moves it, and the status line says which preset lost it.

**A `QShortcut` does not work here**, not even an `ApplicationShortcut`:
Krita's canvas input manager takes key events for itself before Qt's
shortcut map is ever consulted, so a preset key only fired after clicking
into the docker first — which defeats the point, since the hands are on the
canvas exactly when the speaker changes. `PresetKeyHook` is therefore an
event filter on the **QApplication**, which Qt walks before any filter
installed on the receiving widget.

Two event types matter. `ShortcutOverride` is Qt asking "is this a shortcut
or is someone typing?" — accepting it takes the key away from Krita's own
actions *without* consuming it; the `KeyPress` that follows is where the
preset is applied and swallowed. The hook reads `_keybinds` live, so
nothing has to be rebuilt when a binding or the manga changes.

Being application-wide, the guards are the whole design. It is a separate
small QObject rather than a branch in the docker's own event filter,
because it is called for *every* event Krita sends and the path for the
ones it ignores has to be one type comparison and out. It stands down for
auto-repeat, for a manga with no bindings, for a closed docker, for a
focused text widget when the key carries no Ctrl/Alt/Meta (that is typing),
and for anything inside a `QKeySequenceEdit` — `in_key_recorder` walks
*upwards* there, because whether the focus lands on the field or on its
internal line edit is a Qt-version detail, and the hook would otherwise
swallow the very key press the field is waiting to record. Anything that raises is treated as "not mine", because
a bug in this path would eat typing across the whole application.

### PDF scripts

Krita's embedded Python has no PDF library and a plugin cannot install one, so
`pdftext.py` reads the format itself: `zlib` for the compressed streams and
plain scanning for the rest.

- `pdftext.py` → `read_pdf` / `page_rows`, `column_splits`, `rows_from_runs`
- `typer_kr.py` → the `.pdf` branch in `read_script`, the `PdfError` arm of
  `on_load`

**A PDF has no lines and no cells**, only glyph runs with a position, so they
have to be reconstructed — and grouping by baseline is not enough. Text that
wraps inside a cell sits on several baselines, and the cells of one row do
not share them: a word processor draws each cell's content frame centred in
the row, so a two-line cell is both taller than and offset against the
one-line cell beside it (measured: 233.2-269.5 against 241.2-261.5 for the
same row). One table row therefore interleaves as three baselines, two of
them half empty, and arrives as three script lines.

What a table *does* give is its cells, drawn as rectangles. `_cells` groups
those by **vertical overlap** rather than a shared top edge, and
`rows_from_cells` puts every run in the cell containing it — joining
fragments on one baseline directly and separate baselines with a space,
since the line break they stood for was a word break. Runs outside every
cell (a heading, a `Page 3` line above the table) keep rows of their own,
ordered by where they sit.

Pages that draw no cells fall back to grouping by baseline and splitting at
the vertical corridor no text crosses. That path cannot find a column from a
single row - the widest within-row gap in the file this was built against was
30 units against a real boundary of 51 - so `column_splits` computes
corridors from run *extents* (start positions alone produce convincing false
ones) and keeps only those recurring on half the pages or more. Prose has
none and comes out as plain lines.

**Glyph codes are not characters.** A subset font stores "Page" as
`0x33 0x44 0x4A 0x48`; the font's ToUnicode CMap is what maps them back, and
`/Identity-H` means two bytes per code. A font without a CMap is read as
Latin-1, which is right for the simple fonts that omit one.

Two things a regex cannot do, and both bit: a nested dictionary
(`/Resources <<… /Font <<…>>>>` ends at its first inner `>>` for any
non-greedy match, so no page had any fonts), and the graphics matrix — each
table cell sits in its own `q … cm … Q`, so position comes from the CTM and
the text matrix together, not from `Td` alone.

Scans, encryption and object streams are refused by name (`PdfError.kind`,
which the docker looks up in its own language) rather than quietly returning
an empty or half script.

### Patterns from a crop

Load any piece of a repeating pattern as a pattern file and the tile is
offered: `patternfind.py` works out the period, `_offer_pattern_tile` asks.

- `patternfind.py` → `find_tile`, `best_tile`, `sweep`, `pick_period`,
  `shift_score`, `divisors`, `tile_score` (Qt-free, tested)
- `typer_kr.py` → `_find_pattern_tile`, `_offer_pattern_tile`,
  `_preview_tiling`, hooked into both pattern file pickers

**How a shift is scored.** For a candidate period the image is compared with
itself moved by that many pixels: mean absolute difference over the overlap,
divided by the image's own mean deviation. Measured on real crops, a true
period lands at 0.2-0.4 and anything else sits above 0.8 — a gap wide
enough to decide on.

**Projection profiles were tried first and dropped.** Summing columns into a
1D signal is far cheaper, but on a polka-dot crop its best period scored 0.20
in the profile and 1.87 in 2D (nothing of the sort), while the period that
really tiles scored 0.61 in the profile — outside any sensible cutoff. A
profile throws away which *row* a dark pixel was in, and that is what tells a
lattice from a coincidence.

**No scaling down.** Searching on a shrunk copy was four times faster and
wrong: shrinking 240 px by 1.25 turns a period of 12 into one of 9.6, which is
not a period at all, and the sweep then finds only multiples (measured: 12x12
came back as 59x59). The cost is held down by subsampling the comparison and
capping the tile size instead, which leaves the period exact. A 1200x900 crop
is searched in under a second.

**Three corrections that known-answer tests forced:**

- *A period must stand out against the half-shift.* A smooth gradient is
  nearly identical to itself under any small shift and was reported as a
  pattern with a 3x3 tile. On a real pattern the half-shift puts dots between
  dots and scores far worse; on a gradient it scores just as well.
- *The divisors of a candidate are candidates too.* Under heavy noise the
  fundamental may not be a local minimum while a multiple of it is (measured:
  dots 12 px apart came out as 108). If 108 repeats, so does 12.
- *Adjacent candidates are one dip, not two options.* Taking "the smallest
  period that is good enough" across neighbours picked the shoulder of a dip
  over its bottom (30 at 0.11 over 31 at 0.00), so a run of adjacent
  candidates collapses to its best before the preference for smaller applies.

**Which tile is handed over.** Averaging every repeat into one tile beats
noise on a synthetic pattern and produced grey mush on a real crop: a photo
or a screenshot has a period of 7.9 px, not 8, so twenty repeats smear across
each other. Both are built — a single repeat and the average — and
the one that kept the pattern's contrast wins. Seam continuity does *not*
decide, because it is already measured by the period's own score, and taken
on its own it punishes a tile that is exactly right but happens to cut through
a dot (measured: a seam ratio of 2.5 on a tile whose period scores were both
0.000).

### Colouring single words

`{#e03030|word}` in the line, beside the `**bold**` that was already there.

- `typer_kr.py` → `parse_markup`, `color_hex`, `COLOR_NAMES`,
  `color_selection`, `_strip_colors`, `line_bounds`, `on_color_selection`,
  the Colour button
- `layout.py` → `style_of`, `as_run`; runs are `(text, bold, colour)`
- Stored in kritarc as `wordColor` (the last colour used)

**Markup in the line, not a side table of character ranges.** The line is what
is saved in the script, copied between tabs, exported with a preset and typed
by hand; ranges would go stale the first time anyone edited it, and there
would be nothing to show for the colour when the text came back from a `.docx`.
It also round-trips: `runs_markup` writes it back out of the runs.

**The mask carries the colour.** A per-character mask element was a bool and
may now be a `(bold, colour)` pair, read through `layout.style_of`. Everything
between the parser and the runs — `fit_text`, `candidates_for`,
`dehyphenate`, `wrap_*`, `split_word`, the whole TextShapR path — only
slices and copies mask elements, never looks inside them, so a richer element
travels all the way through untouched. A parallel colour mask would have had
to be threaded through every one of those signatures and kept in step at each
wrap and hyphenation point by hand; this way the hyphen `split_word` adds
simply inherits the style of the run it lands on, which it already did for
bold.

**No selection means the whole line.** Colouring a word needs a selection;
colouring a line should not, so with nothing selected `on_color_selection`
takes `line_bounds` around the cursor. A line there is what the user sees as
one line in the field — the text between two newlines — not a wrapped
line in the bubble, which depends on the font and the box and does not exist
yet at that point. Because `color_selection` strips the colours inside its
range before wrapping it, a line colour simply takes over from any word colour
in it instead of nesting, and clearing a line clears all of them.

**Only the fill copy is coloured.** `_build_svg` draws the shadow, the outer
outline, the outline and then the fill as separate `<text>` copies;
`_text_element(run_colors=True)` is passed for the last one alone. A coloured
word therefore keeps the line's outline and shadow — without that, a red
word on a dark panel loses the contrast the outline exists to give it. The
preview does the same thing the other way round: it builds one QPainterPath
for everything (so outline and shadow cover the whole block) and fills the
coloured runs over the top, because one path can only take one brush.

### Swap: the cleans go under the typesetting

A chapter is typeset on the raws because the cleans are not finished yet. The
Swap tab writes, per page, a new `.kra` whose **bottom layer** is the clean and
whose every other ZIP entry is copied over unchanged.

- `swapr/kra.py`, `swapr/pairing.py` — **vendored unchanged** from the
  standalone SwapR (`ClaudeProgram/SwapR`), which keeps running without Krita
- `swapr/swap.py` — the engine: load the clean, scale it, put it in, render
- `swapr_ui.py` — the tab (folders, pairing table, worker thread)
- Stored in kritarc as `enableSwap`, `swapTsDir`, `swapCleanDir`, `swapOutDir`,
  `swapScale`, `swapPng`

**Why the core is a copy and not a rewrite.** `kra.py` carries format knowledge
that was measured, not read: over 206596 tiles of 120 real documents, two
invariants hold that no specification states — the tile flag byte is always 1
(Krita renders a flag-0 tile as stripes, although the format allows it), and a
tile's payload never reaches the raw size (Krita crashes on one that does).
Rewriting that from the docs would have thrown both away. It imports nothing
but the standard library, which is the only reason it can live in a Krita
plugin at all. `typer_kr/swapr/__init__.py` records the sha256 of each copy and
the test suite compares it against the original when that is on the machine, so
the two cannot drift apart in silence.

**What did not come along is the renderer.** SwapR's `render.py` composites the
page itself with numpy, because `krita --export` hangs while Krita is open
(single instance), and it goes as far as re-doing Krita's artificial bold and
forcing Qt's FreeType engine to match Krita's text metrics. Inside the plugin
Krita is open *and* is running the code, so `swap.export_png` hands the file to
Krita's own exporter — the renderer the other one was approximating. It could
not have come anyway: Krita ships Python 3.10 and **no numpy**.

**Which thread does what.** Writing a `.kra` is zipping and LZF, no Krita, so
it runs in a `QThread` and a 20-page chapter does not freeze Krita. The PNG is
the opposite — Krita's API may only be touched from the UI thread — so the
worker emits each page the moment its `.kra` is on disk and `swapr_ui` renders
it in the slot, which Qt runs on the UI thread.

**The status column is written by the UI**, not taken from the engine, so it
follows the interface language; only an unexpected malformed-file message comes
through from the vendored reader, which is German because that copy is kept
byte-identical.

### Giongo: drawn SFX lettering

Modelled on MIYADAIKU's browser tool 擬音ジェネレーター
(tools.oyasumi-gamedev.com/giongo/). That tool publishes no licence for its
code, so nothing of it is copied: only the idea and the workflow (auto type
from the sound, gacha sheet, macro sliders) are rebuilt here. Its bundled fonts
are SIL OFL / M+ and could be shipped legally, but are not bundled — the types
name them as suggestions and fall back to the default sans.

- `giongo.py` — Qt-free: `TYPES` (look + font suggestions per kind of sound),
  `DEFAULTS`/`RANGES` + `sanitize()` (every loaded or shared set is clamped),
  `classify()`/`omakase()` (the rule table), `effective()` (macros on top of
  the individual settings), `layout()` (placements along a quadratic path
  whose *arc* length matches the letters, so bending never squeezes them),
  `gacha()`/`mutate()`/`reroll()` (reproducible from the seed)
- `giongo_render.py` — placements → a *scene* (layers back to front, one path
  and one paint each); the same scene is painted into a QImage or written as
  SVG, so preview, paint layer, vector layer and files cannot drift apart.
  Glyphs are outlines (`QPainterPath.addText`), never live text, so shear,
  stretch and thicken work on them and the SVG does not need the font.
- `giongo_ui.py` — the tab; Krita is imported only when inserting
- Stored in kritarc as `enableGiongo`, `giongoParams` (JSON), `giongoText`,
  `giongoOpen`, `giongoBg`, `giongoFit`, `giongoSaveDir`
- Tests: `test_giongo.py`

Not rebuilt from the original: the page mode (the page is already
there in Krita) and the share link (there is no service behind it). Brush lettering along the centre lines (pen, marker,
brush, board, lightning, rough) is rebuilt and lives in `giongo_brush.py` with
`strokelines.txt`.

### Is there a newer version?

A Krita plugin has no updater and no package manager behind it, so nothing
announces a release. The docker asks the repository instead.

- `update_check.py` → `fetch_latest` / `is_newer` / `due` (Qt-free, tested)
- `typer_kr.py` → `UpdateProbe`, `_start_update_check`,
  `_on_update_answer`, `_show_update`, the toggle in Setup
- Stored in kritarc as `updateCheck`, `updateChecked`, `updateLatest`
- Published as a `VERSION` file at the repository root, written by
  `tools/write_version.py` in the published repo
- Every version is also a GitHub release, cut by `tools/make_release.py`
  from the same constant and the same changelog

**A plain file, not the releases API.** Six bytes over
`raw.githubusercontent.com` is less to fetch than a page of JSON, needs no
token, and is not subject to the API's unauthenticated hourly cap. The file is
*generated* from the plugin's own `VERSION` constant, because a marker that can
disagree with the plugin it describes is worse than none: it would announce
updates that do not exist or stay quiet about ones that do. The release tag is
derived from the same constant, so the file, the tag and the running plugin
agree by construction rather than by anyone remembering.

**Never on the UI thread.** `UpdateProbe` runs the fetch on a daemon thread
and returns through a Qt signal, which Qt delivers on the UI thread where
touching widgets is safe. A blocking fetch in the docker would freeze Krita
for however long the connection takes to give up — the full timeout on a dead
network. The thread is a daemon so it can never hold Krita's exit open.

**At most once a day, and silent on failure.** The timestamp is written only
when an answer arrives, so a briefly dead network means it tries again next
start rather than going quiet for a day. Nothing is reported when the check
fails: there is nothing the user could do about it from in there and nothing
is broken. Versions are compared as numbers, since as text `1.9` sorts after
`1.11`.

The integration suite sets `updateCheck` to false in the fake settings'
defaults layer: every docker it builds would otherwise start a check, which
is twenty-odd real requests per run. The block that tests the feature turns
it on with `fetch_latest` stubbed.

### What's new after an update

A Krita plugin updates by having its files overwritten, so there is no
moment at which anything could announce itself. The docker compares the
version it ships with against the last one it recorded having shown, and the
first start after an update says what changed.

- `whatsnew.py` → `CHANGELOG` plus `parse_version` / `entries_since` /
  `lines_for` (Qt-free, tested)
- `typer_kr.py` → `WhatsNewDialog`, `_whatsnew_due`, `_whatsnew_baseline`,
  the "Say what's new after an update" toggle in Setup
- Stored in kritarc as `seenVersion` and `whatsNewOn`

Versions are compared as **tuples of numbers**, because the scheme counts
past nine and as text `1.9` would sort after `1.11`. An update that skipped
a version or two is told about all of them.

**The first run of this feature is the awkward case**, and the one that
matters: an installation that predates it has no `seenVersion`, and that
very update is the one worth announcing — but so does a brand-new install,
which should not be greeted with release notes. `_whatsnew_baseline` tells
them apart by whether TypeR has ever stored anything else at all
(`_USED_BEFORE_KEYS`). The version is recorded even when the box is switched
off, so turning it back on later does not produce a pile of old news.

Deciding and showing are deliberately separate (`_whatsnew_due` vs
`_maybe_show_whatsnew`) so the decision can be tested without a modal
dialog — the integration suite builds twenty-odd dockers, and with them all
due at once the nested dialogs killed the process outright. For the same
reason the deferred check hangs off a `QTimer` owned by the docker rather
than a bare `QTimer.singleShot`, which would still fire after the docker was
gone and reach a deleted C++ object.

### A letter of its own, and a path you can grab

Two gestures in the Giongo preview. **Click a letter** to pick it up: drag
to move it, the ring above it to turn it, the square to resize it,
double-click to put it back. **Drag the end of the path** to aim and stretch
the whole effect, and the handle in its middle to bend it.

- `giongo.py` → `letter_edit`, `set_letter_edit`, `clear_letter_edits`,
  `natural_length`, `path_for_text`, `path_points`, `set_path_end`,
  `set_path_bend`, `nearest_letter`; the per-letter edit is applied at the
  end of `layout()`
- `giongo_ui.py` → `GiongoPreview` (the widget that finds what is under the
  pointer and draws the handles) and `preview_drag` / `reset_letter` on the
  panel, which decide what a drag means
- `giongo_render.py` → `thumb_transform` (the scene → preview mapping, so a
  click can be mapped back) and `advance_fn`

Three things. **The drags write into the parameters that already exist** -
`rise`, `spacing`, `bend` and a per-letter table - so gacha, the history,
saving and the insert path keep working without knowing a mouse was
involved. **The inverse is exact**: dragging the end handle to a point puts
the end of the path on that point, because the arc length is linear in the
spacing and can be solved rather than searched. And **an edit put back to
neutral is deleted**, not stored as zeroes, so a letter that was moved and
moved back leaves nothing in the saved parameters.

### Fitting to the bubble's outline

"Round" used to inscribe an ellipse in the bounding box of the selection. The
selection *is* the shape, so the fit follows it: each line is limited by the
narrowest part of the bubble it crosses, and centred where that part actually
sits. A rectangular marquee has no shape to follow and keeps the ellipse.

- `layout.py` → `mask_profile` (longest run of selection per scan line),
  `profile_is_shaped`, `profile_bands`, `wrap_outline`,
  `line_x_positions_bands`; `fit_text(shape="outline", profile=...)`
- `typer_kr.py` → the profile is read in `insert_text_layer` and the shape is
  upgraded from "ellipse" to "outline" there

Three things it has to get right. **The longest run, not the outer extent**:
a bubble with a tail, or two lobes, must not count the gap between them as
room. **The margin is a share of the line's own room**, not of the box — the
box already counted the empty corners once, and charging twice made a shaped
fit come out smaller than the ellipse it replaces. And **only the inked part
of the line box is measured** (62 % of the line height, about cap height plus
descenders): intersecting the shape across the leading as well is stricter
than the ellipse, and the text would shrink on exactly the round bubbles this
is for.

### Writing and editing the script in the program

The script no longer has to come from a document. "+ New" starts an empty one;
a line is edited where it is read (F2 or the right click in the table, the
field above the preview, or the row itself in the Batch tab); lines can be
inserted, deleted and moved, and a page break set by hand.

- `langpair.py` → `delete_unit`, `insert_unit`, `move_unit`, `shift_marks`,
  `set_page_break`, `clear_page_break`, `next_page_label`, `rebuild_pages`
- `typer_kr.py` → `_on_table_edit`, `_table_menu`, `_after_script_edit`,
  `_line_changed`, `_sync_editor_text`, `on_new_script`

Two things. **Everything that points at a line has to move with it** — the
green done-marks are a set of indices and the current line is an index, so an
edit that forgets one of them moves somebody's progress onto a different line;
that bookkeeping is in `langpair` where it can be tested. And **a corrected
line is written back into the script text**, whenever its old wording occurs
there exactly once — otherwise the text and the units part, Analyze would
undo the work, and the label says so instead of pretending.

### The script in the Batch tab

The batch used to be one row per bubble with a drop-down to find the line in.
Now the script is in the tab: every line, ticked, already paired, and the work
is to untick what should not be placed. Rows are editable, Enter writes the
next line, page bars mark where a page begins, and a picker switches scripts.

- `bubbles.py` → `assign_chosen` (the chosen lines onto the boxes, in order)
- `typer_kr.py` → `_bp_lines_refresh`, `_bp_lines_apply`, `_bp_lines_changed`,
  `_bp_line_add`, `_bp_script_refresh`, `ScriptLineDelegate`

The row shows `"3  text   → 2"` and is edited as the line alone: a
QListWidgetItem keeps the display and the edit value in the same slot, so the
line lives in a role of the delegate's own. Enter is taken from Qt before its
own handling, which is "commit and close", and turned into "commit and start
the next line".

### Find a font (Ctrl+Space)

A search box over every installed family, favourites first, each row drawn in
its own font; the preview can be switched off. The key is rebindable.

- `typer_kr.py` → `BUILTIN_KEYS`, `_builtin_key`, `open_font_search`
- `fontfav_ui.py` → `FontSearchDialog` (`preview`, `on_preview`, `stars`)

Registered with the plugin's own key watcher, not as a QShortcut, for the
reason recorded above that watcher: Krita's canvas takes key events before
Qt's shortcut map is consulted.

### Every hotkey, in one list

Setup shows what TypeR listens for: its own keys and the preset keys the user
bound, with the character, the preset and the manga each belongs to. TypeR's
own keys can be rebound there, in the same `KeyChordEdit` the preset keys use.

- `typer_kr.py` → `all_hotkeys`, `_refresh_keys_table`,
  `builtin_key_owner`, `_on_builtin_key_recorded`, `reset_builtin_keys`

A combination a preset already owns is **refused**, across every manga and not
just the open one: TypeR's own keys are matched first, so taking it would stop
that preset working everywhere without saying so.

### Credits

For every feature: whose idea it was, and who wrote it.

- `credits.py` (plain data, Qt-free), shown by `_refresh_credits_table`

Separate columns because they are separate things. A good part of this plugin
rebuilds somebody else's idea, and the table is where that is said rather than
implied.

### Font properties

Right-click a favourite → **Properties** (or Alt+Enter): a window with a
tab bar, the way the shell shows the properties of a file. **General** is
what the font is — cut, styles, writing systems, whether it is starred
and in which categories, its files with their location and size, a preview.
**Family** lists every installed cut of the same family, each row set in its
own face; a double-click moves the window to that cut. **Presets** is the
one that answers the question worth asking before uninstalling a font: every
preset that uses it, with its manga, its character and the preset's name,
plus the text types set to it.

- `fontinfo.py` (Qt-free: `relatives`, `split_cut_name`, `preset_uses`,
  `type_uses`), `fontprops_ui.py` (the window), the context menu and
  `show_properties` in `fontfav_ui.py`
- The docker hands the panel `presets_fn` (its `_groups` tree) and
  `type_fonts_fn` (`_tt_font_labels`)

**Other versions of the same face** are listed under their own heading
below the cuts: Windows reports "Anime Ace", "Anime Ace 2.0 BB" and "Anime Ace
3 BB" as three unrelated families. `fontinfo.significant` drops the cut, the
foundry tag and the version from a name, and two faces are related when one's
significant words are a prefix of the other's - which gathers a face with its
extensions without dragging in everything that merely starts the same way.
Measured over the 2898 families installed here: 1446 get nothing, 1147 get one
to three, and the largest group is a real superfamily of 59.

Three things it has to get right. **A cut is not a family**: Qt lists "Anime
Ace" and "Anime Ace Bold" as two families, so the relation is rebuilt through
`fontmatch`, which already knows which trailing words are cut names — and
knows not to peel the last one, or the font called "Black" would dissolve
into a weight. **A preset saved years ago may spell the font differently**;
matching is by `fontmatch.squash`, so "CCWildWords" and "CC Wild Words" are
one font, and a hit through another cut of the family is shown in its own
column rather than silently counted as this one. And **the font files are
looked up lazily**: the first lookup parses every installed font file, which
is not something a window may do merely because it opened, so it waits behind
a button until the index is warm.

### Font preview text

The Fonts tab draws each favourite in its own face. The **Preview:** field
changes what that face spells: your own line instead of the font's name, so
a decision about which font suits a particular piece of dialogue can be made
by looking at that dialogue.

- `fontfav_ui.py` → `sample_text()` / `_apply_sample`, the sample in
  `_make_face`, the grey suffix in `_FontItemDelegate.paint`
- Stored with the favourites' UI state as `sample_text`

Two things it has to get right. **The name stays visible**: it joins the grey
suffix beside the categories once the face no longer spells it, because a
list of twenty rows all reading the same words says nothing about which font
each one is. And **the face cache is keyed by family alone** — the sample is
the same for every row — so changing it invalidates all of it, exactly as the
size slider does, and the typing is debounced by 300 ms because otherwise
every keystroke reloads every font in the list.

### Script comments

Notes from a Word/Google-Docs script, shown against the line they belong to.

- `comments.py` (model + docx reader), `gdocs.py` (.gdoc → export/OAuth),
  `gauth.py` (OAuth PKCE), `drivefs.py` (.gdoc → doc id without reading it)
- UI: the Google panel in Setup; the comments panel in the Type tab

**A .gdoc can no longer be read at all.** Current Google Drive for Desktop
answers every read of one with `ERROR_INVALID_FUNCTION` — `[Errno 22] Invalid
argument` in Python, "Incorrect function" in PowerShell, and the same for a
plain file copy. `os.stat()` still reports the file happily, so it looks like a
TypeR bug and is not one. `drivefs.py` therefore looks the id up in the Drive
client's own SQLite index (`DriveFS/<account>/metadata_sqlite_db` under
`%LOCALAPPDATA%/Google`), matching the file name and then walking
`stable_parents` against the folders in the path — names like `TL.gdoc` repeat
across chapters, so the folders are what tell them apart, and a tie resolves to
nothing rather than to the wrong chapter. The drive root is deliberately left
out of that walk: Drive localises it (`Meine Ablage` mounted as `My Drive`). If
the index gives no single answer, TypeR asks for the document link instead —
which needs no Drive client at all.

**The notes hang off `_show_current`, not `_refresh_view`.** They used to
hang off the latter, and `_on_table_select` — clicking a row, which is how
a typesetter actually moves from line to line — sets the index and calls
`_show_current` instead. So the line before's notes stayed up until
something else happened to go through `_refresh_view` (Next, Previous, a
reload). From the outside that reads as notes arriving too early, too late,
or not leaving at all, which is exactly how it was reported. Every path
that puts a line in front goes through `_show_current`, so that is where
the refresh belongs; the batch run, which moves the index on its own, calls
it directly. The panel is also only rebuilt when the notes themselves
change: `setHtml` scrolls a long note back to the top, and a line is
re-shown for all sorts of reasons that have nothing to do with its notes.

**A note marks lines, not a page.** The rule used to be "one line → that
line, several → the whole page", so a note on three lines of a twelve-line
page stood over all twelve — reported as notes showing up too early and too
late, which is exactly what that is. A note now shows from its first marked
line to its last, gaps included: whatever the quote skipped in between (a
page marker, a blank) is inside what the reader marked. One rule, and
`for_unit`, `for_line` and `for_lines` all ask it through `covers()` instead
of each having its own idea.

**Which made the matcher's scatter dangerous.** `anchor_to_units` matches a
comment's quoted text against the units by substring in either direction,
with a three-character floor — so a note quoting `Huh?` matched every `Huh?`
in the chapter. Under the old rule that made it a page note; under the span
rule it would reach from the first to the last, i.e. everywhere.
`_plausible` is the brake: a unit that *is* the quote wins outright, a few
missing lines inside a stretch are fine (`MAX_GAP`), a wider spread keeps
only the longest run of neighbours, and a scatter that still claims more
than `MAX_SCATTER` lines without being solid is a common phrase and anchors
nowhere. A solid run of any length is never capped — a note really can be
anchored to a whole page of dialogue. Nothing beats a wrong anchor except no
anchor, which is the rule the module already followed for a quote that
matched nothing.

The header says `line 5` or `lines 4–6` now, instead of "this line" / "this
page". The reach is the one thing worth printing: it is the answer to "why
is this still up, I have moved on".

**The default is the export path, not OAuth** — deliberately. `drive.readonly` is
a *restricted* scope: it needs an annual security audit and, unverified, caps the
project at 100 users for its lifetime. A Google .docx export keeps the comments
and its anchors are more precise anyway.

### TypeR Lab — the layout experiment (`typer_lab/`, a SEPARATE plugin)

Not part of TypeR. A second docker, "TypeR Lab (test)" in Settings > Dockers,
that answers one question: does the per-line work stop hurting if it all sits in
one view?

The measured problem it targets: three things you change **per line** — the kind
of text, the size, and bold/case/align — live in the *Style* tab while you work
in the *Type* tab. That is the tab ping-pong. (Setup/BubblR/TextShapR/SFX are
places you go on purpose; tabs suit them.)

What it does: the style controls become a three-row strip above the work zone,
and the per-line panels (`nav_line`, `jp_en_table`, `comments`, `active_field`,
`live_preview`, `insert`, `balloon`) follow underneath. The rest stays tabbed.

**It is not a copy.** It builds its own `TyperDocker` instance and re-hosts *that
instance's live widgets* — same QComboBox, same signals, same insert path, only
a different arrangement. So there is no second copy of the logic to keep in sync,
and the real TypeR cannot break: it is a different instance in a different
docker. (Same trick TypeR itself uses to host MangaSFX in its SFX tab.)

**To remove entirely:** delete `typer_lab/` and `typer_lab.desktop`. Nothing
references it.

**If it wins:** the strip's layout is the part worth moving into TypeR proper —
not this file.

### Decorations: rays, debris, sparkle, drops

What gets thrown off the lettering. Four kinds, with how many, how big and
how far out, scattered reproducibly from the seed - so a gacha roll moves
them and a reroll leaves them where they are.

- `giongo.py` -> `DECOS`, `deco_items()` (where each piece goes, as plain
  numbers - Qt-free, like `layout()`), `deco`, `deco_n`, `deco_size`,
  `deco_dist`, and `_roll_deco` / `_DECO_TASTE` for the gacha
- `giongo_render.py` -> `deco_path()` (what each piece looks like) and the
  block in `build_scene` that puts them in
- `giongo_ui.py` -> a Decorations section of its own in the panel
- Tests: the placement is arithmetic, so most of it is tested without Qt

**Where they go is not what they look like.** The placement is arithmetic
on the finished word's box and lives in `giongo.py`, where it can be tested
headless; only the shapes need Qt. The same split as `layout()` and
`letter_path()`.

**The parameter angle is not the direction.** Pieces are spread by walking
the circle in equal slices, but they are placed on the *oval* of the word,
and on a flat oval the point at 45 degrees sits nowhere near 45 degrees
from the middle. Impact rays are 集中線: every one has to aim at the
middle, so the direction is taken from where the piece actually landed,
not from the angle it was spread at. The first version had it the other
way round and the rays only roughly looked as if they converged; a test
measures it now. A drop flies outward too (within 25 degrees); a shard or
a sparkle has no front and may lie as it likes.

**Behind the lettering, and with its outline.** Decorations go in front of
every other layer in the list, so nothing scattered can cover a letter,
and each piece gets the first outline the lettering has - otherwise they
would vanish on dark art while the letters stayed readable. All the
outlines are built first and the pieces then drawn over them, or one
piece's outline would cut into the piece beside it.

The gacha scatters something about three times in ten, and the kind
follows the sound: an impact bursts into rays, something cute sparkles,
`ポタ` throws drops.

### Line only, and line in a tone

Two more fills: the letter as its own contour, hollow inside, and the same
contour filled with a screentone. The line's width is its own slider
(`fill_line_w`, % of the letter size).

- `giongo.py` -> `"line"` and `"line_tone"` in `FILL_MODES`, `fill_line_w`
- `giongo_render.py` -> `_ring` and the `fill_layer` helper in `build_scene`
- `giongo_ui.py` -> the width slider, awake only for those two fills; the
  dot spacing is awake for "line_tone" as well

**`_ring`, not `_stroke`.** The outlines want the band *united with* the
shape - that is what an outline is. A hollow letter wants the band alone, so
`_ring` keeps `createStroke`'s result and nothing else.

**It stays vector art.** The ring is one path painted solid, so "line only"
still goes into Krita as a vector layer; "line in a tone" is painted and
reports `needs_raster()` like the other toned fills, through the same rule
(`paint in ("tone", "pattern")`) rather than a second list to keep in sync.

**White and grey are not rebuilt.** They are in the original's fill menu,
but here the fill colour is a colour button: a menu entry that sets it to
white would be the same click with less freedom.

**The halftone used to shade the wrong way** (fixed with this). It is meant
to grow from nothing at the top of the word to solid at the bottom. The dots
are laid on a grid in a frame the painter has rotated by 45 degrees, and
each dot's size comes from where it sits in the *unrotated* word - which is
`R(+45)` of where it sits in that frame, not `R(-45)`. With the sign the
other way round the formula reduces to `-x`: the shading ran across the word
instead of down it, so a wide SFX came out solid at one end and blank at the
other. Two tests measure the ink now: the lower half carries more than the
upper, and the two ends carry about the same.

### Undo and redo in the Giongo panel

"Back" undid an Auto or a Gacha roll and nothing else, and there was no
way forward. Now every change is a step, with the keys everyone reaches
for.

- `giongo_ui.py` -> `_push_history(key)`, `_future`, `on_forward`,
  `_refresh_history_ui`, `on_undo_key` / `on_redo_key`, the `↷ Forward`
  button beside `↶ Back`

**One thing the user did is one step.** `_push_history` takes the key of
whatever is changing: the same slider again inside a second extends the
step it already pushed instead of pushing forty of them, a different
slider starts a new one. A drag in the preview pushes once, with the
parameters it started from, and ends when the mouse is let go.

**Ctrl+Z belongs to whoever has the focus.** The shortcuts are bound to
the panel with `WidgetWithChildrenShortcut`, so Krita's own undo on the
canvas is untouched - and this is the one case where `QShortcut` works
at all here, because the canvas only swallows keys from
application-wide shortcuts. While the cursor is in the text field, the
keys are handed to the field so typing undoes typing.

### The sound dictionary

Sixty-five known Japanese sound effects to pick from instead of typing:
kana, reading, what it means, and the Giongo type that suits it.

- `giongo_dict.py` -> `SOUNDS`, `entries()`, `find()`, `gloss()`,
  `plain()`, `by_type()` - Qt-free and tested on its own
- `giongo_ui.py` -> `SoundDialog` (search + list, not modal) and
  `take_sound()`; the 📖 button sits beside the text field

**Picking sets the look as well.** The kana goes in at the cursor and the
entry's type is applied with it, in one undo step - that pairing is the
reason to pick from a list rather than type the kana.

**Searching meets people where they type.** `plain()` collapses the long
vowels, so `dokan` finds ドカーン whose reading is `dokaan`. The kana, the
reading and the meaning are all searched, in the interface language and
in English, and an exact reading outranks a sound that merely contains
it (`don` finds ドン before ゴロゴロ, whose German meaning happens to
contain "Donner").

### Liquify: pushing the letters about

A brush in the preview. Switch it on, drag, and the letter under the
pointer is pushed, swollen, drawn in or turned - the step from a letter
that was generated to one that was drawn.

- `giongo_warp.py` -> `MODES`, `falloff`, `dab`, `displace`,
  `warp_points`, `dab_for` / `radius_for`, `invert`, `add_dab`,
  `warp_of` / `clear_warp` / `has_warp`, `sanitize_table`,
  `fingerprint`. Qt-free: a warp is numbers, so it is stored, shared,
  undone and tested without a window
- `giongo_render.py` -> `warp_path` (resample, then displace) and
  `letter_transform`; the warp is part of the letter's cache key
- `giongo_ui.py` -> the Liquify section, `liquify_step`, the brush ring
  under the pointer, Alt to turn the tool round
- `giongo.py` -> `warps` in the parameters, plus the three sliders

**A warp belongs to a letter, not to a place on the page.** The dabs are
in the glyph's own em - the box `glyph()` draws into, before the letter
is turned, leaned, scaled and placed - so a warped letter can still be
moved, rotated, resized and re-laid-out and takes its dents with it. The
panel maps the pointer into that space with the inverse of
`letter_transform`.

**The outline is walked at a steady step before it is pushed.** A
contour as the font drew it has long straight runs between its points,
and a brush that lands in the middle of one would move nothing at all.
`warp_path` resamples at a fraction of the brush radius first.

**One dab cannot fold the outline over itself** (`MAX_PULL`): a brush
that moved a point further than its own radius would drag the points on
one side past those on the other and the letter would come apart into
noodles. Pinch additionally never pulls a point past the middle. Enough
strokes will still fold anything - as they do in any such tool - but one
slider at its maximum will not.

**A stroke is one undo step**, pushed when it starts, like a drag of a
letter. Double-clicking a letter puts its warp back along with its
position, and "Undo all warping" clears the lot.

**It is cached like everything else about a letter**: the dabs go into
the shape's cache key through `fingerprint()`, so dragging the brush
rebuilds one letter per step and leaves the others alone.

### The outline's own points

The other half of "from generated to drawn": take hold of the outline
itself. Switch Points on, click a letter to open it, then drag its
points and handles; a click on the outline between two points adds one,
Alt+click deletes one, Shift+click switches a corner to a curve and
back.

- `giongo_nodes.py` -> the node format, `insert_node` (de Casteljau),
  `delete_node`, `set_smooth` / `toggle_smooth`, `move_node`,
  `move_handle` (mirrors on a smooth node), `nearest_node` /
  `nearest_handle` / `nearest_segment`, `fingerprint`. Qt-free
- `giongo_render.py` -> `nodes_from_path` / `path_from_nodes` and
  `em_shape`, which decides what a letter is made of
- `giongo_ui.py` -> the Points section, `open_points`, `point_press` /
  `point_drag` / `point_overlay`, and the markers in the preview
- `giongo.py` -> `nodes` in the parameters

**Opening a letter freezes what it looks like now.** Whatever it is
made of - the font, a pen, a liquify warp - becomes the points, and the
warp is cleared as it is folded in, or it would be applied a second time
on top of the outline it is already part of. A test checks that opening
a warped letter does not change a single pixel of it.

**A path to numbers and back, exactly.** A font's outline is already
lines and cubics, and `nodes_from_path` keeps them as they are rather
than sampling them - five glyphs from four fonts come back pixel for
pixel identical, which is the test. The one liberty taken is the closing
point: a closed contour comes back with its last point on top of its
first, so that point's incoming handle is moved onto the first and the
duplicate dropped.

**Adding a point never changes the shape.** `insert_node` splits the
segment with de Casteljau, so the two halves together are the curve that
was there; the new point only gives something to take hold of.

**The gestures find what they are for.** A plain drag may take a handle,
but Alt and Shift are gestures on a *point* and look for one first -
otherwise a handle lying near its own point swallows the click, which it
did on the first try.

Nodes live in the glyph's own em, like a warp, so an edited letter still
follows the layout, the per-letter edits and the path. Both are part of
the letter's cache key, so editing a point rebuilds one letter.

### Your own lettering as a letter style

Images of drawn letters - files, a folder or a ZIP - are traced into
outlines once, at import, and then drawn like any other letter: fill,
outlines, shadow, the path, liquify and point editing all apply to
them. A letter the set has not got is still drawn by the font.

- `giongo_trace.py` -> `trace_image`, `sources` (files, folders, ZIPs),
  `build_set`, `save_set` / `load_set`, `register` / `glyph_of`
- `giongo_ui.py` -> the Lettering box beside the font, `import_lettering`
- Stored as a `.typer-lettering.json` beside the images; kritarc keeps
  the paths in `giongoLetterSets`

**A file is the letter its name is.** `ド.png` is the lettering for ド.
Anything whose name is not exactly one character is skipped and counted,
rather than guessed at.

**The tracing is Qt's work.** The mask becomes a `QRegion`, which merges
its runs into rectangles, and that becomes a path; what is left to do is
to drop the points that say nothing (Ramer-Douglas-Peucker) and hand the
result to `giongo_nodes`, where it is an ordinary outline.

**The settings came from measuring, not from taste.** Four glyphs from
three fonts were drawn into images and traced back: at a tolerance of
0.5 px the trace keeps 98.6 % of the shape, and *smoothing it costs ten
points* (88 %) because the handles pinch thin strokes inward. So
smoothing is off by default and kept as an option for lettering that is
meant to look drawn rather than exact.

### Saving: layers, scale, PSD

- `giongo_render.py` -> `LAYER_GROUPS`, `layer_groups`, `render_layers`,
  `layer_pngs`
- `giongo_ui.py` -> `save_zip`, `save_psd`, the size box (1x-4x)

**The ZIP is one PNG per layer, all the same size.** Every group is
drawn on the *scene's* canvas rather than its own, so stacking them in
another program gives the lettering back; a README in the ZIP says so
and names the order.

**The PSD is Krita's own.** The layers are put into a new Krita document
and exported from there, rather than writing the format by hand. Without
Krita it returns nothing and says so.

**No share link.** The original uploads to its own service; there is
none here, and a link to nothing is worse than no link. The settings
already travel as text.

### Font files that are not installed

`QFontDatabase.addApplicationFont`, remembered as paths and loaded again
at the next start.

- `userfonts.py` -> `load` / `load_all`, `forget`, `families`,
  `to_json` / `from_json`
- `giongo_ui.py` -> the `+` beside the font box, `add_font_files`

Qt reads .ttf, .otf and .ttc; .woff is a web format it does not take, so
it is not offered. A file that has moved away since is reported rather
than quietly missing.

### The em is 200 units, not 1000

`giongo_render._REF` is 200: glyph outlines are built at 200 px and
scaled from there. Liquify and the tracing each wrote 1000 into their
own copy of that constant, so **the brush was five times the size its
slider said** and a traced letter came out five times too big beside the
font's. Both are fixed, and a test now holds the three copies together
(`WP.REF == R._REF == TR.REF`, and a brush at 100 % is one letter
across).

The brush's dabs are also laid *along* a drag now, a third of a radius
apart: a hand moves further between two frames than a brush is wide, and
one dab per frame tears the outline instead of dragging it. That only
became visible once the brush was the size it claimed.

### The window: a canvas with tools over it

Laid out like the tool it rebuilds: the lettering fills the left of the
window, the settings stand beside it, and the tools sit in a row over
the canvas with a line under it saying what this tool does.

- `giongo_ui.py` -> `set_tool` / `tool` and `tool_btns`, `_refresh_legend`,
  the canvas height in `_place_blocks`
- Four tools, one at a time: **Move**, **Liquify**, **Points**, **Erase**.
  The switches inside the Liquify and Points sections and the buttons on
  the bar are the same state, whichever is used

**The window never takes the panel out of its scroll area.** It did,
in the close event, and Krita died of it twice:
`QScrollArea::ensureWidgetVisible` reading from address 4, under
`QScrollArea::takeWidget`, under `QWidgetWindow::handleCloseEvent`. The
scroll area now holds a plain widget for its whole life and the panel
sits in that, so docking back reparents the panel out of something with
no scrolling machinery to trip over. PyQt on this machine survives the
old call, so the test cannot reproduce the fault - what it does is open
and close the window three times, which would take the suite down with
it.

**The canvas gets the height outright.** It used to be one widget in a
column of widgets and ended up as tall as its own size hint - 200 px in a
820 px window. In a window it now takes 45 % of the height (and never so
much that the line of gacha buttons under it is pushed out); in the
docker, where the column is narrow, nothing changes.

**Three controls in the fill section sat on top of each other** - thicken
on the pattern button, the outline rows on the pattern scale - since
1.21, in every docker. The row numbers are names now (`_R_THICKEN`,
`_R_OUTLINES`, ...), so the next control added cannot land on somebody.

### Wiping parts away

The fourth tool: drag over a letter and what the brush touches is gone.

- `giongo_ui.py` -> `erase_step`; `giongo_render.py` -> `_ring_cut`
- `giongo_nodes.py` -> `rewind`, `signed_area`, `holds`, `reverse`

The letter is opened for point editing first (so it has an outline of
its own), and the whole step of the drag is taken off at once as a line
with round ends - a fast drag leaves a stroke, not a row of bites. The
outline that is left is an ordinary set of nodes, so the points can be
tidied up afterwards and one undo takes the whole stroke back, the
opening included.

**A hole has to run the other way round.** Qt hands back a path from a
boolean operation to be filled *odd-even*; an outline of nodes is drawn
with the *non-zero* rule, like every font's. Drawn straight back, the
bite came out filled solid again - measured: 11236 px instead of 9356.
`rewind` turns every ring that sits inside an odd number of bigger ones.
Which ring sits inside which is asked of a *point of* the ring, not of
its middle: a box and the hole cut in its middle share a middle, and
asking about that turned both of them round, which changes nothing.

### Picking a font by looking at it

`FontPickDialog`: the installed families, each row drawn in its own font
with the sound effect itself as the sample, a search box over them, and
the type's own font as the first row. At most 400 rows at a time - with
a few thousand families the list is of no use until it is narrowed down,
and the line underneath says how many are still hidden.

The docker tab says in one line that this works best in its own window,
beside the button that opens it.

### Laid out like the tool it is modelled on

The web tool (MIYADAIKU's 擬音ジェネレーター)
is easy to understand at a glance and ours was not, although it had the
same settings in it. The arrangement was the difference, so the
arrangement was rebuilt - measured off the live page, never copied from
it. **No code, markup or styling of theirs is in here. Only the idea and
the arrangement.**

**A slider is a cell, not a row.** Name and value on one short line, the
rail under it, three cells side by side (`_slider_cell`,
`_slider_strip`). That one change is why nine panes of settings now fit
in the height of a window; the old label / rail / number row needed a
column of its own and a lot of scrolling.

**The stage is a column of its own.** The tool in hand and the letter
size above the canvas, what it is drawn on under that; below the canvas
the tool's own settings, then the actions, then the row that is always
there (a new shape, Auto, Insert), then the legend. Only the canvas
gives up height when a row appears, so nothing jumps.

**The tool is the switch.** Liquify and Points had a section each in the
settings column with a "turn it on" checkbox, far from the thing they
act on. The brush now lives under the canvas and is only there while the
brush is in hand; `liquify_armed()` and `points_armed()` simply ask which
tool it is.

**Every type on the table.** A strip of chips instead of a drop-down,
with the one that best suits what is typed starred and the others that
would fit marked (`_refresh_type_chips` asks `G.omakase`). The combo is
still where the type is kept - it is just not on screen, so `_on_type`,
`_load_into_widgets` and the saved settings carry on unchanged.

**Eight named panes in two columns**, in the web tool's order: Text,
Letter style, Layout on the left; Intensity, Fill, Outline, Shadow &
motion, Save, Gacha on the right, with the type strip across the top of
both. Each block says which column it belongs in (`_new_block(pref)`), so
the split is that one and not whatever halving the count gives. A narrow
docker stacks them all in one column, as before.

**A roll takes the canvas.** The sheet of options used to appear in the
settings column, six thumbnails in a third of the width, while the canvas
beside it showed the very thing the roll was meant to replace. It now
fills the canvas, three across, with "Gacha picks" and a way back.

**The dictionary opens under the text field** rather than in a window
over the panel: grouped, scrolling, one click to use a sound. The window
is still there for searching a hundred and fifty of them by reading or
meaning, and is reached from inside the list.

**156 sounds in both scripts.** `giongo_dict.py` grew the groups that
kept being missing - explosions and breaking, dread, shock and silence,
water, eating, everyday small sounds - and a Latin half, because a
scanlation sets BOOM and not ドーン. Which script an entry is
in is read off the entry (`is_latin`): a sound written in plain ASCII is
the Latin one, so the table kept the shape it always had.

### Favourites, handles, the clipboard and the category sheet

The rest of what the web tool has and we did not, except the two noted
at the end.

**Favourites** (`giongo_fav.py`, Qt-free and tested). A look you spent an
afternoon on, saved under a name and dropped onto the next sound.
`look_of` takes out the words (`caption`, `caption_pos`) and whatever was
done to *that* one shape (`letters`, `warps`, `nodes`), so a favourite is
usable on any text; `apply` puts the look on and leaves those alone. The
list is capped at `MAX = 24` - past that it stops being something you can
look at - and `from_json` drops anything that is not a name and a look,
because it comes back out of a settings file people edit.

**The handles switch** beside the preview background. The ring, the
arrows and the dots on the path are the point while you are moving
letters and in the way while you are looking at the result. The selection
outline stays either way: it says *which* letter, which is not a handle.

**The settings on the clipboard.** The web tool has a share link; a Krita
docker has no URL to give anybody, so the honest equivalent is the look
as text, to paste into a message or a file. `G.to_json` / `G.from_json`
were already there for it. Pasting something that is not settings says
so rather than quietly doing nothing.

**A category as one sheet.** The ▦ beside a group in the dictionary draws
every sound in it in the look that is in play and writes them out as a
single PNG (`sheet_image`, `save_category`). One image rather than forty
files: a sheet is something you open once and pull from while lettering a
chapter.

**Not rebuilt, on purpose.** The web tool's *page mode* (several SFX
placed on one page, clicked to edit) and its *assets shelf* are its way
of being a page editor. Krita already is one: every insert is a layer,
moved and stacked with Krita's own tools, which is better than anything
a docker could rebuild inside a preview.

### When nothing fills the bubble

A whole panel selected, the size left where it sits for speech bubbles:
1043 x 1537 px of selection and a 52 px cap. The shaper recommended two
long lines lost in the middle of it, which is nothing like what a
letterer would set.

Measured, not guessed. Four of the terms stop telling the candidates
apart at the same moment:

    k  px  score | size  fill  aspect  bal  step | phr  tgt
    2  52   1.85 | 1.00  0.01   0.001  0.98  1.00 | 0.00 2.20
    3  52   1.54 | 1.00  0.01   0.035  0.97  0.94 | 0.00 2.20
    4  52   0.95 | 1.00  0.01   0.173  0.89  0.64 | 2.00 2.20

`size` is 1.00 for every candidate because the cap binds for all of
them. `fill` is 0.01 for every candidate because the curve's lower tail
is numerically dead - a block covering 7.5 % of the bubble scores the
same as one covering 3.9 %. The line-count charge was clipped flat, so
k=1 through k=5 were all charged the same 0.55 although the bubble's
proportions ask for 6.7 lines. And what was left paid a two-line stack
1.4 points for an absence: two lines are trivially balanced and have no
step between them to be ragged.

Three changes, none of which can touch a bubble the text can fill:

- **A term with nothing to judge is not worth full marks.**
  `_NO_EVIDENCE` is what a middling real stack earns, and that is what
  balance and smoothness are given where there is nothing to measure.
- **The line-count charge bends past its ceiling instead of stopping.**
  Below the old ceiling it is untouched, which is where nearly every
  real candidate sits; above it, it creeps towards twice the ceiling, so
  a block with nothing like the right number of lines is charged more
  than one that is merely off. It is still far too small to be a veto.
  The first attempt softened the charge from zero instead, which also
  made it ~15 % smaller for candidates near the ideal - and that cost
  1.6 points of agreement with 786 finished blocks. Hence the knee.
- **The block's shape takes the weight the fill term is not using.**
  The aspect weight rises from 1.1 as fill falls below `_STARVED_FILL`,
  reaching 3.0 where fill tells nothing apart at all. At and above that
  threshold the factor is zero and nothing changes.

The recommendation for that selection is now a six-line stack - the
bubble's proportions ask for 6.7 - with the five-line one the user had
picked by hand right behind it, and the rankings at sizes where the text
does fill the bubble are unchanged.

**It was measured against finished pages, not against an opinion.** 1238
dialogue blocks from eleven lettered chapters (`bench/`): the
letterer's own line breaking came out first 36.1 % of the time before
this change and 37.9 % after, and in the top three 81.3 % before and
83.8 % after.

### One line too few

The same pages said something the bubbles never would have. Of the
blocks where the letterer's own shape missed the top three, **86 % were
a disagreement about the number of lines**, and in 134 of them the
shaper's pick had exactly one line fewer than the person had used.

Geometry says how many lines of this height the box's proportions imply.
A letterer also breaks for sense, and breaking for sense almost always
means more, shorter lines - so the ideal leans by half a line
(`_SENSE_LEAN`). Against the same 1238 blocks that is worth eight points
of exact agreement: 37.9 % -> 45.9 % first, 83.8 % -> 86.6 % in the top
three.

The sweep is in the constant's comment, with its caveat: a box built
from the letterer's own block is as tall as their line count, so the
measurement flatters counts near theirs. What says the lean is real is
that the sweep peaks at +0.75 and collapses by +1.5 - a circular
measurement would keep climbing. The value is the more cautious 0.5.

And then it was checked against pages that had no say in it. Chapters
78-84 are lettered from before TypeR named its layers, so the extractor
could not see them while the number was being chosen; 859 blocks of
held-out work. Without the lean: 34.6 % first, 74.2 % in the top three.
With it: 40.2 % and 77.1 %. The gain survives out of sample.

**The size is still the real answer for a selection that big.** At 52 px
nothing can fill 1043 x 1537, and the shaper is being asked to pick the
best of a bad set. The sweep: 52 px and 90 px starve, 140 px gives the
five-line stack with 0.36 fill, 200 px gives seven lines with the bubble
full.

### Recently deleted

Deleting a preset was one click with no question and no way back: the
entry left the table and `_save_groups` wrote the table to the settings
file the same instant. Four presets were lost that way, and the only
reason they came back is that an export happened to exist from three
weeks earlier.

Two things now stand in the way.

**The delete action asks**, and names the preset and the character it
belongs to, and says where it is going.

**Everything that leaves the table is kept** (`presetstore.py`,
Qt-free and tested). Nothing watches the delete button: `_save_groups`
compares the table it is about to write with the one it wrote last and
bins whatever is no longer in it, with its settings and the time. One
hook, so it catches the delete action, an import that overwrote a
group, a reset, a rename gone wrong, and whatever is added later and
forgets to tell the bin about itself. A preset whose settings merely
changed is not a deletion; the same preset deleted twice keeps one
entry, the newer one.

**Setup → Recently deleted** lists them, newest first, with the manga,
the character and when they went. Pick one and put it back - where it
came from, leaving everything else alone. A name that has since been
taken again is not overwritten without being asked. The last
`presetstore.MAX` are kept; for anything older there is the export,
which is the archive.

### Which letter you are pointing at

`nearest_letter` answers with a square box around each letter's middle,
front to back. That is the right answer while the letters sit in a row,
and the wrong one the moment two of them overlap - and overlapping them
is half the point of being able to drag them about.

Drag one letter across its neighbour and the box of the letter on top
reaches over the neighbour's ink. Aim at ink you can plainly see and the
brush is pointed at a letter whose ink is somewhere else: either it says
"Nothing under the brush there" over ink, or - worse, because it is
silent - it deforms the letter you are not pointing at. Reproduced: four
letters, the last dragged three quarters of its width to the left; a
point on the third letter's ink with none of the fourth letter's ink on
it goes to the fourth letter, and the dab lands there.

`letter_at` asks the outlines instead, in three steps:

1. the topmost letter whose ink the point is **on**
2. failing that, the topmost letter whose ink is within the brush, so
   the edge of a stroke can be taken hold of and not only its middle
3. failing that, the old box - so a click on the empty inside of an O
   still belongs to the O

The brush, the eraser, picking a letter up, double-clicking one to reset
it and opening its points all go through it now.

### Why liquify felt dead, and what was done about it

Measured first, then changed. The numbers below are from
`test_giongo.py` and the probes it grew out of.

**It stopped obeying the hand.** A cap called `MAX_TRAVEL` stopped a
point once it had moved 1.6 of the widest brush that had ever touched
the letter. A 20 % brush therefore went dead after 32 em units, having
been dragged 267 - dragging five times as far and ten times as far gave
the same picture. The cap was also computed from the *widest* brush in
the whole set, so one dab with a bigger brush somewhere else on the same
letter rewrote the warp already there by as much as a quarter of the em.
It is gone. What it was there to prevent - one dab folding the outline -
is prevented where it happens, by `MAX_PULL`.

**The force slider had nothing in its bottom half.** The dab sat at the
*end* of its step, so the material it was carrying was always a third
of a radius behind the middle of the brush, where the falloff has
already eaten into it; at low force the point fell further behind with
every step until it was outside the brush and stopped moving. Measured
as the share of the drag the middle of the brush takes: 2 / 6 / 17 / 41
/ 100 % at force 10 / 25 / 50 / 75 / 100. The dab now sits at the
*start* of its step, which puts the material under the middle of the
brush, and `FORCE_CURVE` takes out what is left of the lag. It now
reads 14 / 25 / 47 / 82 / 100, and at full force the material goes
exactly where the hand goes.

**A big brush shredded the letter.** How finely the outline was walked
came from the brush: `max(2, min(r/8, 15))`. A 100 % brush walked it
every 12.5 em units - ten pixels at letter_px 160, wider than the
strokes of most glyphs - so the two sides of a stroke got wildly
different movement and the stroke collapsed into a hairline. The brush
a person reaches for to make a big soft bend was the one that gave the
coarsest result. It is a budget of points for the contour now
(`WARP_POINTS`), the same whatever brush is in hand. A frame with a
100 % brush and 150 dabs on one letter measures 8.4 ms, so this cost
nothing worth having.

**Opening the points of a warped letter gave sawdust.** With the finer
walk that is several hundred corners a fraction of a pixel apart. They
are thinned with Douglas-Peucker (`THIN_TOL`), which measures every
dropped point against the chord of the piece as it was, so the
tolerance is a real bound: 377 points become about 150, and the ink
moves by under 2 %. An earlier attempt dropped points by comparing each
to its surviving neighbours; the error piled up and moved the ink by
12 %, which is why it is not that.

**The ring under the pointer was a quarter too big.** The radius is
kept in the letter's own units - that is what lets a warp turn and
scale with the letter it belongs to - and the ring was drawn with that
number as though a letter unit were a scene unit. At letter_px 160 it
is 0.8 of one, and when a layout gives the letters different sizes it
was differently wrong on each. `brush_scene_radius` asks the letter
under the pointer.

**Expand, pinch and the twirls did nothing while the hand was still.**
A dab was only made when a mouse-move event arrived, so the three
on-the-spot tools needed the mouse jiggled. There is a timer now
(`_hold_step`), and it works from the last place the pointer was, so it
follows a slow hand as well as a still one.

**What is still true of it.** A push thins what it carries - a
falloff-weighted translation is not area-preserving, and pushing a
letter further than its own width with a brush its own size will always
wreck it. Measured, a 100 % brush dragged two and a half radii leaves
about half the ink. Untangling the result (`simplified()`) and walking
it more finely were both tried and changed nothing, so the thinning is
the field and not an artefact. Still missing against the tool this is
modelled on: push-left and push-right, the twirls as two named
directions, a brush that works on every letter it covers rather than
the nearest one, and baking a finished stroke so that a long session
does not replay the whole gesture history on every frame.

### Reporting a problem

A bug report is only useful if it says which version, which Krita, which
Qt, and what the plugin was doing. Asking a person to find all that is
asking them not to report it, so "Report a problem…" beside the version
in Setup gathers it.

- `report.py` -> `record()` / `events()`, `build()`, `issue_url()`,
  `save()`, `hook_excepthook()`. Qt-free, so a report can be built and
  tested without a window
- `report_ui.py` -> `ReportDialog`: the report in full, editable, with
  one field for the one thing only the person knows ("what happened?")
- `typer_kr.py` -> the button, and `_set_status(..., error=True)` noting
  every error the user is shown

**Nothing is sent on its own, and nothing is collected that the person
is not shown.** The window holds the whole report; from there it goes to
the clipboard, to a file, or to a prefilled issue in the browser. Three
doors because not everybody has a GitHub account.

**What the plugin noticed** is the part a person cannot write
themselves: the handlers that used to swallow an exception now call
`record()` - the preview failing to draw, an insert failing, a file not
saving - and `hook_excepthook` catches what nobody caught at all. Only
the last dozen are kept, newest last, each with the last three frames of
its traceback.

**The link is trimmed, and says so.** A URL does not carry an arbitrary
amount of text; the body is cut to fit with a line saying the full
report is on the clipboard, rather than quietly arriving half-written.

### What made the Giongo tab slow

Three separate things, all measured rather than guessed, all fixed.

**Thicken and outline are the same operation twice.** Both grow the
letter outward by a round offset in page coordinates. The outlines were
stroked onto the *already thickened* letter, and Qt had turned that
letter's own outline into some 3,500 segments, so each
`createStroke(...).united(...)` cost 20 ms - per outline, per letter. Two
round offsets are one offset of their sum (a disc of radius a plus a disc
of radius b is a disc of radius a+b), so the bands now grow out of the
untouched letter by `thicken + width`. One frame with two outlines and
thicken 2: **1352 ms -> 33 ms** (MS Gothic), 428 ms -> 20 ms (Bangers).
The pictures before and after differ by less than a pixel at the
anti-aliased edge, which is Qt flattening the round joins of one big
offset slightly differently from two chained ones.

**A letter's shape does not depend on where it sits.** `letter_shapes()`
builds it at the origin and the caller moves it into place; `grown_band()`
does the same for the bands around it. Both are cached on everything the
shape depends on - character, font, size, angle, shear, pen, thicken -
and *not* on the position, which is exactly what a drag changes sixty
times a second. Dragging a letter: **23 ms -> 2 ms** per step, and the
letters that are not being dragged cost nothing at all.

**A drag has to draw while the hand moves.** `_schedule` restarts a 90 ms
timer, which a moving hand never lets expire, so the preview only caught
up when the drag stopped and the letter jumped at the end. A drag goes
through `_schedule_live` instead: draw at once, at most every 40 ms, and
the last step always lands through a short single-shot timer.

**And the window would not fit.** Popped out, the panel's minimum height
is over 1100 px and the window took it as its own, which is taller than a
1080 px screen: the window could not be made shorter and sat with its
bottom edge under the desktop. It holds the panel in a `QScrollArea` now
(minimum height 85 px), and `_restore_geometry` finally does what its
docstring always claimed - clamps the remembered geometry into the usable
area of the screen it will appear on.

Measuring this needed real fonts: with `QT_QPA_PLATFORM=offscreen` on this
machine Qt reports **no font families at all**, every glyph comes out
empty, and anything that counts ink or walks a contour measures nothing.
The Giongo tests run both ways now, and the handful of checks that need a
glyph say so.

### Noise lines

The edge of the lettering, walked again by a hand that wanders and lifts.
Not Shake (whole copies of the word, offset) and not a pen (the stroke
itself): this follows the contour that is already there, which is what
makes hand-inked SFX look drawn rather than typeset.

- `giongo.py` -> `noise_lines` (0-4 passes) and `noise_amp` (how far the
  hand wanders, % of the letter size); Roughness widens the hand in
  `effective()`
- `giongo_render.py` -> `sketch_path` / `_resample`, and the `"noise"`
  layers added after the fill
- `giongo_ui.py` -> two sliders and the hand to draw with, under Shake

**A damped walk, not fresh noise per point.** An offset drawn anew for
every point is a jagged fringe; a hand drifts and comes back, so the offset
keeps 72 % of itself and adds a little. **Resampled first**: the contour as
Qt flattens it has long straight runs and crowded corners, and the wobble
has to be evenly spaced to read as one hand, so the outline is walked at a
steady step and jittered along its normal. It is flattened four times
larger and divided back down, or the curves return as visible straight runs
at the size the letters are actually drawn. And **the pen lifts**: without
the gaps it is a closed loop around the letter, which reads as a second
outline rather than as ink.

**Three hands** (`NOISE_STYLES`, `NOISE_LOOK`): hand-drawn keeps 72 % of
its last offset and lifts seldom - a line somebody drew; a dry brush lifts
four times as often and is a touch wider, so it breaks into scratches; fuzz
barely damps at all, steps finer and is drawn at half the width, which is
the fringe rather than a line. One table of five numbers, no second
algorithm.

The passes go on the outermost silhouette, so they hug the edge the reader
sees and not the glyph hidden under the white outline. They are line layers
like Shake, so SVG and the vector insert get real strokes.

### The shadow had no switch

Everything else in the SFX panel can be switched off: an outline has a box
each, the decorations and the noise lines have an "off" in their list. The
shadow could only be turned off by landing *two* sliders on exactly zero --
and the offset rail holds 161 positions over -40..40 in a docker about
110 px wide, so zero is one pixel of it and the half-step either side still
draws a shadow.

The model was never the problem, which is worth saying because it was the
first place I looked: with both offsets at zero the scene holds no shadow
layer at all (measured on the `pop` type: 24 shadow layers, then 0). So the
fix is a switch, not a renderer change.

It is derived, not stored. The box reads `shadow_dx or shadow_dy`, so a set
saved before it existed -- or shared by somebody else -- says what it says
and the box agrees with it; there is no new parameter to migrate and no way
for the two to drift. Off remembers where the offsets were so back on is the
same shadow rather than a default nobody chose, the way the docker's second
outline toggle does it, and for the same reason: zero *is* off here, so
something has to hold the number zero replaced. The colour and the extrusion
grey out with it; the two offset rails never do, because they are the shadow
and a slider going dead under the hand mid-drag is its own bug.

### Negative, a dakuten button and a caption

Three small things the drawn lettering needed in practice.

- `giongo.py` -> `"negative"` in `FILL_MODES` with `neg_pad`; the combining
  marks in `tokenize` (`_COMBINING`); `caption`, `caption_pos`, `caption_size`
  with `R_CAPTION_POS`
- `giongo_render.py` -> the negative branch in `build_scene`, and
  `caption_path` / `place_caption`
- `giongo_ui.py` -> the dakuten button beside the text field, the caption row
  (field + where) and the caption-size slider

**Negative is a shape, not a colour.** The letters are united, grown by
`neg_pad` into one plate in the fill colour, and the letters themselves are
then set in white on top of it. That way the hole is exactly the lettering,
with the bends, the shear and the per-letter edits already in it, instead of
a second set of glyphs that could drift.

**A dakuten the font never drew.** ア゛ and ン゛ are standard manga: the mark
on a letter that has no voiced form, so no font has a glyph for it. The two
combining marks (U+3099 / U+309A) are attached to the token before them in
`tokenize`, so the pair is laid out, bent and edited as *one* letter. A mark
with nothing in front of it stays a letter of its own rather than vanishing.

**The caption is not lettering.** A small "BOOM" under a drawn ドカーン, or a
reading beside a kanji effect, is set plainly: no wobble, no gacha, no
per-letter edits, no gradient or tone. It is placed last, against the
bounding box of everything already drawn, so it never collides with the
effect however far the letters were pushed around; the gap grows with the
caption's own size, not with the effect's. It gets the first outline if there
is one, for the same reason the lettering does: it has to stay readable on
dark art.

### The one thing a new installation is told

A docker teaches itself by being looked at. Every button says what it is
when you hover it; the one thing in TypeR that cannot be seen at all is
that it answers to the keyboard, from anywhere in Krita, canvas included.
Somebody who never opens Setup never finds out, and the feature might as
well not be there.

So a brand-new installation gets one short window at its first start, and
never again. **Ctrl+Space** is the example it gives, and that is not a
coin toss: it is the only key that is already true on a fresh install.
The outline keys need a text layer, and the preset keys need presets that
do not exist yet. A greeting that demonstrates something which does not
work yet is worse than none.

The slot was free and had been kept free on purpose - `_whatsnew_baseline`
declines to greet a first-time user with release notes - so this is not a
window on top of another one, it is the window that moment was saved for.
`_startup_notices` shows one or the other, never both.

Three decisions worth keeping:

- **Three lines, two buttons.** The first start is also the moment of the
  least patience. One of the buttons goes straight to the hotkey list, so
  the window answers "how do I make my own" by showing the place rather
  than explaining it; `show_keys_panel` finds that panel wherever it has
  been dragged, collapsed or detached to.
- **It waits for a canvas.** Krita opens on a start screen: no document,
  and no docker on screen either. Shown there, the greeting floated over
  nothing and its button switched a tab nobody could see - the switch had
  happened, and only turned up later when a document was opened. So
  `_startup_notices` checks `_notices_ready` and stays pending until
  `canvasChanged` calls it back. A canvas is not enough on its own: the
  next thing measured was the greeting landing on top of the *Create new
  document* dialog while it was being filled in. The check also wants no
  modal dialog waiting for an answer and Krita in front - taking the
  focus while its owner is in another application is not a greeting.
  Nothing calls back when a dialog is merely closed, so a pending notice
  re-arms its own timer and looks again.
- **Recorded when it is shown, not when it is decided.** Those are far
  apart in time now, and a session that never opens a document must not
  silently eat its own greeting. It goes up through `_show_greeting`, a
  seam like `_confirm`, because headless a modal dialog is an access
  violation and the tests have to be able to answer it.
- **Its own setting.** Switching the update notice off must not silence
  the greeting, and an update must not bring it back.

There is one deliberate escape hatch. Everyone who already has TypeR
counts as an old hand and is never greeted - which would make this the
one thing in the plugin nobody who has the plugin can ever see, and so
the one thing nobody can check. Writing the word `again` into the setting
asks for it once more:

```python
Krita.instance().writeSetting("typer_kr", "greeted", "again")
```


### Colour, pattern or gradient - one window

The colour dialog is where somebody goes when they want the text to look
different, and for a long time the only thing it could offer was a
colour. The pattern generator was a window away, inside a panel most
people never open, and the gradient was a checkbox inside that. Ctrl+Alt+C
now opens a chooser with three tabs, and the rule is the only one that
needs no explaining: **the tab you are on is the fill you get.** Nothing
is combined - picking a colour drops the pattern and picking a pattern
drops the colour, because a window that allowed both would only raise the
question of which one wins.

Neither half is rebuilt. The colour tab is Qt's own dialog with its
buttons turned off and its window flag cleared, so it is the same picker
down to the custom-colour row. The other two are `PatternGeneratorDialog`
embedded twice with its gradient switch fixed - once off, once on -
because a pattern and a gradient are the same controls answering a
different question, and two panels that disagree about one checkbox are
cheaper than a third implementation of both. `embed()` hides what only a
window of its own needs, caps the preview (it set the height of every
other tab, and a colour picker under 300 px of nothing looks broken), and
takes the gradient-only "smooth" fade out of the pattern list.

Two things had to be true before any of this meant anything.

**The text fill had been switched off.** The preview skipped it on
purpose - "patterns apply only to hand-made selections" - and neither of
the two `insert_text_layer` calls ever passed `fill_pattern`, so a
pattern fill for the text could not reach the canvas at all. The
machinery was all there, down to `_insert_vector_clip_pattern`, with
nothing connected to it. Both ends are wired now, and the fill the user
picked by hand is deliberately outside the pattern *experiment* switch:
it was asked for in so many words rather than turned on in a panel.

**A gradient would have tiled.** For text the pattern is painted with
`_scaled_pattern_brush`, which repeats - and a gradient is one picture of
a fade, so repeating it is a stripe pattern, not a gradient. `_fill_brush`
picks `_fit_pattern_brush` instead when the fill is stretched: the tile is
laid over the text's own bounding box once, which is what makes "dark at
one end, light at the other" mean the words. The flag rides along as
`fill_stretch` through the preview, the raster insert and the vector-clip
insert, which are the three places the fill is painted.

A pattern or gradient fill cannot be a Krita vector paint, so the text
comes in as pixels and stops being editable - the same as a pattern-filled
or soft outline. Both tabs say so under the preview, which is worth
knowing before the insert rather than after it.


### TextShapR picks the size itself

The cards were always fitted - `shape_candidates` has always returned the
largest size each arrangement fits at - but the cap was "Max size" in the
Type tab. Set it to the size you usually use and every roomy bubble gets
exactly that and never more; set it high and it stops being a size you
chose. So the cap now comes out of the bubble, and the button is on by
default. Off, it is the old behaviour exactly.

**The box is the whole point, and it is not the bounding box.** A
balloon's corners are outside the balloon, and the largest size that fits
a bounding box is a very different number from the largest size that fits
the balloon in it. `L.inner_rect` takes the largest rectangle that fits
inside the selection, read from the silhouette TextShapR already samples
(`_sel_shape`'s twenty width fractions, largest-rectangle-in-a-histogram
over them); without a silhouette a round selection falls back to the
ellipse's own inscribed rectangle, `w/√2 × h/√2`.

That is measured, not reasoned. Four chapters of the user's own series
came back genuinely cleaned, which gives 240 dialogue blocks where both
the bubble and the size a letterer settled on can be read - see
`bench/README.md` for how. Fitted to the bubble's bounding box, the size
comes out half again too big (the person's own size was 0.62 of it as a
rectangle, 0.67 as an ellipse). Fitted to the largest rectangle inside
the balloon: **1.00**, and it stays 1.00 for a single word as for
fifteen.

What the data would not give is a tighter rule. Padding, the shape handed
to the fitter and keeping the person's own line count all shift the median
and none of them tightens the spread - about half the blocks land within
15 % whichever is chosen. Agreement rises with how much text there is (68
% within 15 % at eight words or more, 30 % for a single word), which is
what you would expect if the rest is the letterer rather than the model.
So there is no fudge factor in the code: the fit into the right box is the
answer, and the person still overrules it.

**And it only runs when the selection says what the room is.** That is
the part the first version got wrong, in the way these things get found:
it was tried on a page and the lettering spilled over the balloon's
sides. A rectangle dragged loosely round a balloon says "somewhere in
here", not "fill this" — measured on the same 246 bubbles, fitting to
that rectangle gives 0.62, half again too big, while an elliptical
marquee on the balloon gives 0.88. So `_shaped()` lets the automatic
size run for an elliptical or freehand selection (or one whose sampled
silhouette is narrower anywhere than 0.92 of its box) and leaves a plain
rectangle on the old "Max size" cap.

Reading the balloon out of the page instead was tried twice and both
ways dropped, which is worth recording so it is not tried a third time.
A flood fill from the middle of the selection walks straight over the
balloon's rim: at any grid coarse enough to run on every keystroke the
rim is about one cell, and closing the mask so the lettering inside does
not wall the flood in is exactly what bridges it. BubblR's own detector
finds nothing in a selection-sized crop of a *cleaned* page — it wants
text inside a balloon before it will call it one, and an empty balloon
has none (1 found in 246).

`AUTO_SIZE_MAX_PX` is a ceiling nothing in the measurements asked for. It
is there for the case with no selection at all, where the "box" is the
whole page.

A size a caller passes by name still wins - that is the batch asking for a
specific bubble - and Match still caps at the last inserted size, so a page
stays even.


### Getting the size right in a batch

Three changes, each measured before and after against 246 finished
balloons (see `bench/README.md`). The number below is the letterer's own
size divided by TypeR's: 1.00 is the same size.

**The room is now measured by where the width is, not only how much.**
`_sel_shape` reported a width per band, and a width does not say where
it sits - two rows equally wide but offset share less than either, and a
rectangle needs the same x in every row it spans. It now reports the
**x-span** each band offers (the longest run of each of its rows,
intersected), and `inner_rect` takes `spans=`. The room it claims goes
from 7 % too wide to exact, and the size from 0.89 to **1.02**.

**Padding has two axes.** `fit_text` took one `pad_frac` and applied it
to both; a letterer does not work that way. A beginners' guide asks for
30 px at the sides of a round balloon and 60 px above and below, and 222
finished balloons here come out at 4.0 % and 7.5 % of the page width -
the same 1:2. `layout.pad_pair` accepts one number or a pair, every use
of it takes the pair, and the defaults are the swept ones:
`PAD_SIDE_DEFAULT = 4`, `PAD_UPDOWN_DEFAULT = 24` - median exactly 1.00,
49 % of bubbles within 15 %, where 12 % both ways gave 1.03 and 45 %. A
style saved before the split has one number and gets it on both axes, so
nothing already saved changes.

**A batch run chooses the size itself.** The card grid has auto size off
because a rectangle dragged round a balloon says nothing about it - but
a mark in a batch carries the balloon's own silhouette, which is the
case the 1.00 was measured for. Setup → *Batch picks the size from the
balloon*, on by default; an unshaped mark still falls back to Max size
on its own.

One thing measured and **not** done: wrapping the lines to the
silhouette as well comes out at 0.76, a third too big. A letterer does
not fill a balloon to its rim, so letting lines use the full width at
mid-height fits more text per line and so a bigger font. The shape is
right for how the text wraps and wrong for how big it is.

### Advanced: a line at a time

Simple mode letters a page in one style, which is the ordinary case.
**Advanced** widens the same window by one column and lets a line be
given its own **font** or **preset** - for the page that needs three,
without putting the controls for it in front of everybody who does not.

The column is built either way and only shown or hidden, so switching
back and forth costs nothing and the choices survive being hidden:
somebody who turns it off to look at the page has not thrown their
three fonts away. A line that has a style of its own is marked in the
list with a dot, because the list is where you look to see what the
page will do.

`↓ Give every line this` copies the selected line's style to all of
them, and `Back to the page's style` takes one line's away.

**The column holds the real panels, on loan.** Not a font list and a
preset box built to look like them - the actual TextShapR panel and the
actual style/font panel, taken out of their tabs for as long as the
column is open and put back afterwards (`_batch_lend_panels` /
`_batch_return_panels`, which reuse `_move_panel_to_tab` so they land
where they belong and in the right order). A rebuilt shaper would be a
second copy of everything that holds the state, and the two would drift
apart the first time one of them was used.

So the shape cards, the mode buttons, the line-break editor, the font
search, the presets, the keybind and the colour are all there, because
they *are* there - one set of controls, lent to whoever needs them.

**Clicking a line moves the docker, not just the list.** The shaper
fits whatever the docker calls the *current text* into whatever the
*selection* is - which is how it works everywhere else, and the reason
it is worth borrowing rather than rebuilding. It also means a click in
the window's own list moved nothing it could see: the cards went on
showing the line before. `_batch_show_line(unit, box)` sets the
docker's current line, selects the balloon that line is paired with, and
refreshes the shaper, so the cards are for the line **and** the balloon
the plan is actually going to use.

Selecting that balloon looks exactly like somebody drawing to the mark
watcher, so what it would have seen is written off as already seen. The
box is a mark the watcher already knows, so nothing is lost by that.

**They act on the selected line.** The docker reports every font or
preset change while the column is open (`_batch_watch_style`), and the
window books it against the line that is selected rather than the page.
Moving to another line shows that line's own style; moving to one that
has none shows the page's. Setting a line back to exactly the page's
style drops its entry again, so "has a style of its own" never means
"happens to match". Showing a style is not picking one - a flag keeps
the two apart, or every line you looked at would inherit the last.

Nothing new carries it to the page. The run already had the channel:
`_bp_style`, one entry per box, applied for the length of one bubble by
`_bp_apply_row_style` and put back afterwards - which is what the Batch
tab's own per-row style columns have always used. `insert` now takes
`(pairs, styles)`, one style per pair in the same order, and simple
mode sends `{}` for every line.

The panels go back whichever way the window ends: the switch, Close,
Insert, or the X - `closeEvent` and `done` both pass through the same
handing-back, because a panel left inside a closed window is a panel
nobody can reach again.


### A wand click on a double balloon

Two balloons joined at a waist are one connected shape, and "one mark,
one line" cannot see that it is two. The shape can: the join is
narrower than either lobe. That arithmetic has been in `bubbles.py`
since the detector was written (`find_waist`, `split_at_necks`, for
"joined double bubbles") - it had simply never been pointed at a
selection. `_pieces_of` now runs it on every region a selection yields,
so one click on a double balloon comes back as two marks, split at the
waist. `split_necks=False` turns it off, and a single balloon is left
alone.

### As many outlines as you want

There were exactly two, called `outline` and `outline2`, carried as four
separate arguments through every insert path. Two is a number somebody
picked, not a number the problem has: a heavy SFX wants three or four
rings, a caption wants none.

The shape of it is a **list**, innermost first, and the two old fields
are its first two entries - so every style, preset and saved page keeps
working, and `outlines.to_legacy` hands the inner two back to anything
that still only knows about a pair. `outlines.py` is the arithmetic
alone, Qt-free and testable: what counts as a ring (a colour and a
width above zero - a 0 px ring is not a thin ring, it is no ring), and
the drawing order.

The order is not the list order. Each ring is a copy of the whole text
stroked at its own width, laid over the one before, so the **widest goes
down first** or it buries the ones inside it. `draw_order` sorts by
width, stably, because two rings of the same width have no right answer
and surprising somebody is worse than either choice.

All four places that draw text now take the list: the vector insert
(`_build_svg`), the raster insert (`_render_text_raster`), the live
preview and the TextShapR cards. The ceiling is `MAX_OUTLINES = 16` -
far past anything lettering needs, and there so a typo in a spin box
cannot make a file nobody can open.

**In the window, under the tabs rather than as one of them.** The tab in
front says what the letters are made *of*; the rings sit around them
whatever that is. Making it a fourth tab would have broken the one rule
the window has. Each row is a colour, a width and a way to say no, and
`+ Another outline` starts the new one wider than the widest - starting
them all the same width makes the first few additions look like nothing
happened.

The docker keeps only rings three and up (`_extra_rings`); one and two
are the Style tab's own widgets, which stay the truth for themselves.
Two copies of one answer is how they drift apart.


### What a new installation starts with

Ten tabs on the first morning is the loudest single reason this gets
called harder to use than the tool it is modelled on. A fresh
installation now starts with **Type, Style, TextShapR, Fonts and
Setup**; BubblR, Batch, SFX, Swap and Giongo wait behind their ticks in
Setup, next to the ones that were already waiting there (balloon tools,
patterns, kinds of text).

Nothing is removed and nothing is hidden - the ticks are in the same
place they always were, and each is one click.

Turning a default off is invisible to whoever set it by hand and brutal
to everybody else: tabs used for months would simply be gone after an
update, with nothing saying why. So `_keep_old_tab_defaults` runs before
anything reads those settings, and for an installation that has used
TypeR before it **writes the old answer out explicitly**, which is what
that installation would have said if anyone had asked it. A fresh one
has nothing written and gets the quieter start. `tabDefaultsV3` records
that the question has been asked, so turning a tab off afterwards sticks.

Which installations count as "has used TypeR before" is the same
evidence the release notes and the first-run greeting go by
(`_USED_BEFORE_KEYS`), now behind one `_used_typer_before()` instead of
the same loop written out twice.


### The page run, in front of the page (Ctrl+Alt+B)

Work in progress; the layout is a probe waiting on a sketch. What is
settled:

**Which page you are on.** `_current_page_label()` reads the script
cursor, which is where you were last *reading*, not where you are. The
file name is the only thing the document and the script have in common,
so `langpair.page_number_from_name` reads it (`page_009.png.kra` → 9,
`ch90_p05.png` → 5 because a number called a page beats any other,
`cover.png` → nothing) and `page_label_for_name` looks that number up
among the script's own page labels.

It needs an offset, and the offset cannot be derived from one file: a
chapter whose files start at `page_000` and a script whose first page is
"Page 1" differ by one, a cover that is not in the script shifts it
again, and nothing in either place says so. `page_offset_guess` takes the
whole folder and picks the shift that explains the most files, ties going
to the smallest and 0 winning any tie. The window shows what it decided,
the dropdown corrects it, and a correction is stored as the shift rather
than as that one page - a chapter is off by the same amount throughout.

**Marking is the selection you already have.** Draw round a balloon,
hold Shift, draw round the next: Krita has one selection with several
parts, and `bubbles.regions_from_mask` has taken such a selection apart
since the Batch tab was built. What is new is that nothing has to be
"added" first - the window reads the selection when it is opened or when
you ask it to.

**Two balloons that touch.** The first thing that went wrong in real use:
nine balloons marked, seven marks found. Two pairs of balloons touched,
and a finished selection cannot say otherwise - once both are selected
they are one blob of pixels, and one line would be set across both. The
information is not hidden in the mask, it was never in it.

It is in the *making* of the selection, though, so it is watched: every
400 ms the selection is read, and `bubbles.track_regions` keeps what is
already known and looks for new ground only outside it. Each stroke is
therefore its own mark, and marks that have since run together keep
their own extent. A mark is dropped when less than `ALIVE_FRAC` of it is
still selected - a single cell would not do, because two marks that
touch share a sliver and one of those would keep a mark alive after its
balloon had been deselected.

**A mark outlives the selection that made it.** This was got wrong first,
and a video of the tool this is modelled on settled it: there, each
balloon is drawn as its **own** selection - no shift, nothing
accumulating - and its counter still climbs *2 selections, 4, 5, 8*. It
remembers each one as the next replaces it. Dropping a mark whose ground
is no longer selected, which is what `track_regions` did, would have
thrown away every balloon but the last.

So marks are kept (`keep=True`), deselecting everything does not clear
them, and `Start over` is the deliberate way to empty the list. Insert
empties it too, the way that counter disappears when you paste. The
price is that a marquee drawn by mistake stays as well, so a right-click
on a mark throws that one away.

That also removes the reason the two-balloon merge happened at all: it
only arises from shift-adding everything into one selection, which was
never how this was meant to be worked. One balloon, one selection, next.

**The watching belongs to the docker, not to the window.** It was in the
window first, and that was wrong in a way the first real test showed in
one line: the window reported *"nothing seen while you were marking"*,
because by the time anybody opens a window about the marking, the
marking is finished. The only moment the difference exists is while the
selection is being drawn, which is before there is any reason to open
anything. So `_start_mark_watch` runs from the moment the docker does,
resets when the open document changes, and pushes to the window if one
happens to be open. The window reads the marks; it no longer finds them.

The window says which of the two it got - *"3 of them seen while you
were marking"* against *"nothing seen while you were marking"* - because
that one line is the difference between a limit and a bug, and without
it the two look identical from the outside.

The cost was measured before it was built: a page-sized selection
(1920 × 2756) takes about 0.2 ms to see it has not changed and about
25 ms to take apart when it has, so the watching is a few per cent of one
core while somebody is drawing and nothing at all while they are not. It
can be switched off, and the marks are then whatever one look says.

What watching cannot do is undo one stroke that was drawn across two
balloons, or recover a selection made before the docker existed. For
both there is **Split a mark**: switch it on, click the join, and
`bubbles.split_box` cuts across the mark's longer side - which is the
way two balloons that merged are almost always stacked. A click outside
the mark, or so near an edge that one half would be a sliver, does
nothing. The watcher is told, so its next look does not hand the merged
mark straight back.

**The detector, doing only what it is better at.** You know which
balloon you meant; a detector knows where a balloon stops. So *Find the
balloons* in the window never makes a mark of its own. It may do exactly
two things:

- `bubbles.split_by_detection` **divides** a mark that holds two
  detected balloons, cutting at the middle of the gap between them, and
  each part takes the `kind` of what was found in it - so an SFX caught
  inside a sloppy marquee stops eating a line of dialogue.
- `bubbles.unmarked` **points at** a balloon no mark covers. Those are
  drawn dashed on the page, and a click takes one as a mark. This is the
  difference between "7 marks but 9 lines", which is true and useless,
  and two balloons with nothing on them, which is a place.

Both report themselves in the verdict - *"1 mark divided, because two
balloons were in one"* - rather than happening quietly.

What it is told lives in **Setup → Bubble detection**: the AI folder,
which detector, which model, the two confidences, tiling. Those settings
used to be read off the BubblR tab's own widgets, which put the settings
of a feature inside a tab that is off by default, and left the batch
window - which has no such widgets - unable to ask for the same thing.
They are read from where they were always stored (`bpModel`, `bpConf`,
`bpSfxConf`, `bpTile`, `bpBackend`, `aidir`), both places write them,
and `_sync_ai_widgets` puts the written answer back into whichever
controls exist, with signals blocked so one does not set the other off.

**The balloon's own shape, kept.** A magic wand hands over the balloon's
real silhouette and a bounding box throws it away - the batch then fitted
the text to an oval drawn round the box, which is a guess about something
it had been told exactly.

Everything downstream (the fitter, TextShapR's profile, the insert) reads
the **selection**, never a box. So `bubbles.crop_mask` keeps the
selection's own bytes with the mark, and `_select_box` writes them back
when that balloon's turn comes. The existing `shape="ellipse"` →
`"outline"` path then finds a real profile and follows it, without any of
it knowing where the shape came from. A plain rectangular marquee has no
shape to keep, and falls back to the oval exactly as before.

Splitting a mark slices the silhouette with it (`_slice_mask`), because a
half that lost its shape would be back to the oval - which is the thing
this was for. The bytes are dropped from the boxes sidecar, which is JSON
and has no business holding a megabyte of mask.

**Looking before writing.** `bubbles.batch_check` is the list of ways a
run can be wrong that can be seen without reading the picture. Each is
reported, never fixed, because the fix is somebody looking at the page
and a check that silently rearranged things would be the worst of both:

- `count` - as many marks as lines? An off-by-one here puts every line
  after it in the wrong balloon, which is the worst thing this can do.
- `overlap` - two marks on one balloon (a marquee drawn twice).
- `giant` - one mark far bigger than the rest: two balloons that touch,
  caught as one, which would set a line across both.
- `tiny` - one far smaller: a slip of the mouse that would eat a line.
- `done` - a line already typeset, so probably a second run.
- `empty` - a chosen line with no text.

The numbers are drawn on the page itself, because an order that is wrong
is obvious there and invisible in a list of coordinates. SFX marks take
no line, so they take no number either. Nothing new writes to the page:
Insert fills in the same two fields the Batch tab fills in and hands over
to the run that already exists, with its confirmation, its per-bubble
tick and its single undo.

The window is **modeless** on purpose - the marking happens on the canvas
while it is open, and a modal window would block the very thing it asks
for.


### Where two SFX letters overlap

Reported as a bug: with some fonts the white outlines "meet and cancel
each other out", leaving white channels cutting through the black.

They are not cancelling. Where two letters overlap, outline mode `letter`
gives each letter its own stack - outline, then fill - and draws the
stacks one after another, so the nearer letter's outline lands on top of
the letter behind it. That is the cut-apart look American comics use, and
it is what `letter` is for. `merged` draws every outline first and every
fill after, and the group becomes one shape with one outline round it.

It only shows up with some fonts because it needs letters that touch at
all. A narrow font at normal spacing never overlaps; a wide or slanted
comic font overlaps almost always, and so does anything with the spacing
pulled negative.

The dropdown has always been there (Giongo tab → `Konturen`). What was
missing was a standing answer, because this is a habit rather than a
per-word decision: **Setup → SFX: merge the outlines of overlapping
letters** (`giongoOutlineMerged`, off by default) is what a new sound
effect starts with. The dropdown still decides it for the word in hand,
and flipping the setting applies it to the word on screen straight away -
a preference that only promises something is hard to believe.

`apply_type` now keeps `outline_mode` across a type switch, next to the
seed and the pattern tile. No type sets it, so there was nothing to keep
it for except putting the cut-apart look back behind the user's back.


### Copying a screentone you can see

A dot screen out of a real page was measured: the dots sit 11.3 px apart
on the diagonal, which is a 16 px square grid with a dot at every corner
and every centre, and the tone - the share of the paper the ink covers -
is about 40 %.

The generator could already draw exactly that grid. It is the one thing it
has always been good at: `dots` puts a dot in the middle of the tile and a
quarter at each corner, which *is* the 45 degree screen every printed tone
uses. What it could not do was let you say so.

Two reasons, both now gone.

**`size` meant the radius.** For a stripe `size` is the stripe's width; for
a checker it is the cell's width; for a dot it was the radius, so `size 8`
drew a 16 px dot. Nothing said so. Anyone matching a tone they had measured
typed in the number they measured and got a pattern twice as coarse, and
from there it is guesswork. `size` is now the dot's width, like everywhere
else, and the period is `size + gap`, like everywhere else. That screen is
`dots`, size 8, gap 8.

**Nothing said what came out.** The preview shows what a pattern looks
like, which is no help at all when the question is whether it is *the same*
pattern - two screens of different pitch at the same tone look alike at a
glance, and the same screen at two tones does not. So the panel now prints
the two numbers underneath: `Kachel 16 px - 39 % Ton`. Both are things you
can measure off a page: the spacing with a ruler, the tone by eye against a
tone chart.

`imgfx.ink_fraction(img, fg, bg)` is the tone. Each pixel counts by how far
it has travelled from the paper colour towards the ink, times its own
opacity, so an antialiased dot edge counts as the half dot it is. Tiles
over 64 px are sampled rather than read whole - it runs on every keystroke,
and a percentage does not need a million pixels.

What the generator still cannot draw is in the backlog, not here: tones at
an angle other than 0/45/90, focus and speed lines, radial fades, cloud
grain.


### The patterns you already have, in front of the one you might build

The pattern tab used to open on the generator: eight kinds, two numbers, a
preview. That is right for somebody who wants a screentone that does not
exist yet, and wrong for the commoner case - somebody who made that
screentone last week. Those were two dialogs away behind a button in a
panel most people never open, and nothing in the tab said they existed.

So the tab opens on the shelf now (`patternlib_ui.PatternBrowser`), and
the workshop is one button away:

- **Patterns** - every pattern Krita has installed, read through
  `Krita.instance().resources("pattern")`.
- **Custom Pattern** - the ones you built, imported from a file, or cut
  out of the canvas selection. Krita's own Custom Pattern makes a pattern
  out of what is selected, and that is the quickest way to get a tone off
  a page you are already looking at, so it is here too. The selection's
  *box*, not its shape: a pattern is a rectangle that repeats, and a tile
  with the outside of a lasso punched out would tile into a grid of holes.

A name and size line on top, a search box, a preview beside the grid at
the pattern's own scale (scaled-to-fit would lie about how coarse the
tone is), and `Make your own pattern` swapping in the generator with a
way back. Only your own can be deleted, and deleting takes it off the
shelf without deleting the PNG - a style saved last month may still point
at it.

**Three to a row.** An icon view makes every cell as wide as its own
label unless it is told otherwise, and Krita's own patterns are called
things like `09b_drawed_CrossedLine.png` - two of those filled a row and
the thumbnails were lost in a field of text. The cell width now comes
from the room there is (`viewport / COLS`) and the name is cut to the
cell. The whole name stays in the tooltip, and the search box still
searches the whole name, not the cut one.

Small tiles are **repeated** into their thumbnail rather than scaled up.
A 16 px screentone blown up to 64 is a grey smudge, and a shelf of grey
smudges tells you nothing; what tells two tones apart is the repeat.

The browser knows nothing about Krita. Where patterns come from is passed
in as five plain callables (`_pattern_sources()` in the docker), which is
what lets the whole thing be built and clicked in a test with a handful
of QImages and no Krita at all.

The generator panel is two columns inside the tab - knobs left, picture
right. Stacked, the preview got whatever height was left over after six
rows of controls, which was never enough to tell one tone from another.
It is the same widgets re-hung on a new frame by `_split_layout()`; the
standalone window keeps its single column.

One trap worth remembering: taking a widget out of a layout in PyQt hands
ownership back to Python, so a widget nothing else refers to is deleted
on the spot. `_split_layout` moves only the three boxes that are held as
attributes and leaves the hidden button box where it is.


## Conventions

- **Qt-free where possible.** `layout.py`, `balloons.py`, `texttypes.py`,
  `langpair.py`, `sfx/modes.py` import no Qt, which is what makes them testable
  without Krita. Keep it that way: if a function needs no widget, it does not
  belong in `typer_kr.py`.
- **Strings.** English is the source language in the `LANG` table; `_tr()` falls
  back to English per key, so a partial translation is fine. Add new keys to `en`
  and `de`; the other four inherit.
- **Panels.** Each panel is `_new_panel(id, tab)` + a `_PANEL_TITLES` entry, and
  the user can reorder or move them between tabs. Add a panel by copying that
  pattern; nothing else needs to know.
- **`insert_text_layer()`'s new parameters go at the END** — one call site passes
  positionally.
- **Deploying to the editor build:** copy the changed files into
  `C:\krita-dev\_install\share\krita\pykrita\typer_kr\` and delete `__pycache__`.
