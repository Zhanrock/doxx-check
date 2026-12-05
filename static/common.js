// Shared helpers for both tabs.
const $ = (id) => document.getElementById(id);
const GRAN = ["exact_address", "street", "neighbourhood", "city", "country", "none"];
const GRAN_LABEL = { exact_address: "Exact building", street: "Street", neighbourhood: "Neighbourhood",
  city: "City", country: "Country only", none: "Nothing" };
const COLORS = { high: "#ff5d5d", medium: "#ffb547", low: "#6fb3ff" };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const granLevel = (g) => { const i = GRAN.indexOf(g); return i < 0 ? 0 : 5 - i; }; // 5 = exact ... 0 = nothing

function status(msg, err = false) {
  const el = $("status");
  if (!msg) { el.hidden = true; return; }
  el.hidden = false;
  el.className = "status" + (err ? " err" : "");
  el.innerHTML = err ? esc(msg) : `<span class="spin"></span>${esc(msg)}`;
}

const SCALE = ["Country", "City", "Estate", "Street", "Building"];

// Map-scale bar: how precisely a stranger can place you. Neighbourhood ("Estate") or broader counts as safe.
function granBar(g) {
  const lvl = granLevel(g);
  return `<div class="scale${lvl <= 3 ? " safe" : ""}" role="img" aria-label="Can place you to: ${esc(GRAN_LABEL[g] || g)}">${
    SCALE.map((name, i) => `<span class="${i + 1 <= lvl ? "on" : ""}${i + 1 === lvl ? " here" : ""}"><i>${name}</i></span>`).join("")}</div>`;
}

// Grease-pencil ring around a box: two slightly different loose ellipses, stable per box.
const markerReady = document.fonts ? document.fonts.load('32px "Permanent Marker"').catch(() => {}) : Promise.resolve();
function markerRing(ctx, box, color, scale) {
  const [x1, y1, x2, y2] = box;
  const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
  const rx = (x2 - x1) / 2 + 10 * scale, ry = (y2 - y1) / 2 + 10 * scale;
  let seed = (x1 * 31 + y1 * 17 + x2 * 7 + y2) % 997;
  const rnd = () => (seed = (seed * 9301 + 49297) % 233280) / 233280;
  ctx.save();
  ctx.strokeStyle = color; ctx.lineCap = "round"; ctx.lineJoin = "round";
  ctx.globalAlpha *= 0.9;
  for (let pass = 0; pass < 2; pass++) {
    // a slow wobble (two low-frequency waves), so it reads as one hand stroke, not jitter
    const p1 = rnd() * 6.3, p2 = rnd() * 6.3, a1 = 0.03 + rnd() * 0.03, a2 = 0.02 + rnd() * 0.02;
    const start = -0.4 + rnd() * 0.8, end = start + Math.PI * 2 + 0.3 + rnd() * 0.2;
    ctx.lineWidth = (pass ? 2.5 : 4.5) * scale;
    ctx.beginPath();
    for (let t = start; t <= end; t += 0.04) {
      const wob = 1 + a1 * Math.sin(2 * t + p1) + a2 * Math.sin(3 * t + p2) + (t - start) * 0.006;
      const x = cx + rx * wob * Math.cos(t), y = cy + ry * wob * Math.sin(t);
      t === start ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  ctx.restore();
}
function markerNote(ctx, text, x, y, color, scale) {
  ctx.save();
  ctx.font = `${Math.round(30 * scale)}px "Permanent Marker", cursive`;
  ctx.fillStyle = color; ctx.textBaseline = "bottom"; ctx.globalAlpha *= 0.95;
  ctx.fillText(text, x, y);
  ctx.restore();
}

function loadImg(src) {
  return new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
}

async function postJSON(url, body) {
  const r = await fetch(url, body instanceof FormData ? { method: "POST", body }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const text = await r.text();
  let out = {};
  try { out = JSON.parse(text); } catch { if (!r.ok) throw new Error(`HTTP ${r.status}: ${text.slice(0, 200)}`); }
  if (!r.ok) throw new Error(out.error || out.detail || r.statusText);
  return out;
}

document.querySelectorAll(".tab").forEach((t) => t.onclick = () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("on", x === t));
  $("tab-audit").hidden = t.dataset.tab !== "audit";
  $("tab-single").hidden = t.dataset.tab !== "single";
  status();
});
