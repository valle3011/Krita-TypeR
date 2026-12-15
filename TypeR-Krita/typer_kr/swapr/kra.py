"""Lesen und Schreiben von Krita-.kra-Dateien - genug davon, um die unterste
Paint-Ebene (das Raw) durch ein anderes Bild (den Clean) zu ersetzen.

Eine .kra ist ein ZIP. Die Pixel einer Paint-Ebene liegen darin als eine Datei
im Kachel-Format:

    VERSION 2\\n TILEWIDTH 64\\n TILEHEIGHT 64\\n PIXELSIZE 4\\n DATA <n>\\n
    <x>,<y>,LZF,<bytes>\\n <flag><daten>   * n

Die Pixel einer Kachel liegen planar (erst alle B, dann alle G, R, A).

<flag> muss 1 (LZF) sein. Das Format sieht 0 fuer "unkomprimiert" vor, aber in
206596 nachgemessenen Kacheln echter Dateien steht ausnahmslos 1 - und Krita
rendert Flag-0-Kacheln als Streifenmuster. Ebenso gilt dort ausnahmslos
<bytes> <= Rohgroesse+1; groessere Kacheln bringen Krita zum Absturz. Beides
haelt lzf_compress ein.
"""

import copy
import re
import shutil
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET

# VENDORED CHANGE (the only one): Krita ships no numpy - searched the
# whole install, it bundles Python 3.10 with PyQt5 and nothing else. The
# standalone SwapR uses numpy to cut tiles and encode LZF in one pass;
# in here those two spots fall back to the pure-Python code SwapR used
# before, which produces the same bytes (test_swapr.py checks that
# against the numpy path on real tiles). Nothing else differs.
try:
    import numpy as np
except ImportError:
    np = None

KRA_NS = "http://www.calligra.org/DTD/krita"
_NS = {"k": KRA_NS}

# sonst serialisiert ElementTree die Ebenen als <ns0:layer .../>
ET.register_namespace("", KRA_NS)


class KraError(Exception):
    """Die Datei sieht nicht so aus, wie SwapR es erwartet."""


# --------------------------------------------------------------------------
# LZF
# --------------------------------------------------------------------------

