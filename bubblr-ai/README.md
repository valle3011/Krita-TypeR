# BubblR AI — the detector behind the BubblR tab

TypeR finds speech bubbles on its own, with a rule that looks for white
shapes. This folder is the other way: a small neural network that was
trained on real manga pages. It is a **standalone tool with its own Python
environment** — the plugin never imports it, it runs `detect.py` as a
separate process and reads the JSON that comes back. Delete this folder and
TypeR goes back to its built-in detection with nothing else changed.

## Setup

```powershell
cd bubblr-ai
.\setup.ps1
```

```sh
cd bubblr-ai
sh setup.sh
```

Either one makes a `.venv` beside this file, installs **onnxruntime, pillow
and numpy** into it, and downloads two models into `models/`:

| model | size | what it is |
|---|---|---|
| `bubblr-finetuned.onnx` | 10 MB | trained on this project's own pages; the one that gets used |
| `comic-text-bubble-detector.onnx` | 170 MB | [ogkalu's](https://huggingface.co/ogkalu/comic-text-and-bubble-detector) detector, Apache-2.0, kept as the fallback |

Nothing is installed system-wide. Python 3.10 or newer is the only thing you
need beforehand.

## Pointing Krita at it

*TypeR → Setup → Bubble detection* → pick this folder. Then in the **BubblR**
tab set the backend to **AI (BubblR-AI)**.

If you put this folder next to the plugin and call it `ai`, TypeR finds it by
itself — as it does for `BubblR-Test/ai` one or two folders up, or for
whatever `BUBBLR_AI_DIR` points at.

## What to expect

It finds most balloons and it is wrong sometimes. Measured on a finished
chapter that was not part of its training: 15 of 15 balloons on one page, and
roughly two things per ten pages that are not balloons at all — a title logo,
a white flash behind a sound effect.

So the tab shows you a numbered preview and does nothing until you say so:
right-click a box to drop it, drag its corners to fix it, and the whole
placement run afterwards is a single undo. Treat it as a first pass that
saves you the marking, not as something that letters the page for you.

It was trained on one series — a black-and-white school romance, cleaned
pages, English lettering. On very different material (heavy screentone,
colour, handwriting everywhere) expect it to do worse, and tell the built-in
detection apart from it by switching the backend; the rule-based one has no
taste but also no opinions.

## Using it without Krita

```sh
.venv/Scripts/python detect.py --image page.png --out boxes.json
```

`--conf` / `--sfx-conf` are the thresholds (0.4 / 0.25 by default), `--tile`
slices big pages so small text is seen near 1:1, and `--model` takes
`auto`, `baseline`, `finetuned` or a path. The JSON is one `boxes` list of
`{x, y, w, h, kind, score}` in page pixels, `kind` being `bubble` or `sfx`.

## Licence

`detect.py` and the setup scripts are part of TypeR and carry its licence.
The fine-tuned model is released with the plugin. The baseline model is
ogkalu's work under Apache-2.0 and is downloaded from Hugging Face, not
redistributed here.
