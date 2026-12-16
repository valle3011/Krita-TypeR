# BubblR AI setup (Windows).
#
#     .\setup.ps1
#
# Makes a Python environment next to this file, installs the three packages
# the detector needs, and fetches the models. Nothing is installed system-wide
# and nothing outside this folder is touched; delete the folder and TypeR goes
# back to its built-in detection.
param([string]$Version = "v1.24.1")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    Write-Host "Creating the environment (Python 3.10 or newer)..."
    $made = $false
    foreach ($cmd in @("py -3.12", "py -3.11", "py -3.10", "py -3", "python")) {
        $parts = $cmd.Split(" ")
        try {
            & $parts[0] $parts[1..($parts.Length - 1)] -m venv .venv 2>$null
            if (Test-Path ".venv\Scripts\python.exe") { $made = $true; break }
        } catch { }
    }
    if (-not $made) {
        throw "No usable Python found. Install one (winget install Python.Python.3.12) and run this again."
    }
}
$py = ".\.venv\Scripts\python.exe"

Write-Host "Installing onnxruntime, pillow and numpy..."
& $py -m pip install --upgrade pip -q
& $py -m pip install -q onnxruntime pillow numpy

New-Item -ItemType Directory -Force models | Out-Null

# The fine-tuned model: trained on this project's own pages, published as an
# asset of the TypeR release. It is what the plugin uses when it is present.
if (-not (Test-Path "models\bubblr-finetuned.onnx")) {
    Write-Host "Downloading the fine-tuned model (~10 MB)..."
    $url = "https://github.com/valle3011/Krita-TypeR/releases/download/$Version/bubblr-finetuned.onnx"
    Invoke-WebRequest $url -OutFile "models\bubblr-finetuned.onnx"
    # detect.py only prefers this model over the baseline when a marker says
    # it was judged the better one - see pick_model().
    Set-Content -Path "models\bubblr-finetuned.onnx.promoted" -Value "shipped with $Version" -Encoding utf8
}

# The baseline: someone else's model (ogkalu, Apache-2.0), kept as the fallback
# and as the thing the fine-tuned one is measured against.
if (-not (Test-Path "models\comic-text-bubble-detector.onnx")) {
    Write-Host "Downloading the baseline model (ogkalu/comic-text-and-bubble-detector, Apache-2.0, ~170 MB)..."
    $base = "https://huggingface.co/ogkalu/comic-text-and-bubble-detector/resolve/main"
    Invoke-WebRequest "$base/detector.onnx" -OutFile "models\comic-text-bubble-detector.onnx"
    Invoke-WebRequest "$base/config.json" -OutFile "models\config.json"
    Invoke-WebRequest "$base/preprocessor_config.json" -OutFile "models\preprocessor_config.json"
}

& $py detect.py --help | Out-Null
if ($?) {
    Write-Host ""
    Write-Host "Setup OK." -ForegroundColor Green
    Write-Host "In Krita: TypeR -> Setup -> Bubble detection -> pick this folder,"
    Write-Host "then switch the BubblR tab's backend to AI (BubblR-AI)."
}
