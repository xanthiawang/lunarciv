import math

from ..core.moon import MOON_R_KM
from ..core.source import Source, SourceInfo

# Diviner Polar Resource Product, south (PDS3 data set LRO-L-DLRE-5-PRP-V2.0, now in the PDS4 bundle
# urn-nasa-pds-lro_diviner_derived1): a thermal model constrained by Diviner, run on a Kaguya-altimetry triangle
# mesh of 2,880,000 elements covering a square centred on the pole to 80° latitude (Paige et al. 2010, Science 330,
# 479). Per triangle: annual average temperature and annual maximum temperature at 2 cm depth (K), and the depth
# (m) below which water ice would sublimate slower than 1 kg m⁻² per billion years: 0 = stable at the surface,
# −999 = deeper than 2.8738 m (not stable within the modelled depth).
# process() bins the triangles into BIN_KM squares on the south polar Lambert azimuthal equal-area plane, area-weighted.
BASE = "https://pds-geosciences.wustl.edu/lro/urn-nasa-pds-lro_diviner_derived1/data_derived_prp/"
TAB, LBL, XML = "dlre_prp_south.tab", "dlre_prp_south.lbl", "dlre_prp_south.xml"
BIN_KM = 2.5
MAX_STABLE_DEPTH_M = 2.8738


def _tri_area(v) -> float:
    ax, ay, az = v[3] - v[0], v[4] - v[1], v[5] - v[2]
    bx, by, bz = v[6] - v[0], v[7] - v[1], v[8] - v[2]
    return 0.5 * math.sqrt((ay * bz - az * by) ** 2 + (az * bx - ax * bz) ** 2 + (ax * by - ay * bx) ** 2)


class MoonDiviner(Source):
    info = SourceInfo(
        id="moon_diviner",
        title="Diviner 月球南极资源产品：年最高温度、年平均温度与水冰稳定深度",
        publisher="NASA 月球勘测轨道飞行器 Diviner 月球辐射计团队（加州大学洛杉矶分校 David A. Paige），"
        "经 NASA 行星数据系统地球科学节点发布",
        homepage="https://pds-geosciences.wustl.edu/lro/urn-nasa-pds-lro_diviner_derived1/data_derived_prp/",
        license="NASA 数据，页面未写专门许可；引用 Paige et al. 2010, Science 330, 479–482",
        description="以 Diviner 观测约束的热模型，在月亮女神号激光高度计地形的 288 万个三角面上算出地下 2 厘米处的"
        "年最高温度、年平均温度，以及水冰十亿年升华不超过每平方米 1 千克的深度。范围是以南极为中心、到南纬 80° 的正方形。"
        "地图按面积加权，把三角面合成 2.5 公里的方格，再算每个六边形。",
        used_for=["透镜：年最高温度", "透镜：年平均温度", "透镜：水冰稳定区"],
    )

    def fetch(self, force=False):
        self.download(BASE + LBL, LBL, force=force)
        self.download(BASE + XML, XML, force=force)
        self.download(BASE + TAB, TAB, force=force)

    def process(self):
        bins: dict[tuple[int, int], list[float]] = {}
        rows = 0
        with open(self.raw_dir / TAB, encoding="ascii") as f:
            header = f.readline().replace(" ", "").strip().split(",")
            if header[-3:] != ["temp_avg", "temp_max", "ice_depth"] or header[9:11] != ["tri_clon", "tri_clat"]:
                raise RuntimeError(f"moon_diviner: unexpected header {header}")
            for line in f:
                p = line.split(",")
                if len(p) != 15:
                    continue
                v = [float(x) for x in p]
                rows += 1
                lon, lat, tavg, tmax, ice = v[9], v[10], v[12], v[13], v[14]
                area = _tri_area(v)
                colat = math.radians(90.0 + lat)
                rho = 2 * MOON_R_KM * math.sin(colat / 2)
                x, y = rho * math.sin(math.radians(lon)), rho * math.cos(math.radians(lon))
                b = bins.setdefault((math.floor(x / BIN_KM), math.floor(y / BIN_KM)), [0.0] * 6)
                b[0] += area
                b[1] += area * tmax
                b[2] += area * tavg
                if ice >= 0:  # stable within the modelled depth
                    b[3] += area
                    b[4] += area * ice
                if ice == 0:
                    b[5] += area
        if rows != 2_880_000:
            raise RuntimeError(f"moon_diviner: {rows} triangles, label says 2880000")
        pts = []
        for (i, j), b in bins.items():
            x, y = (i + 0.5) * BIN_KM, (j + 0.5) * BIN_KM
            colat = 2 * math.asin(min(1.0, math.hypot(x, y) / (2 * MOON_R_KM)))
            lat, lon = math.degrees(colat) - 90.0, math.degrees(math.atan2(x, y))
            pts.append([round(lat, 4), round(lon, 4), round(b[0], 4), round(b[1] / b[0], 2), round(b[2] / b[0], 2),
                        round(b[3], 4), round(b[4] / b[3], 3) if b[3] else None, round(b[5], 4)])
        return {
            "vintage": "Diviner PRP V2.0（2018-02-21）",
            "_files": [TAB, LBL, XML],
            "bin_km": BIN_KM,
            "max_stable_depth_m": MAX_STABLE_DEPTH_M,
            "triangles": rows,
            "total_km2": round(sum(p[2] for p in pts), 1),
            # [lat, lon, area km², mean annual max T (K), mean annual avg T (K), area with ice stable within
            #  2.87 m (km²), mean stable depth there (m), area with ice stable at the surface (km²)]
            "pts": pts,
        }
