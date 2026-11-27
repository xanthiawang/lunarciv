"""lenses.json – per-hex lenses. Phase 2 starts with the 灾害 (hazards) group: earthquakes and typhoons.

Both lenses count events near each Chinese land hex (world.json owner >= 0); every other cell is null.

* quakes:   USGS ComCat M ≥ 5.0 epicentres within RADIUS_KM of the hex centre, 1976–2025.
* typhoons: distinct tropical cyclones whose CMA best track, at CMA wind ≥ 34 kn, passes within RADIUS_KM of the hex
            centre, 1980–2025. A track is the polyline through its qualifying 6-hourly points (consecutive points of
            the same storm), so a storm that crosses a hex between two fixes still counts.

Distances are measured in map km (Albers equal-area, the map's own projection), so 100 km is 100 km everywhere on
the main map. The builder reads world.json (grid, projection, owner) instead of the _world interim, so it runs on
the shipped web/data without re-fetching the boundary data.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["usgs_quakes", "ibtracs_cma", "world.json"]
PRODUCES = ["lenses.json"]

RADIUS_KM = 100.0
RAMP = ["#14161f", "#2e2a4a", "#5b3466", "#93405f", "#cf6a4a", "#f4b860"]  # usaciv's disasters ramp
GROUPS = [{"id": "hazards", "name": "灾害"}]


def _world():
    w = json.loads((WEB_DATA / "world.json").read_text())
    g = w["grid"]
    grid = HexGrid(g["radius"], g["cols"], g["rows"])
    proj = MapProjection(**w["projection"])
    return grid, proj, w["owner"]


def _cells_near(grid: HexGrid, x0: float, y0: float, x1: float, y1: float):
    """Cell indices whose centre lies in the box [x0, x1] × [y0, y1] (map km)."""
    w, h = math.sqrt(3) * grid.radius, 1.5 * grid.radius
    r0, r1 = max(0, math.floor(y0 / h)), min(grid.rows - 1, math.ceil(y1 / h))
    for row in range(r0, r1 + 1):
        shift = 0.5 * (row & 1)
        c0, c1 = max(0, math.floor(x0 / w - shift)), min(grid.cols - 1, math.ceil(x1 / w - shift))
        for col in range(c0, c1 + 1):
            yield grid.index(col, row)


def _seg_dist(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def quake_counts(grid, proj, land, q) -> list[int]:
    counts = [0] * grid.size
    for la, lo in zip(q["lat"], q["lon"]):
        x, y = proj(lo, la)
        for i in _cells_near(grid, x - RADIUS_KM, y - RADIUS_KM, x + RADIUS_KM, y + RADIUS_KM):
            if land[i]:
                cx, cy = grid.center(*grid.col_row(i))
                if math.hypot(cx - x, cy - y) <= RADIUS_KM:
                    counts[i] += 1
    return counts


def typhoon_counts(grid, proj, land, t) -> list[int]:
    hit = [set() for _ in range(grid.size)]
    min_wind = t["min_wind_kn"]
    for s in t["storms"]:
        run = []  # consecutive qualifying points, projected
        segs = []
        for la, lo, wi in s["pts"]:
            if wi >= min_wind:
                run.append(proj(lo, la))
            else:
                run = []
                continue
            if len(run) == 1:
                segs.append((run[0], run[0]))
            else:
                segs.append((run[-2], run[-1]))
        for (ax, ay), (bx, by) in segs:
            box = (min(ax, bx) - RADIUS_KM, min(ay, by) - RADIUS_KM, max(ax, bx) + RADIUS_KM, max(ay, by) + RADIUS_KM)
            for i in _cells_near(grid, *box):
                if land[i] and s["sid"] not in hit[i]:
                    cx, cy = grid.center(*grid.col_row(i))
                    if _seg_dist(cx, cy, ax, ay, bx, by) <= RADIUS_KM:
                        hit[i].add(s["sid"])
    return [len(h) for h in hit]


def _domain(vals: list[int]) -> list[int]:
    """2nd–98th percentile of the land hexes (usaciv's rule), at least [0, 1]."""
    v = sorted(vals)
    lo, hi = v[int(0.02 * (len(v) - 1))], v[int(0.98 * (len(v) - 1))]
    return [lo, max(hi, lo + 1)]


def build() -> None:
    grid, proj, owner = _world()
    land = [o >= 0 for o in owner]
    q, t = load_interim("usgs_quakes"), load_interim("ibtracs_cma")
    qc, tc = quake_counts(grid, proj, land, q), typhoon_counts(grid, proj, land, t)
    years_q = f"{q['start'][:4]}–{int(q['end'][:4]) - 1}"
    years_t = f"{t['first_season']}–{t['last_season']}"
    r = int(RADIUS_KM)
    lenses = [
        {
            "id": "quakes", "group": "hazards", "name": "地震", "icon": "l-disasters", "emoji": "🌋",
            "unit": "次地震", "format": "int", "scale": "linear", "higher_is": "bad", "ramp": RAMP,
            "source": "usgs_quakes",
            "description": f"{years_q} 年震级 {q['min_mag']} 及以上地震中，震中落在格子中心 {r} 公里内的次数"
            "（美国地质调查局 ComCat 目录）。距离按本图的等积投影计算。颜色覆盖陆地格子数值的第 2 到第 98 百分位，"
            "超出的画成两端颜色。",
            "note": f"数的是震中，一次大地震的影响范围可能远超 {r} 公里；余震也各算一次。",
            "values": [qc[i] if land[i] else None for i in range(grid.size)],
            "domain": _domain([qc[i] for i in range(grid.size) if land[i]]),
        },
        {
            "id": "typhoons", "group": "hazards", "name": "台风", "icon": "l-disasters", "emoji": "🌀",
            "unit": "个热带气旋", "format": "int", "scale": "linear", "higher_is": "bad", "ramp": RAMP,
            "source": "ibtracs_cma",
            "description": f"{years_t} 年西北太平洋热带气旋中，中国气象局最佳路径在热带风暴强度"
            f"（风速 ≥ {t['min_wind_kn']} 节）时经过格子中心 {r} 公里内的气旋个数，每个气旋只算一次。"
            "路径点之间按直线连接。颜色覆盖陆地格子数值的第 2 到第 98 百分位。",
            "note": "只数路径中心经过的距离，不代表风雨影响范围；登陆后减弱到热带风暴以下的部分不计。",
            "values": [tc[i] if land[i] else None for i in range(grid.size)],
            "domain": _domain([tc[i] for i in range(grid.size) if land[i]]),
        },
    ]
    write_web("lenses.json", {"vintage": f"地震 {years_q}；台风 {years_t}", "groups": GROUPS, "lenses": lenses})
    for l in lenses:
        vals = [v for v in l["values"] if v is not None]
        print(f"    {l['id']}: {len(vals)} land hexes, {sum(1 for v in vals if v > 0)} non-zero, max {max(vals)}, "
              f"domain {l['domain']}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    p = Path(web_dir) / "lenses.json"
    if not p.exists():
        return [("NOTE", "lenses.json not built")]
    wp = Path(web_dir) / "world.json"
    if not wp.exists():
        return [("NOTE", "world.json missing: lenses.json not checked")]
    lf, w = json.loads(p.read_text()), json.loads(wp.read_text())
    out = []
    size = w["grid"]["cols"] * w["grid"]["rows"]
    groups = {g["id"] for g in lf.get("groups", [])}
    for l in lf.get("lenses", []):
        lid = l.get("id")
        vals = l.get("values", [])
        bad = []
        if len(vals) != size:
            bad.append(f"{len(vals)} values for {size} cells")
        if l.get("group") not in groups:
            bad.append(f"group {l.get('group')!r} not in groups")
        if not (isinstance(l.get("domain"), list) and len(l["domain"]) == 2 and l["domain"][0] < l["domain"][1]):
            bad.append(f"domain {l.get('domain')}")
        land = [o >= 0 for o in w["owner"]]
        if len(vals) == size:
            if any(v is not None for v, ok in zip(vals, land) if not ok):
                bad.append("value on a non-China cell")
            if any(v is None for v, ok in zip(vals, land) if ok):
                bad.append("null on a China land cell")
            if any(v is not None and (not isinstance(v, int) or v < 0) for v in vals):
                bad.append("non-integer or negative count")
        if bad:
            out.append(("FAIL", f"lenses.json {lid}: " + "; ".join(bad)))
        else:
            nz = sum(1 for v in vals if v)
            out.append(("PASS", f"lenses.json {lid}: {sum(land)} land hexes, {nz} non-zero, max {max(v for v in vals if v is not None)}"))
    return out
