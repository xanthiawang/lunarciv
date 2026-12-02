"""moon/nac.json and moon/nac/<SITE>.png + .bin – close-ups of the LROC NAC terrain models (source moon_nac).

For each terrain model the builder averages the DTM and its orthophoto over square blocks of k × k posts, k chosen so
the picture has at most MAX_PX pixels, and writes:

* moon/nac/<SITE>.png, RGBA: R the orthophoto, stretched so 0.5 % of the lit pixels are black and 0.5 % white;
  G a hillshade of the DTM (light from the upper left of the picture at 45°, slopes doubled so flat mare shows
  its small craters; 128 is flat ground); B the height,
  1st percentile → 0, 99th → 255, for colouring; A 255 where the DTM has a height, 128 where only the photo has
  data (posts without a height, mostly in shadow), 0 where neither has.
* moon/nac/<SITE>.bin, little-endian uint16 heights on a coarser grid (long side at most GRID_LONG), height =
  h0 + value × step metres, 65535 = no height. The browser reads heights and slopes under the pointer from it.
* moon/nac.json: per map place (lander, Artemis region, crater), its terrain models with size, metres per pixel,
  projection (to turn a pixel into latitude and longitude), north direction, the lander's pixel where it is inside the
  picture, the LOLA tie error from the README, and the footprint on the map.

Heights are metres above the 1,737.4 km reference sphere, as in the DTM. Standard library only.
"""

from __future__ import annotations

import json
import math
import struct
import sys
import zlib
from array import array
from itertools import repeat
from operator import add, mul
from pathlib import Path

from ..core.moon import MoonProjection
from ..core.paths import RAW, WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["moon_nac", "moon_sites", "moon/world.json"]
PRODUCES = ["moon/nac.json"]

NAME = "moon/nac.json"
OUT_DIR = "moon/nac"
MAX_PX = 900_000
GRID_LONG = 400
ALTITUDE_DEG = 45.0
Z_FACTOR = 2.0
LIT_LEVELS, SHADOW_LEVELS = 105.0, 120.0
NO_HEIGHT = 65535


def _blocks(path: Path, offset: int, W: int, H: int, k: int, code: str) -> tuple[list[float], int, int]:
    """Mean of each k × k block of a little-endian raster. Heights ('f'): mean of the posts that have a height, NaN
    when fewer than half do (the DTM marks posts without a height, mostly in shadow, with 0xFF7FFFFB = −3.4e38).
    Orthophotos ('H', 'h'): plain mean; a signed orthophoto's −32768 (no data) counts as 0."""
    size = array(code).itemsize
    ow, oh = W // k, H // k
    out: list[float] = []
    half = k * k / 2
    nan = float("nan")
    valid_f = (-1e30).__lt__
    with open(path, "rb") as f:
        for oy in range(oh):
            f.seek(offset + oy * k * W * size)
            buf = f.read(k * W * size)
            if len(buf) != k * W * size:
                raise RuntimeError(f"moon_nac: {path.name} ends early at block row {oy}")
            a = array(code)
            a.frombytes(buf)
            if sys.byteorder == "big":
                a.byteswap()
            if code == "h":
                a = array("h", map(max, a, repeat(0)))
            acc = [0.0] * ow
            if code == "f":
                ok = list(map(valid_f, a))
                a = list(map(mul, a, ok))  # −3.4e38 × False = −0.0
                cnt = [0] * ow
            for r in range(k):
                base = r * W
                for c in range(k):
                    acc = list(map(add, acc, a[base + c: base + ow * k: k]))
                    if code == "f":
                        cnt = list(map(add, cnt, ok[base + c: base + ow * k: k]))
            if code == "f":
                out.extend([v / n if n >= half else nan for v, n in zip(acc, cnt)])
            else:
                inv = 1.0 / (k * k)
                out.extend([v * inv for v in acc])
    return out, ow, oh


def _pct(vals: list[float], qs: tuple[float, ...]) -> list[float]:
    v = sorted(vals)
    return [v[min(len(v) - 1, int(q * len(v)))] for q in qs]


