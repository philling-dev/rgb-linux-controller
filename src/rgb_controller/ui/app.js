/* Controle RGB — "Galeria" interface.
 *
 * JS -> Python: window.webkit.messageHandlers.rgb.postMessage(json)
 *   {cmd:"ready"} {cmd:"apply",scope,color,color2,mode,speed,brightness}
 *   {cmd:"resize",device,zone,size} {cmd:"fans",key,count} {cmd:"identify"} {cmd:"log",msg}
 * Python -> JS: rgbUpdate(state), rgbToast(msg), rgbIdentify(legend|null, seconds)
 *
 * Effect math mirrors rgb_controller/engine.py so the preview matches the PC.
 */
"use strict";

// ------------------------------------------------------------------ text
const STRINGS = {
  pt: {
    title: "Controle RGB", lighting: "Iluminação", devices: "Dispositivos", lights: "Luzes",
    apply_to: "Aplicar em", effect: "Efeito", color: "Cor", edit: "Editar", adjust: "Ajustes",
    speed: "Velocidade", brightness: "Brilho", done: "Concluir", primary: "Principal", secondary: "Secundária",
    favorites: "Favoritas", suggestions: "Sugestões", one_color: "Uma cor", two_colors: "Duas cores",
    auto_colors: "cores do próprio efeito", lights_off: "Luzes apagadas", all_system: "todo o sistema",
    devices_lede: "Detectados pelo OpenRGB · ajuste as conexões ARGB para os fans acenderem por completo",
    about_argb: "Sobre as conexões ARGB", identify: "Identificar", service: "Serviço",
    argb_text: "Conexões ARGB não informam quantos LEDs estão ligados. Fans num hub recebem o mesmo sinal: informe os LEDs de <b>um</b> fan e quantos fans existem.",
    identify_text: "Acende cada conexão de uma cor por 10 segundos para você ver onde cada coisa está ligada.",
    identify_btn: "Identificar conexões", identifying: s => `Identificando… ${s}s`,
    leds_per_fan: "LEDs/fan", leds: "LEDs", fans: "Fans", led1: "1 LED", nleds: n => `${n} LEDs`,
    argb: "ARGB · 5 V", rgb12: "RGB · 12 V", onboard: "Na placa", fixed: "Zona fixa", modules: n => `${n} módulos`, each: n => `${n} LEDs cada`,
    connections: n => `${n} conexões`, connecting: "Conectando ao OpenRGB…",
    status: (v, d, l) => `OpenRGB${v ? " " + v : ""} · ${d} dispositivo${d === 1 ? "" : "s"} · ${l} LEDs`,
    cap_memory: n => `Memória · ${n}`, cap_fans: n => `Fans · ${n}`, cap_strip: z => `Fita · ${z}`,
    remove: "Remover", add_fav: "Salvar cor atual",
    too_dark: "Cor muito escura: os LEDs ficarão quase apagados",
    sync: "Sincronizar dispositivos", sync_hint: "Todos seguem o mesmo ritmo do efeito",
    no_second: e => `${e} não usa a cor secundária. Ela aparece em: Degradê, Respiração, Piscar, Onda, Cometa, Marquise, Varredura, Chuva, Cintilar e Estroboscópio.`,
  },
  en: {
    title: "RGB Controller", lighting: "Lighting", devices: "Devices", lights: "Lights",
    apply_to: "Apply to", effect: "Effect", color: "Color", edit: "Edit", adjust: "Adjust",
    speed: "Speed", brightness: "Brightness", done: "Done", primary: "Primary", secondary: "Secondary",
    favorites: "Favorites", suggestions: "Suggestions", one_color: "One color", two_colors: "Two colors",
    auto_colors: "effect's own colors", lights_off: "Lights off", all_system: "whole system",
    devices_lede: "Detected by OpenRGB · size the ARGB headers so fans light up completely",
    about_argb: "About ARGB headers", identify: "Identify", service: "Service",
    argb_text: "ARGB headers don't report how many LEDs are attached. Fans on a hub share one signal: enter the LEDs of <b>one</b> fan and how many fans there are.",
    identify_text: "Lights each header in its own color for 10 seconds so you can see what is connected where.",
    identify_btn: "Identify connections", identifying: s => `Identifying… ${s}s`,
    leds_per_fan: "LEDs/fan", leds: "LEDs", fans: "Fans", led1: "1 LED", nleds: n => `${n} LEDs`,
    argb: "ARGB · 5 V", rgb12: "RGB · 12 V", onboard: "Onboard", fixed: "Fixed zone", modules: n => `${n} modules`, each: n => `${n} LEDs each`,
    connections: n => `${n} headers`, connecting: "Connecting to OpenRGB…",
    status: (v, d, l) => `OpenRGB${v ? " " + v : ""} · ${d} device${d === 1 ? "" : "s"} · ${l} LEDs`,
    cap_memory: n => `Memory · ${n}`, cap_fans: n => `Fans · ${n}`, cap_strip: z => `Strip · ${z}`,
    remove: "Remove", add_fav: "Save current color",
    too_dark: "Very dark color: LEDs will be almost off",
    sync: "Sync devices", sync_hint: "Every device follows the same effect timing",
    no_second: e => `${e} doesn't use the secondary color. It is used by: Gradient, Breathing, Flashing, Wave, Comet, Marquee, Scanner, Rain, Twinkle and Strobe.`,
  },
};
const KINDS = {
  pt: { all: "Tudo", memory: "Memória", motherboard: "Placa-mãe e fans", cooler: "Coolers", gpu: "Placa de vídeo",
        keyboard: "Teclado", mouse: "Mouse", ledstrip: "Fitas", other: "Outros" },
  en: { all: "Everything", memory: "Memory", motherboard: "Motherboard & fans", cooler: "Coolers", gpu: "Graphics card",
        keyboard: "Keyboard", mouse: "Mouse", ledstrip: "Strips", other: "Other" },
};
const KIND_NAMES = { pt: { memory: "Memória", motherboard: "Placa-mãe" }, en: { memory: "Memory", motherboard: "Motherboard" } };
const GROUPS = {
  basic: { pt: "Essenciais", en: "Essentials" }, motion: { pt: "Movimento", en: "Motion" },
  colors: { pt: "Cores", en: "Colors" }, ambient: { pt: "Ambientes", en: "Ambient" },
  rhythm: { pt: "Ritmo", en: "Rhythm" }, smart: { pt: "Inteligente", en: "Smart" },
};
const EFFECTS = [
  { key: "static", group: "basic", pt: "Cor sólida", en: "Solid color" },
  { key: "gradient", uses2: true, group: "basic", pt: "Degradê", en: "Gradient", two: true },
  { key: "breathing", uses2: true, group: "basic", pt: "Respiração", en: "Breathing" },
  { key: "flashing", uses2: true, group: "basic", pt: "Piscar", en: "Flashing" },
  { key: "wave", uses2: true, group: "motion", pt: "Onda", en: "Wave" },
  { key: "comet", uses2: true, group: "motion", pt: "Cometa", en: "Comet" },
  { key: "marquee", uses2: true, group: "motion", pt: "Marquise", en: "Marquee" },
  { key: "scanner", uses2: true, group: "motion", pt: "Varredura", en: "Scanner" },
  { key: "rain", uses2: true, group: "motion", pt: "Chuva", en: "Rain" },
  { key: "rainbow", group: "colors", pt: "Arco-íris", en: "Rainbow", colorless: true },
  { key: "spectrum", group: "colors", pt: "Ciclo de cores", en: "Color cycle", colorless: true },
  { key: "rainbow_breathing", group: "colors", pt: "Respiração colorida", en: "Color breathing", colorless: true },
  { key: "fire", group: "ambient", pt: "Fogo", en: "Fire", colorless: true },
  { key: "candle", group: "ambient", pt: "Vela", en: "Candle", colorless: true },
  { key: "aurora", group: "ambient", pt: "Aurora", en: "Aurora", colorless: true },
  { key: "ocean", group: "ambient", pt: "Oceano", en: "Ocean", colorless: true },
  { key: "twinkle", uses2: true, group: "ambient", pt: "Cintilar", en: "Twinkle" },
  { key: "heartbeat", group: "rhythm", pt: "Batimento", en: "Heartbeat" },
  { key: "strobe", uses2: true, group: "rhythm", pt: "Estroboscópio", en: "Strobe" },
  { key: "temperature", group: "smart", pt: "Temperatura da CPU", en: "CPU temperature", colorless: true },
];
const ALIASES = { direct: "static", "color pulse": "breathing", "rainbow wave": "rainbow", "color cycle": "spectrum",
  "spectrum cycle": "spectrum", "color wave": "wave", marquee: "wave", visor: "comet", flash: "flashing" };
