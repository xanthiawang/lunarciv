from ..core.moon import read_label
from ..core.source import Source, SourceInfo

# LRO LOLA gridded DEM, 16 pixels per degree, simple cylindrical (PDS3, LSB int16, height = DN × 0.5 m above the
# 1737.4 km sphere). process() keeps the rows south of KEEP_SOUTH_OF, every STEP-th pixel (8 px/deg, ~3.8 km in
# latitude), so the interim stays a few MB; the moon builder samples each hex from it.
BASE = "https://pds-geosciences.wustl.edu/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/data/lola_gdr/cylindrical/img/"
IMG, LBL = "ldem_16.img", "ldem_16.lbl"
KEEP_SOUTH_OF = 2.5  # a little past the equator, so edge hexes get full samples
STEP = 2


class MoonLola(Source):
    info = SourceInfo(
        id="moon_lola",
        title="LRO 月球轨道激光高度计全月数字高程模型 LDEM_16",
        publisher="NASA 月球勘测轨道飞行器 LOLA 团队，经 NASA 行星数据系统地球科学节点（PDS Geosciences）发布",
        homepage="https://pds-geosciences.wustl.edu/missions/lro/lola.htm",
        license="NASA 数据，页面未写专门许可；按 NASA 媒体使用指南，署名 NASA/GSFC，不得暗示 NASA 认可",
        description="月面高程，每度 16 像元，约 1.9 公里一个像元，相对半径 1737.4 公里的参考球面。"
        "地图取月球南半球，每隔一个像元取样，用来算每个六边形的平均高程、最高点和起伏。",
        used_for=["月面地形", "透镜：高程", "地形阴影底图"],
    )

    def fetch(self, force=False):
        self.download(BASE + LBL, LBL, force=force)
        self.download(BASE + IMG, IMG, force=force, expect_binary=True)

    def process(self):
        import struct

        L = read_label((self.raw_dir / LBL).read_text(errors="replace"))
        lines, samples = int(L["LINES"]), int(L["LINE_SAMPLES"])
        res = float(L["MAP_RESOLUTION"].split()[0])
        scale = float(L["SCALING_FACTOR"])
        if L["SAMPLE_TYPE"] != "LSB_INTEGER" or L["SAMPLE_BITS"] != "16" or scale != 0.5:
            raise RuntimeError(f"moon_lola: unexpected label {L['SAMPLE_TYPE']} {L['SAMPLE_BITS']} {scale}")
        data = (self.raw_dir / IMG).read_bytes()
        if len(data) != lines * samples * 2:
            raise RuntimeError(f"moon_lola: {len(data)} bytes, label says {lines * samples * 2}")
        # Row i is centred at lat 90 − (i + 0.5)/res; keep rows whose centre is south of KEEP_SOUTH_OF.
        first = next(i for i in range(lines) if 90 - (i + 0.5) / res < KEEP_SOUTH_OF)
        rows = list(range(first, lines, STEP))
        cols = list(range(0, samples, STEP))
        dn = []
        for i in rows:
            row = struct.unpack_from(f"<{samples}h", data, i * samples * 2)
            dn.extend(row[j] for j in cols)
        return {
            "vintage": f"LOLA GDR {L.get('PRODUCT_VERSION_ID', '')}".strip(),
            "_files": [IMG, LBL],
            "lat_first": 90 - (rows[0] + 0.5) / res,
            "lon_first": (cols[0] + 0.5) / res,
            "step_deg": STEP / res,
            "rows": len(rows),
            "cols": len(cols),
            "metres_per_dn": scale,
            "dn": dn,
        }
