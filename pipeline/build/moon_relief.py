"""moon/relief.png – a shaded-relief picture of the Moon map, blended over the hexes by the browser.

One grey value per 25 km hex cannot show craters, because most craters are smaller than a hex. This builder resamples
the full LDEM_16 raster (16 px/deg, about 1.9 km; read from data/raw, the interim keeps only every second pixel) onto
the map plane of moon/world.json at SIZE × SIZE pixels and writes an 8-bit grey PNG:

* 128 is flat ground at the middle height.
* Brighter: a slope facing the light. Darker: a slope facing away. The light comes from the upper left of the picture
  at ALTITUDE_DEG, the usual convention for shaded relief; it is a drawing convention, not the real Sun (near the pole
  the Sun sits at the horizon and moves round the whole sky).
* A mild tone for height: high ground a little lighter, deep basins a little darker.

Pixels more than PAST_EDGE_DEG north of the map edge are plain 128: the corners of the square frame reach past the
antipode of the pole, where the projection folds, so they show no terrain.

The browser draws it with the "hard-light" blend, so 128 leaves a hex colour unchanged. Standard library only: the
PNG is written with zlib.
"""

from __future__ import annotations

import json
import math
import struct
import sys
import zlib
from array import array
from pathlib import Path

from ..core.moon import MOON_R_KM, read_label
from ..core.paths import RAW, WEB_DATA

REQUIRES = ["moon_lola", "moon/world.json"]
PRODUCES = ["moon/relief.png"]

NAME = "moon/relief.png"
SIZE = 3072  # pixels per side; the map is about 5,060 km wide, so 1.6 km per pixel (LDEM_16 is 1.9 km)
ALTITUDE_DEG = 45.0
Z_FACTOR = 2.5  # vertical exaggeration: slopes averaged over 2 km are gentle
TONE_M = 6000.0  # height difference from the median that gives the full height tone
TONE_LEVELS = 26.0
LIT_LEVELS, SHADOW_LEVELS = 105.0, 120.0
PAST_EDGE_DEG = 1.0


def _dem():
    L = read_label((RAW / "moon_lola" / "ldem_16.lbl").read_text(errors="replace"))
    lines, samples = int(L["LINES"]), int(L["LINE_SAMPLES"])
    res = float(L["MAP_RESOLUTION"].split()[0])
    scale = float(L["SCALING_FACTOR"])
    if L["SAMPLE_TYPE"] != "LSB_INTEGER" or L["SAMPLE_BITS"] != "16":
        raise RuntimeError(f"moon_relief: unexpected label {L['SAMPLE_TYPE']} {L['SAMPLE_BITS']}")
    dn = array("h")
    dn.frombytes((RAW / "moon_lola" / "ldem_16.img").read_bytes())
    if len(dn) != lines * samples:
        raise RuntimeError(f"moon_relief: {len(dn)} samples, label says {lines * samples}")
    if sys.byteorder == "big":
        dn.byteswap()
    return dn, lines, samples, res, scale


def _heights(world: dict) -> array:
    """Height in metres at every pixel centre of the SIZE × SIZE picture (bilinear from LDEM_16), and the mask of
    pixels past the map edge."""
    dn, lines, samples, res, scale = _dem()
    half = world["projection"]["half"]
    side = world["width"]
    step = side / SIZE
    two_r = 2 * MOON_R_KM
    hypot, asin, atan2, deg = math.hypot, math.asin, math.atan2, math.degrees
    out = array("f", bytes(4 * SIZE * SIZE))
    past = bytearray(SIZE * SIZE)
    edge = world["projection"]["edge_lat"] + PAST_EDGE_DEG
    k = 0
    for py in range(SIZE):
        dy = half - (py + 0.5) * step
        for px in range(SIZE):
            dx = (px + 0.5) * step - half
            r = hypot(dx, dy)
            lat = deg(2 * asin(min(1.0, r / two_r))) - 90.0
            if lat > edge:
                past[k] = 1
                k += 1
                continue
            lon = deg(atan2(dx, dy)) % 360.0 if r > 0 else 0.0
            fr = (90.0 - lat) * res - 0.5
            fc = lon * res - 0.5
            r0 = int(fr)
            if r0 > lines - 2:
                r0 = lines - 2
            c0 = math.floor(fc)
            tr, tc = min(1.0, fr - r0), fc - c0  # the last row is half a pixel short of the pole
            c1 = (c0 + 1) % samples
            c0 %= samples
            a = r0 * samples
            b = a + samples
            top = dn[a + c0] + (dn[a + c1] - dn[a + c0]) * tc
            bot = dn[b + c0] + (dn[b + c1] - dn[b + c0]) * tc
            out[k] = (top + (bot - top) * tr) * scale
            k += 1
    return out, past


