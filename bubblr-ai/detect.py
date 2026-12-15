# -*- coding: utf-8 -*-
"""BubblR AI detector CLI: image in -> JSON boxes out.

Usage:
    python detect.py --image page.png --out result.json [--model m.onnx]
                     [--conf 0.35] [--iou 0.7]

Runs inside the ai/.venv (onnxruntime + numpy + pillow); it is NEVER
imported by the Krita plugin — the plugin calls it via subprocess and reads
the JSON. Two model families are supported, auto-detected from the ONNX
input signature:

  * RT-DETR deploy exports (the baseline ogkalu/comic-text-and-bubble-
    detector): inputs `images` + `orig_target_sizes`, boxes come back in
    original-image pixels, no NMS needed. Classes: 0=bubble,
    1=text_bubble (ignored), 2=text_free.
  * Ultralytics YOLO exports (fine-tuned models from train.py): single
    `images` input, raw (1, 4+nc, anchors) output -> letterbox, decode,
    NMS here. Classes: 0=bubble, 1=sfx.

Output JSON:
    {"model": "<file>", "time_s": 0.42,
     "boxes": [{"x":..,"y":..,"w":..,"h":..,"kind":"bubble"|"sfx",
                "score":0.97}, ...]}

Model preference when --model is omitted: models/bubblr-finetuned.onnx
(your own training) if present, else the downloaded baseline.
"""

import argparse
import json
import os
import sys
import time

import numpy as np
from PIL import Image
import onnxruntime as ort

HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE = os.path.join(HERE, "models", "comic-text-bubble-detector.onnx")
FINETUNED = os.path.join(HERE, "models", "bubblr-finetuned.onnx")

# class id -> plugin kind, per model family
RTDETR_KINDS = {0: "bubble", 2: "sfx"}       # 1 = text inside bubble: skip
YOLO_KINDS = {0: "bubble", 1: "sfx"}


PROMOTED_MARK = FINETUNED + ".promoted"   # written by eval.py when it wins


def pick_model(spec):
    """Resolve a model choice to a path.

    spec: a file path, or one of "baseline" / "finetuned" / "auto" (None ==
    "auto"). 'auto' uses the fine-tuned model ONLY when eval.py has promoted
    it (a .promoted marker exists); otherwise the robust baseline. This stops
    a half-trained model from silently replacing a better baseline."""
    if spec and spec not in ("auto", "baseline", "finetuned"):
        return spec
    if spec == "baseline":
        return BASELINE
    if spec == "finetuned":
        return FINETUNED if os.path.exists(FINETUNED) else BASELINE
    # auto / None
    if os.path.exists(FINETUNED) and os.path.exists(PROMOTED_MARK):
        return FINETUNED
    return BASELINE


def load_session(path):
    # Prefer the GPU if an onnxruntime-gpu build is installed; otherwise CPU.
    # Requesting a provider that is not available is a harmless no-op here.
    avail = set(ort.get_available_providers())
    want = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider")
            if p in avail] or None
    return ort.InferenceSession(path, providers=want)


def is_rtdetr(session):
    return any(i.name == "orig_target_sizes" for i in session.get_inputs())


def run_rtdetr(session, img, conf, sfx_conf):
    """RT-DETR deploy graph: resize to 640 (no aspect), boxes come back
    already scaled to the original image via orig_target_sizes=[[W, H]].
    Free text gets its own (lower) confidence: handwritten SFX score lower
    than clean bubbles on this model."""
    w, h = img.size
    x = np.asarray(img.resize((640, 640), Image.BILINEAR),
                   dtype=np.float32) / 255.0
    x = x.transpose(2, 0, 1)[None]
    sizes = np.array([[w, h]], dtype=np.int64)
    labels, boxes, scores = session.run(
        None, {"images": x, "orig_target_sizes": sizes})
    out = []
    for lb, bx, sc in zip(labels[0], boxes[0], scores[0]):
        kind = RTDETR_KINDS.get(int(lb))
        if kind is None:
            continue
        if sc < (sfx_conf if kind == "sfx" else conf):
            continue
        x0, y0, x1, y1 = [float(v) for v in bx]
        x0 = max(0.0, min(x0, w - 1.0))
        y0 = max(0.0, min(y0, h - 1.0))
        x1 = max(x0 + 1.0, min(x1, float(w)))
        y1 = max(y0 + 1.0, min(y1, float(h)))
        out.append({"x": int(x0), "y": int(y0),
                    "w": int(x1 - x0), "h": int(y1 - y0),
                    "kind": kind, "score": round(float(sc), 3)})
    return out


