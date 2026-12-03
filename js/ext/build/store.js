// lunar branch: the Moon town save. One town per browser, kept in localStorage (wrapped: private windows and blocked
// storage fall back to memory and say so). The same JSON can be exported to a file and imported back.
//
// Save format, version 1:
//   { version: 1, world: "moon", grid: {radius, cols, rows},       // the map the cells refer to
//     town: { name, landing: cell, created, updated },             // landing = null before the first landing
//     modules: [{ id, kind, cell, slot, color, t }] }              // kind = catalogue id; slot 0..SLOTS-1; t = ms
import { BY_ID, COLORS, SLOTS } from "./catalogue.js";

const KEY = "lunarciv.moon.town.v1";

export function createStore(grid) {
  let persistent = true;
  let town = load() || fresh();
  let version = 0;
  const undo = [];
  const listeners = new Set();

  function fresh() {
    return { version: 1, world: "moon", grid: { radius: grid.R, cols: grid.cols, rows: grid.rows },
      town: { name: "我的月面小镇", landing: null, created: Date.now(), updated: Date.now() }, modules: [] };
  }
  function valid(t) {
    if (!t || t.version !== 1 || t.world !== "moon" || !t.town || !Array.isArray(t.modules)) return false;
    if (!t.grid || t.grid.cols !== grid.cols || t.grid.rows !== grid.rows) return false;
    return t.modules.every((m) => BY_ID.has(m.kind) && Number.isInteger(m.cell) && m.cell >= 0 && m.cell < grid.size
      && Number.isInteger(m.slot) && m.slot >= 0 && m.slot < SLOTS);
  }
  function load() {
    try {
      const t = JSON.parse(localStorage.getItem(KEY) || "null");
      return valid(t) ? t : null;
    } catch {
      persistent = false;
      return null;
    }
  }
  function save() {
    town.town.updated = Date.now();
    try {
      localStorage.setItem(KEY, JSON.stringify(town));
    } catch {
      persistent = false;
    }
    version++;
    for (const fn of listeners) fn();
  }

  const at = (cell) => town.modules.filter((m) => m.cell === cell);
  const freeSlot = (cell) => {
    const used = new Set(at(cell).map((m) => m.slot));
    for (let s = 0; s < SLOTS; s++) if (!used.has(s)) return s;
    return -1;
  };

  return {
    get town() { return town; },
    get version() { return version; },
    get persistent() { return persistent; },
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    at,
    freeSlot,
    add(kind, cell, color = COLORS[0]) {
      const slot = freeSlot(cell);
      if (slot < 0) return null;
      const m = { id: `m${Date.now().toString(36)}${Math.floor(performance.now() % 1e6).toString(36)}`, kind, cell, slot, color, t: Date.now() };
      town.modules.push(m);
      if (kind === "lander" && town.town.landing == null) town.town.landing = cell;
      undo.push({ op: "add", m });
      save();
      return m;
    },
    removeTop(cell) {
      const list = at(cell);
      if (!list.length) return null;
      const m = list.reduce((a, b) => (b.t > a.t ? b : a));
      if (m.kind === "lander" && cell === town.town.landing && town.modules.length > 1) return "lander";
      town.modules = town.modules.filter((x) => x !== m);
      if (m.kind === "lander" && cell === town.town.landing) town.town.landing = null;
      undo.push({ op: "remove", m });
      save();
      return m;
    },
    undo() {
      const a = undo.pop();
      if (!a) return false;
      if (a.op === "add") {
        town.modules = town.modules.filter((x) => x.id !== a.m.id);
        if (a.m.kind === "lander" && town.town.landing === a.m.cell) town.town.landing = null;
      } else {
        town.modules.push(a.m);
        if (a.m.kind === "lander" && town.town.landing == null) town.town.landing = a.m.cell;
      }
      save();
      return true;
    },
    rename(name) {
      town.town.name = String(name || "").trim().slice(0, 24) || "我的月面小镇";
      save();
    },
    exportJSON: () => JSON.stringify(town, null, 1),
    importJSON(text) {
      let t;
      try { t = JSON.parse(text); } catch { return false; }
      if (!valid(t)) return false;
      town = t;
      undo.length = 0;
      save();
      return true;
    },
    reset() {
      town = fresh();
      undo.length = 0;
      save();
    },
  };
}
