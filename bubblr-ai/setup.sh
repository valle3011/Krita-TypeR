#!/bin/sh
# BubblR AI setup (Linux / macOS).
#
#     sh setup.sh
#
# Makes a Python environment next to this file, installs the three packages
# the detector needs, and fetches the models. Nothing is installed
# system-wide and nothing outside this folder is touched; delete the folder
# and TypeR goes back to its built-in detection.
set -e
cd "$(dirname "$0")"
VERSION="${1:-v1.24.1}"

if [ ! -d .venv ]; then
    echo "Creating the environment (Python 3.10 or newer)..."
    for cmd in python3.12 python3.11 python3.10 python3 python; do
        if command -v "$cmd" >/dev/null 2>&1; then
            "$cmd" -m venv .venv && break
        fi
    done
    [ -x .venv/bin/python ] || {
        echo "No usable Python found. Install one and run this again." >&2
        exit 1
    }
fi
PY=.venv/bin/python

echo "Installing onnxruntime, pillow and numpy..."
"$PY" -m pip install --upgrade pip -q
"$PY" -m pip install -q onnxruntime pillow numpy

mkdir -p models

# The fine-tuned model: trained on this project's own pages, published as an
# asset of the TypeR release. It is what the plugin uses when it is present.
if [ ! -f models/bubblr-finetuned.onnx ]; then
    echo "Downloading the fine-tuned model (~10 MB)..."
    curl -fL -o models/bubblr-finetuned.onnx \
        "https://github.com/valle3011/Krita-TypeR/releases/download/$VERSION/bubblr-finetuned.onnx"
    # detect.py only prefers this model over the baseline when a marker says
    # it was judged the better one - see pick_model().
    echo "shipped with $VERSION" > models/bubblr-finetuned.onnx.promoted
fi

# The baseline: someone else's model (ogkalu, Apache-2.0), kept as the
# fallback and as the thing the fine-tuned one is measured against.
if [ ! -f models/comic-text-bubble-detector.onnx ]; then
    echo "Downloading the baseline model (ogkalu/comic-text-and-bubble-detector, Apache-2.0, ~170 MB)..."
    BASE="https://huggingface.co/ogkalu/comic-text-and-bubble-detector/resolve/main"
    curl -fL -o models/comic-text-bubble-detector.onnx "$BASE/detector.onnx"
    curl -fL -o models/config.json "$BASE/config.json"
    curl -fL -o models/preprocessor_config.json "$BASE/preprocessor_config.json"
fi

"$PY" detect.py --help >/dev/null
echo
echo "Setup OK."
echo "In Krita: TypeR -> Setup -> Bubble detection -> pick this folder,"
echo "then switch the BubblR tab's backend to AI (BubblR-AI)."