def _letterbox(img, size):
    """Resize keeping aspect, pad to size x size (ultralytics style).
    Returns (array CHW float32 0-1, scale, pad_x, pad_y)."""
    w, h = img.size
    scale = min(size / float(w), size / float(h))
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = img.resize((nw, nh), Image.BILINEAR)
    canvas = Image.new("RGB", (size, size), (114, 114, 114))
    pad_x = (size - nw) // 2
    pad_y = (size - nh) // 2
    canvas.paste(resized, (pad_x, pad_y))
    x = np.asarray(canvas, dtype=np.float32) / 255.0
    return x.transpose(2, 0, 1)[None], scale, pad_x, pad_y


def _nms(boxes, scores, iou_thr):
    """Standard greedy NMS on xyxy boxes; returns kept indices."""
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx0 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy0 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx1 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy1 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(xx1 - xx0, 0, None) * np.clip(yy1 - yy0, 0, None)
        a = (boxes[i, 2] - boxes[i, 0]) * (boxes[i, 3] - boxes[i, 1])
        b = ((boxes[rest, 2] - boxes[rest, 0]) *
             (boxes[rest, 3] - boxes[rest, 1]))
        iou = inter / np.maximum(a + b - inter, 1e-9)
        order = rest[iou <= iou_thr]
    return keep


def run_yolo(session, img, conf, iou_thr):
    """Ultralytics YOLO ONNX: letterbox to the model's input size, decode
    (1, 4+nc, anchors), NMS, map back to original pixels."""
    inp = session.get_inputs()[0]
    size = int(inp.shape[2]) if isinstance(inp.shape[2], int) else 640
    w, h = img.size
    x, scale, pad_x, pad_y = _letterbox(img, size)
    (pred,) = session.run(None, {inp.name: x})
    pred = pred[0].T                        # (anchors, 4+nc)
    xywh, cls_scores = pred[:, :4], pred[:, 4:]
    cls_id = cls_scores.argmax(1)
    score = cls_scores.max(1)
    m = score >= conf
    xywh, cls_id, score = xywh[m], cls_id[m], score[m]
    if not len(xywh):
        return []
    xyxy = np.empty_like(xywh)
    xyxy[:, 0] = xywh[:, 0] - xywh[:, 2] / 2
    xyxy[:, 1] = xywh[:, 1] - xywh[:, 3] / 2
    xyxy[:, 2] = xywh[:, 0] + xywh[:, 2] / 2
    xyxy[:, 3] = xywh[:, 1] + xywh[:, 3] / 2
    out = []
    for c in np.unique(cls_id):
        kind = YOLO_KINDS.get(int(c))
        if kind is None:
            continue
        mm = cls_id == c
        bs, ss = xyxy[mm], score[mm]
        for i in _nms(bs, ss, iou_thr):
            x0 = (bs[i, 0] - pad_x) / scale
            y0 = (bs[i, 1] - pad_y) / scale
            x1 = (bs[i, 2] - pad_x) / scale
            y1 = (bs[i, 3] - pad_y) / scale
            x0 = max(0.0, min(float(x0), w - 1.0))
            y0 = max(0.0, min(float(y0), h - 1.0))
            x1 = max(x0 + 1.0, min(float(x1), float(w)))
            y1 = max(y0 + 1.0, min(float(y1), float(h)))
            out.append({"x": int(x0), "y": int(y0),
                        "w": int(x1 - x0), "h": int(y1 - y0),
                        "kind": kind, "score": round(float(ss[i]), 3)})
    return out


