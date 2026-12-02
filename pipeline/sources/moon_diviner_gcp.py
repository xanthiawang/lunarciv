from ..core.source import Source, SourceInfo

# Diviner Global Cumulative Product (PDS3 data set LRO-L-DLRE-5-GCP-V1.0, in the PDS4 bundle
# urn-nasa-pds-lro_diviner_derived1; Williams et al. 2017, Icarus 283, 300-325): every nadir observation from
# 2009-07-05 to 2015-04-01, averaged in 0.5° × 0.5° tiles and 0.25-hour bins of local time. One ASCII table per 10° of
# latitude; columns clon, clat, ltim, t3 … t9 (channel brightness temperatures) and tbol (bolometric brightness
# temperature, K); −9999 marks a bin with no observations.
# process() reads the nine southern tables and keeps, per tile, from tbol:
# * day_max: the middle of the three hottest bins of the day;
# * night_min: the middle of the three coldest bins between NIGHT_FROM and NIGHT_TO local time (through midnight).
# The middle of three resists a single noisy bin: with the plain maximum one tile (0.25 S, 67.25 E) read 439 K while
# the next hottest tile of the hemisphere read 398 K. Near noon and before dawn the temperature changes little from
# one 15-minute bin to the next, so the middle of three sits within a few kelvin of the true extreme.
# These are measured surface temperatures, not the subsurface model of moon_diviner.
BASE = "https://pds-geosciences.wustl.edu/lro/urn-nasa-pds-lro_diviner_derived1/data_derived_gcp/"
BANDS = [f"{a}s{a - 10:02d}s" for a in range(10, 100, 10)]  # 10s00s … 90s80s
STEP = 0.5
ROWS, COLS = 180, 720  # lat −0.25 … −89.75, lon −179.75 … 179.75
NIGHT_FROM, NIGHT_TO = 18.0, 6.0
NO_DATA = -9999.0


def _tab(band: str) -> str:
    return f"global_cumul_avg_cyl_{band}_002.tab"


def _lbl(band: str) -> str:
    return f"global_cumul_avg_cyl_{band}_002.lbl"


class MoonDivinerGcp(Source):
    info = SourceInfo(
        id="moon_diviner_gcp",
        title="Diviner 全月累积温度产品：各地方时的地表亮温",
        publisher="NASA 月球勘测轨道飞行器 Diviner 月球辐射计团队（加州大学洛杉矶分校 Jean-Pierre Williams），"
        "经 NASA 行星数据系统地球科学节点发布",
        homepage=BASE,
        license="NASA 数据，页面未写专门许可；引用 Williams et al. 2017, Icarus 283, 300–325",
        description="Diviner 2009 年 7 月到 2015 年 4 月全部天底观测，按 0.5° 经纬度方格和每 15 分钟地方时求平均的"
        "热辐射亮温。地图取南半球九个纬度带，用全波段的辐射亮温，每个方格取一天里最热的三档的中间一档作为白天最高温度，"
        "取当地 18 点到次日 6 点之间最冷的三档的中间一档作为夜里最低温度，避开单个异常值。这是实测的地表温度。",
        used_for=["透镜：白天最高地表温度", "透镜：夜里最低地表温度"],
    )

    def fetch(self, force=False):
        for b in BANDS:
            self.download(BASE + _lbl(b), _lbl(b), force=force)
            self.download(BASE + _tab(b), _tab(b), force=force)

    def process(self):
        day = [[] for _ in range(ROWS * COLS)]  # the three hottest bins, kept sorted
        night = [[] for _ in range(ROWS * COLS)]  # the three coldest night bins
        rows_read = 0
        for b in BANDS:
            with open(self.raw_dir / _tab(b), encoding="ascii") as f:
                head = f.readline().replace(" ", "").strip().split(",")
                if head[:3] != ["clon", "clat", "ltim"] or head[-1] != "tbol":
                    raise RuntimeError(f"moon_diviner_gcp: unexpected header in {b}: {head}")
                for line in f:
                    p = line.split(",")
                    if len(p) != 11:
                        continue
                    rows_read += 1
                    t = float(p[10])
                    if t <= 0:  # −9999: no observations; ≤ 0: below the sensor's sensitivity
                        continue
                    lon, lat, lt = float(p[0]), float(p[1]), float(p[2])
                    r = round((-0.25 - lat) / STEP)
                    c = round((lon + 179.75) / STEP)
                    if not (0 <= r < ROWS and 0 <= c < COLS):
                        raise RuntimeError(f"moon_diviner_gcp: tile {lon}, {lat} outside the grid")
                    k = r * COLS + c
                    d = day[k]
                    if len(d) < 3 or t > d[0]:
                        d.append(t)
                        d.sort()
                        if len(d) > 3:
                            del d[0]
                    if lt >= NIGHT_FROM or lt < NIGHT_TO:
                        e = night[k]
                        if len(e) < 3 or t < e[-1]:
                            e.append(t)
                            e.sort()
                            if len(e) > 3:
                                del e[-1]
        expected = len(BANDS) * 20 * COLS * 96
        if rows_read != expected:
            raise RuntimeError(f"moon_diviner_gcp: {rows_read} rows, labels say {expected}")
        return {
            "vintage": "Diviner GCP V1.0（2009-07 至 2015-04 观测）",
            "_files": [_tab(b) for b in BANDS] + [_lbl(b) for b in BANDS],
            "lat_first": -0.25, "lon_first": -179.75, "step_deg": STEP, "rows": ROWS, "cols": COLS,
            "night_hours": [NIGHT_FROM, NIGHT_TO],
            # the middle of the three; a tile with fewer than three observed bins gets None
            "day_max": [round(v[1], 1) if len(v) == 3 else None for v in day],
            "night_min": [round(v[1], 1) if len(v) == 3 else None for v in night],
        }
