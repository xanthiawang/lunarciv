"""The lunar south-polar map: web/data/moon/*.json, read by the same browser app when the URL has ?world=moon.

Frame: everything south of EDGE_LAT (the equator: the whole southern hemisphere, with its maria), Lambert
azimuthal equal-area centred on the south pole (core/moon.py), 25 km hexes like the China map. Cells whose centre is
north of the edge are "outside" (owner −2, drawn dimmed). Inside cells belong to the near side (owner 0, |lon| ≤ 90°)
or the far side (owner 1).

Per inside cell, from about 120 sample points spread over the hex:
* elev / elev_max: mean and highest LOLA height (m above the 1737.4 km sphere).
* relief: the standard deviation of the samples, ranked: below the 40th percentile flat, to the 75th hills, to the
  95th mountains, above that peaks (the Moon has no sea level or tree line, so the classes are relative; the rule
  says so in tables.relief).
* psr_km2: permanently shadowed area (moon_psr), only where that raster covers fully (centre south of 65°S); null
  elsewhere. cover = 11 (永久阴影区) when psr_km2 ≥ ICE_SHARE of the hex, else 10 (月壤).

Also from the five data layers added 2026-12-02 (sampled at the same lattice, or summed by area):
* geology: the unified geologic map's unit at each sample; the lens shows the period with the most samples, and the
  hint names the most common unit.
* grs: Lunar Prospector FeO, TiO2, MgO, Al2O3, SiO2, CaO (wt%), K and Th (ppm), mean over the samples' 2° pixels.
  Each lens states the median 1-sigma (moon_grs sigma_median) and how many of them the colour range spans. TiO2 is
  within its error over most highland cells; only the high-titanium mare basalts stand out.
* grail: GRAIL Bouguer gravity (mGal, degree 180), mean over the samples.
* illum: LOLA average sunlit fraction and Earth-visible fraction (terrain included), area-weighted, where the hex is
  covered (south of 65°S).
* earth beyond LOLA's 65°S raster: the share of time any part of the Earth's disc is above the ideal horizon of a smooth
  sphere, from the Moon's optical libration over EARTH_YEARS (_earth_geometric). Terrain is ignored; the lens carries
  a per-cell `model` flag and states how far the geometry is from LOLA where both exist.
* diviner: Diviner annual maximum and annual average temperature (K, area-weighted) and the area where water ice is
  stable within the modelled 2.87 m, where the 80°S square covers the hex.

Also: lenses (高程, 永久阴影, and the layers above), wonders (landers and NASA's Artemis candidate regions), labels (every
named crater and satellite crater, and the named mountains, valleys, landing stations and the like), geolines.json
(the geologic map's linear features: crater rims, wrinkle ridges, graben, crater chains, basin rings), sources and
rocket.json (the landing target of the rocket link). cities.json is empty: there are no cities on the Moon yet.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.fetch import read_manifest
from ..core.hexgrid import HexGrid
from ..core.moon import MOON_R_KM, MoonProjection
from ..core.store import load_interim, load_interim_payload, write_web
from ..sources import SOURCES

REQUIRES = ["moon_lola", "moon_psr", "moon_names", "moon_sites", "moon_grs", "moon_geology", "moon_illum",
            "moon_diviner", "moon_grail", "moon_diviner_gcp", "moon_nac"]
PRODUCES = ["moon/world.json", "moon/cities.json", "moon/nation.json", "moon/lenses.json", "moon/wonders.json",
            "moon/sources.json", "moon/rocket.json", "moon/geolines.json", "moon/culture.json"]

EDGE_LAT = 0.0
RADIUS_KM = 25.0
SAMPLE_KM = 4.0  # spacing of the sample lattice inside a hex
ICE_SHARE = 0.10
LABEL_MIN_DIAMETER_KM = 70.0  # craters this big are "major": ring drawn from the whole-map view
# Named features other than craters, labelled by name and type.
FEATURE_TYPES = {"Mons, montes": "山", "Vallis, valles": "谷", "Statio": "着陆站", "Mare, maria": "海",
                 "Lacus, lacūs": "湖", "Rima, rimae": "月溪", "Rupes, rupēs": "峭壁", "Dorsum, dorsa": "皱脊",
                 "Promontorium, promontoria": "海角", "Planitia, planitiae": "平原", "Catena, catenae": "坑链",
                 "Palus, paludes": "沼", "Sinus, sinūs": "湾"}
# Left out on purpose: "Astronaut-named features", small craters and rocks around the Apollo sites named by the crews;
# 34 of them sit within a few km of each other, so their names would only pile up.
SKIP_TYPES = {"Astronaut-named features"}
# Geologic linear features (moon_geology lines): Chinese name and stroke colour.
LINE_KINDS = {"rim": ("坑缘", "#f4ead0"), "buried": ("埋藏坑缘", "#cbbf9f"), "ridge": ("皱脊", "#e0b36a"),
              "graben": ("地堑", "#d9785a"), "catena": ("坑链", "#a8c8e8"), "ring": ("盆地环", "#f2d64b"),
              "channel": ("火山沟道", "#e88a5a"), "lineament": ("线性构造", "#b8b0d0")}
RAMP_OXIDE = {"mgo": ["#22202a", "#3b2f4a", "#5c3f6a", "#86528a", "#b46ca6", "#e3a0c8"],
              "al2o3": ["#202326", "#353d45", "#556270", "#7f8fa0", "#b4c0cc", "#eef2f5"],
              "sio2": ["#23241e", "#3d3f2e", "#5e6242", "#878b5a", "#b4b87a", "#e4e6a8"],
              "cao": ["#262222", "#423634", "#664e48", "#90705e", "#bf9a7e", "#eed2b4"],
              "tio2": ["#1d2224", "#24383c", "#2c5458", "#3a7a74", "#5aa894", "#9ad8b8"],
              "k": ["#1f2226", "#2c3a4a", "#3d5878", "#5b7fa6", "#8aaccc", "#c8dcee"]}
OUTSIDE = -2
HEX_AREA = 1.5 * math.sqrt(3) * RADIUS_KM ** 2
STATES = [
    {"fips": "N", "abbr": "正", "name": "正面", "full": "月球正面南部", "kind": "hemisphere", "kind_label": "半球"},
    {"fips": "F", "abbr": "背", "name": "背面", "full": "月球背面南部", "kind": "hemisphere", "kind_label": "半球"},
]
RAMP_ELEV = ["#1d2433", "#3b4660", "#6b7280", "#a39b88", "#d8cba8", "#f4ead0"]
RAMP_PSR = ["#14161f", "#1f3150", "#2c5a86", "#3f8fbf", "#7cc4e4", "#d6f1fb"]
RAMP_FEO = ["#2a2622", "#4d3b2c", "#7a5436", "#a86f3d", "#d4924a", "#f2c27a"]
RAMP_TH = ["#1c2420", "#24413a", "#2f6555", "#3f8b6c", "#6cb487", "#b8e0a8"]
RAMP_GRAV = ["#2b3a67", "#4f6aa8", "#9fb0cf", "#e9e4d8", "#d99a7a", "#b5533c", "#7a2420"]
RAMP_SUN = ["#121217", "#2d2a3a", "#5b4a5a", "#9a6f4f", "#d9a441", "#f6e27a"]
RAMP_TEMP = ["#1b2a5a", "#2f5aa0", "#64a2c8", "#e8dcc0", "#e0955a", "#b8452f"]
RAMP_EARTH = ["#101218", "#1b2742", "#23466e", "#2f6f9a", "#4f9cc2", "#a8dcef"]
RAMP_ICE = ["#14161f", "#1d2d48", "#244a75", "#2f73a6", "#5aa8d4", "#bfe6f7"]
COVER_SHARE = 0.9  # a polar product must cover this share of a hex for the hex to get a value
# Geologic periods, oldest first: (Chinese name, colour, unit-code prefixes). The unified map's unit codes start with
# their period (pN pre-Nectarian, N Nectarian, I Imbrian, E Eratosthenian, C Copernican); IN units span the
# Imbrian and Nectarian.
PERIODS = [
    ("前酒海纪", "#6b4a3a", ("pN",), "比酒海盆地更老的地层，多为南极-艾特肯盆地等最古老盆地的物质。"),
    ("酒海纪", "#c08457", ("N",), "酒海盆地形成之后、雨海盆地形成之前的地层。"),
    ("雨海纪或酒海纪", "#9b8fb0", ("IN",), "地质图只能定到雨海纪或酒海纪的平原和高地物质。"),
    ("雨海纪", "#6f7fd6", ("I",), "雨海盆地形成之后的地层，包括东海盆地的溅射物和大部分月海。"),
    ("爱拉托逊纪", "#8cc56a", ("E",), "没有辐射纹、坑缘仍然清楚的较年轻撞击坑。"),
    ("哥白尼纪", "#f2d64b", ("C",), "最年轻的地层，坑缘锐利、有亮辐射纹的撞击坑，例如第谷。"),
]


def _period(code: str) -> int:
    for k in (0, 2, 1, 3, 4, 5):  # two-letter prefixes first
        if any(code.startswith(p) for p in PERIODS[k][2]):
            return k
    raise ValueError(f"moon geology unit {code!r} has no known period prefix")


class _LonLatGrid:
    """A rows × cols longitude-latitude grid (row 0 centred at lat_first, going south; col 0 at lon_first)."""

    def __init__(self, d: dict, values: list):
        self.lat0, self.lon0, self.step = d["lat_first"], d["lon_first"], d["step_deg"]
        self.rows, self.cols, self.v = d["rows"], d["cols"], values

    def at(self, lon: float, lat: float):
        r = min(self.rows - 1, max(0, round((self.lat0 - lat) / self.step)))
        c = round((lon - self.lon0) / self.step) % self.cols
        return self.v[r * self.cols + c]


def _unrle(rows: list[list[int]]) -> list[int]:
    out = []
    for row in rows:
        for v, n in zip(row[::2], row[1::2]):
            out.extend([v] * n)
    return out


class _Grs:
    """Lunar Prospector 2° pixels, looked up by latitude band and longitude."""

    def __init__(self, pixels: list):
        import bisect
        self._bisect = bisect
        bands: dict[tuple, list] = {}
        for p in pixels:
            bands.setdefault((p[0], p[1]), []).append(p)
        self.bands = sorted(bands.items())
        self.starts = [b[0][0] for b in self.bands]
        self.lon0 = [[p[2] for p in sorted(px, key=lambda p: p[2])] for _, px in self.bands]
        self.pix = [sorted(px, key=lambda p: p[2]) for _, px in self.bands]

    def at(self, lon: float, lat: float):
        k = self._bisect.bisect_right(self.starts, lat) - 1
        if k < 0 or lat >= self.bands[k][0][1]:
            return None
        j = self._bisect.bisect_right(self.lon0[k], lon) - 1
        p = self.pix[k][j] if j >= 0 else None
        return p if p and p[2] <= lon < p[3] + 1e-9 else None


EARTH_YEARS = 18.6  # one nodal cycle of the lunar orbit, so the latitude libration's full range is sampled
EARTH_STEP_H = 6.0
EARTH_R_KM = 6378.1


def _sub_earth_points() -> list[tuple[float, float, float, float]]:
    """The sub-Earth point over EARTH_YEARS from J2000 every EARTH_STEP_H hours, as (unit vector x, y, z in the
    selenographic frame: x towards 0°E 0°N, y towards 90°E, z north; and the visibility threshold on cos ψ).

    The Moon's position: the main terms of Meeus, Astronomical Algorithms, 2nd ed., ch. 47 (6 longitude, 4 latitude and
    5 distance terms); the optical libration: ch. 53. Physical libration (< 0.04°) and nutation are left out. Against
    Meeus's example 53.a this gives l = −1.12°, b = +4.27° (book: −1.206°, +4.194°).
    Any part of the Earth's disc is above the ideal horizon when d·cos ψ − R_moon > −R_earth (ψ: angle between the
    observer and the sub-Earth point; parallax and the Earth's apparent radius both follow from this)."""
    R, S, C = math.radians, lambda x: math.sin(math.radians(x)), lambda x: math.cos(math.radians(x))
    inc = R(1.54242)
    out = []
    n = int(EARTH_YEARS * 365.25 * 24 / EARTH_STEP_H)
    for k in range(n):
        T = k * EARTH_STEP_H / 24 / 36525
        Lp = 218.3164477 + 481267.88123421 * T
        D = 297.8501921 + 445267.1114034 * T
        M = 357.5291092 + 35999.0502909 * T
        Mp = 134.9633964 + 477198.8675055 * T
        F = 93.2720950 + 483202.0175233 * T
        Om = 125.0445479 - 1934.1362891 * T
        lam = (Lp + 6.288774 * S(Mp) + 1.274027 * S(2 * D - Mp) + 0.658314 * S(2 * D) + 0.213618 * S(2 * Mp)
               - 0.185116 * S(M) - 0.114332 * S(2 * F))
        bet = 5.128122 * S(F) + 0.280602 * S(Mp + F) + 0.277693 * S(Mp - F) + 0.173237 * S(2 * D - F)
        dist = 385000.56 - 20905.355 * C(Mp) - 3699.111 * C(2 * D - Mp) - 2955.968 * C(2 * D) - 569.925 * C(2 * Mp)
        W, b = R(lam - Om), R(bet)
        A = math.atan2(math.sin(W) * math.cos(b) * math.cos(inc) - math.sin(b) * math.sin(inc), math.cos(W) * math.cos(b))
        lo = A - R(F)
        la = math.asin(-math.sin(W) * math.cos(b) * math.sin(inc) - math.sin(b) * math.cos(inc))
        out.append((math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la),
                    (MOON_R_KM - EARTH_R_KM) / dist))
    return out


