import json
from collections import Counter

from ..core import fetch as core_fetch
from ..core.paths import INTERIM
from ..core.source import Source, SourceInfo

# 国家文物局 全国博物馆年度报告信息系统 (nb.ncha.gov.cn): the museum list of a report year, paged JSON. The endpoint is
# the one the site's own list page calls (museum/js/museumList.js); it has no public documentation. Each record has
# nb_SS_CODE, the 6-digit prefecture code (municipalities as 110100 → 110000), and nb_NDGZZS, the year's visitors.
YEAR = 2025
PAGE_SIZE = 1000
PAGES = 8  # 7,188 museums in 2025; process() fails loudly if the last page is full
URL = ("http://nb.ncha.gov.cn/je/api/loadDataNBLNList?current={p}&size={size}&NB_ND={year}"
       "&NB_BWGXZ_NAME=&NB_ZLDJ_NAME=&NB_MFKF=&NB_S_NAME=&NB_SS_NAME=&NB_BWGMC=")
MUNI = {"11", "12", "31", "50"}
BANNER_KINDS = {"city", "autonomous_prefecture", "prefecture", "league", "municipality"}


class CnMuseums(Source):
    info = SourceInfo(
        id="cn_museums",
        title=f"全国博物馆年度报告信息系统：{YEAR} 年度备案博物馆",
        publisher="国家文物局",
        homepage="http://nb.ncha.gov.cn/",
        license="网站未见许可声明；本图只用博物馆所在地级单位和年度观众人次计数",
        description=f"{YEAR} 年度全国备案博物馆名单，每家带所在地级单位代码和年度观众人次。按地级单位数出备案博物馆数，"
        "用作“文化”产出；不含港澳台地区。",
        used_for=["城市产出：文化（备案博物馆数）"],
    )

    def fetch(self, force=False):
        for p in range(1, PAGES + 1):
            # ~2 minutes a page: the server builds each 10 MB page slowly, so the timeout is long.
            core_fetch.download(self.id, URL.format(p=p, size=PAGE_SIZE, year=YEAR), f"nb_{YEAR}_p{p}.json",
                                force=force, timeout=900)

    def process(self):
        pref = json.loads((INTERIM / "cn_boundaries.json").read_text())["data"]["prefectures"]
        banner = {p["adcode"] for p in pref if p["kind"] in BANNER_KINDS and p["province"] not in ("71", "81", "82")}
        recs = []
        for p in range(1, PAGES + 1):
            d = json.loads((self.raw_dir / f"nb_{YEAR}_p{p}.json").read_text())
            if d.get("code") not in (1000, "1000"):
                raise RuntimeError(f"cn_museums page {p}: code {d.get('code')}")
            rows = d["rows"]["records"]
            total = d.get("totalCount")
            recs.extend(rows)
            if p == PAGES and len(rows) == PAGE_SIZE:
                raise RuntimeError("cn_museums: last page is full; raise PAGES")
        ids = {r.get("id") or r.get("nb_ID") or json.dumps(r, sort_keys=True) for r in recs}
        if len(recs) != total:
            raise RuntimeError(f"cn_museums: {len(recs)} records, the server says {total}")
        counts = Counter({c: 0 for c in banner})
        visitors = Counter({c: 0 for c in banner})
        dropped = Counter()
        by_province = Counter()
        for r in recs:
            code = str(r.get("nb_SS_CODE") or "")
            if code[:2] in MUNI:
                code = code[:2] + "0000"
            if code[:2].isdigit() and code[:2] != "90":
                by_province[code[:2]] += 1  # 兵团 (9010xx) has no province of its own
            if code not in banner:
                dropped[code or "none"] += 1
                continue
            counts[code] += 1
            v = r.get("nb_NDGZZS")
            if isinstance(v, (int, float)):
                visitors[code] += v
        return {
            "vintage": f"全国博物馆年度报告信息系统 {YEAR} 年度",
            "_files": [f"nb_{YEAR}_p{p}.json" for p in range(1, PAGES + 1)],
            "year": YEAR,
            "total": len(recs),
            "distinct": len(ids),
            "counts": dict(counts),
            "visitors": {k: int(v) for k, v in visitors.items()},
            "dropped": dict(dropped),
            "province_counts": dict(by_province),
            "nation_total": len(recs),
        }
