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
        description="四个中国航天发射场的经纬度，南纬 40° 以南的已着陆探测器和撞击点，以及 NASA 公布的九个"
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
        landers = [{"id": i, "name": n, "kind": k, "lat": la, "lon": lo, "year": y, "country": c, "iau": iau, "url": u}
                   for i, n, k, la, lo, y, c, iau, u in LANDERS]
        return {
            "vintage": "2026-11-27 核对",
            "_files": [f"{q}.json" for q in LAUNCH],
            "launch": launch,
            "landers": landers,
            "artemis": [{"name": a, "proxy": p} for a, p in ARTEMIS],
            "artemis_url": ARTEMIS_URL,
        }
