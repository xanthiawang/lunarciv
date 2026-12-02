import math
import re
import xml.etree.ElementTree as ET

from ..core.source import Source, SourceInfo

# LROC NAC digital terrain models (PDS4 bundle lro-l-lroc-5-rdr, collection LROLRC_2001, folder DATA/SDP/NAC_DTM):
# stereo terrain from pairs of Narrow Angle Camera images, 2 to 5 m between height posts, tied to LOLA. Each site folder
# has the DTM (32-bit float heights in metres above the 1737.4 km sphere), orthophotos on the same grid as the DTM and
# at full resolution, and a README with the LOLA tie error.
# Kept here: every DTM in the southern hemisphere that covers a place the map marks (a lander, an impact point, an
# Artemis III candidate region, Shackleton crater). For each: the DTM and the one orthophoto that is on the DTM's grid
# (byte size half the DTM's). The file names were read from the bucket listing on 2026-12-02; no discovery request is
# made at fetch time.
# Left out: the folder RANGER is Ranger 6 at 9.4° N, outside the map; the big APOLLO16 mosaic (750 MB DTM) because
# APOLLO16_2 covers the landing site on its own.
BASE = ("https://pds.mcp.nasa.gov/data/store/img/lunar_reconnaissance_orbiter/pds4/lroc/lro-l-lroc-5-rdr/"
        "LROLRC_2001/DATA/SDP/NAC_DTM/")
BROWSE = "https://data.lroc.im-ldi.com/lroc/view_rdr/"

# folder, DTM suffix, orthophoto suffix, map things it belongs to (lander ids of moon_sites, "artemis:<name>",
# "crater:<IAU name>")
SITES = [
    ("CHANGE4", "E458S1775", "M1303619844_5M", ["ce4"]),
    ("CHANGE6", "E421S2060", "M1487691414_4M", ["ce6"]),
    ("VIKRAMSITE1", "E693S0323", "M1442997156_3M", ["ch3"]),
    ("APOLLO12", "E030S3365", "M120005333_2M", ["a12", "s3"]),
    ("APOLLO14", "E034S3425", "M150633128_2M", ["a14"]),
    ("APOLLO16_1", "E092S0153", "M119747321_2M", ["a16"]),
    ("APOLLO16_2", "E091S0155", "M152770233_2M", ["a16"]),
    ("APOLLO16_3", "E091S0152", "M135087320_2M", ["a16"]),
    ("APOLLO16_4", "E091S0156", "M137441791_2M", ["a16"]),
    ("APOLLO16_5", "E091S0159", "M159840546_2M", ["a16"]),
    ("APOLLO16_6", "E091S0158", "M165741245_2M", ["a16"]),
    ("SURVEYOR7", "E413S3485", "M155307738_2M", ["s7"]),
    ("LUNA16", "E005S0563", "M159582808_2M", ["l16"]),
    ("RANGER9", "E126S3576", "M129302602_2M", ["r9"]),
    ("A12LMAS", "E039S3387", "M1243793524_5M", ["a12lm"]),
    ("A13SIVB", "E025S3321", "M160132488_2M", ["a13s4b"]),
    ("A15SIVB", "E009S3481", "M1114241640_5M", ["a15s4b"]),
    ("A17SIVB", "E042S3476", "M144701329_2M", ["a17s4b"]),
    ("MALAPERT01", "P853S3542", "M139939938LE_4M", ["artemis:Malapert Massif"]),
    ("MALAPERT02", "P854S3591", "M139906018_4M", ["artemis:Malapert Massif"]),
    ("MALAPERT03", "P863S3589", "M141080135_4M", ["artemis:Malapert Massif"]),
    ("MALAPERTA01", "P803S0015", "M1435274280_3M", ["im1"]),
    ("NOBILE01", "P848S0301", "M1098725033_3M", ["artemis:Nobile Rim 1", "artemis:Nobile Rim 2"]),
    ("NOBILE02", "P849S0360", "M1101061472_4M", ["artemis:Nobile Rim 1", "artemis:Nobile Rim 2"]),
    ("NOBILE03", "P847S0291", "M1101075756_4M", ["artemis:Nobile Rim 1", "artemis:Nobile Rim 2"]),
    ("NOBILE04", "P845S0327", "M1491653484_3M", ["artemis:Nobile Rim 1", "artemis:Nobile Rim 2"]),
    ("SHACKRDGE02", "P895S2245", "M139797542_350CM", ["crater:Shackleton"]),
]

NS = {"p": "http://pds.nasa.gov/pds4/pds/v1", "cart": "http://pds.nasa.gov/pds4/cart/v1"}
R_M = 1737400.0


def _name(site: str, part: str) -> str:
    return f"NAC_DTM_{site}_{part}"