def _earth_geometric(lon: float, lat: float, pts: list, sure_deg: float) -> float:
    """Share of the sub-Earth samples for which the Earth is (partly) above a smooth horizon at lon, lat."""
    px, py, pz = math.cos(math.radians(lat)) * math.cos(math.radians(lon)), \
        math.cos(math.radians(lat)) * math.sin(math.radians(lon)), math.sin(math.radians(lat))
    psi0 = math.degrees(math.acos(max(-1.0, min(1.0, px))))  # angle from the mean sub-Earth point (0°, 0°)
    if psi0 < 90.0 - sure_deg:
        return 1.0
    if psi0 > 90.0 + sure_deg:
        return 0.0
    return sum(1 for ex, ey, ez, t in pts if px * ex + py * ey + pz * ez > t) / len(pts)


def _lattice(radius: float, step: float) -> list[tuple[float, float]]:
    """Offsets of a triangular lattice inside a pointy-top hex of the given radius (centre included)."""
    pts = []
    n = int(radius / step) + 1
    for j in range(-2 * n, 2 * n + 1):
        y = j * step * math.sqrt(3) / 2
        for i in range(-2 * n, 2 * n + 1):
            x = (i + 0.5 * (j & 1)) * step
            # inside a pointy-top hex: |y| ≤ R and |x|·√3/2 + |y|/2 ≤ R·√3/2
            if abs(y) <= radius and abs(x) * math.sqrt(3) / 2 + abs(y) / 2 <= radius * math.sqrt(3) / 2:
                pts.append((x, y))
    return pts