def _forward(s: dict, lat: float, lon: float) -> tuple[float, float]:
    """(lat, lon) → projection metres of the site's DTM."""
    R = s["radius_m"]
    d = ((lon - s["lon0"] + 180.0) % 360.0) - 180.0
    if s["proj"] == "polar_stereographic":
        rho = 2 * R * s["k0"] * math.tan(math.radians(90.0 + lat) / 2)
        return rho * math.sin(math.radians(d)), rho * math.cos(math.radians(d))
    return R * math.radians(d) * math.cos(math.radians(s["lat_ts"])), R * math.radians(lat)


def _inverse(s: dict, x: float, y: float) -> tuple[float, float]:
    R = s["radius_m"]
    if s["proj"] == "polar_stereographic":
        lat = -90.0 + 2 * math.degrees(math.atan(math.hypot(x, y) / (2 * R * s["k0"])))
        lon = s["lon0"] + math.degrees(math.atan2(x, y))
    else:
        lat = math.degrees(y / R)
        lon = s["lon0"] + math.degrees(x / (R * math.cos(math.radians(s["lat_ts"]))))
    return lat, ((lon + 180.0) % 360.0) - 180.0


def _png_rgba(rows: list[bytes], width: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    prev = bytes(len(rows[0]))
    for row in rows:  # 'Up' filter
        raw.append(2)
        raw += bytes((a - b) & 255 for a, b in zip(row, prev))
        prev = row
    ihdr = struct.pack(">IIBBBBB", width, len(rows), 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def _site(s: dict, raw: Path, out_dir: Path) -> dict:
    W, H = s["samples"], s["lines"]
    s = {**s, "k0": (1.0 - math.sin(math.radians(s["lat0"]))) / 2.0 if s["proj"] == "polar_stereographic" else None}
    k = max(1, math.ceil(math.sqrt(W * H / MAX_PX)))
    h, ow, oh = _blocks(raw / s["dtm"], s["dtm_offset"], W, H, k, "f")
    o, _, _ = _blocks(raw / s["ortho"], s["ortho_offset"], W, H, k, s["ortho_code"])
    px_m = s["scale_m"] * k
    valid = [v for v in h if v == v]
    if not valid:
        raise RuntimeError(f"moon_nac: {s['id']} has no heights")
    lit = [v for v in o[::7] if v > 0]
    o_lo, o_hi = _pct(lit, (0.005, 0.995)) if lit else (0.0, 1.0)
    h_lo, h_hi = _pct(valid[::3], (0.01, 0.99))
    alt = math.radians(ALTITUDE_DEG)
    lx = ly = -math.cos(alt) * math.sqrt(0.5)
    lz = math.sin(alt)
    inv2 = Z_FACTOR / (2 * px_m)
    rows = []
    for y in range(oh):
        row = bytearray(4 * ow)
        at, up, dn = y * ow, max(0, y - 1) * ow, min(oh - 1, y + 1) * ow
        for x in range(ow):
            c = h[at + x]
            j = 4 * x
            if c != c:  # no height: the photo only
                ov = o[at + x]
                if ov > 0:
                    p = (ov - o_lo) / (o_hi - o_lo) if o_hi > o_lo else 0.0
                    row[j] = 0 if p <= 0 else 255 if p >= 1 else int(p * 255)
                    row[j + 3] = 128
                continue
            xl, xr = h[at + max(0, x - 1)], h[at + min(ow - 1, x + 1)]
            yu, yd = h[up + x], h[dn + x]
            gx = ((xr if xr == xr else c) - (xl if xl == xl else c)) * inv2
            gy = ((yd if yd == yd else c) - (yu if yu == yu else c)) * inv2
            d = (lz - gx * lx - gy * ly) / math.sqrt(1.0 + gx * gx + gy * gy) - lz
            shade = (128.0 + (d / (1.0 - lz) * LIT_LEVELS if d > 0 else d / lz * SHADOW_LEVELS)) / 255.0
            p = (o[at + x] - o_lo) / (o_hi - o_lo) if o_hi > o_lo else 0.0
            t = (c - h_lo) / (h_hi - h_lo) if h_hi > h_lo else 0.5
            row[j] = 0 if p <= 0 else 255 if p >= 1 else int(p * 255)
            row[j + 1] = 0 if shade <= 0 else 255 if shade >= 1 else int(shade * 255)
            row[j + 2] = 0 if t <= 0 else 255 if t >= 1 else int(t * 255)
            row[j + 3] = 255
        rows.append(bytes(row))
    (out_dir / f"{s['id']}.png").write_bytes(_png_rgba(rows, ow))

    # coarse height grid for the pointer read-out
    m = max(1, math.ceil(max(ow, oh) / GRID_LONG))
    gw, gh = ow // m, oh // m
    grid = []
    for gy in range(gh):
        for gx in range(gw):
            vals = [h[(gy * m + r) * ow + gx * m + c] for r in range(m) for c in range(m)]
            vals = [v for v in vals if v == v]
            grid.append(sum(vals) / len(vals) if len(vals) * 2 >= m * m else None)
    gv = [v for v in grid if v is not None]
    h0 = math.floor(min(gv))
    step = max(0.1, math.ceil((max(gv) - h0) / 65000 * 10) / 10)
    q = array("H", (NO_HEIGHT if v is None else min(NO_HEIGHT - 1, round((v - h0) / step)) for v in grid))
    if sys.byteorder == "big":
        q.byteswap()
    (out_dir / f"{s['id']}.bin").write_bytes(q.tobytes())

    # placement: pixel ↔ projection metres ↔ lat/lon
    def pix(lat, lon):
        X, Y = _forward(s, lat, lon)
        return (X - s["ulx"]) / px_m, (s["uly"] - Y) / px_m

    def ll(px, py):
        return _inverse(s, s["ulx"] + px * px_m, s["uly"] - py * px_m)

    clat, clon = ll(ow / 2, oh / 2)
    nx, ny = pix(clat + 0.01, clon)
    north = math.degrees(math.atan2(nx - ow / 2, -(ny - oh / 2)))  # clockwise from picture-up
    ring = [(0, 0), (ow / 2, 0), (ow, 0), (ow, oh / 2), (ow, oh), (ow / 2, oh), (0, oh), (0, oh / 2)]
    return {
        "id": s["id"], "title": s["title"], "w": ow, "h": oh, "px_m": round(px_m, 3), "k": k,
        "proj": s["proj"], "radius_m": s["radius_m"], "lon0": s["lon0"], "lat_ts": s["lat_ts"], "k0": s["k0"],
        "ulx": s["ulx"], "uly": s["uly"], "north_deg": round(north, 2),
        "lat": round(clat, 4), "lon": round(clon, 4),
        "grid": {"w": gw, "h": gh, "m": m, "h0": h0, "step": step},
        "height_m": [round(min(valid)), round(max(valid))], "height_p": [round(h_lo, 1), round(h_hi, 1)],
        "lola_rms_m": s["lola_rms_m"], "lola_tracks": s["lola_tracks"], "post_m": s["post_m"],
        "image_date": s["image_date"], "ortho_image": s["ortho_image"], "url": s["url"],
        "_ring_ll": [ll(px, py) for px, py in ring], "_pix": pix,
        "_area_km2": ow * oh * px_m * px_m / 1e6, "_valid": len(valid) / len(h),
    }


def build() -> None:
    nac = load_interim("moon_nac")
    sites_src = load_interim("moon_sites")
    world = json.loads((WEB_DATA / "moon" / "world.json").read_text())
    p = world["projection"]
    proj = MoonProjection(edge_lat=p["edge_lat"], margin=p["margin"])
    landers = {l["id"]: l for l in sites_src["landers"]}
    feats = {l["name"]: l for l in world.get("labels", [])}
    raw_root = RAW / "moon_nac"
    out_dir = WEB_DATA / OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    groups: dict[tuple, dict] = {}
    for s in nac["sites"]:
        info = _site(s, raw_root / s["id"], out_dir)
        key = tuple(s["tags"])
        g = groups.setdefault(key, {"tags": list(key), "sites": []})
        marks = []
        for t in key:
            if t in landers:
                L = landers[t]
                mx, my = info["_pix"](L["lat"], L["lon"])
                if 0 <= mx <= info["w"] and 0 <= my <= info["h"]:
                    marks.append({"id": t, "name": L["name"], "x": round(mx, 1), "y": round(my, 1),
                                  "approx": t in set(sites_src.get("approx", [])) or bool(L.get("approx"))})
        info["marks"] = marks
        info["footprint"] = [round(v, 2) for la, lo in info["_ring_ll"] for v in proj(lo, la)]
        print(f"    {s['id']}: {info['w']}×{info['h']} px at {info['px_m']:g} m, {info['_area_km2']:.0f} km², "
              f"{100 * info['_valid']:.0f}% heights, marks {[m['id'] for m in marks]}")
        for k_ in [k_ for k_ in info if k_.startswith("_")]:
            del info[k_]
        g["sites"].append(info)

    out = []
    for key, g in groups.items():
        names = []
        anchor = None
        for t in key:
            if t in landers:
                names.append(landers[t]["name"])
                anchor = anchor or proj(landers[t]["lon"], landers[t]["lat"])
            elif t.startswith("artemis:"):
                names.append(t.split(":", 1)[1])
            elif t.startswith("crater:"):
                names.append(t.split(":", 1)[1] + " 撞击坑")
        if key[0].startswith("artemis:"):
            name = "阿耳忒弥斯候选区 " + "、".join(names)
        elif key[0].startswith("crater:"):
            name = names[0]
        else:
            name = "、".join(names)
        if anchor is None:
            xs = [sum(s["footprint"][0::2]) / 8 for s in g["sites"]]
            ys = [sum(s["footprint"][1::2]) / 8 for s in g["sites"]]
            anchor = (sum(xs) / len(xs), sum(ys) / len(ys))
        missing = [t for t in key if t in landers and not any(m["id"] == t for s in g["sites"] for m in s["marks"])]
        if missing:
            print(f"    ! {name}: {missing} not inside any of its terrain models")
        crater = next((t.split(":", 1)[1] for t in key if t.startswith("crater:")), None)
        if crater and crater not in feats:
            print(f"    ! crater {crater!r} not among the map labels")
        out.append({"id": "-".join(s["id"] for s in g["sites"][:1]).lower(), "name": name, "tags": g["tags"],
                    "x": round(anchor[0], 1), "y": round(anchor[1], 1), "sites": g["sites"]})

    write_web(NAME, {
        "source": {
            "title": "LROC 窄角相机立体地形模型",
            "credit": "NASA/GSFC/亚利桑那州立大学 LROC 团队",
            "ref": "Henriksen et al. 2017, Icarus 283, 122–137",
            "homepage": "https://pds.mcp.nasa.gov/data/store/img/lunar_reconnaissance_orbiter/pds4/lroc/"
                        "lro-l-lroc-5-rdr/LROLRC_2001/DATA/SDP/NAC_DTM/",
        },
        "png": "R 正射影像，G 晕渲，B 高度（第 1 到第 99 百分位），A 有无高程",
        "groups": out,
    })
    print(f"    → web/data/{NAME}: {len(out)} places, {sum(len(g['sites']) for g in out)} terrain models")


def check(web_dir: Path) -> list[tuple[str, str]]:
    p = Path(web_dir) / NAME
    if not p.exists():
        return [("NOTE", f"{NAME} not built")]
    d = json.loads(p.read_text())
    bad = []
    n = 0
    for g in d["groups"]:
        for s in g["sites"]:
            n += 1
            png = Path(web_dir) / OUT_DIR / f"{s['id']}.png"
            bin_ = Path(web_dir) / OUT_DIR / f"{s['id']}.bin"
            if not png.exists() or struct.unpack(">II", png.read_bytes()[16:24]) != (s["w"], s["h"]):
                bad.append(f"{s['id']}.png")
            if not bin_.exists() or bin_.stat().st_size != 2 * s["grid"]["w"] * s["grid"]["h"]:
                bad.append(f"{s['id']}.bin")
    if bad:
        return [("FAIL", f"{NAME}: missing or wrong size: {', '.join(bad)}")]
    return [("PASS", f"{NAME}: {len(d['groups'])} places, {n} terrain models, pictures and height grids match")]
