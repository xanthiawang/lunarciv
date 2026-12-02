import json

from ..core.source import Source, SourceInfo

# Landing sites and the four Chinese launch sites.
# * Launch sites: Wikidata P625, fetched as entity JSON (CC0).
# * Landers and impact points: coordinates copied from the cited publication or LROC page (checked 2026-11-27). They are
#   facts with a source, kept here as a table because no machine-readable list of them exists.
# * Artemis candidate regions: NASA (release 24-136, 2024-10-28) gives names only, no coordinates; each is placed at
#   the centre of the IAU feature it is named after, and says so.
LAUNCH = {
    "Q1246624": "文昌航天发射场",
    "Q692677": "酒泉卫星发射中心",
    "Q734306": "西昌卫星发射中心",
    "Q1194479": "太原卫星发射中心",
}

LANDERS = [
    # id, name, kind, lat, lon (east, −180..180), year, country, IAU station name or "", source URL
    ("ce4", "嫦娥四号着陆点", "lander", -45.4446, 177.5991, 2019, "中国", "Statio Tianhe",
     "https://doi.org/10.1038/s41467-019-12278-3"),
    ("ce6", "嫦娥六号着陆点", "lander", -41.6385, -153.9852, 2024, "中国", "Statio Tianjiang",
     "https://lroc.im-ldi.com/images/1374"),
    ("ch3", "月船三号着陆点", "lander", -69.3741, 32.32, 2023, "印度", "Statio Shiv Shakti",
     "https://lroc.im-ldi.com/images/1314"),
    ("im1", "IM-1 奥德修斯着陆点", "lander", -80.13, 1.44, 2024, "美国", "", "https://lroc.im-ldi.com/images/1360"),
    ("im2", "IM-2 雅典娜着陆点", "lander", -84.7906, 29.1957, 2025, "美国", "", "https://lroc.im-ldi.com/images/1408"),
    ("ch2", "月船二号着陆器撞击点", "impact", -70.881, 22.784, 2019, "印度", "", "https://lroc.im-ldi.com/images/1131"),
    ("luna25", "月球 25 号撞击点", "impact", -57.865, 61.36, 2023, "俄罗斯", "", "https://lroc.im-ldi.com/images/1311"),
]

# Added 2026-12-02 for the southern-hemisphere map. LRO-measured: LROC "Spacecraft Related Coordinates – 2016 Update"
# (Wagner et al. 2017, Icarus 283, 92-103; east longitude 0-360 converted to ±180) and the LROC SLIM page. The rest come
# from NSSDCA's artifact-impact list (updated 2025-08-13) and are not confirmed in LRO images: APPROX below. Left out
# because their source gives no usable position: Luna 5 (five conflicting estimates), Chandrayaan-1 MIP ("exact
# coordinates unknown") and the Chang'e-5 ascender ("most probable" site).
L938 = "https://www.lroc.im-ldi.com/images/938"
NSSDC_ART = "https://nssdc.gsfc.nasa.gov/planetary/lunar/lunar_artifact_impacts.html"
LANDERS += [
    ("a12", "阿波罗 12 号着陆点", "lander", -3.0128, -23.4219, 1969, "美国", "", L938),
    ("a14", "阿波罗 14 号着陆点", "lander", -3.64589, -17.47194, 1971, "美国", "", L938),
    ("a16", "阿波罗 16 号着陆点", "lander", -8.9734, 15.5011, 1972, "美国", "", L938),
    ("s1", "勘测者 1 号着陆点", "lander", -2.4745, -43.3398, 1966, "美国", "", L938),
    ("s3", "勘测者 3 号着陆点", "lander", -3.0162, -23.4180, 1967, "美国", "", L938),
    ("s7", "勘测者 7 号着陆点", "lander", -40.9812, -11.5127, 1968, "美国", "", L938),
    ("l16", "月球 16 号着陆点", "lander", -0.5137, 56.3638, 1970, "苏联", "", L938),
    ("slim", "SLIM 着陆点", "lander", -13.3160, 25.2510, 2024, "日本", "", "https://lroc.im-ldi.com/images/1358"),
    ("r7", "徘徊者 7 号撞击点", "impact", -10.6340, -20.6770, 1964, "美国", "", L938),
    ("r9", "徘徊者 9 号撞击点", "impact", -12.8281, -2.3884, 1965, "美国", "", L938),
    ("a13s4b", "阿波罗 13 号第三级火箭撞击点", "impact", -2.5550, -27.8875, 1970, "美国", "", L938),
    ("a14s4b", "阿波罗 14 号第三级火箭撞击点", "impact", -8.1810, -26.0305, 1971, "美国", "", L938),
    ("a15s4b", "阿波罗 15 号第三级火箭撞击点", "impact", -1.2897, -11.8245, 1971, "美国", "", L938),
    ("a17s4b", "阿波罗 17 号第三级火箭撞击点", "impact", -4.1681, -12.3307, 1972, "美国", "", L938),
    ("a12lm", "阿波罗 12 号登月舱上升级撞击点", "impact", -3.94, -21.20, 1969, "美国", "", NSSDC_ART),
    ("a14lm", "阿波罗 14 号登月舱上升级撞击点", "impact", -3.42, -19.67, 1971, "美国", "", NSSDC_ART),
    ("r4", "徘徊者 4 号撞击点", "impact", -15.5, -130.7, 1962, "美国", "", NSSDC_ART),
    ("lo5", "月球轨道器 5 号撞击点", "impact", -2.79, -83.04, 1968, "美国", "", NSSDC_ART),
    ("hiten", "飞天号撞击点", "impact", -34.0, 55.3, 1993, "日本", "", NSSDC_ART),
    ("lp", "月球勘探者号撞击点", "impact", -87.7, 42.0, 1999, "美国", "", NSSDC_ART),
    ("smart1", "智能 1 号撞击点", "impact", -34.4, -46.2, 2006, "欧洲", "", NSSDC_ART),
    ("ce1", "嫦娥一号撞击点", "impact", -1.50, 52.36, 2009, "中国", "", NSSDC_ART),
    ("kaguya", "月亮女神号撞击点", "impact", -65.5, 80.4, 2009, "日本", "", NSSDC_ART),
    ("lcross_c", "LCROSS 半人马座上面级撞击点", "impact", -84.6796, -48.7093, 2009, "美国", "", NSSDC_ART),
    ("lcross", "LCROSS 牧羊航天器撞击点", "impact", -84.719, -49.61, 2009, "美国", "", NSSDC_ART),
]
APPROX = {"a12lm", "a14lm", "r4", "lo5", "hiten", "lp", "smart1", "ce1", "kaguya", "lcross_c", "lcross"}

