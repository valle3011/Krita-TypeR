# -*- coding: utf-8 -*-
"""Lift finished typesetting off the raws and onto the cleaned pages.

`kra.py` and `pairing.py` come from the standalone SwapR
(`ClaudeProgram/SwapR`), which stays where it is: run from there, it needs no
Krita at all, and that is worth keeping.

`pairing.py` is byte for byte the original. `kra.py` carries **one** change,
marked in the file: numpy is imported in a try/except and the two places that
use it - cutting a layer into tiles, and encoding all tiles of a layer in one
pass - fall back to the pure-Python code SwapR used before it was vectorised.
Krita ships no numpy (searched the whole install; it bundles Python 3.10 with
PyQt5 and nothing else), so an unguarded `import numpy` would mean the Swap
panel cannot even be imported. The fallback is not a rewrite: it is the code
SwapR itself used before, and test_integration.py runs both paths over the
same layer and requires byte-identical output (on the Python that has numpy;
test_typer_logic.py, which has none, checks the guard itself is in place).

What did not come along is SwapR's `render.py`: it exists there because
`krita --export` hangs while Krita is open - Krita is single-instance - so
SwapR had to composite the page itself, down to re-doing Krita's artificial
bold. In here Krita is open *and* is running this code, so the PNG comes from
Krita's own exporter: the renderer the other one was approximating.

UPSTREAM records the sha256 of the SwapR original each file was copied from,
VENDORED the sha256 of the copy as it sits here. For an unchanged file the two
are equal; for `kra.py` they differ by the numpy guard, which is why ADAPTED
names it. The tests check both, so neither "the original has moved on" nor
"someone edited the copy" can happen in silence.
"""

#: vendored file -> sha256 of the SwapR original it was copied from
UPSTREAM = {
    "kra.py": "1b5cf8c6e0f011331cf2da83c0274786e2eed7a8f2545de741a01bff088235e4",
    "pairing.py": "535cb10cb4eddf60035fbb46d62d56607bf0d5d752702acae2299e9fff2c751c",
}

#: vendored file -> sha256 of the copy in this folder
VENDORED = {
    "kra.py": "406d6eea4995a8e94f5235eaff519c2148f461f06f47c2d45be89b370f2c37fc",
    "pairing.py": "535cb10cb4eddf60035fbb46d62d56607bf0d5d752702acae2299e9fff2c751c",
}

#: the copies that are deliberately not byte-identical, and why
ADAPTED = {
    "kra.py": "numpy is optional - Krita ships none",
}

