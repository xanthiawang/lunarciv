// lunar branch: single-player building on the Moon map (design doc v7 "自由建造", first cut).
//
// 🏗 建造 opens the build panel. The first module is the 着陆舱: wherever you put it is your landing site, and the town
// is that hex plus every hex within PLOT_RADIUS steps. Inside the town you place modules freely (three per hex, any
// colour), remove them, undo, rename the town, and export or import the save. There are no resources, scores or
// checks. Each placement makes 沐沐 say one thing about that hex, computed from the map's data (hints.js).
// A 画廊 holds one work (gallery.js): placing it opens the editor, and clicking it outside building shows the work.
// The panel also lists the site's readings (site.js), which an exported save carries along.
// The save lives in this browser (store.js); nothing is sent anywhere.
import { BY_ID, COLORS, MODULES, PLOT_RADIUS, SLOTS } from "./catalogue.js";
import { editWork, showWorks } from "./gallery.js";
import { createHints } from "./hints.js";
import { createSite } from "./site.js";
import { createStore } from "./store.js";

const SLOT_POS = [[-0.34, -0.14], [0.34, -0.14], [0, 0.36]]; // × R, inside the hex
const EMOJI_FONT = '"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif';
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const css = `
.build-panel { display: flex; flex-direction: column; gap: 10px; padding: 12px 14px; overflow-y: auto; }
.build-panel h3 { margin: 0; font: 600 15px var(--serif, serif); letter-spacing: .1em; color: var(--gold, #d8b25a); }
.build-panel .row { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.build-panel input[type=text] { flex: 1; min-width: 0; background: rgba(0,0,0,.25); color: inherit; border: 1px solid rgba(255,255,255,.18); border-radius: 6px; padding: 5px 8px; font: inherit; }
.build-mods { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
.build-mods button { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 6px 2px; border-radius: 8px; border: 1px solid rgba(255,255,255,.14); background: rgba(255,255,255,.04); cursor: pointer; }
.build-mods button .g { font-size: 22px; line-height: 1.1; }
.build-mods button .n { font-size: 11px; opacity: .85; }
.build-mods button[aria-pressed=true] { border-color: var(--gold, #d8b25a); background: rgba(216,178,90,.16); }
.build-mods button:disabled { opacity: .3; cursor: not-allowed; }
.build-sw { width: 22px; height: 22px; border-radius: 50%; border: 2px solid transparent; cursor: pointer; }
.build-sw[aria-pressed=true] { border-color: #fff; }
.build-panel .tool[aria-pressed=true] { outline: 1px solid var(--gold, #d8b25a); }
.build-panel .muted { opacity: .7; font-size: 12px; line-height: 1.5; }
.build-tally { font-size: 12px; line-height: 1.7; }
.build-site { font-size: 12px; line-height: 1.6; border-top: 1px solid rgba(255,255,255,.12); padding-top: 8px; }
.build-site summary { cursor: pointer; font-weight: 600; color: var(--gold, #d8b25a); }
.build-site .r { display: grid; grid-template-columns: 20px 1fr; gap: 2px 4px; margin-top: 6px; }
.build-site .r small { grid-column: 2; opacity: .65; }
.build-works { display: flex; flex-direction: column; gap: 4px; font-size: 12px; }
.build-works button { text-align: left; }
.mumu-bubble { position: fixed; left: 50%; bottom: 84px; transform: translateX(-50%); max-width: min(560px, calc(100vw - 32px));
  z-index: 50; padding: 10px 14px 10px 12px; border-radius: 14px; background: rgba(20,22,30,.92); border: 1px solid rgba(216,178,90,.5);
  color: #f4ead0; font-size: 14px; line-height: 1.55; display: flex; gap: 10px; align-items: flex-start; box-shadow: 0 6px 24px rgba(0,0,0,.4);
  transition: opacity .4s; }
.mumu-bubble b { color: var(--gold, #d8b25a); white-space: nowrap; }
.mumu-bubble[hidden] { display: none; }
`;

