import csv
import io
import math
import struct
import zipfile

from ..core.source import Source, SourceInfo

# USGS Unified Geologic Map of the Moon, 1:5,000,000, 2020 (Fortezzo, Spudis and Harrel), GIS release v2.
# GeoUnits.shp: 12,247 polygons (shape type 5) in Moon2000 equidistant cylindrical metres (x = R·lon, y = R·lat,
# R = 1737.4 km, central meridian 0), one geologic unit each (FIRST_Unit). process() converts the rings to degrees and
# scan-fills every polygon reaching south of KEEP_SOUTH_OF into a RES px/deg longitude-latitude grid (a cell takes the
# unit whose polygon contains its centre; units never overlap, so each centre lies in exactly one polygon). Rows are
# run-length encoded. The unit names, descriptions and the publisher's unit colours are kept.
# Linear_Features.shp: 3,800 polylines (shape type 3) in the same projection, with TYPE (crater rim crest, wrinkle-ridge
# crest, graben, buried crater rim, lineament, volcanic channel, basin ring) and COMMENT ("catena" marks crater
# chains). process() keeps the parts south of LINE_SOUTH_OF, split where they cross it, in degrees.
URL = "https://asc-astropedia.s3.us-west-2.amazonaws.com/Moon/Geology/Unified_Geologic_Map_of_the_Moon_GIS_v2.zip"
ZIP = "Unified_Geologic_Map_of_the_Moon_GIS_v2.zip"
ROOT = "Unified_Geologic_Map_of_the_Moon_GIS/Lunar_GIS/"
R_M = 1737400.0
KEEP_SOUTH_OF = -38.0
LINE_SOUTH_OF = -40.0
LINE_KINDS = {"crest of crater rim": "rim", "crest of buried crater": "buried", "ridge crest": "ridge",
              "graben trace": "graben", "lineament": "lineament", "channel (volcanic)": "channel",
              "basin ring": "ring"}
RES = 8  # grid cells per degree (0.125°, about 3.8 km in latitude)


def _dbf_rows(b: bytes) -> list[dict]:
    n, hl, rl = struct.unpack("<IHH", b[4:12])
    fields = []
    for k in range(32, hl - 1, 32):
        fields.append((b[k:k + 11].split(b"\0")[0].decode(), b[k + 16]))
    out = []
    for r in range(n):
        off = hl + r * rl + 1
        row = {}
        for name, ln in fields:
            row[name] = b[off:off + ln].decode("utf-8", "replace").strip()
            off += ln
        out.append(row)
    return out


def _shp_polygons(b: bytes):
    """Yield the rings (lists of (x, y) metres) of every record of a polygon or polyline shapefile, in record order
    (a polyline's parts come out as open rings)."""
    pos = 100
    while pos < len(b):
        _, words = struct.unpack(">ii", b[pos:pos + 8])
        c = pos + 8
        stype, = struct.unpack("<i", b[c:c + 4])
        rings = []
        if stype in (3, 5):
            nparts, npts = struct.unpack("<ii", b[c + 36:c + 44])
            parts = list(struct.unpack(f"<{nparts}i", b[c + 44:c + 44 + 4 * nparts])) + [npts]
            xy = struct.unpack(f"<{2 * npts}d", b[c + 44 + 4 * nparts:c + 44 + 4 * nparts + 16 * npts])
            for a, z in zip(parts, parts[1:]):
                rings.append([(xy[2 * k], xy[2 * k + 1]) for k in range(a, z)])
        yield rings
        pos = c + 2 * words


def _rasterize(polys: list, rows: int, cols: int) -> list[list[int]]:
    """Even-odd scan fill of [unit index, rings] polygons into rows × cols cells (row 0 just south of KEEP_SOUTH_OF)."""
    cross: list[list[tuple[int, float]]] = [[] for _ in range(rows)]
    for pid, (_, rings) in enumerate(polys):
        for ring in rings:
            for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                if y0 == y1:
                    continue
                lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
                r0 = max(0, math.ceil((KEEP_SOUTH_OF - hi) * RES - 0.5))
                r1 = min(rows - 1, math.floor((KEEP_SOUTH_OF - lo) * RES - 0.5))
                for r in range(r0, r1 + 1):
                    c = KEEP_SOUTH_OF - (r + 0.5) / RES
                    if lo <= c < hi:
                        cross[r].append((pid, x0 + (c - y0) * (x1 - x0) / (y1 - y0)))
    grid = [[-1] * cols for _ in range(rows)]
    for r in range(rows):
        cross[r].sort()
        row = grid[r]
        k = 0
        while k < len(cross[r]):
            pid = cross[r][k][0]
            xs = []
            while k < len(cross[r]) and cross[r][k][0] == pid:
                xs.append(cross[r][k][1])
                k += 1
            u = polys[pid][0]
            for a, b in zip(xs[::2], xs[1::2]):
                for c in range(max(0, math.ceil((a + 180) * RES - 0.5)), min(cols, math.ceil((b + 180) * RES - 0.5))):
                    row[c] = u
    return grid


def _rle(row: list[int]) -> list[int]:
    out, prev, n = [], row[0], 0
    for v in row:
        if v == prev:
            n += 1
        else:
            out += [prev, n]
            prev, n = v, 1
    return out + [prev, n]


