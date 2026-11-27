import csv

from ..core.source import Source, SourceInfo

# USGS ComCat via its FDSN event service: every M ≥ 5.0 earthquake from 1976-01-01 to 2026-01-01 (50 full years) in a
# window that covers the main-map rectangle (the same lon/lat window as etopo.py). The service returns at most
# 20,000 events per request; this window has about 12,400, so one request is enough (process() fails loudly if the
# cap is ever hit).
START, END, MIN_MAG = "1976-01-01", "2026-01-01", 5.0
LAT, LON = (12, 57), (63, 145)
LIMIT = 20000
URL = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&orderby=time-asc"
    f"&starttime={START}&endtime={END}&minmagnitude={MIN_MAG}"
    f"&minlatitude={LAT[0]}&maxlatitude={LAT[1]}&minlongitude={LON[0]}&maxlongitude={LON[1]}&limit={LIMIT}"
)
FILE = f"quakes_m{MIN_MAG}_{START}_{END}_lat{LAT[0]}_{LAT[1]}_lon{LON[0]}_{LON[1]}.csv"


class UsgsQuakes(Source):
    info = SourceInfo(
        id="usgs_quakes",
        title="美国地质调查局全球地震目录（ComCat）",
        publisher="美国地质调查局地震灾害项目（USGS Earthquake Hazards Program）",
        homepage="https://earthquake.usgs.gov/fdsnws/event/1/",
        license="公有领域（美国政府作品）",
        description=f"{START[:4]} 年至 {int(END[:4]) - 1} 年震级 5.0 及以上地震的震中、时间、震级和深度，"
        "按地图范围的经纬度窗口一次查询。用于“地震”透镜：数每个六边形中心 100 公里内的震中。",
        used_for=["透镜：地震"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        lat, lon, mag, year = [], [], [], []
        with open(self.raw_dir / FILE, newline="") as f:
            for row in csv.DictReader(f):
                if row.get("type", "earthquake") != "earthquake" or not row["mag"]:
                    continue
                lat.append(round(float(row["latitude"]), 4))
                lon.append(round(float(row["longitude"]), 4))
                mag.append(round(float(row["mag"]), 1))
                year.append(int(row["time"][:4]))
        if len(lat) >= LIMIT:
            raise RuntimeError(f"usgs_quakes: {len(lat)} events hit the {LIMIT}-event cap; split the request by time")
        return {
            "vintage": f"USGS ComCat，M≥{MIN_MAG}，{START[:4]}–{int(END[:4]) - 1}",
            "_files": [FILE],
            "start": START,
            "end": END,
            "min_mag": MIN_MAG,
            "lat": lat,
            "lon": lon,
            "mag": mag,
            "year": year,
        }
