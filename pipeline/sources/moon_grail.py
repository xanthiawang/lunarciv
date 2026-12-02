import struct

from ..core.moon import read_label
from ..core.source import Source, SourceInfo

# GRAIL GRGM1200A Bouguer gravity disturbance expanded to spherical-harmonic degree 180 (PDS3 IMG, PC_REAL 32-bit,
# 16 px/deg simple cylindrical, milligals). Degree 180 resolves features of about 30 km (half-wavelength), close to
# the 25 km hexes. process() keeps rows south of KEEP_SOUTH_OF, every STEP-th pixel.
BASE = "https://pds-geosciences.wustl.edu/grail/grail-l-lgrs-5-rdr-v1/grail_1001/rsdmap/"
IMG, LBL = "gggrx_1200a_boug_l180.img", "gggrx_1200a_boug_l180.lbl"
KEEP_SOUTH_OF = -38.0
STEP = 4


class MoonGrail(Source):
    info = SourceInfo(
        id="moon_grail",
        title="GRAIL 月球重力场 GRGM1200A 布格重力异常图（展开到 180 阶）",
        publisher="NASA 重力恢复与内部实验室 GRAIL 任务，NASA 戈达德行星大地测量数据存档（PGDA）整理，"
        "经 NASA 行星数据系统地球科学节点发布；模型见 Lemoine 等 2014、Goossens 等 2016",
        homepage="https://pgda.gsfc.nasa.gov/products/50",
        license="NASA 数据，页面未写专门许可；引用 Lemoine et al. 2014, GRL 41, 3382–3389",
        description="布格重力异常是从实测重力中扣掉地表起伏本身产生的引力后剩下的部分，单位毫伽。按 PGDA 的说明，"
        "全频段的布格图主要反映月壳厚度的差异：月壳越薄，布格异常越高，南极-艾特肯盆地很明显。"
        "地图取 180 阶展开，每度 4 个采样点，求每个六边形的平均值。",
        used_for=["透镜：布格重力异常"],
    )

    def fetch(self, force=False):
        self.download(BASE + LBL, LBL, force=force)
        self.download(BASE + IMG, IMG, force=force, expect_binary=True)

    def process(self):
        L = read_label((self.raw_dir / LBL).read_text(errors="replace"))
        lines, samples = int(L["LINES"]), int(L["LINE_SAMPLES"])
        res = float(L["MAP_RESOLUTION"].split()[0])
        if L["SAMPLE_TYPE"] != "PC_REAL" or L["SAMPLE_BITS"] != "32":
            raise RuntimeError(f"moon_grail: unexpected sample type {L['SAMPLE_TYPE']} {L['SAMPLE_BITS']}")
        scale, offset = float(L.get("SCALING_FACTOR", 1)), float(L.get("OFFSET", 0))
        lat_max = float(L["MAXIMUM_LATITUDE"].split()[0])
        lon_west = float(L["WESTERNMOST_LONGITUDE"].split()[0])
        data = (self.raw_dir / IMG).read_bytes()
        if len(data) != lines * samples * 4:
            raise RuntimeError(f"moon_grail: {len(data)} bytes, label says {lines * samples * 4}")
        first = next(i for i in range(lines) if lat_max - (i + 0.5) / res < KEEP_SOUTH_OF)
        rows = list(range(first, lines, STEP))
        cols = list(range(0, samples, STEP))
        vals = []
        for i in rows:
            row = struct.unpack_from(f"<{samples}f", data, i * samples * 4)
            vals.extend(round(row[j] * scale + offset, 1) for j in cols)
        return {
            "vintage": "GRGM1200A，180 阶",
            "_files": [IMG, LBL],
            "lat_first": lat_max - (rows[0] + 0.5) / res,
            "lon_first": lon_west + (cols[0] + 0.5) / res,
            "step_deg": STEP / res,
            "rows": len(rows),
            "cols": len(cols),
            "unit": "mGal",
            "values": vals,
        }
