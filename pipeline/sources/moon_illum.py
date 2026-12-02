import array
import math

from ..core.moon import MOON_R_KM, read_label
from ..core.source import Source, SourceInfo

# LOLA average solar visibility, 2016 release: same south polar stereographic grid as moon_psr (6420 × 6420,
# 240 m, 0°-centred mapping, see moon_psr.py), int16, value = DN × 0.00004 = the fraction of time steps (over many
# years of simulated Sun positions) in which any part of the solar disc is above the local horizon. 0 = permanent
# shadow. Only trusted south of 65°S, where the product is complete (the same limit as moon_psr).
# The _earth file is the same computation for the Earth's disc (same grid and scaling): the fraction of time steps in
# which any part of the Earth is above the local horizon, terrain included. Both are PDS "extras", which the readme
# says are not supported by the PDS or the LOLA Science Team.
BASE = "https://pds-geosciences.wustl.edu/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/extras/illumination/release_2016/img/"
IMG, LBL = "avgvisib_65s_240m_201608.img", "avgvisib_65s_240m_201608.lbl"
EIMG, ELBL = "avgvisib_65s_240m_201608_earth.img", "avgvisib_65s_240m_201608_earth.lbl"
BLOCK = 20  # 20 × 20 pixels (4.8 km) per output point
FULL_SOUTH_OF = -65.0


class MoonIllum(Source):
    info = SourceInfo(
        id="moon_illum",
        title="LOLA 月球南极平均光照与地球可见度栅格（2016 年版，240 米）",
        publisher="NASA 月球勘测轨道飞行器 LOLA 团队，经 NASA 行星数据系统地球科学节点发布；方法见 Mazarico 等 2011",
        homepage="https://pds-geosciences.wustl.edu/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/extras/illumination/release_2016/",
        license="NASA 数据，页面未写专门许可；引用 Mazarico et al. 2011, Icarus 211, 1066–1081",
        description="由 LOLA 地形模拟多年太阳和地球的位置，算出每个 240 米像元有多大比例的时间能看到太阳圆盘或地球圆盘的"
        "任意一部分，地形遮挡已经算在内。0 表示从来看不到。地图把每 20×20 个像元合成一个点，再按面积求每个六边形的平均值，"
        "只用南纬 65° 以南的完整范围。这两张图属于 PDS 的附加产品，发布说明写明 PDS 和 LOLA 科学团队不对附加产品提供支持。",
        used_for=["透镜：平均光照", "透镜：地球可见", "沐沐提示：能不能看到地球"],
    )

    def fetch(self, force=False):
        self.download(BASE + LBL, LBL, force=force)
        self.download(BASE + IMG, IMG, force=force, expect_binary=True)
        self.download(BASE + ELBL, ELBL, force=force)
        self.download(BASE + EIMG, EIMG, force=force, expect_binary=True)

    def _read(self, img: str, lbl: str) -> tuple[array.array, int, float, float]:
        L = read_label((self.raw_dir / lbl).read_text(errors="replace"))
        n = int(L["LINES"])
        scale = float(L["SCALING_FACTOR"])
        if int(L["LINE_SAMPLES"]) != n or L["SAMPLE_TYPE"] != "LSB_INTEGER" or L["SAMPLE_BITS"] != "16" or scale != 0.00004:
            raise RuntimeError(f"moon_illum: unexpected label {lbl}")
        px_km = float(L["MAP_SCALE"].split()[0]) / 1000.0 if "MAP_SCALE" in L else 0.24
        a = array.array("h")
        a.frombytes((self.raw_dir / img).read_bytes())
        if len(a) != n * n:
            raise RuntimeError(f"moon_illum: {img} has {len(a)} samples, label says {n * n}")
        if array.array("h", [1]).tobytes() != b"\x01\x00":
            a.byteswap()
        return a, n, scale, px_km

    @staticmethod
    def _block_sums(a: array.array, n: int) -> tuple[list[int], list[int]]:
        nb = n // BLOCK
        sums = [0] * (nb * nb)
        cnts = [0] * (nb * nb)
        for line in range(nb * BLOCK):
            row = a[line * n:line * n + nb * BLOCK]
            base = (line // BLOCK) * nb
            for s in range(0, nb * BLOCK, BLOCK):
                chunk = row[s:s + BLOCK]
                sums[base + s // BLOCK] += sum(chunk)
                cnts[base + s // BLOCK] += len(chunk)
        return sums, cnts

    def process(self):
        a, n, scale, px_km = self._read(IMG, LBL)
        e, ne, escale, epx = self._read(EIMG, ELBL)
        if (ne, escale, epx) != (n, scale, px_km):
            raise RuntimeError("moon_illum: the Sun and Earth rasters are not on the same grid")
        c = (n - 1) / 2
        nb = n // BLOCK
        sums, cnts = self._block_sums(a, n)
        esums, _ = self._block_sums(e, n)
        pts = []
        for k in range(nb * nb):
            bl, bs = divmod(k, nb)
            x = ((bs + 0.5) * BLOCK - 0.5 - c) * px_km
            y = (c - ((bl + 0.5) * BLOCK - 0.5)) * px_km
            rho = math.hypot(x, y)
            colat = 2 * math.atan(rho / (2 * MOON_R_KM))
            lat = math.degrees(colat) - 90.0
            if lat > FULL_SOUTH_OF:
                continue
            lon = math.degrees(math.atan2(x, y))
            area = cnts[k] * px_km * px_km * math.cos(colat / 2) ** 4
            pts.append([round(lat, 4), round(lon, 4), round(sums[k] / cnts[k] * scale, 4), round(area, 3),
                        round(esums[k] / cnts[k] * scale, 4)])
        return {
            "vintage": "LOLA 平均光照与地球可见度 2016-08，240 m",
            "_files": [IMG, LBL, EIMG, ELBL],
            "full_south_of": FULL_SOUTH_OF,
            "block_px": BLOCK,
            "pts": pts,  # [lat, lon, mean sunlit fraction 0..1, true area km², mean Earth-visible fraction 0..1]
        }