class MoonGeology(Source):
    info = SourceInfo(
        id="moon_geology",
        title="美国地质调查局月球统一地质图（1:500 万，2020）",
        publisher="美国地质调查局天体地质学科学中心，Fortezzo、Spudis、Harrel 2020",
        homepage="https://astrogeology.usgs.gov/search/map/unified_geologic_map_of_the_moon_1_5m_2020",
        license="美国联邦政府作品，公有领域；引用 Fortezzo, Spudis & Harrel 2020, LPSC 51, 2760",
        description="把阿波罗时代的六幅区域地质图统一到同一套地层单元和 LOLA 底图上的全月地质图。",
        used_for=["透镜：地质单元", "图层：坑缘、皱脊、地堑、坑链等线状构造"],
    )

    def fetch(self, force=False):
        self.download(URL, ZIP, force=force, expect_binary=True)

    def process(self):
        z = zipfile.ZipFile(self.raw_dir / ZIP)
        sh = ROOT + "Shapefiles/GeoUnits"
        prj = z.read(sh + ".prj").decode()
        if "Equidistant_Cylindrical" not in prj or "1737400" not in prj or '"Central_Meridian",0.0' not in prj:
            raise RuntimeError(f"moon_geology: unexpected projection {prj[:120]}")
        rows = _dbf_rows(z.read(sh + ".dbf"))
        k = 180 / math.pi / R_M
        polys, codes = [], []
        n_rec = 0
        for rec, rings in zip(rows, _shp_polygons(z.read(sh + ".shp"))):
            n_rec += 1
            deg = [[(x * k, y * k) for x, y in r] for r in rings if len(r) >= 4]
            if not deg or min(la for r in deg for _, la in r) >= KEEP_SOUTH_OF:
                continue
            unit = rec["FIRST_Unit"]
            if unit not in codes:
                codes.append(unit)
            polys.append([codes.index(unit), deg])
        if n_rec != len(rows):
            raise RuntimeError(f"moon_geology: {n_rec} shapes for {len(rows)} attribute rows")
        nrows, ncols = int(round((KEEP_SOUTH_OF + 90) * RES)), 360 * RES
        grid = _rasterize(polys, nrows, ncols)
        empty = sum(v < 0 for row in grid for v in row)
        if empty > 0.001 * nrows * ncols:
            raise RuntimeError(f"moon_geology: {empty} of {nrows * ncols} grid cells fell in no polygon")
        sym = ROOT + "Symbol_LayerDefinitions/"
        desc = {r["Unit"]: r for r in csv.DictReader(io.StringIO(
            z.read(sym + "Unified_Geologic_Map_of_the_Moon_DOMU_descriptions.csv").decode("utf-8-sig")))}
        color = {r["unit"]: r["color_hex"] for r in csv.DictReader(io.StringIO(
            z.read(sym + "GeologyUnit_colors.csv").decode("utf-8-sig")))}
        names = {}
        for rec in rows:
            names.setdefault(rec["FIRST_Unit"], rec["FIRST_Un_1"])
        units = {u: {"name": (desc.get(u) or {}).get("Name") or names.get(u, ""),
                     "description": (desc.get(u) or {}).get("Description", ""),
                     "interpretation": (desc.get(u) or {}).get("Interpretation", ""),
                     "color": color.get(u)} for u in codes}
        lines = self._lines(z, k)
        return {
            "vintage": "Unified Geologic Map of the Moon 1:5M, 2020, GIS v2",
            "_files": [ZIP],
            "lat_first": KEEP_SOUTH_OF - 0.5 / RES,  # centre of row 0; row r is lat_first − r·step
            "lon_first": -180 + 0.5 / RES,
            "step_deg": 1 / RES,
            "rows": nrows,
            "cols": ncols,
            "empty_cells": empty,
            "codes": codes,  # grid value k = codes[k]; −1 = no polygon
            "units": units,
            "rle": [_rle(r) for r in grid],  # per row: value, run, value, run, …
            # linear features: [kind, [[lat, lon], …]]; kind is a LINE_KINDS value or "catena"
            "lines": lines,
        }

    @staticmethod
    def _lines(z: zipfile.ZipFile, k: float) -> list:
        sh = ROOT + "Shapefiles/Linear_Features"
        rows = _dbf_rows(z.read(sh + ".dbf"))
        out, n_rec = [], 0
        for rec, parts in zip(rows, _shp_polygons(z.read(sh + ".shp"))):
            n_rec += 1
            typ = rec["TYPE"]
            kind = next((v for key, v in LINE_KINDS.items() if typ.startswith(key)), None)
            if "catena" in rec["COMMENT"].lower() and "?" not in rec["COMMENT"]:
                kind = "catena"
            if kind is None:
                continue
            for part in parts:
                run = []
                for x, y in part + [(0.0, R_M)]:  # the sentinel point (lat 90°) closes the last run
                    lat, lon = y * k, x * k
                    if lat <= LINE_SOUTH_OF:
                        run.append([round(lat, 4), round(lon, 4)])
                    else:
                        if len(run) >= 2:
                            out.append([kind, run])
                        run = []
        if n_rec != len(rows):
            raise RuntimeError(f"moon_geology: {n_rec} line shapes for {len(rows)} attribute rows")
        if not out:
            raise RuntimeError("moon_geology: no linear features south of the map edge")
        return out
