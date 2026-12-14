// lunar branch: the building modules of the Moon town (design doc v7: free building, no resource limits, no checks).
// v1 draws each module as an emoji on a colour disc; MUMU-style art replaces the glyphs later without touching saves,
// which store only the module id.

export const MODULES = [
  { id: "lander", name: "着陆舱", glyph: "🚀", desc: "小镇的起点。第一件放下的必须是它。" },
  { id: "habitat", name: "居住舱", glyph: "🏠", desc: "住人的舱段。" },
  { id: "greenhouse", name: "温室", glyph: "🌱", desc: "种菜，也种一点心情。" },
  { id: "dome", name: "穹顶", glyph: "⛺", desc: "大一点的公共空间。" },
  { id: "solar", name: "太阳能板", glyph: "☀️", desc: "在南极，太阳总是贴着地平线转。" },
  { id: "antenna", name: "通信天线", glyph: "📡", desc: "和地球或中继卫星说话。" },
  { id: "lab", name: "科研站", glyph: "🔬", desc: "看月壤、看星星。" },
  { id: "drill", name: "取冰钻机", glyph: "⛏️", desc: "去冷阱里找水冰。" },
  { id: "lamp", name: "路灯", glyph: "💡", desc: "长夜里的一点光。" },
  { id: "flag", name: "旗帜", glyph: "🚩", desc: "插在你喜欢的地方。" },
  { id: "statue", name: "雕塑", glyph: "🗿", desc: "什么都不干，就是好看。" },
  { id: "gallery", name: "画廊", glyph: "🖼️", desc: "挂一件你的作品：一张图，一段话。" },
];

export const BY_ID = new Map(MODULES.map((m) => [m.id, m]));

// Four colours, like the four recoloured 沐沐 of the design doc.
export const COLORS = ["#e8c07a", "#7cc4e4", "#c88ad6", "#8fd18b"];

export const SLOTS = 3; // modules per hex
export const PLOT_RADIUS = 2; // the town: the landing hex and every hex within 2 steps (19 hexes)