export function install(app) {
  if (app.w.raw?.body !== "moon") return; // the town lives on the Moon map only
  const w = app.w, grid = w.grid, raw = w.raw;
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  const store = createStore(grid);
  const hints = createHints(app);
  const site = createSite(app);
  let siteOpen = false;
  let building = false;
  let selected = store.town.town.landing == null ? "lander" : "habitat";
  let color = COLORS[0];
  let tool = "place";

  // --- the town plot ---------------------------------------------------------------------------------------------
  let plotKey = null, plotSet = new Set();
  function plot() {
    const land = store.town.town.landing;
    if (land === plotKey) return plotSet;
    plotKey = land;
    plotSet = new Set();
    if (land == null) return plotSet;
    let ring = [land];
    plotSet.add(land);
    for (let r = 0; r < PLOT_RADIUS; r++) {
      const next = [];
      for (const i of ring) for (let d = 0; d < 6; d++) {
        const j = grid.neighbour(i, d);
        if (j >= 0 && raw.owner[j] >= 0 && !plotSet.has(j)) { plotSet.add(j); next.push(j); }
      }
      ring = next;
    }
    return plotSet;
  }

  // --- 沐沐's bubble -------------------------------------------------------------------------------------------------
  const bubble = document.createElement("div");
  bubble.className = "mumu-bubble";
  bubble.hidden = true;
  bubble.setAttribute("role", "status");
  document.body.appendChild(bubble);
  let bubbleTimer = 0;
  function say(text) {
    bubble.innerHTML = `<b>沐沐</b><span>${esc(text)}</span>`;
    bubble.hidden = false;
    bubble.style.opacity = "1";
    clearTimeout(bubbleTimer);
    bubbleTimer = setTimeout(() => { bubble.style.opacity = "0"; setTimeout(() => (bubble.hidden = true), 400); }, 7000);
  }

  // --- drawing ---------------------------------------------------------------------------------------------------
  function hexPath(ctx, i) {
    const x = grid.cx(i), y = grid.cy(i);
    ctx.moveTo(x + grid.corners[0][0], y + grid.corners[0][1]);
    for (let k = 1; k < 6; k++) ctx.lineTo(x + grid.corners[k][0], y + grid.corners[k][1]);
    ctx.closePath();
  }
  app.registerStaticLayer({
    id: "moon-town", z: 72, minRpx: 0,
    sig: () => `t${store.version}|${building ? 1 : 0}`,
    draw(ctx, vp, _w, o) {
      const s = vp.s, P = plot();
      if (P.size) {
        // the plot: a faint fill, and its outer edge (edges whose neighbour is outside the plot)
        ctx.beginPath();
        for (const i of P) hexPath(ctx, i);
        ctx.fillStyle = building ? "rgba(216,178,90,.10)" : "rgba(216,178,90,.05)";
        ctx.fill();
        ctx.beginPath();
        for (const i of P) {
          const x = grid.cx(i), y = grid.cy(i);
          for (let d = 0; d < 6; d++) {
            if (P.has(grid.neighbour(i, d))) continue;
            const a = grid.corners[d], b = grid.corners[(d + 1) % 6];
            ctx.moveTo(x + a[0], y + a[1]);
            ctx.lineTo(x + b[0], y + b[1]);
          }
        }
        ctx.strokeStyle = "rgba(216,178,90,.85)";
        ctx.lineWidth = 2 / s;
        ctx.setLineDash([6 / s, 4 / s]);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      const mods = store.town.modules;
      if (!mods.length) return;
      if (o.Rpx < 9) {
        const cells = new Set(mods.map((m) => m.cell));
        ctx.fillStyle = "#f4ead0";
        for (const c of cells) { ctx.beginPath(); ctx.arc(grid.cx(c), grid.cy(c), 3.5 / s, 0, 2 * Math.PI); ctx.fill(); }
      } else {
        const R = grid.R, size = Math.max(11 / s, R * 0.42);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.font = `${size}px ${EMOJI_FONT}`;
        for (const m of mods) {
          const [ox, oy] = SLOT_POS[m.slot] || [0, 0];
          const x = grid.cx(m.cell) + ox * R, y = grid.cy(m.cell) + oy * R;
          ctx.fillStyle = m.color;
          ctx.globalAlpha = 0.85;
          ctx.beginPath(); ctx.arc(x, y, size * 0.62, 0, 2 * Math.PI); ctx.fill();
          ctx.globalAlpha = 1;
          ctx.fillText(BY_ID.get(m.kind)?.glyph || "?", x, y + size * 0.04);
        }
      }
      if (o.Rpx >= 9) {
        // a gallery with a work in it gets a small gold tag
        const R = grid.R, size = Math.max(11 / s, R * 0.42);
        ctx.fillStyle = "#d8b25a";
        for (const m of mods) {
          if (m.kind !== "gallery" || !m.work) continue;
          const [ox, oy] = SLOT_POS[m.slot] || [0, 0];
          ctx.beginPath(); ctx.arc(grid.cx(m.cell) + ox * R + size * 0.5, grid.cy(m.cell) + oy * R - size * 0.5, size * 0.16, 0, 2 * Math.PI); ctx.fill();
        }
      }
      const land = store.town.town.landing;
      if (land != null && o.Rpx >= 4) {
        const fs = Math.max(12, Math.min(18, o.Rpx * 0.5)) / s;
        ctx.font = `600 ${fs}px var(--serif, serif)`;
        ctx.textAlign = "center";
        ctx.lineWidth = 3 / s;
        ctx.strokeStyle = "rgba(7,8,12,.85)";
        ctx.fillStyle = "#f4ead0";
        const ty = grid.cy(land) - grid.R * (PLOT_RADIUS + 0.9);
        ctx.strokeText(store.town.town.name, grid.cx(land), ty);
        ctx.fillText(store.town.town.name, grid.cx(land), ty);
      }
    },
    hit: (x, y) => {
      const c = grid.cellAt(x, y);
      return c >= 0 && store.at(c).length ? c : null;
    },
    tooltip: (c) => {
      const list = store.at(c).sort((a, b) => a.slot - b.slot);
      const row = (m) => `${BY_ID.get(m.kind).glyph} ${esc(BY_ID.get(m.kind).name)}${m.work ? `：${esc(m.work.title || "没有名字的作品")}` : ""}`;
      const tip = !building && list.some((m) => m.work) ? '<br><span class="muted">点一下看作品</span>' : "";
      return `<b>${esc(store.town.town.name)}</b><br>${list.map(row).join("<br>")}${tip}`;
    },
  });

  // --- panel -----------------------------------------------------------------------------------------------------
  let panel = null;
  function render() {
    if (!panel) return;
    const t = store.town, landed = t.town.landing != null;
    const counts = new Map();
    for (const m of t.modules) counts.set(m.kind, (counts.get(m.kind) || 0) + 1);
    const cells = new Set(t.modules.map((m) => m.cell)).size;
    panel.innerHTML = `
      <div class="build-panel">
        <div class="row"><h3>🏗 建造</h3><span class="spacer" style="flex:1"></span><button class="btn" data-a="close" title="退出建造（Esc）">✕</button></div>
        <div class="row"><input type="text" data-a="name" value="${esc(t.town.name)}" maxlength="24" aria-label="小镇名字"></div>
        <div class="muted">${landed
          ? `小镇是着陆舱所在格子和周围两圈，共 ${plot().size} 格。每格最多放 ${SLOTS} 件，想放什么就放什么。`
          : "先选一块地落月：点地图上任意一个月面格子，放下着陆舱。"}</div>
        <div class="build-mods">${MODULES.map((m) => `<button data-mod="${m.id}" aria-pressed="${m.id === selected}" title="${esc(m.desc)}"
            ${!landed && m.id !== "lander" ? "disabled" : ""}><span class="g">${m.glyph}</span><span class="n">${esc(m.name)}</span></button>`).join("")}</div>
        <div class="row">${COLORS.map((c) => `<button class="build-sw" data-color="${c}" style="background:${c}" aria-pressed="${c === color}" aria-label="颜色"></button>`).join("")}</div>
        <div class="row">
          <button class="btn tool" data-tool="place" aria-pressed="${tool === "place"}">放置</button>
          <button class="btn tool" data-tool="remove" aria-pressed="${tool === "remove"}">拆除</button>
          <button class="btn" data-a="undo" title="撤销（⌘Z / Ctrl Z）">撤销</button>
        </div>
        <div class="build-tally">${t.modules.length
          ? `已建 ${t.modules.length} 件，占 ${cells} 格：` + [...counts].map(([k, n]) => `${BY_ID.get(k).glyph}${esc(BY_ID.get(k).name)} ${n}`).join("　")
          : "还没有建任何东西。"}</div>
        ${galleriesHtml(t)}
        ${landed ? siteHtml() : ""}
        <div class="row">
          <button class="btn" data-a="export">导出存档</button>
          <button class="btn" data-a="import">导入存档</button>
          <button class="btn" data-a="reset">重新开始</button>
        </div>
        <div class="muted">${store.persistent ? "存档自动保存在这台电脑的浏览器里，不会上传。" : "这个浏览器不允许本地保存：关掉页面后，这次建的会消失。可以先导出存档。"}</div>
      </div>`;
  }
  function galleriesHtml(t) {
    const gs = t.modules.filter((m) => m.kind === "gallery");
    if (!gs.length) return "";
    return `<div class="build-works">${gs.map((m, i) => `<button class="btn" data-work="${esc(m.id)}">🖼️ 画廊 ${i + 1}：${m.work ? esc(m.work.title || "没有名字的作品") : "还空着，点这里挂作品"}</button>`).join("")}</div>`;
  }
  function siteNow() {
    const land = store.town.town.landing;
    return land == null ? null : site.readings(plot(), land);
  }
  function siteHtml() {
    const rows = site.lines(siteNow()).map(([g, name, val, cmp]) => `<span>${g}</span><span>${esc(name)}：${esc(val)}</span>${cmp ? `<small>${esc(cmp)}</small>` : ""}`).join("");
    return `<details class="build-site" ${siteOpen ? "open" : ""}><summary>这块地的读数</summary><div class="r">${rows}</div>
      <div class="muted" style="margin-top:6px">按地图数据对小镇 ${plot().size} 格算出来的，是读数，不是评分。导出存档时会一起写进文件。</div></details>`;
  }
  function openEditor(id) {
    const m = store.town.modules.find((x) => x.id === id);
    if (!m) return;
    editWork({ module: m, townName: store.town.town.name, fact: site.earthLine(m.cell), toast: (s) => app.ui.toast(s),
      onSave: (work) => store.setWork(id, work) });
  }
  function onPanelClick(e) {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.work) return openEditor(b.dataset.work);
    if (b.dataset.mod) selected = b.dataset.mod;
    else if (b.dataset.color) color = b.dataset.color;
    else if (b.dataset.tool) tool = b.dataset.tool;
    else if (b.dataset.a === "close") return setBuilding(false);
    else if (b.dataset.a === "undo") { if (!store.undo()) app.ui.toast("没有可以撤销的了"); }
    else if (b.dataset.a === "export") {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([store.exportJSON(siteNow())], { type: "application/json" }));
      a.download = `${store.town.town.name}.lunar-town.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } else if (b.dataset.a === "import") {
      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = ".json,application/json";
      inp.onchange = async () => {
        const f = inp.files?.[0];
        if (!f) return;
        if (!store.importJSON(await f.text())) app.ui.toast("这个文件不是这张月面图的小镇存档");
        else { app.ui.toast("已导入"); flyHome(); }
      };
      inp.click();
    } else if (b.dataset.a === "reset") {
      if (store.town.modules.length && !confirm("清空整个小镇，重新选地落月？这一步可以先导出存档备份。")) return;
      store.reset();
      selected = "lander";
    }
    render();
  }
  function setBuilding(on) {
    building = on;
    btn?.setAttribute("aria-pressed", String(on));
    if (on) {
      panel = app.ui.dock("left", { width: 300, label: "建造" });
      panel.onclick = onPanelClick;
      panel.onchange = (e) => { if (e.target.dataset.a === "name") { store.rename(e.target.value); render(); } };
      panel.addEventListener("toggle", (e) => { if (e.target.classList?.contains("build-site")) siteOpen = e.target.open; }, true);
      render();
      if (store.town.town.landing == null) say("我们去月球建一座小镇吧！先在地图上点一块喜欢的地方，把着陆舱放下去。");
      else flyHome();
    } else {
      app.ui.undock("left");
      panel = null;
    }
    app.requestDraw();
  }
  function flyHome() {
    const land = store.town.town.landing;
    if (land != null) app.flyTo(grid.cx(land), grid.cy(land), Math.max(app.cam.scale, 26 / grid.R));
  }
  store.onChange(() => { render(); app.requestDraw(); });

  const btn = app.ui.addTopButton({ id: "btn-build", icon: "🏗", label: "建造", title: "在月面上建你的小镇", onClick: () => setBuilding(!building) });

  // --- map clicks ------------------------------------------------------------------------------------------------
  app.on("mapclick", (ev) => {
    if (!building) {
      // outside building, a click on a hex with a hung work shows it
      const hung = ev.cell != null && ev.cell >= 0 ? store.at(ev.cell).filter((m) => m.kind === "gallery" && m.work) : [];
      if (!hung.length) return false;
      showWorks({ items: hung.map((m) => ({ module: m, fact: site.earthLine(m.cell) })), townName: store.town.town.name, onEdit: openEditor });
      return true;
    }
    const cell = ev.cell;
    if (cell == null || cell < 0 || raw.owner[cell] < 0) { say("那里在地图范围外，我们在月球南半球找块地吧。"); return true; }
    const landed = store.town.town.landing != null;
    if (!landed) {
      store.add("lander", cell, color);
      selected = "habitat";
      render();
      say(`着陆成功！这里就是我们的小镇了。${hints.next(cell)}`);
      flyHome();
      return true;
    }
    if (!plot().has(cell)) { say("这块地不在我们的小镇里：小镇是着陆舱和周围两圈格子。"); return true; }
    if (tool === "remove") {
      const r = store.removeTop(cell);
      if (r === "lander") say("着陆舱是小镇的起点，先把别的拆掉，才能拆它。");
      else if (!r) say("这一格是空的。");
      return true;
    }
    if (selected === "lander") { say("我们已经有着陆舱了，换一件别的吧。"); return true; }
    const m = store.add(selected, cell, color);
    if (!m) say(`这一格已经放满 ${SLOTS} 件了，换一格吧。`);
    else if (m.kind === "gallery") { say(`画廊建好了。${site.earthLine(cell)}想挂一件什么作品？`); openEditor(m.id); }
    else say(hints.next(cell));
    return true;
  });
  app.on("escape", () => {
    if (!building) return false;
    setBuilding(false);
    return true;
  });
  addEventListener("keydown", (e) => {
    if (!building || !(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "z" || e.target.closest?.("input")) return;
    e.preventDefault();
    if (!store.undo()) app.ui.toast("没有可以撤销的了");
  });

  if (!store.persistent) app.ui.toast("这个浏览器不允许本地保存，建造只保留到关掉页面");
  app.moonTown = { store, setBuilding, site, openEditor }; // for the console and tests
}
