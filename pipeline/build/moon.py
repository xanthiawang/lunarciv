"""The lunar south-polar map: web/data/moon/*.json, read by the same browser app when the URL has ?world=moon.

Frame: everything south of EDGE_LAT (40°S, so the Chang'e-4 and Chang'e-6 landing sites are on the map), Lambert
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

Also: lenses (高程, 永久阴影), wonders (landers and NASA's Artemis candidate regions), crater labels, sources and
rocket.json (the landing target of the rocket link). cities.json is empty: there are no cities on the Moon yet.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.fetch import read_manifest
from ..core.hexgrid import HexGrid
from ..core.moon import MoonProjection
from ..core.store import load_interim, load_interim_payload, write_web
from ..sources import SOURCES

REQUIRES = ["moon_lola", "moon_psr", "moon_names", "moon_sites"]
PRODUCES = ["moon/world.json", "moon/cities.json", "moon/nation.json", "moon/lenses.json", "moon/wonders.json",
            "moon/sources.json", "moon/rocket.json"]

EDGE_LAT = -40.0
RADIUS_KM = 25.0
SAMPLE_KM = 4.0  # spacing of the sample lattice inside a hex
ICE_SHARE = 0.10
LABEL_MIN_DIAMETER_KM = 70.0
OUTSIDE = -2
HEX_AREA = 1.5 * math.sqrt(3) * RADIUS_KM ** 2
STATES = [
    {"fips": "N", "abbr": "正", "name": "正面", "full": "月球正面南部", "kind": "hemisphere", "kind_label": "半球"},
    {"fips": "F", "abbr": "背", "name": "背面", "full": "月球背面南部", "kind": "hemisphere", "kind_label": "半球"},
]
RAMP_ELEV = ["#1d2433", "#3b4660", "#6b7280", "#a39b88", "#d8cba8", "#f4ead0"]
RAMP_PSR = ["#14161f", "#1f3150", "#2c5a86", "#3f8fbf", "#7cc4e4", "#d6f1fb"]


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

    owner = [OUTSIDE] * n
    elev = [0] * n
    elev_max = [0] * n
    sd: dict[int, float] = {}
    lat_c = [0.0] * n
    for i in range(n):
        cx, cy = grid.center(*grid.col_row(i))
        lon, lat = proj.inverse(cx, cy)
        lat_c[i] = lat
        hs = []
        for dx, dy in lattice:
            lo, la = proj.inverse(cx + dx, cy + dy)
            if la <= EDGE_LAT + 2:  # sample a little past the edge so edge cells get full statistics
                hs.append(dem.height(lo, la))
        if hs:
            m = sum(hs) / len(hs)
            elev[i], elev_max[i] = round(m), round(max(hs))
            if lat <= EDGE_LAT:
                owner[i] = 0 if abs(lon) <= 90 else 1
                sd[i] = math.sqrt(sum((h - m) ** 2 for h in hs) / len(hs))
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

    # Labels: named craters, largest first.
    labels = []
    for f in sorted(names["features"], key=lambda f: -(f["diameter_km"] or 0)):
        if f["type"] != "Crater, craters" or (f["diameter_km"] or 0) < LABEL_MIN_DIAMETER_KM or f["lat"] > EDGE_LAT:
            continue
        x, y = proj(f["lon"], f["lat"])
        labels.append({"name": f["name"], "x": round(x, 1), "y": round(y, 1), "kind": "crater",
                       "diameter_km": f["diameter_km"]})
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
                   "boundary": "南纬 40° 以南，兰伯特方位等积投影，月球正面朝上。",
                   "sources": ["moon_lola", "moon_psr", "moon_names"]},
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
                        "desc": f"{s['country']}，{s['year']} 年{what}，{abs(s['lat']):.2f}°S、{s['lon']:.2f}°。{iau}坐标出处：{s['url']}",
                        "x": round(x, 1), "y": round(y, 1), "cell": grid.cell_at(x, y), "cells": None,
                        "county": None, "cbsa": None, "state": STATES[0 if abs(s["lon"]) <= 90 else 1]["fips"],
                        "curated": True, "geo": "publication", "approx": False})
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
             "text": "南纬 40° 以南全部已着陆或撞击月面的探测器，坐标取自任务论文或 LROC 图像页。"},
            {"id": "artemis", "kind": "natural", "kinds": ["natural"], "year": 2024,
             "text": "NASA 2024 年第 24-136 号新闻稿列出的九个阿耳忒弥斯载人登月候选区，同名地貌合并。"},
        ],
        "national": {"landers": rank["lander"], "artemis_regions": len(sites["artemis"])},
        "wonders": wonders,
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
    write_web("moon/lenses.json", {"vintage": "LOLA GDR LDEM_16；LOLA PSR 2016", "groups": [{"id": "land", "name": "月面"}],
                                   "lenses": lenses})
    write_web("moon/nation.json", {
        "vintage": "", "year": None, "currency": "CNY", "scope": "月球南纬 40° 以南",
        "nation": {"name": "月球南极区", "population": None, "gdp": None},
        "yields": [], "industries": {}, "rule": "月面没有城市；着陆点和候选区画成奇观。",
    })
    target = proj(*(lambda f: (f["lon"], f["lat"]))(feat["Shackleton"])) if "Shackleton" in feat else (proj.half, proj.half)
    write_web("moon/rocket.json", {"role": "moon", "target": {"name": "沙克尔顿撞击坑（南极点附近）",
                                                               "x": round(target[0], 1), "y": round(target[1], 1)},
                                   "back": "?"})
    users = {"moon_lola": ["moon"], "moon_psr": ["moon"], "moon_names": ["moon"], "moon_sites": ["moon", "rocket"]}
    write_web("moon/sources.json", _sources(list(users), users))

    print(f"    moon: {grid.cols}×{grid.rows} grid, {len(inside)} inside cells, relief cuts {[round(t) for t in th]} m, "
          f"{sum(1 for c in cover if c == 11)} 永久阴影区 cells, PSR total {sum(psr_inside):.0f} km², "
          f"{len(labels)} crater labels, {len(wonders)} wonders")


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
    out.append(("PASS" if inside > 1000 else "FAIL", f"moon/world.json: {inside} cells inside 40°S"))
    lf = json.loads((Path(web_dir) / "moon" / "lenses.json").read_text())
    for l in lf["lenses"]:
        bad = sum(1 for v, o in zip(l["values"], w["owner"]) if v is not None and o < 0)
        out.append(("FAIL" if bad else "PASS", f"moon/lenses.json {l['id']}: {bad} values outside the map"))
    return out
