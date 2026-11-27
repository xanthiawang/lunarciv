import array
import math

from ..core.moon import MOON_R_KM, read_label
from ..core.source import Source, SourceInfo

# LOLA permanently shadowed regions, 2016 release: south polar stereographic, 240 m/pixel, 6420 × 6420, int16 with
# two values (+20000 = permanently shadowed, −20000 = not). Full coverage south of 65°S, partial to about 55°S.
# The label says CENTER_LONGITUDE = 180, but the mapping that puts known PSR craters (Shoemaker, Faustini, Haworth,
# Cabeus, Shackleton) on their IAU positions is the 0°-centred one: sample = c + x/240, line = c − y/240 with
# x = ρ sin(lon), y = ρ cos(lon), ρ = 2R tan(colat/2) (checked during research, 2026-11-27).
BASE = "https://pds-geosciences.wustl.edu/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/extras/illumination/release_2016/img/"
IMG, LBL = "lpsr_65s_240m_201608.img", "lpsr_65s_240m_201608.lbl"
BLOCK = 10  # aggregate 10 × 10 pixels (2.4 km) into one point with its true shadowed area
FULL_SOUTH_OF = -65.0


class MoonPsr(Source):
    info = SourceInfo(
        id="moon_psr",
        title="LOLA 月球南极永久阴影区栅格（2016 年版，240 米）",
        publisher="NASA 月球勘测轨道飞行器 LOLA 团队，经 NASA 行星数据系统地球科学节点发布；方法见 Mazarico 等 2011",
        homepage="https://pds-geosciences.wustl.edu/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/extras/illumination/release_2016/",
        license="NASA 数据，页面未写专门许可；引用 Mazarico et al. 2011, Icarus 211, 1066–1081",
        description="由 LOLA 地形模拟多年太阳位置得到的永久阴影区，每像元 240 米。南纬 65° 以南完整覆盖。"
        "地图把每 10×10 个像元合成一个点并按投影面积改正，再算每个六边形里永久阴影的面积。",
        used_for=["月面地形：永久阴影区", "透镜：永久阴影", "资源：永久阴影区"],
    )

    def fetch(self, force=False):
        self.download(BASE + LBL, LBL, force=force)
        self.download(BASE + IMG, IMG, force=force, expect_binary=True)

    def process(self):
        L = read_label((self.raw_dir / LBL).read_text(errors="replace"))
        n = int(L["LINES"])
        if int(L["LINE_SAMPLES"]) != n or L["SAMPLE_TYPE"] != "LSB_INTEGER" or L["SAMPLE_BITS"] != "16":
            raise RuntimeError("moon_psr: unexpected label")
        px_km = float(L["MAP_SCALE"].split()[0]) / 1000.0  # 0.24
        a = array.array("h")
        a.frombytes((self.raw_dir / IMG).read_bytes())
        if len(a) != n * n:
            raise RuntimeError(f"moon_psr: {len(a)} samples, label says {n * n}")
        if array.array("h", [1]).tobytes() != b"\x01\x00":
            a.byteswap()
        c = (n - 1) / 2
        nb = n // BLOCK
        counts: dict[int, int] = {}
        for line in range(n):
            row = a[line * n:(line + 1) * n]
            if 20000 not in row:
                continue
            bl = line // BLOCK
            for s, v in enumerate(row):
                if v == 20000:
                    k = bl * nb + s // BLOCK
                    counts[k] = counts.get(k, 0) + 1
        pts = []
        total = 0.0
        for k, cnt in counts.items():
            bl, bs = divmod(k, nb)
            x = ((bs + 0.5) * BLOCK - 0.5 - c) * px_km
            y = (c - ((bl + 0.5) * BLOCK - 0.5)) * px_km
            rho = math.hypot(x, y)
            colat = 2 * math.atan(rho / (2 * MOON_R_KM))
            lat = math.degrees(colat) - 90.0
            lon = math.degrees(math.atan2(x, y))
            # true area of a stereographic pixel = map area × cos⁴(colat/2)
            area = cnt * px_km * px_km * math.cos(colat / 2) ** 4
            total += area
            pts.append([round(lat, 4), round(lon, 4), round(area, 4)])
        return {
            "vintage": "LOLA PSR 2016-08，240 m",
            "_files": [IMG, LBL],
            "full_south_of": FULL_SOUTH_OF,
            "total_km2": round(total, 1),
            "pts": pts,
        }
