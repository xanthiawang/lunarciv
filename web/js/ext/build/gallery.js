// lunar branch: the work a 画廊 holds. One gallery, one work: a title, who made it, a short text, and optionally a
// picture. The picture is shrunk in the browser to a small JPEG before it is saved, so a town with several galleries
// still fits in localStorage and in an exported file. Nothing is uploaded: a work leaves this browser only inside a save
// the player exports.
import { WORK_LIMITS } from "./store.js";

export const PROMPT = "从这里看地球，你想挂一件什么作品？";
const MAX_SIDE = 720; // px, longer side of the stored picture
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const css = `
.gal-card { display: flex; flex-direction: column; grid-template-columns: none; width: min(560px, 94vw); height: auto; max-height: 90vh; overflow-y: auto; padding: 18px 20px; gap: 10px; }
.gal-card h2 { margin: 0 36px 0 0; font: 600 18px var(--serif, serif); color: var(--gold, #d8b25a); }
.gal-card .muted { opacity: .72; font-size: 12.5px; line-height: 1.55; }
.gal-card label { display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; }
.gal-card input[type=text], .gal-card textarea { background: rgba(0,0,0,.25); color: inherit; border: 1px solid rgba(255,255,255,.18); border-radius: 6px; padding: 6px 8px; font: inherit; font-size: 14px; }
.gal-card textarea { min-height: 96px; resize: vertical; line-height: 1.55; }
.gal-card .pic { max-width: 100%; max-height: 46vh; object-fit: contain; border-radius: 6px; background: rgba(0,0,0,.3); align-self: center; }
.gal-card .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.gal-card .work-text { white-space: pre-wrap; line-height: 1.7; font-size: 14.5px; }
.gal-card .by { font-size: 13px; opacity: .85; }
.gal-card hr { border: 0; border-top: 1px solid rgba(255,255,255,.14); width: 100%; margin: 4px 0; }
@media (max-width: 640px) { .gal-card { width: 100vw; max-height: 100dvh; } }
`;
let styled = false;
function modal(label, inner) {
  if (!styled) { const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st); styled = true; }
  const m = document.createElement("div");
  m.className = "modal";
  m.innerHTML = `<div class="modal-card panel gal-card" role="dialog" aria-label="${esc(label)}"><button class="btn btn-icon close" title="关闭">✕</button>${inner}</div>`;
  document.body.appendChild(m);
  const close = () => { m.remove(); window.removeEventListener("keydown", onKey, true); };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  window.addEventListener("keydown", onKey, true);
  m.querySelector(".close").onclick = close;
  m.addEventListener("pointerdown", (e) => { if (e.target === m) close(); });
  return { el: m, close, $: (q) => m.querySelector(q) };
}

// Shrink a picture file to a JPEG data URL no longer than WORK_LIMITS.image characters. Rejects when it is not a picture.
export async function shrink(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("not a picture")); i.src = url; });
    let side = MAX_SIDE, q = 0.82;
    for (let n = 0; n < 6; n++) {
      const k = Math.min(1, side / Math.max(img.naturalWidth, img.naturalHeight));
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(img.naturalWidth * k));
      c.height = Math.max(1, Math.round(img.naturalHeight * k));
      const x = c.getContext("2d");
      x.fillStyle = "#fff"; // JPEG has no transparency
      x.fillRect(0, 0, c.width, c.height);
      x.drawImage(img, 0, 0, c.width, c.height);
      const out = c.toDataURL("image/jpeg", q);
      if (out.length <= WORK_LIMITS.image) return out;
      side = Math.round(side * 0.8);
      q = Math.max(0.6, q - 0.06);
    }
    throw new Error("too large");
  } finally {
    URL.revokeObjectURL(url);
  }
}

