// lunar branch: the readings of a town's site, computed from the map's own layers (moon/lenses.json, world.json).
// They are facts about the place, not a score: the game still has no scores (design doc v7). An exported save carries
// them (store.exportJSON(site)), so whoever compares several towns can weigh them as they see fit.
//
// Each reading is taken over the town's plot (the landing hex and the hexes within PLOT_RADIUS steps). Where the layer
// covers the whole map, `share` says what fraction of the map's hexes the town beats, hex against plot mean.
//   earth     mean share of time the Earth is above the horizon (lens "earth": LOLA terrain model south of 65°S,
//             libration geometry north of it; `model` says which one the landing hex uses)
//   swing     mean of (Diviner day maximum − night minimum) surface temperature, K
//   shadow    distance from the landing hex to the nearest hex holding permanently shadowed area (lens "psr", which
//             covers the map south of 65°S only), km
//   relief    highest minus lowest hex elevation inside the plot, m
//   sunlight  mean share of time the Sun is visible (lens "sunlight", south of 65°S only; null elsewhere)
const mean = (v) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

// The hexes of a town: the landing hex and every map hex within `radius` steps of it.
export function plotCells(grid, raw, landing, radius) {
  const set = new Set();
  if (landing == null) return set;
  let ring = [landing];
  set.add(landing);
  for (let r = 0; r < radius; r++) {
    const next = [];
    for (const i of ring) for (let d = 0; d < 6; d++) {
      const j = grid.neighbour(i, d);
      if (j >= 0 && raw.owner[j] >= 0 && !set.has(j)) { set.add(j); next.push(j); }
    }
    ring = next;
  }
  return set;
}

export function createSite(app) {
  const raw = app.w.raw, grid = app.w.grid;
  const lens = (id) => (app.data.lenses?.lenses || []).find((l) => l.id === id) || null;
  const inside = [];
  for (let i = 0; i < grid.size; i++) if (raw.owner[i] >= 0) inside.push(i);

  let cache = null;
  function base() {
    if (cache) return cache;
    const earth = lens("earth"), day = lens("surf_day"), night = lens("surf_night"), psr = lens("psr"), sun = lens("sunlight");
    const shadowCells = psr ? inside.filter((i) => psr.values[i] > 0) : [];
    const nearestShadow = (i) => {
      if (!shadowCells.length) return null;
      const x = grid.cx(i), y = grid.cy(i);
      let best = Infinity;
      for (const j of shadowCells) { const d = Math.hypot(grid.cx(j) - x, grid.cy(j) - y); if (d < best) best = d; }
      return best;
    };
    const sorted = (f) => inside.map(f).filter((v) => v != null && Number.isFinite(v)).sort((a, b) => a - b);
    cache = {
      earth, day, night, psr, sun, nearestShadow,
      dist: {
        earth: earth ? sorted((i) => earth.values[i]) : [],
        swing: day && night ? sorted((i) => (day.values[i] != null && night.values[i] != null ? day.values[i] - night.values[i] : null)) : [],
        shadow: sorted(nearestShadow),
      },
    };
    return cache;
  }
  // share of sorted values strictly below v (or above, for "smaller is the plain reading")
  const below = (arr, v) => { let lo = 0, hi = arr.length; while (lo < hi) { const m = (lo + hi) >> 1; if (arr[m] < v) lo = m + 1; else hi = m; } return arr.length ? lo / arr.length : null; };
  const above = (arr, v) => { let lo = 0, hi = arr.length; while (lo < hi) { const m = (lo + hi) >> 1; if (arr[m] <= v) lo = m + 1; else hi = m; } return arr.length ? 1 - lo / arr.length : null; };

  // plot: iterable of hexes; landing: the landing hex
  function readings(plot, landing) {
    const b = base(), cells = [...plot];
    const vals = (l) => (l ? cells.map((i) => l.values[i]).filter((v) => v != null) : []);
    const out = { cells: cells.length, landing };
    const e = mean(vals(b.earth));
    out.earth = e == null ? null : { value: +e.toFixed(3), share: below(b.dist.earth, e), terrain: !b.earth.model?.[landing] };
    const d = mean(vals(b.day)), n = mean(vals(b.night));
    out.swing = d == null || n == null ? null : { value: Math.round(d - n), day: Math.round(d), night: Math.round(n), share: above(b.dist.swing, d - n) };
    const sd = cells.some((i) => b.psr?.values[i] > 0) ? 0 : b.nearestShadow(landing);
    out.shadow = sd == null ? null : { value: Math.round(sd), share: above(b.dist.shadow, sd) };
    const el = cells.map((i) => raw.elev[i]).filter((v) => v != null);
    out.relief = el.length ? { value: Math.round(Math.max(...el) - Math.min(...el)) } : null;
    const s = mean(vals(b.sun));
    out.sunlight = s == null ? null : { value: +s.toFixed(3) };
    return out;
  }

  // one line about the Earth as seen from a single hex, for the gallery card
  function earthLine(cell) {
    const b = base(), v = b.earth?.values?.[cell];
    if (v == null) return "";
    const pct = v < 0.01 ? "不到 1%" : `${Math.round(v * 100)}%`;
    if (v <= 0.005) return "从这一格看不到地球。";
    return b.earth.model?.[cell]
      ? `按几何计算，从这一格平均 ${pct} 的时间能看到地球，没算山和坑壁的遮挡。`
      : `按 LOLA 的地形模拟，从这一格平均 ${pct} 的时间能看到地球。`;
  }

  const pct = (x) => `${Math.round(x * 100)}%`;
  const most = (x) => (x > 0.99 ? "99% 以上" : x < 0.01 ? "不到 1%" : pct(x)); // a share of the map, never printed as 100% or 0%
  function lines(r) {
    const out = [];
    if (r.earth) out.push(["🌍", "看到地球", `平均 ${r.earth.value < 0.01 ? "不到 1%" : pct(r.earth.value)} 的时间`, r.earth.share == null ? "" : `比图上 ${most(r.earth.share)} 的格子多`]);
    if (r.swing) out.push(["🌡", "昼夜温差", `约 ${r.swing.value} K，白天 ${r.swing.day} K，夜里 ${r.swing.night} K`, r.swing.share == null ? "" : `比图上 ${most(r.swing.share)} 的格子小`]);
    if (r.shadow) out.push(["🧊", "最近的永久阴影区", r.shadow.value === 0 ? "就在小镇里" : `${r.shadow.value.toLocaleString("zh-CN")} 公里外`, r.shadow.share == null ? "" : `比图上 ${most(r.shadow.share)} 的格子近`]);
    if (r.relief) out.push(["⛰", "地形起伏", `小镇里高低相差 ${r.relief.value.toLocaleString("zh-CN")} 米`, ""]);
    out.push(["☀️", "光照", r.sunlight ? `平均 ${pct(r.sunlight.value)} 的时间能看到太阳` : "图上的光照数据只到南纬 65°，这里没有", ""]);
    return out;
  }

  return { readings, lines, earthLine };
}