class _Dem:
    def __init__(self, d: dict):
        self.lat0, self.lon0, self.step = d["lat_first"], d["lon_first"], d["step_deg"]
        self.rows, self.cols, self.k, self.dn = d["rows"], d["cols"], d["metres_per_dn"], d["dn"]

    def height(self, lon: float, lat: float) -> float:
        r = min(self.rows - 1, max(0, round((self.lat0 - lat) / self.step)))
        c = round(((lon % 360.0) - self.lon0) / self.step) % self.cols
        return self.dn[r * self.cols + c] * self.k


def _rank_classes(vals: dict[int, float], cuts=(0.40, 0.75, 0.95)) -> tuple[dict[int, int], list[float]]:
    order = sorted(vals.values())
    th = [order[int(q * (len(order) - 1))] for q in cuts]
    return {i: sum(v > t for t in th) for i, v in vals.items()}, th


def _domain(vals: list[float]) -> list[float]:
    v = sorted(vals)
    lo, hi = v[int(0.02 * (len(v) - 1))], v[int(0.98 * (len(v) - 1))]
    return [round(lo, 1), round(max(hi, lo + 1), 1)]


def _sources(ids: list[str], users: dict[str, list[str]]) -> list[dict]:
    out = []
    for s in SOURCES:
        if s.id not in ids:
            continue
        payload = load_interim_payload(s.id)
        manifest = read_manifest(s.id)
        used = payload.get("files") or sorted(manifest)
        files = [{"file": f, "url": manifest[f]["url"], "retrieved": manifest[f]["retrieved"],
                  "sha256": manifest[f]["sha256"], "bytes": manifest[f]["bytes"]} for f in sorted(used) if f in manifest]
        out.append({**s.info.to_dict(), "vintage": payload.get("vintage"), "files": files,
                    "used_by": users.get(s.id, ["moon"])})
    return out