// Edit the work of one gallery module. onSave(work | null) returns true, false, or "unsaved" (kept for this visit only).
export function editWork({ module, townName, fact, toast, onSave }) {
  const w = module.work || { title: "", author: "", text: "", image: null, source: "", ai: "" };
  let image = w.image || null;
  const d = modal("画廊里的作品", `
    <h2>🖼️ 画廊里的作品</h2>
    <div class="muted">${esc(PROMPT)}${fact ? `<br>${esc(fact)}` : ""}</div>
    <label>作品名字<input type="text" data-f="title" maxlength="${WORK_LIMITS.title}" value="${esc(w.title)}"></label>
    <label>作者或队伍<input type="text" data-f="author" maxlength="${WORK_LIMITS.author}" value="${esc(w.author)}"></label>
    <label>想说的话，哪种语言都可以<textarea data-f="text" maxlength="${WORK_LIMITS.text}">${esc(w.text)}</textarea></label>
    <label>素材从哪里来，可以不填<input type="text" data-f="source" maxlength="${WORK_LIMITS.source}" value="${esc(w.source || "")}"></label>
    <label>用了哪些 AI 工具，可以不填<input type="text" data-f="ai" maxlength="${WORK_LIMITS.ai}" value="${esc(w.ai || "")}"></label>
    <img class="pic" alt="" ${image ? `src="${image}"` : "hidden"}>
    <div class="row">
      <button class="btn" data-a="pick">选一张图</button>
      <button class="btn" data-a="nopic" ${image ? "" : "hidden"}>去掉图</button>
      <span style="flex:1"></span>
      ${module.work ? '<button class="btn" data-a="clear">取下作品</button>' : ""}
      <button class="btn" data-a="save">挂上去</button>
    </div>
    <div class="muted">作品只存在这台电脑的浏览器里，和「${esc(townName)}」的存档在一起。导出存档时会一起带上。图会缩小到 ${MAX_SIDE} 像素以内。</div>`);
  const pic = d.$(".pic"), nopic = d.$('[data-a="nopic"]');
  const showPic = () => { if (image) { pic.src = image; pic.hidden = false; nopic.hidden = false; } else { pic.hidden = true; pic.removeAttribute("src"); nopic.hidden = true; } };
  d.el.addEventListener("click", (e) => {
    const a = e.target.closest("button")?.dataset.a;
    if (a === "pick") {
      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = "image/*";
      inp.onchange = async () => {
        const f = inp.files?.[0];
        if (!f) return;
        try { image = await shrink(f); showPic(); } catch { toast("这个文件用不了：要一张图片"); }
      };
      inp.click();
    } else if (a === "nopic") { image = null; showPic(); }
    else if (a === "clear") { onSave(null); d.close(); }
    else if (a === "save") {
      const val = (f) => d.$(`[data-f="${f}"]`).value.trim();
      const work = { title: val("title"), author: val("author"), text: val("text"), source: val("source"), ai: val("ai"), image };
      if (!work.title && !work.text && !work.image) { toast("先写个名字、写句话，或者选一张图"); return; }
      const r = onSave(work);
      if (r === false) { toast("没存上：内容太长了"); return; }
      if (r === "unsaved") toast("浏览器的本地空间不够，这件作品只保留到关掉页面。可以先导出存档。");
      d.close();
    }
  });
  d.$('[data-f="title"]').focus();
}

// Show the works hanging in one hex. items: [{ module, fact }], modules that have a work.
export function showWorks({ items, townName, onEdit }) {
  const body = items.map(({ module: m, fact }, i) => {
    const k = m.work;
    return `${i ? "<hr>" : ""}
      <h2>${esc(k.title || "没有名字的作品")}</h2>
      ${k.author ? `<div class="by">${esc(k.author)}</div>` : ""}
      ${k.image ? `<img class="pic" alt="${esc(k.title)}" src="${k.image}">` : ""}
      ${k.text ? `<div class="work-text">${esc(k.text)}</div>` : ""}
      ${k.source ? `<div class="muted">素材出处：${esc(k.source)}</div>` : ""}
      ${k.ai ? `<div class="muted">用到的 AI 工具：${esc(k.ai)}</div>` : ""}
      <div class="muted">挂在「${esc(townName)}」的画廊里。${esc(fact || "")}</div>
      ${onEdit ? `<div class="row"><button class="btn" data-edit="${esc(m.id)}">改这件作品</button></div>` : ""}`;
  }).join("");
  const d = modal("画廊", body);
  if (onEdit) d.el.addEventListener("click", (e) => {
    const id = e.target.closest("button")?.dataset.edit;
    if (id) { d.close(); onEdit(id); }
  });
}
