"""rocket.json – the China end of the rocket link: the four launch sites, projected onto the China map.

The browser's rocket extension draws them and offers the trip to the Moon map (?world=moon). The Moon end is
written by the moon builder (moon/rocket.json).
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["moon_sites", "world.json"]
PRODUCES = ["rocket.json"]


def build() -> None:
    w = json.loads((WEB_DATA / "world.json").read_text())
    proj = MapProjection(**w["projection"])
    g = w["grid"]
    grid = HexGrid(g["radius"], g["cols"], g["rows"])
    sites = []
    for s in load_interim("moon_sites")["launch"]:
        x, y = proj(s["lon"], s["lat"])
        sites.append({"id": s["id"], "name": s["name"], "lat": round(s["lat"], 4), "lon": round(s["lon"], 4),
                      "x": round(x, 1), "y": round(y, 1), "cell": grid.cell_at(x, y), "url": s["url"]})
    write_web("rocket.json", {"role": "earth", "sites": sites, "to": "?world=moon",
                              "source": "moon_sites", "note": "发射场坐标来自 Wikidata（CC0）。"})
    print(f"    {len(sites)} launch sites")


def check(web_dir: Path) -> list[tuple[str, str]]:
    p = Path(web_dir) / "rocket.json"
    if not p.exists():
        return [("NOTE", "rocket.json not built")]
    r = json.loads(p.read_text())
    w = json.loads((Path(web_dir) / "world.json").read_text())
    bad = [s["name"] for s in r["sites"] if not (0 <= s["cell"] < len(w["owner"])) or w["owner"][s["cell"]] < 0]
    return [("FAIL" if bad else "PASS", f"rocket.json: {len(r['sites'])} launch sites" + (f", off Chinese land: {bad}" if bad else " on Chinese land"))]
