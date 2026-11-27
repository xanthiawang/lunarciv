"""Fill the statistics gaps this machine could not download, from chinaciv's published build (lunar branch).

Helper module (no build()): cities.py and states.py call fill_from_chinaciv(stats) right after loading the
cn_stats_city interim. Only the (record, field) pairs in ALLOW are eligible, and only when the fresh download left
them empty; the year must match the stats year. Each filled field gets src[field] = "chinaciv_build" and a sentence in
the record's note, so the City View and the Almanac can say where the number came from. Growth and ranks are then
computed from these base values by the builders as usual.
"""

from __future__ import annotations

from ..core.store import load_interim

# interim field → chinaciv output field
FIELDS = {"pop": ("population", "population_year", "pop_year"), "gdp": ("gdp", "gdp_year", "gdp_year")}
ALLOW = {
    "cities": {
        "810000": ["pop", "gdp"],  # 香港: censtatd.gov.hk / api.hkma.gov.hk refuse this network
        "820000": ["gdp"],  # 澳门: GDP is converted with the HKMA rate
        "440900": ["pop"], "440700": ["pop"], "441400": ["pop"],  # 茂名、江门、梅州: 广东统计年鉴 server down
        **{f"710{i}00": ["pop"] for i in range(1, 7)},  # 台湾 6 市: ris.gov.tw refuses this network
    },
    "provinces": {"44": ["pop"], "71": ["pop"], "81": ["pop", "gdp"], "82": ["gdp"]},
}
NOTE = "本机无法从原发布方下载，{what}沿用 chinaciv 已发布构建（提交 {commit}）的数值。"
LABEL = {"pop": "2023 年人口", "gdp": "2023 年 GDP"}


def fill_from_chinaciv(stats: dict) -> tuple[dict, list[str]]:
    """(stats with the allowed gaps filled, ["香港 pop", …]). Without the chinaciv_build interim, stats unchanged."""
    try:
        cc = load_interim("chinaciv_build")
    except FileNotFoundError:
        return stats, []
    year = stats.get("year")
    out = {**stats, "cities": dict(stats.get("cities", {})), "provinces": dict(stats.get("provinces", {}))}
    filled = []
    for level, allow in ALLOW.items():
        for rid, fields in allow.items():
            rec = dict(out[level].get(rid) or {})
            got = []
            for f in fields:
                val_key, year_key, interim_year = FIELDS[f]
                src = (cc.get(level) or {}).get(rid) or {}
                if rec.get(f) is None and src.get(val_key) is not None and src.get(year_key) == year:
                    rec[f], rec[interim_year] = src[val_key], src[year_key]
                    rec["src"] = {**(rec.get("src") or {}), f: "chinaciv_build"}
                    got.append(f)
            if got:
                if "pop" in got and rec.get("note"):  # 台湾's own note says both are empty; only GDP still is
                    rec["note"] = rec["note"].replace("人口与 GDP 留空", "GDP 留空")
                what = "、".join(LABEL[f] for f in got)
                rec["note"] = " ".join(x for x in (rec.get("note"), NOTE.format(what=what, commit=cc["commit"][:7])) if x)
                out[level][rid] = rec
                filled.append(f"{rec.get('name', rid)} {'+'.join(got)}")
    return out, filled
