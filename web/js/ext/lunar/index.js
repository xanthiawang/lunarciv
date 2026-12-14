// lunar branch: the rocket link between the China map and the Moon map, and the Moon map's crater layer.
//
// China map (data/rocket.json): the four launch sites as rocket markers, and a 🚀 button that flies to ?world=moon.
// Moon map (data/moon/rocket.json, data/moon/world.json labels, data/moon/geolines.json): named craters drawn as rings
// at their IAU diameter with their names, the other named features (mountains, valleys, landing stations), the
// geologic map's linear features with a switch in the 图层 menu, the LROC close-ups (nac.js), and a 🌏 button back to the China map. The flight is a short CSS animation, then a page load.

const css = `
.rocket-btn { display: inline-flex; align-items: center; gap: 6px; }
.rocket-fly { position: fixed; inset: 0; z-index: 9999; pointer-events: none; display: grid; place-items: center;
  background: radial-gradient(circle at 50% 120%, rgba(255,170,60,.25), rgba(7,8,12,.0) 60%); animation: rf-fade 1.4s ease-in forwards; }
.rocket-fly span { font-size: 64px; animation: rf-up 1.4s cubic-bezier(.5,0,.9,.4) forwards; filter: drop-shadow(0 8px 12px rgba(255,140,40,.6)); }
.rocket-fly b { position: absolute; bottom: 18%; font: 600 18px var(--serif, serif); color: #f4ead0; letter-spacing: .2em; }
@keyframes rf-up { from { transform: translateY(30vh) rotate(-45deg); } to { transform: translateY(-80vh) rotate(-45deg); } }
@keyframes rf-fade { 0% { background-color: rgba(7,8,12,0); } 70% { background-color: rgba(7,8,12,.6); } 100% { background-color: rgba(7,8,12,1); } }
`;

function fly(label, href) {
  const el = document.createElement("div");
  el.className = "rocket-fly";
  el.innerHTML = `<span>🚀</span><b>${label}</b>`;
  document.body.appendChild(el);
  setTimeout(() => { location.href = href; }, 1300);
}

