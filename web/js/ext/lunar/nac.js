// lunar branch: close-ups of the LROC NAC terrain models (pipeline/build/moon_nac.py → data/moon/nac.json and
// data/moon/nac/<SITE>.png + .bin).
//
// On the map: a 🔍 badge beside each place that has terrain models (a lander, an Artemis region, Shackleton), and the
// footprints of the models once they are large enough on screen. A click opens the close-up window: the picture
// (orthophoto, hillshade or height colours, all from the one RGBA PNG), wheel / pinch zoom and drag, the lander's
// position, north arrow and scale bar, and under the pointer latitude, longitude, height and slope from the height grid.

const css = `
.nac-card { display: flex; flex-direction: column; grid-template-columns: none; width: min(1100px, 96vw); height: min(820px, 92vh); }
.nac-head { padding: 12px 52px 8px 18px; border-bottom: 1px solid var(--line); }
.nac-head h2 { font-family: var(--serif); color: var(--gold-bright); font-weight: normal; font-size: 21px; letter-spacing: .06em; margin: 0; }
.nac-head .sub { color: var(--ink-dim); font-size: 12px; margin-top: 2px; }
.nac-bar { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 8px; }
.nac-bar .grp { display: inline-flex; gap: 4px; margin-right: 10px; }
.nac-bar button[aria-pressed="true"] { background: linear-gradient(180deg, #5a4a24, #3a2f15); border-color: var(--gold-bright); }
.nac-view { position: relative; flex: 1; min-height: 0; background: #07080c; overflow: hidden; touch-action: none; cursor: grab; }
.nac-view.dragging { cursor: grabbing; }
.nac-view canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
.nac-read { position: absolute; left: 10px; bottom: 10px; padding: 4px 8px; background: rgba(7,8,12,.72); border-radius: 4px; font-size: 12px; color: var(--ink); pointer-events: none; }
.nac-foot { padding: 8px 18px 10px; font-size: 12px; line-height: 1.5; color: var(--ink-dim); border-top: 1px solid var(--line); }
.nac-foot a { color: var(--gold-bright); }
.nac-legend { position: absolute; right: 10px; bottom: 10px; padding: 4px 8px; background: rgba(7,8,12,.72); border-radius: 4px; font-size: 11px; color: var(--ink); pointer-events: none; }
.nac-legend i { display: inline-block; width: 120px; height: 8px; vertical-align: middle; margin: 0 6px; border-radius: 2px; }
`;

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const RAD = Math.PI / 180;
// height colours: low → high
const RAMP = [[0, [38, 52, 110]], [0.25, [40, 120, 150]], [0.5, [96, 160, 90]], [0.75, [205, 180, 110]], [1, [250, 246, 236]]];
const rampAt = (t) => {
  for (let i = 1; i < RAMP.length; i++) {
    if (t <= RAMP[i][0]) {
      const [t0, a] = RAMP[i - 1], [t1, b] = RAMP[i], u = (t - t0) / (t1 - t0);
      return [0, 1, 2].map((j) => a[j] + (b[j] - a[j]) * u);
    }
  }
  return RAMP[RAMP.length - 1][1];
};
const RAMP_CSS = `linear-gradient(90deg, ${RAMP.map(([t, c]) => `rgb(${c}) ${t * 100}%`).join(", ")})`;

function latLon(s, px, py) {
  const x = s.ulx + px * s.px_m, y = s.uly - py * s.px_m, R = s.radius_m;
  let lat, lon;
  if (s.proj === "polar_stereographic") {
    lat = -90 + 2 * Math.atan(Math.hypot(x, y) / (2 * R * s.k0)) / RAD;
    lon = s.lon0 + Math.atan2(x, y) / RAD;
  } else {
    lat = y / R / RAD;
    lon = s.lon0 + x / (R * Math.cos(s.lat_ts * RAD)) / RAD;
  }
  return [lat, ((lon + 540) % 360) - 180];
}

const fmtLat = (v) => `${v < 0 ? "南纬" : "北纬"} ${Math.abs(v).toFixed(4)}°`;
const fmtLon = (v) => `${v < 0 ? "西经" : "东经"} ${Math.abs(v).toFixed(4)}°`;
const fmtInt = (v) => Math.round(v).toLocaleString("zh-CN");

