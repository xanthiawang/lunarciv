import json

from ..core.source import Source, SourceInfo

# chinaciv's own published build (threeaus/chinaciv, the "phase 1" commit), pinned by commit hash. lunarciv rebuilt
# China from the original publishers on 2026-11-27, but a few publishers refuse connections from that network
# (香港 censtatd / HKMA, 台湾 ris.gov.tw) or were down (广东统计年鉴 server). For exactly those values,
# build/fill.py takes chinaciv's figures, which came from the same publishers and the same year; every filled value is
# marked in the statistics record (src = "chinaciv_build") and listed in this source's description.
COMMIT = "386760928b3c6615fb44e4a8fb4fbebb5489f3d5"
BASE = f"https://raw.githubusercontent.com/threeaus/chinaciv/{COMMIT}/web/data/"
FILES = ["cities.json", "states.json", "sources.json"]


class ChinacivBuild(Source):
    info = SourceInfo(
        id="chinaciv_build",
        title="chinaciv 已发布构建（提交 3867609）中的人口与 GDP",
        publisher="threeaus/chinaciv（MIT 许可），其数值取自香港特区政府统计处、香港金融管理局、台湾地区内政部户政司和广东省统计局",
        homepage="https://github.com/threeaus/chinaciv",
        license="代码 MIT；数值为各发布方的统计数据",
        description="本机无法从原发布方下载的 12 项数值沿用 chinaciv 构建：香港的 2023 年人口与 GDP、澳门的 GDP、"
        "台湾 6 市与台湾省的 2023 年户籍人口、茂名、江门、梅州与广东省的 2023 年常住人口。原因是香港与台湾的数据网站"
        "拒绝本机网络的连接，广东统计年鉴服务器无响应。同一发布方、同一年份；增长率与排名由本图重新计算。",
        used_for=["城市与省份：人口、GDP（仅上述缺口）"],
    )

    def fetch(self, force=False):
        for f in FILES:
            self.download(BASE + f, f, force=force)

    def process(self):
        cities = json.loads((self.raw_dir / "cities.json").read_text())
        states = json.loads((self.raw_dir / "states.json").read_text())
        states = states if isinstance(states, list) else states.get("states", [])
        keep = ("population", "population_year", "gdp", "gdp_year")
        return {
            "vintage": f"chinaciv 提交 {COMMIT[:7]}",
            "_files": FILES,
            "commit": COMMIT,
            "cities": {c["id"]: {k: c.get(k) for k in keep} for c in cities},
            "provinces": {s["fips"]: {k: s.get(k) for k in keep} for s in states},
            # chinaciv's bibliography: catalog.py cites it for a source this machine has not processed yet
            "sources": {x["id"]: x for x in json.loads((self.raw_dir / "sources.json").read_text())},
        }
