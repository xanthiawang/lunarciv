// lunar branch: what 沐沐 says when you build on a hex. Design doc v7: Moon knowledge is not a rule; 沐沐 mentions it
// while you build. Every sentence here is computed from the map's own data (moon/lenses.json, world.json, wonders.json, nac.json,
// culture.json)
// or is a plain physical fact, so nothing is made up for the cell. Unit types are the USGS unit names put into Chinese
// by keyword (UNIT_ZH); an unknown name is shown as published.

const fmt = (v) => Math.round(v).toLocaleString("zh-CN");
const RAD = Math.PI / 180;
// First match wins: more specific keywords first.
const UNIT_ZH = [
  ["Secondary", "次级撞击坑"], ["Catena", "坑链"], ["Fracture Floor", "底部破裂的撞击坑"], ["Hevelius", "东海盆地的溅射物"],
  ["Janssen", "酒海盆地时期的詹森建造"], ["Dark Mantle", "暗色覆盖物，多为火山碎屑"], ["Dome", "月海穹窿"],
  ["Mare", "月海玄武岩"], ["Massif", "盆地边缘的山块"], ["Lineated", "盆地的线状地形"], ["Basin", "盆地物质"],
  ["Grooved", "沟槽地形"], ["Terra-Mantling", "高地覆盖物和平原"], ["Plains", "平原"], ["Terra", "高地"], ["Crater", "撞击坑物质"],
];
const unitZh = (name) => (UNIT_ZH.find(([k]) => name.includes(k)) || [null, name])[1];
const median = (vals) => { const v = vals.filter((x) => x != null).sort((a, b) => a - b); return v.length ? v[v.length >> 1] : null; };