def _label(path) -> dict:
    """Array layout and map projection of one PDS4 label."""
    root = ET.parse(path).getroot()
    arr = root.find(".//p:File_Area_Observational/p:Array_2D_Image", NS)
    axes = {a.findtext("p:axis_name", namespaces=NS): int(a.findtext("p:elements", namespaces=NS))
            for a in arr.findall("p:Axis_Array", NS)}
    el = arr.find("p:Element_Array", NS)
    spec = arr.find("p:Special_Constants", NS)
    f = lambda tag: float(root.findtext(f".//cart:{tag}", namespaces=NS))
    proj = root.findtext(".//cart:map_projection_name", namespaces=NS)
    out = {
        "lines": axes["Line"], "samples": axes["Sample"],
        "offset": int(arr.findtext("p:offset", namespaces=NS)),
        "type": el.findtext("p:data_type", namespaces=NS),
        "missing": spec.findtext("p:missing_constant", namespaces=NS) if spec is not None else None,
        "scale_m": f("pixel_scale_x"),
        "ulx": f("upperleft_corner_x"), "uly": f("upperleft_corner_y"),
        "bounds": [f("west_bounding_coordinate"), f("east_bounding_coordinate"),
                   f("south_bounding_coordinate"), f("north_bounding_coordinate")],
        "radius_m": f("a_axis_radius") * 1000.0,
    }
    if proj == "Polar Stereographic":
        out["proj"] = "polar_stereographic"
        out["lat0"] = f("latitude_of_projection_origin")
        out["lon0"] = f("longitude_of_central_meridian")
    elif proj == "Equirectangular":
        out["proj"] = "equirectangular"
        out["lon0"] = f("longitude_of_central_meridian")
        out["lat_ts"] = f("standard_parallel_1")
    else:
        raise RuntimeError(f"moon_nac: unknown projection {proj!r} in {path}")
    return out


def _k0(lat0: float) -> float:
    """Scale at the pole of a south-polar stereographic map whose scale is true at lat0 (ISIS writes the latitude of
    true scale as latitude_of_projection_origin; −90 means true at the pole). Sphere: k = 2·k0 / (1 − sin φ)."""
    if lat0 > -1e-9:
        raise RuntimeError(f"moon_nac: north-polar stereographic (origin {lat0}) not handled")
    return (1.0 - math.sin(math.radians(lat0))) / 2.0


def _inverse(L: dict, x: float, y: float) -> tuple[float, float]:
    """Map metres → (lat, lon east 0..360) on the label's sphere."""
    R = L["radius_m"]
    if L["proj"] == "polar_stereographic":
        rho = math.hypot(x, y)
        lat = -90.0 + 2 * math.degrees(math.atan(rho / (2 * R * _k0(L["lat0"]))))
        lon = L["lon0"] + math.degrees(math.atan2(x, y))
    else:
        lat = math.degrees(y / R)
        lon = L["lon0"] + math.degrees(x / (R * math.cos(math.radians(L["lat_ts"]))))
    return lat, lon % 360.0


def _in_bounds(L: dict, lat: float, lon: float, slack: float = 0.02) -> bool:
    """Inside the label's bounding box. Labels write a box across 0° either as west 359 … east 1 or west −1 … east 1."""
    w, e, s, n = L["bounds"]
    span = (e - w) % 360.0
    in_lon = (lon - (w - slack)) % 360.0 <= span + 2 * slack
    return s - slack <= lat <= n + slack and in_lon


def _x_sign(L: dict) -> int:
    """Some LROC labels give upperleft_corner_x with the opposite sign to the projection formulas. Pick the sign for
    which the image centre falls inside the label's bounding box and every corner's latitude within 0.01° of it;
    fail if neither or both signs do. The latitude test also checks the projection formulas (the scale factor of a
    polar map true at another latitude) against the label. Corner longitudes are not tested: in a polar map a
    corner can lie outside the data footprint the bounding box describes."""
    ok = []
    W, H = L["samples"] * L["scale_m"], L["lines"] * L["scale_m"]
    for sign in (1, -1):
        x0, y0 = sign * L["ulx"], L["uly"]
        corners = [(x0, y0), (x0 + W, y0), (x0, y0 - H), (x0 + W, y0 - H)]
        w, e, so, n = L["bounds"]
        lat_ok = all(so - 0.01 <= _inverse(L, x, y)[0] <= n + 0.01 for x, y in corners)
        if lat_ok and _in_bounds(L, *_inverse(L, x0 + W / 2, y0 - H / 2), slack=0.0):
            ok.append(sign)
    if len(ok) != 1:
        got = {sg: [tuple(round(v, 4) for v in _inverse(L, sg * L["ulx"] + dx, L["uly"] - dy))
                    for dx, dy in ((0, 0), (W, H))] for sg in (1, -1)}
        raise RuntimeError(f"moon_nac: cannot place the image ({ok}); bounds {L['bounds']}, corners {got}")
    return ok[0]


