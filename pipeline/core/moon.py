"""Moon geometry for the lunar south-polar map (lunar branch).

Map km on the Moon: Lambert azimuthal equal-area centred on the south pole of a sphere of radius MOON_R_KM, shifted so
the top-left of the map frame is (0, 0) with y down, like the China map. 0° longitude (the Earth-facing near side)
points up; 90° E points right. Equal-area, so every 25 km hex covers the same ground.

Also reads PDS3 .IMG rasters described by a detached or attached .LBL (LOLA gridded DEMs), standard library only.
"""

from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass
from pathlib import Path

MOON_R_KM = 1737.4  # IAU/LOLA reference sphere radius
EDGE_LAT = -60.0  # the map shows the cap south of this latitude
MARGIN_KM = 75.0


def _rho(lat: float) -> float:
    """Distance from the pole on the LAEA plane for a south-polar aspect."""
    c = math.radians(90.0 + lat)  # angular distance from the south pole
    return 2 * MOON_R_KM * math.sin(c / 2)


@dataclass
class MoonProjection:
    """lon/lat → map km (origin top-left, y down). Serialised in moon/world.json as `projection`."""

    edge_lat: float = EDGE_LAT
    margin: float = MARGIN_KM

    @property
    def half(self) -> float:
        return _rho(self.edge_lat) + self.margin

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        r, t = _rho(lat), math.radians(lon)
        return self.half + r * math.sin(t), self.half - r * math.cos(t)

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """map km → (lon in [-180, 180), lat)."""
        px, py = x - self.half, self.half - y
        r = math.hypot(px, py)
        c = 2 * math.asin(min(1.0, r / (2 * MOON_R_KM)))
        lat = math.degrees(c) - 90.0
        lon = math.degrees(math.atan2(px, py)) if r > 0 else 0.0
        return ((lon + 180.0) % 360.0) - 180.0, lat

    def to_dict(self) -> dict:
        return {"kind": "moon_south_laea", "radius_km": MOON_R_KM, "edge_lat": self.edge_lat, "margin": self.margin,
                "half": self.half}


# --- PDS3 raster ---------------------------------------------------------------------------------------------------

def read_label(text: str) -> dict:
    """KEY = VALUE pairs of a PDS3 label (last one wins; units like <METERS> stripped)."""
    out = {}
    for m in re.finditer(r"^\s*([A-Z0-9_:^]+)\s*=\s*(.+?)\s*$", text, re.M):
        v = re.sub(r"<[^>]*>", "", m.group(2)).strip().strip('"')
        out[m.group(1)] = v
    return out


def _num(v: str) -> float:
    return float(re.match(r"[-+0-9.Ee]+", v).group(0))


class PdsRaster:
    """A simple-cylindrical PDS3 image (one band). value(lon, lat) → scaled sample (nearest pixel), or None."""

    def __init__(self, img: Path, lbl_text: str):
        L = read_label(lbl_text)
        self.lines, self.samples = int(_num(L["LINES"])), int(_num(L["LINE_SAMPLES"]))
        bits = int(_num(L["SAMPLE_BITS"]))
        st = L["SAMPLE_TYPE"].upper()
        endian = "<" if ("LSB" in st or "PC" in st) else ">"
        code = {(16, False): "h", (32, False): "i", (32, True): "f", (64, True): "d"}[(bits, "REAL" in st)]
        if "UNSIGNED" in st:
            code = code.upper()
        self.fmt = endian + code
        self.size = bits // 8
        self.scale = _num(L.get("SCALING_FACTOR", "1"))
        self.offset = _num(L.get("OFFSET", "0"))
        if "CYLINDRICAL" not in L.get("MAP_PROJECTION_TYPE", "").upper():
            raise ValueError(f"{img.name}: only SIMPLE CYLINDRICAL rasters are supported")
        self.res = _num(L["MAP_RESOLUTION"])  # pixels per degree
        self.lat_max = _num(L["MAXIMUM_LATITUDE"])
        self.lon_west = _num(L["WESTERNMOST_LONGITUDE"])
        self.data = img.read_bytes()
        expect = self.lines * self.samples * self.size
        if len(self.data) < expect:
            raise ValueError(f"{img.name}: {len(self.data)} bytes, label needs {expect}")
        self.data = self.data[-expect:] if len(self.data) > expect else self.data  # skip an attached label

    def raw(self, lon: float, lat: float):
        row = int((self.lat_max - lat) * self.res)
        col = int(((lon - self.lon_west) % 360.0) * self.res)
        if not (0 <= row < self.lines and 0 <= col < self.samples):
            return None
        return struct.unpack_from(self.fmt, self.data, (row * self.samples + col) * self.size)[0]

    def value(self, lon: float, lat: float):
        v = self.raw(lon, lat)
        return None if v is None else v * self.scale + self.offset