# --- tiled inference (avoid destructive downscaling of small SFX/text) -------
# Both model families have a FIXED input size (RT-DETR 640, YOLO ~1280), so a
# tall manga page is otherwise shrunk to fit and tiny handwritten SFX vanish.
# For large pages we also run a sliced pass: overlapping crops ~= the model
# input size, so small features are seen near 1:1. Results merge with the
# full-page pass (which still catches bubbles larger than one tile) via dedup.
TILE_OVERLAP = 0.25    # fraction of overlap between neighbouring tiles
TILE_TRIGGER = 1.3     # tile only when a side exceeds this * model input size
MAX_TILES = 24         # cap tiles (CPU inference) so we stay within timeout


def model_input_size(session):
    if is_rtdetr(session):
        return 640
    s = session.get_inputs()[0].shape[2]
    return int(s) if isinstance(s, int) and s > 0 else 640


def run_on_image(session, img, conf, sfx_conf, iou):
    """One detector pass over a whole PIL image; boxes in that image's pixels."""
    if is_rtdetr(session):
        return run_rtdetr(session, img, conf, sfx_conf)
    return run_yolo(session, img, conf, iou)


def _tile_starts(length, tile, step):
    """Start offsets covering [0, length) with `tile`-wide windows, the last
    one flush to the end so nothing near the edge is missed."""
    if length <= tile:
        return [0]
    starts = list(range(0, length - tile + 1, max(1, step)))
    if not starts or starts[-1] != length - tile:
        starts.append(length - tile)
    return starts


def _plan_tile(w, h, base, overlap):
    """Pick a tile size (starting from the model input size) and step so the
    grid stays within MAX_TILES; grow the tile if a page is huge."""
    tile = base
    while True:
        step = max(1, int(tile * (1 - overlap)))
        nx = len(_tile_starts(w, min(tile, w), step))
        ny = len(_tile_starts(h, min(tile, h), step))
        if nx * ny <= MAX_TILES or tile >= max(w, h):
            return tile, step
        tile = int(tile * 1.3)


def run_sliced(session, img, conf, sfx_conf, iou, overlap=TILE_OVERLAP):
    """Detect on overlapping tiles at near-native resolution; boxes are
    offset back into full-page pixel coordinates."""
    w, h = img.size
    tile, step = _plan_tile(w, h, model_input_size(session), overlap)
    out = []
    for ty in _tile_starts(h, min(tile, h), step):
        for tx in _tile_starts(w, min(tile, w), step):
            crop = img.crop((tx, ty, min(tx + tile, w), min(ty + tile, h)))
            for b in run_on_image(session, crop, conf, sfx_conf, iou):
                b["x"] += tx
                b["y"] += ty
                out.append(b)
    return out


def keep_new_only(cands, existing, thr=0.3):
    """Return only the candidate boxes that do NOT already sit on top of a
    box from the (clean) full-page pass. This is what makes tiling *additive*:
    tile fragments of an already-detected bubble overlap it and are dropped,
    so only genuinely new small finds (SFX/text in otherwise empty areas)
    survive. `thr` = max share of the candidate that may overlap an existing
    box before it counts as 'already found'."""
    out = []
    for c in cands:
        ca = float(c["w"] * c["h"]) or 1.0
        cx1, cy1 = c["x"] + c["w"], c["y"] + c["h"]
        redundant = False
        for e in existing:
            ix0 = max(c["x"], e["x"])
            iy0 = max(c["y"], e["y"])
            ix1 = min(cx1, e["x"] + e["w"])
            iy1 = min(cy1, e["y"] + e["h"])
            inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
            if inter / ca > thr:
                redundant = True
                break
        if not redundant:
            out.append(c)
    return out


MIN_DIM_PX = 20        # boxes thinner than this are page-edge junk
MAX_SFX_ASPECT = 10.0  # extreme slivers are never real free text


def plausible(box):
    """Cheap sanity filter for both model families."""
    if box["w"] < MIN_DIM_PX or box["h"] < MIN_DIM_PX:
        return False
    if box["kind"] == "sfx":
        aspect = box["w"] / float(box["h"])
        if aspect > MAX_SFX_ASPECT or aspect < 1.0 / MAX_SFX_ASPECT:
            return False
    return True