def _readme(text: str) -> dict:
    title = re.search(r"PROJECT NAME\s*\n\s*(.+)", text)
    rms = re.search(r"RMS error of ([\d.]+) m to ([\d.]+) different LOLA", text)
    post = re.search(r"Post spacing in DTM is ([\d.]+) m", text)
    start = re.search(r"DTM start time: (\d{4}-\d\d-\d\d)", text)
    return {
        "title": title.group(1).strip() if title else None,
        "lola_rms_m": float(rms.group(1)) if rms else None,
        "lola_tracks": int(float(rms.group(2))) if rms else None,
        "post_m": float(post.group(1)) if post else None,
        "image_date": start.group(1) if start else None,
    }


class MoonNac(Source):
    info = SourceInfo(
        id="moon_nac",
        title="LROC 窄角相机立体地形模型与正射影像",
        publisher="NASA 月球勘测轨道飞行器 LROC 团队（亚利桑那州立大学），经 NASA 行星数据系统影像节点发布",
        homepage=BASE,
        license="NASA 数据，可自由使用；引用 Henriksen et al. 2017, Icarus 283, 122–137",
        description="LROC 窄角相机在两条轨道上对同一地点拍的立体像对，算出 2 到 5 米一个高程点的地形模型，"
        "并用 LOLA 激光测高校正。每个地点另有同一网格上的正射影像。地图收录南半球里覆盖着陆点、撞击点、"
        "阿耳忒弥斯三号候选区和沙克尔顿撞击坑的 27 个地形模型，点开相应地点可看近景。",
        used_for=["近景：着陆点和候选区的地形与照片"],
    )

    def fetch(self, force=False):
        for site, dtm, ortho, _ in SITES:
            for part in (dtm, ortho):
                self.download(BASE + f"{site}/{_name(site, part)}.xml", f"{site}/{_name(site, part)}.xml", force=force)
            self.download(BASE + f"{site}/{_name(site, 'README')}.TXT", f"{site}/{_name(site, 'README')}.TXT",
                          force=force)
        for site, dtm, ortho, _ in SITES:
            for part in (dtm, ortho):
                self.download(BASE + f"{site}/{_name(site, part)}.IMG", f"{site}/{_name(site, part)}.IMG",
                              force=force, expect_binary=True)

    def process(self):
        sites, files = [], []
        for site, dtm, ortho, tags in SITES:
            d = _label(self.raw_dir / site / f"{_name(site, dtm)}.xml")
            o = _label(self.raw_dir / site / f"{_name(site, ortho)}.xml")
            if (d["lines"], d["samples"], d["scale_m"]) != (o["lines"], o["samples"], o["scale_m"]):
                raise RuntimeError(f"moon_nac: {site} orthophoto grid differs from the DTM grid")
            if d["type"] != "IEEE754LSBSingle" or o["type"] not in ("UnsignedLSB2", "SignedLSB2"):
                raise RuntimeError(f"moon_nac: {site} unexpected types {d['type']} {o['type']}")
            for part, L in ((dtm, d), (ortho, o)):
                img = self.raw_dir / site / f"{_name(site, part)}.IMG"
                want = L["offset"] + L["lines"] * L["samples"] * (4 if part == dtm else 2)
                if img.stat().st_size < want:
                    raise RuntimeError(f"moon_nac: {img.name} is {img.stat().st_size} bytes, label needs {want}")
            sign = _x_sign(d)
            rd = _readme((self.raw_dir / site / f"{_name(site, 'README')}.TXT").read_text(errors="replace"))
            sites.append({
                "id": site, "tags": tags, "dtm": f"{_name(site, dtm)}.IMG", "ortho": f"{_name(site, ortho)}.IMG",
                "ortho_image": ortho.split("_")[0], **rd,
                "lines": d["lines"], "samples": d["samples"], "scale_m": d["scale_m"],
                "dtm_offset": d["offset"], "ortho_offset": o["offset"],
                "ortho_code": "H" if o["type"] == "UnsignedLSB2" else "h",
                "proj": d["proj"], "radius_m": d["radius_m"], "lon0": d["lon0"],
                "lat0": d.get("lat0"), "lat_ts": d.get("lat_ts"),
                "ulx": sign * d["ulx"], "uly": d["uly"], "bounds": d["bounds"],
                "url": f"{BASE}{site}/",
            })
            files += [f"{site}/{_name(site, p)}" + s for p in (dtm, ortho) for s in (".IMG", ".xml")]
            files.append(f"{site}/{_name(site, 'README')}.TXT")
        return {"sites": sites, "_files": files}