# NASA release 24-136 region name → IAU feature whose centre stands in for it.
ARTEMIS = [
    ("Peak near Cabeus B", "Cabeus B"),
    ("Haworth", "Haworth"),
    ("Malapert Massif", "Malapert"),
    ("Mons Mouton Plateau", "Mons Mouton"),
    ("Mons Mouton", "Mons Mouton"),
    ("Nobile Rim 1", "Nobile"),
    ("Nobile Rim 2", "Nobile"),
    ("de Gerlache Rim 2", "de Gerlache"),
    ("Slater Plain", "Slater"),
]
ARTEMIS_URL = "https://www.nasa.gov/news-release/nasa-provides-update-on-artemis-iii-moon-landing-regions/"


class MoonSites(Source):
    info = SourceInfo(
        id="moon_sites",
        title="月球着陆点与中国航天发射场",
        publisher="发射场坐标：Wikidata；着陆点：各任务论文与 LROC 图像页；阿耳忒弥斯候选区：NASA 2024 年第 24-136 号新闻稿",
        homepage="https://www.wikidata.org/",
        license="Wikidata 为 CC0；着陆点坐标是事实数据，逐条注明出处",
        description="四个中国航天发射场的经纬度，南半球的已着陆探测器和撞击点，以及 NASA 公布的九个"
        "阿耳忒弥斯候选着陆区。NASA 只公布了候选区名字，图上用同名 IAU 地貌的中心代替。",
        used_for=["火箭通道：发射场", "奇观：着陆站点"],
    )

    def fetch(self, force=False):
        for q in LAUNCH:
            self.download(f"https://www.wikidata.org/wiki/Special:EntityData/{q}.json", f"{q}.json", force=force)

    def process(self):
        launch = []
        for q, name in LAUNCH.items():
            ent = json.loads((self.raw_dir / f"{q}.json").read_text())["entities"][q]
            v = ent["claims"]["P625"][0]["mainsnak"]["datavalue"]["value"]
            launch.append({"id": q, "name": name, "lat": v["latitude"], "lon": v["longitude"],
                           "url": f"https://www.wikidata.org/wiki/{q}"})
        landers = [{"id": i, "name": n, "kind": k, "lat": la, "lon": lo, "year": y, "country": c, "iau": iau, "url": u,
                    "approx": i in APPROX}
                   for i, n, k, la, lo, y, c, iau, u in LANDERS]
        if len({l["id"] for l in landers}) != len(landers):
            raise RuntimeError("moon_sites: duplicate lander id")
        return {
            "vintage": "2026-11-27 核对，南半球部分 2026-12-02 核对",
            "_files": [f"{q}.json" for q in LAUNCH],
            "launch": launch,
            "landers": landers,
            "artemis": [{"name": a, "proxy": p} for a, p in ARTEMIS],
            "artemis_url": ARTEMIS_URL,
        }
