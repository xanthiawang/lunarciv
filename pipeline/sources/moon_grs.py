from ..core.source import Source, SourceInfo

# Lunar Prospector gamma-ray spectrometer elemental abundances (Prettyman et al. 2006), PDS4 bundle
# lp-l-grs-5-elem-abundance-v1, 2° equal-area pixels from the high-altitude mapping phase. Columns used: pixel
# bounds, weight fractions of FeO, TiO2, MgO, Al2O3, SiO2, CaO (g/g) and K, Th (ppm). process() keeps pixels reaching
# south of KEEP_SOUTH_OF, and the median 1-sigma of each quantity over those pixels: the square root of the diagonal of
# the error matrix (columns 16-60, upper triangle; element order MgO, Al2O3, SiO2, CaO, TiO2, FeO, K, Th, U).
BASE = "https://pds-geosciences.wustl.edu/lunar/lp-l-grs-5-elem-abundance-v1/lp_9001/data/"
TAB, LBL = "lpgrs_high1_elem_abundance_2deg.tab", "lpgrs_high1_elem_abundance_2deg.lbl"
KEEP_SOUTH_OF = -38.0
# error-matrix diagonal E[i,i] column: 16 + 9i - i(i-1)/2
SIGMA_COL = {"mgo": 16, "al2o3": 25, "sio2": 33, "cao": 40, "tio2": 46, "feo": 51, "k": 55, "th": 58}


class MoonGrs(Source):
    info = SourceInfo(
        id="moon_grs",
        title="月球勘探者号伽马射线谱仪元素丰度（2° 等面积像元）",
        publisher="NASA 月球勘探者号任务，行星科学研究所 T. H. Prettyman 等，经 NASA 行星数据系统地球科学节点发布",
        homepage="https://pds-geosciences.wustl.edu/lunar/lp-l-grs-5-elem-abundance-v1/",
        license="NASA 数据，页面未写专门许可；引用 Prettyman et al. 2006, JGR 111, E12007",
        description="伽马射线谱仪测得的月表主要氧化物和元素含量，每个像元约 2°，在南纬 40° 附近约 60 公里，比六边形粗。"
        "地图取氧化亚铁、二氧化钛的重量百分比和钾、钍的百万分比，按格内采样点所落的像元求平均。",
        used_for=["透镜：氧化亚铁、钍、钾、氧化镁、氧化铝、氧化钙、二氧化硅"],
    )

    def fetch(self, force=False):
        self.download(BASE + LBL, LBL, force=force)
        self.download(BASE + TAB, TAB, force=force)

    def process(self):
        pix = []
        sig: dict[str, list[float]] = {k: [] for k in SIGMA_COL}
        with open(self.raw_dir / TAB, encoding="ascii") as f:
            for line in f:
                p = line.split()
                if len(p) != 61:
                    continue
                lat0, lat1, lon0, lon1 = (float(x) for x in p[1:5])
                if lat0 >= KEEP_SOUTH_OF:
                    continue
                feo, tio2, k, th = float(p[12]), float(p[11]), float(p[13]), float(p[14])
                mgo, al2o3, sio2, cao = (float(x) for x in p[7:11])
                pix.append([lat0, lat1, lon0, lon1, round(feo * 100, 2), round(tio2 * 100, 3), round(k), round(th, 2),
                            round(mgo * 100, 2), round(al2o3 * 100, 2), round(sio2 * 100, 2), round(cao * 100, 2)])
                for key, col in SIGMA_COL.items():
                    sig[key].append(abs(float(p[col])) ** 0.5 * (1 if key in ("k", "th") else 100))
        if not pix:
            raise RuntimeError("moon_grs: no pixels south of the map edge")
        return {
            "vintage": "LP GRS 元素丰度 V1（2° 像元，高轨道阶段）",
            "_files": [TAB, LBL],
            # [min_lat, max_lat, min_lon, max_lon, FeO wt%, TiO2 wt%, K ppm, Th ppm, MgO wt%, Al2O3 wt%, SiO2 wt%, CaO wt%]
            "pixels": pix,
            # median 1-sigma over the kept pixels, in the same units (wt% or ppm)
            "sigma_median": {k: round(sorted(v)[len(v) // 2], 3) for k, v in sig.items()},
        }