def dedup(boxes, iou_thr=0.7, contain_thr=0.6):
    """Drop near-duplicate boxes of the same kind (keep the higher score).

    Duplicate = high IoU, OR one box mostly containing the other (the model
    sometimes reports the same SFX once tight and once loose — the loose
    copy has to go even though the IoU is moderate)."""
    boxes = sorted(boxes, key=lambda b: -b["score"])
    kept = []
    for b in boxes:
        bx0, by0 = b["x"], b["y"]
        bx1, by1 = b["x"] + b["w"], b["y"] + b["h"]
        area_b = b["w"] * b["h"]
        dup = False
        for k in kept:
            if k["kind"] != b["kind"]:
                continue
            ix0 = max(bx0, k["x"])
            iy0 = max(by0, k["y"])
            ix1 = min(bx1, k["x"] + k["w"])
            iy1 = min(by1, k["y"] + k["h"])
            inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
            union = area_b + k["w"] * k["h"] - inter
            smaller = min(area_b, k["w"] * k["h"])
            if union > 0 and inter / float(union) > iou_thr:
                dup = True
                break
            if smaller > 0 and inter / float(smaller) > contain_thr:
                dup = True
                break
        if not dup:
            kept.append(b)
    return kept


# --- kitsumed segmentation model (best bubble precision + real shape) ---------
# YOLOv8-seg speech-bubble model. It only detects bubbles (no SFX), but with
# higher precision than our detector AND it returns a mask, so we can read the
# real bubble shape (round vs rect) from the mask instead of guessing from
# image brightness. Used on its own ("kitsumed") or as the bubble half of the
# "hybrid" mode (kitsumed bubbles + our model's SFX).
KITSUMED_REPO = "kitsumed/yolov8m_seg-speech-bubble"
_kitsumed = None


def _load_kitsumed():
    global _kitsumed
    if _kitsumed is None:
        from ultralytics import YOLO
        from huggingface_hub import hf_hub_download
        _kitsumed = YOLO(hf_hub_download(KITSUMED_REPO, "model.pt"))
    return _kitsumed


def _poly_area(poly):
    n = len(poly)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def run_kitsumed(img, conf, iou, imgsz=1024, rect_fill=0.9):
    """Bubble boxes from kitsumed; shape (round/rect) from the mask fill
    ratio (mask area / bbox area). Needs ultralytics (training extras)."""
    model = _load_kitsumed()
    r = model.predict(img, conf=conf, iou=iou, imgsz=imgsz, verbose=False)[0]
    w_img, h_img = img.size
    boxes = r.boxes
    polys = r.masks.xy if r.masks is not None else None
    out = []
    for i in range(len(boxes)):
        x1, y1, x2, y2 = [float(v) for v in boxes.xyxy[i].tolist()]
        x1 = max(0.0, min(x1, w_img - 1))
        y1 = max(0.0, min(y1, h_img - 1))
        x2 = max(x1 + 1, min(x2, float(w_img)))
        y2 = max(y1 + 1, min(y2, float(h_img)))
        w, h = x2 - x1, y2 - y1
        shape = "rect"
        if polys is not None and i < len(polys) and len(polys[i]) >= 3:
            fill = _poly_area(polys[i]) / max(1.0, w * h)
            shape = "rect" if fill >= rect_fill else "round"
        out.append({"x": int(x1), "y": int(y1), "w": int(w), "h": int(h),
                    "kind": "bubble", "shape": shape,
                    "score": round(float(boxes.conf[i]), 3)})
    return out


