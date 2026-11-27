import json
import re
from collections import Counter

from ..core.paths import INTERIM
from ..core.source import Source, SourceInfo
from ._xls import xls_rows

# 教育部《全国高等学校名单》2026 年版（截至 2026-06-17），普通高等学校表。Each school lists its 所在地 as a
# prefecture-level name; process() maps that to the banner adcodes of cn_boundaries (read from its interim, like
# cn_stats_city does). Every mainland banner gets a count, 0 included (a real zero: no 普通高校 is located there);
# 香港、澳门 and Taiwan are not in this list and stay out (null downstream). Schools located in a 省直辖县级单位
# (石河子、仙桃、济源 …) belong to no banner and are listed as `dropped`.
PAGE = "http://www.moe.gov.cn/jyb_xxgk/s5743/s5744/202606/t20260618_1441074.html"
XLS_URL = "http://www.moe.gov.cn/jyb_xxgk/s5743/s5744/202606/W020260618416094865984.xls"
FILE = "putong_2026.xls"
BANNER_KINDS = {"city", "autonomous_prefecture", "prefecture", "league", "municipality"}
SUFFIX = re.compile(r"(市|地区|盟|州|自治州)$")


class CnUniversities(Source):
    info = SourceInfo(
        id="cn_universities",
        title="全国高等学校名单（2026 年）：普通高等学校",
        publisher="中华人民共和国教育部",
        homepage=PAGE,
        license="教育部网站声明：不得商业性原版原式转载，不得歪曲篡改；本图只用学校所在地计数",
        description="截至 2026 年 6 月 17 日全国 2,952 所普通高等学校的名称、主管部门、所在地和办学层次。"
        "按所在地数出每个地级单位的普通高校数，用作“科研”产出；不含港澳台地区高校。",
        used_for=["城市产出：科研（普通高校数）"],
    )

    def fetch(self, force=False):
        self.download(XLS_URL, FILE, force=force, expect_binary=True)

    def process(self):
        pref = json.loads((INTERIM / "cn_boundaries.json").read_text())["data"]
        units = [p for p in pref["prefectures"] if p["province"] not in ("71", "81", "82")]
        by_prov: dict[str, dict[str, str]] = {}
        county_city: dict[str, dict[str, str]] = {}
        for p in units:
            names = {p["name"], p["short"], SUFFIX.sub("", p["name"])}
            target = by_prov if p["kind"] in BANNER_KINDS else county_city
            for n in names:
                target.setdefault(p["province"], {})[n] = p["adcode"]
        county_pref: dict[str, dict[str, str]] = {}
        for c in pref["counties"]:
            county_pref.setdefault(c["province"], {})[c["name"]] = c["prefecture"]
        prov_code = {p["name"]: p["code"] for p in pref["provinces"]}
        prov_code.update({p["short"]: p["code"] for p in pref["provinces"]})

        counts = Counter({p["adcode"]: 0 for p in units if p["kind"] in BANNER_KINDS})
        levels: dict[str, Counter] = {}
        dropped, unmatched, prov, total = [], [], None, 0
        by_province = Counter()
        for r in xls_rows((self.raw_dir / FILE).read_bytes()):
            head = str(r[0] or "")
            m = re.match(r"^(\S+?)（\d+所）$", head)
            if m:
                prov = prov_code.get(m.group(1)) or prov_code.get(SUFFIX.sub("", m.group(1)))
                continue
            if not isinstance(r[0], (int, float)) or len(r) < 6 or not r[1]:
                continue
            total += 1
            loc, level = str(r[4] or "").strip(), str(r[5] or "").strip()
            stem = SUFFIX.sub("", loc)
            code = by_prov.get(prov, {}).get(loc) or by_prov.get(prov, {}).get(stem)
            if code is None and prov in county_pref:
                code = county_pref[prov].get(loc)  # a county-level city such as 昆山市 → its prefecture
                if code and code not in counts:
                    code = None
            cc = county_city.get(prov, {}).get(loc) or county_city.get(prov, {}).get(stem)
            if code is None and cc:
                dropped.append({"school": r[1], "loc": loc, "adcode": cc})
                by_province[cc[:2]] += 1
                continue
            if code is None:
                # A school listed under one province but located in another (河北工业大学 in 天津, 西藏民族大学 in
                # 咸阳): take the banner whose name matches in any province, if exactly one does.
                hits = {m[n] for m in by_prov.values() for n in (loc, stem) if n in m}
                code = hits.pop() if len(hits) == 1 else None
            if code is None:
                unmatched.append({"school": r[1], "loc": loc, "province": prov})
                continue
            counts[code] += 1
            by_province[code[:2]] += 1
            levels.setdefault(code, Counter())[level] += 1
        return {
            "vintage": "全国高等学校名单（截至 2026 年 6 月 17 日）",
            "_files": [FILE],
            "total_schools": total,
            "counts": dict(counts),
            "by_level": {k: dict(v) for k, v in levels.items()},
            "province_counts": dict(by_province),  # banners + 省直辖县级单位, by 2-digit province code
            "nation_total": total,  # every 普通高校 in the list (the list's own total), 港澳台 excluded
            "dropped": dropped,
            "unmatched": unmatched,
        }
