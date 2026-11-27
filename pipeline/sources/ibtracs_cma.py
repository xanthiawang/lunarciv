import csv

from ..core.source import Source, SourceInfo

# IBTrACS v04r01, Western Pacific basin file. IBTrACS carries each agency's best track in its own columns; this
# source keeps only the China Meteorological Administration's (CMA_LAT, CMA_LON, CMA_WIND), so every position and
# wind on the map is CMA's. The second CSV row holds units: CMA_WIND is in knots.
URL = (
    "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/"
    "v04r01/access/csv/ibtracs.WP.list.v04r01.csv"
)
FILE = "ibtracs.WP.list.v04r01.csv"
FIRST_SEASON, LAST_SEASON = 1980, 2025
# Tropical storm strength or stronger: 17.2 m/s (China's GB/T 19201 热带风暴 threshold) = 33.4 kn, so ≥ 34 kn.
MIN_WIND_KN = 34


class IbtracsCma(Source):
    info = SourceInfo(
        id="ibtracs_cma",
        title="中国气象局热带气旋最佳路径（经 IBTrACS v04r01 西北太平洋文件）",
        publisher="中国气象局；由美国国家海洋和大气管理局国家环境信息中心（NOAA NCEI）汇编进 IBTrACS",
        homepage="https://www.ncei.noaa.gov/products/international-best-track-archive",
        license="IBTrACS 为公有领域（美国政府作品）；引用 Knapp 等 2010 与 Gahtan 等 2024（IBTrACS v04r01）",
        description=f"{FIRST_SEASON}–{LAST_SEASON} 年西北太平洋热带气旋中，中国气象局给出的路径点与最大风速。"
        f"只用中国气象局风速 ≥ {MIN_WIND_KN} 节（热带风暴及以上）的路径点。用于“台风”透镜：数路径经过每个六边形"
        "中心 100 公里内的气旋个数。",
        used_for=["透镜：台风"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        tracks: dict[str, list] = {}
        names: dict[str, str] = {}
        seasons: dict[str, int] = {}
        with open(self.raw_dir / FILE, newline="") as f:
            rows = csv.DictReader(f)
            units = next(rows)  # second header row: units
            if units.get("CMA_WIND", "").strip() != "kts":
                raise RuntimeError(f"ibtracs_cma: CMA_WIND unit is {units.get('CMA_WIND')!r}, expected 'kts'")
            for r in rows:
                season = int(r["SEASON"])
                if not FIRST_SEASON <= season <= LAST_SEASON:
                    continue
                la, lo, wi = r["CMA_LAT"].strip(), r["CMA_LON"].strip(), r["CMA_WIND"].strip()
                if not la or not lo or not wi:
                    continue
                sid = r["SID"]
                names[sid] = r["NAME"]
                seasons[sid] = season
                tracks.setdefault(sid, []).append(
                    [r["ISO_TIME"], round(float(la), 2), round(float(lo), 2), int(float(wi))]
                )
        out = []
        for sid, pts in tracks.items():
            pts.sort(key=lambda p: p[0])
            out.append({"sid": sid, "name": names[sid], "season": seasons[sid],
                        "pts": [[la, lo, wi] for _, la, lo, wi in pts]})
        return {
            "vintage": f"IBTrACS v04r01，中国气象局路径，{FIRST_SEASON}–{LAST_SEASON}",
            "_files": [FILE],
            "first_season": FIRST_SEASON,
            "last_season": LAST_SEASON,
            "min_wind_kn": MIN_WIND_KN,
            "storms": out,
        }