def run_hybrid(img, conf, sfx_conf, iou, tile="auto"):
    """kitsumed bubbles (+ real shape) merged with our model's SFX boxes."""
    boxes = run_kitsumed(img, conf, iou)
    sfx_model = pick_model("auto")               # finetuned if promoted, else base
    session = load_session(sfx_model)
    other = run_on_image(session, img, conf, sfx_conf, iou)
    boxes += [b for b in other if b["kind"] == "sfx"]
    tiled = False
    msize = model_input_size(session)
    if tile == "on" or (tile == "auto" and max(img.size) > TILE_TRIGGER * msize):
        extra = [b for b in run_sliced(session, img, conf, sfx_conf, iou)
                 if b["kind"] == "sfx" and plausible(b)]
        boxes += keep_new_only(extra, boxes)
        tiled = True
    return boxes, tiled


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--image", required=True, help="input page (png/jpg)")
    ap.add_argument("--out", required=True, help="output JSON path")
    ap.add_argument("--model", default="auto",
                    help="'auto' (fine-tuned only if promoted, else "
                         "baseline), 'baseline', 'finetuned', 'kitsumed' "
                         "(seg bubbles + shape), 'hybrid' (kitsumed bubbles "
                         "+ our SFX), or a path")
    ap.add_argument("--conf", type=float, default=0.4,
                    help="confidence for bubbles")
    ap.add_argument("--sfx-conf", type=float, default=0.2,
                    help="confidence for free text/SFX (they score lower; "
                         "handwritten SFX often sit around 0.2-0.35)")
    ap.add_argument("--iou", type=float, default=0.7,
                    help="NMS/dedup IoU threshold")
    ap.add_argument("--tile", default="auto", choices=["auto", "on", "off"],
                    help="slice large pages into overlapping tiles so small "
                         "SFX/text are detected near native resolution "
                         "instead of being downscaled (auto: only big pages)")
    args = ap.parse_args(argv)

    if not os.path.exists(args.image):
        print("image not found: %s" % args.image, file=sys.stderr)
        return 2

    # kitsumed / hybrid go through ultralytics (segmentation + real shape)
    if args.model in ("kitsumed", "hybrid"):
        t0 = time.time()
        img = Image.open(args.image).convert("RGB")
        try:
            if args.model == "kitsumed":
                boxes, do_tile = run_kitsumed(img, args.conf, args.iou), False
            else:
                boxes, do_tile = run_hybrid(
                    img, args.conf, args.sfx_conf, args.iou, args.tile)
        except Exception as exc:                    # noqa: BLE001
            print("'%s' needs ultralytics + internet on first run: %s"
                  % (args.model, exc), file=sys.stderr)
            return 3
        boxes = dedup([b for b in boxes if plausible(b)], args.iou)
        result = {"model": args.model,
                  "time_s": round(time.time() - t0, 2),
                  "tiled": bool(do_tile), "boxes": boxes}
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh)
        print("%d boxes (%.2fs) [%s]"
              % (len(boxes), result["time_s"], args.model))
        return 0

    model = pick_model(args.model)
    if not os.path.exists(model):
        print("model not found: %s (run setup.ps1 first)" % model,
              file=sys.stderr)
        return 2

    t0 = time.time()
    session = load_session(model)
    img = Image.open(args.image).convert("RGB")
    # Full-page pass: catches bubbles larger than a single tile.
    boxes = run_on_image(session, img, args.conf, args.sfx_conf, args.iou)
    # Sliced pass for large pages: small SFX/text at near-native resolution.
    msize = model_input_size(session)
    do_tile = (args.tile == "on"
               or (args.tile == "auto"
                   and max(img.size) > TILE_TRIGGER * msize))
    if do_tile:
        # Tiling exists only to recover SMALL free-text / SFX that the
        # downscaled full-page pass misses. Bubbles are large and already
        # found on the full page, so we deliberately ignore 'bubble' boxes
        # from the tiles (on dense manga the model otherwise reports each
        # vertical text column as its own bubble -> a mess). Keep only NEW
        # sfx finds that don't sit on an already-detected box.
        extra = [b for b in run_sliced(session, img, args.conf,
                                       args.sfx_conf, args.iou)
                 if b["kind"] == "sfx" and plausible(b)]
        boxes += keep_new_only(extra, boxes)
    boxes = dedup([b for b in boxes if plausible(b)], args.iou)
    result = {"model": os.path.basename(model),
              "time_s": round(time.time() - t0, 2),
              "tiled": bool(do_tile),
              "boxes": boxes}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh)
    print("%d boxes (%.2fs)%s" % (len(boxes), result["time_s"],
                                  " [tiled]" if do_tile else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
