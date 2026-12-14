// lunar branch: the exhibition. Towns that people exported (建造 → 导出存档) and that the site's keeper put in
// web/showcase/moon/ are drawn on the same map, read-only: the plot's outline, the town's name, its modules when zoomed
// in. A click on a gallery that holds a work shows the work. Nothing here writes anywhere.
//
// web/showcase/moon/index.json: { version: 1, towns: ["file.lunar-town.json", …] }, file names inside that folder.
// A file that is missing, is not a town save for this map (store.validTown) or has no landing is left out and named in
// the console. How to add a town: README, "The exhibition".
import { BY_ID, PLOT_RADIUS } from "./catalogue.js";
import { showWorks } from "./gallery.js";
import { plotCells } from "./site.js";
import { validTown } from "./store.js";

const DIR = "showcase/moon";
const SLOT_POS = [[-0.34, -0.14], [0.34, -0.14], [0, 0.36]];
const EMOJI_FONT = '"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif';
const INK = "124,196,228"; // the exhibition's colour, apart from the player's own gold
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export function installShowcase(app, { site, isBuilding }) {
  const grid = app.w.grid, raw = app.w.raw;
  const towns = []; // { t: the save, plot: Set of hexes, byCell: Map hex → modules }
  const on = { v: true };
  let toggled = false, version = 0;

  function add(t, from = "") {
    if (!validTown(t, grid) || t.town.landing == null || raw.owner[t.town.landing] < 0) {
      console.warn(`exhibition: ${from || "a town"} is not a town save for this map; left out`);
      return false;
    }
    const byCell = new Map();
    for (const m of t.modules) { if (!byCell.has(m.cell)) byCell.set(m.cell, []); byCell.get(m.cell).push(m); }
    towns.push({ t, plot: plotCells(grid, raw, t.town.landing, PLOT_RADIUS), byCell });
    version++;
    if (!toggled) {
      toggled = true;
      app.ui.addMapToggle({
        id: "showcase", label: "共建展区", icon: "l-age", default: true,
        title: "大家导出并交来的月面小镇，只能看，不能改",
        get: () => on.v, set: (v) => { on.v = !!v; app.requestDraw(); },
      });
    }
    app.requestDraw();
    return true;
  }

  const townAt = (cell) => towns.find((w) => w.byCell.has(cell)) || null;

  app.registerStaticLayer({
    id: "moon-showcase", z: 71, minRpx: 0,
    sig: () => `s${version}|${on.v ? 1 : 0}`,
    draw(ctx, vp, _w, o) {
      if (!on.v || !towns.length) return;
      const s = vp.s, R = grid.R;
      for (const { t, plot, byCell } of towns) {
        ctx.beginPath();
        for (const i of plot) {
          const x = grid.cx(i), y = grid.cy(i);
          for (let d = 0; d < 6; d++) {
            if (plot.has(grid.neighbour(i, d))) continue;
            const a = grid.corners[d], b = grid.corners[(d + 1) % 6];
            ctx.moveTo(x + a[0], y + a[1]);
            ctx.lineTo(x + b[0], y + b[1]);
          }
        }
        ctx.strokeStyle = `rgba(${INK},.85)`;
        ctx.lineWidth = 2 / s;
        ctx.setLineDash([2 / s, 4 / s]);
        ctx.stroke();
        ctx.setLineDash([]);
        if (o.Rpx < 9) {
          ctx.fillStyle = `rgb(${INK})`;
          for (const c of byCell.keys()) { ctx.beginPath(); ctx.arc(grid.cx(c), grid.cy(c), 3.5 / s, 0, 2 * Math.PI); ctx.fill(); }
        } else {
          const size = Math.max(11 / s, R * 0.42);
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.font = `${size}px ${EMOJI_FONT}`;
          for (const m of t.modules) {
            const [ox, oy] = SLOT_POS[m.slot] || [0, 0];
            const x = grid.cx(m.cell) + ox * R, y = grid.cy(m.cell) + oy * R;
            ctx.fillStyle = m.color;
            ctx.globalAlpha = 0.85;
            ctx.beginPath(); ctx.arc(x, y, size * 0.62, 0, 2 * Math.PI); ctx.fill();
            ctx.globalAlpha = 1;
            ctx.fillText(BY_ID.get(m.kind)?.glyph || "?", x, y + size * 0.04);
            if (m.kind === "gallery" && m.work) {
              ctx.fillStyle = `rgb(${INK})`;
              ctx.beginPath(); ctx.arc(x + size * 0.5, y - size * 0.5, size * 0.16, 0, 2 * Math.PI); ctx.fill();
            }
          }
        }
        if (o.Rpx >= 2.5) {
          const land = t.town.landing, fs = Math.max(11, Math.min(17, o.Rpx * 0.5)) / s;
          ctx.font = `600 ${fs}px var(--serif, serif)`;
          ctx.textAlign = "center";
          ctx.textBaseline = "alphabetic";
          ctx.lineWidth = 3 / s;
          ctx.strokeStyle = "rgba(7,8,12,.85)";
          ctx.fillStyle = `rgb(${INK})`;
          const ty = grid.cy(land) - R * (PLOT_RADIUS + 0.9);
          ctx.strokeText(t.town.name, grid.cx(land), ty);
          ctx.fillText(t.town.name, grid.cx(land), ty);
        }
      }
    },
    hit: (x, y) => {
      if (!on.v) return null;
      const c = grid.cellAt(x, y), w = c >= 0 ? townAt(c) : null;
      return w ? { w, c } : null;
    },
    tooltip: ({ w, c }) => {
      const list = [...w.byCell.get(c)].sort((a, b) => a.slot - b.slot);
      const row = (m) => `${BY_ID.get(m.kind).glyph} ${esc(BY_ID.get(m.kind).name)}${m.work ? `：${esc(m.work.title || "没有名字的作品")}` : ""}`;
      return `<b>${esc(w.t.town.name)}</b> <span class="muted">共建展区</span><br>${list.map(row).join("<br>")}`
        + (list.some((m) => m.work) ? '<br><span class="muted">点一下看作品</span>' : "");
    },
  });

  // Registered after the town's own handler (index.js), so the player's own gallery takes the click first.
  app.on("mapclick", (ev) => {
    if (isBuilding() || !on.v || ev.cell == null || ev.cell < 0) return false;
    const w = townAt(ev.cell);
    const hung = w ? w.byCell.get(ev.cell).filter((m) => m.kind === "gallery" && m.work) : [];
    if (!hung.length) return false;
    showWorks({ items: hung.map((m) => ({ module: m, fact: site.earthLine(m.cell) })), townName: w.t.town.name });
    return true;
  });

  (async () => {
    let idx;
    try {
      const r = await fetch(`${DIR}/index.json`);
      if (!r.ok) return;
      idx = await r.json();
    } catch { return; }
    for (const name of Array.isArray(idx?.towns) ? idx.towns : []) {
      if (typeof name !== "string" || !/^[^/\\]+\.json$/.test(name)) { console.warn(`exhibition: bad file name ${name}`); continue; }
      try {
        const r = await fetch(`${DIR}/${encodeURIComponent(name)}`);
        if (!r.ok) { console.warn(`exhibition: ${name} not found`); continue; }
        add(await r.json(), name);
      } catch { console.warn(`exhibition: ${name} could not be read`); }
    }
  })();

  return { add, towns };
}
