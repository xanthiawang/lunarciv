import struct
import zipfile

from ..core.source import Source, SourceInfo

# IAU Gazetteer of Planetary Nomenclature, Moon, feature centre points (regenerated nightly by USGS). The zip holds a
# shapefile; its .dbf has every attribute, read here with struct. Keeps features south of KEEP_SOUTH_OF.
URL = "https://asc-planetarynames-data.s3.us-west-2.amazonaws.com/MOON_nomenclature_center_pts.zip"
FILE = "MOON_nomenclature_center_pts.zip"
KEEP_SOUTH_OF = -40.0


def read_dbf(b: bytes) -> list[dict]:
    nrec, hlen, rlen = struct.unpack("<IHH", b[4:12])
    fields, pos = [], 32
    while b[pos] != 0x0D:
        name = b[pos:pos + 11].split(b"\0")[0].decode("ascii")
        ftype, flen = chr(b[pos + 11]), b[pos + 16]
        fields.append((name, ftype, flen))
        pos += 32
    out = []
    for r in range(nrec):
        off = hlen + r * rlen
        if b[off:off + 1] == b"*":
            continue
        p, rec = off + 1, {}
        for name, ftype, flen in fields:
            raw = b[p:p + flen].decode("utf-8", errors="replace").strip()
            p += flen
            if ftype in "NF":
                rec[name] = float(raw) if raw not in ("", "*" * len(raw)) else None
            else:
                rec[name] = raw
        out.append(rec)
    return out


class MoonNames(Source):
    info = SourceInfo(
        id="moon_names",
        title="国际天文学联合会行星命名公报：月球地名中心点",
        publisher="国际天文学联合会行星系统命名工作组；美国地质调查局天体地质科学中心维护",
        homepage="https://planetarynames.wr.usgs.gov/",
        license="公有领域（元数据 useconst 字段）",
        description="IAU 批准的月球地名、类型、直径和中心经纬度，控制网为 LOLA 2011。地图取南纬 40° 以南的地名，"
        "大的撞击坑标在图上，着陆站点用它们的 IAU 名。",
        used_for=["月面地名：撞击坑和卫星坑、山、谷、着陆站", "奇观：着陆站点"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        with zipfile.ZipFile(self.raw_dir / FILE) as z:
            dbf = next(n for n in z.namelist() if n.lower().endswith(".dbf"))
            recs = read_dbf(z.read(dbf))
        keep = []
        for r in recs:
            lat, lon = r.get("center_lat"), r.get("center_lon")
            if lat is None or lon is None or lat > KEEP_SOUTH_OF:
                continue
            keep.append({
                "name": r.get("clean_name") or r.get("name"),
                "type": r.get("type"),
                "diameter_km": r.get("diameter"),
                "lat": round(lat, 4),
                "lon": round(((lon + 180) % 360) - 180, 4),
                "origin": r.get("origin"),
                "approval": r.get("approval"),
            })
        return {"vintage": f"IAU/USGS 月球地名，共 {len(recs)} 条", "_files": [FILE], "total": len(recs), "features": keep}
