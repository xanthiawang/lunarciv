// lunar branch: the rocket link between the China map and the Moon map, and the Moon map's crater layer.
//
// China map (data/rocket.json): the four launch sites as rocket markers, and a 🚀 button that flies to ?world=moon.
// Moon map (data/moon/rocket.json, data/moon/world.json labels): named craters drawn as rings at their IAU diameter
// with their names, and a 🌏 button back to the China map. The flight is a short CSS animation, then a page load.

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

  // Moon: crater rings and names, largest first; a crater's name shows once its ring is big enough on screen.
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
        if (r * s < 6) continue;
        ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, 2 * Math.PI); ctx.stroke();
        if (r * s >= 28) {
          ctx.font = `${Math.min(15, 9 + r * s / 30) / s}px var(--serif, serif)`;
          ctx.fillText(c.name, c.x, c.y);
        }
      }
    },
    hit: (x, y) => {
      let best = null;
      for (const c of craters) {
        const d = Math.hypot(c.x - x, c.y - y);
        if (d <= c.diameter_km / 2 && (!best || c.diameter_km < best.diameter_km)) best = c;
      }
      return best;
    },
    tooltip: (c) => `<b>${esc(c.name)}</b> 撞击坑<br><span class="muted">直径 ${Math.round(c.diameter_km)} 公里 · IAU 地名</span>`,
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