export function installNac(app) {
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  const on = { v: true };
  app.ui.addMapToggle({
    id: "nac", label: "近景地形", icon: "l-age", default: true,
    title: "LROC 窄角相机立体地形模型：着陆点和候选区的照片、地形和高程，点地图上的 🔍 打开",
    get: () => on.v, set: (v) => { on.v = !!v; app.requestDraw(); },
  });

  app.loadData("nac").then((d) => {
    const groups = d?.groups || [];
    if (!groups.length) return;
    const R = app.w.grid.R;
    const badgeAt = (g, s) => [g.x + 16 / s, g.y - 16 / s]; // beside the wonder icon, in world km at view scale s
    app.registerStaticLayer({
      id: "moon-nac", z: 69.5, minRpx: 0,
      visible: () => on.v,
      sig: () => (on.v ? "on" : "off"),
      draw(ctx, vp) {
        const s = vp.s;
        ctx.lineWidth = 1.4 / s;
        ctx.strokeStyle = "rgba(236,208,142,.9)";
        ctx.setLineDash([4 / s, 3 / s]);
        for (const g of groups) {
          for (const site of g.sites) {
            const f = site.footprint;
            let x0 = Infinity, x1 = -Infinity;
            for (let j = 0; j < f.length; j += 2) { x0 = Math.min(x0, f[j]); x1 = Math.max(x1, f[j]); }
            if ((x1 - x0) * s < 8) continue;
            ctx.beginPath();
            ctx.moveTo(f[0], f[1]);
            for (let j = 2; j < f.length; j += 2) ctx.lineTo(f[j], f[j + 1]);
            ctx.closePath();
            ctx.stroke();
          }
        }
        ctx.setLineDash([]);
        const size = 17 / s;
        ctx.font = `${size}px serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        for (const g of groups) {
          const [bx, by] = badgeAt(g, s);
          ctx.fillStyle = "rgba(7,8,12,.72)";
          ctx.beginPath(); ctx.arc(bx, by, size * 0.78, 0, 2 * Math.PI); ctx.fill();
          ctx.strokeStyle = "rgba(236,208,142,.9)";
          ctx.lineWidth = 1.2 / s;
          ctx.stroke();
          ctx.fillText("🔍", bx, by + size * 0.04);
        }
      },
      hit: (x, y, Rpx) => {
        const s = Rpx / R, tol = 15 / s;
        for (const g of groups) {
          const [bx, by] = badgeAt(g, s);
          if (Math.hypot(bx - x, by - y) <= tol) return g;
        }
        return null;
      },
      tooltip: (g) => `<b>${esc(g.name)}</b><br>LROC 近景地形 ${g.sites.length} 幅，点开看照片、地形和高程`,
      click: (g) => { open(g); return true; },
    });
    app.invalidate?.();
    app.requestDraw();
  }, (err) => console.warn("moon nac failed to load", err));

  // ---- the close-up window ----
  const cache = new Map(); // site id → Promise<{img: ImageData, grid: Uint16Array}>
  function loadSite(s) {
    if (!cache.has(s.id)) {
      const img = new Promise((res, rej) => {
        const im = new Image();
        im.onload = () => {
          const c = document.createElement("canvas");
          c.width = im.naturalWidth; c.height = im.naturalHeight;
          const x = c.getContext("2d", { willReadFrequently: true });
          x.drawImage(im, 0, 0);
          res(x.getImageData(0, 0, c.width, c.height));
        };
        im.onerror = () => rej(new Error(`data/moon/nac/${s.id}.png`));
        im.src = `data/moon/nac/${s.id}.png`;
      });
      const grid = fetch(`data/moon/nac/${s.id}.bin`).then((r) => {
        if (!r.ok) throw new Error(`data/moon/nac/${s.id}.bin: ${r.status}`);
        return r.arrayBuffer();
      }).then((b) => new Uint16Array(b));
      cache.set(s.id, Promise.all([img, grid]).then(([img, grid]) => ({ img, grid })));
    }
    return cache.get(s.id);
  }

  function picture(data, mode) {
    const { width: w, height: h, data: src } = data;
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const x = c.getContext("2d");
    const out = x.createImageData(w, h), o = out.data;
    for (let i = 0; i < src.length; i += 4) {
      const r = src[i], g = src[i + 1], b = src[i + 2], a = src[i + 3];
      if (a === 0) continue;
      o[i + 3] = 255;
      if (a < 255) { o[i] = o[i + 1] = o[i + 2] = mode === "photo" ? r : r * 0.4; continue; } // photo only, no height
      if (mode === "photo") o[i] = o[i + 1] = o[i + 2] = r;
      else if (mode === "shade") o[i] = o[i + 1] = o[i + 2] = g;
      else {
        const [cr, cg, cb] = rampAt(b / 255), k = 0.45 + 0.75 * (g / 255);
        o[i] = Math.min(255, cr * k); o[i + 1] = Math.min(255, cg * k); o[i + 2] = Math.min(255, cb * k);
      }
    }
    x.putImageData(out, 0, 0);
    return c;
  }

  function open(g) {
    const modal = document.createElement("div");
    modal.className = "modal";
    modal.innerHTML = `<div class="modal-card panel nac-card" role="dialog" aria-label="${esc(g.name)} 近景">
      <button class="btn btn-icon close" title="关闭">✕</button>
      <div class="nac-head"><h2>${esc(g.name)}</h2><div class="sub"></div>
        <div class="nac-bar"><span class="grp tabs"></span><span class="grp modes"></span></div></div>
      <div class="nac-view"><canvas></canvas><div class="nac-read">移动鼠标查看经纬度、高程和坡度</div><div class="nac-legend" hidden></div></div>
      <div class="nac-foot"></div></div>`;
    document.body.appendChild(modal);
    const $ = (q) => modal.querySelector(q);
    const view = $(".nac-view"), cv = $("canvas"), read = $(".nac-read"), legend = $(".nac-legend");
    const ctx = cv.getContext("2d");
    let site = null, data = null, pic = null, mode = "photo", cam = null, token = 0;

    const close = () => { modal.remove(); window.removeEventListener("keydown", onKey); ro.disconnect(); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", onKey);
    $(".close").onclick = close;
    modal.addEventListener("pointerdown", (e) => { if (e.target === modal) close(); });

    const MODES = [["photo", "照片"], ["shade", "地形晕渲"], ["height", "高度着色"]];
    $(".modes").innerHTML = MODES.map(([k, t]) => `<button class="btn" data-m="${k}">${t}</button>`).join("");
    $(".modes").onclick = (e) => {
      const m = e.target.closest("button")?.dataset.m;
      if (!m || !data) return;
      mode = m;
      pic = picture(data.img, mode);
      bar();
      draw();
    };
    if (g.sites.length > 1) {
      $(".tabs").innerHTML = g.sites.map((s, i) => `<button class="btn" data-i="${i}" title="${esc(s.title)}">第 ${i + 1} 幅</button>`).join("");
      $(".tabs").onclick = (e) => { const i = e.target.closest("button")?.dataset.i; if (i != null) show(g.sites[+i]); };
    }
    function bar() {
      modal.querySelectorAll(".modes button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.m === mode)));
      modal.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-pressed", String(g.sites[+b.dataset.i] === site)));
      if (mode === "height" && site) {
        legend.hidden = false;
        legend.innerHTML = `${fmtInt(site.height_p[0])} 米<i style="background:${RAMP_CSS}"></i>${fmtInt(site.height_p[1])} 米 · 暗灰处没有高程`;
      } else if (mode === "shade") {
        legend.hidden = false;
        legend.textContent = "光从左上方照来，坡度放大 2 倍 · 暗灰处没有高程";
      } else legend.hidden = true;
    }

    function fit() {
      const W = view.clientWidth, H = view.clientHeight;
      const k = Math.min(W / site.w, H / site.h) * 0.94;
      cam = { k, x: (W - site.w * k) / 2, y: (H - site.h * k) / 2 };
    }
    function draw() {
      const W = view.clientWidth, H = view.clientHeight, dpr = window.devicePixelRatio || 1;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      if (!pic || !cam) return;
      ctx.imageSmoothingEnabled = cam.k < 2;
      ctx.drawImage(pic, cam.x, cam.y, site.w * cam.k, site.h * cam.k);
      // lander marks
      ctx.font = "13px var(--serif, serif)";
      ctx.textBaseline = "middle";
      for (const m of site.marks) {
        const x = cam.x + m.x * cam.k, y = cam.y + m.y * cam.k;
        ctx.strokeStyle = "#07080c"; ctx.lineWidth = 3;
        ctx.fillStyle = "#f2d64b";
        ctx.beginPath(); ctx.moveTo(x, y - 7); ctx.lineTo(x + 6, y); ctx.lineTo(x, y + 7); ctx.lineTo(x - 6, y); ctx.closePath();
        ctx.stroke(); ctx.fill();
        const t = m.name + (m.approx ? " · 大致位置" : "");
        ctx.strokeText(t, x + 10, y); ctx.fillText(t, x + 10, y);
      }
      // north arrow
      const ax = W - 34, ay = 40, a = site.north_deg * RAD;
      ctx.save(); ctx.translate(ax, ay); ctx.rotate(a);
      ctx.fillStyle = "rgba(7,8,12,.72)"; ctx.beginPath(); ctx.arc(0, 0, 20, 0, 2 * Math.PI); ctx.fill();
      ctx.fillStyle = "#ecd08e"; ctx.beginPath(); ctx.moveTo(0, -15); ctx.lineTo(6, 6); ctx.lineTo(0, 2); ctx.lineTo(-6, 6); ctx.closePath(); ctx.fill();
      ctx.restore();
      ctx.fillStyle = "#ecd08e"; ctx.font = "11px var(--sans, sans-serif)"; ctx.textAlign = "center";
      ctx.fillText("北", ax + Math.sin(a) * 30, ay - Math.cos(a) * 30);
      // scale bar: a round number of metres about 120 css px long
      const mPerPx = site.px_m / cam.k, target = 120 * mPerPx;
      const p10 = 10 ** Math.floor(Math.log10(target));
      const len = [1, 2, 5, 10].map((f) => f * p10).filter((v) => v <= target).pop();
      const L = len / mPerPx, sx = 14, sy = 26;
      ctx.fillStyle = "rgba(7,8,12,.72)"; ctx.fillRect(sx - 6, sy - 18, L + 12, 28);
      ctx.strokeStyle = "#efe4c6"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(sx, sy - 4); ctx.lineTo(sx, sy); ctx.lineTo(sx + L, sy); ctx.lineTo(sx + L, sy - 4); ctx.stroke();
      ctx.fillStyle = "#efe4c6"; ctx.textAlign = "center"; ctx.font = "11px var(--sans, sans-serif)";
      ctx.fillText(len >= 1000 ? `${len / 1000} 公里` : `${len} 米`, sx + L / 2, sy - 9);
      ctx.textAlign = "left";
    }

    function heightAt(px, py) {
      const gr = site.grid, gx = px / gr.m, gy = py / gr.m;
      const at = (i, j) => {
        if (i < 0 || j < 0 || i >= gr.w || j >= gr.h) return null;
        const v = data.grid[j * gr.w + i];
        return v === 65535 ? null : gr.h0 + v * gr.step;
      };
      const i = Math.floor(gx), j = Math.floor(gy), h = at(i, j);
      if (h == null) return null;
      const step = site.px_m * gr.m;
      const e = at(i + 1, j) ?? h, wv = at(i - 1, j) ?? h, n = at(i, j - 1) ?? h, sv = at(i, j + 1) ?? h;
      const slope = Math.atan(Math.hypot((e - wv) / (2 * step), (sv - n) / (2 * step))) / RAD;
      return { h, slope, step };
    }
    function readout(mx, my) {
      if (!cam || !data) return;
      const px = (mx - cam.x) / cam.k, py = (my - cam.y) / cam.k;
      if (px < 0 || py < 0 || px >= site.w || py >= site.h || data.img.data[4 * (Math.floor(py) * site.w + Math.floor(px)) + 3] === 0) {
        read.textContent = "这里没有数据";
        return;
      }
      const [lat, lon] = latLon(site, px, py), hs = heightAt(px, py);
      read.textContent = `${fmtLat(lat)}、${fmtLon(lon)}` + (hs ? ` · 高程 ${fmtInt(hs.h)} 米 · 坡度 ${hs.slope.toFixed(1)}°，按 ${fmtInt(hs.step)} 米间距算`
        : " · 这里没有高程，立体像对在阴影里配不上点");
    }

    async function show(s) {
      site = s;
      const my = ++token;
      $(".sub").textContent = `${s.title || s.id} · 中心 ${fmtLat(s.lat)}、${fmtLon(s.lon)}`;
      const rms = s.lola_rms_m != null ? `，和 ${s.lola_tracks} 条 LOLA 激光测高轨迹比对的均方根误差 ${s.lola_rms_m} 米` : "";
      $(".nac-foot").innerHTML = `LROC 窄角相机立体地形模型 ${esc(s.id)}：高程点间距 ${s.post_m ?? "?"} 米${rms}。`
        + `照片是同一网格上的正射影像 ${esc(s.ortho_image)}，地形拍摄于 ${esc(s.image_date || "?")}。`
        + `这里每个像素 ${s.px_m} 米，是原始数据 ${s.k}×${s.k} 个点的平均；高程从 1737.4 公里参考球面算起。`
        + `来源：${esc(d0.source.credit)}，<a href="${esc(s.url)}" target="_blank" rel="noopener">行星数据系统原始文件</a>。`;
      bar();
      read.textContent = "加载中…";
      pic = null; draw();
      try {
        const got = await loadSite(s);
        if (my !== token) return;
        data = got;
        pic = picture(data.img, mode);
        fit();
        read.textContent = "移动鼠标查看经纬度、高程和坡度；滚轮缩放，拖动平移，双击复位";
        bar();
        draw();
      } catch (err) {
        if (my === token) read.textContent = `加载失败：${err.message}`;
      }
    }

    // pan / zoom
    const pts = new Map();
    let drag = null, pinch = null;
    const local = (e) => { const r = view.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    const zoomAt = (mx, my, f) => {
      if (!cam) return;
      const k = Math.max(0.05, Math.min(16, cam.k * f)), u = k / cam.k;
      cam.x = mx - (mx - cam.x) * u; cam.y = my - (my - cam.y) * u; cam.k = k;
      draw();
    };
    view.addEventListener("wheel", (e) => { e.preventDefault(); const [mx, my] = local(e); zoomAt(mx, my, Math.exp(-e.deltaY * 0.0022)); readout(mx, my); }, { passive: false });
    view.addEventListener("pointerdown", (e) => {
      view.setPointerCapture(e.pointerId);
      pts.set(e.pointerId, local(e));
      if (pts.size === 1) { drag = local(e); view.classList.add("dragging"); }
      if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = Math.hypot(a[0] - b[0], a[1] - b[1]); drag = null; }
    });
    view.addEventListener("pointermove", (e) => {
      const p = local(e);
      if (pts.has(e.pointerId)) pts.set(e.pointerId, p);
      if (pinch && pts.size === 2) {
        const [a, b] = [...pts.values()], dd = Math.hypot(a[0] - b[0], a[1] - b[1]);
        zoomAt((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, dd / pinch);
        pinch = dd;
      } else if (drag && cam) {
        cam.x += p[0] - drag[0]; cam.y += p[1] - drag[1]; drag = p; draw();
      }
      readout(p[0], p[1]);
    });
    const up = (e) => { pts.delete(e.pointerId); if (pts.size < 2) pinch = null; if (!pts.size) { drag = null; view.classList.remove("dragging"); } };
    view.addEventListener("pointerup", up);
    view.addEventListener("pointercancel", up);
    view.addEventListener("dblclick", () => { if (site) { fit(); draw(); } });
    const ro = new ResizeObserver(() => { if (site && cam) { fit(); draw(); } });
    ro.observe(view);

    const d0 = app.data.nac;
    show(g.sites.find((s) => s.marks.length) || g.sites[0]);
  }
}