import { installNac } from "./nac.js";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export async function install(app) {
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);
  const moon = app.w.raw?.body === "moon";
  const rocket = await app.loadData("rocket");

  const btn = document.createElement("button");
  btn.className = "btn rocket-btn";
  btn.textContent = moon ? "🌏 返回地球" : "🚀 去月球";
  btn.title = moon ? "回到中国地图" : "从文昌航天发射场出发，去月球南极";
  btn.onclick = () => (moon ? fly("返回地球", "./") : fly("文昌 → 月球南极", "./?world=moon"));
  document.querySelector(".tb-buttons")?.prepend(btn);

  if (!moon) {
    const sites = rocket?.sites || [];
    if (!sites.length) return;
    app.registerStaticLayer({
      id: "launch-sites", z: 68, minRpx: 1.5,
      sig: () => "v1",
      draw(ctx, vp) {
        const s = vp.s, size = Math.max(14, Math.min(28, 3 * app.w.grid.R * s * 0.25)) / s;
        ctx.font = `${size}px serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        for (const p of sites) {
          ctx.fillStyle = "rgba(7,8,12,.55)";
          ctx.beginPath(); ctx.arc(p.x, p.y, size * 0.75, 0, 2 * Math.PI); ctx.fill();
          ctx.fillText("🚀", p.x, p.y);
        }
      },
      hit: (x, y, Rpx) => sites.find((p) => Math.hypot(p.x - x, p.y - y) <= Math.max(app.w.grid.R, 30 / (Rpx / app.w.grid.R))) || null,
      tooltip: (p) => `<b>${esc(p.name)}</b><br><span class="muted">${p.lat.toFixed(3)}°N、${p.lon.toFixed(3)}°E · 坐标来自 Wikidata</span><br>点右上角“🚀 去月球”出发`,
    });
    return;
  }

  installNac(app);

  // Moon: the shaded-relief picture (pipeline/build/moon_relief.py) blended over the hex colours. 128 grey leaves a
  // colour unchanged, so lens colours stay readable; under a lens the picture is drawn fainter.
  const relief = new Image();
  relief.onload = () => {
    app.w.reliefImg = relief;
    app.w.shadeK.fill(0); // the picture replaces the per-hex shading
    app.registerStaticLayer({
      id: "moon-relief", z: 25, minRpx: 0,
      sig: () => (app.state.lens ? "lens" : "terrain"),
      draw(ctx, vp, w) {
        ctx.globalCompositeOperation = "hard-light";
        ctx.globalAlpha = app.state.lens ? 0.75 : 1;
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(relief, 0, 0, w.raw.width, w.raw.height);
      },
    });
    app.recolor();
  };
  relief.onerror = () => console.warn("moon relief picture missing: data/moon/relief.png (run the moon_relief builder)");
  relief.src = "data/moon/relief.png";

  // Moon: geologic linear features (crater rims, wrinkle ridges, graben, crater chains, basin rings), from the region
  // view in, under the grid lines.
  const geoOn = { v: true };
  app.ui.addMapToggle({
    id: "geolines", label: "地质构造线", icon: "l-age", default: true,
    title: "美国地质调查局 2020 年月球统一地质图里的线状构造：坑缘、埋藏坑缘、皱脊、地堑、坑链、盆地环",
    get: () => geoOn.v, set: (v) => { geoOn.v = !!v; app.requestDraw(); },
  });
  app.loadData("geolines").then((g) => {
    if (!g?.lines?.length) return;
    const byKind = new Map();
    for (const [k, xy] of g.lines) {
      if (!byKind.has(k)) byKind.set(k, []);
      byKind.get(k).push(xy);
    }
    // each line's bounding box, for the hover test
    const boxes = g.lines.map(([k, xy]) => {
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (let j = 0; j < xy.length; j += 2) {
        x0 = Math.min(x0, xy[j]); x1 = Math.max(x1, xy[j]); y0 = Math.min(y0, xy[j + 1]); y1 = Math.max(y1, xy[j + 1]);
      }
      return { k, xy, x0, y0, x1, y1 };
    });
    const segDist = (px, py, ax, ay, bx, by) => {
      const dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy;
      const t = L ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / L)) : 0;
      return Math.hypot(px - ax - t * dx, py - ay - t * dy);
    };
    app.registerStaticLayer({
      id: "moon-geolines", z: 28, minRpx: 5,
      visible: () => geoOn.v,
      sig: () => (geoOn.v ? "on" : "off"),
      draw(ctx, vp) {
        const s = vp.s;
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        for (const [k, lines] of byKind) {
          const info = g.kinds[k] || { color: "#f4ead0" };
          ctx.strokeStyle = info.color;
          ctx.globalAlpha = k === "buried" ? 0.45 : 0.75;
          ctx.lineWidth = (k === "ring" ? 2 : 1.3) / s;
          ctx.setLineDash(k === "buried" || k === "catena" ? [4 / s, 3 / s] : []);
          ctx.beginPath();
          for (const xy of lines) {
            ctx.moveTo(xy[0], xy[1]);
            for (let j = 2; j < xy.length; j += 2) ctx.lineTo(xy[j], xy[j + 1]);
          }
          ctx.stroke();
        }
        ctx.setLineDash([]);
        ctx.globalAlpha = 1;
      },
    });
    // The hover test as its own drawless layer just above the crater rings, so a line under the pointer wins over
    // "inside a crater" (the lines themselves are drawn under the grid, at z 28).
    app.registerStaticLayer({
      id: "moon-geolines-hit", z: 66.5, minRpx: 5,
      visible: () => geoOn.v,
      sig: () => "v1",
      draw() {},
      hit: (x, y, Rpx) => {
        const tol = 6 * app.w.grid.R / Rpx; // 6 screen pixels
        let best = null, bd = tol;
        for (const b of boxes) {
          if (x < b.x0 - tol || x > b.x1 + tol || y < b.y0 - tol || y > b.y1 + tol) continue;
          for (let j = 2; j < b.xy.length; j += 2) {
            const d = segDist(x, y, b.xy[j - 2], b.xy[j - 1], b.xy[j], b.xy[j + 1]);
            if (d < bd) { bd = d; best = b; }
          }
        }
        return best;
      },
      tooltip: (b) => `<b>${esc(g.kinds[b.k]?.name || b.k)}</b><br><span class="muted">美国地质调查局 2020 年月球统一地质图的线状构造</span>`,
    });
    app.invalidate?.();
    app.requestDraw();
  }, (err) => console.warn("moon geolines failed to load", err));

  // Moon: named features other than craters (mountains, valleys, landing stations …): a dot and the name.
  const TYPE_MARK = { 山: "▲", 谷: "〰", 着陆站: "◆", 海: "●", 湖: "●", 月溪: "〰", 峭壁: "╱", 皱脊: "〰", 海角: "▲", 平原: "●", 坑链: "∘", 沼: "●", 湾: "●" };
  const feats = (app.w.raw.labels || []).filter((l) => l.kind === "feature" && Number.isFinite(l.x));
  if (feats.length) {
    app.registerStaticLayer({
      id: "moon-features", z: 67, minRpx: 4,
      sig: () => "v1",
      draw(ctx, vp) {
        const s = vp.s, fs = 12 / s;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.font = `${fs}px var(--serif, serif)`;
        ctx.lineWidth = 3 / s;
        ctx.strokeStyle = "rgba(7,8,12,.7)";
        for (const f of feats) {
          const t = `${TYPE_MARK[f.type] || "•"} ${f.name}`;
          ctx.strokeText(t, f.x - 5 / s, f.y);
          ctx.fillStyle = f.type === "着陆站" ? "#f2d64b" : "rgba(220,232,244,.92)";
          ctx.fillText(t, f.x - 5 / s, f.y);
        }
      },
      hit: (x, y, Rpx) => {
        const tol = 10 * app.w.grid.R / Rpx;
        return feats.find((f) => Math.hypot(f.x - x, f.y - y) <= tol) || null;
      },
      tooltip: (f) => `<b>${esc(f.name)}</b> · ${esc(f.type)}<br><span class="muted">${f.diameter_km ? `长度或直径 ${Math.round(f.diameter_km)} 公里 · ` : ""}IAU 地名</span>`
        + (f.origin ? `<br><span class="muted">命名来源：${esc(f.origin)}</span>` : ""),
    });
  }

  // Moon: art, mementos and memorial objects (moon/culture.json, from the moon_sites table). Objects in the same hex
  // share one 🎨 mark, drawn up and to the right of the lander's own mark; the tooltip lists them with their status.
  const cultureOn = { v: true };
  app.loadData("culture").then((c) => {
    if (!c?.items?.length) return;
    const groups = new Map();
    for (const it of c.items) {
      if (!groups.has(it.cell)) groups.set(it.cell, { x: it.x, y: it.y, items: [] });
      groups.get(it.cell).items.push(it);
    }
    const marks = [...groups.values()];
    const OFF = 15; // px
    const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
    app.ui.addMapToggle({
      id: "culture", label: "月面文化物件", icon: "l-age", default: true,
      title: "留在月球南半球的艺术品、纪念物和私人物件，逐条注明出处，并标明是已在月面、只是传闻，还是尚未发射",
      get: () => cultureOn.v, set: (v) => { cultureOn.v = !!v; app.requestDraw(); },
    });
    app.registerStaticLayer({
      id: "moon-culture", z: 70.5, minRpx: 1.2,
      sig: () => `v1|${cultureOn.v ? 1 : 0}`,
      draw(ctx, vp) {
        if (!cultureOn.v) return;
        const s = vp.s, size = 17 / s;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.font = `${size}px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif`;
        for (const m of marks) {
          const x = m.x + OFF / s, y = m.y - OFF / s;
          ctx.globalAlpha = m.items.every((i) => i.status !== "landed") ? 0.6 : 1; // nothing confirmed on the surface here
          ctx.fillStyle = "rgba(20,22,30,.85)";
          ctx.beginPath(); ctx.arc(x, y, size * 0.72, 0, 2 * Math.PI); ctx.fill();
          ctx.strokeStyle = "#d8b25a"; ctx.lineWidth = 1.3 / s; ctx.stroke();
          ctx.fillStyle = "#fff";
          ctx.fillText("🎨", x, y + size * 0.05);
        }
        ctx.globalAlpha = 1;
      },
      hit: (x, y, Rpx) => {
        if (!cultureOn.v) return null;
        const k = app.w.grid.R / Rpx; // km per px
        return marks.find((m) => Math.hypot(m.x + OFF * k - x, m.y - OFF * k - y) <= 13 * k) || null;
      },
      tooltip: (m) => m.items.map((i) => `<b>${esc(i.name)}</b> · ${i.year} · ${esc(c.status[i.status] || i.status)}<br>${esc(i.what)}`
        + `<br><span class="muted">位置：${esc(i.where)}${i.approx && i.site ? "，是估算值" : ""} · 出处：${esc(host(i.url))}</span>`).join("<br><br>"),
    });
  }, () => {});

  // Moon: crater rings and names, largest first; a crater's name shows once its ring is big enough on screen. Craters
  // from LABEL_MIN_DIAMETER_KM up ("major") show their ring from the whole-map view; the smaller ones and the satellite
  // craters only when their ring is larger on screen, so the whole map does not fill with circles.
  const craters = (app.w.raw.labels || []).filter((l) => l.kind === "crater" && Number.isFinite(l.x));
  if (!craters.length) return;
  app.registerStaticLayer({
    id: "craters", z: 66, minRpx: 0,
    sig: () => "v1",
    draw(ctx, vp) {
      const s = vp.s;
      ctx.lineWidth = 1.2 / s;
      ctx.strokeStyle = "rgba(244,234,208,.35)";
      ctx.fillStyle = "rgba(244,234,208,.85)";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (const c of craters) {
        const r = c.diameter_km / 2;
        if (r * s < (c.major ? 6 : 14)) continue;
        ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, 2 * Math.PI); ctx.stroke();
        if (r * s >= 28) {
          ctx.font = `${Math.min(15, 9 + r * s / 30) / s}px var(--serif, serif)`;
          ctx.fillText(c.name, c.x, c.y);
        }
      }
    },
    hit: (x, y, Rpx) => {
      const s = Rpx / app.w.grid.R;
      let best = null;
      for (const c of craters) {
        if (c.diameter_km / 2 * s < (c.major ? 6 : 14)) continue; // only rings that are drawn
        const d = Math.hypot(c.x - x, c.y - y);
        if (d <= c.diameter_km / 2 && (!best || c.diameter_km < best.diameter_km)) best = c;
      }
      return best;
    },
    tooltip: (c) => `<b>${esc(c.name)}</b> ${c.satellite ? "卫星坑" : "撞击坑"}<br><span class="muted">直径 ${c.diameter_km < 10 ? c.diameter_km.toFixed(1) : Math.round(c.diameter_km)} 公里 · IAU 地名${c.satellite ? "；卫星坑按附近主坑命名" : ""}</span>`,
  });
  if (rocket?.target) {
    const t = rocket.target;
    app.registerStaticLayer({
      id: "landing-target", z: 69, minRpx: 0, sig: () => "v1",
      draw(ctx, vp) {
        const s = vp.s, size = 22 / s;
        ctx.font = `${size}px serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("🚩", t.x, t.y - size * 0.4);
      },
      hit: (x, y, Rpx) => (Math.hypot(t.x - x, t.y - y) <= app.w.grid.R ? t : null),
      tooltip: () => `<b>火箭着陆目标</b><br>${esc(t.name)}`,
    });
  }
}
