// lunar branch: what 沐沐 says when you build on a hex. Design doc v7: Moon knowledge is not a rule; 沐沐 mentions it
// while you build. Every sentence here is computed from the map's own data (moon/lenses.json, world.json, wonders.json)
// or is a plain physical fact, so nothing is made up for the cell.

const fmt = (v) => Math.round(v).toLocaleString("zh-CN");
const RAD = Math.PI / 180;

export function createHints(app) {
  const w = app.w, raw = w.raw, grid = w.grid;
  const lens = (id) => (app.data.lenses?.lenses || []).find((l) => l.id === id) || null;
  const elev = lens("elevation"), psr = lens("psr");
  const inside = raw.owner.map((o, i) => (o >= 0 ? i : -1)).filter((i) => i >= 0);
  const meanElev = inside.reduce((a, i) => a + raw.elev[i], 0) / inside.length;
  const craters = (raw.labels || []).filter((l) => l.kind === "crater");
  let landers = [];
  app.loadData("wonders").then((d) => { landers = (d?.wonders || []).filter((x) => x.rule === "lander"); }, () => {});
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
    const inC = craters.filter((c) => Math.hypot(c.x - x, c.y - y) <= c.diameter_km / 2).sort((a, b) => a.diameter_km - b.diameter_km)[0];
    if (inC) out.push(`我们在 ${inC.name} 撞击坑里面，它直径大约 ${fmt(inC.diameter_km)} 公里。`);
    else if (craters.length) {
      const n = craters.reduce((a, c) => (Math.hypot(c.x - x, c.y - y) < Math.hypot(a.x - x, a.y - y) ? c : a));
      out.push(`离这里最近的大撞击坑是 ${n.name}，坑中心在 ${fmt(Math.hypot(n.x - x, n.y - y))} 公里外。`);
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
      if (d < 400) out.push(`${n.name}就在 ${fmt(d)} 公里外。`);
    }
    // Earth's height in the sky: 90° minus the angle from the sub-Earth point (0°, 0°), ignoring terrain; libration
    // moves it by about 7° either way.
    const ll = lonLat(x, y);
    if (ll) {
      const th = Math.acos(Math.cos(ll[1] * RAD) * Math.cos(ll[0] * RAD)) / RAD;
      const alt = 90 - th;
      if (alt > 7) out.push(`从这里抬头，地球挂在天上大约 ${Math.round(alt)}° 高，而且几乎不动。`);
      else if (alt >= -7) out.push("这里的地球贴着地平线，随着月球的天平动时隐时现（不算地形遮挡）。");
      else out.push("这里看不到地球。嫦娥四号在月球背面，就是靠鹊桥中继卫星和地球通信的。");
    }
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