def build() -> None:
    proj = MoonProjection(edge_lat=EDGE_LAT)
    side = 2 * proj.half
    grid = HexGrid.covering(side, side, RADIUS_KM)
    n = grid.size
    dem = _Dem(load_interim("moon_lola"))
    psr = load_interim("moon_psr")
    names = load_interim("moon_names")
    sites = load_interim("moon_sites")
    lattice = _lattice(RADIUS_KM, SAMPLE_KM)
    geo = load_interim("moon_geology")
    geo_grid = _LonLatGrid(geo, _unrle(geo["rle"]))
    grs_d = load_interim("moon_grs")
    grs = _Grs(grs_d["pixels"])
    sig = grs_d["sigma_median"]
    grail_d = load_interim("moon_grail")
    grail = _LonLatGrid(grail_d, grail_d["values"])
    illum = load_interim("moon_illum")
    div = load_interim("moon_diviner")
    gcp = load_interim("moon_diviner_gcp")
    gcp_day, gcp_night = _LonLatGrid(gcp, gcp["day_max"]), _LonLatGrid(gcp, gcp["night_min"])
    samples: dict[int, list[tuple[float, float]]] = {}

    owner = [OUTSIDE] * n
    elev = [0] * n
    elev_max = [0] * n
    sd: dict[int, float] = {}
    lat_c = [0.0] * n
    lon_c = [0.0] * n
    for i in range(n):
        cx, cy = grid.center(*grid.col_row(i))
        lon, lat = proj.inverse(cx, cy)
        lat_c[i] = lat
        lon_c[i] = lon
        hs, pts = [], []
        for dx, dy in lattice:
            lo, la = proj.inverse(cx + dx, cy + dy)
            if la <= EDGE_LAT + 2:  # sample a little past the edge so edge cells get full statistics
                hs.append(dem.height(lo, la))
                pts.append((lo, la))
        if hs:
            m = sum(hs) / len(hs)
            elev[i], elev_max[i] = round(m), round(max(hs))
            if lat <= EDGE_LAT:
                owner[i] = 0 if abs(lon) <= 90 else 1
                sd[i] = math.sqrt(sum((h - m) ** 2 for h in hs) / len(hs))
                samples[i] = pts
    rel_of, th = _rank_classes(sd)
    relief = [rel_of.get(i, 0) for i in range(n)]

    psr_km2 = [0.0] * n
    for la, lo, a in psr["pts"]:
        c = grid.cell_at(*proj(lo, la))
        if c >= 0:
            psr_km2[c] += a
    full = psr["full_south_of"]
    psr_val = [round(psr_km2[i], 1) if owner[i] >= 0 and lat_c[i] <= full else None for i in range(n)]
    cover = [11 if (psr_val[i] or 0) >= ICE_SHARE * HEX_AREA else 10 for i in range(n)]  # outside cells: 月壤 too

    # Geology, elements, gravity: from the lattice samples of each inside cell.
    codes = geo["codes"]
    geo_period: list = [None] * n
    geo_unit: list = [None] * n
    # GRS pixel columns: FeO 4, TiO2 5, K 6, Th 7, MgO 8, Al2O3 9, SiO2 10, CaO 11
    elem_col = {"feo": 4, "tio2": 5, "k": 6, "th": 7, "mgo": 8, "al2o3": 9, "sio2": 10, "cao": 11}
    elem = {e: [None] * n for e in elem_col}
    grav: list = [None] * n
    for i, pts in samples.items():
        units: dict[int, int] = {}
        per = [0] * len(PERIODS)
        acc = dict.fromkeys(elem_col, 0.0)
        nn, g = 0, 0.0
        for lo, la in pts:
            u = geo_grid.at(lo, la)
            if u >= 0:
                units[u] = units.get(u, 0) + 1
                per[_period(codes[u])] += 1
            p = grs.at(lo, la)
            if p:
                nn += 1
                for e, col in elem_col.items():
                    acc[e] += p[col]
            g += grail.at(lo, la)
        if units:
            geo_unit[i] = max(units, key=units.get)
            geo_period[i] = max(range(len(PERIODS)), key=lambda k: per[k])
        if nn:
            for e in elem_col:
                elem[e][i] = round(acc[e] / nn) if e == "k" else round(acc[e] / nn, 2)
        grav[i] = round(g / len(pts))
    feo, thor = elem["feo"], elem["th"]

    # Polar products: sum true areas of the source points falling in each hex.
    def by_area(points, value_at):
        acc: dict[int, list[float]] = {}
        for p in points:
            c = grid.cell_at(*proj(p[1], p[0]))
            if c >= 0 and owner[c] >= 0:
                a = acc.setdefault(c, [0.0] * 5)
                for k, v in enumerate(value_at(p)):
                    a[k] += v
        return acc

    il = by_area(illum["pts"], lambda p: (p[3], p[3] * p[2], p[3] * p[4], 0.0))
    il_ok = {i for i, a in il.items() if a[0] >= COVER_SHARE * HEX_AREA}
    sun = [round(il[i][1] / il[i][0], 3) if i in il_ok else None for i in range(n)]
    earth = [round(il[i][2] / il[i][0], 3) if i in il_ok else None for i in range(n)]
    # Beyond LOLA's raster: geometry (see _earth_geometric). Cells far from the limb are sure: the sub-Earth point never
    # moves more than about 10.7° from (0°, 0°) and the threshold is within 1° of 90°, so 12° is a safe margin.
    sub = _sub_earth_points()
    lmax = max(math.degrees(math.acos(max(-1.0, min(1.0, p[0])))) for p in sub)
    sure = lmax + 1.0 + 0.3
    earth_model = [False] * n
    geo_earth = {}
    for i in range(n):
        if owner[i] >= 0:
            geo_earth[i] = round(_earth_geometric(lon_c[i], lat_c[i], sub, sure), 3)
            if earth[i] is None:
                earth[i], earth_model[i] = geo_earth[i], True
    both = [i for i in il_ok if owner[i] >= 0]
    earth_mae = sum(abs(geo_earth[i] - earth[i]) for i in both) / len(both)
    earth_higher = sum(1 for i in both if geo_earth[i] > earth[i] + 0.005) / len(both)
    dv = by_area(div["pts"], lambda p: (p[2], p[2] * p[3], p[5], p[7], p[2] * p[4]))
    dv_ok = {i for i, a in dv.items() if a[0] >= COVER_SHARE * HEX_AREA}
    tmax = [round(dv[i][1] / dv[i][0]) if i in dv_ok else None for i in range(n)]
    tavg = [round(dv[i][4] / dv[i][0]) if i in dv_ok else None for i in range(n)]
    ice_km2 = [round(dv[i][2] / dv[i][0] * HEX_AREA, 1) if i in dv_ok else None for i in range(n)]
    ice_surf_km2 = [round(dv[i][3] / dv[i][0] * HEX_AREA, 1) if i in dv_ok else None for i in range(n)]

    # Measured surface temperatures (Diviner GCP): mean over the cell's samples of the 0.5° tiles' day maximum and
    # night minimum; a cell gets a value when at least half its samples fall on observed tiles.
    surf_day: list = [None] * n
    surf_night: list = [None] * n
    for i, pts in samples.items():
        for grid_, out in ((gcp_day, surf_day), (gcp_night, surf_night)):
            vals = [v for v in (grid_.at(lo, la) for lo, la in pts) if v is not None]
            if len(vals) * 2 >= len(pts):
                out[i] = round(sum(vals) / len(vals))

    # Labels: every named crater and satellite crater, largest first ("major" from LABEL_MIN_DIAMETER_KM up), then
    # the other named features of FEATURE_TYPES.
    labels = []
    skipped_types: dict[str, int] = {}
    for f in sorted(names["features"], key=lambda f: -(f["diameter_km"] or 0)):
        if f["lat"] > EDGE_LAT:
            continue
        d = f["diameter_km"] or 0
        x, y = proj(f["lon"], f["lat"])
        if f["type"] in ("Crater, craters", "Satellite Feature"):
            if d <= 0:
                continue
            labels.append({"name": f["name"], "x": round(x, 1), "y": round(y, 1), "kind": "crater",
                           "diameter_km": d, "major": f["type"] == "Crater, craters" and d >= LABEL_MIN_DIAMETER_KM,
                           "satellite": f["type"] == "Satellite Feature"})
        elif f["type"] in FEATURE_TYPES:
            labels.append({"name": f["name"], "x": round(x, 1), "y": round(y, 1), "kind": "feature",
                           "type": FEATURE_TYPES[f["type"]], "diameter_km": d or None, "origin": f.get("origin") or ""})
        elif f["type"] not in SKIP_TYPES:
            skipped_types[f["type"]] = skipped_types.get(f["type"], 0) + 1
    if skipped_types:
        print(f"    ! name types without a label rule, left out: {skipped_types}")

    # Geologic linear features, in map km; consecutive points closer than 0.5 km are merged.
    geolines = []
    for kind, pts in geo["lines"]:
        xy = []
        for la, lo in pts:
            x, y = proj(lo, la)
            if not xy or math.hypot(x - xy[-2], y - xy[-1]) >= 0.5:
                xy += [round(x, 1), round(y, 1)]
        if len(xy) >= 4:
            geolines.append([kind, xy])
    write_web("moon/geolines.json", {
        "source": "moon_geology",
        "kinds": {k: {"name": v[0], "color": v[1]} for k, v in LINE_KINDS.items()},
        "lines": geolines,  # [kind, [x0, y0, x1, y1, …]] in map km
    })
    feat = {f["name"]: f for f in names["features"]}

    tables = {
        "water": [{"id": 0, "name": "月面", "rule": "月球没有液态水，全部格子都是陆面。"}],
        "relief": [
            {"id": 0, "name": "平坦", "rule": f"格内约 {len(lattice)} 个高程采样点的标准差低于全图第 40 百分位（{th[0]:.0f} 米）。"},
            {"id": 1, "name": "起伏", "rule": f"标准差在第 40 到第 75 百分位之间（{th[0]:.0f}–{th[1]:.0f} 米）。"},
            {"id": 2, "name": "崎岖", "rule": f"标准差在第 75 到第 95 百分位之间（{th[1]:.0f}–{th[2]:.0f} 米）。"},
            {"id": 3, "name": "高峻", "rule": f"标准差高于第 95 百分位（{th[2]:.0f} 米），多为大撞击坑坑壁和山体。"},
        ],
        "cover": [
            {"id": 0, "key": "none", "name": "无", "rule": "地图范围外。"},
            {"id": 10, "key": "barren", "name": "月壤", "color": "#9b978f",
             "rule": f"永久阴影面积不到格子面积的 {int(ICE_SHARE * 100)}%，或在永久阴影数据范围外（南纬 65° 以北）。"},
            {"id": 11, "key": "ice", "name": "永久阴影区", "color": "#5b6b82",
             "rule": f"LOLA 2016 年永久阴影栅格中，永久阴影面积达到格子面积的 {int(ICE_SHARE * 100)}% 及以上。"
             "永久阴影区是可能保存水冰的冷阱，图上的颜色不表示已探明的冰。"},
        ],
        "notes": {"water": "", "relief": "月球没有海平面和林线，起伏分级按全图排名划分。",
                  "cover": "只区分永久阴影和其余月壤；月海与高地的区分没有做。"},
    }
    world = {
        "version": 3, "body": "moon",
        "grid": grid.to_dict(), "width": round(side, 1), "height": round(side, 1), "margin": proj.margin,
        "projection": proj.to_dict(),
        "owner": owner, "county": [-1] * n, "elev": elev, "elev_max": elev_max, "water": [0] * n,
        "relief": relief, "cover": cover, "tables": tables, "states": STATES, "counties": [],
        "rivers": [], "lakes": [], "dash_line": [], "islands": [], "inset": None,
        "boundary": {"undefined": [], "sections": [], "note": ""},
        "labels": labels,
        "notice": {"text": "月面地图由 NASA、IAU 公开数据生成，仅供个人学习。",
                   "boundary": "月球南半球，兰伯特方位等积投影，以南极为中心，月球正面朝上。",
                   "sources": ["moon_lola", "moon_psr", "moon_names", "moon_geology", "moon_grs", "moon_grail",
                               "moon_illum", "moon_diviner"]},
    }
    write_web("moon/world.json", world)
    write_web("moon/cities.json", [])

    # Wonders: landers and impact points, then Artemis candidate regions merged by their stand-in feature.
    wonders, rank = [], {"lander": 0, "artemis": 0}
    for s in sites["landers"]:
        if s["lat"] > EDGE_LAT:
            continue
        x, y = proj(s["lon"], s["lat"])
        rank["lander"] += 1
        iau = f"IAU 名 {s['iau']}。" if s["iau"] else ""
        what = "着陆" if s["kind"] == "lander" else "撞击月面"
        wonders.append({"id": s["id"], "name": s["name"], "short": s["name"].replace("着陆点", ""), "kind": "landmark",
                        "rule": "lander", "rank": rank["lander"], "metrics": {"year": s["year"]},
                        "desc": f"{s['country']}，{s['year']} 年{what}，南纬 {abs(s['lat']):.2f}°、"
                        f"{'东' if s['lon'] >= 0 else '西'}经 {abs(s['lon']):.2f}°。{iau}"
                        + ("这个位置是发布时的估算值，没有在 LRO 图像里确认。" if s.get("approx") else "")
                        + f"坐标出处：{s['url']}",
                        "x": round(x, 1), "y": round(y, 1), "cell": grid.cell_at(x, y), "cells": None,
                        "county": None, "cbsa": None, "state": STATES[0 if abs(s["lon"]) <= 90 else 1]["fips"],
                        "curated": True, "geo": "publication", "approx": bool(s.get("approx"))})
    merged: dict[str, list[str]] = {}
    for a in sites["artemis"]:
        merged.setdefault(a["proxy"], []).append(a["name"])
    for proxy, regions in merged.items():
        f = feat.get(proxy)
        if not f:
            print(f"    ! Artemis stand-in {proxy!r} not in the IAU list; left out")
            continue
        x, y = proj(f["lon"], f["lat"])
        rank["artemis"] += 1
        wonders.append({"id": "artemis-" + proxy.lower().replace(" ", "-"), "name": "阿耳忒弥斯候选区：" + "、".join(regions),
                        "short": proxy, "kind": "natural", "rule": "artemis", "rank": rank["artemis"], "metrics": {},
                        "desc": f"NASA 2024 年公布的载人登月候选区。NASA 只公布了名字，这里画在 IAU 地貌 {proxy} 的中心"
                        f"（{abs(f['lat']):.2f}°S、{f['lon']:.2f}°），是代替位置。出处：{sites['artemis_url']}",
                        "x": round(x, 1), "y": round(y, 1), "cell": grid.cell_at(x, y), "cells": None,
                        "county": None, "cbsa": None, "state": STATES[0 if abs(f["lon"]) <= 90 else 1]["fips"],
                        "curated": True, "geo": "iau_proxy", "approx": True})
    write_web("moon/wonders.json", {
        "version": 2, "vintage": {"sites": sites.get("vintage", "")}, "sources": ["moon_sites", "moon_names"],
        "rules": [
            {"id": "lander", "kind": "landmark", "kinds": ["landmark"], "year": 2025,
             "text": "南半球已着陆或撞击月面的探测器，坐标取自任务论文、NASA 档案或 LROC 图像页。"},
            {"id": "artemis", "kind": "natural", "kinds": ["natural"], "year": 2024,
             "text": "NASA 2024 年第 24-136 号新闻稿列出的九个阿耳忒弥斯载人登月候选区，同名地貌合并。"},
        ],
        "national": {"landers": rank["lander"], "artemis_regions": len(sites["artemis"])},
        "wonders": wonders,
    })

    # Cultural objects: each sits at its lander or impact point; a planned one at the centre of an IAU stand-in.
    by_site = {s["id"]: s for s in sites["landers"]}
    culture = []
    for c in sites.get("culture", []):
        if c["site"]:
            s = by_site[c["site"]]
            if s["lat"] > EDGE_LAT:
                continue
            lon, lat, where, approx = s["lon"], s["lat"], s["name"], bool(s.get("approx"))
        else:
            f = feat.get(c["proxy"])
            if not f:
                print(f"    ! culture stand-in {c['proxy']!r} not in the IAU list; left out")
                continue
            lon, lat, where, approx = f["lon"], f["lat"], f"{c['proxy']} 的中心，是代替位置", True
        x, y = proj(lon, lat)
        culture.append({"id": c["id"], "name": c["name"], "what": c["what"], "year": c["year"], "status": c["status"],
                        "site": c["site"], "where": where, "approx": approx, "url": c["url"], "site_urls": c["site_urls"],
                        "x": round(x, 1), "y": round(y, 1), "cell": grid.cell_at(x, y)})
    write_web("moon/culture.json", {
        "version": 1, "vintage": sites.get("vintage", ""), "source": "moon_sites",
        "status": {"landed": "已在月面", "claimed": "传闻，没有得到证实", "planned": "计划中，还没有发射"},
        "items": culture,
    })

    inside = [i for i in range(n) if owner[i] >= 0]
    psr_inside = [psr_val[i] for i in inside if psr_val[i] is not None]
    lenses = [
        {"id": "elevation", "group": "land", "name": "高程", "icon": "l-density", "emoji": "⛰️", "unit": "米",
         "format": "int", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_ELEV, "source": "moon_lola",
         "description": "格内高程采样点的平均值，相对半径 1737.4 公里的参考球面。颜色覆盖第 2 到第 98 百分位。",
         "values": [elev[i] if owner[i] >= 0 else None for i in range(n)],
         "domain": _domain([elev[i] for i in inside])},
        {"id": "psr", "group": "land", "name": "永久阴影", "icon": "l-disasters", "emoji": "🌑", "unit": "平方公里",
         "format": "float", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_PSR, "source": "moon_psr",
         "description": f"格内永久阴影面积，来自 LOLA 2016 年 240 米永久阴影栅格，已按投影改正面积。一个格子约 {HEX_AREA:.0f} 平方公里。"
         "南纬 65° 以北没有完整数据，留空。",
         "note": "永久阴影区是可能保存水冰的冷阱，不等于已探明的冰。",
         "values": psr_val, "domain": [0.0, round(max(psr_inside), 1)]},
    ]
    # The psr lens belongs with the resources.
    lenses[1]["group"] = "resource"
    def oxide(eid, name, emoji, what, note):
        v = elem[eid]
        unit_pct = eid != "k"
        err = f"{sig[eid]:.1f} 个百分点" if unit_pct else f"{sig[eid]:.0f} ppm"
        dom = _domain([v[i] for i in inside if v[i] is not None])
        span = (dom[1] - dom[0]) / sig[eid]
        return {"id": eid if eid != "k" else "potassium", "group": "resource", "name": name, "emoji": emoji,
                "unit": "%" if unit_pct else "ppm", "format": "float" if unit_pct else "int", "scale": "linear",
                "higher_is": "neutral", "ramp": RAMP_OXIDE[eid], "source": "moon_grs",
                "description": f"月球勘探者号伽马射线谱仪测得的{what}，像元约 2°，比六边形粗，相邻格子常常相同。"
                f"单个像元的典型误差约 {err}，颜色从最浅到最深相差约 {span:.1f} 倍误差，差别小于一倍误差的两个格子分不出高低。",
                "note": note, "values": v, "domain": dom}

    elem_lenses = [
        oxide("k", "钾", "🧂", "钾含量，单位百万分之一",
              "钾和钍、稀土元素一起富集在克里普岩里，所以钾高的地方钍通常也高。"),
        oxide("tio2", "二氧化钛", "🧪", "二氧化钛重量百分比",
              "高地的二氧化钛含量大多在测量误差以内，只有月海里的高钛玄武岩明显突出。"),
        oxide("mgo", "氧化镁", "🟣", "氧化镁重量百分比",
              "斜长岩高地含镁低；富含辉石、橄榄石的岩石含镁高。"),
        oxide("al2o3", "氧化铝", "⬜", "氧化铝重量百分比",
              "月球高地的斜长岩主要由富铝的斜长石组成，所以高地铝含量最高，月海玄武岩铝含量低。"),
        oxide("cao", "氧化钙", "🦴", "氧化钙重量百分比",
              "斜长石富含钙，高地斜长岩的钙含量也偏高。"),
        oxide("sio2", "二氧化硅", "💎", "二氧化硅重量百分比",
              "月球常见岩石的二氧化硅含量相差不大。"),
    ]
    units_info = geo["units"]
    present = sorted({p for p in geo_period if p is not None})
    lenses += [
        {"id": "geology", "group": "land", "name": "地质年代", "icon": "l-age", "emoji": "🪨", "unit": "",
         "format": "category", "scale": "linear", "higher_is": "neutral", "source": "moon_geology",
         "categories": [{"name": PERIODS[k][0], "color": PERIODS[k][1], "description": PERIODS[k][3]} for k in range(len(PERIODS))],
         "ramp": [p[1] for p in PERIODS], "domain": [0, len(PERIODS) - 1],
         "description": "美国地质调查局 2020 年月球统一地质图（1:500 万）。格内约 "
         f"{len(lattice)} 个采样点各取所在地质单元，按地质年代计数，取最多的那一个年代。",
         "note": "按 Wilhelms 1987 的月球年代划分，从最老到最年轻依次为前酒海纪、酒海纪、雨海纪、爱拉托逊纪、哥白尼纪。",
         "values": geo_period,
         # for 沐沐's hints: the most common unit per cell, and the map's own unit names
         "cell_unit": [codes[u] if u is not None else None for u in geo_unit],
         "units": {c: {"name": units_info[c]["name"], "color": units_info[c]["color"]} for c in codes}},
        {"id": "gravity", "group": "land", "name": "布格重力异常", "emoji": "⚖️", "unit": "毫伽",
         "format": "int", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_GRAV, "source": "moon_grail",
         "description": "GRAIL 重力场 GRGM1200A 的布格重力异常，展开到 180 阶，格内采样点的平均值。"
         "布格异常扣掉了地表起伏本身的引力，剩下的主要反映月壳厚度：月壳越薄、致密的月幔越靠近地表，数值越高。",
         "note": "南极-艾特肯盆地底部月壳薄，布格异常明显偏高。",
         "values": grav, "domain": _domain([grav[i] for i in inside])},
        {"id": "feo", "group": "resource", "name": "氧化亚铁", "emoji": "🔩", "unit": "%",
         "format": "float", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_FEO, "source": "moon_grs",
         "description": "月球勘探者号伽马射线谱仪测得的氧化亚铁重量百分比，像元约 2°，比六边形粗，相邻格子常常相同。"
         f"单个像元的典型误差约 {sig['feo']:.1f} 个百分点。",
         "note": "月海玄武岩和南极-艾特肯盆地底部铁含量高，高地斜长岩铁含量低。",
         "values": feo, "domain": _domain([feo[i] for i in inside if feo[i] is not None])},
        {"id": "thorium", "group": "resource", "name": "钍", "emoji": "☢️", "unit": "ppm",
         "format": "float", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_TH, "source": "moon_grs",
         "description": f"月球勘探者号伽马射线谱仪测得的钍含量，单位百万分之一，像元约 2°。单个像元的典型误差约 {sig['th']:.1f} ppm。",
         "note": "钍和钾、稀土元素一起富集在克里普岩里。",
         "values": thor, "domain": _domain([thor[i] for i in inside if thor[i] is not None])},
        *elem_lenses,
        {"id": "ice", "group": "resource", "name": "水冰稳定区", "emoji": "❄️", "unit": "平方公里",
         "format": "float", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_ICE, "source": "moon_diviner",
         "description": "Diviner 热模型算出、在地下 2.87 米以内水冰十亿年升华不超过每平方米 1 千克的面积。"
         "数据只覆盖南纬约 80° 以内的方形区域，其余格子留空。",
         "note": "这是按温度算出的冰能够保存的地方，没有说明那里实际有冰。",
         "values": ice_km2, "surface_km2": ice_surf_km2, "domain": [0.0, round(max(v for v in ice_km2 if v is not None), 1)]},
        {"id": "sunlight", "group": "environment", "name": "平均光照", "emoji": "☀️", "unit": "",
         "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_SUN, "source": "moon_illum",
         "description": "LOLA 地形模拟多年太阳位置，每个地点有多大比例的时间能看到太阳圆盘的任意一部分，按面积求格内平均。"
         "只算南纬 65° 以南；北边的格子留空。",
         "note": "南极附近的山脊和坑缘光照时间最长，适合放太阳能板。",
         "values": sun, "domain": [0.0, round(max(v for v in sun if v is not None), 2)]},
        {"id": "earth", "group": "environment", "name": "地球可见", "emoji": "🌍", "unit": "",
         "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_EARTH, "source": "moon_illum",
         "description": "每个地点有多大比例的时间能看到地球圆盘的任意一部分。南纬 65° 以南用 LOLA 的地形模拟，地形遮挡已经算在内，"
         "按面积求格内平均。南纬 65° 以北用几何计算：按月球天平动算出 "
         f"{EARTH_YEARS:g} 年里地球在月面上空的位置，每 {EARTH_STEP_H:g} 小时一个点，只看格子中心，把月面当成光滑球面，没有算地形遮挡。"
         f"在两种结果都有的 {len(both)} 格里，几何计算和 LOLA 平均相差 {earth_mae * 100:.0f} 个百分点，"
         f"其中 {earth_higher * 100:.0f}% 的格子几何结果偏高，多半是山和坑壁挡住了贴着地平线的地球。",
         "note": "看得到地球才能直接和地面站通信；看不到的地方要靠中继卫星，比如嫦娥四号用的鹊桥。"
         "月球正面大部分地方地球一直挂在天上，背面完全看不到，交界的一圈随天平动时隐时现。",
         "values": earth, "model": earth_model, "domain": [0.0, 1.0]},
        {"id": "temperature", "group": "environment", "name": "年最高温度", "emoji": "🌡️", "unit": "K",
         "format": "int", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_TEMP, "source": "moon_diviner",
         "description": "Diviner 热模型给出的地下 2 厘米处一年里的最高温度，单位开尔文，按面积求格内平均。"
         "减去 273 就是摄氏度。数据只覆盖南纬约 80° 以内的方形区域。",
         "note": "年最高温度低于约 110 K 的地方，水冰可以在地表长期保存。格内平均会抹平几公里大小的冷阱，冷阱面积看水冰稳定区。",
         "values": tmax, "domain": _domain([tmax[i] for i in inside if tmax[i] is not None])},
        {"id": "temp_avg", "group": "environment", "name": "年平均温度", "emoji": "🌡️", "unit": "K",
         "format": "int", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_TEMP, "source": "moon_diviner",
         "description": "Diviner 热模型给出的地下 2 厘米处一年的平均温度，单位开尔文，按面积求格内平均。"
         "减去 273 就是摄氏度。数据只覆盖南纬约 80° 以内的方形区域。",
         "note": "地下更深处的温度接近年平均温度，所以地下冰能不能保存主要看年平均温度，地表冰主要看年最高温度。",
         "values": tavg, "domain": _domain([tavg[i] for i in inside if tavg[i] is not None])},
        {"id": "surf_day", "group": "environment", "name": "白天最高地表温度", "emoji": "🔆", "unit": "K",
         "format": "int", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_TEMP, "source": "moon_diviner_gcp",
         "description": "Diviner 2009 年到 2015 年实测的地表热辐射温度。每个 0.5° 方格按每 15 分钟地方时求平均，"
         "取一天里最热的三档的中间一档，再求格内平均，单位开尔文，减去 273 就是摄氏度。这是地表温度，和年最高温度透镜的"
         "地下 2 厘米模型温度是两种量。",
         "note": "离赤道越近，正午太阳越高，地面越热；高纬度和朝向极地的坡面晒得斜，温度低得多。",
         "values": surf_day, "domain": _domain([surf_day[i] for i in inside if surf_day[i] is not None])},
        {"id": "surf_night", "group": "environment", "name": "夜里最低地表温度", "emoji": "🌙", "unit": "K",
         "format": "int", "scale": "linear", "higher_is": "neutral", "ramp": RAMP_TEMP, "source": "moon_diviner_gcp",
         "description": "Diviner 2009 年到 2015 年实测的地表热辐射温度。每个 0.5° 方格取当地 18 点到次日 6 点之间"
         "最冷的三档的中间一档，再求格内平均，单位开尔文。月夜约有地球上的两周长。"
         "南纬 85° 以南太阳贴着地平线绕圈，按地方时算的夜里，高处可能仍有阳光，那里的数值偏高。",
         "note": "夜里地面靠白天存下的热量慢慢降温。岩石多的地方存热多，夜里比细碎的月壤暖，"
         "比如年轻的第谷撞击坑坑底，夜里明显比周围暖。",
         "values": surf_night, "domain": _domain([surf_night[i] for i in inside if surf_night[i] is not None])},
    ]
    write_web("moon/lenses.json", {
        "vintage": "LOLA GDR LDEM_16；LOLA PSR 2016；LOLA 平均光照 2016；Diviner PRP V2；Diviner GCP V1；LP GRS；GRAIL GRGM1200A；USGS 2020",
        "groups": [{"id": "land", "name": "月面", "icon": "g-land"}, {"id": "resource", "name": "资源", "icon": "g-prosperity"},
                   {"id": "environment", "name": "环境", "icon": "g-life"}],
        "lenses": lenses})
    write_web("moon/nation.json", {
        "vintage": "", "year": None, "currency": "CNY", "scope": "月球南半球",
        "nation": {"name": "月球南半球", "population": None, "gdp": None},
        "yields": [], "industries": {}, "rule": "月面没有城市；着陆点和候选区画成奇观。",
    })
    target = proj(*(lambda f: (f["lon"], f["lat"]))(feat["Shackleton"])) if "Shackleton" in feat else (proj.half, proj.half)
    write_web("moon/rocket.json", {"role": "moon", "target": {"name": "沙克尔顿撞击坑（南极点附近）",
                                                               "x": round(target[0], 1), "y": round(target[1], 1)},
                                   "back": "?"})
    users = {"moon_lola": ["moon"], "moon_psr": ["moon"], "moon_names": ["moon"], "moon_sites": ["moon", "rocket"],
             "moon_geology": ["moon"], "moon_grs": ["moon"], "moon_grail": ["moon"], "moon_illum": ["moon"],
             "moon_diviner": ["moon"], "moon_diviner_gcp": ["moon"], "moon_nac": ["nac"]}
    write_web("moon/sources.json", _sources(list(users), users))

    print(f"    moon: {grid.cols}×{grid.rows} grid, {len(inside)} inside cells, relief cuts {[round(t) for t in th]} m, "
          f"{sum(1 for c in cover if c == 11)} 永久阴影区 cells, PSR total {sum(psr_inside):.0f} km², "
          f"{sum(l['kind'] == 'crater' for l in labels)} crater labels "
          f"({sum(bool(l.get('major')) for l in labels)} major), {sum(l['kind'] == 'feature' for l in labels)} other "
          f"name labels, {len(geolines)} geologic lines, {len(wonders)} wonders")
    cnt = lambda a: sum(1 for i in inside if a[i] is not None)
    print(f"    layers: geology {cnt(geo_period)}, " + ", ".join(f"{e} {cnt(v)}" for e, v in elem.items())
          + f", gravity {cnt(grav)}, sunlight {cnt(sun)}, earth {cnt(earth)} ({sum(earth_model)} by geometry; vs LOLA on "
          f"{len(both)} cells: mean |diff| {earth_mae:.3f}, geometry higher in {earth_higher:.0%}), temperature max {cnt(tmax)} "
          f"avg {cnt(tavg)}, surface day {cnt(surf_day)} night {cnt(surf_night)}, ice {cnt(ice_km2)} of {len(inside)} cells; periods present "
          f"{[PERIODS[k][0] for k in present]}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    p = Path(web_dir) / "moon" / "world.json"
    if not p.exists():
        return [("NOTE", "moon/world.json not built")]
    w = json.loads(p.read_text())
    n = w["grid"]["cols"] * w["grid"]["rows"]
    out = []
    for k in ("owner", "elev", "elev_max", "water", "relief", "cover", "county"):
        if len(w[k]) != n:
            out.append(("FAIL", f"moon/world.json {k}: {len(w[k])} values for {n} cells"))
    inside = sum(1 for o in w["owner"] if o >= 0)
    out.append(("PASS" if inside > 1000 else "FAIL", f"moon/world.json: {inside} cells inside the map edge"))
    lf = json.loads((Path(web_dir) / "moon" / "lenses.json").read_text())
    for l in lf["lenses"]:
        bad = sum(1 for v, o in zip(l["values"], w["owner"]) if v is not None and o < 0)
        out.append(("FAIL" if bad else "PASS", f"moon/lenses.json {l['id']}: {bad} values outside the map"))
        filled = sum(1 for v, o in zip(l["values"], w["owner"]) if v is not None and o >= 0)
        if l["id"] in ("elevation", "geology", "gravity", "feo", "tio2", "thorium", "potassium", "mgo", "al2o3",
                       "cao", "sio2", "earth", "surf_day", "surf_night"):  # whole-map layers
            out.append(("PASS" if filled == inside else "FAIL", f"moon/lenses.json {l['id']}: {filled} of {inside} cells have a value"))
        else:  # polar layers: partial by design
            out.append(("PASS" if filled > 50 else "FAIL", f"moon/lenses.json {l['id']}: {filled} of {inside} cells (polar coverage)"))
    gl = Path(web_dir) / "moon" / "geolines.json"
    if gl.exists():
        g = json.loads(gl.read_text())
        side = w["width"]
        off = sum(1 for _, xy in g["lines"] for v in xy if not -1 <= v <= side + 1)
        unknown = {k for k, _ in g["lines"]} - set(g["kinds"])
        ok = g["lines"] and not off and not unknown
        out.append(("PASS" if ok else "FAIL", f"moon/geolines.json: {len(g['lines'])} lines, {off} coordinates off the map, "
                    f"kinds without a name {sorted(unknown)}"))
    else:
        out.append(("FAIL", "moon/geolines.json missing"))
    cu = Path(web_dir) / "moon" / "culture.json"
    if cu.exists():
        c = json.loads(cu.read_text())
        side = w["width"]
        bad = [i["id"] for i in c["items"] if not (0 <= i["x"] <= side and 0 <= i["y"] <= side) or not i["url"].startswith("https://")
               or i["status"] not in c["status"] or w["owner"][i["cell"]] < 0]
        out.append(("PASS" if c["items"] and not bad else "FAIL",
                    f"moon/culture.json: {len(c['items'])} objects, each on the map with a status and a source; bad: {bad}"))
    else:
        out.append(("FAIL", "moon/culture.json missing"))
    return out