const FAVORITES_DEFAULT = ["#FF3B30", "#FF9F0A", "#FFD60A", "#30D158", "#2DD4BF", "#0A84FF", "#7B61FF", "#BF5AF2", "#FF2D92", "#FFFFFF"];
const PAIRS = [["#7B61FF", "#2DD4BF"], ["#FF2D92", "#FF9F0A"], ["#0A84FF", "#30D158"], ["#FFFFFF", "#FF9F0A"], ["#FF3B30", "#7B61FF"]];

let lang = "pt", T = STRINGS.pt;
let S = { devices: [], lighting: {}, fanCounts: {}, kinds: [] };
const ui = { scope: "all", effect: "static", color: "#FFFFFF", color2: null, speed: 50, brightness: 100, on: true, slot: 1 };
const lastEffect = {};
let identifyLegend = null;
const t0 = performance.now(), now = () => (performance.now() - t0) / 1000;
const $ = id => document.getElementById(id);

function send(msg) {
  try { window.webkit.messageHandlers.rgb.postMessage(JSON.stringify(msg)); } catch (e) { /* preview outside the app */ }
}
window.onerror = (m, _s, l, c) => send({ cmd: "log", msg: `${m} (app.js:${l}:${c})` });

// ------------------------------------------------------------------ color math
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function hsv(h, s, v) {
  h = ((h % 1) + 1) % 1; const i = Math.floor(h * 6), f = h * 6 - i, p = v * (1 - s), q = v * (1 - f * s), t = v * (1 - (1 - f) * s);
  const [r, g, b] = [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][i % 6];
  return [r * 255, g * 255, b * 255];
}
function rgbToHsv([r, g, b]) {
  r /= 255; g /= 255; b /= 255; const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  let h = 0; if (d) { h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h /= 6; if (h < 0) h += 1; }
  return { h, s: mx ? d / mx : 0, v: mx };
}
function hexToRgb(hex) { const m = /^#?([0-9a-f]{6})$/i.exec(hex || ""); if (!m) return [255, 255, 255]; const n = parseInt(m[1], 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
const rgbToHex = c => "#" + c.map(x => Math.round(clamp(x, 0, 255)).toString(16).padStart(2, "0")).join("").toUpperCase();
const css = c => `rgb(${c.map(Math.round).join(",")})`;
const dim = (c, f) => [c[0] * f, c[1] * f, c[2] * f];
const luminance = c => (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255;
// Preview only: very dark colors keep their hue but get a minimum brightness so the
// drawing stays readable on any background. Pure black (LEDs off) stays black.
function visible(c) {
  const mx = Math.max(c[0], c[1], c[2]), floor = 72;
  if (mx === 0 || mx >= floor) return c;
  return dim(c, floor / mx);
}
const mix = (a, b, t) => { t = clamp(t, 0, 1); return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; };

// ------------------------------------------------------------------ effects (mirrors engine.py)
const cps = speed => 0.05 * Math.pow(30, clamp(speed, 0, 100) / 100);
const fract = x => x - Math.floor(x);
const noise = (i, k) => fract(Math.sin(i * 12.9898 + k * 78.233) * 43758.5453);
function smoothNoise(i, t) { const k = Math.floor(t); let f = t - k; f = f * f * (3 - 2 * f); return noise(i, k) * (1 - f) + noise(i, k + 1) * f; }
const TEMP_STOPS = [[35, [0, 120, 255]], [50, [0, 220, 120]], [65, [255, 210, 0]], [80, [255, 40, 0]]];
function temperatureColor(c) {
  if (c == null) return TEMP_STOPS[1][1];
  if (c <= TEMP_STOPS[0][0]) return TEMP_STOPS[0][1];
  for (let i = 1; i < TEMP_STOPS.length; i++) if (c <= TEMP_STOPS[i][0]) { const [t0, c0] = TEMP_STOPS[i - 1], [t1, c1] = TEMP_STOPS[i]; return mix(c0, c1, (c - t0) / (t1 - t0)); }
  return TEMP_STOPS[TEMP_STOPS.length - 1][1];
}
let cpuTemp = null;
function normalizeEffect(mode) {
  const m = (mode || "static").toLowerCase();
  return EFFECTS.some(e => e.key === m) || m === "off" ? m : (ALIASES[m] || "static");
}
function renderZone(p, leds, t) {
  if (leds <= 0) return [];
  const level = clamp(p.brightness, 0, 100) / 100, phase = t * cps(p.speed), base = p.rgb, sec = p.rgb2, out = [];
  switch (p.effect) {
    case "off": return Array(leds).fill([0, 0, 0]);
    case "rainbow": for (let i = 0; i < leds; i++) out.push(hsv(phase + i / leds, 1, level)); return out;
    case "spectrum": return Array(leds).fill(hsv(phase, 1, level));
    case "gradient": { const end = sec || base, span = Math.max(leds - 1, 1); for (let i = 0; i < leds; i++) out.push(dim(mix(base, end, i / span), level)); return out; }
    case "breathing": { const w = 0.5 - 0.5 * Math.cos(2 * Math.PI * phase); const c = sec && Math.floor(phase) % 2 === 1 ? sec : base; return Array(leds).fill(dim(c, level * (0.05 + 0.95 * w))); }
    case "flashing": { const on = ((phase * 2) % 1) < 0.5; return Array(leds).fill(sec ? dim(on ? base : sec, level) : dim(base, on ? level : 0)); }
    case "wave": for (let i = 0; i < leds; i++) { const x = Math.pow(Math.max(0, Math.cos(2 * Math.PI * (i / leds - phase))), 2); out.push(sec ? dim(mix(sec, base, x), level) : dim(base, level * (0.08 + 0.92 * x))); } return out;
    case "comet": { const head = (phase % 1) * leds; for (let i = 0; i < leds; i++) { const d = ((head - i) % leds + leds) % leds, tail = Math.max(0, 1 - d / Math.max(leds * 0.6, 1)); out.push(sec ? dim(mix(sec, base, tail), level * Math.max(tail, 0.12)) : dim(base, level * tail * tail)); } return out; }
  }
  const bg = sec || [0, 0, 0];
  switch (p.effect) {
    case "marquee": { const shift = Math.floor(phase * 6); for (let i = 0; i < leds; i++) out.push(dim((i + shift) % 3 === 0 ? base : bg, level)); return out; }
    case "scanner": { const pos = (1 - Math.abs((phase % 1) * 2 - 1)) * (leds - 1), w = leds * 0.18 + 1; for (let i = 0; i < leds; i++) out.push(dim(mix(bg, base, Math.pow(Math.max(0, 1 - Math.abs(i - pos) / w), 2)), level)); return out; }
    case "rain":
      for (let i = 0; i < leds; i++) {
        let drop = 0;
        for (let k = 0; k < 3; k++) { const head = (((phase + k / 3 + noise(k, 3) * 0.2) % 1) + 1) % 1 * leds; const d = ((head - i) % leds + leds) % leds; drop = Math.max(drop, 1 - d / Math.max(leds * 0.25, 1)); }
        out.push(dim(mix(bg, base, Math.pow(Math.max(0, drop), 2)), level));
      }
      return out;
    case "twinkle":
      for (let i = 0; i < leds; i++) { const v = Math.pow(Math.max(0, Math.sin(2 * Math.PI * (phase * 0.7 + noise(i, 0)))), 6); out.push(sec ? dim(mix(sec, base, v), level) : dim(base, level * (0.12 + 0.88 * v))); }
      return out;
    case "strobe": return Array(leds).fill(dim(((phase * 4) % 1) < 0.12 ? base : bg, level));
    case "heartbeat": { const x = phase % 1, v = Math.exp(-(((x - 0.1) / 0.04) ** 2)) + 0.7 * Math.exp(-(((x - 0.3) / 0.05) ** 2)); return Array(leds).fill(dim(base, level * Math.max(0.06, Math.min(1, v)))); }
    case "rainbow_breathing": { const w = 0.5 - 0.5 * Math.cos(2 * Math.PI * phase); return Array(leds).fill(hsv(Math.floor(phase) * 0.17, 1, level * (0.05 + 0.95 * w))); }
    case "fire": for (let i = 0; i < leds; i++) { const h = smoothNoise(i, phase * 8); out.push(dim(mix([255, 30, 0], [255, 170, 30], h), level * (0.45 + 0.55 * h))); } return out;
    case "candle": { const f = smoothNoise(0, phase * 6); for (let i = 0; i < leds; i++) out.push(dim([255, 140, 40], level * (0.55 + 0.35 * f + 0.1 * noise(i, 7)))); return out; }
    case "aurora": for (let i = 0; i < leds; i++) { const u = i / leds, h = 0.42 + 0.2 * Math.sin(2 * Math.PI * (phase * 0.5 + u)) + 0.06 * Math.sin(2 * Math.PI * (phase * 1.3 + 2 * u)), v = 0.55 + 0.45 * Math.sin(2 * Math.PI * (phase * 0.8 + 1.5 * u)); out.push(hsv(h, 1, level * v)); } return out;
    case "ocean": for (let i = 0; i < leds; i++) { const u = i / leds, h = 0.55 + 0.06 * Math.sin(2 * Math.PI * (phase * 0.6 + u)), v = 0.45 + 0.55 * Math.pow(Math.max(0, Math.sin(2 * Math.PI * (u - phase))), 1.5); out.push(hsv(h, 1, level * v)); } return out;
    case "temperature": return Array(leds).fill(dim(temperatureColor(p.temperature ?? cpuTemp), level));
    default: return Array(leds).fill(dim(base, level));
  }
}
function entryFor(kind) {
  const e = S.lighting[kind] || S.lighting.all || { color: "#FFFFFF", mode: "static", speed: 50, brightness: 100 };
  return { effect: normalizeEffect(e.mode), rgb: hexToRgb(e.color), rgb2: e.color2 ? hexToRgb(e.color2) : null,
           speed: e.speed ?? 50, brightness: e.brightness ?? 100, color: e.color, color2: e.color2 || null };
}
function zoneColors(device, zone, leds, t) {
  if (identifyLegend) {
    const hit = identifyLegend.find(x => x.device === device.name && x.zone === zone.name);
    return Array(leds).fill(hexToRgb(hit ? hit.color : "#000000"));
  }
  return renderZone(entryFor(device.kind), leds, t);
}

// ------------------------------------------------------------------ scene (abstract light composition)
const scene = $("scene");
const fanKey = (d, z) => `${d.name}/${z.name}`;
function fansFor(d, z) { const k = fanKey(d, z); if (k in S.fanCounts) return S.fanCounts[k]; return z.leds > 0 && z.leds <= 24 ? 1 : 0; }
const isDark = () => document.documentElement.dataset.theme === "dark";
function glow(ctx, color, blur, draw) { ctx.save(); ctx.shadowColor = css(color); ctx.shadowBlur = blur; draw(); ctx.restore(); }
const trackColor = () => getComputedStyle(document.documentElement).getPropertyValue("--line").trim() || "#E4E2DB";
/* A fan in thin line art: frame, mounting holes, spinning blades and hub, with the
 * LEDs as a lit ring around the opening (one arc segment per LED, clockwise from top).
 * Generic on purpose: works for any ARGB fan, whatever the brand. */
function drawFan(ctx, cx, cy, size, colors, t) {
  const half = size / 2, rOpen = half * 0.86, line = trackColor();
  ctx.save();
  ctx.lineWidth = 1.2; ctx.strokeStyle = line;
  ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(cx - half, cy - half, size, size, size * 0.14); else ctx.rect(cx - half, cy - half, size, size); ctx.stroke();
  for (const [dx, dy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { ctx.beginPath(); ctx.arc(cx + dx * half * 0.8, cy + dy * half * 0.8, size * 0.035, 0, 2 * Math.PI); ctx.stroke(); }
  // soft light inside the frame, tinted by the average LED color
  const avg = visible(colors.reduce((a, c) => [a[0] + c[0], a[1] + c[1], a[2] + c[2]], [0, 0, 0]).map(v => v / Math.max(colors.length, 1)));
  const g = ctx.createRadialGradient(cx, cy, rOpen * 0.2, cx, cy, rOpen);
  g.addColorStop(0, `rgba(${avg.map(Math.round)},0)`); g.addColorStop(1, `rgba(${avg.map(Math.round)},${isDark() ? 0.16 : 0.1})`);
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, rOpen, 0, 2 * Math.PI); ctx.fill();
  // blades
  ctx.translate(cx, cy); ctx.rotate(t * 1.6);
  ctx.strokeStyle = line; ctx.lineWidth = 1.2;
  for (let i = 0; i < 7; i++) {
    ctx.rotate(2 * Math.PI / 7);
    ctx.beginPath(); ctx.moveTo(rOpen * 0.24, 0); ctx.quadraticCurveTo(rOpen * 0.55, -rOpen * 0.32, rOpen * 0.9, -rOpen * 0.14); ctx.stroke();
  }
  ctx.restore();
  ctx.beginPath(); ctx.arc(cx, cy, rOpen * 0.22, 0, 2 * Math.PI);
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim() || "#fff"; ctx.fill();
  ctx.strokeStyle = line; ctx.lineWidth = 1.2; ctx.stroke();
  // LED ring: unlit track, then one lit arc per LED
  ctx.strokeStyle = line; ctx.lineWidth = 2.2; ctx.beginPath(); ctx.arc(cx, cy, rOpen, 0, 2 * Math.PI); ctx.stroke();
  const n = colors.length;
  for (let i = 0; i < n; i++) {
    const a0 = -Math.PI / 2 + 2 * Math.PI * i / n, a1 = a0 + 2 * Math.PI / n + 0.015, c = visible(colors[i]);
    ctx.strokeStyle = css(c); ctx.lineWidth = 2.2;
    glow(ctx, c, isDark() ? 16 : 12, () => { ctx.beginPath(); ctx.arc(cx, cy, rOpen, a0, a1); ctx.stroke(); });
  }
}
function lineGradient(ctx, x0, y0, x1, y1, colors) {
  const g = ctx.createLinearGradient(x0, y0, x1, y1), n = colors.length;
  colors.forEach((c, i) => g.addColorStop(n === 1 ? 0 : i / (n - 1), css(visible(c))));
  return g;
}
function drawLine(ctx, x0, y0, x1, y1, colors, width) {
  ctx.strokeStyle = trackColor(); ctx.lineWidth = width; ctx.lineCap = "round";
  ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
  ctx.strokeStyle = lineGradient(ctx, x0, y0, x1, y1, colors); ctx.lineWidth = width; ctx.lineCap = "round";
  glow(ctx, visible(colors[Math.floor(colors.length / 2)] || [0, 0, 0]), 14, () => { ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); });
}
function caption(ctx, text, x, y, align = "left") {
  ctx.font = "10.5px Selawik, 'Segoe UI', sans-serif";
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--faint").trim() || "#8A8A84";
  ctx.textAlign = align;
  if ("letterSpacing" in ctx) ctx.letterSpacing = "1.5px";
  ctx.fillText(text.toUpperCase(), x, y);
}
function drawScene() {
  const dpr = window.devicePixelRatio || 1, W = scene.clientWidth, H = scene.clientHeight;
  if (!W || !H) return;
  if (scene.width !== Math.round(W * dpr) || scene.height !== Math.round(H * dpr)) { scene.width = Math.round(W * dpr); scene.height = Math.round(H * dpr); }
  const ctx = scene.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
  const t = now();
  const mem = S.devices.filter(d => d.kind === "memory");
  const groups = [], strips = [], singles = [];
  S.devices.filter(d => d.kind !== "memory").forEach(d => d.zones.forEach(z => {
    if (z.resizable && z.leds > 0) (fansFor(d, z) > 0 ? groups : strips).push({ d, z, fans: fansFor(d, z) });
    else if (!z.resizable && z.leds > 0) singles.push({ d, z });
  }));
  const stripsH = strips.length ? 40 + (strips.length - 1) * 34 : 0;
  const top = 8, areaH = Math.max(120, H - stripsH - 44);
  let x = 60;

  if (mem.length) {                                   // memory: vertical lines
    const len = Math.min(areaH - 24, 300);
    mem.forEach((d, i) => { const z = d.zones[0] || { name: "", leds: 10 }; drawLine(ctx, x + i * 32, top + len, x + i * 32, top, zoneColors(d, z, z.leds || 10, t), 3); });
    caption(ctx, T.cap_memory(mem.length), x - 10, top + len + 32);
    x += (mem.length - 1) * 32 + 158;
  }
  const totalFans = groups.reduce((a, g) => a + g.fans, 0);
  if (totalFans) {                                    // fans: rings (a hub mirrors one frame to every fan)
    const cols = totalFans <= 3 ? totalFans : Math.ceil(Math.sqrt(totalFans)), rows = Math.ceil(totalFans / cols);
    const cell = Math.min(104, (areaH - 24) / rows, (W - x - 140) / cols), size = cell * 0.84;
    let i = 0;
    groups.forEach(g => {
      const colors = zoneColors(g.d, g.z, g.z.leds, t);
      for (let f = 0; f < g.fans; f++, i++) drawFan(ctx, x + (i % cols) * cell + size / 2, top + Math.floor(i / cols) * cell + size / 2 + 4, size, colors, t);
    });
    caption(ctx, T.cap_fans(totalFans), x, top + rows * cell + 22);
    x += cols * cell + 64;
  }
  singles.slice(0, 4).forEach((s, i) => {             // single onboard LEDs
    const c = visible(zoneColors(s.d, s.z, 1, t)[0]), cy = top + 110 + i * 56;
    ctx.fillStyle = trackColor(); ctx.beginPath(); ctx.arc(x + 6, cy, 5, 0, 2 * Math.PI); ctx.fill();
    ctx.fillStyle = css(c);
    glow(ctx, c, 14, () => { ctx.beginPath(); ctx.arc(x + 6, cy, 5, 0, 2 * Math.PI); ctx.fill(); });
    caption(ctx, s.z.name.replace(/^LED_/, ""), x + 6, cy + 26, "center");
  });
  let sy = H - stripsH + 4;
  strips.forEach(s => {                               // strips: horizontal lines
    drawLine(ctx, 60, sy, W - 60, sy, zoneColors(s.d, s.z, Math.min(s.z.leds, 120), t), 2);
    caption(ctx, T.cap_strip(s.z.name), 60, sy + 20);
    sy += 34;
  });
}

// ------------------------------------------------------------------ side: scope, effects, color summary, sliders
function buildScope() {
  const el = $("scope"); el.innerHTML = "";
  ["all", ...S.kinds].forEach(k => {
    const b = document.createElement("button"); b.className = "chip" + (k === ui.scope ? " on" : ""); b.textContent = KINDS[lang][k] || k;
    b.onclick = () => { ui.scope = k; loadScope(); buildScope(); };
    el.append(b);
  });
}
function buildEffects() {
  const el = $("effects"); el.innerHTML = "";
  let group = null;
  EFFECTS.forEach(e => {
    if (e.group !== group) {
      group = e.group;
      const h = document.createElement("div"); h.className = "fx-group"; h.textContent = GROUPS[group][lang];
      el.append(h);
    }
    const b = document.createElement("button"); b.textContent = e[lang]; b.dataset.key = e.key;
    b.onclick = () => {
      ui.effect = e.key;
      if (e.two && !ui.color2) ui.color2 = rgbToHex(hsv(rgbToHsv(hexToRgb(ui.color)).h + 0.45, 0.8, 1));
      if (!ui.on) setPower(true, false);
      applyNow(); refresh();
    };
    el.append(b);
  });
}
function loadScope() {
  const e = entryFor(ui.scope);
  ui.on = e.effect !== "off";
  ui.effect = ui.on ? e.effect : (lastEffect[ui.scope] || "static");
  ui.color = (e.color || "#FFFFFF").toUpperCase(); ui.color2 = e.color2 ? e.color2.toUpperCase() : null;
  ui.speed = e.speed; ui.brightness = e.brightness;
  if (ui.slot === 2 && !ui.color2) ui.slot = 1;
  editorFromColor(); refresh();
}
function setRange(el, v) { el.value = v; el.style.setProperty("--v", `${(v - el.min) / (el.max - el.min) * 100}%`); }
function refresh() {
  document.querySelectorAll("#effects button").forEach(b => b.classList.toggle("on", ui.on && b.dataset.key === ui.effect));
  const sel = document.querySelector("#effects button.on");
  if (sel && !refresh.scrolled) { sel.scrollIntoView({ block: "nearest" }); refresh.scrolled = true; }
  const eff = EFFECTS.find(e => e.key === ui.effect) || EFFECTS[0];
  $("color-block").classList.toggle("disabled", !!eff.colorless || !ui.on);
  $("speed-row").classList.toggle("disabled", ["static", "gradient", "temperature"].includes(ui.effect) || !ui.on);
  $("power").checked = ui.on;
  $("pair1").style.background = ui.color;
  $("pair2").style.display = ui.color2 ? "" : "none";
  $("pair2").style.background = ui.color2 || "";
  $("pair-hex").textContent = ui.color2 ? `${ui.color} → ${ui.color2}` : ui.color;
  const darkest = Math.min(luminance(hexToRgb(ui.color)), ui.color2 ? luminance(hexToRgb(ui.color2)) : 1);
  const tooDark = !eff.colorless && darkest < 0.12;
  $("pair-sub").textContent = tooDark ? T.too_dark : (ui.color2 ? T.two_colors : T.one_color);
  $("pair-sub").classList.toggle("warn", tooDark);
  setRange($("speed"), ui.speed); $("speed-val").textContent = ui.speed;
  setRange($("brightness"), ui.brightness); $("brightness-val").textContent = ui.brightness;
  const scopeLabel = ui.scope === "all" ? T.all_system : (KINDS[lang][ui.scope] || ui.scope).toLowerCase();
  const colorText = ui.effect === "temperature" ? (cpuTemp != null ? `${cpuTemp.toFixed(0)} °C` : "—")
    : eff.colorless ? T.auto_colors : (ui.color2 && eff.uses2) ? `${ui.color} → ${ui.color2}` : ui.color;
  $("lede").textContent = ui.on ? `${eff[lang]} · ${colorText} · ${scopeLabel}` : `${T.lights_off} · ${scopeLabel}`;
  $("slot1").style.background = ui.color;
  $("slot2").style.background = ui.color2 || "";
  document.querySelector('.slot[data-slot="2"]').classList.toggle("empty", !ui.color2);
  document.querySelectorAll(".slot").forEach(b => b.classList.toggle("on", +b.dataset.slot === ui.slot));
  const note = $("second-note");
  const unused = ui.color2 && !eff.uses2 && !eff.colorless;
  note.hidden = !unused;
  if (unused) note.textContent = T.no_second(eff[lang]);
}
$("speed").oninput = e => { ui.speed = +e.target.value; refresh(); applySoon(); };
$("brightness").oninput = e => { ui.brightness = +e.target.value; refresh(); applySoon(); };
$("power").onchange = e => setPower(e.target.checked, true);
$("sync").onchange = e => send({ cmd: "sync", enabled: e.target.checked });
function setPower(on, apply) {
  if (!on) lastEffect[ui.scope] = ui.effect;
  ui.on = on;
  if (apply) applyNow();
  refresh();
}
let applyTimer = null;
function applySoon() { clearTimeout(applyTimer); applyTimer = setTimeout(applyNow, 80); }
function applyNow() {
  clearTimeout(applyTimer);
  const entry = { color: ui.color, color2: ui.color2, mode: ui.on ? ui.effect : "off", speed: ui.speed, brightness: ui.brightness };
  if (ui.scope === "all") S.lighting = { all: entry }; else S.lighting[ui.scope] = entry;
  send({ cmd: "apply", scope: ui.scope, ...entry });
}

// ------------------------------------------------------------------ color editor
let hsvState = { h: 0, s: 0, v: 1 };
const editing = () => (ui.slot === 2 ? ui.color2 : ui.color) || "#FFFFFF";
function editorFromColor() { hsvState = rgbToHsv(hexToRgb(editing())); paintEditor(); }
function paintEditor() {
  $("sv").style.setProperty("--hue-color", rgbToHex(hsv(hsvState.h, 1, 1)));
  Object.assign($("sv-knob").style, { left: `${hsvState.s * 100}%`, top: `${(1 - hsvState.v) * 100}%`, background: editing() });
  Object.assign($("hue-knob").style, { left: `${hsvState.h * 100}%`, background: rgbToHex(hsv(hsvState.h, 1, 1)) });
  const rgb = hexToRgb(editing());
  if (document.activeElement !== $("f-hex")) $("f-hex").value = editing();
  ["f-r", "f-g", "f-b"].forEach((id, i) => { if (document.activeElement !== $(id)) $(id).value = rgb[i]; });
}
function setEditing(hex, keepHsv = false) {
  hex = hex.toUpperCase();
  if (ui.slot === 2) ui.color2 = hex; else ui.color = hex;
  if (!keepHsv) hsvState = rgbToHsv(hexToRgb(hex));
  if (EFFECTS.find(e => e.key === ui.effect)?.colorless) ui.effect = ui.color2 ? "gradient" : "static";
  if (ui.slot === 2 && ui.effect === "static") ui.effect = "gradient";
  if (!ui.on) setPower(true, false);
  paintEditor(); refresh(); applySoon();
}
function drag(el, onMove) {
  const move = ev => { const r = el.getBoundingClientRect(); onMove(clamp((ev.clientX - r.left) / r.width, 0, 1), clamp((ev.clientY - r.top) / r.height, 0, 1)); };
  el.addEventListener("pointerdown", ev => {
    el.setPointerCapture(ev.pointerId); move(ev);
    const up = () => { el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); };
    el.addEventListener("pointermove", move); el.addEventListener("pointerup", up);
  });
}
drag($("sv"), (x, y) => { hsvState.s = x; hsvState.v = 1 - y; setEditing(rgbToHex(hsv(hsvState.h, hsvState.s, hsvState.v)), true); });
drag($("hue"), x => { hsvState.h = Math.min(x, 0.999); if (hsvState.s < 0.05) hsvState.s = 1; if (hsvState.v < 0.05) hsvState.v = 1; setEditing(rgbToHex(hsv(hsvState.h, hsvState.s, hsvState.v)), true); });
$("f-hex").addEventListener("change", e => { const v = e.target.value.trim(); if (/^#?[0-9a-f]{6}$/i.test(v)) setEditing("#" + v.replace("#", "")); else paintEditor(); });
["f-r", "f-g", "f-b"].forEach(id => $(id).addEventListener("change", () => setEditing(rgbToHex(["f-r", "f-g", "f-b"].map(i => clamp(+$(i).value || 0, 0, 255))))));
document.querySelectorAll(".slot").forEach(b => b.addEventListener("click", ev => {
  if (ev.target.id === "slot2-clear") return;
  ui.slot = +b.dataset.slot;
  if (ui.slot === 2 && !ui.color2) {
    ui.color2 = rgbToHex(hsv(rgbToHsv(hexToRgb(ui.color)).h + 0.45, 0.8, 1));
    if (ui.effect === "static") ui.effect = "gradient";   // make the second color visible
    applySoon();
  }
  editorFromColor(); refresh();
}));
$("slot2-clear").addEventListener("click", ev => {
  ev.stopPropagation(); ui.color2 = null; ui.slot = 1;
  if (ui.effect === "gradient") ui.effect = "static";
  editorFromColor(); refresh(); applyNow();
});
$("edit-color").onclick = () => showSide("color");
$("pair1").parentElement.onclick = () => showSide("color");
$("done2").onclick = () => showSide("lighting");
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && !$("side-color").hidden) showSide("lighting"); });
$("scene").addEventListener("click", () => { if (!$("side-color").hidden) showSide("lighting"); });

function favorites() { try { const v = JSON.parse(localStorage.getItem("favorites")); return Array.isArray(v) ? v : FAVORITES_DEFAULT; } catch (e) { return FAVORITES_DEFAULT; } }
function saveFavorites(list) { try { localStorage.setItem("favorites", JSON.stringify(list.slice(0, 18))); } catch (e) { /* storage off */ } buildFavorites(); }
function swatch(bg, title, onClick, onRemove) {
  const s = document.createElement("span"); s.className = "sw"; s.style.background = bg; s.title = title; s.onclick = onClick;
  if (onRemove) { const x = document.createElement("b"); x.className = "rm"; x.textContent = "×"; x.title = T.remove; x.onclick = ev => { ev.stopPropagation(); onRemove(); }; s.append(x); }
  return s;
}
function buildFavorites() {
  const el = $("favs"); el.innerHTML = "";
  favorites().forEach(h => el.append(swatch(h, h, () => setEditing(h), () => saveFavorites(favorites().filter(x => x !== h)))));
  const add = document.createElement("span"); add.className = "sw add"; add.textContent = "+"; add.title = T.add_fav;
  add.onclick = () => saveFavorites([...favorites().filter(x => x !== editing()), editing()]);
  el.append(add);
}
function buildPairs() {
  const el = $("pairs"); el.innerHTML = "";
  PAIRS.forEach(([a, b]) => el.append(swatch(`linear-gradient(135deg, ${a} 50%, ${b} 50%)`, `${a} → ${b}`, () => {
    ui.color = a; ui.color2 = b;
    if (["static", "rainbow", "spectrum"].includes(ui.effect)) ui.effect = "gradient";
    if (!ui.on) setPower(true, false);
    editorFromColor(); refresh(); applyNow();
  })));
}

// ------------------------------------------------------------------ devices page
function groupDevices() {
  const out = [];
  S.devices.forEach(d => {
    const simple = d.zones.length === 1 && !d.zones[0].resizable;
    const same = simple && out.find(g => g.simple && g.name === d.name && g.kind === d.kind);
    if (same) same.items.push(d); else out.push({ name: d.name, kind: d.kind, simple, items: [d] });
  });
  return out;
}
function stepper(label, value, min, max, onChange) {
  const w = document.createElement("div"); w.className = "step";
  w.innerHTML = `<b>${label}</b><button>−</button><span>${value}</span><button>+</button>`;
  const [minus, plus] = w.querySelectorAll("button"), out = w.querySelector("span");
  let v = value, timer = null;
  const set = nv => { v = clamp(nv, min, max); out.textContent = v; clearTimeout(timer); timer = setTimeout(() => onChange(v), 400); };
  minus.onclick = () => set(v - 1); plus.onclick = () => set(v + 1);
  return w;
}
// 4-pin 12 V RGB headers (one color per header): Gigabyte LED_C1/C2, ASUS RGB_HEADER, MSI JRGB...
const RGB12V = /(^LED_C\d|RGB_HEADER|JRGB|12V)/i;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function buildDevices() {
  const list = $("dev-list"); list.innerHTML = "";
  groupDevices().forEach(g => {
    const d = g.items[0], el = document.createElement("div"); el.className = "dev";
    const kindName = KIND_NAMES[lang][g.kind] || KINDS[lang][g.kind] || g.kind;
    if (g.simple) {
      const leds = d.zones[0]?.leds || 0;
      const meta = g.items.length > 1 ? `${T.modules(g.items.length)} · ${T.each(leds)}` : T.nleds(leds);
      el.innerHTML = `<div class="dev-head"><div><h3>${esc(g.name)}</h3><div class="meta">${kindName} · ${meta}</div></div>`
        + `<canvas class="bar" style="width:180px" data-dev="${d.index}" data-zone="0"></canvas></div>`;
    } else {
      el.innerHTML = `<div class="dev-head"><div><h3>${esc(g.name)}</h3><div class="meta">${kindName}</div></div>`
        + `<span class="meta">${T.connections(d.zones.length)}</span></div><div class="zones"></div>`;
      const zones = el.querySelector(".zones");
      d.zones.forEach((z, zi) => {
        const row = document.createElement("div"); row.className = "z";
        const sub = z.resizable ? T.argb : RGB12V.test(z.name) ? T.rgb12 : (z.leds === 1 ? T.onboard : T.fixed);
        row.innerHTML = `<div class="who"><span class="tag" data-tag="${esc(d.name)}/${esc(z.name)}"></span><div>${esc(z.name)}<small>${sub}</small></div></div>`
          + `<canvas class="bar" data-dev="${d.index}" data-zone="${zi}"></canvas>`;
        if (z.resizable) {
          const fans = fansFor(d, z);
          row.append(stepper(fans > 0 ? T.leds_per_fan : T.leds, z.leds, 0, 300, v => send({ cmd: "resize", device: d.name, zone: z.name, size: v })));
          row.append(stepper(T.fans, fans, 0, 32, v => { S.fanCounts[fanKey(d, z)] = v; send({ cmd: "fans", key: fanKey(d, z), count: v }); }));
        } else {
          const m = document.createElement("span"); m.className = "meta"; m.textContent = z.leds === 1 ? T.led1 : T.nleds(z.leds);
          row.append(m, document.createElement("span"));
        }
        zones.append(row);
      });
    }
    list.append(el);
  });
}
function drawBars() {
  const t = now(), dpr = window.devicePixelRatio || 1;
  document.querySelectorAll("canvas.bar").forEach(c => {
    const d = S.devices.find(x => x.index === +c.dataset.dev); if (!d) return;
    const z = d.zones[+c.dataset.zone]; if (!z) return;
    const W = c.clientWidth, H = c.clientHeight; if (!W) return;
    if (c.width !== Math.round(W * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    const ctx = c.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    const colors = zoneColors(d, z, Math.max(1, Math.min(z.leds || 1, 120)), t);
    const len = z.leds === 1 ? Math.min(40, W) : W;
    ctx.fillStyle = lineGradient(ctx, 0, 0, len, 0, colors);
    ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(0, H / 2 - 1.5, len, 3, 1.5); else ctx.rect(0, H / 2 - 1.5, len, 3); ctx.fill();
  });
}

// identify connections
$("identify").onclick = () => send({ cmd: "identify" });
let identifyTimer = null;
window.rgbIdentify = (legend, seconds) => {
  identifyLegend = legend;
  clearInterval(identifyTimer);
  const btn = $("identify"), box = $("legend");
  document.querySelectorAll(".tag").forEach(tag => {
    const hit = legend && legend.find(x => `${x.device}/${x.zone}` === tag.dataset.tag);
    tag.classList.toggle("show", !!hit);
    if (hit) { tag.style.background = hit.color; tag.style.color = hit.color; }
  });
  if (!legend) { btn.disabled = false; btn.textContent = T.identify_btn; box.innerHTML = ""; return; }
  box.innerHTML = legend.map(x => `<div><i style="background:${x.color}"></i>${esc(x.zone)} · ${esc(x.device)}</div>`).join("");
  let left = seconds; btn.disabled = true; btn.textContent = T.identifying(left);
  identifyTimer = setInterval(() => { left = Math.max(0, left - 1); btn.textContent = T.identifying(left); }, 1000);
};

// ------------------------------------------------------------------ navigation, toast
function showSide(which) {
  $("side-lighting").hidden = which !== "lighting";
  $("side-color").hidden = which !== "color";
  $("side-devices").hidden = which !== "devices";
  if (which === "color") editorFromColor();
}
document.querySelectorAll(".nav").forEach(b => b.onclick = () => {
  document.querySelectorAll(".nav").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll(".page").forEach(p => p.classList.toggle("on", p.id === "page-" + b.dataset.page));
  $("power-wrap").style.visibility = b.dataset.page === "lighting" ? "" : "hidden";
  showSide(b.dataset.page === "devices" ? "devices" : "lighting");
});
let toastTimer = null;
window.rgbToast = msg => { const el = $("toast"); el.textContent = msg; el.classList.add("show"); clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("show"), 7000); };
function applyStrings() {
  document.querySelectorAll("[data-i18n]").forEach(el => { const v = T[el.dataset.i18n]; if (typeof v === "string") el.textContent = v; });
  document.querySelectorAll("[data-i18n-html]").forEach(el => { const v = T[el.dataset.i18nHtml]; if (typeof v === "string") el.innerHTML = v; });
  document.title = T.title;
}

// ------------------------------------------------------------------ Python -> JS
window.rgbTemp = value => { cpuTemp = value; if (ui.effect === "temperature") refresh(); };
window.rgbUpdate = state => {
  const first = !S.loaded;
  if (state.cpuTemp != null) cpuTemp = state.cpuTemp;
  S = { ...state, loaded: true };
  if (lang !== state.lang || first) { lang = STRINGS[state.lang] ? state.lang : "en"; T = STRINGS[lang]; applyStrings(); buildEffects(); buildFavorites(); buildPairs(); }
  document.documentElement.dataset.theme = state.theme === "dark" ? "dark" : "light";
  if (!["all", ...S.kinds].includes(ui.scope)) ui.scope = "all";
  const leds = S.devices.reduce((a, d) => a + d.zones.reduce((b, z) => b + (z.leds || 0), 0), 0);
  $("status").textContent = S.connected ? T.status(S.openrgb, S.devices.length, leds) : T.connecting;
  $("ok").classList.toggle("off", !S.connected);
  $("version").textContent = S.version ? `v${S.version}` : "";
  $("sync").checked = !S.settings || S.settings.sync !== false;
  buildScope(); buildDevices(); loadScope();
};

// ------------------------------------------------------------------ loop
function frame() {
  if ($("page-lighting").classList.contains("on")) drawScene(); else drawBars();
  requestAnimationFrame(frame);
}
applyStrings(); buildEffects(); buildFavorites(); buildPairs(); refresh();
requestAnimationFrame(frame);
send({ cmd: "ready" });