def lzf_decompress(data, expected_size):
    out = bytearray()
    ip, n = 0, len(data)
    while ip < n:
        ctrl = data[ip]
        ip += 1
        if ctrl < 32:                       # literal run
            ln = ctrl + 1
            out += data[ip:ip + ln]
            ip += ln
        else:                               # back reference
            ln = ctrl >> 5
            ref = len(out) - ((ctrl & 0x1F) << 8) - 1
            if ln == 7:
                ln += data[ip]
                ip += 1
            ref -= data[ip]
            ip += 1
            if ref < 0:
                raise KraError("LZF-Daten defekt")
            # Kopie als Slice statt Byte fuer Byte. Ueberlappt sie das gerade
            # Geschriebene (Abstand < Laenge), wiederholt LZF das Muster der
            # letzten `dist` Bytes - genau das ergibt die Byte-fuer-Byte-Kopie.
            cnt = ln + 2
            dist = len(out) - ref
            if dist >= cnt:
                out += out[ref:ref + cnt]
            elif dist == 1:
                out += out[-1:] * cnt
            else:
                out += (out[ref:] * (cnt // dist + 1))[:cnt]
    if len(out) != expected_size:
        raise KraError(f"LZF: {len(out)} statt {expected_size} Bytes")
    return bytes(out)


_RUN = re.compile(rb"(.)\1{2,}", re.S)

MAX_REF = 264           # ln = 7+255 -> 264 kopierte Bytes
MAX_LITERAL = 32        # Steuerbyte 0..31 == 1..32 Literale
MAX_DISTANCE = 8192     # ((ctrl & 0x1f) << 8) + low + 1
MIN_REF = 3             # kuerzere Treffer passen nicht in eine Referenz


def _flush(out, lit):
    for i in range(0, len(lit), MAX_LITERAL):
        chunk = lit[i:i + MAX_LITERAL]
        out.append(len(chunk) - 1)
        out.extend(chunk)
    del lit[:]


def _emit_copy(out, distance, length):
    """length Bytes aus distance Bytes Abstand kopieren (Literale vorher leeren).

    Unter MIN_REF Bytes gibt es keine gueltige Kodierung: ln waere 0 und das
    Steuerbyte damit < 32, was der Decoder als Literal-Lauf liest. Der Aufrufer
    muss solche Reste als Literale schreiben.
    """
    if length < MIN_REF:
        raise KraError(f"Referenz ueber {length} Bytes ist nicht kodierbar")
    d = distance - 1
    high, low = d >> 8, d & 0xFF
    while length:
        take = min(length, MAX_REF)
        if 0 < length - take < MIN_REF:        # keinen zu kurzen Rest lassen
            take = length - MIN_REF
        ln = take - 2
        if ln < 7:
            out.append((ln << 5) | high)
        else:
            out.append((7 << 5) | high)
            out.append(ln - 7)
        out.append(low)
        length -= take


def _compress_runs(out, lit, data):
    """Laeufe gleicher Bytes als Referenzen, alles andere als Literale."""
    pos = 0
    for m in _RUN.finditer(data):
        start, end = m.start(), m.end()
        if start > pos:
            lit.extend(data[pos:start])
        if end - start - 1 < MIN_REF:
            lit.extend(data[start:end])        # zu kurz, lohnt sich ohnehin nicht
        else:
            lit.append(data[start])            # erstes Byte des Laufs als Literal
            _flush(out, lit)
            _emit_copy(out, 1, end - start - 1)  # Abstand 1 == dasselbe Byte
        pos = end
    if pos < len(data):
        lit.extend(data[pos:])


def _encode_segments_py(segments):
    """_encode_segments ohne numpy: jeder Abschnitt fuer sich, mit demselben
    Verfahren (_compress_runs), das SwapR vor der Vektorisierung benutzt hat."""
    out = []
    for data in segments:
        buf = bytearray()
        lit = bytearray()
        _compress_runs(buf, lit, data)
        _flush(buf, lit)
        out.append(bytes(buf))
    return out

def _encode_segments(segments):
    """Kodiert jeden Abschnitt (bytes) fuer sich: Laeufe gleicher Bytes als
    Referenz auf Abstand 1, alles andere als Literale - dasselbe Verfahren
    wie _compress_runs, aber fuer alle Abschnitte eines Bildes auf einmal mit
    numpy. Eine Python-Schleife pro Lauf waere bei Rasterflaechen bei
    Zehntausenden Laeufen pro Seite die halbe Rechenzeit.

    Kein Befehl reicht ueber eine Abschnittsgrenze. Gibt eine Liste von
    LZF-Stroemen zurueck, einen je Abschnitt.
    """
    if np is None:
        return _encode_segments_py(segments)
    sizes = np.fromiter((len(x) for x in segments), np.int64, len(segments))
    if not sizes.size:
        return []
    a = np.frombuffer(b"".join(segments), np.uint8)
    n = a.size
    seg_start = np.concatenate(([0], np.cumsum(sizes)[:-1]))
    if n == 0:
        return [b""] * len(segments)
    boundary = np.zeros(n, bool)
    boundary[seg_start[sizes > 0]] = True
    seg_of = np.cumsum(boundary, dtype=np.int32) - 1   # Abschnitt je Byte
    seg_ids = np.flatnonzero(sizes > 0)
    seg_of = seg_ids[seg_of]

    # Laeufe gleicher Bytes, an Abschnittsgrenzen zwangsweise getrennt
    change = boundary.copy()
    change[1:] |= a[1:] != a[:-1]
    starts = np.flatnonzero(change)
    lengths = np.diff(np.append(starts, n))
    # ab 4 Bytes: erstes Byte als Literal + Referenz ueber den Rest (>= MIN_REF)
    big = lengths >= MIN_REF + 1
    rs, rc = starts[big] + 1, lengths[big] - 1
    cover = np.zeros(n + 1, np.int32)
    np.add.at(cover, rs, 1)
    np.add.at(cover, rs + rc, -1)
    is_lit = np.cumsum(cover[:n], dtype=np.int32) == 0
    lit = a[is_lit]
    lit_before = np.concatenate(([0], np.cumsum(is_lit, dtype=np.int32)))

    # Literal-Abschnitte: beginnen nach einem Nicht-Literal oder an einer
    # Grenze; je angefangene 32 Bytes ein Steuerbyte
    prev_lit = np.concatenate(([False], is_lit[:-1]))
    span_start = np.flatnonzero(is_lit & (~prev_lit | boundary))
    next_lit = np.concatenate((is_lit[1:], [False]))
    next_bound = np.concatenate((boundary[1:], [True]))
    span_end = np.flatnonzero(is_lit & (~next_lit | next_bound)) + 1
    m = span_end - span_start
    nch = (m + MAX_LITERAL - 1) // MAX_LITERAL
    k = np.arange(nch.sum()) - np.repeat(np.cumsum(nch) - nch, nch)
    lit_pos = np.repeat(lit_before[span_start], nch) + k * MAX_LITERAL
    lit_val = np.minimum(MAX_LITERAL, np.repeat(m, nch) - k * MAX_LITERAL) - 1
    lit_seg = np.repeat(seg_of[span_start], nch)

    # Referenzen (Abstand 1): 2 Bytes (ln<<5, 0) oder 3 Bytes (7<<5, ln-7, 0).
    # Einfuegestelle ist die Zahl der Literale davor; dort steht die Referenz
    # vor dem Steuerbyte eines anschliessenden Literal-Abschnitts.
    pos, key, val, seg = [lit_pos], [np.ones(lit_pos.size, np.int8)], [lit_val], [lit_seg]
    short = rc <= MAX_REF
    ln = rc[short] - 2
    q = lit_before[rs[short]]
    qs = seg_of[rs[short]]
    for sel, width in ((ln < 7, 2), (ln >= 7, 3)):
        if not sel.any():
            continue
        cnt = int(sel.sum())
        if width == 2:
            t = np.stack([ln[sel] << 5, np.zeros(cnt, np.int64)], 1)
        else:
            t = np.stack([np.full(cnt, 7 << 5), ln[sel] - 7, np.zeros(cnt, np.int64)], 1)
        pos.append(np.repeat(q[sel], width))
        key.append(np.zeros(cnt * width, np.int8))
        val.append(t.ravel())
        seg.append(np.repeat(qs[sel], width))
    for start, count in zip(rs[~short], rc[~short]):  # > MAX_REF: selten
        tok = bytearray()
        _emit_copy(tok, 1, int(count))
        pos.append(np.full(len(tok), lit_before[start]))
        key.append(np.zeros(len(tok), np.int8))
        val.append(np.frombuffer(bytes(tok), np.uint8).astype(np.int64))
        seg.append(np.full(len(tok), seg_of[start]))

    P, K, V, S = (np.concatenate(x) for x in (pos, key, val, seg))
    order = np.lexsort((K, P))                 # stabil: Reihenfolge je Stelle bleibt
    res = np.insert(lit, P[order], V[order].astype(np.uint8))

    # Ausgabe wieder je Abschnitt aufteilen
    out_len = (np.bincount(seg_of[is_lit], minlength=len(segments))
               + np.bincount(S, minlength=len(segments)))
    bounds = np.concatenate(([0], np.cumsum(out_len)))
    raw = res.tobytes()
    return [raw[bounds[i]:bounds[i + 1]] for i in range(len(segments))]


def _plan(data, plane_size):
    """Zerlegt einen Block in Schritte: ('enc', bytes) fuer eigene Ebenen,
    ('copy', abstand, laenge) fuer Ebenen, die einer frueheren gleichen."""
    planes = []
    if plane_size and plane_size > 0 and len(data) % plane_size == 0:
        planes = [data[i:i + plane_size] for i in range(0, len(data), plane_size)]
    if len(planes) <= 1:
        return [("enc", data)]
    steps, pending = [], []
    for idx, plane in enumerate(planes):
        # Zeigt eine fruehere, identische Ebene in Reichweite? Dann genuegen
        # ein paar Referenzen statt der ganzen Ebene.
        dup = next((back * plane_size
                    for back in range(1, idx + 1)
                    if back * plane_size <= MAX_DISTANCE
                    and planes[idx - back] == plane), None)
        if dup is not None:
            if pending:
                steps.append(("enc", b"".join(pending)))
                pending = []
            steps.append(("copy", dup, plane_size))
        else:
            pending.append(plane)
    if pending:
        steps.append(("enc", b"".join(pending)))
    return steps


def lzf_compress_many(blocks, plane_size=None):
    """lzf_compress fuer viele Bloecke auf einmal (z.B. alle Kacheln einer
    Ebene) - die numpy-Arbeit laeuft dann einmal statt pro Kachel."""
    plans = [_plan(d, plane_size) for d in blocks]
    # Einfarbige Abschnitte (Alpha ueberall 255, weisse Kacheln - rund die
    # Haelfte der Daten) brauchen kein numpy: ein Literal plus Referenzen.
    uniform = {}
    segs = []
    for plan in plans:
        for st in plan:
            if st[0] == "enc":
                d = st[1]
                if d and d.count(d[:1]) == len(d):
                    key = (d[0], len(d))
                    if key not in uniform:
                        tok = bytearray(b"\x00" + d[:1])
                        if len(d) > 1:
                            if len(d) - 1 >= MIN_REF:
                                _emit_copy(tok, 1, len(d) - 1)
                            else:
                                tok = None
                        uniform[key] = tok
                    if uniform[key] is not None:
                        continue
                segs.append(d)
    enc = iter(_encode_segments(segs))
    result = []
    for data, plan in zip(blocks, plans):
        out = bytearray()
        for st in plan:
            if st[0] == "enc":
                d = st[1]
                tok = uniform.get((d[0], len(d))) if d and d.count(d[:1]) == len(d) else None
                out += tok if tok is not None else next(enc)
            else:
                _emit_copy(out, st[1], st[2])
        result.append(bytes(out) if len(out) < len(data) else None)
    return result


def lzf_compress(data, plane_size=None):
    """LZF-Strom - kein vollstaendiger Kompressor, aber schnell und ausreichend.

    Gesucht werden nur Laeufe gleicher Bytes sowie identische Kanalebenen.
    Beides trifft bei Manga genau zu: grosse weisse Flaechen, konstanter
    Alpha-Kanal, und bei Graustufen sind R, G und B Byte fuer Byte gleich.

    Zwei an 206596 echten Kacheln nachgemessene Eigenschaften muessen gelten:
    Flag 1, und die Nutzlast ist nie groesser als die Rohdaten. Laesst sich ein
    Block nicht kleiner kodieren, kommt None zurueck - dann darf der Aufrufer
    keine Datei schreiben, sonst stuerzt Krita ab.
    """
    return lzf_compress_many([data], plane_size)[0]


# --------------------------------------------------------------------------
# Kachel-Datei
# --------------------------------------------------------------------------

class TileHeader:
    __slots__ = ("version", "tile_w", "tile_h", "pixel_size", "count")

    def __init__(self, version, tile_w, tile_h, pixel_size, count):
        self.version = version
        self.tile_w = tile_w
        self.tile_h = tile_h
        self.pixel_size = pixel_size
        self.count = count


def read_tile_header(blob):
    pos = 0
    fields = {}
    for _ in range(5):
        eol = blob.find(b"\n", pos)
        if eol < 0:
            raise KraError("Ebenendatei hat keinen lesbaren Kopf")
        try:
            key, value = blob[pos:eol].split(b" ", 1)
        except ValueError:
            raise KraError("Ebenendatei hat keinen lesbaren Kopf")
        fields[key.decode("ascii", "replace")] = value.decode("ascii", "replace")
        pos = eol + 1
    try:
        hdr = TileHeader(
            int(fields["VERSION"]), int(fields["TILEWIDTH"]),
            int(fields["TILEHEIGHT"]), int(fields["PIXELSIZE"]),
            int(fields["DATA"]),
        )
    except (KeyError, ValueError):
        raise KraError(f"Unerwarteter Ebenen-Kopf: {fields}")
    return hdr, pos


def iter_tiles(blob):
    """Liefert (x, y, rohe_pixel_bytes) fuer jede Kachel."""
    hdr, pos = read_tile_header(blob)
    expected = hdr.tile_w * hdr.tile_h * hdr.pixel_size
    for _ in range(hdr.count):
        eol = blob.find(b"\n", pos)
        if eol < 0:
            raise KraError("Kachel-Zeile abgeschnitten")
        parts = blob[pos:eol].decode("ascii", "replace").split(",")
        if len(parts) != 4:
            raise KraError(f"Unerwartete Kachel-Zeile: {parts}")
        x, y, _comp, size = int(parts[0]), int(parts[1]), parts[2], int(parts[3])
        pos = eol + 1
        payload = blob[pos:pos + size]
        pos += size
        if len(payload) != size:
            raise KraError("Kachel-Daten abgeschnitten")
        flag, body = payload[0], payload[1:]
        data = body if flag == 0 else lzf_decompress(body, expected)
        yield x, y, data


def _cut_tiles_np(bgra, width, height, tile_w, tile_h, pixel_size, skip_empty):
    """Kacheln mit numpy schneiden: auf volles Raster mit 0 auffuellen, dann
    (zeilen, spalten, kanal, y, x) - also je Kachel planar B,G,R,A."""
    tile_px = tile_w * tile_h
    ny, nx = -(-height // tile_h), -(-width // tile_w)
    img = np.zeros((ny * tile_h, nx * tile_w, 4), np.uint8)
    img[:height, :width] = np.frombuffer(bgra, np.uint8).reshape(height, width, 4)
    tiles = img.reshape(ny, tile_h, nx, tile_w, 4).transpose(0, 2, 4, 1, 3)
    if pixel_size == 8:
        tiles = np.repeat(tiles, 2, axis=2)     # B-low, B-high (= gleich), G-low ...
    tiles = np.ascontiguousarray(tiles).reshape(ny, nx, tile_px * pixel_size)
    keep = tiles.any(axis=2) if skip_empty else np.ones((ny, nx), bool)
    coords = [(ty, tx) for ty in range(ny) for tx in range(nx) if keep[ty, tx]]
    return coords, [tiles[ty, tx].tobytes() for ty, tx in coords]


def _cut_tiles_py(bgra, width, height, tile_w, tile_h, pixel_size, skip_empty):
    """Dasselbe ohne numpy: Kachel zeilenweise einsammeln, dann per strided
    slicing (laeuft in C) planar umsortieren. Liefert dieselben Bytes."""
    tile_px = tile_w * tile_h
    stride = width * 4
    ny, nx = -(-height // tile_h), -(-width // tile_w)
    empty_row = bytes(tile_w * 4)
    coords, blocks = [], []
    for ty in range(ny):
        for tx in range(nx):
            rows = []
            for row in range(tile_h):
                y = ty * tile_h + row
                if y >= height:
                    rows.append(empty_row)
                    continue
                start = y * stride + tx * tile_w * 4
                end = min(start + tile_w * 4, y * stride + stride)
                chunk = bgra[start:end]
                if len(chunk) < tile_w * 4:
                    chunk = chunk + bytes(tile_w * 4 - len(chunk))
                rows.append(chunk)
            inter = b"".join(rows)
            chans = [inter[c::4] for c in range(4)]
            if pixel_size == 8:
                chans = [p for c in chans for p in (c, c)]
            planar = b"".join(chans)
            if len(planar) != tile_px * pixel_size:
                raise KraError("Interne Kachelgroesse falsch")
            if skip_empty and not any(planar):
                continue
            coords.append((ty, tx))
            blocks.append(planar)
    return coords, blocks

def build_tile_blob(bgra, width, height, tile_w=64, tile_h=64, pixel_size=4,
                    skip_empty=False):
    """Baut eine Ebenendatei aus einem BGRA-Puffer (zeilenweise, 4 Byte/Pixel).

    Deckt das gesamte Bild mit einem Kachelraster ab 0,0 ab; Kacheln am Rand
    werden mit dem letzten Pixel-Wert 0 aufgefuellt (liegt ausserhalb der
    Leinwand und ist damit unsichtbar).

    pixel_size 8 schreibt 16 Bit pro Kanal (RGBA16). Krita legt dann jedes Byte
    eines Pixels als eigene Ebene ab: B-low, B-high, G-low, ... Aus 8 Bit wird
    v * 257, also low == high - dieselbe Ebene zweimal, was lzf_compress als
    Referenz kodiert.

    skip_empty laesst voll transparente Kacheln (alle Bytes 0) weg - so speichert
    Krita selbst duenn besetzte Ebenen. Nur zulaessig, wenn der Standardpixel
    der Ebene 0 ist.
    """
    if pixel_size not in (4, 8):
        raise KraError(f"{pixel_size} Byte/Pixel werden nicht unterstuetzt")
    stride = width * 4
    if len(bgra) != stride * height:
        raise KraError(f"Pixelpuffer hat {len(bgra)} statt {stride * height} Bytes")

    tile_px = tile_w * tile_h
    cut = _cut_tiles_np if np is not None else _cut_tiles_py
    coords, blocks = cut(bgra, width, height, tile_w, tile_h, pixel_size,
                         skip_empty)
    packed = lzf_compress_many(blocks, tile_px)

    chunks = []
    for (ty, tx), data in zip(coords, packed):
        if data is None:
            raise KraError(
                f"Kachel bei {tx * tile_w},{ty * tile_h} laesst sich nicht "
                "komprimieren - Krita vertraegt keine Kachel, die groesser als "
                "die Rohdaten ist. Bitte melden, mit welchem Bild das passiert.")
        payload = b"\x01" + data                         # 1 = LZF
        chunks.append(f"{tx * tile_w},{ty * tile_h},LZF,{len(payload)}\n".encode("ascii"))
        chunks.append(payload)
    count = len(coords)

    header = (
        f"VERSION 2\nTILEWIDTH {tile_w}\nTILEHEIGHT {tile_h}\n"
        f"PIXELSIZE {pixel_size}\nDATA {count}\n"
    ).encode("ascii")
    return header + b"".join(chunks)


# --------------------------------------------------------------------------
# Dokument
# --------------------------------------------------------------------------

class KraDocument:
    def __init__(self, path):
        self.path = str(path)
        try:
            with zipfile.ZipFile(self.path) as z:
                self._names = z.namelist()
                maindoc = z.read("maindoc.xml")
        except KeyError:
            raise KraError("maindoc.xml fehlt - das ist keine gueltige .kra")
        except zipfile.BadZipFile:
            raise KraError("Datei ist kein lesbares ZIP - .kra defekt?")

        self.tree = ET.ElementTree(ET.fromstring(maindoc))
        image = self.tree.getroot().find("k:IMAGE", _NS)
        if image is None:
            raise KraError("maindoc.xml enthaelt kein <IMAGE>")
        self.image = image
        self.doc_name = image.get("name") or ""
        try:
            self.width = int(image.get("width"))
            self.height = int(image.get("height"))
        except (TypeError, ValueError):
            raise KraError("Bildgroesse in maindoc.xml nicht lesbar")
        self.colorspace = image.get("colorspacename") or ""
        self.xres = _float(image.get("x-res"), 72.0)
        self.yres = _float(image.get("y-res"), 72.0)

    def layers_element(self):
        layers = self.image.find("k:layers", _NS)
        if layers is None:
            raise KraError("Dokument hat keine Ebenen")
        return layers

    def top_level_layers(self):
        layers = self.image.find("k:layers", _NS)
        return list(layers.findall("k:layer", _NS)) if layers is not None else []

    def background_layer(self):
        """Unterste Ebene der obersten Ebene - in maindoc.xml steht sie zuletzt."""
        layers = self.top_level_layers()
        if not layers:
            raise KraError("Dokument hat keine Ebenen")
        bottom = layers[-1]
        if bottom.get("nodetype") != "paintlayer":
            raise KraError(
                f"Unterste Ebene ist {bottom.get('nodetype')!r} "
                f"({bottom.get('name')!r}), keine Malebene"
            )
        return bottom

    def layer_file(self, layer):
        return f"{self.doc_name}/layers/{layer.get('filename')}"

    def read_layer_header(self, layer):
        with zipfile.ZipFile(self.path) as z:
            with z.open(self.layer_file(layer)) as fh:
                head = fh.read(256)
        return read_tile_header(head)[0]

    def describe(self):
        return [
            (l.get("name") or "", l.get("nodetype") or "", l.get("visible") == "1")
            for l in self.top_level_layers()
        ]


class OutputKra:
    """Die neue .kra - erst vollstaendig im Speicher.

    So wird das PNG aus genau dem gerendert, was hinterher in der Datei steht,
    und mergedimage.png/preview.png lassen sich vor dem Schreiben ersetzen.
    maindoc.xml kommt beim Schreiben aus doc.tree, Aenderungen dort gelten.
    """

    def __init__(self, doc):
        self.doc = doc
        self._entries = {}          # name -> [date_time, external_attr, daten]
        # Fertiges Bild der untersten Ebene(n), damit render() den Clean nicht
        # Kachel fuer Kachel neu zusammensetzen muss:
        #   {"nodes": [ebenen-elemente], "bgra": (bytes, w, h)}  oder
        #   {"nodes": [...], "png": kritas mergedimage.png der Clean-.kra}
        self.base = None
        with zipfile.ZipFile(doc.path) as z:
            for info in z.infolist():
                self._entries[info.filename] = [
                    info.date_time, info.external_attr, z.read(info.filename)]

    def names(self):
        return list(self._entries)

    def has(self, name):
        return name in self._entries

    def read(self, name):
        if name == "maindoc.xml":
            return self.maindoc()
        try:
            return self._entries[name][2]
        except KeyError:
            raise KraError(f"Eintrag fehlt in der .kra: {name}")

    def set(self, name, data):
        if name in self._entries:
            self._entries[name][2] = data
        else:
            self._entries[name] = [time.localtime()[:6], 0o644 << 16, data]

    def remove(self, name):
        self._entries.pop(name, None)

    def maindoc(self):
        # default_namespace ausdruecklich: haengt sonst an der globalen
        # ET-Registrierung, und die kann jedes andere Modul verstellen -
        # dann steht <ns0:DOC> drin und Krita oeffnet die Datei nicht.
        xml = tostring_default_ns(self.doc.tree.getroot(), KRA_NS,
                                  encoding="UTF-8", xml_declaration=True)
        return _restore_doctype(xml)

    def write(self, out_path):
        tmp = str(out_path) + ".part"
        # Stufe 1: die Ebenen sind schon LZF-gepackt, hoehere Stufen kosten
        # nur Zeit (nachgemessen: gleich gross, halb so schnell).
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zout:
            # mimetype muss laut ODF-Konvention unkomprimiert zuerst stehen
            names = sorted(self._entries, key=lambda n: n != "mimetype")
            for name in names:
                date_time, attr, data = self._entries[name]
                if name == "maindoc.xml":
                    data = self.maindoc()
                info = zipfile.ZipInfo(name, date_time=date_time)
                info.compress_type = (zipfile.ZIP_STORED if name == "mimetype"
                                      else zipfile.ZIP_DEFLATED)
                info.external_attr = attr
                zout.writestr(info, data)
        shutil.move(tmp, str(out_path))


def tostring_default_ns(root, uri, **kw):
    """Wie ET.tostring, aber mit uri sicher als Standard-Namensraum
    (<DOC xmlns="...">). ET haengt dafuer sonst an der globalen
    register_namespace-Tabelle, die jedes Modul verstellen kann; und
    default_namespace= lehnt Attribute ohne Namensraum ab - bei Krita alle."""
    root = copy.deepcopy(root)
    prefix = "{" + uri + "}"
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith(prefix):
            el.tag = el.tag[len(prefix):]
    attrs = dict(root.attrib)               # xmlns zuerst, wie Krita es schreibt
    root.attrib.clear()
    root.set("xmlns", uri)
    root.attrib.update(attrs)
    return ET.tostring(root, **kw)


def node_entries(names, doc_name, filename):
    """Alle ZIP-Eintraege einer Ebene/Maske: 'layer7', 'layer7.icc',
    'layer7.shapelayer/content.svg' ... - aber nicht 'layer70'."""
    base = f"{doc_name}/layers/{filename}"
    return [n for n in names if n == base or n.startswith(base + ".")]


def replace_background(src_path, bgra, img_w, img_h):
    """Kopie von src_path im Speicher, in der die unterste Malebene die
    uebergebenen Pixel (8-Bit BGRA) traegt. Gibt (OutputKra, ebenenname)."""
    doc = KraDocument(src_path)
    if (img_w, img_h) != (doc.width, doc.height):
        raise KraError(
            f"Groesse passt nicht: Clean ist {img_w}x{img_h}, "
            f"die .kra ist {doc.width}x{doc.height}"
        )

    layer = doc.background_layer()
    # Farbraum zuerst: GRAYAU16 haette ebenfalls 8 Byte/Pixel und wuerde von
    # einer reinen Groessenpruefung nicht erwischt.
    space = layer.get("colorspacename") or doc.colorspace
    want = {"RGBA": 4, "RGBA16": 8}
    if space not in want:
        raise KraError(
            f"Ebene ist {space}, nicht RGBA oder RGBA16 - "
            "SwapR kann nur 8- und 16-Bit-RGBA-Ebenen umbauen")
    hdr = doc.read_layer_header(layer)
    if hdr.pixel_size != want[space]:
        raise KraError(
            f"Ebene ist {space}, hat aber {hdr.pixel_size} Byte/Pixel - "
            "das passt nicht zusammen")

    # Offset der Ebene zuruecksetzen, wir schreiben ab 0,0. Die Deckkraft auch:
    # beim Typesetten wird das Raw gern abgedunkelt, der Clean soll voll decken.
    layer.set("x", "0")
    layer.set("y", "0")
    layer.set("opacity", "255")

    out = OutputKra(doc)
    out.set(doc.layer_file(layer),
            build_tile_blob(bgra, img_w, img_h, hdr.tile_w, hdr.tile_h, hdr.pixel_size))
    out.base = {"nodes": [layer], "bgra": (bgra, img_w, img_h)}
    return out, layer.get("name") or ""


_NUMBERED = re.compile(r"^(.*?)(\d+)$")


def transplant_layers(ts_path, clean_path):
    """Ersetzt die unterste Malebene von ts_path durch alle Ebenen der
    Clean-.kra - byte-identisch, also verlustfrei und weiter bearbeitbar.

    Gibt (OutputKra, name_der_ersetzten_ebene, [namen_der_clean_ebenen]).
    """
    doc = KraDocument(ts_path)
    clean = KraDocument(clean_path)
    if (clean.width, clean.height) != (doc.width, doc.height):
        raise KraError(
            f"Groesse passt nicht: Clean ist {clean.width}x{clean.height}, "
            f"die .kra ist {doc.width}x{doc.height} - "
            "eine Clean-.kra kann nicht skaliert werden")

    bottom = doc.background_layer()
    new_layers = clean.top_level_layers()
    if not new_layers:
        raise KraError("Clean-.kra hat keine Ebenen")
    for el in new_layers:
        for node in el.iter():
            if node.get("keyframes"):
                raise KraError(f"Clean-Ebene {node.get('name')!r} ist animiert - "
                               "wird nicht unterstuetzt")
            if node.get("layerstyle"):
                raise KraError(f"Clean-Ebene {node.get('name')!r} hat einen Ebenenstil - "
                               "wird nicht unterstuetzt")

    out = OutputKra(doc)

    # Raw-Ebene samt Masken und Dateien raus
    for node in bottom.iter():
        if node.get("filename"):
            for n in node_entries(out.names(), doc.doc_name, node.get("filename")):
                out.remove(n)

    # Neue Dateinamen, die mit nichts im TS kollidieren
    used = [node.get("filename") for node in doc.image.iter() if node.get("filename")]
    counter = max([int(m.group(2)) for m in map(_NUMBERED.match, used) if m] + [0]) + 1
    uuids = {node.get("uuid") for node in doc.image.iter() if node.get("uuid")}

    copies = [copy.deepcopy(el) for el in new_layers]
    with zipfile.ZipFile(clean.path) as z:
        clean_names = z.namelist()
        merged = z.read("mergedimage.png") if "mergedimage.png" in clean_names else None
        for el in copies:
            for node in el.iter():
                node.attrib.pop("selected", None)
                if node.get("uuid") in uuids:
                    node.set("uuid", "{%s}" % uuid.uuid4())
                old = node.get("filename")
                if not old:
                    continue
                m = _NUMBERED.match(old)
                new = f"{m.group(1) if m else old}{counter}"
                counter += 1
                node.set("filename", new)
                src_base = f"{clean.doc_name}/layers/{old}"
                for n in node_entries(clean_names, clean.doc_name, old):
                    out.set(f"{doc.doc_name}/layers/{new}{n[len(src_base):]}", z.read(n))

    layers = doc.layers_element()
    pos = list(layers).index(bottom)
    layers.remove(bottom)
    for i, el in enumerate(copies):
        layers.insert(pos + i, el)
    if merged is not None:
        out.base = {"nodes": copies, "png": merged}

    return out, bottom.get("name") or "", [el.get("name") or "" for el in copies]


_DOCTYPE = (
    b"<!DOCTYPE DOC PUBLIC '-//KDE//DTD krita 2.0//EN' "
    b"'http://www.calligra.org/DTD/krita-2.0.dtd'>"
)


def _restore_doctype(xml_bytes):
    """ElementTree wirft die DOCTYPE-Zeile weg; Krita erwartet sie."""
    if b"<!DOCTYPE" in xml_bytes:
        return xml_bytes
    idx = xml_bytes.find(b"?>")
    if idx < 0:
        return _DOCTYPE + b"\n" + xml_bytes
    return xml_bytes[:idx + 2] + b"\n" + _DOCTYPE + xml_bytes[idx + 2:]


def _float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------

_NUM = re.compile(r"\d+")


def page_number(filename):
    """Erste Zahl im Dateinamen - 'page 1-Recuperado.jpg' -> 1, '10.png.kra' -> 10."""
    stem = filename
    for suffix in (".kra", ".psd"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
    m = _NUM.search(stem)
    return int(m.group()) if m else None