export function createHints(app) {
  const w = app.w, raw = w.raw, grid = w.grid;
  const lens = (id) => (app.data.lenses?.lenses || []).find((l) => l.id === id) || null;
  const elev = lens("elevation"), psr = lens("psr");
  const geo = lens("geology"), feo = lens("feo"), thor = lens("thorium"), grav = lens("gravity");
  const sun = lens("sunlight"), temp = lens("temperature"), ice = lens("ice"), earthL = lens("earth");
  const feoMed = feo ? median(feo.values) : null;
  const inside = raw.owner.map((o, i) => (o >= 0 ? i : -1)).filter((i) => i >= 0);
  const meanElev = inside.reduce((a, i) => a + raw.elev[i], 0) / inside.length;
  const craters = (raw.labels || []).filter((l) => l.kind === "crater");
  let landers = [];
  app.loadData("wonders").then((d) => { landers = (d?.wonders || []).filter((x) => x.rule === "lander"); }, () => {});
  let culture = []; // art and mementos on the surface (moon/culture.json); only the ones already there are mentioned
  app.loadData("culture").then((d) => { culture = (d?.items || []).filter((i) => i.status === "landed"); }, () => {});
  // LROC NAC stereo terrain models (moon/nac.json, pipeline/build/moon_nac.py): a group belongs to the cells its
  // anchor or footprint corners fall in.
  let nac = [];
  app.loadData("nac").then((d) => {
    nac = (d?.groups || []).map((g) => {
      const cells = new Set([grid.cellAt(g.x, g.y)]);
      for (const s of g.sites) for (let j = 0; j < s.footprint.length; j += 2) cells.add(grid.cellAt(s.footprint[j], s.footprint[j + 1]));
      return { g, cells };
    });
  }, () => {});
  const sp = (name) => (/^[A-Za-z0-9]/.test(name) ? ` ${name}` : name); // space between 汉字 and a Latin name
  const span = (vals, unit) => {
    const lo = Math.min(...vals), hi = Math.max(...vals);
    return lo === hi ? `${lo} ${unit}` : `${lo} 到 ${hi} ${unit}`;
  };
  const HEX_AREA = 1.5 * Math.sqrt(3) * grid.R * grid.R;
  const seen = new Map(); // cell → how many hints already shown there
  // Inverse of the map projection (pipeline/core/moon.py MoonProjection): south-polar Lambert azimuthal equal-area.
  const P = raw.projection || {};
  const lonLat = (x, y) => {
    if (P.kind !== "moon_south_laea") return null;
    const px = x - P.half, py = P.half - y, r = Math.hypot(px, py);
    const c = 2 * Math.asin(Math.min(1, r / (2 * P.radius_km)));
    return [Math.atan2(px, py) / RAD, c / RAD - 90];
  };

  function list(cell) {
    const x = grid.cx(cell), y = grid.cy(cell);
    const out = [];
    const here = nac.find((n) => n.cells.has(cell));
    if (here) {
      const g = here.g, n = g.sites.length;
      out.push(`这一格里有月球勘测轨道器窄角相机拍的立体地形模型${n > 1 ? ` ${n} 幅` : ""}，在${sp(g.name)}一带，高程每 ${span(g.sites.map((s) => s.post_m), "米")}一个点，和 LOLA 激光测高对比误差约 ${span(g.sites.map((s) => s.lola_rms_m), "米")}。点地图上的 🔍 能看近景照片和地形。`);
      const lo = Math.min(...g.sites.map((s) => s.height_m[0])), hi = Math.max(...g.sites.map((s) => s.height_m[1]));
      out.push(`在这片窄角相机地形模型里，最低处和最高处相差约 ${fmt(hi - lo)} 米。`);
    }
    const inC = craters.filter((c) => Math.hypot(c.x - x, c.y - y) <= c.diameter_km / 2).sort((a, b) => a.diameter_km - b.diameter_km)[0];
    if (inC) out.push(`我们在 ${inC.name} 撞击坑里面，它直径大约 ${fmt(inC.diameter_km)} 公里。`);
    else if (craters.length) {
      const big = craters.filter((c) => c.major);
      const n = (big.length ? big : craters).reduce((a, c) => (Math.hypot(c.x - x, c.y - y) < Math.hypot(a.x - x, a.y - y) ? c : a));
      out.push(`离这里最近的大撞击坑是 ${n.name}，坑中心在 ${fmt(Math.hypot(n.x - x, n.y - y))} 公里外。`);
    }
    // nearest terrain model within 200 km when this cell has none of its own
    let nearNac = null;
    if (!here && nac.length) {
      const n = nac.reduce((a, c) => (Math.hypot(c.g.x - x, c.g.y - y) < Math.hypot(a.g.x - x, a.g.y - y) ? c : a)).g;
      if (Math.hypot(n.x - x, n.y - y) < 200) nearNac = n;
    }
    const p = psr?.values?.[cell];
    if (p != null && p > 0) {
      out.push(`这一格里有大约 ${p >= 10 ? fmt(p) : p.toFixed(1)} 平方公里的永久阴影区，占这一格的 ${(100 * p / HEX_AREA).toFixed(1)}%。那里常年晒不到太阳，是可能存着水冰的冷阱。`);
    } else if (p === 0) {
      out.push("这一格没有永久阴影区，太阳总会在某个时候照到这里。");
    }
    if (landers.length) {
      const n = landers.reduce((a, c) => (Math.hypot(c.x - x, c.y - y) < Math.hypot(a.x - x, a.y - y) ? c : a));
      const d = Math.hypot(n.x - x, n.y - y);
      // the same place may also have a terrain model nearby: then the NAC sentence below says the distance once
      if (d < 400 && nearNac?.name !== n.name) out.push(`${n.name}就在 ${fmt(d)} 公里外。`);
    }
    if (culture.length) {
      const n = culture.reduce((a, c) => (Math.hypot(c.x - x, c.y - y) < Math.hypot(a.x - x, a.y - y) ? c : a));
      const d = Math.hypot(n.x - x, n.y - y);
      if (d < 600) out.push(`离这里 ${fmt(d)} 公里的${sp(n.where)}，留着一件人类带上月球的东西：${n.name}。${n.what}`);
    }
    if (nearNac) out.push(`${fmt(Math.hypot(nearNac.x - x, nearNac.y - y))} 公里外的${sp(nearNac.name)}有窄角相机拍的高精度地形模型，点那里的 🔍 能看近景。`);
    // Earth: LOLA's terrain-aware visibility where the map has it (south of 65°S); elsewhere the lens carries the
    // geometric share of time (pipeline/build/moon.py _earth_geometric, earthL.model[cell] true), said as such, with
    // the Earth's height in the sky (90° minus the angle from the mean sub-Earth point 0°, 0°).
    const ev = earthL?.values?.[cell];
    const ll = lonLat(x, y);
    if (ev != null && earthL.model?.[cell]) {
      const pct = ev < 0.01 ? "不到 1%" : `${Math.round(ev * 100)}%`;
      const alt = ll ? 90 - Math.acos(Math.cos(ll[1] * RAD) * Math.cos(ll[0] * RAD)) / RAD : null;
      if (ev >= 0.995 && alt != null) out.push(`从这里抬头，地球挂在天上大约 ${Math.round(alt)}° 高，而且几乎不动。`);
      else if (ev > 0.005) out.push(`这里的地球贴着地平线，随着月球的天平动时隐时现。按几何计算，平均 ${pct} 的时间能看到它，这还没算山和坑壁的遮挡。`);
      else out.push("这里看不到地球。嫦娥四号在月球背面，就是靠鹊桥中继卫星和地球通信的。");
    } else if (ev != null) {
      const pct = ev < 0.01 ? "不到 1%" : `${Math.round(ev * 100)}%`;
      if (ev >= 0.95) out.push(`按 LOLA 的地形模拟，这一格平均 ${pct} 的时间能看到地球，抬头它几乎一直挂在天上。`);
      else if (ev > 0.05) out.push(`按 LOLA 的地形模拟，这一格平均只有 ${pct} 的时间能看到地球，其余时间被地平线或山挡住，和地球通信要挑时候。`);
      else out.push(`按 LOLA 的地形模拟，这一格平均${ev < 0.01 ? "" : "只有"} ${pct} 的时间能看到地球。嫦娥四号在月球背面，就是靠鹊桥中继卫星和地球通信的。`);
    } else if (ll) {
      const th = Math.acos(Math.cos(ll[1] * RAD) * Math.cos(ll[0] * RAD)) / RAD;
      const alt = 90 - th;
      if (alt > 7) out.push(`从这里抬头，地球挂在天上大约 ${Math.round(alt)}° 高，而且几乎不动。`);
      else if (alt >= -7) out.push("这里的地球贴着地平线，随着月球的天平动时隐时现，这个估算没有算地形遮挡。");
      else out.push("这里看不到地球。嫦娥四号在月球背面，就是靠鹊桥中继卫星和地球通信的。");
    }
    const gp = geo?.values?.[cell], gu = geo?.cell_unit?.[cell];
    if (gp != null && gu) {
      out.push(`这里的地层属于${geo.categories[gp].name}，地质图上这一格主要是${unitZh(geo.units?.[gu]?.name || gu)}。`);
    }
    const fe = feo?.values?.[cell], th = thor?.values?.[cell];
    if (fe != null && th != null) {
      const cmp = feoMed == null ? "" : fe > feoMed ? "，铁比这张图上一半以上的地方多" : "，铁比这张图上一半以上的地方少";
      out.push(`月球勘探者号测得这一带月壤里氧化亚铁约 ${fe.toFixed(1)}%，钍约 ${th.toFixed(1)} ppm${cmp}。`);
    }
    const s = sun?.values?.[cell];
    if (s != null) out.push(`这一格平均有 ${Math.round(s * 100)}% 的时间能看到太阳。`);
    const t = temp?.values?.[cell];
    if (t != null) out.push(`这里地下 2 厘米处一年里最热的时候平均约 ${t} K，也就是 ${t - 273} °C。`);
    const ik = ice?.values?.[cell];
    if (ik != null && ik > 0) {
      const sk = ice.surface_km2?.[cell];
      const surf = sk > 0 ? `，其中约 ${sk >= 10 ? fmt(sk) : sk.toFixed(1)} 平方公里在地表就能保存` : "";
      out.push(`按 Diviner 的热模型，这一格约 ${fmt(ik)} 平方公里的地方，水冰埋在 2.87 米以内能保存十亿年${surf}。能不能真的挖到冰，还要钻下去才知道。`);
    } else if (ik === 0) {
      out.push("按 Diviner 的热模型，这一格太热，水冰在 2.87 米以内都保存不住。");
    }
    const g = grav?.values?.[cell];
    if (g != null) out.push(`GRAIL 测到这里的布格重力异常约 ${fmt(g)} 毫伽；数值越高，月壳一般越薄。`);
    const e = elev?.values?.[cell];
    if (e != null) {
      const d = e - meanElev;
      out.push(`这里的高程是 ${fmt(e)} 米，比这张图上的平均高度${d >= 0 ? "高" : "低"} ${fmt(Math.abs(d))} 米。`);
    }
    out.push("月球表面的重力大约是地球的六分之一，搬东西轻松多了。");
    return out;
  }

  return {
    next(cell) {
      const l = list(cell);
      const k = seen.get(cell) || 0;
      seen.set(cell, k + 1);
      return l[k % l.length];
    },
  };
}