def _shade(h: array, past: bytearray, metres_per_px: float) -> list[bytes]:
    """Rows of grey bytes: hillshade plus the height tone."""
    alt = math.radians(ALTITUDE_DEG)
    lx = ly = -math.cos(alt) * math.sqrt(0.5)  # towards the light: left and up (y grows downward)
    lz = math.sin(alt)
    inv = Z_FACTOR / (2 * metres_per_px)
    inside = sorted(h[k] for k in range(0, len(h), 97) if not past[k])
    median = inside[len(inside) // 2]
    sqrt = math.sqrt
    N = SIZE
    rows = []
    for y in range(N):
        up = (y - 1 if y else 0) * N
        dn_ = (y + 1 if y < N - 1 else y) * N
        at = y * N
        row = bytearray(N)
        for x in range(N):
            if past[at + x]:
                row[x] = 128
                continue
            xl = x - 1 if x else 0
            xr = x + 1 if x < N - 1 else x
            gx = (h[at + xr] - h[at + xl]) * inv
            gy = (h[dn_ + x] - h[up + x]) * inv
            d = (lz - gx * lx - gy * ly) / sqrt(1.0 + gx * gx + gy * gy) - lz
            g = 128.0 + (d / (1.0 - lz) * LIT_LEVELS if d > 0 else d / lz * SHADOW_LEVELS)
            t = (h[at + x] - median) / TONE_M
            g += (1.0 if t > 1 else -1.0 if t < -1 else t) * TONE_LEVELS
            row[x] = 0 if g < 0 else 255 if g > 255 else int(g)
        rows.append(bytes(row))
    return rows


def _png(rows: list[bytes]) -> bytes:
    """8-bit greyscale PNG, 'Up' filter (each row stored as its difference from the row above)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    prev = bytes(len(rows[0]))
    for row in rows:
        raw.append(2)
        raw += bytes((a - b) & 255 for a, b in zip(row, prev))
        prev = row
    ihdr = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def build() -> None:
    world = json.loads((WEB_DATA / "moon" / "world.json").read_text())
    h, past = _heights(world)
    data = _png(_shade(h, past, world["width"] * 1000 / SIZE))
    dest = WEB_DATA / NAME
    tmp = dest.with_suffix(".png.tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(dest)
    except OSError as err:
        raise RuntimeError(f"moon_relief: cannot write {dest}: {err}") from err
    print(f"    → web/data/{NAME} ({len(data) / 1e6:.1f} MB), {SIZE}×{SIZE} px, "
          f"{world['width'] / SIZE:.2f} km per pixel, heights {min(h):.0f} to {max(h):.0f} m, {sum(past)} px past the map edge")


def check(web_dir: Path) -> list[tuple[str, str]]:
    p = Path(web_dir) / NAME
    if not p.exists():
        return [("NOTE", f"{NAME} not built")]
    head = p.read_bytes()[:26]
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return [("FAIL", f"{NAME}: not a PNG file")]
    w, h, bits, colour = struct.unpack(">IIBB", head[16:26])
    ok = (w, h, bits, colour) == (SIZE, SIZE, 8, 0)
    return [("PASS" if ok else "FAIL", f"{NAME}: {w}×{h} px, {bits}-bit, colour type {colour}")]
